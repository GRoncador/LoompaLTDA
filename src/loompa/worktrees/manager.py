"""Git worktree isolation: one directory + branch per story, outside the repo (see
`default_worktrees_dir`).

Several Loompas code simultaneously without touching the repo root. All git calls are
Tier 3 (deterministic, $0). Output is trimmed so nothing noisy leaks into agent context.
"""

from __future__ import annotations

import copy
import hashlib
import re
import shutil
import subprocess
import threading
import unicodedata
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from loompa.config.secrets import KEY_SHAPED


class GitError(RuntimeError):
    pass


class MainCheckoutBusy(GitError):
    """The founder has uncommitted changes in files the merge also changes (plan 27.3.11)."""

    def __init__(self, files: list[str]):
        self.files = files
        super().__init__(
            "main checkout busy: uncommitted changes in files this merge changes: "
            + ", ".join(files[:10])
        )


class GitAuthorityError(GitError):
    """A role other than the Deployer tried an operation that changes shared history."""


class MergeConflict(GitError):
    """Merging a story into the base would conflict. Raised before the main checkout is touched
    (or after the attempt was aborted): the base is exactly as it was."""

    def __init__(self, branch: str, files: list[str]):
        self.files = files
        super().__init__(f"merging {branch} into the base conflicts in: {', '.join(files[:10])}")


# Only the Deployer may change what the base branch holds or talk to the remote (ADR-0006 §5).
DEPLOYER_ROLE = "deployer"
DEPLOYER_ONLY = frozenset(
    {"merge", "rebase", "push", "pull", "checkout", "switch", "reset", "cherry-pick", "tag"}
)
_BOT = ("-c", "user.name=Loompa", "-c", "user.email=loompa@localhost")
# Stories are dispatched concurrently; only one of them may create the first commit.
_BOOTSTRAP_LOCK = threading.Lock()
_BRANCH_DELETE_FLAGS = frozenset({"-d", "-D", "--delete", "-m", "-M", "--move", "-f", "--force"})
_GLOBAL_OPTS_WITH_VALUE = frozenset({"-c", "-C", "--git-dir", "--work-tree", "--namespace"})
# The default branch, asked many times per story step and two git calls each time. It changes only
# when HEAD, a branch or origin's HEAD changes, which the mtimes below follow.
_DEFAULT_BRANCH: dict[Path, tuple[tuple[int | None, ...], str]] = {}
_DEFAULT_BRANCH_DEPENDS_ON = ("HEAD", "packed-refs", "refs/heads", "refs/remotes/origin")


def git_subcommand(args: tuple[str, ...]) -> str:
    """The git subcommand in `args`, skipping global options such as `-c user.name=x`."""
    it = iter(args)
    for arg in it:
        if arg in _GLOBAL_OPTS_WITH_VALUE:
            next(it, None)
        elif not arg.startswith("-"):
            return arg
    return ""


def is_deployer_only(args: tuple[str, ...]) -> bool:
    sub = git_subcommand(args)
    if sub in DEPLOYER_ONLY:
        return True
    return sub == "branch" and any(a in _BRANCH_DELETE_FLAGS for a in args)


def settle_additions(text: str) -> tuple[str, int]:
    """Resolve, without a model, the diff3 conflict blocks where the common ancestor had
    nothing: both sides only added lines (two stories appending tests at the end of the same
    file — `contas` S-007's 22k test file), so the answer is both, story first. Blocks with a
    real common part are left in the usual two-way form for the Worker. Returns the text and
    how many blocks are left."""
    out: list[str] = []
    ours: list[str] = []
    base: list[str] = []
    theirs: list[str] = []
    section, left = None, 0
    for line in text.splitlines(keepends=True):
        if line.startswith("<<<<<<<"):
            section, head, ours, base, theirs, saw_base = "ours", line, [], [], [], False
        elif section == "ours" and line.startswith("|||||||"):
            section, saw_base = "base", True
        elif section in ("ours", "base") and line.rstrip("\r\n") == "=======":
            section, sep = "theirs", line
        elif section == "theirs" and line.startswith(">>>>>>>"):
            if saw_base and not "".join(base).strip():
                out += ours + theirs
            else:
                out += [head, *ours, sep, *theirs, line]
                left += 1
            section = None
        elif section == "ours":
            ours.append(line)
        elif section == "base":
            base.append(line)
        elif section == "theirs":
            theirs.append(line)
        else:
            out.append(line)
    if section is not None:  # unbalanced markers: give the text back untouched
        return text, max(left, 1)
    return "".join(out), left


@dataclass
class Worktree:
    story_id: str
    path: Path
    branch: str
    base: str


@dataclass
class CommitResult:
    sha: str
    files: int


def default_worktrees_dir(repo_root: Path) -> Path:
    """Where a repo's story worktrees live: outside the repo, under the hub. Inside it (the old
    `.loompa/worktrees/`), every tool that walks up for its config found the main project's:
    pytest took the root `pyproject.toml` as rootdir and imported the main checkout's package
    instead of the story's own code (`contas` S-003); Node would resolve the root node_modules."""
    from loompa.config.secrets import hub_home

    root = Path(repo_root).resolve()
    tag = hashlib.sha1(str(root).encode()).hexdigest()[:8]
    return hub_home() / "worktrees" / f"{root.name}-{tag}"


def _checked_out_branch(path: Path) -> str | None:
    """The branch a linked worktree has checked out, read from its HEAD file (what `git rev-parse
    --abbrev-ref HEAD` answers, without a process). None when the files say something else."""
    try:
        pointer = (path / ".git").read_text().strip()
        if not pointer.startswith("gitdir: "):
            return None
        git_dir = Path(pointer.removeprefix("gitdir: "))
        head = (git_dir if git_dir.is_absolute() else path / git_dir) / "HEAD"
        ref = head.read_text().strip()
    except OSError:
        return None
    return ref.removeprefix("ref: refs/heads/") if ref.startswith("ref: refs/heads/") else None


class WorktreeManager:
    def __init__(
        self,
        repo_root: Path,
        worktrees_dir: Path | None = None,
        *,
        branch_prefix: str = "loompa/",
        actor: str | None = None,
    ):
        self.repo_root = Path(repo_root).resolve()
        self.dir = (worktrees_dir or default_worktrees_dir(self.repo_root)).resolve()
        # where worktrees lived before they moved out of the repo; moved on first use
        self.legacy_dir = self.repo_root / ".loompa" / "worktrees"
        self.branch_prefix = branch_prefix
        self.actor = actor

    def as_role(self, role: str) -> WorktreeManager:
        """A view of this manager acting as `role`. Only `deployer` may merge, push or open PRs."""
        view = copy.copy(self)
        view.actor = role
        return view

    def _require_deployer(self, what: str) -> None:
        if self.actor != DEPLOYER_ROLE:
            who = self.actor or "engine"
            raise GitAuthorityError(f"{what}: só o Deployer pode fazer isso (chamado por {who})")

    # ------------------------------------------------------------------ plumbing
    def git(
        self, *args: str, cwd: Path | None = None, check: bool = True, timeout: int = 120
    ) -> str:
        if is_deployer_only(args):
            self._require_deployer(f"git {git_subcommand(args)}")
        try:
            proc = subprocess.run(
                ["git", *args],
                cwd=str(cwd or self.repo_root),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except FileNotFoundError as exc:
            raise GitError("git não encontrado no PATH") from exc
        except subprocess.TimeoutExpired as exc:
            raise GitError(f"git {' '.join(args[:2])} excedeu {timeout}s") from exc
        if check and proc.returncode != 0:
            raise GitError(
                (proc.stderr or proc.stdout).strip()[-800:] or f"git {' '.join(args)} falhou"
            )
        return proc.stdout.strip()

    def _refs_stamp(self) -> tuple[int | None, ...] | None:
        git_dir = self.repo_root / ".git"
        if not git_dir.is_dir():  # a linked worktree or a submodule: refs live elsewhere
            return None
        stamp: list[int | None] = []
        for name in _DEFAULT_BRANCH_DEPENDS_ON:
            try:
                stamp.append((git_dir / name).stat().st_mtime_ns)
            except OSError:
                stamp.append(None)
        return tuple(stamp)

    def default_branch(self) -> str:
        stamp = self._refs_stamp()
        cached = _DEFAULT_BRANCH.get(self.repo_root)
        if stamp is not None and cached and cached[0] == stamp:
            return cached[1]
        branch = self._find_default_branch()
        if stamp is not None:
            _DEFAULT_BRANCH[self.repo_root] = (stamp, branch)
        return branch

    def _find_default_branch(self) -> str:
        try:
            ref = self.git("symbolic-ref", "--short", "refs/remotes/origin/HEAD", check=False)
            if ref:
                return ref.split("/", 1)[1]
        except GitError:
            pass
        for candidate in ("main", "master", "develop"):
            if self.git("rev-parse", "--verify", "--quiet", candidate, check=False):
                return candidate
        return self.git("rev-parse", "--abbrev-ref", "HEAD")

    def head_is_valid(self) -> bool:
        return bool(self.git("rev-parse", "--verify", "--quiet", "HEAD", check=False))

    @staticmethod
    def slug(text: str) -> str:
        text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
        return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]

    # ------------------------------------------------------------------ lifecycle
    def branch_for(self, story_id: str, title: str = "") -> str:
        suffix = f"-{self.slug(title)}" if title else ""
        return f"{self.branch_prefix}{story_id.lower()}{suffix}"

    def path_for(self, story_id: str) -> Path:
        return self.dir / story_id

    @property
    def integration_prefix(self) -> str:
        return f"{self.branch_prefix}integration/"

    def integration_branch(self, story_id: str) -> str:
        return f"{self.integration_prefix}{story_id.lower()}"

    def integrate(self, name: str, branches: list[str]) -> list[str]:
        """Build `name` from the base plus every branch in `branches`, so a story that depends on
        several deliveries none of which is in the base yet has one branch to start from (ADR-0027).
        Deployer only (it merges). Returns [] when they all merged cleanly, else the files in
        conflict — and then nothing is left behind: the branch and its checkout are removed,
        because two deliveries that conflict are the founder's call, not the factory's.
        """
        self._require_deployer("git merge")
        base = self.default_branch()
        path = self.dir / f"_integration-{uuid.uuid4().hex[:8]}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.git("branch", "-D", name, check=False)  # a previous attempt, or an older set
        self.git("worktree", "add", "-q", "-b", name, str(path), base)
        at = Worktree(story_id="", path=path, branch=name, base=base)
        conflicts: list[str] = []
        try:
            for branch in branches:
                self.git(
                    *_BOT,
                    "merge",
                    "--no-ff",
                    "-m",
                    f"merge {branch} into {name}",
                    branch,
                    cwd=path,
                    check=False,
                )
                conflicts = self.conflicted_files(at)
                if conflicts:
                    self.git("merge", "--abort", cwd=path, check=False)
                    break
        finally:
            self.git("worktree", "remove", "--force", str(path), check=False)
            self.git("worktree", "prune", check=False)
            if conflicts:
                self.git("branch", "-D", name, check=False)
        return conflicts

    def combine(self, path: Path, branches: list[str]) -> tuple[list[str], list[str]]:
        """A throw-away detached checkout at `path`: the base with each of `branches` merged in,
        in order, for the founder to test the deliveries together (ADR-0047). No branch is
        created. A branch that conflicts with what is already in is left out and the next one
        is tried. Deployer only (it merges). Returns (merged, left out)."""
        self._require_deployer("git merge")
        self.drop_checkout(path)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.git("worktree", "add", "--detach", "-q", str(path), self.default_branch())
        at = Worktree(story_id="", path=path, branch="", base=self.default_branch())
        merged: list[str] = []
        left_out: list[str] = []
        for branch in branches:
            self.git(
                *_BOT, "merge", "--no-ff", "-m", f"merge {branch}", branch, cwd=path, check=False
            )
            if self.conflicted_files(at) or self.merge_in_progress(at):
                self.git("merge", "--abort", cwd=path, check=False)
                left_out.append(branch)
            else:
                merged.append(branch)
        return merged, left_out

    def drop_checkout(self, path: Path) -> None:
        """Remove a throw-away checkout made by `combine` (nothing in it is kept)."""
        self.git("worktree", "remove", "--force", str(path), check=False)
        self.git("worktree", "prune", check=False)

    def create(self, story_id: str, *, title: str = "", base: str | None = None) -> Worktree:
        if not self.head_is_valid():
            raise GitError(
                "o repositório não tem commits ainda; faça o primeiro commit antes de despachar histórias"
            )
        base = base or self.default_branch()
        branch = self.branch_for(story_id, title)
        path = self.path_for(story_id)
        self.dir.mkdir(parents=True, exist_ok=True)
        if path.exists():
            existing = self.get(story_id)
            if existing:
                return existing
            raise GitError(f"diretório {path} existe mas não é um worktree válido")
        if self.git("rev-parse", "--verify", "--quiet", branch, check=False):
            # a worktree whose folder is gone (the hub lost on a formatted machine, 09/12) still
            # holds its branch: git refuses the branch until that entry is pruned
            self.git("worktree", "prune", check=False)
            self.git("worktree", "add", str(path), branch)
        else:
            self.git("worktree", "add", "-b", branch, str(path), base)
        return Worktree(story_id=story_id, path=path, branch=branch, base=base)

    def get(self, story_id: str) -> Worktree | None:
        path = self.path_for(story_id)
        if not (path / ".git").exists() and not self._move_legacy(story_id):
            return None
        branch = _checked_out_branch(path)
        if branch is None:
            branch = self.git("rev-parse", "--abbrev-ref", "HEAD", cwd=path, check=False) or ""
        return Worktree(story_id=story_id, path=path, branch=branch, base=self.default_branch())

    def _move_legacy(self, story_id: str) -> bool:
        """A worktree still under the repo's `.loompa/worktrees/` moves out, keeping its branch
        and any uncommitted work (`git worktree move`)."""
        old = self.legacy_dir / story_id
        if self.legacy_dir == self.dir or not (old / ".git").exists():
            return False
        self.dir.mkdir(parents=True, exist_ok=True)
        try:
            self.git("worktree", "move", str(old), str(self.path_for(story_id)))
        except GitError:
            return False
        # a virtualenv's scripts carry their old absolute path; `uv` rebuilds it on next use
        shutil.rmtree(self.path_for(story_id) / ".venv", ignore_errors=True)
        return True

    def list(self) -> list[Worktree]:
        out: list[Worktree] = []
        if not self.dir.exists():
            return out
        for child in sorted(self.dir.iterdir()):
            wt = self.get(child.name)
            if wt:
                out.append(wt)
        return out

    def remove(self, story_id: str, *, delete_branch: bool = False) -> bool:
        if delete_branch:  # check first: never remove the worktree and then refuse the branch
            self._require_deployer("git branch -D")
        path = self.path_for(story_id)
        wt = self.get(story_id)
        if wt is None:
            return False
        self.git("worktree", "remove", "--force", str(path), check=False)
        self.git("worktree", "prune", check=False)
        if delete_branch and wt.branch:
            self.git("branch", "-D", wt.branch, check=False)
        return True

    # what a fork borrows from the story's checkout instead of installing again: ignored folders
    # the tests need (ADR-0095)
    SHARED_DIRS = ("node_modules", ".venv")

    def fork(self, wt: Worktree, task: int) -> Worktree:
        """A sibling checkout for task `task` of a wave (ADR-0095): its own branch from the
        story branch's last commit, beside the story's worktree, sharing its installed
        dependencies. Deployer only (it creates a branch)."""
        self._require_deployer("git worktree add")
        branch = f"{wt.branch}--t{task}"
        path = wt.path.with_name(f"{wt.path.name}--t{task}")
        self.drop_fork(Worktree(story_id=wt.story_id, path=path, branch=branch, base=wt.base))
        head = self.git("rev-parse", "HEAD", cwd=wt.path)
        self.git("worktree", "add", "-q", "-b", branch, str(path), head)
        for name in self.SHARED_DIRS:
            if (wt.path / name).is_dir() and not (path / name).exists():
                (path / name).symlink_to(wt.path / name, target_is_directory=True)
        return Worktree(story_id=wt.story_id, path=path, branch=branch, base=wt.base)

    def join(self, wt: Worktree, fork: Worktree) -> list[str]:
        """The fork's commits merged into the story branch; on a conflict nothing is kept and the
        conflicted files are returned. Deployer only (it merges)."""
        self._require_deployer("git merge")
        self.git(
            *_BOT, "merge", "--no-ff", "-q", "-m", f"merge: tarefa paralela {fork.branch}",
            fork.branch, cwd=wt.path, check=False,
        )  # fmt: skip
        conflicts = self.conflicted_files(wt)
        if conflicts or self.merge_in_progress(wt):
            self.git("merge", "--abort", cwd=wt.path, check=False)
            return conflicts or ["(merge)"]
        return []

    def undo_join(self, wt: Worktree, before: str) -> None:
        """Back to `before`, the story's commit before the join (a red test after it)."""
        self._require_deployer("git reset")
        self.git("reset", "--hard", "-q", before, cwd=wt.path, check=False)

    def drop_fork(self, fork: Worktree) -> None:
        self._require_deployer("git branch -D")
        for name in self.SHARED_DIRS:
            link = fork.path / name
            if link.is_symlink():
                link.unlink()
        self.git("worktree", "remove", "--force", str(fork.path), check=False)
        self.git("worktree", "prune", check=False)
        if fork.branch:
            self.git("branch", "-D", fork.branch, check=False)

    def prune_merged_branches(self, base: str | None = None) -> list[str]:
        """Delete the story branches already merged into the base that no worktree uses: what
        stories merged before branches were deleted on merge left behind (`contas` had one per
        delivery). Spent integration branches (ADR-0027) go too. Deployer only; `-d` refuses
        anything not merged."""
        self._require_deployer("git branch -d")
        base = base or self.default_branch()
        listed = self.git(
            "branch",
            "--merged",
            base,
            "--format=%(refname:short)",
            "--list",
            f"{self.branch_prefix}*",
            check=False,
        )
        busy = {wt.branch for wt in self.list()}
        pruned = []
        for branch in (b.strip() for b in listed.splitlines()):
            if not branch or branch in busy:
                continue
            try:
                self.git("branch", "-d", branch)
            except GitError:  # checked out somewhere else, or not merged after all
                continue
            pruned.append(branch)
        for branch in self._spent_integrations(base):
            if branch in busy or branch in pruned:
                continue
            try:
                # `-D`, with the check above standing in for what `-d` cannot see
                self.git("branch", "-D", branch)
            except GitError:
                continue
            pruned.append(branch)
        return pruned

    def _spent_integrations(self, base: str) -> list[str]:
        """Integration branches that hold nothing the base does not have (ADR-0027). An
        integration branch is the base plus a merge per delivery, so it is never *merged* into the
        base itself and `--merged` never lists it: `-d` would refuse a branch whose whole content
        is already delivered, and it would pile up one per story. The reading that is safe is its
        own commits — every commit on it that is not one of its merges must be reachable from the
        base; while any delivery it carries is still out, that list is not empty."""
        listed = self.git(
            "branch",
            "--format=%(refname:short)",
            "--list",
            f"{self.integration_prefix}*",
            check=False,
        )
        out = []
        for branch in (b.strip() for b in listed.splitlines()):
            if branch and not self.git("rev-list", "--no-merges", branch, f"^{base}", check=False):
                out.append(branch)
        return out

    # ----------------------------------------------------------------- operations
    def status(self, wt: Worktree) -> list[str]:
        return [
            line
            for line in self.git(
                "status", "--porcelain", "--", ".", *self.JUNK, *self._build_output(wt),
                cwd=wt.path,
            ).splitlines()
            if line.strip()
        ]

    def diff_stat(self, wt: Worktree) -> str:
        return self.git("diff", "--stat", f"{wt.base}...HEAD", cwd=wt.path, check=False)

    def diff(self, wt: Worktree, *, max_chars: int = 20000) -> str:
        text = self.git("diff", f"{wt.base}...HEAD", cwd=wt.path, check=False)
        return fit_diff(text, max_chars)

    def diff_working(self, wt: Worktree, *, max_chars: int = 20000) -> str:
        """Uncommitted changes (modified and new files) against HEAD — what a task produced
        before its commit. Intent-to-add makes untracked files show up with their content."""
        # build output is never committed (`BUILD_OUTPUT`): marked to add, it showed in every
        # diff and the Worker spent an hour undoing a folder each build wrote again (SF-004)
        built = self._build_output(wt)
        self.git("add", "-A", "-N", "--", ".", *self.JUNK, *built, cwd=wt.path, check=False)
        text = self.git("diff", "HEAD", "--", ".", *self.JUNK, *built, cwd=wt.path, check=False)
        return fit_diff(text, max_chars)

    # glob magic: without it `**/node_modules/**` misses the folder at the root, and app-batucada
    # SF-004's first task committed 2451 files of node_modules (20/11)
    JUNK = tuple(
        f":(exclude,glob){pat}"
        for pat in (
            "**/__pycache__/**", "**/*.pyc", "**/.pytest_cache/**", "**/.ruff_cache/**",
            "**/.mypy_cache/**", "**/node_modules/**", "**/.DS_Store", "**/*.egg-info/**",
            "**/.venv/**",
        )
    )  # fmt: skip

    # Folders a build or a coverage run writes at the root. A story never commits one the base
    # does not track: app-batucada SF-004 (21/11) committed `dist/` from a build the smoke check
    # ran, and the Worker, with no git of its own, could not take it out again. A product that
    # versions its build (tracked on the base) keeps doing so.
    BUILD_OUTPUT = (
        "dist", "coverage", ".next", ".nuxt", ".vite", ".svelte-kit", ".turbo", ".parcel-cache",
    )  # fmt: skip

    def _build_dirs(self, wt: Worktree) -> list[str]:
        """The build folders this story must not commit: those the base does not track."""
        tracked = set(
            self.git(
                "ls-tree", "--name-only", wt.base, "--", *self.BUILD_OUTPUT,
                cwd=wt.path, check=False,
            ).split()
        ) if wt.base else set()  # fmt: skip
        return [d for d in self.BUILD_OUTPUT if d not in tracked]

    def _build_output(self, wt: Worktree, dirs: list[str] | None = None) -> list[str]:
        """Exclusions for `dirs` (default `_build_dirs`) that the repo does not ignore already:
        `git add` fails on an exclusion naming an ignored folder ("The following paths are
        ignored", SF-004, 21/11), and an ignored folder is never added anyway."""
        dirs = self._build_dirs(wt) if dirs is None else dirs
        ignored = set(
            self.git(
                # --no-index: a folder with tracked files is still judged by the ignore rules
                "check-ignore", "--no-index", "--", *(f"{d}/" for d in dirs),
                cwd=wt.path, check=False,
            ).split()
        ) if dirs else set()  # fmt: skip
        return [
            f":(exclude,glob){d}/**" for d in dirs if f"{d}/" not in ignored and d not in ignored
        ]

    def commit_all(self, wt: Worktree, message: str) -> CommitResult | None:
        """Commit a task's work on the story branch. Never the factory's own records under
        `.loompa/`: the Deployer commits those in the main checkout with the merge (8.6.6), and
        a branch carrying them collides with it (S-060: "untracked working tree files would be
        overwritten by merge: .loompa/specs/S-060/tasks.md")."""
        # junk a commit took in before the exclusions matched the root leaves the branch (the
        # files stay on disk): SF-004 carried node_modules from its first task (20/11)
        dirs = self._build_dirs(wt)
        built = self._build_output(wt, dirs)
        junk = [
            *(f":(glob){j.split(')', 1)[1]}" for j in self.JUNK),
            *(f":(glob){d}/**" for d in dirs),  # ignored or not, a tracked one leaves
        ]
        if self.git("ls-files", "--", *junk, cwd=wt.path, check=False).strip():
            self.git("rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", *junk, cwd=wt.path)
        self.git("add", "-A", "--", ".", *self.JUNK, *built, ":!.loompa", cwd=wt.path)
        staged = [
            f
            for f in self.git("diff", "--cached", "--name-only", cwd=wt.path).splitlines()
            if f.strip()
        ]
        if not staged:
            return None
        self.git(
            "-c",
            "user.name=Loompa",
            "-c",
            "user.email=loompa@localhost",
            "commit",
            "-q",
            "-m",
            message,
            cwd=wt.path,
        )
        return CommitResult(
            sha=self.git("rev-parse", "--short", "HEAD", cwd=wt.path), files=len(staged)
        )

    # Never part of a first commit, whatever the repo's .gitignore says.
    SECRET_PATHS = tuple(
        f":(exclude,glob)**/{pat}"  # glob magic: `**/` also matches the repo root
        for pat in (".env", "*.env", ".env.*", "*.pem", "*.key", "id_rsa*", "id_ed25519*")
    )
    # What the factory's agents keep rewriting in the main checkout. Tracked, it left main
    # permanently dirty after the first story, in the way of the Deployer's merges.
    AGENT_WRITTEN = tuple(
        f":(exclude,glob).loompa/{p}"
        for p in ("specs/**", "decisions/**", "learnings.md", "onboarding_report.md", "audit.json")
    )
    _SECRET_IN_TEXT = KEY_SHAPED

    def initial_commit(self, message: str = "chore: esqueleto inicial") -> CommitResult | None:
        """Give a repo with no commits its first one, so story worktrees have a base to branch
        from. Deployer only (it creates the base branch). Honours .gitignore, never stages
        secret-shaped files, and unstages any file whose text carries something shaped like an
        API key. Returns None when HEAD already existed (someone else got there first)."""
        self._require_deployer("commit inicial")
        with _BOOTSTRAP_LOCK:
            if self.head_is_valid():
                return None
            self.git("add", "-A", "--", ".", *self.JUNK, *self.SECRET_PATHS, *self.AGENT_WRITTEN)
            staged = [
                f for f in self.git("diff", "--cached", "--name-only").splitlines() if f.strip()
            ]
            for rel in list(staged):
                path = self.repo_root / rel
                try:
                    if path.stat().st_size > 512_000:
                        continue
                    text = path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                if self._SECRET_IN_TEXT.search(text):
                    self.git("rm", "-q", "--cached", "--", rel)
                    staged.remove(rel)
            self.git(
                "-c",
                "user.name=Loompa",
                "-c",
                "user.email=loompa@localhost",
                "commit",
                "-q",
                "--allow-empty",
                "-m",
                message,
            )
            return CommitResult(sha=self.git("rev-parse", "--short", "HEAD"), files=len(staged))

    def log(self, wt: Worktree, limit: int = 20) -> list[str]:
        return self.git(
            "log", "--oneline", f"-{limit}", f"{wt.base}..HEAD", cwd=wt.path, check=False
        ).splitlines()

    def behind_base(self, wt: Worktree, ref: str | None = None) -> bool:
        """True when `ref` (the story's base by default) has commits the story branch does not: a
        merge landed on the base, or a delivery this story was written on top of moved on."""
        try:
            self.git("merge-base", "--is-ancestor", ref or wt.base, "HEAD", cwd=wt.path)
        except GitError:
            return True
        return False

    @contextmanager
    def base_checkout(self, ref: str) -> Iterator[Path]:
        """A throw-away detached checkout of `ref`, to run the checks on the base alone."""
        path = self.dir / f"_base-{uuid.uuid4().hex[:8]}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.git("worktree", "add", "--detach", "-q", str(path), ref)
        try:
            yield path
        finally:
            self.git("worktree", "remove", "--force", str(path), check=False)
            self.git("worktree", "prune", check=False)

    # Generated from the manifest: on a conflict the base's copy wins and the tool re-locks.
    LOCKFILES = frozenset(
        {"uv.lock", "poetry.lock", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "Cargo.lock"}
    )

    def merge_base_into(self, wt: Worktree, ref: str | None = None) -> list[str]:
        """Merge `ref` (the story's base by default) into the story branch (Deployer only).
        Returns the files still in conflict (lockfiles already settled on the other copy);
        [] means the merge is committed. A merge, not a rebase: conflicts are resolved once, not
        once per story commit, and the delivery's rebase is then a no-op because the base is
        already in the branch."""
        self._require_deployer("git merge")
        self.git(
            *_BOT,
            "-c",
            "merge.conflictStyle=diff3",
            "merge",
            "--no-ff",
            "--no-commit",
            ref or wt.base,
            cwd=wt.path,
            check=False,
        )
        conflicts = self.conflicted_files(wt)
        for rel in [c for c in conflicts if c.rsplit("/", 1)[-1] in self.LOCKFILES]:
            self.git("checkout", "--theirs", "--", rel, cwd=wt.path, check=False)
            self.git("add", "--", rel, cwd=wt.path)
            conflicts.remove(rel)
        for rel in list(conflicts):
            path = wt.path / rel
            if not path.is_file():
                continue
            text, left = settle_additions(path.read_text(encoding="utf-8", errors="replace"))
            path.write_text(text, encoding="utf-8")
            if not left:  # both sides only added lines: keeping both is the whole answer
                self.git("add", "--", rel, cwd=wt.path)
                conflicts.remove(rel)
        if not conflicts:
            self.conclude_merge(wt)
        return conflicts

    def merge_in_progress(self, wt: Worktree) -> bool:
        return bool(self.git("rev-parse", "-q", "--verify", "MERGE_HEAD", cwd=wt.path, check=False))

    def conflicted_files(self, wt: Worktree) -> list[str]:
        out = self.git("diff", "--name-only", "--diff-filter=U", cwd=wt.path, check=False)
        return [f for f in out.splitlines() if f.strip()]

    def has_conflict_markers(self, wt: Worktree, files: list[str]) -> list[str]:
        marked = []
        for rel in files:
            path = wt.path / rel
            text = path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""
            if re.search(r"^(<{7}|>{7})( |$)", text, re.M):
                marked.append(rel)
        return marked

    def conclude_merge(self, wt: Worktree) -> str:
        self._require_deployer("git merge")
        self.git("add", "-A", "--", ".", *self.JUNK, cwd=wt.path)
        self.git(
            *_BOT, "commit", "-q", "--no-edit", "-m", f"merge: {wt.base} na história", cwd=wt.path
        )
        return self.git("rev-parse", "--short", "HEAD", cwd=wt.path)

    def abort_merge(self, wt: Worktree) -> None:
        self._require_deployer("git merge")
        self.git("merge", "--abort", cwd=wt.path, check=False)

    def abort_base_merge(self) -> None:
        """Abort a merge left half-done in the main checkout (a merge into the base that died)."""
        self._require_deployer("git merge")
        self.git("merge", "--abort", check=False)

    def move_factory_ignores(self, lines: set[str]) -> bool:
        """The main checkout's .gitignore carries only lines the factory itself added (its
        runtime folders) and nobody saved: they move to `.git/info/exclude` and the file goes
        back to what is committed. True when it did. A merge stopped on exactly that, with the
        Deployer guarding the lines as the founder's work (tamagotchi SF-016, 15/10)."""
        self._require_deployer("git checkout")
        diff = self.git("diff", "--unified=0", "--", ".gitignore", check=False)
        if not diff.strip():
            return False
        added = [ln[1:] for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
        removed = [ln for ln in diff.splitlines() if ln.startswith("-") and not ln.startswith("---")]
        ours = [a for a in added if a.strip() and not a.startswith("#")]
        if removed or not ours or any(a not in lines for a in ours):
            return False
        self.git("checkout", "--", ".gitignore")
        from loompa.factory import add_ignored

        add_ignored(self.repo_root, ours)
        return True

    def main_status(self) -> str:
        """`git status --short --branch` of the main checkout, for the Deployer's diagnosis.
        `.loompa/` is left out: specs, learnings and config are the factory's own files, always
        dirty there, and the diagnosis read them as the founder's work and asked every time
        (tamagotchi SP-008)."""
        return self.git("status", "--short", "--branch", "--", ".", ":!.loompa", check=False)

    def base_merge_in_progress(self) -> bool:
        return bool(self.git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False))

    def conflicts_with_base(self, branch: str, base: str) -> list[str] | None:
        """The files merging `branch` into `base` would leave in conflict, computed without a
        checkout (`git merge-tree --write-tree`, git 2.38+). [] merges cleanly; None when this git
        cannot tell, and the merge itself has to find out."""
        proc = subprocess.run(
            ["git", "merge-tree", "--write-tree", "--name-only", "--no-messages", base, branch],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            return []
        if proc.returncode != 1:  # an older git, or a ref that does not resolve
            return None
        # the first line is the tree written with markers; the conflicted paths follow
        return [f for f in proc.stdout.splitlines()[1:] if f.strip()]

    def rebase_on_base(self, wt: Worktree) -> bool:
        """Try to rebase the story branch on its base; abort cleanly on conflict. A branch that
        already contains the base (merged in by `merge_base_into`) is left alone: replaying its
        commits over the merge would meet the conflicts the merge already resolved."""
        self._require_deployer("git rebase")
        if not self.behind_base(wt):
            return True
        out = subprocess.run(
            ["git", "rebase", wt.base], cwd=wt.path, capture_output=True, text=True
        )
        if out.returncode != 0:
            subprocess.run(["git", "rebase", "--abort"], cwd=wt.path, capture_output=True)
            return False
        return True

    def changed_files(self, wt: Worktree) -> list[str]:
        """Files the story's branch changed since its base, committed or not."""
        names = set(
            self.git(
                "diff", "--name-only", f"{wt.base}...HEAD", cwd=wt.path, check=False
            ).splitlines()
        )
        for line in self.git("status", "--porcelain", cwd=wt.path, check=False).splitlines():
            if len(line) > 3:
                names.add(line[3:].split(" -> ")[-1].strip('"'))
        return sorted(n for n in names if n.strip() and not n.startswith(".loompa/"))

    def keep_attempt_and_reset(self, wt: Worktree, label: str) -> str:
        """Put a story's branch back where it left the base, keeping the attempt so far under
        `refs/loompa/attempts/<label>` for analysis. A re-plan starts from a clean branch: S-061's
        second plan was built on the first plan's commits and leftover tests (12.1). Deployer
        only. Returns the kept ref ("" when the branch had nothing of its own)."""
        self._require_deployer("git reset")
        head = self.git("rev-parse", "HEAD", cwd=wt.path)
        fork = self.git("merge-base", "HEAD", wt.base, cwd=wt.path)
        if head == fork:
            return ""
        ref = f"refs/loompa/attempts/{label}"
        self.git("update-ref", ref, head, cwd=wt.path)
        self.git("reset", "--hard", "-q", fork, cwd=wt.path)
        self.git("clean", "-fdq", cwd=wt.path)
        return ref

    def discard_uncommitted(self, wt: Worktree) -> None:
        """Drop what the story's checkout changed since its last commit (a consolidation pass
        that did not finish, plan 20.5). The commits stay; the branch does not move."""
        self.git("restore", "--staged", "--worktree", "--", ".", cwd=wt.path, check=False)
        self.git("clean", "-fdq", cwd=wt.path, check=False)

    def reset_factory_records(self, wt: Worktree) -> list[str]:
        """Put the worktree's `.loompa/` back as the branch has it, before a check runs: an edit
        there never reaches the base (`commit_all` leaves it out), so a check that sees it judges
        a tree nobody will merge. tamagotchi S-087 edited `.loompa/specs/S-077/plan.md` in its
        worktree, its new test read it, the Inspector passed, and the base went red (AC6,
        ADR-0037 §5). Ignored files (the factory's databases) stay. The paths it undid."""
        changed = [
            line.split(maxsplit=1)[1]  # "XY path"; the output is stripped, so XY may lose a space
            for line in self.git(
                "status", "--porcelain", "--untracked-files=all", "--", ".loompa", cwd=wt.path
            ).splitlines()
            if len(line.split(maxsplit=1)) == 2
        ]
        if changed:
            self.git("checkout", "HEAD", "--", ".loompa", cwd=wt.path, check=False)
            self.git("clean", "-fdq", "--", ".loompa", cwd=wt.path, check=False)
        return changed

    def committed_text(self, path: str) -> str | None:
        """A file as the main checkout's HEAD holds it (read only); None when HEAD has none. A
        document edited in place is judged against this, not against an uncommitted overwrite."""
        out = self.git("show", f"HEAD:{path}", check=False)
        probe = subprocess.run(
            ["git", "cat-file", "-e", f"HEAD:{path}"], cwd=self.repo_root, capture_output=True
        )
        return out if probe.returncode == 0 else None

    def drop_factory_records(self, wt: Worktree) -> list[str]:
        """Undo on the story branch whatever it changed under `.loompa/` (branches from before
        `commit_all` left those out): each path goes back to the base's version, or out of the
        branch when the base has none. One commit; the paths it touched."""
        base = self.git("merge-base", wt.base, "HEAD", cwd=wt.path)
        changed = [
            p
            for p in self.git(
                "diff", "--name-only", base, "HEAD", "--", ".loompa", cwd=wt.path, check=False
            ).splitlines()
            if p.strip()
        ]
        for path in changed:
            in_base = subprocess.run(
                ["git", "cat-file", "-e", f"{base}:{path}"], cwd=wt.path, capture_output=True
            )
            if in_base.returncode == 0:
                self.git("checkout", base, "--", path, cwd=wt.path)
            else:
                self.git("rm", "-q", "--cached", "--ignore-unmatch", "--", path, cwd=wt.path)
        if changed:
            self.git(
                *_BOT, "commit", "-q", "-m", "chore: os registros da fábrica ficam fora da branch",
                cwd=wt.path,
            )  # fmt: skip
        return changed

    def merge_into_base(self, wt: Worktree, *, message: str | None = None) -> str:
        """Merge the story branch into base in the main checkout. Never leaves a merge half-done
        there: a conflict is found before the checkout is touched (`MergeConflict`), and any merge
        that fails anyway is aborted. Tamagotchi SP-008 left `index.html` with conflict markers
        in the product and the next approval's merge tripping over them."""
        self._require_deployer("git merge")
        if self.base_merge_in_progress():
            raise GitError(
                "a merge is already in progress in the main checkout (MERGE_HEAD exists)"
            )
        conflicts = self.conflicts_with_base(wt.branch, wt.base)
        if conflicts:
            raise MergeConflict(wt.branch, conflicts)
        current = self.git("rev-parse", "--abbrev-ref", "HEAD")
        msg = message or f"merge: {wt.branch}"
        if current != wt.base:
            # the founder works on another branch in this folder: the merge happens in a
            # throw-away checkout of the base, and his branch and files are never touched
            # (plan 27.3.11, B11: `git checkout <base>` switched it under him)
            return self._merge_aside(wt, msg)
        if busy := self.founder_edits_in_the_way(wt):
            raise MainCheckoutBusy(busy)
        try:
            self.git(*_BOT, "merge", "--no-ff", "-q", "-m", msg, wt.branch)
        except GitError:
            left = self.git("diff", "--name-only", "--diff-filter=U", check=False).splitlines()
            if self.base_merge_in_progress():
                self.git("merge", "--abort", check=False)
            if left:
                raise MergeConflict(wt.branch, [f for f in left if f.strip()]) from None
            raise
        return self.git("rev-parse", "--short", "HEAD")

    def founder_edits_in_the_way(self, wt: Worktree) -> list[str]:
        """Files with uncommitted changes in the main checkout that this merge also changes
        (the factory's own records under `.loompa/` left out). Other edits are kept by git."""
        # staged or not, against HEAD; `status --porcelain` loses its first column to the strip
        dirty = {
            p
            for p in self.git("diff", "--name-only", "HEAD", check=False).splitlines()
            if p.strip() and not p.startswith(".loompa/")
        }
        if not dirty:
            return []
        changed = set(
            self.git("diff", "--name-only", f"{wt.base}...{wt.branch}", check=False).splitlines()
        )
        return sorted(dirty & changed)

    def _merge_aside(self, wt: Worktree, msg: str) -> str:
        path = self.dir / f"_merge-{uuid.uuid4().hex[:8]}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.git("worktree", "add", "-q", str(path), wt.base)
        try:
            try:
                self.git(*_BOT, "merge", "--no-ff", "-q", "-m", msg, wt.branch, cwd=path)
            except GitError:
                left = self.git(
                    "diff", "--name-only", "--diff-filter=U", cwd=path, check=False
                ).splitlines()
                self.git("merge", "--abort", cwd=path, check=False)
                if left:
                    raise MergeConflict(wt.branch, [f for f in left if f.strip()]) from None
                raise
            return self.git("rev-parse", "--short", "HEAD", cwd=path)
        finally:
            self.git("worktree", "remove", "--force", str(path), check=False)
            self.git("worktree", "prune", check=False)

    def commit_records(self, paths: list[str], *, message: str) -> str | None:
        """Commit the factory's record of a story (its spec, plan and ADR under `.loompa/`) in
        the main checkout, and nothing else: whatever else is staged or edited there (the
        founder's `config.yaml`) stays as it was. `contas` had 32 such files outside git, the
        reason the code is as it is, lost in a fresh clone (plan 8.6.6). None when there was
        nothing to record."""
        self._require_deployer("git commit")
        if self.base_merge_in_progress():
            return None
        if self.git("rev-parse", "--abbrev-ref", "HEAD", check=False) != self.default_branch():
            # the founder is on another branch here: his branch never gets the factory's
            # records; they wait on disk for the next commit on the base (plan 27.3.11)
            return None
        rels = [p for p in paths if (self.repo_root / p).exists()]
        if not rels:
            return None
        self.git("add", "--", *rels)
        staged = self.git("diff", "--cached", "--name-only", "--", *rels, check=False)
        if not staged.strip():
            return None
        self.git(*_BOT, "commit", "-q", "-m", message, "--", *rels)
        return self.git("rev-parse", "--short", "HEAD")

    def has_origin(self) -> bool:
        return bool(self.git("remote", "get-url", "origin", check=False))

    def fetch_base(self, base: str | None = None, *, timeout: int = 60) -> tuple[int, int] | None:
        """Fetch `base` from `origin` and count (behind, ahead): the commits `origin` has that the
        local base lacks, and the other way round. Only the remote-tracking ref moves, never the
        local branch (plan 27.3.1, B1). None when there is no `origin` or the fetch fails
        (offline, no access): the story goes on from the local base as before."""
        base = base or self.default_branch()
        if not self.has_origin():
            return None
        try:
            self.git("fetch", "--quiet", "origin", base, timeout=timeout)
            counts = self.git(
                "rev-list", "--left-right", "--count", f"origin/{base}...{base}", check=False
            ).split()
        except GitError:
            return None
        if len(counts) != 2:
            return None
        return int(counts[0]), int(counts[1])

    def push_base(self, base: str | None = None, *, timeout: int = 120) -> bool:
        """Push the base branch to `origin` after a merge (`git.remote: push`). Never forced: an
        `origin` that moved meanwhile refuses it, and False says so."""
        self._require_deployer("git push")
        base = base or self.default_branch()
        if not self.has_origin():
            return False
        try:
            self.git("push", "--quiet", "origin", f"{base}:{base}", timeout=timeout)
        except GitError:
            return False
        return True

    def open_pull_request(
        self, wt: Worktree, *, title: str, body: str, timeout: int = 120
    ) -> str | None:
        """Push the story branch and open a PR with `gh`; None when there is no remote or no `gh`."""
        self._require_deployer("abrir pull request")
        if not shutil.which("gh") or not self.has_origin():
            return None
        try:
            # The story branch is the Deployer's own and is rebased before each delivery, so a
            # second delivery (after review changes) must replace what the PR shows.
            self.git(
                "push",
                "--force-with-lease",
                "-u",
                "origin",
                wt.branch,
                cwd=wt.path,
                timeout=timeout,
            )
            out = subprocess.run(
                ["gh", "pr", "create", "--base", wt.base, "--head", wt.branch]
                + ["--title", title, "--body", body],
                cwd=wt.path,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except (GitError, subprocess.SubprocessError):
            return None
        return out.stdout.strip().splitlines()[-1] if out.returncode == 0 else None

    def has_conflicts_with_base(self, wt: Worktree) -> bool:
        merge_base = self.git("merge-base", wt.base, "HEAD", cwd=wt.path)
        out = subprocess.run(
            ["git", "merge-tree", merge_base, wt.base, "HEAD"],
            cwd=wt.path,
            capture_output=True,
            text=True,
        ).stdout
        return "<<<<<<<" in out or "changed in both" in out


def fit_diff(text: str, max_chars: int) -> str:
    """A diff over `max_chars` keeps the head of every file, each one's share of the room, not
    only the first files: tamagotchi S-080's judge never saw the tests at the end of a 661-line
    test file and failed the same criterion on every round, the senior tier included."""
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    from loompa import cuts

    doc = cuts.keep(text)  # no silent cut (ADR-0086): each cut file names the whole diff
    files = re.split(r"(?m)^(?=diff --git )", text)
    files = [f for f in files if f]
    room, left = {}, max_chars
    pending = sorted(range(len(files)), key=lambda i: len(files[i]))
    while pending:
        share = left // len(pending)
        i = pending.pop(0)
        room[i] = min(len(files[i]), share)
        left -= room[i]
    out, at = [], 0
    for i, f in enumerate(files):
        if room[i] >= len(f):
            out.append(f)
        else:  # the mark reads the rest of this file only
            left = len(f) - room[i]
            out.append(
                f[: room[i]]
                + "\n"
                + cuts.mark(left, doc, "this file", start=at + room[i], end=at + len(f))
                + "\n"
            )
        at += len(f)
    return "".join(out)
