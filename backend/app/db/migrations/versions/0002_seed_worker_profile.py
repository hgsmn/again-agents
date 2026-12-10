"""seed the global worker agent profile

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-10

"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

agent_profiles = sa.table(
    "agent_profiles",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("role", sa.Text()),
    sa.column("name", sa.Text()),
    sa.column("image", sa.Text()),
    sa.column("command", postgresql.ARRAY(sa.Text())),
    sa.column("policy_template", sa.Text()),
    sa.column("model", sa.Text()),
    sa.column("mcp_profile", sa.Text()),
    sa.column("timeout_minutes", sa.Integer()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)


def upgrade() -> None:
    now = datetime.now(UTC)
    op.bulk_insert(
        agent_profiles,
        [
            {
                "id": uuid.uuid4(),
                "project_id": None,
                "role": "worker",
                "name": "Worker",
                "image": "agents-platform/agent:dev",
                "command": ["/opt/agent/run.sh"],
                "policy_template": "worker.yaml.j2",
                "model": "default",
                "mcp_profile": None,
                "timeout_minutes": 60,
                "created_at": now,
                "updated_at": now,
            }
        ],
    )


def downgrade() -> None:
    op.execute("DELETE FROM agent_profiles WHERE project_id IS NULL AND role = 'worker'")
