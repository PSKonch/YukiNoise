import asyncio
import importlib.util
import os
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, delete, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from yn.main import app  # noqa: F401 - register related models
from yn.modules.artists.model import Artist
from yn.modules.lyrics.errors import LyricsConflictError, LyricsNotFoundError
from yn.modules.lyrics.model import Lyrics
from yn.modules.lyrics.service import LyricsService
from yn.modules.releases.enums import ReleaseStatus
from yn.modules.releases.model import Release
from yn.modules.tracks.errors import TrackNotFoundError
from yn.modules.tracks.model import Track, TrackFeature
from yn.modules.users.model import User
from yn.shared.database import Base
from yn.shared.unit_of_work import UnitOfWork

TEST_DSN = os.environ.get("YUKINOISE_TEST_PG_DSN")
pytestmark = pytest.mark.skipif(
    not TEST_DSN, reason="Set YUKINOISE_TEST_PG_DSN to an isolated test database"
)


def migrate(connection: Connection, operation: str) -> None:
    path = (
        Path(__file__).resolve().parents[3]
        / "migrations/versions/c8d3e6f0a912_lyrics.py"
    )
    spec = importlib.util.spec_from_file_location("lyrics_migration", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with Operations.context(MigrationContext.configure(connection)):
        getattr(module, operation)()


def test_migration_search_permissions_visibility_and_cascades() -> None:
    async def run() -> None:
        assert TEST_DSN is not None
        engine = create_async_engine(TEST_DSN)
        try:
            async with engine.connect() as connection:
                transaction = await connection.begin()
                try:
                    for extension in ("vector", "pg_trgm"):
                        await connection.execute(
                            text(f"CREATE EXTENSION IF NOT EXISTS {extension}")
                        )
                    schema = f"lyrics_{uuid4().hex}"
                    await connection.execute(text(f"CREATE SCHEMA {schema}"))
                    await connection.execute(
                        text(f"SET LOCAL search_path TO {schema}, public")
                    )
                    await connection.run_sync(
                        lambda conn: Base.metadata.create_all(conn, checkfirst=False)
                    )
                    await connection.run_sync(lambda conn: migrate(conn, "downgrade"))
                    await connection.run_sync(lambda conn: migrate(conn, "upgrade"))
                    async with AsyncSession(
                        bind=connection,
                        expire_on_commit=False,
                        join_transaction_mode="create_savepoint",
                    ) as session:
                        users = [
                            User(
                                id=uuid4(),
                                email=f"{uuid4()}@test.example",
                                hashed_password="test",
                            )
                            for _ in range(2)
                        ]
                        session.add_all(users)
                        await session.flush()
                        owner, guest = [
                            Artist(
                                id=uuid4(),
                                user_id=user.id,
                                displayed_name=f"Artist {index}",
                            )
                            for index, user in enumerate(users)
                        ]
                        session.add_all([owner, guest])
                        await session.flush()
                        release = Release(
                            id=uuid4(),
                            artist_id=owner.id,
                            title="Winter",
                            status=ReleaseStatus.DRAFT,
                        )
                        session.add(release)
                        await session.flush()
                        track = Track(
                            id=uuid4(),
                            release_id=release.id,
                            title="Snow",
                            duration_seconds=120,
                            track_number_in_release=1,
                            path="snow.mp3",
                            genres=[],
                        )
                        session.add(track)
                        await session.flush()
                        session.add(TrackFeature(track_id=track.id, artist_id=guest.id))
                        await session.commit()
                        uow = UnitOfWork(session)
                        service = LyricsService(uow)
                        created = await service.create_lyrics(
                            track_id=track.id,
                            artist_id=owner.id,
                            lang="RU",
                            text="  Running through winter\nНад белыми снегами\n",
                            is_instrumental=False,
                        )
                        assert created.lang == "ru"
                        assert (
                            created.text == "Running through winter\nНад белыми снегами"
                        )
                        assert (
                            await service.get_owned_lyrics_by_track_id(
                                track.id, owner.id
                            )
                        ).id == created.id
                        with pytest.raises(LyricsConflictError):
                            await service.create_lyrics(
                                track_id=track.id, artist_id=owner.id
                            )
                        with pytest.raises(TrackNotFoundError):
                            await service.create_lyrics(
                                track_id=track.id, artist_id=guest.id
                            )
                        with pytest.raises(LyricsNotFoundError):
                            await service.get_owned_lyrics_by_track_id(
                                track.id, guest.id
                            )
                        with pytest.raises(LyricsNotFoundError):
                            await service.update_lyrics(
                                lyrics_id=created.id, artist_id=guest.id
                            )
                        with pytest.raises(LyricsNotFoundError):
                            await service.delete_lyrics(
                                lyrics_id=created.id, artist_id=guest.id
                            )
                        with pytest.raises(LyricsNotFoundError):
                            await service.get_lyrics_by_track_id(track.id)
                        assert not await service.full_text_search_lyrics(
                            "winter", limit=10, offset=0
                        )

                        now = datetime.now()
                        for release_status, release_date, visible in (
                            (ReleaseStatus.PUBLISHED, None, True),
                            (ReleaseStatus.SCHEDULED, now + timedelta(days=1), False),
                            (ReleaseStatus.SCHEDULED, now - timedelta(days=1), True),
                        ):
                            await session.execute(
                                update(Release)
                                .where(Release.id == release.id)
                                .values(
                                    status=release_status, release_date=release_date
                                )
                            )
                            await session.commit()
                            public = await uow.lyrics.get_lyrics_by_id(created.id)
                            assert (public is not None) is visible
                            assert (
                                await uow.lyrics.get_lyrics_by_track_id(track.id)
                                is not None
                            ) is visible
                            for query in ("run", "снег"):
                                results = await service.full_text_search_lyrics(
                                    query, limit=10, offset=0
                                )
                                assert [item.id for item in results] == (
                                    [created.id] if visible else []
                                )
                            assert (
                                await service.get_owned_lyrics_by_track_id(
                                    track.id, owner.id
                                )
                            ).id == created.id

                        replaced = await service.update_lyrics(
                            lyrics_id=created.id,
                            artist_id=owner.id,
                            text="Summer sunshine\nЛетнее солнце",
                            is_instrumental=False,
                        )
                        assert (
                            replaced.text == "Summer sunshine\nЛетнее солнце"
                            and replaced.lang is None
                        )
                        assert not await service.full_text_search_lyrics(
                            "winter", limit=10, offset=0
                        )
                        assert (
                            len(
                                await service.full_text_search_lyrics(
                                    "sunshine", limit=10, offset=0
                                )
                            )
                            == 1
                        )
                        assert not await service.full_text_search_lyrics(
                            "sunshine", limit=10, offset=1
                        )
                        instrumental = await service.update_lyrics(
                            lyrics_id=created.id, artist_id=owner.id
                        )
                        assert (
                            instrumental.is_instrumental
                            and instrumental.text is None
                            and instrumental.lang is None
                        )
                        assert not await service.full_text_search_lyrics(
                            "sunshine", limit=10, offset=0
                        )
                        with pytest.raises(IntegrityError):
                            async with session.begin_nested():
                                await session.execute(
                                    update(Lyrics)
                                    .where(Lyrics.id == created.id)
                                    .values(text="Invalid instrumental lyrics")
                                )
                        await service.update_lyrics(
                            lyrics_id=created.id,
                            artist_id=owner.id,
                            text="Winter",
                            is_instrumental=False,
                        )

                        for model, identifier in (
                            (Track, track.id),
                            (Release, release.id),
                            (Artist, owner.id),
                        ):
                            await session.execute(
                                update(model)
                                .where(model.id == identifier)
                                .values(deleted_at=now)
                            )
                            await session.commit()
                            assert await uow.lyrics.get_lyrics_by_id(created.id) is None
                            assert (
                                await uow.lyrics.get_lyrics_by_track_id_for_artist(
                                    track.id, owner.id
                                )
                                is None
                            )
                            assert not await service.full_text_search_lyrics(
                                "winter", limit=10, offset=0
                            )
                            with pytest.raises(LyricsNotFoundError):
                                await service.update_lyrics(
                                    lyrics_id=created.id, artist_id=owner.id
                                )
                            with pytest.raises(LyricsNotFoundError):
                                await service.delete_lyrics(
                                    lyrics_id=created.id, artist_id=owner.id
                                )
                            await session.execute(
                                update(model)
                                .where(model.id == identifier)
                                .values(deleted_at=None)
                            )
                            await session.commit()

                        await service.delete_lyrics(
                            lyrics_id=created.id, artist_id=owner.id
                        )
                        assert await session.scalar(select(Lyrics.id)) is None
                        await service.create_lyrics(
                            track_id=track.id, artist_id=owner.id
                        )
                        await session.execute(delete(Track).where(Track.id == track.id))
                        await session.commit()
                        assert await session.scalar(select(Lyrics.id)) is None
                finally:
                    await transaction.rollback()
        finally:
            await engine.dispose()

    asyncio.run(run())
