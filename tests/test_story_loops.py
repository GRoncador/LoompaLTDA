"""Founder, 27/10: the card counts every way a story went back, and the time it really ran."""

from __future__ import annotations

import json
from pathlib import Path

from loompa.store import Store
from loompa.story_loops import story_loops
from loompa.trace import busy_ms


def test_every_way_back_is_one_loop_and_only_redone_work_is_rework():
    s = Store(":memory:")
    s.upsert_story({"id": "S-1", "factory": "f", "title": "x", "stage": "DEV"})
    emit = lambda t, **p: s.emit("f", t, story_id="S-1", **p)  # noqa: E731
    emit("spec.rejected", issues="falta um critério")
    emit("design.round", round=1, attempt=1)  # the first drawing is not a loop
    emit("design.round", round=1, attempt=2)  # redrawn after the team's own review
    emit("design.round", round=2, attempt=1)  # a round the founder asked for
    emit("plan.amended", source="founder")
    emit("worker.dod_incomplete", task=1)
    emit("story.task_unfinished", task=1)
    emit("inspector.verdict", verdict="FAIL")
    emit("inspector.verdict", verdict="PASS")
    emit("story.retry", tier="tier2", attempt=1)  # the retry after the failed review: counted there
    emit("story.retry", tier="tier1", attempt=1)
    emit("story.retry", cause="o serviço de IA falhou")
    emit("story.blocked", reason="question")
    emit("inbox.answered", option="changes")
    emit("story.reopened")  # the same change, not a second one
    loops = story_loops(s, "S-1", timeline=True)
    kinds = {k["key"]: k["count"] for k in loops["kinds"]}
    assert kinds == {
        "spec": 1, "screens": 1, "screens_founder": 1, "plan": 1, "task": 2, "review": 1,
        "changes": 1, "stronger": 1, "service": 1, "question": 1,
    }
    assert loops["rework"] == 8  # the stronger models, the AI service and the question are apart
    assert loops["events"][0]["text"] == "a revisão de requisitos devolveu a especificação"
    assert "events" not in story_loops(s, "S-1")


def test_the_time_a_story_ran_counts_models_and_tools_only_and_reads_appended_lines(tmp_path: Path):
    path = tmp_path / "S-1.jsonl"

    def span(kind: str, ms: int, **extra) -> str:
        return json.dumps({"t": "span", "kind": kind, "name": "x", "ms": ms, **extra}, separators=(",", ":"))

    path.write_text("\n".join([
        span("node", 900_000),  # a phase holds the others: never added
        span("llm", 60_000, attempts=[{"outcome": "quota", "ms": 1_000}, {"outcome": "ok", "ms": 50_000}]),
        span("tool", 30_000),
        '{"t":"msg","h":"a"}',
    ]) + "\n")
    assert busy_ms(path) == 81_000  # the wait between the two providers is not work
    with path.open("a") as fh:
        fh.write(span("llm", 5_000) + "\n" + '{"t":"span","kind":"tool","ms":7')  # half a line
    assert busy_ms(path) == 86_000
    assert busy_ms(tmp_path / "none.jsonl") == 0


def test_a_failed_step_opens_with_its_error_and_what_the_model_wrote(tmp_path: Path):
    """Founder, 27/10: a step that went wrong could not be opened in the backstage."""
    from loompa import trace_view

    traces = tmp_path / ".loompa" / "traces"
    traces.mkdir(parents=True)
    tries = [
        {"model": "openrouter/a/b", "outcome": "cut", "error": None, "tail": "…metade do arquivo",
         "reasoning_tail": "I will write the module", "ms": 9000},
        {"model": "openrouter/c/d", "outcome": "ok", "ms": 2000},
    ]
    lines = [
        {"t": "span", "id": "1", "trace": "t", "parent": None, "story": "S-1", "kind": "llm", "name": "Worker",
         "start": "2026-10-27T10:00:00+00:00", "end": "2026-10-27T10:00:11+00:00", "ms": 11000,
         "status": "ok", "attrs": {"attempts": tries}},
        {"t": "span", "id": "2", "trace": "t", "parent": None, "story": "S-1", "kind": "task", "name": "T1",
         "start": "2026-10-27T10:00:00+00:00", "end": "2026-10-27T10:00:12+00:00", "ms": 12000,
         "status": "ok", "attrs": {"outcome": "unfinished"}},
    ]
    (traces / "S-1.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    rows = {r["id"]: r for r in trace_view.outline(tmp_path, "S-1")["spans"]}
    assert rows["1"]["has_detail"] and rows["2"]["has_detail"]
    d = trace_view.detail(tmp_path, "S-1", "1")
    assert d["failed"] and d["attempts"][0]["tail"] == "…metade do arquivo"
    assert d["attempts"][0]["reasoning_tail"] == "I will write the module"


def test_the_founders_pause_is_a_pause_in_the_trace_not_an_error(tmp_path: Path):
    """Founder, 27/10: every pause left a red line in the backstage (the next round stops)."""
    import pytest

    from loompa import trace_view
    from loompa.llm.providers import EnginePaused
    from loompa.trace import Tracer

    tracer = Tracer(tmp_path / ".loompa" / "traces")
    with pytest.raises(EnginePaused), tracer.span("round", "5", story_id="S-1") as sp:
        raise EnginePaused("worker")
    assert sp.status == "paused" and not sp.error
    # an older trace recorded it as an error: read back as a pause
    old = {"status": "error", "error": "EnginePaused: worker None"}
    assert trace_view._paused(old)["status"] == "paused"
    assert not trace_view._failed(trace_view._paused(old), {"outcome": "paused"})


def test_a_tier_refused_for_money_is_told_as_such_and_not_retried():
    """SP-031 (27/10): "conta sem saldo" was told as "limite de uso por alguns minutos", and a key
    past its own limit as "instável"; both were tried three times on the same empty account."""
    from loompa.agents.ops import triage
    from loompa.llm import LLMError

    no_credit = LLMError(
        "todos os modelos do tier falharam: xiaomi/mimo-v2.6-pro: conta sem saldo; "
        "openrouter/meta/muse-spark-1.3: conta sem saldo; cooldown de 1376s excede o limite de espera",
        retryable=True,
    )
    key_limit = LLMError(
        'todos os modelos do tier falharam: openrouter/a/b: {"error":{"message":"Key limit exceeded '
        '(total limit).","code":403}}; openrouter/c/d: {"error":{"message":"Key limit exceeded"}}',
        retryable=True,
    )
    for exc in (no_credit, key_limit):
        t = triage(exc)
        assert t.setup and not t.transient and "crédito" in t.cause
    # a tier where one model only rested is still the old instability
    mixed = LLMError("todos os modelos do tier falharam: a/b: conta sem saldo; c/d: erro 500", retryable=True)
    assert not triage(mixed).setup
