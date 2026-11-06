"""Plan 27.3.8 (B7): the base runs once at the opening and the founder decides; no card
without his answer."""

from pathlib import Path

from loompa import baseline
from loompa.comms import FounderAnswer
from loompa.factory import Factory, bootstrap_factory
from test_engine import make_ctx


def _factory(root: Path, hub, test: str) -> Factory:
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "tests" / "test_x.py").write_text(test)
    bootstrap_factory(root, name="Base", store=hub, force_mode="brownfield")
    f = Factory.open(root)
    f.config.quality.test_command = "python -m pytest -q -p no:cacheprovider"
    f.config.quality.lint_command = ""
    f.save()
    return f


async def test_a_red_base_is_told_and_a_card_comes_only_with_the_founders_ok(tmp_path, hub):
    ctx = make_ctx(_factory(tmp_path / "red", hub, "def test_x():\n    assert 1 == 2\n"))
    result = await baseline.run_baseline(ctx)
    assert result["test"]["ok"] is False and baseline.green(result) is False
    notes = [m for m in ctx.store.list_messages(ctx.slug) if m.technical_ref == baseline.REF]
    assert len(notes) == 1 and notes[0].title == "A base do produto já está com falhas"
    assert not notes[0].executive_audit()
    assert not ctx.store.list_stories(ctx.slug)  # no card yet
    assert baseline.on_answer(ctx, notes[0], FounderAnswer(option_key="keep")) is None
    assert not ctx.store.list_stories(ctx.slug)
    story = await baseline.on_answer(ctx, notes[0], FounderAnswer(option_key="fix"))
    row = ctx.store.get_story(story)
    assert row and "assert 1 == 2" in row["description"]  # the evidence goes with the card
    ctx.close()


async def test_a_green_base_and_the_founders_own_command(tmp_path, hub):
    ctx = make_ctx(_factory(tmp_path / "green", hub, "def test_x():\n    assert True\n"))
    result = await baseline.run_baseline(ctx)
    assert baseline.green(result) is True
    note = baseline.note(ctx, result)
    assert note.title == "A base do produto está verde" and not note.executive_audit()
    baseline.on_answer(ctx, note, FounderAnswer(option_key="change", text="make test"))
    assert ctx.config.quality.test_command == "make test"
    ctx.close()


async def test_no_tests_is_said_plainly(tmp_path, hub):
    root = tmp_path / "none"
    root.mkdir()
    (root / "app.py").write_text("print(1)\n")
    bootstrap_factory(root, name="Nada", store=hub, force_mode="brownfield")
    ctx = make_ctx(Factory.open(root))
    ctx.config.quality.test_command = ""
    result = await baseline.run_baseline(ctx, notify=False)
    assert result["test"] is None and baseline.green(result) is None
    assert baseline.note(ctx, result).title == "O produto ainda não tem testes"
    ctx.close()
