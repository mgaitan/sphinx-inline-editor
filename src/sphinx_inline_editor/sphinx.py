"""Sphinx helpers for embedding the installed editor in a local preview."""

import json
from pathlib import Path

from docutils import nodes
from sphinx.application import Sphinx

from .sources import ranges, read_source, revision


def inject_editor(app: Sphinx, pagename: str, doctree: nodes.document | None, script: str) -> None:
    """Add the host script and a source snapshot for the current HTML page."""
    source = Path(app.srcdir).resolve()
    doc = ""
    checksum = ""
    sections = {}
    if doctree is not None:
        path = Path(app.env.doc2path(pagename))
        if path.suffix == ".md" and path == path.resolve() and path.is_relative_to(source):
            doc = pagename
            text = read_source(path)
            checksum = revision(text)
            _, headings = ranges(text)
            for section in doctree.findall(nodes.section):
                line = (section.line or 0) - 1
                if section.source == str(path) and section["ids"] and line in headings and headings[line][1] > 1:
                    sections[section["ids"][0]] = line
    app.add_js_file(
        script,
        loading_method="defer",
        **{
            "data-doc": doc,
            "data-revision": checksum,
            "data-language": app.config.language or "en",
            "data-sections": json.dumps(sections),
        },
    )
