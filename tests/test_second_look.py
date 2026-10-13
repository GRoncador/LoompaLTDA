"""Two checks that keep a story from being sent back for the wrong reason (plan 20.6, 20.7): a test a
story left weaker is found in code, and a high finding is read a second time before the story is
sent back for it. No network."""

from __future__ import annotations

import json
from types import SimpleNamespace

from loompa.agents.dryrun import dry_run_script, role_of
from loompa.agents.inspector import InspectorAgent
from loompa.engine import StoryState
from loompa.factory import Factory
from loompa.hygiene import weakened_tests
from test_engine import factory, make_ctx  # noqa: F401


def _diff(path: str, removed: list[str], added: list[str], *, new_file: bool = False) -> str:
    head = f"diff --git a/{path} b/{path}\n"
    if new_file:
        head += "new file mode 100644\n"
    body = "".join(f"-{line}\n" for line in removed) + "".join(f"+{line}\n" for line in added)
    return head + f"--- a/{path}\n+++ b/{path}\n@@ -1,3 +1,3 @@\n" + body


def test_an_assertion_removed_from_a_test_is_a_warning():
    diff = _diff("tests/test_calc.py", ["    assert add(1, 2) == 3"], [])
    [issue] = weakened_tests(diff)
    assert issue.path == "tests/test_calc.py" and issue.rule == "assertions_removed"
    assert not issue.blocking


def test_an_assertion_replaced_by_another_is_not_weaker():
    diff = _diff(
        "tests/test_calc.py", ["    assert add(1, 2) == 3"], ["    assert add(1, 2) == 3.0"]
    )
    assert weakened_tests(diff) == []


def test_a_test_file_deleted_whole_is_found():
    diff = (
        "diff --git a/tests/test_old.py b/tests/test_old.py\n"
        "deleted file mode 100644\n"
        "--- a/tests/test_old.py\n+++ /dev/null\n"
        "@@ -1 +0,0 @@\n-assert True\n"
    )
    [issue] = weakened_tests(diff)
    assert issue.rule == "test_deleted"


def test_a_product_file_losing_an_assert_is_not_a_test_finding():
    diff = _diff("src/calc.py", ["    assert x"], [])
    assert weakened_tests(diff) == []


def test_a_new_test_file_is_not_weakened():
    diff = _diff("tests/test_new.py", [], ["def test_a():", "    assert True"], new_file=True)
    assert weakened_tests(diff) == []


async def test_a_high_finding_the_second_reading_does_not_confirm_is_dropped(
    factory: Factory,  # noqa: F811
    monkeypatch,
):
    def second_look(model, messages, tools):
        if role_of(messages) == "inspector" and "## Finding" in messages[-1].content:
            if "falso" in messages[-1].content:
                return json.dumps({"confirmed": False, "reason": "o código não mostra isso"})
            return json.dumps({"confirmed": True, "reason": "confirmado"})
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, second_look)
    monkeypatch.setattr(ctx.worktrees, "diff", lambda wt, **kw: "")
    state = StoryState(story_id="S-010", title="x")
    findings = [
        {"severity": "high", "text": "falso alarme em app/calc.py"},
        {"severity": "high", "text": "defeito real em app/calc.py"},
    ]

    confirmed = await InspectorAgent(ctx).confirm_findings(state, SimpleNamespace(), findings)

    assert [f["text"] for f in confirmed] == ["defeito real em app/calc.py"]
    [event] = [
        e for e in ctx.store.events_since(0, limit=500) if e["type"] == "inspector.confirmed"
    ]
    assert event["payload"] == {"confirmed": 1, "read": 2}
    await ctx.aclose()


async def test_a_second_reading_that_fails_never_clears_a_finding(
    factory: Factory,  # noqa: F811
    monkeypatch,
):
    def outage(model, messages, tools):
        if role_of(messages) == "inspector" and "## Finding" in messages[-1].content:
            raise RuntimeError("fora do ar")
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, outage)
    monkeypatch.setattr(ctx.worktrees, "diff", lambda wt, **kw: "")
    findings = [{"severity": "high", "text": "defeito"}]

    confirmed = await InspectorAgent(ctx).confirm_findings(
        StoryState(story_id="S-010", title="x"), SimpleNamespace(), findings
    )

    assert confirmed == findings
    await ctx.aclose()
