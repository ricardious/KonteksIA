from __future__ import annotations

import hashlib
import pickle
from pathlib import Path

from .models import ExtractionResult


CACHE_DIRNAME = ".konteksia_cache"


def build_cache_key(pdf_bytes: bytes, suffix: str) -> str:
    hasher = hashlib.sha256()
    hasher.update(pdf_bytes)
    hasher.update(suffix.encode("utf-8"))
    return hasher.hexdigest()


def load_cached_result(cache_root: Path, cache_key: str) -> ExtractionResult | None:
    cache_file = _cache_file(cache_root, cache_key)
    if not cache_file.exists():
        return None

    try:
        payload = pickle.loads(cache_file.read_bytes())
    except Exception:
        return None

    if isinstance(payload, ExtractionResult):
        return payload
    return None


def save_cached_result(cache_root: Path, cache_key: str, result: ExtractionResult) -> None:
    cache_root.mkdir(parents=True, exist_ok=True)
    cache_file = _cache_file(cache_root, cache_key)
    cache_file.write_bytes(pickle.dumps(result))


def _cache_file(cache_root: Path, cache_key: str) -> Path:
    return cache_root / f"{cache_key}.pkl"
