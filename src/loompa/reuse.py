"""Reuse before writing (plan 20.2, ADR-0056).

The Worker wrote copies of what the repository already had: a second `criarArmazenamentoFake` in
the nineteenth test file, a function re-implemented beside the one that existed. Three parts close
the gap, and all of them are checked in code:

1. the Architect's plan names the code the story must use (`reuse`: symbol, path, what for);
   `reuse_problems` confirms each name exists in that file, and a plan that names what is not
   there goes back once, like every other plan problem (ADR-0026);
2. the plan's `Reuso` section reaches the Worker and the Product Owner's review;
3. the repository map shows the signatures of the product code and the test helpers that more than
   one test file defines, so the Architect can name real code and the Worker can see what exists
   before it searches.
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from loompa.hygiene import is_test_path
from loompa.memory.lexical import SymbolIndex, file_symbols

REUSE_KEY = "reuse"  # state.extra: the plan's entries, read by the plan gate
MAX_REUSE = 8
MAP_BUDGET = 4_000  # characters of signatures in the repository map (it is cached per run)


def reuse_entries(raw: Any) -> list[dict[str, str]]:
    """The Architect's `reuse` list, cleaned: entries without a symbol or a path are dropped."""
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol") or "").strip()
        path = str(item.get("path") or "").strip().removeprefix("./")
        if symbol and path:
            out.append({"symbol": symbol, "path": path, "use": str(item.get("use") or "").strip()})
        if len(out) == MAX_REUSE:
            break
    return out


def _bare_name(symbol: str) -> str:
    """`Store.save(…)` and `save` name the same definition: the last identifier."""
    return symbol.split("(")[0].split(".")[-1].strip()


def reuse_problems(root: Path, entries: list[dict[str, str]]) -> list[str]:
    """What the repository does not have: a path that is not there, or a symbol the file does not
    define. Problems are model-facing English: they travel back into the Architect's hand-off."""
    problems: list[str] = []
    for entry in entries:
        target = root / entry["path"]
        if not target.is_file():
            problems.append(
                f"reuse: `{entry['path']}` is not in the repository; name a file that exists, "
                "or drop the entry"
            )
            continue
        text = target.read_text(encoding="utf-8", errors="ignore")
        defined = {s.name for s in file_symbols(text, entry["path"])}
        # one entry may name several symbols of the same file: "criarServidor/iniciarServidor",
        # "gravarApelido / lerApelido / removerApelido" (tamagotchi SB-003, SF-014, 15/10)
        for name in dict.fromkeys(
            _bare_name(part) for part in re.split(r"\s*(?:/|,|\be\b|\band\b|\+)\s*", entry["symbol"])
        ):
            if name and name not in defined:
                problems.append(
                    f"reuse: `{name}` is not defined in `{entry['path']}`; look it up with "
                    "find_symbol and name where it really is, or drop the entry"
                )
    return problems


def reuse_bullets(entries: list[dict[str, str]]) -> list[str]:
    """The plan's `Reuso` section, one line per entry."""
    return [
        f"`{e['symbol']}` em `{e['path']}`" + (f": {e['use']}" if e["use"] else "") for e in entries
    ]


PER_FILE = 15  # signatures shown per product file; the rest are one count line


def signature_map(root: Path, budget: int = MAP_BUDGET) -> str:
    """Signatures of the product's top-level functions and classes, and the test helpers defined
    in more than one test file, within `budget` characters. Local variables and methods are left
    out: the map names what another module may call. Deterministic, so the Worker's prompt prefix
    still hits the cache from one task to the next."""
    index = SymbolIndex.build(root)
    lines_of: dict[str, list[str]] = {}

    product: dict[str, list[str]] = defaultdict(list)
    helpers: dict[str, set[str]] = defaultdict(set)
    for sym in sorted(index.symbols, key=lambda s: (s.path, s.line)):
        if sym.parent or sym.kind not in ("function", "class", "const"):
            continue
        lines = lines_of.get(sym.path)
        if lines is None:
            try:
                text = (root / sym.path).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                text = ""
            lines = lines_of[sym.path] = text.splitlines()
        line = lines[sym.line - 1] if 0 < sym.line <= len(lines) else ""
        if line[:1].isspace():  # a local, not something another module can call
            continue
        if sym.kind == "const" and "=>" not in line and "function" not in line:
            continue  # a value, not a function: `const f = () =>` or `const f = function`
        if is_test_path(sym.path):
            if not sym.name.lower().startswith(("test", "it", "describe")):
                helpers[sym.name].add(sym.path)
            continue
        product[sym.path].append(sym.signature.strip())
    shared = {name: sorted(paths) for name, paths in helpers.items() if len(paths) >= 2}
    if not product and not shared:
        return ""

    out: list[str] = []
    used = 0
    for path, sigs in sorted(product.items()):
        block = [path, *(f"  {sig}" for sig in sigs[:PER_FILE])]
        if len(sigs) > PER_FILE:
            block.append(f"  … {len(sigs) - PER_FILE} more")
        if used + sum(len(b) + 1 for b in block) > budget:
            out.append("…")
            break
        out.extend(block)
        used += sum(len(b) + 1 for b in block)
    lines_out = []
    if out:
        lines_out.append("## Reusable code (signatures; `find_symbol` finds the rest)")
        lines_out.extend(out)
    if shared:
        lines_out.append("")
        lines_out.append(
            "## Test helpers defined in more than one test file (a shared copy is enough)"
        )
        for name, paths in sorted(shared.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:20]:
            lines_out.append(f"- {name}: {len(paths)} files, e.g. {paths[0]}")
    return "\n".join(lines_out)
