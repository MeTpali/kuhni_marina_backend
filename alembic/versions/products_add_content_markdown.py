"""products: add optional content_markdown

Revision ID: products_content_markdown
Revises: background_images_table
Create Date: 2026-06-07

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "products_content_markdown"
down_revision: Union[str, None] = "background_images_table"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("products", sa.Column("content_markdown", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("products", "content_markdown")
