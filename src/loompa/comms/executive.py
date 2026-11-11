"""Executive (non-technical) communication format for the Founder inbox.

Golden rule from the brief: every message to the Founder must be plain business language,
structured as **simple context**, **business impact** and **recommended options**. Stack
traces, raw errors and terminal noise are filtered out before anything reaches the inbox.

Two layers enforce this:

1. `sanitize_for_founder` - deterministic scrubbing (traces, paths, hex ids, jargon).
2. `audit_executive_text` - a gate that lists remaining violations; the Master Loompa must
   rewrite (with an LLM when available) until the audit is clean.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field, model_validator


class MessageKind(StrEnum):
    DECISION = "decision"  # founder must choose an option
    BLOCKED = "blocked"  # task blocked, needs guidance
    DELIVERY = "delivery"  # something is ready for inspection
    INFO = "info"  # FYI, no action required
    FINANCE = "finance"  # budget alerts and daily cost summary
    KAIZEN = "kaizen"  # discoveries / improvements catalogued


# An inbox title is read in a list next to the story's id: a few words that say what kind of
# note it is. The story's name, the question and the explanation go in the body, opened on a
# click (the founder, 12/10: titles of 100-185 characters with the story's name inside).
TITLE_MAX = 60
KIND_TITLES = {
    "decision": "Uma decisão sua",
    "blocked": "Precisamos da sua orientação",
    "delivery": "Entrega pronta para revisão",
    "info": "Aviso da fábrica",
    "finance": "Aviso de custos",
    "kaizen": "Melhoria encontrada",
}


def short_title(title: str, kind: str) -> tuple[str, str]:
    """(title, the words that did not fit): a long title keeps its first clause when that one
    is short enough on its own, otherwise the kind's own title; the full sentence goes to the
    body, so nothing the writer said is lost."""
    title = " ".join((title or "").split())
    if len(title) <= TITLE_MAX:
        return title, ""
    # Only where the first part is a headline on its own: before ", mas" it would say the
    # work is ready and leave out the problem.
    for sep in (": ", " — ", " – ", "; "):
        head = title.split(sep, 1)[0].strip(" ,.;:")
        quoted = head.count("“") != head.count("”") or head.count('"') % 2
        if 12 <= len(head) <= TITLE_MAX and head != title and not quoted:
            return head, title
    return KIND_TITLES.get(str(kind), KIND_TITLES["info"]), title


def with_subject(subject: str, text: str, *, label: str = "História") -> str:
    """The body of a note about one thing: its name on top, then what happened."""
    subject = " ".join((subject or "").split())
    if not subject:
        return text
    return f"{label}: “{subject}”\n\n{text}" if text else f"{label}: “{subject}”"


class MessageStatus(StrEnum):
    PENDING = "pending"
    ANSWERED = "answered"
    # the factory took the question back (story restarted, withdrawn, superseded): it stays in
    # the inbox as history, but it cannot be answered any more
    WITHDRAWN = "withdrawn"
    ARCHIVED = "archived"  # the founder put it away: out of the inbox


class MessageClosed(Exception):
    """An answer to a message that was already answered or withdrawn."""


class Option(BaseModel):
    key: str
    label: str
    description: str = ""
    recommended: bool = False


class Decision(BaseModel):
    """One independent question inside a message (e.g. what to do with a suggested card).
    The founder answers each on its own; the message's own `options` stay the main decision."""

    id: str  # the backlog card it is about
    title: str
    context: str = ""
    options: list[Option] = Field(default_factory=list)
    chosen: str | None = None  # option key, once decided


class Question(BaseModel):
    """One question of a batch the founder answers in one go (plan 15.4: the front-end questions
    before the screens are drawn). Each has its options, one recommended, and room for words."""

    id: str
    text: str
    why: str = ""
    options: list[Option] = Field(default_factory=list)


class FounderAnswer(BaseModel):
    option_key: str | None = None
    text: str | None = None
    decisions: dict[str, str] = Field(default_factory=dict)  # decision id -> option key
    # question id -> the chosen option's key, or the founder's own words (plan 15.4)
    answers: dict[str, str] = Field(default_factory=dict)
    answered_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# Money in founder text is pt-BR: "US$ 1,61", never "US$ 1.61" (tamagotchi SP-025, finding 89:
# the inbox, the cost ceiling and the whole sprint report read dot decimals).
_DOT_MONEY = re.compile(r"((?:US|R)\$\s?\d{1,3}(?:,\d{3})*|(?:US|R)\$\s?\d+)\.(\d{1,4})\b")


def pt_money(text: str) -> str:
    """Write every `US$`/`R$` amount in `text` with a decimal comma (and a dot for thousands)."""

    def fix(m: re.Match[str]) -> str:
        return f"{m.group(1).replace(',', '.')},{m.group(2)}"

    return _DOT_MONEY.sub(fix, text or "")


# A remark about how a text was made, not about its subject: "Esta rodada recuperou…", "o
# rascunho anterior", "a revisão apontou". The rule lived only in the Analyst's prompt and
# GLM-flash ignored it in all 3 versions of tamagotchi SR-008 (SP-025, finding 85).
_BACKSTAGE = re.compile(
    r"\b(?:(?:n?esta|na|da|a|outra)\s+(?:rodada|iteração)"
    r"|(?:rodada|iteração|rascunho|relatório|checagem|revisão)\s+anterior"
    r"|(?:o|do|no)\s+rascunho"
    r"|a\s+(?:revisão|crítica|checagem)\s+(?:apontou|pediu|indicou|levantou|sinalizou)"
    r"|(?:ponto|pendência)\s+(?:aberto|aberta)\s+(?:da|na)\s+(?:revisão|checagem))\b",
    re.I,
)
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")


def backstage_remarks(text: str) -> list[str]:
    """The sentences of `text` that talk about how it was made (rounds, drafts, reviews)."""
    return [
        m.group(0).strip() for m in _SENTENCE.finditer(text or "") if _BACKSTAGE.search(m.group(0))
    ]


def drop_backstage(text: str) -> str:
    """`text` without its backstage sentences; the last resort after a rewrite that kept one."""
    kept = [m.group(0) for m in _SENTENCE.finditer(text or "") if not _BACKSTAGE.search(m.group(0))]
    return re.sub(r"[ \t]{2,}", " ", "".join(kept)).strip()


class FounderMessage(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    factory: str = ""
    story_id: str | None = None
    kind: MessageKind = MessageKind.INFO
    status: MessageStatus = MessageStatus.PENDING
    sender: str = "Master Loompa"
    title: str  # one-sentence summary
    context: str  # simple context
    impact: str = ""  # business impact
    options: list[Option] = Field(default_factory=list)
    decisions: list[Decision] = Field(default_factory=list)  # independent side decisions
    questions: list[Question] = Field(default_factory=list)  # answered together (plan 15.4)
    # a design approval (ADR-0039): the screens to show, as paths under `.loompa/design/`
    screens: list[dict] = Field(default_factory=list)
    # a guided founder step (ADR-0044 §4): `{"step", "links": [{"label", "url"}], "field",
    # "kind", "manual", "missing"}`. The panel shows the links, a field whose value goes straight
    # to the secrets file (never through a model) and a "pronto, verificar" button.
    guide: dict | None = None
    allow_free_text: bool = True
    technical_ref: str | None = None  # pointer to the filtered technical log, never shown inline
    sprint_id: str | None = None  # a note about a sprint opens its report in the Sprints tab
    conversation_id: str | None = None  # a note about a meeting reopens it
    settings_tab: str | None = None  # a note about settings opens that tab ("models", …)
    # screenshots of the page that go with a delivery (`desktop.png`, `mobile.png`), served by
    # the dashboard from the story's shots folder under the hub (ADR-0030)
    images: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    answer: FounderAnswer | None = None
    # the founder's own instruction (ADR-0073): its words, the Master's reading, the validated
    # actions waiting for a confirm, and what was done; owned by `loompa.instructions`
    instruction: dict | None = None
    # when the founder first opened the note, kept here so every browser agrees on what was read
    read_at: datetime | None = None
    # a note about Loompa itself, in every factory's inbox under this id (ADR-0075 §6): read,
    # answered, archived or withdrawn in one, in all
    shared: bool = False

    @model_validator(mode="after")
    def _short_title(self) -> FounderMessage:
        self.title, self.context, self.impact = (
            pt_money(self.title),
            pt_money(self.context),
            pt_money(self.impact),
        )
        for opt in self.options:
            opt.label, opt.description = pt_money(opt.label), pt_money(opt.description)
        self.tidy_title()
        return self

    def name_story(self) -> None:
        """Put the story's id in the title (`story_title`), before it is cut to TITLE_MAX."""
        if self.story_id:
            self.title = story_title(self.title, self.story_id)

    def tidy_title(self) -> None:
        """Keep the title short (`TITLE_MAX`); a longer one opens the body instead. Also run
        after a writer sets `title` on a built message (`EngineContext.inbox`)."""
        title, rest = short_title(self.title, self.kind)
        if rest and rest not in self.context:
            self.context = f"{rest}\n\n{self.context}" if self.context else rest
        self.title = title

    def context_room(self) -> int:
        """How long the body may be once cleaned: a delivery keeps its whole report."""
        return DELIVERY_CHARS if self.kind == MessageKind.DELIVERY else MAX_FOUNDER_CHARS

    @property
    def requires_action(self) -> bool:
        return self.kind in (MessageKind.DECISION, MessageKind.BLOCKED) and (
            self.status == MessageStatus.PENDING
        )

    def executive_audit(self) -> list[ExecutiveViolation]:
        text = "\n".join(
            [
                self.title,
                self.context,
                self.impact,
                *(f"{o.label}\n{o.description}" for o in self.options),
                *(f"{d.title}\n{d.context}" for d in self.decisions),
                *(f"{o.label}\n{o.description}" for d in self.decisions for o in d.options),
                *(f"{q.text}\n{q.why}" for q in self.questions),
                *(f"{o.label}\n{o.description}" for q in self.questions for o in q.options),
            ]
        )
        return audit_executive_text(text)


class ExecutiveViolation(BaseModel):
    rule: str
    excerpt: str


# ----------------------------------------------------------------------------- filters

_TRACEBACK_LINE = re.compile(
    r"^\s*(Traceback \(most recent call last\)|File \".*\", line \d+|at .+\(.+:\d+:\d+\)|\s+\^+\s*$)"
)
_ERROR_CLASS = re.compile(r"\b[A-Z][A-Za-z]+(Error|Exception|Warning)\b(:.*)?")
_HEX_ID = re.compile(r"\b0x[0-9a-fA-F]{6,}\b|\b[0-9a-f]{32,}\b")
_PATH = re.compile(r"(?<![\w/])(/[\w.\-]+){3,}(:\d+)?")
_FILE_LINE = re.compile(r"\b[\w\-/]+\.(py|ts|tsx|js|jsx|go|rs|java|rb):\d+\b")
# A project file named by path or name, without a line ("src/contas/cli.py", "package.json"): contas
# Sprint 2 put "git checkout -- src/contas/cli.py" in a founder option and the audit let it through.
_FILE_NAME = re.compile(
    # a name with more dots ("ciclo_imports.test.js") is one file: matched from its first part,
    # its tail ".test.js" was left behind a placeholder (tamagotchi SF-013's triage, 15/10)
    r"(?<![\w@.])[\w\-]+(?:\.[\w\-]+)*(?:/[\w.\-]+)*\.(?:py|pyi|ts|tsx|js|jsx|mjs|go|rs|java|rb|toml|json|ya?ml|cfg|ini|lock|sql|sh|html|css|webmanifest)\b"
)
# A name from the code: a constant (FAIXA_RETORNO_Y) or a snake_case identifier. Prose in any
# language has no underscore inside a word. A line reference ("linhas 1959-1963") goes with it:
# both reached the founder in a blocked message on 06/10 (SP-010).
_CODE_NAME = re.compile(r"(?<![\w`])`?[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+`?(?![\w`])")
_LINE_REF = re.compile(r",?\s*\b(?:linhas?|lines?)\s+\d+(?:\s*[-–]\s*\d+)?", re.I)
# The noun the writer already put before a name the sanitizer replaced: "o arquivo src/x.js"
# became "o arquivo um arquivo do projeto".
_DOUBLED = re.compile(
    r"\b(?:(o|um|no|do|ao|num|dum)\s+)?(?:arquivo|file)\s+um (arquivo do (?:projeto|sistema))",
    re.I,
)
_ARTICLE = {"no": "num ", "num": "num ", "do": "de um ", "dum": "de um ", "ao": "a um "}


def _undouble(match: re.Match[str]) -> str:
    lead = _ARTICLE.get((match.group(1) or "").lower(), "um ")
    return lead + match.group(2)


_GIT_COMMAND = re.compile(
    r"\bgit (?:checkout|diff|reset|revert|restore|commit|push|pull|merge|rebase|stash|add|log|status)\b"
)
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_TRAILING_NOISE = re.compile(r"\n{3,}")

# The factory's own words, which the founder never needs (masculine nouns, so the article the
# sentence already has still agrees): one list for the audit, the scrubber
# and the factory's jargon detector (plan 8.6.7; a S-041 option said "versão guardada no branch"
# after the detector already knew the word and the audit did not).
TECH_WORDS: dict[str, str] = {
    # the plural keeps its number: "dois commits registrados" became "dois registro registrados"
    # in a delivery note (SP-048, finding 315)
    r"\bworktrees\b": "espaços de trabalho",
    r"\bworktree\b": "espaço de trabalho",
    r"\bbranches\b": "ramos de trabalho",
    r"\bbranch\b": "ramo de trabalho",
    r"\bmerges\b": "envios à versão principal",
    r"\bmerge\b": "envio à versão principal",
    r"\bcommits\b": "registros",
    r"\bcommit\b": "registro",
    r"\bchecklists\b": "roteiros de verificação",
    r"\bchecklist\b": "roteiro de verificação",
    r"\brebase\b": "realinhamento",
    r"\bpytest\b": "testes",
    r"\blint\b": "verificador de estilo",
    r"\bstack ?trace\b": "detalhe técnico",
    r"\bdiffs\b": "comparativos",
    r"\bdiff\b": "comparativo",
    r"\bpull requests\b": "pedidos de revisão",
    r"\bpull request\b": "pedido de revisão",
    r"\bPRs\b": "pedidos de revisão",
    r"\bPR\b": "pedido de revisão",
}
TECH_WORD = re.compile("|".join(TECH_WORDS), re.I)

# Jargon -> plain language (pt-BR and en variants kept short on purpose).
_JARGON: dict[str, str] = {
    # the founder is "o fundador" in every note the factory writes; a model that guessed a gender
    # wrote "a fundadora" (SP-039, finding 262)
    r"\bà fundadora\b": "ao fundador",
    r"\bda fundadora\b": "do fundador",
    r"\bna fundadora\b": "no fundador",
    r"\bpela fundadora\b": "pelo fundador",
    r"\ba fundadora\b": "o fundador",
    r"\bfundadora\b": "fundador",
    # before the single words: "merge conflict" reads better whole
    r"\bmerge conflict\b": "conflito entre versões do código",
    r"\bnull ?pointer\b": "dado ausente",
    r"\bNoneType\b": "dado ausente",
    r"\bsegfault\b": "falha do programa",
    # a noun for a noun: "teste de regressão" became "teste de algo que funcionava deixou de
    # funcionar" in tamagotchi's founder messages (ADR-0036 §8)
    r"\b(?:testes? de regress(?:ão|ões)|regression tests?)\b": "teste contra a volta de defeitos",
    r"\bregressions?\b": "volta de um defeito",
    r"\bregress(?:ão|ões)\b": "volta de um defeito",
    r"\bflaky test\b": "verificação instável",
    r"\bCI pipeline\b": "verificação automática",
    r"\bendpoint\b": "ponto de acesso da API",
    r"\brace condition\b": "conflito de execução simultânea",
    r"\bdeadlock\b": "travamento",
    r"\bOOM\b": "falta de memória",
    r"\b5\d\d\b(?= error)": "erro do servidor",
    # a plan's task ids ("T1") are the factory's bookkeeping, not the founder's (contas Sprint 2:
    # "Bloqueio na criação de arquivo de testes para a tarefa T1")
    r"\btarefa T(\d{1,3})\b": r"tarefa \1",
    r"\bT(\d{1,3})\b": r"tarefa \1",
    **TECH_WORDS,
}

_FORBIDDEN_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "stack_trace",
        re.compile(r"Traceback \(most recent call last\)|^\s*File \".*\", line \d+", re.M),
    ),
    ("raw_exception", re.compile(r"\b[A-Z][A-Za-z]+(Error|Exception)\b:")),
    ("file_line_ref", _FILE_LINE),
    ("file_name", _FILE_NAME),
    ("git_command", _GIT_COMMAND),
    ("absolute_path", re.compile(r"(?<![\w/])/(Users|home|var|tmp|opt)/[\w./\-]+")),
    ("hex_identifier", _HEX_ID),
    ("task_id", re.compile(r"\bT\d{1,3}\b")),
    ("code_name", _CODE_NAME),
    ("line_ref", _LINE_REF),
    ("jargon", TECH_WORD),
    ("terminal_noise", re.compile(r"\$ (pytest|npm|pip|uv|ruff|git) ")),
    ("shell_prompt", re.compile(r"^\s*[\$#>] ", re.M)),
    ("ansi_escape", _ANSI),
]

MAX_FOUNDER_CHARS = 1200
# A delivery's note carries its whole report: what was done, the reservations, whether to accept.
# Cut at 1200 like any note, SF-059's (SP-039) lost the reviewer's high finding and the Deployer's
# "do not accept as it is", and the founder approved a change to the game's first visit.
DELIVERY_CHARS = 6000


def clip(text: str, limit: int) -> str:
    """`text` cut to `limit` at a word boundary, with "…" when cut. A cut in the middle of a word
    reached the founder as "tests/fim_de_jogo_lcd.t", a path the audit no longer recognised, and
    option labels ended in "para a" (12.1)."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    head = text[: limit - 1]
    cut = head.rsplit(" ", 1)[0] if " " in head else head
    return cut.rstrip(" ,;:-—") + "…"


def short_name(text: str, limit: int = 80) -> str:
    """A name cut to `limit` at a word boundary, with no dangling punctuation and no "…": tamagotchi
    E-004 (SP-035, finding 202) was saved as "…pelo navegador (", cut in the middle."""
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    head = text[:limit]
    cut = head.rsplit(" ", 1)[0] if " " in head else head
    return cut.rstrip(" ,;:-—(/[")


def plain_words(text: str) -> str:
    """Only the word-for-word swaps of the filter: a task number ("T1" → "tarefa 1") and the
    team's words ("checklist", "branch") in plain ones. For text a model already wrote for the
    founder: a stack trace, a path or a code name left in it is a rewrite that failed, and the
    audit must still see it, so those are not cleaned here (14.3)."""
    for pattern, plain in _JARGON.items():
        text = re.sub(pattern, plain, text or "", flags=re.I)
    return text


# What the replacements leave behind when several names sat side by side (ADR-0036 §8): "o ciclo
# de imports entre um arquivo do projeto e um arquivo do projeto", "um arquivo do projeto ()",
# "para o um valor do código".
_PLACEHOLDERS = {
    "um arquivo do projeto": "arquivos do projeto",
    "um arquivo do sistema": "arquivos do sistema",
    "um valor do código": "valores do código",
    "um comando técnico": "comandos técnicos",
}
_COUNT = {2: "dois", 3: "três"}
_CONTRACTED = {
    "do": "de ", "da": "de ", "dos": "de ", "das": "de ", "dum": "de ", "duma": "de ",
    "no": "em ", "na": "em ", "nos": "em ", "nas": "em ", "num": "em ", "numa": "em ",
    "ao": "a ", "à": "a ",
}  # fmt: skip
_EMPTY_PARENS = re.compile(r"\s*\(\s*[,;]?\s*\)")


def _tidy(line: str) -> str:
    for one, many in _PLACEHOLDERS.items():
        run = re.compile(rf"{one}(?:(?:,\s*|\s+e\s+|\s+ou\s+){one})+")

        def plural(m: re.Match[str], many: str = many, one: str = one) -> str:
            n = m.group(0).count(one)
            return f"{_COUNT.get(n, 'alguns')} {many}"

        line = run.sub(plural, line)
        # an article the writer had already put before the name: "para o um valor do código"
        line = re.sub(rf"\b(?:o|a|os|as|um|uma)\s+({one})", r"\1", line)
        # ...or a contraction: "bump do um valor do código" (tamagotchi SB-001's title, 13/10)
        line = re.sub(
            rf"\b(do|da|dos|das|no|na|nos|nas|ao|à|num|numa|dum|duma)\s+({one})",
            lambda m, _one=one: _CONTRACTED.get(m.group(1).lower(), "de ") + m.group(2),
            line,
            flags=re.I,
        )
    # a title that opened with the file it is about ("sw.js: start_url …"): the place says nothing
    line = re.sub(r"(^|\]\s|:\s)um arquivo do projeto:\s+", r"\1", line)
    return _EMPTY_PARENS.sub("", line)


# The subject line `with_subject` writes: the story's title is the founder's, and the generic
# swap made "Ler a chave 'contagens_diario'" read "Ler a chave 'um valor do código'" (SP-022,
# finding 38). It is neither rewritten nor audited.
_SUBJECT_LINE = re.compile(r"^(?:História|Pesquisa|Tema): “[^”\n]*”$")


def sanitize_for_founder(text: str, *, max_chars: int = MAX_FOUNDER_CHARS) -> str:
    """Deterministically strip technical noise from `text` for Founder consumption."""
    text = _ANSI.sub("", text or "")
    kept: list[str] = []
    for line in text.splitlines():
        if _TRACEBACK_LINE.match(line):
            continue
        if _SUBJECT_LINE.match(line):
            kept.append(line)
            continue
        line = _ERROR_CLASS.sub("um erro técnico", line)
        line = _FILE_LINE.sub("um arquivo do sistema", line)
        line = _PATH.sub("um arquivo do sistema", line)
        line = _FILE_NAME.sub("um arquivo do projeto", line)
        line = _DOUBLED.sub(_undouble, line)
        line = _LINE_REF.sub("", line)
        line = _CODE_NAME.sub("um valor do código", line)
        line = _GIT_COMMAND.sub("um comando técnico", line)
        line = _HEX_ID.sub("(id)", line)
        for pattern, plain in _JARGON.items():
            line = re.sub(pattern, plain, line, flags=re.I)
        kept.append(_tidy(line).rstrip())
    out = _TRAILING_NOISE.sub("\n\n", "\n".join(kept)).strip()
    if len(out) > max_chars:
        out = out[: max_chars - 1].rsplit(" ", 1)[0] + "…"
    return out


def audit_executive_text(text: str) -> list[ExecutiveViolation]:
    """Return every violation of the executive-language rule found in `text`."""
    violations: list[ExecutiveViolation] = []
    text = "\n".join(line for line in (text or "").splitlines() if not _SUBJECT_LINE.match(line))
    for rule, pattern in _FORBIDDEN_PATTERNS:
        for match in pattern.finditer(text or ""):
            violations.append(ExecutiveViolation(rule=rule, excerpt=match.group(0)[:80]))
    if len(text or "") > MAX_FOUNDER_CHARS * 2:
        violations.append(ExecutiveViolation(rule="too_long", excerpt=f"{len(text)} chars"))
    return violations


# --------------------------------------------------------------------------- composers


def compose_blocked_message(
    *,
    factory: str,
    story_id: str,
    story_title: str,
    reason: str,
    impact: str = "",
    options: list[Option] | None = None,
    technical_ref: str | None = None,
) -> FounderMessage:
    """Standard BLOCKED_AWAITING_INPUT message with sane default options."""
    opts = options or [
        Option(key="retry", label="Tentar novamente com outra abordagem", recommended=True),
        Option(key="skip", label="Deixar para depois (volta ao backlog)"),
        Option(key="drop", label="Cancelar esta entrega"),
    ]
    return FounderMessage(
        factory=factory,
        story_id=story_id,
        kind=MessageKind.BLOCKED,
        title="Precisamos da sua orientação",
        context=with_subject(story_title, sanitize_for_founder(reason)),
        impact=sanitize_for_founder(
            impact or "Enquanto isso, as demais entregas seguem normalmente."
        ),
        options=opts,
        technical_ref=technical_ref,
    )


def compose_decision_message(
    *,
    factory: str,
    story_id: str | None,
    question: str,
    context: str,
    options: list[Option],
    impact: str = "",
) -> FounderMessage:
    return FounderMessage(
        factory=factory,
        story_id=story_id,
        kind=MessageKind.DECISION,
        title=sanitize_for_founder(question, max_chars=160),  # a long one opens the body
        context=sanitize_for_founder(context),
        impact=sanitize_for_founder(impact),
        options=options,
    )


CARD_OPTIONS = ("backlog", "sprint", "drop")


def card_decision(card: dict) -> Decision:
    """The founder's choice about one suggested card (a finding raised while delivering).

    The next sprint is the Sprint Meeting's call (ADR-0018), so a finding never offers it: it
    goes to the backlog (the default), is dropped or, when the story that raised it belongs to
    the running sprint and the sprint still has room for findings (`card["sprint"]`), joins that
    sprint. The backlog is always the recommendation (ADR-0036 §7): recommending the sprint for
    collateral bugs put four findings into tamagotchi SP-013 with one click on "Aprovar", and
    two thirds of three sprints went into the factory's own findings.
    """
    sprint = str(card.get("sprint") or "")
    options = [Option(key="backlog", label="Enviar ao backlog", recommended=True)]
    if sprint:
        options.append(Option(key="sprint", label=f"Incluir neste sprint ({sprint})"))
    options.append(Option(key="drop", label="Ignorar"))
    return Decision(
        id=str(card["id"]),
        title=sanitize_for_founder(f"Achado: {card.get('title', '')}", max_chars=160),
        context=sanitize_for_founder(str(card.get("detail") or ""), max_chars=300),
        options=options,
    )


def compose_delivery_message(
    *,
    factory: str,
    story_id: str,
    story_title: str,
    summary: str,
    pr_url: str | None = None,
    cost_usd: float = 0.0,
    cards: list[dict] | None = None,
    report: str = "",
    advice: str = "",
) -> FounderMessage:
    """The delivery plus, as independent decisions, every card the work suggested. `report` is
    the full account (`delivery_report.render`); with `advice` "hold" the recommended option is
    the request for changes, not the approval."""
    where = (
        f"Pedido de revisão: {pr_url}"
        if pr_url
        else "A entrega está guardada à parte, sem mexer no produto, pronta para inspeção."
    )
    body = sanitize_for_founder(summary)
    if report:
        body = f"{body}\n\n{report}"
    return FounderMessage(
        factory=factory,
        story_id=story_id,
        kind=MessageKind.DELIVERY,
        title="Entrega pronta para revisão",
        context=with_subject(story_title, body),
        impact=f"{where} Custo desta entrega: US$ {cost_usd:.2f}.",
        options=[
            Option(key="approve", label="Aprovar e liberar", recommended=advice != "hold"),
            Option(key="changes", label="Pedir ajustes", recommended=advice == "hold"),
        ],
        decisions=[card_decision(c) for c in cards or []],
    )


def compose_research_message(
    *,
    factory: str,
    story_id: str,
    story_title: str,
    summary: str,
    recommendation: str,
    limitations: list[str],
    sources: int,
    cost_usd: float = 0.0,
    cards: list[dict] | None = None,
    concerns: str = "",
    sender: str = "Analyst Loompa",
) -> FounderMessage:
    """A finished research: what was found, what we recommend, what we could not check, plus
    every follow-up the research suggests as its own decision."""
    # room for whole sentences: every section of SR-003's message ended in "…" (ADR-0063 §8)
    parts = [sanitize_for_founder(summary, max_chars=900)]
    if recommendation.strip():
        parts.append("Recomendação: " + sanitize_for_founder(recommendation, max_chars=600))
    if limitations:
        parts.append("Limitações: " + sanitize_for_founder(" ".join(limitations), max_chars=450))
    if concerns.strip():
        parts.append("Ressalvas da revisão: " + sanitize_for_founder(concerns, max_chars=350))
    cited = f"{sources} fonte(s) verificada(s). " if sources else ""
    return FounderMessage(
        factory=factory,
        story_id=story_id,
        kind=MessageKind.DELIVERY,
        sender=sender,
        title="Pesquisa pronta",
        context=with_subject(story_title, "\n\n".join(p for p in parts if p), label="Pesquisa"),
        impact=(
            "Nada foi alterado no produto. O relatório completo, com as fontes, está na história "
            f"no painel. {cited}Custo desta pesquisa: US$ {cost_usd:.2f}."
        ),
        options=[
            Option(key="approve", label="Aprovar a pesquisa", recommended=True),
            Option(key="changes", label="Pedir mais aprofundamento"),
        ],
        decisions=[card_decision(c) for c in cards or []],
    )


# Generic titles of notes about a story, with the story's id where it reads naturally (Founder,
# 25/10: "SF-031 pronta para revisão", not "Entrega pronta para revisão"); any other title stays,
# and the inbox shows the id as a tag before it. Either way the id links to the story.
_STORY_TITLES: list[tuple[re.Pattern[str], str]] = [
    # pt-BR
    (re.compile(r"^Entrega pronta para revisão(?::.*)?$"), "{sid} pronta para revisão"),
    (re.compile(r"^Telas para aprovar$"), "Telas de {sid} para aprovar"),
    (re.compile(r"^Pesquisa pronta(?::.*)?$"), "Pesquisa de {sid} pronta"),
    (re.compile(r"^Parte do pedido ficou para depois$"), "Parte de {sid} ficou para depois"),
    (
        re.compile(r"^A especificação ainda não cobre o pedido$"),
        "A especificação de {sid} ainda não cobre o pedido",
    ),
    (re.compile(r"^(\d+ perguntas?) antes das telas$"), "\\1 antes das telas de {sid}"),
    (re.compile(r"^Custo passou do teto(.*)$"), "Custo de {sid} passou do teto\\1"),
    (re.compile(r"^Custo passou do previsto(.*)$"), "Custo de {sid} passou do previsto\\1"),
    (re.compile(r"^Precisamos da sua orientação(?: em .*)?$"), "{sid} precisa da sua orientação"),
    (re.compile(r"^O mesmo problema voltou$"), "O mesmo problema voltou em {sid}"),
    (re.compile(r"^Uma base desta história saiu do sprint$"), "Uma base de {sid} saiu do sprint"),
    # en
    (re.compile(r"^Delivery ready for review(?::.*)?$", re.I), "{sid} ready for review"),
    (re.compile(r"^Screens to approve$", re.I), "{sid} screens to approve"),
    (re.compile(r"^Research ready(?::.*)?$", re.I), "Research on {sid} ready"),
    (re.compile(r"^Part of request deferred$", re.I), "Part of {sid} deferred"),
    (
        re.compile(r"^Specification does not cover request$", re.I),
        "Specification of {sid} does not cover request",
    ),
    (re.compile(r"^Need your guidance(?: in .*)?$", re.I), "{sid} needs your guidance"),
    (re.compile(r"^Same issue returned$", re.I), "Same issue returned in {sid}"),
    (re.compile(r"^Cost exceeded ceiling(.*)$", re.I), "Cost of {sid} exceeded ceiling\\1"),
    # es
    (re.compile(r"^Entrega lista para revisión(?::.*)?$", re.I), "{sid} lista para revisión"),
    (re.compile(r"^Pantallas para aprobar$", re.I), "Pantallas de {sid} para aprobar"),
    (re.compile(r"^Investigación lista(?::.*)?$", re.I), "Investigación de {sid} lista"),
    (re.compile(r"^Parte del pedido quedó para después$", re.I), "Parte de {sid} quedó para después"),
    (re.compile(r"^Necesitamos su orientación(?: en .*)?$", re.I), "{sid} necesita su orientación"),
    (re.compile(r"^El mismo problema volvió$", re.I), "El mismo problema volvió en {sid}"),
    (re.compile(r"^El costo superó el límite(.*)$", re.I), "El costo de {sid} superó el límite\\1"),
]


def story_title(title: str, sid: str) -> str:
    """`title` naming the story `sid` where it reads naturally (a known generic title reworded);
    any other title is kept, and the inbox shows the id as a tag beside it."""
    if not sid or re.search(rf"\b{re.escape(sid)}\b", title):
        return title
    for pattern, template in _STORY_TITLES:
        if pattern.match(title):
            return pattern.sub(template.replace("{sid}", sid), title)
    return title

