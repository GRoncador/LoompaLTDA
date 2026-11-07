# Inventário da Esteira — Generalização para Qualquer Produto e Stack

**Fase 28.0 — Plano de Evolução (Novembro/2026)**  
**Status:** Concluído em 07/11/2026 (inventário analítico completo; sem alteração de código)  
**Origem:** Solicitação do Founder em 04/11/2026 durante o SP-040 ("fazer o trabalho de todos os agentes compatível com qualquer fábrica e generalizado, pois muita coisa foi escrita pensando especificamente na tamagotchi").  
**Gatilho imediato:** Caso SF-060 (uma tela simples na telinha do jogo consumiu 3 rodadas, 85 chamadas do UX e 85 minutos de modelo devido a acoplamentos com página única, LCD e markup monolítico).

---

## 0. Diagnóstico Executivo e Metodologia

### 0.1 Diagnóstico Quantitativo da Base de Código

Ao longo de 41 sprints na fábrica da `tamagotchi` (jogo web monopágina, canvas 2D, pixel art, estado no navegador via `localStorage`, pt-BR) com leves validações na `contas` (CLI Python), a esteira do Loompa acumulou acoplamentos profundos ao primeiro produto:

1. **347 citações explícitas à tamagotchi em `src/`:** incidentes pontuais (SF-008, SF-013, SB-003, SF-051, SF-060, SP-021) foram cristalizados diretamente em regras de código, exceções pontuais e instruções de prompt de sistema;
2. **308 constantes numéricas de módulo empíricas:** tetos de caracteres, limites de arquivos e tarefas, contagens de tokens e ratios calibrados pelas medições de uma única suíte de testes e um único arquivo `index.html`;
3. **Dezenas de heurísticas dependentes de idioma:** regexes de rastreabilidade (`Critério N →`), checagens sintáticas da especificação (`_sections`, `_CONNECTORS`, `_CUT`), conectivos e dicionários de jargão exclusivamente em português (pt-BR);
4. **Acoplamento a um único tipo de produto:** contrato de execução restrito a `interface: web` e `none`; fotos do produto capturadas exclusivamente na rota `"/"`; simulação de estado focada em chaves do navegador; verificações de integridade focadas em `<canvas>` e tags de módulo.

---

### 0.2 Os 6 Critérios de Aceite da Generalização (Fase 28)

Cada correção proposta neste inventário e executada nas subfases 28.1 a 28.6 deve satisfazer estritamente os critérios de aceite definidos no `docs/PLANO-2026-11.md`:

1. **Idioma agnóstico:** O código nunca lê texto livre do Founder ou do modelo por lista de palavras soltas. O que a esteira precisa saber trafega em campo estruturado (JSON com `criterion_id`, `route`, `screen_id`, `locale`) ou por conferência literal citada.
2. **Tipo de produto universal:** Suporte explícito e documentado para: web de uma página (SPA), web de várias rotas com autenticação e servidor, API REST/GraphQL, CLI de linha de comando, biblioteca de código e documentação. Cada etapa da esteira sabe o que fazer e quando não se aplica.
3. **Resiliência a tamanho:** Documentos, repositórios, suítes de testes e telas grandes não cortam material em silêncio. Reduções ocorrem antes dos tetos pelo que efetivamente muda ou aparece, alertando o modelo quando houver corte.
4. **Limiares adaptativos e relativos:** Constantes mágicas são substituídas por medições dinâmicas da própria fábrica (mediana, percentil, proporção), mantendo pisos e tetos absolutos apenas como travas de contenção.
5. **Prompts agnósticos:** Nenhum prompt de sistema contém nomes de tela, arquivo, produto ou incidentes da tamagotchi; instruções são genéricas e ancoradas em princípios de engenharia.
6. **Prova cruzada:** Nenhuma alteração é declarada pronta sem validação com evidências reais em pelo menos duas fábricas distintas (ex: greenfield React/Node, brownfield Firebase/Python, CLI ou API).

---

### 0.3 Taxonomia de Classes

Cada elemento auditado é categorizado em uma de quatro classes:

* **`[GENÉRICO]`**: Regra, prompt ou limite que independe de produto, stack ou idioma; opera universalmente.
* **`[CALIBRADO]`**: Limiar numérico rígido ou heurística empírica afinada por tentativa e erro numa fábrica específica (geralmente Tamagotchi), devendo ser relativo/adaptativo com piso/teto.
* **`[PRESO A IDIOMA]`**: Heurística baseada em regexes de palavras-chave, regexes em pt-BR/en, stop words estáticas, ou quebra silenciosa se o input/output estiver em outro idioma.
* **`[PRESO A PRODUTO/STACK]`**: Suposições sobre interface (`web` vs CLI/API/library/docs), monorepo vs repositório simples, SPA / single page vs rotas múltiplas, estado do navegador (localStorage, browser cookies) vs backend DB, canvas/sprites pixel-art vs UI padrão.

---

## 1. Inventário Rota por Rota (Etapas da Esteira)

### 1.1 Intake (Master, Triage, Backlog, Brainstorm, Classificação)

A etapa de Intake recebe as demandas do Founder, tria ideias, classifica a história (tipo, complexidade, autonomia, marcadores) e monta a rota de execução.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Prefixo do ID determinando Tipo (`PREFIX_STORY_KIND`) | `src/loompa/engine/graph.py:1107` | Supõe convenção de IDs `SF-` (Feature), `SB-` (Bugfix), `SX-` (Design), `SD-` (Docs), `SR-` (Research). | ADR-0049 | `[GENÉRICO]` | Manter convenção como identificador estável, garantindo que o tipo real estruturado possa divergir via triagem sem travar a rota. | Histórias importadas de ferramentas externas (ex: Jira, GitHub Issues `#123`) aceitas sem erro. |
| Mensagem de fallback de tipo bloqueado em pt-BR | `src/loompa/engine/graph.py:1174-1186` | Supõe que o Founder lê e interage exclusivamente em português ("Definir o tipo de entrega", "A equipe não conseguiu decidir..."). | ADR-0052 | `[PRESO A IDIOMA]` | Obter textos a partir de catálogo localizado ou templates parametrizados pelo idioma da fábrica (`ctx.config.language`). | Founder com idioma `en` ou `es` recebe mensagem em sua língua. |
| Detecção de telas na classificação (`verdict.screen`) | `src/loompa/engine/graph.py:1203` | Supõe que apenas histórias de tipo `CODE` possuem tela (`state.kind == StoryKind.CODE`), excluindo bugfixes visuais (`BUGFIX`) de abrir o portão de design automaticamente. | Fase 15 | `[PRESO A PRODUTO/STACK]` | Permitir que `BUGFIX` com alteração de tela também acione o portão de design de forma estruturada quando necessário. | Bugfix visual abrindo portão de design sem intervenção manual. |
| Extração de palavras de tela (`_MORE_SCREENS`) | `src/loompa/design/__init__.py:214-223` | Regex procurando termos: `telas`, `cenas`, `estados`, `screens`, `scenes`, `states`, `páginas`, `pages`. | SF-033, SF-060 | `[PRESO A IDIOMA]` | Substituir verificação por campo estruturado `requested_screens: list[str]` ou seleção explícita nas opções da Caixa de Entrada. | Pedido em espanhol ("muéstrame las dos pantallas") reconhecido corretamente. |
| Heurística de parada de triagem por falta de saldo | `src/loompa/triage.py:78` | Supõe mensagem de erro de API em inglês `"Key limit exceeded"` para oferecer retry. | SF-038 | `[CALIBRADO]` | Mapear códigos de erro padronizados HTTP (402, 429 com payload específico) via adaptadores de provedores. | Erro de cota em provedor local/nacional tratado uniformemente. |

---

### 1.2 Spec (Product, Product Owner, Speckit, spec_rules)

A especificação define o que a história entrega, detalhando critérios de aceitação observáveis, casos de borda e requisitos não-funcionais.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Seções de critérios na Spec (`_find`) | `src/loompa/spec_rules.py:301-304` | Busca títulos literais: `## critérios de aceitação` ou `## criterios de aceitacao`. Em inglês (`Acceptance Criteria`) ou espanhol (`Criterios de Aceptación`), retorna vazio e pula checagens silenciosamente. | ADR-0056 | `[PRESO A IDIOMA]` | Mapear cabeçalhos por termos equivalentes (`Acceptance Criteria`, `Criterios de Aceptación`, etc.) ou normalizar Markdown estruturado. | Spec escrita em inglês ou espanhol tem todos os seus critérios validados pelo `spec_problems`. |
| Seção de casos de borda (`_find`) | `src/loompa/spec_rules.py:304` | Busca literal: `## casos de borda`. Em inglês (`Edge Cases`) retorna vazio e desliga cobertura de bordas. | ADR-0056 | `[PRESO A IDIOMA]` | Adicionar variantes multilíngues para seções obrigatórias. | Casos de borda em inglês validados contra critérios. |
| Conectivos de corte de frase (`_CONNECTORS`, `_STOP`) | `src/loompa/spec_rules.py:122-127` | Lista estática de preposições e artigos em português (`de`, `da`, `do`, `com`, `para`, `quando`, `então`, `não`). Frase cortada em inglês ou espanhol não é detectada. | SB-002 | `[PRESO A IDIOMA]` | Carregar conectivos a partir do idioma ativo da fábrica ou conferir integridade estrutural (parênteses e aspas desbalanceadas). | Frase cortada terminando em "with" ou "para" detectada igualmente. |
| Negação e nomes citados (`_CITED`, `_NEGATION`, `_NOT_A_NAME`) | `src/loompa/spec_rules.py:89-101` | Regex e dicionário de falsos positivos em português (`sem dependência nova`, `nenhuma`, `própria`). | S-103, S-104 | `[PRESO A IDIOMA]` | Dicionário de termos gramaticais indexado por locale da fábrica. | Spec em inglês com "without any extra dependency" não acusa falso positivo de biblioteca. |
| Manifestos de dependências (`_MANIFESTS`) | `src/loompa/spec_rules.py:117` | Apenas `pyproject.toml`, `package.json`, `requirements.txt`, `requirements-dev.txt`. Ignora Go (`go.mod`), Rust (`Cargo.toml`), Java (`pom.xml`), Ruby (`Gemfile`), etc. | SP-021 | `[PRESO A PRODUTO/STACK]` | Expandir leitura de manifestos utilizando o registro de arquivos de projeto do `scanner.py`. | Biblioteca citada em projeto Go ou Rust validada contra seu manifesto real. |
| Objetos globais de plataforma (`_PLATFORM`) | `src/loompa/spec_rules.py:221-226` | Apenas objetos da Web/DOM JavaScript (`navigator`, `window`, `document`, `localStorage`, `sessionStorage`, `AudioContext`). | SF-011 | `[PRESO A PRODUTO/STACK]` | Mapear objetos nativos conforme a linguagem da stack ativa (ex: `sys`, `os` em Python; `fmt`, `http` em Go; `std` em Rust). | Critério citando módulo padrão de Python/Go não acusa referência obsoleta (`stale_reference`). |
| Checagem de paleta de design tokens (`off_palette`) | `src/loompa/spec_rules.py:275-294` | Obriga que cores mencionadas pertençam a `tokens.json`. Se o produto for uma CLI ou API, ou usar Tailwind, falha ou gera ruído. | SF-008 | `[PRESO A PRODUTO/STACK]` | Executar `off_palette` apenas quando a fábrica possuir `tokens.json` e a história tocar em interface visual. | Histórias de backend e CLI passam sem validar paleta visual. |
| Prompt de sistema com menções diretas à Tamagotchi | `src/loompa/spec_rules.py:25-30, 40-42, 55-57` | O texto de regras injetado no modelo cita casos específicos: `tamagotchi SB-003 ('tama-retro-v2')`, `SF-016 ('ADR 0008')`, `SB-006`, `SF-014`. | Fase 20 | `[PRESO A PRODUTO/STACK]` | Remover todos os exemplos de produtos e manter apenas o princípio da regra de engenharia. | Bancada de prompts com zero menções a projetos anteriores. |

---

### 1.3 Revisão da Spec (Product Owner review, spec_rules, No Invention Gate)

O Product Owner atua como portão de entrada para garantir que a spec não invente escopo além do pedido do Founder.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Portão de código prévio à revisão (`spec_problems`) | `src/loompa/engine/graph.py:1222, 1312` | Executa `spec_problems` antes de chamar o modelo; problemas são devolvidos em inglês com termos de template. | ADR-0026 | `[GENÉRICO]` | Manter o portão em código; corrigir as funções subjacentes de idioma e manifestos do `spec_rules.py`. | Falso positivo no portão prévio reduzido a zero em fábricas não-Python/Node. |
| Regra de tamanho "uma história = poucas horas de um engenheiro" | `src/loompa/spec_rules.py:32-35` | Critério estático e qualitativo, sem distinção de complexidade `SIMPLE` vs `COMPLEX`. | ADR-0056 | `[CALIBRADO]` | Calibrar o teto de critérios aceitáveis por complexidade da história (ex: SIMPLE até 4, STANDARD até 8, COMPLEX até 12). | Histórias simples não recebem specs infladas. |

---

### 1.4 Conformidade (Compliance, LGPD/GDPR, dados pessoais)

Revisa histórias com o marcador `personal` para assegurar bases legais, consentimento e retenção de dados pessoais.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Prompt com menção a contadores locais | `src/loompa/agents/compliance.py:37-38` | Cita expressamente caso da Tamagotchi onde contadores anônimos locais geraram 6 critérios inúteis de LGPD. | SP-022 | `[CALIBRADO]` | Descrever o princípio técnico: dados estritamente locais e anônimos não requerem base legal de retenção. | Avaliação sem alucinações sobre regras de jogos locais. |
| Foco restrito a LGPD e GDPR | `src/loompa/agents/compliance.py:30-32` | Supõe jurisdições fixas Brasil (LGPD) e Europa (GDPR). | ADR-0055 | `[CALIBRADO]` | Parametrizar a jurisdição regulatória com base nos documentos de compliance da empresa (`.loompa/company/`). | Conformidade adaptada para produtos focados nos EUA (CCPA/HIPAA) ou locais específicos. |

---

### 1.5 Design (Designer, UX, Figma, referências, tokens de marca)

O UX desenha propostas de telas e estados estáticos em HTML/CSS para aprovação prévia do Founder.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Redesenho de página inteira por tela (`SCREENS_SYSTEM`) | `src/loompa/agents/ux.py:136-140` | O UX devolve até 24 páginas HTML completas numa única resposta (telas × estados). Em páginas de 60k caracteres, estoura qualquer orçamento de saída. | SF-060 | `[PRESO A PRODUTO/STACK]` | **Item U1:** O UX devolve apenas o trecho que muda e o seletor CSS onde ele se insere; o código do Loompa monta a página completa a partir do HTML real. | Saída do UX reduzida de ~60k para <5k caracteres por tela. |
| Injeção mandatória de CSS Variables (`--color-*`) | `src/loompa/agents/ux.py:141-143` | Assume que todo frontend web utiliza tokens CSS nativos através de variáveis `--color-*`. Quebra em frameworks com CSS-in-JS ou utility-first sem CSS vars inline. | Fase 15 | `[PRESO A PRODUTO/STACK]` | Suportar classes utilitárias ou injeção de tokens correspondente ao preset da fábrica (ex: Tailwind theme, CSS vars, design system). | Interface baseada em Tailwind compilada sem violação de tokens. |
| Instruções de Pixel Art, LCD e Canvas | `src/loompa/agents/ux.py:133-135, 170-174, 193-195` | Prompt do UX contém orientações específicas sobre LCD escuro, grids de pixel art, sprites de jogos e tamagotchi. | SF-036, SF-060 | `[PRESO A PRODUTO/STACK]` | Mover instruções de estilos visuais especializados para referências de design da fábrica (`.loompa/design/references/`), mantendo o prompt base neutro. | Prompt do UX limpo de qualquer menção a jogos ou canvas. |
| Limite estático de telas (`MAX_SCREENS = 6`) | `src/loompa/agents/ux.py:53` | Teto absoluto de 6 telas. | ADR-0039 | `[CALIBRADO]` | Manter teto como guarda-corpo absoluto, mas orçar chamadas de tela individualmente (uma chamada por tela). | Zero chamadas cortadas por estouro de token de contexto. |

---

### 1.6 Revisão do Design (Design Gate, `design_gate.py`, compare, axe, render)

Compara a tela construída pelo Worker contra o HTML aprovado pelo Founder antes da liberação.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Fotografia restrita à rota raiz (`route: "/"`) | `src/loompa/engine/design_gate.py:480` | Supõe que o produto é monopágina e toda tela vive em `"/"`. Páginas em `/settings`, `/dashboard` ou com rotas dinâmicas são ignoradas ou fotografadas no lugar errado. | S-112 | `[PRESO A PRODUTO/STACK]` | **Item U3:** Fotografar as rotas reais declaradas na spec e no manifesto da tela, com suporte a servidor web ativo. | Telas de rotas profundas fotografadas e validadas corretamente. |
| Markup salvo em arquivo único (`CURRENT_MARKUP = "home.html"`) | `src/loompa/design/__init__.py:142` | Assume que o HTML base do produto reside em um único arquivo `home.html` com até 20.000 caracteres. | SF-060 | `[PRESO A PRODUTO/STACK]` | Armazenar o markup atualizado por rota (`<safe_route>.html`) com redução cirúrgica do DOM no navegador. | Produtos multi-rota possuem seus markups individuais versionados. |
| Estado de usuário que retorna fixo (`_returning_pictures`) | `src/loompa/engine/design_gate.py:545-569` | Simulação de usuário com dados salvos hardcoded para o cenário do ovo/pet da tamagotchi (`RETURNING_SCREEN`, `RETURNING_SETUP`). | SF-060 | `[PRESO A PRODUTO/STACK]` | O estado de uso deve ser derivado de fixtures do contrato de execução (`loompa.run.yaml`) ou seed de teste do produto. | Autenticação e dados de exemplo alimentados de forma genérica. |
| Ausência de desconto de defeitos preexistentes da base | `src/loompa/engine/design_gate.py:600-650` | Toda reprovação de acessibilidade (axe-core) ou contraste barra a história, mesmo se o problema já existia na versão principal antes da entrega. | SF-014 | `[CALIBRADO]` | **Item U2:** Descontar os apontamentos da página base; apenas novos defeitos introduzidos pela história bloqueiam o portão. | Falsos positivos por problemas herdados caem a zero. |
| Limiar estático de pixels alterados (`SAME_PAGE = 0.002`) | `src/loompa/design/check.py:53` | 0,2% dos pixels alterados define se duas páginas são idênticas. | Fase 15 | `[CALIBRADO]` | Tornar o limiar ajustável via configuração (`design.same_page_threshold`) com fallback em 0.002. | Telas com renderizadores de fontes variáveis não sofrem falso positivo. |

---

### 1.7 Plano (Architect, tasks, dependency, traceability)

O Arquiteto quebra a especificação em um plano de tarefas executáveis, definindo rastreabilidade critério-tarefa e cerca de arquivos.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Regex de rastreabilidade (`_TRACE_LINE`) | `src/loompa/plan_check.py:37`, `src/loompa/agents/worker.py:312` | Lê exclusivamente a string literal `Critério N →` ou `Criterio N →`. Se o Arquiteto responder em inglês (`Criterion N →`), a checagem falha ou apaga a rastreabilidade. | ADR-0026 | `[PRESO A IDIOMA]` | Mapear rastreabilidade como campo estruturado no JSON do plano (`{"criterion_id": N, "tests": [...]}`) ou regex multilíngue permissiva. | Planos gerados em inglês, espanhol ou português validados com a mesma precisão. |
| Tarefa de reprodução hardcoded em pt-BR | `src/loompa/agents/architect.py:335` | Texto literal injetado: `"Escrever um teste automatizado que reproduz o bug e falha no código atual (só arquivos de teste)"`. | S-106 | `[PRESO A IDIOMA]` | Localizar a tarefa injetada com base no idioma da fábrica. | Tarefa de reprodução em inglês gerada para fábricas em inglês. |
| Heurística de fixtures de teste (`_HELPER_PATH`) | `src/loompa/agents/architect.py:602` | Busca diretórios `helpers/`, `apoio/`, `support/`, `fixtures/` e o arquivo específico `conftest.py` (exclusivo do pytest). | SB-001 | `[PRESO A PRODUTO/STACK]` | Identificar arquivos de configuração de testes a partir do scanner da stack (`setupFiles` do Jest/Vitest, `*_test.go`, test helpers de Rust/Go). | Testes em Go ou Rust não acusam erro ao criar helpers de teste. |
| Stopwords em português para similaridade de lições | `src/loompa/agents/architect.py:924-929` | Lista fixa de stopwords pt-BR para cálculo de similaridade de Jaccard entre lições da constituição. | ADR-0036 | `[PRESO A IDIOMA]` | Carregar stopwords de acordo com o idioma da fábrica. | Similaridade de lições em inglês ou espanhol calculada sem viés de palavras comuns. |
| Limites estáticos do plano (`MAX_TASKS = 6`, `MAX_FILES = 8`) | `src/loompa/plan_check.py:41-42` | Teto absoluto de 6 tarefas e 8 arquivos para considerar um plano STANDARD vs COMPLEX. | ADR-0026 | `[CALIBRADO]` | Manter como limiares de sinalização com tolerância relativa com base no histórico de complexidade da fábrica. | Histórias de refatoração ou monorepo não sofrem escalada indevida. |

---

### 1.8 Revisão do Plano (Product Owner, plan_check, C7 test budget gate)

Portão de código que valida rastreabilidade, cerca de arquivos e orçamento de testes antes de autorizar o desenvolvimento.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Vocabulário de diff e ausência de dependência (`_STAYS`, `_NO_DEPENDENCY`, `_ABOUT_SUITE`) | `src/loompa/plan_check.py:86-106` | Regexes em pt-BR e inglês com dezenas de variantes verbais (`inalterado`, `intacto`, `byte a byte`, `deixa de existir`, `suíte verde`). | S-103, SF-008 | `[PRESO A IDIOMA]` | Estruturar critérios de infraestrutura e diff através de tags ou marcadores específicos, evitando leitura de prosa livre. | Planos com asserções em espanhol ou outras línguas aprovados sem retrabalho. |
| Teto estático de testes no plano (`TEST_TRIM_RATIO = 6`, `TEST_TRIM_ABSOLUTE = 800`) | `src/loompa/plan_check.py:201-232`, `src/loompa/hygiene.py:605-609` | Proporção máxima de 6x linhas de teste por linha de produto e teto absoluto de 800 linhas novas de teste. | SB-009, C7 | `[CALIBRADO]` | Permitir calibração por tipo de produto (ex: bibliotecas matemáticas/criptográficas justificam ratios maiores de teste; CLI/UI menos). | Fábrica de biblioteca consegue aprovar suíte abrangente sem falso bloqueio. |
| Regexes de parsing de orçamento de linhas | `src/loompa/plan_check.py:205-210` | Regex procurando expressões como `produto: ~50 linhas`, `testes: ~200 linhas`. | C7 | `[PRESO A IDIOMA]` | Exigir bloco de metadados em JSON ou YAML no plano para o orçamento de testes. | Parsing do orçamento imune a variações de prosa do modelo. |

---

### 1.9 Preflight (Preflight, worktree, baseline, product env, callers)

Mede impactos cruzados no código e dependências antes do primeiro commit do Worker.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Reconhecimento de definições em código (`_DEF`) | `src/loompa/callers.py:24-28` | Regex reconhecendo declarações em Python, JS, TS, Go, Rust, Java, Ruby. Deixa de fora C, C++, C#, Kotlin, Swift, PHP, Elixir, Shell, SQL. | S-047 (contas) | `[PRESO A PRODUTO/STACK]` | Adicionar padrões de declaração para linguagens adicionais suportadas pelo `scanner.py`. | Preflight identifica chamadores em projetos C#, PHP ou Kotlin. |
| Dicionário de nomes genéricos (`STOP`) | `src/loompa/callers.py:33-38` | Lista de palavras reservadas e comuns baseadas em Python/JS (`self`, `cls`, `args`, `kwargs`, `props`, `children`). | S-047 | `[PRESO A IDIOMA]` | Expandir lista de exclusão com termos idiomáticos de outras linguagens. | Busca lexical em Go ou Rust não polui relatório com palavras comuns da linguagem. |
| Alerta de alteração na base remota (`_ORIGIN_TOLD`) | `src/loompa/engine/graph.py:2240-2248` | Notificação enviada em português avisando que a `origin` andou. | Fase 27 (27.3.1) | `[PRESO A IDIOMA]` | Localizar a mensagem enviada à Caixa de Entrada. | Founder anglófono informado em inglês. |

---

### 1.10 Dev / Worker (Worker, OpenCode Worker, toolbox, editing, fence, test loops)

O Worker implementa as tarefas do plano em um ciclo TDD, guiado pelo contrato de execução e pelas ferramentas ACI.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Detecção de caminhos de teste (`_TEST_FILE`, `_IN_TESTS`) | `src/loompa/agents/worker.py:405`, `src/loompa/aci/tools.py:31` | Supõe que testes residem em pastas `tests/`, `spec/`, `__tests__` com sufixos `.test.js`, `test_*.py`. Em Go (`*_test.go`) ou Rust (`tests/*.rs` ou unit tests em `src/`), a cerca de teste falha. | SB-003 | `[PRESO A PRODUTO/STACK]` | Detectar caminhos de teste via heurística configurada pela stack ativa no `scanner.py`. | Worker em Go cria `arquivo_test.go` na mesma pasta do código sem violar a cerca de testes. |
| Erros de teste quebrado (`_BROKEN_TEST`) | `src/loompa/agents/worker.py:306` | Procura exclusivamente exceções de Python: `ImportError`, `ModuleNotFoundError`, `SyntaxError`, `NameError`, `fixture '`. | SP-013 | `[PRESO A PRODUTO/STACK]` | Generalizar assinaturas de erro de compilação e importação para Node, Go, Rust, etc. | Falha de compilação em TypeScript ou Go classificada corretamente como teste quebrado. |
| Compactadores de log ACI (`summarize_lint`, `summarize_typecheck`) | `src/loompa/aci/filters.py:357-405` | Suporta cirurgicamente apenas ruff, eslint, mypy, tsc. Linters de outras linguagens (`golangci-lint`, `clippy`, `rubocop`) caem no fallback bruto ou perdem formatação. | SWE-agent | `[PRESO A PRODUTO/STACK]` | Criar parsers genéricos baseados no padrão UNIX `<arquivo>:<linha>:<coluna>: <mensagem>` e adaptadores por ferramenta. | Erros de `clippy` ou `golangci-lint` compactados cirurgicamente para poupar tokens de contexto. |
| Timeouts e limites de execução (`SUITE_MAX_S = 900`, `SLOW_SUITE_MS = 30_000`) | `src/loompa/aci/tools.py:70-74, 1003` | Constantes fixas para suítes lentas e timeouts de comandos. | SF-008 | `[CALIBRADO]` | Adaptar os timeouts com base no tempo de execução medido na linha de base (`baseline.py`). | Suíte naturalmente rápida (ex: Go/Rust <2s) alerta lentidão já aos 5s. |
| Limite de reescrita total de arquivos (`REWRITE_MIN_LINES = 150`, `SHRINK_MIN_LINES = 100`) | `src/loompa/aci/tools.py:109, 129` | Limites fixos de linhas para alertar sobre reescrita desnecessária ou encolhimento de arquivos. | S-106 | `[CALIBRADO]` | Manter como boas práticas com tolerância para arquivos de configuração e esquemas pequenos. | Operações de substituição cirúrgicas incentivadas em qualquer linguagem. |

---

### 1.11 Teste / Inspector (Inspector, resolve, test runner, smoke, mutation, hygiene, duplication)

O Inspector julga a entrega contra os critérios de aceitação da spec e roda checagens automatizadas de qualidade.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Prompt do Juiz com exemplos da Tamagotchi | `src/loompa/agents/inspector.py:115` | Prompt `JUDGE_SYSTEM` cita: `"excluir_da_publicacao foi adicionado a um arquivo que nada lê... (tamagotchi SF-016)"`. | SF-016 | `[PRESO A PRODUTO/STACK]` | Remover menções a casos antigos e descrever o princípio: "configurações adicionadas a arquivos que nenhuma ferramenta lê são achados médios de arquitetura". | Prompt do Inspector estritamente agnóstico. |
| Verificação de fumaça focada em Canvas e DOM (`PAGE_PROBE`) | `src/loompa/smoke.py:58-77, 481` | Injeta script no navegador avaliando cores de `<canvas>`, sprites cortados nas bordas do canvas e casca em formato de ovo. | S-048, S-054, SX-004 | `[PRESO A PRODUTO/STACK]` | Separar o probe de fumaça padrão (erros JS, resposta 200, quebra de layout) de verificações customizadas de canvas/jogos via plugins. | Aplicações web tradicionais (painéis, dashboards) avaliadas sem ruído de canvas. |
| Limpeza de lixo de execução (`_RUN_JUNK`, `ROOT_CONFIG`) | `src/loompa/hygiene.py:55-80` | Apenas lixos conhecidos de Python e Node (`__pycache__`, `.pytest_cache`, `.ruff_cache`, `.mypy_cache`, `node_modules`, `tsconfig.json`). | SP-021 | `[PRESO A PRODUTO/STACK]` | Incorporar artefatos de build comuns de Go (`bin/`), Rust (`target/`), Java (`.gradle/`, `build/`). | Auditoria de higiene não deixa passar sobras de compilação em outras stacks. |
| Assinaturas de depuradores proibidos (`_DEBUGGER_PY`, `_DEBUGGER_JS`) | `src/loompa/hygiene.py:104-105` | Detecta apenas `breakpoint()`, `pdb` e `debugger;`. | ADR-0030 | `[PRESO A PRODUTO/STACK]` | Adicionar assinaturas de depuração comuns de Go (`runtime.Breakpoint()`), C/Rust (`dbg!()`), Ruby (`binding.pry`), etc. | Código entregue limpo de depuradores em qualquer stack. |
| Reconhecimento de funções de teste (`_TEST_DEF`) | `src/loompa/hygiene.py:482` | Regex reconhecendo apenas `def test_*` (Python) e `test(` ou `it(` (JS/TS). | ADR-0030 | `[PRESO A PRODUTO/STACK]` | Suportar convenções de teste universais (`func Test*` em Go, `#[test]` em Rust, `@Test` em Java). | Razão de código de teste calculada com precisão em Go e Rust. |
| Limite de itens em lista fechada (`CLOSED_LIST_MIN = 4`) | `src/loompa/hygiene.py:636` | Considera anti-padrão testar 4 ou mais valores literais em sequência (considerado inventário de dados). | SB-003 | `[CALIBRADO]` | Calibrar relativo ao domínio da história (ex: testes de enum/status ou migrações justificam listas completas). | Redução de falsos apontamentos do Inspector em testes de mapeamento de domínio. |

---

### 1.12 Revisão da Entrega (Revision agent, delivery report, story loops, diff review)

Prepara o parecer executivo para o Founder, consolidando testes, diffs e comparativos visuais.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Rótulos de parecer em pt-BR (`VERDICT_PT`) | `src/loompa/delivery_report.py:25-29` | Textos fixos: `"Aprovar a entrega"`, `"Ver antes de aprovar"`, `"Não aprovar como está"`. | Fase 20 | `[PRESO A IDIOMA]` | Mapear rótulos a partir do dicionário de localização da fábrica. | Relatório de entrega apresentado no idioma configurado. |
| Nota de telas aprovadas não alcançadas (`SETUP_NOTE`) | `src/loompa/delivery_report.py:22` | Texto fixo em inglês `"the approved state was not reached"`. | SP-031 | `[GENÉRICO]` | Manter como nota técnica estruturada, traduzida apenas na renderização do painel executivo. | Clareza para o Founder sobre o motivo do alerta. |
| Rodadas máximas de correção (`ROUNDS = 2`, `ITERATIONS = 4`) | `src/loompa/agents/revision.py:30, 38` | Constantes para correções dentro da conversa antes de reiniciar. | ADR-0037 | `[CALIBRADO]` | Manter como proteção contra loops infinitos de retrabalho na entrega. | Estabilidade comprovada em múltiplas histórias. |

---

### 1.13 Entrega e Merge (Deployer, merge queue, git policies, worktrees, publishing, platforms)

Executa o merge seguro na branch principal, atualiza a documentação técnica e publica quando aplicável.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Nota de screenshots de entrega (`SHOTS_NOTE`) | `src/loompa/agents/deployer.py:111` | Texto fixo: `"As imagens abaixo mostram a página como ela abriu no computador e num celular."` | SF-027 | `[PRESO A IDIOMA]` e `[PRESO A PRODUTO/STACK]` | Omitir a nota em produtos sem tela (`interface: none`) e localizar o texto quando houver telas. | Entrega de API ou CLI não cita "páginas em computador ou celular". |
| Adaptadores de publicação limitados | `src/loompa/platforms/` | Suporta adaptadores apenas para Firebase e Cloudflare (Pages/Workers). | Fase 18, Fase 27 | `[PRESO A PRODUTO/STACK]` | Utilizar scripts genéricos do contrato de execução (`deploy:` no `loompa.run.yaml`) para plataformas não cobertas por adaptadores nativos. | Publicação via Docker, Vercel ou script personalizado sem alterar o core do Loompa. |
| Limite de caracteres de diff para diagnóstico (`MAX_CONFLICT_CHARS = 6000`) | `src/loompa/agents/worker.py:167` | Trunca conflitos de merge maiores que 6.000 caracteres. | ADR-0027 | `[CALIBRADO]` | Exibir blocos de conflito por arquivo com contexto cirúrgico em vez de corte cego por tamanho. | Conflitos em arquivos extensos resolvidos sem perda de contexto. |

---

### 1.14 Fechamento, Kaizen e Wonka (Sprint report, Kaizen, Wonka, factory health, review)

Gera o relatório do sprint, analisa causas raízes de bloqueios e audita o comportamento da fábrica.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Validador de afirmações de metas do sprint (`_GOAL_CLAIM`, `_NEGATION`) | `src/loompa/sprint_report.py:1224-1236` | Regexes em português para conferir se o modelo alegou falsamente cumprimento de metas (`nenhum`, `não houve`, etc.). | SP-001 | `[PRESO A IDIOMA]` | Validar cumprimento de metas por comparação de dados estruturados (cards entregues vs previstos) em código. | Relatório de sprint honesto em qualquer idioma. |
| Janela de agregação pós-sprint (`CLOSE_TAIL_MIN = 15`) | `src/loompa/sprint_report.py:90` | Agrega cards de Kaizen criados até 15 min após o fechamento. | SP-020 | `[CALIBRADO]` | Manter como janela razoável para processamento assíncrono. | Relatório consolidado sem perda de registros. |
| Instruções do Wonka com terminologia Loompa interna | `src/loompa/agents/wonka.py:27-62` | Prompt do revisor da fábrica amarrado à arquitetura de papéis do Loompa (Master, Architect, Worker). | ADR-0074 | `[GENÉRICO]` | Correto, pois o Wonka é o auditor interno do próprio motor do Loompa, e não do produto do Founder. | Diagnósticos de fábrica consistentes e precisos. |

---

## 2. Inventário dos Transversais

### 2.1 Roteador e Catálogo de Modelos (`llm/*`)

Gerencia provedores, cache de prompt, limites de contexto, tiers e benchmarking híbrido de modelos.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Médias a priori de tokens por cluster (`DEFAULT_TOKENS`) | `src/loompa/llm/task_cost.py:42` | Tokens médios por chamada: `engineering: 31_600`, `strategy: 18_800`, `routine: 7_600`. | SP-030 | `[CALIBRADO]` | Utilizar como priors Bayesianos que se ajustam progressivamente com as médias medidas da própria fábrica (`task_cost.py:K_CALLS`). | Estimativas de custo convergindo para o perfil real da nova fábrica. |
| Chamadas médias por tarefa entregue (`DEFAULT_CALLS_PER_TASK = 22.2`) | `src/loompa/llm/task_cost.py:43` | Medido exatamente sobre 20.150 chamadas do Worker em 906 tarefas da Tamagotchi. | SP-039 | `[CALIBRADO]` | Inicializar com a constante do hub e atualizar dinamicamente pela média móvel das últimas N tarefas da fábrica ativa. | Cálculo do custo por tarefa ajustado a projetos com ciclos de dev mais curtos ou mais longos. |
| Fallback de esforço de raciocínio | `src/loompa/llm/catalog.py:37` | Lista fixa de esforços permitidos (`minimal`, `low`). | C11 | `[CALIBRADO]` | Validar o suporte de esforço de raciocínio contra as capacidades declaradas pelo models.dev de cada provedor. | Zero erros HTTP 400 por envio de parâmetro de raciocínio não suportado. |

---

### 2.2 Custos e Orçamento (`finance/*`)

Monitora limites de gastos por história e semanais, prevenindo desperdícios descontrolados.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Amostra de histórico para previsão (`WINDOW = 30`, `MIN_STORIES = 10`) | `src/loompa/finance/story_cap.py:41-42` | Janela móvel de 30 histórias e mínimo de 10 entregas semelhantes antes de usar o percentil 90. | SP-029 | `[CALIBRADO]` | Em fábricas novas (< 10 histórias), utilizar priors calibrados do hub indexados por complexidade, com fallback configurável. | Fábrica greenfield não trava histórias prematuramente nem permite gastos ilimitados. |
| Teto fixo padrão de fallback | `src/loompa/finance/story_cap.py:16` | Fallback de US$ 1.00 por história quando não há histórico suficiente. | SP-029 | `[CALIBRADO]` | Tornar o teto inicial explicitamente perguntado na abertura da fábrica (conforme implementado na Fase 27.3.12). | Orçamento ajustado à expectativa inicial do Founder. |
| Alerta de tokens de ferramenta (`TOOL_TOKENS_WORTH_A_NOTE = 20_000`) | `src/loompa/finance/tracker.py:164` | Emite nota no log quando o retorno de uma tool ultrapassa 20k tokens. | SP-035 | `[CALIBRADO]` | Manter como sinal de higiene de contexto contra saídas gigantes de comandos de terminal. | Contexto protegido de poluição acidental. |

---

### 2.3 Textos ao Founder e Comunicação (`comms/executive.py`, `conversations.py`)

Garante que toda mensagem entregue ao Founder seja executiva, em linguagem de negócios e desprovida de jargão técnico.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Substituição de jargões por termos em português (`_JARGON`, `TECH_WORDS`) | `src/loompa/comms/executive.py:302-350` | Traduz termos técnicos exclusivamente para expressões em pt-BR (ex: `branch` → `ramo de trabalho`, `worktree` → `espaço de trabalho`, `PR` → `pedido de revisão`). | ADR-0036 | `[PRESO A IDIOMA]` | Modularizar o dicionário de sanitização executiva por idioma da fábrica (`comms/languages/<lang>.py`). | Mensagens para Founder anglófono usam termos executivos em inglês, sem misturar português. |
| Normalização de gênero do Founder | `src/loompa/comms/executive.py:320-327` | Força substituição de "à fundadora" por "ao fundador". | SP-039 (achado 262) | `[CALIBRADO]` | Respeitar a preferência configurada na abertura da fábrica (`founder.title` / pronome). | Tratamento personalizado e correto ao Founder. |
| Reescriba de títulos genéricos com ID da história (`_STORY_TITLES`) | `src/loompa/comms/executive.py:663-678` | 11 regexes estáticas em português para reescrever títulos (`"Entrega pronta para revisão"` → `"{sid} pronta para revisão"`). | SP-028 | `[PRESO A IDIOMA]` | Mapear chaves semânticas de notificação e montar o título por interpolação de template. | Títulos concisos e corretos em qualquer idioma. |
| Limite estático de títulos (`TITLE_MAX = 60`) | `src/loompa/comms/executive.py:36` | Teto absoluto de 60 caracteres no cabeçalho da Caixa de Entrada. | SP-023 | `[GENÉRICO]` | Manter o teto para garantir legibilidade limpa na interface visual do painel. | Títulos não quebram layout do painel. |

---

### 2.4 Agendador e Ciclo de Vida (`engine/*`, `lifecycle.py`)

Controla o loop de execução da linha de produção, máquinas de estado, pausas e bloqueios.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Detecção de suspensão da máquina (`SLEPT_S = 60.0`, `SLEEP_NOTE_S = 300.0`) | `src/loompa/engine/scheduler.py:86-89` | Detecta se o computador dormiu por mais de 5 minutos e registra nota explicativa no painel. | SP-011 | `[GENÉRICO]` | Manter a detecção baseada em relógio monotônico; assegurar que a mensagem enviada seja localizada. | Falsa percepção de lentidão da fábrica eliminada ao acordar o computador. |
| Contrato de Execução Monolítico (`CONTRACT = "loompa.run.yaml"`) | `src/loompa/run_contract.py:43-45` | Reconhece apenas `interface: web` ou `interface: none`. | ADR-0048 | `[PRESO A PRODUTO/STACK]` | **Item 28.3:** Expandir interfaces reconhecidas para `api`, `cli`, `library`, `docs` e suportar rotas de teste/healthcheck customizadas. | Fábrica de CLI ou API executa verificações de smoke adequadas ao seu tipo. |

---

### 2.5 Memória e Contexto (`memory/*`, `vault.py`)

Gerencia o armazenamento vetorial e recuperação híbrida (BM25 + vetores) de lições, decisões e constituição.

| Componente / Regra / Limite | Arquivo e Linha | O que supõe | Origem | Classe | Correção Proposta | Medida que Prova |
|---|---|---|---|---|---|---|
| Stopwords em português para busca BM25 (`_STOPWORDS`) | `src/loompa/memory/store.py:55-85` | Mais de 50 stopwords fixas em português no tokenizer de recuperação de memória. | SP-021 | `[PRESO A IDIOMA]` | Carregar stopwords específicas para o idioma predominante dos documentos da fábrica ou usar tokenizador multilíngue padrão. | Consultas de memória em inglês retornam os ADRs e lições corretas no topo do ranking RRF. |
| Limites de fusão de ranking (`RRF_K = 60`, `MAX_PER_DOC = 2`, `CANDIDATES = 50`) | `src/loompa/memory/store.py:51-53` | Parâmetros de fusão Reciprocal Rank Fusion calibrados na bancada de recuperação. | Fase 13 | `[GENÉRICO]` | Manter como boas práticas padrão da literatura de Information Retrieval (IR). | Alta precisão de recuperação sem saturação de contexto. |

---

## 3. Matriz Global de Risco e Lista Priorizada de Correções

### 3.1 Fórmula de Priorização do Risco

O custo de cada deficiência na esteira é calculado pelo impacto ponderado pela probabilidade de ocorrência em uma fábrica nova:

$$\text{Risco Global} = \text{Custo do Defeito} \times \text{Probabilidade de Ocorrência}$$

Onde:
* **Custo do Defeito:** Mensurado em termos de desperdício financeiro (custo de modelo de chamadas redundantes), tempo de espera (minutos/horas travados), retrabalho em rodadas extras de revisão e interrupções desnecessárias do Founder na Caixa de Entrada.
* **Probabilidade:** Chance de o problema se manifestar imediatamente ao abrir um produto real com stack, arquitetura ou idioma diferentes da Tamagotchi (0.0 a 1.0).

---

### 3.2 Tabela Priorizada de Defeitos

| Prioridade | Área / Item | Descrição do Gargalo | Custo do Defeito (Dinheiro / Tempo / Atrito) | Chance em Fábrica Nova | Risco Ponderado | Fase de Correção |
|---|---|---|---|---|---|---|
| **1** | **UX / Portão de Design (U1)** | Redesenho monolítico da página inteira (até 24 páginas de 60k chars por resposta), causando corte no teto de saída e loops repetidos. | **Extremo:** US$ 2 a 5 por história, 40-85 min de modelo, 3+ rodadas extras, perda de elementos não relacionados (SF-060). | **95%** (qualquer web app real com páginas ricas) | **9.5 / 10** | **Fase 28.1** |
| **2** | **UX / Rotas e Markup (U3)** | Fotografia restrita à rota raiz `"/"` e estado preso a `home.html`, ignorando páginas com login, settings, checkout ou rotas profundas. | **Crítico:** Portão de design compara tela errada ou quebra; bloqueio da entrega; necessidade de intervenção do Founder. | **90%** (qualquer site com mais de uma rota) | **8.5 / 10** | **Fase 28.1** |
| **3** | **Portão de Design / Base (U2)** | Falta de desconto dos defeitos visuais/acessibilidade já existentes na base principal, reprovando histórias por problemas antigos. | **Alto:** Reprovações falsas no design gate; frustração do Worker tentando consertar layout herdado; US$ 0.50-1.00 por história. | **85%** (projetos brownfield existentes) | **7.5 / 10** | **Fase 28.1** |
| **4** | **Rastreabilidade / Idioma** | Regex `_TRACE_LINE` (`Critério N →`) falha silenciosamente se o modelo responder em inglês (`Criterion N ->`), desligando a checagem. | **Alto:** Planos sem teste passam em silêncio ou são rejeitados falsamente; retrabalho de re-planejamento. | **80%** (fábricas com prompts em inglês) | **7.0 / 10** | **Fase 28.2** |
| **5** | **Contrato / Tipos de Produto** | `run_contract.py` restrito a `web` e `none`; ausência de suporte nativo e smoke adequado para API, CLI, biblioteca e monorepos. | **Crítico:** Smoke test falha ou tenta abrir browser em binários de CLI/API; etapas críticas puladas ou travadas. | **75%** (backends, microsserviços, CLIs) | **7.0 / 10** | **Fase 28.3** |
| **6** | **ACI / Parsers de Teste** | `filters.py` só compacta pytest/jest/vitest/ruff/eslint/mypy/tsc. Stacks em Go, Rust, Java, C# mandam logs crus de 4000 linhas. | **Alto:** Estouro da janela de contexto, perda do cache do prompt, incapacidade do Worker de identificar falhas. | **70%** (qualquer produto fora de JS/Python) | **6.5 / 10** | **Fase 28.3 / 28.4** |
| **7** | **Limites de Teste Rígidos** | Teto estático C7 (6x ratio e 800 linhas absolutas) e `CLOSED_LIST_MIN = 4` gerando falsos positivos em refatores e bibliotecas. | **Médio:** Histórias válidas bloqueadas no portão do plano; exige autorização manual do Founder para prosseguir. | **65%** (projetos com cobertura densa) | **5.5 / 10** | **Fase 28.4** |
| **8** | **Prompts Contaminados** | Prompts do Arquiteto, UX, Juiz e Compliance citando casos da Tamagotchi (pixels, ovos, LCD, SF-016), induzindo alucinações. | **Médio:** Modelos geram código ou asserções desnecessárias; ruído cognitivo nos agentes. | **75%** (universal) | **5.0 / 10** | **Fase 28.5** |
| **9** | **Comunicação / Jargão pt-BR** | Sanitizador executivo traduz termos exclusivamente para português, gerando texto misturado se a fábrica for em inglês ou espanhol. | **Baixo:** Ruído de experiência para o Founder; títulos de notificações desformatados. | **50%** (Founders que operam em outros idiomas) | **3.5 / 10** | **Fase 28.2** |
| **10** | **Memória / Stopwords pt-BR** | Recuperação híbrida BM25 poluída por stopwords estáticas em português, prejudicando busca de documentos técnicos em inglês. | **Baixo:** Degradação sutil da precisão de recuperação de lições e precedentes relevantes. | **50%** (repositórios documentados em inglês) | **3.0 / 10** | **Fase 28.2** |

---

## 4. Reordenação e Detalhamento das Próximas Subfases (28.1 a 28.6)

Com base no inventário analítico, o plano de execução da Fase 28 é estruturado na seguinte ordem de dependências e impacto:

```mermaid
flowchart TD
    F28_0["28.0 Inventário da Esteira (Concluído)"] --> F28_1["28.1 Reformulação do UX e Portão de Design"]
    F28_1 --> F28_2["28.2 Independência de Idioma Estruturada"]
    F28_2 --> F28_3["28.3 Suporte Nativo a Múltiplos Tipos de Produto"]
    F28_3 --> F28_4["28.4 Relativização e Calibração Dinâmica de Limites"]
    F28_4 --> F28_5["28.5 Limpeza e Neutralização dos Prompts"]
    F28_5 --> F28_6["28.6 Validação Cruzada em Fábricas de Prova"]
```

### 4.1 Fase 28.1 — UX e Portão de Design (O Maior Custo Medido)
* **Meta:** Eliminar o maior ralo de custo e tempo da esteira.
* **Ordem interna:**
  1. **U2 (Pequeno):** Descontar do portão de design os defeitos de layout, contraste e acessibilidade já presentes na base da página atual.
  2. **U4 (Pequeno):** Substituição de `asks_for_screens` por campo estruturado ou citação literal do Founder.
  3. **U1 (Estrutural - Requer ADR):** A tela desenhada pelo UX passa a ser um diff/patch (trecho HTML + seletor de inserção) sobre o markup real da página, com uma chamada por tela.
  4. **U3 (Estrutural):** Fotografar as rotas reais indicadas pela história (`route`), injetando estado via fixtures e reduzindo cirurgicamente o DOM no navegador antes do teto de caracteres.
  5. **U5 (Otimização):** Esforço de raciocínio moderado (`minimal`/`low`), roteamento para modelos rápidos e timeout com retomada para chamadas longas.

### 4.2 Fase 28.2 — Regras Presas a Idioma em Toda a Esteira
* **Meta:** Eliminar qualquer dependência de texto livre em português para a lógica de controle da esteira.
* **Ações:**
  * Rastreabilidade critério-tarefa migrada para campo estruturado no JSON do plano (`criterion_id`, `tests`), eliminando a fragilidade da regex `Critério N →`.
  * Validador `spec_rules.py` parametrizado por locale para conectivos, stop words e seções de Markdown.
  * Sanitizador executivo (`comms/executive.py`) com catálogos independentes para pt-BR, en e es.
  * Stopwords de busca na memória (`memory/store.py`) carregadas dinamicamente com base no idioma do repositório.

### 4.3 Fase 28.3 — Tipos de Produto e Stacks Universais
* **Meta:** Tornar a esteira nativamente funcional para qualquer software além de SPAs monopágina.
* **Ações:**
  * Expansão do contrato `loompa.run.yaml` para tipos formais: `interface: web`, `api`, `cli`, `library`, `docs`.
  * Desativação elegante do portão de design, smoke de canvas e comparação de telas para entregáveis de backend/CLI/library.
  * Implementação de verificações de smoke especializadas: chamada de CLI (`--help`, exit code), contrato OpenAPI/endpoint de health para APIs, e exemplos executáveis para bibliotecas.
  * Generalização dos filtros ACI (`filters.py`) para reconhecer saídas padrão de compiladores e suítes de teste (Go, Rust, C#, PHP).

### 4.4 Fase 28.4 — Limites e Limiares Calibrados na Fábrica
* **Meta:** Substituir constantes numéricas estáticas por métricas relativas calculadas a partir da própria fábrica.
* **Ações:**
  * Orçamento de testes C7: proporção ajustada ao tipo de produto (ex: limites maiores para bibliotecas de core logic, menores para CRUD/UI).
  * Regra de lista fechada (`CLOSED_LIST_MIN`): ativada apenas quando os itens não correspondem a definições de modelo/enum da história.
  * Timeouts de suíte derivados da medição inicial realizada no `baseline.py`.
  * Tetos de custo de história calculados por percentis históricos com priors ajustados por tipo de produto.

### 4.5 Fase 28.5 — Prompts Agnósticos e Desintoxicação de Exemplos
* **Meta:** Garantir que nenhum prompt contenha referências a produtos anteriores.
* **Ações:**
  * Varredura completa em `src/loompa/agents/` para extirpar menções a `tamagotchi`, LCD, ovos, `#resumo-volta` e arquivos específicos.
  * Substituição de histórias de advertência por princípios de engenharia de software universais.
  * Validação de regressão na bancada de prompts (`--reproduce`) com tarefas gravadas de múltiplos repositórios.

### 4.6 Fase 28.6 — Fábricas de Prova e Validação Cruzada
* **Meta:** Comprovar a generalização com fatos e métricas reais.
* **Ações:**
  * Validação cruzada obrigatória utilizando as fábricas abertas na Fase 27 (a greenfield React/Node e a brownfield Firebase/Python).
  * Inclusão de bancadas de teste para produtos dos tipos API e CLI.
  * Registro de métricas comparativas: zero falhas de portão por idioma, zero estouros de token no UX, e custos por história dentro do orçamento previsto.

---

## 5. Conclusão e Próximo Passo

O inventário da esteira (28.0) demonstra com clareza a radiografia dos acoplamentos da fase pioneira da Tamagotchi e estabelece o mapa cirúrgico para a universalização do Loompa.

**Próximo passo imediato:** Iniciar a implementação da **Fase 28.1 (UX e Portão de Design)**, começando pelos itens rápidos **U2** (desconto de defeitos da base) e **U4** (telas adicionais apenas por pedido verificável), seguido da preparação da ADR para a reformulação estrutural **U1/U3**.
