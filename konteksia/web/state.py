from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final
from uuid import uuid4

from konteksia.core.models import ExtractionResult


TTL_MINUTES: Final[int] = 30


@dataclass(frozen=True)
class StoredResult:
    id: str
    created_at: datetime
    result: ExtractionResult


_RESULTS: dict[str, StoredResult] = {}


def save_result(result: ExtractionResult) -> str:
    cleanup_expired()
    result_id = uuid4().hex
    _RESULTS[result_id] = StoredResult(id=result_id, created_at=datetime.now(UTC), result=result)
    return result_id


def get_result(result_id: str) -> ExtractionResult | None:
    cleanup_expired()
    stored = _RESULTS.get(result_id)
    if stored is None:
        return None
    return stored.result


def cleanup_expired() -> None:
    now = datetime.now(UTC)
    to_delete = [
        key for key, stored in _RESULTS.items() if now - stored.created_at > timedelta(minutes=TTL_MINUTES)
    ]
    for key in to_delete:
        del _RESULTS[key]
