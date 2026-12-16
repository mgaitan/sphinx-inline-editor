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

The editor writes to the checkout. Review the resulting changes with
`git diff`.
