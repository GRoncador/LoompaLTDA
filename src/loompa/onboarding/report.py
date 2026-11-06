"""Non-technical onboarding summary presented at the first morning meeting."""

from __future__ import annotations

from loompa.onboarding.scanner import RepoAudit


def executive_onboarding_summary(audit: RepoAudit, name: str) -> str:
    s = audit.stack
    lines = [f"# Relatório de Onboarding — {name}", ""]
    lines.append("## O que encontramos (em linguagem simples)")
    lines.append(
        f"- O projeto tem cerca de {audit.file_count} arquivos, escrito principalmente em {audit.primary_language}."
    )
    if s.frameworks:
        lines.append(f"- Ele é construído com: {', '.join(s.frameworks)}.")
    if s.databases:
        lines.append(f"- Guarda dados em: {', '.join(s.databases)}.")
    if audit.git.is_repo:
        lines.append(
            f"- Histórico: {audit.git.commits} alterações registradas por {audit.git.contributors} pessoa(s); "
            f"última em {audit.git.last_commit_iso[:10] or 'data desconhecida'}."
        )
    if audit.test_file_count:
        lines.append(
            f"- Existem {audit.test_file_count} arquivos de verificação automática (testes). Cobertura: {audit.coverage_hint}."
        )
    else:
        lines.append(
            "- Não há verificações automáticas (testes). Cada mudança da fábrica traz os testes do que "
            "ela muda; o que já existe fica sem testes até uma história pedir."
        )
    lines.append(
        "- Padrões de qualidade: "
        + (
            f"ferramentas de estilo já configuradas ({', '.join(s.linters)})."
            if s.linters
            else "nenhuma ferramenta de estilo configurada ainda."
        )
    )
    if audit.ci_files:
        lines.append("- Já existe uma esteira de verificação automática a cada alteração.")
    if audit.firebase:
        lines.append(
            "- O produto já está no Firebase"
            + (f", no projeto {audit.firebase.project}" if audit.firebase.project else "")
            + ": a fábrica usa esse mesmo projeto, sem criar outro."
        )
    others = [s for s in audit.services if s.name != "Firebase"]
    if others:
        lines.append(
            "- Serviços de fora que o produto já usa: "
            + "; ".join(f"{s.name} ({s.kind})" for s in others)
            + ". A fábrica usa o que existe, sem criar contas novas."
        )
    if audit.deploy_workflows:
        lines.append(
            "- O GitHub já publica o produto sozinho: "
            + ", ".join(sorted({w.target for w in audit.deploy_workflows}))
            + "."
        )
    lines.append("")
    lines.append("## O que a fábrica fará com isso")
    lines.append(
        "- Registrou a arquitetura observada na Constituição do projeto, que todo Loompa lê: "
        "nada de bibliotecas novas sem uma decisão registrada."
    )
    lines.append(
        "- Trabalha só nesta máquina: nada vai ao GitHub, a menos que você peça nas Configurações."
    )
    lines.append(
        "- Junta as entregas aprovadas sem trocar a versão em que você está trabalhando nesta "
        "pasta; se você também edita o produto, o mais tranquilo é a fábrica ter uma pasta só "
        "dela (uma cópia do repositório) e você seguir na sua."
    )
    if audit.warnings:
        lines.append("")
        lines.append("## Pontos de atenção")
        lines.extend(f"- {w}" for w in audit.warnings)
    lines.append("")
    lines.append("## Próximo passo")
    lines.append(
        "- A conversa de abertura com o Product Owner, no painel: ele lê o produto, conta o que "
        "entendeu e confirma com você o que ele faz hoje. O que estiver errado acima, corrija ali."
    )
    return "\n".join(lines) + "\n"
