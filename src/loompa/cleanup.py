"""House cleaning in an existing repository: inventory at the opening, cleaning only after the
base is green (plan 27.4, 27.3.13).

At the opening nothing is moved or deleted: a deterministic read (no model) of what the
repository already carries, in three buckets the founder sees in one note:

- certainly junk: leftovers (`*.bak`, `*.orig`, "cópia de", `old/`, a committed `dist/`) and exact
  duplicates;
- probably dead: files nothing in the repository names, which may still be served by URL or run
  by hand (only the founder knows);
- organization: folders that mix naming conventions.

The full list goes to `.loompa/cleanup-inventory.md` (paths are not founder text). Cleaning is
offered only once the base ran green and the run contract exists (a move with no safety net
proves nothing), as normal cards, and only on the founder's answer. Reorganizing is never
proposed here: a folder becomes a story of its own when sprints show the factory tripping on it.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any

from loompa.comms import FounderAnswer, FounderMessage, MessageKind, Option

REF = "cleanup:inventory"
REPORT = "cleanup-inventory.md"
MAX_FILES = 4000
MAX_TEXT = 400_000  # bytes read per file to look for references
LEFTOVER_NAME = re.compile(
    r"(\.(bak|orig|old|tmp|swp)$|~$|^copy of |^c[óo]pia de |\(\d+\)\.\w+$|[._-](old|backup|copy)\.\w+$)",
    re.I,
)
LEFTOVER_DIRS = {"old", "backup", "backups", "bak", "_old", "deprecated"}
BUILD_DIRS = {"dist", "build", "out", ".next", "coverage"}
JUNK_NAMES = {".ds_store", "thumbs.db"}
# never "probably dead": what tools read by name, entry points, docs and tests
KEEP = re.compile(
    r"(^|/)(readme|license|changelog|contributing|index|main|app|server|manage|setup|"
    r"conftest|__init__|__main__|favicon|robots|sitemap|manifest|procfile|dockerfile)[^/]*$"
    r"|(^|/)(tests?|__tests__|spec|docs?|\.github|\.loompa|migrations|alembic)/"
    r"|\.(md|txt|json|ya?ml|toml|lock|cfg|ini|env\w*|rules|sql)$",
    re.I,
)
TEXT_SUFFIXES = {
    ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".vue", ".svelte", ".html", ".css",
    ".scss", ".json", ".yml", ".yaml", ".toml", ".md", ".sh", ".go", ".rs", ".rb", ".php",
    ".java", ".kt", ".swift", ".dart", ".cfg", ".ini", ".txt", ".xml", ".sql",
}  # fmt: skip
DEAD_CANDIDATE = TEXT_SUFFIXES | {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico"}


def _tracked(root: Path) -> list[str]:
    try:
        out = subprocess.run(
            ["git", "ls-files", "-z"], cwd=root, capture_output=True, text=True, timeout=60
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [p for p in out.split("\0") if p][:MAX_FILES]


def inventory(root: Path) -> dict[str, Any]:
    """The three buckets, each a list of {path, why}. Reads only."""
    root = Path(root)
    files = [p for p in _tracked(root) if not p.startswith(".loompa/") and (root / p).is_file()]
    junk: list[dict[str, str]] = []
    for p in files:
        parts = p.lower().split("/")
        if parts[-1] in JUNK_NAMES:
            junk.append({"path": p, "why": "arquivo do sistema operacional"})
        elif LEFTOVER_NAME.search(parts[-1]):
            junk.append({"path": p, "why": "cópia ou resto de edição"})
        elif any(d in LEFTOVER_DIRS for d in parts[:-1]):
            junk.append({"path": p, "why": "pasta de coisas antigas"})
        elif parts[0] in BUILD_DIRS and len(parts) > 1:
            junk.append({"path": p, "why": "resultado de build guardado no histórico"})
    seen_junk = {j["path"] for j in junk}

    by_hash: dict[str, list[str]] = defaultdict(list)
    texts: dict[str, str] = {}
    for p in files:
        path = root / p
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if len(data) > 64 and not p.endswith((".lock", "__init__.py")):
            by_hash[hashlib.sha1(data).hexdigest()].append(p)
        if path.suffix.lower() in TEXT_SUFFIXES:
            texts[p] = data[:MAX_TEXT].decode("utf-8", "ignore")
    corpus = "\n".join(texts.values())

    def cited(p: str) -> int:
        stem = Path(p).stem
        return len(re.findall(rf"\b{re.escape(stem)}\b", corpus)) if len(stem) >= 3 else 0

    for same in by_hash.values():
        if len(same) > 1:
            # the copy the rest of the repository uses stays: not a leftover by name, the most
            # cited, then the shallowest
            keep, *copies = sorted(
                same, key=lambda x: (x in seen_junk, -cited(x), x.count("/"), len(x))
            )
            for c in copies:
                if c not in seen_junk:
                    junk.append({"path": c, "why": f"cópia idêntica de {keep}"})
                    seen_junk.add(c)

    dead: list[dict[str, str]] = []
    for p in files:
        if p in seen_junk or KEEP.search(p) or Path(p).suffix.lower() not in DEAD_CANDIDATE:
            continue
        name, stem = Path(p).name, Path(p).stem
        own = texts.get(p, "")
        # named anywhere else, with or without its extension (an import drops it)
        hits = corpus.count(name) - own.count(name)
        if hits <= 0 and len(stem) >= 4:
            hits = len(re.findall(rf"\b{re.escape(stem)}\b", corpus)) - len(
                re.findall(rf"\b{re.escape(stem)}\b", own)
            )
        if hits <= 0:
            dead.append({"path": p, "why": "nenhum outro arquivo do repositório cita este"})

    styles: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for p in files:
        folder, stem = str(Path(p).parent), Path(p).stem
        if "_" in stem and stem.lower() == stem:
            styles[folder]["snake"] += 1
        elif "-" in stem and stem.lower() == stem:
            styles[folder]["kebab"] += 1
        elif re.search(r"[a-z][A-Z]", stem):
            styles[folder]["camel"] += 1
    organization = [
        {"path": folder + "/", "why": "mistura estilos de nome: " + ", ".join(sorted(s))}
        for folder, s in sorted(styles.items())
        if sum(1 for n in s.values() if n >= 3) >= 2
    ]
    return {"junk": junk, "dead": dead, "organization": organization, "files": len(files)}


def write_report(loompa: Path, inv: dict[str, Any]) -> Path:
    lines = [
        "# Inventário de limpeza (abertura da fábrica)",
        "",
        f"{inv['files']} arquivos no histórico. Nada foi movido nem apagado.",
    ]
    for key, title in (
        ("junk", "Certamente lixo"),
        ("dead", "Provavelmente morto (pode ser servido por URL ou rodado à mão)"),
        ("organization", "Organização"),
    ):
        lines += ["", f"## {title} ({len(inv[key])})"]
        lines += [f"- `{i['path']}`: {i['why']}" for i in inv[key][:300]]
    path = Path(loompa) / REPORT
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def safety_net(ctx: Any) -> bool:
    """Cleaning is offered only with the base green and a run contract (plan 27.4.2)."""
    from loompa import baseline
    from loompa.run_contract import CONTRACT

    return baseline.green(baseline.last(ctx)) is True and (ctx.root / CONTRACT).is_file()


def ask(ctx: Any) -> bool:
    """Inventory once and tell the founder; True when the note went out."""
    if ctx.store.get(REF) or ctx.config.factory.mode != "brownfield":
        return False
    inv = inventory(ctx.root)
    write_report(ctx.factory.paths.loompa, inv)
    ctx.store.set(REF, json.dumps({k: len(inv[k]) for k in ("junk", "dead", "organization")}))
    if not (inv["junk"] or inv["dead"] or inv["organization"]):
        return False
    lines = [
        f"• Certamente lixo: {len(inv['junk'])} arquivo(s) (cópias, restos de edição, builds "
        "guardados).",
        f"• Provavelmente morto: {len(inv['dead'])} arquivo(s) que nada no repositório cita; "
        "alguns podem ser abertos por endereço ou usados à mão.",
        f"• Organização: {len(inv['organization'])} pasta(s) com nomes em estilos misturados.",
        "• Nada foi movido nem apagado. A lista completa está no relatório de limpeza da fábrica.",
    ]
    net = safety_net(ctx)
    if net:
        options = [
            Option(
                key="clean",
                label="Criar um card para tirar o lixo certo",
                description="Só o primeiro grupo; as telas são conferidas antes e depois.",
                recommended=True,
            ),
            Option(key="later", label="Agora não"),
        ]
    else:
        lines.append(
            "• A limpeza espera a base do produto passar e a fábrica saber abrir o produto: "
            "sem isso, não há como provar que tirar um arquivo não quebrou nada."
        )
        options = [Option(key="later", label="Entendi", recommended=True)]
    ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            kind=MessageKind.DECISION,
            sender="Architect Loompa",
            title="O que o repositório carrega sem usar",
            context="\n".join(lines),
            impact=(
                "Do segundo grupo, só sai o que você disser: escreva no campo de texto quais "
                "podem sair, e cada um vira parte de um card."
            ),
            options=options,
            allow_free_text=True,
            technical_ref=REF,
        )
    )
    ctx.emit("cleanup.inventory", **{k: len(inv[k]) for k in ("junk", "dead", "organization")})
    return True


def on_answer(ctx: Any, msg: FounderMessage, answer: FounderAnswer) -> Any:
    """A card only on the founder's answer: "clean" (with the safety net) for the first bucket,
    or his own words naming what of the second may go."""
    if (msg.technical_ref or "") != REF:
        return None
    text = (answer.text or "").strip()
    if answer.option_key == "clean" and safety_net(ctx):
        return _file(ctx, "junk", text)
    if text and answer.option_key != "clean":
        return _file(ctx, "dead", text)
    return None


async def _file(ctx: Any, bucket: str, founder_words: str) -> str | None:
    from loompa.agents.product_owner import ProductOwnerAgent

    inv = inventory(ctx.root)
    listed = "\n".join(f"- `{i['path']}`: {i['why']}" for i in inv[bucket][:120])
    if bucket == "junk":
        title = "Tirar do repositório os arquivos que são certamente lixo"
        body = (
            "Remover os arquivos listados (cópias, restos de edição, builds guardados), sem mudar "
            "o comportamento do produto: os testes e as telas conferidos antes e depois."
        )
    else:
        title = "Tirar do repositório os arquivos que o fundador disse que podem sair"
        body = (
            "Remover só o que o fundador nomeou, dos arquivos que nada no repositório cita, sem "
            f"mudar o comportamento do produto.\n\nPalavras do fundador: {founder_words}"
        )
    admission = ProductOwnerAgent(ctx).add_item(
        title,
        f"{body}\n\nPedido pelo fundador depois do inventário de limpeza da abertura.\n\n"
        f"Lista do inventário:\n{listed}",
        priority=300,
        origin="opening",
    )
    ctx.emit("cleanup.card", story_id=admission.story_id, bucket=bucket)
    return admission.story_id
