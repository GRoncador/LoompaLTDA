# Acompanhamento do SP-027 — Tamagotchi retrô (21–23/10/2026)

Sprint montado e acompanhado no papel de fundador (`/founder-sprint`), pela API do painel (:8765).
Objetivo: rodar de novo os três cards que o SP-026 não entregou (SF-030, SF-032, SF-033) sobre o
código da ADR-0065 (rodadas de correção que continuam a conversa, `c97ca14..64fa6b8`) e comparar
card a card. Pausado uma vez pelo Gustavo (21/10 → 23/10) e uma vez para uma correção ao vivo (judge,
`e1b64e3`), sempre com a linha parada; painel reiniciado com log `~/.loompa/dashboard-1023a.log`.

**Resultado:** 1 de 3 entregue (SF-032). 21/10 03:08 → 23/10 18:43 UTC; ativo 18h22 (o resto foi a
pausa pedida e o Mac dormindo). US$ 11,98 nas histórias (994 chamadas), 21 respostas do fundador,
20 bloqueios, 8 tetos de custo (7 liberados pelo Gustavo). A SF-030B ficou com o código completo e
os 1.902 testes verdes no ramo, mas voltou ao backlog: o juiz quer ~10 critérios provados abrindo a
página, e a semana não tinha mais orçamento (US$ 28,39 de US$ 30). A SF-033 voltou ao backlog porque o
jogo ainda não escolhe destinos finais (S-080 entregou só a metade); o card que falta é a SF-034.

| Card | Rota | SP-026 | SP-027 | Desfecho |
| --- | --- | --- | --- | --- |
| SF-030 → SF-030B camada de retorno | code com tela | US$ 3,78, spec 6× e plano 4×, sem DEV | US$ 8,98; spec/tela/plano aprovados por US$ 2,18; 6 de 6 tarefas | volta ao backlog no TEST (achados 127–129) |
| SF-032 falsos de teste num módulo só | code | US$ 0,46, saiu em SPEC | US$ 2,47 | **entregue** (`8877744`): 36 arquivos de teste, −704 linhas |
| SF-033 despedida por destino final | code com tela | US$ 0,58, saiu em SPEC | US$ 1,58 | volta ao backlog: depende da SF-034 (achado 119) |

## 1. Montagem

- A primeira reunião (C-071) foi aplicada sem `start_sprint` e não abriu sprint; reunião fechada não
  reabre. A segunda (C-072) propôs exatamente os três e abriu o SP-027. Erro de quem operava a API,
  não da fábrica.
- A SF-030 recomeçou como SF-030B (regra do recomeço que guarda o histórico).

## 2. Falhas e correções

### Spec e telas

- **[115 — verificado, funcionou]** Rodadas de correção da spec e do plano continuaram a conversa:
  10 eventos `round.continued` (SF-030B spec 2 + plano 2, SF-032 spec 1, SF-033 spec 3); cada volta
  levou ~1 min. A SF-030B, que no SP-026 escreveu a spec 6 vezes sem chegar à tela, teve spec, tela e
  plano aprovados em 2h e US$ 2,18.
- **[116 — média, corrigida `26c44f5`]** O portão `spec_gaps` (108) parou duas vezes por itens que não
  eram parte faltante do pedido: a SF-033 por "a regra que escolhe o destino" (que o card não pede) e
  a SF-030B por "origem das decisões", "dividir o card" e "reformular o critério 32". O PO põe
  dúvidas e preocupações na lista `missing`. Custou 2 paradas do fundador.
- **[117 — média, corrigida em parte `26c44f5`]** O 92 não pegou um corte da SF-030B que era o próprio card
  ("Congelamento gratuito com saldo…", "Bem-vindo de volta com presente…"): o texto do corte usa
  outras palavras que o título. 1 parada do fundador.
- **[118 — alta, corrigida `a3d720a`]** Na SF-033 o fundador pediu "ajustar" para ver as três cenas, e a
  segunda rodada desenhou de novo só a estrela: o modo leve limita a 1 tela e 1 estado
  (`ux.py`, `limit = 1 if mode == "light"`) e um ajuste do fundador não muda o modo. Além disso, as
  "decisões que tomei sozinho" da rodada anterior são copiadas para a nova
  (`design_gate`, `assumptions` acumuladas), mesmo depois de o fundador discordar.
- **[119 — alta, corrigida `d56bc1e`]** A SF-033 foi aceita no backlog, entrou em dois sprints e pagou
  spec e telas assumindo destinos finais que o jogo não tem: a S-080 entregou só a fatia A (histórico
  de cuidado); a fatia B (classificar e mostrar o desfecho), citada no "fora do escopo" da própria
  spec, nunca virou card. Ninguém conferiu se o que o card pressupõe existe. O fundador (eu) também
  errou duas vezes antes de olhar o código. Card que faltava criado pelo PM: SF-034.

### Reunião e backlog

- **[120 — alta, corrigida `560758e`]** Na reunião C-073, a frase do fundador "pode registrar essa
  dependência e fechar" virou `groom accept` de duas propostas de limpeza que ele nunca aceitou: ao
  aplicar, a SF-029 e a SF-018 foram canceladas. Os motivos do PO eram falsos ("o empacotamento já foi
  entregue e aprovado"). Um cancelamento por limpeza precisa de um aceite explícito do fundador,
  não da leitura que o modelo faz de uma frase.
- **[121 — média, corrigida `560758e`]** Card cancelado não tem volta pela reunião: o PO respondeu
  "devolvo as duas ao backlog" sem nenhuma operação no rascunho (afirmação falsa ao fundador). A
  SF-018 voltou como SF-035 pelo PM; o critério da SF-029 ficou só como nota, porque o PO não edita
  o texto de um card (ele pertence à SF-034).
- **[122 — baixa]** Com sprint rodando, a reunião em modo "next" respondeu duas vezes com a limpeza
  do backlog em vez do pedido do fundador ("Não há cards antigos esperando…").

### DEV e TEST

- **[123 — alta, corrigida `50ef2a2`]** Três vezes (SF-032 T4, SF-032 T8, SF-030B T5) uma tarefa parou no
  fundador depois de uma única volta no tier 2 (GLM), sem a volta no tier 1 que as tarefas anteriores
  tiveram; e a mensagem dizia "mesmo com a ajuda do especialista sênior". As tentativas parecem
  contar por história, não por tarefa. Toda volta depois da resposta do fundador foi ao tier 1 e
  terminou em 2–4 min.
- **[124 — alta, ligada a 104]** GLM-5.3-flash no Worker: terminou em laço em 16 de 24 tentativas de
  tarefa (14 delas sem escrever nada); no tier 1 foram 0 laços em 25; a T6 da SF-030B (subir a versão do
  cache) levou 39 min no GLM e 7 no GPT-6.1 Sol. Turnos de ~5 min de raciocínio oculto.
- **[125 — média]** Pedido de editar testes de outras partes chegou ao fundador de novo (109) na
  SF-032.
- **[126 — baixa]** O resumo da entrega da SF-032 dizia "nova camada de segurança" para o produto;
  o ramo só mexe em `tests/`.
- **[127 — alta, corrigida `e1b64e3`]** O juiz lia no máximo 60k caracteres do diff, repartidos por
  arquivo: o diff da SF-030B (122k, 27 arquivos) mostrava só a cabeça do arquivo de testes de 28k, e
  24 critérios falharam três rodadas por "o trecho não mostra". Agora lê até 160k inteiros (teste em
  `test_second_look.py`). Verificado ao vivo: a rodada seguinte leu 42k tokens e deixou de citar
  trechos cortados.
- **[128 — média, corrigida `8f68430`]** Com o diff inteiro, o juiz reprovou ~10 critérios porque os
  testes chamam `criarJogo`/`recalcularRetorno` direto em vez de abrir a página. O plano não pedia
  testes pela página; o juiz pede mais do que o plano mandou fazer. Ou o plano passa a pedir isso
  para critérios "quando o jogador abre…", ou o juiz aceita teste de lógica com um teste de
  página por fluxo.
- **[129 — média, não corrigida]** O conserto pós-Inspector repetiu três vezes uma correção de ~45 s
  que não mudava o achado (13 checagens de texto da página) antes de perguntar ao fundador: a volta
  não continua a conversa nem recebe o achado com o trecho que o causa.
- **[130 — baixa]** A comparação com as telas aprovadas acusa "a carcaça de ovo" como desvio: a tela
  aprovada foi desenhada sem a carcaça que o jogo tem há semanas.

### Fundador, custos e linha

- **[131 — média, ligada a 98]** A SF-030B passou do teto de US$ 1,50 cinco vezes; já estava em
  US$ 2,18 ao começar o DEV (spec, tela e plano de COMPLEX no tier 1).
- **[132 — baixa]** Depois de liberar o teto às ~05:30 de 21/10 a história só voltou a andar às
  11:43; parte foi o Mac dormindo, o resto não explicado (não investigado).
- O aviso de ranking (só 1º lugar, `64fa6b8`) funcionou: um aviso, só com mudanças de 1º lugar.
- A pausa do fundador e a reunião com a linha pausada (113/114) não foram exercitadas neste sprint.

## 3. Correções verificadas

| Commit | Exercitado? | Funcionou? |
| --- | --- | --- |
| `c97ca14`/`487253e` rodada que continua (spec, plano) | sim, 10× | sim: ~1 min por volta, sem reler arquivos |
| `8716e8d` spec com lacuna vai ao fundador (108) | sim, 3× | sim no mecanismo; falsos positivos (116) |
| `4875e30` corte com o título fica dentro (92) | sim | não pegou um corte com outras palavras (117) |
| `c495052` "fazer dentro" dá uma revisão (102) | sim | sim |
| `5dcd3ad` espera por arquivos não é dependência (111) | sim (SF-030B esperou SF-032) | sim: andou sozinha quando a SF-032 terminou |
| `401b565` re-plano vê o ramo | não houve re-plano no DEV | — |
| `15d67f3` pausa e reunião (113, 114) | não | — |
| `64fa6b8` aviso só do 1º lugar | sim | sim |
| `e1b64e3` juiz lê o diff inteiro (127) | sim | sim: 42k tokens lidos, nenhum "trecho cortado" |

## 4. Custos e tempo

- US$ 11,98 em 994 chamadas; 38,1 M tokens de entrada, 1,17 M de saída. Por entrega: US$ 11,98.
- SF-030B US$ 8,98: até o plano US$ 2,18; DEV (6 tarefas, várias no tier 1 depois do laço do GLM)
  ~US$ 4,50; TEST com 4 rodadas do juiz e consertos ~US$ 2,30.
- Ativo 18h22; espera pelo fundador 9h37 (inclui a pausa pedida); Mac dormindo 45h.
- Comparação com o SP-026 nos mesmos cards: spec+plano da camada de retorno caiu de US$ 3,78 sem
  aprovação para US$ 2,18 aprovado (−42%, e chegou ao DEV); as voltas de spec custaram ~1 min cada.
  O gasto que sobrou está no DEV (GLM em laço → tier 1) e no TEST (juiz).

## 5. Oportunidades

1. **Juiz e plano falam a mesma língua (128):** o plano deve dizer como cada critério de fluxo é
   provado (lógica ou página); o juiz julga contra isso. Hoje o juiz reprova o que o plano mandou.
2. **Tentativas por tarefa, e mensagem verdadeira (123):** cada tarefa ganha sua volta no tier 1
   antes do fundador; a mensagem só fala em "especialista sênior" quando ele rodou.
3. **Worker sem GLM ou com esforço baixo (104/124):** 16 laços em 24 tentativas e turnos de 5 min; o A/B
   de esforço ou outro modelo no tier 2 do Worker é decisão do Gustavo.
4. **Limpeza do backlog só com aceite explícito (120/121):** cancelar por limpeza exige o botão do
   fundador; e um cancelamento por engano precisa de volta (recomeçar o card cancelado).
5. **Pré-requisito do card (119):** antes da spec, conferir no código se o que o card pressupõe
   existe; e a fatia B de uma história dividida vira card ao fechar a fatia A.
6. **Ajuste de tela pede o modo que cabe (118):** um ajuste que pede mais telas muda para o modo
   completo, e as decisões que o fundador rejeitou não voltam.
7. **Conserto pós-Inspector que continua (129):** a mesma rodada que continua (ADR-0065) para o
   conserto do Inspector, com o trecho que causa o achado.

## 6. Commits desta sessão

- `e1b64e3` fix: o juiz lê o diff inteiro até 160k (127).

## 8. Depois do sprint: correções (23/10)

Pedido do Gustavo: corrigir o que mais custou e o que interrompeu o fundador, deixando só o ajuste
do teto (98) para depois. Cada correção tem um teste que falha sem ela; suíte inteira verde (1.377).

| Achado | Commit | O que mudou |
| --- | --- | --- |
| 123 | `50ef2a2` | A falha de uma tarefa sobe a escada dela (tier 2 duas vezes, depois os de cima), não os contadores da história; o texto ao fundador só cita o especialista sênior quando aquela tarefa rodou nele. |
| 120 | `560758e` | Tirar um card do backlog é proposta: só os botões "aceitar"/"manter" do fundador aplicam. Nenhum turno de modelo aceita uma limpeza, e o Master não confirma mais os cards da fábrica sozinho. |
| 121 | `560758e` | Operação `restore` na reunião: um card retirado ou juntado por engano volta ao backlog como estava (`Backlog.restore`). O PO só diz que um card voltou com essa operação. |
| 128 | `8f68430` | Regra única (`USER_PATH_RULE`) no Architect e no Worker, e em todas as variantes do A/B: critério escrito do lado do usuário é testado pelo caminho do usuário, a regra que o juiz já aplica. |
| 119 | `d56bc1e` | Regra única (`PREREQUISITE_RULE`) no redator da spec e na revisão do PO: o que a história pressupõe precisa existir no código; se não existe, vira `deferred` (card próprio), e o critério apoiado nele conta como faltando. |
| 118 | `a3d720a` | Depois de um ajuste do fundador, a rodada leve desenha quantas telas o ajuste pede (até 6, só o estado principal); as decisões que o fundador acabou de responder não voltam como "o que eu decidi sozinho". |
| 116 | `26c44f5` | A revisão da spec separa `request_gaps` (parte do pedido que ficou de fora) de `missing` (o que falta para construir); só `request_gaps` para a história e pergunta ao fundador. |
| 117 | `26c44f5` | Um corte que abre com duas palavras do título ("Bem-vindo de volta com presente…") fica dentro sem perguntar. Em parte: "Congelamento gratuito com saldo…" (uma palavra do título) ainda pergunta, porque a mesma regra com uma palavra prenderia cortes legítimos ("Finais feliz e triste" de "Destinos finais"). |

### Pendências registradas (não corrigidas)

- **98 / 131 — teto por história** (decisão do Gustavo: depois). Numa história COMPLEX a spec, a tela
  e o plano no tier 1 gastam a maior parte dos US$ 1,50 antes do DEV (SF-030B: US$ 2,18 ao começar o
  DEV; 5 paradas de teto). Caminhos: teto só do DEV, teto proporcional à complexidade, ou teto por
  etapa. Também em `docs/STATUS.md` → Known gaps.
- **104 / 124 — modelo do Worker** (decisão do Gustavo): GLM-5.3-flash em laço em 16 de 24 tentativas.
- **129** — conserto pós-Inspector que repete a mesma correção sem continuar a conversa.
- **122, 125, 126, 130, 132** — baixas/médias, descritas no §2.

## 7. Decisões do fundador neste sprint

- Gustavo: teto semanal +US$ 5 (US$ 25) e depois US$ 30; teto da SF-032 liberado 1×; da SF-030B 4×;
  SF-033 de volta ao backlog e card do passo que faltava (SF-034); SF-030B de volta ao backlog
  em vez de ultrapassar a semana; pausa da linha de 21/10 a 23/10.
- Como fundador (eu): regras do saldo de congelamento (1 por semana, renova na segunda, não acumula,
  é do pet atual); tela da SF-030B aprovada; tela da SF-033 aprovada com nota (o que foi um erro, ver
  119); SF-032 incluir os seis testes de outras partes; "tentar de novo" nas paradas de DEV/TEST.
