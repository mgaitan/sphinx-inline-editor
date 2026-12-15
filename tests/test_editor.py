import asyncio

import httpx
import pytest

from sphinx_inline_editor.app import Site, create_app
from sphinx_inline_editor.sources import (
    EditError,
    add_toctree_entry,
    ranges,
    replace_content,
)

ORIGIN = "http://127.0.0.1:8765"
GUIDE = """---
audience: operators
---

# Guide

Introduction.

(first)=
## First step

Original wording.

:::{note}
## Inside the note
:::

(second)=
## Second step

Outside the selection.
"""


def test_section_replacement_preserves_metadata_and_the_next_label():
    first = GUIDE.splitlines().index("## First step")
    assert len(ranges(GUIDE)[1]) == 3
    edited = replace_content(GUIDE, first, "## First step\n\nNew wording.\n")
    assert edited.startswith("---\naudience: operators\n---\n")
    assert "Introduction." in edited
    assert "New wording.\n\n(second)=\n## Second step" in edited
    with pytest.raises(EditError):
        replace_content(GUIDE, first, "# Higher-level heading")


def test_new_entry_joins_an_existing_toctree_or_uses_its_glob():
    fence = chr(96) * 3
    plain = f"# Guide\n\n{fence}{{toctree}}\n:caption: Guides\n\nprevious\n{fence}\n"
    assert add_toctree_entry(plain, "guide", "new") == plain.replace(
        "previous\n", "previous\nnew\n"
    )
    wildcard = "# Guide\n\n:::{toctree}\n:glob:\n\n*\n:::\n"
    assert add_toctree_entry(wildcard, "guide", "new") == wildcard


@pytest.mark.parametrize("theme", ["alabaster", "sphinx_book_theme"])
def test_real_sphinx_project_can_edit_and_create_without_config_changes(
    tmp_path, theme
):
    source = tmp_path / "docs"
    source.mkdir()
    config = (
        "extensions = ['myst_parser']\n"
        "root_doc = 'manual'\n"
        "language = 'es'\n"
        "myst_enable_extensions = ['colon_fence']\n"
        f"html_theme = '{theme}'\n"
    )
    (source / "conf.py").write_text(config, encoding="utf-8")
    (source / "manual.md").write_text(
        "# Manual\n\n:::{toctree}\n\nguide\nlegacy\n:::\n", encoding="utf-8"
    )
    (source / "guide.md").write_text(GUIDE, encoding="utf-8")
    (source / "legacy.rst").write_text("Legacy\n======\n", encoding="utf-8")
    output = tmp_path / "editor"
    output.mkdir()
    site = Site(source, output, ORIGIN)
    assert not site.build()
    assert site.manifest()["home"] == "/manual.html"

    async def scenario():
        app = create_app(site)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=ORIGIN,
            follow_redirects=True,
        ) as client:
            api = "/__editor/api"
            home = await client.get("/")
            assert home.status_code == 200 and str(home.url).endswith("/manual.html")
            html = await client.get("/guide.html")
            assert 'data-doc="guide"' in html.text and 'data-language="es"' in html.text
            assert "/__editor/editor.js" in html.text
            legacy = await client.get(api, params={"doc": "legacy"})
            assert legacy.status_code == 404
            source_info = (await client.get(api, params={"doc": "guide"})).json()
            assert source_info["content"].lstrip().startswith("# Guide")
            save = {
                "action": "save",
                "doc": "guide",
                "revision": source_info["revision"],
                "content": source_info["content"].replace(
                    "Original wording.", "Edited wording."
                ),
            }
            assert (
                await client.post(
                    api, json=save, headers={"Origin": "https://example.org"}
                )
            ).status_code == 403
            saved = (
                await client.post(api, json=save, headers={"Origin": ORIGIN})
            ).json()
            assert saved["preview_error"] == "", saved
            assert "Edited wording." in (await client.get("/guide.html")).text
            assert (
                await client.post(api, json=save, headers={"Origin": ORIGIN})
            ).status_code == 409
            parent = (await client.get(api, params={"doc": "manual"})).json()
            created = (
                await client.post(
                    api,
                    headers={"Origin": ORIGIN},
                    json={
                        "action": "create",
                        "doc": "manual",
                        "revision": parent["revision"],
                        "title": "New chapter",
                        "content": "This article lives in this Sphinx project.",
                    },
                )
            ).json()
            assert (
                created["page"] == "/new-chapter.html"
                and created["preview_error"] == ""
            ), created
            assert "new-chapter.html" in (await client.get("/manual.html")).text
            assert (
                "This article lives in this Sphinx project."
                in (await client.get(created["page"])).text
            )
            assert (source / "conf.py").read_text(encoding="utf-8") == config
            assert list(source.glob("*.md")) and not (source / "_build").exists()

    asyncio.run(scenario())
