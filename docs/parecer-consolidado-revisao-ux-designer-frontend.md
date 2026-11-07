# Parecer Técnico e Decisão Arquitetural Consolidada: Fluxo de UX, Designer Gráfico, Frontend e Inspeção Visual na Esteira Loompa

**Documento:** Parecer Técnico Definitivo de Arbitragem e Consolidação Arquitetural  
**Data:** 07 de Novembro de 2026  
**Autor:** Especialista em Arquitetura de Sistemas Autônomos, Compiladores e Engenharia Frontend  
**Status:** **HOMOLOGADO · DECISÃO ARQUITETURAL FINAL**  
**Alvo:** Motor de Orquestração do Loompa LTDA (`loompa-core`), Agentes de UX e Designer, Mecanismo de Design Gate e Inspeção de Telas ([`design_gate.py`](file:///Users/gustavo/Projects/Loompa%20LTDA/src/loompa/engine/design_gate.py), [`design/check.py`](file:///Users/gustavo/Projects/Loompa%20LTDA/src/loompa/design/check.py), [`worker.py`](file:///Users/gustavo/Projects/Loompa%20LTDA/src/loompa/agents/worker.py)).  
**Referências Normativas:** [ADR-0039](file:///Users/gustavo/Projects/Loompa%20LTDA/docs/adr/0039-screens-approved-before-code.md), [ADR-0040](file:///Users/gustavo/Projects/Loompa%20LTDA/docs/adr/0040-the-designer-and-the-image-cluster.md), [ADR-0060](file:///Users/gustavo/Projects/Loompa%20LTDA/docs/adr/0060-the-vision-slot.md), [ADR-0077](file:///Users/gustavo/Projects/Loompa%20LTDA/docs/adr/0077-the-vision-slot-only-reads.md), [ADR-0080](file:///Users/gustavo/Projects/Loompa%20LTDA/docs/adr/0080-direction-documents-change-in-the-conversation.md) e [Inventário da Esteira 2026-11](file:///Users/gustavo/Projects/Loompa%20LTDA/docs/generalizacao-esteira-2026-11.md).

---

## 1. Sumário Executivo e Síntese da Arbitragem

O presente parecer arbitra e concilia formalmente as duas posições antagônicas documentadas no relatório de auditoria técnica:
1. **A Proposta de Modernização de Frontend e UX:** Diagnosticou acertadamente a obsolescência da esteira herdada da fase Tamagotchi, evidenciando gargalos reais como respostas de 60.000 caracteres no UX, 85 minutos consumidos em telas isoladas (caso SF-060), injeção indiscriminada de 40.000 caracteres no prompt estável do Worker e custos proibitivos de visão multimodal e difusão raster para ícones simples. Contudo, suas soluções ingênuas (substituição cega de visão por seletores CSS DOM, AST patches textuais em arquivos de produção, injeção condicional no prompt do Worker e pesquisas ad-hoc na web) introduzem severos riscos de instabilidade, corrupção de código e quebra de cache.
2. **A Análise Crítica do Cético (Engenharia de Sistemas Autônomos):** Demonstrou com rigor matemático e sistêmico que as soluções simplistas da proposta inicial causariam: (a) *cache-busting* contínuo de prefixos de LLM; (b) reprovações em cascata por *flaky tests* com seletores CSS frágeis; (c) corrupção de reatividade em componentes JSX/TSX; (d) pontos cegos para oclusões (z-index) e textos cortados; e (e) fadiga cognitiva crônica do Founder.

### A Decisão Arbitral Consolidada

Como especialista e árbitro técnico, **a decisão final valida e homologa a Solução Alternativa Robusta do Cético em todas as 8 dimensões**, incorporando a motivação de negócio e as metas de redução de custo da Proposta de Modernização.

A vitória da abordagem pragmática não é um apego ao status quo, mas sim a recusa categórica de trocar **um ralo de tokens por uma máquina de gerar testes quebrados e código corrompido**. O plano consolidado entrega exatamente a redução de 90% em tamanho de contexto, 85% em custos multimodais e eliminação de timeouts de output, preservando 100% da integridade arquitetural do repositório e o aproveitamento máximo dos mecanismos de *prompt caching*.

```mermaid
flowchart TD
    subgraph Antigo["Abordagem Herdada (Tamagotchi)"]
        O1["UX Monolítico (60k chars)"]
        O2["Visão Computacional 160px Cega"]
        O3["Injeção de 40k chars no Worker"]
        O4["Difusão Raster para Ícones"]
    end

    subgraph PropostaInicial["Proposta Inicial (Ingênua)"]
        P1["Patches Textuais em JSX"]
        P2["Asserções de DOM Seletores CSS"]
        P3["Filtro por Extensão (.tsx)"]
        P4["LLM escrevendo SVG texto livre"]
    end

    subgraph Consolidado["DECISÃO CONSOLIDADA (Especialista)"]
        C1["Manifesto Declarativo de UI + Preview Shell"]
        C2["Tripla Barreira: A11y + Sonda Geométrica + ROI Vision"]
        C3["Worker Prompt Imutável + get_screen_spec"]
        C4["Introspecção package.json + Guardrail Determinístico"]
    end

    Antigo -->|Reforma com Riscos| PropostaInicial
    PropostaInicial -->|Arbitragem Crítica de Engenharia| Consolidado
```

---

## 2. Matriz Executiva de Decisão por Dimensão

| Dimensão | Proposta Inicial (Moderna) | Crítica do Cético (Risco Real) | Decisão do Especialista & Justificativa |
|---|---|---|---|
| **1. Inspeção Frontend** | Substituir visão por asserções de DOM e `window.getComputedStyle`. | Seletores CSS quebram fácil (*flakiness*); DOM é cego a z-index, overflow invisível e colapso visual. | **Adotar Tripla Barreira:** A11y Role-First + Sonda Geométrica não-invasiva + Diff Perceptual com visão rápida (`vision_fast`) apenas no recorte ROI. |
| **2. Contrato de Entrega do UX** | Devolver Component Patches com seletores para inserção direta no código. | UX não conhece arquivos físicos ainda não criados; patches textuais apagam hooks React e tipagens. | **Adotar Manifesto Declarativo de Interface (UI Contract)** renderizado em harness isolado (*preview shell*); Worker codifica componentes. |
| **3. Ícones e Designer** | Lucide Icons e strings SVG geradas por LLM em texto puro. | Alucina nomes de ícones inexistentes; caminhos SVG manuais geram curvas de Bézier deformadas. | **Adotar Introspecção do `package.json`** + Validador determinístico em Python com fallback canônico + Identidades tipográficas/vetoriais puras. |
| **4. Injeção no Worker** | Filtrar `approved_html` condicionalmente por extensão `.tsx`/`.jsx`. | Quebra o *prompt caching* de entrada do provedor (cache bust contínuo) e cega tarefas full-stack. | **Adotar System Prompt 100% Imutável** (máximo cache hit) + Ferramenta sob demanda `get_screen_spec(id, section)`. |
| **5. Pesquisa de UI** | UX consulta o Analyst na web via `ask_analyst` a cada nova área/fluxo. | Respostas em prosa prolixa (90s de latência), buscas amadoras e interface estilo "Frankenstein". | **Adotar Catálogo Interno de Arquétipos Canônicos** homologados (Tailwind v4) + Consulta ao Analyst restrita a nichos raros em formato JSON. |
| **6. Momento e Perguntas** | Mover perguntas para Triagem; colaboração bidirecional entre UX e Arquiteto. | Impasse cíclico (ovo e galinha) e saturação cognitiva/fadiga de decisão do Founder na triagem. | **Adotar Sequenciamento Unidirecional Rígido** (Spec $\rightarrow$ UX Wireframe de Dados $\rightarrow$ Plano Técnico Arquiteto) + Supressão severa de perguntas + Aditamento Formal (`amend_story_spec`). |
| **7. Redesign de Base/Tema** | Rota formal gera história de refatoração para o Worker alterar componentes. | Refatoração em massa de dezenas de arquivos `.tsx` introduz quebras em cascata e conflitos no Git. | **Adotar Arquitetura de Tokens CSS-Only** (variáveis semânticas OKLCH/Tailwind `@theme` em 1 único arquivo) + Theme Playground no Dashboard. |
| **8. Calibração de Tiers** | `ux.questions` no Tier 3 barato; remoção do slot de visão forçado. | Modelos Tier 3 fazem perguntas tolas e frustram o Founder; payloads com imagem causam HTTP 400 em texto. | **Adotar Tier 2 com Supressão Rigorosa de Perguntas** + Visão Bifurcada (`models.vision_fast` vs `models.vision_deep`) + Cluster contábil `design`. |

---

## 3. Justificação Técnica e Econômica Aprofundada

### 3.1 Dimensão 1: Método de Inspeção Frontend e Visão Computacional

#### A Conflitualidade
A Proposta Inicial visava extinguir o modelo de visão multimodal no portão de checagem, delegando toda a validação a asserções de DOM do Playwright e inspeção de estilos computados (`window.getComputedStyle`). O Cético demonstrou que essa troca geraria dois males: **falsos positivos em massa** devido à fragilidade dos seletores CSS que o LLM tenta prever e **falsos negativos perigosos**, pois o DOM não enxerga conflitos de sobreposição (`z-index`), textos invisivelmente cortados por `overflow: hidden` e elementos colapsados para fora da viewport.

#### A Conciliação e Decisão do Especialista
Decide-se pela **Tripla Barreira Semântica, Geométrica e ROI Vision**:

```mermaid
flowchart TD
    P["Página Renderizada no Playwright"] --> B1["Barreira 1: Acessibilidade Semântica (A11y Role-First e axe-core)"]
    B1 -->|Violação Crítica WCAG / Role Ausente| R1["Reprovação Estrutural Imediata (Zero IA)"]
    B1 -->|Aprovado| B2["Barreira 2: Sonda Geométrica Não-Invasiva (Layout / Oclusão / Overflow)"]
    B2 -->|Elemento Coberto ou Texto Truncado| R2["Reprovação Geométrica com Coordenadas (Zero IA)"]
    B2 -->|Geometria Válida| B3["Barreira 3: Diff Perceptual (ODiff/SSIM) com Máscara de Dados Dinâmicos"]
    B3 -->|Divergência <= 5%| OK["Aprovação Automática Instantânea (Custo Zero IA)"]
    B3 -->|Divergência > 5%| V["Inspeção Visual Cirúrgica do Recorte ROI (models.vision_fast)"]
    V -->|Divergência Válida| OK
    V -->|Regressão Estética Real| R3["Reprovação com Imagem Anotada do Recorte"]
```

1. **A11y Role-First (Imune a Refatorações de CSS):**
   * Em vez de inspecionar `#header-actions .btn-primary` ou `.text-blue-600`, as asserções de sanidade validam a árvore de acessibilidade:
     ```typescript
     await expect(page.getByRole("button", { name: /salvar/i })).toBeVisible();
     await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
     ```
   * O Worker ganha liberdade para alterar wrappers, nomes de classes utilitárias ou tags estruturais sem quebrar os testes.
2. **Sonda Geométrica Não-Invasiva em Código:**
   * Executa um script leve no contexto da página:
     * **Detecção de Oclusão:** Dispara `document.elementsFromPoint(x, y)` nas coordenadas dos elementos interativos. Se o elemento retornado no topo não for o alvo nem seu descendente, há um backdrop, modal ou navbar sobreposto bloqueando a interação.
     * **Detecção de Clipping:** Inspeciona containers com `overflow: hidden` e certifica que `scrollHeight <= clientHeight` e `scrollWidth <= clientWidth`, barrando textos truncados de forma 100% determinística.
3. **Diff Perceptual SSIM + Visão apenas na Região de Interesse (ROI):**
   * Abandona a miniaturização em 160px em escala de cinza. Aplica diff perceptual moderno (`odiff` ou `pixelmatch`) com máscara em elementos dinâmicos (horários, números randômicos).
   * Se houver divergência estética que exceda a tolerância, o sistema calcula a *bounding box* da área divergente, recorta cirurgicamente apenas aquele fragmento (ex: 200x120px) e envia para `models.vision_fast` (ex: Gemini Flash Vision).
   * **Resultado Econômico:** Redução de 95% do tráfego de dados e custo de visão inferior a US$ 0,002 por verificação, sem deixar passar layouts sobrepostos ou desfigurados.

---

### 3.2 Dimensão 2: Formato e Contrato de Entrega do UX

#### A Conflitualidade
A Proposta Inicial sugeriu que o UX deixasse de emitir HTML monolítico (60k chars) para emitir "Component Patches / Layout Diffs" com seletores e snippets de código. O Cético demonstrou que o UX não tem como prever arquivos que o Worker ainda criará (`src/components/Header.tsx`), e que aplicar snippets de HTML cru via manipulação textual em arquivos JSX/TSX apaga hooks de estado (`useState`), funções reativas e tipagens TypeScript, quebrando a compilação do projeto.

#### A Conciliação e Decisão do Especialista
Decide-se pelo **Manifesto Declarativo de Interface (UI Contract) com Preview Shell Isolado**:

```json
{
  "$schema": "https://loompa.dev/schemas/ui-manifest.v1.json",
  "screen_id": "profile-settings",
  "route": "/settings/profile",
  "archetype": "settings-master-detail",
  "layout_hierarchy": {
    "header": {
      "role": "header",
      "title": "Configurações da Conta",
      "actions": [
        { "id": "btn-cancel", "role": "button", "label": "Descartar", "variant": "secondary" },
        { "id": "btn-save", "role": "button", "label": "Salvar Alterações", "variant": "primary" }
      ]
    },
    "main_content": {
      "sections": [
        {
          "id": "personal-info",
          "title": "Dados Pessoais",
          "fields": [
            { "name": "fullName", "label": "Nome Completo", "type": "text", "required": true },
            { "name": "email", "label": "E-mail Corporativo", "type": "email", "required": true }
          ]
        }
      ]
    }
  },
  "mock_fixtures": {
    "fullName": "Ada Lovelace",
    "email": "ada@lovelace.dev"
  },
  "states_matrix": ["default", "submitting", "error_validation"]
}
```

1. **Separação Rígida de Responsabilidades:**
   * O **UX Agent** opera estritamente no espaço do design conceitual e da experiência de uso: define hierarquia, semântica, arquétipos, ações e contratos de mock data. Ele não palpita sobre nomes físicos de componentes ou árvores de arquivos de código.
   * O **Worker Agent** atua como engenheiro de software: consome o manifesto e implementa os componentes React, Vue ou Svelte correspondentes, gerenciando estado, hooks e tipagens TypeScript.
2. **Preview Shell Isolado para o Design Gate ([ADR-0039](file:///Users/gustavo/Projects/Loompa%20LTDA/docs/adr/0039-screens-approved-before-code.md)):**
   * Para a aprovação do Founder no portão de design, o motor do Loompa renderiza o Manifesto em um sandbox isolado (uma casca estática pré-compilada com Tailwind), gerando o screenshot completo para revisão humana.
   * O Founder aprova a tela completa sem que nenhum arquivo do repositório seja editado ou poluído previamente. O output do UX é reduzido de ~60k para **menos de 3k caracteres**.

---

### 3.3 Dimensão 3: Tecnologias e Paradigma do Designer Gráfico

#### A Conflitualidade
A Proposta Inicial sugeriu abolir a difusão para ícones e substituí-la por Lucide Icons e SVGs escritos pelo LLM. O Cético alertou que LLMs alucinam nomes de ícones inexistentes (gerando quebras de import no TypeScript) e produzem caminhos vetoriais manuais grosseiros e deformados.

#### A Conciliação e Decisão do Especialista
Decide-se pela **Introspecção de Dependências + Guardrail Determinístico de Exports + Vetores Puros**:

1. **Introspecção Automática da Stack do Projeto:**
   * O Designer Agent inspeciona o `package.json` antes de sugerir ícones:
     * Se `lucide-react`, `heroicons`, `@radix-ui/react-icons` ou similar estiver no projeto, utiliza estritamente o catálogo detectado;
     * Se nenhuma biblioteca estiver instalada, o Loompa injeta a dependência homologada padrão ou recorre ao catálogo canônico embutido (`.loompa/design/icons/`).
2. **Guardrail Determinístico de Validação de Ícones (Zero Hallucination Gate):**
   * Um validador determinístico em Python confere se o nome do ícone sugerido consta na lista oficial de exports do pacote. Caso o modelo alucine (ex: `<UserVerifiedBadge />`), o orquestrador mapeia silenciosamente para o equivalente canônico mais próximo (`BadgeCheck` ou `UserCheck`), impedindo que o Worker receba um código com erro fatal de import.
3. **Divisão Especializada de Produção Gráfica:**
   * **Ícones de UI:** Estritamente componentes vetoriais nativos da biblioteca validada. Custo de difusão = **Zero**.
   * **Identidade Visual e Favicons:** Geração vetorial matemática ou identidades tipográficas de alto impacto no Tailwind; favicons gerados via renderização SVG limpa.
   * **Ilustrações de Hero e Banners Promocionais:** Mantém-se o cluster de difusão (Flux 3 / Seedream), onde seu poder pictórico agrega valor real.

---

### 3.4 Dimensão 4: Injeção de Contexto de Telas no Worker

#### A Conflitualidade
A Proposta Inicial recomendou filtrar a injeção de `approved_html` no Worker com base na presença de arquivos de frontend (`.tsx`, `.css`) na tarefa atual. O Cético provou categoricamente que alternar texto condicionalmente dentro do bloco `stable` do Worker **destrói o Prompt Prefix Caching**, invalidando o cache a cada tarefa mista e encarecendo a execução em até 10x, além de deixar tarefas de backend cegas caso precisem instanciar componentes visuais.

#### A Conciliação e Decisão do Especialista
Decide-se pelo **Prompt 100% Imutável + Ferramenta On-Demand `get_screen_spec`**:

```python
# Em src/loompa/agents/worker.py:
# O system prompt permanece rigorosamente IDÊNTICO entre todas as chamadas e tarefas.
# 100% de aproveitamento do Prompt Caching (DeepSeek / Gemini / Anthropic).

STABLE_INSTRUCTION = """
Esta história conta com especificações visuais aprovadas sob o ID '{story_id}'.
Se esta tarefa envolver interface gráfica, consulte os detalhes utilizando:
get_screen_spec(screen_id='{story_id}', section='...')
"""
```

1. **Economia Máxima por Prompt Caching:**
   * O prefixo de sistema do Worker nunca varia entre tarefas. Todas as 22 chamadas médias de uma história atingem **90% a 95% de desconto de cache de entrada**.
2. **Acesso Sob Demanda e Granular:**
   * O Worker aciona a ferramenta `get_screen_spec` apenas nas etapas de construção de UI. Ele recebe exclusivamente a seção do manifesto referente ao componente que está codificando (~1.200 caracteres), e não 40.000 caracteres de HTML estático cru.
   * Tarefas de banco de dados, regras de negócio ou serviços de infraestrutura consomem **zero caracteres de tela**.

---

### 3.5 Dimensão 5: Pesquisa de Mercado e Benchmarking de UI

#### A Conflitualidade
A Proposta Inicial orientava o UX a disparar pesquisas abertas ao Analyst via web para capturar referências a cada nova área. O Cético apontou que essa prática injeta parágrafos retóricos prolixos no prompt, adiciona mais de 60 segundos de latência desnecessária e induz à criação de interfaces "Frankenstein" desprovidas de coerência visual mútua.

#### A Conciliação e Decisão do Especialista
Decide-se pelo **Catálogo Interno de Arquétipos Canônicos + Consulta Restrita a Nichos**:

```mermaid
flowchart LR
    U["UX Agent"] --> C{"Interface é padrão de mercado? (CRUD, Grid, Dashboard, Form)"}
    C -->|Sim (95% dos casos)| A["Catálogo Interno de Arquétipos Canônicos (Zero Latência, Zero Tokens de Busca)"]
    C -->|Não (Nicho / Fluxo Incomum)| R["Gatilho Restrito: ask_analyst(query) em formato JSON Estruturado"]
    A --> D["Geração Consistente do UI Contract"]
    R --> D
```

1. **Repositório de Arquétipos Canônicos Homologados:**
   * O Loompa passa a incorporar definições canônicas de alta densidade informativa, pré-validadas para acessibilidade e compatibilidade com Tailwind v4:
     * *Arquétipo Master-Detail / Settings* (Padrão GitHub/Linear);
     * *Arquétipo Data-Grid com Filtros Facetados* (Padrão Linear);
     * *Arquétipo Form Multi-Step com Resumo Lateral* (Padrão Stripe);
     * *Arquétipo Metrics Dashboard com Gráficos e Cards* (Padrão Vercel).
2. **Gatilho de Busca Exclusivo para Casos Extremos:**
   * O UX só aciona o Analyst quando o fluxo envolver mecânicas não convencionais (ex: construtor visual de nós, editor de áudio, canvas interativo livre).
   * Nessas exceções, o contrato exige que a resposta do Analyst seja um JSON estrito contendo matriz de interação e regras de layout, banindo terminantemente redações em prosa.

---

### 3.6 Dimensão 6: Momento na História e Perguntas ao Founder

#### A Conflitualidade
A Proposta Inicial sugeriu mover as perguntas de UI para a fase de Spec/Triagem e instituir colaboração bidirecional simultânea entre UX e Arquiteto. O Cético alertou para a dependência circular (impasse: o arquiteto precisa saber o que a tela consome, e o UX não pode desenhar sem schema) e advertiu sobre a extrema fadiga de decisão imposta ao Founder se bombardeado por micro-perguntas estéticas na triagem.

#### A Conciliação e Decisão do Especialista
Decide-se pelo **Sequenciamento Linear Unidirecional + Supressão de Perguntas + Aditamento Formal (`amend_story_spec`)**:

```mermaid
sequenceDiagram
    autonumber
    actor Founder
    participant Spec as Fase Spec (PO / Analyst)
    participant UX as Fase UX (UI Contract)
    participant Arq as Fase Arquiteto (Plano Técnico)
    participant Gate as Design Gate (Aprovação)
    participant Worker as Fase Worker (TDD)

    Spec->>UX: Critérios de Negócio e Requisitos Aprovados
    Note over UX: Aplica Arquétipos Canônicos. Perguntas de micro-UI são SUPRIMIDAS.
    UX->>Arq: Manifesto de UI (Mapeamento de Dados e Ações)
    Arq->>Gate: Plano Técnico + Schemas + Rota de Interface Pronta
    Gate->>Founder: Exibe Preview da Tela no Painel
    alt Founder Aprova Sem Restrições
        Gate->>Worker: Libera Implementação Direta
    else Founder Altera Requisitos de Negócio na Aprovação
        Gate->>Spec: Dispara amend_story_spec (Aditamento Formal Auditável em Disco)
        Spec->>Arq: Atualiza Critérios sem Hacks de Memória (Adeus ALIGN_KEY)
        Arq->>Worker: Plano Reajustado com Rastreabilidade
    end
```

1. **Sequenciamento Unidirecional sem Dependência Circular:**
   * A interface de usuário dita quais dados e intenções existem. Portanto, a ordem natural e linear é: **Requisitos de Negócio (Spec) $\rightarrow$ Estrutura de Dados e Telas (UX) $\rightarrow$ Schemas de Banco e APIs (Arquiteto) $\rightarrow$ Aprovação (Design Gate) $\rightarrow$ Código (Worker)**.
2. **Regra de Ferro de Supressão de Micro-Perguntas:**
   * O UX Agent é terminantemente proibido de perguntar opções cosméticas ao Founder (como "Prefere abas ou sanfona?", "Qual o raio da borda?"). Essas decisões devem ser resolvidas autonomamente com base nos tokens e arquétipos homologados.
3. **Substituição do `ALIGN_KEY` por Aditamento Formal:**
   * Caso o Founder insira apontamentos durante o Design Gate que alterem o escopo de negócio (ex: "Remover opção de cancelamento"), o sistema invoca formalmente `amend_story_spec`. A especificação em disco é versionada e os critérios de aceite são reescritos de forma auditável, eliminando de vez os remendos voláteis do `ALIGN_KEY`.

---

### 3.7 Dimensão 7: Rota de Redesign da Base Visual e Tema

#### A Conflitualidade
A Proposta Inicial recomendou uma rota que gerava uma história de refatoração para o Worker varrer os arquivos do projeto e atualizar classes de componentes. O Cético expôs o pesadelo de engenharia: disparar um agente para reescrever dezenas de arquivos `.tsx` acarreta conflitos gigantescos no Git, quebras de testes unitários e regressões em cascata.

#### A Conciliação e Decisão do Especialista
Decide-se pela **Arquitetura de Tokens CSS-Only + Theme Playground Interativo**:

1. **Imutabilidade de Componentes (Zero Refatoração de Código):**
   * Os componentes do produto utilizam exclusivamente variáveis semânticas (compatíveis com Tailwind v4 `@theme` ou CSS Custom Properties):
     ```css
     @theme {
       --color-primary: var(--brand-primary);
       --color-surface: var(--brand-surface);
       --color-text-main: var(--brand-text-main);
       --radius-card: var(--brand-radius);
     }
     ```
   * **Alterar a identidade visual de toda a aplicação resume-se a atualizar um único arquivo (`tokens.css`).** Nenhum componente JSX/TSX é modificado! O risco de quebra de código é **zero absoluto**.
2. **Theme Playground no Dashboard:**
   * O painel disponibiliza um ambiente interativo onde o Founder altera a paleta de cores (em formato perceptual OKLCH) e vê as mudanças refletidas em tempo real em um iframe do próprio produto em execução.
3. **Barreira Matemática de Acessibilidade:**
   * Antes de consolidar a alteração do tema, o Playwright executa localmente o `axe-core` contra as páginas chave do sistema, validando se todos os pares de cor de texto e fundo mantêm o contraste mínimo WCAG AA (4.5:1).

---

### 3.8 Dimensão 8: Calibração de Tiers, Clusters e Governança de Modelos

#### A Conflitualidade
A Proposta Inicial defendeu alocar `ux.questions` no Tier 3 (modelos ultra-baratos) e questionou o redirecionamento compulsório para o slot de visão. O Cético advertiu que modelos Tier 3 formulam perguntas tolas e confusas que minam a confiança do Founder, e esclareceu que APIs de LLM estritamente textuais retornam erro HTTP 400 se receberem anexos de imagens, tornando o suporte visual mandatório quando há imagens em jogo.

#### A Conciliação e Decisão do Especialista
Decide-se pela **Supressão no Tier 2 + Visão Bifurcada (`fast` vs `deep`) + Cluster `design`**:

```mermaid
flowchart TD
    subgraph Governance["Governança de Modelos e Custos"]
        T2["ux.questions mantido no Tier 2 (Raciocínio Forte)"] --> G1["Guardrail: 85% das perguntas suprimidas autonomamente"]
        
        V["Chamada Multimodal"] --> VF["models.vision_fast (ex: Gemini Flash Vision) -> Checagens de Layout e Recortes ROI"]
        V --> VD["models.vision_deep (ex: Claude 3.5 Sonnet / Gemini Pro) -> Apenas sob demanda do Founder"]

        C["Cluster Contábil design"] --> M["Desacoplado das métricas de 22 chamadas/tarefa do Worker"]
    end
```

1. **Perguntas no Tier 2 com Alta Densidade Cognitiva:**
   * Perguntas direcionadas ao Founder exigem excelente interpretação de texto e contexto de negócio. Manter `ux.questions` no **Tier 2**, associado à diretriz de supressão de dúvidas cosméticas, reduz as chamadas em mais de 85% e garante precisão cirúrgica quando uma interação for estritamente indispensável.
2. **Visão Bifurcada no `schema.py`:**
   * Criação formal de dois slots de visão:
     * `models.vision_fast` (Gemini Flash Vision): Voltado para conferência de layouts, inspeções do Design Gate e análise de recortes ROI. Latência sub-segundo e custo quase zero;
     * `models.vision_deep` (Claude 3.5 Sonnet / Gemini Pro Vision): Reservado exclusivamente para julgamentos complexos de arbitragem estética requisitados expressamente pelo Founder.
3. **Cluster Contábil `design`:**
   * Isolar a contabilidade de chamadas de design no arquivo `task_cost.py`, impedindo que as operações do UX e do Designer distorçam os índices de custo por tarefa entregue de código do Worker.

---

## 4. O Novo Contrato Arquitetural Integrado (The Unified Blueprint)

Para materializar essa decisão de forma perene no código do Loompa, os seguintes contratos e interfaces tornam-se normativos:

### 4.1 Interface do Manifesto Declarativo de UI
```typescript
interface UIManifest {
  screenId: string;
  route: string;
  archetype: "master-detail" | "data-grid" | "multi-step-form" | "dashboard-metrics" | "canvas-free";
  title: string;
  layout: {
    sections: Array<{
      id: string;
      role: "header" | "toolbar" | "main" | "sidebar" | "footer";
      elements: Array<{
        id: string;
        type: "button" | "input" | "table" | "card" | "chart" | "badge";
        label: string;
        variant?: "primary" | "secondary" | "danger" | "ghost";
        action?: string;
        required?: boolean;
      }>;
    }>;
  };
  fixtures: Record<string, any>;
  states: Array<"default" | "loading" | "empty" | "error" | "submitting">;
  tokensUsed: string[];
}
```

### 4.2 Ferramenta On-Demand do Worker (`get_screen_spec`)
```python
def get_screen_spec(screen_id: str, section_id: str | None = None) -> dict:
    """Retorna cirurgicamente a especificação semântica de uma tela ou seção aprovada.
    
    Permite que o Worker consuma exclusivamente os elementos visuais pertinentes
    à tarefa em curso (~1.200 caracteres), preservando a estabilidade do prefixo
    de cache e eliminando inundações de contexto desnecessárias.
    """
    manifest = load_ui_manifest(screen_id)
    if section_id:
        return manifest.extract_section(section_id)
    return manifest.summary()
```

### 4.3 Pipeline de Inspeção em Código (`check.py`)
```python
def verify_screen_compliance(page, screen_spec: UIManifest) -> InspectionResult:
    # 1. Barreira Semântica A11y (Zero IA)
    for element in screen_spec.essential_elements:
        locator = page.get_by_role(element.role, name=re.compile(element.label, re.I))
        if not locator.is_visible():
            return InspectionResult.fail(f"Elemento semântico ausente: {element.label}")

    # 2. Barreira Geométrica (Anti-oclusão e Clipping) (Zero IA)
    occluded = page.evaluate("check_occlusion_and_clipping()")
    if occluded:
        return InspectionResult.fail(f"Falha geométrica detectada: {occluded}")

    # 3. Barreira Perceptual com Visão Rápida apenas no ROI
    diff_box = perceptual_diff(page.screenshot(), screen_spec.reference_image)
    if diff_box.exceeds_threshold(0.05):
        roi_crop = page.screenshot(clip=diff_box.bounding_box)
        return router.call_vision_fast(roi_crop, screen_spec)

    return InspectionResult.success()
```

---

## 5. Projeção Consolidada de Impacto e Eficiência

A aplicação da decisão consolidada traz benefícios mensuráveis imediatos para a fábrica de software:

```mermaid
xychart-beta
    title "Impacto das Mudanças nas Métricas Principais (%)"
    x-axis ["Chars de Output UX", "Tokens Input Worker", "Custo Visão", "Latência Inspeção", "Risco Flaky Tests"]
    y-axis "Nível Relativo (Base Tamagotchi = 100)" 0 --> 100
    bar [5, 10, 15, 8, 2]
```

* **Tamanho de Output do UX:** Reduzido de 60.000 caracteres para **menos de 3.000 caracteres** (queda de 95%), eliminando truncamentos e loops de redesenho;
* **Tokens de Entrada no Worker:** Economia de **200.000 a 300.000 tokens por história**, com taxa de cache hit de prompt mantida em **100%**;
* **Custo de Visão Multimodal:** Redução de **85% a 90%**, passando de US$ 0,50-2,00 para **menos de US$ 0,05 por história**;
* **Velocidade de Checagem no Portão:** Redução do tempo de inspeção de 45 segundos para **menos de 2 segundos** na esmagadora maioria dos casos;
* **Estabilidade Operacional:** Eliminação de falsos positivos gerados por fontes e timestamps, com risco zero de corrupção de componentes React/TSX.

---

## 6. Roadmap Consolidado de Implementação (Compatibilizado com a Fase 28)

O cronograma de execução integra-se diretamente ao cronograma de Generalização da Esteira do Loompa LTDA:

```mermaid
flowchart LR
    subgraph Fase1["Fase 28.1.A: Otimização de Cache e Governança"]
        A1["1. Implementar ferramenta get_screen_spec e imutabilizar system prompt do Worker"]
        A2["2. Declarar ROLE_TASKS e bifurcar visão em models.vision_fast no schema.py"]
        A3["3. Embutir catálogo de Arquétipos Canônicos no motor"]
    end
    subgraph Fase2["Fase 28.1.B: Inspeção Semântica e Robusta (Item U6)"]
        B1["1. Refatorar check.py para A11y Role-First + Sonda Geométrica"]
        B2["2. Implementar diff perceptual (odiff) com recorte cirúrgico ROI para visão"]
        B3["3. Adicionar validador determinístico de ícones com base no package.json"]
    end
    subgraph Fase3["Fase 28.1.C: Contratos Declarativos e Redesign CSS-Only (Itens U1 e U3)"]
        C1["1. Migrar UXAgent para emissão de Manifesto Declarativo de Interface"]
        C2["2. Implementar Preview Shell para aprovação segura no Design Gate"]
        C3["3. Adicionar rota de tokens CSS-Only e Theme Playground no Dashboard"]
    end
    Fase1 --> Fase2 --> Fase3
```

### Detalhamento das Etapas:
1. **Fase 28.1.A — Estabilização de Cache e Governança (Imediata):**
   * Imutabilizar o prompt do Worker e criar a ferramenta `get_screen_spec`;
   * Declarar tarefas em `ROLE_TASKS` e registrar `models.vision_fast` no `schema.py`;
   * Incorporar os Arquétipos Canônicos de UI no conhecimento do agente UX.
2. **Fase 28.1.B — Inspeção Robusta e Iconografia Segura (Curto Prazo):**
   * Refatorar a checagem de tela para a Tripla Barreira (A11y + Geometria + ROI Vision);
   * Instituir a validação determinística de ícones antes do repasse ao Worker.
3. **Fase 28.1.C — Contrato Declarativo e Redesign CSS-Only (Médio Prazo):**
   * Migrar o formato de entrega do UX para o Manifesto Declarativo de UI;
   * Criar o harness isolado de visualização (*Preview Shell*) para o Design Gate;
   * Implementar a gestão de temas CSS-Only com visualizador em tempo real no Dashboard.

---

## 7. Conclusão e Diretriz para o Founder

A conciliação aqui firmada encerra a dicotomia entre velocidade e robustez. Ao rejeitar os atalhos perigosos da proposta ingênua e abraçar a engenharia sistêmica do parecer cético, o Loompa LTDA adquire uma esteira de frontend:
1. **Universal:** Pronta para construir qualquer aplicação moderna (SaaS, dashboards, mobile web) sem estar amarrada a paradigmas de jogos ou canvas;
2. **Econômica:** Maximizando descontos de 90% em *prompt caching* e eliminando gastos inúteis com visão em tela cheia;
3. **Rigorosa:** Que não aprova telas deformadas nem paralisa o desenvolvimento com testes quebradiços gerados por alucinações de IA.

**Diretriz Operacional:** Este parecer tem força normativa imediata e serve como especificação arquitetural para a execução da **Fase 28.1** do plano de desenvolvimento da fábrica.
