from __future__ import annotations

import io
import re
import zipfile
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Final

import pandas as pd
import pymupdf4llm

from .cache import CACHE_DIRNAME, build_cache_key, load_cached_result, save_cached_result
from .chunking import build_llm_chunks, chunks_to_jsonl
from .logging_utils import configure_logger
from .manifest import build_manifest
from .models import ExtractedImage, ExtractedTable, ExtractionResult, PageChunk
from .options import ExtractionOptions

LOGGER = configure_logger()
CACHE_SCHEMA_VERSION: Final[str] = "2026-03-05-table-fallback-v5"

SUPPORTED_IMAGE_SUFFIXES: Final[set[str]] = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
    ".gif",
    ".tiff",
}
MD_TABLE_SEPARATOR_RE: Final[re.Pattern[str]] = re.compile(r"^\s*\|?[\s:\-]+\|[\s:\-\|]*$")


def extract_pdf_context(
    pdf_bytes: bytes,
    original_name: str,
    *,
    options: ExtractionOptions | None = None,
    cache_root: Path | None = None,
) -> ExtractionResult:
    """Extract markdown, tables and images from a PDF and package outputs in-memory."""
    normalized_options: ExtractionOptions = (options or ExtractionOptions()).normalized()
    resolved_cache_root: Path = cache_root or (Path.cwd() / CACHE_DIRNAME)
    cache_key: str = build_cache_key(
        pdf_bytes, f"{normalized_options.cache_suffix()}|schema={CACHE_SCHEMA_VERSION}"
    )

    cached: ExtractionResult | None = load_cached_result(resolved_cache_root, cache_key)
    if cached is not None:
        LOGGER.info("cache hit key=%s file=%s", cache_key[:12], original_name)
        return replace(cached, cache_hit=True)

    LOGGER.info("cache miss key=%s file=%s", cache_key[:12], original_name)
    safe_name: str = Path(original_name).stem or "document"
    warnings: list[str] = []

    with TemporaryDirectory(prefix="konteksia_") as tmp_dir:
        workdir: Path = Path(tmp_dir)
        pdf_path: Path = workdir / f"{safe_name}.pdf"
        pdf_path.write_bytes(pdf_bytes)

        raw_output: object = _extract_page_output(
            pdf_path=pdf_path,
            workdir=workdir,
            options=normalized_options,
            write_images=True,
        )

        page_outputs: list[dict[str, Any]] = _normalize_page_output(raw_output)
        page_chunks: list[PageChunk] = _build_page_chunks(page_outputs)
        markdown: str = "\n".join(chunk.markdown for chunk in page_chunks)
        extracted_images: list[ExtractedImage] = _collect_images(workdir)
        extracted_tables: list[ExtractedTable] = _collect_tables(page_outputs, warnings, emit_warnings=True)
        if not extracted_tables:
            # Try extracting tables from the PDF directly using pymupdf
            bbox_tables = _extract_tables_from_pdf(pdf_path, page_outputs, warnings)
            if bbox_tables:
                extracted_tables = bbox_tables
        if not extracted_tables:
            fallback_tables = _fallback_extract_tables(pdf_path, workdir, normalized_options, warnings)
            if fallback_tables:
                extracted_tables = fallback_tables
        if not extracted_tables:
            extracted_tables = _extract_tables_from_markdown(page_chunks, warnings)
        if not extracted_tables:
            warnings.append("No se detectaron tablas exportables ni tablas Markdown en este PDF.")
        warnings = _dedupe_warnings(warnings)

        llm_chunks = build_llm_chunks([(chunk.page_number, chunk.markdown) for chunk in page_chunks])
        retrieval_index_jsonl: str = chunks_to_jsonl(llm_chunks)

        if normalized_options.mode == "ocr":
            warnings.append(
                "Modo OCR usa ajustes de alta fidelidad (dpi alto + extract_words). "
                "Para OCR real de PDFs escaneados integra Tesseract/PaddleOCR."
            )

        manifest: dict[str, object] = build_manifest(
            filename=original_name,
            options=normalized_options,
            page_chunks=page_chunks,
            images=extracted_images,
            tables=extracted_tables,
            chunks=llm_chunks,
            warnings=warnings,
            cache_key=cache_key,
            cache_hit=False,
        )

        zip_data: bytes = _build_zip(
            markdown=markdown,
            images=extracted_images,
            tables=extracted_tables,
            retrieval_index_jsonl=retrieval_index_jsonl,
            manifest=manifest,
        )

    result = ExtractionResult(
        source_filename=original_name,
        markdown=markdown,
        page_chunks=page_chunks,
        images=extracted_images,
        tables=extracted_tables,
        retrieval_index_jsonl=retrieval_index_jsonl,
        manifest=manifest,
        cache_key=cache_key,
        cache_hit=False,
        warnings=warnings,
        zip_data=zip_data,
    )
    save_cached_result(resolved_cache_root, cache_key, result)
    return result


def _normalize_page_output(raw_output: object) -> list[dict[str, Any]]:
    if isinstance(raw_output, str):
        return [{"text": raw_output, "images": [], "tables": []}]

    if isinstance(raw_output, list):
        output: list[dict[str, Any]] = []
        for item in raw_output:
            if isinstance(item, dict):
                output.append(item)
        return output

    return []


def _extract_page_output(
    *,
    pdf_path: Path,
    workdir: Path,
    options: ExtractionOptions,
    write_images: bool,
) -> object:
    return pymupdf4llm.to_markdown(
        str(pdf_path),
        write_images=write_images,
        page_chunks=True,
        image_path=str(workdir),
        dpi=options.dpi,
        margins=options.margins,
        table_strategy=options.table_strategy,
        extract_words=options.extract_words,
        page_separators=options.page_separators,
        image_size_limit=options.image_size_limit,
        force_text=True,
    )


def _extract_tables_from_pdf(
    pdf_path: Path,
    page_outputs: list[dict[str, Any]],
    warnings: list[str],
) -> list[ExtractedTable]:
    """Use pymupdf's built-in table finder to extract tables whose bbox was
    reported by pymupdf4llm metadata dicts."""
    try:
        import pymupdf  # type: ignore[import-untyped]
    except ImportError:
        return []

    tables: list[ExtractedTable] = []
    try:
        doc = pymupdf.open(str(pdf_path))
    except Exception:
        return []

    try:
        for page_number, page_output in enumerate(page_outputs, start=1):
            raw_tables: Any = page_output.get("tables", [])
            if not isinstance(raw_tables, list):
                continue

            if page_number - 1 >= len(doc):
                continue
            page = doc[page_number - 1]

            try:
                finder = page.find_tables()
            except Exception:
                continue

            for table_index, found_table in enumerate(finder.tables, start=1):
                try:
                    df = found_table.to_pandas()
                except Exception:
                    continue
                if df is None or df.empty:
                    continue

                table_name = f"page_{page_number:03d}_table_{table_index:03d}"
                tables.append(
                    ExtractedTable(
                        name=table_name,
                        page_number=page_number,
                        rows=int(df.shape[0]),
                        cols=int(df.shape[1]),
                        csv_data=df.to_csv(index=False).encode("utf-8"),
                        xlsx_data=None,
                    )
                )
    finally:
        doc.close()

    if tables:
        warnings.append(f"Tablas extraídas directamente del PDF con pymupdf: {len(tables)}.")

    return tables


def _fallback_extract_tables(
    pdf_path: Path,
    workdir: Path,
    options: ExtractionOptions,
    warnings: list[str],
) -> list[ExtractedTable]:
    for strategy in ("lines",):
        if strategy == options.table_strategy:
            continue

        fallback_options = replace(options, table_strategy=strategy)  # type: ignore[arg-type]
        raw_output = _extract_page_output(
            pdf_path=pdf_path,
            workdir=workdir,
            options=fallback_options,
            write_images=False,
        )
        page_outputs = _normalize_page_output(raw_output)
        tables = _collect_tables(page_outputs, warnings, emit_warnings=False)
        if tables:
            warnings.append(f"Tablas recuperadas con estrategia fallback '{strategy}'.")
            return tables
    return []


def _build_page_chunks(page_outputs: list[dict[str, Any]]) -> list[PageChunk]:
    chunks: list[PageChunk] = []
    for index, page_output in enumerate(page_outputs, start=1):
        text: str = str(page_output.get("text", ""))
        raw_images: Any = page_output.get("images", [])
        image_filenames: list[str] = []
        if isinstance(raw_images, list):
            for image_path in raw_images:
                if isinstance(image_path, str):
                    image_filenames.append(Path(image_path).name)

        chunks.append(
            PageChunk(
                page_number=index,
                markdown=text,
                image_filenames=image_filenames,
            )
        )
    return chunks


def _collect_images(workdir: Path) -> list[ExtractedImage]:
    images: list[ExtractedImage] = []
    for path in sorted(workdir.iterdir()):
        if path.is_file() and path.suffix.lower() in SUPPORTED_IMAGE_SUFFIXES:
            images.append(ExtractedImage(filename=path.name, data=path.read_bytes()))
    return images


def _collect_tables(
    page_outputs: list[dict[str, Any]],
    warnings: list[str],
    *,
    emit_warnings: bool,
) -> list[ExtractedTable]:
    tables: list[ExtractedTable] = []
    unsupported_count = 0
    unsupported_types: set[str] = set()
    metadata_only_count = 0

    for page_number, page_output in enumerate(page_outputs, start=1):
        raw_tables: Any = page_output.get("tables", [])
        if not isinstance(raw_tables, list):
            continue

        for table_index, table in enumerate(raw_tables, start=1):
            table_name = f"page_{page_number:03d}_table_{table_index:03d}"

            # pymupdf4llm may return metadata-only dicts with just bbox and
            # integer row/column counts.  These carry no cell data so they
            # cannot be converted to a DataFrame.  Skip them silently – the
            # markdown fallback will recover the actual table content.
            if _is_metadata_only_table(table):
                metadata_only_count += 1
                continue

            dataframe = _table_to_dataframe(table)
            if dataframe is None:
                unsupported_count += 1
                unsupported_types.add(type(table).__name__)
                continue

            csv_data: bytes = dataframe.to_csv(index=False).encode("utf-8")
            rows: int = int(getattr(dataframe, "shape", (0, 0))[0])
            cols: int = int(getattr(dataframe, "shape", (0, 0))[1])
            # Keep extraction fast. XLSX can be generated later on demand if needed.
            xlsx_data: bytes | None = None

            tables.append(
                ExtractedTable(
                    name=table_name,
                    page_number=page_number,
                    rows=rows,
                    cols=cols,
                    csv_data=csv_data,
                    xlsx_data=xlsx_data,
                )
            )

    if emit_warnings and unsupported_count > 0:
        type_list = ", ".join(sorted(unsupported_types))
        warnings.append(
            f"Se omitieron {unsupported_count} tablas no exportables directamente (tipos: {type_list})."
        )

    return tables


def _is_metadata_only_table(table: Any) -> bool:
    """Return True if *table* is a pymupdf4llm metadata dict.

    Newer versions of pymupdf4llm emit per-page table entries that only
    contain the bounding box and integer row/column counts:
        {"bbox": (...), "rows": <int>, "columns": <int>}
    These carry no cell data and cannot be converted to a DataFrame.
    """
    if not isinstance(table, dict):
        return False
    has_bbox = "bbox" in table
    rows_is_int = isinstance(table.get("rows"), int)
    cols_is_int = isinstance(table.get("columns"), int)
    # Only flag as metadata-only when there are no extra data keys
    data_keys = set(table.keys()) - {"bbox", "rows", "columns"}
    return has_bbox and rows_is_int and cols_is_int and len(data_keys) == 0


def _table_to_dataframe(table: Any) -> pd.DataFrame | None:
    if hasattr(table, "to_pandas"):
        try:
            data = table.to_pandas()
            if isinstance(data, pd.DataFrame):
                return data
        except Exception:
            return None

    if isinstance(table, pd.DataFrame):
        return table

    if isinstance(table, dict):
        candidate = table.get("dataframe")
        if isinstance(candidate, pd.DataFrame):
            return candidate
        candidate_df = table.get("df")
        if isinstance(candidate_df, pd.DataFrame):
            return candidate_df

        nested_candidate = table.get("table")
        if nested_candidate is not None:
            nested_df = _table_to_dataframe(nested_candidate)
            if nested_df is not None:
                return nested_df

        columns = table.get("columns") or table.get("headers") or table.get("header")
        rows = table.get("rows")
        if isinstance(rows, list) and rows:
            if all(isinstance(row, dict) for row in rows):
                try:
                    return pd.DataFrame(rows)
                except Exception:
                    return None
            if all(isinstance(row, list) for row in rows):
                if isinstance(columns, list) and columns:
                    try:
                        return pd.DataFrame(rows, columns=columns[: len(rows[0])])
                    except Exception:
                        pass
                first_row = rows[0]
                if isinstance(first_row, list):
                    try:
                        return pd.DataFrame(rows[1:], columns=first_row)
                    except Exception:
                        return pd.DataFrame(rows)

        cells = table.get("cells")
        if isinstance(cells, list) and cells:
            cell_df = _cells_to_dataframe(cells)
            if cell_df is not None:
                return cell_df

        list_values = {k: v for k, v in table.items() if isinstance(v, list)}
        if list_values:
            lengths = {len(v) for v in list_values.values()}
            if len(lengths) == 1 and next(iter(lengths)) > 0:
                try:
                    return pd.DataFrame(list_values)
                except Exception:
                    return None

    if isinstance(table, list):
        try:
            return pd.DataFrame(table)
        except Exception:
            return None

    return None


def _cells_to_dataframe(cells: list[Any]) -> pd.DataFrame | None:
    normalized: list[dict[str, Any]] = []
    for cell in cells:
        if not isinstance(cell, dict):
            return None
        row = cell.get("row")
        col = cell.get("col")
        text = cell.get("text")
        if not isinstance(row, int) or not isinstance(col, int):
            return None
        normalized.append({"row": row, "col": col, "text": "" if text is None else str(text)})

    if not normalized:
        return None

    max_row = max(item["row"] for item in normalized)
    max_col = max(item["col"] for item in normalized)
    matrix: list[list[str]] = [["" for _ in range(max_col + 1)] for _ in range(max_row + 1)]
    for item in normalized:
        matrix[item["row"]][item["col"]] = item["text"]

    if len(matrix) <= 1:
        return pd.DataFrame(matrix)

    header = matrix[0]
    body = matrix[1:]
    return pd.DataFrame(body, columns=header)


def _extract_tables_from_markdown(
    page_chunks: list[PageChunk], warnings: list[str]
) -> list[ExtractedTable]:
    tables: list[ExtractedTable] = []
    recovered = 0

    for page in page_chunks:
        md_tables = _find_markdown_tables(page.markdown)
        for index, rows in enumerate(md_tables, start=1):
            dataframe = _rows_to_dataframe(rows)
            if dataframe is None or dataframe.empty:
                continue

            table_name = f"page_{page.page_number:03d}_mdtable_{index:03d}"
            tables.append(
                ExtractedTable(
                    name=table_name,
                    page_number=page.page_number,
                    rows=int(dataframe.shape[0]),
                    cols=int(dataframe.shape[1]),
                    csv_data=dataframe.to_csv(index=False).encode("utf-8"),
                    xlsx_data=None,
                )
            )
            recovered += 1

    if recovered:
        warnings.append(f"Tablas recuperadas desde Markdown: {recovered}.")
    return tables


def _find_markdown_tables(markdown_text: str) -> list[list[list[str]]]:
    lines = markdown_text.splitlines()
    tables: list[list[list[str]]] = []
    i = 0

    while i < len(lines) - 1:
        header_line = lines[i]
        separator_line = lines[i + 1]
        if "|" not in header_line or not MD_TABLE_SEPARATOR_RE.match(separator_line):
            i += 1
            continue

        header_cells = _parse_md_table_row(header_line)
        if len(header_cells) < 2:
            i += 1
            continue

        rows: list[list[str]] = [header_cells]
        expected_pipes = max(2, header_line.count("|"))
        i += 2
        logical_rows: list[str] = []
        while i < len(lines):
            current = lines[i]
            if "|" in current:
                logical_rows.append(current.strip())
                i += 1
                continue

            if not current.strip():
                break

            if logical_rows:
                logical_rows[-1] = f"{logical_rows[-1]} {current.strip()}"
                i += 1
                continue
            break

        for logical_row in _merge_md_row_fragments(logical_rows, expected_pipes):
            row = _parse_md_table_row(logical_row)
            if len(row) >= 2:
                rows.append(row)

        if len(rows) >= 2:
            tables.append(rows)

    return tables


def _parse_md_table_row(line: str) -> list[str]:
    stripped = line.strip().strip("|")
    cells = [cell.strip().replace("\\|", "|") for cell in stripped.split("|")]
    return cells


def _merge_md_row_fragments(rows: list[str], expected_pipes: int) -> list[str]:
    merged: list[str] = []
    for row in rows:
        if not merged:
            merged.append(row)
            continue

        if row.count("|") < expected_pipes:
            merged[-1] = f"{merged[-1]} {row.strip()}"
            continue

        merged.append(row)
    return merged


def _rows_to_dataframe(rows: list[list[str]]) -> pd.DataFrame | None:
    if len(rows) < 2:
        return None

    header = rows[0]
    body = rows[1:]
    width = len(header)
    normalized_body: list[list[str]] = []
    for row in body:
        current = row[:width]
        if len(current) < width:
            current.extend([""] * (width - len(current)))
        normalized_body.append(current)

    try:
        return pd.DataFrame(normalized_body, columns=header)
    except Exception:
        return None


def _dedupe_warnings(warnings: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for warning in warnings:
        if warning in seen:
            continue
        seen.add(warning)
        unique.append(warning)
    return unique


def _build_zip(
    *,
    markdown: str,
    images: list[ExtractedImage],
    tables: list[ExtractedTable],
    retrieval_index_jsonl: str,
    manifest: dict[str, object],
) -> bytes:
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("output.md", markdown)

        for image in images:
            archive.writestr(f"images/{image.filename}", image.data)

        for table in tables:
            archive.writestr(f"tables/{table.name}.csv", table.csv_data)
            if table.xlsx_data is not None:
                archive.writestr(f"tables/{table.name}.xlsx", table.xlsx_data)

        import json

        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        archive.writestr("retrieval_index.jsonl", retrieval_index_jsonl)

    zip_buffer.seek(0)
    return zip_buffer.getvalue()
