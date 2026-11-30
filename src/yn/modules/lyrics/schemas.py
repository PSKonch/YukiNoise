from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LyricsBase(BaseModel):
    lang: str | None = Field(
        default=None, max_length=35, pattern=r"^[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*$"
    )
    text: str | None = Field(default=None, min_length=1, max_length=100000)
    is_instrumental: bool = True


class LyricsCreate(LyricsBase):
    pass


class LyricsUpdate(LyricsBase):
    """Replace the complete lyrics content, including the instrumental flag."""


class LyricsRead(LyricsBase):
    id: UUID
    track_id: UUID
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
