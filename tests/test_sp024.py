"""SP-024 (tamagotchi) follow-up: what the live sprint showed, pinned."""

from __future__ import annotations

import json
from pathlib import Path

from loompa.design import DesignPaths
from loompa.design.approved import previous_round_reference


def _round(root: Path, story: str, n: int, html: str) -> None:
    folder = DesignPaths.of(root).round(story, n)
    (folder / "ficha").mkdir(parents=True)
    (folder / "ficha" / "main.html").write_text(html, encoding="utf-8")
    manifest = {"screens": [{"id": "ficha", "dir": "ficha", "title": "Ficha", "states": ["main"]}]}
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_a_new_design_round_starts_from_the_last_one(tmp_path: Path):
    for n, html in ((1, "<p>escuro</p>"), (2, "<p class='apagado'>silhueta clara</p>")):
        _round(tmp_path, "SX-004", n, html)
    assert previous_round_reference(tmp_path, "SX-004", 1) == ""
    brief = previous_round_reference(tmp_path, "SX-004", 3)
    assert "Round 2's screens" in brief and "silhueta clara" in brief
    assert "escuro" not in brief and "round-1" in brief  # earlier rounds only by folder


def test_the_founders_adjustment_outranks_a_criterion_it_contradicts():
    from loompa.agents.ux import SCREENS_SYSTEM

    assert "contradicts an acceptance criterion, draw what the founder asked" in SCREENS_SYSTEM
