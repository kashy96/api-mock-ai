"""Disk cache for AI-generated seed data, so the LLM is called once per spec."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from api_mock_ai.config import MockConfig

CACHE_FORMAT = 1


def cache_key(spec: dict[str, Any], config: MockConfig) -> str:
    """Hash of everything that changes the generated data."""
    payload = json.dumps(
        {
            "format": CACHE_FORMAT,
            "spec": spec,
            "count": config.count,
            "seed": config.seed,
            "locale": config.locale,
            "model": config.model,
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def cache_path(spec: dict[str, Any], config: MockConfig) -> Path:
    return Path(config.cache_dir) / f"seed-{cache_key(spec, config)}.json"


def load_cached(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def save_cached(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
