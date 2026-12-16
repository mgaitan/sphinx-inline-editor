"""Build the project's Sphinx HTML with controls only in the local output."""

import json
import sys
from pathlib import Path

from docutils import nodes
from sphinx.application import Sphinx

from .sphinx import inject_editor


def build(source: Path, directory: Path, origin: str) -> int:
    """Generate HTML controls and record the editable Sphinx documents."""
    app = Sphinx(
        srcdir=source,
        confdir=source,
        outdir=directory / "html",
        doctreedir=directory / "doctrees",
        buildername="html",
        warningiserror=True,
    )

    def add_editor(
        app: Sphinx, pagename: str, _template: str, _context: dict[str, object], doctree: nodes.document | None
    ) -> None:
        inject_editor(app, pagename, doctree, origin + "/__editor/editor.js")

    app.connect("html-page-context", add_editor)
    app.build()
    pages = {}
    for name in sorted(app.env.found_docs):
        path = Path(app.env.doc2path(name))
        if path.suffix == ".md" and path == path.resolve() and path.is_relative_to(source):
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
