"""The code-quality bar is one text in three places: the Worker's prompt, the Inspector's rubric and
the constitution (plan 20.1, ADR-0056). A rule that reaches only the reviewer is news to the author."""

from __future__ import annotations

from loompa.agents.inspector import JUDGE_SYSTEM
from loompa.agents.worker import SYSTEM
from loompa.quality import (
    CODE_QUALITY_HEADING,
    CODE_QUALITY_PROMPT,
    CODE_QUALITY_REVIEW,
    CODE_QUALITY_RULES,
    ensure_quality_section,
    quality_section,
)

LESSONS = (
    "## 7. Lições incorporadas (Loop Kaizen)\n_(o Architect Loompa acrescenta aqui cada lição)_\n"
)
CONSTITUTION = (
    f"# Constitution — x\n\n## 6. Regras invioláveis\n- nada\n\n{LESSONS}- lição antiga\n"
)


def test_worker_and_inspector_quote_the_same_rules():
    for rule in CODE_QUALITY_RULES:
        assert rule in SYSTEM
        assert rule in JUDGE_SYSTEM
    assert CODE_QUALITY_PROMPT in SYSTEM
    # the reviewer reads the same rules as a bar, not the note to the author (audit of 11/11)
    assert CODE_QUALITY_REVIEW in JUDGE_SYSTEM and "Follow them while you write" not in JUDGE_SYSTEM


def test_the_block_survives_the_prompts_format_call():
    # both prompts are `.format(language=...)`-ed: a brace in the rules would break them
    assert "{" not in CODE_QUALITY_PROMPT and "}" not in CODE_QUALITY_PROMPT
    SYSTEM.format(language="pt-BR")
    JUDGE_SYSTEM.format(language="pt-BR")


def test_every_rule_says_why():
    for rule in CODE_QUALITY_RULES:
        assert "Why:" in rule, rule


def test_constitution_gets_the_section_before_the_lessons(tmp_path):
    path = tmp_path / "constitution.md"
    path.write_text(CONSTITUTION, encoding="utf-8")

    assert ensure_quality_section(path) is True

    text = path.read_text(encoding="utf-8")
    assert text.index(CODE_QUALITY_HEADING) < text.index("## 7. Lições incorporadas")
    assert text.count(CODE_QUALITY_HEADING) == 1
    assert "- lição antiga" in text  # the lessons stay whole
    assert "## 6. Regras invioláveis\n- nada" in text


def test_constitution_is_idempotent(tmp_path):
    path = tmp_path / "constitution.md"
    path.write_text(CONSTITUTION, encoding="utf-8")
    ensure_quality_section(path)
    once = path.read_text(encoding="utf-8")

    assert ensure_quality_section(path) is False
    assert path.read_text(encoding="utf-8") == once


def test_an_older_section_is_replaced_not_duplicated(tmp_path):
    stale = f"{CODE_QUALITY_HEADING}\n\nold rules\n- be sloppy\n\n"
    path = tmp_path / "constitution.md"
    path.write_text(CONSTITUTION.replace(LESSONS, stale + LESSONS), encoding="utf-8")

    assert ensure_quality_section(path) is True

    text = path.read_text(encoding="utf-8")
    assert "be sloppy" not in text
    assert text.count(CODE_QUALITY_HEADING) == 1
    assert quality_section().strip() in text
    assert "- lição antiga" in text


def test_a_constitution_without_lessons_gets_the_section_at_the_end(tmp_path):
    path = tmp_path / "constitution.md"
    path.write_text("# Constitution\n\n## 1. Missão\nx\n", encoding="utf-8")

    ensure_quality_section(path)

    assert path.read_text(encoding="utf-8").rstrip().endswith(CODE_QUALITY_RULES[-1])


def test_a_missing_constitution_is_left_alone(tmp_path):
    assert ensure_quality_section(tmp_path / "constitution.md") is False
    assert not (tmp_path / "constitution.md").exists()
