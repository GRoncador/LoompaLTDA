"""No silent cut (founder, 09/11): every cut is marked and the whole text readable on request."""

from __future__ import annotations

from loompa import cuts
from loompa.agents.toolbox import Toolbox
from loompa.factory import Factory
from loompa.llm import ToolCall
from test_speed import factory  # noqa: F401
from test_tools import make_ctx, scripted_loop


def _doc(out: str) -> str:
    return out.split('read_document("')[1].split('"')[0]


def test_a_text_that_fits_comes_back_as_it_is():
    assert cuts.cut("curto", 100) == "curto"
    assert not cuts.cited(cuts.cut("curto", 100))


def test_a_cut_is_at_a_line_marked_and_the_whole_text_is_kept():
    text = "\n".join(f"linha {i}: " + "x" * 40 for i in range(200))
    out = cuts.cut(text, 2000, what="the checklist")
    kept = out.rsplit("\n", 1)[0]
    assert text.startswith(kept) and kept.endswith("x")  # whole lines only
    assert "more characters of the checklist cut here" in out and cuts.cited(out)
    assert cuts.whole(_doc(out)) == text
    tail = cuts.cut(text, 2000, tail=True)
    assert tail.startswith("[… the first") and text.endswith(tail.split("\n", 1)[1])


def test_read_document_pages_a_long_text_and_says_where_to_go_on():
    text = "\n".join("y" * 99 for _ in range(1000))  # 100k characters
    doc = cuts.keep(text)
    first = cuts.read(doc)
    assert first.startswith(f"[{doc}: characters 0-") and f'read_document("{doc}", start=' in first
    nxt = int(first.rsplit("start=", 1)[1].rstrip(")]"))
    second = cuts.read(doc, nxt)
    assert second.startswith(f"[{doc}: characters {nxt:,}-")
    assert cuts.read("cut-000000000000").startswith("error: no document")
    assert cuts.read("../../etc/passwd").startswith("error:")  # only ids, never paths


def test_the_kept_text_survives_the_process(tmp_path, monkeypatch):
    monkeypatch.setenv("LOOMPA_HOME", str(tmp_path))
    doc = cuts.keep("o texto inteiro, guardado no hub")
    cuts._MEMO.clear()
    assert cuts.whole(doc) == "o texto inteiro, guardado no hub"


async def test_every_toolbox_reads_a_cut_text_whole(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory)
    doc = cuts.keep("conteúdo completo")
    for role in ("worker", "analyst", "inspector", "wonka", "deployer"):
        box = Toolbox.for_role(ctx, role)
        assert "read_document" in {t["name"] for t in box.spec()}, role
        res = await box.call("read_document", {"id": doc})
        assert res.ok and "conteúdo completo" in res.output
    await ctx.aclose()


async def test_a_one_shot_call_with_a_cut_brief_may_read_the_whole_text_first(factory: Factory):  # noqa: F811
    from loompa.agents.base import LoompaAgent

    class Reviewer(LoompaAgent):
        role, display = "product_owner", "Product Owner Loompa"

    text = "## Relatório\n" + "conteúdo\n" * 3000 + "O FIM IMPORTANTE"
    brief = "Review this.\n" + cuts.cut(text, 2000)
    doc = _doc(brief)
    script, seen = scripted_loop(
        [[ToolCall("r1", "read_document", {"id": doc, "start": 20_000})], '{"ok": true}']
    )
    ctx = make_ctx(factory, script)
    agent = Reviewer(ctx)
    assert await agent.ask_json("You review reports. Respond with JSON only.", brief) == {"ok": True}
    assert any("O FIM IMPORTANTE" in m.content for m in seen[-1] if m.role == "tool")
    assert "read it with `read_document`" in seen[0][0].content
    # a brief with no cut stays a plain one-shot call
    script2, seen2 = scripted_loop(['{"ok": 1}'])
    agent2 = Reviewer(make_ctx(factory, script2))
    assert await agent2.ask_json("You review. Respond with JSON only.", "short brief") == {"ok": 1}
    assert "read_document" not in seen2[0][0].content
    await ctx.aclose()


def test_a_tool_result_past_the_loop_limit_is_marked_and_kept():
    from loompa.agents.base import result_limit

    out = cuts.cut("z\n" * 20_000, result_limit("branch_diff"), what="the branch_diff result")
    assert "of the branch_diff result cut here" in out and cuts.cited(out)


def test_no_text_built_for_a_model_is_cut_silently():
    """Founder, 09/11: no cut in Loompa is silent. A slice of 200 characters or more inside an
    f-string, where the agents, the engine, the tools and the meetings build what a model
    reads, must go through `loompa.cuts` (marked, whole text readable). Short slices (ids,
    dates, a 120-character title) and the cuts' own module are not documents."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "src" / "loompa"
    places = [
        *(root / "agents").glob("*.py"),
        *(root / "engine").glob("*.py"),
        *(root / "aci").glob("*.py"),
        *(root / n for n in ("conversations.py", "origin.py", "dependencies.py",
                             "delivery_report.py", "instructions.py", "company.py")),
    ]
    slice_ = re.compile(r"\{[^{}]*\[-?[0-9_]{3,}:?[0-9_]*\][^{}]*\}")
    found = []
    for path in places:
        if path.name == "dryrun.py":  # the dry-run's scripted answers, not a model's input
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for m in slice_.finditer(line):
                size = int(re.search(r"[0-9_]{3,}", m.group(0)).group(0).replace("_", ""))
                if size >= 200 and "cuts." not in m.group(0):
                    found.append(f"{path.relative_to(root)}:{n}: {m.group(0)}")
    assert not found, "silent cuts: " + "; ".join(found)


async def test_the_artifact_a_review_is_about_is_never_cut(factory: Factory):  # noqa: F811
    """Founder, 09/11 (ADR-0086, addendum): a spec, plan, report or document under review comes
    whole: a reviewer that read part of it approves what it did not see."""
    import json

    from loompa.agents.compliance import ComplianceAgent
    from loompa.agents.product_owner import ProductOwnerAgent
    from loompa.engine.state import StoryState
    from loompa.speckit import story_dir

    seen: list[str] = []

    def script(model, messages, tools):  # noqa: ANN001
        seen.append(messages[1].content)
        return json.dumps({"approved": True, "ok": True, "missing": [], "unsupported": [],
                           "request_gaps": [], "notes": "", "issues": []})

    ctx = make_ctx(factory, script)
    state = StoryState(story_id="S-1", title="t", acceptance=["Dado A, quando B, então C."])
    paths = story_dir(factory.root, "S-1")
    paths.root.mkdir(parents=True, exist_ok=True)
    tail = "FIM DO ARTEFATO"
    long = "# Doc\n\n" + "".join(f"## Seção {i}\n" + "linha\n" * 600 for i in range(14)) + tail
    assert len(long) > 50_000
    for name in ("spec", "plan", "tasks", "research"):
        getattr(paths, name).write_text(long, encoding="utf-8")
    po = ProductOwnerAgent(ctx)
    await po.review_spec(state)
    await po.review_plan(state, [])
    await ComplianceAgent(ctx).review_spec(state)
    for brief in seen:
        assert tail in brief and long in brief, brief[:200]
        assert "cut here" not in brief.split("## ")[0]
    await ctx.aclose()
