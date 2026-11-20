"""Scripted provider so the whole pipeline runs with zero API keys (`loompa run --dry-run`).

It routes on the `<!-- role:xxx -->` marker each agent puts in its system prompt and returns
plausible, deterministic answers. The Worker writes a tiny marker file and calls `done`, so the
worktree/commit/test/deliver path is exercised for real.
"""

from __future__ import annotations

import json
import re
from typing import Any

from loompa.llm import LLMResponse, Message, MockProvider, ToolCall

_ROLE = re.compile(r"<!-- role:(\w+) -->")


def role_of(messages: list[Message]) -> str:
    for m in messages:
        if m.role == "system":
            mm = _ROLE.search(m.content)
            if mm:
                return mm.group(1)
    return "unknown"


def _story_title(messages: list[Message]) -> str:
    for m in messages:
        if m.role == "user":
            mm = re.search(r"(?:Story|story)(?: ([A-Z]{1,3}-\d+[A-Z]?))?[:—\- ]+\s*(.+)", m.content)
            if mm:
                return mm.group(2).splitlines()[0].strip()
    return "história"


def _founder_message(messages: list[Message]) -> str:
    """The founder's latest chat message, as `run_turn` lays it out in the prompt."""
    return messages[-1].content.split("## Founder's message\n", 1)[-1].strip()


def _criteria_count(messages: list[Message]) -> int:
    """How many acceptance criteria the spec in the prompt numbers (`_numbered` renders "1. ...")."""
    for m in messages:
        if m.role != "user" or "## Critérios de aceitação" not in m.content:
            continue
        block = m.content.split("## Critérios de aceitação", 1)[1].split("\n## ", 1)[0]
        return len(re.findall(r"^\d+\. ", block, re.M))
    return 0


def dry_run_script(model: str, messages: list[Message], tools: list[dict[str, Any]] | None) -> Any:
    role = role_of(messages)
    title = _story_title(messages)
    if "preliminary opinion" in messages[0].content:  # a role consulted in a brainstorm
        return json.dumps(
            {
                "summary": f"Simulação: parecer preliminar do {role}, sem análise real.",
                "attention": ["Nada foi conferido: esta é uma execução de simulação."],
                "cost": "não estimado (simulação)",
                "benefit": "não estimado (simulação)",
                "counterpoints": [],
                "sources": [],
            }
        )
    if role in ("master", "product_manager") and "Brainstorming session" in messages[0].content:
        said = _founder_message(messages)
        # one idea per goal the founder listed (";" or a line each), as `loompa meeting` sends them
        parts = [p.strip(" -•*") for p in re.split(r"[;\n]+", said) if p.strip(" -•*")] or [said]
        answer: dict[str, Any] = {
            "reply": "Simulação: anotei a ideia no rascunho. Quando o rumo estiver bom, "
            "aprove e o Product Owner propõe os cards.",
            "direction": f"Explorar: {said[:200]}",
            "ops": [
                {"op": "add", "title": p[:80], "description": p, "priority": 3}
                for p in parts
            ],
            "consult": [],
            "questions": [],
            "ready": True,
        }
        if any("Opening roadmap" in (m.content or "") for m in messages[1:]):
            plan = _dry_plan(said)
            answer["ops"].append(plan.pop("epic"))  # the same name updates the same epic
            answer.update(plan)
        return json.dumps(answer)
    if role == "master" and "second pair of eyes" in messages[0].content:
        refs = re.findall(r"^- ([A-Z]{1,3}-\d+[A-Z]?) ·", messages[-1].content, re.M)
        return json.dumps(
            {"decisions": [{"ref": r, "confirm": True, "reason": "simulação"} for r in refs]}
        )
    if role == "master" and (
        "documents consultation session" in messages[0].content
        or "documents chat session" in messages[0].content
    ):
        said = _founder_message(messages)
        if any(
            w in said.lower()
            for w in ("atualizar", "mudar", "criar", "adicionar", "ajustar", "card", "alterar", "propor")
        ):
            return json.dumps(
                {
                    "reply": f"Simulação: com base nos documentos do Vault, propus o ajuste para '{said[:60]}'. O card de documentação está no rascunho e pode ser enviado ao Product Owner com 'Enviar ao PO'.",
                    "ops": [
                        {
                            "op": "add",
                            "title": f"Ajuste em documentação: {said[:60]}",
                            "description": f"Ajustar documento conforme solicitado: {said}",
                        }
                    ],
                    "questions": [],
                }
            )
        return json.dumps(
            {
                "reply": f"Simulação: segundo o documento [company/business.md § Visão], o modelo estabelece as diretrizes solicitadas para '{said[:60]}'.",
                "ops": [],
                "questions": [],
            }
        )
    if role == "ux":
        return _ux(messages, title)
    if role == "designer":
        return _designer(messages)
    if role == "product_manager" and "raised a new idea in a Sprint Meeting" in messages[0].content:
        said = _founder_message(messages)
        drafted = re.findall(
            r"^- (.+?): ",
            messages[-1]
            .content.split("## Cards you drafted so far\n", 1)[-1]
            .split("\n\n## ", 1)[0],
            re.M,
        )
        if said.startswith("Ideia nova:") or not drafted:
            said = said.removeprefix("Ideia nova:").strip()
            parts = [p.strip(" -•*") for p in re.split(r"[;\n]+", said) if p.strip(" -•*")]
        else:  # a later turn: the cards drafted so far stand
            parts = drafted
        return json.dumps(
            {
                "reply": f"Simulação: a ideia vira {len(parts)} card(s) para o Product Owner.",
                "ideas": [{"title": p[:80], "description": p} for p in parts],
                "recommend": "send",
                "questions": [],
            }
        )
    if role == "product_manager":
        return _product_manager(messages)
    if role == "storyteller" and "Storyteller Loompa of an autonomous" in messages[0].content:
        return _growth(messages)
    if role == "metrics" and "how to measure" in messages[0].content:
        return json.dumps({"measure": "Simulação: contar no produto quem usou na semana."})
    if role == "master" and "Founder's own instruction" in messages[0].content:
        # ADR-0073: the recommended option (or the first) with the founder's words
        user = messages[-1].content
        said = user.split("## Founder's own instruction\n", 1)[-1].strip()
        opts = re.findall(r"^- (\S+): (.+)$", user.split("## Options\n", 1)[-1].split("\n\n", 1)[0], re.M)
        if "## Options\n" not in user or not opts:
            return json.dumps({"understood": "", "actions": [], "refused": [], "question": "Simulação: o que faço com esta nota?"})
        key = next((k for k, label in opts if label.endswith("(recommended)")), opts[0][0])
        return json.dumps(
            {
                "understood": f"• Simulação: seguir a opção {key} com as suas palavras.",
                "actions": [{"do": "option", "key": key, "note": said}],
                "refused": [],
                "question": "",
            }
        )
    if role == "product_owner" and "Classify the sprint's stories" in messages[0].content:
        # each story answered as if it were classified alone, below
        from loompa.agents.product_owner import CLASSIFY_SYSTEM

        stories = []
        for chunk in re.split(r"(?m)^(?=# Story )", messages[-1].content):
            if m := re.match(r"# Story ([A-Z]{1,3}-\d+[A-Z]?):", chunk):
                alone = [Message(role="system", content=CLASSIFY_SYSTEM), Message(role="user", content=chunk)]
                one = json.loads(dry_run_script(model, alone, tools))
                stories.append({**one, "id": m.group(1)})
        return json.dumps({"stories": stories})
    if role == "product_owner" and "Classify the story" in messages[0].content:
        user_content = messages[-1].content
        researching = re.search(
            r"^# Story [A-Z]{1,3}-\d+[A-Z]?: (pesquis|research)", user_content, re.I | re.M
        )
        designing = re.search(
            r"^# Story [A-Z]{1,3}-\d+[A-Z]?: (?:design\b|layout\b)",
            user_content,
            re.I | re.M,
        )
        docsing = re.search(
            r"^# Story [A-Z]{1,3}-\d+[A-Z]?: (?:docs\b|document[oa]\b)",
            user_content,
            re.I | re.M,
        )
        bugfixing = re.search(
            r"^# Story [A-Z]{1,3}-\d+[A-Z]?: (?:bugfix\b|\[bugfix\])", user_content, re.I | re.M
        )
        screen = re.search(
            r"^# Story [A-Z]{1,3}-\d+[A-Z]?: .*\b(tela|página|pagina|screen|page)\b",
            user_content,
            re.I | re.M,
        )
        kind = "feature"
        if researching:
            kind = "research"
        elif designing:
            kind = "design"
        elif docsing:
            kind = "docs"
        elif bugfixing:
            kind = "bugfix"
        return json.dumps(
            {
                "kind": kind,
                "complexity": "STANDARD",
                "markers": [],
                "screen": bool(screen) and kind == "feature",
                "reason": "simulação",
            }
        )
    if role == "master":
        user = messages[-1].content
        problem = user.split("Problem:\n", 1)[-1].split("\n\nOptions:", 1)[0].strip()
        first = problem.splitlines()[0] if problem else "precisamos de uma decisão"
        return json.dumps(
            {
                "title": f"Precisamos da sua orientação em “{title}”: {first[:120]}",
                "context": problem[:600] or "A equipe tentou algumas abordagens sem sucesso.",
                "impact": "As outras entregas seguem normalmente.",
            }
        )
    if role == "product":
        return json.dumps(
            {
                "goal": f"Entregar {title}",
                "in_scope": [title],
                "out_of_scope": ["qualquer outra funcionalidade"],
                "acceptance": [
                    f"Dado o produto, quando '{title}' estiver implementado, então os testes automáticos passam."
                ],
                "rules": [],
                "questions": [],
                "needs_decision": False,
            }
        )
    if role == "architect" and "Propose the stack for this product" in messages[0].content:
        option = {
            "languages": ["Python"],
            "frameworks": [],
            "package_managers": ["uv"],
            "test_frameworks": ["pytest"],
            "test_command": "uv run pytest -q",
            "lint_command": "",
        }
        return json.dumps(
            {
                "options": [
                    {**option, "summary": "Simulação: Python com pytest", "reason": "simulação"},
                    {
                        **option,
                        "languages": ["JavaScript"],
                        "package_managers": ["npm"],
                        "test_frameworks": ["node:test"],
                        "test_command": "npm test",
                        "summary": "Simulação: JavaScript com node:test",
                        "reason": "simulação",
                    },
                ]
            }
        )
    if role == "architect" and "## Worker's question" in messages[-1].content:
        # the simulation leaves every question to the founder, as before the team decided (P7)
        return json.dumps({"founder": True, "decision": "", "why": "simulação"})
    if role == "wonka" and "## Recurring symptoms" in messages[-1].content:
        # a sprint's investigation (ADR-0075 §4): the simulation settles nothing
        sigs = re.findall(r"^### (\S+)", messages[-1].content, re.M)
        return json.dumps(
            {"items": [{"symptom": s, "verdict": "unclear", "why": "simulação", "cause": None}
                       for s in sigs], "summary": "simulação"}
        )
    if role == "wonka":
        # the factory's review (ADR-0074 §4): the simulation finds nothing and lets it go on
        return json.dumps(
            {"verdict": "unclear", "what_happened": "simulação", "opinion": "simulação",
             "recommend": "continue", "change": "", "why": "simulação", "next_steps": "",
             "finding": None}
        )
    if role == "architect" and "## The last failure" in messages[-1].content:
        # a diagnosis (ADR-0074 §3): the simulation climbs, or leaves the stop to the founder
        allowed = messages[-1].content.split("## allowed\n", 1)[-1].split("\n", 1)[0]
        action = "climb" if "climb" in allowed else "founder"
        return json.dumps(
            {"action": action, "change": "", "why": "simulação", "options": [],
             "recommend": "skip", "next_steps": ""}
        )
    if role == "architect" and "## Measured by the factory" in messages[-1].content:
        # a cost opinion (ADR-0074 §5): the simulation leaves the money to the founder's reading
        return json.dumps(
            {"going_well": True, "justified": True, "assessment": "simulação",
             "recommend": "continue", "change": "", "why": "simulação", "next_steps": ""}
        )
    if role == "architect" and "## Finding to judge" in messages[-1].content:
        # a finding that may jump the queue: the simulation never does (plan 20.12)
        return json.dumps({"urgent": False, "reason": "simulação", "needed_by": ""})
    if role == "architect" and "## Batch of findings to judge" in messages[-1].content:
        # the sprint's close: the simulation keeps every finding in the register (plan 20.13)
        return json.dumps({"verdicts": []})
    if role == "architect":
        if (
            "## Founder's guidance" in messages[-1].content
            or "## Your own diagnosis of the failed tasks" in messages[-1].content
        ):
            return json.dumps(
                {"files": [], "tasks": ["Ajuste pedido pelo Founder (simulação)"], "reason": ""}
            )
        if "## Failure (filtered)" in messages[-1].content:
            return json.dumps(
                {
                    "rule": "Sempre rodar a suíte completa antes de concluir uma tarefa.",
                    "generalizable": True,
                }
            )
        # The simulated plan passes the plan gate (ADR-0026) like a real one: one task naming the
        # file it writes, and one planned test per acceptance criterion of the spec in the prompt.
        return json.dumps(
            {
                "approach": "Implementação mínima e testada (simulação).",
                "files": ["loompa_dryrun/", "tests/"],
                "contracts": "",
                "risks": ["simulação: nenhum código real é gerado"],
                "traceability": [
                    # no file: the simulated Worker writes none, and a traced file is checked
                    {"criterion": n, "test": "test_simulacao (simulação)"}
                    for n in range(1, _criteria_count(messages) + 1)
                ],
                "tasks": [
                    {
                        "task": f"Registrar a entrega '{title}' em loompa_dryrun/ (simulação)",
                        "verify": "tests/test_dryrun.py::test_simulacao",
                        "complexity": "SIMPLE",
                    }
                ],
                "adr_proposal": "",
            }
        )
    if role == "worker":
        has_tool_result = any(m.role == "tool" for m in messages)
        if not has_tool_result:
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:30] or "story"
            return [
                ToolCall(
                    "c1",
                    "write_file",
                    {
                        "path": f"loompa_dryrun/{slug}.md",
                        "content": f"# {title}\n\nEntrega simulada pelo dry-run.\n",
                    },
                )
            ]
        return [ToolCall("c2", "done", {"summary": f"'{title}' registrada (simulação)"})]
    if role == "compliance" and "Compliance Loompa of an autonomous" in messages[0].content:
        return json.dumps(
            {
                "personal_data": [],
                "required": [],
                "concerns": [],
                "summary": "Simulação: revisão de dado pessoal sem achados reais.",
            }
        )
    if role == "metrics" and "Metrics Loompa of an autonomous" in messages[0].content:
        return json.dumps(
            {
                "question": title,
                "summary": f"Análise simulada do Metrics para: {title}.",
                "findings": [{"text": "Achado simulado, sem dados reais.", "sources": []}],
                "recommendation": "Repetir com o modelo real sobre o modelo de dados do produto.",
                "limitations": ["Simulação: nenhum dado foi consultado."],
                "follow_ups": [],
                "needs_decision": False,
            }
        )
    if role == "analyst":
        return json.dumps(
            {
                "question": title,
                "summary": f"Resposta simulada do Analyst para: {title}.",
                "findings": [{"text": "Achado simulado, sem busca real.", "sources": []}],
                "recommendation": "Repetir com a busca na web configurada para dados reais.",
                "limitations": [],
                "follow_ups": [],
                "needs_decision": False,
            }
        )
    if role == "product_owner" and "Split the direction" in messages[0].content:
        return json.dumps(
            {"reply": "Simulação: cada ideia vira um card, como está.", "cards": [], "held": []}
        )
    if role == "product_owner" and "Triage the founder's request" in messages[0].content:
        request = messages[-1].content.split("## Founder's request\n", 1)[-1].split("\n\n## ", 1)[0]
        title, _, description = request.strip().partition("\n")
        return json.dumps(
            {
                "admit": True,
                "reason_code": "",
                "reason": "",
                "duplicate_of": "",
                "title": title.strip(),
                "description": description.strip(),
                "kind": "feature",
                "group": "",
                "fit": "outside",
                "epic_id": "",
                "epic_why": "",
                "new_epic": "",
                "after": "",
            }
        )
    if role == "product_owner" and "Triage the findings" in messages[0].content:
        keys = re.findall(r"^- (F\d+) ", messages[-1].content, re.M)
        return json.dumps(
            {
                "findings": [
                    {
                        "key": k,
                        "duplicate_of": "",
                        "title": "",
                        "description": "",
                        "kind": "",
                        "after": "",
                    }
                    for k in keys
                ]
            }
        )
    if role == "product_owner" and "review of the running sprint" in messages[0].content:
        return json.dumps(
            {
                "reply": "Simulação: anotei. Nada muda no sprint até você aplicar.",
                "ops": [],
                "questions": [],
            }
        )
    if (
        role == "product_owner"
        and "hosting a Sprint Meeting with the founder" in messages[0].content
    ):
        # ADR-0062: the meeting plans from the backlog; a card named by id goes into the sprint,
        # anything else is a new idea for the Product Manager
        said = _founder_message(messages)
        refs = list(dict.fromkeys(re.findall(r"\b[A-Z]{1,3}-\d+[A-Z]?\b", said)))
        wants = not refs and bool(re.search(r"propo|começ|comec|inici", said, re.I))
        return json.dumps(
            {
                "reply": (
                    f"Simulação: marquei {', '.join(refs)} para o sprint."
                    if refs
                    else "Simulação: isso é uma ideia nova; o Product Manager pode levá-la, se "
                    "você quiser."
                    if not wants
                    else "Simulação: vou preparar a proposta do sprint."
                ),
                "ops": [{"op": "update", "ref": r, "in_sprint": True} for r in refs],
                "questions": [],
                "call_pm": not refs and not wants,
                "idea": "" if refs or wants else said[:200],
                "propose": wants,
            }
        )
    if role == "product_owner" and "Propose the sprint" in messages[0].content:
        return json.dumps(
            {"reply": "Simulação: mantive o rascunho como está para o sprint.", "picks": []}
        )
    if role == "product_owner" and "Groom the backlog" in messages[0].content:
        return json.dumps({"reply": "Simulação: revisei o backlog, nada a mudar.", "cards": []})
    if role == "product_owner" and "Review old backlog cards" in messages[0].content:
        return json.dumps({"reply": "Simulação: mantive todos os cards.", "cards": []})
    if role == "product_owner" and "rank the backlog" in messages[0].content:
        return json.dumps({"order": [], "notes": "simulação: ordem mantida"})
    if role == "product_owner" and "guardian of the spec" in messages[0].content:
        return json.dumps({"criteria": [], "summary": "simulação: critérios mantidos"})
    if role == "product_owner":
        return json.dumps({"approved": True, "unsupported": [], "missing": [], "notes": "ok"})
    if role == "inspector" and "screen the founder approved" in messages[0].content:
        return json.dumps({"deviation": False, "workaround": False, "changes": []})
    if role == "inspector":
        return json.dumps({"criteria": [], "findings": [], "summary": "ok"})
    if role == "dod":
        return json.dumps({"complete": True, "missing": []})
    if role in ("compliance", "metrics", "storyteller"):
        req = (
            messages[-1]
            .content.split("# Founder's request\n", 1)[-1]
            .split("\n\n## Constitution", 1)[0]
            .strip()
        )
        out = {
            "title": f"{role}: {req[:60]}",
            "body": f"Resposta simulada do {role} Loompa para: {req}",
        }
        if role == "metrics":
            out["sql"] = "SELECT COUNT(*) FROM users;"
        return json.dumps(out)
    if role == "deployer":
        return json.dumps(
            {
                "summary": f"'{title}' está pronta para você olhar. Foi uma simulação, sem código real."
            }
        )
    return LLMResponse(
        content="{}",
        tool_calls=[],
        model=model,
        provider="dry-run",
        input_tokens=10,
        output_tokens=2,
    )


def dry_run_provider() -> MockProvider:
    return MockProvider("dry-run", script=dry_run_script)


_PAGE = (
    "<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
    "<meta name='viewport' content='width=device-width, initial-scale=1'><title>{t}</title>"
    "<style>body{{margin:0;font-family:var(--font-body);background:var(--color-bg);"
    "color:var(--color-text)}}main{{max-width:960px;margin:0 auto;padding:var(--space-3)}}"
    ".card{{background:var(--color-surface);border:1px solid var(--color-border);"
    "border-radius:var(--radius-md);padding:var(--space-3)}}button{{background:var(--color-primary);"
    "color:var(--color-on-primary);border:0;border-radius:var(--radius-sm);padding:var(--space-2) "
    "var(--space-3);font:inherit}}</style></head><body><main><h1>{t}</h1>"
    "<div class='card'><p>Simulação: tela de exemplo, sem desenho real.</p>"
    "<button type='button'>Continuar</button></div></main></body></html>"
)
_TOKENS = {
    "color": {
        "bg": "#ffffff", "surface": "#f5f5f7", "text": "#1d1d1f", "muted": "#6e6e73",
        "primary": "#0b57d0", "on-primary": "#ffffff", "accent": "#7c3aed",
        "danger": "#b3261e", "success": "#146c2e", "border": "#d2d2d7",
    },
    "font": {
        "body": "system-ui, sans-serif", "heading": "system-ui, sans-serif",
        "mono": "ui-monospace, monospace", "size-sm": "14px", "size-md": "16px",
        "size-lg": "20px", "size-xl": "28px",
    },
    "space": ["4px", "8px", "16px", "24px", "32px"],
    "radius": {"sm": "4px", "md": "8px", "lg": "16px"},
    "shadow": {"card": "0 1px 2px #0000001a"},
}  # fmt: skip


def _ux(messages: list[Message], title: str) -> str:
    system = messages[0].content
    if "Propose the visual base" in system:
        return json.dumps(
            {
                "alternatives": [
                    {
                        "name": name,
                        "idea": "Simulação: proposta de exemplo, sem desenho real.",
                        "tokens": _TOKENS,
                        "board_html": _PAGE.format(t="Prancha de estilo"),
                    }
                    for name in ("Sóbria", "Viva")
                ],
                "assumptions": ["Simulação: nenhuma escolha real foi feita."],
            }
        )
    if "front-end questions" in system:
        return json.dumps({"questions": [], "assumptions": ["Simulação: sem perguntas."]})
    if "Draw the screens" in system:
        n = _criteria_count(messages) or 1
        return json.dumps(
            {
                "screens": [
                    {
                        "id": "principal",
                        "title": title[:60],
                        "route": "/",
                        "alt": "",
                        "criteria": list(range(1, n + 1)),
                        "states": [{"state": "main", "html": _PAGE.format(t=title[:60])}],
                    }
                ],
                "not_visible": [],
                "assumptions": ["Simulação: tela de exemplo."],
            }
        )
    if "You describe pictures" in system:
        return json.dumps({"pictures": []})
    if "Complete the setup of an approved screen" in system:
        return json.dumps({"setup": {}, "why": "Simulação."})
    if "You rebuild a screen" in system:
        return "```html\n" + _PAGE.format(t="Simulação") + "\n```"
    return json.dumps({"ok": True, "issues": []})  # Look at the pictures


def _designer(messages: list[Message]) -> str:
    system = messages[0].content
    if "drafts of the product's logo" in system:
        return json.dumps(
            {
                "directions": [
                    {"name": "Símbolo", "why": "Simulação.", "prompt": "flat round symbol"},
                    {"name": "Letra", "why": "Simulação.", "prompt": "flat lettermark"},
                ]
            }
        )
    if "image prompt for each picture" in system:
        names = re.findall(r"^- ([a-z0-9-]+):", messages[-1].content, re.M)
        return json.dumps({"prompts": [{"name": n, "prompt": f"flat {n}"} for n in names]})
    return json.dumps({"pictures": [], "best": 1})


def _product_manager(messages: list[Message]) -> str:
    system = messages[0].content
    if "Propose the product epics" in system:
        return json.dumps(
            {
                "epics": [
                    {
                        "name": "Primeiro uso",
                        "goal": "Simulação: usar sem ajuda.",
                        "metric": "Simulação: 5 pessoas",
                        "hypothesis": "Simulação: acreditamos que usam sem ajuda.",
                        "done_when": "Simulação: 5 pessoas usaram.",
                        "objective": "",
                        "why": "Simulação.",
                    }
                ]
            }
        )
    if "Review the product's epic portfolio" in system:
        ids = re.findall(r"^- (E-\d+) ", messages[-1].content, re.M)
        return json.dumps(
            {
                "epics": [
                    {"id": i, "impact": 1, "confidence": 50, "cards_left": 1, "why": "Simulação."}
                    for i in ids
                ]
            }
        )
    if "discovery documents" in system:
        return json.dumps(
            {
                "canvas": "## Problema\n- Simulação: a definir.",
                "competitors": "Simulação: o Analyst não pesquisou.",
                "hypotheses": ["Acreditamos que X; saberemos pela métrica Y."],
            }
        )
    return json.dumps({"exit_met": "unknown", "evidence": "Simulação.", "missing": []})


def _growth(messages: list[Message]) -> str:
    system = messages[0].content
    if "company documents" in system or "runbooks" in system or "Write company documents" in system:
        return json.dumps(
            {
                "title": "Documento (simulação)",
                "target_path": "docs/documento.md",
                "content": "# Documento de Simulação\n\nEste é um documento de simulação para testes.",
                "notes": ["Simulação: documento gerado com sucesso."],
            }
        )
    if "marketing\nand acquisition plan" in system or "marketing and acquisition plan" in system:
        return json.dumps(
            {"title": "Plano (simulação)", "plan": "## Canais\n- Simulação: a definir."}
        )
    if "social posts" in system:
        nets = messages[-1].content.split("## Networks\n", 1)[-1].split("\n", 1)[0].split(", ")
        return json.dumps(
            {
                "title": "Posts (simulação)",
                "posts": [
                    {
                        "network": n.strip(),
                        "text": "Simulação: texto do post.",
                        "hashtags": ["teste"],
                        "art": "flat illustration",
                    }
                    for n in nets
                    if n.strip()
                ],
                "notes": [],
            }
        )
    return json.dumps(
        {
            "title": "Textos (simulação)",
            "pieces": [
                {
                    "name": "Boas-vindas",
                    "subject": "Olá",
                    "preview": "Simulação",
                    "body": "Simulação: texto.",
                    "day": 0,
                }
            ],
            "notes": [],
        }
    )


def _dry_plan(said: str) -> dict[str, Any]:
    """The guided opening's plan in one simulated turn (ADR-0089): every field says it is a
    simulation, so the opening can be walked to its end with no API key."""
    from loompa.opening_guide import CANVAS

    note = f"Simulação: {said[:80]}"
    plan: dict[str, Any] = {
        "vision": note,
        "canvas": {key: note for key in CANVAS},
        "hypotheses": [
            "Simulação: acreditamos que o problema existe; saberemos por entrevistas",
            "Simulação: acreditamos que pagariam; saberemos por pré-vendas",
        ],
        "phase": "mvp",
        "phases": {"mvp": {"exit_criterion": "Simulação: critério de saída", "metric": "uso"}},
        "viability": {"monthly_cost_usd": 0, "price_usd": 5, "price_unit": "por mês"},
        "epic": {
            "op": "epic",
            "name": "Simulação: primeira versão",
            "goal": "Simulação: entregar a primeira versão",
            "metric": "Simulação: pessoas usando",
        },
    }
    return plan
