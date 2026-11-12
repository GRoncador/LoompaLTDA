"""Wonka investigates the symptoms that keep coming back (ADR-0075 §1-5)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from loompa.agents.dryrun import dry_run_script
from loompa.comms import FounderAnswer, MessageStatus
from loompa.config.store import ConfigStore
from loompa.factory_health import detect, hub_book
from loompa.factory_review import RUN, WAIT, after_scan, on_reset, recurrent
from loompa.llm import Message
from test_engine import factory, make_ctx  # noqa: F401
from test_factory_health import ev, window

SIG = "llm.cuts:m1/worker"
CUT = [ev(i, "llm.cut", "S-001", model="m1", role="worker") for i in range(3)]


def _scan(ctx, tmp_path, sprint: str, events=CUT, *, after_now: bool = False):
    w = window(tmp_path, events, sprint_id=sprint)
    if after_now:  # a window that ends after a fix made today
        w.since = w.until = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    return hub_book().record(ctx.slug, w, detect(w))


def _wonka(verdict: str = "factory", seen: list[str] | None = None, **cause: Any):
    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if "## Recurring symptoms" in messages[-1].content:
            if seen is not None:
                seen.append(messages[-1].content)
            return json.dumps(
                {
                    "items": [
                        {
                            "symptom": SIG,
                            "verdict": verdict,
                            "why": "O limite de saída corta a resposta do Worker.",
                            "cause": {
                                "same_as": "",
                                "title": "Limite de saída baixo para o Worker",
                                "detail": "As respostas longas são cortadas.",
                                "area": "llm/router.py",
                                "severity": "medium",
                                "fix": "Subir o limite de saída do Worker.",
                                **cause,
                            }
                            if verdict == "factory"
                            else None,
                        }
                    ],
                    "summary": "",
                }
            )
        return dry_run_script(model, messages, tools)

    return script


async def test_a_symptom_three_sprints_in_a_row_is_read_and_its_cause_reaches_every_inbox(
    factory,  # noqa: F811
    tmp_path,
):
    seen: list[str] = []
    ctx = make_ctx(factory, _wonka(seen=seen))
    _scan(ctx, tmp_path, "SP-1")
    _scan(ctx, tmp_path, "SP-2")
    assert recurrent(ctx.slug) == []  # twice is not yet recurrent
    _scan(ctx, tmp_path, "SP-3")
    assert [r["signature"] for r in recurrent(ctx.slug)] == [SIG]
    await after_scan(ctx, "SP-3")
    assert SIG in seen[0] and "## Known factory faults" in seen[0]
    (cause,) = hub_book().causes()
    assert hub_book().get(SIG)["cause"] == cause["signature"]
    assert recurrent(ctx.slug) == []  # its cause is on file: not read again
    (note,) = [m for m in ctx.store.list_messages(ctx.slug) if m.shared]
    assert "Limite de saída baixo para o Worker" in note.context
    spend = hub_book().wonka_spent("2000")
    assert spend > 0
    # fixed with a commit, it takes its symptom; seen again at the same rate, both open again
    assert hub_book().resolve(cause["signature"], "abc1234")
    assert hub_book().get(SIG)["status"] == "resolved"
    six = [ev(i, "llm.cut", f"S-00{i}", model="m1", role="worker") for i in range(1, 7)]
    later = _scan(ctx, tmp_path, "SP-4", six, after_now=True)
    assert later["back"] == [SIG]
    assert hub_book().get(cause["signature"])["status"] == "open"
    await ctx.aclose()


async def test_normal_stays_in_the_factory_and_is_not_read_again_unless_it_grows(
    factory,  # noqa: F811
    tmp_path,
):
    ctx = make_ctx(factory, _wonka("normal"))
    for sp in ("SP-1", "SP-2", "SP-3"):
        _scan(ctx, tmp_path, sp)
    await after_scan(ctx, "SP-3")
    notes = ctx.store.list_messages(ctx.slug)
    assert not [m for m in notes if m.shared]
    assert any("funciona como previsto" in m.context for m in notes)
    for sp in ("SP-4", "SP-5", "SP-6"):
        _scan(ctx, tmp_path, sp)
    assert recurrent(ctx.slug) == []  # judged normal, at the same rate
    await ctx.aclose()


async def test_past_the_budget_it_waits_asks_once_and_runs_when_told_or_at_the_reset(
    factory,  # noqa: F811
    tmp_path,
):
    from loompa.engine import Scheduler

    ConfigStore().set_wonka_budget(usd=0.3)
    hub_book().charge_wonka("outra", 0.25, "stop")
    seen: list[str] = []
    ctx = make_ctx(factory, _wonka(seen=seen))
    for sp in ("SP-1", "SP-2", "SP-3"):
        _scan(ctx, tmp_path, sp)
    await after_scan(ctx, "SP-3")
    assert not seen and [q["signature"] for q in hub_book().queued()] == [SIG]
    assert not ctx.store.list_messages(ctx.slug)  # queued: nobody asked yet
    _scan(ctx, tmp_path, "SP-4")
    await after_scan(ctx, "SP-4")  # it repeated while waiting: the founder is asked
    (note,) = ctx.store.list_messages(ctx.slug)
    assert note.shared and [o.key for o in note.options if o.recommended] == [WAIT]
    _scan(ctx, tmp_path, "SP-5")
    await after_scan(ctx, "SP-5")  # again: the same note, reworded
    assert len(ctx.store.list_messages(ctx.slug)) == 1
    # nothing renewed yet: the reset does nothing
    assert await on_reset(ctx=ctx) == 0
    # "rodar mesmo assim": past the budget, now
    await Scheduler(ctx).aanswer(note.id, FounderAnswer(option_key=RUN))
    import asyncio

    from loompa.engine.scheduler import SIDE_TASKS

    await asyncio.gather(*SIDE_TASKS)
    assert seen and not hub_book().queued()
    assert ctx.store.get_message(note.id).status == MessageStatus.ANSWERED
    await ctx.aclose()


async def test_the_queue_runs_by_itself_once_the_budget_renews(factory, tmp_path):  # noqa: F811
    seen: list[str] = []
    ctx = make_ctx(factory, _wonka(seen=seen))
    for sp in ("SP-1", "SP-2", "SP-3"):
        _scan(ctx, tmp_path, sp)
    book = hub_book()
    book.enqueue(ctx.slug, [SIG])
    with book._lock, book._conn() as conn:  # queued last week
        conn.execute("UPDATE wonka_queue SET queued_at = '2026-01-01T00:00:00+00:00'")
    assert await on_reset(ctx=ctx) == 1
    assert seen and not book.queued()
    await ctx.aclose()


async def test_a_fix_that_brought_the_rate_down_stays_resolved(factory, tmp_path):  # noqa: F811
    """ADR-0075 §2: seen after the fix, but in a sixth of the stories instead of all of them."""
    ctx = make_ctx(factory)
    _scan(ctx, tmp_path, "SP-1")
    assert hub_book().resolve(SIG, "abc1234")
    others = [ev(10 + i, "worker.task", f"S-00{i}", repeats=0) for i in range(2, 7)]
    after = _scan(ctx, tmp_path, "SP-2", [*CUT, *others], after_now=True)
    assert after["reduced"] == [SIG] and not after["back"]
    row = hub_book().get(SIG)
    assert row["status"] == "resolved" and row["effect"] == "1.00>0.17"
    await ctx.aclose()


async def test_defects_and_symptoms_are_two_lists(factory, tmp_path):  # noqa: F811
    """A cause is a defect, with where it came from and the symptoms it explains; a symptom it
    explains leaves the symptoms' list. Stages: observing, recurrent, analyzed."""
    from loompa.factory_review import defects, symptoms

    ctx = make_ctx(factory, _wonka())
    _scan(ctx, tmp_path, "SP-1")
    assert [(s["signature"], s["stage"]) for s in symptoms()] == [(SIG, "observing")]
    _scan(ctx, tmp_path, "SP-2")
    _scan(ctx, tmp_path, "SP-3")
    assert symptoms()[0]["stage"] == "recurrent"
    await after_scan(ctx, "SP-3")
    assert symptoms() == []  # explained: shown under its cause
    assert symptoms("all")[0]["stage"] == "explained"
    (d,) = defects()
    assert d["state"] == "open" and d["symptoms"][0]["signature"] == SIG
    assert d["origins"][0]["origin"] == "recurrence" and d["origins"][0]["sprint"] == "SP-3"
    assert d["symptoms"][0]["rates"][ctx.slug][-1] == ("SP-3", 1.0)
    hub_book().resolve(d["signature"], "abc1234")
    assert defects() == [] and defects("done")[0]["state"] == "measuring"
    await ctx.aclose()


async def test_a_dismissed_cause_is_shown_to_wonka_and_not_filed_again(
    factory,  # noqa: F811
    tmp_path,
):
    """A session read the code and the cause did not hold (31/10, the inspector's 'slow
    router'): Wonka reads why, and the same cause filed again neither reopens nor takes the
    symptom back."""
    seen: list[str] = []
    ctx = make_ctx(factory, _wonka(seen=seen))
    for sp in ("SP-1", "SP-2", "SP-3"):
        _scan(ctx, tmp_path, sp)
    await after_scan(ctx, "SP-3")
    (cause,) = hub_book().causes()
    assert hub_book().dismiss(cause["signature"], "O limite já cobre a resposta inteira.")
    assert hub_book().get(SIG)["cause"] == ""
    for sp in ("SP-4", "SP-5", "SP-6"):
        _scan(ctx, tmp_path, sp, after_now=True)
    await after_scan(ctx, "SP-6")
    assert "not a defect, read in the code: O limite já cobre a resposta inteira." in seen[-1]
    assert hub_book().get(cause["signature"])["status"] == "dismissed"
    assert hub_book().get(SIG)["cause"] == ""
    await ctx.aclose()


async def test_a_session_verdict_is_kept_like_wonkas(factory, tmp_path):  # noqa: F811
    """`factory-health judge`: a development session that did Wonka's reading leaves the same
    record, so neither Wonka nor the fix queue reads the symptom again while its rate holds."""
    from typer.testing import CliRunner

    from loompa.cli.main import app
    from loompa.factory_health import fix_queue

    ctx = make_ctx(factory, _wonka(seen=[]))
    for sp in ("SP-1", "SP-2", "SP-3"):
        _scan(ctx, tmp_path, sp)
    assert [r["signature"] for r in recurrent(ctx.slug)] == [SIG]
    out = CliRunner().invoke(
        app,
        ["factory-health", "judge", SIG, "--verdict", "normal", "--why", "Cortes esperados."],
    )
    assert out.exit_code == 0, out.output
    row = hub_book().get(SIG)
    assert row["judged"] == "normal" and row["judged_why"] == "Cortes esperados."
    assert recurrent(ctx.slug) == []
    assert SIG not in [r["signature"] for r in fix_queue(hub_book())]
    bad = CliRunner().invoke(
        app, ["factory-health", "judge", SIG, "--verdict", "factory", "--why", "x"]
    )
    assert bad.exit_code == 1  # a factory verdict names its cause
    await ctx.aclose()


def _story_cause(ctx, story: str, sprint: str) -> str:
    """A reading of `story` in `sprint` that named a cause, as `_wonka_reads` leaves it."""
    from loompa.factory_health import Finding

    sig = hub_book().remember(
        ctx.slug,
        Finding(
            signal="wonka",
            key="engine:Corte da resposta",
            title="Corte da resposta",
            detail="O limite corta.",
            area="llm/router.py",
            severity="medium",
            stories=[story],
            provisional=True,
        ),
        sprint_id=sprint,
        hypothesis="corta",
        fix="subir",
        same_as="",
    )
    ctx.emit(
        "wonka.read",
        story_id=story,
        sprint_id=sprint,
        finding=sig,
        verdict="factory",
        reading={"verdict": "factory", "opinion": "O limite de saída corta o Worker."},
    )
    return sig


async def test_a_symptom_a_story_reading_explained_is_not_read_again_at_the_close(
    factory,  # noqa: F811
    tmp_path,
):
    """Plan, Wonka flow §1: the close links it to the reading's cause instead of a session."""
    seen: list[str] = []
    ctx = make_ctx(factory, _wonka(seen=seen))
    for sp in ("SP-1", "SP-2", "SP-3"):
        _scan(ctx, tmp_path, sp)
    cause = _story_cause(ctx, "S-001", "SP-3")
    await after_scan(ctx, "SP-3")
    assert seen == []
    assert hub_book().get(SIG)["cause"] == cause
    await ctx.aclose()


async def test_the_close_session_reads_what_the_story_readings_concluded(
    factory,  # noqa: F811
    tmp_path,
):
    """A symptom over a story no reading explained is still read, with the readings as evidence."""
    seen: list[str] = []
    ctx = make_ctx(factory, _wonka(seen=seen))
    for sp in ("SP-1", "SP-2", "SP-3"):
        _scan(ctx, tmp_path, sp)
    _story_cause(ctx, "S-002", "SP-3")  # another story: S-001's symptom stays unexplained
    await after_scan(ctx, "SP-3")
    assert "## What Wonka's readings of this sprint's stories concluded" in seen[0]
    assert "S-002: verdict factory" in seen[0] and "O limite de saída corta" in seen[0]
    await ctx.aclose()
