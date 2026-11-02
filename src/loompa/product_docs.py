"""Product documents (ADR-0080): what changes in the conversation and what becomes a card.

Two kinds of document:
- **direction** (A): what the factory knows about the product and reads to decide — the company
  documents (`.loompa/company/*.md`), the constitution and the product decisions
  (`.loompa/decisions/produto/PD-NNN-*.md`). The founder changes them in a conversation: the host
  proposes a `doc_edit` per section, the founder applies it, and the file, its version line, a
  commit and the memory index change at once.
- **deliverable** (B): what leaves the factory (terms, contracts, landing texts, ads, guides).
  They stay `docs` cards on the documentation route (ADR-0052).

Boundary: a document that leaves the factory (published, signed, sent, inside the product) is B;
one only the factory reads is A.

The document holds only its current state and one version line; every version is a commit, and
the why is a product decision record. History inside the text would be read as a rule.
"""

from __future__ import annotations

import re
import subprocess
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from loompa.company import BY_KIND, DOCS, company_dir

CONSTITUTION = "constitution"
DECISIONS_DIR = Path("decisions") / "produto"
# the direction documents a conversation edits: the company's and the constitution
DIRECTION_DOCS: tuple[str, ...] = (*BY_KIND, CONSTITUTION)
TITLES_PT: dict[str, str] = {
    "business": "Modelo de negócio",
    "customer": "Cliente ideal",
    "positioning": "Posicionamento",
    "brand": "Voz da marca",
    "pricing": "Preço",
    "glossary": "Glossário do domínio",
    "competitors": "Concorrentes e alternativas",
    "hypotheses": "Hipóteses",
    "marketing": "Plano de marketing",
    CONSTITUTION: "Constituição",
}
MAX_SECTION_CHARS = 6000
MAX_SECTIONS = 8
_VERSION = re.compile(r"^_Versão (\d+) · ([^_]*)_\s*$")
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


class DocEditError(ValueError):
    """An edit that cannot be applied: the text changed since it was proposed, an unknown
    document, a section that is not there. The message is the founder's, in pt-BR."""


def rel_path(doc: str) -> str:
    """The document's path under `.loompa/`."""
    if doc == CONSTITUTION:
        return "constitution.md"
    return f"company/{BY_KIND[doc].file}"


def doc_file(loompa: Path, doc: str) -> Path:
    if doc == CONSTITUTION:
        return loompa / "constitution.md"
    return company_dir(loompa) / BY_KIND[doc].file


def read(loompa: Path, doc: str) -> str:
    try:
        return doc_file(loompa, doc).read_text(encoding="utf-8")
    except OSError:
        return ""


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c)).strip()


# --- the boundary (D1) ---------------------------------------------------------------------

# the words that name a direction document in a request; the file names are always there
_NAMES: dict[str, tuple[str, ...]] = {
    "business": ("modelo de negocio", "lean canvas", "business model"),
    "customer": ("cliente ideal", "ideal customer", "persona"),
    "positioning": ("posicionamento", "positioning"),
    "brand": ("voz da marca", "brand voice"),
    "pricing": ("documento de preco", "pricing"),
    "glossary": ("glossario", "glossary"),
    "competitors": ("concorrentes", "competitors"),
    "hypotheses": ("hipoteses", "hypotheses"),
    "marketing": ("plano de marketing", "marketing plan"),
    CONSTITUTION: ("constituicao", "constitution"),
}


def direction_target(text: str) -> str | None:
    """The direction document a request names, or None. A request that also names a deliverable
    (terms, a page, a guide) is not taken for one: the deliverable is the card."""
    folded = _fold(text)
    for doc in DIRECTION_DOCS:
        file = "constitution.md" if doc == CONSTITUTION else BY_KIND[doc].file
        if file in folded or any(n in folded for n in _NAMES.get(doc, ())):
            if any(w in folded for w in DELIVERABLE_WORDS):
                return None
            return doc
    return None


DELIVERABLE_WORDS = (
    "termos de uso",
    "politica de privacidade",
    "contrato",
    "landing",
    "pagina",
    "site",
    "anuncio",
    "e-mail",
    "email",
    "guia",
    "manual",
    "faq",
    "texto da loja",
    "post",
)


def is_direction_path(rel: str) -> bool:
    """Whether a path under `.loompa/` is a direction document (contracts are deliverables)."""
    rel = rel.lstrip("/").removeprefix(".loompa/")
    if rel == "constitution.md" or rel.startswith(str(DECISIONS_DIR) + "/"):
        return True
    return rel.startswith("company/") and "/" not in rel.removeprefix("company/")


# --- sections (D2) -------------------------------------------------------------------------


@dataclass
class Section:
    heading: str  # "" for the text before the first heading
    level: int
    start: int  # line index of the heading (or 0)
    end: int  # line index after the section's last line


def _body_lines(lines: list[str]) -> int:
    """Where the document's body starts: after its version line, if any."""
    return 1 if lines and _VERSION.match(lines[0]) else 0


def sections(text: str) -> list[Section]:
    lines = text.splitlines()
    first = _body_lines(lines)
    heads = [
        (i, len(m.group(1)), m.group(2))
        for i, line in enumerate(lines)
        if i >= first and (m := _HEADING.match(line))
    ]
    out = []
    if not heads or heads[0][0] > first:
        out.append(Section("", 0, first, heads[0][0] if heads else len(lines)))
    # a section is its heading and its own text, up to the next heading of any level: an edit
    # of the title never carries the whole document, and a subsection is edited by its own name
    for n, (i, level, title) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        out.append(Section(title, level, i, end))
    return out


def find(text: str, heading: str) -> Section | None:
    want = _fold(heading.lstrip("#"))
    return next((s for s in sections(text) if _fold(s.heading) == want), None)


def section_text(text: str, s: Section) -> str:
    return "\n".join(text.splitlines()[s.start : s.end]).strip("\n")


def prepare(text: str, raw: list[Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """The model's sections, each with the current text as `before` read from the file (never
    the model's copy), and what was refused. A section is `{heading, after}`; an empty `after`
    removes it only with `remove: true`; a heading not in the file is a new section."""
    out, refused = [], []
    for item in raw[:MAX_SECTIONS]:
        if not isinstance(item, dict):
            continue
        heading = str(item.get("heading") or "").strip().lstrip("#").strip()
        after = str(item.get("after") or "").strip("\n")
        remove = item.get("remove") is True
        if len(after) > MAX_SECTION_CHARS:
            refused.append(f"a seção “{heading}” passou do tamanho de uma seção")
            continue
        found = find(text, heading) if heading or text.strip() else None
        before = section_text(text, found) if found else ""
        if not after and not remove:
            refused.append(f"a seção “{heading or 'abertura'}” veio sem o texto novo")
            continue
        if remove and not found:
            refused.append(f"a seção “{heading}” não existe para ser removida")
            continue
        if after and found and found.heading and not _HEADING.match(after.splitlines()[0]):
            # the model wrote the body only: the heading stays as it was
            after = text.splitlines()[found.start] + "\n" + after
        if after and not found and heading and not _HEADING.match(after.splitlines()[0]):
            after = f"## {heading}\n{after}"
        if after.strip() == before.strip():
            continue  # nothing changes
        out.append({"heading": heading, "before": before, "after": "" if remove else after})
    return out, refused


def version_of(text: str) -> int:
    lines = text.splitlines()
    m = _VERSION.match(lines[0]) if lines else None
    return int(m.group(1)) if m else 0


def apply_sections(text: str, edits: list[dict[str, Any]]) -> str:
    """The text with each section replaced, added or removed. Raises `DocEditError` when a
    section's current text is no longer the `before` the founder saw."""
    for e in edits:
        heading, before, after = e["heading"], e["before"], e["after"]
        lines = text.splitlines()
        found = find(text, heading) if (heading or before) else None
        current = section_text(text, found) if found else ""
        if current.strip() != before.strip():
            raise DocEditError(
                f"A seção “{heading or 'abertura'}” mudou depois da proposta. Peça a edição de novo."
            )
        if found is None:
            text = text.rstrip("\n") + "\n\n" + after.strip("\n") + "\n"
            continue
        new = after.strip("\n").splitlines() if after else []
        if new and found.end < len(lines):
            new.append("")  # a blank line before the next heading
        while not after and found.end < len(lines) and not lines[found.end].strip():
            found.end += 1  # a removed section takes its trailing blank lines along
        lines[found.start : found.end] = new
        text = "\n".join(lines).rstrip("\n") + "\n"
    return text


def stamp(text: str, version: int, conversation: str, at: datetime | None = None) -> str:
    """The text with its one version line on top (replacing the old one)."""
    at = at or datetime.now(UTC)
    lines = text.splitlines()
    body = lines[_body_lines(lines) :]
    where = f" · {conversation}" if conversation else ""
    head = f"_Versão {version} · {at.strftime('%d/%m/%Y')}{where}_"
    return head + "\n" + "\n".join(body).rstrip("\n") + "\n"


def removed_words(edits: list[dict[str, Any]]) -> list[str]:
    """The words a change took out (in a `before`, in no `after`): what the impact check looks
    for in cards, epics and other documents. Long words first, at most 12."""
    after = _fold(" ".join(e["after"] for e in edits))
    words: list[str] = []
    for e in edits:
        for w in re.findall(r"[\wÀ-ÿ][\wÀ-ÿ-]{3,}", e["before"]):
            f = _fold(w)
            if f not in after and f not in STOP and f not in (_fold(x) for x in words):
                words.append(w)
    phrases = []
    for e in edits:  # two-word names ("Play Store") count as one term
        for m in re.finditer(r"\b([A-ZÀ-Ý][\wÀ-ÿ]+ [A-ZÀ-Ý][\wÀ-ÿ]+)\b", e["before"]):
            if _fold(m.group(1)) not in after:
                phrases.append(m.group(1))
    out = list(dict.fromkeys(phrases + sorted(words, key=len, reverse=True)))
    return out[:12]


STOP = frozenset(
    [
        "para",
        "pelo",
        "pela",
        "como",
        "mais",
        "menos",
        "quando",
        "onde",
        "sobre",
        "entre",
        "depois",
        "antes",
        "esta",
        "este",
        "isso",
        "essa",
        "esse",
        "cada",
        "todo",
        "toda",
        "todos",
        "todas",
        "sera",
        "seria",
        "pode",
        "podem",
        "deve",
        "devem",
        "muito",
        "muita",
        "tambem",
        "ainda",
        "nosso",
        "nossa",
        "seus",
        "suas",
        "with",
        "that",
        "this",
        "from",
        "have",
        "will",
        "would",
        "the",
        "and",
    ]
)


# --- product decisions (D4) ----------------------------------------------------------------


def decisions_dir(loompa: Path) -> Path:
    return loompa / DECISIONS_DIR


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _fold(text)).strip("-")[:48] or "decisao"


def decision_files(loompa: Path) -> list[Path]:
    return sorted(decisions_dir(loompa).glob("PD-*.md"))


def next_decision_id(loompa: Path) -> str:
    nums = [int(m.group(1)) for p in decision_files(loompa) if (m := re.match(r"PD-(\d+)", p.name))]
    return f"PD-{(max(nums) + 1 if nums else 1):03d}"


def write_decision(
    loompa: Path,
    *,
    title: str,
    context: str,
    decision: str,
    docs: list[tuple[str, int]],
    conversation: str,
    supersedes: str = "",
    at: datetime | None = None,
) -> Path:
    """A product decision record (short ADR form). `docs`: (document, version) it changed."""
    at = at or datetime.now(UTC)
    pid = next_decision_id(loompa)
    folder = decisions_dir(loompa)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{pid}-{_slug(title)}.md"
    changed = "\n".join(f"- {TITLES_PT.get(d, d)} (`{rel_path(d)}`), versão {v}" for d, v in docs)
    path.write_text(
        f"# {pid} — {title}\n\n"
        f"- Status: vigente\n- Data: {at.strftime('%d/%m/%Y')}\n- Conversa: {conversation or '—'}\n"
        + (f"- Substitui: {supersedes}\n" if supersedes else "")
        + f"\n## Contexto\n{context.strip() or '—'}\n\n## Decisão\n{decision.strip()}\n\n"
        f"## Documentos alterados\n{changed or '—'}\n\n## Consequências\n"
        "- Os agentes passam a ler a versão nova dos documentos acima.\n",
        encoding="utf-8",
    )
    if supersedes:
        supersede(loompa, supersedes, pid)
    return path


def supersede(loompa: Path, old: str, new: str) -> bool:
    """An older decision is never deleted: its status says what replaced it."""
    for p in decision_files(loompa):
        if p.name.startswith(f"{old}-") or p.stem == old:
            text = p.read_text(encoding="utf-8")
            text = re.sub(
                r"^- Status: .*$", f"- Status: substituída por {new}", text, count=1, flags=re.M
            )
            p.write_text(text, encoding="utf-8")
            return True
    return False


def decisions(loompa: Path) -> list[dict[str, str]]:
    out = []
    for p in decision_files(loompa):
        text = p.read_text(encoding="utf-8")
        title = text.splitlines()[0].lstrip("# ").strip() if text else p.stem
        status = re.search(r"^- Status: (.*)$", text, re.M)
        out.append(
            {
                "id": p.name[:6],
                "title": title,
                "status": status.group(1) if status else "",
                "path": str(DECISIONS_DIR / p.name),
            }
        )
    return out


# --- history (D7) --------------------------------------------------------------------------


def history(root: Path, rel: str, limit: int = 30) -> list[dict[str, str]]:
    """The document's versions from git, newest first: commit, date, message."""
    try:
        out = subprocess.run(
            ["git", "log", f"-n{limit}", "--format=%h%x1f%cI%x1f%s", "--", rel],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return []
    rows = []
    for line in out.splitlines():
        sha, at, subject = (line.split("\x1f") + ["", ""])[:3]
        rows.append({"sha": sha, "at": at, "message": subject})
    return rows


def at_version(root: Path, rel: str, sha: str) -> str | None:
    """The document's text at a commit, or None."""
    if not re.fullmatch(r"[0-9a-f]{4,40}", sha):
        return None
    try:
        return subprocess.run(
            ["git", "show", f"{sha}:{rel}"], cwd=root, capture_output=True, text=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None


def whole_edit(current: str, target: str) -> list[dict[str, Any]]:
    """A restore as section edits: every section of `target` that differs, and every section of
    `current` that `target` does not have, removed."""
    edits: list[dict[str, Any]] = []
    have = {_fold(s.heading): section_text(current, s) for s in sections(current)}
    want = {_fold(s.heading): (s.heading, section_text(target, s)) for s in sections(target)}
    for key, (heading, text) in want.items():
        if have.get(key, "").strip() != text.strip():
            edits.append({"heading": heading, "before": have.get(key, ""), "after": text})
    for s in sections(current):
        if _fold(s.heading) not in want and s.heading:
            edits.append({"heading": s.heading, "before": section_text(current, s), "after": ""})
    return edits


def all_docs() -> list[dict[str, str]]:
    """The direction documents, for the panel and the prompts."""
    return [
        {"doc": d, "title": TITLES_PT[d], "path": rel_path(d)}
        for d in (*(x.kind for x in DOCS), CONSTITUTION)
    ]
