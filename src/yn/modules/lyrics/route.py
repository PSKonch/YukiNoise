from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from yn.modules.artists.errors import ArtistNotFoundError
from yn.modules.auth.auth import get_current_user
from yn.modules.lyrics.deps import get_lyrics_read_service, get_lyrics_service
from yn.modules.lyrics.schemas import LyricsCreate, LyricsRead, LyricsUpdate
from yn.modules.lyrics.service import LyricsService
from yn.modules.users.dto import UserDTO
from yn.shared.pagination import PaginationParams, get_pagination_params

router = APIRouter(tags=["lyrics"])


@router.get("/lyrics/search")
async def search_lyrics(
    query: Annotated[str, Query(min_length=1, max_length=500)],
    lyrics_service: Annotated[LyricsService, Depends(get_lyrics_read_service)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
) -> list[LyricsRead]:
    lyrics = await lyrics_service.full_text_search_lyrics(
        query, limit=pagination.limit, offset=pagination.offset
    )
    return [LyricsRead.model_validate(item) for item in lyrics]


@router.get("/lyrics/{lyrics_id:uuid}")
async def get_lyrics_by_id(
    lyrics_id: UUID,
    lyrics_service: Annotated[LyricsService, Depends(get_lyrics_read_service)],
) -> LyricsRead:
    return LyricsRead.model_validate(await lyrics_service.get_lyrics_by_id(lyrics_id))


@router.get("/tracks/{track_id:uuid}/lyrics")
async def get_lyrics_by_track_id(
    track_id: UUID,
    lyrics_service: Annotated[LyricsService, Depends(get_lyrics_read_service)],
) -> LyricsRead:
    return LyricsRead.model_validate(
        await lyrics_service.get_lyrics_by_track_id(track_id)
    )


@router.get("/tracks/me/{track_id:uuid}/lyrics")
async def get_owned_lyrics_by_track_id(
    track_id: UUID,
    current_user: Annotated[UserDTO, Depends(get_current_user)],
    lyrics_service: Annotated[LyricsService, Depends(get_lyrics_service)],
) -> LyricsRead:
    if current_user.artist_id is None:
        raise ArtistNotFoundError
    return LyricsRead.model_validate(
        await lyrics_service.get_owned_lyrics_by_track_id(
            track_id, current_user.artist_id
        )
    )


@router.post("/tracks/{track_id:uuid}/lyrics", status_code=status.HTTP_201_CREATED)
async def create_lyrics(
    track_id: UUID,
    payload: LyricsCreate,
    current_user: Annotated[UserDTO, Depends(get_current_user)],
    lyrics_service: Annotated[LyricsService, Depends(get_lyrics_service)],
) -> LyricsRead:
    if current_user.artist_id is None:
        raise ArtistNotFoundError
    lyrics = await lyrics_service.create_lyrics(
        track_id=track_id,
        artist_id=current_user.artist_id,
        lang=payload.lang,
        text=payload.text,
        is_instrumental=payload.is_instrumental,
    )
    return LyricsRead.model_validate(lyrics)


@router.put("/lyrics/{lyrics_id:uuid}")
async def update_lyrics(
    lyrics_id: UUID,
    payload: LyricsUpdate,
    current_user: Annotated[UserDTO, Depends(get_current_user)],
    lyrics_service: Annotated[LyricsService, Depends(get_lyrics_service)],
) -> LyricsRead:
    if current_user.artist_id is None:
        raise ArtistNotFoundError
    lyrics = await lyrics_service.update_lyrics(
        lyrics_id=lyrics_id,
        artist_id=current_user.artist_id,
        lang=payload.lang,
        text=payload.text,
        is_instrumental=payload.is_instrumental,
    )
    return LyricsRead.model_validate(lyrics)


@router.delete("/lyrics/{lyrics_id:uuid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_lyrics(
    lyrics_id: UUID,
    current_user: Annotated[UserDTO, Depends(get_current_user)],
    lyrics_service: Annotated[LyricsService, Depends(get_lyrics_service)],
) -> None:
    if current_user.artist_id is None:
        raise ArtistNotFoundError
    await lyrics_service.delete_lyrics(
        lyrics_id=lyrics_id, artist_id=current_user.artist_id
    )
