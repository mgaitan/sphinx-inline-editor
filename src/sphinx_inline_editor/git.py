"""Local Git worktrees and draft GitHub pull requests for editorial batches."""

import json
import re
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path
from threading import RLock
from uuid import uuid4

from .images import IMAGE_NAME
from .sources import EditError, revision, write_source

TITLE_LIMIT = 150


class GitWorkspace:
    """Keep one resumable editorial batch in a separate Git worktree."""

    branch_prefix = "docs-edit-"
    extra_files: tuple[str, ...] = ()
    ignored_paths: tuple[str, ...] = ()

    def __init__(  # noqa: PLR0913 - repository and validation settings
        self,
        checkout: Path,
        directory: Path,
        source: Path,
        *,
        base: str = "main",
        repository: str = "",
        check: tuple[str, ...] = (),
    ) -> None:
        """Open or initialize an editorial worktree for a source directory."""
        self.checkout = checkout.resolve()
        self.directory = directory.resolve()
        self.worktree = self.directory / "worktree"
        self.source_relative = source.resolve().relative_to(self.checkout)
        self.source = self.worktree / self.source_relative
        self.base = base
        self.repository = repository
        self.check = check
        self.batch_lock = RLock()
        self.directory.mkdir(parents=True, exist_ok=True)
        if not self.worktree.exists():
            self.start_batch()
        self.state()

    def run(
        self, *args: str, cwd: Path | None = None, stdin: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        """Run a command in the checkout or the editorial worktree."""
        try:
            result = subprocess.run(  # noqa: S603 - this host supplies the command and arguments
                args,
                cwd=cwd or self.worktree,
                input=stdin,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=True,
                env=env,
            )
        except subprocess.CalledProcessError as error:
            detail = (error.stdout + "\n" + error.stderr).strip()
            raise EditError(f"{' '.join(args[:2])} failed.\n{detail[-6000:]}", 422) from error
        return result.stdout

    def git(self, *args: str, cwd: Path | None = None) -> str:
        """Run Git in the selected checkout."""
        return self.run("git", *args, cwd=cwd)

    def branch(self) -> str:
        """Return the current editorial batch name."""
        branch = self.git("branch", "--show-current").strip()
        if not re.fullmatch(re.escape(self.branch_prefix) + r"[a-f0-9]{12}", branch):
            raise EditError("The editorial worktree is not on a valid batch branch.")
        return branch

    def state(self) -> tuple[Path, dict[str, str]]:
        """Read or initialize the state of the current batch."""
        path = self.directory / f"{self.branch()}.json"
        if not path.exists():
            write_source(path, json.dumps({"base": self.git("rev-parse", "HEAD").strip()}))
        return path, json.loads(path.read_text(encoding="utf-8"))

    def start_batch(self) -> None:
        """Start a fresh batch from the configured remote branch."""
        exists = self.worktree.exists()
        branch = self.branch_prefix + uuid4().hex[:12]
        with self.batch_lock:
            if exists and (not self.state()[1].get("pr") or self.git("status", "--porcelain")):
                raise EditError("Share the current batch before starting another one.", 409)
            self.git("fetch", "origin", self.base, cwd=self.checkout)
            base = self.git("rev-parse", "FETCH_HEAD", cwd=self.checkout).strip()
            if exists:
                self.git("switch", "-c", branch, base)
                for name in ("html", "doctrees"):
                    directory = self.directory / name
                    if directory.is_dir():
                        shutil.rmtree(directory)
            else:
                self.git(
                    "worktree",
                    "add",
                    "-b",
                    branch,
                    str(self.worktree),
                    base,
                    cwd=self.checkout,
                )

    def ensure_editable(self) -> None:
        """Reject changes to a batch that already has a pull request."""
        if self.state()[1].get("pr"):
            raise EditError("This batch was shared. Start another one to continue editing.", 409)

    def checked_file(self, name: str) -> Path:
        """Allow regular MyST sources and uploaded images under the Sphinx source tree."""
        path = self.worktree / name
        relative = path.relative_to(self.source) if path.is_relative_to(self.source) else None
        if relative and path.resolve() == path and path.is_file():
            image = relative.parent.name == "images" and IMAGE_NAME.fullmatch(path.name)
            if path.suffix == ".md" or image:
                return path
        msg = f"{name} is outside the editable sources and images."
        raise EditError(msg, 409)

    def changes(self) -> dict:
        """List editable files with a version that detects changes before publication."""
        _, state = self.state()
        tracked = self.git("diff", "--name-only", "--no-renames", "-z", state["base"])
        untracked = self.git("ls-files", "--others", "--exclude-standard", "-z", "--", ".", *self.ignored_paths)
        files = sorted(set(tracked.split("\0") + untracked.split("\0")) - {"", *self.extra_files})
        listed = [(name, sha256(self.checked_file(name).read_bytes()).hexdigest()) for name in files]
        return {"files": files, "version": revision(json.dumps([self.branch(), listed])), "pr": state.get("pr", "")}

    def check_before_share(self) -> str:
        """Run project checks and return a note for the pull request."""
        if not self.check:
            return ""
        self.run(*self.check)
        return "The configured project check passed."

    def share(self, version: str, title: str, issues: str) -> str:
        """Validate, commit, push and open a draft PR for the displayed batch."""
        title = title.strip()
        if not title or len(title) > TITLE_LIMIT or "\n" in title or "\r" in title:
            msg = "Enter a short pull request title."
            raise EditError(msg)
        state_path, state = self.state()
        if state.get("pr"):
            return state["pr"]
        changes = self.changes()
        if version != changes["version"] or not changes["files"]:
            raise EditError(
                "The batch changed. Review its files again before sharing.",
                409,
            )
        relations = [line.strip() for line in issues.splitlines() if line.strip()]
        if any(not re.fullmatch(r"(Fixes|Refs) #[1-9][0-9]*", line) for line in relations):
            raise EditError("Use one Fixes #123 or Refs #123 line per issue.")
        branch = self.branch()
        self.run("gh", "auth", "status", "--hostname", "github.com")
        with self.batch_lock:
            checks = self.check_before_share()
        if self.changes()["version"] != version:
            raise EditError(
                "The batch changed during validation. Review it again before sharing.",
                409,
            )
        self.git("add", "--", *changes["files"], *self.extra_files)
        staged = self.git("diff", "--cached", "--name-only", "--no-renames", "-z")
        if set(staged.split("\0")) - {"", *changes["files"], *self.extra_files}:
            raise EditError("The Git index contains files outside the batch.", 409)
        if staged:
            self.git("commit", "-m", title)
        url = self._open_pr(branch, title, changes["files"], checks, relations)
        state["pr"] = url
        write_source(state_path, json.dumps(state))
        return url

    def _open_pr(self, branch: str, title: str, paths: list[str], checks: str, relations: list[str]) -> str:
        # Look up the PR before creating it so an interrupted request can be retried.
        args = (*self.repository_args(), "--head", branch)
        self.git("push", "origin", f"HEAD:refs/heads/{branch}")
        existing = json.loads(self.run("gh", "pr", "list", *args, "--state", "open", "--json", "url"))
        if existing:
            url = existing[0]["url"]
        else:
            files = "\n".join(f"- `{path}`" for path in paths)
            body = f"## Summary\n\n{title}\n\n{files}\n" + (f"\n## Checks\n\n{checks}\n" if checks else "")
            if relations:
                body += "\n" + "\n".join(relations) + "\n"
            url = self.run(
                "gh",
                "pr",
                "create",
                *args,
                "--base",
                self.base,
                "--draft",
                "--title",
                title,
                "--body-file",
                "-",
                stdin=body,
            ).strip()
        if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/pull/[1-9][0-9]*", url):
            raise EditError("GitHub returned an unexpected pull request URL.", 422)
        return url

    def repository_args(self) -> tuple[str, ...]:
        """Use an explicit repository when the embedding application supplies one."""
        return ("--repo", self.repository) if self.repository else ()
