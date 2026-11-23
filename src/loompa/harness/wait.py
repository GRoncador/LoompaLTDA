"""Waiting for the factory's next session at no cost (ADR-0096 §5), standard library only:

    python -m loompa.harness.wait --factory <slug> --url <panel>

The dispatching session runs it as a background command and is told when it ends: it ends as
soon as a job waits (printing one line about it), so the session spends nothing while the factory
works on the native routes or waits on the founder. It never claims the job: `next_job` does.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

POLL_S = 3.0


def waiting(url: str, slug: str, session: str = "") -> list[dict]:
    """The queued jobs, and the cancelled ones whose subagents must stop (`status: stop`); asking
    also tells the factory this session is alive."""
    query = f"?session={urllib.parse.quote(session)}" if session else ""
    with urllib.request.urlopen(  # noqa: S310 - the local panel
        f"{url.rstrip('/')}/api/factories/{slug}/harness/jobs{query}", timeout=10
    ) as r:
        data = json.loads(r.read() or b"{}")
    stop = [{**j, "status": "stop"} for j in data.get("cancelled") or []]
    return stop + [j for j in data.get("jobs") or [] if j.get("status") == "queued"]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="loompa-harness-wait")
    p.add_argument("--factory", required=True)
    p.add_argument("--url", default="http://127.0.0.1:8765")
    p.add_argument("--hours", type=float, default=8.0, help="give up after this long")
    p.add_argument("--session", default="", help="the session this wait belongs to")
    args = p.parse_args(argv)
    deadline = time.monotonic() + args.hours * 3600
    misses = 0
    while time.monotonic() < deadline:
        try:
            jobs = waiting(args.url, args.factory, args.session)
            misses = 0
        except (OSError, ValueError):
            misses += 1
            if misses * POLL_S > 300:
                print("The factory's panel has not answered for 5 minutes: it may be stopped.")
                return 1
            jobs = []
        stop = [j for j in jobs if j.get("status") == "stop"]
        if stop:
            which = ", ".join(
                f"{j.get('job_id')}" + (f" (subagent {j['agent_id']})" if j.get("agent_id") else "")
                for j in stop
            )
            print(
                f"The factory cancelled job(s) {which}: the founder stopped or restarted the work. "
                "Stop those subagents now (TaskStop), then start this wait again."
            )
            return 0
        if jobs:
            first = jobs[0]
            what = f"{first.get('role')} of {first.get('story_id') or 'the factory'}"
            print(f"{len(jobs)} job(s) waiting, first: {what}. Call next_job {len(jobs)} time(s).")
            return 0
        time.sleep(POLL_S)
    print("No job came in the time given. Start the wait again to keep dispatching.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
