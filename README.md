# Sphinx Inline Editor

Edit a MyST article or section in its place on a local Sphinx site.
The editor uses the project's Sphinx configuration and HTML theme. It saves
the Markdown sources directly and rebuilds the preview with cached doctrees.

## Try it in a Sphinx project

Install the editor in the same Python environment as the project's Sphinx
extensions and theme.

```bash
uv pip install git+https://github.com/mgaitan/sphinx-inline-editor
sphinx-inline-editor docs
```

Use the directory containing the project's `conf.py` in place of `docs`.
The editor opens at `http://127.0.0.1:8765`. Use `--port 8766` to run
another project beside it. The preview is available on the same computer.

- **Edit** beside the page title opens the full MyST body in place.
- **Edit** beside a section heading opens that section and its subsections.
- **New page** creates a Markdown page next to the current one and adds it to
  that page's Sphinx table of contents.
- The MyST toolbar adds headings, lists, tables, code, links, admonitions,
  images, and YouTube embeds directly in the draft. Images can come from
  a file, the clipboard, or a URL or path.
- Select a passage to add a comment and view its discussion in a side panel.
  Use `--mcp` to connect an agent manually, or `--acp-command 'fx acp'` to send
  comments to a local ACP agent and configure its MCP connection automatically.
- Use `--git` to collect edits in a separate worktree and open a draft
  GitHub pull request with `gh`.
- **Save** checks whether the file changed since the form opened and writes
  the source before recompiling. If Sphinx reports a problem, the form shows
  it and the saved text stays on disk.

Existing frontmatter stays intact. English and Spanish controls follow the
project's Sphinx language. See the [documentation](https://mgaitan.github.io/sphinx-inline-editor/)
for setup, Git batches, and connecting Sphinx Lens.

## Development

```bash
uv run pytest -q
uv run ruff check .
```
