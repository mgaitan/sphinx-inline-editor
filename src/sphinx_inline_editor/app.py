"""Run a loopback Sphinx preview and edit its MyST sources."""

import argparse
import json
import os
import shlex
import socket
import subprocess
import sys
import webbrowser
from collections.abc import AsyncGenerator, Mapping
from contextlib import AsyncExitStack, asynccontextmanager
from hashlib import sha256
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
from .dispatch import REVIEW_EVENTS_PATH, AgentDispatch
from .git import GitWorkspace
from .http import editor_route
from .images import uploaded_images
from .review import Record, ReviewBoard
from .review_mcp import MCP_PATH, create_mcp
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

    def __init__(  # noqa: PLR0913 - preview paths and optional editorial features
        self,
        source: Path,
        directory: Path,
        origin: str,
        *,
        workspace: GitWorkspace | None = None,
        review_dir: Path | None = None,
        mcp: bool = False,
        acp_command: list[str] | None = None,
    ) -> None:
        """Set the paths for both the sources and the generated preview."""
        self.source = source.resolve()
        self.directory = directory
        self.origin = origin
        self.lock = Lock()
        self.config = directory / "manifest.json"
        self.workspace = workspace
        self.mcp = mcp or bool(acp_command)
        self.reviews = ReviewBoard(self.review_file, self.source_page, ensure_editable=self.ensure_editable)
        self.review_dir = review_dir or directory
        self.dispatch = (
            AgentDispatch(
                self.reviews,
                self.lock,
                acp_command,
                workspace.worktree if workspace else self.source,
                origin + MCP_PATH,
            )
            if acp_command
            else None
        )

    def review_file(self) -> Path:
        """Keep review records in editor state, outside the source tree."""
        name = self.workspace.branch() + "-revision.json" if self.workspace else "comments.json"
        return self.review_dir / name

    def ensure_editable(self) -> None:
        """Prevent source and review writes after a Git batch is shared."""
        if self.workspace:
            self.workspace.ensure_editable()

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

    def read(self, query: Mapping[str, str]) -> Record:
        """Read the requested body or section with its revision."""
        kind = query.get("kind")
        if kind == "editor":
            return {
                "git": self.workspace is not None,
                "mcp": self.mcp,
                **({"events": REVIEW_EVENTS_PATH} if self.dispatch else {}),
            }
        if kind == "changes" and self.workspace:
            return self.workspace.changes()
        if kind in {"review", "review_proposal"}:
            batch = self.workspace.branch() if self.workspace else ""
            editable = not (self.workspace and self.workspace.state()[1].get("pr"))
            return self.reviews.read_request(query, batch=batch, editable=editable)
        self.ensure_editable()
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
            "batch": self.workspace.branch() if self.workspace else "",
        }

    def write(self, form: Mapping[str, str], *, images: dict[str, str] | None = None) -> Record:
        """Persist a current revision and rebuild the preview."""
        action = form.get("action", "")
        if self.workspace and action in {"share", "start"}:
            return self._git_write(self.workspace, action, form)
        self.ensure_editable()
        if self.workspace and form.get("batch") != self.workspace.branch():
            msg = "This batch changed. Reopen the form before saving."
            raise EditError(msg, 409)
        if action.startswith("review_") and not images:
            return self.reviews.write_request(form, self.build, author="Reader")
        return self._write_source(form, images or {})

    def _git_write(self, workspace: GitWorkspace, action: str, form: Mapping[str, str]) -> Record:
        if self.dispatch and self.dispatch.active:
            msg = "The agent is reviewing a comment. Wait for its turn to finish before switching or sharing the batch."
            raise EditError(msg, 409)
        if action == "start":
            workspace.start_batch()
            return {"page": "/", "preview_error": self.build()}
        error = self.build()
        if error:
            raise EditError(error, 422)
        return {"pr": workspace.share(form.get("version", ""), form.get("title", ""), form.get("issues", ""))}

    def _write_source(self, form: Mapping[str, str], images: dict[str, str]) -> Record:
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

    mcp = create_mcp(site.reviews, site.lock).streamable_http_app() if site.mcp else None

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncGenerator[None, None]:
        async with AsyncExitStack() as stack:
            if mcp:
                await stack.enter_async_context(mcp.router.lifespan_context(app))
            if site.dispatch:
                await stack.enter_async_context(site.dispatch.lifespan())
            yield

    return Starlette(
        routes=[
            Route("/", home),
            editor_route(site.origin, site.read, site.write, site.lock),
            *(mcp.routes if mcp else ()),
            *([Route(REVIEW_EVENTS_PATH, site.dispatch.events)] if site.dispatch else ()),
            Mount("/__editor", StaticFiles(directory=STATIC_DIRECTORY)),
            Mount("/", StaticFiles(directory=site.directory / "html", html=True)),
        ],
        middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])],
        lifespan=lifespan,
    )


def _open_workspace(source: Path, state: Path, base: str, check: str) -> GitWorkspace:
    result = subprocess.run(  # noqa: S603 - query Git for the repository containing the source
        ["git", "-C", str(source), "rev-parse", "--show-toplevel"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        msg = "The Sphinx source must be in a Git checkout to use --git."
        raise EditError(msg)
    return GitWorkspace(Path(result.stdout.strip()), state, source, base=base, check=tuple(shlex.split(check)))


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Run the editor for a local documentation directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Sphinx source directory containing conf.py")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true", help="Print the URL without opening a browser")
    parser.add_argument("--git", action="store_true", help="Edit in a Git worktree and share drafts through GitHub")
    parser.add_argument("--base", default="main", help="Remote branch used for Git batches (default: main)")
    parser.add_argument("--check", default="", help="Command to run in the Git worktree before sharing")
    parser.add_argument("--mcp", action="store_true", help="Enable the local comments and proposals MCP")
    parser.add_argument("--acp-command", help="Run a local ACP agent on new comments and enable MCP")
    parser.add_argument("--state-dir", type=Path, help="Directory for saved comments and Git batches")
    args = parser.parse_args(argv)
    if not (args.source / "conf.py").is_file():
        parser.error("The source directory must contain conf.py.")
    if args.acp_command is not None:
        try:
            args.acp_command = shlex.split(args.acp_command)
        except ValueError as error:
            parser.error(f"Invalid --acp-command: {error}")
        if not args.acp_command or not args.acp_command[0]:
            parser.error("--acp-command requires an agent executable.")
    return args


def main(argv: list[str] | None = None) -> int:
    """Run the editor for a local documentation directory."""
    args = _parse_args(argv)
    try:
        with (
            socket.create_server(("127.0.0.1", args.port)) as listener,
            TemporaryDirectory(prefix="sphinx-inline-") as temp,
        ):
            origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
            key = sha256(os.fsencode(args.source.resolve())).hexdigest()[:16]
            cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
            state = (args.state_dir or cache / "sphinx-inline-editor" / key).resolve()
            state.mkdir(parents=True, exist_ok=True)
            workspace = _open_workspace(args.source, state, args.base, args.check) if args.git else None
            source = workspace.source if workspace else args.source
            site = Site(
                source,
                state if workspace else Path(temp),
                origin,
                workspace=workspace,
                review_dir=state,
                mcp=args.mcp,
                acp_command=args.acp_command,
            )
            if workspace:
                print(f"Editorial worktree · {workspace.worktree}", flush=True)
            print("Building the Sphinx preview…", flush=True)
            error = site.build()
            if error:
                print(error, file=sys.stderr)
            if not site.config.is_file():
                return 1
            print(f"Sphinx Inline Editor · {origin}", flush=True)
            server = uvicorn.Server(
                uvicorn.Config(
                    create_app(site),
                    log_level="warning",
                    proxy_headers=False,
                    timeout_graceful_shutdown=5 if site.dispatch else None,
                )
            )
            if not args.no_open:
                Thread(target=webbrowser.open, args=(origin,), daemon=True).start()
            server.run(sockets=[listener])
    except (OSError, EditError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0
