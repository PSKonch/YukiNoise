from typing import Sequence
from uuid import UUID

from sqlalchemy import Select, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from yn.modules.artists.model import Artist
from yn.modules.lyrics.model import Lyrics
from yn.modules.releases.model import Release
from yn.modules.tracks.model import Track


class LyricsRepository:
    model = Lyrics

    def __init__(self, session: AsyncSession):
        self._session = session

    def _visible_lyrics(self) -> Select[tuple[Lyrics]]:
        return (
            select(self.model)
            .join(Track, Track.id == self.model.track_id)
            .join(Release, Release.id == Track.release_id)
            .join(Artist, Artist.id == Release.artist_id)
            .where(
                Track.deleted_at.is_(None),
                Release.publicly_visible_clause(),
                Artist.deleted_at.is_(None),
            )
        )

    def _owned_tracks(self, artist_id: UUID) -> Select[tuple[UUID]]:
        return (
            select(Track.id)
            .join(Release, Release.id == Track.release_id)
            .join(Artist, Artist.id == Release.artist_id)
            .where(
                Track.deleted_at.is_(None),
                Release.deleted_at.is_(None),
                Release.artist_id == artist_id,
                Artist.deleted_at.is_(None),
            )
        )

    async def get_lyrics_by_id(self, lyrics_id: UUID) -> Lyrics | None:
        result = await self._session.execute(
            self._visible_lyrics().where(self.model.id == lyrics_id)
        )
        return result.scalar_one_or_none()

    async def get_lyrics_by_track_id(self, track_id: UUID) -> Lyrics | None:
        result = await self._session.execute(
            self._visible_lyrics().where(self.model.track_id == track_id)
        )
        return result.scalar_one_or_none()

    async def get_lyrics_by_track_id_for_artist(
        self, track_id: UUID, artist_id: UUID
    ) -> Lyrics | None:
        result = await self._session.execute(
            select(self.model).where(
                self.model.track_id == track_id,
                self.model.track_id.in_(self._owned_tracks(artist_id)),
            )
        )
        return result.scalar_one_or_none()

    async def full_text_search_lyrics(
        self, search: str, *, limit: int, offset: int
    ) -> Sequence[Lyrics]:
        query_en = func.websearch_to_tsquery("english", search)
        query_ru = func.websearch_to_tsquery("russian", search)
        rank = func.ts_rank_cd(self.model.search_vector, query_en) + func.ts_rank_cd(
            self.model.search_vector, query_ru
        )
        stmt = (
            self._visible_lyrics()
            .where(
                self.model.is_instrumental.is_(False),
                or_(
                    self.model.search_vector.op("@@")(query_en),
                    self.model.search_vector.op("@@")(query_ru),
                ),
            )
            .order_by(rank.desc(), self.model.id.asc())
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return result.scalars().all()

    async def create(
        self,
        *,
        track_id: UUID,
        lang: str | None,
        text: str | None,
        is_instrumental: bool,
    ) -> Lyrics | None:
        stmt = (
            insert(self.model)
            .values(
                track_id=track_id, lang=lang, text=text, is_instrumental=is_instrumental
            )
            .on_conflict_do_nothing(index_elements=[self.model.track_id])
            .returning(self.model)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def update(
        self,
        *,
        lyrics_id: UUID,
        artist_id: UUID,
        lang: str | None,
        text: str | None,
        is_instrumental: bool,
    ) -> Lyrics | None:
        stmt = (
            update(self.model)
            .where(
                self.model.id == lyrics_id,
                self.model.track_id.in_(self._owned_tracks(artist_id)),
            )
            .values(lang=lang, text=text, is_instrumental=is_instrumental)
            .returning(self.model)
            .execution_options(synchronize_session=False, populate_existing=True)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def hard_delete(self, *, lyrics_id: UUID, artist_id: UUID) -> bool:
        stmt = (
            delete(self.model)
            .where(
                self.model.id == lyrics_id,
                self.model.track_id.in_(self._owned_tracks(artist_id)),
            )
            .returning(self.model.id)
            .execution_options(synchronize_session=False)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none() is not None
