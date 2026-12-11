"""products, orders; agent_runs.product_id / order_id

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-11
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "products",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("niche", sa.String(200), nullable=True),
        sa.Column("stage", sa.String(16), nullable=False, server_default="idea"),
        sa.Column("target_markets", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("selling_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("cost_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("currency", sa.String(8), nullable=False),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("position", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "orders",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("external_id", sa.String(100), nullable=False, unique=True),
        sa.Column("product_id", UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("customer_name", sa.String(200), nullable=False),
        sa.Column("phone", sa.String(40), nullable=False),
        sa.Column("quantity", sa.Integer, nullable=False, server_default="1"),
        sa.Column("total_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False),
        sa.Column("city", sa.String(120), nullable=False),
        sa.Column("address", sa.Text, nullable=True),
        sa.Column("language", sa.String(24), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="new"),
        sa.Column("contact_attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_contact_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("conversation", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("last_run_id", UUID(as_uuid=True), nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("ordered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_orders_product_id", "orders", ["product_id"])
    op.create_index("ix_orders_status_created_at", "orders", ["status", "created_at"])
    op.add_column("agent_runs", sa.Column("product_id", UUID(as_uuid=True), nullable=True))
    op.add_column("agent_runs", sa.Column("order_id", UUID(as_uuid=True), nullable=True))
    op.create_index("ix_agent_runs_product_id", "agent_runs", ["product_id"])
    op.create_index("ix_agent_runs_order_id", "agent_runs", ["order_id"])


def downgrade() -> None:
    op.drop_index("ix_agent_runs_order_id", table_name="agent_runs")
    op.drop_index("ix_agent_runs_product_id", table_name="agent_runs")
    op.drop_column("agent_runs", "order_id")
    op.drop_column("agent_runs", "product_id")
    op.drop_index("ix_orders_status_created_at", table_name="orders")
    op.drop_index("ix_orders_product_id", table_name="orders")
    op.drop_table("orders")
    op.drop_table("products")
