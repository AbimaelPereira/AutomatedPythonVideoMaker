"""Erros do studio com código de saída (contrato 2026-11-27-studio-v1, seção 3.1)."""


class StudioError(Exception):
    code = 1
    error = "internal"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class InvalidInput(StudioError):
    code, error = 2, "invalid_input"


class TextOverflow(StudioError):
    code, error = 2, "text_overflow"


class MissingFile(StudioError):
    code, error = 3, "missing_file"


class FfmpegFailed(StudioError):
    code, error = 4, "ffmpeg_failed"


class Unsupported(StudioError):
    code, error = 5, "unsupported"
