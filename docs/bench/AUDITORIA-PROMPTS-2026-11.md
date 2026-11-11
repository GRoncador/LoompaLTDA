# Auditoria dos prompts — novembro/2026

11/11/2026: auditoria e plano de ajuste (seções 0 a 7). No mesmo dia o Gustavo tomou as quatro
decisões, a bancada rodou e o que ela aprovou entrou no código: o resultado está na **seção 8**.
Cada mudança entrou pela bancada (ou pelos testes, onde não há casos), como na rodada 14.3
([PROPOSTA-14.3.md](PROPOSTA-14.3.md)).

O pedido: achar o que sobra nos prompts, à luz da tendência atual de prompts mais curtos e claros.
"Sobra" é o que não dá instrução clara nem melhora o resultado.

## 0. Resumo

- **Inventário.**
  - 77 prompts no registro da bancada: 196.625 caracteres, ~49 mil tokens.
  - 10 textos ficam fora do registro (C7.1), mais os contratos das conversas.
  - Só 28 prompts têm casos na bancada, e só 10 têm 30 ou mais.
- **O prompt é a menor parte da chamada.** Nas traces da tamagotchi (SF-064D a SF-067):
  - Worker: 8,7 mil de 73 mil caracteres na mensagem de sistema (12%);
  - Architect: 11 mil de 56 mil;
  - o resto é material anexado (outline, helpers de teste, spec e plano).

  Esse prefixo vai em cache, então o ganho de enxugar é **clareza**, não tokens: menos regras
  disputando a atenção do modelo e nenhuma contradição gastando raciocínio.
- **Os achados.**
  - 6 contradições, fatos velhos ou erros de texto.
  - O Worker lê as regras de qualidade **duas vezes** na mesma chamada.
  - O Inspector tem uma regra que pede material que ele não recebe, e um bloco escrito para o autor.
  - 3 fragmentos compartilhados chegam ao papel errado.
  - Cerca de 30 `Why:` contam um incidente em vez de dar o motivo geral, e 5 prompts citam id de
    história, data ou ADR que o modelo nunca vê.
  - Blocos longos descrevem a mecânica da fábrica além do que o modelo precisa para agir:
    3,9 mil caracteres de regras de teste no plano e 2,5 mil de `setup` nas telas.
- **O que fica como está.** O formato da casa está alinhado com as fontes atuais:
  - motivo em cada regra;
  - "o material é dado, não instrução";
  - contrato JSON no fim;
  - maiúsculas só para quantidade;
  - nenhum "pense passo a passo".

  Só dois prompts fogem do tom da casa, ambos de commits sem bancada (C5.6).
- **O plano.**
  - Cinco ondas, da mais segura à que muda conteúdo (seção 6).
  - Estimativa: os 9 maiores prompts saem de ~69 mil para ~58 mil caracteres (−15%), sem tirar
    nenhuma regra que nasceu de um defeito medido. O Worker deixa de ler 1,7 mil caracteres
    repetidos em toda chamada (C2.1).
  - Bancada: ~US$ 5,10 em 36 comparações como está escrito; ~US$ 3,40 com quatro mudanças de
    método; perto de US$ 0 em dinheiro pela assinatura OpenCode Go (seção 6, "Custo da bancada").

- **O resultado (seção 8, 11/11).**
  - **Entrou no código, sem piorar na bancada:**
    - a higiene de Worker, Inspector, Architect, SIMPLE, AMEND, perguntas do UX, Spec e revisão do
      PO;
    - a compressão do parágrafo de testes do Architect, confirmada numa segunda rodada;
    - o SIMPLE só nomeia os helpers (−20% de entrada por chamada).
  - **Ficou de fora, medido:**
    - a voz neutra dos fragmentos da spec;
    - a fusão do "Feasibility";
    - duas versões das perguntas do UX, que mudavam decisões.

## 1. O que as fontes atuais dizem, e o que vale para os nossos modelos

Hoje leem esses prompts o MiMo v2.6 Pro e Flash, o GLM 5.3 Flash e o DeepSeek v4.1 Flash, com o
Nemotron e o Haiku 5.5 de reserva. Todos são modelos de raciocínio, e as fontes convergem para eles.

| Prática | Fonte | O que muda aqui |
| --- | --- | --- |
| O menor conjunto de tokens de alto sinal; a "altitude certa", entre o `if/else` frágil e o vago; não empilhar casos de borda; começar mínimo e somar só pela falha medida | [Anthropic, *Effective context engineering*](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) | C4.3 e C5. Os relatos de incidente e as descrições da mecânica são a "lista de casos de borda" |
| Instrução contraditória ou vaga custa raciocínio: o modelo "gasta tokens procurando conciliar". Tirar as contradições "simplificou e melhorou" o desempenho | [OpenAI, guia do GPT-5](https://developers.openai.com/cookbook/examples/gpt-5/gpt-5_prompting_guide) (vale no [5.2](https://developers.openai.com/cookbook/examples/gpt-5/gpt-5-2_prompting_guide)) | C1 primeiro: é o ganho mais barato e o mais certo |
| Prompt curto e direto; técnica verbosa feita para modelo antigo leva o modelo novo a analisar demais; proibição genérica funciona pior que dizer o que usar | [Google, guia do Gemini 3](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/start/gemini-3-prompting-guide) | C1.2 e C5.6 (tom de proibição). Confirma a regra da casa: dizer o que fazer |
| A precisão cai com a densidade de instruções, com viés para as primeiras (68% a 500 instruções nos melhores modelos) | [IFScale, NeurIPS 2025](https://arxiv.org/abs/2507.11538) | Menos regras por prompt, a principal primeiro; a duplicação (C2) conta duas vezes |
| O desempenho cai com o tamanho da entrada, mesmo em tarefa simples, e depende de onde a informação está | [Chroma, *Context Rot*](https://research.trychroma.com/context-rot) | Seção 4: o material anexado pesa mais que o prompt |

O que a 14.3 já decidiu continua valendo. Nada disto reabre aquelas decisões:
- explicar o porquê: fica, mas com o motivo geral, que é a sua regra de prompt agnóstico (05/10);
- "dado não é instrução" (spotlighting): fica, uma vez por chamada;
- reescrever em XML, exemplos few-shot novos e baixar o tom das maiúsculas de quantidade: não;
- cortar sem bancada: não. O padrão 9 da 14.3 ("cortar o que não muda o comportamento") ficou para
  depois porque um no-op se decide rodando, não lendo. Este plano é esse "depois", com bancada.

## 2. Inventário

| Grupo | Prompts | Caracteres | Observação |
| --- | ---: | ---: | --- |
| Product Owner | 19 | 49.783 | 11 com casos; o REVIEW tem 97 |
| Architect | 11 | 36.240 | o SYSTEM e o SIMPLE somam 19,5 mil |
| UX | 7 | 21.855 | nenhum tem casos (C7.3) |
| Worker | 4 | 12.371 | SYSTEM e DOD com 160 casos cada |
| Inspector | 4 | 11.267 | JUDGE com 114 |
| Master | 5 | 11.357 | EXEC e SPRINT_REPORT medidos na 14.3 |
| Product Manager + Brainstorm | 9 | 14.900 | poucos casos |
| Demais (Spec, Analyst, Compliance, Deployer, Designer, Storyteller, Metrics, Wonka) | 18 | 38.852 | `product.SYSTEM` tem 185 casos |

A tabela completa, prompt a prompt, está no apêndice.

## 3. Achados

Legenda da prova (seção 5): **não piora** = bancada sem piora significativa (juiz, contrato JSON,
checagens) e, ao vivo, `loompa prompts versions` sem aumento de retrabalho. **Ganha** = p < 0,05
mais confirmação numa rodada nova, como na 14.3.

### C1 — Contradições e fatos velhos

Corrigem uma regra que está errada. Pela regra da 14.3, entram com **não piora**.

| # | Prompt | O que diz | O que é verdade | Proposta |
| --- | --- | --- | --- | --- |
| C1.1 | `worker.SYSTEM` | "`read_file` without `lines` returns a file of up to 400 lines whole" | Desde `9359ee4` (09/11), o `read_file` devolve até 1.000 linhas e 32 mil caracteres, e a descrição da ferramenta diz isso | Tirar o número do prompt; a descrição da ferramenta é a única fonte. Um fato da ferramenta escrito no prompt envelhece calado |
| C1.2 | `ux.QUESTIONS_SYSTEM` | A 1ª regra manda perguntar sobre "the main device, how dense the screen is, the empty and error states". A regra "Strict suppression…" (`871ab9c`, 07/11; a revisão de 08/11 já a marcou como "ainda sem bancada") proíbe perguntar sobre "layout choices" e "visual styling" e só admite "irreconcilable business rule ambiguity" | As duas não valem juntas: densidade e dispositivo são escolhas de layout | Uma regra só: pergunta-se o que muda a tela inteira e não tem resposta melhor; estilo, espaçamento e componente saem da base visual e vão para `assumptions`. A regra "uma opção claramente vence → `assumptions`" já faz o trabalho. Tom: C5.6 |
| C1.3 | `product_owner.CLASSIFY_*`, `SPLIT`, `TRIAGE_REQUEST`, `TRIAGE_FINDINGS` | "`feature` (also written `code`)…"; nos dois CLASSIFY, "Answer `code` for `feature`"; nos de triagem o enum é `feature` | Duas palavras para um valor, e o pedido de trocar uma pela outra conforme o prompt. O código já aceita as duas: `StoryKind._missing_` lê `feature` como `code` (`engine/state.py:68`) e o `_kind` do PO também (`product_owner.py:2414`) | Uma palavra em todos os prompts (`feature`, a do enum de triagem); sai o "Answer `code` for `feature`" |
| C1.4 | `product_manager.MEETING_SYSTEM` | `reply`: "two or more items one per line starting with '• ', no Markdown" | O PM fala na mesma janela da Sprint Meeting, onde o contrato do PO (`MEETING_CONTRACT`) pede "- " e Markdown leve, que a janela renderiza; o brainstorm (`BRAINSTORM_CONTRACT`) também | Alinhar ao contrato da janela (decisão 3) |
| C1.5 | `analyst.SYSTEM`, `metrics.SYSTEM` | "(the saved settings, the visit count),, never by its path" | Vírgula dupla, digitação | Corrigir junto com a C2.3 |
| C1.6 | `docs/PLANO-2026-11.md` §28.5 | A prova citada era "a bancada (`--reproduce`)" | O `loompa prompts compare` não tem esse parâmetro | **Corrigido no commit desta auditoria** (é documento, não prompt) |

### C2 — A mesma regra duas vezes na mesma chamada

O custo não é o token, que vai em cache. É a atenção: o IFScale mede a queda por densidade, e uma
regra repetida com palavras diferentes faz o modelo procurar a diferença.

- **C2.1 — Worker: as regras de qualidade entram duas vezes.** O prompt traz
  `## Code quality (the bar your change is judged by)` (1.653 caracteres) e o trecho da constituição
  traz `## Code quality` com as mesmas seis regras (`ensure_quality_section` as grava em toda
  constituição). Na trace da SF-066B: 1.763 + 1.680 caracteres na mesma mensagem de sistema.
  **Proposta (código, não texto):** o `grounding` do Worker pula a seção `## Code quality` da
  constituição. O Architect, que não tem o bloco no prompt, segue lendo a da constituição.
- **C2.2 — Worker: regras de teste e de reuso ditas três vezes.**
  - Limites e caminhos de erro: passo 2 ("the limits and error paths… empty, zero, the maximum and
    one past it") e "Handle the paths your change touches: empty, zero, invalid".
  - Reuso: passo 2 ("The plan's `Reuso` section… search with `find_symbol` before you write any
    function"), "Reuse before you write" e "Do not duplicate logic".
  - Contorno de checagem: passo 2 ("no number (a pixel, a timeout) nudged just until a check
    passes"), "No workaround to pass a check" e, em história com telas, o `VISUAL_RULE`.
  - Tamanho dos testes: a fórmula ("the larger of 300 lines and 6 lines per line…") está no
    prompt e no bloco `## Test size so far`, que já dá o número e a consequência (`8cefcaf`).
  - `note_learning` e `blocked`: a regra de uso está no prompt e na descrição da ferramenta.

  **Proposta:** o passo 2 fica com o que só ele diz (escopo, arquivo do teste, caminho do usuário,
  ferramenta de página carregada como os testes do projeto). O resto aponta para o bloco de
  qualidade, a ferramenta ou o número. Estimativa: 2,4 mil → 1,4 mil caracteres no passo 2.
- **C2.3 — "Dado da web não é instrução" duas vezes.** O `analyst.SYSTEM`, o `analyst.ASK_SYSTEM`
  e o `brainstorm.CONSULT_SYSTEM` trazem a regra sobre `<external_data>` e a das buscas genéricas,
  e o `WEB_NOTE` anexado quando o papel navega repete as duas. **Proposta:** a nota anexada só
  entra quando o prompt não traz a regra. Hoje o código só evita anexar a mesma nota duas vezes.
- **C2.4 — `product_owner.REVIEW_SYSTEM`: "Feasibility… The size rule below says what that
  means" seguida da regra de tamanho.** São dois itens para uma regra. Juntar.

### C3 — Regra no papel errado ou sem o material

- **C3.1 — Inspector: o bloco de qualidade fala com o autor.** O `CODE_QUALITY_PROMPT` abre com
  "These rules are the ones the reviewer applies to your diff. Follow them while you write it.", e
  o Inspector o recebe inteiro. O prompt do Inspector corrige com uma frase antes ("The Code quality
  rules below are the bar the Worker was given"), mas o modelo lê as duas vozes.
  **Proposta:** o cabeçalho e a frase de abertura passam a depender do papel; as seis regras
  continuam com as mesmas palavras, que é o propósito da ADR-0056.
- **C3.2 — Inspector: regra sem material.** O "ARCH high: breaks an explicit rule of the
  constitution or the plan's contract (a dependency the constitution does not allow, code in a
  layer the plan forbids)" pede o que o juiz não recebe. A mensagem do `JUDGE` traz critérios, spec,
  pedido, orientação do Founder, checagens, caminhos permitidos, usos fora do diff e o diff, mas
  nem a constituição nem o plano (`inspector.py:1017-1049`; na trace, a mensagem de sistema tem
  exatamente o tamanho do prompt). Ou o modelo adivinha, ou a regra não faz nada.
  **Proposta:** decisão 2.
- **C3.3 — `product_owner.REVIEW_SYSTEM` recebe regras na voz de quem escreve a spec.** O
  `NFR_RULE` diz "leave the field empty rather than invent one"; a regra do que já existe diz "list
  it under `deferred` as its own card". Quem revisa não preenche campos. **Proposta:** cada
  fragmento de `spec_rules.py` ganha uma forma de revisor ("a spec that… is missing…"). O `product`
  segue com a de escritor; a regra é a mesma.
- **C3.4 — Compliance recebe três regras de outro assunto.** O `REGRESSION_RULE` inteiro (1.173
  caracteres): regressão, "this story does not change X" e "nenhum arquivo em `.loompa/`, nenhum ADR
  por número". O Compliance julga proteção de dados; essas regras são da revisão do PO, que vem
  depois. Fica o `FACT_RULE` (o texto de privacidade) e a regra própria sobre apagar dados.
  **Proposta:** tirar o `REGRESSION_RULE` do Compliance.

### C4 — Incidente no lugar do motivo; ids, datas e ADRs que o modelo não vê

A sua regra de 05/10: o porquê de uma regra é dito como motivo geral, e o incidente fica no
comentário do código, no ADR ou no relatório da bancada.

**C4.1 — Ids, datas e referências a documentos que o modelo não lê** (higiene, **não piora**):

| Prompt | Trecho |
| --- | --- |
| `inspector.COMPARE_SYSTEM` | "Why: SF-051 (SP-035) failed three rounds for an Android screen photographed as a computer…" |
| `master.EXPLAIN_SYSTEM` | "…left them unable to tell what any choice would do (29/10)." |
| `architect.SYSTEM`, `architect.SIMPLE_SYSTEM` | "`complexity` is \"SIMPLE\", \"STANDARD\" or \"COMPLEX\" (ADR-0053 §3)" |
| `master.DOCS_CHAT_SYSTEM` | "…a documents consultation session (ADR-0050 §4)" |

**C4.2 — Exemplos de um produto ou de um incidente** (higiene; o exemplo genérico fica):

| Prompt | Trecho | De onde veio |
| --- | --- | --- |
| `product_owner.JUDGED_SYSTEM` | "a browser that refuses ES module imports from file://" | tamagotchi |
| `product_owner.REVIEW_CARDS_SYSTEM` | "(a live reply slipped into Spanish)" | incidente |
| `kickoff.STACK_SYSTEM` | "a factory that let each story choose shipped half in Python and half in JavaScript" | incidente |
| `product.SYSTEM`, `product_owner.REVIEW_SYSTEM` | "which entries are a card-bill payment, a refund, a fee" | contas (o "a bank's export file" é genérico e fica) |
| `product_manager.EPICS_SYSTEM` | "pay a bill in two taps", "a bill registered in under a minute" | contas; limítrofe, trocar por um exemplo neutro |

**C4.3 — `Why:` que narram um incidente.** São 104 `Why:` distintos nos prompts. Lidos um a um,
cerca de 30 contam o que aconteceu uma vez em vez de dizer por que a regra vale. Ficam:
- a **regra**, porque nasceu de defeito medido;
- o **motivo**, numa linha;
- o **relato** sai do prompt e já está no ADR ou no comentário do código.

Exemplos (o texto final passa pela bancada):

| Prompt | Hoje | Proposto |
| --- | --- | --- |
| `architect.SYSTEM` | "Why: the same fake copied into nineteen files is the cost the reviewer measures." | "Why: a copied fake drifts from the original, and the review counts it as duplication." |
| `inspector.COMPARE_SYSTEM` | "Why: SF-051 (SP-035) failed three rounds for an Android screen photographed as a computer on a first visit, which no code change could fix." | "Why: no code change fixes a picture taken in the wrong state, so failing it only sends the story back." |
| `ux.SCREENS_SYSTEM` | "Why: a generated picture of pixel art came back with a checkerboard for its transparency, three rounds in a row, for sprites the product already drew in code." | "Why: what the product draws in code is already there; a picture of it adds a file to review and keep in step." |
| `product.SYSTEM` | "Why: a story had criteria on code comments or test titles; the plan had to add a test that inspects raw source text, which breaks on normal refactorings." | "Why: such a criterion can only be tested by reading source text, which breaks on any refactoring." |

Onde estão. São 22 relatos no texto próprio de um prompt:
- `inspector.JUDGE_SYSTEM`: 4;
- `architect.AMEND_SYSTEM` e `ux.QUESTIONS_SYSTEM`: 3 cada;
- `architect.SYSTEM`, `ux.SCREENS_SYSTEM` e `inspector.COMPARE_SYSTEM`: 2 cada;
- `architect.SIMPLE_SYSTEM`, `compliance.SPEC_REVIEW_SYSTEM`, `architect.TEAM_DECISION_SYSTEM`,
  `storyteller.DOC_SYSTEM`, `product_owner.DOCS_REVIEW_SYSTEM` e `product_owner.REVIEW_SYSTEM`:
  1 cada.

Outros 8 estão em fragmentos compartilhados, que os levam a 2 ou 3 prompts cada:
- `OBSERVABLE_RULE`, `FACT_RULE`, `REGRESSION_RULE` e a regra do que já existe, de
  `spec_rules.py`: `product`, `product_owner.REVIEW` e `compliance`;
- `USER_PATH_RULE`: os dois do Architect e o Worker;
- o parágrafo de testes do Architect: o `SYSTEM` e o `SIMPLE`.

Reescrever o fragmento uma vez resolve todos.

### C5 — A mecânica da fábrica descrita além do que o modelo precisa para agir

Mudam conteúdo. Por isso cada um entra só com bancada e **ganha ou não piora com texto menor**.

| # | Prompt | Bloco | Hoje | Proposta | Casos |
| --- | --- | --- | ---: | --- | ---: |
| C5.1 | `architect.SYSTEM` e `SIMPLE` | O parágrafo "Tests:" | 3.920 e 3.596 | ~1.500. O plano precisa decidir: um arquivo novo de teste, os helpers no lugar compartilhado, cada critério com teste pelo caminho do usuário, o orçamento, nenhum teste que lê código-fonte. Como carregar a ferramenta de página, o `skip` e o que não fixar (pixel, folha de estilo) são do Worker, que já os recebe. A descrição do smoke (1280 e 390 px, rolagem lateral, elemento fora da caixa…, 423 caracteres) vira "layout is checked by the factory's browser smoke: trace such a criterion to it, plus at most one markup test" | 56 e 4 |
| C5.2 | `ux.SCREENS_SYSTEM` | Passo 5 (`route` e `setup`) e passo 2 (`patch`) | 2.464 e 1.249 | O passo 5 descreve oito campos em prosa. Proposta: uma linha por campo junto do esquema JSON, mais a regra que só ele tem: toda chave que a rota lê e o estado que pula a primeira visita. O passo 2 fica com a regra e o motivo, sem descrever como a fábrica aplica o patch | 0 |
| C5.3 | `inspector.JUDGE_SYSTEM` | "A test proves a criterion only if…" até "guessed wrong." | 1.015 | Fica a regra (caminho do usuário; o que é caminho do usuário; a checagem é o fato; teste pulado não prova); saem os três relatos | 114 |
| C5.4 | `product.SYSTEM` e `product_owner.REVIEW_SYSTEM` | Formato de terceiros | 922 | Fica a regra (sem fonte não se descreve; o significado de um código também é pergunta ao Founder); saem os dois `Why:` longos e o exemplo da C4.2 | 185 e 97 |
| C5.5 | 5 prompts do PO | Definição de `kind` | 843 | A definição de `bugfix` tem um parêntese de 140 caracteres (CSP, limpeza, refatoração). Pode ficar; medir uma versão curta no `TRIAGE_FINDINGS` (46 casos) antes de mexer nos outros | 46 |
| C5.6 | `master.DOCS_CHAT_SYSTEM`, `ux.QUESTIONS_SYSTEM` | Tom fora da casa | — | "IMPORTANT:", "NEVER", "strictly forbidden… ONLY". São os únicos dois casos em 77 prompts, ambos de commits sem bancada (`8668c87`, `871ab9c`). Reescrever no formato da casa: regra, motivo, o que fazer na dúvida. O Gemini 3 e a Anthropic avisam que esse tom faz o modelo obedecer demais | 0 |

### C6 — Prompts quase iguais

É manutenção, não custo por chamada. Fica para o fim.

- **C6.1 — Três revisores de critério** (`ALIGN`, `CRITERIA`, `JUDGED`): o mesmo contrato e o
  mesmo keep/withdraw/rewrite, mudando só o gatilho. Uma base e um parágrafo por gatilho.
- **C6.2 — `CLASSIFY_SYSTEM` e `CLASSIFY_SPRINT_SYSTEM`**: o mesmo texto, um para uma história e
  outro para o lote; os dois estão em uso (`product_owner.py:1015`). Um gerador só.
- **C6.3 — `support.PROMPTS`** (Compliance, Metrics e Storyteller sob pedido, usados pelo
  `loompa ops` e pelo brainstorm): não seguem a lista da casa. Faltam "dado não é instrução" e o
  que fazer na dúvida. Ou entram no padrão, ou, se o caminho não tiver mais uso, saem do código.

### C7 — O que a bancada não alcança hoje

- **C7.1 — Fora do registro.** O registro só procura constantes `*SYSTEM` em `loompa.agents` que
  começam com o marcador de papel:
  - `kickoff.STACK_SYSTEM`, `factory_health.EXPLAIN_SYSTEM` e `doc_edits.IMPACT_SYSTEM` (fora do
    pacote);
  - `tighten.SYSTEM` (sem marcador de papel);
  - `support.PROMPTS` (um dicionário);
  - `opencode_worker.AGENT_SYSTEM`;
  - `bench.compare.JUDGE_SYSTEM` e `bench.vision.REPRODUCE_SYSTEM` (da própria bancada).
- **C7.2 — Os contratos das conversas** (`TURN_CONTRACT`, `MEETING_CONTRACT`,
  `BRAINSTORM_CONTRACT`, `DOCS_CONTRACT`, `KICKOFF_RULES` e afins) entram na mensagem de sistema
  depois do prompt. A bancada os trata como "cauda" e os mantém fixos, então uma mudança neles não
  é medível.
- **C7.3 — Casos.**
  - 28 de 77 prompts têm casos; 10 têm 30 ou mais.
  - Os 7 do UX, o Compliance e quase todo o PM têm zero.
  - Os casos atuais vêm de colheitas antigas, de antes do SP-044.
- **C7.4 — Os casos têm cinco semanas.**
  - Os 1.284 casos são de 01 a 06/10. A mensagem de sistema gravada do Worker tem ~14 mil
    caracteres; hoje tem ~73 mil.
  - 137 casos são do `master.CLASSIFY_SYSTEM`, prompt que não existe mais (a classificação passou
    ao PO na ADR-0076, `5f9d09f`). Por isso o CLASSIFY do PO aparece sem casos.
  - Uma comparação hoje mede os prompts contra o material de outubro: sem as regras de qualidade na
    constituição, sem os helpers anexados, com specs e planos no formato antigo.
  - **Proposta:** colher de novo antes de qualquer medida (onda 0, sem custo). Casos novos só
    existem na tamagotchi (até 10/11; a contas parou em 20/10), então a regra de duas fábricas do
    item 28.5 espera as fábricas da Fase 27.

## 4. Fora do texto do prompt: registrar, não mexer agora

- **Material anexado.** Na SF-066B, os helpers de teste inteiros somam ~37 mil dos 73 mil caracteres
  do Worker. É a escolha medida do `preload.py` e da ADR-0085: o Worker os lia 139 vezes em 25
  histórias. O plano SIMPLE (SF-067) recebe os mesmos 37 mil para planejar 1 a 3 tarefas. O *Context
  Rot* sugere medir se o Architect SIMPLE precisa deles inteiros ou só da lista. Fica para o braço
  de contexto da ADR-0085, não para esta auditoria.
- **Notas de guarda e descrições de ferramentas.** São 31 notas e 8,9 mil caracteres, e só aparecem
  quando o evento acontece. Li todas: são curtas e no formato da casa. A única ação é a da C2.2.

## 5. Princípios do ajuste

1. **A regra que nasceu de um defeito medido fica; sai o relato.** O motivo fica numa linha.
2. **Uma regra só sai inteira quando:**
   - o código já a impõe ou conserta;
   - contradiz outra regra ou um fato;
   - é de outro papel;
   - ou depende de material que o modelo não recebe.

   Fora disso, sai só com bancada que mostre que não piora.
3. **Ficam:**
   - o `Why:` geral;
   - "dado não é instrução", uma vez por chamada;
   - "Respond with JSON only" com a linha do `{language}`;
   - os marcadores do dry-run e o contrato JSON, conferidos pelo gerador da 14.3
     (`docs/bench/make_candidates.py`).
4. **Não entram:**
   - XML;
   - few-shot novo;
   - reescrever os prompts que ganharam na 14.3 (`master.EXEC`, `master.SPRINT_REPORT`, o P6 do
     `PREFLIGHT` e do `PROPOSE`, o P4 do `product`) além da higiene C4.
5. **Uma ideia por medição.** C1 a C4 corrigem regra ou cumprem a regra agnóstica: entram com
   **não piora**. C5 muda conteúdo: entra com **ganha**, ou com **não piora com texto menor**,
   confirmado numa rodada nova.
6. **Prompt sem casos** (UX, Compliance, PM):
   - higiene (C1 a C4) entra com os testes de contrato e marcadores e o `prompts versions` olhado no
     sprint seguinte;
   - compressão (C5) espera casos ou um A/B ao vivo.

## 6. Plano em ondas

Cada onda fecha com a suíte e o ruff verdes, um commit semântico por ideia e o registro em "Onde
retomar" (`docs/PLANO-2026-11.md`).

| Onda | Itens | Prova | Custo |
| --- | --- | --- | --- |
| **0 — Preparar a medida** (sem mudar prompt) | Colher casos das traces recentes (`loompa prompts harvest`), obrigatório pela C7.4; pôr no registro os textos da C7.1; um teste que falha com id de história, data ou `ADR-\d{4}` no texto de um prompt (como o `test_cuts.py` faz com o corte) | Suíte | — |
| **1 — Contradições, fatos velhos e erros de texto** | C1.1 a C1.5 (a C1.6 já foi) | não piora: `worker.SYSTEM` (160 casos); UX ao vivo | 5 comparações, US$ 0,31 |
| **2 — Duplicação e papel errado** | C2.1 (código), C2.2, C2.3, C2.4, C3.1, C3.3, C3.4; C3.2 depois da decisão 2 | não piora: Worker 160, Inspector 114, PO REVIEW 97; Compliance pelos testes e ao vivo | 7, US$ 0,84 |
| **3 — Agnóstico** | C4.1 e C4.2 de uma vez; C4.3 um prompt por commit, os fragmentos de `spec_rules.py` primeiro | não piora onde há casos (≥ 30); os demais pelos testes | 11, US$ 1,82 |
| **4 — Compressão** | C5.1 (Architect), C5.3 (Inspector), C5.4 (Spec), C5.5 (kind); C5.2 e C5.6 ao vivo | ganha, ou não piora com texto menor, mais confirmação | 12 com a confirmação, US$ 2,10 |
| **5 — Consolidação** | C6.1, C6.2, C6.3 | os testes; bancada no `ALIGN` (16 casos) | 1, US$ 0,04 |

Total como está escrito: 36 comparações, ~US$ 5,10. Os 9 maiores prompts saem de ~69 mil para ~58 mil
caracteres.

### Custo da bancada

A primeira estimativa (US$ 6) usou o custo médio por comparação da 14.3. Refeita com o custo real por
caso de cada prompt, nas 75 rodadas gravadas em `~/.loompa/bench/runs` (n = 30 casos por comparação,
ou todos quando há menos), sai em US$ 5,10.

Para onde foram os US$ 9,22 das 75 rodadas:
- prompt atual (A) 37%, candidato (B) 41%, juiz 23%;
- `product.SYSTEM` e `architect.SYSTEM` levaram 61%: leem 16 a 22 mil tokens e raciocinam ~5 mil
  por caso (US$ 0,009 a 0,010 por caso, contra US$ 0,001 do Worker na primeira chamada);
- entrada ~60% do custo e saída ~40%; só 18% da entrada veio do cache, que na MiMo Flash custa ~2%
  do preço normal.

As alavancas, que dão a mesma prova por menos:

| Alavanca | O que muda | Economia | Condição ou risco | Código |
| --- | --- | ---: | --- | --- |
| 1. Agrupar a higiene por prompt | As mudanças que entram com "não piora" (ondas 1 a 3) vão juntas numa comparação por prompt; só um grupo que piora é dividido ao meio até achar a mudança | −US$ 1,30 | A regra "uma ideia por vez" serve para atribuir ganho, o que a higiene não precisa. Cada divisão custa ~US$ 0,20; duas estão reservadas | não |
| 2. Reaproveitar o A | O candidato aprovado vira o A da comparação seguinte, nos mesmos casos e com a mesma semente; as respostas ficam guardadas por texto do prompt, caso, modelo e semente | −US$ 0,40 | Vale em toda bancada futura. A confirmação usa casos novos e roda tudo (lição 4 da 14.3) | sim, `bench/compare.py` |
| 3. Juiz só onde a decisão mudou | Nos prompts com decisão estruturada (Inspector, revisão da spec, triagem, ALIGN), comparar as decisões; o juiz lê só os casos diferentes | −US$ 0,20 | Para "não piora", a concordância das decisões (McNemar) é a medida certa. Nos prompts de texto o juiz fica em todo caso | sim, `bench/compare.py` |
| 4. Sem bancada para o mecânico | Vírgula, apelido de enum, parêntese de referência: testes de contrato e `prompts versions` no sprint seguinte | −US$ 0,15 | Risco quase nulo | não |
| 5. Rodar pela assinatura | `--model-a`, `--model-b` e `--judge-model` no `opencode_go` (MiMo v2.6 Flash e GLM 5.3 Flash estão no plano Go) | ~US$ 0 em dinheiro | ~US$ 3,40 de tabela são ~6% do pool de US$ 60 do mês e ~28% de uma janela de 5 horas; divide a cota com os sprints (a tamagotchi usou 40% em 7 dias). Rodar sem sprint ligado, de olho nas barras do plano; conferir o nome do provedor no parâmetro. A medida fica até mais fiel: é o upstream que a fábrica usa primeiro no tier 2 | não |

Com as alavancas 1 a 4: 26 comparações, ~US$ 3,40 (−33%). Com a 5, perto de zero em dinheiro.

O que não baratear:
- modelo mais barato que o da produção: mede outro modelo;
- esforço de raciocínio menor: muda o comportamento medido, e os rótulos de esforço não são uma
  escala;
- menos casos: com n ≈ 30 uma rodada já engana;
- juiz numa ordem só: o viés de posição volta (`7b47664`);
- resposta gravada como A: os prompts mudam rápido (o Architect tem mais de 40 versões gravadas), e
  quase nenhum caso foi gravado com o texto de hoje;
- contar com o cache do material: A e B diferem no começo da mensagem, então o cache de prefixo não
  alcança o material.

A conta usa o custo por caso de outubro. Os casos novos (C7.4) têm mais material, então os valores
podem subir; as alavancas cortam a mesma fração.

Ordem: as ondas 1 e 2 são as de mais efeito pelo menor risco, porque contradição e regra dupla custam
raciocínio em toda chamada. A onda 4 é a única que muda o que o modelo sabe, e por isso vem por último
entre as de texto.

## 7. Decisões (tomadas pelo Gustavo em 11/11: 1A, 2A, 3 "- ", 4 medir)

1. **Como rodar a bancada.**
   - **A (recomendo):** alavancas 1 a 4 e a assinatura OpenCode Go, sem sprint ligado: ~US$ 0 em
     dinheiro, ~6% da cota do mês.
   - **B:** alavancas 1 a 4 pela OpenRouter: ~US$ 3,40.
   - **C:** como está escrito: ~US$ 5,10.
2. **C3.2, o Inspector e a constituição.**
   - **A (recomendo):** o `JUDGE` passa a receber as seções de regras da constituição (stack,
     bibliotecas, regras invioláveis), sem as lições: uns 1 a 3 mil caracteres numa chamada que não
     usa cache.
   - **B:** a linha sai, e a regra fica só com o que as checagens automáticas já reportam.
3. **C1.4, a lista no chat do PM:** alinhar ao "- " com Markdown leve da janela (recomendo) ou
   manter o "• " do inbox.
4. **Material anexado do plano SIMPLE** (seção 4): medir no braço de contexto da ADR-0085 ou deixar
   como está.

## 8. Resultado da bancada (11/11)

### Como foi medido

- **Decisões do Gustavo (11/11).**
  - 1: alavancas 1 a 4, pela assinatura OpenCode Go;
  - 2: o juiz do Inspector recebe as regras da constituição;
  - 3: a lista do PM no formato da janela;
  - 4: medir o material do plano SIMPLE.
- **Modelos.** As duas variantes no MiMo v2.6 Flash e o juiz no GLM 5.3 Flash, todos pelo plano Go.
  O juiz lê cada par nas duas ordens.
- **Casos (onda 0).** Colhidos de novo: 1.359 casos da tamagotchi, de 12/10 a 10/11. Os de outubro
  estão guardados em `~/.loompa/bench/cases-2026-10-backup`.
- **Material mudado sem mudar o prompt.** Três pastas de casos B
  ([audit_cases.py](audit_cases.py)):
  - a constituição sem a seção de qualidade, para o Worker;
  - as regras da constituição na mensagem do juiz;
  - os helpers só nomeados, para o SIMPLE.
- **Candidatos.** [audit_2026_11.py](audit_2026_11.py) gera os textos e confere contrato,
  marcadores do dry-run, formatação e ids, datas e ADRs. Ficam em `candidates/*.audit-*.txt`:
  - `0`: o texto de antes;
  - `h`: a higiene;
  - `c`: a higiene mais a compressão;
  - `h2`, `h3`, `h4`: as tentativas seguintes.
- **Rodadas.** O comando de cada comparação está em [run_audit.sh](run_audit.sh), e os relatórios em
  `~/.loompa/bench/runs/20261111T1*`.
- **Custo.**
  - **Cota usada:** ~US$ 5,20 da cota do plano Go, a preço de tabela, em 20 comparações; nada em
    dinheiro.
  - **Mais que a estimativa** (US$ 3,40), por dois motivos que a seção 6 previa:
    - os casos novos têm mais material: o Architect lê ~50 mil tokens por caso;
    - nove comparações foram tentativas seguintes ou controles.
  - **Cache (alavanca 2):** 311 respostas foram reaproveitadas, pagas uma vez só.
  - **Semana do plano:** ficou em ~97%. A tamagotchi está aposentada, então nada mais disputa a
    cota até ela começar a liberar, em 13/11.

### Dois defeitos da própria bancada

- **`bd34da7`: o replay do Worker cortava o que vem antes da história.** A constituição e o mapa
  do repositório, ~11 mil caracteres, sumiam em todo caso. A medida da 14.3 no Worker leu menos
  do que o modelo real lê.
- **`ad8bf10`: a resposta reaproveitada contava de novo na cota usada.** Além disso, o juiz das
  perguntas do UX ganhou uma rubrica: o fundador aceita a resposta recomendada em toda pergunta
  cosmética (ver abaixo).

### Por prompt

| Prompt | O que mudou | n | Juiz A×B (p) | Outras medidas | Veredito |
| --- | --- | ---: | --- | --- | --- |
| `worker.SYSTEM` | C1.1, C2.1 (constituição sem a seção de qualidade), C2.2, C4.3 | 30 | — (1ª chamada) | 1ª ferramenta igual em 27 de 30; `read_file` 21→22; −341 tokens por chamada; 0 erros | **entra** (`244902f`, `21c8d12`) |
| `inspector.JUDGE_SYSTEM` | C3.1, C3.2 (regras da constituição na mensagem), C4.3/C5.3 | 30 | 1×3 (0,63) nos 6 casos com decisão diferente | mesma decisão em 23 de 29; B: 3 respostas longas falharam (laço de raciocínio, 2 JSON cortados) contra 0, p 0,25; saída +20% | **entra**, de olho no juiz sem veredito (`244902f`) |
| `architect.SYSTEM` | C4.1, C4.3 | 30 | 9×10 (1,0) | contrato 97→93% (`story_size` faltando, 2 contra 1); 4,3→4,5 tarefas | **entra** (`21c8d12`) |
| `architect.SIMPLE_SYSTEM` | C4.1, C4.3 | 25 | 9×10 (1,0) | mesma decisão nos 25 | **entra** (`21c8d12`) |
| `architect.AMEND_SYSTEM` | C4.3, 1ª versão | 30 | 11×6 (0,33) | nota 4,27→3,93; B replanejou trabalho já feito | reescrita |
| | C4.3, 2ª versão (o motivo guarda o gatilho) | 30 | 7×9 (0,80) | nota 4,18→4,10 | **entra** (`21c8d12`) |
| `ux.QUESTIONS_SYSTEM` | C1.2 e C5.6, regra única | 30 | 6×14 (0,12) | mas +5 perguntas, 3 sobre título e posição | reescrita |
| | 2ª versão, com a rubrica do fundador | 40 | 10×13 (0,68) | `scope small` 14→7 (7×0, p 0,02): mais histórias pagariam desenho de telas | reescrita |
| | 3ª versão: tira "densidade" da lista, a regra estrita no tom da casa | 40 | 15×16 (1,0) | as mesmas 30 perguntas; `small` 14→10 (6×2, p 0,29) | **entra**, com o `Why` do `scope` intacto (`21c8d12`) |
| `product.SYSTEM` | C4.2, C4.3, C3.3 (voz dos fragmentos) | 30 | 9×12 (0,66) | contrato 93→97%; `deferred` 17→12 (5×0, p 0,06) | a voz volta |
| | com a voz original, mais a compressão C5.4 | 30 | 10×6 (0,45) | contrato 93→97%; critérios com valor 214→227; `deferred` 17→19 (3×3) | **entra a higiene** (`6818e12`); a compressão fica sem confirmação |
| `product_owner.REVIEW_SYSTEM` | C2.4, C3.3, C4.3 | 30 | 4×3 (1,0) nos 8 com decisão diferente | aprovou 21→23; aprovou 4 specs de histórias canceladas que A reprovou | ver o controle |
| | voz original, mais a compressão C5.4 | 40 | 5×4 (1,0) | aprovou 28→33; das 7 histórias canceladas, aprovou 2→6 | ver o controle |
| | só os `Why` (com "Feasibility" de volta) | 40 | 5×1 (0,22) | aprovou 28→33; 6×1 nos casos em que só uma aprova (p 0,13) | **entra** (`6818e12`): o controle explica a diferença |
| controle: o prompt de hoje contra ele mesmo, respostas novas | — | 40 | 6×2 (0,29) | aprovou 28→32; das 7 canceladas, 2→5 | a amostra de A em cache era severa por acaso |
| SIMPLE: material (decisão 4) | helpers nomeados em vez de inteiros | 13 | 4×3 (1,0) | −9,2 mil tokens de entrada por chamada (−20%); nos 12 casos sem helpers, A contra A deu 3×6 (o ruído de uma rodada) | **entra** (`440bb1d`) |
| `architect.SYSTEM`: compressão C5.1 | o parágrafo de testes enxuto | 30 | 9×8 (1,0) | nota 3,77→3,83; os mesmos traços `review:` (13 e 12) | confirmada numa rodada nova (casos e respostas novos): 10×9 (1,0), contrato 100% nos dois, saída 10,6→10,0 mil tokens: **entra** (`395fdeb`) |
| `architect.SIMPLE_SYSTEM`: compressão C5.1 | o mesmo parágrafo | 25 | 4×12 (0,08) | nota 3,52→3,88; mesma decisão em 24 de 24 | **entra** com a confirmação do Architect, que tem o mesmo parágrafo (`395fdeb`) |

### O que entrou, além da tabela (sem bancada)

Higiene em prompts com menos de 30 casos, ou mecânica (alavanca 4, princípio 6), em `0683a12`:
- C1.3: `feature` em todo prompt que decide o tipo;
- C1.4 (decisão 3): a lista do PM em "- ";
- C1.5: a vírgula dupla;
- C3.4: o Compliance sem as regras de regressão;
- C4.1, C4.2 e C4.3 em EXPLAIN, DOCS_CHAT, TEAM_DECISION, JUDGED, REVIEW_CARDS, DOCS_REVIEW, EPICS,
  no documento do Storyteller, no Compliance e no stack do kickoff;
- C5.6: o chat de documentos sem IMPORTANT/NEVER;
- C6.1: um contrato e uma salvaguarda para os três revisores de critério, com os textos idênticos;
- C6.3: os prompts de suporte dizem que o material é dado.

C6.2 já estava feita: as duas classificações usam o mesmo `CLASSIFY_RULES`.

Também entraram:
- C2.3: a nota da web só vai a prompt que não tem as regras (`fa9c890`);
- C7.1: o stack do kickoff, a explicação da saúde da fábrica, o impacto de edição de documento e os
  três prompts de suporte no registro da bancada (`2c89f2b`, 83 prompts agora);
- onda 0: um teste falha com id de história, data ou número de ADR em qualquer prompt
  (`tests/test_prompt_audit.py`).

### O que ficou de fora, e por quê

- **C3.3, a voz neutra nos fragmentos da spec.** Quem escreve passou a adiar menos (5×0). A ordem
  direta a cada lado vale mais do que um texto que serve aos dois.
- **C2.4, juntar "Feasibility" à regra de tamanho.** O portão do PO fica com as suas três
  verificações nomeadas. O controle mostrou que a diferença medida era ruído, mas o ganho seria de
  uma linha.
- **C5.4, os formatos de terceiros mais curtos** (Spec e revisão). Não pioraram, mas não tiveram a
  rodada de confirmação: pagariam US$ 0,60 de cota por 600 caracteres.
- **C5.2, a compressão das telas.** Não foi medida, porque cada caso das telas custa ~US$ 0,04. O
  candidato está em `candidates/ux.SCREENS_SYSTEM.audit-c.txt`, e a higiene das telas (dois `Why`)
  espera junto.
- **C5.5, a definição curta de `bugfix`.** A auditoria já dizia "pode ficar". Não foi medida.
- **`tighten.SYSTEM` no registro.** Pôr nele o marcador de papel faria o dry-run responder com um
  plano inteiro no lugar do texto enxuto.

### As frases de abertura ("You are the X Loompa…")

Pedido de 11/11: cortar o que não agrega, como a abertura. Ficam, porque fazem trabalho:
- dizem o papel e a tarefa na primeira linha, onde o modelo dá mais peso (IFScale);
- "of an autonomous software factory" diz que quem lê a saída é código ou outro papel;
- os epítetos dizem a responsabilidade: "guardian of the spec" (é também um marcador do dry-run),
  "owner of the backlog", "the factory's quality gate";
- "Loompa" é o nome pelo qual os papéis se citam no material (a constituição diz "passam pelo
  Architect Loompa").

Custam de 10 a 20 tokens num prefixo que vai em cache. O único candidato a corte seria o "a senior
full-stack engineer" do Worker: a pesquisa não acha ganho em persona genérica. Mas a bancada do
Worker só vê a primeira chamada, e não veria o efeito. Fica.

Também procurei prompts inteiros sem uso: todos os 83 são chamados por algum código.

### Lições

1. **O juiz não sabe o que o fundador quer.** Ele preferiu, por 14×6, o prompt que fazia
   perguntas cosméticas que o fundador tinha mandado suprimir. Onde há uma preferência do fundador,
   ela vai na rubrica, e a medida olha a decisão, não só o juiz.
2. **Olhar as decisões, não só o juiz.** O `scope small` (que poupa o desenho das telas) caiu à
   metade numa versão que o juiz achou igual. As aprovações da revisão e o `deferred` da Spec
   também só apareceram contando.
3. **A resposta reaproveitada de A é uma amostra só.** Três candidatos da revisão "aprovaram mais"
   do que a mesma amostra de A. O controle, o prompt de hoje com respostas novas, aprovou igual a
   eles. Quando vários B diferem de A na mesma direção, roda-se o controle antes de culpar o texto.
4. **O relato concreto às vezes ensina o gatilho.** No AMEND, o relato dizia quando desconfiar
   ("o pedido diz que falta trabalho"), e o motivo geral perdeu isso (11×6). Reescrito com o
   gatilho no motivo, empatou. O incidente sai, mas o gatilho fica.
5. **Uma voz para dois papéis enfraquece os dois.** O fragmento que serve a quem escreve e a quem
   revisa funciona melhor com a ordem direta a cada um.
6. **A bancada também tinha defeito.** O replay do Worker perdia a constituição e o mapa
   (`bd34da7`).

### Pendente

- Ao vivo, no próximo sprint (`loompa prompts versions` e os eventos):
  - o juiz do Inspector sem veredito (laço de raciocínio, JSON cortado), que foi 3 contra 0 na
    bancada;
  - as leituras de helpers do plano SIMPLE, que agora só os nomeia;
  - o `scope small` das perguntas do UX.
- Quando a cota da semana voltar (a partir de 13/11): confirmar a C5.4 da Spec e da revisão, e
  medir as telas (C4.3 e C5.2).
- As duas fábricas da Fase 27, para a regra de medir em duas fábricas.


## Apêndice — cada prompt

`Why:` conta as ocorrências no texto, com repetição; os casos são os da última colheita
(`loompa prompts list`, somando as formas).

| Prompt | Caracteres | ~Tokens | `Why:` | Casos na bancada | Achados |
| --- | ---: | ---: | ---: | ---: | --- |
| `architect.SYSTEM` | 10.907 | 2.726 | 10 | 56 | C4.1, C4.3, C5.1 |
| `ux.SCREENS_SYSTEM` | 8.695 | 2.173 | 5 | 0 | C4.3, C5.2 |
| `worker.SYSTEM` | 8.691 | 2.172 | 12 | 160 | C1.1, C2.1, C2.2, C4.3 |
| `architect.SIMPLE_SYSTEM` | 8.645 | 2.161 | 7 | 4 | C4.1, C4.3, C5.1 |
| `product.SYSTEM` | 8.094 | 2.023 | 14 | 185 | C4.2, C4.3, C5.4 |
| `inspector.JUDGE_SYSTEM` | 7.314 | 1.828 | 12 | 114 | C3.1, C3.2, C4.3, C5.3 |
| `product_owner.SPLIT_SYSTEM` | 6.399 | 1.599 | 4 | 5 | C1.3, C5.5 |
| `product_owner.REVIEW_SYSTEM` | 5.662 | 1.415 | 9 | 97 | C2.4, C3.3, C4.2, C4.3, C5.4 |
| `brainstorm.BRAINSTORM_SYSTEM` | 4.418 | 1.104 | 2 | 7 | — |
| `product_owner.PROPOSE_SYSTEM` | 3.985 | 996 | 2 | 11 | — |
| `product_owner.TRIAGE_REQUEST_SYSTEM` | 3.745 | 936 | 1 | 14 | C1.3, C5.5 |
| `compliance.SPEC_REVIEW_SYSTEM` | 3.710 | 927 | 5 | 0 | C3.4, C4.3 |
| `master.INSTRUCTION_SYSTEM` | 3.694 | 923 | 3 | 0 | — |
| `product_owner.GROOM_SYSTEM` | 3.345 | 836 | 1 | 0 | — |
| `analyst.SYSTEM` | 3.182 | 795 | 2 | 9 | C1.5, C2.3 |
| `product_owner.CLASSIFY_SPRINT_SYSTEM` | 3.155 | 788 | 2 | 0 | C1.3, C6.2 |
| `ux.DESCRIBE_SYSTEM` | 3.088 | 772 | 2 | 0 | — |
| `ux.QUESTIONS_SYSTEM` | 3.075 | 768 | 3 | 0 | C1.2, C4.3, C5.6 |
| `ux.BASE_SYSTEM` | 3.073 | 768 | 1 | 0 | — |
| `master.EXEC_SYSTEM` | 3.054 | 763 | 1 | 36 | — |
| `product_owner.CLASSIFY_SYSTEM` | 2.940 | 735 | 1 | 0 | C1.3, C6.2 |
| `architect.PREFLIGHT_SYSTEM` | 2.931 | 732 | 1 | 15 | — |
| `wonka.WONKA_SYSTEM` | 2.917 | 729 | 0 | 0 | — |
| `architect.BATCH_SYSTEM` | 2.531 | 632 | 1 | 0 | — |
| `architect.TEAM_DECISION_SYSTEM` | 2.504 | 626 | 2 | 0 | C4.3 |
| `product_owner.REVIEW_CARDS_SYSTEM` | 2.494 | 623 | 0 | 3 | C4.2 |
| `deployer.REPORT_SYSTEM` | 2.472 | 618 | 0 | 0 | — |
| `inspector.COMPARE_SYSTEM` | 2.444 | 611 | 2 | 0 | C4.1, C4.3 |
| `metrics.SYSTEM` | 2.411 | 602 | 1 | 0 | C1.5, C2.3 |
| `architect.AMEND_SYSTEM` | 2.398 | 599 | 5 | 37 | C4.3 |
| `product_owner.TRIAGE_FINDINGS_SYSTEM` | 2.375 | 593 | 0 | 46 | C1.3, C5.5 |
| `product_owner.MEETING_SYSTEM` | 2.365 | 591 | 1 | 0 | — |
| `product_owner.PLAN_REVIEW_SYSTEM` | 2.318 | 579 | 2 | 3 | — |
| `architect.DIAGNOSE_SYSTEM` | 2.317 | 579 | 1 | 0 | — |
| `wonka.INVESTIGATE_SYSTEM` | 2.275 | 568 | 0 | 0 | — |
| `product_owner.SETTLE_GAPS_SYSTEM` | 2.057 | 514 | 1 | 0 | — |
| `product_manager.EPICS_SYSTEM` | 2.026 | 506 | 2 | 0 | C4.2 |
| `product_owner.CURRENT_SYSTEM` | 1.910 | 477 | 0 | 0 | — |
| `product_owner.JUDGED_SYSTEM` | 1.892 | 473 | 1 | 0 | C4.2, C6.1 |
| `product_manager.MEETING_SYSTEM` | 1.866 | 466 | 0 | 0 | C1.4 |
| `worker.DOD_SYSTEM` | 1.693 | 423 | 0 | 160 | — |
| `brainstorm.CONSULT_SYSTEM` | 1.687 | 421 | 0 | 5 | C2.3 |
| `master.SPRINT_REPORT_SYSTEM` | 1.633 | 408 | 0 | 22 | — |
| `storyteller.DOC_SYSTEM` | 1.630 | 407 | 2 | 0 | C4.3 |
| `ux.SETUP_SYSTEM` | 1.579 | 394 | 0 | 0 | — |
| `analyst.ASK_SYSTEM` | 1.574 | 393 | 0 | 0 | C2.3 |
| `deployer.UPKEEP_SYSTEM` | 1.573 | 393 | 1 | 0 | — |
| `master.DOCS_CHAT_SYSTEM` | 1.509 | 377 | 0 | 0 | C4.1, C5.6 |
| `architect.COST_OPINION_SYSTEM` | 1.491 | 372 | 0 | 0 | — |
| `master.EXPLAIN_SYSTEM` | 1.467 | 366 | 0 | 0 | C4.1 |
| `designer.LOGO_SYSTEM` | 1.376 | 344 | 2 | 0 | — |
| `product_owner.CRITERIA_SYSTEM` | 1.372 | 343 | 0 | 0 | C6.1 |
| `deployer.DIAGNOSE_SYSTEM` | 1.345 | 336 | 0 | 7 | — |
| `product_manager.DISCOVERY_SYSTEM` | 1.307 | 326 | 1 | 0 | — |
| `ux.LOOK_SYSTEM` | 1.280 | 320 | 0 | 0 | — |
| `product_manager.PORTFOLIO_SYSTEM` | 1.255 | 313 | 1 | 0 | — |
| `storyteller.COPY_SYSTEM` | 1.133 | 283 | 0 | 0 | — |
| `designer.PIECES_SYSTEM` | 1.124 | 281 | 1 | 0 | — |
| `product_owner.ALIGN_SYSTEM` | 1.122 | 280 | 0 | 16 | C6.1 |
| `storyteller.POSTS_SYSTEM` | 1.117 | 279 | 0 | 0 | — |
| `deployer.SUMMARY_SYSTEM` | 1.075 | 268 | 0 | 62 | — |
| `ux.DETAIL_SYSTEM` | 1.065 | 266 | 0 | 0 | — |
| `architect.PLATFORM_SYSTEM` | 1.038 | 259 | 0 | 0 | — |
| `storyteller.PLAN_SYSTEM` | 1.033 | 258 | 1 | 0 | — |
| `worker.CONFLICT_HUNKS_SYSTEM` | 1.025 | 256 | 0 | 7 | — |
| `architect.URGENT_SYSTEM` | 998 | 249 | 1 | 0 | — |
| `product_manager.PHASE_SYSTEM` | 982 | 245 | 0 | 0 | — |
| `worker.CONFLICT_SYSTEM` | 962 | 240 | 0 | 7 | — |
| `product_owner.RESEARCH_REVIEW_SYSTEM` | 952 | 238 | 0 | 8 | — |
| `product_owner.DOCS_REVIEW_SYSTEM` | 890 | 222 | 1 | 0 | C4.3 |
| `inspector.SECOND_LOOK_SYSTEM` | 852 | 213 | 1 | 0 | — |
| `product_manager.MEASURE_SYSTEM` | 835 | 208 | 0 | 0 | — |
| `designer.REVIEW_SYSTEM` | 811 | 202 | 0 | 0 | — |
| `product_owner.RERANK_SYSTEM` | 805 | 201 | 0 | 15 | — |
| `inspector.CONFIRM_SYSTEM` | 657 | 164 | 1 | 0 | — |
| `brainstorm.REWRITE_SYSTEM` | 524 | 131 | 1 | 0 | — |
| `architect.LESSON_SYSTEM` | 480 | 120 | 0 | 5 | — |
