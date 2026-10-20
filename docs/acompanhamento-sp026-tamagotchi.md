# Acompanhamento do SP-026 — Tamagotchi retrô (20/10/2026)

Sprint montado e acompanhado no papel de fundador (`/founder-sprint`), pela API do painel (:8765),
para validar ao vivo o que entrou depois do SP-025 (`f0905af..0f64f91`: 20.5, 20.18, tier por
etapa, preload, compactação por tokens, rodadas de correção). O painel foi reiniciado uma vez, com a
linha pausada (log `~/.loompa/dashboard-1020i.log`).

**Resultado:** 1 de 4 entregue. 14:14 → 21:32 (7h18). Gasto nas histórias: US$ 6,05 (tier 1 US$
3,51; tier 2 US$ 2,42; visão US$ 0,12). 14 respostas do fundador, 13 bloqueios, 2 tetos de custo. Por
decisão do Gustavo, o sprint foi **fechado antes do fim**: a SF-030 voltou ao backlog com spec e plano
defeituosos, e a SF-032 e a SF-033 saíram numa reunião (C-070). As três entram juntas no SP-027,
depois das otimizações dos fluxos de volta, para comparar antes e depois com os mesmos cards.

| Card | Rota | Custo | Desfecho |
| --- | --- | --- | --- |
| SB-012 boot não cai quando o relógio falha | bugfix | US$ 1,23 | entregue; 3h10 para um `try/catch` (achados 96, 104, 105) |
| SF-030 congelamento de 1–2 dias e bem-vindo de volta | code com tela | US$ 3,78 | volta ao backlog: a spec seguiu sem o núcleo do card (108) |
| SF-032 falsos de teste num módulo só | code | US$ 0,46 | saiu do sprint em SPEC (esperou SB-012 e SF-030 pelo mesmo arquivo) |
| SF-033 cena de despedida por destino final | code | US$ 0,58 | saiu do sprint em SPEC; card novo, vindo do PM durante a reunião |

## 1. Montagem

- Sprint Meeting C-069: o fundador pediu SB-012, SF-032 e SF-030. No meio da reunião, a ideia das
  cenas de despedida foi ao PM (`/pm`), que propôs um card. Mandado ao PO, ele virou a SF-033. O PO
  propôs os 4.
- **[91 — baixa, não corrigida]** O objetivo do sprint cita só 3 cards; a SF-033 entrou no rascunho
  e no sprint, mas não no texto do objetivo.
- **[baixa]** No mesmo turno, o PO propôs tirar a SF-028 do backlog sem construir ("repete a S-067").
  É discutível: "o tempo que não pune" é mais amplo que atravessar uma noite. O card não foi tirado.

## 2. Falhas e correções

### Spec e telas (SF-030)

- **[92 — alta, não corrigida]** A spec pode deixar para depois o próprio núcleo do card. Na 1ª vez,
  cortou "bem-vindo de volta a partir do 3º dia", metade do título. Na reescrita, cortou o
  congelamento e o bem-vindo inteiros. A `881e7a9` (achado 82) funcionou: o corte chegou ao fundador
  em vez de sumir. Mas o corte não deveria acontecer.
- **[93 — baixa]** A lista do que ficou para depois repete itens ("ausência nunca causa fim de jogo"
  ≈ "impedir fim de jogo em ausências fora do congelamento").
- **[94 — média, não corrigida]** A 1ª tela deixou de fora o que as próprias notas de desenho
  prometiam: congelamento, usos restantes e renovação na segunda. Também deixou uma linha solta e não
  tinha título. O fundador pediu ajuste e a 2ª rodada saiu boa. Nada compara tela e notas antes do
  inbox.
- **[95 — baixa]** As telas para aprovar não são servidas por `/stories/<id>/shots/` (essa rota só serve as
  fotos do smoke). Para conferir, abri `.loompa/design/SF-030/round-N/`.
- **[99 — alta, corrigida `2c4e8c7`]** As respostas às perguntas de antes das telas iam só para a UX
  (`d["answers"]`). Com "usar as recomendadas" não havia texto, então nada virava nota do fundador nem
  chegava aos critérios. O plano recusou a spec ("incorporar as opções aceitas pelo fundador"), que
  voltou 2 vezes (~US$ 0,56). O fundador ainda recebeu de novo, em DEV, as mesmas duas perguntas.
  Agora cada resposta vira nota ("Antes das telas: …") e entra no alinhamento dos critérios.
- **[100 — alta, não corrigida]** A revisão do PO reprovou a spec 6 de 6 vezes (3 a 6 itens faltando
  em cada), e a história seguiu quando acabaram as rodadas. Cada revisão cobra e não segura nada.
- **[101 — alta, corrigida `2c78971`]** O "fazer tudo nesta história" só valia para um corte com o
  **mesmo título**. Reescrita com outras palavras, a mesma parte voltava ao fundador. Agora, depois de
  um "dentro", um corte novo fica dentro e volta à spec pela rodada da checagem automática, com uma nota.
- **[102 — média, não corrigida]** Cada "fazer dentro" zera as rodadas de revisão
  (`spec_review_rounds = 0`). É mais um ciclo inteiro de spec e revisões no tier 1 (~US$ 0,30–0,50).
- **[108 — alta, não corrigida]** O pior do sprint. A revisão do PO registrou "faltam os critérios de
  congelamento e bem-vindo de volta, que o fundador exigiu", e mesmo assim a spec seguiu para telas,
  plano e DEV. O defeito só apareceu no DEV, com ~US$ 3 gastos. Também ficou registrado que o plano
  "não implementa a concessão e apresentação do presente extra". Uma spec com o núcleo faltando não
  deveria passar com ressalvas.

### Plano e DEV

- **[96 — média, velocidade]** O Architect e o Analyst escrevem plano e spec numa saída só. O plano da
  SB-012 (um `try/catch`) levou 26 chamadas e 21,7 min, com 26,7k tokens numa resposta.
- **[97 — baixa]** Releitura respondida com o ponteiro: o modelo pede de novo a mesma janela. Foram 37
  respostas repetidas no sprint; o Architect da SB-012 pediu 3 vezes seguidas `casca.js` (60 linhas).
- **[103 — média, velocidade]** O `src/casca.js` é gargalo: SF-032, SF-030 e SF-033 esperaram a SB-012
  (ADR-0061) das 15:21 às 18:22, e o sprint andou em fila. Para cada arquivo novo, a checagem do
  plano lista de 4 a 9 testes que fixam listas do `casca.js`. A SF-031 (dividir o `casca.js`)
  resolve isso.
- **[104 — média, tempo]** O GLM-5.3-flash, como Worker, gera sem parar numa volta. Na SB-012, uma
  chamada foi cortada em 96k depois de 25 min; outra saiu com 33,6k em 21 min; a do fechamento fez
  ~58k em 19 min. Nada percebe isso durante o stream. Uma volta normal escreve menos de 8k.
- **[105 — média, retrabalho]** O replanejamento disse que "os entregáveis do T1 não estão na árvore
  atual", e estavam (`811d8f7`: falso compartilhado e teste que reproduz o defeito). A tarefa 4 mandou
  refazê-los. Faltavam só os testes dos critérios 2–6.
- **[106 — média, custo]** Quando a base muda depois de uma espera, o plano é refeito do zero no tier 1.
  A SF-030 planejou 4 vezes (US$ 1,37), 2 delas só porque a SB-012 mexeu no `casca.js`.
- **[107 — baixa]** O mesmo problema da checagem do plano volta de uma rodada para outra
  (`tests/ciclo_imports.test.js` às 15:43 e às 18:24). Numa rodada, o plano pôs testes novos em
  arquivos de 575 e 4.645 linhas.
- **[109 — média]** Pergunta técnica chegou ao fundador como se fosse de produto: autorizar mexer nos
  testes do `sw.js`, que fixam o nome da cópia salva e a lista de arquivos.

### Fundador, custos e linha

- **[98 — média, custo]** O teto de US$ 1,50 por história disparou no começo do DEV, quando o código
  tinha custado US$ 0,11. Pela regra de tiers, o tier 1 antes do DEV gasta ~85% do teto, e a
  mensagem ("em geral a abordagem não está funcionando") não era verdade.
- **[110 — média, tempo]** O 2º teto da SF-030 esperou 2h33 (18:28 → 21:01). Uma pergunta de dinheiro
  deveria parar só a história dela.
- **[111 — alta, não corrigida]** A espera por arquivo em comum vira dependência entre cards
  (`backlog.depends` a partir de `plan.overlap`). Quando a SF-030 saiu, a SF-032 e a SF-033
  receberam "uma base desta história saiu do sprint", com "devolver ao backlog" recomendado. Se o
  fundador aceitasse, esvaziaria o sprint. Nenhuma das duas usa algo da SF-030 (conferido nas specs).
- **[112 — baixa]** A mesma mensagem diz "o plano ainda não foi feito", e os dois planos estavam
  feitos desde 15:21 e 15:56.
- **[113 — média]** Com a linha pausada, a Sprint Meeting não funciona: o router recusa a chamada do
  PO (`EnginePaused`) e o fundador recebe uma resposta vazia (500). O rascunho foi ajustado direto pelo
  painel (`/draft`), sem modelo.
- **[114 — média]** Aplicar a reunião (`commit`, `start_sprint: false`) religou a linha que o fundador
  tinha pausado (`engine.started`).
- **[baixa]** A conta Xiaomi (MiMo direto) estava sem saldo: 5 erros 402 no sprint, com pausas de 30
  min → 2 h. O MiMo continua pela OpenRouter. O Gustavo decidiu não recarregar.

## 3. Correções verificadas

| Commit | O que valida | Exercitada? | Funcionou? |
| --- | --- | --- | --- |
| `881e7a9` corte da spec vai ao fundador (82) | SF-030 ×2, SF-033 ×1 | sim | sim; o corte em si é a 92 |
| `9a474d5` passagem de consolidação (20.5) | SB-012, 2 cópias | sim | sim |
| `eba1af0` amostra de defeitos plantados (20.18) | fechamento do SP-026 | sim | 5 plantados, 4 pegos; sobrou `servidor.js:163` (`\|\|` → `&&` na porta) |
| `a5e6770` tier por etapa | SF-030 COMPLEX: spec, revisões e plano no tier 1, Worker por tarefa | sim | como projetado; custo alto (98) |
| preload + ponteiro só se intacto | 37 respostas por ponteiro | sim | sem erro; o modelo às vezes pede de novo (97) |
| `f0905af` tarefa interrompida retoma (90) | `worker.resumed` ×2 | sim | sim |
| ADR-0061 espera por arquivo em comum | 5 esperas | sim | sim; virar dependência é a 111 |
| `0137143` rever só o que mudou | `inspector.tests reused` | sim | sim |
| `0137143` segunda leitura do juiz / parada por tarefa posterior | — | não | — |
| `d0ddbae` compactação por tokens | — | não (sem evento) | — |
| `f0905af` checagem de bastidores em código | — | não (sem pesquisa) | — |
| `2c4e8c7` respostas de antes das telas viram nota (99) | — | não (correção entrou com a SF-030 já depois das telas) | — |
| `2c78971` "dentro" vale com outras palavras (101) | — | não | — |

## 4. Custos e tempo

- Por card: SF-030 US$ 3,78 (62%), SB-012 US$ 1,23, SF-033 US$ 0,58, SF-032 US$ 0,46.
- Por papel: Architect US$ 2,59, Worker US$ 1,52, Analyst US$ 1,43, PO US$ 0,33, UX US$ 0,15.
- SF-030 antes do código: spec e revisões ~US$ 1,40, plano 4× US$ 1,37, telas US$ 0,12. O código não
  chegou a ser escrito.
- SB-012: 3h10 no sprint, das quais ~65 min em 3 chamadas descontroladas do Worker (104).
- Fundador: 14 respostas. A SF-030 parou 10 vezes: 3 perguntas repetidas ou desnecessárias (99, 101,
  109) e 2 tetos.

## 5. Oportunidades

- **Fluxos de volta (pedido do Gustavo, 20/10).** Toda volta de correção recomeça do zero. Na SF-030,
  cada reescrita da spec era uma sessão nova (cache 0 na 1ª chamada), relia os mesmos 5 arquivos e
  reescrevia a spec inteira (~US$ 0,11 por volta). Proposta para **todos** os fluxos (revisão da spec,
  plano recusado e revisão do plano, rodadas de tela, rodadas do Worker e do Inspector, juiz, merge,
  relatórios):
  - a volta recebe o artefato atual mais o trecho errado e devolve só a edição;
  - o que já foi lido vai junto, ou a volta continua a conversa anterior em cache;
  - o prompt fica em ordem amiga do cache (o estável primeiro, a crítica por último);
  - o plano não é refeito quando a base muda, só as tarefas atingidas;
  - o replanejamento olha a árvore.
- Vigia no stream (104): repetição ou teto brando por papel, para cortar cedo e tentar de novo.
- Spec sem o núcleo não passa (92/100/108): ressalva de "falta o que o fundador exigiu" segura a spec;
  corte que repete o título é recusado em código.
- Perguntas da spec num lugar só: a SF-030 mandou 3 perguntas de produto em 3 itens separados.
- Teto de custo: separar o orçamento das etapas antes do DEV do orçamento do DEV, ou contar o teto
  só no DEV (98); a pergunta de dinheiro para só a própria história (110).
- Espera por arquivo não vira dependência (111). Reunião com a linha pausada (113) e commit que religa a
  linha (114).
- Aviso de ranking (pedido do Gustavo, 20/10): só mudanças no 1º lugar de algum tier entram e notificam.
- SF-031 (dividir `casca.js`) no próximo sprint ou logo depois (103).
- Teste para a porta padrão do `servidor.js` (o defeito plantado sobreviveu).

## 6. Commits desta sessão

- `2c4e8c7` fix: respostas de antes das telas viram notas do fundador e chegam aos critérios (99)
- `2c78971` fix: depois de "fazer dentro", um corte com outras palavras volta à spec (101)

## 7. Depois do sprint: otimização dos fluxos de volta (20/10, ADR-0065)

Pedido do Gustavo: nenhum fluxo de volta refaz do zero nas primeiras voltas, e cada volta recebe o
que tem, o trecho errado e só as ferramentas de que precisa.

| Fluxo | Antes | Agora | Commit |
| --- | --- | --- | --- |
| Spec devolvida (checagem, PO, Compliance, plano recusado) | sessão nova, crítica no meio, spec do zero | continua a conversa da rodada (cache), muda só o que foi apontado, arquivos mudados nomeados | `c97ca14` |
| Plano devolvido (checagem, revisão, espera por arquivo) | idem; 4 planos da SF-030 = US$ 1,37 | idem | `c97ca14` |
| Reescrita da pesquisa | já guardava as fontes; sessão nova | continua a rodada | `487253e` |
| Documento devolvido | escrito de novo **sem ver o anterior** | recebe o documento julgado e mantém o resto | `487253e` |
| Rodadas de tela | já recebiam a rodada anterior | o que muda vai para o fim (imagens: sem continuar) | `401b565` |
| Replanejamento no DEV | não via o que a branch tinha (105) | vê commits, diff e arquivos | `401b565` |
| Correção do Worker após o Inspector | já amiga do cache | sem mudança | — |
| Juiz e reinspeção | já reaproveitavam (`0137143`) | sem mudança | — |
| Crítica velha | `spec_review`, `compliance_review` e `plan` nunca eram limpas | consumidas pela spec escrita | `c97ca14` |

Correções de achados: 92 `4875e30`, 102 `c495052`, 108 `8716e8d`, 111 `5dcd3ad`, 113/114
`15d67f3`; aviso de ranking só no 1º lugar `64fa6b8`. Ficam para decisão do Gustavo: 98, 104
(esforço ou troca do GLM), 109 e 110. A 114 não tem teste automático (precisa do motor rodando no
painel): verificar ao vivo no SP-027.
