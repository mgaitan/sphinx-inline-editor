"""Send saved review activity to a local ACP agent over stdio."""

from __future__ import annotations

import asyncio
import os
import sys
from contextlib import AsyncExitStack, asynccontextmanager
from logging import getLogger
from typing import TYPE_CHECKING, cast

from acp import PROTOCOL_VERSION, spawn_agent_process
from acp.schema import DeniedOutcome, HttpMcpServer, McpServerStdio, RequestPermissionResponse, TextContentBlock
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from .sources import EditError

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator
    from pathlib import Path
    from threading import Lock

    from acp import Client
    from acp.client.connection import ClientSideConnection
    from acp.schema import PermissionOption, ToolCallUpdate
    from starlette.requests import Request

    from .review import ReviewBoard

logger = getLogger(__name__)
REVIEW_EVENTS_PATH = "/__editor/review-events"
AGENT_TIMEOUT = 180
AGENT_RETRY_DELAY = 10


class ReviewClient:
    """Accept session updates and cancel interactive permission requests."""

    async def request_permission(
        self, session_id: str, tool_call: ToolCallUpdate, options: list[PermissionOption], **kwargs: object
    ) -> RequestPermissionResponse:
        """Cancel a request that would require an interactive user."""
        return RequestPermissionResponse(outcome=DeniedOutcome(outcome="cancelled"))

    async def session_update(self, session_id: str, update: object, **kwargs: object) -> None:
        """Receive ACP progress notifications while results arrive via MCP."""


class AgentDispatch:
    """Run one background conversation per review batch and wake on saved comments."""

    def __init__(self, reviews: ReviewBoard, lock: Lock, command: list[str], worktree: Path, mcp_url: str) -> None:
        """Connect an editorial worktree and its loopback MCP endpoint."""
        self.reviews = reviews
        self.lock = lock
        self.command = command
        self.worktree = worktree.resolve()
        self.mcp_url = mcp_url
        self.active = False
        self._wake = asyncio.Event()
        self._listeners: set[asyncio.Event] = set()

    @asynccontextmanager
    async def lifespan(self) -> AsyncGenerator[None, None]:
        """Start dispatching after MCP is ready and stop the agent with the editor."""
        loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()

        def notify_from_thread() -> None:
            loop.call_soon_threadsafe(self.notify)

        self.reviews.on_change = notify_from_thread
        task = asyncio.create_task(self._run())
        try:
            yield
        finally:
            with self.lock:
                self.reviews.on_change = None
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def notify(self) -> None:
        """Wake the worker and invalidate open review panes from the event-loop thread."""
        self._wake.set()
        for listener in self._listeners:
            listener.set()

    async def events(self, _request: Request) -> StreamingResponse:
        """Stream review invalidations to the browser without including comment data."""

        async def updates() -> AsyncIterator[str]:
            listener = asyncio.Event()
            listener.set()
            self._listeners.add(listener)
            try:
                while True:
                    try:
                        await asyncio.wait_for(listener.wait(), 15)
                    except TimeoutError:
                        yield ": keepalive\n\n"
                    else:
                        listener.clear()
                        yield "data: changed\n\n"
            finally:
                self._listeners.discard(listener)

        return StreamingResponse(updates(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    def _take(self) -> tuple[Path, str, str] | None:
        with self.lock:
            try:
                self.reviews.ensure_editable()
            except EditError:
                return None
            turn = self.reviews.pending_agent_turn()
            self.active = turn is not None
            return turn

    def _finish(self, batch: Path, comment_id: str, token: str) -> None:
        with self.lock:
            self.reviews.finish_agent_turn(batch, comment_id, token)

    async def _connect(self, stack: AsyncExitStack) -> tuple[ClientSideConnection, str]:
        agent, _ = await stack.enter_async_context(
            spawn_agent_process(
                # The SDK routes only the client handlers supported by this application.
                cast("Client", ReviewClient()),
                *self.command,
                cwd=self.worktree,
                env=os.environ,
                transport_kwargs={"stderr": None},
            )
        )
        hello = await agent.initialize(protocol_version=PROTOCOL_VERSION)
        if hello.protocol_version != PROTOCOL_VERSION:
            msg = f"ACP agent returned protocol version {hello.protocol_version}; expected {PROTOCOL_VERSION}."
            raise RuntimeError(msg)
        capabilities = hello.agent_capabilities and hello.agent_capabilities.mcp_capabilities
        name = "sphinx-inline-editor"
        server: HttpMcpServer | McpServerStdio
        if capabilities and capabilities.http:
            server = HttpMcpServer(type="http", name=name, url=self.mcp_url, headers=[])
        else:
            server = McpServerStdio(
                name=name,
                command=sys.executable,
                args=["-m", "sphinx_inline_editor.mcp_stdio", self.mcp_url],
                env=[],
            )
        session = await agent.new_session(cwd=str(self.worktree), mcp_servers=[server])
        return agent, session.session_id

    async def _run(self) -> None:
        agent = None
        session = ""
        current_batch = None
        async with AsyncExitStack() as stack:
            while True:
                self._wake.clear()
                try:
                    turn = await run_in_threadpool(self._take)
                    if turn is None:
                        await self._wake.wait()
                        continue
                    batch, comment_id, token = turn
                    async with asyncio.timeout(AGENT_TIMEOUT):
                        if agent is None or batch != current_batch:
                            await stack.aclose()
                            agent, session = await self._connect(stack)
                            current_batch = batch
                        result = await agent.prompt(
                            session_id=session,
                            prompt=[TextContentBlock(type="text", text=_prompt(comment_id))],
                        )
                    if result.stop_reason != "end_turn":
                        logger.warning(
                            "ACP review turn stopped: %s. Reply in the thread to request another turn.",
                            result.stop_reason,
                        )
                    await run_in_threadpool(self._finish, batch, comment_id, token)
                except Exception as error:  # noqa: BLE001 - keep saved turns pending after any agent failure
                    logger.warning("ACP review turn will retry (%s): %s", type(error).__name__, error)
                    await stack.aclose()
                    agent = None
                    self.active = False
                    await asyncio.sleep(AGENT_RETRY_DELAY)
                finally:
                    self.active = False


def _prompt(comment_id: str) -> str:
    return (
        f"A reader added to review thread {comment_id}. Use the Sphinx Inline Editor MCP tools to read the current "
        "thread and MyST, then address the latest reader message. Respond in the thread using MCP, or save a MyST "
        "proposal there for the reader to review and apply. Use the reader's language. Keep existing links and media. "
        "Work only on the requested documentation change. Leave source files, Git state and publishing to the editor."
    )
