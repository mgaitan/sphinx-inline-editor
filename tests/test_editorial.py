import asyncio
import json
import socket
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
import uvicorn

from sphinx_inline_editor.app import Site, create_app
from sphinx_inline_editor.git import GitWorkspace
from sphinx_inline_editor.review import ReviewBoard
from sphinx_inline_editor.sources import EditError, revision

ORIGIN = "http://127.0.0.1:8765"
SOURCE = "# Guide\n\n## Steps\n\nRead the current instructions.\n"


@pytest.fixture
def git_checkout(tmp_path, monkeypatch):
    checkout = tmp_path / "repo"
    checkout.mkdir()

    def git(*args):
        subprocess.run(["git", *args], cwd=checkout, check=True, capture_output=True)  # noqa: S603, S607

    monkeypatch.setenv("GIT_AUTHOR_NAME", "Editor")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "test@example.org")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Editor")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "test@example.org")
    git("init", "--initial-branch=main")
    git("config", "commit.gpgsign", "false")
    source = checkout / "docs"
    source.mkdir()
    (source / "index.md").write_text(SOURCE, encoding="utf-8")
    (source / "conf.py").write_text("extensions = ['myst_parser']\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-m", "Initial documentation")
    remote = tmp_path / "remote.git"
    git("clone", "--bare", str(checkout), str(remote))
    git("remote", "add", "origin", str(remote))
    return checkout, source


def test_git_worktree_resume_and_share(tmp_path, git_checkout):
    checkout, source = git_checkout

    class GitHubDouble(GitWorkspace):
        def run(self, *args, **kwargs):
            if args[0] != "gh":
                return super().run(*args, **kwargs)
            if args[1:3] == ("pr", "list"):
                return "[]"
            if args[1:3] == ("pr", "create"):
                assert "--draft" in args
                assert "Refs #123" in kwargs["stdin"]
                return "https://github.com/org/project/pull/42"
            return ""

    state = tmp_path / "state"
    workspace = GitHubDouble(checkout, state, source)
    (workspace.source / "index.md").write_text(SOURCE + "\nDraft wording.\n", encoding="utf-8")
    resumed = GitHubDouble(checkout, state, source)
    assert resumed.branch() == workspace.branch()
    assert (source / "index.md").read_text(encoding="utf-8") == SOURCE
    changes = resumed.changes()
    assert changes["files"] == ["docs/index.md"]
    with pytest.raises(EditError):
        resumed.start_batch()
    with pytest.raises(EditError):
        resumed.share("stale", "Improve the guide", "")
    url = resumed.share(changes["version"], "Improve the guide", "Refs #123")
    assert url.endswith("/pull/42")
    assert GitHubDouble(checkout, state, source).state()[1]["pr"] == url
    previous = resumed.branch()
    resumed.start_batch()
    assert resumed.branch() != previous
    assert resumed.changes()["files"] == []


def test_installed_editor_reuses_review_state_for_mcp(tmp_path):
    source = tmp_path / "docs"
    source.mkdir()
    path = source / "index.md"
    path.write_text(SOURCE, encoding="utf-8")
    (source / "conf.py").write_text("extensions = ['myst_parser']\n", encoding="utf-8")
    output = tmp_path / "editor"
    output.mkdir()
    site = Site(source, output, ORIGIN, mcp=True)
    assert not site.build()
    app = create_app(site)

    async def scenario():
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN) as client,
        ):

            async def post(action, **values):
                return await client.post("/__editor/api", headers={"Origin": ORIGIN}, json={"action": action, **values})

            async def tool(name, **arguments):
                response = await client.post(
                    "/__editor/mcp",
                    headers={"Accept": "application/json, text/event-stream"},
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {"name": name, "arguments": arguments},
                    },
                )
                assert response.status_code == 200
                result = response.json()["result"]
                assert not result.get("isError"), result
                return result["structuredContent"]

            result = await post(
                "review_create",
                doc="index",
                revision=revision(SOURCE),
                section="steps",
                line="2",
                quote="current instructions",
                block="Read the current instructions.",
                offset="9",
                message="Clarify the steps",
            )
            assert result.status_code == 200, result.text
            comment = result.json()
            assert (await tool("list_comments"))["result"][0]["id"] == comment["id"]
            context = await tool("read_context", comment_id=comment["id"])
            assert context["markdown"].startswith("## Steps")
            proposal = await tool(
                "propose_edit",
                comment_id=comment["id"],
                revision=context["revision"],
                markdown="## Steps\n\nReview the new instructions.",
                summary="Clarify the steps",
            )
            applied = await post("review_apply", comment_id=comment["id"], proposal_id=proposal["proposal"]["id"])
            assert applied.json() == {"page": "/index.html", "preview_error": ""}
            assert "Review the new instructions." in path.read_text(encoding="utf-8")
            assert (await tool("list_comments"))["result"] == []

    asyncio.run(scenario())


def test_pending_agent_turn_survives_restart_and_preserves_a_newer_reply(tmp_path):
    path = tmp_path / "index.md"
    path.write_text(SOURCE, encoding="utf-8")

    def open_board():
        return ReviewBoard(lambda: tmp_path / "reviews.json", lambda _: (path, "/index.html"))

    board = open_board()
    anchor = {"doc": "index", "quote": "current instructions", "block": "Read the current instructions."}
    board.create({**anchor, "message": "Manual", "revision": revision(SOURCE)})
    assert board.pending_agent_turn() is None
    board.on_change = lambda: None
    comment = board.create({**anchor, "message": "Automatic", "revision": revision(SOURCE)})
    pending = board.pending_agent_turn()
    assert pending is not None

    reopened = open_board()
    assert reopened.pending_agent_turn() == pending
    reopened.on_change = lambda: None
    reopened.reply(comment["id"], "Second request", "Reader", notify_agent=True)
    newer = reopened.pending_agent_turn()
    assert newer is not None
    assert newer != pending
    reopened.reply(comment["id"], "Done", "Agent")
    reopened.finish_agent_turn(*pending)
    assert reopened.pending_agent_turn() == newer
    reopened.finish_agent_turn(*newer)
    assert reopened.pending_agent_turn() is None


async def _review_over_events(client):
    async def save(action, **values):
        response = await client.post(
            "/__editor/api", headers={"Origin": str(client.base_url).rstrip("/")}, json={"action": action, **values}
        )
        response.raise_for_status()
        return response.json()

    response = await client.get("/__editor/api", params={"kind": "review", "doc": "index"})
    batch = response.json()["batch"]
    options = (await client.get("/__editor/api", params={"kind": "editor"})).json()
    assert options["mcp"]
    async with client.stream("GET", options["events"]) as stream:
        assert stream.headers["content-type"].startswith("text/event-stream")
        updates = stream.aiter_lines()
        assert await anext(updates) == "data: changed"

        async def delivered(reply):
            async with asyncio.timeout(20):
                async for line in updates:
                    if line != "data: changed":
                        continue
                    page = await client.get("/__editor/api", params={"kind": "review", "doc": "index"})
                    thread = page.json()["comments"][0]
                    if not thread.get("agent_pending"):
                        assert thread["replies"][-1] == {"author": "Agent", "message": reply}
                        return thread
            pytest.fail("The review event stream ended before the agent replied")

        comment = await save(
            "review_create",
            doc="index",
            batch=batch,
            revision=revision(SOURCE),
            quote="current instructions",
            block="Read the current instructions.",
            message="Clarify this",
        )
        assert comment["agent_pending"]
        first = await delivered("Heard: Clarify this")
        assert first["proposal"]["status"] == "pending"
        await save("review_reply", batch=batch, comment_id=comment["id"], message="Thanks")
        second = await delivered("Heard: Thanks")
        assert len(second["replies"]) == 3


@pytest.mark.parametrize("transport", ["http", "stdio"])
def test_acp_pushes_comments_and_configures_mcp(tmp_path, git_checkout, transport):
    checkout, source = git_checkout
    state = tmp_path / "editor state"
    state.mkdir()
    audit = tmp_path / "agent calls.jsonl"
    agent = Path(__file__).parent / "fixtures" / "acp_agent.py"
    workspace = GitWorkspace(checkout, state, source) if transport == "http" else None
    worktree_source = workspace.source if workspace else source

    class TestServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets)
            ready.set()

    with socket.create_server(("127.0.0.1", 0)) as listener:
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        site = Site(
            worktree_source,
            state,
            origin,
            workspace=workspace,
            acp_command=[sys.executable, str(agent), transport, str(audit)],
        )
        assert not site.build()
        ready = asyncio.Event()
        server = TestServer(uvicorn.Config(create_app(site), log_level="warning"))

        async def scenario():
            task = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                await asyncio.wait_for(ready.wait(), 10)
                assert server.started
                assert not audit.exists()
                async with httpx.AsyncClient(base_url=origin, timeout=25, trust_env=False) as client:
                    await _review_over_events(client)
            finally:
                server.should_exit = True
                await task

        asyncio.run(scenario())

    calls = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
    assert [method for method, _ in calls] == ["initialize", "session/new", "session/prompt", "session/prompt"]
    assert calls[1][1]["cwd"] == str(workspace.worktree if workspace else source)
    assert (worktree_source / "index.md").read_text(encoding="utf-8") == SOURCE
