"""agent_runs.review_status / review (human review of WhatsApp replies)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-11
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("review_status", sa.String(16), nullable=True))
    op.add_column("agent_runs", sa.Column("review", JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column("agent_runs", "review")
    op.drop_column("agent_runs", "review_status")
