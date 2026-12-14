"""Shared environment loading, so every entry point resolves settings the same way."""

from __future__ import annotations

import os
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_LOCAL_DATA = Path("D:/argus-data/contract-nli/extracted/contract-nli")


def load_dotenv(path: Path | None = None) -> None:
    """Load `.env` without overriding variables that are already set."""
    target = path or _REPO_ROOT / ".env"
    if not target.exists():
        return
    for line in target.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if value.strip():
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def contract_nli_dir() -> Path:
    """Return the dataset directory: CONTRACTNLI_DATA_DIR, else `data/contract-nli` in the repo."""
    configured = os.environ.get("CONTRACTNLI_DATA_DIR", "").strip()
    if configured:
        return Path(configured)
    bundled = _REPO_ROOT / "data" / "contract-nli"
    return bundled if bundled.exists() or not _LOCAL_DATA.exists() else _LOCAL_DATA
