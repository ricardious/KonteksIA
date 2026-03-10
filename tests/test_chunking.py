from __future__ import annotations

from konteksia.core.chunking import build_llm_chunks, chunks_to_jsonl, estimate_tokens


def test_estimate_tokens_non_zero() -> None:
    assert estimate_tokens("hola mundo") >= 1


def test_build_llm_chunks_split_by_headings() -> None:
    page_markdown = [(1, "# Title\\nIntro\\n## Section\\nBody")]
    chunks = build_llm_chunks(page_markdown)

    assert len(chunks) >= 2
    assert chunks[0].source_page == 1
    assert chunks[0].chunk_id.startswith("p001")


def test_chunks_to_jsonl_contains_ids() -> None:
    chunks = build_llm_chunks([(1, "Simple text")])
    payload = chunks_to_jsonl(chunks)
    assert "chunk_id" in payload
