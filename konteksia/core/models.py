from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ExtractedImage:
    """Represents one extracted image file."""

    filename: str
    data: bytes


@dataclass(frozen=True)
class ExtractedTable:
    """Represents one extracted table in CSV/XLSX format."""

    name: str
    page_number: int
    rows: int
    cols: int
    csv_data: bytes
    xlsx_data: bytes | None


@dataclass(frozen=True)
class PageChunk:
    """Markdown segment for one page plus associated image references."""

    page_number: int
    markdown: str
    image_filenames: list[str]


@dataclass(frozen=True)
class ExtractionResult:
    """Result payload consumed by the Streamlit UI."""

    source_filename: str
    markdown: str
    page_chunks: list[PageChunk]
    images: list[ExtractedImage]
    tables: list[ExtractedTable]
    retrieval_index_jsonl: str
    manifest: dict[str, object]
    cache_key: str
    cache_hit: bool
    warnings: list[str]
    zip_data: bytes
