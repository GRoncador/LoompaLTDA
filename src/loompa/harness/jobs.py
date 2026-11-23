"""The harness's queue (ADR-0096): one job per session a role hands to the founder's harness.

A job lives in the factory's kv store, so the engine (in the panel or in `loompa run`) and the
panel's endpoints the MCP server calls see the same queue. `claim` is atomic, so two harness
sessions never take the same job.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from loompa.store import now_iso

PREFIX = "harness:job:"
AGENT = "harness:agent:"  # subagent id -> the job it is doing
THREAD = "harness:thread:"  # thread -> the subagent that did its last session

# always a subagent's session; jobs saved before 23/11 may say "inline" (the dispatching
# session answered them itself, removed after S-003: ADR-0096)
Kind = Literal["session"]
Access = Literal["read", "edit"]
Status = Literal["queued", "claimed", "done", "failed", "cancelled"]
OPEN: tuple[str, ...] = ("queued", "claimed")
LONG_POLL_S = 25.0  # the longest one `next` call to the panel waits for a job


@dataclass
class Job:
    id: str
    role: str
    agent: str  # the Loompa that asked ("Worker Loompa"), shown on the panel
    kind: Kind
    access: Access
    cwd: str  # absolute: the story's worktree, or the factory's folder
    brief: str  # what the session gets: the role's rules, the material, the answer's contract
    # what a subagent that already did this thread's last session gets instead: the new part
    # only (the Worker's next task: the story's spec, plan and screens are already in its context)
    brief_more: str = ""
    story_id: str = ""
    model: str = ""  # the harness's model for a subagent (haiku, sonnet, opus)
    fence: list[str] = field(default_factory=list)  # paths an edit may touch (repo-relative)
    minutes: int = 60  # the session's time cap
    task: str = ""
    effort: str = ""  # the subagent's effort (low, medium, high, xhigh, max)
    tier: str = ""  # Loompa's tier of the call (tier1..tier3), for the card and the trace
    # a correction of an earlier session goes back to the same subagent: same thread, same agent
    thread: str = ""
    web: bool = False  # the role reaches the web in Loompa (research): the session may too
    session: str = ""  # the harness session that claimed it
    agent_id: str = ""  # the subagent doing it, once the session says
    touched_at: str = ""  # its subagent's last tool use
    status: Status = "queued"
    answer: dict[str, Any] | None = None
    error: str = ""
    usage: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    claimed_at: str = ""
    ended_at: str = ""

    def public(self) -> dict[str, Any]:
        return asdict(self)

    def owns(self, path: str) -> bool:
        """A path inside this job's folder."""
        try:
            Path(path).resolve().relative_to(Path(self.cwd).resolve())
        except (ValueError, OSError):
            return False
        return True


_last = [0]


def _id() -> str:
    # sortable by creation: the queue is served in order, two jobs of one instant included
    ns = max(time.time_ns(), _last[0] + 1)
    _last[0] = ns
    return f"{ns:020d}-{uuid.uuid4().hex[:6]}"


class JobBoard:
    def __init__(self, store: Any) -> None:
        self.store = store

    def _key(self, job_id: str) -> str:
        return PREFIX + job_id

    def _save(self, job: Job) -> None:
        self.store.set(self._key(job.id), json.dumps(job.public(), ensure_ascii=False))

    def get(self, job_id: str) -> Job | None:
        raw = self.store.get(self._key(job_id))
        return Job(**json.loads(raw)) if raw else None

    def add(self, **fields: Any) -> Job:
        job = Job(id=_id(), created_at=now_iso(), **fields)
        self._save(job)
        return job

    def all(self, *, status: tuple[str, ...] = ()) -> list[Job]:
        out = []
        for key in self.store.keys(PREFIX):
            raw = self.store.get(key)
            if not raw:
                continue
            job = Job(**json.loads(raw))
            if not status or job.status in status:
                out.append(job)
        return out

    def claim_next(self, session: str = "", *, slots: int = 0) -> Job | None:
        """The oldest queued job, now claimed by `session`; None when none waits. `slots`: at
        most this many stories' subagents at once (the factory's parallel stories); a job of
        no story (a meeting turn, a report) always goes."""
        for job in self.ready(slots):
            before = self.store.get(self._key(job.id)) or ""
            job.status, job.claimed_at, job.session = "claimed", now_iso(), session
            if self.store.claim(self._key(job.id), before, json.dumps(job.public(), ensure_ascii=False)):
                return job
        return None

    def ready(self, slots: int = 0) -> list[Job]:
        """The queued jobs a session may take now, oldest first: past `slots` stories with a
        subagent at work, another story's job waits (a story already at work goes on)."""
        working = {j.story_id for j in self.all(status=("claimed",)) if j.story_id}
        out = []
        for job in sorted(self.all(status=("queued",)), key=lambda j: j.id):
            if slots and job.story_id and job.story_id not in working:
                if len(working) >= slots:
                    continue
                working.add(job.story_id)
            out.append(job)
        return out


    def _end(self, job_id: str, status: Status, **fields: Any) -> Job | None:
        job = self.get(job_id)
        if job is None or job.status not in OPEN:
            return None
        for k, v in fields.items():
            setattr(job, k, v)
        job.status, job.ended_at = status, now_iso()
        self._save(job)
        return job

    def finish(self, job_id: str, answer: dict[str, Any], usage: dict[str, Any] | None = None) -> Job | None:
        return self._end(job_id, "done", answer=answer, usage=dict(usage or {}))

    def fail(self, job_id: str, error: str) -> Job | None:
        return self._end(job_id, "failed", error=error)

    def cancel(self, job_id: str, why: str = "") -> Job | None:
        return self._end(job_id, "cancelled", error=why)

    def drop_thread(self, thread: str) -> None:
        """The thread's next session starts a new subagent, with the whole brief."""
        if thread:
            self.store.set(THREAD + thread, "")

    def forget(self, job_id: str) -> None:
        self.store.set(self._key(job_id), "")

    def cancelled_for(self, session: str) -> list[Job]:
        """This session's jobs the factory cancelled (the founder stopped or restarted the work)
        that it has not been told about: their subagents should stop now. Each is told once."""
        out = []
        for job in self.all(status=("cancelled",)):
            told = f"harness:told:{job.id}"
            if job.session == session and session and not self.store.get(told):
                self.store.set(told, "1")
                out.append(job)
        return out

    def touch(self, job: Job) -> None:
        """Its subagent is at work (a tool use): the job is alive whatever its session says."""
        fresh = self.get(job.id)
        if fresh is not None and fresh.status == "claimed":
            fresh.touched_at = now_iso()
            self._save(fresh)

    def lost(self, job: Job, sessions: Sessions) -> bool:
        """A claimed job nobody is working on any more: its session closed (silent past LOST_S)
        and its subagent has not used a tool for as long."""
        if job.status != "claimed" or not job.session or sessions.alive(job.session):
            return False
        return time.time() - _epoch(job.touched_at or job.claimed_at) > LOST_S

    def remember(self, job_id: str, agent_id: str) -> Job | None:
        """The subagent doing a job: its tool uses map to the job, and the job's thread goes back
        to it for the next correction."""
        job = self.get(job_id)
        if job is None or not agent_id:
            return None
        self.store.set(AGENT + agent_id, job_id)
        job.agent_id = agent_id
        self._save(job)
        if job.thread:
            # the subagent lives in one session: another session cannot continue it
            self.store.set(THREAD + job.thread, json.dumps({"agent": agent_id, "session": job.session}))
        return job

    def by_agent(self, agent_id: str) -> Job | None:
        job_id = self.store.get(AGENT + agent_id) if agent_id else None
        job = self.get(job_id) if job_id else None
        return job if job is not None and job.status == "claimed" else None

    def agent_of(self, thread: str, session: str = "") -> str:
        """The subagent that did this thread's last session, when `session` holds it, to continue
        it ("" for a new one: another session, or none yet)."""
        raw = (self.store.get(THREAD + thread) or "") if thread else ""
        if not raw:
            return ""
        try:
            kept = json.loads(raw)
        except ValueError:
            return ""
        return str(kept.get("agent") or "") if kept.get("session", "") == session else ""

    def active_for(self, path: str = "") -> Job | None:
        """The claimed job a tool use belongs to: the one whose folder holds `path` (the deepest,
        a worktree inside the factory's folder), else the only one claimed."""
        claimed = self.all(status=("claimed",))
        if path:
            owners = [j for j in claimed if j.owns(path)]
            if owners:
                return max(owners, key=lambda j: len(j.cwd))
        return claimed[0] if len(claimed) == 1 else None


# ---------------------------------------------------------------------- the founder's sessions
SESSION = "harness:session:"
SEEN_S = 120  # a session not heard from in this long is not counted as open
LOST_S = 600  # a claimed job whose session and subagent are silent this long is given up


def _epoch(iso: str) -> float:
    from datetime import datetime

    try:
        return datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return 0.0


class Sessions:
    """The harness sessions dispatching for this factory, as each says it is alive: its MCP
    server's calls and its background wait. The panel shows them; two at once, a session in
    another folder or none while work waits are told to the founder."""

    def __init__(self, store: Any) -> None:
        self.store = store

    def seen(self, session: str, *, cwd: str = "") -> None:
        if not session:
            return
        key = SESSION + session
        old = json.loads(self.store.get(key) or "{}")
        self.store.set(
            key,
            json.dumps(
                {"id": session, "cwd": cwd or old.get("cwd", ""), "since": old.get("since") or now_iso(),
                 "seen": now_iso()},
                ensure_ascii=False,
            ),
        )

    def all(self) -> list[dict[str, Any]]:
        out = []
        now = time.time()
        for key in self.store.keys(SESSION):
            raw = self.store.get(key)
            if not raw:
                continue
            s = json.loads(raw)
            s["ago_s"] = round(now - _epoch(s.get("seen", "")))
            out.append(s)
        return out

    def open(self) -> list[dict[str, Any]]:
        return [s for s in self.all() if s["ago_s"] <= SEEN_S]

    def alive(self, session: str) -> bool:
        return any(s["id"] == session and s["ago_s"] <= LOST_S for s in self.all())


# ---------------------------------------------------------------------- a subagent's hand-back
HANDBACK = "harness:handback:"  # subagent id -> when it last ended its run (Claude Code's report)


def mark_handback(store: Any, agent_id: str, message: str = "") -> None:
    if agent_id:
        store.set(HANDBACK + agent_id, json.dumps({"at": now_iso(), "message": message[:20000]}))


def handback(store: Any, agent_id: str) -> tuple[str, str]:
    """(when the subagent last ended its run, its closing report); ("", "") when never."""
    raw = (store.get(HANDBACK + agent_id) or "") if agent_id else ""
    try:
        data = json.loads(raw)
    except ValueError:
        return raw, ""  # written before the report was kept
    return (str(data.get("at") or ""), str(data.get("message") or "")) if isinstance(data, dict) else ("", "")


# ---------------------------------------------------------------------- the plan's usage limit
LIMIT = "harness:limit"


def limit_until(store: Any) -> str:
    """When the founder's plan comes back, while it is over its usage limit ("" when it is not).
    Past that time it reads as over: the session says when work goes on."""
    raw = store.get(LIMIT) or ""
    if not raw:
        return ""
    try:
        data = json.loads(raw)
    except ValueError:
        return ""
    return str(data.get("until") or "")


def set_limit(store: Any, until: str, why: str = "") -> None:
    store.set(LIMIT, json.dumps({"until": until, "why": why, "since": now_iso()}) if until else "")
