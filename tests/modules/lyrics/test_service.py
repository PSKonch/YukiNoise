import asyncio
from datetime import datetime
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from yn.modules.lyrics.errors import (
    InvalidLyricsError,
    LyricsConflictError,
    LyricsNotFoundError,
)
from yn.modules.lyrics.service import LyricsService
from yn.modules.tracks.errors import TrackNotFoundError


def make_service() -> tuple[LyricsService, SimpleNamespace, SimpleNamespace]:
    entity = SimpleNamespace(
        id=uuid4(),
        track_id=uuid4(),
        lang="ru",
        text="Тихий снег\nНовый день",
        is_instrumental=False,
        created_at=datetime.now(),
        updated_at=datetime.now(),
    )
    repository = SimpleNamespace(
        get_lyrics_by_id=AsyncMock(return_value=entity),
        get_lyrics_by_track_id=AsyncMock(return_value=entity),
        get_lyrics_by_track_id_for_artist=AsyncMock(return_value=entity),
        full_text_search_lyrics=AsyncMock(return_value=[entity]),
        create=AsyncMock(return_value=entity),
        update=AsyncMock(return_value=entity),
        hard_delete=AsyncMock(return_value=True),
    )
    uow = SimpleNamespace(
        lyrics=repository,
        tracks=SimpleNamespace(
            get_track_by_id_for_artist=AsyncMock(
                return_value=SimpleNamespace(id=entity.track_id)
            )
        ),
        commit=AsyncMock(),
    )
    return LyricsService(cast(Any, uow)), uow, entity


def test_create_normalizes_content_preserves_lines_and_commits() -> None:
    service, uow, entity = make_service()
    artist_id = uuid4()
    result = asyncio.run(
        service.create_lyrics(
            track_id=entity.track_id,
            artist_id=artist_id,
            lang="RU",
            text="  Тихий снег\nНовый день\n",
            is_instrumental=False,
        )
    )
    assert result.id == entity.id
    uow.tracks.get_track_by_id_for_artist.assert_awaited_once_with(
        entity.track_id, artist_id
    )
    uow.lyrics.create.assert_awaited_once_with(
        track_id=entity.track_id,
        lang="ru",
        text=entity.text,
        is_instrumental=False,
    )
    uow.commit.assert_awaited_once()


def test_create_rejects_missing_or_foreign_track_without_writing() -> None:
    service, uow, _ = make_service()
    uow.tracks.get_track_by_id_for_artist.return_value = None
    with pytest.raises(TrackNotFoundError):
        asyncio.run(service.create_lyrics(track_id=uuid4(), artist_id=uuid4()))
    uow.lyrics.create.assert_not_awaited()
    uow.commit.assert_not_awaited()


def test_duplicate_create_does_not_commit() -> None:
    service, uow, entity = make_service()
    uow.lyrics.create.return_value = None
    with pytest.raises(LyricsConflictError):
        asyncio.run(service.create_lyrics(track_id=entity.track_id, artist_id=uuid4()))
    uow.commit.assert_not_awaited()


@pytest.mark.parametrize("operation", ["create", "update"])
@pytest.mark.parametrize(
    ("text", "lang", "is_instrumental"),
    [
        (None, None, False),
        ("", None, False),
        (" \n\t ", "ru", False),
        ("Text", None, True),
        (None, "en", True),
    ],
)
def test_invalid_content_never_writes_or_commits(
    operation: str, text: str | None, lang: str | None, is_instrumental: bool
) -> None:
    service, uow, entity = make_service()

    async def run() -> None:
        if operation == "create":
            await service.create_lyrics(
                track_id=entity.track_id,
                artist_id=uuid4(),
                text=text,
                lang=lang,
                is_instrumental=is_instrumental,
            )
        else:
            await service.update_lyrics(
                lyrics_id=entity.id,
                artist_id=uuid4(),
                text=text,
                lang=lang,
                is_instrumental=is_instrumental,
            )

    with pytest.raises(InvalidLyricsError):
        asyncio.run(run())
    uow.lyrics.create.assert_not_awaited()
    uow.lyrics.update.assert_not_awaited()
    uow.commit.assert_not_awaited()


def test_replacing_with_instrumental_clears_text_and_language() -> None:
    service, uow, entity = make_service()
    artist_id = uuid4()
    asyncio.run(service.update_lyrics(lyrics_id=entity.id, artist_id=artist_id))
    uow.lyrics.update.assert_awaited_once_with(
        lyrics_id=entity.id,
        artist_id=artist_id,
        lang=None,
        text=None,
        is_instrumental=True,
    )
    uow.commit.assert_awaited_once()


@pytest.mark.parametrize(
    "operation", ["get", "get_track", "get_owned", "update", "delete"]
)
def test_missing_or_foreign_lyrics_return_not_found_without_commit(
    operation: str,
) -> None:
    service, uow, entity = make_service()
    for name in (
        "get_lyrics_by_id",
        "get_lyrics_by_track_id",
        "get_lyrics_by_track_id_for_artist",
        "update",
    ):
        getattr(uow.lyrics, name).return_value = None
    uow.lyrics.hard_delete.return_value = False

    async def run() -> None:
        if operation == "get":
            await service.get_lyrics_by_id(entity.id)
        elif operation == "get_track":
            await service.get_lyrics_by_track_id(entity.track_id)
        elif operation == "get_owned":
            await service.get_owned_lyrics_by_track_id(entity.track_id, uuid4())
        elif operation == "update":
            await service.update_lyrics(lyrics_id=entity.id, artist_id=uuid4())
        else:
            await service.delete_lyrics(lyrics_id=entity.id, artist_id=uuid4())

    with pytest.raises(LyricsNotFoundError):
        asyncio.run(run())
    uow.commit.assert_not_awaited()


def test_search_preserves_pagination_and_does_not_commit() -> None:
    service, uow, entity = make_service()
    result = asyncio.run(service.full_text_search_lyrics("снег", limit=5, offset=10))
    assert [item.id for item in result] == [entity.id]
    uow.lyrics.full_text_search_lyrics.assert_awaited_once_with(
        "снег", limit=5, offset=10
    )
    uow.commit.assert_not_awaited()


def test_delete_commits_once() -> None:
    service, uow, entity = make_service()
    artist_id = uuid4()
    asyncio.run(service.delete_lyrics(lyrics_id=entity.id, artist_id=artist_id))
    uow.lyrics.hard_delete.assert_awaited_once_with(
        lyrics_id=entity.id, artist_id=artist_id
    )
    uow.commit.assert_awaited_once()
