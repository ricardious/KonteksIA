from __future__ import annotations

from pathlib import Path

from konteksia.core.cache import build_cache_key, load_cached_result, save_cached_result
from konteksia.core.models import ExtractionResult


def test_build_cache_key_changes_with_suffix() -> None:
    key_a = build_cache_key(b"abc", "x")
    key_b = build_cache_key(b"abc", "y")
    assert key_a != key_b


def test_cache_roundtrip(tmp_path: Path) -> None:
    result = ExtractionResult(
        source_filename="a.pdf",
        markdown="md",
        page_chunks=[],
        images=[],
        tables=[],
        retrieval_index_jsonl="",
        manifest={},
        cache_key="abc",
        cache_hit=False,
        warnings=[],
        zip_data=b"zip",
    )

    save_cached_result(tmp_path, "abc", result)
    loaded = load_cached_result(tmp_path, "abc")

    assert loaded is not None
    assert loaded.markdown == "md"
