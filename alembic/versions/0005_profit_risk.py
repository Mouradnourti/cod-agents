"""shipping fields + product costs, business_settings, ad_spend, blocked_phones, message_templates

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("courier", sa.String(80), nullable=True))
    op.add_column("orders", sa.Column("tracking_number", sa.String(120), nullable=True))
    op.add_column("orders", sa.Column("shipping_cost", sa.Numeric(12, 2), nullable=True))
    op.add_column("orders", sa.Column("shipped_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("orders", sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("orders", sa.Column("returned_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("products", sa.Column("shipping_cost", sa.Numeric(12, 2), nullable=True))
    op.add_column("products", sa.Column("return_cost", sa.Numeric(12, 2), nullable=True))

    op.create_table(
        "business_settings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("data", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "ad_spend",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("date", sa.Date, nullable=False),
        sa.Column("product_id", UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("platform", sa.String(16), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(8), nullable=True),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("date", "product_id", "platform", name="uq_ad_spend_date_product_platform"),
        sa.CheckConstraint("amount >= 0", name="ck_ad_spend_amount_nonneg"),
    )
    op.create_index("ix_ad_spend_product_id", "ad_spend", ["product_id"])
    op.create_table(
        "blocked_phones",
        sa.Column("phone_key", sa.String(20), primary_key=True),
        sa.Column("reason", sa.Text, nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "message_templates",
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("language", sa.String(24), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("kind", "language"),
    )


def downgrade() -> None:
    op.drop_table("message_templates")
    op.drop_table("blocked_phones")
    op.drop_index("ix_ad_spend_product_id", table_name="ad_spend")
    op.drop_table("ad_spend")
    op.drop_table("business_settings")
    op.drop_column("products", "return_cost")
    op.drop_column("products", "shipping_cost")
    for c in ("returned_at", "delivered_at", "shipped_at", "shipping_cost", "tracking_number", "courier"):
        op.drop_column("orders", c)
