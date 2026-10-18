# Plano de correções depois do SP-022 (18/10/2026)

Tudo o que foi achado no SP-022 (falhas 30–53, `docs/acompanhamento-sp022-tamagotchi.md`) e nos
sprints anteriores e que **ainda não foi corrigido**, com a correção proposta. O que já foi
corrigido no SP-022 (33, 40, 43, 49, 50) e no SP-021 (ADR-0063) não entra. A falha 30 sumiu
sozinha quando a SF-021 foi aposentada. As decisões viram a ADR-0064; cada item ganha um teste
que falha sem a correção, e a validação é o SP-023.

Ordem: primeiro o que **trava história ou custa horas** (onda 1), depois **custo e qualidade**
(onda 2), depois **texto ao fundador** (onda 3), por fim o que **depende de medida ou de decisão
do fundador** (onda 4).

---

## Onda 1 — travam histórias (alta)

### 1. Ajuste do plano anexa tarefas repetidas e fora de ordem (falha 51)
**Visto:** cada orientação do fundador fez o `ArchitectAgent.amend` anexar tarefas no fim, sem
retirar as abertas que elas substituíam (T8–T10 = T11–T13 = T14–T15 na S-073). O Worker segue o
número, então rodou primeiro uma tarefa que dependia de outras ainda não feitas. O fundador teve
de ditar números de tarefa.
**Correção:**
- No amend, antes de anexar: comparar cada tarefa nova com as abertas (mesmos arquivos e texto
  parecido, `difflib` ≥ 0,6) e retirar a aberta substituída (`withdraw_tasks`), em código. Não
  depender do modelo preencher `drop_tasks`.
- Uma ordem de execução separada do número: `state.extra["task_order"]` com a lista de números.
  O amend põe as tarefas novas **antes** das abertas que dependem delas: uma aberta que cita
  "já criada em T3" ou "no fim" vai para o fim. O Worker escolhe a próxima tarefa por essa
  lista, e `tasks_done` continua por número, sem renumerar nada.
- Prompt do amend: "as tarefas que você escreve substituem as abertas que fazem a mesma coisa;
  diga quais em `drop_tasks`".
**Teste:** duas orientações seguidas sobre o mesmo pedido deixam um único conjunto de tarefas
abertas, na ordem certa.

### 2. Tela aprovada com problema não serve nem de referência; a orientação do fundador não chega ao UX (falhas 46 e 36)
**Visto:** a SX-002 foi aprovada com 3 problemas abertos, e `_inherit_approved` (de propósito)
não herda. A S-073 desenhou o Álbum do zero, sem as carcaças e espécies aprovadas, e precisou
de 3 rodadas de telas. O "siga a SX-002" do fundador não entrou na spec nem no UX. Antes disso,
o brainstorm reaproveitou o card S-073 e perdeu o "conforme a SX-002 aprovada" (36).
**Correção:**
- Tela aprovada **com** problemas vira *referência*: `cited_screens_brief` passa o HTML e os
  elementos dela ao UX como "approved look to follow, with these known defects to fix". Não vira
  contrato, mas o conteúdo e as cores vêm de lá.
- O texto do fundador num "Pedir ajustes" de telas entra no `design_feedback` que o UX lê na
  próxima rodada e é anexado ao card (`amend` da origem), para que a spec reescrita cite o id
  da tela.
- Brainstorm: quando o PO mapeia uma ideia para um card existente, o texto da ideia (o que o
  fundador disse) é anexado ao card (`Backlog.amend`), não descartado.
- "Pedir ajustes" em telas volta para o **design**, não para a spec (45), a menos que o pedido
  mude critério.
**Teste:** um card que cita uma tela aprovada com problemas recebe os elementos dela no brief
do UX; um ajuste com texto chega ao prompt da rodada seguinte.

### 3. O Worker gasta os 30 passos lendo sem escrever (falha 48)
**Visto:** na S-073, T1 levou 62 + 35 min e a T9 levou 27 min, todas paradas pelo detector de
laço com 30 chamadas de leitura e nenhuma escrita. Com a instrução concreta do fundador, a T9
saiu em 8 min.
**Correção:**
- Orçamento de exploração: depois de N leituras/buscas seguidas sem escrita (ex.: 12), o
  `loop guard` injeta a nudge "write the change now with what you have read; if something is
  missing, say what". Hoje as 3 nudges não dizem isso.
- A 2ª tentativa de uma tarefa parada por laço recebe o resumo do que a 1ª leu (arquivos e
  achados), para não reler tudo.
- Medir: `worker.task` já tem `tool_calls`; acrescentar `writes`. Tarefa com `writes = 0`
  entra no `factory-health`.
**Teste:** um roteiro de Worker que só lê recebe a nudge de escrita depois de N leituras.

### 4. Rebaixamento de regra com evidência ruim (falha 52)
**Visto:** a regra `reuse` foi rebaixada na tamagotchi por 4 alarmes "mantidos", todos da
SF-022 na worktree velha. A regra estava certa sobre a árvore que olhou. Já a `registry` aparece
"perfeita" (60/0) porque é obedecida até quando erra (50).
**Correção:**
- `demoted` exige alarmes de **≥ 3 histórias diferentes** e conta cada (história, problema) uma
  vez só.
- Caminho do fundador para desfazer: no painel (Fábrica › Saúde), "voltar a valer" numa regra
  rebaixada, que grava `gate.restored` e zera a contagem.
- Desfecho: um `gate.outcome` com `stalled: true` quando a tarefa que a regra fez nascer termina
  *unfinished*/*blocked*. A precisão passa a contar isso como erro, mesmo obedecida.
- Na tamagotchi: desfazer o rebaixamento da `reuse` por esse caminho novo.
**Teste:** 4 alarmes mantidos numa história só não rebaixam; com 3 histórias, rebaixam.

### 5. História que volta do backlog guarda a base antiga (resto da falha 43)
**Visto:** corrigido o código entrar, mas o `built_on`, a integração e a worktree do sprint
anterior continuam no estado. `gone_under` barraria a entrega dela no fim.
**Correção:** quando uma história é admitida de novo num sprint (`admit`), limpar `built_on`,
`integration` e o aviso do portão, e descartar a worktree limpa (sem commits próprios). Com
commits próprios, a história recomeça como cópia (regra "recomeço guarda o histórico").
**Teste:** retirar do sprint, readmitir e conferir que a história nasce sobre a `main`.

### 6. `loompa sprint restart` ignora a pausa do painel (falha 44)
**Correção:** usar o mesmo `engine_paused(store, slug)` que a reunião já usa (ADR-0063 §4).
**Teste:** com o lock seguro e `engine.paused` como último evento, o restart roda.

---

## Onda 2 — custo e qualidade

### 7. A reescrita do relatório de métricas piora (falha 42)
**Visto:** SR-005 recusada duas vezes; a 2ª versão tinha mais afirmações sem apoio (2 → 7).
**Correção:** conferir que o brief da 2ª rodada leva a lista de afirmações sem apoio da 1ª; se
a 2ª versão piora, entregar a 1ª com as ressalvas (em vez da última) e registrar.
**Teste:** com a 2ª pior que a 1ª, a entrega é a 1ª com as ressalvas.

### 8. Testes 5–8× maiores que o produto (falha 47)
**Visto:** SB-009 trocou uma cor com 385 linhas de teste; SF-026 teve 405 de teste para 53 de
produto; a suíte do produto passou de 1593 testes. O Inspector aponta, mas não freia.
**Correção:** a proporção (ADR-0030) passa a ser um teto no plano: plano de história SIMPLE com
mais de 2 testes por critério ou "comparar a página inteira antes e depois" é recusado pela
checagem. No Inspector, testes que leem o texto da página mais de 10 vezes viram finding
bloqueante na 2ª ocorrência na mesma fábrica.
**Teste:** plano SIMPLE com teste de "página inteira" é recusado.

### 9. Comparação visual contra rota de desenho herdada (falha 53)
**Correção:** ao herdar telas, reescrever `route` do manifesto para a rota do produto (a do
critério da história), ou pular a comparação de telas cuja rota é um arquivo de desenho
(`desenho-*.html`, fora do produto).

### 10. O terminal não mostra as chaves das opções (falha 37)
**Correção:** `loompa inbox list` mostra `[opt1]`, `[skip]`… ao lado de cada rótulo, e
`inbox reply` sem `-o` numa mensagem com opções pergunta qual.

---

## Onda 3 — texto ao fundador

### 11. "um arquivo do projeto" apaga o sentido (falhas 9, 31, 38, 41)
**Visto:** "Ler a chave 'um valor do código'" no título; `assetlinks.json` e `publicacao.json`
viraram "um arquivo do projeto" num relatório sobre esses arquivos.
**Correção:** antes da troca genérica do `audit`, o escritor (Master, Analyst, Metrics, PO no
grooming) recebe a regra "name a file by its job (the domain link file, the publishing
settings), never by its path". A troca genérica fica só como rede. Títulos de história nunca
passam pela troca: o título é do fundador.
**Teste:** um relatório que cita `assetlinks.json` sai com "o arquivo de vínculo do domínio".

### 12. "As imagens abaixo mostram a página" em entrega sem tela (falha 39)
**Correção:** a frase só entra quando há screenshot anexado e a história mudou algo visível.

### 13. Mensagens da reunião (falhas 32, 34, 35)
- 32: o PO disse que a S-073 "espera a SX-002 ser aprovada", mas ela já estava aprovada. O brief
  da proposta passa a dar o estado real das telas citadas.
- 34: `/depende X Y` com Y entregue diz "Y já foi entregue, X não precisa depender dela".
- 35: depois de `/incluir`, a coluna "obs" troca o "Fora: …" do PO por "incluído por você".

---

## Onda 4 — depende de medida ou de decisão do fundador (anteriores ao SP-021)

| Item | Origem | Proposta |
| --- | --- | --- |
| Medir a Fase 20 ao vivo | Fase 20 (20.18) | Rodar `scripts/linha_de_base_fase20.py` agora (SP-019 a SP-022 = 4 sprints) e comparar com `docs/fase20-linha-de-base.md` |
| Limpeza dos fakes de teste | Fase 20 (20.19) | Precisa de cards do fundador; propor no próximo brainstorm |
| Contador "ajudou" das lições | Fase 20 | Registrar quando uma lição citada vira tarefa terminada |
| Bancada de prompts para os prompts mudados | ADR-0034/0056 | Rodar `loompa prompts compare` nos prompts do pré-voo, amend e UX mudados neste plano |
| Esforço de raciocínio por tarefa, provedor mais rápido | ADR-0061 | Medir na bancada; a escolha de modelo é gasto do fundador |
| Um lugar só para os fatos do fundador (responsável, domínio) | ADR-0061 | Decisão do fundador |
| Palavras do fundador para a fase (objetivo, critério de saída) | ADR-0062 | Hoje só no painel do produto; decidir se a reunião pergunta |
| Replanejar em tier 1 quando o plano promove a COMPLEX | ADR-0063 §1 | Deixado de propósito; o SP-022 mostrou que revisão + pré-voo em tier 1 bastaram na S-073. Manter fora |

---

## Ordem de execução e custo estimado

1. Onda 1, itens 1–6: um commit por item, cada um com teste; suíte inteira antes de cada commit.
2. Onda 2 e 3: itens 7–13.
3. ADR-0064 com as decisões; atualizar `docs/STATUS.md`.
4. SP-023 de validação com cards que exercitem: orientação do fundador duas vezes na mesma
   história (1), um card que cite tela aprovada com problema (2), uma tarefa grande de
   exploração (3), uma história retirada e readmitida (5), um relatório de métricas (7).
5. Onda 4: medir a Fase 20 depois do SP-023.

---

## Situação (18/10/2026, noite) — ondas 1 a 3 feitas, ADR-0064

Cada item com teste em `tests/test_sp022.py` (ou no arquivo citado) e a suíte inteira verde antes
de cada commit (1264 testes no fim).

| Item | Commit | Observação |
| --- | --- | --- |
| 1. Amend repetido e fora de ordem | `4ebc8ea` | tarefas repetidas retiradas em código; `task_order` separado do número; o detector de pergunta repetida passou a olhar o texto da tarefa |
| 2. Tela aprovada com problema como referência | `af8d7a2` | `cited_screens_reference` no UX (perguntas e telas); falas do fundador contam como citação; o brainstorm leva a ideia aprovada ao card. A 45 era a coluna do kanban: o ajuste já voltava ao `design`, que fica na coluna SPEC |
| 3. Worker que só lê | `4ab9674` | `worker_write_budget` = 12 (testes no meio não zeram); `writes` no evento; `worker.no_writes` no factory-health; a 2ª tentativa recebe a lista do que a 1ª leu |
| 4. Rebaixamento com evidência ruim | `c01106c` | ≥ 3 histórias, (história, problema) uma vez; `stalled`; "Voltar a valer" em Fábrica › Saúde. Na tamagotchi, a `reuse` já não fica rebaixada pela conta nova (2 histórias), então não foi preciso gravar `gate.restored` |
| 5. História readmitida | `9c59f2f` | sem commits: base limpa e worktree descartada; com commits: recomeça como cópia no mesmo sprint |
| 6. `sprint restart` com pausa | `b46898c` | |
| 7. Reescrita do relatório | `889708e` | a 2ª rodada recebe todas as afirmações apontadas; se piora, entrega a 1ª com as ressalvas |
| 8. Testes desproporcionais | `0f38f66` | teto no plano SIMPLE (2 por critério, nada de "página inteira"); leitura do texto da página > 10 vezes bloqueia a partir da 2ª história da fábrica |
| 9. Rota de desenho herdada | `7977d23`, `5de4d14` | a comparação pula a rota de desenho; reescrever a rota não foi feito (a rota do critério é texto) |
| 10. Chaves das opções | `c0a3e92` | o rich comia `[opt1]`; `inbox reply` sem nada pergunta a opção |
| 11–13. Texto ao fundador e reunião | `6b644b6` | título da história fora da troca e da auditoria; arquivo pelo papel nos prompts; fotos só com mudança visível; estado real das telas citadas; `/depende` de entregue; "incluído por você" |
| Onda 4: contador "ajudou" | `d810888` | por eventos, sem migração |

Fica para depois do SP-023, como o plano manda: medir a Fase 20, a bancada nos prompts mudados
(amend, plano SIMPLE, UX, Analyst, Metrics, Master, grooming) e o esforço por tarefa (gasto em
modelo, decisão do fundador); os demais itens da onda 4 são decisão do fundador.
