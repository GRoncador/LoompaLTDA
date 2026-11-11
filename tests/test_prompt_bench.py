"""The prompt bench (plan 14): prompts found in the code, cases from a real trace, checks in code,
and the A/B comparison with a blind judge — all on MockProvider, never the network."""

from __future__ import annotations

import json
from pathlib import Path

from loompa.agents.base import EXPLORE_HINT
from loompa.agents.deployer import SUMMARY_SYSTEM
from loompa.bench import cases, checks, registry
from loompa.bench.compare import Variant, compare, family, judge_spec, messages_for, pinned
from loompa.config import default_config
from loompa.llm.providers import Message, MockProvider, ToolCall
from loompa.llm.router import ModelRouter
from loompa.trace import Tracer


def test_every_agent_prompt_is_found_with_its_json_contract():
    table = registry.prompts()
    assert "deployer.SUMMARY_SYSTEM" in table and "worker.SYSTEM" in table
    assert table["deployer.SUMMARY_SYSTEM"].contract == {"summary": "str"}
    classify = registry.get("CLASSIFY_SYSTEM")  # a unique part of the name is enough
    assert classify.contract["complexity"] == "enum:SIMPLE|STANDARD|COMPLEX"
    assert classify.contract["screen"] == "bool"
    assert registry.get("product_owner.REVIEW_SYSTEM").contract["approved"] == "bool"


def test_a_recorded_prompt_is_recognised_after_a_rewrite_and_keeps_its_tail():
    old = SUMMARY_SYSTEM.format(language="pt-BR").replace("2-4 short sentences", "two sentences")
    key, score = registry.identify(old)
    assert key == "deployer.SUMMARY_SYSTEM" and score > 0.9
    spec = registry.get("product.SYSTEM")
    recorded = spec.render() + EXPLORE_HINT
    assert registry.tail_after(spec.render(), recorded).strip() == EXPLORE_HINT.strip()
    assert registry.identify("You are a pirate. Say arr.")[0] == ""


def test_the_worker_replay_keeps_its_constitution_and_outline():
    """The Worker appends the constitution and the repository outline before its story block; a
    replay that cut at the story dropped them (audit of 11/11)."""
    worker = registry.get("worker.SYSTEM")
    recorded = (
        worker.render()
        + "\n## Constitution (excerpt)\nrules\n\n## Repository outline\nsrc/\n\n## Story S-1 — x\n"
    )
    tail = registry.tail_after(worker.render(), recorded)
    assert tail.startswith("\n## Constitution (excerpt)") and "## Story S-1" in tail


def test_checks_catch_what_reached_the_founder_in_sp009():
    p = registry.get("master.SPRINT_REPORT_SYSTEM")
    nested = json.dumps({"summary": json.dumps({"summary": "O sprint entregou 4 histórias."})})
    got = checks.check(p, "one_shot", nested, [])
    assert got.json_ok and got.contract_ok and not got.founder_ok
    assert any(e.startswith("json_inside") for e in got.founder_errors)
    listing = json.dumps({"summary": "Tarefa 1: tarefa 1 concluído. Tarefa 2: ok."})
    assert "task_list:summary" in checks.check(p, "one_shot", listing, []).founder_errors
    english = json.dumps({"summary": "The sprint delivered the story and the tests were green."})
    assert "not_pt:summary" in checks.check(p, "one_shot", english, []).founder_errors
    good = json.dumps({"summary": "O sprint entregou as quatro histórias que tinha como meta."})
    assert checks.check(p, "one_shot", good, []).ok
    bad_enum = json.dumps(
        {"kind": "epic", "complexity": "SIMPLE", "markers": [], "screen": False, "reason": "x"}
    )
    assert checks.check(registry.get("CLASSIFY_SYSTEM"), "one_shot", bad_enum, []).contract_errors == [
        "enum:kind=epic"
    ]


async def _factory_with_trace(root: Path) -> None:
    """Two real calls through a traced router: a delivery summary and a tool loop's first call."""
    (root / ".loompa").mkdir(parents=True)

    def script(model, messages, tools):
        if tools:
            return [ToolCall(id="c1", name="read_file", arguments={"path": "src/a.js"})]
        return '{"summary": "O pet agora mostra a idade em dias."}'

    router = ModelRouter(
        pinned(default_config(), "mock:m"),
        providers={"mock": MockProvider("mock", script)},
        tracer=Tracer(root / ".loompa" / "traces"),
    )
    await router.complete(
        "deployer",
        [
            Message("system", SUMMARY_SYSTEM.format(language="pt-BR")),
            Message("user", "Story: idade\n\nWorker notes:\nT1: idade em dias"),
        ],
        story_id="S-001",
        json_mode=True,
        task="deployer.summary",
    )
    worker = registry.get("worker.SYSTEM").render() + "\n## Story S-001 — idade\n\n## Spec\nx"
    await router.complete(
        "worker",
        [Message("system", worker), Message("user", "# Task T1\n\n**do it**")],
        story_id="S-001",
        tools=[{"name": "read_file", "description": "", "parameters": {}}],
    )


async def test_cases_are_harvested_from_the_trace_and_saved_in_the_hub(tmp_path: Path):
    root = tmp_path / "fab"
    await _factory_with_trace(root)
    found = list(cases.harvest_factory(root, "fab"))
    by_prompt = {c.prompt: c for c in found}
    summary = by_prompt["deployer.SUMMARY_SYSTEM"]
    assert summary.mode == "one_shot" and summary.task == "deployer.summary"
    assert summary.response.startswith('{"summary"') and summary.role == "deployer"
    first = by_prompt["worker.SYSTEM"]
    assert first.mode == "first" and first.tools == ["read_file"]
    assert first.tool_calls[0]["name"] == "read_file"
    # the Worker's story block survives a replay with another prompt text
    replayed = messages_for(registry.get("worker.SYSTEM"), first, "NEW PROMPT {language}")
    assert replayed[0].content.startswith("NEW PROMPT pt-BR") and "## Story S-001" in (
        replayed[0].content
    )
    home = tmp_path / "hub"
    assert cases.save(found, "fab", home) == {"deployer.SUMMARY_SYSTEM": 1, "worker.SYSTEM": 1}
    assert [c.id for c in cases.load("deployer.SUMMARY_SYSTEM", home=home)] == [summary.id]


def test_sampling_spreads_over_stories_and_drops_repeated_inputs():
    def case(story: str, user: str, at: str) -> cases.Case:
        msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": user}]
        return cases.Case(
            id=f"f:{story}:{at}", factory="f", story=story, prompt="p", similarity=1.0,
            mode="one_shot", language="pt-BR", messages=msgs, at=at,
        )  # fmt: skip

    pool = [case("S-1", f"u{i}", f"2026-10-0{i}") for i in range(1, 6)]
    pool += [case("S-2", "v", "2026-10-01"), case("S-2", "v", "2026-10-02")]  # a retry
    picked = cases.sample(pool, per_prompt=3)
    assert len(picked) == 3 and {c.story for c in picked} == {"S-1", "S-2"}
    assert len(cases.sample(pool, per_prompt=10)) == 6


def test_the_judge_comes_from_a_maker_that_made_neither_variant():
    cfg = default_config()
    assert family("openrouter", "xiaomi/mimo-v2.6-flash") == family("xiaomi", "mimo-v2.6-pro")
    tier1 = cfg.models.tiers.get("tier1", [])
    if len(tier1) > 1:
        first = tier1[0]
        spec = judge_spec(cfg, [f"{first.provider}:{first.model}"])
        assert family(*parse(spec)) != family(first.provider, first.model)


def parse(spec: str) -> tuple[str, str]:
    provider, _, model = spec.partition(":")
    return provider, model


async def test_compare_replays_both_variants_and_the_blind_judge_picks(tmp_path: Path):
    root = tmp_path / "fab"
    await _factory_with_trace(root)
    picked = [c for c in cases.harvest_factory(root, "fab") if c.mode == "one_shot"]
    seen_systems: list[str] = []

    def script(model, messages, tools):
        system = messages[0].content
        if system.startswith("You are the reviewer of a prompt bench"):
            user = messages[-1].content
            first = user.split("## Answer 1", 1)[1].split("## Answer 2", 1)[0]
            better = "1" if "tela" in first else "2"  # the candidate's answer mentions the screen
            return json.dumps({"better": better, "score_1": 4, "score_2": 2, "reason": "r"})
        seen_systems.append(system)
        if system.startswith("CANDIDATE"):
            return '{"summary": "A idade do pet aparece na tela em dias."}'
        return '{"summary": "Feito."}'

    mock = MockProvider("mock", script)
    cfg = pinned(default_config(), "mock:m")
    report = await compare(
        cfg,
        {},
        registry.get("deployer.SUMMARY_SYSTEM"),
        picked,
        Variant("A"),
        Variant("B", 'CANDIDATE {language}\nRespond with JSON only: {{"summary": str}}'),
        judge_model="mock:judge",
        providers={"mock": mock},
    )
    summary = report.summary()
    assert summary["B"]["judge_wins"] == 1 and summary["A"]["judge_wins"] == 0
    assert summary["A"]["json_ok"] == summary["B"]["json_ok"] == 100.0
    assert any(s.startswith("<!-- role:deployer -->") for s in seen_systems)
    assert any(s.startswith("CANDIDATE pt-BR") for s in seen_systems)
    assert report.cases[0]["decision"] == {}  # a summary carries no decision field


async def test_a_judge_that_always_picks_the_first_answer_counts_as_a_tie(tmp_path: Path):
    """Position bias (Zheng et al. 2023): the judge reads each pair in both orders, and a winner
    that changes with the order is no winner."""
    root = tmp_path / "fab"
    await _factory_with_trace(root)
    picked = [c for c in cases.harvest_factory(root, "fab") if c.mode == "one_shot"]

    def script(model, messages, tools):
        if messages[0].content.startswith("You are the reviewer of a prompt bench"):
            return json.dumps({"better": "1", "score_1": 5, "score_2": 1, "reason": "first"})
        return '{"summary": "Feito."}'

    mock = MockProvider("mock", script)
    report = await compare(
        pinned(default_config(), "mock:m"),
        {},
        registry.get("deployer.SUMMARY_SYSTEM"),
        picked,
        Variant("A"),
        Variant("B", 'B {language}\nRespond with JSON only: {{"summary": str}}'),
        judge_model="mock:judge",
        providers={"mock": mock},
    )
    summary = report.summary()
    assert summary["A"]["judge_wins"] == summary["B"]["judge_wins"] == 0
    assert summary["A"]["judge_ties"] == summary["A"]["judge_flips"] == len(picked)
    assert summary["A"]["judge_score"] == summary["B"]["judge_score"] == 3.0


async def test_an_empty_answer_is_a_failed_call_and_never_judged(tmp_path: Path):
    root = tmp_path / "fab"
    await _factory_with_trace(root)
    picked = [c for c in cases.harvest_factory(root, "fab") if c.mode == "one_shot"]

    def script(model, messages, tools):
        if messages[0].content.startswith("You are the reviewer of a prompt bench"):
            return json.dumps({"better": "1", "score_1": 5, "score_2": 1, "reason": "r"})
        return "" if messages[0].content.startswith("EMPTY") else '{"summary": "Feito."}'

    report = await compare(
        pinned(default_config(), "mock:m"),
        {},
        registry.get("deployer.SUMMARY_SYSTEM"),
        picked,
        Variant("A"),
        Variant("B", 'EMPTY {language}\nRespond with JSON only: {{"summary": str}}'),
        judge_model="mock:judge",
        providers={"mock": MockProvider("mock", script)},
    )
    summary = report.summary()
    assert summary["B"]["errors"] == len(picked) and summary["A"]["errors"] == 0
    assert all(v.winner == "error" for v in report.verdicts)


def test_a_null_text_or_list_is_empty_not_a_broken_contract():
    from loompa.bench.checks import contract_errors

    contract = {"irreversible": "bool", "question": "str", "options": "list"}
    assert (
        contract_errors({"irreversible": False, "question": None, "options": None}, contract) == []
    )
    assert contract_errors({"irreversible": None, "question": "", "options": []}, contract) == [
        "type:irreversible"
    ]


async def test_variant_b_can_read_its_own_version_of_the_cases(tmp_path: Path):
    """What the code puts in the message (a context block) is compared on the same prompt."""
    import dataclasses

    root = tmp_path / "fab"
    await _factory_with_trace(root)
    picked = [c for c in cases.harvest_factory(root, "fab") if c.mode == "one_shot"]
    rewritten = {}
    for c in picked:
        msgs = [dict(m) for m in c.messages]
        msgs[1]["content"] = "GLOSSARY " + str(msgs[1]["content"])
        rewritten[c.id] = dataclasses.replace(c, messages=msgs)

    def script(model, messages, tools):
        if messages[0].content.startswith("You are the reviewer of a prompt bench"):
            return json.dumps({"better": "tie", "score_1": 3, "score_2": 3, "reason": "r"})
        return json.dumps({"summary": "com" if "GLOSSARY" in messages[-1].content else "sem"})

    report = await compare(
        pinned(default_config(), "mock:m"),
        {},
        registry.get("deployer.SUMMARY_SYSTEM"),
        picked,
        Variant("A"),
        Variant("B", cases=rewritten),
        judge_model="mock:judge",
        providers={"mock": MockProvider("mock", script)},
    )
    texts = {r.variant: r.text for r in report.runs}
    assert "sem" in texts["A"] and "com" in texts["B"]


async def test_an_answer_already_paid_is_read_back_and_a_fresh_round_pays_again(tmp_path: Path):
    """Lever 2 of the prompt audit (11/11): the text approved in one comparison is the A of the
    next, and its answers are not bought twice; a confirmation round runs everything."""
    root = tmp_path / "fab"
    await _factory_with_trace(root)
    picked = [c for c in cases.harvest_factory(root, "fab") if c.mode == "one_shot"]
    calls: list[str] = []

    def script(model, messages, tools):
        calls.append(messages[0].content[:10])
        return '{"summary": "Feito."}'

    answers = tmp_path / "answers"

    async def run(fresh: bool):
        return await compare(
            pinned(default_config(), "mock:m"),
            {},
            registry.get("deployer.SUMMARY_SYSTEM"),
            picked,
            Variant("A", model="mock:m"),
            Variant("B", 'B {language}\nRespond with JSON only: {{"summary": str}}', "mock:m"),
            use_judge=False,
            answers=None if fresh else answers,
            providers={"mock": MockProvider("mock", script)},
        )

    first = await run(fresh=False)
    assert len(calls) == 2 and not any(r.reused for r in first.runs)
    again = await run(fresh=False)
    assert len(calls) == 2 and all(r.reused for r in again.runs)
    assert again.summary()["A"]["reused"] == 1 and again.runs[0].checked["json_ok"]
    assert again.summary()["A"]["allowance_usd"] == 0  # paid in the first comparison
    await run(fresh=True)
    assert len(calls) == 4


async def test_the_judge_reads_only_the_cases_whose_decision_changed(tmp_path: Path):
    """Lever 3: on a prompt that decides, equal decisions are not judged; a split is."""
    import dataclasses

    base = registry.get("product_owner.REVIEW_SYSTEM")
    msgs = [{"role": "system", "content": base.render()}, {"role": "user", "content": "spec"}]
    picked = [
        cases.Case(
            id=f"f:S-00{i}:x",
            factory="f",
            story=f"S-00{i}",
            prompt=base.key,
            similarity=1.0,
            mode="one_shot",
            language="pt-BR",
            messages=msgs,
        )
        for i in (1, 2)
    ]
    picked[1] = dataclasses.replace(
        picked[1], messages=[msgs[0], {"role": "user", "content": "SPLIT"}]
    )
    judged: list[str] = []

    def script(model, messages, tools):
        system = messages[0].content
        if system.startswith("You are the reviewer of a prompt bench"):
            judged.append(messages[-1].content)
            return json.dumps({"better": "1", "score_1": 4, "score_2": 3, "reason": "r"})
        approve = not (system.startswith("B ") and "SPLIT" in messages[-1].content)
        return json.dumps({"approved": approve, "issues": []})

    report = await compare(
        pinned(default_config(), "mock:m"),
        {},
        base,
        picked,
        Variant("A"),
        Variant("B", "B " + base.template),
        judge_model="mock:judge",
        judge_changed=True,
        providers={"mock": MockProvider("mock", script)},
    )
    winners = {v.case_id: v.winner for v in report.verdicts}
    assert winners["f:S-001:x"] == "same" and winners["f:S-002:x"] != "same"
    assert len(judged) == 2  # the split case, read in both orders
    paired = report.paired()
    assert paired["same_decision"] == 1 and paired["decisions_agree"] == {"same": 1, "of": 2}


def test_hard_cases_come_first_and_each_prompt_wording_is_measured_apart():
    """Fase 21.2 and 21.3: the bench measures a prompt where it fails, and a change of wording is
    seen beside the one before it."""
    def case(story: str, at: str, version: str, outcome: dict, cost: float = 0.01) -> cases.Case:
        msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": f"{story}{at}"}]
        return cases.Case(
            id=f"f:{story}:{at}", factory="f", story=story, prompt="p", similarity=1.0,
            mode="one_shot", language="pt-BR", messages=msgs, at=at, version=version,
            outcome=outcome, cost_usd=cost,
        )  # fmt: skip

    good = {"stage": "DONE", "merged": True}
    bad = {"stage": "DONE", "merged": True, "qa_verdict": "FAIL"}
    pool = [case("S-1", "2026-10-09", "v1", good), case("S-2", "2026-10-01", "v1", bad),
            case("S-3", "2026-10-20", "v2", good), case("S-4", "2026-10-21", "v2", good)]
    assert cases.sample(pool, per_prompt=1)[0].story == "S-2"  # the hard one, though oldest
    rows = cases.versions(pool)
    assert [r["version"] for r in rows] == ["v1", "v2"]
    assert rows[0]["hard_share"] == 0.5 and rows[1]["hard_share"] == 0.0 and rows[1]["calls"] == 2
