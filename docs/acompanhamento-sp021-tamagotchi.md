# Acompanhamento do SP-021 — Tamagotchi retrô (16/10/2026)

Sprint acompanhado no papel de fundador logo após as correções do SP-020 (`817d702`, `8dd0e13`,
`822bbd0`), a ADR-0061 e a nova governança da Sprint Meeting da ADR-0062 (`fb248b1`, `37468b3`,
`8c99091`). Objetivo: fazer o benchmark inicial, conduzir o brainstorm e a reunião de sprint para
colocar no SP-021 o máximo de cartões exercitando rotas, fluxos e processos distintos da fábrica, e
acompanhar a execução anotando cada falha e mantendo a lista de correções pós-SP-021.

## 0. Preparação e Benchmark

- **Reinício do motor:** o processo anterior (`pid 60950`, iniciado às 09:06) ainda rodava o código
  anterior aos commits do SP-020 e da ADR-0062. Foi encerrado às 19:44 e substituído por um novo
  processo `loompa run --watch -v` (`pid 81445`, log em `~/.loompa/tamagotchi-run-1944.log`).
- **Estado inicial do produto (`67f3fa5`):**
  - 132 histórias concluídas, 10 histórias no backlog (`S-112`, `SF-012`, `SF-011`, `S-072`,
    `S-073`, `S-080`, `SF-019`, `SF-017`, `SF-018`, `SF-020`), 0 decisões pendentes.
  - Regressão conhecida deixada pela `SB-005` no SP-020: `.botao-fisico` e `#campo-apelido` em
    `estilo.css` foram trocados de `var(--color-surface)` para `#FFFFFF` literal, contradizendo a
    tela aprovada de `SF-010`, e `tests/apelido.test.js` foi reescrito para exigir `#FFFFFF`.
- **Benchmark acumulado da fábrica (`loompa costs` / `loompa factory-health` antes do SP-021):**
  - Gasto acumulado: US$ 27,94 em 15.283 consultas.
  - Desempenho do Worker por modelo ("Nota da casa"):
    - `xiaomi/mimo-v2.6-flash`: 245 tarefas, **87% concluídas**, US$ 0,0173/entregue, 9,8 min/tarefa.
    - `xiaomi/mimo-v2.6-pro`: 42 tarefas (escaladas), **69% concluídas**, US$ 0,1091/entregue, 18,3 min/tarefa.
  - Escaladas ao Tier 1: 6 histórias escaladas, 6 entregues (100% de resgate), US$ 3,30 no Tier 1.
  - Comparativo dos últimos sprints:
    - **SP-018:** 7/7 entregues · 9h57 (8h50 ativas) · US$ 1,98 (US$ 0,28/história) · 6 retrabalhos.
    - **SP-019:** 9/10 entregues · 22h55 (16h50 ativas) · US$ 4,92 (US$ 0,54/história) · 13 alarmes falsos de prosa.
    - **SP-020:** 4/4 entregues · 7h34 (6,2 h de modelo) · US$ 0,88 (US$ 0,22/história) · rodou no motor antigo.

## 1. Brainstorm C-055

Aberto às 19:46 (`loompa chat brainstorm`, agora conduzido pelo `ProductManagerAgent` conforme
ADR-0061 §8) com seis ideias desenhadas para criar no backlog os tipos de rota que ainda faltavam:

| Ideia | Rota / mecanismo que exercita |
| --- | --- |
| 1. Reverter `#FFFFFF` nos botões e campo de apelido para `var(--color-surface)` | **Bugfix (`SB`)**, reprodutor prioritário, seletor de testes (`8dd0e13`), proteção de tela aprovada (`822bbd0`) e liberação de teste existente (`tests/apelido.test.js`) |
| 2. Construir o cartão do Diário do pet seguindo a tela aprovada da `SX-001` | **Código com tela já aprovada (`SF` citando `SX-001`)**, herança de tela aprovada sem redesenhar (ADR-0061 §6), injeção de CSS aprovado (`822bbd0`), comparação por visão |
| 3. Limpar contagens do Diário no botão "Apagar meus dados" | **Dependência encadeada (`depends_on` ideia 2)** + marcador `personal` (`compliance_review` pelo `ComplianceAgent`) |
| 4. Desenhar apenas a tela do Álbum de Colecionáveis (sem código) | **Rota de Design puro (`SX`, `DESIGN_ROUTE`)**, `UXAgent` + `DesignerAgent` + leitura de visão + fecho sem segunda pergunta |
| 5. Manual operacional e copy da Edição Colecionador nos documentos da empresa | **Rota de Documentação (`SD`, `DOCS_ROUTE`)**, escrita em `.loompa/docs/` pelo `StorytellerAgent` e revisão do PO sem worktree |
| 6. Relatório técnico sobre Web Audio API em PWAs no iOS Safari e Android Chrome | **Rota de Pesquisa (`SR`, `RESEARCH_ROUTE`)**, `AnalystAgent` com busca web (Tavily) e auditoria de citações |

*(Concluído o 1º turno às 19:51 — ~4m40s, incluindo pareceres O1 do Product Owner e O2 do Product Manager)*

Achados do 1º turno do Brainstorm C-055:

1. **[falha] O Product Manager (anfitrião do brainstorm) consulta a si mesmo (`O2 Product Manager Loompa`).**
   - Na ADR-0061 §8 (`1e0064b`), o anfitrião do brainstorm passou do `MasterAgent` para o
     `ProductManagerAgent` (`BRAINSTORM_SYSTEM` em `src/loompa/agents/brainstorm.py:49`).
   - Porém, `CONSULTANTS` (`brainstorm.py:223`) e `render_consultants()` (`brainstorm.py:274`)
     continuam oferecendo `product_manager` na lista `## Who you can consult`. O PM leu a lista,
     disse *"Estou consultando o Product Owner… e o Product Manager para encaixá-las na fase atual"*
     e abriu uma chamada `O2` para o próprio `ProductManagerAgent`.
   - Além disso, `CONSULT_SYSTEM` (`brainstorm.py:124`) e `consult()` (`brainstorm.py:392, 426`)
     ainda dizem *"The Master Loompa is shaping an idea"* / *"## Question from the Master"*, e
     `src/loompa/cli/chat.py:51, 177` ainda exibe *"O Master chama o Analyst ou o Architect"* e
     *"O Master acha que o rumo está claro"*.
2. **[falha] Rótulos duplicados (`Custo: Custo…`, `Benefício: Benefício:…`) e corte no fim de `Benefício` nos pareceres.**
   - Em `opinion_text` (`brainstorm.py:323-324`), o código prefixa `f"Custo: {o.cost}"` e
     `f"Benefício: {o.benefit}"` sem remover o prefixo quando o modelo já começa a frase com
     `"Custo..."` ou `"Benefício:..."`.
   - Em `brainstorm.py:481-482`, `opinion.benefit = founder_text(str(data.get("benefit") or ""), 900)`
     corta o campo individual em 900 caracteres antes do limite global de `OPINION_CHARS = 3000`.
     Com 6 ideias no brainstorm, tanto O1 quanto O2 saíram cortados no fim (`"…a ideia 2 dá ao jogador a…"`,
     `"…a ideia 5 prepara o material…"`).
3. **[falha] Falso positivo de "fontes descartadas" em pareceres internos sem busca web (`O1: 6 fontes`, `O2: 4 fontes`).**
   - Tanto `O1` (Product Owner) quanto `O2` (Product Manager) receberam nos Pontos de atenção:
     `• 6 fonte(s) citada(s) não apareceram nas consultas e foram descartadas.` / `• 4 fonte(s)...`.
   - Causa (`brainstorm.py:484-493` e `analyst.py:80-90`): `verified_source(ctx.root, s, seen)` só
     aceita URLs vistas em ferramentas web ou caminhos relativos que existam diretamente em `ctx.root / s`.
     Quando o PO ou o PM citam em `sources` IDs de histórias/ADRs/épicos do prompt (`SB-005`, `SX-001`,
     `ADR-0007`) ou caminhos do vault sem o prefixo `.loompa/` (`company/pricing.md`), `verified_source`
     retorna `False` e acusa fonte descartada — mesmo que `opinion_text` (`brainstorm.py:330`) só exiba
     URLs `http(s)://` na seção `Fontes`.
4. **[acerto] Boa captura de conflito com a tela aprovada da `SX-001`.**
   - O PM e o PO notaram que o desenho aprovado da `SX-001` tem 4 linhas (`Idade`, `Comeu`,
     `Brincou`, `Dormiu`, sem `limpar`), e perguntaram se a ideia 2 deve seguir a tela aprovada.
   - Respondido no 2º turno confirmando as 4 linhas da `SX-001` e a decisão de reverter o `#FFFFFF`
     da `SB-005`, seguido de `/aprovar` (1º OK).
5. **2º turno + consulta `O3` (`Architect Loompa`) + `/aprovar` (19:52–19:56, ~3m40s):**
   - **[acerto] Reescrita em linguagem simples da ADR-0061 §8 (`_plain_rewrite`, `1e0064b`) funcionou ao vivo:**
     o parecer `O3` do Architect descreveu os módulos e testes em palavras claras (*"o arquivo de métricas"*,
     *"o módulo do presente"*, *"o teste de privacidade"*), sem nenhum `"um arquivo do projeto"`.
   - **[falha] Corte no fim de `Contrapontos` em `O3` (`"• A limpeza total apaga…"`):**
     mesmo com `OPINION_CHARS = 3000` (`brainstorm.py:47`), o parecer inteiro com 5 pontos de atenção,
     custo, benefício e contrapontos bateu no limite e cortou a última frase de `Contrapontos` no meio.
   - **[falha] O Architect ainda se refere ao anfitrião como "o Master" (`"o cartão do Master pode dimensionar"`):**
     confirma que `CONSULT_SYSTEM` (`brainstorm.py:124`) e `## Question from the Master` (`brainstorm.py:426`)
     induzem o papel consultado a achar que quem conduz o brainstorm é o Master.
   - **Proposta do Product Owner (`/aprovar`):** 6 cartões (`C1` a `C6`), um para cada ideia (`D1` a `D6`).
6. **Gravação no backlog (`/backlog`, 2º OK às 19:57):**
   - Criados os 6 cartões com prefixos e tipos exatos:
     - `SB-006` (`bugfix`): *Devolver `var(--color-surface)` ao fundo de `.botao-fisico` e `#campo-apelido` e restaurar o teste*
     - `SF-021` (`code`): *Construir no jogo o cartão do Diário do pet conforme a `SX-001` aprovada*
     - `SF-022` (`code`, `depends_on: ["SF-021"]`): *Fazer Apagar meus dados zerar também as contagens do Diário do pet*
     - `SX-002` (`design`): *Desenhar (só desenho, para aprovação) o Álbum de Colecionáveis com 3 espécies e 6 carcaças*
     - `SD-001` (`docs` — primeiro card `SD-` da fábrica): *Escrever documento interno: manual operacional e copy de divulgação da Edição Colecionador de R$ 14,90*
     - `SR-002` (`research`): *Pesquisar Web Audio API em PWAs no iOS Safari e Android Chrome (relatório, sem código)*
   - **[acerto] Verificação da ADR-0061 §2 (`24bfc39`, escopo isolado em `extra.request`):** cada um
     dos 6 cartões gravou em `state.extra.request.text` apenas o escopo da sua própria ideia (`D1`..`D6`),
     sem carregar a direção inteira do brainstorm para dentro do pedido individual.

## 2. Reunião de Sprint C-056 (Planejamento do SP-021)

Aberta às 19:57 (`loompa chat meeting`, sob a nova governança da **ADR-0062**):

1. **Abertura em código (`meeting_status.product_status` + `ProductOwnerAgent.brief`):**
   - **[acerto]** Abertura instantânea (zero chamadas de modelo): o Product Manager exibiu os épicos,
     os desafios (7 achados da fábrica no backlog, 1 parada no SP-020) e os números (SP-020: 4/4,
     US$ 0,87, 7,6 h sendo 4,4 h esperando o fundador; 96 entregas em 30 dias; US$ 10,79 de US$ 15,00),
     seguido do resumo do backlog pelo Product Owner (16 cards).
   - **[falha 4] Todos os épicos da fase aparecem como `"ainda sem cards"` (`epic_id` vazio nas 148 histórias) e o PM no brainstorm não enxerga os épicos (`Lifecycle.brief()` ausente):**
     - Na abertura de `C-056`, os três épicos ativos (`E-001 Resumo da ausência na abertura`,
       `E-002 Presente diário de visita`, `E-003 Finais diferentes por cuidado`) apareceram como
       `ainda sem cards`. No turno 1 do brainstorm `C-055`, o próprio PM já havia dito:
       *"Não consegui confirmar na memória os nomes e as métricas exatas dos três épicos criados para a fase 'Em uso'"*.
     - **Causa-raiz dupla:**
       1. `Lifecycle(self.ctx).brief()` só é injetado em `product_owner.py:1068` (`propose_sprint`) e
          `product_manager.py:174` (`meeting_turn`), mas **falta** em `master.py:516` (`brainstorm`),
          `brainstorm.py:425` (`consult`) e `product_owner.py` (`propose_split` / `apply_split` / `triage`).
       2. Em `product_owner.py` (`apply_split`), os cards do brainstorm são criados passando
          `epic="brainstorm"` (fixo) em vez do épico da fase, então `Lifecycle.link()` (`backlog.py:217`)
          nunca casa com `E-001..E-003` e `stories.epic_id` está `''` nas 148 histórias do banco.
   - **[falha 5] Bloco `Fase:` omitido quando `profile.kind == "personal"` mesmo tendo fase ativa, e métricas de épico cortadas em 120 chars:**
     - Em `meeting_status.py:61-63`, `_phase_block(lc, cur)` só entra se `commercial` for `True`,
       embora `_epics_block(lc, cur, rows)` logo abaixo use `cur` (que é `"Em uso"`). Se `cur is not None`,
       o cabeçalho da fase ou deve aparecer junto com seus épicos ou seguir a mesma condição.
     - Em `meeting_status.py:113`, `clip(e['metric'], 120)` cortou as 3 métricas no meio da frase
       (`"…contagem de ocorrências pelo…"`, `"…meta de 3 a 6 visitas…"`, `"…meta mínima de 2…"`),
       pois `create_epic` (`lifecycle.py:224`) permite até 300 chars para `metric`.
2. **Teste ao vivo do `/pm` e `/pm-mandar` na Reunião de Sprint (ADR-0062 §3):**
   - Chamado `/pm` às 19:58 com a ideia de um relatório analítico de cobertura das métricas (`D1`, `D7`,
     conversão). O `ProductManagerAgent` assumiu o turno em `draft.pm`, verificou que D1 já foi coberto
     na `SF-009` e rascunhou `P1 · Relatório: cobertura das leituras de D1, D7 e conversão nos eventos gravados`
     recomendando mandar ao Product Owner.
   - **[acerto]** Executado `/pm-mandar` às 20:01: o Product Owner fez a triagem, gravou **`SR-003`**
     (`kind=research`) no backlog e retomou a condução da reunião de sprint conforme a ADR-0062 §3.
   - **[falha 6] Placeholders entre colchetes (`[motivo]`, `[ideia]`, `[meta]`) somem na tabela de ajuda de `loompa chat meeting`:**
     - Em `src/loompa/cli/chat.py:79-80, 89, 94, 97-98`, as strings de `CURRENT_HELP` e `HELP[ConversationKind.MEETING]`
       usam `/aposentar S-010 [motivo]`, `/pm [ideia]`, `/sprint [meta]`, `/montar [meta]`.
     - Como `Panel.fit(...)` (`chat.py:273`) passa a string pelo parser de markup do Rich sem escapar
       colchetes (`\[...]`), o Rich interpreta `[motivo]`, `[ideia]` e `[meta]` como tags de estilo desconhecidas
       e as remove silenciosamente da saída no terminal.
3. **Seleção dos 11 cards do SP-021 e `/proposta` do Product Owner:**
   - **[falha 7] `/incluir` não registra a intenção do fundador para a `/proposta`, fazendo o PO remover 7 dos 11 cards na 1ª proposta:**
     - Rodar `/incluir SB-006 ...` apenas altera `in_sprint=True` em `conv.draft.items` (`chat.py:374`)
       sem adicionar um turno do fundador em `conv.turns` nem marcar que a escolha veio do fundador.
     - Quando `/proposta` rodou, `PROPOSE_SYSTEM` (`product_owner.py:406-408`) viu no histórico apenas o
       turno de `/pm` (`SR-003`) e desmarcou 7 dos 11 cards que o fundador acabara de incluir.
   - **[falha 8] `convs.propose()` roda `po.groom()` e `po.propose_sprint()` em sequência sem pausa, e o PO confunde sua própria pergunta de grooming com pergunta do fundador:**
     - Em `conversation.py:616-619`, `po.groom(conv)` gravou um turno do Product Owner terminando com duas
       perguntas ao fundador sobre `S-112`/`S-111` e `SF-018`.
     - Imediatamente a seguir, `po.propose_sprint(conv)` leu `render_transcript(conv)` e respondeu:
       *"Suas duas perguntas mudam cards que deixei de fora (S-112/S-111 e SF-018), então sigo sem elas por enquanto"* —
       atribuindo ao fundador as perguntas que o próprio PO acabara de fazer segundos antes.
   - **[falha 9] Discordância de contagem em `propose_sprint` (`"Sprint com 5 cards"` para 4 cards) e `"um arquivo do projeto"` no grooming e nas notas (`item.note`):**
     - Na 1ª proposta, o PO escreveu `"• Sprint com 5 cards"`, mas marcou apenas 4 (`SR-003`, `SF-021`,
       `SF-022`, `SB-006`). A função que corrige contagens no texto (`_agree_counts`) não foi aplicada à
       resposta de `propose_sprint`.
     - No turno de grooming (`po.groom`) e nas notas da tabela (`item.note`, `product_owner.py:1159`),
       `sanitize_for_founder` trocou `publicacao.json` e `assetlinks.json` por `"um arquivo do projeto"`
       (*"o marcador <dominio> em um arquivo do projeto… sem a qual um arquivo do projeto e a validação do TWA não têm onde morar"*),
       pois `_plain_rewrite` só existe em `brainstorm.py` e não em `groom`/`propose_sprint`.
   - **[acerto] Resposta à pergunta da proposta foi direto a uma nova proposta (ADR-0061 §2 / ADR-0062 §2) e `readiness_signals` funcionou:**
     - Ao responder em linguagem natural que os 11 cards deviam entrar no sprint para exercitar todas as
       rotas, o turno foi direto para `propose_sprint` e aprovou os 11 cards no sprint.
     - O sinal de prontidão (`readiness_signals`, ADR-0062 §5) detectou em código que `SF-018` cita
       `assetlinks.json` ainda inexistente no repositório.

### Composição Final do SP-021 (11 histórias)

| Card | Prio | Tipo / Origem | Rota e Mecanismos que Exercita |
| --- | --- | --- | --- |
| **SR-003** | P1 | `research` (`/pm` na reunião) | **Pesquisa Analítica (`RESEARCH_ROUTE` + marcador `analytics`)**: atuação do `MetricsAgent` (ADR-0055 §3); card criado via `/pm` → `/pm-mandar` da ADR-0062 |
| **SB-006** | P2 | `bugfix` (`brainstorm`) | **Rota Bugfix (`SB`)**: reprodutor T1, seletor de testes `node --test <arq>` (`8dd0e13`), proteção de tela aprovada (`822bbd0`) e restauração de `tests/apelido.test.js` |
| **SF-021** | P3 | `code` (`brainstorm`) | **Código com Tela Aprovada (`SX-001`) + Dado Novo + Compliance (`personal`)**: herda tela aprovada da `SX-001` sem redesenhar (ADR-0061 §6), regras CSS (`822bbd0`), `compliance_review`, visão |
| **SF-022** | P4 | `code` (`brainstorm`) | **Chain Gate (`depends_on: ["SF-021"]`) + Compliance (`personal`)**: spec roda em paralelo à `SF-021`, dev aguarda o merge da `SF-021` na `main` |
| **SX-002** | P5 | `design` (`brainstorm`) | **Rota Design Puro (`DESIGN_ROUTE`)**: `UXAgent` + `DesignerAgent` + avaliação da vaga de visão (`MiMo-V2.6-Pro`) + fechamento imediato no aceite sem worktree |
| **SD-001** | P5 | `docs` (`brainstorm`) | **Rota Documentação (`DOCS_ROUTE`)**: primeiro card `SD-` da fábrica; escrita em `.loompa/docs/` pelo `StorytellerAgent` e revisão do PO sem tocar no código do produto |
| **SR-002** | P5 | `research` (`brainstorm`) | **Rota Pesquisa Web (`RESEARCH_ROUTE`)**: `AnalystAgent` com busca web via MCP Tavily e verificação determinística de URLs e fontes |
| **SF-011** | P5 | `code` (`kaizen`) | **Feature Kaizen + Clipboard sem Rede**: cópia de `#resumo-fundador` para área de transferência |
| **SF-012** | P5 | `code` (`kaizen`) | **Feature Kaizen com Tela (`screen=True`)**: aviso opcional de fome em queda no boot (`src/recalculo.js` / `src/resumo_volta.js`), passando pelo portão de design |
| **SF-019** | P5 | `code` (`kaizen`) | **Acessibilidade / Débito (`debt`)**: papel e `aria-label` dinâmico no `<canvas id="tela-lcd">` |
| **SF-020** | P5 | `code` (`kaizen`) | **Acessibilidade / Débito (`debt`) + Overlap Gate**: landmark `<main>` e `<h1>` em `index.html`, exercitando espera conjunta de sobreposição e re-plano a partir do plano aprovado (ADR-0061 §3) |

## 3. Acompanhamento durante o Sprint

### 20:05–20:06 — Partida do SP-021 e Triagem (`intake`) do 1º Lote
- **20:05:27 (`23:05:27Z`):** `SP-021` iniciado com 11 histórias. O escalonador (`max_parallel=5`) despachou imediatamente **`SF-021`**, **`SF-022`**, **`SR-003`**, **`SB-006`** e **`SF-011`**.
  - *Nota sobre ordem de despacho (`scheduler.py:231`):* A regra da ADR-0021 (`in_chain(rows, s["id"]) and not spec_passed(s)`) colocou a cadeia `SF-021 → SF-022` na frente da fila para que ambas escrevessem suas specs antes de `SF-022` estacionar em `gate_plan`.
  - **[falha 10] Escrita paralela de spec numa cadeia (`SF-021 → SF-022`) faz a dependente (`SF-022`) especificar às cegas antes de a spec da base (`SF-021`) existir:**
    - Como `SF-021` (*Construir no jogo o cartão do Diário do pet conforme a SX-001 aprovada*) e `SF-022` (*Fazer Apagar meus dados zerar também as contagens do Diário do pet*) entraram em `spec` no mesmo segundo (`23:05:28Z`), o `AnalystAgent` da `SF-022` tentou ler `specs/SX-001/spec.md` (inexistente) e buscou `comeu|brincou|dormiu` em `src/metricas.js` antes de a `SF-021` sequer definir na sua spec o nome da chave/estrutura das contagens do Diário!
    - Numa cadeia `A → B`, liberar `B` para `spec` apenas depois que `A` concluiu `spec` (ou `spec_review`, via `spec_passed(dep)`) permite que `_built_on` (`analyst.py:424` / `product.py`) injete a `spec.md` aprovada de `A` na escrita da spec de `B`, evitando divergência de chaves/contratos entre as duas specs.
- **20:05:28–20:05:30 (`23:05:28Z`):** **[acerto + observação]** As 6 primeiras chamadas simultâneas a `xiaomi/mimo-v2.6-flash` no provedor direto `xiaomi` receberam `HTTP 402 Insufficient account balance`, acionando o *fallthrough* automático para OpenRouter (`openrouter/xiaomi/mimo-v2.6-flash`) e pausando o provedor direto `xiaomi` por 6 h (`paused_s: 21600.0`) com 1 aviso `FINANCE` na inbox (`4fc49d13737f`).
- **20:05:32–20:05:53 (`23:05:32Z`):** Classificações de `intake`:
  - `SB-006`: `kind=bugfix`, `complexity=SIMPLE`, `autonomy=yolo`, `route=['intake', 'spec', 'spec_review', 'plan', 'plan_review', 'dev', 'test', 'review']`.
  - `SF-022`: **[falha 11]** Reclassificada de `filed="code"` (`SF-022`) para `classified="bugfix"` (`story.kind_changed`), `complexity=STANDARD`, `markers=['personal']`, `route=['intake', 'spec', 'spec_review', 'compliance_review', 'plan', 'plan_review', 'dev', 'test', 'review']`.
    - **Causa-raiz:** Em `node_intake` (`src/loompa/engine/graph.py:519-530`), `triaged = (state.extra.get(TRIAGE_KEY) or {}).get("kind")` só é preenchido por `Backlog.triage()`, **não** por `ProductOwnerAgent.apply_split()` (brainstorm) nem por `take_pm_need()`. Como `filed == StoryKind.CODE` é explicitamente ignorado em `elif filed is not None and filed != StoryKind.CODE:`, o classificador sobrescreveu o `kind="code"` escolhido pelo PO no brainstorm para `bugfix` (deixando o card `SF-022` com prefixo `SF-` mas rota de `bugfix`).
  - `SR-003`: **[acerto]** `kind=research`, `complexity=STANDARD`, `markers=['analytics']`, `route=['intake', 'research', 'report', 'research_review']` (acionou `MetricsAgent` conforme ADR-0055 §3).
  - `SF-011`: `kind=code`, `complexity=SIMPLE`, `design="light"`, `route=['intake', 'spec', 'spec_review', 'design', 'design_review', 'plan', 'plan_review', 'dev', 'test', 'review']`.
  - `SF-021`: `kind=code`, `complexity=COMPLEX`, `autonomy=preflight`, `markers=['schema']`, `design="light"`, `route=['intake', 'spec', 'spec_review', 'design', 'design_review', 'plan', 'plan_review', 'preflight', 'dev', 'test', 'review']` (ao chegar em `node_design`, `_inherit_approved` deverá herdar `.loompa/design/SX-001/approved/`).

### 20:08–20:15 — Execução e Entrega de `SR-003` (`MetricsAgent`), `SF-011` (`spec_rules`) e `SF-022` (`compliance_review`)
- **20:08:33–20:12:06 (`SR-003`, Pesquisa Analítica com `MetricsAgent`):**
  - `MetricsAgent` investigou o repositório (`src/metricas.js`, `src/casca.js`, `specs/S-068/spec.md`, `tests/metricas.test.js`) e escreveu um excelente relatório em `.loompa/specs/SR-003/research.md` (7 achados com 7 fontes verificadas), demonstrando que:
    1. `D1` e `D7` estão cobertos por `visita`, mas por rodarem apenas em `localStorage` por aparelho só produzem `0%` ou `100%` individualmente;
    2. A leitura de `% conversão` é estruturalmente `0%` em uso real porque nenhum código de produto chama `jogo.registrarConversao()`, e o numerador soma conversões de qualquer mês enquanto o denominador filtra pelo mês corrente.
  - **[falha 12] `MetricsAgent.investigate` (`src/loompa/agents/metrics.py:75-92`) omite `state.handoff_from("research_review")`, tornando a 2ª rodada de pesquisa cega às críticas do PO:**
    - Na Rodada 1 (`23:08:59Z`), `ProductOwnerAgent.review_research` rejeitou o relatório (`unsupported: 4, missing: 3`) porque o texto citava as metas do `business.md` (`40 testadores`, `>40%`, `>20%`, `3%` — que vêm do `self.grounding()` no system prompt e não de `read_file`) sem listar `.loompa/company/business.md` em `sources`.
    - `node_research_review` (`graph.py:2264`) gravou o feedback em `state.hand_off(review.summary, phase="research_review")` e voltou para `research`.
    - Porém, diferente de `AnalystAgent._brief` (`analyst.py:404, 414`), `MetricsAgent.investigate` (`metrics.py:75-92`) **não lê `state.handoff_from("research_review")`**! Ele passa `"## Previous report (keep what is sound, fix what was flagged)"` sem mostrar o que foi apontado. Resultado: a Rodada 2 produziu os mesmos números (`unsupported: 4, missing: 3`) e seguiu com ressalvas na 2ª rodada (`research.approved | rounds: 2`).
    - Além disso, `verified_source` (`analyst.py:80-90`) e `review_research` deveriam reconhecer `.loompa/company/business.md` e `.loompa/company/lifecycle.md` como fontes válidas do próprio contexto da empresa.
  - **[falha 13] `web_limitation` (`src/loompa/agents/analyst.py:93-107`) injeta falso erro `"A busca na web não estava disponível (não consegui abrir o serviço de busca)"` em todo relatório do `MetricsAgent`:**
    - Em `metrics.py:113-115`, `MetricsAgent` grava `"web_available": False, "unavailable": {"web": "análise de dados do produto, sem busca na web"}`.
    - Em `analyst.py:474-475`, `assemble()` chama `web_limitation(unavailable)`, que cai no `elif unavailable:` (`analyst.py:100-101`) e sobrescreve o motivo com `"A busca na web não estava disponível (não consegui abrir o serviço de busca). Esta pesquisa usa apenas o código do projeto e a memória da fábrica."` — contradizendo a própria docstring de `metrics.py:9`.
  - **[falha 14] Re-execução de `AnalystAgent.report()` na Rodada 2 duplicou os `follow_ups` em `state.learnings` (gerando 6 cards de Kaizen quase duplicados em `SR-003`), e `compose_research_message` usa `sender="Analyst Loompa"` fixo e trunca todas as seções:**
    - Em `analyst.py:376-379`, `report()` deduplica apenas por igualdade exata de `title`. Como a Rodada 2 reescreveu levemente os títulos dos 3 `follow_ups` (ex.: `"Consolidação lida dos aparelhos dos testadores"` vs `"Caminho de consolidação do D1/D7 entre aparelhos"`), `state.learnings` acumulou `3 + 3 = 6` oportunidades quase idênticas.
    - Em `compose_research_message` (`src/loompa/comms/executive.py:525-537`) e `node_research_review` (`graph.py:2292`), o remetente está fixo como `"Analyst Loompa"` mesmo quando o autor é `"Metrics Loompa"`, e os limites curtos (`550`/`330`/`260`/`160` chars) cortaram com reticências (`…`) todas as 4 seções da mensagem na inbox.
  - **20:15:50 (`23:15:50Z`):** Aprovada `SR-003` na inbox (`loompa inbox reply a38cdfb00370 --option approve`) → **`SR-003` `DONE`**! Slot liberado e `SF-012` despachada (`kind=code`, `complexity=STANDARD`, `design=light`).
- **20:09:34–20:12:38 (`SF-011`, Spec Check + Spec Review):**
  - **[falha 15] Falso positivo em `stale_references` (`src/loompa/spec_rules.py:188-231`) rejeitou a 1ª spec da `SF-011` por citar a API padrão do navegador `` `navigator.clipboard.writeText` ``:**
    - `stale_references` verifica qualquer identificador entre crases/aspas que contenha `[-_./]` contra os arquivos do repositório. Como `navigator.clipboard.writeText` tem `.` e não estava no código do produto, `spec_problems` reprovou os critérios 1, 5 e 6 dizendo `"cites navigator.clipboard.writeText, which the product's code nowhere has (removed or renamed?)"`, forçando 1 rodada extra de LLM em `node_spec`.
    - `stale_references` precisa ignorar prefixos de Web APIs / globais JS padrão (`navigator.`, `window.`, `document.`, `localStorage.`, `sessionStorage.`, `caches.`, `performance.`, `AudioContext`, `Notification`, `Intl.`, `Math.`, `JSON.`, `Promise.`, `Object.`, `Array.`, `console.`, `location.`, `history.`, `crypto.`).
  - Após a reescrita, `SF-011` passou no `spec_review` na 1ª rodada do PO (`23:12:38Z`) e entrou em `design`.
- **20:11:06–20:16:04 (`SF-022`, Spec Review → Compliance Review):**
  - `SF-022` (*Fazer Apagar meus dados zerar também as contagens do Diário do pet*) teve a spec aprovada pelo PO na 1ª rodada (`23:11:06Z`), mas em `node_compliance_review` (`23:11:35Z`) foi **rejeitada pelo `ComplianceAgent`** (`personal: 6, required: 4, concerns: 4`)!
  - **[falha 16] `ComplianceAgent` (`src/loompa/agents/compliance.py`) exige base legal LGPD/GDPR (art. 7º/art. 6º) para contadores locais de ações do pet (`comeu`, `brincou`, `dormiu`) num bugfix de exclusão de dados, e o retorno `goto(state, "spec")` consome a rodada do PO (`spec_review_rounds`):**
    - `SPEC_REVIEW_SYSTEM` (`compliance.py:28-38`) afirma categoricamente `"The story below touches personal data"` e exige base legal, prazo de guarda, quem lê e transferência internacional em qualquer história marcada com `personal`, mesmo quando a história apenas **apaga** contadores de um bichinho virtual no `localStorage` sem qualquer dado pessoal identificável ou rede.
    - Além disso, quando `node_compliance_review` (`graph.py:725`) reprova a spec e faz `goto(state, "spec")`, ele **não** restaura `state.spec_review_rounds` nem pula `node_spec_review`: a história passa de novo por `ProductOwnerAgent.review_spec` já com `spec_review_rounds == 1`.

### 20:14–20:24 — `SF-022` (Cabo de Guerra PO vs Compliance), `SX-002` (Falsa Herança de Tela), `SF-021` (`cited_screens_brief`), `SD-001` (`write`) e `SB-006` (`dev`)
- **20:16:48–20:17:40 (`SF-022`, Cabo de Guerra entre `ProductOwnerAgent` e `ComplianceAgent` + `gate_plan`):**
  - Após a 1ª reprovação do `ComplianceAgent` (`23:11:35Z`), o `AnalystAgent` reescreveu a `spec.md` da `SF-022` adicionando os critérios 9 a 14 sobre base legal LGPD/GDPR, retenção, acesso e transferência internacional.
  - Em `23:16:48Z`, na 2ª passagem por `node_spec_review`, o **`ProductOwnerAgent` reprovou a spec (`unsupported: 6, missing: 3`)** justamente por causa dos critérios 9–14 que o `ComplianceAgent` obrigou a adicionar (*"O problema é a metade de copy: os critérios 9–14 descrevem textos existentes sem transcrevê-los... Também há dependência não resolvida: SF-021 ainda não tem spec, e a constante da chave é pré-requisito dos critérios 1–3"*). Como `spec_review_rounds` já era `1`, bateu no teto `2` e seguiu com ressalvas.
  - Em `23:17:40Z`, na 2ª passagem por `node_compliance_review`, o `ComplianceAgent` reprovou de novo (`required: 4`), chegando a exigir que a página declarasse que *"outros sites/scripts no mesmo navegador podem ler o localStorage"* — o que é **tecnicamente falso** pela política de *Same-Origin* dos navegadores e viola a `FACT_RULE` (`src/loompa/spec_rules.py:44-50`, criada após a `SF-014`), pois `ComplianceAgent` não recebe `FACT_RULE` nem `REGRESSION_RULE` no prompt!
  - **[acerto]** Ao entrar em `node_plan` (`23:17:40.909Z`), `gate_plan` estacionou `SF-022` corretamente (`story.waiting | {"pending": ["SF-021"], "chain": ["SF-021"]}`), liberando a vaga no escalonador para `SX-002` e `SD-001`.
- **20:17:54–20:19:06 (`SF-012`, Pergunta de UX com Vazamento de Seletores/Tokens CSS):**
  - **[falha 18] `UXAgent.questions` (`src/loompa/agents/ux.py:75-99`) e `_questions_message` (`src/loompa/engine/design_gate.py:494-533`) exibiram seletores e variáveis CSS cruas ao fundador na mensagem `d077713aeb75`:**
    - A pergunta `q1` da `SF-012` chegou à inbox com `#resumo-volta` no enunciado e `(--color-accent)` e `(--color-surface + --color-border)` nas opções. `QUESTIONS_SYSTEM` não pede linguagem leiga sem nomes de variáveis/seletores CSS, e `_questions_message` não passa `q["text"]`/`q["why"]`/`q["options"]` por `sanitize_for_founder`.
  - Respondida `d077713aeb75` com `--option defaults` às `20:19:06` → `SF-012` desbloqueada em `design`.
- **20:17:59–20:21:31 (`SX-002`, Falsa Herança da Tela `SX-001` via `extra.request.text` do Brainstorm e Auto-Fechamento em 140 ms):**
  - **[falha 17 — CRÍTICA / P0] `_inherit_approved` (`src/loompa/engine/design_gate.py:270-297`) rodou num card `StoryKind.DESIGN` (`SX-002`) e casou `SX-001` dentro da seção `"Other cards of the same brainstorm"` de `state.extra["request"]["text"]`, copiando a tela do Diário (`SX-001`) como se fosse o Álbum de Colecionáveis (`SX-002`) e fechando `SX-002` como `DONE` sem desenhar nenhuma tela!**
    - Às `23:21:31.638Z`, `SX-002` (*Desenhar o Álbum de Colecionáveis com 3 espécies e 6 carcaças*) entrou em `node_design`.
    - `_inherit_approved` concatenou `state.title + state.description + state.extra["request"]["text"]` e buscou qualquer `_STORY_ID`. Como `apply_split` grava em `extra.request.text` de **todos** os cards do brainstorm a lista `"Other cards of the same brainstorm: - Construir no jogo o cartão do Diário do pet conforme a SX-001 aprovada"`, `_inherit_approved` encontrou `SX-001`, copiou `.loompa/design/SX-001/approved` para `.loompa/design/SX-002/approved`, marcou `d["approved"] = 1` (`design.kept | {"round": 1, "inherited": "SX-001"}`) e pulou para `review`.
    - Em seguida (`23:21:31.781Z`), `node_review` (`graph.py:2114-2126`) viu `state.kind == StoryKind.DESIGN` e `d.get("approved") == 1` (atalho da ADR-0061 §6 para não perguntar duas vezes depois que o fundador aprovou as telas no `design_review`) e **encerrou `SX-002` como `DONE` em 140 ms sem chamar `UXAgent.draw`, sem chamar `DesignerAgent` e sem mostrar nada ao fundador!**
    - *Ação de recuperação tomada pelo fundador no acompanhamento (`20:24`):* Removido o diretório falso `.loompa/design/SX-002/approved`, podada a cauda `"Other cards of the same brainstorm..."` de `SX-002` e recolocada `SX-002` em `stage=DEV, phase=design` para que a rota `DESIGN_ROUTE` seja de fato exercitada no SP-021.
- **20:20:23 (`SF-021`, `spec_review` + `cited_screens_brief`):**
  - **[acerto parcial + falha 19] `cited_screens_brief` (`src/loompa/design/approved.py:102-130`) permitiu ao PO flagrar divergência de borda e ausência de `#titulo-diario` na 1ª spec da `SF-021`, mas como só extrai CSS (sem o HTML/texto da tela aprovada), nem o `ProductAgent` nem o `ProductOwnerAgent` sabem qual é o texto de `#titulo-diario` na `SX-001`:**
    - Na rejeição da 1ª spec (`23:20:23Z`), o PO apontou que a `SX-001` estiliza `#titulo-diario` e usa `calc(var(--space-1) * 1px) solid var(--color-border)`, mas pediu que a spec dissesse qual é o texto exato de `#titulo-diario` e onde ficam os botões em relação a `#carca-ovo`. Como `.loompa/design/SX-001/approved/` fica dentro de `.loompa/` (bloqueado para `read_file`) e `cited_screens_brief` extrai apenas `<style>` (`css_rules`), o escritor da spec vê o seletor `#titulo-diario` sem ver o HTML `<h2 id="titulo-diario">Diário do pet</h2>`.
- **20:20:45 (`SD-001`, Rota `docs`):**
  - **[acerto]** `SD-001` teve a `spec.md` aprovada pelo PO na 1ª rodada (`23:20:45Z`) e avançou para `stage=DEV, phase=write` (`StorytellerAgent`).
- **20:23:19–20:23:23 (`SB-006`, Re-plano e início de `dev`):**
  - **[falha 20] `ProductAgent` + `check_plan` (`untested_criterion`) forçaram o `ArchitectAgent` na `SB-006` a criar um arquivo de meta-teste (`tests/sb006_reversao_fundo.test.js`) que faz asserções sobre comentários CSS e sobre o código-fonte dos próprios arquivos de teste:**
    - O próprio `ArchitectAgent` registrou em `.loompa/specs/SB-006/plan.md:6`: *"Observação sobre o retorno do plano: mantive CA11 e CA12 com testes próprios como pedido — o teste de CA11 lê o comentário de `estilo.css` e o de CA12 lê títulos/mensagens dos arquivos de teste, que são texto que nenhum código executa, mas o retorno exige teste para eles e assim ficam."*

### 16/10 20:24 → 17/10 23:23 — Reconstrução pelos eventos (sessão de 17/10)

Esta parte foi reconstruída em 17/10 às 23:30 a partir da tabela `events` de `.loompa/state.db`
(o acompanhamento anterior parou às 20:24 de 16/10). O motor roda dentro do painel (`loompa
dashboard`, pid 1992, porta 8765) e foi **pausado pelo fundador às 23:20 de 17/10** com só a
`SF-021` em execução. Estado nesse momento: 10/12 concluídas, `SF-021` em `DEV`, `SF-022` em `PLAN`
esperando dependência. Gasto acumulado da fábrica: US$ 30,81 (era US$ 27,94 no início do SP-021).

Linha do tempo resumida (horário local, UTC−3):

- **16/10 20:26–20:37** — `SF-021` aprova a spec na 2ª rodada, herda a tela da `SX-001`
  (`design.kept inherited SX-001`, correto aqui) e o plano bate 4× na regra `registry` e na regra de
  arquivo de teste longo; espera `SB-006` por sobreposição em `estilo.css`.
- **20:36–21:16** — `SB-006`: reprodutor vermelho → 2 tarefas tier 2 → Inspector FAIL (3 achados
  TEST, todos sobre o meta-teste que lê comentários/fonte de testes, ver falha 20) → PO **reescreve
  um critério** (`spec.criteria_revised`) → CONCERNS → entregue; aprovada 21:25 (merge `9daeb5a`).
- **20:37–21:44** — `SX-002` (após a recuperação manual da falha 17) fez 3 perguntas, desenhou em
  3 tentativas e foi aprovada às 21:44 → `DONE`. Rota de design puro **exercitada de verdade**.
- **20:44–21:00** — `SR-002`: PO reprovou (2 sem fonte, 3 faltando) → pergunta ao fundador
  (`opt2`) → 2ª rodada ainda com 4 sem fonte/4 faltando e mesmo assim `research.approved rounds 2`;
  3 Kaizen quase iguais sobre `AudioContext 'interrupted'` (mesma falha 14). Aprovada 21:00.
- **20:35–21:25** — `SD-001` (rota docs): 504 no modelo grátis do Storyteller, PO reprovou a copy
  (jogo apresentado como já disponível), 2ª rodada aprovada com ressalva. Aprovada 21:25.
- **21:30** — **[falha 21 — CRÍTICA] o "desdobrar pré-requisito" criou uma duplicata da `SF-021`.**
  O Architect da `SF-022` (`plan.prerequisite`) pediu uma base *"SF-021 · Construir o cartão do
  Diário do pet conforme a SX-001 aprovada"*; a `SF-021` já existia no mesmo sprint e já era
  dependência declarada da `SF-022`. A resposta `unfold` (`7dd4bed5cacc`) criou **`SF-023`** com esse
  título, promovida direto ao sprint. A partir daí `SF-021` e `SF-023` construíram o mesmo cartão em
  paralelo (`src/contagens_diario.js` × `src/diario.js`), disputando `estilo.css`, `index.html`,
  `src/casca.js` e os testes de conjunto fechado. A `SF-023` foi entregue e mergeada em 17/10 17:52
  (`2fb2732`); a `SF-021` continuou refazendo o mesmo cartão por cima até a pausa.
  - Causa: `ProductOwnerAgent.unfold_prerequisite` (`product_owner.py` ~l. 680) não confere se o
    pré-requisito pedido já é uma história aberta (mesmo id no título, mesma dependência,
    mesmo sprint) antes de criar card novo; o Architect também não recebe a lista de dependências
    abertas da história ao decidir que "falta uma base".
  - Efeito colateral: `SF-023` herdou "tela aprovada da `SF-021`" (`design.kept inherited SF-021`)
    porque o título cita `SF-021` — o mesmo casamento por id no texto da falha 17.
- **21:07–00:16 (17/10)** — `SF-011`, `SF-019`, `SF-012`, `SF-020` passam por design (aprovados),
  esperam umas às outras por sobreposição de arquivos (`plan.overlap` encadeou `SF-021` atrás de
  `SB-006`, `SF-011`, `SF-019`, `SF-012` e `SF-023`, um após o outro) e são entregues:
  `SF-011` (merge 22:36), `SF-019` (00:15), `SF-012` (10:16), `SF-020` (10:19).
- **[falha 22 — ALTA] regras de plano que se contradizem fazem o plano rodar várias vezes.**
  Em `SF-012`, `SF-021` e `SF-023` o `check_plan` exigiu, rodada após rodada, *"the plan creates
  src/X.js, and specs/S-068/baseline_metricas.md lists its siblings one by one: add it to files"*,
  e na rodada seguinte reprovou *"task 6 writes specs/S-093/tasks.md, a copy of the factory's own
  records in the product"*. Uma regra manda editar documentos antigos de `specs/`, a outra proíbe.
  `SF-021` teve 9 checagens de plano; `SF-023`, 7.
- **[falha 23 — ALTA] testes de conjunto fechado geram cascata de perguntas ao fundador.**
  Uma chave nova no `localStorage` (`contagens_diario`) e um id novo no `index.html` quebraram 17
  testes antigos que fazem `deepEqual` da lista inteira de chaves/ids. `SF-023` parou 3 vezes para
  o fundador (`14d91e067107`, `62e5e3e4d865`, `ee16e934ef1d`) e precisou de 3 tarefas extras
  "ajuste deliberado de conjunto fechado"; a `SF-021` parou com *"Decidir sobre os testes
  desatualizados do cartão"* e foi respec.
- **[falha 24 — MÉDIA] Inspector `FAIL` com `findings: 0`** (`SF-023`, 16:43): o veredito reprovou
  sem nenhum achado, gerando uma rodada de correção tier 2 sem nada concreto para corrigir.
- **17/10 17:12 → 22:23** — `SF-021` (re-spec, re-plano): T3 terminou por `loop` e por `limit` no
  tier 2, escalou ao tier 1 (`Worker Loompa Sr`), T4 terminou por `loop` e depois por `limit` no
  tier 1 (2h15 numa só tentativa), conflito de sincronização com a `main` (`estilo.css`, testes)
  depois do merge da `SF-023`, `persistent_failure` (`e831e8abbf36`) às 22:11, respondido `retry`
  às 23:08 e pausado às 23:20. Custo da `SF-021` no sprint: ≈ US$ 1,21 (Worker tier 1 US$ 0,85).

### Falha 25 — por que história complexa é planejada e revisada no tier 2 (pedido do fundador)

Números do SP-021 (`llm.call` por história × papel × tier):

| História | Complexidade | Architect (plano) | PO (revisões) | Worker |
| --- | --- | --- | --- | --- |
| `SF-021` | COMPLEX desde a triagem | **147 chamadas tier 2** | 5 tier 2 | 140 tier 2 + 132 tier 1 |
| `SF-023` | STANDARD → COMPLEX no plano | 91 tier 2 | 4 tier 2 | 183 tier 2 + 46 tier 1 |
| `SF-012` | STANDARD → COMPLEX no plano | 43 tier 2 | 2 tier 2 | 184 tier 2 + 16 tier 1 |

Causas (todas confirmadas no código):

1. **A tela de configurações congela os tiers por tarefa.** `settings.py` mostra todas as
   `ROLE_TASKS` com o tier atual e, ao salvar, `patch.role_tasks` grava o mapa inteiro em
   `config.yaml`. O `config.yaml` da tamagotchi tem `architect.plan: tier2` e
   `product_owner.plan_review: tier2`. Em `ModelsConfig.task_tier` (`schema.py:530`) um valor
   gravado é tratado como "escolha do fundador" e vence `step_on_complex`, então a subida para tier 1
   em história COMPLEX **nunca acontece** em fábrica cujo painel já salvou as configurações.
2. **`product_owner.spec_review` não sobe por desenho** (hint: *"não sobe de tier em história
   complexa"*), e o Architect não está em `LIFT_ON_COMPLEX` (`router.py:328`) — só a tarefa
   `architect.plan` subiria. `architect.amend` (replanejar no meio do dev) e `architect.preflight`
   ficam sempre no tier 2.
3. **A promoção a COMPLEX acontece depois do plano.** `story.complexity` (por "7 tarefas" ou
   "tarefa COMPLEX") é registrada pelo `check_plan` quando o plano já foi escrito no tier 2; nada
   refaz o plano no tier 1, só liga o preflight.
4. **O Worker escolhe o tier pela etiqueta da tarefa**, não pela história (`worker.py:_task_tier`):
   numa história COMPLEX as tarefas `[STANDARD]` rodam no tier 2 — por desenho da ADR-0053 §3, mas
   a etiqueta é escrita pelo Architect que estava no tier 2 (ver 1). A T3 da `SF-021` (cartão em
   `index.html` + `estilo.css`, `[STANDARD]`) terminou duas vezes por `loop`/`limit` no tier 2.

### Decisão de fundador pendente (17/10 23:35)

- **Encerrar a `SF-021` como duplicata da `SF-023`** (já entregue) e fazer a `SF-022` depender só
  da `SF-023`. Não há comando de CLI/painel para cancelar uma história em execução; tentei pelo
  `ProductOwnerAgent.set_status(..., CANCELLED)` + `set_dependencies` num script e o modo
  automático do Claude Code bloqueou a escrita no banco da fábrica (e depois até leituras). Aguardando
  autorização do Gustavo para seguir operando a fábrica (escrever no `state.db` pelo PO, responder a
  inbox e retomar o motor pelo painel).

### 17/10 23:40–23:53 — Correção de rota pela Reunião de Sprint (C-057) e encerramento

Orientação do Gustavo: agir como o fundador agiria pelo painel/terminal, sem editar a fábrica à
mão; se não houver caminho, é achado.

1. `loompa chat meeting` → `/atual` → `/excluir SF-021` → `/aplicar`: **recusado** com *"SF-022
   depende de SF-021: tire as duas do sprint ou nenhuma"*.
   - **[falha 26 — ALTA] A reunião não tem como corrigir uma dependência nem aposentar um card
     do sprint em andamento.** O fundador sabia que a base real da `SF-022` é a `SF-023` (já
     entregue), mas o único caminho foi tirar as duas do sprint. `/aposentar` só existe no modo de
     próximo sprint; não há `/depende SF-022 SF-023` nem "aposentar card em execução".
2. `/excluir SF-022` → `/aplicar` no terminal: **recusado** com *"a esteira está rodando…
   pause a esteira antes"* — mas a esteira **já estava pausada** pelo painel.
   - **[falha 27 — MÉDIA] O terminal não reconhece a pausa do painel.** O `loompa chat` vê o lock
     do motor do painel e trata como em execução; só o painel sabe pausar e retomar em volta do
     `/aplicar` (`dashboard/app.py` `commit_conversation`). Apliquei a mesma conversa C-057 pela
     API do painel (`POST /api/factories/tamagotchi-retro/conversations/C-057/commit`, o que o botão
     Aplicar faz): `withdrawn: [SF-021, SF-022]`.
3. Com as 10 restantes concluídas, o **SP-021 encerrou às 23:53**: 10/12 entregues, US$ 2,84,
   1d 3h (15h54 ativas; 11h54 com o Mac dormindo), 1.793 consultas, 6 retrabalhos, 16 bloqueios,
   25 respostas do fundador, 1d 7h somadas esperando o fundador, +567/−18 linhas de produto e
   +2280/−99 linhas de teste (4× o produto).
   - **[falha 28 — MÉDIA] O relatório do sprint erra a história da SF-021.** Diz que ela foi
     *"retirada e recomeçada depois como SF-023, a história mais cara da sprint (US$ 0.5701)"*:
     a `SF-023` não é recomeço (foi o desdobramento duplicado, falha 21) e a `SF-021` custou
     US$ 1,21 — a mais cara foi ela. O texto do modelo juntou dois fatos que o código não deu juntos.
   - Plano para a `SF-022`: na reunião do próximo sprint, aposentar a `SF-021` e incluir a `SF-022`;
     o portão "uma base desta história saiu do sprint" deve perguntar e a resposta é "seguir sem a
     dependência" (a `SF-023` continua como base).

*(Análise e plano de correção abaixo.)*

## 4. Lista de Correções Pós-Sprint 21

| # | Severidade | Falha / Problema Observado | Arquivo / Local | Correção Proposta |
| --- | --- | --- | --- | --- |
| 1 | **Média** | `ProductManagerAgent` consulta a si mesmo (`product_manager`) no brainstorm e textos/prompts ainda citam o Master | `src/loompa/agents/brainstorm.py` (`CONSULTANTS`, `render_consultants`, `consult_requests`, `CONSULT_SYSTEM`, `consult`) e `src/loompa/cli/chat.py:51,177` | Filtrar o papel anfitrião (`product_manager`) de `render_consultants()` e `consult_requests()`, atualizar `CONSULT_SYSTEM`/`asked_by` para o anfitrião real e ajustar as strings do CLI. |
| 2 | **Baixa** | Duplicação `Custo: Custo…` / `Benefício: Benefício:…` e cortes em `benefit` (900 chars) e no fim de `Contrapontos` (`OPINION_CHARS = 3000`) | `src/loompa/agents/brainstorm.py:47, 323-324, 481-482` | Remover prefixo redundante `^(Custo|Benefício)\s*:\s*` ao formatar `opinion_text` e elevar `OPINION_CHARS` (ex.: 4000) e o limite de `cost`/`benefit` (ex.: 1400). |
| 3 | **Média** | Falso alarme `X fonte(s) citada(s) não apareceram nas consultas e foram descartadas` para IDs de histórias e docs do vault | `src/loompa/agents/brainstorm.py:484-493` e `src/loompa/agents/analyst.py:80-90` | Em `verified_source` (ou na checagem de `consult`), aceitar caminhos dentro de `.loompa/` e IDs de histórias/ADRs existentes no projeto, e só contar como fonte descartada de consulta web URLs `http(s)://` quando o papel tem busca web. |
| 4 | **Alta** | Épicos da fase sempre aparecem `"ainda sem cards"` (`epic_id` vazio) e o PM no brainstorm não recebe os épicos ativos | `src/loompa/agents/master.py:516`, `src/loompa/agents/brainstorm.py:425`, `src/loompa/agents/product_owner.py` (`propose_split`, `apply_split`) | Incluir `Lifecycle(self.ctx).brief()` no contexto do brainstorm, das consultas e da divisão do PO (`propose_split`), e permitir que `DraftCard`/`apply_split` preencham o nome do épico da fase para que `Lifecycle.link()` grave `epic_id`. |
| 5 | **Baixa** | Bloco `Fase:` omitido quando `profile.kind == "personal"` mesmo com fase ativa, e métricas dos épicos cortadas em 120 chars | `src/loompa/meeting_status.py:61-63, 113` | Exibir `_phase_block(lc, cur)` sempre que `cur is not None` e houver épicos/fase configurada, e elevar o limite de `clip(e['metric'], ...)` de `120` para `300`. |
| 6 | **Baixa** | Placeholders `[motivo]`, `[ideia]` e `[meta]` somem no cabeçalho de ajuda do `loompa chat meeting` | `src/loompa/cli/chat.py:79-80, 89, 94, 97-98` | Escapar colchetes (`\[motivo]`, `\[ideia]`, `\[meta]`) nas constantes `CURRENT_HELP` e `HELP` para que o parser de markup do Rich não os engula como tags. |
| 7 | **Média** | `/incluir` não registra escolha explícita do fundador para `propose_sprint`, fazendo o PO remover cards recém-incluídos | `src/loompa/cli/chat.py:372-375`, `src/loompa/conversations.py` (`render_draft`) e `src/loompa/agents/product_owner.py` (`PROPOSE_SYSTEM`) | Marcar itens incluídos manualmente pelo fundador (`origin="founder"` ou flag `founder_picked=True`) e instruir `PROPOSE_SYSTEM` a manter no sprint os cards marcados pelo fundador (salvo dependência quebrada). |
| 8 | **Média** | `convs.propose()` roda `po.groom()` e `po.propose_sprint()` em sequência, e `propose_sprint` lê as perguntas do `groom` como se fossem do fundador | `src/loompa/agents/conversation.py:616-619` e `src/loompa/conversations.py` (`render_transcript`) | Rotular claramente os turnos em `render_transcript` com o papel (`Product Owner:` vs `Founder:`) e, em `PROPOSE_SYSTEM`, esclarecer que perguntas do grooming ainda não respondidas são do próprio PO. |
| 9 | **Baixa** | `propose_sprint` diz `"Sprint com 5 cards"` quando marcou 4, e `groom`/`item.note` exibem `"um arquivo do projeto"` sem reescrita prévia | `src/loompa/agents/product_owner.py:1158-1166, 1340-1385` | Aplicar reconciliação de contagem de cards na resposta de `propose_sprint` com `len(conv.draft.in_sprint())` e passar `groom` por `_plain_rewrite` quando houver >= 2 nomes de arquivo. |
| 10 | **Alta** | Histórias em cadeia (`A → B`, ex.: `SF-021 → SF-022`) escrevem `spec` simultaneamente, fazendo `B` especificar às cegas antes de `specs/A/spec.md` existir | `src/loompa/engine/scheduler.py:228-231` e `src/loompa/dependencies.py` (`still_waiting`) | Segurar a entrada de `B` em `spec` enquanto sua dependência direta `A` ainda não tiver `spec_passed(A)` (ou `specs/A/spec.md` escrita), para que `_built_on` injete o contrato/chaves definidos na spec de `A`. |
| 11 | **Média** | `node_intake` sobrescreve `kind="code"` de cartões `SF-` criados no brainstorm (`SF-022` virou `bugfix`) porque `apply_split` não grava `TRIAGE_KEY` e `filed == CODE` é ignorado | `src/loompa/engine/graph.py:519-530` e `src/loompa/agents/product_owner.py` (`apply_split`, `take_pm_need`) | Gravar `state.extra[TRIAGE_KEY] = {"kind": card.kind}` em `apply_split` / `take_pm_need` (ou respeitar `filed == StoryKind.CODE` quando o card veio de divisão do PO). |
| 12 | **Alta** | `MetricsAgent.investigate` omite `state.handoff_from("research_review")` e `_built_on(state)`, tornando a 2ª rodada de pesquisa analítica cega às críticas do PO | `src/loompa/agents/metrics.py:75-92` | Reutilizar `self._brief(state, ...)` de `AnalystAgent` (ou incluir `state.handoff_from("research_review")` e `self._built_on(state)`) em `MetricsAgent.investigate`. |
| 13 | **Média** | `web_limitation` injeta falso erro `"A busca na web não estava disponível (não consegui abrir o serviço de busca)"` em todo relatório do `MetricsAgent` | `src/loompa/agents/analyst.py:93-107, 474-475` e `src/loompa/agents/metrics.py:113-115` | Tratar `"sem busca na web"` em `web_limitation` (ou não chamar `web_limitation` quando o agente é `MetricsAgent`), exibindo `"Análise sobre os dados e o código do próprio produto (sem consulta à web)."`. |
| 14 | **Média** | `AnalystAgent.report()` duplica `follow_ups` em `state.learnings` na 2ª rodada (6 cards Kaizen em `SR-003`), e `compose_research_message` usa `sender="Analyst Loompa"` fixo e corta seções | `src/loompa/agents/analyst.py:376-379`, `src/loompa/comms/executive.py:525-537` e `src/loompa/engine/graph.py:2278-2293` | Substituir `follow_ups` anteriores de `report` ao reescrever o relatório na 2ª rodada, parametrizar `sender=agent.display` em `compose_research_message`/`node_research_review` e ampliar o orçamento de caracteres das seções. |
| 15 | **Média** | Falso positivo em `stale_references` reprova specs que citam Web APIs nativas do navegador (ex.: `` `navigator.clipboard.writeText` `` na `SF-011`) | `src/loompa/spec_rules.py:188-231` | Ignorar em `stale_references` identificadores que comecem com globais padrão da plataforma Web/JS (`navigator.`, `window.`, `document.`, `localStorage.`, `sessionStorage.`, `caches.`, `performance.`, `AudioContext`, `Notification`, `Intl.`, `Math.`, `JSON.`, `Promise.`, `crypto.`). |
| 16 | **Alta** | `ComplianceAgent` exige base legal LGPD/GDPR e afirmações contrárias à `FACT_RULE` em bugfix de exclusão de contadores locais (`SF-022`), entrando em cabo de guerra com o `ProductOwnerAgent` | `src/loompa/agents/compliance.py:27-47, 86-94` e `src/loompa/engine/graph.py:717-737` | Incluir `FACT_RULE` e `REGRESSION_RULE` em `ComplianceAgent`, restringir `required` a dados pessoais reais (não estado de jogo anônimo em `localStorage` nem histórias que apenas apagam chaves), e ao voltar de `compliance_review` para `spec` preservar a rodada do PO. |
| 17 | **Crítica (P0)** | `_inherit_approved` roda em histórias `StoryKind.DESIGN` (`SX-002`) e lê a seção `"Other cards of the same brainstorm"` de `extra.request.text`, herdando as telas da `SX-001` e fechando `SX-002` como `DONE` sem desenhar nada | `src/loompa/engine/design_gate.py:270-297` e `src/loompa/design/approved.py:83-95` | 1) Em `_inherit_approved`, retornar `None` quando `state.kind == StoryKind.DESIGN`; 2) Em `_inherit_approved` e `approved.story_text`, ler de `extra.request.text` apenas o bloco `"This card's scope"` (cortando antes de `\nOther cards of the same brainstorm`). |
| 18 | **Baixa** | `UXAgent.questions` e `_questions_message` exibem seletores (`#resumo-volta`) e variáveis CSS (`--color-accent`, `--color-surface`) ao fundador na inbox | `src/loompa/agents/ux.py:75-99`, `src/loompa/engine/design_gate.py:494-533` e `src/loompa/comms/executive.py` | Instruir `QUESTIONS_SYSTEM` a não usar nomes de variáveis CSS nem seletores `#id`/`.class` no texto/opções para o fundador e passar `q["text"]`, `q["why"]` e `q["options"]` por `sanitize_for_founder` (incluindo limpeza de `--token` e `#seletor`). |
| 19 | **Média** | `cited_screens_brief` extrai apenas declarações CSS (`<style>`) das telas aprovadas citadas, omitindo a estrutura HTML e os textos visíveis (ex.: texto de `#titulo-diario` na `SX-001` para `SF-021`) | `src/loompa/design/approved.py:102-130` | Incluir em `cited_screens_brief` um resumo enxuto do `<body>` HTML (elementos com `id`/classes e seus textos visíveis) além das regras CSS das telas aprovadas citadas. |
| 20 | **Média** | `ProductAgent` + `check_plan` (`untested_criterion`) forçam a criação de meta-testes frágeis que leem comentários CSS e o código-fonte de arquivos de teste (`SB-006` CAs 11 e 12) | `src/loompa/plan_check.py` (`untested_criterion`) e `src/loompa/spec_rules.py` | Não exigir teste automatizado (`untested_criterion`) para critérios sobre comentários de código ou mensagens/títulos internos de testes (ou instruir `ProductAgent` a não criar critérios BDD sobre comentários de código). |
| 21 | **Crítica** | "Desdobrar pré-requisito" criou `SF-023` duplicando a `SF-021` (já no sprint e já dependência da `SF-022`); as duas construíram o mesmo cartão | `src/loompa/agents/product_owner.py` (`unfold_prerequisite`), `src/loompa/agents/architect.py` (pedido de pré-requisito) | Antes de criar o card, casar o pré-requisito com histórias abertas (id citado no título, dependências declaradas, cards do sprint) e só ligar a dependência; dar ao Architect a lista de dependências abertas. |
| 22 | **Alta** | Regras de plano contraditórias: "liste o arquivo novo em `specs/S-068/...`" × "não escreva cópias dos registros da fábrica em `specs/`" | `src/loompa/plan_check.py` (regra de irmãos listados e `records_to_spec`) | A regra de "irmãos listados" ignora documentos sob `specs/` (registros), só código/manifestos. |
| 23 | **Alta** | Testes de conjunto fechado (`deepEqual` de todas as chaves/ids) quebram a cada adição e geram perguntas ao fundador | `src/loompa/plan_check.py`, prompts do Worker/Architect, `spec_rules.py` | Detectar no plano os testes que conferem o conjunto inteiro e incluí-los como "ajuste deliberado" já no plano (sem pergunta), e orientar os testes novos a conferir só o que a história acrescenta. |
| 24 | **Baixa** (revisto) | Inspector `FAIL` com zero achados: na verdade critérios reprovados, que o evento `inspector.verdict` não contava — a rodada de correção tinha o que corrigir. Corrigido só o evento (`failed_criteria`, `tooling_ok`) | `src/loompa/agents/inspector.py` / `graph.py` (`node_test`) | Veredito `FAIL` sem achados vira `CONCERNS` (ou nova leitura do juiz), nunca uma rodada do Worker sem nada a corrigir. |
| 25 | **Alta** | História COMPLEX planejada/revisada no tier 2: `role_tasks` gravado pelo painel congela `architect.plan`/`product_owner.plan_review` em tier 2; `spec_review` não sobe; promoção a COMPLEX no plano não replaneja | `src/loompa/config/schema.py` (`task_tier`), `src/loompa/config/settings.py`, `src/loompa/config/store.py` (migração), `src/loompa/engine/graph.py` (promoção) | Gravar só tarefas que diferem do padrão; valor igual ao padrão não anula `step_on_complex`; migração apaga os valores iguais ao padrão; `spec_review` e `architect.amend` sobem em COMPLEX; promoção a COMPLEX no plano refaz o plano no tier 1 uma vez. |
| 26 | **Alta** | Reunião de sprint (`/atual`) não troca dependência nem aposenta card do sprint em andamento: o único caminho para encerrar a duplicata `SF-021` foi tirar também a `SF-022` | `src/loompa/conversations.py`, `src/loompa/agents/conversation.py`, `src/loompa/cli/chat.py` | `/aposentar` também no modo `/atual` (cancela com motivo e repassa os dependentes para outra base informada) e `/depende SF-022 SF-023` para trocar a base. |
| 27 | **Média** | `loompa chat` no terminal recusa `/aplicar` dizendo que a esteira roda, com a esteira do painel já pausada | `src/loompa/cli/chat.py` (checagem do lock) | Ler o estado `engine.paused` do painel (último evento `engine.paused` sem `engine.started` depois) e permitir o `/aplicar` quando pausado. |
| 28 | **Média** | Relatório do sprint diz que a SF-021 foi "recomeçada como SF-023" e aponta como mais cara uma história de US$ 0,57 (a SF-021 custou US$ 1,21) | `src/loompa/reports` / texto do Master sobre o sprint | Dar ao modelo a história mais cara já calculada em código e as relações reais (restart × unfold); conferir no código os ids/valores citados. |

## 5. Plano aplicado e próximo passo (18/10)

Todas as correções estão na **ADR-0063** (`docs/adr/0063-what-sp021-taught-about-tiers-chains-and-course-correction.md`),
commits `3546cac..46e7458` em `dev`; suíte completa 1239 passed. Seção da ADR por achado:
§1 = 25 · §2 = 21, 29 · §3 = 17 · §4 = 26, 27 · §5 = 22, 23 · §6 = 24 (revisto) · §7 = 10, 11 ·
§8 = 12, 13, 14 · §9 = 15, 16, 20 · §10 = 1-9, 18, 19, 28. Ficou de fora só o "um arquivo do
projeto" nas notas do grooming do PO (parte do 9).

- **[falha 29 — CRÍTICA, causa raiz da 21]** `parked_before_review` tratava a nota do portão do
  plano (que também lista `unmerged`) como "construída e esperando o aceite". A `SF-021`, parada no
  portão sem ter construído nada, virou base "pronta" para a `SF-022`, que planejou numa branch
  vazia, não achou o Diário e pediu a "base SF-021" como card novo.

Próximo: SP-022 de validação (documento `docs/acompanhamento-sp022-tamagotchi.md`), com o painel
reiniciado no código novo. O que conferir em cada rota está listado lá.
