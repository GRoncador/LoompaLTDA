# Acompanhamento do SP-031 — tamagotchi-retro (27/10/2026)

Sprint curto para refazer SF-036 (sprites das três espécies novas) e SF-038 (escolher espécie e
carcaça ao começar um pet novo), as duas partes da Edição Colecionador que vêm antes do lançamento,
depois das correções 154-156. Fechado com **0 de 2 entregues**: as duas voltaram ao backlog.

## 1. Resultado

| História | Rota | Custo | Desfecho |
|---|---|---|---|
| SF-036 | código | US$ 11,53 no total (US$ 3,21 neste sprint) | retirada a US$ 11,38 (decisão do Gustavo: adiar e investigar) |
| SF-038 | design + código, 32 critérios, 9 tarefas | US$ 2,74 | retirada depois da revisão do fluxo, para servir de teste do fluxo novo |

Sprint: US$ 5,19 (janela do sprint), 533 chamadas, 17 h 25 de duração, 9 h 31 de modelo, 8 bloqueios,
3 h 37 de espera por respostas do fundador. A SF-038 teve 15 retrabalhos, 7 h de modelo e
ferramentas e só 1 de 9 tarefas concluída.

## 2. Falhas e oportunidades (continuando a numeração)

- **[164 — média, corrigida `6836e89`]** A previsão de custo de uma história que volta ao backlog
  somava o gasto do sprint anterior.
- **[165 — alta, tratada pela P1 `9200a61`]** SF-036 continuou cara depois das três correções
  (~US$ 9,61 de Programador em 334 chamadas); retirada.
- **[166 — média, corrigida `305f9f3`]** Falta de crédito (402) contada ao fundador como "limite de
  uso por alguns minutos" e tentada em modelos mais fortes na mesma conta vazia.
- **[167 — baixa, corrigida `c84d646`]** O aviso dizia que a S-072 dependia da SF-038 e que a
  resposta "destrava as duas": o vínculo existe, mas a S-072 estava no backlog, sem esperar nada.
- **[168 — baixa, não corrigida]** A retirada da SF-036 foi recusada porque a SF-038 dependia
  dela; precisou de `/depende` numa reunião. O botão "Deixar para depois" (157, `4808f17`) também
  respeita a regra.
- **[169 — baixa, meu]** Retomei a linha logo depois de um commit de reunião que tinha falhado; a
  SF-036 começou uma tarefa (~US$ 0,15). Conferir o commit antes de retomar.
- **[170 — baixa]** A 1ª rodada de telas da SF-038 trocou a carcaça do ovo; a 2ª manteve.
- **[171 — média, corrigida `305f9f3`]** Chave da OpenRouter no limite de gasto dela (403) contada
  como "instável".
- **[172 — alta, corrigida `8397d7e`]** A compactação apagou o texto de quatro arquivos e o
  bloqueio de leituras proibiu relê-los; o Programador perguntou ao fundador.
- **[173 — alta, corrigida `5ed27f8`]** As 9 tarefas citavam o mesmo arquivo de teste e a T1 era
  cobrada pelos 31 testes do plano: 9 voltas, 11 arquivos, 7 h.
- **[174 — média, corrigida `8ce413d`]** A pausa recomeçava a tarefa do zero.
- **[175 — baixa, corrigida `67e483a`]** A pausa aparecia como erro nos bastidores.
- **[176 — baixa, corrigida `ce65e6c`]** Três propostas de teste de modelo numa tarde, cada uma
  logo depois de um "Agora não", que valia como "nunca".
- **[177 — alta, corrigida `3bad2da`, `3ada6a1`]** Suítes de 64 s esperando até 900 s: um processo
  deixado por um teste segurava a saída; uma vez a linha ficou 44 min parada.
- **[178 — média, corrigida `3bad2da`]** O aviso "[time]" vinha em todo resultado, em tempo de
  relógio, e empurrava o modelo a parar.
- **[179 — alta, corrigida `3bad2da`, `3ada6a1`]** Regressões escondidas atrás de uma tarefa
  posterior que "adapta" o arquivo de teste (T1 fechou com `.botao-fisico` duplicada).
- **[180 — baixa, corrigida `3a92153`]** O card dizia "Rodada 34" com o rastro na 14 (somava as
  passadas da tarefa).
- **[159, revisto]** Não era defeito: as imagens da entrega estavam em `images`, eu li `screens`.

## 3. O que foi construído neste sprint (painel e fábrica)

- Card: barra da vida inteira da história com cores por fase e hover por passo, tokens ao vivo,
  "Tarefa 1/9 · Rodada N (revisão própria)", tag de tier, esforço, retrabalhos, tempo rodando, custo
  âmbar/vermelho, ativo enquanto uma ferramenta roda.
- Bastidores como CLI: bloco "agora" com o texto inteiro da chamada, saída do terminal ao vivo,
  pensamento de cada rodada guardado, passos com erro que abrem, totais fixos no rodapé.
- Phoenix ligado por padrão (ADR-0023 emendada), botão Rastros.
- Coluna "na casa" e custo do benchmark com a conversão passo a passo.
- A revisão do fluxo (`docs/revisao-fluxo-tarefas-2026-10-27.md`) e as propostas P1-P7, todas
  feitas: divisão de histórias grandes (P1), continuação no limite de chamadas (P2), portão de lista
  fechada (P3), critérios reprovados viram tarefas (P4), regressões nomeadas (P5), concessões de
  custo crescentes (P6), o Arquiteto responde perguntas técnicas (P7); e 21.1-21.3, 160.

## 4. Próximo passo

Uma sprint só com a SF-038 como teste do fluxo novo: a spec deve ser dividida (32 critérios), e o
resultado se compara com o histórico dela (US$ 2,74, 15 retrabalhos, 1/9 tarefas em ~7 h) e com as
médias da revisão do fluxo (14 histórias, US$ 59,90, 153 retrabalhos). Os dois prompts novos (a
divisão e a decisão do Arquiteto) ainda não foram medidos na bancada: não há chamadas reais deles.
