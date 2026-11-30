"""Add track lyrics and bilingual full-text search.

Revision ID: c8d3e6f0a912
Revises: b7e2a4c6d801
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c8d3e6f0a912"
down_revision: str = "b7e2a4c6d801"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "lyrics",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("track_id", sa.UUID(), nullable=False),
        sa.Column("lang", sa.String(), nullable=True),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column(
            "is_instrumental", sa.Boolean(), server_default="true", nullable=False
        ),
        sa.Column(
            "search_vector",
            postgresql.TSVECTOR(),
            sa.Computed(
                "to_tsvector('english', coalesce(text, '')) || "
                "to_tsvector('russian', coalesce(text, ''))",
                persisted=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "(is_instrumental AND text IS NULL AND lang IS NULL) OR "
            "(NOT is_instrumental AND text IS NOT NULL AND length(btrim(text)) > 0)",
            name="ck_lyrics_content",
        ),
        sa.ForeignKeyConstraint(["track_id"], ["tracks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("track_id"),
    )
    op.create_index(
        "ix_lyrics_search_vector", "lyrics", ["search_vector"], postgresql_using="gin"
    )


def downgrade() -> None:
    op.drop_index("ix_lyrics_search_vector", table_name="lyrics")
    op.drop_table("lyrics")
