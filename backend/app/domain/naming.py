"""Names derived from a task id (SPEC §2.5, §2.6)."""

from __future__ import annotations

import re
import uuid

SHORT_ID_LENGTH = 8
SANDBOX_NAME_MAX = 50
_DNS_LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")


def short_id(task_id: uuid.UUID) -> str:
    return task_id.hex[:SHORT_ID_LENGTH]


def branch_name(task_id: uuid.UUID) -> str:
    """`agent/task-<short id>`, fixed at task creation."""
    return f"agent/task-{short_id(task_id)}"


def sandbox_name(task_id: uuid.UUID, attempt: int) -> str:
    """`t-<short id>-<attempt>`: DNS-compatible, at most 50 characters."""
    if attempt < 1:
        raise ValueError("attempt starts at 1")
    name = f"t-{short_id(task_id)}-{attempt}"
    if len(name) > SANDBOX_NAME_MAX or not is_dns_label(name):
        raise ValueError(f"invalid sandbox name {name!r}")
    return name


def is_dns_label(value: str) -> bool:
    return len(value) <= 63 and bool(_DNS_LABEL.match(value))
