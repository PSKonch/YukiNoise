from uuid import UUID

from yn.modules.lyrics.dto import LyricsDTO
from yn.modules.lyrics.errors import (
    InvalidLyricsError,
    LyricsConflictError,
    LyricsNotFoundError,
)
from yn.modules.tracks.errors import TrackNotFoundError
from yn.shared.unit_of_work import UnitOfWork


class LyricsService:
    def __init__(self, uow: UnitOfWork):
        self.uow = uow

    async def get_lyrics_by_id(self, lyrics_id: UUID) -> LyricsDTO:
        lyrics = await self.uow.lyrics.get_lyrics_by_id(lyrics_id)
        if lyrics is None:
            raise LyricsNotFoundError
        return LyricsDTO.from_orm(lyrics)

    async def get_lyrics_by_track_id(self, track_id: UUID) -> LyricsDTO:
        lyrics = await self.uow.lyrics.get_lyrics_by_track_id(track_id)
        if lyrics is None:
            raise LyricsNotFoundError
        return LyricsDTO.from_orm(lyrics)

    async def get_owned_lyrics_by_track_id(
        self, track_id: UUID, artist_id: UUID
    ) -> LyricsDTO:
        lyrics = await self.uow.lyrics.get_lyrics_by_track_id_for_artist(
            track_id, artist_id
        )
        if lyrics is None:
            raise LyricsNotFoundError
        return LyricsDTO.from_orm(lyrics)

    async def full_text_search_lyrics(
        self, query: str, *, limit: int, offset: int
    ) -> list[LyricsDTO]:
        lyrics = await self.uow.lyrics.full_text_search_lyrics(
            query, limit=limit, offset=offset
        )
        return [LyricsDTO.from_orm(item) for item in lyrics]

    async def create_lyrics(
        self,
        *,
        track_id: UUID,
        artist_id: UUID,
        lang: str | None = None,
        text: str | None = None,
        is_instrumental: bool = True,
    ) -> LyricsDTO:
        track = await self.uow.tracks.get_track_by_id_for_artist(track_id, artist_id)
        if track is None:
            raise TrackNotFoundError
        text, lang = self._normalize_content(text, lang, is_instrumental)
        lyrics = await self.uow.lyrics.create(
            track_id=track_id, lang=lang, text=text, is_instrumental=is_instrumental
        )
        if lyrics is None:
            raise LyricsConflictError
        await self.uow.commit()
        return LyricsDTO.from_orm(lyrics)

    async def update_lyrics(
        self,
        *,
        lyrics_id: UUID,
        artist_id: UUID,
        lang: str | None = None,
        text: str | None = None,
        is_instrumental: bool = True,
    ) -> LyricsDTO:
        text, lang = self._normalize_content(text, lang, is_instrumental)
        lyrics = await self.uow.lyrics.update(
            lyrics_id=lyrics_id,
            artist_id=artist_id,
            lang=lang,
            text=text,
            is_instrumental=is_instrumental,
        )
        if lyrics is None:
            raise LyricsNotFoundError
        await self.uow.commit()
        return LyricsDTO.from_orm(lyrics)

    async def delete_lyrics(self, *, lyrics_id: UUID, artist_id: UUID) -> None:
        if not await self.uow.lyrics.hard_delete(
            lyrics_id=lyrics_id, artist_id=artist_id
        ):
            raise LyricsNotFoundError
        await self.uow.commit()

    @staticmethod
    def _normalize_content(
        text: str | None, lang: str | None, is_instrumental: bool
    ) -> tuple[str | None, str | None]:
        if text is not None:
            text = text.strip()
        if is_instrumental:
            if text is not None or lang is not None:
                raise InvalidLyricsError
        elif not text:
            raise InvalidLyricsError
        return text, lang.lower() if lang is not None else None
