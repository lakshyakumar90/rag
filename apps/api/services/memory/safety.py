"""Secret detection, text normalization, and token helpers for memory."""

from __future__ import annotations

import hashlib
import re

_SECRET_RE = re.compile(
    r"(?:Bearer\s+[A-Za-z0-9._\-]+|sk-[A-Za-z0-9_\-]{8,}|"
    r"ghp_[A-Za-z0-9]{10,}|xoxb-[A-Za-z0-9\-]{10,}|"
    r"password\s*[:=]\s*\S+)",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"[a-z0-9_-]{3,}")


def token_set(text: str) -> set[str]:
    """Return normalized lexical tokens for similarity scoring."""
    return {t for t in _TOKEN_RE.findall(text.lower())}


def content_hash(text: str) -> str:
    """Return deterministic SHA-256 hash of whitespace-normalized text."""
    norm = " ".join(text.strip().lower().split())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def contains_secret(text: str) -> bool:
    """Return True if ``text`` appears to contain an API key, token, or password."""
    return bool(_SECRET_RE.search(text))
