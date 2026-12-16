"""Run a loopback Sphinx preview and edit its MyST sources."""

import argparse
import json
import socket
import subprocess
import sys
import webbrowser
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread

import uvicorn
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import STATIC_DIRECTORY
from .http import editor_route
from .images import uploaded_images
from .sources import (
    EditError,
    editable_range,
    new_page,
    read_source,
    replace_content,
    revision,
    write_source,
)


class Site:
    """Edit one Sphinx source tree and maintain its local preview."""

    def __init__(self, source: Path, directory: Path, origin: str) -> None:
        """Set the paths for both the sources and the generated preview."""
        self.source = source.resolve()
        self.directory = directory
        self.origin = origin
        self.lock = Lock()
        self.config = directory / "manifest.json"

    def build(self) -> str:
        """Rebuild the preview and return any Sphinx failure details."""
        result = subprocess.run(  # noqa: S603 - run the installed editor with local paths
            [
                sys.executable,
                "-m",
                "sphinx_inline_editor.preview",
                str(self.source),
                str(self.directory),
                self.origin,
            ],
            cwd=self.source,
            check=False,
            capture_output=True,
            text=True,
            errors="replace",
        )
        return (result.stderr or result.stdout)[-6000:].strip() if result.returncode else ""

    def manifest(self) -> dict:
        """Read the Sphinx document names and preview destinations."""
        return json.loads(read_source(self.config))

    def source_page(self, doc: str) -> tuple[Path, str]:
        """Resolve an editable document within the source tree."""
        page = self.manifest()["pages"].get(doc)
        if page is None:
            raise EditError("This page has no editable MyST source.", 404)
        path = self.source / page["path"]
        if path.resolve() != path or not path.is_relative_to(self.source) or not path.is_file():
            raise EditError("The MyST source is unavailable.", 404)
        return path, page["url"]

    def read(self, query: Mapping[str, str]) -> dict[str, str | None]:
        """Read the requested body or section with its revision."""
        path, _ = self.source_page(query.get("doc", ""))
        text = read_source(path)
        checksum = revision(text)
        line = query.get("line")
        if line is not None and (not line.isascii() or not line.isdecimal() or checksum != query.get("revision")):
            raise EditError("The page has changed. Reload it before editing this section.", 409)
        start, end = editable_range(text, int(line) if line is not None else None)
        return {
            "content": "".join(text.splitlines(keepends=True)[start:end]),
            "revision": checksum,
        }

    def write(self, form: Mapping[str, str], *, images: dict[str, str] | None = None) -> dict[str, str | None]:
        """Persist a current revision and rebuild the preview."""
        doc = form.get("doc", "")
        path, page = self.source_page(doc)
        text = read_source(path)
        if form.get("revision") != revision(text):
            raise EditError("The source has changed. Copy your draft and reopen the editor.", 409)
        action = form.get("action")
        content = form.get("content", "")
        if action == "create":
            with uploaded_images(path.parent, content, images or {}):
                created = new_page(path, doc, form.get("title", ""), content)
            error = self.build()
            name = created.relative_to(self.source).with_suffix("").as_posix()
            output = self.manifest()["pages"].get(name, {}).get("url")
            return {"page": output, "preview_error": error, "doc": name}
        if action != "save":
            raise EditError("Unknown editing action.", 404)
        line = form.get("line")
        if line is not None and (not line.isascii() or not line.isdecimal()):
            raise EditError("Invalid section.")
        updated = replace_content(text, int(line) if line is not None else None, content)
        with uploaded_images(path.parent, content, images or {}):
            if updated != text:
                write_source(path, updated)
        return {
            "page": page,
            "revision": revision(updated),
            "preview_error": self.build(),
        }


def create_app(site: Site) -> Starlette:
    """Serve the local preview, editing controls and source API."""

    async def home(_request: Request) -> RedirectResponse:
        return RedirectResponse(site.manifest()["home"])

    return Starlette(
        routes=[
            Route("/", home),
            editor_route(site.origin, site.read, site.write, site.lock),
            Mount("/__editor", StaticFiles(directory=STATIC_DIRECTORY)),
            Mount("/", StaticFiles(directory=site.directory / "html", html=True)),
        ],
        middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])],
    )


def main(argv: list[str] | None = None) -> int:
    """Run the editor for a local documentation directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Sphinx source directory containing conf.py")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true", help="Print the URL without opening a browser")
    args = parser.parse_args(argv)
    if not (args.source / "conf.py").is_file():
        parser.error("The source directory must contain conf.py.")
    try:
        with (
            socket.create_server(("127.0.0.1", args.port)) as listener,
            TemporaryDirectory(prefix="sphinx-inline-") as temp,
        ):
            origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
            site = Site(args.source, Path(temp), origin)
            print("Building the Sphinx preview…", flush=True)
            error = site.build()
            if error:
                print(error, file=sys.stderr)
            if not site.config.is_file():
                return 1
            print(f"Sphinx Inline Editor · {origin}", flush=True)
            server = uvicorn.Server(uvicorn.Config(create_app(site), log_level="warning", proxy_headers=False))
            if not args.no_open:
                Thread(target=webbrowser.open, args=(origin,), daemon=True).start()
            server.run(sockets=[listener])
    except OSError as error:
        print(error, file=sys.stderr)
        return 1
    return 0
