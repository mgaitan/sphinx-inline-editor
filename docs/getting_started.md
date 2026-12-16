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
