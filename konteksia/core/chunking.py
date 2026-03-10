from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass

HEADING_SPLIT_RE: re.Pattern[str] = re.compile(r"(?m)^#{1,6}\\s+.*$")


@dataclass(frozen=True)
class LLMChunk:
    chunk_id: str
    source_page: int
    token_count: int
    text: str
    embedding: list[float]


def estimate_tokens(text: str) -> int:
    words = len(text.split())
    return max(1, int(words * 1.3))


def _hash_embedding(text: str, dim: int = 32) -> list[float]:
    vector: list[float] = [0.0] * dim
    for word in text.split():
        digest = hashlib.sha256(word.encode("utf-8")).digest()
        for i in range(dim):
            vector[i] += digest[i] / 255.0

    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0:
        return vector
    return [v / norm for v in vector]


def build_llm_chunks(page_markdown: list[tuple[int, str]]) -> list[LLMChunk]:
    chunks: list[LLMChunk] = []

    for page_number, markdown in page_markdown:
        sections = _split_sections(markdown)
        for section_index, section in enumerate(sections, start=1):
            text = section.strip()
            if not text:
                continue
            chunk_id = f"p{page_number:03d}_s{section_index:03d}"
            chunks.append(
                LLMChunk(
                    chunk_id=chunk_id,
                    source_page=page_number,
                    token_count=estimate_tokens(text),
                    text=text,
                    embedding=_hash_embedding(text),
                )
            )

    return chunks


def chunks_to_jsonl(chunks: list[LLMChunk]) -> str:
    lines: list[str] = []
    for chunk in chunks:
        lines.append(
            json.dumps(
                {
                    "chunk_id": chunk.chunk_id,
                    "source_page": chunk.source_page,
                    "token_count": chunk.token_count,
                    "text": chunk.text,
                    "embedding": chunk.embedding,
                },
                ensure_ascii=False,
            )
        )
    return "\\n".join(lines)


def _split_sections(markdown: str) -> list[str]:
    headings = list(HEADING_SPLIT_RE.finditer(markdown))
    if not headings:
        return [markdown]

    sections: list[str] = []
    start = 0
    for heading in headings:
        if heading.start() > start:
            sections.append(markdown[start:heading.start()])
        start = heading.start()

    sections.append(markdown[start:])
    return sections
