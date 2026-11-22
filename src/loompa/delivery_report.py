"""The delivery report the founder reads (Founder, 29/10): what was done, what went wrong and how it
was solved, how the delivery ended up, what was adapted, how the tests ended and, when it was
approved with reservations, what each one means, what accepting risks, what to do if accepted and
whether accepting is safe.

The measured facts (tasks, tries, tests, verdict, cost, what Wonka found) are written by code. The
words about what the reservations mean are the Deployer's, from the same facts; when it cannot be
asked, the report says what was measured and nothing else.
"""

from __future__ import annotations

from typing import Any

from loompa import cuts
from loompa.comms.executive import sanitize_for_founder
from loompa.engine.state import StoryState

VISION_NOTE = "seen by the vision model, not blocking"
# a screen photographed in another state than the approved one: the setup's fault, which no
# change to the product fixes. SF-059 (SP-039): sent to the Worker, it made the game skip the egg
# choice so the picture would match
SETUP_NOTE = "the approved state was not reached"
ADVICE = ("accept", "check", "hold")  # safe to accept / look first / do not accept as it is

VERDICT_PT = {
    "PASS": "aprovada, sem ressalvas",
    "CONCERNS": "aprovada com ressalvas",
    # the reviewer let a serious finding through for the founder to weigh: nobody accepted it yet
    "WAIVED": "passou na revisão com um risco que só você pode aceitar",
}


FIXES_KEY = "fixes"  # state.extra: what each fix round after the review reported, newest last


def is_vision(finding: dict[str, Any]) -> bool:
    """A finding only the vision model raised, from looking at the screenshots (not blocking)."""
    return VISION_NOTE in str(finding.get("text") or "")


def open_findings(state: StoryState) -> list[dict[str, Any]]:
    """The reservations still standing on the delivery: medium and high findings, every one."""
    return [f for f in state.qa_findings if f.get("severity") in ("medium", "high")]


def fixable(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The findings a Worker round can act on before delivery: the ones about the code, not the
    vision model's reading of a screenshot (that one is checked, not obeyed) nor a screen the
    review could not bring to its approved state."""
    return [
        f for f in findings if not is_vision(f) and SETUP_NOTE not in str(f.get("text") or "")
    ]


def task_count(state: StoryState) -> tuple[int, int]:
    """(done, total), never "3 of 2": a task the plan gained after its count, or one marked done
    twice, used to make the total smaller than what was done (SP-037, finding 240)."""
    done = len(set(state.tasks_done))
    return done, max(state.tasks_total, done)


def facts(state: StoryState, *, cost_usd: float = 0.0) -> list[str]:
    """What the factory measured about this delivery, one fact a line (English: the Deployer's
    material)."""
    done, total = task_count(state)
    out = [f"Tasks: {done} of {total} done"]
    tries = state.attempts_tier2 + state.attempts_tier1
    if tries > 1 or state.failure_history:
        out.append(
            f"Retries: {tries} attempts in total, {len(state.failure_history)} failure(s) recorded, "
            f"finished on {state.current_tier}"
        )
    out.append(f"Final review verdict: {state.qa_verdict.value if state.qa_verdict else 'none'}")
    if state.last_test_summary:
        out.append("Last test run: " + cuts.cut(" ".join(state.last_test_summary.split()), 400))
    for f in state.qa_findings:
        out.append(
            f"Finding {f.get('id', '?')} ({f.get('severity', 'low')}"
            f"{', vision model only' if is_vision(f) else ''}): {cuts.cut(str(f.get('text', '')), 500)}"
        )
    if state.failure_history:
        out.append("What went wrong on the way (oldest first):")
        out += [f"- {cuts.cut(' '.join(h.split()), 300)}" for h in state.failure_history[-6:]]
    if fixes := state.extra.get(FIXES_KEY):
        # a finding says what the review asked; this says what the fix did (SP-048, finding 315)
        out.append("What each fix round did, as it reported it (a finding above is only the ask):")
        out += [f"- {cuts.cut(' '.join(str(f).split()), 300)}" for f in fixes]
    if cost_usd:
        out.append(f"Cost: US$ {cost_usd:.2f}")
    return out


def _bullets(items: list[str]) -> str:
    return "\n".join(f"• {i}" for i in items if i)


def render(
    state: StoryState,
    written: dict[str, Any] | None,
    *,
    wonka: dict[str, Any] | None = None,
) -> str:
    """The report as the founder reads it (pt-BR, blocks and bullets, never a long paragraph).
    `written` is the Deployer's reading (`DeployerAgent.report`), None when it could not be asked."""
    w = written or {}
    verdict = VERDICT_PT.get(state.qa_verdict.value if state.qa_verdict else "", "")
    blocks: list[str] = []
    head = f"Revisão final: {verdict}." if verdict else ""
    done, total = task_count(state)
    if total:
        head += f" {done} de {total} tarefas do plano concluídas."
    if head.strip():
        blocks.append(head.strip())
    # whether to accept and the reservations come first: they are what the founder decides on,
    # and a long report read from the top must not leave them for last (SF-059, SP-039)
    blocks += _verdict_blocks(state, w)
    for title, key in (
        ("O que foi feito", "done"),
        ("Problemas no caminho e como foram resolvidos", "problems"),
        ("Adaptações em relação ao pedido", "adaptations"),
        ("Como ficou a entrega", "final"),
        ("Testes", "tests"),
    ):
        value = w.get(key)
        text = (
            _bullets([sanitize_for_founder(str(v), max_chars=400) for v in value])
            if isinstance(value, list)
            else sanitize_for_founder(str(value or ""), max_chars=600)
        )
        if text:
            blocks.append(f"{title}:\n{text}")
    if wonka:
        from loompa.engine.graph import reading_text

        blocks.append(reading_text(wonka))
    checks = [str(c) for c in (w.get("checklist") or []) if str(c).strip()] or [
        f"Confira: {c}" for c in state.acceptance[:5]
    ]
    if checks:
        blocks.append(
            "O que conferir ao testar:\n"
            + _bullets([sanitize_for_founder(c, max_chars=250) for c in checks[:6]])
        )
    return "\n\n".join(blocks)


def _verdict_blocks(state: StoryState, w: dict[str, Any]) -> list[str]:
    """"Posso aceitar?" and the reservations still standing. Without the Deployer's words for
    them, code lists the open findings themselves, the serious ones first: a reservation is
    never left out because nobody wrote about it."""
    blocks: list[str] = []
    advice = str(w.get("advice") or "")
    if advice in ADVICE:
        label = {
            "accept": "É seguro aceitar.",
            "check": "Confira antes de aceitar.",
            "hold": "Não recomendo aceitar assim.",
        }[advice]
        why = sanitize_for_founder(str(w.get("advice_why") or ""), max_chars=400)
        blocks.append(f"Posso aceitar? {label} {why}".strip())
    caveats = [c for c in (w.get("caveats") or []) if isinstance(c, dict)]
    if caveats:
        lines = []
        for c in caveats:
            lines.append(
                _bullets(
                    [
                        f"{sanitize_for_founder(str(c.get('what') or ''), max_chars=300)}",
                        "O que significa: " + sanitize_for_founder(str(c.get("implication") or ""), max_chars=300)
                        if c.get("implication")
                        else "",
                        "Risco de aceitar: " + sanitize_for_founder(str(c.get("risk") or ""), max_chars=300)
                        if c.get("risk")
                        else "",
                        "Se aceitar: " + sanitize_for_founder(str(c.get("if_accepted") or ""), max_chars=300)
                        if c.get("if_accepted")
                        else "",
                    ]
                )
            )
        blocks.append("Ressalvas da revisão:\n" + "\n\n".join(lines))
    elif standing := sorted(open_findings(state), key=lambda f: f.get("severity") != "high"):
        blocks.append(
            "Ressalvas da revisão:\n"
            + _bullets(
                [
                    ("Grave: " if f.get("severity") == "high" else "")
                    + sanitize_for_founder(str(f.get("text") or ""), max_chars=300)
                    for f in standing[:6]
                ]
            )
        )
    return blocks
