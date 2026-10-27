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
