"""Loompa's MCP server for the founder's harness session (ADR-0096 §5), over stdio.

The harness starts it (`loompa harness mcp`, written by `loompa harness setup`). It holds no
state: each tool is a call to the panel, so the engine, the queue and the dashboard stay the
panel's. Two kinds of tools:
- dispatching: take the factory's next session, hand it to a subagent (or answer a short one),
  hand the answer back;
- the founder's: what the panel's buttons do (status, inbox, brainstorm, sprint meeting), so the
  founder can run a whole sprint from the session. They carry his words and never decide for
  him, and the ones that make the factory think return at once: the thinking is a job this same
  session does, so waiting on it would wait on itself.
Tool descriptions and results are English: the harness's model reads them.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
import threading
import time
import uuid
from typing import Any

import httpx

from loompa.harness.jobs import LONG_POLL_S

DEFAULT_URL = "http://127.0.0.1:8765"
SUBAGENT = {"edit": "loompa-worker", "read": "loompa-reader"}
QUICK_S = 4.0  # how long a founder tool waits before saying "sent"


WAIT_MODULE = "-m loompa.harness.wait"


def wait_command(url: str, factory: str, session: str = "") -> str:
    return (
        f"{shlex.quote(sys.executable)} {WAIT_MODULE}"
        f" --factory {shlex.quote(factory)} --url {shlex.quote(url)}"
        + (f" --session {shlex.quote(session)}" if session else "")
    )


DISPATCH = """You dispatch the sessions of the Loompa software factory "{factory}". The factory's
engine decides what is done and in which order; you do each session it hands you, under its rules.
The founder may also talk to the factory through you (status, inbox, meetings): see the end.

How to wait for work, at no cost: run this as a background shell command (run_in_background):
    {wait}
It ends, and you are told, as soon as a job waits, and how many. Then:
1. Call `next_job` once for each job the wait announced (not once more to see that none is
   left: every call is a turn of this session). For each job:
   - kind "inline" (a short call the factory asks you to answer yourself): do it here,
     following its brief to the letter. It only reads: change no file. Then call `finish_job`
     with the JSON the brief asks for.
   - kind "session": hand it to a subagent, in the background, and go on:
     - when the job gives `continue_agent`, send it to that subagent with SendMessage (it did
       this thread's last session: the correction belongs in the same context);
     - otherwise start the subagent the job names (`subagent`) with the Agent tool, on the job's
       `model` and `effort`, and then call `remember_agent` with the job id and the new agent's id.
     - Either way, the whole message is: "Loompa job <job_id>. Working folder: <cwd>. Your brief
       is the file <brief_file>: read it whole, do it, and hand your answer back with
       finish_job (or fail_job)." Never read the brief yourself: it would fill this session.
2. Start the wait again. When a subagent returns, its reply says whether it handed its job
   back; if it did not, call `fail_job` with what happened, in one sentence. When the wait says
   the factory cancelled jobs (the founder stopped or restarted the work), stop those subagents
   at once with TaskStop: their work is no longer wanted and every minute spends the plan.
3. Start every job you get: the factory hands out only what may run now (its parallel stories).
4. When you are told the plan's usage limit is reached, call `plan_limit` with the time it
   comes back, as you were told it, and start no new subagent. Leave the jobs you hold as they
   are: none is lost, and the factory waits for them. When the limit resets, go on with them.

Never edit a file yourself, never change a brief, never answer a job's questions for it, never run
git commands that change history. A tool the factory refuses comes back with the reason: follow it.
Between jobs, say in one line what you finished (story and role): the panel shows the rest.

The founder's tools (status, inbox, answer_inbox, brainstorm, meeting_open, meeting_say,
meeting_view, meeting_propose, meeting_commit, engine) carry his words: pass exactly what he typed
or chose, and never answer, approve or choose for him. The ones that make the factory think
return at once; the thinking comes to you as a job, and you show the result with meeting_view.
"""


class Panel:
    def __init__(self, url: str, factory: str) -> None:
        self.root = f"{url.rstrip('/')}/api/factories/{factory}"
        self.base = f"{self.root}/harness"
        self.http = httpx.Client(timeout=LONG_POLL_S + 15)
        # this harness session, as the factory knows it: one MCP server per session
        self.session = uuid.uuid4().hex[:12]
        self.cwd = os.getcwd()

    def warnings(self) -> str:
        """What the factory says about this session (another folder, another session open, the
        harness off), to put before a tool's answer; "" when all is right."""
        try:
            said = self.post("/hello", {"session": self.session, "cwd": self.cwd})
        except Exception:  # noqa: BLE001 - the tool itself reports an unreachable panel
            return ""
        notes = said.get("warnings") or []
        return ("WARNING: " + " ".join(notes) + "\n\n") if notes else ""

    def _check(self, r: Any) -> Any:
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except ValueError:
                detail = r.text
            raise RuntimeError(f"the factory refused this: {detail}")
        return r.json()

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._check(self.http.post(self.base + path, json=body))

    def get_root(self, path: str) -> Any:
        return self._check(self.http.get(self.root + path))

    def post_root(self, path: str, body: dict[str, Any]) -> Any:
        return self._check(self.http.post(self.root + path, json=body))


def job_view(job: dict[str, Any]) -> dict[str, Any]:
    """What the dispatching session needs of a job."""
    session = job["kind"] == "session"
    return {
        "job_id": job["id"],
        "kind": job["kind"],
        "story": job.get("story_id") or "",
        "role": job["role"],
        "subagent": SUBAGENT[job["access"]] if session else "",
        "model": job.get("model") or "",
        "effort": job.get("effort") or "",
        "cwd": job["cwd"],
        "minutes": job.get("minutes"),
        **(
            # a working session reads its brief from the file; a correction goes back to the
            # subagent that did the thread's last session
            {
                "brief_file": job.get("brief_file") or "",
                "continue_agent": job.get("continue_agent") or "",
            }
            if session
            else {"brief": job["brief"]}
        ),
    }


def _background(call: Any, quick: float = QUICK_S) -> str:
    """Run a founder call that may make the factory think; its result when quick, else "sent"."""
    box: dict[str, Any] = {}

    def run() -> None:
        try:
            box["out"] = call()
        except Exception as exc:  # noqa: BLE001 - reported to the session in plain words
            box["err"] = str(exc)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(quick)
    if "err" in box:
        return f"The factory refused it: {box['err']}"
    if "out" in box:
        return json.dumps(box["out"], ensure_ascii=False)[:6000]
    return (
        "Sent. The factory is thinking: its turn comes to you as a job (take it with next_job), "
        "then show the result with meeting_view or status."
    )


def _status(panel: Panel) -> str:
    o = panel.get_root("/overview")
    sprint = o.get("sprint") or {}
    lines = [
        f"Engine: {(o.get('factory') or {}).get('engine_state')}. "
        f"Sprint {sprint.get('id', '-')}: {sprint.get('status', 'none')}"
        + (f" — {sprint.get('goal')}" if sprint.get("goal") else ""),
    ]
    for col in o.get("columns") or []:
        cards = col.get("stories") or col.get("cards") or []
        if cards and col.get("key") != "DONE":
            names = ", ".join(f"{c['id']} {c.get('title', '')}"[:70] for c in cards[:12])
            lines.append(f"{col['key']}: {names}")
    pending = [i for i in o.get("inbox") or [] if i.get("status") == "pending"]
    lines.append(f"Inbox: {len(pending)} waiting for the founder" + (" (use inbox)" if pending else ""))
    return "\n".join(lines)


def _inbox(panel: Panel) -> str:
    items = panel.get_root("/inbox")
    if not items:
        return "Nothing waits for the founder."
    out = []
    for m in items[:10]:
        opts = "; ".join(f"{o.get('key')}={o.get('label')}" for o in m.get("options") or [])
        out.append(
            f"[{m['id']}] {m.get('story_id') or ''} {m.get('title')}\n"
            f"{(m.get('context') or '')[:1500]}\nOptions: {opts or '(free text)'}"
        )
    return "\n\n".join(out)


def build(url: str, factory: str, *, parallel: int = 2):  # noqa: ANN201, C901 - MCPServer
    from mcp.server.mcpserver import MCPServer

    panel = Panel(url, factory)
    # `parallel` is kept so session files written before still start; the factory itself now
    # hands out only what may run (`schedule.max_parallel`, the founder's parallel stories)
    del parallel
    text = DISPATCH.format(factory=factory, wait=wait_command(url, factory, panel.session))
    server = MCPServer("loompa", instructions=text)

    # ------------------------------------------------------------------ dispatching
    @server.tool()
    def next_job(wait_seconds: int = 0) -> str:
        """Take the factory's next session (claimed for you). Returns the job as JSON, or says
        none is waiting. Waiting is the background wait command's job: leave wait_seconds at 0."""
        deadline = time.monotonic() + max(0, min(int(wait_seconds), 600))
        while True:
            left = deadline - time.monotonic()
            data = panel.post(
                "/next",
                {"wait_s": max(0.0, min(LONG_POLL_S, left)), "session": panel.session, "cwd": panel.cwd},
            )
            notes = data.get("warnings") or []
            told = ("WARNING: " + " ".join(notes) + "\n\n") if notes else ""
            if data.get("job"):
                return told + json.dumps(job_view(data["job"]), ensure_ascii=False)
            if time.monotonic() >= deadline:
                return told + "No job is waiting. Start the background wait again."

    @server.tool()
    def remember_agent(job_id: str, agent_id: str) -> str:
        """Tell the factory which subagent you started for a job: its tool uses are checked as
        that job's, and a later correction of the same thread goes back to it."""
        panel.post(f"/jobs/{job_id}/agent", {"agent_id": agent_id})
        return "ok"

    @server.tool()
    def finish_job(job_id: str, answer: str, total_tokens: int = 0, duration_ms: int = 0) -> str:
        """Hand a session's answer back: `answer` is the JSON object its brief asks for, as text.
        Add the token count and duration when known."""
        usage = {k: v for k, v in (("total_tokens", total_tokens), ("duration_ms", duration_ms)) if v}
        panel.post(f"/jobs/{job_id}/finish", {"answer": answer, "usage": usage})
        return "Handed back."

    @server.tool()
    def fail_job(job_id: str, error: str) -> str:
        """Tell the factory a session could not be done, in one sentence."""
        panel.post(f"/jobs/{job_id}/fail", {"error": error[:2000] or "no reason given"})
        return "The factory was told."

    @server.tool()
    def plan_limit(until: str, why: str = "") -> str:
        """Tell the factory the founder's plan reached its usage limit and when it comes back
        (as the harness said it, e.g. "2:20pm (Europe/Madrid)"). Its jobs wait; none is cancelled."""
        panel.post("/limit", {"until": until[:120], "why": why[:300]})
        return "The factory was told: its jobs wait for the plan to come back."

    @server.tool()
    def loompa_tool(job_id: str, name: str, arguments: str = "{}") -> str:
        """Run one of the role's own Loompa tools the brief lists (not the file tools: use your
        own for those). `arguments` is a JSON object, as the brief gives the tool's parameters."""
        try:
            args = json.loads(arguments or "{}")
        except ValueError:
            return "arguments must be a JSON object"
        out = panel.post(f"/jobs/{job_id}/tool", {"name": name, "arguments": args})
        return ("" if out.get("ok") else "error: ") + str(out.get("output") or "")

    @server.tool()
    def progress(job_id: str, note: str) -> str:
        """Optional: a short line on what a long session is doing now, for the factory's panel."""
        panel.post(f"/jobs/{job_id}/progress", {"note": note[:300]})
        return "ok"

    # ------------------------------------------------------------------ the founder's
    @server.tool()
    def status() -> str:
        """The factory now: the engine, the sprint, the cards by column, the inbox count."""
        return panel.warnings() + _status(panel)

    @server.tool()
    def inbox() -> str:
        """What waits for the founder: each note with its id, its text and its options."""
        return _inbox(panel)

    @server.tool()
    def answer_inbox(item_id: str, option_key: str = "", text: str = "") -> str:
        """The founder's answer to an inbox note: the option he chose and his own words."""
        body = {k: v for k, v in (("option_key", option_key), ("text", text)) if v}
        return _background(lambda: panel.post_root(f"/inbox/{item_id}/reply", body))

    @server.tool()
    def brainstorm(goals: str) -> str:
        """Ask the factory's Product Manager for new ideas on the founder's goals (his words)."""
        return _background(lambda: panel.post_root("/meeting", {"goals": goals}))

    @server.tool()
    def meeting_open(kind: str = "meeting") -> str:
        """Open (or resume) a conversation: "meeting" (the Sprint Meeting) or "brainstorm"."""
        return _background(lambda: panel.post_root("/conversations", {"kind": kind}))

    @server.tool()
    def meeting_say(conversation_id: str, text: str) -> str:
        """The founder's message in a meeting, exactly as he wrote it."""
        return _background(
            lambda: panel.post_root(f"/conversations/{conversation_id}/messages", {"text": text}),
            quick=1.0,
        )

    @server.tool()
    def meeting_view(conversation_id: str) -> str:
        """The meeting as it stands: its last turns and its draft."""
        conv = panel.get_root(f"/conversations/{conversation_id}")
        turns = (conv.get("turns") or [])[-6:]
        said = "\n\n".join(
            f"{t.get('name') or t.get('who')}: {str(t.get('text', ''))[:2500]}" for t in turns
        )
        draft = json.dumps(conv.get("draft") or {}, ensure_ascii=False)[:3000]
        return f"{said}\n\nDraft: {draft}"

    @server.tool()
    def meeting_propose(conversation_id: str) -> str:
        """Ask the Product Owner for the sprint proposal of this meeting."""
        return _background(
            lambda: panel.post_root(f"/conversations/{conversation_id}/propose", {}), quick=1.0
        )

    @server.tool()
    def meeting_commit(conversation_id: str, start_sprint: bool = True, goal: str = "") -> str:
        """The founder's OK to the meeting: save it and, with start_sprint, start the sprint."""
        body = {"start_sprint": start_sprint, "goal": goal}
        return _background(lambda: panel.post_root(f"/conversations/{conversation_id}/commit", body))

    @server.tool()
    def engine(action: str) -> str:
        """The production line: "start", "pause" (calls in flight finish first) or "stop"."""
        if action not in ("start", "pause", "stop"):
            return "action is start, pause or stop"
        return json.dumps(panel.post_root(f"/engine/{action}", {}), ensure_ascii=False)

    # ------------------------------------------------------------------ slash commands
    @server.prompt()
    def run() -> str:
        """Start dispatching the factory's sessions."""
        return panel.warnings() + text

    @server.prompt()
    def sprint() -> str:
        """Run a Sprint Meeting with the founder, from the session."""
        return (
            "Open the Sprint Meeting with meeting_open, show the founder its first turn with "
            "meeting_view, and relay his messages with meeting_say, exactly as he writes them. "
            "Keep dispatching jobs meanwhile: each turn of the Product Owner is one. When he asks "
            "for the proposal, call meeting_propose; when he gives his OK, meeting_commit."
        )

    @server.prompt()
    def founder() -> str:
        """Show the factory's status and what waits for the founder."""
        return (
            "Call status and inbox and show both to the founder, briefly. For each inbox note, "
            "wait for his answer and pass it with answer_inbox, exactly as he gives it."
        )

    return server


def serve(url: str, factory: str, *, parallel: int = 2) -> None:
    build(url, factory, parallel=parallel).run("stdio")
