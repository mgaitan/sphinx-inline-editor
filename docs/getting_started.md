# Getting started

This tutorial uses the editor's own Sphinx documentation as a project you can
edit from a local checkout.

```bash
uv sync --group docs
uv run --group docs sphinx-inline-editor docs
```

Open the URL printed by the command. Navigate to the configuration page and
select **Edit** beside a section title. Change the MyST and select **Save** to
see the updated page. **Cancel** restores the rendered section.

The toolbar sits at the top of the editor. Hover over an icon to see its name.
You can format a selection, turn lines into a bulleted or numbered list, or
insert a heading, quote, code block, separator, or table. Open **Admonition**
and select a type such as **Note** or **Warning** to insert it immediately.

Choose **Image** to pick a file or use an existing URL or path. You can also
paste an image from the clipboard directly into the editor. Replace the
selected alternative text with a short description. Uploads accept PNG,
JPEG, GIF, and WebP files up to 5 MB each and 15 MB per save. The editor
copies referenced uploads into an `images/` folder beside the source when
you save the article.

For **Link** and **YouTube**, paste the URL and press Enter. The toolbar
inserts the source and lets you edit the link text or video title. Select
**Save** to see the rendered result.

The editor writes to the checkout. Review the resulting changes with
`git diff`.

## Review a passage with an agent

Select text inside a paragraph, list item, or table cell. Choose **Add
comment** beside the selection and write your comment in the side panel.
Use the marker beside a highlighted passage to open its thread. The
**Comments** button lists all threads, including resolved ones.
To move a thread, choose **Reattach** in its panel, select a new passage,
and choose **Move comment** there.

### Send comments to an agent automatically

Pass the command that starts your agent in ACP stdio mode. If you use `fx`,
this command assumes you have already set up its provider.

```bash
sphinx-inline-editor docs --acp-command 'fx acp'
```

Use the ACP command and arguments for your own agent. Quote them as one value
for `--acp-command`. The editor starts the program directly and passes the
local review MCP to the agent when it opens the session. Set up any required
agent login before starting the editor. Use a command you trust to run locally
with your account's access.

Save a new comment or write a reply in the browser. The agent gets a turn
automatically and can read the thread via MCP. Its reply or proposal appears
in the open thread. Review the diff before applying a proposal. Comments saved
before you enabled ACP stay available for manual review. Reply to an existing
thread to ask the ACP agent to look at it.

Add `--git` to give the agent the same editorial worktree as the editor. With
plain local editing, the agent starts in the Sphinx source directory. The
editor keeps interrupted turns pending and retries them when possible. A turn
interrupted after the agent replied may be delivered again.

### Connect an agent manually with MCP

Start the editor with `--mcp` to let a local agent join the review. Configure
the agent to use the editor URL followed by `/__editor/mcp` with Streamable
HTTP. Use **Copy request for agent** in a thread to give the agent its comment
ID. The agent can read the current fragment, reply, or propose an edit. Review
the proposal's diff in the thread, then apply it or leave another reply.

## Share a Git batch

Start the editor from your Git checkout with:

```bash
sphinx-inline-editor docs --git --mcp
```

The editor opens a separate worktree using `origin/main`. Use `--base` to
choose a different branch and `--check` to run a project command before
sharing. Restarting resumes the same batch. `--state-dir` selects where the
editor stores its worktree and comments.

Log in with `gh auth login` and configure Git push access for your checkout.
Open **Share local changes**, review the file list, and enter a title. The
editor builds the preview, runs the configured check, and opens a draft
pull request. **Start another batch** starts from the current remote branch.
