"""Authenticated user."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field


def normalize_group(group: str) -> str:
    """`/equipe-a` and `equipe-a` are equivalent (SPEC §3.1)."""
    return group.strip().lstrip("/")


def normalize_groups(groups: Iterable[str]) -> frozenset[str]:
    return frozenset(g for g in (normalize_group(x) for x in groups) if g)


@dataclass(frozen=True)
class CurrentUser:
    sub: str
    name: str
    groups: frozenset[str] = field(default_factory=frozenset)
    is_platform_admin: bool = False

    def in_group(self, group: str) -> bool:
        return normalize_group(group) in self.groups
