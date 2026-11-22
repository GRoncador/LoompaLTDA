"""Dependencies between stories and the gate before `plan` (ADR-0021, plan 10.7 and 10.9).

A story's `depends_on` (a column of `stories`, written only by the Product Owner) names the cards
it needs delivered first. Stories linked that way form a *chain*. Nothing here writes: these are
the readings the Product Owner, the Scheduler, the engine and the panel share.

The gate decides, before a chain story plans, whether it may: every dependency delivered and every
spec of the chain approved (open); something still missing (wait: the story parks and frees its
slot, nobody is asked); or a dependency cancelled or sent back to the backlog (gone: the founder
decides). Waiting is time, not a decision, so it never reaches the inbox.

A dependency that is *built and approved by the Inspector*, waiting only for the founder to accept
the delivery, counts as delivered for this gate (11.5): the founder's day was becoming the chain's
bottleneck, and nothing is lost by building on code the Inspector passed. The dependent starts its
worktree from that branch, so it has the code. What the founder's approval still holds is the
merge: a story whose dependency is not in the base yet parks before `review` (`merge_gate`),
because merging it would drag the unapproved delivery into the base with it.

Several dependencies may be in that state at once (ADR-0027). When one of their branches already
carries the others (a chain), the story starts from that tip. When they are separate lines of work,
the Deployer builds an *integration* branch — the base plus each of them — and the story starts
from it, so it has all of their code; its deliveries are then this story's parents, and it merges
only after every one of them is in the base. A conflict between two deliveries the founder has not
accepted is not resolved by the factory: the story stops and asks.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from loompa import cuts
from loompa.engine.state import TERMINAL, Stage, kanban_column

WAIT_KEY = "waiting"  # state.extra: parked at the gate before `plan`, with what it waits for
BUILT_ON_KEY = "built_on"  # state.extra: the story whose branch this worktree started from (11.5)
# state.extra: {"branch": str, "deps": [story ids]} — the integration branch this story's worktree
# started from, when its pending deliveries were separate lines of work (ADR-0027).
INTEGRATION_KEY = "integration"
LIVE = (Stage.SPEC, Stage.PLAN, Stage.DEV, Stage.TEST, Stage.REVIEW, Stage.AWAITING_FOUNDER)


def deps_of(row: Mapping[str, Any] | None) -> list[str]:
    raw = (row or {}).get("depends_on") or []
    return [str(x) for x in raw] if isinstance(raw, list) else []


def find_cycle(edges: Mapping[str, Iterable[str]], start: str | None = None) -> list[str] | None:
    """A cycle in `edges` (node → the nodes it depends on), as the path that closes it
    (`[A, B, A]`), or None. With `start`, only cycles reachable from it."""
    graph = {k: list(v) for k, v in edges.items()}
    color: dict[str, int] = {}  # 1 = on the current path, 2 = done
    path: list[str] = []

    def visit(node: str) -> list[str] | None:
        color[node] = 1
        path.append(node)
        for nxt in graph.get(node, []):
            if color.get(nxt) == 1:
                return [*path[path.index(nxt) :], nxt]
            if color.get(nxt) is None and (found := visit(nxt)):
                return found
        path.pop()
        color[node] = 2
        return None

    for node in [start] if start is not None else list(graph):
        if color.get(node) is None and (found := visit(node)):
            return found
    return None


def would_cycle(
    edges: Mapping[str, Iterable[str]], node: str, deps: Iterable[str]
) -> list[str] | None:
    """The cycle `node` → `deps` would close, or None."""
    trial = {k: list(v) for k, v in edges.items()}
    trial[node] = list(deps)
    return find_cycle(trial, node)


def edges_of(rows: Iterable[Mapping[str, Any]]) -> dict[str, list[str]]:
    return {r["id"]: deps_of(r) for r in rows}


# ------------------------------------------------------------------------------ the gate


def active(row: Mapping[str, Any]) -> bool:
    """Admitted and unfinished: the stories a chain is made of."""
    return row["stage"] in LIVE


def spec_passed(row: Mapping[str, Any]) -> bool:
    """The story's spec is approved: it is past `spec_review` (or `spec`, when its route has no
    review). A story with no `plan` in its route (research) never blocks a chain's specs."""
    if row["stage"] in TERMINAL:
        return True
    st = row.get("state") or {}
    route = list(st.get("route") or [])
    if not route:
        return False  # not classified yet
    if "plan" not in route:
        return True
    phase = st.get("phase") or ""
    if row["stage"] == Stage.AWAITING_FOUNDER:
        phase = st.get("resume_phase") or phase
    last = "spec_review" if "spec_review" in route else "spec"
    if phase in route:
        return route.index(phase) > route.index(last)
    return row["stage"] in (Stage.PLAN, Stage.DEV, Stage.TEST, Stage.REVIEW)


def awaiting_merge(row: Mapping[str, Any]) -> bool:
    """Built, green for the Inspector and waiting only for the founder to accept the delivery.
    Its code exists on its branch; what it lacks is the merge into the base."""
    st = row.get("state") or {}
    return (
        row["stage"] == Stage.AWAITING_FOUNDER
        and str(st.get("blocked_reason") or "") == "delivery"
        and str(st.get("qa_verdict") or "") in ("PASS", "CONCERNS")
    )


def parked_before_review(row: Mapping[str, Any]) -> bool:
    """Finished and green, parked before `review` because a delivery it was built on is not in
    the base yet. It never asked the founder anything: it is the one before it that did."""
    note = ((row.get("state") or {}).get("extra") or {}).get(WAIT_KEY) or {}
    # The plan gate's note lists `unmerged` too, for a story that has not built anything yet:
    # read as "parked before review", tamagotchi SF-021 (16/10) let SF-022 plan on its empty
    # branch, and SF-022 asked for "SF-021" as a new prerequisite card (ADR-0063 §2). Only the
    # note written at review says it; older ones are told apart by the gate's `integrate` key.
    parked = note.get("parked", "integrate" not in note)
    return bool(parked and note.get("unmerged")) and row["stage"] not in TERMINAL


def report_ready(row: Mapping[str, Any]) -> bool:
    """A story with no code (no `plan` in its route) whose report waits for the founder: there is
    no branch to build on, only a document the next story reads."""
    st = row.get("state") or {}
    return (
        row["stage"] == Stage.AWAITING_FOUNDER
        and "plan" not in list(st.get("route") or ["plan"])
        and str(st.get("blocked_reason") or "") == "delivery"
    )


def ready_to_merge(row: Mapping[str, Any]) -> bool:
    """The story's code is written and the Inspector passed it; only the merge into the base is
    missing — either because the founder has not accepted the delivery, or because the delivery
    before it in the chain has not been accepted. Either way the next story may build on it, and
    that is what keeps a chain of three moving while the founder decides the first (11.5)."""
    return awaiting_merge(row) or parked_before_review(row)


def chain_of(rows: Mapping[str, Mapping[str, Any]], story_id: str) -> list[str]:
    """Every active story linked to `story_id` by dependencies, either way, itself included."""
    links: dict[str, set[str]] = {}
    for sid, row in rows.items():
        if not active(row):
            continue
        for dep in deps_of(row):
            if dep in rows and active(rows[dep]):
                links.setdefault(sid, set()).add(dep)
                links.setdefault(dep, set()).add(sid)
    seen, todo = {story_id}, [story_id]
    while todo:
        for nxt in links.get(todo.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return sorted(seen)


def dependents(rows: Mapping[str, Mapping[str, Any]], story_id: str) -> list[str]:
    """Unfinished stories that depend on `story_id`."""
    return sorted(
        sid
        for sid, row in rows.items()
        if row["stage"] not in TERMINAL and story_id in deps_of(row)
    )


class Gate(StrEnum):
    OPEN = "open"
    WAIT = "wait"
    GONE = "gone"


@dataclass
class GateResult:
    gate: Gate = Gate.OPEN
    pending: list[str] = field(default_factory=list)  # dependencies not delivered yet
    founder: list[str] = field(default_factory=list)  # ...of those, the ones waiting on the founder
    gone: list[str] = field(default_factory=list)  # cancelled, or back in the backlog
    chain: list[str] = field(default_factory=list)  # chain stories whose spec is not approved
    unmerged: list[str] = field(default_factory=list)  # approved deliveries not in the base yet
    # ...of those, the ones that need an integration branch built before the story can start
    integrate: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "gate": self.gate.value,
            "pending": self.pending,
            "founder": self.founder,
            "gone": self.gone,
            "chain": self.chain,
            "unmerged": self.unmerged,
            "integrate": self.integrate,
            "label": self.label(),
        }

    def label(self) -> str:
        """The card's chip, in the founder's language."""
        if self.gone:
            return f"{', '.join(self.gone)} saiu do sprint: decisão sua"
        if self.founder:
            return f"aguardando {', '.join(self.pending)}, que espera você"
        if self.pending:
            return f"spec aprovada · aguardando {', '.join(self.pending)}"
        if self.chain:
            return f"spec aprovada · aguardando as specs de {', '.join(self.chain)}"
        if self.unmerged:
            return f"construindo sobre {', '.join(self.unmerged)}, que espera o seu aceite"
        return ""


def merge_parked_note(waits: Iterable[str], label: str) -> dict[str, Any]:
    """The note of a story that is finished and green and parked before `review` until the
    delivery it was built on is accepted (11.5). Only `unmerged` is read: by `still_waiting`, to
    know where it parked, and by the panel, to name the delivery it is waiting for. `pending` and
    `founder` stay empty on purpose — on the card they mean "a dependency is missing", and none
    is: the code is written, the Inspector passed it and only the merge waits."""
    return {
        "gate": Gate.WAIT.value,
        "parked": True,
        "pending": [],
        "founder": [],
        "gone": [],
        "chain": [],
        "unmerged": list(waits),
        "label": label,
    }


def plan_gate(rows: Mapping[str, Mapping[str, Any]], story_id: str) -> GateResult:
    """May `story_id` plan now? See the module docstring."""
    me = rows.get(story_id)
    if me is None:
        return GateResult()
    out = GateResult()
    for dep in deps_of(me):
        row = rows.get(dep)
        if row is None or row["stage"] in (Stage.CANCELLED, Stage.BACKLOG):
            out.gone.append(dep)
        elif report_ready(row):
            continue  # a research report written and awaiting acceptance can be read already
        elif ready_to_merge(row):
            out.unmerged.append(dep)  # built and approved by the Inspector: good enough to plan
        elif row["stage"] != Stage.DONE:
            out.pending.append(dep)
            if row["stage"] == Stage.AWAITING_FOUNDER:
                out.founder.append(dep)
    if len(out.unmerged) > 1 and not tip_of(rows, out.unmerged):
        # a worktree starts from one branch. When the pending deliveries are a chain, its tip
        # carries them all; when they are separate lines of work, the Deployer merges them into an
        # integration branch and the story starts from that (ADR-0027). The gate stays open: the
        # founder's acceptance is no longer what the story waits for, only a conflict between the
        # two deliveries is.
        carried = set(integration_of(me).get("deps") or [])
        if not carried >= set(out.unmerged):
            out.integrate = sorted(out.unmerged)
    # the later slices of a sliced story build on it, not the other way round: the first slice
    # does not wait for their specs (SP-032: SF-038B waited for SF-039's and SF-040's)
    mine = set(_extra(me).get("slices") or [])
    grew = True
    while grew:  # and what builds on them: a slice of a slice
        more = {sid for sid, row in rows.items() if set(deps_of(row)) & mine} - mine
        grew, mine = bool(more), mine | more
    out.chain = [
        sid
        for sid in chain_of(rows, story_id)
        if sid != story_id and sid not in mine and not spec_passed(rows[sid])
    ]
    if out.gone:
        out.gate = Gate.GONE
    elif out.pending or out.chain:
        out.gate = Gate.WAIT
    return out


def _extra(row: Mapping[str, Any] | None) -> Mapping[str, Any]:
    return ((row or {}).get("state") or {}).get("extra") or {}


def built_on(row: Mapping[str, Any] | None) -> str:
    """The story whose branch this one's worktree started from, when there is one (11.5)."""
    return str(_extra(row).get(BUILT_ON_KEY) or "")


def integration_of(row: Mapping[str, Any] | None) -> dict[str, Any]:
    """The integration branch this story's worktree started from, as `{"branch", "deps"}`, or
    `{}` (ADR-0027)."""
    raw = _extra(row).get(INTEGRATION_KEY)
    if not isinstance(raw, Mapping) or not raw.get("branch"):
        return {}
    deps = raw.get("deps")
    return {
        "branch": str(raw["branch"]),
        "deps": [str(d) for d in deps] if isinstance(deps, list) else [],
    }


def parents(row: Mapping[str, Any] | None) -> list[str]:
    """The stories whose commits this one's branch holds from the start: the delivery it was
    written on top of, or the deliveries its integration branch merged (ADR-0027)."""
    one = built_on(row)
    out = [one] if one else []
    return [*out, *(d for d in integration_of(row).get("deps") or [] if d not in out)]


def branch_carries(rows: Mapping[str, Mapping[str, Any]], story_id: str) -> set[str]:
    """The stories whose commits a story's branch already holds: itself and everything its
    parents' branches carry, which is how a chain's tip — or an integration branch — carries
    everything before it."""
    seen: set[str] = set()
    queue = [story_id]
    while queue:
        cur = queue.pop()
        if not cur or cur in seen:
            continue
        seen.add(cur)
        queue.extend(parents(rows.get(cur)))
    return seen


def tip_of(rows: Mapping[str, Mapping[str, Any]], ids: Iterable[str]) -> str:
    """The one story among `ids` whose branch already carries all the others, or "" when they are
    separate lines of work. Two deliveries pending at once are fine when the second was written on
    top of the first: starting from its branch gives the new story both (11.5)."""
    want = set(ids)
    for sid in want:
        if want <= branch_carries(rows, sid):
            return sid
    return ""


def merge_gate(rows: Mapping[str, Mapping[str, Any]], story_id: str) -> list[str]:
    """Dependencies this story must not merge over. Two cases, and the second is the one a
    rejected delivery creates:

    * the dependency is built and green but not in the base — a delivery the founder has not
      accepted, or one parked behind another in the chain. Merging now would carry it along;
    * the story's own branch *started from* that dependency's branch and the dependency is not in
      the base yet. That stays true when the founder asks for changes: the delivery goes back to
      `dev` and stops being "awaiting", but this story still carries its commits, so it waits
      until the dependency is really merged (its code arrives in the rebase before the delivery).
    """
    me = rows.get(story_id)
    if me is None:
        return []
    carried = set(parents(me))
    out = []
    for dep in deps_of(me):
        row = rows.get(dep)
        if row is None:
            continue
        if ready_to_merge(row) or (dep in carried and row["stage"] != Stage.DONE):
            out.append(dep)
    return out


def gone_under(rows: Mapping[str, Mapping[str, Any]], story_id: str) -> str:
    """A story this one was built on that was cancelled or sent back to the backlog: its code will
    never reach the base, so this one cannot be delivered as it stands (11.5). With an integration
    branch there may be several parents; the first one found is enough to stop the delivery."""
    for on in parents(rows.get(story_id)):
        row = rows.get(on)
        if row is not None and row["stage"] in (Stage.CANCELLED, Stage.BACKLOG):
            return on
    return ""


REWORK = (Stage.SPEC, Stage.PLAN, Stage.DEV, Stage.TEST)


def parent_in_rework(rows: Mapping[str, Mapping[str, Any]], story_id: str) -> str:
    """A delivery this story was built on that went back to work (the founder asked for changes,
    the judge failed it): the ground under this story is moving. tamagotchi S-061 kept fixing
    tests on top of S-060 while S-060 was replanned from scratch: 102 minutes, three conflicts and
    an escalation (12.1). Accepted and merging (REVIEW) is not rework."""
    for on in parents(rows.get(story_id)):
        row = rows.get(on)
        if row is None:
            continue
        st = row.get("state") or {}
        asking = row["stage"] == Stage.AWAITING_FOUNDER and st.get("blocked_reason") != "delivery"
        if row["stage"] in REWORK or asking:
            return on
    return ""


def still_waiting(rows: Mapping[str, Mapping[str, Any]], row: Mapping[str, Any]) -> bool:
    """A parked story that must stay parked. Where it parked says what it waits for: `unmerged`
    in the note means it is a finished story held before `review` until the delivery it was
    built on is accepted; anything else is the gate before `plan`."""
    note = ((row.get("state") or {}).get("extra") or {}).get(WAIT_KEY)
    if not note:
        return False
    if note.get("unmerged"):
        return bool(merge_gate(rows, row["id"]))
    if note.get("design_base"):
        # parked in `design` while another story's visual base waits for the founder (ADR-0039)
        from loompa.engine.design_gate import base_pending

        return base_pending(dict(rows))
    if note.get("design_page") or note.get("design_page_specs"):
        # parked in `design` for its page: the owner's drawing, or the page's specs (ADR-0093)
        from loompa.pages import still_waiting as page_waiting

        return page_waiting(rows, row, note)
    return plan_gate(rows, row["id"]).gate == Gate.WAIT


def base_branch_for(rows: Mapping[str, Mapping[str, Any]], story_id: str) -> str:
    """The branch a new worktree starts from: the dependency that is built but not merged yet, so
    the story is written on top of its code. With a chain of them, the tip, whose branch carries
    the others. "" means the base branch."""
    pending = merge_gate(rows, story_id)
    if not pending:
        return ""
    integration = integration_of(rows.get(story_id))
    if integration and set(integration["deps"]) >= set(pending):
        return str(integration["branch"])
    tip = pending[0] if len(pending) == 1 else tip_of(rows, pending)
    return str((rows.get(tip) or {}).get("branch") or "") if tip else ""


def sync_refs(rows: Mapping[str, Mapping[str, Any]], story_id: str, base: str) -> list[str]:
    """The branches to merge into a story's branch before it goes back to work: the deliveries it
    was written on top of that are not in the base yet — their own fixes must reach this story,
    and the branch it started from is a snapshot of the moment it was created — and then the base.
    Once a parent is merged, its code arrives with the base and its branch drops off this list;
    a parent cancelled or sent back to the backlog is no delivery, and its branch never comes in
    (tamagotchi SP-022: SF-022 merged 546 lines of SF-021, cancelled as a duplicate)."""
    out = []
    for dep in parents(rows.get(story_id)):
        row = rows.get(dep)
        branch = str((row or {}).get("branch") or "")
        if row is not None and active(row) and branch and branch != base:
            out.append(branch)
    return [*out, base]


def rows_by_id(store: Any, slug: str) -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in store.list_stories(slug)}


def waits_for_base_spec(rows: Mapping[str, Mapping[str, Any]], row: Mapping[str, Any]) -> bool:
    """A story that has not written its spec yet waits while a story it depends on has not had
    its own spec approved: the base's spec names the contract (a key, a module, a function) the
    dependent builds on, and `_built_on` hands it over only once it exists. tamagotchi SP-021
    (16/10): SF-022 wrote its spec in the same second as SF-021, guessed the diary's key and
    looked for a spec that did not exist yet (ADR-0063 §7). The rest of the chain still goes
    first, as ADR-0021 orders it."""
    st = row.get("state") or {}
    if spec_passed(row) or str(st.get("phase") or "intake") not in ("", "intake", "spec"):
        return False
    if st.get("spec_ready") or st.get("spec_review_rounds"):
        return False  # already writing or rewriting: it is not held back mid-way
    return any(
        (dep := rows.get(d)) is not None and active(dep) and not spec_passed(dep)
        for d in deps_of(row)
    )


def in_chain(rows: Mapping[str, Mapping[str, Any]], story_id: str) -> bool:
    return len(chain_of(rows, story_id)) > 1


def missing_from(
    rows: Mapping[str, Mapping[str, Any]],
    picked: Iterable[str],
    extra: Mapping[str, list[str]] | None = None,
) -> list[tuple[str, str]]:
    """`(story, dependency)` pairs that break the assembly rule: a dependency of a picked story
    that is neither picked nor delivered. `extra` adds relations not saved yet (a draft)."""
    chosen = set(picked)
    out: list[tuple[str, str]] = []
    for sid in sorted(chosen):
        deps = (extra or {}).get(sid) or deps_of(rows.get(sid))
        for dep in deps:
            row = rows.get(dep)
            if dep not in chosen and (row is None or row["stage"] != Stage.DONE):
                out.append((sid, dep))
    return out


def note_dependents(store: Any, slug: str, msg: Any) -> None:
    """A story others depend on asks the founder something: say so in its message, since one
    answer unblocks them all (ADR-0021)."""
    rows = rows_by_id(store, slug)
    # only the ones that stand still behind it now: a dependent in the backlog waits for no
    # answer (SP-031: "A S-072 depende desta: sua resposta destrava as duas" while S-072 was in
    # the backlog, outside the sprint)
    waiting = [d for d in dependents(rows, msg.story_id) if rows[d]["stage"] != Stage.BACKLOG]
    if not waiting:
        return
    one = len(waiting) == 1
    line = (
        f"{'A' if one else 'As'} {', '.join(waiting)} {'depende' if one else 'dependem'} desta: "
        f"sua resposta destrava {'as duas' if one else 'todas'}."
    )
    if line not in msg.impact:
        # "the others go on as usual" is false when these wait on this answer: tamagotchi SB-002
        # (15/10) said both while four stories stood still behind it all night
        impact = re.sub(
            r"\s*(?:Enquanto isso, )?[Aa]s demais (?:entregas|frentes) seguem normalmente[^.]*\.",
            "",
            msg.impact or "",
        ).strip()
        msg.impact = f"{impact} {line}".strip()


def delivered_brief(store: Any, story_id: str, *, limit: int = 4000) -> str:
    """What the stories `story_id` depends on delivered and the founder approved: their criteria,
    the founder's guidance on them and the Worker's summary. contas Sprint 2, S-049: its spec was
    written before S-047 and S-051 were delivered (all specs of a chain come first), and it undid
    what the founder had approved in them (a decimal point, reading old data files)."""
    parts: list[str] = []
    for dep in deps_of(store.get_story(story_id)):
        row = store.get_story(dep) or {}
        if row.get("stage") != Stage.DONE:
            continue
        st = row.get("state") or {}
        lines = [f"### {dep}: {row.get('title', '')}"]
        if st.get("acceptance"):
            lines.append("Acceptance criteria it met:")
            lines += [f"- {c}" for c in st["acceptance"][:15]]
        if st.get("founder_notes"):
            lines.append("The founder's guidance on it, which its delivery follows:")
            lines += [f"- {cuts.cut(n, 600)}" for n in st["founder_notes"][-5:]]
        if st.get("worker_summary"):
            lines.append(f"What was built:\n{cuts.cut(str(st['worker_summary']), 1200)}")
        parts.append("\n".join(lines))
    if not parts:
        return ""
    text = "\n\n".join(parts)
    return (
        "## What the stories this one builds on delivered (approved by the founder)\n"
        + (text if len(text) <= limit else text[:limit] + "\n…")
        + "\n\n"
    )


# kv `question_hold:<story id>` = the inbox note whose answer the card waits for: a brainstorm
# question about the card (tamagotchi SP-025, finding 86).
QUESTION_HOLD = "question_hold:"


def held_for_answer(store: Any, story_id: str) -> bool:
    """The card waits for the founder's answer to a question about it, while that note is open."""
    message_id = store.get(f"{QUESTION_HOLD}{story_id}")
    if not message_id:
        return False
    msg = store.get_message(message_id)
    return msg is not None and msg.status.value == "pending"


def held_by(store: Any, slug: str, message_id: str) -> list[str]:
    """The cards of `slug` that wait for the answer to `message_id`."""
    return [
        row["id"]
        for row in store.list_stories(slug)
        if store.get(f"{QUESTION_HOLD}{row['id']}") == message_id
    ]


def board_column(row: dict[str, Any], running: Iterable[str] = ()) -> str:
    """The kanban column of a story. A story that is finished and green, held only because a
    delivery before it in the chain waits for the founder, is shown under "Decisão":
    nothing else is holding it, and that is where the founder looks for what their answer
    unblocks (11.5). The engine's stage stays `REVIEW`."""
    if parked_before_review(row):
        return Stage.AWAITING_FOUNDER.value
    if row["stage"] == Stage.SPEC and row["id"] not in set(running):
        # admitted to the sprint and still waiting for a slot: nobody has worked on it yet
        st = row.get("state") or {}
        if str(st.get("phase") or "intake") == "intake" and not st.get("spec_ready"):
            return "TODO"
    return kanban_column(row["stage"])
