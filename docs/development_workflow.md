# Development Workflow (How-to)

This guide covers the most common maintenance tasks.

## Use the pinned Python

The generated `.python-version` records the exact Python interpreter that ran
Copier. `uv` uses this file automatically, and template updates preserve it.

## Run local QA before pushing

```bash
make qa
make test
```

CI skips Python linting and tests for Markdown-only changes. Workflow linting runs only when files under `.github/workflows/` change.

If `prek` is not installed, install it once with:

```bash
uv tool install prek
```

## Update dependencies safely

This template uses `uv` groups and cooldown windows.
Dependabot checks Python dependencies (including all `uv` groups and the build
backend) and GitHub Actions every Monday at a random time assigned by GitHub.
No fixed `time` is configured, so generated repositories do not share a forced
start time. Minor and patch version
updates are grouped per ecosystem; major updates remain separate. Security
updates use separate groups and are triggered independently of that schedule.
All updates target this repository's default branch.

New repositories created through `gh` automatically enable Dependabot alerts,
the dependency graph, and security updates. To enable these settings on an
existing repository or retry setup, authenticate `gh` with repository admin
access and run:

```bash
make dependabot
```

The command is idempotent and reports permission or policy failures. Fine-grained
tokens need repository **Administration: write**. You can also opt in during a
template update with `uvx python-package-copier-template --configure-dependabot .`
or `copier update --trust --data gh_dependabot_configure=true .`; this choice is
not saved for future updates. Commit and push `.github/dependabot.yml` to the
default branch to activate scheduled version updates.

After dependency changes:

```bash
uv sync
make qa
make test
```

Commit `uv.lock` for reproducible development and CI, even for a library; it does
not constrain dependencies for consumers of the published package. The local
`uv-lock` prek hook runs `uv lock` when `pyproject.toml`, `uv.toml`, or `uv.lock`
changes. If it updates the lockfile, review and stage the changes before retrying
the commit. CI checks `uv lock --check` directly in the existing QA job, before
running project commands; prek is not needed for that check. The template-update
workflow regenerates the lockfile after Copier and includes it in its PR.

## Protect main

New GitHub repositories created by the template automatically receive a
`python-package-template-main` branch ruleset after the initial push. It requires
PRs into `main` even for administrators, blocks force pushes and deletion, and
requires review conversations to be resolved. No approval is required, so solo
maintainers can merge their own PRs. The baseline does not require specific CI
checks because some jobs are conditional; existing stricter rules still apply.
Tags and `release/*` branches are not restricted, and releases have no bypass.

Reusing or updating an existing repository leaves GitHub protection unchanged
unless you opt in with `uvx python-package-copier-template --configure-main-protection .`
or `copier update --trust --data gh_main_protection_configure=true .`.
This choice is not saved for future updates. To configure protection separately
or retry failed setup, run:

```bash
make protect-main
```

The command resolves the current repository with `gh repo view`. You can also
run `sh .github/configure-main-protection.sh OWNER/REPO`. Repeated runs update
only the named ruleset, resetting its manual edits to this baseline; other
rulesets and classic branch protection are preserved.

Authenticate `gh` with repository admin access; fine-grained tokens need
**Administration: write**. Rulesets are available for public repositories on
Free plans; private repositories need an eligible paid plan. Organization
policies may also restrict setup. Automatic setup warns and continues on
failure; explicit updates and `make protect-main` fail visibly. See
[GitHub's rulesets documentation](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets).

## Prepare a release

Start from a clean, up-to-date `main` and run the project checks first. Then prepare a version-bump PR:

```bash
make qa
make release-pr BUMP=minor
```

`BUMP` accepts `patch`, `minor`, or `major` and defaults to `minor`. The target
opens a `release/<version>` PR with generated release notes in its body. Edit and
review the version and notes before merging. Merging runs `cd.yml` on the integrated
commit: build, attest, publish to PyPI, then create the GitHub release and tag from
the reviewed PR body. Existing tags are refused rather than moved or reused.
No draft release or manual tag is needed; unmerged PRs never publish. Manual
workflow dispatch remains documentation-only.

### Verify release attestations

Each wheel and source distribution has a PEP 740 publish attestation signed
through Sigstore and uploaded to PyPI with the package.

Verify a published artifact by passing its PyPI file URL:

```bash
uvx pypi-attestations verify pypi \
  --repository https://github.com/mgaitan/sphinx-inline-editor \
  https://files.pythonhosted.org/path/to/distribution.whl
```

## Preview documentation in pull requests

When docs files change in a PR, CI deploys a preview to:

```text
https://mgaitan.github.io/sphinx-inline-editor/_preview/pr-<PR_NUMBER>/
```

If needed, dispatch docs publishing manually:

```bash
gh workflow run cd.yml --ref main
```

`gh` authentication can use {term}`GH_TOKEN`.

## Embed the editor in a local application

Serve `sphinx_inline_editor.STATIC_DIRECTORY` from the same origin as your
editor. In a Sphinx HTML page context hook, call
`sphinx_inline_editor.sphinx.inject_editor` with the URL of your entry
script. Pass that script's dataset to `mountEditor` from `editor-ui.js`.
The installed editor creates the edit controls and runs the MyST form.
Supply `loadPage` and `savePage` to read and write through the host, and
`editFields` or `createPage` to add host-specific fields or creation rules.
For a custom draft form, the returned editor provides `openForm` and
`formatMyST`. Pass `allowUploads: false` to `formatMyST` if that draft
can reference existing images only.

On the server, use `sphinx_inline_editor.http.editor_route` with your read
and write handlers to enforce the preview origin and parse editor requests.
Wrap your source write with `uploaded_images` from
`sphinx_inline_editor.images` so the files are written beside the document and
rolled back if saving its Markdown fails.

Use `GitWorkspace` from `sphinx_inline_editor.git` for batches and draft
pull requests. A host can override `check_before_share` and supply
`extra_files` for generated files that belong in its pull requests.
`ReviewBoard` from `sphinx_inline_editor.review` connects comments to the
host's source edits. Mount the browser review UI with `mountReview` from
`review.js` and the Git controls with `mountGit` from `git.js`.

### Dispatch review activity over ACP

An embedding application can use `sphinx_inline_editor.dispatch.AgentDispatch`
with its `ReviewBoard`, shared request lock, agent argument list, worktree path,
and loopback MCP URL. Enter `dispatch.lifespan()` inside the MCP lifespan.
Expose `dispatch.events` as a same-origin GET route and pass its URL as the
`events` option to `mountReview`. Use `ReviewBoard.write_request` for browser
comments and replies. MCP replies use `ReviewBoard.reply` with its default
arguments so they update the browser without scheduling another turn. A host
that reuses one worktree across batches should guard switching and sharing
with `dispatch.active` under the request lock.

The dispatch worker wakes after a saved comment and runs one prompt at a time.
The pending turn lives in the review file. Multiple replies to the same thread
can be handled together, and a reply saved during a turn schedules another
turn. The worker opens one ACP session per active batch and starts a fresh
session after a connection failure. It passes the current worktree and local
MCP server when opening a session. Agents that advertise MCP HTTP support
get the Streamable HTTP URL. Other agents get a packaged stdio bridge that
forwards tool calls to the same endpoint. The editor cancels permission
requests that require an interactive decision. See the
[ACP session setup specification](https://agentclientprotocol.com/protocol/v1/session-setup#mcp-servers).

## Connect Sphinx Lens to the editorial worktree

Install Sphinx Lens in your project when you want agents to look up
documentation alongside comments. Build the Lens index from the editorial
worktree printed by the editor, so saved drafts are included. Run Sphinx Lens
from that worktree or configure its MCP separately against the generated
index.

An embedding application can serve both sets of tools over one connection.
`sphinx_inline_editor.review_mcp.create_mcp` returns a FastMCP server. Register
your Lens tools on that server before calling `streamable_http_app()`.
Point the Lens tools at `workspace.source` and refresh their index after
a source save or before a query. Pass that server's URL to `AgentDispatch`
to give the ACP session both sets of tools.
