# Acompanhamento do SP-035 — tamagotchi-retro (31/10–01/11/2026)

Primeiro sprint com o épico E-004 refeito: "Publicação sem loja: site gratuito e PWA". O
brainstorm C-107, focado no E-004, trocou a rota da Play Store pela do site e encerrou o E-007. A
reunião C-108 retirou os 4 cards da loja. O sprint teve **4 de 4 entregas**:

- SF-050: build da pasta `dist`.
- SD-004: guia do testador alinhado à rota sem loja.
- SF-042: débito de testes que comparavam listas inteiras.
- SF-051: convite para instalar o PWA, card novo do PM.

O custo foi **US$ 3,11** (SP-034: US$ 3,96), em 8h48 de trabalho ativo (SP-034: 19h26).

A SF-051 levou 7h41 e custou US$ 2,14. Boa parte disso foram rodadas presas em defeitos da
fábrica, todos na conferência visual e na revisão de critérios. Desses rodadas veio a regra nova
do Gustavo, já gravada no `/founder-sprint` (08f61c5) e na memória: **defeito de fábrica
conhecido que trava uma história se corrige na hora, com a linha pausada, e a história segue no
código novo.**

## 1. Resultado

| História | Rota | Custo | Desfecho |
|---|---|---|---|
| SF-050 | código (build `dist` com lista branca) | US$ 0,09 | **entregue**. Conferi que a lista branca bate com o `sw.js` |
| SD-004 | documentação, desviada para código | US$ 0,22 | **entregue**. Só o guia mudou: o endereço virou `tamagotchi-retro.pages.dev`. Os registros da empresa viraram SD-005 e SD-006 (achado 211) |
| SF-042 | débito de testes, 11 arquivos | US$ 0,57 | **entregue**: 11 testes trocados, nenhum pulado, 1 FAIL do Inspector corrigido |
| SF-051 | spec + telas (2 rodadas) + código, 12 critérios, 9 tarefas | US$ 2,14 | **entregue** (CONCERNS). Conferi com fotos minhas: Android e iPhone mostram o aviso; computador e "dispensado" não |
| fábrica (Wonka, reuniões) | — | US$ 0,08 | 2 leituras do Wonka (US$ 0,02 e US$ 0,05) |

**Por papel:**

| Papel | Custo | Tempo de modelo |
|---|---|---|
| Worker | US$ 2,02 | 324 min em 863 chamadas |
| Architect | US$ 0,29 | — |
| Inspector | US$ 0,25 | 85 min |
| UX | US$ 0,21 | — |
| Wonka | US$ 0,20 | — |
| Demais | US$ 0,15 | — |

**Por modelo:**

| Modelo | Custo | Chamadas |
|---|---|---|
| MiMo Flash | US$ 1,67 | 1.009 |
| MiMo Pro | US$ 1,27 | 163 |
| Haiku | US$ 0,09 | — |
| DeepSeek Flash | US$ 0,08 | — |

Gasto semanal: US$ 32,2 de US$ 52.

Amostra de mutação no fechamento: **5 defeitos plantados, 5 pegos**. Checagem da linha: verde.

## 2. Leitura honesta

As três histórias simples saíram baratas e de primeira, ou quase: US$ 0,88 juntas.

A SF-051 mostrou o caminho caro. Uma tela aprovada para Android e iPhone era comparada com uma
foto do computador, numa primeira visita. Nenhuma mudança no produto podia fazer a comparação
passar. Mesmo assim:
- o Worker girou três rodadas;
- uma decisão da equipe mandou "fotografar como Android", o que o Worker não tem como fazer;
- o Worker inventou uma chave no contrato de execução, que a fábrica ignorava em silêncio.

Corrigida a conferência (08f61c5), apareceu um segundo defeito por baixo. O juiz lia uma revisão
de critérios já desfeita ("o aviso aparece no computador") e reprovava um produto certo (ecf89e9).

Com as duas correções no ar, a revisão seguinte deu CONCERNS sem critério reprovado. A entrega
veio para mim e estava certa.

O Worker merece crédito: nunca forçou o aviso no computador. Na primeira volta ainda achou e
corrigiu um defeito real: a tela de escolha trazia o aviso de volta depois de dispensado.

**O que custou dinheiro foi eu deixar rodadas correrem no código velho com a correção pronta.** O
Gustavo cortou isso, e a regra está no skill.

## 3. Falhas e oportunidades (continuando a numeração)

**Antes do sprint (brainstorm C-107 e reunião C-108)**

- **[202 — baixa, corrigida `245744d`]** O nome novo do E-004 foi cortado em 80 caracteres:
  "…pelo navegador (". Agora o corte cai entre palavras.
- **[203 — média, não corrigida]** O anfitrião do brainstorm prometeu "o E-004 recebe o SF-050",
  mas não tem operação para mudar o épico de um card. Na reunião disse "é do lado da fábrica" em
  vez de apontar o seletor de épico do card. Religuei pelo painel.
- **[204 — alta, corrigida `580d02c`]** Um rumo sem ideia foi gravado no OK único com as 4
  retiradas da loja ainda sem resposta. Elas ficaram no backlog, como no C-106.
- **[205 — baixa, não corrigida]** O PM contou 1 card sem épico quando havia 3.
- **[206 — média, corrigida `2030207`]** Encerrar um épico deixava os cards dentro dele. A contagem
  de órfãos os ignorava e a limpeza nunca oferecia religar.
- **[207 — baixa, não corrigida]** O PM disse "card no E-004" com o `epic_id` vazio. O PO acertou
  ao arquivar.
- **[208 — retirado]** Uma resposta só com `decisions`, sem `option_key`, é aceita com 200 e a
  nota continua esperando. É de propósito: as decisões laterais ficam gravadas (`inbox.decided`) e
  a nota espera a opção.

**Durante o sprint**

- **[209 — alta, corrigida `3d1bfca`]** Uma parte adiada que eu já tinha decidido voltou a ser
  perguntada, porque a reescrita a nomeou com o id do card ("SF-052 — Estender…"). O Wonka achou a
  mesma causa por US$ 0,07. Resolvido no hub.
- **[210 — média, não corrigida]** A spec da SD-004 adiou uma parte que o brainstorm e a reunião já
  tinham feito (épico e cards). A resolução de lacunas não confere o estado do backlog.
- **[211 — média, não corrigida]** Uma história mista, com repositório e registros da empresa, foi
  desviada para o caminho de código. O Worker não escreve em `.loompa`, então o núcleo
  (`business.md` e decisões) virou 6 partes adiadas, com duplicatas. Contornei com a conversa de
  documentos C-109, que gerou SD-005 e SD-006.
- **[212 — média, corrigida `841f4b3`]** A sonda de layout acusou 18 problemas em botões de opção
  escondidos só para leitores de tela (1 px, `left:-9999px`).
- **[213 — média, corrigida `841f4b3`]** A nota das telas ao fundador trazia o texto da sonda em
  inglês, com ids de elementos.
- **[214 — alta, corrigida `372a204`]** O setup das telas não tinha como dizer o aparelho, como o
  próprio designer escreveu nas suposições. As telas de Android e iPhone eram comparadas com uma
  foto de computador e a comparação nunca passava.
- **[215 — média, não corrigida]** O designer marcou "primeira visita" numa tela com pet chocado,
  sem dados salvos. A primeira visita mostra "Antes de chocar o ovo".
- **[216 — média, corrigida `e103797`]** A decisão da equipe (`story.team_decided`) mandou "fotografar
  como Android", algo fora do alcance do Worker. Vale para qualquer decisão sobre a própria
  fábrica: a equipe não deveria decidir o que o Worker não pode executar.
- **[217 — baixa, corrigida `e518f52`]** O `loompa.run.yaml` aceitava em silêncio uma chave
  desconhecida (`capture:`). Ao vivo funcionou: o Inspector recusou e o Worker removeu.
- **[218 — baixa, corrigida `245744d`]** `test_finance::test_sync_hosting_usage_and_budget_inclusion`
  falhava desde 01/11: fixava o mês "2026-10". Quem chama em produção sempre passa o mês corrente.
- **[219 — média, não corrigida]** Na parada "Onde ajustar a foto…", a opção recomendada ("a
  fábrica ajusta a foto na própria história") prometia algo que não existe.
- **[220 — alta, corrigida `ecf89e9`]** Ao aprovar a rodada 2, o PO alinhou os critérios ao meu
  ajuste da rodada 1 e inverteu o critério 7, embora a rodada 2 tivesse mantido o 7 e dito isso. A
  spec foi refeita e o 7 voltou, mas a revisão velha seguia no prompt do juiz, que reprovou o
  produto certo. Agora:
  - o juiz só vê as revisões que a lista atual mostra;
  - a aprovação leva as suposições aprovadas ao alinhamento dos critérios.
- **[221 — média, consequência de 217 + 220]** A parada "Decida qual requisito do aviso prevalece" ofereceu
  opções genéricas ("vale o jeito de instalar e abrir o produto" × "vale a checagem dos critérios")
  em vez de "computador × só celular".
- **[222 — média, corrigida `9486672`]** Aprovar a última entrega prendeu a resposta do painel por
  15 min. Com o motor rodando no painel, o fechamento do sprint (Kaizen, mutação, saúde da fábrica,
  Wonka) rodava dentro do "Aprovar". A correção de 15/10 só valia com o motor em outro processo.
- **[223 — baixa, corrigida `81b0907`; achado do Wonka]** `read_file` numa pasta respondia "no
  such file". Parecia arquivo sumido, e a triagem acordou o Wonka por isso. Resolvido no hub.

**Custo, velocidade e falso positivo**

- **[224 — média, oportunidade]** Uma chamada do Inspector na SF-042 (MiMo Flash) gerou 50,5 mil
  tokens de saída em 23 min (US$ 0,017). Falta um teto de saída para o Inspector.
- **[225 — baixa, não corrigida]** A regra de registro da checagem do plano ainda acusa
  `sw_pwa.test.js` de "listar 40 irmãos", depois que a SF-042 trocou a lista por verificação de
  presença.
- **[226 — baixa, oportunidade]** A SD-004 escreveu 222 linhas de teste para 5 linhas de guia. A
  regra de proporção não pega texto.
- **[227 — média, oportunidade]** O MiMo Pro no tier 1 leva cerca de 5 a 6 min por chamada. Uma
  passada de 18 chamadas levou 39 min. Velocidade segue sendo o gargalo.
- **[228 — produto, para o Gustavo]** O `index.html` mostra a todo jogador o bloco "Resumo do
  fundador" (D1/D7, conversão, "Copiar resumo", "Dia de referência"). Recomendo esconder antes de
  publicar. Não abri card: decisão de produto (memória `gustavo-no-cards-without-asking`).

## 4. Correções verificadas ao vivo

| Commit | Exercitada? | Funcionou? |
|---|---|---|
| `2b184ef` Ctrl+C fecha o painel | sim, em cada reinício | **sim**: 4 s, contra 21 s antes. Sobra ruído de `CancelledError` no log |
| `db64cbb` resumo da passada e alarme de contexto | não: nenhuma tarefa estourou o limite | — |
| `580d02c` OK único espera as retiradas | não de novo: as retiradas foram feitas na C-108 | — |
| `2030207` épico encerrado devolve os cards | não de novo | — |
| `3d1bfca` parte já decidida não volta | uma repetição veio do estado antigo; depois, nenhuma | provável |
| `841f4b3` sonda ignora controles de 1 px; nota em pt-BR | sim, na rodada 2 das telas da SF-051 | **sim**: 18 problemas viraram 0 |
| `372a204` user agent no setup das telas | sim, nas minhas fotos de conferência | **sim**. A fábrica só usa nas próximas telas |
| `08f61c5` foto em outro estado vira achado para o fundador | sim, SF-051 às 04:36 | **sim**: design com 0 problemas e 8 achados, sem voltar ao Worker |
| `e518f52` contrato recusa chave desconhecida | sim | **sim**: o Worker removeu `capture:` |
| `ecf89e9` juiz sem revisão velha | sim, SF-051 às 05:20 | **sim**: CONCERNS, 0 critérios reprovados |
| `81b0907` `read_file` numa pasta | não | — |
| `9486672` fechamento fora do "Aprovar" | no próximo fechamento (SP-036) | — |

Visto ao vivo pela primeira vez neste sprint:
- rascunho, prévia e perguntas do brainstorm (ADR-0079);
- `triage.routed` e o Wonka resolvendo achados, com veredito correto nas duas leituras;
- `story.team_decided` resolvendo sozinho um teste vermelho intermediário;
- `worker.consolidated`;
- o Inspector comparando telas;
- retirada de cards pela limpeza do backlog;
- o fluxo de partes adiadas;
- a investigação de sintomas recorrentes do Wonka: 5 sintomas, todos "funciona como previsto".

Ainda não visto ao vivo: `llm.context_grew`, `architect.diagnosed`, `cost.opinion`,
`story.split`.

## 5. Oportunidades que ficam

- **Telas:** conferir em código o "primeira visita" que o designer declara (215). As telas
  aprovadas não carregam o estado que mostram.
- **Equipe e opções ao fundador:** nunca decidir ou recomendar o que o Worker não alcança (216 e
  219). As opções devem nomear a escolha real (221).
- **História mista docs + repositório (211):** o caminho certo é dividir, não desviar.
- **Velocidade (227) e teto do Inspector (224):** o maior ganho de tempo disponível.
- **Pendências de produto e externas:**
  - "Resumo do fundador" visível ao jogador (228);
  - conta na Cloudflare: o passo de publicação "Criar a conta na Cloudflare" ficou para o próximo
    sprint, por pedido do Gustavo.
