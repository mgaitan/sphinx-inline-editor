"""Passage comments and revision-checked proposals for MyST pages."""

import json
from collections.abc import Callable, Mapping
from difflib import unified_diff
from pathlib import Path
from typing import Any
from uuid import uuid4

from .sources import EditError, editable_range, ranges, read_source, replace_content, revision, write_source

Record = dict[str, Any]
OFFSET_DIGITS = 4
BLOCK_DIGITS = 5
LINE_DIGITS = 7
PROPOSAL_LIMIT = 1_000_000


def _replace(text: str, line: int | None, content: str, _review: bool) -> str:  # noqa: FBT001
    return replace_content(text, line, content)


def required_text(value: str, limit: int, label: str) -> str:
    """Validate a comment or proposal field against its storage limit."""
    value = value.strip()
    if not value or len(value) > limit:
        msg = f"{label} must contain between 1 and {limit} characters."
        raise EditError(msg)
    return value


class ReviewBoard:
    """Manage anchored discussions under the editor's request lock."""

    def __init__(  # noqa: PLR0913 - hosts can supply document-specific edit rules
        self,
        state_file: Callable[[], Path],
        source_page: Callable[[str], tuple[Path, str]],
        *,
        ensure_editable: Callable[[], None] = lambda: None,
        section_range: Callable[[str, int | None], tuple[int, int]] = editable_range,
        replace: Callable[[str, int | None, str, bool], str] = _replace,
        metadata: Callable[[Path], Mapping[str, object]] = lambda _: {},
    ) -> None:
        """Connect review storage and the host's source edit rules."""
        self.state_file = state_file
        self.source_page = source_page
        self.ensure_editable = ensure_editable
        self.section_range = section_range
        self.replace = replace
        self.metadata = metadata
        self.on_change: Callable[[], None] | None = None

    def _load(self) -> Record:
        path = self.state_file()
        return json.loads(read_source(path)) if path.exists() else {}

    def _store(self, comments: Record) -> None:
        write_source(self.state_file(), json.dumps(comments, ensure_ascii=False, indent=2))
        if self.on_change:
            self.on_change()

    def pending_agent_turn(self) -> tuple[Path, str, str] | None:
        """Return the current batch, thread and token for the next pending turn."""
        path = self.state_file()
        for comment in self._load().values():
            if comment["status"] == "open" and (token := comment.get("agent_turn")):
                return path, comment["id"], token
        return None

    def finish_agent_turn(self, path: Path, comment_id: str, token: str) -> None:
        """Acknowledge a turn without clearing a newer reply on the same thread."""
        if path != self.state_file():
            return
        comments = self._load()
        comment = comments.get(comment_id)
        if comment and comment.get("agent_turn") == token:
            del comment["agent_turn"]
            self._store(comments)

    def _comment(self, comments: Record, comment_id: str) -> Record:
        if comment_id not in comments:
            raise EditError("The comment is outside this batch.", 404)
        return comments[comment_id]

    def _source(self, doc: str) -> tuple[Path, str]:
        path, _ = self.source_page(doc)
        return path, read_source(path)

    def _anchor(self, doc: str, data: Mapping[str, str]) -> Record:
        _, text = self._source(doc)
        if data.get("revision") != revision(text):
            raise EditError(
                "The page has changed. Reload it and select the passage again.",
                409,
            )
        anchor = {
            "quote": required_text(data.get("quote", ""), 4000, "The passage"),
            "block": required_text(data.get("block", ""), 8000, "The text block"),
            "section": data.get("section", ""),
            "line": None,
            "heading": "",
            "revision": revision(text),
            "offset": None,
            "block_index": None,
        }
        quote = " ".join(anchor["quote"].split())
        if quote not in " ".join(anchor["block"].split()):
            raise EditError("Select a passage inside one paragraph, list item, or cell.")
        offset = data.get("offset", "")
        if offset.isascii() and offset.isdecimal() and len(offset) <= OFFSET_DIGITS:
            position = int(offset)
            if anchor["block"].startswith(anchor["quote"], position):
                anchor["offset"] = position
        block_index = data.get("block_index", "")
        if block_index.isascii() and block_index.isdecimal() and len(block_index) <= BLOCK_DIGITS:
            anchor["block_index"] = int(block_index)
        if anchor["section"]:
            line = data.get("line", "")
            if not line.isascii() or not line.isdecimal() or len(line) > LINE_DIGITS:
                raise EditError("The selected section is invalid.")
            position = int(line)
            self.section_range(text, position)
            anchor["line"] = position
            anchor["heading"] = text.splitlines()[position].strip()
        return anchor

    def _line(self, comment: Record, text: str) -> int | None:
        anchor = comment["anchor"]
        if anchor["line"] is None or anchor["revision"] == revision(text):
            return anchor["line"]
        lines = text.splitlines()
        matches = [
            line
            for line, (_, depth) in ranges(text)[1].items()
            if depth > 1 and lines[line].strip() == anchor["heading"]
        ]
        if len(matches) != 1:
            raise EditError(
                "The heading changed or is repeated. Reattach the comment in the editor.",
                409,
            )
        return matches[0]

    def _summary(self, comment: Record, current_revision: str) -> Record:
        proposal = comment.get("proposal")
        return {
            **{key: comment[key] for key in ("id", "doc", "anchor", "message", "replies", "status")},
            **({"agent_pending": True} if self.on_change and comment.get("agent_turn") else {}),
            "proposal": {
                **{key: proposal[key] for key in ("id", "summary", "diff", "status")},
                "stale": proposal["revision"] != current_revision and proposal["status"] == "pending",
            }
            if proposal
            else None,
        }

    def list_comments(self, doc: str = "", *, include_resolved: bool = False) -> list[Record]:
        """List comments and indicate whether their proposals match the source."""
        revisions = {}
        result = []
        for comment in self._load().values():
            if (doc and comment["doc"] != doc) or (not include_resolved and comment["status"] != "open"):
                continue
            path = comment["doc"]
            if path not in revisions:
                try:
                    revisions[path] = revision(self._source(path)[1])
                except EditError:
                    revisions[path] = ""
            result.append(self._summary(comment, revisions[path]))
        return result

    def create(self, data: Mapping[str, str]) -> Record:
        """Save a new thread anchored to the selected passage."""
        self.ensure_editable()
        doc = data.get("doc", "")
        comment_id = uuid4().hex
        comment = {
            "id": comment_id,
            "doc": doc,
            "anchor": self._anchor(doc, data),
            "message": required_text(data.get("message", ""), 6000, "The comment"),
            "status": "open",
            "replies": [],
        }
        comments = self._load()
        if self.on_change:
            comment["agent_turn"] = uuid4().hex
        comments[comment_id] = comment
        self._store(comments)
        return self._summary(comment, comment["anchor"]["revision"])

    def context(self, comment_id: str) -> Record:
        """Return the current MyST fragment and revision for a thread."""
        comment = self._comment(self._load(), comment_id)
        path, text = self._source(comment["doc"])
        line = self._line(comment, text)
        start, end = self.section_range(text, line)
        metadata = self.metadata(path)
        return {
            "comment": self._summary(comment, revision(text)),
            "revision": revision(text),
            "scope": "section" if line is not None else "article",
            "markdown": "".join(text.splitlines(keepends=True)[start:end]),
            "metadata": {key: metadata[key] for key in ("title", "type", "status") if key in metadata},
        }

    def propose(self, comment_id: str, base: str, content: str, summary: str) -> Record:
        """Record a validated replacement and the diff for review."""
        self.ensure_editable()
        comments = self._load()
        comment = self._comment(comments, comment_id)
        if comment["status"] != "open":
            raise EditError("The comment is resolved.", 409)
        path, text = self._source(comment["doc"])
        if base != revision(text):
            raise EditError("The page has changed. Read the comment context before proposing again.", 409)
        if not content.strip() or len(content) > PROPOSAL_LIMIT:
            raise EditError("Include the full MyST for the passage, up to one million characters.")
        updated = self.replace(text, self._line(comment, text), content, False)  # noqa: FBT003
        if updated == text:
            raise EditError("The proposal does not change the source.")
        name = f"{comment['doc']}{path.suffix}"
        proposal = {
            "id": uuid4().hex,
            "revision": base,
            "content": content,
            "summary": required_text(summary, 500, "The summary"),
            "diff": "".join(
                unified_diff(
                    text.splitlines(keepends=True),
                    updated.splitlines(keepends=True),
                    name,
                    name,
                )
            ),
            "status": "pending",
        }
        comment["proposal"] = proposal
        self._store(comments)
        return self._summary(comment, base)

    def reply(self, comment_id: str, message: str, author: str, *, notify_agent: bool = False) -> Record:
        """Append a reply to an open thread."""
        self.ensure_editable()
        comments = self._load()
        comment = self._comment(comments, comment_id)
        if comment["status"] != "open":
            raise EditError("The comment is resolved.", 409)
        comment["replies"].append(
            {
                "author": author,
                "message": required_text(message, 6000, "The reply"),
            }
        )
        if notify_agent and self.on_change:
            comment["agent_turn"] = uuid4().hex
        self._store(comments)
        return {"comment_id": comment_id, "reply": comment["replies"][-1]}

    def proposal_content(self, comment_id: str, proposal_id: str) -> Record:
        """Return the pending proposal for editing in the browser."""
        comment = self._comment(self._load(), comment_id)
        return {"content": self._pending_proposal(comment, proposal_id)["content"]}

    def _pending_proposal(self, comment: Record, proposal_id: str) -> Record:
        proposal = comment.get("proposal")
        if not proposal or proposal["status"] != "pending" or proposal["id"] != proposal_id:
            raise EditError("The proposal changed. Reopen the comment.", 409)
        return proposal

    def read_request(
        self, query: Mapping[str, str], *, batch: str = "", editable: bool = True, validated: bool = False
    ) -> Record:
        """Read the comment rail or a pending proposal for the rendered page."""
        if query.get("kind") == "review_proposal":
            self.ensure_editable()
            return self.proposal_content(query.get("comment_id", ""), query.get("proposal_id", ""))
        doc = query.get("doc", "")
        self.source_page(doc)
        return {
            "comments": self.list_comments(doc, include_resolved=True),
            "batch": batch,
            "editable": editable,
            "validated": validated,
        }

    def write_request(self, form: Mapping[str, str], refresh: Callable[[], str], *, author: str) -> Record:
        """Dispatch review actions, refreshing the preview only after applying one."""
        action = form.get("action", "")
        if action == "review_create":
            return self.create(form)
        if action == "review_reply":
            return self.reply(form.get("comment_id", ""), form.get("message", ""), author, notify_agent=True)
        result = self.decide(action, form)
        if action == "review_apply":
            result["preview_error"] = refresh()
        return result

    def decide(self, action: str, data: Mapping[str, str]) -> Record:
        """Apply or dismiss a pending proposal, or update the comment."""
        self.ensure_editable()
        """List comments and indicate whether their proposals still match the source."""
        comments = self._load()
        comment = self._comment(comments, data.get("comment_id", ""))
        if comment["status"] != "open":
            raise EditError("The comment is resolved.", 409)
        if action == "review_reanchor":
            comment["anchor"] = self._anchor(comment["doc"], data)
            if comment.get("proposal") and comment["proposal"]["status"] == "pending":
                comment["proposal"]["status"] = "discarded"
        elif action == "review_resolve":
            comment["status"] = "resolved"
            comment.pop("agent_turn", None)
            if comment.get("proposal") and comment["proposal"]["status"] == "pending":
                comment["proposal"]["status"] = "discarded"
        elif action in {"review_apply", "review_discard", "review_adjust"}:
            proposal = self._pending_proposal(comment, data.get("proposal_id", ""))
            if action == "review_adjust":
                return self.propose(
                    comment["id"],
                    proposal["revision"],
                    data.get("content", ""),
                    proposal["summary"],
                )
            if action == "review_discard":
                proposal["status"] = "discarded"
            else:
                return self._apply(comment, proposal, comments, needs_review=data.get("review") == "on")
        else:
            raise EditError("Unknown review action.", 404)
        self._store(comments)
        return {}

    def _apply(self, comment: Record, proposal: Record, comments: Record, *, needs_review: bool) -> Record:
        path, text = self._source(comment["doc"])
        if proposal["revision"] != revision(text):
            raise EditError(
                "The page has changed since the proposal. Ask for a new proposal.",
                409,
            )
        updated = self.replace(
            text,
            self._line(comment, text),
            proposal["content"],
            needs_review,
        )
        write_source(path, updated)
        try:
            proposal["status"] = "applied"
            comment["status"] = "resolved"
            comment.pop("agent_turn", None)
            self._store(comments)
        except OSError:
            write_source(path, text)
            raise
        return {"page": self.source_page(comment["doc"])[1]}
