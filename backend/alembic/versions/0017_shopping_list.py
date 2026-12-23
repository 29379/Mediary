"""the SHOPPING LIST (stage 32): shops, shopping items, price offers

New tables only. Money is integer minor units (grosze / cents) of one currency. A shopping
item points at a want line (SET NULL when the line goes) or a hardware PLATFORM (no cascade:
the PLATFORM delete rule refuses), never both (`ck_shopping_items_one_target`). Down drops the
three tables and their data.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-23 15:15:56.842503
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "shops",
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("budget", sa.Integer(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shops")),
        sa.UniqueConstraint("name", name=op.f("uq_shops_name")),
    )
    op.create_table(
        "shopping_items",
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("want_line_id", sa.Uuid(), nullable=True),
        sa.Column("platform_id", sa.Uuid(), nullable=True),
        sa.Column("source_key", sa.String(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "want_line_id IS NULL OR platform_id IS NULL", name=op.f("ck_shopping_items_one_target")
        ),
        sa.ForeignKeyConstraint(
            ["platform_id"], ["platforms.id"], name=op.f("fk_shopping_items_platform_id_platforms")
        ),
        sa.ForeignKeyConstraint(
            ["want_line_id"],
            ["want_lines.id"],
            name=op.f("fk_shopping_items_want_line_id_want_lines"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shopping_items")),
        sa.UniqueConstraint("platform_id", name=op.f("uq_shopping_items_platform_id")),
        sa.UniqueConstraint("source_key", name=op.f("uq_shopping_items_source_key")),
        sa.UniqueConstraint("want_line_id", name=op.f("uq_shopping_items_want_line_id")),
    )
    op.create_table(
        "price_offers",
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("buy", sa.Boolean(), server_default=sa.text("0"), nullable=False),
        sa.Column("source_key", sa.String(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("price >= 0", name=op.f("ck_price_offers_price_not_negative")),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["shopping_items.id"],
            name=op.f("fk_price_offers_item_id_shopping_items"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["shop_id"],
            ["shops.id"],
            name=op.f("fk_price_offers_shop_id_shops"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_price_offers")),
        sa.UniqueConstraint("source_key", name=op.f("uq_price_offers_source_key")),
    )
    with op.batch_alter_table("price_offers", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_price_offers_item_id"), ["item_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_price_offers_shop_id"), ["shop_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("price_offers", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_price_offers_shop_id"))
        batch_op.drop_index(batch_op.f("ix_price_offers_item_id"))

    op.drop_table("price_offers")
    op.drop_table("shopping_items")
    op.drop_table("shops")
