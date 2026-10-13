"""Linha de base da Fase 20 (plano 20.0, 20.18): mede uma fábrica e imprime um relatório em markdown.

Uso:  uv run python scripts/linha_de_base_fase20.py "<pasta da fábrica>" [...]

Lê `.loompa/state.db` em modo somente leitura e o repositório da fábrica com `git ls-files`.
Nada é gravado. O resultado é a foto antes de mudar (20.0) e a mesma conta depois (20.18):
rodar de novo com as mesmas pastas e comparar.

Definições (escritas aqui para que as contas de antes e de depois sejam as mesmas):
- devolução por revisão: `*.rejected / (*.approved + *.rejected)` pelos eventos da fábrica; no
  Inspector, `FAIL / todos os veredictos`. Cada rejeição conta uma rodada, não uma história.
- teste × produto: linhas dos arquivos rastreados pelo git; teste é caminho com `test`/`tests`,
  `*.test.*`, `*.spec.*` ou `test_*.py`; produto é o resto entre as extensões de código.
- helpers de teste duplicados: nomes de função definidos em testes de 3 ou mais arquivos
  diferentes (`def`, `function` e `const x = (…) =>` nos testes).
- custo do Kaizen: cards com `origin = kaizen`, separados por palavras do título e da descrição
  em "teste", "fluxo" (processo, registros, lições, specs) ou "produto", pelo título. É heurística: a
  amostra manual (20.0) vale mais que a classificação; o script mostra os títulos para conferir.
"""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

CODE_EXT = {
    ".py",
    ".js",
    ".mjs",
    ".cjs",
    ".jsx",
    ".ts",
    ".tsx",
    ".vue",
    ".css",
    ".html",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".rb",
    ".php",
    ".swift",
    ".dart",
    ".c",
    ".cc",
    ".cpp",
    ".h",
}
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__)/|\.(test|spec)\.[a-z]+$|(^|/)test_[^/]*\.py$")
DEFS = [
    re.compile(r"^\s*def\s+([A-Za-z_]\w*)\s*\("),  # python
    re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_]\w*)\s*\("),  # js
    re.compile(r"^\s*(?:export\s+)?const\s+([A-Za-z_]\w*)\s*=\s*(?:async\s+)?\("),  # js arrow
]
TEST_WORDS = re.compile(
    r"\b(test\w*|fixture|mock\w*|helper|suíte|suite|spec de teste|cobertura)\b", re.I
)
FLOW_WORDS = re.compile(
    r"\b(processo|registro|registros|lição|lições|learnings?|spec|specs|constitui\w*|"
    r"\.loompa|documento|documentos|fábrica|fabrica|encerramento|revisão)\b",
    re.I,
)
REVIEWS = {  # label -> (approved event, rejected event)
    "spec": ("spec.approved", "spec.rejected"),
    "plano": ("plan.approved", "plan.rejected"),
    "pesquisa": ("research.approved", "research.rejected"),
    "documento": ("docs.approved", "docs.rejected"),
    "compliance": ("compliance.approved", "compliance.rejected"),
}


def connect_ro(db: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


def review_rates(conn: sqlite3.Connection) -> list[str]:
    counts = dict(conn.execute("SELECT type, COUNT(*) FROM events GROUP BY type").fetchall())
    rows = ["| Revisão | Aprovadas | Devolvidas | Taxa de devolução |", "|---|---:|---:|---:|"]
    for label, (ok, no) in REVIEWS.items():
        a, r = counts.get(ok, 0), counts.get(no, 0)
        rate = f"{r / (a + r):.0%}" if a + r else "—"
        rows.append(f"| {label} | {a} | {r} | {rate} |")
    verdicts = Counter(
        json.loads(p or "{}").get("verdict", "?")
        for (p,) in conn.execute("SELECT payload_json FROM events WHERE type='inspector.verdict'")
    )
    total = sum(verdicts.values())
    fail = verdicts.get("FAIL", 0)
    if total:
        ok = total - fail
        rows.append(
            f"| Inspector | {ok} (com ressalvas: {verdicts.get('CONCERNS', 0)}) | {fail} | "
            f"{fail / total:.0%} |"
        )
    else:
        rows.append("| Inspector | — | — | — |")
    return rows


def repo_lines(folder: Path) -> tuple[int, int]:
    files = subprocess.run(
        ["git", "-C", str(folder), "ls-files"], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    test = prod = 0
    for rel in files:
        path = folder / rel
        if Path(rel).suffix not in CODE_EXT or not path.is_file():
            continue
        lines = sum(1 for _ in path.open("rb"))
        if TEST_PATH.search(rel):
            test += lines
        else:
            prod += lines
    return test, prod


def duplicated_helpers(folder: Path, top: int = 8) -> list[tuple[str, int]]:
    where: dict[str, set[str]] = defaultdict(set)
    files = subprocess.run(
        ["git", "-C", str(folder), "ls-files"], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    for rel in files:
        if Path(rel).suffix not in CODE_EXT or not TEST_PATH.search(rel):
            continue
        try:
            text = (folder / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            for pattern in DEFS:
                m = pattern.match(line)
                if m:
                    where[m.group(1)].add(rel)
    shared = [(name, len(paths)) for name, paths in where.items() if len(paths) >= 3]
    return sorted(shared, key=lambda t: -t[1])[:top]


def kaizen_split(conn: sqlite3.Connection) -> tuple[list[str], list[str]]:
    rows = conn.execute(
        "SELECT id, title, description, stage, cost_usd FROM stories WHERE origin='kaizen'"
    ).fetchall()
    cost: Counter[str] = Counter()
    count: Counter[str] = Counter()
    examples: dict[str, list[str]] = defaultdict(list)
    stages: Counter[str] = Counter(stage for *_, stage, _ in rows)
    for sid, title, _description, _stage, usd in rows:
        text = str(title or "")  # the title only: a description quotes the review's whole rubric
        if TEST_WORDS.search(text):
            kind = "teste"
        elif FLOW_WORDS.search(text):
            kind = "fluxo"
        else:
            kind = "produto"
        cost[kind] += usd or 0
        count[kind] += 1
        if len(examples[kind]) < 4:
            examples[kind].append(f"{sid} {title[:90]}")
    lines = ["| Classe | Cards | Custo US$ |", "|---|---:|---:|"]
    for kind in ("produto", "teste", "fluxo"):
        lines.append(f"| {kind} | {count[kind]} | {cost[kind]:.2f} |")
    total = sum(cost.values())
    lines.append(f"| **total Kaizen** | {len(rows)} | {total:.2f} |")
    stage_line = ", ".join(f"{s}: {n}" for s, n in sorted(stages.items()))
    detail = [f"Estados dos cards Kaizen: {stage_line or '—'}."]
    for kind in ("produto", "teste", "fluxo"):
        detail.extend(f"- {kind}: {e}" for e in examples[kind])
    return lines, detail


def origin_costs(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT origin, COUNT(*), SUM(cost_usd) FROM stories GROUP BY origin ORDER BY 3 DESC"
    ).fetchall()
    out = ["| Origem | Histórias | Custo US$ |", "|---|---:|---:|"]
    out += [f"| {o or '—'} | {n} | {(c or 0):.2f} |" for o, n, c in rows]
    return out


def learnings_state(conn: sqlite3.Connection, folder: Path) -> list[str]:
    kinds = dict(conn.execute("SELECT kind, COUNT(*) FROM learnings GROUP BY kind").fetchall())
    md = folder / ".loompa" / "learnings.md"
    size = md.stat().st_size if md.exists() else 0
    lines = md.read_text(encoding="utf-8", errors="replace").count("\n") if md.exists() else 0
    return [
        f"- `learnings.md`: {lines} linhas, {size / 1024:.0f} KB (cresce sem poda).",
        "- Linhas na tabela `learnings` por tipo: "
        + ", ".join(f"{k}: {n}" for k, n in sorted(kinds.items())),
    ]


def report(folder: Path) -> str:
    db = folder / ".loompa" / "state.db"
    out = [f"## {folder.name}", ""]
    if not db.exists():
        return "\n".join(out + [f"Sem `.loompa/state.db` em {folder}."])
    conn = connect_ro(db)
    try:
        out += ["### Devolução por revisão", "", *review_rates(conn), ""]
        test, prod = repo_lines(folder)
        ratio = f"{test / prod:.1f}×" if prod else "—"
        out += [
            "### Proporção teste × produto",
            "",
            f"Teste: {test:,} linhas · produto: {prod:,} linhas · proporção {ratio}.",
            "",
            "### Helpers de teste duplicados (definidos em 3+ arquivos)",
            "",
        ]
        helpers = duplicated_helpers(folder)
        out += [f"- `{name}`: {n} arquivos" for name, n in helpers] or ["- nenhum"]
        split, detail = kaizen_split(conn)
        out += ["", "### Custo do Kaizen por classe (heurística)", "", *split, ""]
        out += [*detail, "", "### Custo por origem", "", *origin_costs(conn), ""]
        out += ["### Aprendizados", "", *learnings_state(conn, folder)]
    finally:
        conn.close()
    return "\n".join(out)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    print("# Linha de base da Fase 20\n")
    for arg in argv:
        print(report(Path(arg).expanduser().resolve()))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
