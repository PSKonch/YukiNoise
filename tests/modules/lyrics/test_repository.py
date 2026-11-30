import asyncio
from collections.abc import Callable
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects.postgresql.base import PGDialect
from sqlalchemy.engine import Dialect
from sqlalchemy.ext.asyncio import AsyncSession

from yn.main import app  # noqa: F401 - register related models
from yn.modules.lyrics.repository import LyricsRepository

POSTGRES_DIALECT = cast(Callable[[], Dialect], PGDialect)()


@pytest.mark.parametrize("operation", ["get", "get_track", "search"])
def test_public_reads_filter_hidden_and_deleted_content(operation: str) -> None:
    async def run() -> None:
        session = AsyncMock(spec=AsyncSession)
        session.execute.return_value = SimpleNamespace(
            scalar_one_or_none=lambda: None,
            scalars=lambda: SimpleNamespace(all=lambda: []),
        )
        repository = LyricsRepository(session)
        if operation == "get":
            await repository.get_lyrics_by_id(uuid4())
        elif operation == "get_track":
            await repository.get_lyrics_by_track_id(uuid4())
        else:
            await repository.full_text_search_lyrics("снег", limit=5, offset=10)
        compiled = session.execute.await_args.args[0].compile(dialect=POSTGRES_DIALECT)
        sql = str(compiled)
        for clause in (
            "tracks.deleted_at IS NULL",
            "releases.deleted_at IS NULL",
            "artists.deleted_at IS NULL",
            "releases.status",
            "releases.release_date <= now()",
        ):
            assert clause in sql
        if operation == "search":
            assert "@@" in sql and "ts_rank_cd" in sql
            assert "lyrics.is_instrumental IS false" in sql
            for value in ("english", "russian", "снег", 5, 10):
                assert value in compiled.params.values()

    asyncio.run(run())


@pytest.mark.parametrize("operation", ["get", "update", "delete"])
def test_owner_queries_scope_to_release_owner_and_active_parents(
    operation: str,
) -> None:
    async def run() -> None:
        session = AsyncMock(spec=AsyncSession)
        session.execute.return_value = SimpleNamespace(scalar_one_or_none=lambda: None)
        repository = LyricsRepository(session)
        artist_id, target_id = uuid4(), uuid4()
        if operation == "get":
            await repository.get_lyrics_by_track_id_for_artist(target_id, artist_id)
        elif operation == "update":
            await repository.update(
                lyrics_id=target_id,
                artist_id=artist_id,
                text=None,
                lang=None,
                is_instrumental=True,
            )
        else:
            await repository.hard_delete(lyrics_id=target_id, artist_id=artist_id)
        compiled = session.execute.await_args.args[0].compile(dialect=POSTGRES_DIALECT)
        sql = str(compiled)
        for clause in (
            "releases.artist_id =",
            "tracks.deleted_at IS NULL",
            "releases.deleted_at IS NULL",
            "artists.deleted_at IS NULL",
        ):
            assert clause in sql
        assert artist_id in compiled.params.values()
        assert target_id in compiled.params.values()
        assert "releases.status" not in sql

    asyncio.run(run())


def test_create_handles_duplicate_track_in_database() -> None:
    async def run() -> None:
        session = AsyncMock(spec=AsyncSession)
        session.execute.return_value = SimpleNamespace(scalar_one_or_none=lambda: None)
        result = await LyricsRepository(session).create(
            track_id=uuid4(), text=None, lang=None, is_instrumental=True
        )
        compiled = session.execute.await_args.args[0].compile(dialect=POSTGRES_DIALECT)
        assert "ON CONFLICT (track_id) DO NOTHING" in str(compiled)
        assert result is None

    asyncio.run(run())
