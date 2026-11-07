"""Canonical UI Archetypes for the Loompa software factory.

Pre-approved, high-density, accessible layout archetypes that the UX Agent uses
to generate consistent, professional interfaces across any product without
requiring ad-hoc searches or micro-questions to the founder.
"""

from __future__ import annotations

from typing import Any

CANONICAL_ARCHETYPES: dict[str, dict[str, Any]] = {
    "settings-master-detail": {
        "label": "Configurações Master-Detail",
        "description": "Navegação lateral de seções com painel de formulário à direita (padrão GitHub/Linear).",
        "layout": "grid grid-cols-1 md:grid-cols-4 gap-6",
        "nav_role": "navigation",
        "content_role": "main",
        "a11y_rules": [
            "Abas ou links com aria-current='page' ou role='tab'",
            "Hierarquia clara de cabeçalhos (h1 para a página, h2 para a seção)",
            "Botões de ação alinhados à direita no rodapé da seção",
        ],
    },
    "data-grid": {
        "label": "Tabela de Dados com Filtros Facetados",
        "description": "Barra de busca e filtros no topo, tabela densa com paginação/scroll e ações por linha (padrão Linear/Vercel).",
        "layout": "flex flex-col gap-4",
        "nav_role": "toolbar",
        "content_role": "table",
        "a11y_rules": [
            "Tabela semântica com <thead>, <tbody>, <th scope='col'>",
            "Campos de busca com aria-label explícito",
            "Estados de carregamento e estado vazio com feedback legível",
        ],
    },
    "multi-step-form": {
        "label": "Formulário Multi-Etapas com Resumo",
        "description": "Etapas numeradas de formulário com barra de progresso e cartão lateral de resumo (padrão Stripe).",
        "layout": "grid grid-cols-1 lg:grid-cols-3 gap-8",
        "nav_role": "progressbar",
        "content_role": "form",
        "a11y_rules": [
            "Labels associados explicitamente via htmlFor ou aninhamento",
            "Mensagens de erro associadas via aria-describedby",
            "Botões de avançar e voltar destacados com distinção clara de variantes",
        ],
    },
    "dashboard-metrics": {
        "label": "Painel de Métricas e Gráficos",
        "description": "Grade de cartões com indicadores chave de desempenho (KPIs) no topo e gráficos comparativos abaixo.",
        "layout": "grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4",
        "nav_role": "region",
        "content_role": "main",
        "a11y_rules": [
            "Cartões com role='region' ou <section> e aria-labelledby",
            "Indicadores com valor numérico e rótulo descritivo",
            "Gráficos com alternativa textual acessível (tabela ou sumário)",
        ],
    },
    "canvas-free": {
        "label": "Área Interativa Livre / Canvas",
        "description": "Área de desenho, nós, mapa ou canvas interativo com barra de ferramentas flutuante.",
        "layout": "relative w-full h-full overflow-hidden",
        "nav_role": "toolbar",
        "content_role": "application",
        "a11y_rules": [
            "Controles de zoom e pan acessíveis via teclado",
            "Feedback sonoro ou textual para ações no canvas",
        ],
    },
}


def archetype_summary() -> str:
    """Compact summary of canonical archetypes for inclusion in the UX system prompt."""
    lines = ["Canonical UI Archetypes (use these to guarantee consistent, accessible layouts):"]
    for key, spec in CANONICAL_ARCHETYPES.items():
        lines.append(f"- `{key}`: {spec['label']} — {spec['description']}")
    return "\n".join(lines)
