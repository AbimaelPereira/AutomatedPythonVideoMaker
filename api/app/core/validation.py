"""422 sempre serializável: o `input` devolvido pode ter `NaN`, `Infinity` ou surrogate solto."""

import math
from typing import Any

from fastapi import Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError


def printable(text: str) -> str:
    return text.encode("utf-8", "backslashreplace").decode("utf-8")


def _safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {_safe(k): _safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(v) for v in value]
    if isinstance(value, str):
        return printable(value)
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    return value


async def validation_handler(request: Request, exc: RequestValidationError):
    return await request_validation_exception_handler(request, RequestValidationError(_safe(exc.errors())))
