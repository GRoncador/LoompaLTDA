"""Who can read the repository (plan 27.3.9, B8).

The company documents (`.loompa/company/`: business model, prices, competitors, hypotheses) are
committed with the product. In a public repository, or a private one shared with other people,
a push hands them over. The opening asks; the answer is `git.visibility`, and a public or shared
repository keeps `company/` out of git (ignored, and untracked when it was tracked: the files stay
on this machine).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from loompa.comms import FounderAnswer, FounderMessage, MessageKind, Option

REF = "git:visibility"
COMPANY = ".loompa/company/"
CHOICES = ("private", "shared", "public")


def detect(root: Path) -> str:
    """ "public" or "private" as GitHub says (through `gh`), "" when it cannot tell: no
    `origin`, not GitHub, no `gh`, offline."""
    try:
        url = subprocess.run(
            ["git", "remote", "get-url", "origin"], cwd=root, capture_output=True, text=True,
            timeout=10,
        ).stdout.strip()  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return ""
    if "github.com" not in url or not shutil.which("gh"):
        return ""
    try:
        out = subprocess.run(
            ["gh", "repo", "view", url, "--json", "visibility"], cwd=root, capture_output=True,
            text=True, timeout=30,
        )  # fmt: skip
        vis = str(json.loads(out.stdout or "{}").get("visibility") or "").lower()
    except (OSError, subprocess.SubprocessError, ValueError):
        return ""
    return {"public": "public", "private": "private", "internal": "shared"}.get(vis, "")


def has_origin(root: Path) -> bool:
    try:
        return bool(
            subprocess.run(
                ["git", "remote", "get-url", "origin"],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=10,
            ).stdout.strip()  # fmt: skip
        )
    except (OSError, subprocess.SubprocessError):
        return False


def ask(ctx: Any) -> bool:
    """Ask once, when the repository has an `origin` (with none nothing leaves this machine).
    True when the question went out."""
    if ctx.config.git.visibility != "unknown" or ctx.store.get(REF) or not has_origin(ctx.root):
        return False
    seen = detect(ctx.root)
    said = {
        "public": "• O GitHub diz que o repositório é público.\n",
        "private": "• O GitHub diz que o repositório é privado.\n",
        "shared": "• O GitHub diz que o repositório é visível para a sua organização.\n",
    }.get(seen, "")
    recommended = seen or "private"
    options = [
        Option(key="private", label="Privado, só eu", description="Tudo segue junto com o código."),
        Option(
            key="shared",
            label="Privado, com outras pessoas",
            description="Os documentos da empresa ficam só nesta máquina.",
        ),
        Option(
            key="public",
            label="Público",
            description="Os documentos da empresa ficam só nesta máquina.",
        ),
    ]
    for o in options:
        o.recommended = o.key == recommended
    ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            kind=MessageKind.DECISION,
            sender="Deployer Loompa",
            title="Quem pode ver o repositório do produto?",
            context=(
                said + "• A fábrica guarda junto do código os documentos da empresa: modelo de "
                "negócio, preços, concorrentes e hipóteses.\n"
                "• Num repositório público ou compartilhado, eles iriam junto a cada envio."
            ),
            options=options,
            allow_free_text=False,
            technical_ref=REF,
        )
    )
    ctx.store.set(REF, "asked")
    return True


def on_answer(ctx: Any, msg: FounderMessage, answer: FounderAnswer) -> bool:
    if (msg.technical_ref or "") != REF or answer.option_key not in CHOICES:
        return False
    set_visibility(ctx, answer.option_key)
    return True


def set_visibility(ctx: Any, choice: str) -> list[str]:
    """Record the answer; public or shared keeps `company/` out of git. The paths untracked."""
    ctx.config.git.visibility = choice
    ctx.factory.save()
    untracked = keep_company_local(ctx) if choice in ("shared", "public") else []
    ctx.emit("git.visibility", choice=choice, untracked=len(untracked))
    return untracked


def keep_company_local(ctx: Any) -> list[str]:
    """`.loompa/company/` ignored and, when git tracked it, untracked in one commit of the
    Deployer's that touches only `.gitignore` and that folder. The files stay on disk."""
    from loompa.factory import add_ignored

    root = Path(ctx.root)
    add_ignored(root, (COMPANY,))
    git = ctx.worktrees.as_role("deployer")
    tracked = git.git("ls-files", "--", COMPANY, check=False).splitlines()
    if tracked:
        git.git("rm", "-r", "--cached", "-q", "--", COMPANY)
    if (root / ".gitignore").is_file():
        git.git("add", "--", ".gitignore")
    staged = git.git("diff", "--cached", "--name-only", check=False).splitlines()
    mine = [p for p in staged if p == ".gitignore" or p.startswith(COMPANY)]
    # no pathspec: `commit -- paths` reads them from the working tree and would add them back.
    # Only when the index holds nothing else; otherwise the untracking waits, staged, for the
    # founder's own next commit
    if mine and len(mine) == len(staged):
        from loompa.worktrees.manager import _BOT

        git.git(
            *_BOT, "commit", "-q", "-m",
            "chore: keep the company documents out of git (the repository is not private)",
        )  # fmt: skip
    elif mine:
        ctx.emit("git.visibility_staged", paths=len(mine))
    return tracked
