from __future__ import annotations

import re

CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
CONTROL_CHAR_RUN_RE = re.compile(r"[\x00-\x1f\x7f]+")


def normalize_config_label(value: str, *, field_name: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field_name} cannot be empty")
    if CONTROL_CHAR_RE.search(normalized):
        raise ValueError(f"{field_name} cannot contain control characters")
    return normalized


def config_comment(value: str) -> str:
    return CONTROL_CHAR_RUN_RE.sub(" ", value).strip()
