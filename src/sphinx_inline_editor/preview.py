"""Build the project's Sphinx HTML with controls only in the local output."""

import json
import sys
from pathlib import Path

from docutils import nodes
from sphinx.application import Sphinx

from .sources import ranges, read_source, revision


def build(source: Path, directory: Path, origin: str) -> int:
    app = Sphinx(
        srcdir=source,
        confdir=source,
        outdir=directory / "html",
        doctreedir=directory / "doctrees",
        buildername="html",
        warningiserror=True,
    )

    def add_editor(app, pagename, _template, _context, doctree):
        doc = ""
        checksum = ""
        sections = {}
        if doctree is not None:
            path = Path(app.env.doc2path(pagename))
            if (
                path.suffix == ".md"
                and path == path.resolve()
                and path.is_relative_to(source)
            ):
                doc = pagename
                text = read_source(path)
                checksum = revision(text)
                _, headings = ranges(text)
                for section in doctree.findall(nodes.section):
                    line = (section.line or 0) - 1
                    if (
                        section.source == str(path)
                        and section["ids"]
                        and line in headings
                        and headings[line][1] > 1
                    ):
                        sections[section["ids"][0]] = line
        app.add_js_file(
            origin + "/__editor/editor.js",
            loading_method="defer",
            **{
                "data-doc": doc,
                "data-revision": checksum,
                "data-language": app.config.language or "en",
                "data-sections": json.dumps(sections),
            },
        )

    app.connect("html-page-context", add_editor)
    app.build()
    pages = {}
    for name in sorted(app.env.found_docs):
        path = Path(app.env.doc2path(name))
        if (
            path.suffix == ".md"
            and path == path.resolve()
            and path.is_relative_to(source)
        ):
            pages[name] = {
                "path": path.relative_to(source).as_posix(),
                "url": "/" + app.builder.get_target_uri(name),
            }
    (directory / "manifest.json").write_text(
        json.dumps(
            {
                "home": "/" + app.builder.get_target_uri(app.config.root_doc),
                "pages": pages,
            }
        ),
        encoding="utf-8",
    )
    return app.statuscode


if __name__ == "__main__":
    source, directory, origin = sys.argv[1:]
    raise SystemExit(build(Path(source), Path(directory), origin))
