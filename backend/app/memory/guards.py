"""Guards applied to every memory write, agent or human (SPEC §10.5)."""

from __future__ import annotations

import re
from collections.abc import Iterable

TITLE_MAX = 200
CONTENT_MAX = 8000
TAGS_MAX = 10
_TAG = re.compile(r"[a-z0-9-]{1,30}")

# Each pattern targets one credential family; names are reported, never the matched text.
SECRET_PATTERNS: dict[str, re.Pattern[str]] = {
    "private_key": re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"),
    "github_token": re.compile(r"\b(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{20,}"),
    "github_pat": re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    "sk_key": re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{21,}"),
    "aws_access_key": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "jwt": re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
    # Long hex/base64 value right after a credential word and a separator: `api_key=…`,
    # `token: "…"`, `password …`. The word must end there (`token/refresh`, `key_rotation` do not
    # match) and the value must contain a digit (paths and slugs rarely do). No nested
    # quantifiers on whitespace: linear time on any input.
    "keyword_value": re.compile(
        r"(?i)(?<![A-Za-z0-9])(?:[A-Za-z0-9]*[_-])?(?:key|token|secret|password|passwd)[\"']?"
        r"(?:\s*(?:[:=]|=>)|\s)\s*[\"']?"
        r"(?=[A-Za-z0-9+/_=-]*\d)(?P<value>[A-Fa-f0-9]{41,}|[A-Za-z0-9+/_-]{41,}={0,2})"
        r"(?![A-Za-z0-9+/_=-])"
    ),
}


class MemoryGuardError(ValueError):
    """A write was refused. `code` is the API/MCP error code (`secret_detected`, ...)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def find_secret(*texts: str) -> str | None:
    """Name of the first secret pattern found in `texts`, or None."""
    for text in texts:
        for name, pattern in SECRET_PATTERNS.items():
            if pattern.search(text):
                return name
    return None


def check_no_secret(*texts: str) -> None:
    name = find_secret(*texts)
    if name is not None:
        raise MemoryGuardError(
            "secret_detected", f"the entry looks like it contains a secret ({name})"
        )


def check_entry(title: str, content: str, tags: Iterable[str]) -> list[str]:
    """Validate sizes, tag format and secrets; returns the tags (deduplicated, order kept)."""
    title = title.strip()
    if not title or len(title) > TITLE_MAX:
        raise MemoryGuardError("validation_error", f"title must be 1 to {TITLE_MAX} characters")
    if len(content) > CONTENT_MAX:
        raise MemoryGuardError(
            "validation_error", f"content must be at most {CONTENT_MAX} characters"
        )
    if "\x00" in title or "\x00" in content:
        raise MemoryGuardError("validation_error", "NUL characters are not allowed")
    unique = list(dict.fromkeys(tags))
    # Secrets first: later messages must never echo a value that could be one.
    check_no_secret(title, content, *unique)
    if len(unique) > TAGS_MAX:
        raise MemoryGuardError("validation_error", f"at most {TAGS_MAX} tags")
    for index, tag in enumerate(unique):
        if not _TAG.fullmatch(tag):
            raise MemoryGuardError(
                "validation_error", f"invalid tag at index {index} (expected [a-z0-9-]{{1,30}})"
            )
    return unique


def check_rate(writes_in_run: int, limit: int) -> None:
    """At most `limit` agent writes per run (`MEMORY_RATE_LIMIT_PER_RUN`)."""
    if writes_in_run >= limit:
        raise MemoryGuardError(
            "rate_limited", f"at most {limit} memory writes per run, limit reached"
        )
