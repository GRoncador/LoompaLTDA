"""The coding harnesses a factory may run its sessions in (ADR-0096 §9).

Only Claude Code is available now. The others are listed so the settings show the way ahead,
and each becomes available when its own session flow, permissions and terms are checked: a
harness is never offered before that (the founder's rule of 30/09 on terms of use).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Plan:
    key: str
    label: str
    available: bool
    binary: str = ""
    models: tuple[str, ...] = ()
    efforts: tuple[str, ...] = ()
    note: str = ""  # pt-BR, for the settings (the founder reads it)
    defaults: dict[str, str] = field(default_factory=dict)


PLANS: dict[str, Plan] = {
    p.key: p
    for p in (
        Plan(
            "claude_code",
            "Claude Code (Anthropic)",
            True,
            binary="claude",
            models=("haiku", "sonnet", "opus", "fable"),
            efforts=("low", "medium", "high", "xhigh", "max"),
            note="Sessão aberta por você no terminal, com o seu plano Pro, Max ou Team.",
        ),
        Plan("antigravity", "Google Antigravity (agy)", False, binary="agy",
             note="Em breve: falta uma posição clara do Google sobre a CLI com MCP."),  # fmt: skip
        Plan("codex", "OpenAI Codex CLI", False, binary="codex", note="Em breve."),
        Plan("deepseek", "DeepSeek", False, note="Em breve."),
        Plan("opencode", "OpenCode", False, binary="opencode", note="Em breve."),
        Plan("mimo", "Xiaomi MiMo", False, note="Em breve."),
    )
}


def plan(key: str) -> Plan:
    return PLANS.get(key) or PLANS["claude_code"]
