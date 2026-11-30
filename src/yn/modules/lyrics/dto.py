from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from yn.modules.lyrics.model import Lyrics


@dataclass
class LyricsDTO:
    id: UUID
    track_id: UUID
    lang: str | None
    text: str | None
    is_instrumental: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_orm(cls, lyrics: "Lyrics") -> "LyricsDTO":
        return cls(
            id=lyrics.id,
            track_id=lyrics.track_id,
            lang=lyrics.lang,
            text=lyrics.text,
            is_instrumental=lyrics.is_instrumental,
            created_at=lyrics.created_at,
            updated_at=lyrics.updated_at,
        )
