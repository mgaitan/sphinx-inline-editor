"""MyST source ranges and updates independent of a documentation project."""

import posixpath
import re
import unicodedata
from fnmatch import fnmatchcase
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from markdown_it.renderer import RendererHTML
from myst_parser.config.main import MdParserConfig
from myst_parser.parsers.mdit import create_md_parser

PARSER = create_md_parser(MdParserConfig(enable_extensions={"colon_fence"}), RendererHTML)


class EditError(ValueError):
    """Report a source-editing failure to the browser."""

    def __init__(self, message: str, status: int = 400) -> None:
        """Store the error message and response status."""
        super().__init__(message)
        self.status = status


def revision(text: str) -> str:
    """Identify the source snapshot opened by the editor."""
    return sha256(text.encode("utf-8")).hexdigest()


def read_source(path: Path) -> str:
    """Read the source with its original line endings."""
    return path.read_bytes().decode("utf-8")


def write_source(path: Path, text: str) -> None:
    """Replace the source atomically and preserve its permissions."""
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(text.encode("utf-8"))
            file.close()
            temporary.chmod(path.stat().st_mode & 0o777 if path.exists() else 0o644)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def ranges(text: str) -> tuple[int, dict[int, tuple[int, int]]]:
    """Find the frontmatter and the source lines of each section."""
    tokens = PARSER.parse(text)
    boundary = tokens[0].map[1] if tokens and tokens[0].type == "front_matter" and tokens[0].map else 0
    sections = {}
    end = len(text.splitlines())
    for index, token in enumerate(tokens):
        if token.type != "heading_open" or token.level != 0 or not token.map:
            continue
        start = token.map[0]
        depth = int(token.tag[1:])
        previous_label = start
        for previous in reversed(tokens[:index]):
            if previous.type != "myst_target" or not previous.map:
                break
            previous_label = previous.map[0]
        for line, (stop, other_depth) in sections.items():
            if stop == end and other_depth >= depth:
                sections[line] = (previous_label, other_depth)
        sections[start] = (end, depth)
    return boundary, sections


def editable_range(text: str, line: int | None) -> tuple[int, int]:
    """Resolve the Markdown body or the selected section."""
    boundary, sections = ranges(text)
    if line is None:
        return boundary, len(text.splitlines())
    if line not in sections or sections[line][1] == 1:
        raise EditError("The section has changed. Reload the page before editing it.", 409)
    return line, sections[line][0]


def replace_content(text: str, line: int | None, replacement: str) -> str:
    """Splice the draft into its source while preserving adjacent sections."""
    start, end = editable_range(text, line)
    lines = text.splitlines(keepends=True)
    replacement = replacement.replace("\r\n", "\n").replace("\r", "\n")
    if replacement == "".join(lines[start:end]).replace("\r\n", "\n"):
        return text
    frontmatter, sections = ranges(replacement)
    if frontmatter:
        raise EditError("Edit the MyST body. The page metadata stays in place.")
    if line is not None:
        depth = ranges(text)[1][line][1]
        if sections.get(0, (0, 0))[1] != depth or any(
            other_depth <= depth for offset, (_, other_depth) in sections.items() if offset
        ):
            raise EditError("Start the replacement with one heading at the original level.")
    if "".join(lines[end:]) and not replacement.endswith("\n\n"):
        replacement = replacement.rstrip("\n") + "\n\n"
    elif replacement and not replacement.endswith("\n"):
        replacement += "\n"
    if "\r\n" in text:
        replacement = replacement.replace("\n", "\r\n")
    return "".join(lines[:start]) + replacement + "".join(lines[end:])


def add_toctree_entry(text: str, parent_doc: str, slug: str) -> str:
    """Link a new page from the parent document's table of contents."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    first_tree_end = None
    for token in PARSER.parse(text):
        if (
            token.type not in {"fence", "colon_fence"}
            or token.level != 0
            or token.info.strip() != "{toctree}"
            or not token.map
        ):
            continue
        content = [line.strip() for line in token.content.splitlines()]
        if ":glob:" in content:
            for pattern in content:
                target = (
                    slug if not pattern.startswith("/") else "/" + posixpath.join(posixpath.dirname(parent_doc), slug)
                )
                if pattern and not pattern.startswith(":") and fnmatchcase(target, pattern):
                    return text
            continue
        if first_tree_end is None:
            end = token.map[1] - 1
            if lines[end].lstrip().startswith(token.markup):
                first_tree_end = end
    if first_tree_end is not None:
        lines.insert(first_tree_end, slug + newline)
        return "".join(lines)
    fence = chr(96) * 3
    return text.rstrip() + f"{newline}{newline}{fence}{{toctree}}{newline}{slug}{newline}{fence}{newline}"


def new_page(parent: Path, parent_doc: str, title: str, body: str) -> Path:
    """Save a new page and its parent navigation entry."""
    title = title.strip()
    if not title or "\n" in title or "\r" in title or not body.strip():
        raise EditError("Enter a one-line title and the page content.")
    slug = (
        re.sub(
            r"[^a-z0-9]+",
            "-",
            unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower(),
        )
        .strip("-")[:100]
        .rstrip("-")
    )
    if not slug:
        raise EditError("The title needs a letter or number for the page filename.")
    path = parent.with_name(slug + ".md")
    if path.exists() or path.is_symlink():
        raise EditError("A page with this filename already exists.", 409)
    frontmatter, headings = ranges(body)
    if frontmatter or any(depth == 1 for _, depth in headings.values()):
        raise EditError("The form adds the title. Use second-level headings for the body.")
    escaped = re.sub(r"([\\\[\]\x60*_<>~#&])", r"\\\1", title)
    original = read_source(parent)
    index = add_toctree_entry(original, parent_doc, slug)
    write_source(path, f"# {escaped}\n\n{body.strip()}\n")
    try:
        if index != original:
            write_source(parent, index)
    except OSError:
        path.unlink()
        raise
    return path
