"""Every time a story went back, in the founder's words (Founder, 27/10).

The card showed "2ª tentativa", the Inspector's retries only. A story goes back in many more
ways: the spec review sends the spec back, the team redraws a screen its own review found wrong,
a round of screens the founder asked for, a plan redone or amended, a task that did not finish or
was sent back by the definition of done, the quality review failing the delivery, changes the
founder asked at delivery, a restart. Each is one loop here, with when it happened, so the card
can show the count and the story's details the evolution.

Kept apart, and not counted as rework: the AI service failing and the team trying again, and the
story stopping to ask the founder. They are loops too, but not work done again.
"""

from __future__ import annotations

import json
from typing import Any

from loompa.store import Store

# the kinds, in the order the details list them: (key, label, counts as rework)
KINDS: list[tuple[str, str, bool]] = [
    ("spec", "especificação devolvida pela revisão", True),
    ("screens", "telas refeitas pela equipe", True),
    ("screens_founder", "novas telas pedidas por você", True),
    ("plan", "plano refeito ou ajustado", True),
    ("task", "tarefa refeita", True),
    ("review", "entrega reprovada na revisão de qualidade", True),
    ("changes", "ajustes pedidos por você na entrega", True),
    ("restart", "recomeço do zero", True),
    ("stronger", "passou para os modelos mais fortes", False),
    ("service", "falha do serviço de IA, tentou de novo", False),
    ("question", "parou para perguntar a você", False),
]
LABEL = {k: label for k, label, _ in KINDS}
REWORK = {k for k, _, counts in KINDS if counts}

TYPES = (
    "spec.rejected",
    "design.round",
    "story.replanned",
    "plan.amended",
    "story.task_unfinished",
    "worker.dod_incomplete",
    "inspector.verdict",
    "inbox.answered",
    "story.reopened",
    "story.restarted",
    "story.retry",
    "story.blocked",
    "story.concerns_fix",
    "plan.checked",
)


def _loop(e: dict[str, Any]) -> tuple[str, str] | None:
    """(kind, what happened in plain words) for one event, None when it is not a loop."""
    t, p = e["type"], e["payload"]
    if t == "spec.rejected":
        return "spec", "a revisão de requisitos devolveu a especificação"
    if t == "design.round":
        if int(p.get("attempt") or 1) > 1:
            return "screens", "a equipe refez as telas depois da própria revisão"
        if int(p.get("round") or 1) > 1:
            return "screens_founder", "nova rodada de telas com os seus ajustes"
        return None
    if t == "story.replanned":
        return "plan", "o plano foi refeito"
    if t == "plan.amended":
        why = " depois da sua resposta" if p.get("source") == "founder" else ""
        return "plan", f"o plano foi ajustado{why}"
    if t == "story.task_unfinished":
        return "task", f"a tarefa {p.get('task', '?')} não terminou e foi refeita"
    if t == "worker.dod_incomplete":
        return "task", f"a tarefa {p.get('task', '?')} voltou: faltava algo para ficar pronta"
    if t == "inspector.verdict" and p.get("verdict") == "FAIL":
        return "review", "a revisão de qualidade reprovou a entrega"
    # a review that passes every criterion but asks for fixes sends the story back all the same,
    # and so does a plan the checks refuse: SP-048's report said "sem retrabalho" over two of each
    if t == "story.concerns_fix":
        return "review", "a revisão de qualidade pediu correções antes da entrega"
    if t == "plan.checked" and p.get("problems"):
        return "plan", "a checagem do plano devolveu o plano"
    if t == "inbox.answered" and p.get("option") == "changes":
        return "changes", "você pediu ajustes na entrega"
    if t == "story.reopened":
        return "changes", "você reabriu a entrega"
    if t == "story.restarted":
        return "restart", "a história recomeçou do zero"
    if t == "story.retry":
        if p.get("cause"):
            return "service", "o serviço de IA falhou e a equipe tentou de novo"
        if p.get("tier") == "tier1":
            return "stronger", "passou para os modelos mais fortes"
        return None  # the retry after a failed review or task: that one is already counted
    if t == "story.blocked":
        return "question", "parou para perguntar a você"
    return None


def rework_in(events: list[dict[str, Any]]) -> int:
    """How many times work was done again, from a story's events (`type` and `payload`): the
    same reading as `story_loops`, over the events a caller already has."""
    answered = any(
        e["type"] == "inbox.answered" and (e.get("payload") or {}).get("option") == "changes"
        for e in events
    )
    n = 0
    for e in events:
        if answered and e["type"] == "story.reopened":
            continue
        found = _loop({"type": e["type"], "payload": e.get("payload") or {}})
        n += bool(found and found[0] in REWORK)
    return n


def story_loops(store: Store, story_id: str, *, timeline: bool = False) -> dict[str, Any]:
    """The loops of one story: the rework total, the count per kind and, with `timeline`, each
    one with when it happened (oldest first)."""
    marks = ",".join("?" * len(TYPES))
    rows = store._q(  # noqa: SLF001 - one read over the story's events
        f"SELECT type, payload_json, created_at FROM events WHERE story_id = ? "
        f"AND type IN ({marks}) ORDER BY id",
        (story_id, *TYPES),
    )
    counts: dict[str, int] = {}
    events: list[dict[str, Any]] = []
    parsed = [
        ({"type": r["type"], "payload": json.loads(r["payload_json"] or "{}")}, r["created_at"])
        for r in rows
    ]
    # the founder's "changes" answer reopens the story: one change, not two (an older story
    # reopened by hand has only the reopen)
    answered = any(
        e["type"] == "inbox.answered" and e["payload"].get("option") == "changes" for e, _ in parsed
    )
    for e, at in parsed:
        found = _loop(e)
        if found is None or (answered and e["type"] == "story.reopened"):
            continue
        kind, what = found
        counts[kind] = counts.get(kind, 0) + 1
        if timeline:
            events.append({"at": at, "kind": kind, "text": what})
    out: dict[str, Any] = {
        "rework": sum(n for k, n in counts.items() if k in REWORK),
        "kinds": [
            {"key": k, "label": LABEL[k], "count": counts[k], "rework": k in REWORK}
            for k, _, _ in KINDS
            if counts.get(k)
        ],
    }
    if timeline:
        out["events"] = events
    return out
