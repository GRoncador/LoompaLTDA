# Acompanhamento do SP-028 — Tamagotchi retrô (23–24/10/2026)

Sprint montado e acompanhado no papel de fundador (`/founder-sprint`), pela API do painel. Objetivo:
medir juntos os modelos novos que o Gustavo escolheu (sem GLM no Worker) e as correções do SP-027
(116–121, 123, 127, 128), com SF-030B (só faltavam os testes pela página) e SF-034 (o passo de
destino que a S-080 deixou pela metade). Teto semanal levado a US$ 38 e depois a US$ 42 pelo
Gustavo. Durante o sprint saíram 7 correções da fábrica, todas com a linha pausada e o painel
reiniciado com `--no-engine` (exceto uma, ver 139).

**Resultado:** 3 de 3 entregues. SF-030B (`6853618`), SB-013 (`6864605`, card de linha aberto pela
própria fábrica) e SF-034 (`1779d83`). US$ 8,72 no sprint, 633 chamadas, 13 respostas do fundador,
10 bloqueios, 2 retrabalhos, **0 escaladas**. Ativo 9h56; esperando o fundador 2h13.

| Card | Custo no SP-028 | Desfecho |
| --- | --- | --- |
| SF-030B camada de retorno | US$ 5,46 (total do card US$ 14,44 em 2 sprints) | entregue; faltavam os testes pela página |
| SF-034 status de cuidado e rosto feliz/triste | US$ 2,43 | entregue; spec escrita duas vezes por bug (136) |
| SB-013 conserto da versão principal | US$ 0,81 | entregue; aberto sozinho depois do merge da SF-030B |
| SF-030C (cópia da SF-030B) | US$ 0,02 | desfeita (133) |

## 1. O que melhorou em relação ao SP-027

- **Modelos:** 26 tarefas do Worker, **0 laços** (GPT-6.1 Sol 14, MiMo-V2.6-Pro 12). No SP-027 o GLM
  entrou em laço em 16 de 24.
- **128 funcionou:** a SF-030B escreveu os testes pela página e o juiz não reprovou critério; a
  SF-034 passou com 0 critérios reprovados depois de uma volta.
- **127 funcionou:** nenhum "o trecho não mostra" do juiz.
- **118 funcionou:** o ajuste do fundador gerou 2 telas (congelamento e boas-vindas).
- **116 funcionou:** as lacunas que pararam a SF-030B eram parte real do pedido.
- **120 funcionou:** a divisão da S-072 proposta pelo PO ficou esperando o botão do fundador.
- **123:** nenhuma mensagem falsa de "especialista sênior"; 2 retentativas, 0 escaladas.
- Custo da SF-030B no SP-028 ficou dentro da estimativa depois das correções (fim em < US$ 2 após o
  último teto).

## 2. Falhas e correções

- **[133 — alta, corrigida `b93ec96`, `65e36c9`]** A SF-030B voltou ao sprint como cópia do zero
  (SF-030C) porque tinha commits, embora o ramo estivesse sobre o `main` atual; ~US$ 8 seriam
  refeitos. Agora continua no mesmo ramo quando a base não mudou, e uma reunião desfaz um recomeço
  cuja cópia não escreveu spec nem commit.
- **[134 — média, corrigida `a124577`]** Reiniciar o painel retoma a linha sozinho, ignorando a pausa
  (uma chamada da SF-030C escapou). Contorno usado: `loompa dashboard --no-engine`.
- **[135 — alta, corrigida `a4a1c63`]** Readmitida sem thread do grafo, a história começou em
  `intake`: foi reclassificada e as telas aprovadas foram redesenhadas (pior que as aprovadas).
- **[136 — alta, corrigida `39cbc6d`]** "Deixar de fora, sem card" usava a chave `drop`, que cancela
  a história antes de tudo: a SF-034 foi cancelada. Agora é `leave_out`, e um `drop` antigo nessa
  mensagem é lido como deixar de fora; card cancelado sem trabalho volta pela reunião.
- **[137 — média, corrigida `a27caac`]** Membro do sprint restaurado ficava no BACKLOG: salvar a
  reunião agora o põe de volta para trabalhar.
- **[138 — média, corrigida `2a6615d`]** O aviso de modelo que rende pouco (feito no SP-027)
  comparou o GPT-6.1 Sol (tier 1, etapas difíceis) com um modelo do tier 2 com 11 tarefas. Agora
  compara só no mesmo tier e diz o tier.
- **[139 — média, erro de operação; skill corrigida `30711f6`]** Reiniciei o painel com 1 chamada ainda em voo (a espera pela
  pausa estourou e o laço seguiu): perdeu-se uma revisão de spec da SF-034. A espera precisa parar
  em vez de seguir.
- **[140 — média, corrigida `9577990`]** Card restaurado sem código recomeça do `intake`: reescreve a spec
  e pergunta de novo o que o fundador já respondeu (SF-034 refez a spec e as partes para depois).
- **[141 — baixa, corrigida `87679db`]** A mesma revisão parou duas vezes em sequência (lacuna do pedido e
  partes para depois, com 1 min de diferença); e a pergunta das partes para depois tem uma resposta
  só para itens que pedem respostas diferentes.
- **[142 — média, corrigida `b6363f3`]** Depois do merge da SF-030B a versão principal quebrou: dois testes
  importam o Playwright no topo e a checagem do `main` roda sem `npm install` (a da história roda
  com). O SB-013 diagnosticou no ramo da história (onde tudo passa) e culpou o ambiente; levou 54 min
  na tarefa e 76 min na correção para uma mudança pequena.
- **[143 — baixa, corrigida `a8c088e`]** A regra do caminho do usuário (128) não diz para seguir a
  convenção do projeto de pular o teste quando a ferramenta do navegador falta.
- **[144 — baixa, corrigida `a494cf0`]** A comparação visual da SF-034 usou uma tela aprovada de outra
  história (o presente do dia, S-079).
- **[145 — baixa]** SF-034: 591 linhas de teste para 93 de produto. Não é defeito (25/10): na última tarefa, quando o corte é checado, eram 554 para 93 (5,96×, abaixo dos 6×); o conserto pós-Inspector levou a 6,4×, e esse passo não checa de novo de propósito (ADR-0030, 12.1). O aviso de proporção acima de 5× funcionou.
- **[146 — baixa]** O PO disse na reunião que a SF-034 não estava no backlog; estava. Causa: a limpeza do backlog deixa de fora os cards já no rascunho do sprint, e a SF-033 dependia de um deles. Corrigida: a limpeza recebe a lista do sprint como contexto, sem julgá-la.
- **Erro meu de produto:** o card SF-034 falava em "destinos finais" como se fossem três (estrela,
  fuga, velhice, inventados pela tela da SF-033). A S-080 tem dois desfechos: bem cuidado e
  descuidado. Esclarecido por nota de fundador; vale para a SF-033.

## 3. Custos e tempo

- US$ 8,72 em 633 chamadas. Worker GPT-6.1 Sol US$ 3,89 (225), Worker MiMo US$ 1,20 (193), Architect
  US$ 1,28, resto < US$ 0,55 por papel.
- Por entrega: US$ 2,91 (SP-027: US$ 11,98; SP-026: US$ 6,05).
- Semana: US$ 37,43 de US$ 42.

## 4. Pendências

- 98/131 teto por história (decisão do Gustavo, registrado em STATUS).
- 129, 134, 140–144: corrigidas depois do sprint (25/10), ver §6.
- SF-033 (cenas de despedida) agora pode rodar: os desfechos são dois.
- S-072: proposta de divisão em três esperando o fundador.

## 5. Commits desta sessão

`b93ec96`, `65e36c9` (133), `a4a1c63` (135), `39cbc6d` (136), `a27caac` (137), `2a6615d` (138).

## 6. Correções depois do sprint (25/10)

| Achado | Commit | O que mudou |
| --- | --- | --- |
| 129 | `a8eda28` | o conserto pós-Inspector continua a conversa do conserto anterior (prompt "Your fix did not clear it"), e cada achado leva o arquivo e a linha citada |
| 134 | `a124577` | a pausa do fundador fica gravada (`.loompa/engine.paused`); o painel reinicia pausado |
| 139 | `30711f6` | a skill para quando a espera pela pausa estoura, em vez de reiniciar |
| 140 | `9577990` | card restaurado com spec escrita volta na revisão da spec, não no `intake` |
| 141 | `87679db` | lacunas e partes para depois numa parada só; uma decisão por parte |
| 142 | `b6363f3` | a suíte da versão principal roda com as dependências instaladas; o card de linha planeja a partir da saída do `main` |
| 143 | `a8c088e` | a regra do caminho do usuário segue a convenção de pular quando a ferramenta do navegador falta |
| 144 | `a494cf0` | herança de telas só de uma história citada pelas telas, nunca de uma cópia herdada |
