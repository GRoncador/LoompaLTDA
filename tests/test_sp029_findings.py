"""SP-029 findings 147-151 (tamagotchi, 25/10)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from loompa.engine.design_gate import DESIGN_KEY
from loompa.engine.state import StoryState


@pytest.mark.asyncio
async def test_screens_approved_in_an_earlier_sprint_go_back_to_the_founder(
    tmp_path: Path, monkeypatch
):
    """Finding 147: SF-033's screens of three destinies outlived the founder's "two outcomes"."""
    from loompa.design import DesignPaths
    from loompa.engine import design_gate

    paths = DesignPaths.of(tmp_path)
    for folder in (paths.approved("SF-033"), paths.round("SF-033", 2)):
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text(json.dumps({"screens": []}))
    seen: list[str] = []
    ctx = SimpleNamespace(root=tmp_path, emit=lambda t, **k: seen.append(t))
    route = ["spec", "design", "design_review", "plan", "dev"]

    def story(**d) -> StoryState:
        return StoryState(story_id="SF-033", title="t", route=route, extra={DESIGN_KEY: d})

    monkeypatch.setattr(design_gate, "_sprint_id", lambda ctx: "SP-029")
    same = await design_gate.node_design(ctx, story(approved=2, approved_sprint="SP-029"))
    assert same.phase == "plan" and seen == ["design.kept"]  # the same sprint: kept (SF-008)
    old = await design_gate.node_design(ctx, story(approved=2, approved_sprint="SP-027"))
    d = old.extra[DESIGN_KEY]
    assert old.phase == "design_review" and seen[-1] == "design.reconfirm"
    assert d["round"] == 2 and d["reconfirm"] and "approved" not in d  # one click, no redraw
    legacy = await design_gate.node_design(ctx, story(approved=2))
    assert legacy.phase == "plan" and legacy.extra[DESIGN_KEY]["approved_sprint"] == "SP-029"


def test_founder_notes_are_numbered_and_the_later_one_wins():
    """Finding 150: an old approval note kept "three destinies" next to the correction."""
    from loompa.agents.base import founder_guidance, founder_notes_block
    from loompa.agents.revision import founder_guidance as revision_guidance

    state = StoryState(story_id="S-1", title="t")
    assert founder_notes_block(state) == ""
    state.note("Three destinies: star, escape, old age.")
    state.note("Only two outcomes, not three.")
    for block in (founder_notes_block(state), founder_guidance(state), revision_guidance(state)):
        assert "1. Three destinies" in block and "2. Only two outcomes" in block
        assert "the later one is the founder's correction and wins" in block


def test_a_spec_gap_reaches_the_founder_whole_or_cut_at_a_sentence():
    """Finding 149: 160 characters left the gaps as "o spec remeteu o…"."""
    from loompa.engine.graph import _readable

    short = "Falta dizer o que o visor mostra no fim."
    assert _readable(short) == short
    long = ("A cena depende do desfecho gravado no fim do jogo. " * 4) + "x" * 300
    out = _readable(long)
    assert out.endswith(".") and len(out) <= 320 and "…" not in out
    words = "palavra " * 80
    assert _readable(words).endswith("…") and len(_readable(words)) <= 320


@pytest.mark.asyncio
async def test_a_large_deviation_from_the_storys_own_screen_blocks_even_when_vision_advises(
    monkeypatch, tmp_path: Path
):
    """Finding 148: SF-033's first build kept the bars and shrank the art, and passed."""
    from loompa.design import check

    data = {"screens": []}
    seen = {"deviation": True, "workaround": False, "changes": ["bars", "heart", "phrase"]}

    async def run(inherited: bool, seen: dict = seen) -> check.DesignCheck:
        monkeypatch.setattr(
            check,
            "approved_manifest",
            lambda r, s: {**data, "inherited_from": "S-1"} if inherited else data,
        )
        f = {
            "state": "main",
            "route": "/",
            "screen": "fim",
            "title": "Fim",
            "desktop": tmp_path / "a.png",
            "mobile": tmp_path / "none.png",
            "setup": None,
        }
        (tmp_path / "a.png").write_bytes(b"x")
        monkeypatch.setattr(check, "screen_files", lambda folder, d: [f])
        monkeypatch.setattr(check, "design_route", lambda wt, r: False)

        class App:
            base = "http://x"

        class Served:
            async def __aenter__(self):
                return App()

            async def __aexit__(self, *a):
                return False

        monkeypatch.setattr(check, "served", lambda wt, cmd: Served())
        look = SimpleNamespace(shots={"desktop": tmp_path / "b.png"}, a11y=[], setup_missed=None)

        async def look_at(targets):
            return [look]

        monkeypatch.setattr(check, "look_at", look_at)
        monkeypatch.setattr(check, "difference", lambda a, b: 0.15)
        monkeypatch.setattr(check, "side_by_side", lambda a, b, out: out)
        monkeypatch.setattr(check, "_approved_look", lambda *a: None)
        monkeypatch.setattr(check, "load_tokens", lambda r: {})

        class UX:
            async def compare(self, *a):
                return seen

        state = StoryState(story_id="SF-033", title="t")
        return await check.check_design(
            tmp_path,
            tmp_path,
            state,
            "",
            smoke_cmd="serve",
            shots_dir=tmp_path,
            threshold=0.12,
            viewer=UX(),
            blocks=False,
        )

    own = await run(inherited=False)
    assert own.problems and not own.findings  # three named changes on its own screen: blocks
    inherited = await run(inherited=True)
    assert not inherited.problems and inherited.findings  # someone else's screen: advice
    # SF-051 (SP-035): the built page photographed in another state (a computer's first visit
    # for an Android screen) is the capture's doing: for the founder, never back to the Worker
    other = {**seen, "other_state": True, "changes": ["shows the first-visit panel"]}
    for blocks in (True, False):
        monkeypatch.setattr(check, "LARGE_CHANGES", 1 if blocks else 3)
        out = await run(inherited=False, seen=other)
        assert not out.problems
        assert "another state" in out.findings[0]["text"] and "first-visit" in out.findings[0]["text"]
