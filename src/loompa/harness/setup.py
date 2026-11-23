"""The files the founder's harness session starts with (ADR-0096 §6), and the hook it runs.

`loompa harness setup` writes them under `<factory>/.loompa/harness/` (never in the product's
code) and prints the command that opens the session. Nothing here starts the harness: the founder
does, in his own terminal, signed in with his own account.
"""

from __future__ import annotations

import json
import shlex
import shutil
import sys
from pathlib import Path
from typing import Any

from loompa.harness.mcp_server import DEFAULT_URL, wait_command

FOLDER = Path(".loompa") / "harness"

# English: the harness's model reads them
_HANDBACK = (
    " When you are done, call finish_job with the job id and the JSON object the brief asks for, "
    "as text; when you cannot do it, call fail_job with the reason in one sentence. The answer goes "
    "only through finish_job, before you end: your closing report reaches the coordinator, never "
    "the factory. Your whole report is then one line, 'handed back' or 'not handed back: <why>': it goes back into the "
    "dispatching session's context, which every one of its turns reads again."
)
WORKER_AGENT = (
    "You do one working session of the Loompa software factory as its developer. Your prompt "
    "names the job and the file holding its brief: its instructions, its material and the "
    "answer's contract. Read the brief whole and follow it to the letter; work only in the "
    "working folder it names." + _HANDBACK
)
READER_AGENT = (
    "You do one session of the Loompa software factory that only reads: a plan, a review, a "
    "judgement. Your prompt names the job and the file holding its brief. Read the brief whole "
    "and follow it to the letter. Change no file." + _HANDBACK
)
HANDBACK_TOOLS = [
    "mcp__loompa__finish_job",
    "mcp__loompa__fail_job",
    "mcp__loompa__progress",
    "mcp__loompa__loompa_tool",
]


def loompa_command() -> str:
    found = shutil.which("loompa")
    return found or f"{sys.executable} -m loompa"


def files(root: Path, slug: str, url: str = DEFAULT_URL, *, parallel: int = 2) -> dict[str, Any]:
    cmd = loompa_command()
    # the light hook: standard library only, it runs twice per tool use
    hook = (
        f"{shlex.quote(sys.executable)} -m loompa.harness.hook"
        f" --factory {shlex.quote(slug)} --url {shlex.quote(url)}"
    )
    return {
        "mcp.json": {
            "mcpServers": {
                "loompa": {
                    "command": cmd.split()[0],
                    "args": [*cmd.split()[1:], "harness", "mcp", "--factory", slug, "--url", url,
                             "--parallel", str(parallel)],
                }
            }
        },
        "settings.json": {
            # Loompa's own tools, and the background wait for work, run without asking each time
            "permissions": {"allow": ["mcp__loompa", f"Bash({wait_command(url, slug)}:*)"]},
            "hooks": {
                event: [{"matcher": "*", "hooks": [{"type": "command", "command": hook}]}]
                for event in ("PreToolUse", "PostToolUse")
            },
        },
        "agents.json": {
            "loompa-worker": {
                "description": "Does one Loompa working session (the developer's) in a story's worktree.",
                "prompt": WORKER_AGENT,
                "tools": ["Read", "Edit", "Write", "Glob", "Grep", "Bash", *HANDBACK_TOOLS],
            },
            "loompa-reader": {
                "description": "Does one Loompa session that only reads (a plan, a review, a judgement).",
                "prompt": READER_AGENT,
                "tools": ["Read", "Glob", "Grep", "Bash", *HANDBACK_TOOLS],
            },
        },
    }


def write(root: Path, slug: str, url: str = DEFAULT_URL, *, parallel: int = 2) -> tuple[Path, str]:
    """Write the files and return the folder and the command that opens the session."""
    folder = root / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    for name, body in files(root, slug, url, parallel=parallel).items():
        (folder / name).write_text(json.dumps(body, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    command = (
        # the dispatching session only hands work out: a light model is enough, and each of its
        # turns re-reads its whole context (app-batucada S-003 ran it on Opus)
        f"cd {shlex.quote(str(root))} && claude --model sonnet"
        f" --mcp-config {shlex.quote(str(folder / 'mcp.json'))}"
        f" --settings {shlex.quote(str(folder / 'settings.json'))}"
        f" --agents \"$(cat {shlex.quote(str(folder / 'agents.json'))})\""
    )
    return folder, command


def run_hook(slug: str, url: str, raw: str) -> tuple[int, str]:
    """One hook call of the session: (exit code, what to print). See `loompa.harness.hook`."""
    from loompa.harness.hook import decide

    return 0, decide(slug, url, raw)
