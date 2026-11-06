"""The product's own variables for the factory's checks (plan 27.3.3, B5).

A product reads its outside services' keys from the environment: Supabase, Stripe, Firebase,
an API of its own. Its run contract names them (`env:` in `loompa.run.yaml`, names only); the
values live in the factory's secrets files, never in the repository or a prompt. Install, start,
tests, lint, smoke and the founder's Testar all get them from here.

Which environment those checks run against is the founder's choice (`checks.target`):
`undecided` until asked, then `none` (no key passed: the product runs as it does without them),
`test` (test or staging keys; a value that looks like a production key is held back) or
`production`. Nothing is passed while undecided, so a check never reaches production data by
default. Values never reach a model: command output is masked with `redact`.
"""

from __future__ import annotations

import contextlib
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

# a value that is a production key by its own shape, per service: held back unless the founder
# chose production. Only shapes the suppliers document (Stripe `sk_live_`, Mercado Pago
# `APP_USR-` against `TEST-`, Razorpay `rzp_live_`, Paddle `live_`).
LIVE_VALUE = re.compile(r"^(sk|pk|rk)_live_|^APP_USR-|^rzp_live_|^live_[0-9a-f]{20,}")
# a name that says it is production
LIVE_NAME = re.compile(r"(^|_)(PROD|PRODUCTION|LIVE)(_|$)")

# a variable's first word -> the service the founder knows it by (founder text)
SERVICE_BY_PREFIX = {
    "SUPABASE": "Supabase",
    "STRIPE": "Stripe",
    "FIREBASE": "Firebase",
    "FIRESTORE": "Firebase",
    "GOOGLE": "Google",
    "GCP": "Google Cloud",
    "AWS": "AWS",
    "S3": "AWS",
    "AZURE": "Azure",
    "VERCEL": "Vercel",
    "NETLIFY": "Netlify",
    "CLOUDFLARE": "Cloudflare",
    "CF": "Cloudflare",
    "NEON": "Neon",
    "PLANETSCALE": "PlanetScale",
    "TURSO": "Turso",
    "UPSTASH": "Upstash",
    "REDIS": "Redis",
    "MONGODB": "MongoDB",
    "MONGO": "MongoDB",
    "DATABASE": "banco de dados",
    "POSTGRES": "banco de dados",
    "PG": "banco de dados",
    "MYSQL": "banco de dados",
    "CLERK": "Clerk",
    "AUTH0": "Auth0",
    "NEXTAUTH": "login",
    "APPWRITE": "Appwrite",
    "POCKETBASE": "PocketBase",
    "CLOUDINARY": "Cloudinary",
    "MERCADOPAGO": "Mercado Pago",
    "MP": "Mercado Pago",
    "SENTRY": "Sentry",
    "POSTHOG": "PostHog",
    "RESEND": "Resend",
    "SENDGRID": "SendGrid",
    "TWILIO": "Twilio",
    "OPENAI": "OpenAI",
    "ANTHROPIC": "Anthropic",
}
_PUBLIC_PREFIXES = (
    "NEXT_PUBLIC_",
    "VITE_",
    "REACT_APP_",
    "PUBLIC_",
    "EXPO_PUBLIC_",
    "NUXT_PUBLIC_",
)


@dataclass
class ProductEnv:
    values: dict[str, str] = field(default_factory=dict)
    names: list[str] = field(default_factory=list)  # what the contract declares
    target: str = "undecided"
    held: list[str] = field(default_factory=list)  # production-looking, kept out on `test`
    missing: list[str] = field(default_factory=list)  # declared, not in the secrets


def services_of(names: list[str]) -> list[str]:
    """The services the founder knows these variables by, in order, without repeats."""
    out: list[str] = []
    for name in names:
        bare = name
        for p in _PUBLIC_PREFIXES:
            bare = bare.removeprefix(p)
        svc = SERVICE_BY_PREFIX.get(bare.split("_", 1)[0], "")
        if svc and svc not in out:
            out.append(svc)
    return out


def looks_live(name: str, value: str) -> bool:
    return bool(LIVE_VALUE.search(value.strip()) or LIVE_NAME.search(name))


def factory_root(root: Path) -> Path | None:
    """The factory a tree belongs to: itself, or the main checkout of a story's worktree (they
    live outside the repository)."""
    from loompa.config.store import find_factory_root

    found = find_factory_root(Path(root))
    if found:
        return found
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        common = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
        if common:
            return find_factory_root(Path(common).parent)
    return None


def resolve(names: list[str], target: str, secrets) -> ProductEnv:  # noqa: ANN001 - a Mapping
    env = ProductEnv(names=list(names), target=target)
    if target in ("undecided", "none"):
        return env
    for name in names:
        value = secrets.get(name)
        if not value:
            env.missing.append(name)
        elif target == "test" and looks_live(name, value):
            env.held.append(name)
        else:
            env.values[name] = str(value)
    return env


def product_env(root: Path) -> ProductEnv:
    """The values the product in `root` gets for a check, as its contract and the founder's
    choice say. Empty when the tree has no contract, it declares no `env`, or it is broken."""
    from loompa import run_contract
    from loompa.config.secrets import Secrets
    from loompa.config.store import load_config

    try:
        contract = run_contract.load(Path(root))
    except run_contract.ContractError:
        return ProductEnv()
    if contract is None or not contract.env:
        return ProductEnv()
    home = factory_root(Path(root))
    if home is None:
        return ProductEnv(names=list(contract.env))
    try:
        target = load_config(home).checks.target
    except Exception:  # noqa: BLE001 - a config that does not load passes nothing
        return ProductEnv(names=list(contract.env))
    return resolve(contract.env, target, Secrets.load(home))


def redact(text: str, values: dict[str, str]) -> str:
    """`text` with the product's values masked: output a model reads never carries them."""
    for v in sorted((v for v in values.values() if len(v) >= 6), key=len, reverse=True):
        text = text.replace(v, "***")
    return text


# ------------------------------------------------------------------ the founder
REF_TARGET = "checks:target"
REF_KEY = "env:"  # + variable name: a guided card whose field goes to the secrets file
TARGETS = ("test", "production", "none")


def ask(ctx, root: Path) -> bool:  # noqa: ANN001 - EngineContext
    """Ask once which environment the checks use, when the product names variables of its own
    and the founder has not chosen. True when the question went out."""
    checks = ctx.config.checks
    if checks.target != "undecided" or checks.asked:
        return False
    env = product_env(Path(root))
    if not env.names:
        return False
    from loompa.comms import FounderMessage, MessageKind, Option

    services = services_of(env.names)
    used = ", ".join(services) if services else "serviços de fora"
    ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            kind=MessageKind.DECISION,
            sender="Inspector Loompa",
            title="Em qual ambiente a fábrica testa o produto?",
            context=(
                f"• O produto usa {used}.\n"
                "• Para abrir o produto nas checagens, a fábrica precisa das chaves desses "
                "serviços.\n"
                "• Até você responder, as checagens rodam sem elas."
            ),
            impact=(
                "Com chaves de produção, as checagens leem e gravam nos dados reais dos seus "
                "clientes."
            ),
            options=[
                Option(
                    key="test",
                    label="Chaves de teste",
                    description=(
                        "Você cola chaves de teste ou de uma cópia só para testes; uma chave "
                        "de produção fica de fora."
                    ),
                    recommended=True,
                ),
                Option(
                    key="production",
                    label="Chaves de produção",
                    description="As checagens usam os serviços e os dados reais.",
                ),
                Option(
                    key="none",
                    label="Sem chaves",
                    description="As checagens rodam sem esses serviços.",
                ),
            ],
            allow_free_text=False,
            technical_ref=REF_TARGET,
        )
    )
    checks.asked = True
    ctx.factory.save()
    ctx.emit("checks.target_asked", names=len(env.names))
    return True


def on_answer(ctx, msg, answer) -> bool:  # noqa: ANN001
    """The founder's choice of environment. False when the note is not that question."""
    if (msg.technical_ref or "") != REF_TARGET or answer.option_key not in TARGETS:
        return False
    ctx.config.checks.target = answer.option_key
    ctx.factory.save()
    ctx.emit("checks.target_set", target=answer.option_key)
    ask_keys(ctx, ctx.root)
    return True


def ask_keys(ctx, root: Path) -> list[str]:  # noqa: ANN001
    """One guided card per variable the product needs and the secrets do not hold, for the
    environment chosen: the value goes straight to the secrets file. The names asked."""
    env = product_env(Path(root))
    if env.target not in ("test", "production"):
        return []
    from loompa.comms import FounderMessage, MessageKind

    pending = {
        m.technical_ref
        for m in ctx.store.list_messages(ctx.slug, status="pending")
        if (m.technical_ref or "").startswith(REF_KEY)
    }
    asked: list[str] = []
    which = "de teste" if env.target == "test" else "de produção"
    for name in [*env.missing, *env.held]:
        if REF_KEY + name in pending:
            continue
        svc = (services_of([name]) or ["serviço de fora"])[0]
        held = name in env.held
        ctx.inbox(
            FounderMessage(
                factory=ctx.slug,
                kind=MessageKind.INFO,
                sender="Inspector Loompa",
                title=f"Falta uma chave {which} do {svc}",
                context=(
                    "• A chave guardada parece ser de produção e ficou de fora.\n" if held else ""
                )
                + f"• Cole a chave {which} indicada no campo abaixo.\n"
                "• Ela vai direto para o arquivo de segredos do seu computador.",
                allow_free_text=False,
                technical_ref=REF_KEY + name,
                guide={
                    "step": REF_KEY + name,
                    "links": [],
                    "field": f"{svc}: {name}",
                    "kind": "text",
                    "manual": False,
                    "missing": "",
                },
            )
        )
        asked.append(name)
    return asked


def save_value(ctx, step: str, value: str) -> None:  # noqa: ANN001
    from loompa.config.settings import store_key

    name = step.removeprefix(REF_KEY)
    env = product_env(ctx.root)
    value = (value or "").strip()
    if name not in env.names or not value:
        raise KeyError(step)
    store_key(ctx.root, name, value, scope="factory")
    ctx.reload_secrets()
    ctx.emit("checks.key_saved", name=name)  # never the value


def verify_step(ctx, step: str) -> tuple[bool, str]:  # noqa: ANN001
    name = step.removeprefix(REF_KEY)
    env = product_env(ctx.root)
    if name not in env.names:
        raise KeyError(step)
    if name in env.held:
        return False, "a chave colada parece ser de produção; cole a de teste"
    if name in env.missing:
        return False, "a chave ainda não foi colada"
    return True, ""
