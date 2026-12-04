"""Gbox email folder/star/attachment fields and chat_messages table

Revision ID: 0002_gbox_email_fields
Revises: 0001_initial_schema
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_gbox_email_fields"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

json_variant = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.add_column(
        "emails",
        sa.Column("attachments", json_variant, nullable=False, server_default="[]"),
    )
    op.add_column(
        "emails",
        sa.Column("is_starred", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "emails",
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "emails",
        sa.Column("is_trashed", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "emails",
        sa.Column("folder", sa.String(length=32), nullable=False, server_default="inbox"),
    )
    op.create_index("ix_emails_folder", "emails", ["folder"])

    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("referenced_email_ids", json_variant, nullable=False),
        sa.Column("agent_trace", json_variant, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_chat_messages_user_id", "chat_messages", ["user_id"])
    op.create_index("ix_chat_messages_session_id", "chat_messages", ["session_id"])
    op.create_index("ix_chat_messages_created_at", "chat_messages", ["created_at"])


def downgrade() -> None:
    op.drop_table("chat_messages")
    op.drop_index("ix_emails_folder", table_name="emails")
    op.drop_column("emails", "folder")
    op.drop_column("emails", "is_trashed")
    op.drop_column("emails", "is_archived")
    op.drop_column("emails", "is_starred")
    op.drop_column("emails", "attachments")
