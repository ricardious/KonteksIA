from __future__ import annotations

import re
from pathlib import Path

import markdown as md

from konteksia.core.models import ExtractedImage, PageChunk

MD_IMAGE_PATTERN: re.Pattern[str] = re.compile(r"!\[(?P<alt>[^\]]*)\]\((?P<target>[^)]+)\)")
COL_SPLIT_RE: re.Pattern[str] = re.compile(r"(?:\t+|\s{2,})")


def render_markdown_html(markdown_text: str) -> str:
    normalized = _normalize_tabbed_table_blocks(markdown_text)
    normalized = _normalize_table_blocks(normalized)
    return md.markdown(normalized, extensions=["extra", "tables", "fenced_code"], output_format="html5")


def inject_image_links(markdown_text: str, result_id: str, images: list[ExtractedImage]) -> str:
    image_names = {img.filename for img in images}

    def repl(match: re.Match[str]) -> str:
        alt = match.group("alt")
        raw_target = match.group("target").strip().strip("<>")
        target_path = raw_target.split()[0]
        image_name = Path(target_path).name
        if image_name not in image_names:
            return match.group(0)
        return f"![{alt}](/results/{result_id}/images/{image_name})"

    return MD_IMAGE_PATTERN.sub(repl, markdown_text)


def render_pages(chunks: list[PageChunk], result_id: str, images: list[ExtractedImage]) -> list[dict[str, object]]:
    rendered: list[dict[str, object]] = []
    for chunk in chunks:
        linked_markdown = inject_image_links(chunk.markdown, result_id, images)
        html = render_markdown_html(linked_markdown)
        rendered.append({"page_number": chunk.page_number, "html": html})
    return rendered


def _normalize_table_blocks(markdown_text: str) -> str:
    lines = markdown_text.splitlines()
    out: list[str] = []
    i = 0

    while i < len(lines):
        line = lines[i]
        next_line = lines[i + 1] if i + 1 < len(lines) else ""
        is_table_start = "|" in line and _is_table_separator(next_line)

        if is_table_start:
            if out and out[-1].strip():
                out.append("")
            out.append(line)
            out.append(next_line)
            expected_pipes = max(2, line.count("|"))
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
                # Wrapped text belonging to the previous table row cell.
                if logical_rows:
                    logical_rows[-1] = f"{logical_rows[-1]} {current.strip()}"
                    i += 1
                    continue
                break

            for row in _merge_row_fragments(logical_rows, expected_pipes):
                out.append(row)
            out.append("")
            continue

        out.append(line)
        i += 1

    return "\n".join(out)


def _normalize_tabbed_table_blocks(markdown_text: str) -> str:
    lines = markdown_text.splitlines()
    out: list[str] = []
    i = 0

    while i < len(lines):
        line = lines[i]
        if not _looks_like_structured_row(line):
            out.append(line)
            i += 1
            continue

        # Start of a possible tab-delimited table block.
        block: list[str] = []
        while i < len(lines) and lines[i].strip():
            block.append(lines[i])
            i += 1

        table_rows = _parse_tabbed_rows(block)
        if len(table_rows) >= 2 and len(table_rows[0]) >= 2:
            out.extend(_rows_to_markdown_table(table_rows))
            out.append("")
        else:
            out.extend(block)
            if i < len(lines):
                out.append(lines[i])
                i += 1
            continue

        if i < len(lines):
            out.append(lines[i])
            i += 1

    return "\n".join(out)


def _parse_tabbed_rows(block: list[str]) -> list[list[str]]:
    rows: list[list[str]] = []
    current: list[str] | None = None
    pending_pipe_row: str | None = None

    for raw in block:
        line = raw.strip()
        if not line:
            continue

        if pending_pipe_row is not None:
            pending_pipe_row = f"{pending_pipe_row} {line}".strip()
            if line.endswith("|"):
                md_cells = [cell.strip() for cell in pending_pipe_row.strip("|").split("|")]
                if len(md_cells) >= 2:
                    rows.append(md_cells)
                    current = rows[-1]
                pending_pipe_row = None
            continue

        if line.startswith("|"):
            if line.endswith("|"):
                md_cells = [cell.strip() for cell in line.strip("|").split("|")]
                if len(md_cells) >= 2:
                    rows.append(md_cells)
                    current = rows[-1]
                continue
            pending_pipe_row = line
            continue

        structured_cells = _split_structured_line(line)
        if structured_cells is not None:
            cells = structured_cells
            if len(cells) >= 2:
                rows.append(cells)
                current = rows[-1]
                continue

        if current is not None and line:
            current[-1] = f"{current[-1]} {line}".strip()

    if pending_pipe_row is not None:
        md_cells = [cell.strip() for cell in pending_pipe_row.strip("|").split("|")]
        if len(md_cells) >= 2:
            rows.append(md_cells)

    return rows


def _rows_to_markdown_table(rows: list[list[str]]) -> list[str]:
    width = max(len(row) for row in rows)
    normalized: list[list[str]] = []
    for row in rows:
        filled = row[:]
        if len(filled) < width:
            filled.extend([""] * (width - len(filled)))
        normalized.append([cell.replace("|", "\\|") for cell in filled])

    header = normalized[0]
    separator = ["---"] * width
    body = normalized[1:]

    md_lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(separator) + " |",
    ]
    for row in body:
        md_lines.append("| " + " | ".join(row) + " |")
    return md_lines


def _looks_like_structured_row(line: str) -> bool:
    return _split_structured_line(line) is not None


def _split_structured_line(line: str) -> list[str] | None:
    stripped = line.strip()
    if not stripped or stripped.startswith("|"):
        return None

    parts = [part.strip() for part in COL_SPLIT_RE.split(stripped) if part.strip()]
    if len(parts) < 3:
        return None

    return parts


def _is_table_separator(line: str) -> bool:
    candidate = line.strip().strip("|").replace(":", "").replace("-", "").replace(" ", "")
    return candidate == ""


def _merge_row_fragments(rows: list[str], expected_pipes: int) -> list[str]:
    merged: list[str] = []
    for row in rows:
        if not merged:
            merged.append(row)
            continue

        pipe_count = row.count("|")
        prev_pipe_count = merged[-1].count("|")
        if pipe_count < expected_pipes and prev_pipe_count < expected_pipes:
            merged[-1] = f"{merged[-1]} {row.strip()}"
            continue

        if pipe_count < expected_pipes:
            merged[-1] = f"{merged[-1]} {row.strip()}"
            continue

        merged.append(row)
    return merged
