from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID as PyUUID
from uuid import uuid4

from sqlalchemy import UUID as SA_UUID
from sqlalchemy import CheckConstraint, Computed, ForeignKey, Index, Text, func
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from yn.shared.database import Base

if TYPE_CHECKING:
    from yn.modules.tracks.model import Track


class Lyrics(Base):
    __tablename__ = "lyrics"

    __table_args__ = (
        CheckConstraint(
            "(is_instrumental AND text IS NULL AND lang IS NULL) OR "
            "(NOT is_instrumental AND text IS NOT NULL AND length(btrim(text)) > 0)",
            name="ck_lyrics_content",
        ),
        Index("ix_lyrics_search_vector", "search_vector", postgresql_using="gin"),
    )

    id: Mapped[PyUUID] = mapped_column(
        SA_UUID(as_uuid=True), primary_key=True, default=uuid4
    )
    track_id: Mapped[PyUUID] = mapped_column(
        SA_UUID(as_uuid=True),
        ForeignKey("tracks.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    lang: Mapped[str | None] = mapped_column(nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_instrumental: Mapped[bool] = mapped_column(
        nullable=False, default=True, server_default="true"
    )
    search_vector: Mapped[TSVECTOR] = mapped_column(
        TSVECTOR,
        Computed(
            "to_tsvector('english', coalesce(text, '')) || "
            "to_tsvector('russian', coalesce(text, ''))",
            persisted=True,
        ),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        nullable=False, server_default=func.now(), onupdate=func.now()
    )

    track: Mapped["Track"] = relationship("Track", back_populates="lyrics")
