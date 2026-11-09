"""Layer 0 of the founder-note triage: measured in code, no model (proposal of 28/10, SP-033).

Every stop the founder would read goes through here first. Layer 0 never reads what an option
means: it looks at who wrote the options (the code's fixed set of actions, or a model's sentences)
and at signals the factory measured itself between the founder's last answer and this stop: its
own cut marks in the prompt of the agent that stopped, a tool that said "no such file" for a file
the story's branch held, tasks ended by the loop guard, answers cut by the provider, the same stop
again with nothing done since the founder answered, a cost cap passed again with nothing finished.

It routes each note to one of: the founder (options the code built, no strong signal), the
Architect (options a model wrote: layer 1 judges what they mean), Wonka (a strong signal: the
factory's own code may be at fault, layer 2), or the backlog (the third question from the same
point, the rule the engine already has). Nothing here is wired into the engine yet: `replay` runs
the rules over a factory's history so the thresholds can be measured before anyone decides.

Thresholds are provisional until the replay is read against what really happened.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
from collections import defaultdict
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from loompa.store import Store, now_iso
from loompa.trace import read_trace, trace_dir

# --------------------------------------------------------------------------- the decisions


class Origin(StrEnum):
    CODE = "code"  # every option is an action the engine knows (retry, skip, approve, …)
    MODEL = "model"  # at least one option is a model's sentence (opt1, respec, resolved, …)


class Route(StrEnum):
    FOUNDER = "founder"
    ARCHITECT = "architect"
    WONKA = "wonka"
    PARK = "park"


# keys `executable_options` gives a model's sentence: the label is the model's, whatever action
MODEL_KEY = re.compile(r"^(opt|respec|resolved|redesign)\d*$")
RETRY_KEYS = ("retry", "continue")

# the factory's own marks for material it cut and gave no way to read (design and spec rooms),
# kept for the traces written before ADR-0086 (09/11): every cut since is readable with
# `read_document`, so a mark of `loompa.cuts` is not one of these;
# "[cut here; the whole screen is in …]" names the file, so it is not one of them
# an approved screen cut by the room: the text since 1a7b37b (27/10) and since 05ed022 (28/10);
# the product's current markup ("cut here: N more characters -->") is not an approved screen
SCREEN_CUT = re.compile(
    r"cut here: \d+ more characters of this screen|cut here by the factory's room: \d+ more"
)
SPEC_CUT = re.compile(r"section cut here: \d+ more")
PRUNED_MARK = "[pruned]"  # old tool results dropped from a long history: normal, a fact only
MISSING_FILE = "no such file"  # read_file's error; edit_file's "`old` not found" is another thing
CUT_FINISH = ("length", "content_filter")


class Cause(StrEnum):
    """What a persistent failure was, read from its technical record: the code's own text, so
    exact (ADR-0074 §2)."""

    MONEY = "money"  # no credit, a key's spending limit: only the founder can pay
    NETWORK = "network"  # the provider could not be reached: waiting is the fix
    CRASH = "crash"  # an exception inside Loompa's own code
    MERGE = "merge"  # the approved delivery could not be merged, after the Deployer's recoveries
    TASK = "task"  # a task the Worker could not finish (the loop guard, the call limit)
    CHECKS = "checks"  # the tests or the review kept failing


# the provider refused for money (tamagotchi SF-038, 27/10: "Key limit exceeded" offered retry)
MONEY = re.compile(
    r"key limit exceeded|sem saldo|insufficient[ _](?:credit|balance|quota)|payment required|"
    r"out of credits|\b402\b",
    re.I,
)
NETWORK = re.compile(
    r"falha de rede|ConnectError|ConnectTimeout|ReadTimeout|instabilidade de rede|"
    r"RemoteProtocolError",
)
MERGE_FAILED = "Approved, but merging into the base failed"  # graph.MERGE_FAILED_TECHNICAL
TASK_CUT = re.compile(r"Task T?\d+ was stopped before `done`")
TRACEBACK = "Traceback (most recent call last)"


def cause_of(technical: str) -> Cause:
    text = technical or ""
    head = text.split(TRACEBACK, 1)[0]  # the error's own words, not the stack's file names
    # only a provider's refusal: a test run's "402 passed" is not a bill (SF-030B)
    provider = head.startswith("LLMError") or "modelos do tier falharam" in head
    if provider and MONEY.search(head):
        return Cause.MONEY
    if provider and NETWORK.search(head) or head.startswith(("ConnectError", "ConnectTimeout")):
        return Cause.NETWORK
    if text.startswith(MERGE_FAILED):
        return Cause.MERGE
    if TRACEBACK in text:
        return Cause.CRASH
    if TASK_CUT.search(text):
        return Cause.TASK
    return Cause.CHECKS


# the design gate's rounds: a new round after "adjust" is what the founder asked for, not a loop
ROUND_REASONS = ("design", "design_base", "design_logo", "design_questions")
LOOPS_STRONG = 2  # tasks ended by the loop guard since the founder's last answer
WONKA_PER_STORY = 1  # readings of one story in one sprint: the second stop waits for the first
WONKA_CALL_USD = 0.20  # one tier-1 reading of the code and the trace (estimate)
# What Wonka may spend is one budget for the whole hub, per week or month (ADR-0075 §3):
# `HubRegistry.wonka_budget`, US$ 2 a week unless the founder set another.


def period_key(at: str, period: str = "weekly") -> str:
    """The budget period a moment falls in: the Monday of its week, or its month."""
    from datetime import date, timedelta

    day = date.fromisoformat(at[:10])
    if period == "monthly":
        return day.isoformat()[:7]
    return (day - timedelta(days=day.weekday())).isoformat()


@dataclass
class Signal:
    code: str  # S1 … S7, as in the proposal
    strong: bool
    fact: str  # English: what layer 1 or 2 would be handed as a measured fact


@dataclass
class Note:
    """One stop, with what the factory measured since the founder last answered this story."""

    story_id: str
    at: str
    reason: str
    phase: str
    message_id: str | None
    title: str
    options: list[dict[str, Any]]
    answer: str | None
    sprint_id: str | None
    outcome: str  # the story's stage today
    parked: bool = False  # the engine's third-question rule turned this stop into a park
    since: str = ""
    technical: str = ""
    previous: Note | None = None
    progress: dict[str, int] = field(default_factory=dict)  # tasks, commits since `since`
    loops: int = 0  # tasks ended by the loop guard since `since`
    repeats: int = 0  # tool calls flagged as repeats since `since`
    cut_answers: list[str] = field(default_factory=list)  # role:finish_reason
    asker: str = ""  # the agent whose call ended in this stop
    asker_cuts: list[str] = field(default_factory=list)  # "screen" or "spec", one per mark
    asker_pruned: bool = False
    judge_cuts: list[str] = field(default_factory=list)  # the Architect's team decision
    asker_words: str = ""
    missing_files: list[dict[str, Any]] = field(default_factory=list)  # tool said none, git has it
    screens_named: list[str] = field(default_factory=list)
    failed_before: int | None = None  # the Inspector's failed criteria at `since` and now
    failed_now: int | None = None
    traced: bool = True
    # what came after, for the replay only: what catching it here could have saved
    stops_after: int = 0
    spent_after: float = 0.0


@dataclass
class Verdict:
    note: Note
    origin: Origin
    signals: list[Signal]
    route: Route
    why: str
    demote_retry: bool = False  # "try again" stops being the recommended option
    capped: bool = False  # Wonka was due but the sprint's room for it was spent

    @property
    def strong(self) -> list[Signal]:
        return [s for s in self.signals if s.strong]


def origin_of(options: list[dict[str, Any]]) -> Origin:
    keys = [str(o.get("key", "")) for o in options]
    return Origin.MODEL if any(MODEL_KEY.match(k) for k in keys) else Origin.CODE


def _fingerprint(text: str) -> str:
    return re.sub(r"[0-9a-f]{7,}|\d+", "#", (text or "").lower())[:160]


def signals(n: Note) -> list[Signal]:
    out: list[Signal] = []
    if n.asker_cuts:
        screens = n.asker_cuts.count("screen")
        named = n.screens_named
        # a question asked while an approved screen was cut: 2 of 2 in tamagotchi's history were
        # the factory's (SF-038 "reread four files", SF-036B); in a failure the cause was elsewhere
        strong = bool(screens) and (n.reason == "question" or bool(named))
        out.append(
            Signal(
                "S1",
                strong=strong,
                fact=f"the prompt of {n.asker} that ended in this stop held the factory's own cut "
                f"marks: {screens} in approved screens, {len(n.asker_cuts) - screens} in the spec"
                + (f"; it names the approved screen(s) {named}" if named else ""),
            )
        )
    if n.judge_cuts:
        out.append(
            Signal(
                "S1",
                strong=False,
                fact="the Architect's team decision on this stop got material the factory cut",
            )
        )
    if n.missing_files:
        paths = sorted({m["path"] for m in n.missing_files})
        out.append(
            Signal(
                "S2",
                strong=True,
                fact=f"a tool answered 'no such file' for {paths}, which the story's branch "
                "held at that moment",
            )
        )
    if n.loops:
        out.append(
            Signal(
                "S3",
                strong=n.loops >= LOOPS_STRONG,
                fact=f"{n.loops} task(s) ended by the loop guard since the founder's last answer "
                f"({n.repeats} repeated tool calls)",
            )
        )
    if n.cut_answers:
        out.append(
            Signal(
                "S4",
                strong=False,
                fact=f"{len(n.cut_answers)} answer(s) cut by the provider: "
                + ", ".join(sorted(set(n.cut_answers))),
            )
        )
    p = n.previous
    if (
        p is not None
        and p.answer
        and p.answer not in ("skip", "drop")
        and n.reason not in ROUND_REASONS
    ):
        idle = not n.progress.get("tasks") and not n.progress.get("commits")
        same_point = p.reason == n.reason and p.phase == n.phase and idle
        same_text = bool(n.technical) and _fingerprint(p.technical) == _fingerprint(n.technical)
        if same_point or same_text:
            out.append(
                Signal(
                    "S5",
                    strong=True,
                    fact=f"the same stop came back after the founder answered '{p.answer}' "
                    + (
                        "with nothing finished or committed since"
                        if idle
                        else "with the same cause"
                    )
                    + f" ({p.reason}, {p.phase})",
                )
            )
    if n.reason == "cost_cap" and p is not None and p.reason == "cost_cap":
        better = (
            n.failed_now is not None
            and n.failed_before is not None
            and n.failed_now < n.failed_before
        )
        tasks = n.progress.get("tasks", 0)
        if not tasks and not better:
            out.append(
                Signal(
                    "S6",
                    strong=True,
                    fact="the cost cap was passed again with no task finished and no criterion "
                    "fixed since the founder said continue",
                )
            )
        else:
            out.append(
                Signal(
                    "S6",
                    strong=False,
                    fact=f"since the last cost note: {tasks} task(s) finished"
                    + (
                        f", failed criteria {n.failed_before} → {n.failed_now}"
                        if n.failed_now is not None and n.failed_before is not None
                        else ""
                    ),
                )
            )
    cause = cause_of(n.technical) if n.reason == "persistent_failure" else None
    if cause in (Cause.MONEY, Cause.NETWORK):
        out.append(
            Signal(
                "S8",
                strong=False,
                fact="the AI provider refused the calls: "
                + ("no credit or a key's limit" if cause == Cause.MONEY else "the network"),
            )
        )
    if cause in (Cause.CRASH, Cause.MERGE):
        out.append(
            Signal(
                "S9",
                strong=True,
                fact="the factory's own machinery failed: "
                + ("an exception in Loompa's code" if cause == Cause.CRASH else "the merge"),
            )
        )
    if n.screens_named and not n.asker_cuts:
        out.append(
            Signal(
                "S7",
                strong=False,
                fact=f"the stop names the story's approved screen(s) {n.screens_named}, on file",
            )
        )
    return out


def route(
    n: Note,
    wonka_seen: dict[tuple[str, str], int],
    wonka_spent: dict[str, float],
    budget: Any = None,
) -> Verdict:
    """The decision for one note. `wonka_seen` and `wonka_spent` carry how often Wonka already
    read each story in a sprint and what the hub spent on him per budget period
    (`period_key`), in the order the notes came; `budget` is the hub's (`WonkaBudget`)."""
    if budget is None:
        from loompa.config.schema import WonkaBudget

        budget = WonkaBudget()
    origin = origin_of(n.options)
    sigs = signals(n)
    strong = [s for s in sigs if s.strong]
    recommended = next((o.get("key") for o in n.options if o.get("recommended")), None)
    demote = any(s.code == "S5" for s in strong) and recommended in RETRY_KEYS
    if any(s.code == "S8" for s in sigs):
        # money or waiting, the founder's: "try again" is not the answer while there is no credit
        money = cause_of(n.technical) == Cause.MONEY
        return Verdict(n, origin, sigs, Route.FOUNDER, "the AI provider refused the calls", money)
    capped = False
    if strong or n.parked:
        sprint = n.sprint_id or ""
        key = (n.story_id, sprint)
        if wonka_seen.get(key, 0) >= WONKA_PER_STORY:
            pass  # Wonka already read this story in this sprint: its finding is on file
        elif wonka_spent[period_key(n.at, budget.period)] + WONKA_CALL_USD > budget.usd:
            capped = True
        else:
            wonka_seen[key] = wonka_seen.get(key, 0) + 1
            wonka_spent[period_key(n.at, budget.period)] += WONKA_CALL_USD
            why = "; ".join(s.fact for s in strong) or "third stop from the same point"
            return Verdict(n, origin, sigs, Route.WONKA, why, demote)
    if n.parked:  # the brake without Wonka: the engine's own rule (ADR-0037 §2)
        return Verdict(n, origin, sigs, Route.PARK, "third stop from the same point", demote)
    if origin == Origin.MODEL:
        return Verdict(
            n, origin, sigs, Route.ARCHITECT, "options written by a model", demote, capped
        )
    return Verdict(n, origin, sigs, Route.FOUNDER, "options built by the code", demote, capped)


# --------------------------------------------------------------------------- the history


def _hashes(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(h) for h in raw]
    if isinstance(raw, str) and raw.startswith("["):
        try:
            return [str(h) for h in ast.literal_eval(raw)]
        except (ValueError, SyntaxError):
            return []
    return []


def _tech_sections(root: Path, story_id: str) -> list[str]:
    path = root / ".loompa" / "logs" / f"{story_id}.log"
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    parts = re.split(r"\n===== [A-Z_]+ =====\n", "\n" + text)
    return [p.strip() for p in parts[1:]]


def _git(root: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, timeout=20, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def _held(root: Path, refs: list[str], path: str) -> bool:
    path = path.removeprefix("./")
    return any(_git(root, "cat-file", "-e", f"{ref}:{path}") is not None for ref in refs if ref)


def _screen_titles(root: Path, story_id: str) -> list[str]:
    try:
        from loompa.design import DesignPaths, approved_manifest, screen_files
    except ImportError:  # pragma: no cover
        return []
    paths = DesignPaths.of(root)
    try:
        files = screen_files(paths.approved(story_id), approved_manifest(root, story_id))
    except (OSError, ValueError, KeyError):
        return []
    return sorted({str(f.get("title") or "") for f in files if f.get("title")})


_SKIP_TASKS = ("master.", "architect.team_decision")


def _read_trace(n: Note, trace: Any, root: Path, refs_at: Any) -> None:
    """The asker's last call before the stop, its prompt's cut marks and its words; the team
    decision's prompt; tool errors since `since` that git contradicts."""
    spans = [s for s in trace.spans if n.since <= str(s.get("start", "")) <= n.at]
    llm = [s for s in spans if s.get("kind") == "llm"]
    asks = [
        s
        for s in llm
        if not str((s.get("attrs") or {}).get("task", "")).startswith(_SKIP_TASKS)
        and (s.get("attrs") or {}).get("role") != "master"
    ]
    if asks:
        last = asks[-1]
        attrs = last.get("attrs") or {}
        n.asker = str(last.get("name", ""))
        text = []
        for h in _hashes(attrs.get("messages")):
            m = trace.messages.get(h)
            if m is None:
                continue
            content = str(m.get("content") or "")
            n.asker_cuts += ["screen"] * len(SCREEN_CUT.findall(content))
            n.asker_cuts += ["spec"] * len(SPEC_CUT.findall(content))
            n.asker_pruned = n.asker_pruned or PRUNED_MARK in content
        resp = trace.messages.get(str(attrs.get("response", "")))
        if resp is not None:
            text.append(str(resp.get("content") or ""))
            for call in resp.get("tool_calls") or []:
                text.append(json.dumps(call.get("arguments"), ensure_ascii=False))
        n.asker_words = "\n".join(text)
    for s in llm:
        if str((s.get("attrs") or {}).get("task", "")) == "architect.team_decision":
            for h in _hashes((s.get("attrs") or {}).get("messages")):
                m = trace.messages.get(h)
                if m is not None:
                    n.judge_cuts += SCREEN_CUT.findall(str(m.get("content") or ""))
    for s in spans:
        attrs = s.get("attrs") or {}
        if s.get("kind") != "tool" or attrs.get("ok", True):
            continue
        path = (
            str((attrs.get("args") or {}).get("path", ""))
            if isinstance(attrs.get("args"), dict)
            else ""
        )
        if not path or path.startswith("/") or MISSING_FILE not in str(attrs.get("error", "")):
            continue
        if _held(root, refs_at(str(s.get("start", ""))), path):
            n.missing_files.append(
                {"path": path, "at": s.get("start"), "agent": attrs.get("agent")}
            )


_TYPES = (
    "story.blocked",
    "story.stalled_asks",
    "story.stage",
    "worker.task_finished",
    "worker.task",
    "story.task_unfinished",
    "worktree.commit",
    "tool.call",
    "llm.call",
    "inspector.verdict",
    "inbox.answered",
    "story.created",
)


@dataclass
class Live:
    """The stop being made now, not recorded yet: what `block` knows of it."""

    reason: str
    technical: str
    options: list[dict[str, Any]]
    sprint_id: str | None = None
    parked: bool = False


def _events(store: Store, slug: str, story_id: str | None = None) -> list[dict[str, Any]]:
    rows = store._q(  # noqa: SLF001 - one read of what triage needs
        "SELECT id, story_id, agent, type, payload_json, created_at FROM events WHERE factory = ? "
        "AND story_id IS NOT NULL"
        + (" AND story_id = ?" if story_id else "")
        + f" AND type IN ({','.join('?' * len(_TYPES))}) ORDER BY id",
        (slug, *([story_id] if story_id else []), *_TYPES),
    )
    for r in rows:
        r["payload"] = json.loads(r.pop("payload_json") or "{}")
    return rows


def _sprint_finder(store: Store, slug: str) -> Any:
    sprints = store._q(  # noqa: SLF001
        "SELECT id, started_at FROM sprints WHERE factory = ? AND started_at IS NOT NULL "
        "ORDER BY started_at",
        (slug,),
    )

    def sprint_at(ts: str) -> str | None:
        """The sprint running then: older notes did not record it."""
        return next((s["id"] for s in reversed(sprints) if s["started_at"] <= ts), None)

    return sprint_at


def _story_notes(
    root: Path,
    store: Store,
    sid: str,
    evs: list[dict[str, Any]],
    *,
    outcome: str,
    sprint_at: Any,
    main_at: dict[str, str | None],
    live: Live | None = None,
) -> list[Note]:
    """One story's stops as notes, oldest first; with `live`, the stop being made now last."""
    stops = [e for e in evs if e["type"] in ("story.blocked", "story.stalled_asks")]
    sections = _tech_sections(root, sid)
    aligned = len(sections) == len(stops)
    if live is not None:
        stops.append(
            {
                "type": "story.stalled_asks" if live.parked else "story.blocked",
                "created_at": now_iso(),
                "payload": {"reason": live.reason, "message_id": None},
            }
        )
    if not stops:
        return []
    titles = _screen_titles(root, sid)
    trace = None
    answered = {
        e["payload"].get("message_id"): (e["payload"].get("option"), e["created_at"])
        for e in evs
        if e["type"] == "inbox.answered"
    }
    commits = [e for e in evs if e["type"] == "worktree.commit"]
    # the branch as it stood: the story's last commit then, or main when its branch began
    began = next(
        (
            e["created_at"]
            for e in evs
            if e["type"] == "story.stage" and e["payload"].get("stage") in ("PLAN", "DEV")
        ),
        evs[0]["created_at"] if evs else now_iso(),
    )

    def refs_at(ts: str) -> list[str]:
        mine = [c["payload"].get("sha") for c in commits if c["created_at"] <= ts]
        if mine:
            return [str(mine[-1])]
        key = began[:16]
        if key not in main_at:
            main_at[key] = _git(root, "rev-list", "-1", f"--before={began}", "main")
        return [main_at[key] or ""]

    notes: list[Note] = []
    previous: Note | None = None
    start = evs[0]["created_at"] if evs else ""
    for i, stop in enumerate(stops):
        now_stop = live is not None and i == len(stops) - 1
        at = stop["created_at"]
        mid = stop["payload"].get("message_id")
        msg = store.get_message(mid) if mid else None
        phase = next(
            (
                str(e["payload"].get("phase") or e["payload"].get("stage") or "")
                for e in reversed(evs)
                if e["type"] == "story.stage"
                and e["created_at"] <= at
                and e["payload"].get("stage") != "AWAITING_FOUNDER"
            ),
            "",
        )
        # the founder's last answer on this story, or the stop before when it went unanswered
        frm = start
        if previous is not None:
            frm = answered.get(previous.message_id, (None, previous.at))[1]
        window = [e for e in evs if frm <= e["created_at"] <= at]
        verdicts = [e for e in evs if e["type"] == "inspector.verdict"]
        before = [v for v in verdicts if v["created_at"] <= frm]
        now = [v for v in verdicts if v["created_at"] <= at]
        note = Note(
            story_id=sid,
            at=at,
            reason=str(stop["payload"].get("reason") or "question"),
            phase=phase,
            message_id=mid,
            title=msg.title if msg else "(história voltou ao backlog)",
            options=(
                live.options
                if now_stop and live
                else ([o.model_dump() for o in msg.options] if msg else [])
            ),
            answer=(msg.answer.option_key if msg and msg.answer else None),
            sprint_id=(
                (live.sprint_id if now_stop and live else None)
                or (msg.sprint_id if msg else None)
                or sprint_at(at)
            ),
            outcome=outcome,
            parked=stop["type"] == "story.stalled_asks",
            since=frm,
            technical=(live.technical if now_stop and live else sections[i] if aligned else ""),
            previous=previous,
            progress={
                "tasks": sum(
                    1
                    for e in window
                    if e["type"] == "worker.task_finished"
                    and e["payload"].get("outcome") == "finished"
                ),
                "commits": sum(1 for e in window if e["type"] == "worktree.commit"),
            },
            loops=max(
                sum(
                    1
                    for e in window
                    if e["type"] == kind and e["payload"].get("ended_by") == "loop"
                )
                for kind in ("worker.task", "story.task_unfinished")
            ),
            repeats=sum(
                1 for e in window if e["type"] == "tool.call" and e["payload"].get("repeat")
            ),
            cut_answers=[
                f"{e['payload'].get('role')}:{e['payload'].get('finish_reason')}"
                for e in window
                if e["type"] == "llm.call" and e["payload"].get("finish_reason") in CUT_FINISH
            ],
            failed_before=before[-1]["payload"].get("failed_criteria") if before else None,
            failed_now=now[-1]["payload"].get("failed_criteria") if now else None,
            stops_after=len(stops) - i - 1,
            spent_after=sum(
                float(e["payload"].get("cost_usd") or 0)
                for e in evs
                if e["type"] == "llm.call" and e["created_at"] > at
            ),
        )
        if trace is None:
            trace = read_trace(trace_dir(root) / f"{sid}.jsonl")
        if trace.spans:
            _read_trace(note, trace, root, refs_at)
        else:
            note.traced = False
        words = note.asker_words + "\n" + (msg.context if msg else "")
        note.screens_named = [t for t in titles if t and t in words]
        if msg is not None or note.parked or now_stop:
            notes.append(note)
        previous = note
    return notes


def history(root: Path, slug: str, since: str = "", until: str = "9999") -> list[Note]:
    """Every stop of a factory between `since` and `until` as a note, oldest first."""
    store = Store(root / ".loompa" / "state.db")
    by_story: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in _events(store, slug):
        by_story[r["story_id"]].append(r)
    stages = {r["id"]: r["stage"] for r in store.list_stories(slug)}
    sprint_at = _sprint_finder(store, slug)
    main_at: dict[str, str | None] = {}
    notes: list[Note] = []
    for sid, evs in by_story.items():
        notes += _story_notes(
            root,
            store,
            sid,
            evs,
            outcome=stages.get(sid, "?"),
            sprint_at=sprint_at,
            main_at=main_at,
        )
    store.close()
    notes.sort(key=lambda n: n.at)
    return [n for n in notes if since_ok(n.at, since, until)]


def live_note(ctx: Any, story_id: str, live: Live) -> Note:
    """The stop being made now, with what the factory measured since the founder last answered
    this story: what `block` routes by (ADR-0074 §1)."""
    evs = _events(ctx.store, ctx.slug, story_id)
    notes = _story_notes(
        ctx.root,
        ctx.store,
        story_id,
        evs,
        outcome="",
        sprint_at=_sprint_finder(ctx.store, ctx.slug),
        main_at={},
        live=live,
    )
    return notes[-1]


def since_ok(at: str, since: str, until: str) -> bool:
    return (not since or at >= since) and at <= until


WONKA_READ = "wonka.read"  # the event a Wonka reading leaves: story, sprint, cost


def wonka_ledger(ctx: Any) -> tuple[dict[tuple[str, str], int], dict[str, float], Any]:
    """How often Wonka read each story of this factory in each sprint, what the whole hub spent
    on him in this budget period, and the hub's budget: what `route` weighs before calling him
    again (ADR-0075 §3)."""
    from loompa.config.store import ConfigStore
    from loompa.factory_health import hub_book
    from loompa.finance.tracker import period_start_iso
    from loompa.store import now_iso

    seen: dict[tuple[str, str], int] = {}
    rows = ctx.store._q(  # noqa: SLF001
        "SELECT story_id, payload_json FROM events WHERE factory = ? AND type = ?",
        (ctx.slug, WONKA_READ),
    )
    for r in rows:
        p = json.loads(r["payload_json"] or "{}")
        key = (str(r["story_id"] or ""), str(p.get("sprint_id") or ""))
        seen[key] = seen.get(key, 0) + 1
    budget = ConfigStore().wonka_budget()
    spent: dict[str, float] = defaultdict(float)
    spent[period_key(now_iso(), budget.period)] = hub_book().wonka_spent(
        period_start_iso(budget.period)
    )
    return seen, spent, budget


def replay(root: Path, slug: str, since: str = "", until: str = "9999") -> list[Verdict]:
    seen: dict[tuple[str, str], int] = {}
    spent: dict[str, float] = defaultdict(float)
    return [route(n, seen, spent) for n in history(root, slug, since, until)]
