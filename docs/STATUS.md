# Brief → implementation map

Status as of 2026-10-18 on branch `dev`. ✅ built & tested · 🟡 partial · ⚪ not started

| Brief section | Status | Where |
| --- | --- | --- |
| §2 `loompa init` greenfield/brownfield, stack audit, draft constitution, onboarding report | ✅ | `onboarding/`, `factory.py` |
| §2 Multi-factory hub, per-factory `.loompa/` (SQLite state + vector memory + worktrees) | ✅ | `config/store.py`, `factory.py` |
| §3 Morning meeting (text) → stories; end-of-day batch review | ✅ | `agents/master.py`, `cli/ops.py`, dashboard |
| §3 Voice dictation (local Whisper) | 🟡 endpoint + UI recorder; needs `[voice]` extra | `dashboard/app.py` `/transcribe` |
| §3 Executive non-technical messages (context / impact / options) | ✅ deterministic filter + LLM rewrite + audit gate | `comms/executive.py` |
| §5 Master, Product, Architect, Worker, Inspector, Deployer, Finance, Kaizen | ✅ | `agents/` |
| §5 Compliance, Metrics, Storyteller (on demand) | ✅ one-shot `loompa ask` | `agents/support.py` |
| §6 Model matrix, tiers, fall-through, pricing, $10–30 budget alerts | ✅ | `config/defaults.yaml`, `llm/router.py`, `finance/` |
| §6 Escalation Tier 2 ×2 → Tier 1 → BLOCKED_AWAITING_INPUT | ✅ | `engine/graph.py::node_test` |
| §7 Kaizen: learnings.md, backlog cards, constitution lessons, daily summary | ✅ | `agents/kaizen.py`, `agents/architect.py` |
| §8A Hybrid memory (AST/lexical + local vector RAG) | ✅ | `memory/` |
| §8B CodeRabbit | 🟡 CLI hook when `quality.coderabbit.enabled` and the binary exists; no webhook receiver | `agents/inspector.py` |
| §8B pytest gate + BDD acceptance judge (PASS/FAIL) | ✅ | `agents/inspector.py` |
| §8C LangGraph async graph, non-blocking branches, SQLite checkpoints, interrupt/resume | ✅ (ADR-0005) | `engine/langgraph_engine.py` |
| §8D Git worktree isolation | ✅ | `worktrees/` |
| §8E Spec Kit triad | ✅ | `speckit/` |
| §8F ACI (paginated reads, patches, compacted logs) | ✅ | `aci/` |
| §9 Dashboard: Phaser office, inbox, kanban, multi-factory, WebSockets, agent drawer | ✅ | `dashboard/`, `dashboard-ui/` |
| §9 PR creation | 🟡 `gh pr create` when a remote + `gh` exist; otherwise local branch + merge on approval | `agents/deployer.py` |
| Plano set/2026 · Fase 0 (estabilização) | ✅ locked-db retry, Ops-triaged runner crashes, `live` marker, ADR-0006 | `store.py`, `engine/scheduler.py`, `tests/test_live.py`, `docs/adr/0006-*` |
| Plano set/2026 · Fase 0b (provedores, modelos e chaves por fábrica) | ✅ secrets files, presets, `loompa providers`, settings screen + API, tier per agent, secret guard | `config/secrets.py`, `config/presets.py`, `config/settings.py`, `cli/providers.py`, `dashboard/app.py`, `SettingsModal.tsx` |
| Plano set/2026 · Fase 1 (pipeline como dado e revisões) | ✅ route/kind/complexity/handoff, phase registry, spec_review (PO, No Invention), graded QA gate, DoD, complexity→tier, epic split | `engine/phases.py`, `engine/graph.py`, `agents/product_owner.py`, `agents/inspector.py`, `agents/worker.py`, `llm/router.py` |
| Plano set/2026 · Fase 2 (spike OpenCode) | ✅ `worker.backend` (aci\|opencode), `OpenCodeWorker` roda `opencode run` no worktree com agente `.opencode/agents/loompa-worker.md` restrito a `allowed_paths`, Ops trata falhas do subprocesso como qualquer crash, custo aproximado (tier `opencode`), `loompa worker backend` + settings API; comparação ACI×OpenCode é o Founder rodando a mesma story com cada backend e olhando kanban/finance (sem harness de report novo). ADR-0007 | `config/schema.py::WorkerConfig`, `agents/opencode_worker.py`, `engine/graph.py::node_dev`, `cli/worker.py`, `docs/adr/0007-*` |
| Plano set/2026 · Fase 4 (ferramentas para todos os papéis, MCP, Analyst) | ✅ perfis de permissão por papel (`Toolbox`), loop de ferramentas genérico em `LoompaAgent`, arquivos protegidos, cliente MCP (`loompa/mcp/`, SDK oficial) com Tavily, `AnalystAgent` e rota `research` (fontes conferidas em código, limitação declarada em código, revisão do PO, entrega ao Founder). ADR-0009 | `agents/toolbox.py`, `agents/base.py`, `mcp/client.py`, `agents/analyst.py`, `engine/graph.py`, `engine/phases.py`, `config/schema.py`, `docs/adr/0009-*` |
| Plano set/2026 · Fase 5 (conversas) | ✅ sessões de chat persistidas com rascunho de backlog e de sprint (só a Master/Analyst propõem operações, o código valida), Sprint Meeting (Master), Brainstorm (Analyst → Product Owner admite), `loompa meeting` como sessão de um turno, `loompa chat`, API e modal no dashboard. ADR-0010 | `conversations.py`, `agents/conversation.py`, `agents/master.py`, `agents/analyst.py`, `agents/product_owner.py`, `cli/chat.py`, `dashboard/app.py`, `ChatModal.tsx`, `docs/adr/0010-*` |
| Plano set/2026 · Fase 6 (parcial: `models sync`) | ✅ catálogo da OpenRouter ranqueado por custo-benefício (tier1: melhor nota sob teto de preço; tier2: mais barato acima de um piso), proposta na Caixa de Entrada, aplicada só com aprovação e fora de sprint. ADR-0011 | `llm/catalog.py`, `models_sync.py`, `cli/models.py`, `engine/scheduler.py`, `tests/test_models_sync.py`, `docs/adr/0011-*` |
| Plano set/2026 · Fase 7 (Specs, QA Gates e Raciocínio de Agentes) | ✅ ler antes de escrever + `LoopGuard` (7.11), higiene do diff (7.10), juiz com rubrica, evidência de teste e auto-cura (7.2), reproducer-first (7.7), alternativas (7.9), checagem rápida pós-escrita (7.8), spec/plan enriquecidos (7.1), revisão de spec mais funda (7.3), modos de autonomia e pre-flight de risco (7.5/7.6), `owner != reviewer` (7.4; Workers especializados adiados sem evidência). ADR-0014 | `agents/loopguard.py`, `hygiene.py`, `risk.py`, `aci/tools.py`, `agents/inspector.py`, `agents/worker.py`, `agents/architect.py`, `engine/graph.py`, `speckit/templates/` |

| Plano set/2026 · Fase 8a (telemetria, rastro e velocidade) | ✅ rastro por história em `.loompa/traces/` (nó → tarefa → rodada → chamada ao modelo/ferramenta, mensagens por hash, redação de segredos, retenção), `loompa trace` e `--stats`, custo real pelo `usage.cost`, `finish_reason`/cortes/fall-through em eventos, origem e tempo de cada tarefa, vigia `story.stalled` que separa sono de travamento, tarefa cortada ou em círculos não conta como feita, aviso de preço pela mediana dos provedores, critério que só o teste da história reprova volta ao PO, higiene de arquivos deixados por testes, branches mescladas apagadas, atividade ao vivo no card. ADR-0015 | `trace.py`, `cli/trace.py`, `llm/router.py`, `finance/tracker.py`, `engine/scheduler.py`, `agents/loopguard.py`, `agents/worker.py`, `engine/graph.py`, `models_sync.py`, `hygiene.py`, `dashboard/` |
| Plano set/2026 · item 2b (perfis de raciocínio, folga de saída, streaming) | ✅ só dois estados de esforço (padrão do provedor e `low`): decidir e reparar no padrão, `low` nas rodadas do Worker (volta ao padrão no primeiro sinal de problema), textos e conversa; limite de saída como rede de segurança (16k / 96k) e corte que nunca rebaixa o esforço; streaming com tempo limite por silêncio (conexão 5 min, token 15 min) e "pensando · 12k tokens" no card; detector de loop só com evidência forte; regra do Founder de 3 tentativas antes dele em todo loop de correção (1 no tier atual, 2 acima), inclusive etapa que falha (Ops sobe o tier), conflito, teste de reprodução, juiz sem veredito e merge aprovado que falha (diagnóstico do Deployer com ações fechadas); juiz exige teste pelo caminho do usuário; configs antigas migradas ao carregar. ADR-0016 | `llm/router.py`, `llm/providers.py`, `agents/base.py`, `agents/worker.py`, `agents/ops.py`, `agents/inspector.py`, `agents/deployer.py`, `engine/graph.py`, `config/store.py`, `dashboard/` |
| Plano set/2026 · Fase 8b (relatório de sprint e autodiagnóstico da fábrica) | ✅ relatório de sprint e aba Sprints (ADR-0019), autodiagnóstico `factory-health` e aba Fábrica (ADR-0022), export OTLP (ADR-0023); da revisão 8.6 só o item 1 foi feito, os itens 2 a 9 passaram ao plano de outubro (H3) | `sprint_report.py`, `factory_health.py`, `trace_export.py` |
| Plano set/2026 · Fase 10 (reuniões como porta única do backlog) | ✅ portas do backlog com triagem do PO (ADR-0017), um sprint por vez (ADR-0018), brainstorm conduzido pelo Master (ADR-0020; desde a ADR-0061, pelo Product Manager), dependências e portão da cadeia (ADR-0021), brainstorm de abertura (10.10); a tabela de consultores passou ao plano de outubro (16.8) | `backlog.py`, `sprints.py`, `dependencies.py`, `kickoff.py` |
| Plano set/2026 · Fase 11 (Kanban profissional) | ✅ taxonomia do card, Loompa no card, drawer e histórico por etapa, ids pelo maior número usado | `dashboard-ui/` |
| Plano out/2026 (`docs/PLANO-2026-10.md`) | ✅ (11/10: Fases 12-17 feitas; sobram lembretes com gatilho) aberto em 05/10, substitui o de setembro: validação e dívidas herdadas (Fase 12), base de conhecimento da empresa e JEV em modo sombra (13), bancada de prompts (14), UX, front-end, portão de design e designer gráfico com cluster Imagem (15), gestão de produto com gerente de produtos, fases e épicos (16), growth com peças revisadas pelo Founder (17) | `docs/PLANO-2026-10.md` |
| Plano out/2026 · Fase 18 (publicar: staging, produção por aceite, manutenção periódica) | ✅ construída e testada no dry-run, 🟡 sem publicação real ainda: adaptadores Firebase e Cloudflare (Pages/Workers) + simulado, decisão como op do rascunho e `init --publish`, história de ambiente pelo PO, cartões guiados com campo direto aos segredos e verificação em código, staging após merge no scheduler com smoke na URL, produção só com aceite, migrações com aceite próprio, rollback proposto, registro `upkeep` com triagem do Deployer e cards pelo PO, conta do servidor no Finance. ADR-0044 | `platforms/`, `publishing.py`, `cli/publish.py`, `dashboard/publish_api.py`, `PublishModal.tsx`, `Inbox.tsx` |
| Plano out/2026 · Fase 19 (fábrica agnóstica: adotar qualquer tecnologia) | ✅ construída e testada no dry-run, 🟡 sem adoção real ainda: op `adopt` (e `publish` desconhecido vira adoção), épico com estudo de viabilidade pelo PO, decisão do fundador anotada em ADR do produto + "Decisões de tecnologia" na constituição + base de conhecimento no hub, cadeia plano → instalação → migração → receita, receita aprendida sem shell presa ao hash aprovado e provada em ensaio de staging antes de produção. ADR-0046 | `adoption.py`, `platforms/recipe.py`, `publishing.py`, `cli/adopt.py`, `PublishModal.tsx` |
| Plano out/2026 · Fase 20 (qualidade na origem) | 🟡 construída e testada no dry-run (ADR-0056, ADR-0057): um padrão de qualidade no prompt do Worker, na rubrica do Inspector e na constituição; reuso nomeado no plano e checado; cópias medidas em código (detector nativo); Kaizen em duas faixas (fura-fila pelo Architect lendo o código, lote no fechamento); achados de fluxo ao hub como hipótese; caderno de lições (registro deixa de ser precedente); spec com regras e checagem em código; confirmação de achado altos antes de devolver; linha de base em `docs/fase20-linha-de-base.md`. Sem medição ao vivo: prompts novos esperam a bancada (ADR-0034); 20.18 espera sprints reais; 20.5 como tarefa final não construída; 20.19 (faxina de fakes nas fábricas) é decisão do Founder |
| Plano out/2026 · Fase 12 (validação e dívidas herdadas) | ✅ 12.2: a duplicata do Kaizen era de código (cada tarefa da mesma história reportava de novo), achado já arquivado pela história não grava nem chama o PO; 12.3: itens 8.6.2-9 (achado que some sem correção fecha sozinho, hipótese datada e refeita, gravidade pelo impacto, `loompa_dirty` só do registro de histórias mescladas, spec/plano/ADR commitados com o merge, uma lista de jargão, `caffeinate -s` com história rodando, contexto contra o orçamento de compactação); 12.1 ao vivo no tamagotchi SP-009 (4 de 5 entregues, S-061 refeita como S-061B, US$ 2,01): o H1 validado (fila de merge, teste por história e screenshots, achados ao backlog, MiMo Flash na frente) e dez defeitos corrigidos no caminho (testes inchados com corte que não perde critério, regra do mesmo arquivo passando por cima do PO, chamada sem nome, replano sobre a tentativa abandonada, pausa que não perde trabalho, recomeço como cópia — ADR-0033…); abertos com destino no plano: smoke só da página inicial (Fase 15), precedentes repetidos (13.8), texto ao Founder vindo do tier 3 gratuito (Fase 14) | `agents/kaizen.py`, `factory_health.py`, `agents/deployer.py`, `comms/executive.py`, `engine/awake.py`, `plan_check.py`, `hygiene.py`, `backlog.py` |
| Plano out/2026 · Fase 13 (base de conhecimento e JEV) | ✅ embeddings multilíngues reais + BM25 (FTS5) fundidos (11 → 16 de 20 perguntas no top 5), documentos da empresa em `.loompa/company/` lidos inteiros por papel, relatórios/decisões/entregas na memória, `search_memory` por perfil, contratos restritos (LGPD); decisor JEV pela OpenRouter em `off`/`shadow`/`decide` (checagem frase × fonte na pesquisa, nota de utilidade dos precedentes em sombra), avaliação offline; em sombra na tamagotchi, ainda sem dados para decidir (4 chamadas no SP-009). ADR-0031, ADR-0032 | `memory/`, `company.py`, `memory/sources.py`, `agents/toolbox.py`, `decider.py`, `scripts/` |
| Plano out/2026 · 16.1 (tipo de fábrica) | ✅ pessoal/comercial na abertura (`init --kind`, formulário) e nas Configurações; antigas = pessoal; `factory_kind` liga descoberta, growth, fases e modo do portão | `factory_kind.py`, `factory.py`, `config/settings.py` |
| Plano out/2026 · Fase 15 (UX, portão de design, designer) | ✅ UX Loompa e Designer Loompa; fases `design`/`design_review` com base visual, perguntas em lote, telas HTML conferidas em código (axe-core) e por visão, aprovação no painel (🎨 Design); conferência do produto contra a tela aprovada no Inspector; referências e Figma (leitura); cluster Imagem pela OpenRouter (card próprio em Modelos e papéis ao lado do geral ou dos três clusters, e na aba Benchmark), logo vetorizada com vtracer, peças e pixel art. ADR-0039, ADR-0040 | `agents/ux.py`, `agents/designer.py`, `engine/design_gate.py`, `design/`, `llm/images.py`, `llm/image_catalog.py`, `dashboard/design_api.py` |
| Plano out/2026 · Fase 16 (gestão de produto) | ✅ fases por tipo com critério de saída e revisão do PM a cada sprint fechado (mudança só pelo Founder), épicos como entidade (PM propõe, Founder cria em lote, card ligado pelo nome), descoberta no brainstorm comercial (Lean Canvas, concorrentes citados, hipóteses, gravados com OK), proposta de sprint a partir da fase, consultores completos, painel Produto, filtro por épico e atalhos de brainstorm para épico ativo (no modal de Produto, no Kanban e chips no chat); brainstorm destacável em background ao fechar com notificação executiva e retomada direta via Inbox/banner, permitindo múltiplos brainstorms simultâneos. ADR-0041 | `lifecycle.py`, `agents/product_manager.py`, `discovery.py`, `dashboard/product_api.py`, `ProductModal.tsx`, `ChatModal.tsx`, `Kanban.tsx` |
| Plano out/2026 · Fase 17 (growth, degrau 1) | ✅ produto comercial: landing como história pela triagem do PO e pelo portão de design; plano de marketing (vira `company/marketing.md` aprovado), textos, e-mails, posts e anúncios com arte do Designer por rede; uma decisão por peça; nada enviado, publicado ou pago. ADR-0042 | `growth.py`, `agents/storyteller.py`, `dashboard/growth_api.py` |
| Plano out/2026 · Etapa 1 (Custos por origem) | ✅ origem em cada linha de uso (6 categorias canônicas), ferramentas externas medidas ou estimadas (`cost_source`), hospedagem sincronizada ao orçamento na manutenção, alertas de tendência por categoria no inbox pelo Finance Loompa, indicador de custo por origem no painel e no CLI. ADR-0054 | `store.py`, `finance/tracker.py`, `finance/cost_report.py`, `mcp/client.py`, `publishing.py`, `dashboard-ui/` |
| Plano out/2026 · Etapa 2 (Vault de leitura e busca determinística) | ✅ 8 pastas do vault, leitor markdown com resolução interna de links, busca determinística por nome e FTS5, CLI `loompa docs` e modal Documentos no painel. ADR-0050 | `vault.py`, `cli/docs.py`, `dashboard/docs_api.py`, `DocsModal.tsx` |
| Plano out/2026 · Etapa 3 (Remoção da quebra no intake) | ✅ Master deixa de dividir no intake; sem ramificação `split_epic`. ADR-0051 | `agents/master.py`, `engine/graph.py` |
| Plano out/2026 · Etapa 4 (Tipo × risco e rotas de design e docs) | ✅ 5 tipos de entrega (`code`/`feature`, `bugfix`, `design`, `docs`, `research`), marcadores ortogonais (`schema`, `security`, `infra`, `debt`), migração de legados, rotas dedicadas para design e docs (com projeção de design puro em DEV e REVIEW), nova fase `report` em DEV para research, one-shot self-healing retry no intake para combinações proibidas, `spec_review` para todas as specs (ADR-0053 §4), Storyteller escreve docs, PO revisa, Inspector bloqueia SEC- com WAIVED em marcador security, colunas em português no Kanban e tags compactas com tooltips. ADR-0052 | `engine/state.py`, `store.py`, `engine/phases.py`, `engine/graph.py`, `agents/storyteller.py`, `agents/product_owner.py`, `agents/inspector.py`, `dashboard-ui/` |
| Plano out/2026 · Etapa 5 (Tiers relativos, complexidade de tarefas e escalada) | ✅ tiers relativos ao padrão da fábrica (`TIER_ABOVE`), SIMPLE limitado ao padrão configurado, complexidade por tarefa no plano (`[SIMPLE]`, `[STANDARD]`, `[COMPLEX]`), validação em código pelo `check_plan`, escalada por tarefa (1-4) sem levantar irmãs, `worker.simple_effort` (esforço `low` no 1º envio de SIMPLE com registro A/B no `effort_ab`), migração da config para revisão 7. ADR-0053 | `llm/router.py`, `config/schema.py`, `config/store.py`, `plan_check.py`, `speckit/artifacts.py`, `agents/architect.py`, `agents/worker.py`, `agents/opencode_worker.py`, `engine/graph.py` |
| Plano out/2026 · Etapa 6 (Chat do Master em modo documentos e cards ao PO) | ✅ modo docs em ConversationKind (`docs`), ferramentas exclusivas de leitura e busca no vault (`list_vault_documents`, `read_vault_document`, `search_vault`), citações obrigatórias de caminho/seção, routing tier `master.docs_chat`, proposals de alteração viram rascunho de docs (`kind="docs"`), submissão de cards ao backlog apenas por confirmação explícita do fundador ("Enviar ao PO"), CLI `loompa chat docs` / `loompa docs chat` e integração no VaultModal / ChatModal no dashboard. ADR-0050 §4 e §5 | `conversations.py`, `agents/conversation.py`, `agents/master.py`, `agents/product_owner.py`, `cli/chat.py`, `cli/docs.py`, `dashboard-ui/` |
| Plano out/2026 · Fase 20 (qualidade na origem) | ✅ construída em 13/10 (ADR-0056, ADR-0057): o Worker recebe o que o Inspector cobra (padrão de qualidade único, mapa de reaproveitamento, duplicação acusada em código, helpers de teste compartilhados), o mesmo alinhamento em spec/documento/tela, Kaizen em duas faixas (fura-fila individual e lote no fechamento da sprint, julgados pelo Architect com leitura de código), achados de fluxo ao `HealthBook`, lições curadas separadas do registro. Evidência e ordem em `docs/PLANO-2026-10.md` | `agents/worker.py`, `agents/inspector.py`, `agents/architect.py`, `agents/kaizen.py`, `hygiene.py`, `factory_health.py` |
| Acompanhamentos como fundador (tamagotchi S-017, SP-018, SP-019) | ✅ portões calibrados (ADR-0058), tier por tarefa, reaproveitamento da suíte e pedido original por cartão (ADR-0059), vaga de visão no cluster Imagem (ADR-0060), regras automáticas contestáveis com acerto medido, palavras do fundador até os critérios, replanejamento a partir do plano aprovado, menos perguntas de cerca, instalação quando o manifesto muda, espera sem internet, ignores da fábrica fora do produto e PM no brainstorm (ADR-0061) | `docs/acompanhamento-sp01*-tamagotchi.md`, `gates.py`, `docs/adr/0058-*`…`0061-*` |
| Revisão pós-SP-022 (tamagotchi, ADR-0064) | ✅ 18/10, `4ebc8ea..d810888`: o ajuste do plano retira as tarefas que repete e roda antes das que dependem dele (`task_order`), tela aprovada com problemas chega ao UX como referência, orçamento de escrita do Worker, rebaixamento de regra só com 3 histórias e "voltar a valer" no painel, história readmitida sobre a base de hoje, `sprint restart` com o painel pausado, relatório reescrito pior entrega o primeiro, teto de testes no plano SIMPLE, rota de desenho fora da comparação, chaves das opções no terminal, título da história intocado e arquivos pelo papel no texto ao fundador, contador "ajudou" das lições. Validação: SP-023 | `docs/plano-correcoes-pos-sp022.md`, `docs/adr/0064-*`, `tests/test_sp022.py` |

## Deliberate divergences from the brief

1. ~~No LangGraph~~ — reverted: LangGraph adopted (ADR-0005) for industry alignment; the
   custom engine was replaced by a `StateGraph` with LangGraph's SQLite checkpointer.
2. **No LLM SDKs** — one OpenAI-compatible `httpx` adapter covers DeepSeek/Gemini/OpenRouter/Ollama;
   native Anthropic adapter is optional (ADR-0002). Model names are config, not code.
3. **No ChromaDB/LanceDB** — SQLite + NumPy cosine fused with SQLite FTS5 BM25; FastEmbed with a
   multilingual model by default, hashed n-gram embedder as the offline fallback (ADR-0003,
   ADR-0031).
4. **No Next.js / shadcn** — Vite SPA embedded in the wheel so `pip install` ships the dashboard
   (ADR-0004).
5. **Backlog cards do not auto-run** — they wait for a sprint (a Sprint Meeting after the Product
   Owner's proposal in the panel, or `loompa sprint start` / `meeting --run` from the CLI); Kaizen
   findings run only inside a sprint, prioritized by the Product Owner (a meeting, a delivery
   decision or `sprint add`; there is no "run it now" lane), as the brief frames them as catalogued
   for evaluation. Every direct entry is read by the Product Owner first (ADR-0017); one sprint
   runs at a time (ADR-0018).
6. **Baseline-aware Inspector** — brownfield suites that are already red on `main` are recorded as
   tech-debt cards instead of blocking every story (found during the CLI smoke test).

## Token & cost optimizations

Done (2026-09-17):
- **Prompt-cache friendly Worker prompt** — the stable blocks (rules, constitution, spec, plan,
  allowed paths) form the system prefix, identical across every task and retry of a story, so
  DeepSeek/Gemini prefix caches hit automatically and Anthropic gets an explicit `cache_control`.
- **Tool-history pruning** — after `schedule.worker_keep_tool_results` (default 6) tool results,
  older outputs collapse to a one-line stub, so long tasks stop re-paying for every file read.

Decided 2026-09-29:
1. ~~Send only the constitution/spec sections relevant to the task~~ — **not done, on purpose.** A
   per-task selection would change the Worker's system prefix every task and break the prefix cache
   that already makes the constitution and spec cheap. Measured in `contas` (2026-09-29): the Worker
   sent 4.27M input tokens, 64% of them served from the provider's cache, while tool results added only
   ~89k over 275 calls. Input cost is the prompt and history re-sent each turn, so the stable prefix is
   what to protect; the next saving is fewer turns per task, not smaller reads.
2. **Output budget by complexity** instead of per-role caps (`models.output_scale`, ADR-less, see
   commit 0c3bdb1): the cap is a ceiling, not a price, and a cut answer is now retried with twice the
   room — a cut costs a whole call, a roomy cap costs nothing unless used.
3. **Tool tokens per step** — every `tool.call` event carries the size of what it put in the context;
   the Finance Loompa names the agent and tool behind most of it and the cost screen lists them.

## Plano set/2026 — progress

- **Fase 0** done (2026-09-18): `database is locked` is retried at the Store, the memory store and
  the LangGraph checkpointer; a runner crash outside the nodes goes through the Ops triage
  (backoff, then a plain pt-BR inbox note) and a story is never dispatched twice. `uv run pytest --live
  -m live` runs one real cycle: the terminal asks provider, model and key (hidden input, nothing
  written anywhere; the key lives only in the test process and a throw-away factory under tmp).
  CI stays scripted. ADR-0006 written. **Confirmed on the Founder's machine (2026-09-19):**
  `uv run pytest --live -m live -q --live-provider gemini --live-model gemini-3.5-flash-lite`
  passes both live tests against the real Gemini free tier.
- **Fase 0b** done (2026-09-18): keys only in `~/.loompa/secrets.env` (hub) or `<repo>/.loompa/.env`
  (factory, gitignored), config.yaml keeps env var names and `save_config` refuses key-shaped
  values; `loompa init` has a "Provedores e modelos" step (presets gratuito/economico/maximo,
  hidden prompts, connection test) and `loompa providers list|set-key|test|preset`; dashboard
  has ⚙ Configurações (providers, keys, tiers, roles, budget, Tavily) via
  `GET/PUT /api/factories/{slug}/settings` and `POST .../settings/providers/{name}/test`, the
  new-factory modal gained the same step, and the agent drawer shows/edits the role's tier.
  Defaults: `gemini-3.5-flash-lite` heads tier2; Groq provider added; roles are an open set.
- **Fase 1** done (2026-09-18): `StoryState` carries `kind`, `complexity`, `route`, `phase` and
  `handoff`; `engine/phases.py` is the phase registry (name, node, owner, reviewer, kanban stage)
  and `build_route()` decides which phases a story visits (SIMPLE stories and ordinary bugfixes
  skip `spec_review`). `node_intake` asks the Master to classify; requests that bundle several
  deliverables become an epic with child stories (`origin=epic`) and the parent closes with an
  INFO note. `ProductOwnerAgent.review_spec` runs the "No Invention" gate with one rewrite round
  (feedback travels in `handoff`). The Inspector returns PASS/CONCERNS/FAIL/WAIVED with
  SEC-/PERF-/TEST-/ARCH- findings: CONCERNS ship and feed Kaizen cards, WAIVED asks the Founder
  (`BlockedReason.WAIVER`, options fix/waive/drop). The Worker runs a DoD self-check after each
  task and finishes what is missing once. `ModelRouter.candidates(..., complexity=)` runs SIMPLE
  stories on tier2 and lifts product/product_owner/inspector/analyst to tier1 on COMPLEX. Legacy
  stories without a route resume from their kanban stage. Kanban cards show kind, complexity,
  current phase and QA verdict.
- **Fase 2** done (2026-09-19): `worker.backend` (`aci` default, `opencode`) picks the Worker
  class in `node_dev`. `OpenCodeWorker` keeps Loompa's per-task/per-commit loop but runs
  `opencode run --format json --agent loompa-worker --model <router's pick>` inside the
  story's worktree; before the first task it writes `.opencode/agents/loompa-worker.md`
  scoped to `state.allowed_paths` (deny by default elsewhere), mirroring the ACI tool's own
  guard. The model's own `DONE:`/`BLOCKED:` line closes each task. Ops still owns
  retries/cooldowns: a missing binary or a non-zero exit is a plain `RuntimeError`, a timeout a
  `TimeoutError`, both triaged like any other node crash. Cost has no real token counts from
  the subprocess, so it's approximated (chars/4) through the same pricing table, tagged tier
  `opencode` so Finance can tell it apart. `loompa worker backend [aci|opencode]` and
  `PUT .../settings` (`worker_backend`) switch it without a restart. ADR-0007. The
  ACI-vs-OpenCode comparison itself is the Founder running the same story once per backend and
  reading the existing kanban/finance views — no new report generator was built for a decision
  meant to close, not to maintain.
- **Fase 3** done (2026-09-19, ADR-0008): `loompa/backlog.py` is the only write path for cards and
  only the Product Owner can build it (`add_item`, `set_priority`, `set_status`, `admit`); Master,
  Kaizen, the dashboard, `promote` and the founder's skip/drop go through it and a test walks the
  source AST to prove nothing else creates or ranks cards. Repeated titles no longer duplicate an
  open card. `WorktreeManager.as_role()` + `LoompaAgent.git`: merge, rebase, push, pull, checkout,
  reset, branch deletion and PR creation raise `GitAuthorityError` for every role but the
  Deployer (raw `git()` included); the OpenCode agent file denies the same commands. `Sprint`
  (`SP-001`, open/running/closed) with `loompa sprint start|add|status`: the Master runs the
  Sprint Meeting, the Product Owner admits the cards, and the Scheduler no longer dispatches
  anything still in BACKLOG (in-flight stories, epic children and `promote` still run). The sprint
  closes and emits `sprint.done` when all its stories are terminal; a story blocked on the founder
  waits alone. `FounderMessage.decisions[]` / `FounderAnswer.decisions`: a delivery offers each
  suggested card (sprint / backlog / drop) as its own decision (`loompa inbox reply -d S-007=sprint`,
  dashboard buttons, `POST /inbox/{id}/reply` with `decisions`); cards decided once are not asked
  again and undecided ones stay in the backlog. Dashboard: sprint chip + "Iniciar sprint" button,
  decisions in the inbox, `GET /sprints`, `POST /sprints/start`. Not done here: dashboard UI was
  type-checked and built but not looked at in a browser.
- **Fase 4** done (2026-09-19, ADR-0009): `agents/toolbox.py` gives every role a permission profile
  (worker: repo + its plan's paths + tests; inspector: repo + tests; architect/product/PO/analyst/
  master: repo read, `.loompa/specs/` write, `docs/` only inside a worktree) enforced when a tool
  is *called*; `LoompaAgent.tool_loop` is the Worker's old loop made generic and
  `ask_json_with_tools` lets the Architect and Product Loompas read the repository before they
  answer (`schedule.agent_tool_iterations`, 0 = one-shot). Credentials, `.git` and factory state
  are unreadable by any tool. `loompa/mcp/` is the MCP client on the official SDK: streamable
  HTTP or stdio, key in a header / URL parameter / child env (never in config.yaml), tools filtered
  by role and `allow` globs, an unreachable server becomes a declared limitation. `tools.tavily`
  is now an `McpServerConfig` (old configs still load); `loompa providers test tavily` `2ecb720`;
  settings screen test the same MCP path. `AnalystAgent` + route `intake → research →
  research_review → founder → done` for `kind=research` (no worktree, no merge): cited URLs must
  have been returned by a web tool in that run, the "no web search" limitation is added by code,
  the Product Owner reviews (two objective checks no reviewer can waive), follow-ups become cards
  offered on the delivery, the report is `research.md` (story drawer tab) and is indexed as a
  precedent. `--dry-run` never opens MCP. The dashboard research tab was type-checked and built,
  not viewed in a browser.
- **Tavily against the real server** (2026-09-20, ADR-0009 "Verified"): `Bearer` in the
  Authorization header works, so the `auth: query` fallback is not needed. Two fixes came out of
  the founder's onboarding run: (1) the default `allow` glob `*search*` also matched
  `tavily_research` — an agentic tool that bills on its own and answers in prose instead of the
  checkable sources the research route requires — so `allow` now names `tavily_search` and
  `tavily_extract` exactly, and a factory onboarded with the old glob is corrected on load;
  (2) when the MCP server failed but the REST API accepted the key, the wizard printed a fixed
  sentence blaming `tools.tavily.auth` and threw the real cause away. `probe_tavily` now retries
  once (a key pasted seconds after creation is often not live on the MCP gateway yet), names the
  cause in plain pt-BR, and keeps the technical reason in `ProbeResult.reason`, which
  `loompa providers test` prints. A real search followed once the install was fixed (below): a
  brainstorm called `tavily_search` twice and `tavily_extract` once, cited a source that survived
  the citation gate, and was never offered `tavily_research`.
- **The install, not the key, was breaking web search** (2026-09-20, found from a brainstorm that
  declared "a busca na web não estava disponível"). The founder's `loompa` is a `uv tool install
  --editable` whose *source* is the repo but whose *dependencies* are frozen from before Fase 4,
  so `mcp` is absent there: every connection died on `ModuleNotFoundError`, which the broad
  `except` in `McpHub.session` recorded as just another unreachable server. The same install ran
  `loompa setup`, so the wizard's Tavily warning had this cause too — not the fresh-key race that
  was guessed. `uv tool upgrade loompa-core` (or running from the repo venv) fixes it. Two code
  changes so it cannot hide again: `probe_tavily` names an incomplete install as its own cause,
  and `AnalystAgent._web` emits a `web.unavailable` event with the technical reason, because the
  founder's sentence deliberately never carries it. A dependency added later still won't reach an
  existing tool install — nothing in the code can detect that from inside the broken environment
  beyond reporting it, which is now what happens.
- **Fase 5** done (2026-09-19, ADR-0010): a conversation is a row in a new `conversations` table
  (turns, a `Draft` of cards + sprint goal, limits the agent declared); until the founder commits, the
  stories and sprints tables are untouched. The model answers `{reply, ops, questions}` and
  `apply_ops` validates every edit (unknown refs skipped, repeated titles refine the card, titles that
  match an open card become references to it, existing cards can only change priority and sprint
  membership, at most 40 cards); the founder's checkboxes send the same ops. **Sprint Meeting**:
  `MasterAgent.converse`; commit sends the cards to the backlog through `ProductOwnerAgent.add_item`
  and, with "Começar Sprint", starts the sprint for the marked ones. **Brainstorm**:
  `AnalystAgent.converse` with repository + web tools, unverified URLs stripped from replies, a missing
  web search declared in `conv.limits`; `ProductOwnerAgent.admit_ideas` decides which ideas enter the
  backlog (held ones stay in the draft with the reason). `loompa meeting` is now a session of one turn
  (same output, the session stays in the history). `loompa chat meeting|brainstorm|resume|list` with
  slash commands, `GET/POST /conversations…`, and a two-pane `ChatModal` (☀️ Reunião, 💡 Brainstorm, 💬
  to resume). Seen in headless Chrome against the dry-run provider (brainstorm → backlog, meeting →
  uncheck a card → goal → Começar Sprint). **Live against Gemini (Founder's machine, 2026-09-19):**
  `test_live_sprint_meeting_conversation` passed; `test_live_brainstorm_conversation` failed with a 400
  ("Function call is missing a thought_signature") — Gemini 3 signs every function call and wants the
  signature back on the next request, and the adapter dropped it. Any role that uses tools with
  Gemini 3 can hit this (Architect/Product/Analyst/Worker), not only chats. Fixed in the OpenAI-compatible adapter (`ToolCall.extra` keeps the
  provider's `extra_content`, replayed to Google endpoints only; a history that another model made gets
  one retry with the documented `skip_thought_signature_validator` bypass). **Re-run the brainstorm live
  test to confirm the fix against the real API** (it was only checked against a mocked Gemini-shaped
  endpoint); the bypass retry has no live coverage at all. **Second live run:** the brainstorm passed,
  and `test_live_first_real_cycle` then failed for a different reason — the model replied "I prepared
  the story" and sent only a `goal` op, so the one-turn `loompa meeting` returned zero stories. Two
  fixes: the turn contract now states that every story described in `reply` needs its own `add` op,
  and `meeting()` falls back to the deterministic split of the goals when the model drafts nothing and
  asks nothing (the guarantee the pre-Fase-5 `meeting` had on its error path; a `meeting.recovered`
  event and a warning in the live test keep the salvage visible). A refused edit is now saved on the
  turn (`Turn.ignored`), because the first diagnosis was blind: only `changes` was persisted.
- **Third and fourth live runs (2026-09-19): two bugs of ours, neither in the providers.** Both
  conversation tests failed with a bare `'list' object has no attribute 'get'`. Cause: Google's
  OpenAI-compatible endpoint answers a 429 with a *list* body, `[{"error": {...}}]`, and
  `_retry_after_seconds` read it as an object. It is evaluated inside the
  `raise QuotaExhausted(..., retry_after=...)` expression, so the crash replaced the quota error
  before it existed and escaped the router's fall-through: a routine free-tier rate limit killed the
  whole turn. Fixed, plus a guard that turns any unparseable 200 into a retryable `LLMError` carrying
  the body, so a future provider quirk falls through to the next candidate instead of escaping raw.
  Two live runs were wasted first on guessed payload shapes; what found it was one line of
  `log.exception` in `run_turn` (the traceback goes to the log, never to the event —
  `/api/factories/{slug}/events` feeds the dashboard). Live after the fix: **Gemini 4/4**.
- **Models: OpenRouter is now the recommended preset**, first in `MODEL_PRESETS` and so the onboarding
  default — one key for every tier, spending cap in OpenRouter's own dashboard. Candidates were read
  from the live `/api/v1/models` catalogue, filtered to those supporting `tools` and excluding `:batch`
  (queued, wrong latency for a tool loop): `z-ai/glm-5.3` on tier1, `z-ai/glm-5.3-flash` and
  `deepseek/deepseek-v4-flash-0731` on tier2, free DeepSeek as fallback. Cheap *paid* models lead on
  purpose: OpenRouter's `:free` pool is throttled and rotates. Their real prices are in `pricing`,
  because `price_for` otherwise falls back to a generic $1.00/$3.00 and would bill a $0.09 model
  twelve times over.
- **`reasoning_effort` (new).** On a reasoning model the output budget pays for the thinking *and* the
  answer. The chat turn caps it at 1800 tokens, so `z-ai/glm-5.3` spent all 1800 reasoning and returned
  an empty string (`finish_reason='length'`). Mandatory reasoning is the norm at the tier1 frontier
  (GLM 5.3, Qwen Max and Grok 4.6 all force it; of the shortlist only `kimi-k3` does not), so changing
  model would only postpone it. `reasoning_effort` follows the path `max_tokens` already takes: a
  default per `ModelCandidate`, a per-call override that wins; `run_turn` asks for `"low"`, the
  Architect on a complex story still thinks at full effort. Anthropic accepts and ignores it (thinking
  there is a token budget, not an effort label). `ask_json`/`ask_json_with_tools` now log the reply,
  `finish_reason` and output tokens when the answer is not JSON — that log is what identified this.
  Live: **OpenRouter 4/4 on both tiers**, full suite green.
- Next: Fase 6 (technical backlog: CodeRabbit webhook, dashboard priority drag,
  story diff, cost charts, token suggestions 1-3, PyPI).
- **`loompa models sync` built (2026-09-20, ADR-0011), the first item of Fase 6.** Ranking rules were
  decided against the real catalogue (447 models, 85 pass the filters), not in the abstract: no
  benchmark means *out and counted*, never scored 0; a model that forces reasoning without a way to
  lower the effort is out (that is what broke tier1); tier1 is best-under-a-ceiling and tier2 is
  cheapest-above-a-floor, because a ratio always picks the cheapest. Governance as the Founder asked:
  an inbox decision, applied only when nothing is in flight (otherwise on the next `close_sprints`)
  and never over a configuration edited since. On the live catalogue tier1 comes out as Qwen3.8 Max,
  Grok 4.6, GLM 5.3 and tier2 as GLM 5.3 Flash, GPT-5.6 Luna, Qwen3.8 27B — Luna, Qwen 27B and Grok are
  **not validated live**. Also fixed: `LIVE_DEFAULT_MODEL["openrouter"]` now reads the preset's tier2
  lead; `apply_preset` copies its candidates instead of sharing them across factories.
  **Follow-up (same day): the OpenRouter preset now uses `-latest` aliases** (ADR-0011 §6) and
  `models sync` understands them. Checked live: 8 aliases answered a text and a tool call, and the four
  `live` tests passed 4/4 on `~z-ai/glm-flash-latest` and on `~z-ai/glm-latest`. Two things only the
  live catalogue could show: aliases have no benchmark (rated through their target) and the cost
  tracker bills the *requested* id, so every alias has a `pricing` entry. Open trade: an alias can move
  to a new model without the inbox approval — nothing detects that yet.
  **Later the same day:** the two dead `:free` ids are gone from the `gratuito` preset and pricing.
  `AliasWatch` tells the founder, once per change, when an alias starts answering with another model
  (from `response.model` and from the catalogue's `alias_target`; ADR-0011 §6). Onboarding: `loompa setup`
  (models, keys tested as they are typed, web search, OpenCode, GitHub) and `loompa doctor` read one
  checklist (`config/services.py`, ADR-0012); `loompa init` ends in the wizard. Fixed on the way: an
  OpenCode subprocess never saw a key stored in the secrets file, it now gets its model's key. Checked
  live: `doctor` against the real OpenRouter key passes. **Not verified:** OpenCode itself (not installed
  here), and the dashboard settings screen does not show the checklist yet.
  **Then:** the Gemini 2.5 ids (`gemini-2.5-flash`/`-pro`, leaving the catalogue on 2026-10-20) are replaced
  by `gemini-3.8-flash` in the default tiers and in `gratuito`/`economico`/`maximo`. Verified only against
  OpenRouter's catalogue, whose ids mirror Google's own (`gemini-3.5-flash-lite` is the same in both and
  passed live); **a Gemini key is needed to confirm the direct id and that it is on the free tier.** The
  `gemini-3.5-flash-lite` price was 3x/6x too low (copied from 2.5) and is now the catalogue's.
  `loompa schedule` (`scheduling.py`) prints the recipe for the nightly `loompa run` (the monthly
  `models sync` job was removed on 2026-09-21, see below), as launchd agents (`--write DIR` writes them; checked with `plutil -lint`, not
  loaded) or crontab lines. Nothing switches itself on.

- **2026-09-21 — the founder owns the keys and the models; the budget is a week.** The four model
  presets are deleted everywhere (`config/presets.py`, the onboarding selector, `loompa init
  --preset`, `loompa providers preset`): they existed to arrange one key that reaches every model,
  and a factory now ships that way — a matrix of fixed OpenRouter ids. Providers are OpenRouter
  (recommended), Gemini, Anthropic, OpenAI, xAI, DeepSeek and Ollama, each with the page that lists
  its models and a cheap id to test a key with; Groq is dropped from a config that holds no key for
  it and names it in no tier. **The ranking never proposes a `~vendor/x-latest` alias** (ADR-0011
  amendment): three fixed candidates per tier already cover a model going down, and an alias changes
  model *and price* with nobody approving it. Aliases stay listed in the full catalogue the
  dashboard reads (446 models, each with `alias`, `alias_target` and why it is out of the ranking)
  with a filter, for a founder who adds one by hand. **The monthly `models sync` cron is gone**;
  `ModelWatch` reports a price rise when the catalogue is next read and a missing model on the first
  call that fails. That needed a fix: OpenRouter answers **400** `"x/y is not a valid model ID"`,
  not 404, so the status check never fired — `model_not_found` reads both, confirmed live.
  **Budget is a period** (`weekly`, US$ 5) and says what happens at the cap: pause the line, or put
  every role on free models; old `monthly_cap_usd`/`hard_stop` configs keep their numbers.
  `tier1_ceiling` moved next to the cap at **US$ 1.25** (a quarter of the week). Named calls get
  their own tier (`ROLE_TASKS`) instead of a hard-coded `tier_override` in the agent, and
  `models.clusters_enabled: false` collapses the three clusters into one `general`, ranked on the
  plain mean. The settings screen was rebuilt around all of this: ordered provider rows with vendor
  marks, a provider picker per matrix cell limited to providers that hold a key, a guided model list
  ranked the way each tier is read plus an extended search over the whole catalogue, a connection
  test per cell, alphabetical Loompa cards carrying their task tiers, and no more Safari-broken
  title tooltip. Scores are rounded at the source (a raw mean reached the screen as
  `63.800000000000004`). Suite green; catalogue, probe and the 400-vs-404 fix checked live.

- **2026-09-29 — the fixes the `contas` validation asked for, and the rest of Fase 6.** The throw-away
  factory had been stuck for a week with no code delivered; each cause is now fixed in the code, not in
  the factory: a repo with no commit gets its first one from the Deployer (and `init` makes it); an
  answer cut at the output limit is retried with more room, and the budget grows with the story's
  complexity; "tentar de novo" keeps what the founder wrote, and a block that comes back unchanged says
  so and stops recommending a retry; the Master's rewrite of a block no longer invents option keys the
  engine reads as a retry ("later"); the Python skeletons pass their own tests (no build system, and a
  one-command Typer app); a story going back to work is rebased onto fixes merged meanwhile and its
  baseline measured again; escalating to tier 1 re-plans once, because two failures may mean the plan
  fenced the Worker off the cause (S-005 could not touch the module that broke the test).
  Running S-005 to delivery found five more, each fixed and tested: the founder's guidance (changes on a
  delivery, or the answer to a Worker's question) amends the plan's paths and tasks through the Architect
  instead of re-fencing the Worker; the Worker can delete a file (it emptied one instead); `pytest -q`
  counts are read without the ===== banner (every green run reported 0 passed); Kaizen findings about the
  same file are one card (one leftover file had become four); the Inspector's judge sees the plan's real
  paths; the Worker's self-check counts what earlier tasks already committed. S-005 was approved and
  merged: `contas` now passes its own tests and `uv run contas hello` works.
  Two structural fixes followed, from S-001/S-003: story worktrees moved out of the repo (to
  `~/.loompa/worktrees/<repo>-<hash>/`; nested, pytest took the root `pyproject.toml` as rootdir and
  tested the main checkout's package instead of the story's code; old worktrees move out on first use),
  and a conflict with the base is resolved instead of aborted forever: the base is merged into the story,
  lockfiles take the base's copy, the Worker resolves the markers, the Deployer commits only when none is
  left, and a conflict block's answer goes back through `dev`.
  Verified live on S-001: its merge of the base conflicted in `pyproject.toml` and `tests/test_cli.py`,
  the resolver combined both sides (the story's `add` tests and main's `uv run` test) and the Deployer
  committed the merge. The resolver is one structured call with the files in the prompt (the first
  version, a tool loop, only re-read the files). Also from this run: ruff's current output format is
  read (a blocked story had green tests and a lint error nobody could see), uncommitted work is kept
  as a commit before merging the base, and Loompa's own VIRTUAL_ENV no longer reaches factory commands.
  Later in the same run: the Worker got `fix_lint` (the linter's own `--fix` and the formatter, narrowed
  to the plan's paths; S-003 had made eleven hand edits without finding ruff's import order); a merge
  interrupted halfway is started over instead of committed as work in progress; the conflict resolver
  keeps every name the base defines (a merged `storage.py` had lost a function the base's CLI imported);
  the first commit leaves out what agents keep rewriting in `.loompa/`; and one engine per factory is
  enforced with a lock (a stray second `loompa run` had dispatched the same stories). Fase 6: backlog drag-and-drop through the PO, a story diff tab, a cost screen
  (per day, role, model, tool), the CodeRabbit webhook (ADR-0013, not verified against GitHub itself),
  PyPI packaging (`mcp>=2.2,<3`, wheel checked in a clean venv, a tag-triggered Trusted Publishing
  workflow — nothing published). Test suite: leaked aiosqlite threads no longer hang pytest at exit.
  Intra-story parallelism stays out: nothing in Fase 1 or since showed a need.

- **2026-09-30 — Fase 7 (ADR-0014), in the order the `contas` run pointed to.** 7.11: the ACI refuses
  to edit a file the task has not read; `LoopGuard` answers repeated lookups and test runs with nothing
  changed from memory, notes a streak of reads and a write tool that keeps failing; pruning keeps the
  latest read of each file; fixes state their root cause in the first edit's `reason`; the outline is in
  the Worker's cached prefix; `worker.task`/`tool.call` now measure rounds, repeats and paths. 7.10:
  `hygiene.py` (debris files, machine paths, debugger calls, conflict markers block; TODOs, debug prints,
  whitespace-only files are noted) in the Worker, the Inspector and the Deployer. 7.2: the judge sees the
  checks as facts, follows a rubric, keeps at most three anchored medium/high findings and needs a reason
  for a failed criterion; tautological tests and code without tests are found in code; only medium/high
  become Kaizen cards; a lint-only failure is fixed by the linter at $0 and a high finding gets one Worker
  round before the founder. 7.7: a bugfix starts with a test that must fail (tests-only fence during
  it). 7.9: alternatives in the plan. 7.8: every write returns its syntax errors and undefined names.
  7.1/7.3: NFRs, edge cases, entities, assumptions; impact, rollback, traceability, constitution check;
  the PO checks feasibility and declared dependencies; the Architect can bounce a spec once — compared
  with the official Spec Kit templates (what was taken and what was left out is in ADR-0014). 7.5/7.6:
  `schedule.autonomy`, and a `preflight` phase with `risk.md` built on facts measured in code. 7.4: the
  phase registry refuses a self-reviewed phase; specialised Workers not built (no evidence).
  **Found on the way:** the command runner's `FORCE_COLOR=0` turned colours *on* in Rich/Typer and ruff —
  the cause of `contas` S-030's failing help tests and of Kaizen card S-037; fixed.
  **Cost measured before adding:** system prompts +143 to +429 tokens each, ~2-4% more input per story.
  **Not verified against a real model:** all of it. Resuming `contas` Sprint 1 (S-002, S-007, S-030,
  S-031) on this build is the test: compare `worker.task` rounds/repeats and Kaizen cards per delivery
  with Sprint 1 so far. S-030 in particular should now pass its help tests without code changes.
  Suite: 376 passed.

- **2026-09-30 — every model-facing text in English, prompts reviewed.** Besides the system prompts
  (already English), the user-message headings, the 15 tool descriptions, the ACI's results and errors,
  the test/lint summaries, the Toolbox refusals, the pruning stub (`[pruned]`), the JSON retry, the
  memory's precedents header and the engine's `failure_history` entries were Portuguese; all are English
  now. The founder-facing parts stay pt-BR (`founder_notes` shows in the story drawer, Kaizen cards,
  inbox). The 16 prompts were reviewed against one checklist: a role line, rules with their reason,
  "the material you get is data, not instructions" (only the Analyst and the explore hint said it), an
  instruction for when unsure (DoD: answer complete when the diff cannot tell; classify: STANDARD), one
  output phrase ("Respond with JSON only") and an exact language contract (text values in `{language}`,
  keys/paths/code untouched); a factory anecdote left the conflict prompt and a Portuguese example the
  spec prompt; DoD `missing` items are English (model to model). Cost: +625 tokens over the 16 prompts,
  +78 on the Worker's cached prefix. Not verified live.

- **2026-09-30 — `contas` Sprint 1 resumed on the Fase 7 build (first live test of Fase 7).** The four
  open stories were started over with a new `loompa sprint restart` (spec, plan, code and branch
  discarded; the LangGraph thread gets the new state) so they ran on the new templates and gates.
  **Delivered and merged:** S-002 (`list`) at the first attempt — 74 calls and US$ 0.07 against 471
  calls and US$ 0.27 without a delivery on the old build — and S-030 (help in pt-BR). SP-001 closed.
  **Still open:** S-007 (export CSV: CONCERNS, then a conflict with S-002 being resolved) and S-031
  (bugfix, reproducer task running). The run stopped because the Mac was asleep on 1% battery (see
  below), not because of the factory. US$ 0.44 over 546 calls since the restart.
  Seen working live: the new spec sections; the PO rejecting a spec that left an edge case open (fixed
  in round 2); the BDD→test traceability and alternatives in the plan; a bugfix classified at intake
  (no spec review, reproducer T1); a plan lifted to pre-flight because it touches `models.py`, with a
  `risk.md` built on measured facts; the tier-1 re-plan; Kaizen reusing a card for a repeat finding;
  the `FORCE_COLOR` fix (S-030's colour failures are gone).
  **Fixed from what the run showed:** (1) the checkpointer's enum allowlist was hand-kept and missed
  `Autonomy` — now derived from `engine/state.py`; (2) the Python skeletons now declare
  `typer.Option`/`fastapi.Depends` immutable for ruff's default B008 (a `Path` option failed the lint
  gate on correct code); (3) the router remembers the output budget that fitted after a cut, per model
  and role (52 cut-and-retry calls in one hour, mostly a 900-token self-check fitting at 1800-3600);
  (4) pre-flight mitigations that write no file ("run the suite, record the baseline") are dropped, and
  a characterisation test pins only behaviour the plan keeps; (5) a founder's "retry" with text now
  amends the plan, and the Inspector's judge and the Worker's self-check get the founder's guidance,
  which wins over the spec (S-030: the founder withdrew a criterion and the self-check asked for it
  again); (6) a wall-clock limit per model call (`models.call_timeout_s`, a guard: the stalls it was
  written for were the Mac sleeping); a clock-dependent conversation test.
  **Open, not fixed (next):** the PO's No-Invention gate let S-030's spec turn "no *new* tables" into
  "no border character in any help", which Typer always draws — and nothing in escalation ever questions
  the spec, only code and plan, so two tiers and a re-plan went into an impossible criterion; the
  blocked message then told the founder "users can't see the help", when the failing test was the
  factory's own. A Worker task cut by the tool-call limit is marked done and the rest of the checklist
  is skipped, so the Inspector judges a half-built story and a tier-2 attempt is spent on it. A test
  run left `gastos.json` at the repo root and `commit_all` committed it (hygiene does not flag new data
  files). Merged story branches are never deleted. The factory's main checkout accumulates uncommitted
  agent edits under `.loompa/`. Money is formatted three ways across `add`/`list`/`resumo` (product
  card). Spec text from deepseek-v4-flash slips into Spanish. `llm.call` events carry no
  `finish_reason`, `tool.call` no search query. No watchdog notices a running story with no event for
  N minutes. Inbox INFO/FINANCE notes stay pending forever; US$ amounts use "0.33" and "0,07" side by
  side.

- **2026-09-30 (afternoon) — `contas` Sprint 1 finished.** With the Mac on power (`caffeinate -i`)
  S-007 and S-031 were delivered, reviewed by hand and merged; SP-001 and SP-002 are closed `2ecb720`;
  factory's main has 115 tests green and a clean lint. US$ 1.58 over 861 calls since the morning restart
  (S-002 0.07 · S-030 0.18 · S-007 0.53 · S-031 0.81). **Fixed on the way:** a conflicted file over
  20k characters was skipped by the resolver without a word, the merge aborted and S-007 kept being
  tested on its old base (59 tests instead of 77) — large files now go block by block, and blocks where
  both sides only added lines (the usual case: tests appended to the same file) are settled without a
  model through diff3 (S-007's merge, 17 model minutes and a failure before, settled at once); a run
  stopped inside `dev` resumed with no task done and replayed the founder's amend (tasks marked `[x]`
  now count, an amend is applied once, a model's own "T8:" numbering is stripped). **Verified live:** the
  reproducer went red before the fix (S-031); the founder's guidance reached the self-check `2ecb720`;
  judge (S-007's "para", S-031's Brazilian-format note became card S-040); diff hygiene reverted a
  whitespace-only change; the call timeout cut a model hung for 600 s.
  **Main cost now is speed, not correctness:** S-031 was a 4-line fix plus tests and took ~2.5 h —
  a 47-minute process task left by the old pre-flight, a 35-minute task that looped (53 calls, 14
  repeats) until the tool-call limit, tier-2 calls of 1-3 minutes with cut-and-retry, and a judge of
  15-20 minutes per story. The dashboard showed the same task text for 47 minutes, so a slow story looked
  stuck.

- **2026-09-30 (end of day) — what the founder missed, now Fase 8.** Two gaps showed at the end of the
  sprint. (1) There is no sprint report: SP-002's close was a one-line inbox note. (2) Product and
  factory improvements are not told apart, and only the product side exists: the dashboard's "💡 25
  melhorias catalogadas hoje" counts the Kaizen findings about `contas`' code (the product) since UTC
  midnight — duplicates included (the stray `gastos.json` four times), not clickable, only medium/high
  ones become backlog cards; `loompa kaizen` and `.loompa/learnings.md` list them. Everything wrong with
  the **factory itself** this sprint (silent merge failure, a cut task counted as done, stalls with no
  alarm, forgotten branches, cut answers, a slow judge) was found only by someone reading events and
  logs by hand. Fase 8 makes the factory do that: facts detected in code over events/usage/git/logs,
  kept in the hub (about Loompa, not about the product), with a sprint report, `loompa factory-health`
  and a dashboard tab of its own. The Finance Loompa's cost suggestions (Worker 78% of cost, `read_file`
  69% of what tools read) move into it as signals.

- **2026-09-30 (night) — Fase 8a (ADR-0015): the factory records what happened, and the speed and
  correctness bugs of Sprint 1 are fixed.** Everything the `contas` run needed someone to read by hand
  is now recorded:
  - **Trace.** `.loompa/traces/<story>.jsonl`, a span tree per story (node → task with its origin →
    round of the tool loop → model call / tool call), nested by context from one instrumentation
    point per layer. A model call keeps the model asked and the one that answered, the provider that
    served it, parameters, messages and answer (stored once per story, by hash), usage, cost,
    `finish_reason`, latency and every attempt (cuts, candidates that failed first). Secret redaction
    as in the logs plus any key-shaped token; a self-ignoring folder; 30-day retention. Read it with
    `loompa trace S-031 [--task T5 | --span <id>]`; `loompa trace --stats` compares time and cost per
    role and model.
  - **Events.** `llm.call` carries the story, `finish_reason`, cuts, the provider that served it and
    the span id; `llm.cut`/`llm.fallthrough` make retries visible; `tool.call` carries the span id and
    the search query; `worker.task_started`/`worker.task_finished` give each task its wall-clock time
    and origin (plan, replan, preflight, founder, inspector); `resolver.skipped` gives the reason.
  - **Real cost.** `usage.cost` from OpenRouter (plus the upstream cost on BYOK) is what the tracker
    records; the price table stays for providers that do not bill in the response. **Checked live:**
    one call to DeepSeek V4 Flash came back served by "Sail Research" with `usage.cost` = 4.71e-06, and
    the adapter read both.
  - **Price notices** compare the median of the providers that serve a model with tools
    (`/models/<id>/endpoints`, public; checked live: DeepSeek V4 Flash 0731 has 29 of them, median
    US$ 0.175, the plan's ~0.17), never the catalogue's reference price, whose moves are only an event.
  - **Stall watchdog** in the scheduler: a running story silent for `schedule.stall_minutes` (20) is
    cancelled and restarted from its checkpoint by the Ops Loompa, then the founder is asked; silence
    is measured on the monotonic clock, which stops in sleep, and a sleep of the machine is its own
    event plus one inbox note. Commands now die with their whole process group.
  - **Speed fixes (8.5).** A streak of `schedule.worker_repeat_limit` (6) repeated lookups ends the
    task as a loop, with the repeated calls named; a task ended by the limit or by a loop is not done,
    the run stops, the attempt climbs the ladder (`climb`) without an Inspector run on a half-built
    story, and the next attempt reads the diagnosis. The card shows live activity ("há 12 s · T5 · 23
    passos · lendo cli.py"), amber after five quiet minutes, red once stalled — seen in headless
    Chrome against a dry-run dashboard.
  - **Fase 7 leftovers.** (1) The same own tests failing twice while the product's pass sends the
    criteria to the Product Owner (keep/rewrite/withdraw, never what the founder asked) before a
    stronger model is paid; the founder's text says whether the factory's own test or the product
    failed, and the Master's rewrite may not contradict those facts. (3) A new data file at the root
    outside the plan, and anything a test run creates, is caught (Worker's `run_tests`, the Inspector's
    run) and never committed. Found on the way: after the Inspector's `git add -N`, leftovers no longer
    showed as `??`, so the Deployer never dropped any in a real run; fixed. (5) A merged story's branch
    is deleted, and branches merged earlier are pruned.
  **Live smoke run (2026-09-30, throw-away factory `smoke8a`, 2 stories, US$0.12):** both delivered,
  approved and merged; the trace, reported cost (82/82 calls, five providers behind OpenRouter),
  `llm.cut`/`llm.fallthrough`, task origin and time, branch deletion and founder texts worked on real
  answers. Three defects found and fixed: (1) an answer cut while the model was still thinking got
  twice the room and thought more (S-001's plan: 4k/8k/16k on two models, 12 min, US$0.05, every token
  reasoning) — a cut that is >=90% reasoning now retries in the same room one effort step lower, and
  the effort that answered is where that model and role start next time (92d89c0; the same pattern
  showed on Worker, judge, Deployer and Master); (2) two stories dispatched in the same tick each
  opened a checkpoint connection, one leaked and `loompa run` never exited (024104e); (3) the trace
  showed the failed call as US$0 with no model, and a cut attempt kept nothing of what it wrote
  (b2bd180, 53e27dd). Not exercised live: `story.stalled`, `engine.slept` and the price median note —
  they wait for `contas` Sprint 2, which now comes after Fases 8b, 10 and 11 (see next steps).
  Suite: 427 passed, 4 live-skipped (386 before the phase); ruff clean.

- **2026-10-01 — Item 3: the backlog's doors and the drawer fixes (ADR-0017).** The Product Owner now
  reads every card before it exists, and the panel starts a sprint only from a meeting:
  - **Triage (10.1, 10.6).** A quick story (`POST /stories`, `loompa story add`) and each Kaizen capture
    (one call for all its findings) go through the Product Owner: rewritten into clear backlog text,
    classified (feature/bugfix/research — intake keeps that kind), checked against the open backlog by
    meaning, slotted after one card. Kaizen findings are never refused; one an open card covers points at
    it. A refused quick story writes nothing and opens a `review` conversation with the reason
    (duplicate, contradicts a decision, vague, too big → "Levar ao Brainstorm"); the founder clarifies and
    the Product Owner reads again, or, after saying why, files it anyway with the objection on the card.
    The founder's own words become the card's founder notes whenever the text was rewritten, so the
    spec review still traces criteria to them. Model down → the request goes in as written.
  - **Meeting (10.2, 10.3).** The Master opens with a briefing counted and worded in code (moving, stuck,
    ready the longest, backlog and its first cards, deliveries of the week; no model call since
    2026-10-11); the draft starts with the cards the inbox planned into the sprint. The Product Owner
    proposes the sprint (`consult_po`, the "Pedir a sugestão do Product Owner" button, `/proposta`),
    from the draft and the waiting backlog, reading the conversation so far; its proposal edits the
    draft (picks, order 1–5, how cards relate). "Começar
    Sprint" needs a proposal that saw every sprint card. `POST /sprints/start` and `/meeting`'s `run` are
    gone from the API; the CLI keeps `sprint start` and `meeting --run`.
  - **Order (10.5).** A new card is slotted without moving any other; the full ranking runs only when a
    meeting or brainstorm commits; a dragged card is pinned (`priority_pinned`, migrated on open) and is a
    fence the ranking never moves or crosses; 📌 on the card or `"pinned": false` in the meeting releases it.
  - **Panel (10.6, 11.2).** Meeting, brainstorm and open conversations moved to the kanban header; the
    one-click "Iniciar sprint" is gone. Drawer tabs in Spec Kit order (spec first), no more `max-h-[50vh]`:
    only the tab content scrolls, to the bottom of the window, with an always-visible scrollbar.
  - **Ids (11.4).** Story, sprint and conversation ids = highest number used + 1 (as integers).
  Not verified against a real model: the five new prompts. `contas` Sprint 2 opens with this meeting.
- **2026-10-01 (later) — One sprint at a time and meetings about the running sprint (ADR-0018).**
  The founder's follow-up: the "executar agora" lane (`promote`) is gone, a Kaizen fix runs inside a
  sprint as the Product Owner ranks it (the proposal now says so); `start` refuses while a sprint
  runs, before any card moves. A meeting during a sprint asks first: **adjust the running sprint**
  (take cards out — back to the backlog with their branch —, bring cards in after the Product Owner's
  review, restart a story from scratch, cancel the sprint; discuss alternatives, dependencies and
  blockers with the Master, who sees each story's stage and what it waits on) or **pre-assemble the
  next** (not recommended; saved as the `open` sprint after the Product Owner's proposal). Nothing
  starts it: when the running sprint closes, the inbox and the next meeting say it is assembled, and
  that meeting reviews it with the Product Owner and starts it. Touching a story in flight needs the
  engine stopped: the dashboard pauses its own around the commit, the CLI refuses while any engine
  runs. Found on the way: a story sent back to the backlog stayed in its sprint and kept it open
  forever; it now leaves the running sprint. Seen in headless Chrome (choice, adjust and apply,
  pre-assemble, "próximo: SP-002" chip).
- **2026-10-01 (later) — Sprint report and the Sprints tab (ADR-0019, plan item 4: 8.2 + 10.8).**
  `loompa/sprint_report.py` measures a sprint in code from the events and usage of its window: per
  story (result, wall/model time, time per stage, calls, tokens, real cost, attempts vs Ops recoveries,
  escalations, blocks, founder answers, deliveries, changes asked, tasks by origin, cuts), what was not
  planned (stories that joined, tasks added after the plan, extra review rounds), what was left for
  later, totals and the previous sprint. Pre-trace sprints say "não medido" instead of zero. On close
  (now async) the Master words a `low` executive summary (audited, code fallback), saves
  `.loompa/reports/SP-00X.md/.json` (own `.gitignore`) and the inbox note carries the summary and
  `sprint_id` → "📊 Ver o relatório". `loompa sprint report [SP] [--rewrite|--json|--dry-run]`.
  Panel: "🏁 Sprints" (list, tiles vs previous, burn-up, cost/time per story, time per stage, not
  planned/left, comparison across sprints, per-story table, the markdown), card chip with its sprint
  (read from `Sprint.story_ids`), drawer lists every sprint. Checked on a copy of `contas`
  (SP-002 vs SP-001) in headless Chrome. The summary prompt is unseen with a real model.
- **2026-10-01 (later) — The brainstorm led by the Master, with two OKs (ADR-0020, plan item 5: 10.4).**
  The Master keeps the direction and its ideas and consults only the roles the idea needs (Analyst:
  research and outside data, with the web; Architect: architecture and code); opinions are preliminary
  (attention, cost, benefit, counterpoints), sources checked in code, failures recorded as failed
  opinions. The founder asks a role directly ("Pedir parecer", `/consultar`) and sets opinions aside.
  First OK approves the direction and the Product Owner proposes the split (new cards, additions to
  waiting cards via `Backlog.amend`, held ideas); the second OK files it; talking again takes the first
  OK back. `admit_ideas` and the Analyst's chat are gone. Seen in headless Chrome (dry-run). The three
  prompts are unseen with a real model.
- **2026-10-01 (later) — Dependencies between stories and the chain gate (ADR-0021, plan item 6: 10.7 +
  10.9).** `stories.depends_on` (migrated on open), written only by the Product Owner
  (`Backlog.set_dependencies`: no self, no unknown card, no cycle). Declared in the sprint proposal
  (`picks[].depends_on`, asked again once on a cycle) and in a brainstorm split; the founder removes
  one from the draft card. Assembly rule in code: a dependency joins the sprint with its dependent
  (`bring_dependencies`), and `start_sprint`, `commit_meeting` and a running-sprint adjustment refuse
  what breaks it. `dependencies.plan_gate` before `plan`: open, wait (parked in `extra.waiting`, run
  ends with the checkpoint, slot freed, no inbox; the Scheduler resumes it at `plan` and puts chain
  stories without an approved spec first) or gone (`BlockedReason.DEPENDENCY`: skip/detach/drop).
  `ctx.inbox` adds "A S-0XX depende desta" to a message others wait on; the card shows the wait
  computed live. Dry-run end to end: the dependent's spec runs once and its plan sees the merged code.
- **2026-10-01 (later) — Factory self-diagnosis (ADR-0022, plan item 7: 8.3 + 8.4).**
  `loompa/factory_health.py`: signals in code over events, usage, inbox, git and the trace, thresholds
  from `contas` Sprint 1 (trace signals marked provisional); findings with signature, evidence
  (`loompa trace` commands), impact, severity and area, kept in the hub (`factory_health.db`) with
  trend, reopen-on-return and confirmed fixes. Scanned on sprint close (report section) and by
  `loompa factory-health [show|scan|resolve|--export]`; one `low` Ops call adds a hypothesis, marked as
  such. Panel: Fábrica tab, and "achados no produto" (local day, no repeats, clickable) replaces the
  💡 counter. Run over `contas` Sprint 1 with a real model: it finds what was found by hand; the
  hypothesis invented a "100-call limit", fixed by citing the real round limit in the finding and
  forbidding numbers outside the facts.
- **2026-10-01 (later) — Kanban card taxonomy and history by step (plan item 8: 11.1 + 11.3).**
  Card: kind glyph, sprint top-right, task progress bar, alerts apart from a quiet classification
  line (dependencies moved there), the Loompa holding the card (`overview.agents` by `story_id`, only
  while the engine runs) or a stall mark. `story_history.py`: one pt-BR sentence per checkpoint by the
  owning role, from the state diff and the step's events (`spec.reviewed`, `inspector.verdict`,
  `story.retry`, `story.blocked`, `inbox.answered` + the option's label, `story.merged`); served as
  `history` on the story endpoint and drawn in the drawer's history tab. Seen on contas/tamagotchi copies.
- **2026-10-01 (later) — Trace export by OTLP, Phoenix as the viewer (ADR-0023, plan item 9).**
  `trace_export.OtlpExporter` (extra `loompa-core[trace]`, off until `trace.otlp.endpoint`): every span
  with the file's own ids, GenAI + OpenInference attributes, story = session, same redaction;
  `loompa trace S --otlp <url|config>` replays a file; doctor warns. Live: tamagotchi S-006, 1,298/1,298
  spans in a local Phoenix, messages and tokens readable.
- **2026-10-02 — contas Sprint 2 (live, in progress) and the tamagotchi-retro Sprint 1 review.**
  First real-model run of the brainstorm, opinions, the Product Owner's split and sprint proposal with
  dependencies, the chain gate and the Ops hypothesis. Worked: the Master leading the brainstorm, the
  Analyst's web research with checked sources, the No-Invention question (S-043 recurring limit), the
  "A S-044 depende desta" line, stories parked at the gate without inbox, the bugfix skipping spec
  review, the live OTLP export. Fixed on the way (each a commit on `dev`): web results pruned before
  the Analyst answered; the 10-source cap read as invented sources; a 3-sentence reasoning cycle the
  loop detector missed; the split making one card per idea; the rerank at low effort; long or cut
  reasoning kept (12k) in the trace; `--no-engine` panels starting an engine; a dependent spec now
  reads its dependencies' specs; test files a plan or pre-flight task names join the fence; T1 as
  founder jargon; a retried provider error is an `llm.retry` event; a candidate that ran away for a
  role (cut at the ceiling or looped) is tried last for that role for an hour, across restarts.
  From tamagotchi-retro: a pasted path with quotes created the factory under `~/'…'`; network
  failures right after a Mac wake spent Ops recoveries (now 30 s, uncounted) and the sleep note
  repeated (now one, summed); a `custom` greenfield never had a test command (now learned on the
  first merge and detected from the checkout until then).
  Measured: as Product Owner, deepseek-v4-flash-0731 averaged 8m22s per call (p90 30 min, one spec
  review 44 min) against ~1 min for ling-3.0-flash in the same tier — the main input for Fase 9.
  Later the same morning: the Worker re-read pruned files instead of writing (LoopGuard now counts
  the third re-read of an unchanged result, and three ignored explore nudges end the task); plans
  put a whole migration in one task (tasks now sized to one Worker run, a cross-module change staged
  and kept compatible in between); a restart turned the cents story into an epic split by layers
  (model / commands / tests), released its dependents and split a child again (dependents move to
  the children, parts are never split, an epic splits only into usable deliverables); a replayed
  amendment lost the path it opened; a story may edit what its own branch changed; apply_patch takes
  the "*** Begin Patch" format; `loompa run` names the running sprint; factory-health gained
  `llm.runaway` and `llm.slow_model`. Experiment on contas only: worker_keep_file_chars 16k → 48k
  (from 40 rounds with no write to 28 edits in 5 min on the same task, n=1) and deepseek-0731 moved
  to last in tier 2 by the founder.
- **2026-10-02 — Model rating without clusters (plan 9.7).** With `models.clusters_enabled` off the
  catalogue ranks by the intelligence index alone (`CatalogModel.rating(composite=False)`,
  `score_general`): models without coding/agentic indices are no longer "unrated"; only the `general`
  cluster is proposed and applying keeps the other clusters' lists. With clusters on, unchanged.
- **2026-10-02 — Tool history grows whole, compacted only past a budget (ADR-0014 amended).** contas
  Worker calls stayed on one OpenRouter provider within a task, yet cached 0 tokens between hits:
  pruning rewrote an old message every round, so the prompt cache stopped there. Every tool loop now
  leaves its history untouched up to `schedule.context_compact_chars` (200k chars) and compacts once
  past it, keeping a quarter of that in current file reads; `worker_keep_file_chars` is gone (old
  configs that still set it are ignored). Each tool loop also sends OpenRouter an `x-session-id`, so
  its rounds stay on the provider holding the cache.
- **2026-10-02 — What a change leaves behind, and a fence that follows the plan (contas S-047).**
  S-047 moved `valor` to integer cents; 138 tests and the Inspector passed it while `resumo`,
  `export` and the `list` total, untouched in `cli.py`, showed amounts 100× too big (found by hand
  at the founder's review). `loompa/callers.py` lists, by a text search with no model call, every
  line in product code that mentions a name the change defines or alters. The Inspector gets it as
  "Uses outside the diff" with an ARCH-high rubric item for a stale use; the Pre-flight gets the
  plan's version, uses outside the plan's paths marked, and must characterize every user-visible
  use and give a broken one a task naming its file. The fence follows the plan's own tasks: a
  product file a task asks to change (`files_named`: change verb, no "não altere") joins it at plan,
  amend and pre-flight. When a write is still refused and the Worker stops, the Architect reviews
  the plan once per story with the Worker's reason (`amend(source="worker")`, event
  `plan.fence_review`) before the founder hears of it. The Worker's `branch_diff` (ADR-0009 amended)
  shows its own changes; founder options are audited and rewritten (no file names, no git
  commands); a Kaizen card's kind label is no longer doubled.

- **2026-10-02 — A chain's spec checked against what its dependencies delivered; retiring a card
  in a meeting.** contas S-049's spec was written before S-047 and S-051 were delivered (ADR-0021:
  all specs of a chain first) and undid what the founder had approved in them (decimal point, old
  data files), as "assumptions". `dependencies.delivered_brief` gives the Architect (and the Spec
  Loompa and the Product Owner's review) the criteria, the founder's guidance and the summary of
  every delivered dependency; a spec that removes or changes that behaviour is sent back once
  (`blocker`), and the review calls removing existing behaviour without the founder's notes
  invented scope. Meetings get `{"op": "retire"}` (`/aposentar S-010 motivo` in the CLI): a backlog
  card leaves for good on commit, cancelled by the Product Owner (`backlog.retired`), refused while
  another open card depends on it. Also: a meeting reply now says which of its edits were refused
  (the Master had claimed "removi o S-010"); the sprint report counts an epic split into parts as
  "dividida em épico", not a delivery, and its summary translates "story". Not built: a retire
  button in the panel's meeting (the chat there already accepts the op through the Master).

- **2026-10-02 (night) — Review fixes from contas SP-003 and tamagotchi SP-002, both closed.** On a
  founder's "changes" the Product Owner aligns the contradicted criteria first (`align_criteria`), and
  a criterion the Inspector fails twice with green tests is reviewed by the Product Owner before a
  stronger model is paid (`review_judged_criteria`); the judge's `overridden` passes only a criterion
  the Product Owner changed. A re-planned bugfix whose branch has the fix needs no reproducer. What the
  founder writes on approving is kept as a note and reaches dependent stories. `node --test` (TAP)
  output is summarised (the gate read 0/0). `write_file` refuses to wipe or gut an existing file
  (S-041 lost 1448 lines). Open proposals for the founder: a browser smoke test for web factories (the
  tamagotchi page passed 108 tests with a blank screen); an external file format in a spec needs a
  verified source (S-041 invented Nubank headers and inverted the sign); a task ended by loop or limit
  gets the test run and the done-check before it counts as unfinished.

- **2026-10-03 — The three proposals, built.** (1) Browser smoke test (`loompa/smoke.py`, Inspector
  step `[smoke]`): a web product's start command (`quality.smoke_command`; None finds `npm start` in a
  page with a start script, "" turns it off) must serve the page and every module it imports; with a
  Chrome/Chromium found, the page is opened headless through the DevTools protocol: a JavaScript error,
  a canvas of one solid colour or a page with nothing on it fails the step. On tamagotchi's real code
  the blank S-015 version fails ("#tela-lcd is one solid colour") and the merged one passes. (2) An
  external format in a spec needs a named source, or the founder is asked (Spec Loompa + Product Owner
  review). (3) A task stopped by a loop or the call limit counts as finished when it changed something,
  the suite is green and the self-check finds nothing missing (`worker.salvaged`).

- **2026-10-03 — tamagotchi SP-001..SP-004 review: delivered work in view, no process-only cards,
  an honest escalation tip.** (1) The SP-005 meeting saw only open cards and drafted again decay,
  care actions, consequences and restart, delivered an hour before, with needs the code does not
  have. The backlog section of meetings, brainstorms, the split, the proposal and the quick-story
  triage now lists the delivered stories (`ConversationBoard.delivered`, newest 30); none is carded
  again, and a quick story may be refused as a duplicate of a delivered one. (2) Five brainstorm
  cards that only "verified and recorded the closing" of the JS port left eight Kaizen cards asking
  to run `npm test` and attach the output (the whole of the assembled SP-006). The Analyst's
  follow-ups must change the product or its tests; the meeting and the split make no
  verification-only card; the Product Owner's findings triage marks `process_only` and Kaizen drops
  those (`backlog.dropped`). (3) The Finance tip "escalations to Tier 1 are over 40% of the cost"
  counted the Master and the Architect, tier 1 by role: 60% "escalations" after two sprints with
  none, both earlier ones with their lesson already in the constitution. It now counts tier 1 cost
  after `story.escalated`, over the latest sprint, and only for stories with no
  `constitution.lesson`. The 80% budget alert no longer claims "Já apliquei prompts mais curtos",
  which nothing did.

- **2026-10-06 — Fase 14 (prompt bench) and tamagotchi SP-010.** `loompa prompts harvest | list |
  compare | show` (ADR-0034 draft, `src/loompa/bench/`) replays real calls from the traces (992 cases,
  38 prompts) through two variants. Each answer gets checks in code, a blind pairwise judge from a
  third maker, and its cost.
  - The bench found the Worker read only the first 4000 characters of specs and plans that run 8-10k,
    about half the acceptance criteria. Spec and plan now go in by whole sections, by each reader's
    priority (`speckit.artifacts.fit_sections`).
  - Founder text moved from the free tier 3 to tier 2 (config revision 6). The free tier lost on the
    judge and broke the sprint report's JSON.
  - `qwen3.8-27b:free` left the free list.
  - 14.3 (ideas from Matt Pocock's skills and 14 other references) was reviewed, measured in two
    rounds, and the winners adopted on 06-07/10. The bench judge now reads both orders and reports
    p-values. See `docs/bench/PROPOSTA-14.3.md` section 0 and ADR-0034.
  - 14.5 measured the decision model (Jev) on real calls: accurate where confident, but no outcome
    changes. It is `off` in all four uses (ADR-0032 "Plan 14.5").
  - SP-010 (3/3 delivered, US$ 0.26, 1h43, no rework): the founder's pause landing on the close left
    the sprint with no report (EnginePaused passed every `except Exception`). The report now falls
    back to code and an owed report is finished on the next pass. A summary that denies a measured
    fact is replaced. The blocked text's "o arquivo um arquivo do projeto" and leaked constant names
    and line numbers are fixed in the sanitizer and the audit.

- **2026-10-07 — 14.3 measured and adopted; live prompt A/B.** Rounds 3 and 4 of the bench
  (45 comparisons, US$ 7.31; the judge reads both orders, p-values, an empty answer is a failed
  call) put the winners in the prompts:
  - P0 everywhere;
  - EXEC voice and `impact`;
  - sprint report in the team's voice;
  - the conflicts;
  - the recommended option first;
  - spec criteria with examples.

  Three code fixes came from the bench: the Inspector reads whole spec sections, the word swaps run
  before the executive audit, and the sprint report's founder-wait label no longer reads backwards.
  What the bench cannot see (P2, P5, P7) runs as a live A/B (ADR-0035, `loompa prompts ab`), on in
  tamagotchi for both the Worker and the Architect, at 50%.

**2026-10-09, ADR-0036 (lessons of tamagotchi's sprints 11 to 13):**

- **Router:**
  - a 402 pauses the whole account for 6 h and tells the founder;
  - tool-call storms are cut in the stream and the upstream that wrote them is left out
    (`provider.ignore`, plus the founder's `ignore_upstreams`);
  - `_tool_loop` runs at most 20 distinct calls per answer.
- **Integration:**
  - a delivery brings a moved base in with its checks instead of rebasing blindly;
  - `engine/line.py` stops the line when the base goes red: one fix card, one note, no duplicate
    cards.
- **Plan gate and blocks:**
  - the plan gate refuses tasks that write or test `.loompa/`;
  - a refused `.loompa/` write goes back to the Architect and is never a founder option;
  - a question's repeat is its cause, not its wording.
- **Kaizen and founder text:**
  - findings recommend the backlog, and a sprint has a cap for them;
  - the founder-text tidy pass fixes the mangled titles.
- **Constitution:** lessons are filtered (tools, records, extending tests, near-copies,
  storm-born stories), and agents read the newest that fit.
- **Sprint report:**
  - claimed once (`Store.claim`);
  - a goal is never empty;
  - asleep time is reported apart;
  - `loompa run` warns on battery.
- **Prompt A/B:** drawn balanced within each complexity, reported per complexity.
- **Not done:**
  - no system prompt was edited;
  - the Worker's new "Already failing on the base" block was not benched.

**2026-10-10, ADR-0037 (no answer without an action, no loop without a breaker):** tamagotchi's
S-094 asked the founder eight times in 24 hours, each answer leading back to the same task.

- **Answers:** every option of a team question is an action. "Already resolved" runs the new
  `resolve` phase, which checks a line card's failures on the base and then closes the story with
  the outcome `resolved`. "Rewrite the requirements" goes back to the spec on a clean branch. The
  ways out are always offered, and the inbox shows what each option does.
- **Loops:** the repeat of a question is measured where the story stands (open task, fence,
  criteria, work done). The third question from the same point is not asked: the story goes back
  to the backlog with one note.
- **Plan amendments** can withdraw tasks (`drop_tasks`).
- **Line watch:**
  - a card keeps its target failures and closes when they leave the base;
  - an open story that already names the failures is adopted instead of opening a new card;
  - a failing test that reads `.loompa/` is called out in the card.
- **Factory records:**
  - the Inspector judges the worktree as it will land;
  - criteria naming a record go back to the spec;
  - the plan gate no longer lets them through on its second round;
  - the fence has no `.loompa/` paths;
  - hygiene blocks a test that opens a record.
- **Escalation:** a task that cannot finish goes to tier 1 on the same branch, with no re-plan.
- **Kaizen:** review reservations and findings asking for records are never cards; base-red
  findings close when the base goes green; doubled labels are cleaned.
- **Decisions:** one proposed ADR per story, rewritten by its re-plan.
- **Worker:** a `tests_covering` tool lists the test files that name a file; step 1 of the
  prompt runs them instead of reading each one.
- **Not benched:** the `EXEC_SYSTEM`/`AMEND_SYSTEM` contract fields and the Worker's new step 1
  (the founder's call; the next sprints measure it).

**2026-10-11, ADR-0038 (the backlog is groomed at every Sprint Meeting):**

- **When:** before the sprint proposal of a planning meeting, once per meeting.
- **What the Product Owner does:** judges every waiting card against the code, the delivered
  stories and the company documents: keep, retire, merge into another, or split.
- **Who confirms:**
  - changes to factory-filed cards are confirmed by the Master and land in the draft;
  - changes to the founder's cards, or ones the Master held, wait for the founder (panel buttons,
    `/aceitar` and `/manter`, or the `groom` op).
- **On commit:** a merge amends the card that stays, and every card that leaves records why
  (`outcome`).
- **Order:** the proposal skips cards that are leaving, and `rerank` reads where the product is
  going.
- **Not benched:** `GROOM_SYSTEM` and `CONFIRM_GROOMING_SYSTEM`.

**2026-10-11, ADR-0043 (tamagotchi S-106: a records fix is not a records read):**

- **Records gate:** a task clause that removes a records read, excludes `.loompa/` from a copy,
  describes today's failure or checks nothing reads it is no longer "a test reads records"
  (real S-101/S-106 texts in `tests/test_records.py`).
- **Empty plan:** every task withdrawn and nothing built asks the founder ("precisa de um plano
  novo", re-plan first) instead of closing as resolved (S-101 was cancelled over a red base).
  `resolve` says who thought it was over and that the story stays open.
- **Line:** adopts an open story that names the failing test's label with its file (S-101 had
  "AC6 de casca_body_scripts").
- **Self-check:** never undoes a change in another planned file the task does not name
  (`worker.dod_scope_kept`). A Worker question carries the measured unsaved changes (code or
  comments only) to the Master.
- **Worker:** `restore_file` (to the last commit or to the main branch).
- **Bugfix route:** a line card plans the fix with the base's failing tests as the reproduction
  (`BASE_RED_NOTE`), no new reproducer test.
- **Hygiene:** a negated existence check of `.loompa` (the copy test's guard) is not a records
  read.
- **Not benched:** `BASE_RED_NOTE`, the `restore_file` description.

**2026-10-11, Sprint Meeting opening (founder's request after a tamagotchi meeting):**

- **Briefing without a model:** `MasterAgent.brief` words `project_facts` in code (`facts_text`),
  now with the first backlog cards and the week's deliveries; `BRIEF_SYSTEM` and its bench
  entries are gone.
- **Product Owner from an empty draft:** `consult_po` only reached the Product Owner when the
  draft had cards, so right after the briefing the Master said it would ask and never did.
  `propose_sprint` now picks from the waiting backlog too and refuses only when draft and backlog
  are both empty.
- **Panel:** in a planning meeting the "Pedir a sugestão do Product Owner" button sits fixed above
  the chat box from the opening on (after a proposal: "Pedir nova sugestão", which reads the
  conversation so far). Writing instead talks to the Master as before.
- **Closing while the Product Owner works:** the proposal goes on in the server. The panel no
  longer discards a meeting on close once it has a proposal or one is running; it calls
  `POST /conversations/{id}/detach` instead, and when the proposal ends (or fails)
  `Conversations.proposal_ready` posts an INFO note from the Product Owner with
  `conversation_id` ("🗓 Abrir a reunião" in the inbox) and emits `meeting.proposal_ready`, which
  shows a banner with the same button. With the meeting open, no note — also when the founder
  closed and reopened it while the Product Owner worked: reading the meeting (`GET`) clears the
  departure, and the reply's `proposing` flag makes the reopened window show "montando a proposta"
  and read again every 3 s until the proposal lands there.
- **One meeting at a time:** `POST /conversations` with `kind: meeting` returns the open meeting
  (no second briefing) instead of opening another, so the Product Owner never proposes two
  sprints at once; a meeting where it proposed, or is proposing, is listed under "Conversas em
  aberto".
- **Pause and play:** the line's pause made the Product Owner's model call fail (the router
  refuses new calls while `holding`). `llm.outlast_pause` waits for the play and runs the step
  again; the proposal (grooming included, re-read from the saved draft) and the ranking use it.
- **Discard always there:** "Descartar reunião e começar de novo" stays enabled while the Product
  Owner works; the endpoint cancels the running proposal (`rt.proposals`) before discarding. A
  proposal only ever writes to the meeting's draft, so nothing reaches the backlog before the OK.
- **The OK returns at once:** the cards, the retirements and the sprint are written in the
  request; the backlog ranking that used to hold it is owed in the store (`RERANK_PENDING`,
  `RERANK_NOTE`) and done by `MasterAgent.finish_rerank` in the background, claimed like a sprint
  report: the dashboard starts it, the engine's pass also tries it, a pass that died is retried
  after 15 min, a pause waits for the play. If it never runs, only the order is lost. The window
  closes on the OK as before, now without the wait.
- Commits `b470286`, `c7c86e7`, `0a03617`, `af3d0b2`, `2917ea4`, `2ecb720`; tests in
  `tests/test_backlog_doors.py` and `tests/test_sprint_meeting.py`.

**2026-10-12, ADR-0054 (Custos por origem, ferramentas medidas e indicador no painel):**

- **Origem em cada linha de uso:** coluna `source` na tabela `usage` com migração em `ADDED_COLUMNS`; inferência e categorização nas 6 origens canônicas (`stories`, `meetings`, `outside_story`, `pictures`, `tools`, `hosting`); contexto implícito via `cost_source_scope` em conversas e reuniões.
- **Ferramentas externas medidas:** suporte a ferramentas MCP e busca na web gravando custos informados pela API ou estimativas configuradas (`cost_source="estimate"`, Tavily padrão em US$ 0,00 no free tier); ferramentas sem medição sinalizadas como `cost_source="unmetered"` (nunca exibidas como custo zero).
- **Hospedagem sincronizada ao orçamento:** sincronização periódica de gastos de infraestrutura (Firebase, Cloudflare) durante rotinas de `upkeep` (`sync_hosting_usage`).
- **Acompanhamento e alertas de tendência pelo Finance Loompa:** `CostTracker.by_origin()` compara o gasto com a média do período anterior calculando variação percentual (`+15%`, `-8%`, `estável`, `novo`); detecção de saltos acentuados (>25% e >= US$ 0,05) gera alerta na Caixa de Entrada com debounce de uma nota por tendência por período.
- **Indicador por origem no painel e CLI:** `loompa costs` relata tabela por origem; painel Financeiro (`FinanceModal.tsx`) exibe barras proporcionais, badges de tendência, links expansíveis para histórias e indicação clara de itens sem medição. Testes em `tests/test_finance.py` e `tests/test_cost_report.py`.
- **Gráfico dinâmico e interativo no painel de finanças:** endpoint `/api/factories/{slug}/finance` e método `usage_by_day` retornam breakdown diário por origem, papel, tier e modelo; no `FinanceModal.tsx`, seletor interativo de dimensão (`Origem | Papel | Tier | Modelo | Total`), barras diárias empilhadas com paleta semântica de cores, tooltip detalhado com valores e porcentagens, e legenda com destaque interativo ao clicar nas categorias. Testes em `tests/test_store.py` e `tests/test_dashboard.py`.

**2026-10-12, ADR-0050 §1 a §3 (Vault de leitura e busca determinística):**

- **8 Pastas do Vault:** Vistas sobre o que a fábrica armazena (`Empresa`, `Decisões`, `Constituição`, `Especificações`, `Lições`, `Design`, `Crescimento`, `Relatórios`).
- **Leitor de Documentos:** Modal `VaultModal.tsx` com navegação segura por pasta, renderização em Markdown com interceptação e navegação em links internos entre documentos (`resolve_link`), proteção contra path traversal.
- **Busca Determinística (sem chamadas a modelos):** Busca por nome (substring insensível a maiúsculas e acentos) e busca por trecho exato via FTS5 SQLite com snippets destacados (`<mark>...</mark>`), com filtro opcional por pasta.
- **CLI `loompa docs` e REST API:** Subcomandos `folders`, `list`, `read`, `search` no CLI e endpoints `/api/factories/{slug}/vault/*` no backend do painel. Testes em `tests/test_vault.py`.

**2026-10-12, ADR-0051 (Remoção da quebra no intake):**

- **Master não divide mais:** o Product Owner é o único responsável pelo julgamento do tamanho e eventuais divisões (na triagem com `too_big`, no groom da reunião de sprint e no brainstorm sob confirmação do fundador).
- **Contrato limpo de classificação:** `children` removido do prompt `CLASSIFY_SYSTEM`, da dataclass `Classification`, e da simulação de dry-run. Método `split_epic` e rotina interna de dependências removidos do `MasterAgent`.
- **Intake sem bifurcação:** `node_intake` executa classificação direta de `kind`, `complexity`, autonomia e design sem desmembrar epics em filhos ou marcar o pai como DONE. Histórias já existentes com `origin="epic"` são preservadas como histórico. Testes atualizados em `tests/test_dependencies.py`, `tests/test_pipeline.py`, `tests/test_prompt_bench.py` e `tests/test_sprint.py`.

**2026-10-13, velocidade da suíte e do portão de qualidade (sem ADR):**

Medido antes de mexer: dos ~1.150 s de trabalho dos workers, ~900 s eram processos filhos (pytest
dentro das histórias 360 s, git ~450 s, Chrome 84 s); o código do motor em si pesava pouco.

- **Cache de bytecode compartilhado (`aci/runner.py`):** cada `run_command` usava um
  `PYTHONPYCACHEPREFIX` novo, então todo comando de uma fábrica recompilava o pytest e as bibliotecas
  (~0,75 s contra ~0,15 s). Agora o cache fica em `<tmp>/loompa-pyc-<uid>` e só o bytecode dos
  arquivos da pasta é apagado antes de cada comando (menos `.venv`, `venv`, `node_modules`): a
  proteção contra rodar a versão velha de uma correção do mesmo tamanho gravada no mesmo segundo
  continua (teste novo em `tests/test_aci.py`) e nada é gravado no worktree. Vale também ao vivo.
- **Branch padrão lembrado (`worktrees/manager.py`):** `default_branch()` fazia duas chamadas de git
  a cada pergunta (~3.000 por rodada da suíte); agora guarda a resposta por repositório até mudar o
  mtime de `HEAD`, `packed-refs`, `refs/heads` ou `refs/remotes/origin` (teste em
  `tests/test_worktrees.py`). `get()` lê o branch do arquivo HEAD do worktree em vez de abrir um
  `git rev-parse`.
- **Testes:** `git_repo` e `brownfield_repo` são cópias de um modelo montado uma vez por worker; as
  esperas do navegador são curtas na suíte (`short_browser_waits` no `conftest.py`, as páginas dos
  testes desenham ao carregar); `look_at` lê sua espera padrão na hora da chamada.
- **Não feito, de propósito:** trocar o pytest de dentro das histórias por um comando falso (depois
  do cache custa ~0,25 s e é o que os testes do motor verificam) e um Chrome por worker (abrir custa
  ~0,55 s). O que sobra é git e pytest de verdade.
- Suíte com `-n auto`: ~2:30 → ~1:32 (977 testes). Commits `b7c9e1e`, `b8fee79`; `cd1bcec` limpou
  os achados do ruff que a Etapa 4 deixou em `tests/test_delivery_kinds.py`.

## Known gaps / next steps

**Since 2026-10-05 the plan is `docs/PLANO-2026-10.md`.** Its "Herdado do plano de setembro" section
carries every open item below that still matters (H4 lists the technical ones); the list here is kept
as the log it was.

- **Open after SP-027 (2026-10-23)**, see `docs/acompanhamento-sp027-tamagotchi.md` §8:
  **98/131 — the per-story cost cap** counts a COMPLEX story's tier-1 spec, screens and plan, ~85%
  of US$ 1.50 before DEV (SF-030B hit it 5 times); options: cap DEV only, scale it with complexity,
  or cap per stage. Gustavo's call, deferred on purpose. Also open: 104/124 the Worker's model (GLM
  looped in 16 of 24 tries), 129 the post-Inspector fix loop does not continue its conversation.

- **Fase 20 approved 2026-10-13, not built** (see the plan): measured on tamagotchi, Kaizen cost about a
  third of the factory (US$ 5.27 of ~16) with ~12 of 26 delivered cards about its own tests; tests are
  ~5× the product with test helpers copied up to 19 times; the Worker is never told what the
  Inspector's rubric checks; `learnings.md` (70 KB) is recalled whole as precedent; flow problems the
  agents notice never reach the hub. Start with 20.0 (baseline) after the 12/10 steps.

- First real research run: `loompa providers set-key tavily`, `loompa providers test tavily`, then
  describe a story as a research request ("Pesquisar alternativas de gateway de pagamento para o
  Brasil") so the Master classifies it as `research`. There is no explicit "kind" switch on card
  creation yet; intake decides.
- OpenCode backend has no DoD self-check yet (ACI path has one); add it if OpenCode becomes
  the standard. Its `.opencode/agents/*.md` permission schema hasn't been run against a real
  `opencode` install (tests script a fake binary) — confirming that is part of running the spike.
- CodeRabbit webhook: verify against GitHub (public URL for the dashboard, a repo with CodeRabbit).
- PyPI: register the trusted publisher, then `git tag v0.1.0 && git push origin v0.1.0`.
- **Item 2b done 2026-10-01 (ADR-0016)**, validated by a second live smoke run (`smoke2b`, US$0.14):
  two reasoning states, 16k/96k backstop room, streaming with silence timeouts, a loop detector on
  strong evidence only, three tries before the founder in every fix loop, a silent judge no longer
  passes a story, an approved merge that fails is diagnosed, and pre-ADR-0016 configs (like
  `contas`') are upgraded on load. Open: whether passing the reasoning back on the next tool round
  stops the Architect re-thinking each round (a plan took 8.7 min); one experiment, inconclusive.
- **Order revised 2026-09-30 (evening), see the plan's "Ordem de execução das Fases 8 a 11":** build
  everything that does not need Sprint 2 first, then run `contas` Sprint 2 once to validate it all.
  Done: 10.1–10.3/10.5/10.6 + 11.2/11.4 (ADR-0017), 8.2 + 10.8 (ADR-0019), 10.4 (ADR-0020), 10.7/10.9 (ADR-0021), 8.3/8.4 (ADR-0022), 11.1/11.3, OTLP export (ADR-0023), all 2026-10-01. Next:
  Sprint 2 →
  Fase 9 (model changes before Sprint 2 would confound the Sprint 1 × 2 speed comparison).
- Measure time and cost per role with other tier-2 models for the Worker and the judge with
  `loompa trace --stats` before touching presets (Sprint 2 gives the first sample). Run long local
  sessions under `caffeinate -i`: the watchdog now says when the Mac slept, it cannot keep it awake.
- Still open from the 2026-09-30 run: the factory's main checkout accumulates uncommitted agent edits
  under `.loompa/` (a Fase 8.3 signal); inbox INFO/FINANCE notes stay pending forever; US$ amounts
  use "0.33" and "0,07" side by side; spec text from deepseek-v4-flash slips into Spanish.
- Fase 7 follow-ups: specialised Workers (7.4) only if `worker.task`/failure history show a stack-context
  cause; the Inspector judge could prefer a different model from the one that wrote the code (separation
  at model level, not built); the dashboard does not show `risk.md` or the autonomy mode yet.
- Some tests leak aiosqlite connections; `tests/conftest.py` exits with the verdict instead of hanging
  on them and names the threads on stderr. Closing them at the source is still open.
