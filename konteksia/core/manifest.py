from __future__ import annotations

import json
from datetime import UTC, datetime

from .chunking import LLMChunk
from .models import ExtractedImage, ExtractedTable, PageChunk
from .options import ExtractionOptions


def build_manifest(
    *,
    filename: str,
    options: ExtractionOptions,
    page_chunks: list[PageChunk],
    images: list[ExtractedImage],
    tables: list[ExtractedTable],
    chunks: list[LLMChunk],
    warnings: list[str],
    cache_key: str,
    cache_hit: bool,
) -> dict[str, object]:
    return {
        "app": "KonteksIA",
        "generated_at": datetime.now(UTC).isoformat(),
        "filename": filename,
        "mode": options.mode,
        "options": {
            "dpi": options.dpi,
            "margins": options.margins,
            "table_strategy": options.table_strategy,
            "extract_words": options.extract_words,
            "page_separators": options.page_separators,
            "image_size_limit": options.image_size_limit,
        },
        "stats": {
            "pages": len(page_chunks),
            "images": len(images),
            "tables": len(tables),
            "chunks": len(chunks),
        },
        "pages": [
            {
                "page_number": page.page_number,
                "image_filenames": page.image_filenames,
                "markdown_chars": len(page.markdown),
            }
            for page in page_chunks
        ],
        "tables": [
            {
                "name": table.name,
                "page_number": table.page_number,
                "rows": table.rows,
                "cols": table.cols,
            }
            for table in tables
        ],
        "chunks": [
            {
                "chunk_id": chunk.chunk_id,
                "source_page": chunk.source_page,
                "token_count": chunk.token_count,
            }
            for chunk in chunks
        ],
        "warnings": warnings,
        "cache": {"key": cache_key, "hit": cache_hit},
    }


def manifest_to_json(manifest: dict[str, object]) -> str:
    return json.dumps(manifest, ensure_ascii=False, indent=2)
