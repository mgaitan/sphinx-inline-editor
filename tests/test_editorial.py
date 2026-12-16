import asyncio
import subprocess

import httpx
import pytest

from sphinx_inline_editor.app import Site, create_app
from sphinx_inline_editor.git import GitWorkspace
from sphinx_inline_editor.sources import EditError, revision

ORIGIN = "http://127.0.0.1:8765"
SOURCE = "# Guide\n\n## Steps\n\nRead the current instructions.\n"


def test_git_worktree_resume_and_share(tmp_path, monkeypatch):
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
    git("add", ".")
    git("commit", "-m", "Initial documentation")
    remote = tmp_path / "remote.git"
    git("clone", "--bare", str(checkout), str(remote))
    git("remote", "add", "origin", str(remote))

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
