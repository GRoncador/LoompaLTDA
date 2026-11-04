# Acompanhamento do SP-039 — tamagotchi-retro (03–04/11/2026)

Sprint montado a partir de um brainstorm com o objetivo de ocupar o máximo de Loompas, para o
Gustavo ver o escritório novo funcionando ao vivo. **4 de 4 entregas:**

- SF-058: dia e mês do aniversário no cartão do apelido.
- SF-059: a festa de aniversário na tela LCD.
- SF-061: a tela própria do Guia de cuidados.
- SD-007: a página de Privacidade reescrita para a nova decisão.

Trabalharam no sprint o PM, o PO, o Analyst, o Compliance, o UX, o Architect, o Worker, o
Inspector, o Metrics, o Deployer, o Diretor e o Wonka.

**Custo das histórias: US$ 6,95** (SP-037: US$ 1,64), US$ 1,74 por entrega:

- 13h38 de trabalho ativo, em 37 h de relógio;
- 11h17 com o Mac dormindo (bateria em 1%, das 02:01 às 13:19);
- 4h13 da SF-059 esperando a SF-058 (dependência).

O orçamento semanal de US$ 5 acabou no meio do sprint (17:50). O Gustavo subiu o teto para
US$ 10, e a semana fechou em US$ 9,27.

Três defeitos da fábrica pararam ou encareceram o sprint. Os três foram corrigidos com a esteira
pausada (pare, corrija, retome):

1. **Uma tarefa encaixada fora de ordem foi cobrada pelos testes de tarefas ainda abertas**
   (268). A SF-059 parou depois de 3 passadas e cerca de 1 h.
2. **Um erro de rede ao acordar o Mac pôs o MiMo de castigo** e jogou o Worker no Claude Haiku,
   pelo mesmo OpenRouter (271).
3. **Uma parte adiada que nomeava uma carta do próprio sprint** virou pergunta ao fundador (259).

## 1. Resultado

| História | Rota | Custo | Desfecho |
|---|---|---|---|
| SF-061 | código (página nova) | US$ 0,68 | **entregue** (CONCERNS). 3 perguntas de UX respondidas. O dev levou 1h14, 1 h só no T2 ("acrescentar ao pre-cache"), com 40 rodadas de autoverificação e 24 de consolidação (265). O Inspector pegou 24 testes de texto da página (266), a falta do caso de 390 px e helpers duplicados, e uma rodada de correção resolveu. As capturas mostram o onboarding do ovo, não a página nova (267) |
| SF-058 | código | US$ 1,95 | **entregue** (CONCERNS) depois de um FAIL (teste alto, arquitetura, UX médio). 2 perguntas de UX. A minha correção do texto de ajuda não reescreveu o critério 1, e a revisão de design me perguntou de novo (264). Esperou a SF-061 no portão do plano (mesma página). 141 chamadas do Worker rodaram no Haiku depois de um laço de raciocínio do MiMo (272). Aprovei pelo diff (11 arquivos, todos do escopo); a captura mostrava o onboarding outra vez |
| SD-007 | documento | US$ 0,25 | **entregue** (CONCERNS). Passou 2 centavos da previsão de documentos (US$ 0,19) e eu mandei seguir. Conferi o texto: não declara a contagem de cuidados esquecidos (ainda não existe no jogo), só os contadores atuais. Uma pergunta já respondida voltou como "parte adiada" (263) |
| SF-059 | código | US$ 4,07 | **entregue** depois de 14 tarefas, uma parada por defeito da fábrica (268) e uma rodada de correção visual (2 achados de UX). A nota recomendava "Pedir ajustes" porque a captura de comparação mostrava a tela de escolha do ovo (267). Rodei `node --test tests/festa.test.js`: 37 de 37 verdes, nenhum pulado, inclusive 4 casos no Chrome ("Parabéns, Ana!" na tela em 15/11). Aprovei |

**Por papel** (2 dias):

| Papel | Custo | Chamadas |
|---|---|---|
| Worker | US$ 5,66 | 1.507 |
| Architect | US$ 0,56 | |
| UX | US$ 0,41 | |
| Analyst (`product`) | US$ 0,16 | |
| Inspector | US$ 0,15 | |
| PO | US$ 0,10 | |
| Wonka | US$ 0,04 | |
| PM, Compliance, Metrics e Diretor | US$ 0,05 juntos | |

**Por modelo:**

| Modelo | Custo | Parte | Chamadas | Cache |
|---|---|---|---|---|
| MiMo v2.6 Flash | US$ 4,88 | 68% | 1.615 | 67% |
| MiMo v2.6 Pro | US$ 1,05 | 15% | | |
| **Claude Haiku 5.5** | **US$ 0,86** | **12%** | 167 | 45% |
| DeepSeek v4.1 Flash | US$ 0,34 | 5% | | |

O Haiku entrou só como reserva, depois de castigos de 1 h e de 5 min ao MiMo (272, 271).

**Sprint em números:**
- 13 paradas e 17 respostas do fundador;
- 10 rodadas de revisão e 4 retrabalhos;
- 2 escaladas ao tier 1, nenhum replanejamento.

## 2. Achados (numeração global, a partir do 259)

| # | Sev. | Achado | Status |
|---|---|---|---|
| 259 | média | A spec da SF-059 deixou "para depois" uma parte que era a SF-058, carta do mesmo sprint e dependência dela. O fundador foi perguntado se queria criá-la de novo | corrigida 8241594 (`record_deferred` ignora partes que nomeiam carta aberta) |
| 260 | baixa | A SF-059 e a SD-007 começaram a spec enquanto a dependência delas (SF-058) ainda estava em spec. O portão do plano segurou depois | não é defeito: pela ADR-0021 as specs de uma cadeia andam em paralelo e a trava fica antes do plano |
| 261 | baixa | A nota da tela da SF-061 dizia que os números ficavam "no próprio texto", mas a tela desenhada já tinha a caixa no topo que o fundador pediu. O resumo da nota estava velho | não é defeito: as duas coisas valem (quadro no topo e números repetidos no texto) |
| 262 | baixa | Nota ao fundador com "a fundadora", supondo gênero | corrigida dfeba68 (o texto ao fundador troca as formas femininas por "o fundador", como a fábrica escreve) |
| 263 | média | SD-007: o fundador respondeu onde falar da contagem (com a carta que a mede, SF-062). A spec voltou a perguntar o mesmo como parte adiada, sem id de carta no título, e por isso a 259 não pegou | corrigida 3ec3b7a (parte adiada que cita o título de uma carta aberta é dela) |
| 264 | média | SF-058: o ajuste do fundador mudou o texto de ajuda, mas o critério 1 continuou com as palavras antigas. A revisão de design acusou a diferença e perguntou de novo | corrigida 60a0859 (a revisão das telas recebe os pedidos do fundador, que valem mais que o critério) |
| 265 | média | Chamadas lentas do MiMo Flash: 10 a 18 min em uma só, 8 acima de 5 min só na SF-059. Autoverificação e consolidação sem teto de rodadas (SF-061 T2: 40 + 24 rodadas em 1 h; SF-059 T2: 71 min) | não corrigida: vem de raciocínios de 20 a 50 mil tokens por chamada e de provedores lentos do OpenRouter (Io Net, 22 tokens/s). Mexer no esforço pede medição na bancada antes (memória de esforço) |
| 266 | média | Testes que conferem o texto da página foram escritos apesar da regra; só o Inspector pegou (SF-061, 24 casos) | corrigida eef0ad2 (a autoverificação do Worker usa a mesma regra do Inspector) |
| 267 | média | As capturas das entregas mostram o onboarding do ovo, não a tela entregue (SF-061, SF-058, SF-059). Na SF-059 isso fez a nota recomendar "Pedir ajustes" numa entrega certa, mesmo depois de o Inspector pedir que a página abrisse no estado da tela aprovada | corrigida 62e7ece (o UX completa o setup a partir do código construído e grava no manifesto aprovado; tela não alcançada não vai ao Worker; a entrega mostra a tela no estado aprovado) + regra no prompt do UX |
| 268 | **alta** | SF-059: o T4 travou e o portão de listas fechadas encaixou o T8 e o T9 (adaptar testes antigos), que rodaram **antes** dos T4–T7 abertos. O T9 só *rodava* `tests/festa.test.js` na cláusula "— verificação:", mas a checagem de rastreabilidade o tratou como arquivo escrito por ele e cobrou os 12 nomes de teste do plano. `shared_later` só adiava para tarefas de número maior. Foram 3 passadas (1 escalada ao Pro), cerca de 1 h e US$ 0,5, até a história parar | corrigida ec7c660 (tarefa aberta de número menor também adia; a cláusula de verificação não conta como escrita; o mesmo vale para `later_tests`) |
| 269 | baixa | O plano da SF-059 tinha um "а" cirílico em "festа" (critérios 1, 7 e 12): nenhum teste com letras latinas casaria. O Worker depois copiou o nome cirílico num teste | corrigida ec7c660 (comparação) e 8c842cb (toda resposta de modelo sai com palavras mistas em letras latinas) |
| 270 | média | O Wonka diagnosticou errado a parada da 268 ("o plano cortado não diz onde ver o resto") e a nota foi para todas as caixas. A causa era a cobrança da 268, e os nomes estavam na mensagem da autoverificação. A opção recomendada ("Seguir com a correção sugerida") mexeria no plano sem necessidade. Respondi "Tentar novamente" depois de corrigir | corrigida bad315b (o Wonka lê o que a autoverificação cobrou e a ordem real das tarefas) |
| 271 | média | O Mac acordou sem rede: um ConnectError no MiMo, com reserva pronta, foi para o Haiku sem nova tentativa e pôs o MiMo de castigo por 5 min. O Haiku passa pelo mesmo OpenRouter, custa cerca de 10× e estava sem cache: US$ 0,13 em 40 s até eu pausar | corrigida 2d64566 (sem conexão nenhuma, com reserva no mesmo provedor, tenta de novo o mesmo modelo e não põe ninguém de castigo) |
| 272 | média | Um laço de raciocínio do MiMo Flash (e depois do Pro) na SF-058 deixa o modelo por último para o papel durante **1 h** (`RUNAWAY_REST_S`). O Worker rodou 141 chamadas no Haiku: US$ 0,68, cerca de 35% da SF-058 | corrigida 6cc7303 (castigo só a partir do 2º laço na mesma hora) |
| 273 | média | `tests/festa.test.js` ficou com 1.582 linhas para cerca de 600 de produto. O corte pedido no T12 (1.042 linhas de teste para 523 de produto) não segurou: as tarefas seguintes voltaram a crescer o arquivo | corrigida 8c3fa70 (corte na última tarefa aberta, e de novo uma vez se o primeiro não encolheu) |
| 274 | baixa | Resumo da entrega da SF-059 errado ("o pet aparece no ovo", "nome do bichinho, velinhas") e "aprovada com um risco aceito por você", sem nenhum risco aceito pelo fundador | corrigida 2ab1eea (WAIVED diz que o risco espera a decisão do fundador; ressalvas listadas pelo código) |
| 275 | baixa | Mensagens do portão de listas fechadas na SF-059 dizem "o plano acrescenta Kiki", um valor que não é desta história | corrigida 7da2895 (a regra lê o plano para saber o que é dado de teste) |
| 276 | baixa | `loompa costs` quebrava antes de imprimir qualquer coisa: importava `MIN_TASKS`, removido em dcf2b19 (25/10), e nenhum teste rodava o comando | corrigida 1970d64 (+ teste) |
| 277 | baixa | `test_hygiene.py::test_the_worker_fixes_a_test_that_wrote_into_the_repository` falha às vezes: com `-n auto` e uma vez sozinho. Passou nas 7 vezes em que rodei de novo | não corrigida: não reproduzi em 25 repetições nem nas 4 últimas suítes inteiras. Hipótese sem prova: um `git` que falha sob carga devolve lista vazia |
| 278 | **alta** | Aprovei a SF-059 com uma regressão. Correndo atrás das duas ressalvas de UX (que vinham da captura no estado errado, 267), o Worker mudou o início do jogo: com o aniversário gravado e sem jogo salvo, o jogo pula a escolha da espécie e a animação do ovo. O Inspector marcou ARCH-1 como alta (WAIVED) e o Deployer escreveu "Não recomendo aceitar assim", mas a nota cortava em 1.200 caracteres e as duas coisas ficaram de fora. Está no `main` da tamagotchi (77d4078) | corrigida na fábrica 2ab1eea (nota inteira, ressalvas e "posso aceitar?" primeiro) e 62e7ece (ressalva de captura nunca vai ao Worker). O jogo precisa de uma carta de correção: espera a decisão do Gustavo |

## 3. Correções verificadas

As correções feitas depois do sprint (04/11, a pedido do Gustavo) estão na coluna Status da
seção 2. Ainda não foram vistas ao vivo: o próximo sprint deve exercitar a captura no estado
aprovado (267), a nota de entrega inteira (278) e o castigo por laço (272).

| Commit | Exercitada? | Funcionou? |
|---|---|---|
| 8241594 parte adiada que nomeia carta aberta | sim, no reinício da SF-059 | sim: a SF-058 não voltou como pergunta. A 263 mostra o limite (título sem id de carta) |
| ec7c660 rastreabilidade de tarefa fora de ordem | sim, na volta da SF-059 | sim: o T9 fechou em 8 min. Depois o T14 (casos de navegador) foi cobrado pelos nomes que eram dele, e com razão: escreveu e passou |
| 2d64566 sem rede não põe castigo | em parte | depois da volta foram 166 chamadas no MiMo e nenhuma no Haiku. Não houve nova queda de rede para exercitar o caminho |
| 1e0476e escritório: quem trabalha volta à mesa | sim, no painel | sem nova queixa do Gustavo |
| 687b4e8 + f22ce8d escritório: chamada = trabalho, luzes com atividade | durante o sprint | sem queixa |
| 1ac21a5 relatório antes do Wonka (SP-037) | sim | o relatório saiu 1 min depois do fechamento (14:16 → 14:17 UTC) |

## 4. Erros meus

- Disse ao Gustavo que o limite por história era US$ 1. O limite é a previsão das entregas
  parecidas (p90: US$ 5,30 para código, em 21 entregas); o US$ 1 só vale sem histórico.
  Corrigi na mesma conversa.
- **Aprovei a SF-059 com uma regressão (278).** A nota recomendava "Pedir ajustes" e eu achei que
  era só pela captura errada. O primeiro parágrafo dizia "sem passar de novo pela tela de escolha e
  pela animação de chocar o ovo", e eu li isso como erro de resumo. Antes de aprovar uma entrega
  que a nota manda segurar, conferir as ressalvas da revisão no estado da história (`qa_findings`).
- Aprovei a SF-058 só pelo diff, porque o render local foi bloqueado pela permissão. Na SF-059
  rodei os testes do jogo antes de aprovar, que é o que vale fazer quando a captura não mostra
  a entrega (267).

## 5. Oportunidades de otimização

- **Castigo de 1 h por um laço (272):** custou mais que o próprio laço. Opções:
  - castigar só pela tarefa ou passada em curso;
  - passar ao próximo modelo barato do tier antes do reserva caro;
  - encurtar o castigo quando o reserva custa várias vezes mais.
- **Velocidade (265):**
  - teto de rodadas para autoverificação e consolidação;
  - prazo menor por chamada no MiMo Flash, porque uma chamada de 17 min não volta melhor que
    duas de 2 min.
- **Sprint em fila:** o portão do plano pôs as 4 cartas em fila (mesma página). A SF-059 esperou
  4h13. Num sprint de 4 cartas que tocam a mesma tela, o PO poderia propor a ordem desde a
  reunião, ou a spec da que espera só começar quando a dependência chega ao plano (260).
- **Capturas da entrega (267):** semear o save da tela aprovada antes da captura. A
  recomendação errada da SF-059 vem daí.
- **Testes inchados (273):** o corte por tamanho precisa valer para as tarefas seguintes do mesmo
  arquivo, não só para a tarefa em que dispara.
- **Mac na tomada:** 11 h de esteira parada com o Mac dormindo por bateria. Não é defeito da
  fábrica, mas o painel poderia avisar no inbox quando acorda de um sono longo com sprint
  aberto.
