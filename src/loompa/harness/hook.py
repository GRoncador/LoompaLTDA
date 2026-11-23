"""The hook the harness runs before and after each tool use (ADR-0096 §3), standard library
only: it runs twice per tool use, so it must start in milliseconds, not load the whole CLI.

    python -m loompa.harness.hook --factory <slug> --url <panel>

Before a tool use, a refusal is printed the way the harness reads it. When the panel cannot be
asked, a change is refused (fail closed) and a read goes on.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

READS = frozenset({"Read", "Glob", "Grep", "LS"})


def ask_panel(url: str, slug: str, event: str, payload: dict) -> dict:
    body = json.dumps({"event": event, "payload": payload}).encode()
    req = urllib.request.Request(
        f"{url.rstrip('/')}/api/factories/{slug}/harness/hook",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - the local panel
        return json.loads(r.read() or b"{}")


def decide(slug: str, url: str, raw: str) -> str:
    """What to print for one hook call ("" lets the tool run)."""
    try:
        payload = json.loads(raw or "{}")
    except ValueError:
        return ""
    event = str(payload.get("hook_event_name") or "")
    tool = str(payload.get("tool_name") or "")
    try:
        verdict = ask_panel(url, slug, event, payload)
    except urllib.error.HTTPError as exc:
        verdict = {"allow": False, "reason": f"the factory refused the check ({exc.code})"}
    except (OSError, ValueError):
        verdict = {
            "allow": tool in READS or tool.startswith("mcp__loompa__"),
            "reason": "the factory's panel does not answer: start it (loompa dashboard) and try again",
        }
    if event != "PreToolUse" or verdict.get("allow"):
        return ""
    return json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": str(verdict.get("reason") or "refused by the factory"),
            }
        }
    )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="loompa-harness-hook")
    p.add_argument("--factory", required=True)
    p.add_argument("--url", default="http://127.0.0.1:8765")
    args = p.parse_args(argv)
    out = decide(args.factory, args.url, sys.stdin.read())
    if out:
        sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
