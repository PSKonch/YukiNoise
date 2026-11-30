from yn.shared.errors import AppError


class LyricsNotFoundError(AppError):
    status_code = 404
    code = "lyrics_not_found"
    detail = "Lyrics not found"


class LyricsConflictError(AppError):
    status_code = 409
    code = "lyrics_conflict"
    detail = "Lyrics already exist for this track"


class InvalidLyricsError(AppError):
    status_code = 400
    code = "invalid_lyrics"
    detail = (
        "Vocal tracks require lyrics; instrumental tracks cannot have text or language"
    )
