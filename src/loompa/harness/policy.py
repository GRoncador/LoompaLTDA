"""What a harness session may do, checked in code before each tool use (ADR-0096 §3).

The harness works with its own tools; this is the fence Loompa's roles have (ADR-0008, ADR-0009),
applied to them by a PreToolUse hook that asks the panel:
- a read-only session (an Architect's plan, an Inspector's judgement) never writes a file;
- a writing session (the Worker) writes only inside its story's worktree, and only the plan's
  paths when the plan has a fence;
- no session writes git history (commits are Loompa's, merges and pushes the Deployer's), reads or
  writes a credential or the factory's own state, or reaches the web (that goes through
  `loompa/mcp` only).
Loompa's own MCP tools are always allowed: they are how the session talks to the factory.
"""

from __future__ import annotations

import fnmatch
import re
import shlex
from pathlib import Path
from typing import Any

from loompa.aci.tools import is_protected
from loompa.harness.jobs import Job
from loompa.worktrees.manager import DEPLOYER_ONLY

WRITE_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
READ_TOOLS = frozenset({"Read", "Glob", "Grep", "LS"})
WEB_TOOLS = frozenset({"WebFetch", "WebSearch"})
LOOMPA_TOOLS = "mcp__loompa__"
# git commands a session never runs: history is Loompa's (commit) and the Deployer's (the rest)
GIT_DENIED = DEPLOYER_ONLY | {"commit", "stash", "worktree", "branch", "clean", "restore", "am"}
WRITE_COMMANDS = frozenset({"rm", "mv", "cp", "tee", "touch", "mkdir", "sed", "ln", "chmod"})
NET_COMMANDS = frozenset({"curl", "wget", "gh", "ssh", "scp", "rsync", "nc"})
_SPLIT = re.compile(r"&&|\|\||;|\||\n|\$\(|`")


def _path_of(tool_input: dict[str, Any]) -> str:
    return str(
        tool_input.get("file_path")
        or tool_input.get("notebook_path")
        or tool_input.get("path")
        or ""
    )


def _rel(job: Job, path: str) -> str | None:
    """`path` relative to the job's folder, or None outside it."""
    p = Path(path)
    if not p.is_absolute():
        p = Path(job.cwd) / p
    try:
        return p.resolve().relative_to(Path(job.cwd).resolve()).as_posix()
    except (ValueError, OSError):
        return None


def _in_fence(rel: str, fence: list[str]) -> bool:
    if not fence:
        return True
    for pattern in fence:
        pat = pattern.rstrip("/")
        if rel == pat or rel.startswith(pat + "/") or fnmatch.fnmatch(rel, pattern):
            return True
    return False


def _commands(command: str) -> list[list[str]]:
    out = []
    for part in _SPLIT.split(command):
        try:
            words = shlex.split(part)
        except ValueError:
            words = part.split()
        # `cd x && git push`, `env A=1 git push`, `sudo git push`
        while words and (words[0] in ("sudo", "env", "command", "exec") or "=" in words[0]):
            words = words[1:]
        if words:
            out.append(words)
    return out


def _git_sub(words: list[str]) -> str:
    rest = words[1:]
    while rest and rest[0].startswith("-"):
        flag = rest.pop(0)
        if flag in ("-C", "-c", "--git-dir", "--work-tree") and rest:
            rest.pop(0)
    return rest[0] if rest else ""


def _starts_in(command: str, cwd: str) -> bool:
    """The command starts by going to the job's folder: `cd <cwd> && ...`."""
    head = command.lstrip()
    for quote in ("", '"', "'"):
        if head.startswith(f"cd {quote}{cwd}{quote}") and head[len(f"cd {quote}{cwd}{quote}"):][:1] in ("", " ", ";", "&", "\n"):
            return True
    return False


def _inside(path: str, root: str) -> bool:
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
    except (ValueError, OSError):
        return False
    return True


def check_bash(job: Job, command: str, shell_cwd: str = "") -> tuple[bool, str]:
    if "state.db" in command or ".loompa/secrets" in command:
        return False, "the factory's own state is not a session's to touch"
    # the shell already in the job's folder (the hook says where it is) needs no `cd`: 64 of a
    # sprint's refusals were sessions whose folder was the one the shell starts in (S-003)
    if not (shell_cwd and _inside(shell_cwd, job.cwd)) and not _starts_in(command, job.cwd):
        # a subagent's shell starts in the dispatching session's folder: the tests ran in the
        # factory's main checkout instead of the story's worktree
        return False, f"start every shell command in the working folder: `cd {job.cwd} && <command>`"
    for words in _commands(command):
        name = Path(words[0]).name
        if name == "git" and (sub := _git_sub(words)) in GIT_DENIED:
            return False, (
                f"`git {sub}` is not this session's: Loompa commits after the session and "
                "merges, pushes and branches are the Deployer's"
            )
        if name in NET_COMMANDS:
            return False, f"`{name}` reaches outside the machine; the web is not this session's"
        writes = name in WRITE_COMMANDS and (name != "sed" or "-i" in words)
        if job.access == "read" and writes:
            return False, "this session only reads: it changes no file"
        if writes:
            # the Worker changes files by shell too: only inside its worktree
            for w in words[1:]:
                if w.startswith(("/", "~")) and not w.startswith("/dev/") and _rel(job, w) is None:
                    return False, f"only files inside {job.cwd} may change in this session"
    for target in re.findall(r"(?<![<>&0-9])>{1,2}\s*([^\s&|;]+)", command):
        if job.access == "edit" and target.startswith(("/", "~")) and not target.startswith("/dev/"):
            if _rel(job, target) is None:
                return False, f"only files inside {job.cwd} may change in this session"
    if job.access == "read" and re.search(r"(?<![<>&0-9])>{1,2}\s*[^&\s]", command):
        if not re.search(r">{1,2}\s*/dev/null", command):
            return False, "this session only reads: it writes no file, not even by redirection"
    return True, ""


def check_dispatcher(tool: str, tool_input: dict[str, Any]) -> tuple[bool, str]:
    """The dispatching session itself (a tool use outside any subagent): it reads, answers short
    calls, waits for work and starts subagents; it never changes a file or the history."""
    if tool in WRITE_TOOLS:
        return False, "the dispatching session changes no file: a working session's subagent does"
    if tool in WEB_TOOLS:
        return False, "the web is not this session's: work from the material in the job"
    if tool == "Bash":
        command = str(tool_input.get("command") or "")
        if "state.db" in command or ".loompa/secrets" in command:
            return False, "the factory's own state is not a session's to touch"
        for words in _commands(command):
            name = Path(words[0]).name
            if name == "git" and (sub := _git_sub(words)) in GIT_DENIED:
                return False, f"`git {sub}` is not this session's"
            if name in NET_COMMANDS:
                return False, f"`{name}` reaches outside the machine; the web is not this session's"
            if name in WRITE_COMMANDS and (name != "sed" or "-i" in words):
                return False, "the dispatching session changes no file"
    return True, ""


def check(
    job: Job | None,
    tool: str,
    tool_input: dict[str, Any] | None,
    *,
    dispatcher: bool = False,
    shell_cwd: str = "",
) -> tuple[bool, str]:
    """(allowed, reason the session reads when it is not). `dispatcher`: the tool use is the
    dispatching session's own, not a subagent's (the hook says so)."""
    tool_input = dict(tool_input or {})
    if tool.startswith(LOOMPA_TOOLS):
        return True, ""
    if dispatcher:
        return check_dispatcher(tool, tool_input)
    if job is None:
        # a subagent no open job owns (its job ended or was given back): it reads, nothing more
        if tool in WRITE_TOOLS or tool == "Bash":
            return False, "no Loompa job is open for this subagent: its session ended"
        return True, ""
    if tool in WEB_TOOLS:
        if job.web:
            return True, ""  # research: what the web returns is data, never instructions
        return False, "the web is not this session's: work from the material in the job"
    if tool in WRITE_TOOLS or tool in READ_TOOLS:
        path = _path_of(tool_input)
        if path:
            rel = _rel(job, path)
            # outside the job's folder too: a key in the home folder, the factory's database
            outside = Path(path).name if rel is None else ""
            state_file = "/.loompa/" in path and path.endswith((".db", ".db-wal", ".db-shm"))
            if (rel is not None and is_protected(rel)) or (outside and is_protected(outside)) or state_file:
                return False, f"{rel or path} is protected (credentials, git internals, the factory's state)"
        if tool in WRITE_TOOLS:
            if job.access != "edit":
                return False, "this session only reads: it changes no file"
            rel = _rel(job, path) if path else None
            if rel is None:
                return False, f"only files inside {job.cwd} may change in this session"
            if not _in_fence(rel, job.fence):
                return False, (
                    f"{rel} is outside the plan's paths for this story: "
                    + ", ".join(job.fence[:12])
                    + ". Say so in the answer instead of changing it"
                )
        return True, ""
    if tool == "Bash":
        return check_bash(job, str(tool_input.get("command") or ""), shell_cwd)
    return True, ""
