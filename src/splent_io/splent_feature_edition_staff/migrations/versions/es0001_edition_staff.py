"""Edition staff: the edition_staff table and the author of an event.

Owns ``edition_staff`` and refines the events feature's ``event`` table with a
nullable ``created_by`` column (ON DELETE SET NULL). The column is added by
hand because it lives on another feature's table.

Revision ID: es0001_edition_staff
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "es0001_edition_staff"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "edition_staff",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("edition_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["edition_id"], ["edition.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "edition_id", name="uq_edition_staff_user_edition"
        ),
    )
    op.create_index("ix_edition_staff_user_id", "edition_staff", ["user_id"])
    op.create_index("ix_edition_staff_edition_id", "edition_staff", ["edition_id"])

    op.add_column("event", sa.Column("created_by", sa.Integer(), nullable=True))
    op.create_index("ix_event_created_by", "event", ["created_by"])
    op.create_foreign_key(
        "fk_event_created_by_user",
        "event",
        "user",
        ["created_by"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade():
    op.drop_constraint("fk_event_created_by_user", "event", type_="foreignkey")
    op.drop_index("ix_event_created_by", table_name="event")
    op.drop_column("event", "created_by")
    op.drop_index("ix_edition_staff_edition_id", table_name="edition_staff")
    op.drop_index("ix_edition_staff_user_id", table_name="edition_staff")
    op.drop_table("edition_staff")
