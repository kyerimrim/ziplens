"""법령 테이블 만들기

Revision ID: 20261228_law
Revises:
Create Date: 2026-12-28

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "20261228_law"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "laws",
        sa.Column("law_name", sa.Text(), primary_key=True),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("collected_at", sa.Date(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("article_count", sa.Integer(), nullable=False),
    )
    op.create_table(
        "law_articles",
        sa.Column(
            "law_name", sa.Text(), sa.ForeignKey("laws.law_name"), primary_key=True
        ),
        sa.Column("article_no", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("branch_no", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(), nullable=False),
        sa.Column("model_id", sa.Text(), nullable=False),
        sa.Column("dimension", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("law_articles")
    op.drop_table("laws")
