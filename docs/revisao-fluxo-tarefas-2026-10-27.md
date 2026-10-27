# Revisão do fluxo das tarefas — onde a fábrica gira sem progredir (27/10/2026)

Pedido do Gustavo em 27/10, durante o SP-031: as últimas histórias, sobretudo as complexas,
tiveram problemas sérios e custaram muito. Objetivo: achar os lugares que geram retrabalho e os
"buracos de minhoca" que não fazem a tarefa andar. Princípio (do Gustavo): o fluxo sempre progride,
detecta os erros e dá ao agente o que ele precisa para superá-los, sem laço de retentativas e sem
gasto desnecessário.

Base: as 14 histórias dos sprints SP-024 a SP-031 da tamagotchi (eventos, uso e rastros).

## 1. Os números

| História | US$ | Critérios | Tarefas | Execuções de tarefa | Não concluídas | Devolvidas pelo "pronto" | Retrabalhos | Perguntas | Revisor |
|---|---|---|---|---|---|---|---|---|---|
| S-112 | 2,37 | 22 | 6 | 11 | 1 | 1 | 10 | 6 | C |
| S-080 | 2,57 | 26 | 6 | 13 | 2 | 1 | 8 | 3 | F F C |
| SF-024 | 0,94 | 11 | 8 | 15 | 6 | 2 | 12 | 3 | C C |
| SB-012 | 1,23 | 6 | 5 | 5 | 0 | 2 | 3 | 0 | C |
| SF-030 | 3,78 | 47 | 10 | 6 | 1 | 0 | 9 | 10 | (retirada) |
| SF-032 | 2,47 | 9 | 8 | 19 | 8 | 0 | 14 | 5 | F F P |
| **SF-030B** | **14,44** | 33 | 8 | **40** | 8 | 3 | **30** | **17** | **9 F**, C |
| SF-034 | 2,43 | 20 | 4 | 5 | 0 | 3 | 6 | 4 | F C |
| SB-013 | 0,81 | 5 | 2 | 4 | 0 | 1 | 2 | 1 | F C |
| SF-033 | 5,30 | 10 | 7 | 9 | 1 | 2 | 15 | 11 | C C |
| SF-031 | 6,27 | 11 | 7 | 9 | 1 | 2 | 5 | 2 | P |
| **SF-036** | **11,53** | 22 | 5 | 13 | 1 | 2 | 9 | 5 | F (retirada) |
| SF-037 | 3,02 | 12 | 6 | 11 | 0 | 3 | 15 | 9 | 4 F, C |
| SF-038 | 2,74 | 32 | 9 | 14 | 1 | 6 | 15 | 8 | (em andamento) |
| **Total** | **59,90** | | ~91 | **174** | **30** | **28** | **153** | **83** | 20 F |

- Das 174 execuções de tarefa, 92 terminaram; 30 bateram no limite de 40 chamadas de ferramenta,
  30 pararam com pergunta, 5 deram erro, 17 foram pausas.
- O programador gastou US$ 37,78 dos US$ 59,90; US$ 10 em passadas que não terminaram
  (US$ 4,60 no limite, US$ 4,42 paradas com pergunta, US$ 0,97 em laço).
- A checagem de "pronto" devolveu tarefas 85 vezes; **70 delas por rastreabilidade**.
- O Revisor reprovou 20 vezes (9 só na SF-030B; 4 delas com a suíte vermelha).
- As histórias caras são as grandes: as de mais de 20 critérios custaram 4-6x as de até 12.

## 2. Os buracos de minhoca, do maior para o menor

| # | Buraco | Evidência | Situação |
|---|---|---|---|
| B1 | **Histórias grandes demais.** Specs de 20-47 critérios viram planos de 8-10 tarefas que escrevem no mesmo arquivo de teste e mexem nos mesmos arquivos; tudo o que vem depois (rastreabilidade, revisão, testes, custo) multiplica | SF-030 47 critérios (retirada), SF-030B 33 (US$ 14,44, 9 reprovações), SF-038 32, S-080 26, SF-036 22 (US$ 11,53) | proposta P1 |
| B2 | **Rastreabilidade cobrada na tarefa errada.** Um teste planejado num arquivo que várias tarefas escrevem era cobrado já na primeira; a tarefa voltava sem poder cumprir e tentava fazer a história inteira | 70 devoluções; SF-038 T1: 9 voltas, 11 arquivos, 7 h | **corrigida** `5ed27f8` |
| B3 | **Tarefa no limite recomeça do zero.** Uma passada que bate nas 40 chamadas enquanto ainda escreve (sem laço) recomeça com conversa nova e relê tudo | 30 tarefas não concluídas, US$ 4,60 nessas passadas, 34 retomadas a partir das sobras | proposta P2 |
| B4 | **Pausa recomeçava a tarefa** | todas as pausas do SP-031 | **corrigida** `8ce413d` |
| B5 | **Testes que fixam listas inteiras do produto + portão "lista fechada".** Cada história precisa editar 4-6 testes antigos que comparam a lista completa de elementos da página, do cache, dos botões; o portão obriga o plano a incluir essas edições, às vezes por engano | 52 alarmes; 14 tarefas criadas por ele travaram; SF-038: "carcaca999" (dado de teste) mandado para a lista do produto | proposta P3 |
| B6 | **Revisão que reprova em série.** Com dezenas de critérios reprovados, cada passada de correção resolve poucos | SF-030B: 9 FAIL, critérios reprovados 33→32→26→25→24→22 | proposta P4 |
| B7 | **Suíte que trava até 900 s sem dizer onde** | SF-038: 5 de 13 execuções, ~70 min | **corrigida** `3bad2da` |
| B8 | **Avisos que empurram o modelo a parar** ("[time]" em todo resultado, "não é seu, pare") e **regressões escondidas atrás de uma tarefa posterior** | SF-038 T1 fechou com `.botao-fisico` duplicada; T2 parou 45 min depois por essas falhas | **corrigida** `3bad2da` (critério ao modelo); comparação com a suíte base: proposta P5 |
| B9 | **Paradas por custo previsto em série** | 17 paradas; SF-030B parou 7 vezes | proposta P6 |
| B10 | **Compactação + leituras fechadas** deixavam o modelo sem o texto | SF-038 perguntou ao fundador | **corrigida** `8397d7e` |
| B11 | **Falta de crédito tratada como instabilidade** e tentada 3x em modelos mais fortes na mesma conta | SP-031, 3 avisos | **corrigida** `305f9f3` |
| B12 | **Perguntas técnicas ao fundador** (83 bloqueios; 24 de telas são esperados, o resto não deveria chegar a ele) | persistent_failure 11, question 14, spec_gaps 6, deferred 6 | parte corrigida acima; proposta P7 |
| B13 | **Contexto que cresce sem limite** | SF-036: 126 mil → 640 mil tokens por chamada | planejada (Fase 21.1) |

## 3. Propostas

- **P1 — tamanho de história.** Na revisão da spec, acima de 15 critérios (ou de 6 tarefas no
  plano), o PO divide em histórias encadeadas antes de planejar, cada uma entregável sozinha. Uma
  história é medida pelo que entrega, e 30 critérios são três entregas.
- **P2 — continuar a tarefa que bateu no limite.** Se a passada terminou no limite de chamadas
  escrevendo (houve escrita e nenhum laço), a próxima continua a mesma conversa com um orçamento
  novo, uma vez; só o laço recomeça com conversa nova e o diagnóstico.
- **P3 — testes de lista fechada.** No produto: um card de dívida técnica para trocar os testes
  que comparam listas inteiras por asserções do que importa (o elemento existe, o atributo certo).
  Na fábrica: o portão não dispara para valores que o plano declara como dado de teste, e uma tarefa
  travada por obedecer o portão pesa mais para rebaixá-lo.
- **P4 — revisão em série.** Na 2ª reprovação com 5 ou mais critérios reprovados, em vez de outra
  passada de correção, o Arquiteto replaneja os critérios reprovados como tarefas.
- **P5 — regressão é de quem a causou.** Antes da 1ª tarefa, guardar o resultado da suíte; uma
  falha num teste que passava antes é regressão da história e se conserta na tarefa que a causou,
  esteja o arquivo com a tarefa que for.
- **P6 — custo previsto.** Prever pelo tamanho (critérios, tarefas, complexidade), não só por
  histórias parecidas; depois que o fundador libera, a próxima parada só num patamar bem acima
  (por exemplo +50%), não a cada pequeno aumento.
- **P7 — pergunta ao fundador só quando é decisão dele.** Toda pergunta de bloqueio passa antes
  por uma checagem: se é sobre a fábrica (ler arquivo, teste de outra tarefa, ferramenta, provedor),
  vai ao Ops ou ao Arquiteto, nunca ao fundador.

Ordem sugerida, pelo custo que cada uma evita: P1, P2, P4, P5, P3, P6, P7.

## 4. Situação no fim de 27/10 (uma pausa só, pedido do Gustavo)

| Item | Situação |
|---|---|
| B7 a fundo: o executor esperava a saída fechar, e um processo deixado por um teste a segurava (900 s, e uma vez 44 min) | corrigida `3ada6a1`: termina com o comando e avisa o que ficou rodando |
| P2 | feita `8d2df8d` |
| P3 (portão) | feita `e36168e`; o card de dívida técnica do produto para os testes de lista fechada fica para o fundador decidir |
| P4 | feita `6836e89` (a parte de "ferramenta quebrada" saiu: eram suítes vermelhas, leitura minha errada) |
| P5 | feita como informação ao modelo `3ada6a1`: quais falhas passavam antes da história |
| P6 | feita `9a9b25d` (e a base do teto ao voltar do backlog, `6836e89`) |
| P1 | **não feita**: dividir história exige prompt novo (bancada), criação das filhas encadeadas e o destino da história em andamento; vira ADR própria como próximo passo |
| P7 | coberta nos casos que chegaram ao fundador (B2, B8, B10, B11, conflito com opções); um filtro geral de "pergunta técnica" fica junto com a P1 |
