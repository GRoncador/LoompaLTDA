"""SP-025 tamagotchi (20/10): defects seen while following the sprint as founder."""

from __future__ import annotations

from loompa.worktrees.manager import fit_diff


def _file(name: str, lines: int) -> str:
    body = "".join(f"+linha {n} de {name}\n" for n in range(lines))
    return f"diff --git a/{name} b/{name}\n--- a/{name}\n+++ b/{name}\n{body}"


def test_a_long_diff_keeps_the_head_of_every_file():
    """S-080: the judge's diff was cut at 16,000 chars and the tests at the end never reached it."""
    text = _file("src/casca.js", 30) + _file("tests/longo.test.js", 2000) + _file("src/b.js", 30)
    out = fit_diff(text, 8000)
    assert len(out) < 8200
    for name in ("src/casca.js", "tests/longo.test.js", "src/b.js"):
        assert f"+++ b/{name}" in out
    assert "linha 29 de src/b.js" in out  # a small file stays whole
    assert "… (arquivo cortado)" in out


def test_a_short_diff_is_unchanged():
    text = _file("a.js", 3)
    assert fit_diff(text, 8000) == text
