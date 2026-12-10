"""Rendering of the prompt sent to the agent (SPEC §6.3, §10.3)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

import jinja2
from pydantic import BaseModel, Field

_TEMPLATES = Path(__file__).parent

# Delimiters used by the template: user-provided text must not be able to close them.
_DELIMITERS = re.compile(r"<(\s*/?\s*)(task-title|task-description|feedback|project-memory)", re.I)
_LOOKALIKE = chr(0x2039)  # single left-pointing angle quotation mark


class PromptMemoryEntry(BaseModel):
    id: str
    kind: str
    title: str
    status: Literal["approved"] = "approved"  # SPEC §10.3: never inject proposed entries


class TaskPromptContext(BaseModel):
    task_id: str
    number: int
    title: str
    description: str = ""
    repo_full_name: str
    branch_name: str
    default_branch: str
    issue_number: int | None = None
    feedback: str | None = None
    memory: Sequence[PromptMemoryEntry] = Field(default_factory=list)  # approved entries only
    mcp_enabled: bool = False


def neutralize(text: str) -> str:
    """Defuse the prompt's own delimiters in untrusted text (`<` becomes U+2039)."""
    return _DELIMITERS.sub(lambda m: _LOOKALIKE + m.group(1) + m.group(2), text)


def one_line(text: str) -> str:
    return neutralize(" ".join(text.split()))


def _environment() -> jinja2.Environment:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(_TEMPLATES),
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        autoescape=False,  # noqa: S701 - Markdown prompt, not HTML
    )
    env.filters["neutralize"] = neutralize
    env.filters["one_line"] = one_line
    return env


_ENV = _environment()


def render_task_prompt(context: TaskPromptContext) -> str:
    return _ENV.get_template("task.md.j2").render(task=context)
