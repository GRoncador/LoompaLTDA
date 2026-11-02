"""The documents vault (ADR-0050 §1 to §3): read, folders and deterministic search.

Exposes views over what the factory already stores:
- Empresa: .loompa/company/*.md
- Decisões: kind 'adr' (.loompa/decisions/*.md)
- Constituição: kind 'constitution' (.loompa/constitution.md)
- Especificações: per story: spec.md, plan.md, tasks.md, research.md
- Lições: kind 'learning' (.loompa/learnings.md)
- Design: approved screens, brand and visual tokens (design/)
- Crescimento: growth pieces (.loompa/design/growth/G-0XX)
- Relatórios: sprint reports (.loompa/reports/)

Deterministic search without models:
- By name: case- and accent-insensitive substring over title and path
- By excerpt: quoted exact phrase in FTS5
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from loompa.company import DOCS as COMPANY_DOCS
from loompa.company import company_dir
from loompa.design import DesignPaths, approved_html
from loompa.product_docs import DIRECTION_DOCS, decisions, rel_path, version_of

STORY_DIR = re.compile(r"^S[A-Z]?-\d+[A-Z]?$")


def direction_of(doc_id: str) -> str | None:
    """The direction document a vault id is, or None (ADR-0080)."""
    return next((d for d in DIRECTION_DOCS if rel_path(d) == doc_id), None)

if TYPE_CHECKING:
    from loompa.engine.context import EngineContext
    from loompa.factory import Factory

FOLDER_DEFS: tuple[tuple[str, str, str], ...] = (
    ("empresa", "Empresa", "Documentos canônicos da empresa"),
    ("decisoes", "Decisões", "Registros de decisões de arquitetura (ADRs)"),
    ("produto", "Decisões do produto", "Decisões de direção do produto (PD-NNN), com os documentos que mudaram"),
    ("constituicao", "Constituição", "Princípios e regras fundamentais"),
    ("especificacoes", "Especificações", "Especificações, planos e tarefas das histórias"),
    ("licoes", "Lições", "Aprendizados registrados pelo Loop Kaizen"),
    ("design", "Design", "Telas aprovadas, base visual e marca"),
    ("crescimento", "Crescimento", "Peças de marketing e campanhas"),
    ("relatorios", "Relatórios", "Relatórios de fechamento de sprint"),
)

FOLDER_KEYS: tuple[str, ...] = tuple(f[0] for f in FOLDER_DEFS)

FOLDER_KINDS: dict[str, tuple[str, ...]] = {
    "empresa": (
        "business",
        "customer",
        "positioning",
        "brand",
        "pricing",
        "glossary",
        "competitors",
        "hypotheses",
        "marketing",
        "company",
    ),
    "decisoes": ("adr",),
    "produto": ("decision",),
    "constituicao": ("constitution",),
    "especificacoes": ("spec",),
    "licoes": ("learning",),
    "design": ("design",),
    "crescimento": ("growth",),
    "relatorios": ("report",),
}

KIND_TO_FOLDER: dict[str, str] = {
    kind: folder for folder, kinds in FOLDER_KINDS.items() for kind in kinds
}


def normalize_text(s: str) -> str:
    """Lowercase and strip accents for deterministic matching."""
    return "".join(
        c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c)
    )


def extract_title(text: str, fallback: str) -> str:
    """First Markdown header, or fallback."""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


class Vault:
    def __init__(self, ctx_or_factory: EngineContext | Factory | Path):
        if hasattr(ctx_or_factory, "factory"):
            self.factory = ctx_or_factory.factory
            self.ctx: EngineContext | None = ctx_or_factory
        elif hasattr(ctx_or_factory, "paths"):
            self.factory = ctx_or_factory
            self.ctx = None
        else:
            from loompa.factory import Factory

            self.factory = Factory.open(Path(ctx_or_factory))
            self.ctx = None
        self.root = self.factory.root
        self.paths = self.factory.paths

    def list_folders(self) -> list[dict[str, Any]]:
        docs = self.list_documents()
        counts: dict[str, int] = {k: 0 for k in FOLDER_KEYS}
        for d in docs:
            folder = d["folder"]
            if folder in counts:
                counts[folder] += 1
        return [
            {
                "key": key,
                "label": label,
                "description": desc,
                "count": counts.get(key, 0),
            }
            for key, label, desc in FOLDER_DEFS
        ]

    def list_documents(self, folder: str | None = None) -> list[dict[str, Any]]:
        docs: list[dict[str, Any]] = []

        # 1. Empresa (.loompa/company/*.md)
        if folder is None or folder == "empresa":
            c_dir = company_dir(self.paths.loompa)
            if c_dir.is_dir():
                known_files = {d.file: d for d in COMPANY_DOCS}
                for f in sorted(c_dir.glob("*.md")):
                    mtime = datetime.fromtimestamp(f.stat().st_mtime, UTC).isoformat()
                    txt = f.read_text(encoding="utf-8", errors="ignore")
                    head = extract_title(txt, "")
                    title = (
                        head
                        or (known_files[f.name].title if f.name in known_files else f.name)
                    )
                    docs.append({
                        "id": f"company/{f.name}",
                        "folder": "empresa",
                        "title": title,
                        "updated_at": mtime,
                        "size": len(txt),
                    })

        # 2. Decisões (.loompa/decisions/*.md)
        if folder is None or folder == "decisoes":
            if self.paths.decisions.is_dir():
                for f in sorted(self.paths.decisions.glob("*.md")):
                    mtime = datetime.fromtimestamp(f.stat().st_mtime, UTC).isoformat()
                    txt = f.read_text(encoding="utf-8", errors="ignore")
                    title = extract_title(txt, f.stem)
                    docs.append({
                        "id": f"decisions/{f.name}",
                        "folder": "decisoes",
                        "title": title,
                        "updated_at": mtime,
                        "size": len(txt),
                    })

        # 2b. Decisões do produto (.loompa/decisions/produto/PD-NNN-*.md, ADR-0080)
        if folder is None or folder == "produto":
            for d in decisions(self.paths.loompa):
                f = self.paths.loompa / d["path"]
                docs.append({
                    "id": d["path"],
                    "folder": "produto",
                    "title": d["title"] + (f" · {d['status']}" if d["status"] else ""),
                    "updated_at": datetime.fromtimestamp(f.stat().st_mtime, UTC).isoformat(),
                    "size": f.stat().st_size,
                })

        # 3. Constituição (.loompa/constitution.md)
        if folder is None or folder == "constituicao":
            c = self.paths.constitution
            if c.is_file():
                mtime = datetime.fromtimestamp(c.stat().st_mtime, UTC).isoformat()
                txt = c.read_text(encoding="utf-8", errors="ignore")
                docs.append({
                    "id": "constitution.md",
                    "folder": "constituicao",
                    "title": extract_title(txt, "Constituição"),
                    "updated_at": mtime,
                    "size": len(txt),
                })

        # 4. Especificações (.loompa/specs/S-XXX/*.md)
        if folder is None or folder == "especificacoes":
            if self.paths.specs.is_dir():
                kind_labels = {
                    "spec.md": "Especificação",
                    "plan.md": "Plano",
                    "tasks.md": "Tarefas",
                    "research.md": "Pesquisa",
                }
                # every story prefix (S-, SF-, SB-, SD-...): only S- was listed before
                for s_dir in sorted(p for p in self.paths.specs.iterdir() if STORY_DIR.match(p.name)):
                    if s_dir.is_dir():
                        for fname, flabel in kind_labels.items():
                            f = s_dir / fname
                            if f.is_file():
                                mtime = datetime.fromtimestamp(f.stat().st_mtime, UTC).isoformat()
                                txt = f.read_text(encoding="utf-8", errors="ignore")
                                docs.append({
                                    "id": f"specs/{s_dir.name}/{fname}",
                                    "folder": "especificacoes",
                                    "title": f"{s_dir.name} · {flabel}",
                                    "updated_at": mtime,
                                    "size": len(txt),
                                })

        # 5. Lições (.loompa/learnings.md)
        if folder is None or folder == "licoes":
            lrn = self.paths.learnings
            if lrn.is_file():
                mtime = datetime.fromtimestamp(lrn.stat().st_mtime, UTC).isoformat()
                txt = lrn.read_text(encoding="utf-8", errors="ignore")
                docs.append({
                    "id": "learnings.md",
                    "folder": "licoes",
                    "title": "Lições (Loop Kaizen)",
                    "updated_at": mtime,
                    "size": len(txt),
                })

        # 6. Design (.loompa/design/)
        if folder is None or folder == "design":
            d_paths = DesignPaths.of(self.root)
            if d_paths.root.is_dir():
                if d_paths.tokens.is_file():
                    mtime = datetime.fromtimestamp(d_paths.tokens.stat().st_mtime, UTC).isoformat()
                    txt = d_paths.tokens.read_text(encoding="utf-8", errors="ignore")
                    docs.append({
                        "id": "design/tokens.json",
                        "folder": "design",
                        "title": "Design Tokens (Base Visual)",
                        "updated_at": mtime,
                        "size": len(txt),
                    })
                board = d_paths.root / "board.html"
                if board.is_file():
                    mtime = datetime.fromtimestamp(board.stat().st_mtime, UTC).isoformat()
                    txt = board.read_text(encoding="utf-8", errors="ignore")
                    docs.append({
                        "id": "design/board.html",
                        "folder": "design",
                        "title": "Prancha Visual (Base HTML)",
                        "updated_at": mtime,
                        "size": len(txt),
                    })
                for s_dir in sorted(d_paths.root.glob("S-*")):
                    if (s_dir / "approved").is_dir():
                        mtime = datetime.fromtimestamp(s_dir.stat().st_mtime, UTC).isoformat()
                        html = approved_html(self.root, s_dir.name)
                        docs.append({
                            "id": f"design/{s_dir.name}/approved.md",
                            "folder": "design",
                            "title": f"{s_dir.name} · Telas Aprovadas",
                            "updated_at": mtime,
                            "size": len(html),
                        })

        # 7. Crescimento (.loompa/design/growth/G-XXX/*.md)
        if folder is None or folder == "crescimento":
            g_dir = self.paths.loompa / "design" / "growth"
            if g_dir.is_dir():
                for g_folder in sorted(g_dir.glob("G-*")):
                    if g_folder.is_dir():
                        manifest_file = g_folder / "manifest.json"
                        manifest = {}
                        if manifest_file.is_file():
                            try:
                                manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
                            except Exception:
                                pass
                        g_title = manifest.get("title") or g_folder.name
                        for gf in sorted(g_folder.glob("*.md")):
                            mtime = datetime.fromtimestamp(gf.stat().st_mtime, UTC).isoformat()
                            txt = gf.read_text(encoding="utf-8", errors="ignore")
                            label = gf.stem.replace("-", " ").capitalize()
                            docs.append({
                                "id": f"growth/{g_folder.name}/{gf.name}",
                                "folder": "crescimento",
                                "title": f"{g_folder.name} · {label} ({g_title})",
                                "updated_at": mtime,
                                "size": len(txt),
                            })

        # 8. Relatórios (.loompa/reports/*.md)
        if folder is None or folder == "relatorios":
            if self.paths.reports.is_dir():
                for f in sorted(self.paths.reports.glob("*.md")):
                    mtime = datetime.fromtimestamp(f.stat().st_mtime, UTC).isoformat()
                    txt = f.read_text(encoding="utf-8", errors="ignore")
                    title = extract_title(txt, f"Relatório de Sprint {f.stem}")
                    docs.append({
                        "id": f"reports/{f.name}",
                        "folder": "relatorios",
                        "title": title,
                        "updated_at": mtime,
                        "size": len(txt),
                    })

        return docs

    def read_document(self, doc_id: str) -> dict[str, Any]:
        """Read a document by id safely. Returns dict with id, folder, title, text, updated_at."""
        clean_id = doc_id.strip().lstrip("/")
        if ".." in clean_id.split("/"):
            raise ValueError(f"caminho inválido: {doc_id}")

        folder = "empresa"
        if clean_id.startswith("company/"):
            folder = "empresa"
            target = self.paths.loompa / clean_id
        elif clean_id.startswith("decisions/produto/"):
            folder = "produto"
            target = self.paths.loompa / clean_id
        elif clean_id.startswith("decisions/"):
            folder = "decisoes"
            target = self.paths.loompa / clean_id
        elif clean_id == "constitution.md":
            folder = "constituicao"
            target = self.paths.constitution
        elif clean_id.startswith("specs/"):
            folder = "especificacoes"
            target = self.paths.loompa / clean_id
        elif clean_id == "learnings.md":
            folder = "licoes"
            target = self.paths.learnings
        elif clean_id.startswith("design/"):
            folder = "design"
            if clean_id.endswith("/approved.md"):
                sid = clean_id.split("/")[1]
                html = approved_html(self.root, sid)
                return {
                    "id": clean_id,
                    "folder": "design",
                    "title": f"{sid} · Telas Aprovadas",
                    "text": html,
                    "updated_at": datetime.now(UTC).isoformat(),
                }
            target = self.paths.loompa / clean_id
        elif clean_id.startswith("growth/"):
            folder = "crescimento"
            # maps growth/G-001/file.md -> .loompa/design/growth/G-001/file.md
            target = self.paths.loompa / "design" / clean_id
        elif clean_id.startswith("reports/"):
            folder = "relatorios"
            target = self.paths.loompa / clean_id
        else:
            target = self.paths.loompa / clean_id

        if target.is_file():
            mtime = datetime.fromtimestamp(target.stat().st_mtime, UTC).isoformat()
            if target.suffix == ".json":
                txt = "```json\n" + target.read_text(encoding="utf-8", errors="ignore") + "\n```"
            elif target.suffix == ".html":
                txt = "```html\n" + target.read_text(encoding="utf-8", errors="ignore") + "\n```"
            else:
                txt = target.read_text(encoding="utf-8", errors="ignore")
            title = extract_title(txt, target.name)
            out = {
                "id": clean_id,
                "folder": folder,
                "title": title,
                "text": txt,
                "updated_at": mtime,
            }
            # a direction document: edited in place, with its versions (ADR-0080)
            if doc := direction_of(clean_id):
                out.update(direction=doc, version=version_of(txt))
            return out

        # Fallback to memory store if present
        if self.ctx and hasattr(self.ctx, "memory"):
            chunks = self.ctx.memory._conn.execute(
                "SELECT text, title, kind FROM memory_chunks WHERE doc_id = ? ORDER BY chunk_index",
                (clean_id,),
            ).fetchall()
            if chunks:
                text = "\n\n".join(c[0] for c in chunks)
                title = chunks[0][1]
                kind = chunks[0][2]
                return {
                    "id": clean_id,
                    "folder": KIND_TO_FOLDER.get(kind, folder),
                    "title": title,
                    "text": text,
                    "updated_at": datetime.now(UTC).isoformat(),
                }

        raise FileNotFoundError(f"documento não encontrado: {doc_id}")

    def search(
        self,
        query: str,
        *,
        mode: str = "name",
        folder: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Deterministic search (ADR-0050 §3): no model called.
        mode='name': substring over title and path, case- and accent-insensitive.
        mode='excerpt': exact phrase match in FTS5 index.
        """
        q = query.strip()
        if not q:
            return []

        kinds = FOLDER_KINDS.get(folder) if folder and folder != "all" else None

        if mode == "excerpt":
            if self.ctx and hasattr(self.ctx, "memory"):
                hits = self.ctx.memory.search_excerpt(q, kinds=kinds, limit=limit)
                results = []
                for h in hits:
                    f = KIND_TO_FOLDER.get(h["kind"])
                    if not f:
                        doc_id = h["doc_id"]
                        if doc_id.startswith("company/"):
                            f = "empresa"
                        elif doc_id.startswith("decisions/"):
                            f = "decisoes"
                        elif doc_id == "constitution.md":
                            f = "constituicao"
                        elif doc_id.startswith("specs/"):
                            f = "especificacoes"
                        elif doc_id == "learnings.md":
                            f = "licoes"
                        elif doc_id.startswith("design/"):
                            f = "design"
                        elif doc_id.startswith("growth/"):
                            f = "crescimento"
                        elif doc_id.startswith("reports/"):
                            f = "relatorios"
                        else:
                            f = "empresa"
                    if folder and folder != "all" and f != folder:
                        continue
                    results.append({
                        "id": h["doc_id"],
                        "folder": f,
                        "title": h["title"],
                        "snippet": h["snippet"],
                    })
                return results
            return []

        # mode == 'name': Substring over title and path, case- and accent-insensitive
        q_norm = normalize_text(q)
        all_docs = self.list_documents(folder=folder if folder != "all" else None)
        results = []
        for d in all_docs:
            norm_title = normalize_text(d["title"])
            norm_id = normalize_text(d["id"])
            if q_norm in norm_title or q_norm in norm_id:
                try:
                    doc_data = self.read_document(d["id"])
                    raw_text = doc_data["text"]
                    norm_raw = normalize_text(raw_text)
                    idx = norm_raw.find(q_norm)
                    if idx >= 0:
                        start = max(0, idx - 40)
                        end = min(len(raw_text), idx + len(q) + 80)
                        snip = (
                            ("..." if start > 0 else "")
                            + raw_text[start:end].strip()
                            + ("..." if end < len(raw_text) else "")
                        )
                    else:
                        snip = (
                            raw_text.strip()[:180]
                            + ("..." if len(raw_text.strip()) > 180 else "")
                        )
                except Exception:
                    snip = d["title"]
                results.append({
                    "id": d["id"],
                    "folder": d["folder"],
                    "title": d["title"],
                    "snippet": snip,
                })
                if len(results) >= limit:
                    break
        return results

    def resolve_link(self, current_doc_id: str, href: str) -> str | None:
        """Resolve a document link to open inside the vault (ADR-0050 §2)."""
        target = href.strip()
        if not target or target.startswith(("http://", "https://", "mailto:", "#")):
            return None

        target = target.split("#")[0].split("?")[0]
        if not target:
            return None

        all_docs = {d["id"]: d for d in self.list_documents()}
        if target in all_docs:
            return target

        curr_p = Path(current_doc_id)
        rel_target = str((curr_p.parent / target).as_posix()).lstrip("./")
        if rel_target in all_docs:
            return rel_target

        target_stem = Path(target).stem.lower()
        target_name = Path(target).name.lower()
        for doc_id in all_docs:
            p = Path(doc_id)
            if p.name.lower() == target_name or p.stem.lower() == target_stem:
                return doc_id
            if target_stem in p.stem.lower():
                return doc_id

        return None
