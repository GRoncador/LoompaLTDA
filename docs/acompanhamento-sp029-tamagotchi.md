# Acompanhamento do SP-029 — Tamagotchi retrô (25/10/2026)

Sprint montado e acompanhado no papel de fundador (`/founder-sprint`), pela API do painel, para
ver ao vivo as correções feitas depois do SP-028 (129, 134, 139–144, `a124577..a8eda28`) e rodar a
SF-033, liberada pelos dois desfechos da SF-034. Teto semanal levado de US$ 42 a US$ 52 pelo
Gustavo antes do início (restavam US$ 4,57 na semana).

**Resultado:** 2 de 2 entregues. SF-031 (casca dividida em módulos) e SF-033 (cenas de despedida
"bem cuidado" e "descuidado"). US$ 9,99 no sprint, 727 chamadas, 10 respostas do fundador,
7 bloqueios, 1 pedido de ajuste, **0 escaladas**, 0 replanos. Ativo 6h46; esperando o fundador
10 min. A versão principal ficou verde depois dos dois merges.

| Card | Rota | Custo no SP-029 | Desfecho |
| --- | --- | --- | --- |
| SF-031 dividir `src/casca.js` | code, COMPLEX | US$ 6,27 | entregue; PASS na primeira, 0 achados |
| SF-033 cenas de despedida | code com tela, COMPLEX | US$ 3,72 (US$ 5,11 no total do card) | entregue depois de 1 ajuste do fundador |

## 1. Correções verificadas

| Correção | Exercitada? | Funcionou? | Evidência |
| --- | --- | --- | --- |
| 134 pausa sobrevive ao reinício (`a124577`) | sim | **sim** | pausa → `paused` + `in_flight` vazio → painel reiniciado voltou `paused`; Play limpou `.loompa/engine.paused` |
| 139 espera da pausa não cai no reinício (`30711f6`) | sim | sim | `until … && restart`; o reinício só rodou depois de `PAUSED_EMPTY` |
| 142 suíte do `main` com dependências (`b6363f3`) | sim | **sim** | `line.checked` verde depois dos merges da SF-031 (01:57) e da SF-033 (05:48); no SP-028 o mesmo caso ficou vermelho |
| 144 herança de telas (`a494cf0`) | sim | **sim** | SF-033 comparou só as próprias 2 telas, nas 2 larguras (`compared: 4`), nada da S-079/S-080 |
| 141 lacunas + partes para depois numa parada (`87679db`) | em parte | — | parou por lacunas, mas a spec não deixou partes para depois: a junção não teve caso |
| 140 card restaurado volta na revisão da spec (`9577990`) | não | — | nenhum card restaurado neste sprint |
| 129 conserto pós-Inspector continua a conversa (`a8eda28`) | não | — | nenhum FAIL do Inspector (PASS e CONCERNS); o ajuste do fundador não continua de propósito |
| 143 regra do caminho do usuário + pular sem a ferramenta (`a8c088e`) | não visto | — | nenhum teste novo importou a ferramenta do navegador no topo |
| 133/135–138 (SP-028) | indireto | sim | nenhum recomeço como cópia, nenhum card reclassificado |

Outros comportamentos bons vistos ao vivo:
- Depois de o fundador aprovar as telas de dois desfechos, a fábrica reescreveu sozinha 8 critérios
  da spec de "estrela/fuga/velhice" para "bem cuidado/descuidado" (`spec.criteria_revised`).
- O plano da SF-033 viu a sobreposição com a SF-031 em `src/casca.js`, criou a dependência e
  esperou o merge (`plan.overlap`, `backlog.depends`); refez o plano sobre os módulos novos.
- Rodadas que continuam (ADR-0065): spec e plano continuaram a conversa 4 vezes.

## 2. Falhas e oportunidades

- **[147 — média, corrigida `ec76361`]** O conceito antigo da SF-033 (três destinos: estrela, fuga,
  velhice) voltou três vezes mesmo com nota do fundador no SP-028: na pergunta antes das telas
  ("três finais", exemplo "virou uma estrela"), na primeira rodada de telas ("conforme as telas já
  aprovadas") e na revisão das telas (3 "problemas" por não ter três cenas). Causa: as telas
  aprovadas da rodada antiga da própria história continuam valendo como contrato e a spec foi
  escrita a partir delas. Uma correção de produto do fundador deveria invalidar as telas aprovadas
  antes dela.
- **[148 — média, corrigida `ec76361`]** A primeira entrega da SF-033 desviava claramente das telas
  aprovadas (barras visíveis, coração e nuvem minúsculos, frase sobre as barras, botão vazado) e
  passou como CONCERNS: o desvio visto pelo modelo de visão é "not blocking". O fundador pegou no
  olho. Para cena nova desenhada nesta história, um desvio grande deveria reprovar.
- **[149 — baixa, corrigida `ec76361`]** Mensagem de lacunas da spec corta cada item em 160 caracteres com "…": os dois
  itens ficaram ilegíveis ("o spec remeteu o…", "em conflito direto com…").
- **[150 — baixa, corrigida `ec76361`]** A lacuna veio de uma nota antiga do fundador ("Registrar o destino final no
  save") que a SF-034 já atendeu: notas do fundador de sprints anteriores seguem vivas no card.
- **[151 — baixa, corrigida `ec76361`]** `loompa costs`, tabela "Nota da casa": tarefas com casas decimais
  (`191.07135…`) e nomes de modelo cortados.
- **[152 — baixa, externo]** 402 "Insufficient account balance" do provedor `xiaomi` a cada
  30–60 min; a fábrica pausa o provedor e segue pela OpenRouter, sem bloquear. Vale conferir o
  saldo da conta direta.
- **[153 — média, custo]** SF-031 (refatoração sem mudança de comportamento) custou US$ 6,27 e
  passou duas vezes do teto por história; 22 min por tarefa com MiMo, uma tarefa em laço (T5).
  Ligado a 98 (teto por história ainda em aberto).
- **Velocidade:** MiMo-V2.6-Pro leva 3–4 min por chamada de ~9k tokens; cada ajuste pequeno do
  fundador levou 15–20 min. A SF-033 esperou 75 min pela SF-031 (dependência correta).
- **Design:** 31 chamadas de visão em 3 tentativas para 2 telas.

## 3. A/B de prompts (estado em 25/10, decisão do Gustavo: esperar significância)

- `architect.SYSTEM` tracer: retrabalho 1,68 × 1,04 por história, US$ 1,20 × 0,62; Fisher p 0,18.
- `worker.SYSTEM` tests-and-general: reprovações do Inspector 0,51 × 0,84, achados TEST 1,41 × 2,03,
  US$ 0,93 × 0,53; p 0,26. A janela de 180 dias mistura épocas de modelo.

## 4. Custos e tempo

- US$ 9,99 em 727 chamadas; 45,5 M tokens de entrada, 1,6 M de saída. Por entrega: US$ 5,00
  (SP-028: US$ 2,91; SP-027: US$ 11,98).
- Semana: US$ 47,45 de US$ 52.

## 5. Pendências

- 147–151 corrigidas depois do sprint (ver §6); 152 é externo (saldo da conta direta); 153 depende
  da decisão sobre o teto por história (98/131).
- 129, 140, 143 seguem sem caso ao vivo.
- 98/131 teto por história (decisão do Gustavo).
- Backlog: S-072 (divisão em três esperando o fundador), SF-035.

## 6. Correções depois do sprint (25/10)

| Achado | Commit | O que mudou |
| --- | --- | --- |
| 147 | `ec76361` | telas aprovadas num sprint anterior voltam ao fundador para confirmar com um clique (aprovar ou pedir ajuste), sem redesenhar |
| 148 | `ec76361` | na tela da própria história, 3 ou mais diferenças nomeadas pelo modelo de visão bloqueiam mesmo com a visão só como conselho |
| 149 | `ec76361` | cada lacuna da spec vai inteira até 320 caracteres, ou cortada no fim de uma frase |
| 150 | `ec76361` | as notas do fundador vão numeradas, da mais antiga à mais nova, com a regra de que a mais nova vence (também contra a descrição do card e uma aprovação antiga) |
| 151 | `ec76361` | a tabela "Nota da casa" mostra as tarefas arredondadas e o nome inteiro do modelo |

Na mesma sessão, a pedido do Gustavo: o benchmark passou a ordenar por **custo por tarefa**, com
uma sonda de verbosidade de até US$ 0,02 por modelo, aprovada no inbox (ADR-0066, `d3dc651`).
