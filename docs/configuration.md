# Configuration

Run the editor with the source directory containing `conf.py`.

| Argument | Behavior |
| --- | --- |
| `SOURCE` | Sphinx source directory containing the MyST files and project configuration. |
| `--port PORT` | Local HTTP port. The default is 8765. |
| `--no-open` | Print the address without opening a browser. |
| `--git` | Edit in a separate worktree and share changes in a draft GitHub pull request. |
| `--base BRANCH` | Remote branch used for new batches. The default is `main`. |
| `--check COMMAND` | Command to run inside the Git worktree before sharing. |
| `--mcp` | Expose review tools over Streamable HTTP at `/__editor/mcp`. |
| `--acp-command COMMAND` | Run a local ACP agent when a reader comments or replies. Enables `--mcp` automatically. |
| `--state-dir PATH` | Directory for comments and Git batches. |

## Development environment

```{glossary}
PYTHONPATH
  Python import search path.

GH_TOKEN
  Token consumed by the GitHub CLI (`gh`) for authenticated API operations.
  Useful for non-interactive runs such as manual workflow dispatch from CI or scripts.

GITHUB_TOKEN
  Ephemeral token automatically injected by GitHub Actions jobs.
  Used by workflows to interact with repository APIs with job-scoped permissions.

UV_MALWARE_CHECK
  Enables uv's preview lockfile scan against malicious-package advisories from OSV.
  Make targets and GitHub Actions set it to `1`, causing syncs to stop when a locked dependency matches a known malware advisory.

NO_COLOR
  De-facto standard variable used by CLI tools to disable ANSI colors.
  Prefer this for plain-text logs where color escape sequences are undesirable.

FORCE_COLOR
  Variable used by many CLIs to force color output even in non-interactive contexts.
  Use only when colorized logs improve readability and your environment strips correctly.
```
