"""add url rule support

Revision ID: 27b8f7c1c0d3
Revises: 149a87c34ade
Create Date: 2026-03-27 18:55:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "27b8f7c1c0d3"
down_revision: Union[str, None] = "149a87c34ade"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


whitelist_rule_enum = sa.Enum("HOST", "URL_PREFIX", name="whitelistruletype")


def _deduplicate_for_host_unique(table_name: str, owner_column: str) -> None:
    op.execute(
        sa.text(
            f"""
            DELETE FROM {table_name}
            WHERE id NOT IN (
                SELECT MIN(id)
                FROM {table_name}
                GROUP BY {owner_column}, normalized_host
            )
            """
        )
    )


def upgrade() -> None:
    with op.batch_alter_table("classroom_whitelist_entries", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("rule_type", whitelist_rule_enum, nullable=False, server_default="HOST"))
        batch_op.add_column(sa.Column("normalized_target", sa.String(length=1024), nullable=True))
        batch_op.alter_column(
            "raw_value",
            existing_type=sa.String(length=255),
            type_=sa.String(length=1024),
            existing_nullable=False,
        )
    op.execute(
        sa.text(
            "UPDATE classroom_whitelist_entries SET normalized_target = normalized_host WHERE normalized_target IS NULL"
        )
    )
    with op.batch_alter_table("classroom_whitelist_entries", recreate="always") as batch_op:
        batch_op.alter_column("normalized_target", existing_type=sa.String(length=1024), nullable=False)
        batch_op.drop_constraint("uq_classroom_host", type_="unique")
        batch_op.create_unique_constraint("uq_classroom_target", ["classroom_id", "normalized_target"])

    with op.batch_alter_table("whitelist_template_entries", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("rule_type", whitelist_rule_enum, nullable=False, server_default="HOST"))
        batch_op.add_column(sa.Column("normalized_target", sa.String(length=1024), nullable=True))
        batch_op.alter_column(
            "raw_value",
            existing_type=sa.String(length=255),
            type_=sa.String(length=1024),
            existing_nullable=False,
        )
    op.execute(
        sa.text(
            "UPDATE whitelist_template_entries SET normalized_target = normalized_host WHERE normalized_target IS NULL"
        )
    )
    with op.batch_alter_table("whitelist_template_entries", recreate="always") as batch_op:
        batch_op.alter_column("normalized_target", existing_type=sa.String(length=1024), nullable=False)
        batch_op.drop_constraint("uq_template_host", type_="unique")
        batch_op.create_unique_constraint("uq_template_target", ["template_id", "normalized_target"])


def downgrade() -> None:
    _deduplicate_for_host_unique("classroom_whitelist_entries", "classroom_id")
    with op.batch_alter_table("classroom_whitelist_entries", recreate="always") as batch_op:
        batch_op.drop_constraint("uq_classroom_target", type_="unique")
        batch_op.create_unique_constraint("uq_classroom_host", ["classroom_id", "normalized_host"])
        batch_op.drop_column("normalized_target")
        batch_op.drop_column("rule_type")
        batch_op.alter_column(
            "raw_value",
            existing_type=sa.String(length=1024),
            type_=sa.String(length=255),
            existing_nullable=False,
        )

    _deduplicate_for_host_unique("whitelist_template_entries", "template_id")
    with op.batch_alter_table("whitelist_template_entries", recreate="always") as batch_op:
        batch_op.drop_constraint("uq_template_target", type_="unique")
        batch_op.create_unique_constraint("uq_template_host", ["template_id", "normalized_host"])
        batch_op.drop_column("normalized_target")
        batch_op.drop_column("rule_type")
        batch_op.alter_column(
            "raw_value",
            existing_type=sa.String(length=1024),
            type_=sa.String(length=255),
            existing_nullable=False,
        )
