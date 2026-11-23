"""A harness session's token use, read from its own transcript (ADR-0096): the harness does not
tell the dispatching session what a subagent spent, so the trace (Phoenix), the card and the
reports had no tokens at all (app-batucada S-003, 156 jobs). Only the local log of the founder's
own session is read, never a credential.

Claude Code writes a subagent's transcript at `<session transcript without .jsonl>/subagents/
agent-<id>.jsonl`; its hook input names the session's transcript (`transcript_path`) and, in
newer versions, the subagent's own (`agent_transcript_path`).
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


def subagent_transcript(payload: dict[str, Any], agent_id: str) -> Path | None:
    own = str(payload.get("agent_transcript_path") or "")
    if own and Path(own).is_file():
        return Path(own)
    main = str(payload.get("transcript_path") or "")
    if not main or not agent_id:
        return None
    name = f"agent-{agent_id}.jsonl"
    given = Path(main)
    if given.name == name and given.is_file():  # inside a subagent the hook may name its own
        return given
    for path in (
        given.with_suffix("") / "subagents" / name,  # the session's transcript was named
        given.parent / name,  # a sibling in the subagents folder
    ):
        if path.is_file():
            return path
    return None


def _at(iso: str) -> float:
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def usage_of(path: Path, *, since: str = "") -> dict[str, Any]:
    """The tokens of the turns after `since` (the job's claim: a subagent continued for the next
    task keeps one transcript). `input_tokens` is the whole prompt, cached part included."""
    start = _at(since) if since else 0.0
    t = {"input": 0, "cache_read": 0, "cache_write": 0, "output": 0, "turns": 0}
    model = ""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        msg = row.get("message") if isinstance(row, dict) else None
        if row.get("type") != "assistant" or not isinstance(msg, dict) or not msg.get("usage"):
            continue
        if start and _at(str(row.get("timestamp") or "")) < start:
            continue
        u = msg["usage"]
        t["input"] += int(u.get("input_tokens") or 0)
        t["cache_read"] += int(u.get("cache_read_input_tokens") or 0)
        t["cache_write"] += int(u.get("cache_creation_input_tokens") or 0)
        t["output"] += int(u.get("output_tokens") or 0)
        t["turns"] += 1
        if str(msg.get("model") or "").startswith("claude"):
            model = msg["model"]
    if not t["turns"]:
        return {}
    return {
        "input_tokens": t["input"] + t["cache_read"] + t["cache_write"],
        "cache_read_tokens": t["cache_read"],
        "cache_write_tokens": t["cache_write"],
        "output_tokens": t["output"],
        "turns": t["turns"],
        **({"model": model} if model else {}),
    }


def transcript_usage(payload: dict[str, Any], agent_id: str, *, since: str = "") -> dict[str, Any]:
    path = subagent_transcript(payload, agent_id)
    return usage_of(path, since=since) if path else {}
