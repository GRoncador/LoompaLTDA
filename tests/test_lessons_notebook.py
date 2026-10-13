"""The lessons notebook (plan 20.15 to 20.17, ADR-0057): short evidenced rules with counters, two
ways out, a proposal to the constitution after repeats, and the sprint close's curation. No network."""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

from loompa.agents import KaizenAgent
from loompa.comms import FounderAnswer, FounderMessage, MessageKind
from loompa.engine import StoryState
from loompa.factory import Factory
from loompa.lessons import (
    LESSON_CAP,
    PROMOTE_REF,
    UNUSED_CLOSES,
    Notebook,
    touch_precedents,
)
from test_engine import factory, make_ctx  # noqa: F401
from test_kaizen_lanes import lanes

RULE = "Antes de criar um helper, procure o que já existe com find_symbol e reaproveite."
EVID = ["S-001"]


def new_lesson(ctx, text: str = RULE, scope=("src/loompa/lessons.py",)) -> str:
    lid = Notebook(ctx).add(text=text, evidence=EVID, scope=list(scope))
    assert lid, "a lesson with evidence and a size in range is accepted"
    return lid


async def test_a_lesson_needs_evidence_and_a_size_in_range(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    nb = Notebook(ctx)
    assert nb.add(text=RULE, evidence=[]) is None
    assert nb.add(text="curta", evidence=EVID) is None
    assert nb.add(text=RULE * 10, evidence=EVID) is not None  # long text is cut, not refused
    assert len(nb.active()[0]["text"]) <= 260
    await ctx.aclose()


async def test_a_lesson_the_notebook_already_holds_is_refused(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    new_lesson(ctx)
    assert Notebook(ctx).add(text=RULE + " Sempre.", evidence=EVID) is None
    assert len(Notebook(ctx).active()) == 1
    await ctx.aclose()


async def test_scope_keeps_only_paths_that_exist(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    lid = Notebook(ctx).add(
        text=RULE, evidence=EVID, scope=["app/calc.py", "nao/existe.py", "../fora", "app/"]
    )
    row = Notebook(ctx).get(lid)
    assert row["scope"] == ["app/calc.py", "app"]  # a folder without its trailing slash
    assert row["scope_hash"]
    await ctx.aclose()


async def test_a_lesson_leaves_when_the_code_it_names_changes(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    lid = new_lesson(ctx, scope=("app/calc.py",))
    nb = Notebook(ctx)
    assert nb.sweep() == []
    (Path(ctx.root) / "app" / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    assert nb.sweep() == [lid]
    assert nb.get(lid)["status"] == "retired" and "mudou" in nb.get(lid)["retired_reason"]
    await ctx.aclose()


async def test_a_lesson_nobody_uses_leaves_after_some_closes(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    lid = new_lesson(ctx, scope=())
    nb = Notebook(ctx)
    for _ in range(UNUSED_CLOSES - 1):
        assert nb.sweep() == []
    assert nb.sweep() == [lid]
    await ctx.aclose()


async def test_a_use_resets_the_count_of_closes(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    lid = new_lesson(ctx, scope=())
    nb = Notebook(ctx)
    for _ in range(UNUSED_CLOSES - 1):
        nb.sweep()
    nb.touch(lid)
    for _ in range(UNUSED_CLOSES - 1):
        assert nb.sweep() == []  # the use of this close counts; the next ones start again
    assert nb.get(lid)["status"] == "active"
    await ctx.aclose()


async def test_the_prompts_that_get_a_lesson_count_it(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    lid = new_lesson(ctx, scope=())
    hit = SimpleNamespace(chunk=SimpleNamespace(doc_id=f"lesson/{lid}"))
    other = SimpleNamespace(chunk=SimpleNamespace(doc_id="adr/0001.md"))
    touch_precedents(ctx, [hit, hit, other])
    assert Notebook(ctx).get(lid)["used"] == 1  # once per prompt, however many chunks it got
    await ctx.aclose()


async def test_a_retired_lesson_is_no_longer_in_memory(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    lid = new_lesson(ctx, scope=())
    assert Notebook(ctx).retire(lid, "teste")
    assert not Notebook(ctx).retire(lid, "de novo")  # already gone
    found = ctx.memory.search(RULE, kinds=("learning",))
    assert all(h.chunk.doc_id != f"lesson/{lid}" for h in found)
    await ctx.aclose()


async def test_the_cap_retires_the_least_used_lesson(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    nb = Notebook(ctx)
    first = nb.add(text="Regra número zero sobre a primeira coisa.", evidence=EVID)
    for n in range(1, LESSON_CAP):
        words = " ".join(f"termo{n}x{k}" for k in range(6))  # no two lessons share their words
        nb.add(text=f"Lição {n}: {words}.", evidence=EVID)
    assert len(nb.active()) == LESSON_CAP
    for row in nb.active()[1:]:
        nb.touch(row["id"])  # everyone but the first is used
    nb.add(text="Uma regra nova que não se parece com nenhuma outra aqui.", evidence=EVID)
    assert nb.get(first)["status"] == "retired" and "cheio" in nb.get(first)["retired_reason"]
    await ctx.aclose()


async def test_the_third_sprint_repeat_proposes_the_constitution(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    lid = new_lesson(ctx, scope=())
    nb = Notebook(ctx)
    for sprint in ("S-001", "S-001", "S-002", "S-003"):
        nb.repeat(lid, sprint)  # the same sprint counts once
    assert nb.get(lid)["repeat_sprints"] == ["S-001", "S-002", "S-003"]
    [msg] = [
        m for m in ctx.store.list_messages(ctx.slug) if (m.technical_ref or "") == PROMOTE_REF + lid
    ]
    assert [o.key for o in msg.options][0] == "promote"
    assert msg.executive_audit() == []  # the founder reads plain words
    await ctx.aclose()


async def test_the_founder_promotes_or_drops_a_proposed_lesson(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    lid = new_lesson(ctx, scope=())
    nb = Notebook(ctx)
    for sprint in ("S-001", "S-002", "S-003"):
        nb.repeat(lid, sprint)
    msg = next(m for m in ctx.store.list_messages(ctx.slug) if m.technical_ref == PROMOTE_REF + lid)

    assert nb.on_answer(msg, FounderAnswer(option_key="promote")) is True
    assert nb.get(lid)["promoted"] == 1
    assert "Antes de criar um helper" in Path(ctx.factory.paths.constitution).read_text(
        encoding="utf-8"
    )

    other = new_lesson(ctx, text="Nunca gravar caminhos da máquina no repositório.", scope=())
    for sprint in ("S-001", "S-002", "S-003"):
        nb.repeat(other, sprint)
    drop = next(
        m for m in ctx.store.list_messages(ctx.slug) if m.technical_ref == PROMOTE_REF + other
    )
    nb.on_answer(drop, FounderAnswer(option_key="drop"))
    assert nb.get(other)["status"] == "retired"
    await ctx.aclose()


async def test_an_answer_that_is_not_a_lesson_is_left_to_others(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    msg = FounderMessage(
        factory=ctx.slug,
        kind=MessageKind.DECISION,
        sender="x",
        title="y",
        context="z",
        technical_ref="other",
    )
    assert Notebook(ctx).on_answer(msg, FounderAnswer(option_key="promote")) is False
    await ctx.aclose()


async def test_the_close_curates_the_notebook_with_evidence_from_the_batch(factory: Factory):  # noqa: F811
    seen: dict = {}

    def judge(messages):
        seen["facts"] = messages[-1].content
        ids = re.findall(r"^- (B\d+) ", messages[-1].content, re.M)
        return {
            "verdicts": [{"key": k, "decision": "not_worth", "reason": "pequeno"} for k in ids],
            "lessons": [
                {
                    "op": "add",
                    "text": "Sempre ler o código antes de citar um nome de função.",
                    "evidence": ["S-010"],
                    "scope": ["app/calc.py"],
                },
                {
                    "op": "add",
                    "text": "Regra sem prova nenhuma neste lote de achados.",
                    "evidence": ["S-999"],
                    "scope": [],
                },  # no proof from the batch: refused
            ],
        }

    script = lanes(batch=judge)
    ctx = make_ctx(factory, script)
    await KaizenAgent(ctx).capture(
        StoryState(story_id="S-010", title="x"),
        items=[{"kind": "tech_debt", "title": "Módulo duplicado", "detail": "x"}],
    )

    result = await KaizenAgent(ctx).close_batch("S-020")

    assert result == {"not_worth": 1}
    active = Notebook(ctx).active()
    assert [r["text"] for r in active] == ["Sempre ler o código antes de citar um nome de função."]
    exported = Path(ctx.factory.paths.loompa / "lessons.md").read_text(encoding="utf-8")
    assert "Caderno de lições" in exported and "Sempre ler o código" in exported
    assert "(none yet)" in seen["facts"]  # the first close saw an empty notebook
    await ctx.aclose()


async def test_the_judge_edits_merges_and_retires_what_is_held(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    nb = Notebook(ctx)
    a = nb.add(text="Regra a sobre a primeira coisa do projeto.", evidence=["S-001"])
    b = nb.add(text="Regra b sobre uma segunda coisa diferente.", evidence=["S-002"])
    c = nb.add(text="Regra c sobre uma terceira coisa distinta.", evidence=["S-003"])

    def judge(messages):
        return {
            "verdicts": [],
            "lessons": [
                {"op": "edit", "id": a, "text": "Regra a reescrita com outras palavras agora."},
                {"op": "merge", "ids": [b, c], "text": "Regra junta de b e c, uma só."},
                {"op": "retire", "id": "L-404", "reason": "não existe"},
            ],
        }

    ctx2 = make_ctx(factory, lanes(batch=judge))
    await KaizenAgent(ctx2).capture(
        StoryState(story_id="S-010", title="x"),
        items=[{"kind": "tech_debt", "title": "Algo a registrar", "detail": "x"}],
    )
    await KaizenAgent(ctx2).close_batch("S-020")

    nb2 = Notebook(ctx2)
    assert nb2.get(a)["text"].startswith("Regra a reescrita")
    assert nb2.get(b)["text"] == "Regra junta de b e c, uma só."
    assert nb2.get(c)["status"] == "retired"
    assert nb2.get(b)["evidence"] == ["S-002", "S-003"]
    await ctx.aclose()
    await ctx2.aclose()


async def test_a_judge_that_is_down_still_sweeps_the_notebook(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes(batch=RuntimeError("fora do ar")))
    lid = new_lesson(ctx, scope=())
    for _ in range(UNUSED_CLOSES):
        await KaizenAgent(ctx).close_batch("S-001")
    assert Notebook(ctx).get(lid)["status"] == "retired"
    await ctx.aclose()
