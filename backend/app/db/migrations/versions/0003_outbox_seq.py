"""github_outbox.seq: insertion order of outbox rows

Rows of a task must reach GitHub in the order they were written; `created_at` comes from the
clock of the writing replica, an identity column does not depend on it.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "github_outbox",
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
    )
    op.create_index("ix_github_outbox_task_id_seq", "github_outbox", ["task_id", "seq"])


def downgrade() -> None:
    op.drop_index("ix_github_outbox_task_id_seq", table_name="github_outbox")
    op.drop_column("github_outbox", "seq")
