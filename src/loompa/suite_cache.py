"""The last green full run of the test suite, keyed by the exact files it ran on.

The Worker's last full run and the Inspector's run that follows it tested the same code: in
tamagotchi SF-008 (14/10) the ~100 s suite ran 19 times for the Worker and 3 more for the
Inspector. A green full run is remembered with the hash of the worktree's tree (tracked and
untracked files, ignored ones left out, the way git sees them) and the command; the Inspector
takes it instead of running again only when both are the same, so nothing it judges is a guess.
A red or timed-out run is never remembered: a failure is always run again.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

FILE = "loompa-suite.json"


def _git(root: Path, *args: str, env: dict[str, str] | None = None) -> str | None:
    try:
        res = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout.strip() if res.returncode == 0 else None


def tree_key(root: Path) -> str | None:
    """The hash git would give the worktree's files now, staged or not, without touching the
    real index: a copy of it takes the `add -A`."""
    index = _git(root, "rev-parse", "--git-path", "index")
    if not index:
        return None
    real = (root / index) if not Path(index).is_absolute() else Path(index)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "index"
        if real.is_file():
            shutil.copyfile(real, copy)
        env = {**os.environ, "GIT_INDEX_FILE": str(copy)}
        if _git(root, "add", "-A", env=env) is None:
            return None
        return _git(root, "write-tree", env=env)


def _path(root: Path) -> Path | None:
    p = _git(root, "rev-parse", "--git-path", FILE)
    if not p:
        return None
    return (root / p) if not Path(p).is_absolute() else Path(p)


def remember(root: Path, command: str, summary: str) -> None:
    """Keep a green full run of `command` on the files as they are now."""
    key, where = tree_key(root), _path(root)
    if not key or where is None:
        return
    try:
        where.write_text(
            json.dumps({"tree": key, "command": command, "summary": summary}), encoding="utf-8"
        )
    except OSError:
        pass


def recall(root: Path, command: str) -> str | None:
    """The summary of a green full run of `command` on exactly these files, or None."""
    where = _path(root)
    if where is None or not where.is_file():
        return None
    try:
        data = json.loads(where.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("command") != command or data.get("tree") != tree_key(root):
        return None
    summary = str(data.get("summary") or "")
    if "skipped (not verified" in summary:
        return None  # a run that skipped tests is no proof of them (SP-032), kept before or not
    return summary or None


def forget(root: Path) -> None:
    where = _path(root)
    if where is not None:
        where.unlink(missing_ok=True)
