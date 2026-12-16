"""Serve local editor requests with a shared origin and upload check."""

import json
from collections.abc import Callable, Mapping
from functools import partial
from threading import Lock
from typing import Protocol

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .images import MAX_BODY_BYTES, MAX_SOURCE_BYTES
from .sources import EditError


class SaveDraft(Protocol):
    """Handle a validated form and its optional image attachments."""

    def __call__(self, form: Mapping[str, str], *, images: dict[str, str]) -> object:
        """Persist the draft and return data for the browser."""
        ...


async def _read_form(request: Request) -> tuple[dict[str, str], dict[str, str]]:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY_BYTES:
            msg = "The document and images are too large."
            raise EditError(msg, 413)
        body.extend(chunk)
    try:
        data = json.loads(body)
    except ValueError:
        data = None
    images = data.pop("images", {}) if isinstance(data, dict) else None
    if (
        not isinstance(data, dict)
        or not all(isinstance(value, str) for value in data.values())
        or not isinstance(images, dict)
        or not all(isinstance(value, str) for value in images.values())
    ):
        msg = "Invalid editing form."
        raise EditError(msg)
    if len(json.dumps(data, ensure_ascii=False).encode(errors="surrogatepass")) > MAX_SOURCE_BYTES:
        msg = "The document is too large."
        raise EditError(msg, 413)
    return data, images


def editor_route(origin: str, read: Callable[[Mapping[str, str]], object], write: SaveDraft, lock: Lock) -> Route:
    """Expose editor reads and writes on the local preview's origin."""

    def invoke(operation: Callable[[Mapping[str, str]], object], data: Mapping[str, str]) -> JSONResponse:
        try:
            with lock:
                result = operation(data)
        except EditError as error:
            return JSONResponse({"error": str(error)}, status_code=error.status)
        except (OSError, ValueError) as error:
            return JSONResponse({"error": str(error)}, status_code=422)
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    async def api(request: Request) -> JSONResponse:
        if request.method == "GET":
            return await run_in_threadpool(invoke, read, request.query_params)
        if (
            request.headers.get("origin") != origin
            or request.headers.get("content-type", "").partition(";")[0] != "application/json"
        ):
            return JSONResponse({"error": "Open the editor on this computer to save."}, status_code=403)
        try:
            data, images = await _read_form(request)
        except EditError as error:
            return JSONResponse({"error": str(error)}, status_code=error.status)
        return await run_in_threadpool(invoke, partial(write, images=images), data)

    return Route("/__editor/api", api, methods=["GET", "POST"])
