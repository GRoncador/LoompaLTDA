"""GitHub Spec Kit protocol: constitution.md, spec.md, plan.md and tasks.md.

No line of code is generated without the triad (`spec`, `plan`, `tasks`) plus the factory
`constitution`. Templates are plain Markdown with `{placeholders}` so the artifacts remain
human-editable and diff-friendly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from importlib import resources
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

_TASK_LINE = re.compile(
    r"^\s*[-*]\s*\[( |x|X)\]\s*(?:(T\d+)[:.)]?\s*)?(?:[\[(](SIMPLE|STANDARD|COMPLEX)[\])][:\s]*)?(.+?)\s*$",
    re.I,
)

# What a traceability line says for an acceptance criterion with no test planned for it.
# `plan_check` reads it back to refuse the plan, so the two must agree (ADR-0026).
NO_TEST_MARK = "**sem teste planejado**"
# A criterion about text the product never runs (a comment, a document), checked by reading the
# diff instead of by a test; `plan_check` accepts it only when the story touches no product code.
REVIEW_MARK = "review:"


# What each reader needs first when a spec or plan does not fit its room (plan 14): whole sections
# by priority, never a cut in the middle. Found by the prompt bench on 06/10: every tamagotchi spec
# was longer than the Worker's 4000-character head, so it built from half the acceptance criteria
# and never saw "Critérios revistos pelo Product Owner"; the Product Owner reviewed specs cut
# mid-word. Headings are the templates' own (pt-BR whatever the factory language), matched by prefix.
SPEC_FOR_BUILDING = (
    "Critérios revistos",
    "Critérios de aceitação",
    "Escopo",
    "Casos de borda",
    "Regras de negócio",
    "Objetivo",
    "Requisitos não-funcionais",
    "Premissas",
)
SPEC_FOR_REVIEW = (*SPEC_FOR_BUILDING, "Entidades", "Perguntas")
# The Inspector gets the criteria and their revision whole in its own blocks; from the spec it
# needs what bounds them: the scope, the edge cases, the rules (14.3: it read the first 3000
# characters, so the out-of-scope section of a median 8k spec never reached the judge).
SPEC_FOR_JUDGING = (
    "Escopo",
    "Casos de borda",
    "Regras de negócio",
    "Requisitos não-funcionais",
    "Premissas",
    "Objetivo",
    "Critérios",
)
# A spec read by the stories that build on it: what it decided comes first (its data, rules,
# premises and scope); the Spec Loompa takes those as given (14.3: 32 of 40 tamagotchi specs ran
# past the old 6000-character head, which cut exactly those sections, at the end).
SPEC_FOR_DEPENDENTS = (
    "Critérios revistos",
    "Entidades",
    "Regras de negócio",
    "Premissas",
    "Escopo",
    "Critérios de aceitação",
    "Requisitos não-funcionais",
    "Objetivo",
)
DEPENDENCY_ROOM = 6_000
# A research report the Analyst redoes: its answer first, its sources last.
RESEARCH_FOR_REDOING = ("Pergunta", "Resumo", "Recomendação", "Achados", "Limitações")
RESEARCH_ROOM = 5_000
PLAN_FOR_BUILDING = (
    "Ajuste pedido",
    "Abordagem",
    "Arquivos",
    "Reuso",
    "Contratos",
    "Rastreabilidade",
    "Riscos",
    "Impacto",
    "Rollback",
)
PLAN_FOR_REVIEW = (*PLAN_FOR_BUILDING, "Checagem", "Alternativas")
# Room for them in the Worker's cached prefix: the median tamagotchi spec is 8k characters and its
# plan 10k, where the old 4k heads left half the criteria out. At 9k and 8k most plans were
# still cut (35 recent plans: median 9.6k, p90 15k, max 18k; specs median 8.3k, max 16k), and the
# Worker searched the repository for the rest, which is not there (Wonka, 03/11; SP-043 read an
# older story's tasks.md). In the cached prefix the whole text costs a cache read per round.
# Since 09/11 the Architect and the Spec Loompa write to `schedule.plan_max_chars` and
# `spec_max_chars` and are asked once to tighten past them. A reader's room is tied to that size
# (founder, 09/11: one number, not two that do not know each other): half again as much, the net
# for a document whose tightening fell short or that grew by amendments.
ROOM_FACTOR = 1.5
TASKS_ROOM = 20_000  # a story's checklist (35 recent tamagotchi ones: max 10k)


def spec_room(sched: Any) -> int:
    """The characters of a story's spec a reader gets whole (Worker, UX, judge, Architect)."""
    return int(sched.spec_max_chars * ROOM_FACTOR)


def plan_room(sched: Any) -> int:
    """The characters of a story's plan a reader gets whole (Worker, plan review, amendments)."""
    return int(sched.plan_max_chars * ROOM_FACTOR)


def fit_for_worker(text: str, budget: int, priority: tuple[str, ...]) -> str:
    """`fit_sections`, kept for the Worker's callers: every cut is marked with the whole text."""
    return fit_sections(text, budget, priority)


def fit_sections(text: str, budget: int, priority: tuple[str, ...] = ()) -> str:
    """`text` within `budget` characters: whole `## ` sections chosen by `priority` (heading
    prefixes; sections no prefix names come last, the document's head first of all), shown in
    their original order, and a closing line naming what was left out. A section that alone is
    larger than the room left is cut at a line, saying so."""
    if len(text) <= budget:
        return text
    from loompa import cuts

    doc = cuts.keep(text)  # no silent cut: every mark below names the whole text (09/11)
    parts = re.split(r"(?m)^(?=## )", text)
    head, sections = (parts[0], parts[1:]) if not parts[0].startswith("## ") else ("", parts)
    # where each section starts in the whole text: a mark gives the exact part left out
    offsets, at = [], len(head)
    for sec in sections:
        offsets.append(at)
        at += len(sec)

    def rank(section: str) -> int:
        title = section[3:].lstrip()
        for i, prefix in enumerate(priority):
            if title.startswith(prefix):
                return i
        return len(priority)

    order = sorted(range(len(sections)), key=lambda i: rank(sections[i]))
    room = budget - len(head) - 320  # the marks name the whole text (09/11)
    kept: dict[int, str] = {}
    for i in order:
        sec = sections[i]
        if len(sec) <= room:
            kept[i] = sec
            room -= len(sec)
        elif room > 400 and rank(sec) < len(priority):
            cut = sec[:room].rsplit("\n", 1)[0]
            kept[i] = (
                cut
                + "\n"
                + cuts.mark(
                    len(sec) - len(cut),
                    doc,
                    "this section",
                    start=offsets[i] + len(cut),
                    end=offsets[i] + len(sec),
                )
                + "\n"
            )
            room = 0
    left = [
        f"{sections[i].splitlines()[0][3:].strip()} "
        f"({cuts.call(doc, offsets[i], offsets[i] + len(sections[i]))})"
        for i in range(len(sections))
        if i not in kept
    ]
    if not sections and len(head) > budget:  # no sections to choose from: cut at a line
        return cuts.cut(text, budget)
    body = head + "".join(kept[i] for i in sorted(kept))
    return body + (
        f"\n[sections left out to fit, each with the call that reads it: {'; '.join(left)}]\n"
        if left
        else ""
    )


def _template(name: str) -> str:
    return resources.files("loompa.speckit.templates").joinpath(name).read_text(encoding="utf-8")


def _bullets(items: list[str] | str, empty: str = "_(nenhum)_") -> str:
    if isinstance(items, str):
        return items.strip() or empty
    return "\n".join(f"- {i}" for i in items) if items else empty


def render_constitution(
    *,
    name: str,
    mission: str,
    stack: list[str],
    allowed_libraries: list[str],
    conventions: list[str],
    quality: list[str],
    rules: list[str],
) -> str:
    base_rules = [
        "Nenhum código sem `spec.md`, `plan.md` e `tasks.md` aprovados para a história.",
        "Workers só editam arquivos listados no `plan.md`; achados fora do escopo viram card no backlog (Loop Kaizen).",
        "Todo commit é semântico (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`).",
        "Toda funcionalidade tem testes automatizados cobrindo os critérios de aceitação.",
        "Segredos nunca entram no repositório; usar variáveis de ambiente.",
    ]
    return _template("constitution.md").format(
        name=name,
        mission=mission.strip() or "_(a definir na primeira reunião matinal)_",
        stack=_bullets(stack),
        allowed_libraries=_bullets(allowed_libraries),
        conventions=_bullets(conventions),
        quality=_bullets(quality),
        rules=_bullets([*base_rules, *rules]),
    )


def render_spec(
    *,
    story_id: str,
    title: str,
    goal: str,
    in_scope: list[str],
    out_of_scope: list[str],
    acceptance: list[str],
    rules: list[str],
    questions: list[str],
    nfrs: list[str] | None = None,
    edge_cases: list[str] | None = None,
    entities: list[str] | None = None,
    assumptions: list[str] | None = None,
) -> str:
    return _template("spec.md").format(
        story_id=story_id,
        title=title,
        date=date.today().isoformat(),
        goal=goal.strip(),
        in_scope=_bullets(in_scope),
        out_of_scope=_bullets(out_of_scope),
        acceptance=_numbered(acceptance, "_(a definir)_"),
        nfrs=_bullets(nfrs or []),
        edge_cases=_bullets(edge_cases or []),
        entities=_bullets(entities or []),
        assumptions=_bullets(assumptions or []),
        rules=_bullets(rules),
        questions=_bullets(questions),
    )


def _numbered(items: list[str], empty: str) -> str:
    """Criteria are numbered: the plan's traceability matrix points at them by number."""
    return "\n".join(f"{i}. {c}" for i, c in enumerate(items, 1)) if items else empty


CRITERIA_HEADING = "## Critérios de aceitação"


def replace_criteria(spec: str, criteria: list[str]) -> str:
    """The spec with its acceptance criteria section saying `criteria`, numbered, and nothing
    else changed. A spec without the section gets it at the end."""
    lines = spec.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith(CRITERIA_HEADING)), None)
    body = _numbered(criteria, "_(a definir)_")
    if start is None:
        return spec.rstrip("\n") + f"\n\n{CRITERIA_HEADING} (BDD)\n{body}\n"
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines)
    )
    out = [*lines[: start + 1], *body.splitlines(), "", *lines[end:]]
    return "\n".join(out).rstrip("\n") + "\n"


def render_plan(
    *,
    story_id: str,
    title: str,
    approach: str,
    files: list[str],
    contracts: str,
    risks: list[str],
    precedents: list[str],
    reuse: list[str] | None = None,
    alternatives: list[str] | None = None,
    impact: str = "",
    rollback: str = "",
    traceability: list[str] | None = None,
    constitution_check: list[str] | None = None,
) -> str:
    return _template("plan.md").format(
        story_id=story_id,
        title=title,
        date=date.today().isoformat(),
        approach=approach.strip(),
        alternatives=_bullets(alternatives or []),
        constitution_check=_bullets(constitution_check or []),
        files=_bullets(files),
        reuse=_bullets(reuse or [], empty="_(nenhum código existente a reaproveitar)_"),
        contracts=contracts.strip() or "_(nenhum contrato novo)_",
        impact=impact.strip() or "_(só código novo)_",
        rollback=rollback.strip() or "_(sem dados persistidos nem contratos públicos alterados)_",
        traceability=_bullets(traceability or []),
        risks=_bullets(risks),
        precedents=_bullets(precedents),
    )


def render_risk(
    *,
    story_id: str,
    title: str,
    matrix: str,
    risks: list[str],
    checks: list[str],
    mitigations: list[str],
) -> str:
    """The pre-flight risk report of a story (Fase 7, 7.6)."""
    return _template("risk.md").format(
        story_id=story_id,
        title=title,
        date=date.today().isoformat(),
        matrix=matrix,
        risks=_bullets(risks),
        checks=_bullets(checks),
        mitigations=_bullets(mitigations),
    )


# The model numbering its own task inside the text, after the tag or not: "T2 — Consolidar",
# "T1 (feat:): criar", "[STANDARD] T2 — ..." came out as "T2: [STANDARD] T2 — ..." (tamagotchi
# S-105, S-079, 13/10), and a renumbered checklist then named two different tasks T2.
_SELF_NUMBER = re.compile(
    r"^(\s*(?:\[(?:SIMPLE|STANDARD|COMPLEX)\]\s*)?)T\d+\s*(?:\(\w+:?\)\s*:?|[:.\-—–])\s*"
)


def strip_self_number(task: str) -> str:
    return _SELF_NUMBER.sub(r"\1", task, count=1)


def render_tasks(*, story_id: str, title: str, tasks: list[str]) -> str:
    lines = [f"- [ ] T{i + 1}: {strip_self_number(t)}" for i, t in enumerate(tasks)]
    return _template("tasks.md").format(story_id=story_id, title=title, tasks="\n".join(lines))


def render_research(
    *,
    story_id: str,
    title: str,
    question: str,
    summary: str,
    findings: list[dict[str, object]],
    recommendation: str,
    limitations: list[str],
    sources: list[str],
    status: str = "draft",
    author: str = "Analyst Loompa",
) -> str:
    """The Analyst's report. Each finding lists the sources that back it; findings without one
    say so, so a reader never mistakes a guess for a cited fact."""
    lines = []
    for i, f in enumerate(findings, 1):
        cited = [str(u) for u in f.get("sources") or []]  # type: ignore[union-attr]
        backing = ", ".join(cited) if cited else "_sem fonte verificada_"
        lines.append(f"{i}. {str(f.get('text', '')).strip()}\n   - Fontes: {backing}")
    return _template("research.md").format(
        story_id=story_id,
        title=title,
        date=date.today().isoformat(),
        status=status,
        question=question.strip() or title,
        summary=summary.strip() or "_(sem resumo)_",
        findings="\n".join(lines) or "_(nenhum achado)_",
        recommendation=recommendation.strip() or "_(sem recomendação)_",
        limitations=_bullets(limitations),
        sources=_bullets(sources),
        author=author,
    )


class TaskItem(BaseModel):
    number: int
    text: str
    done: bool = False
    complexity: str = "STANDARD"


def tasks_from_markdown(text: str) -> list[TaskItem]:
    items: list[TaskItem] = []
    for line in text.splitlines():
        m = _TASK_LINE.match(line)
        if not m:
            continue
        done = m.group(1).lower() == "x"
        number = int(m.group(2)[1:]) if m.group(2) else len(items) + 1
        complexity = (m.group(3) or "STANDARD").upper()
        items.append(
            TaskItem(number=number, text=m.group(4).strip(), done=done, complexity=complexity)
        )
    return items


def mark_task_done(text: str, number: int) -> str:
    out = []
    for line in text.splitlines():
        m = _TASK_LINE.match(line)
        if m and m.group(2) == f"T{number}":
            line = line.replace("[ ]", "[x]", 1)
        out.append(line)
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


@dataclass
class StorySpecPaths:
    root: Path
    spec: Path
    plan: Path
    tasks: Path
    research: Path  # research stories (Analyst) end here instead of in code
    risk: Path  # pre-flight risk report (Fase 7, 7.6)

    def all_present(self) -> bool:
        return self.spec.is_file() and self.plan.is_file() and self.tasks.is_file()


def story_dir(factory_root: Path, story_id: str) -> StorySpecPaths:
    root = factory_root / ".loompa" / "specs" / story_id
    return StorySpecPaths(
        root=root,
        spec=root / "spec.md",
        plan=root / "plan.md",
        tasks=root / "tasks.md",
        research=root / "research.md",
        risk=root / "risk.md",
    )


class SpecArtifacts(BaseModel):
    """Structured content the Product/Architect Loompas produce before rendering."""

    goal: str = ""
    in_scope: list[str] = Field(default_factory=list)
    out_of_scope: list[str] = Field(default_factory=list)
    acceptance: list[str] = Field(default_factory=list)
    rules: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)
    approach: str = ""
    files: list[str] = Field(default_factory=list)
    contracts: str = ""
    risks: list[str] = Field(default_factory=list)
    precedents: list[str] = Field(default_factory=list)
    tasks: list[str] = Field(default_factory=list)

    def write(self, paths: StorySpecPaths, story_id: str, title: str) -> None:
        paths.root.mkdir(parents=True, exist_ok=True)
        paths.spec.write_text(
            render_spec(
                story_id=story_id,
                title=title,
                goal=self.goal,
                in_scope=self.in_scope,
                out_of_scope=self.out_of_scope,
                acceptance=self.acceptance,
                rules=self.rules,
                questions=self.questions,
            ),
            encoding="utf-8",
        )
        paths.plan.write_text(
            render_plan(
                story_id=story_id,
                title=title,
                approach=self.approach,
                files=self.files,
                contracts=self.contracts,
                risks=self.risks,
                precedents=self.precedents,
            ),
            encoding="utf-8",
        )
        paths.tasks.write_text(
            render_tasks(story_id=story_id, title=title, tasks=self.tasks), encoding="utf-8"
        )
