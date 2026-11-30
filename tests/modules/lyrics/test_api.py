import asyncio
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from yn.main import app as main_app
from yn.modules.auth.auth import get_current_user
from yn.modules.lyrics.deps import get_lyrics_read_service, get_lyrics_service
from yn.modules.lyrics.route import router
from yn.modules.lyrics.service import LyricsService
from yn.modules.users.dto import UserDTO
from yn.shared.errors import register_exception_handlers

from .test_service import make_service


def make_app(service: LyricsService, user: UserDTO | None) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    register_exception_handlers(app)

    async def lyrics_service() -> LyricsService:
        return service

    async def current_user() -> UserDTO:
        assert user is not None
        return user

    app.dependency_overrides[get_lyrics_service] = lyrics_service
    app.dependency_overrides[get_lyrics_read_service] = lyrics_service
    if user is not None:
        app.dependency_overrides[get_current_user] = current_user
    return app


def test_routes_authentication_and_status_codes() -> None:
    paths = main_app.openapi()["paths"]
    assert paths["/tracks/{track_id}/lyrics"]["post"]["responses"]["201"]
    assert paths["/lyrics/{lyrics_id}"]["delete"]["responses"]["204"]
    for path, method in (
        ("/tracks/{track_id}/lyrics", "post"),
        ("/tracks/me/{track_id}/lyrics", "get"),
        ("/lyrics/{lyrics_id}", "put"),
        ("/lyrics/{lyrics_id}", "delete"),
    ):
        assert paths[path][method]["security"] == [{"OAuth2PasswordBearer": []}]
    for path in ("/lyrics/search", "/tracks/{track_id}/lyrics", "/lyrics/{lyrics_id}"):
        assert not paths[path]["get"].get("security")


def test_api_create_read_search_replace_and_delete() -> None:
    async def run() -> None:
        service, uow, entity = make_service()
        user = UserDTO(
            id=uuid4(),
            email="owner@test.example",
            role="user",
            is_active=True,
            artist_id=uuid4(),
        )
        app = make_app(service, user)
        payload = {"lang": "ru", "text": entity.text, "is_instrumental": False}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            created = await client.post(
                f"/tracks/{entity.track_id}/lyrics", json=payload
            )
            assert created.status_code == 201
            assert created.json()["track_id"] == str(entity.track_id)
            for path in (
                f"/tracks/{entity.track_id}/lyrics",
                f"/lyrics/{entity.id}",
                f"/tracks/me/{entity.track_id}/lyrics",
            ):
                response = await client.get(path)
                assert response.status_code == 200
                assert response.json()["text"] == entity.text
            search = await client.get(
                "/lyrics/search", params={"query": "снег", "limit": 5, "offset": 10}
            )
            assert search.status_code == 200
            assert len(search.json()) == 1
            uow.lyrics.full_text_search_lyrics.assert_awaited_once_with(
                "снег", limit=5, offset=10
            )
            replaced = await client.put(f"/lyrics/{entity.id}", json=payload)
            assert replaced.status_code == 200
            deleted = await client.delete(f"/lyrics/{entity.id}")
            assert deleted.status_code == 204 and deleted.content == b""
        assert uow.commit.await_count == 3

    asyncio.run(run())


@pytest.mark.parametrize(
    ("payload", "expected_status"),
    [
        ({"text": " \n ", "is_instrumental": False}, 400),
        ({"is_instrumental": False}, 400),
        ({"text": "Text", "is_instrumental": True}, 400),
        ({"lang": "ru", "is_instrumental": True}, 400),
        ({"text": "", "is_instrumental": False}, 422),
        ({"text": "x" * 100001, "is_instrumental": False}, 422),
        ({"lang": "not a language", "text": "Text", "is_instrumental": False}, 422),
        ({"is_instrumental": None}, 422),
    ],
)
def test_invalid_payloads_return_application_errors(
    payload: dict[str, object], expected_status: int
) -> None:
    async def run() -> None:
        service, uow, entity = make_service()
        user = UserDTO(
            id=uuid4(),
            email="owner@test.example",
            role="user",
            is_active=True,
            artist_id=uuid4(),
        )
        app = make_app(service, user)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                f"/tracks/{entity.track_id}/lyrics", json=payload
            )
        assert response.status_code == expected_status
        assert response.json()["code"] in ("invalid_lyrics", "validation_error")
        uow.lyrics.create.assert_not_awaited()
        uow.commit.assert_not_awaited()

    asyncio.run(run())


@pytest.mark.parametrize("authenticated", [False, True])
def test_writes_require_authentication_and_artist_profile(authenticated: bool) -> None:
    async def run() -> None:
        service, uow, entity = make_service()
        user = (
            UserDTO(id=uuid4(), email="user@test.example", role="user", is_active=True)
            if authenticated
            else None
        )
        app = make_app(service, user)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(f"/tracks/{entity.track_id}/lyrics", json={})
        assert response.status_code == (404 if authenticated else 401)
        uow.lyrics.create.assert_not_awaited()

    asyncio.run(run())
