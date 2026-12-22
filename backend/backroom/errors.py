"""Every error leaves the API as RFC 9457 problem details with the request ID."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backroom.context import request_id_var

log = logging.getLogger("backroom.errors")

TITLES = {
    400: "Bad request",
    401: "Sign-in required",
    403: "Not allowed",
    404: "Not found",
    405: "Method not allowed",
    409: "Conflict",
    422: "Check the highlighted fields",
    429: "Too many attempts",
    500: "Something went wrong on our side",
}


class Problem(Exception):
    def __init__(
        self,
        status: int,
        detail: str,
        *,
        title: str | None = None,
        code: str | None = None,
        errors: list[dict[str, Any]] | None = None,
    ):
        super().__init__(detail)
        self.status = status
        self.detail = detail
        self.title = title or TITLES.get(status, "Error")
        self.code = code
        self.errors = errors


def not_found(what: str) -> Problem:
    return Problem(404, f"{what} was not found.", code="not_found")


def conflict(detail: str, code: str = "conflict") -> Problem:
    return Problem(409, detail, code=code)


def _body(status: int, title: str, detail: str, code: str | None, errors: Any, request: Request) -> dict:
    body: dict[str, Any] = {
        "type": f"urn:backroom:problem:{code or status}",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": request.url.path,
        "request_id": request_id_var.get(),
    }
    if code:
        body["code"] = code
    if errors:
        body["errors"] = errors
    return body


def _response(body: dict, status: int, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(body, status_code=status, media_type="application/problem+json", headers=headers)


def install(app: FastAPI) -> None:
    @app.exception_handler(Problem)
    async def _problem(request: Request, exc: Problem):
        return _response(_body(exc.status, exc.title, exc.detail, exc.code, exc.errors, request), exc.status)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        detail = exc.detail if isinstance(exc.detail, str) else TITLES.get(exc.status_code, "Error")
        return _response(
            _body(exc.status_code, TITLES.get(exc.status_code, "Error"), detail, None, None, request),
            exc.status_code,
            getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        errors = [
            {
                "field": ".".join(str(p) for p in e["loc"] if p not in ("body", "query", "path")),
                "message": e["msg"],
            }
            for e in exc.errors()
        ]
        return _response(_body(422, TITLES[422], "Some fields need attention.", "validation", errors, request), 422)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.exception("unhandled error", extra={"path": request.url.path})
        return _response(
            _body(500, TITLES[500], "The error was logged with this request ID.", "internal", None, request), 500
        )
