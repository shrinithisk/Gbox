"""Add html_body column to emails table for rich email rendering

Revision ID: 0003_email_html_body
Revises: 0002_gbox_email_fields
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_email_html_body"
down_revision: Union[str, Sequence[str], None] = "0002_gbox_email_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("emails", sa.Column("html_body", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("emails", "html_body")
