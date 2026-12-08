"""Enterprise platform: one flexible table for connectors, tools, knowledge bases, flags, providers,
prompt versions, notifications, audit events, workspaces and the other platform resources.

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "platform_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("name", sa.String(200), nullable=False, server_default=""),
        sa.Column("workspace", sa.String(64), nullable=False, server_default="default"),
        sa.Column("data_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_by", sa.String(80), nullable=False, server_default="owner"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_platform_items_kind", "platform_items", ["kind"])
    op.create_index("ix_platform_items_kind_name", "platform_items", ["kind", "name"])


def downgrade() -> None:
    op.drop_index("ix_platform_items_kind_name", table_name="platform_items")
    op.drop_index("ix_platform_items_kind", table_name="platform_items")
    op.drop_table("platform_items")
