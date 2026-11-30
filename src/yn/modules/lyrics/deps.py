from typing import Annotated

from fastapi import Depends

from yn.modules.lyrics.service import LyricsService
from yn.shared.unit_of_work import UnitOfWork, get_read_uow, get_uow


def get_lyrics_service(uow: Annotated[UnitOfWork, Depends(get_uow)]) -> LyricsService:
    return LyricsService(uow)


def get_lyrics_read_service(
    uow: Annotated[UnitOfWork, Depends(get_read_uow)],
) -> LyricsService:
    return LyricsService(uow)
