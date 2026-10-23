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


# ------------------------------------------- tamagotchi sprint S-017 (13/10): the rule fought 20.3


def test_a_repeated_check_moved_into_a_helper_is_not_weaker():
    """S-079: the copies rule asked to extract `concederEm22DeOutubro`; the 9 removed asserts
    came back as 3 in the helper, and the warning made the Worker undo the extraction."""
    check = "  assert.equal(r.presente, 'semente');"
    removed = [check, check, check, "  assert.ok(r.dia);", "  assert.ok(r.dia);"]
    helper = ["function concederEm22DeOutubro(r) {", check, "  assert.ok(r.dia);", "}"]
    diff = _diff("tests/presente.test.js", removed, helper)
    assert weakened_tests(diff) == []


def test_checks_moved_to_another_test_file_are_not_weaker():
    """S-103 T4: text checks left index_pwa.test.js for a new behaviour file of the same story."""
    old = _diff("tests/index_pwa.test.js", ["  assert.match(html, /manifest/);"] * 3, [])
    new = _diff(
        "tests/index_manifesto_pwa.test.js",
        [],
        ["  assert.equal(res.status, 200);", "  assert.equal(tags.length, 1);", "  assert.ok(href);"],
        new_file=True,
    )
    assert weakened_tests(old + new) == []
    assert [i.rule for i in weakened_tests(old)] == ["assertions_removed"]  # alone, it is weaker


def test_a_test_file_the_criteria_ask_to_remove_is_not_a_warning():
    from loompa.hygiene import planned_removals

    diff = (
        "diff --git a/tests/s068_spec_datas_d7.test.js b/tests/s068_spec_datas_d7.test.js\n"
        "deleted file mode 100644\n--- a/tests/s068_spec_datas_d7.test.js\n+++ /dev/null\n"
        "@@ -1 +0,0 @@\n-  assert.match(spec, /D7/);\n"
    )
    planned = planned_removals(
        ["Dado a suíte, quando roda, então o arquivo tests/s068_spec_datas_d7.test.js não existe mais"]
    )
    assert planned == {"tests/s068_spec_datas_d7.test.js"}
    assert weakened_tests(diff, planned) == []
    assert [i.rule for i in weakened_tests(diff)] == ["test_deleted"]


def test_a_warning_already_told_is_not_asked_again_and_advisory_copies_never_are():
    from loompa.agents.worker import actionable_issues
    from loompa.hygiene import HygieneIssue

    state = StoryState(story_id="S-103", title="t")
    warn = HygieneIssue("tests/index_pwa.test.js", "assertions_removed", False, "3 removed")
    copy = HygieneIssue("tests/x.test.js", "copied_from_test", False, "repeats a test file")
    block = HygieneIssue("debug.txt", "debris_file", True, "leftover")
    assert actionable_issues(state, [warn, copy, block]) == [warn, block]
    assert actionable_issues(state, [warn, copy, block]) == [block]  # the next task


def test_a_criterion_passed_before_the_founders_change_is_not_failed_after_it(factory):  # noqa: F811
    """tamagotchi S-103 (13/10): PASS; the founder asked to delete three files; the next reading
    failed a criterion the deletion did not touch, and the story went back to development."""
    from loompa.agents.inspector import JUDGED_KEY

    ctx = make_ctx(factory)
    insp = InspectorAgent(ctx)
    state = StoryState(story_id="S-103", title="t")
    crit = "Dado o index.html, quando o código procura os elementos, então cada um é encontrado"
    insp._keep_verdicts(state, [{"text": crit, "pass": True}])
    assert state.extra[JUDGED_KEY]
    state.failure_history.append("Founder asked for changes: tirar package-lock.json")
    after = [{"text": crit, "pass": False, "reason": "nenhum teste verifica 'retorno-acoes'"}]
    insp._keep_verdicts(state, after)
    assert after[0]["pass"] is True and "retorno-acoes" in state.review_notes
    # outside a founder round the judge's word stands
    state.failure_history.append("Inspector found: x")
    again = [{"text": crit, "pass": False, "reason": "falta"}]
    insp._keep_verdicts(state, again)
    assert again[0]["pass"] is False


async def test_a_retry_judges_only_the_criteria_still_open(factory, tmp_path):  # noqa: F811
    """tamagotchi SF-008 (14/10): every fix round judged all 27 criteria again, and the judge
    took 20 minutes of the story. The ones met last time are context; the rest are judged."""
    from loompa.agents.inspector import JUDGED_KEY

    ctx = make_ctx(factory)
    insp = InspectorAgent(ctx)
    met, open_ = "CA1 — a saudação aparece", "CA26 — o campo tem borda e fundo"
    state = StoryState(story_id="SF-008", title="t", acceptance=[met, open_])
    state.extra[JUDGED_KEY] = [" ".join(met.split()).lower()]
    state.failure_history.append("[design] FAIL")
    asked: list[str] = []

    async def judge(system, user, **kw):
        asked.append(user)
        return {"criteria": [{"text": open_, "pass": True}], "findings": []}

    insp.ask_json = judge  # type: ignore[method-assign]
    ctx.worktrees.diff = lambda wt, max_chars=0: "+++ b/estilo.css\n+a\n"  # type: ignore[method-assign]
    out = await insp._judge(state, SimpleNamespace(path=tmp_path), "", "")
    criteria_part = asked[0].split("## Criteria the last review")[0]
    assert open_ in criteria_part and met not in criteria_part
    assert {c["text"] for c in out["criteria"] if c["pass"]} == {met, open_}


async def test_the_judge_sees_a_long_story_diff_whole(factory, tmp_path):  # noqa: F811
    """tamagotchi SF-030B (SP-027): a 122k-char diff over 27 files was cut to 60k, the story's
    own test file showed only its head, and 24 criteria failed for "the excerpt does not show"."""
    from loompa.worktrees.manager import fit_diff

    ctx = make_ctx(factory)
    insp = InspectorAgent(ctx)
    state = StoryState(story_id="SF-030B", title="t", acceptance=["CA32 — o saldo fica em zero"])
    files = [_diff(f"tests/outro_{n}.test.js", [], [f"const v{n}_{i} = {i};" for i in range(220)]) for n in range(25)]
    files.append(
        _diff(
            "tests/camada_retorno.test.js",
            [],
            [f"linha {n}" for n in range(1500)] + ["test('saldo zero depois de 36 horas')"],
            new_file=True,
        )
    )
    full = "".join(files)
    assert 100_000 < len(full) < 160_000
    asked: list[str] = []

    async def judge(system, user, **kw):
        asked.append(user)
        return {"criteria": [{"text": state.acceptance[0], "pass": True}], "findings": []}

    insp.ask_json = judge  # type: ignore[method-assign]
    ctx.worktrees.diff = lambda wt, max_chars=20000: fit_diff(full, max_chars)  # type: ignore[method-assign]
    await insp._judge(state, SimpleNamespace(path=tmp_path), "", "")
    assert "saldo zero depois de 36 horas" in asked[0] and "(arquivo cortado)" not in asked[0]
