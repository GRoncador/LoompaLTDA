# Acompanhamento do SP-023 — Tamagotchi retrô (18–19/10/2026)

Sprint de validação das correções da ADR-0064 (SP-022), acompanhado no papel de fundador pelo
painel (API em :8765) e pelo terminal (`loompa inbox reply`), sem editar a fábrica à mão. Painel
reiniciado no código `a7872f1` às 21:00 de 18/10 e depois a cada correção (logs
`~/.loompa/dashboard-1018h.log`, `dashboard-1019a..d.log`).

**Resultado:** 5/5 entregues, US$ 1,75, 21:15 → 04:58 (7h43). SF-027 sozinha custou US$ 0,96 e
levou o sprint inteiro; as outras quatro fecharam até 00:10.

| Card | Rota | Custo | Desfecho |
| --- | --- | --- | --- |
| SR-006 relatório presente × D1/D7 | research (Metrics) | US$ 0,01 | aprovado na 1ª |
| SB-007 numerador da conversão no mês | bugfix → code | US$ 0,06 | aprovado (retirado e readmitido) |
| SB-010 save sem estágio de vida | bugfix, schema | US$ 0,31 | aprovado após 2 pedidos de ajuste |
| SB-011 Álbum em 390 px | bugfix, COMPLEX na task 3 | US$ 0,41 | aprovado |
| SF-027 tela de som (SX-003) | code com tela herdada | US$ 0,96 | aprovado |

## 1. Brainstorm C-061 e reunião C-062

- Brainstorm: 4 ideias → `SB-011`, `SF-027`, `SR-006` novos e decisão somada à `SB-010` (sem
  duplicata). PM consultou Architect e Metrics; ambos apontaram decisões registradas em conflito
  (S-033/S-083, S-079) — **acerto**.
- **[falha 54 — baixa]** O PM disse que a `SX-003` "continua no backlog", mas ela estava entregue.
- **[falha 55 — baixa, recorrente da 31/38]** "um valor do código" no parecer do Metrics e numa
  nota do PO: a regra "nomear o arquivo pelo papel" (ADR-0064 §11) não pega nomes de chave.
- **[falha 56 — média, corrigida em `ed53a53`]** Na reunião, o PO disse que a `S-079` "não foi
  construída" e manteve a `SR-006` fora mesmo com o pedido do fundador; e citou `SB-008`/`SF-025`
  (entregues no SP-022) como a fazer. A lista de entregues mostrava só as 30 mais novas (S-079 era
  a 53ª). Agora as mais antigas vêm por id e título.
- **[falha 57 — baixa]** Abertura da reunião: "Gasto no período (semana): US$ 0,02" com o SP-022
  (US$ 1,60) na mesma semana, e "11 de 11 entregues" para um sprint de 11/12.
- Pelo painel, `/incluir` é texto para o modelo (o comando é só do terminal). O fundador usa a
  caixa do rascunho (`draft` ops) — não é falha.

## 2. Durante o sprint

- **[falha 58 — alta, corrigida em `ed53a53` + `812d0e0`]** `SB-007` (SB- = bugfix) ganhou o
  marcador `analytics` do classificador; só `research` tem rota com ele, então o intake perguntou
  ao fundador "o tipo de entrega" com texto técnico ("rota", "marcadores"). A resposta `code`
  não removia o marcador (a mesma pergunta voltaria), **e** a resposta deixava a história na
  etapa BACKLOG, que o despachante nunca roda: ficou parada mais de 1 h. Agora um tipo decidido
  (prefixo que força o tipo, ou o fundador) descarta `analytics`, a resposta no intake volta à
  fila como uma admissão, e a mensagem não usa jargão.
- **[falha 59 — alta, corrigida em `fd95f6d`]** `SF-027` parou na spec perguntando ao fundador
  pelo "desenho completo": o resumo das telas aprovadas para o escritor da spec era cortado em
  4000 caracteres no meio de uma regra de CSS, sem aviso. Agora o corte cai em linha inteira e
  diz a pasta da tela para ler com as ferramentas.
- **[falha 60 — média, corrigida em `34ae970`]** Cartão do kanban mostrava "(T2)" enquanto a task
  3 COMPLEX da `SB-011` rodava no tier 1 (o Gustavo notou). O cartão lia o tier da história;
  agora lê o da última chamada de modelo. A execução estava certa.
- **[falha 61 — média, corrigida em `71ddcc8`]** Entrega da `SB-010`: "Save sem um valor do
  código faz o álbum montar vazio". O resumo de reserva (quando o do modelo não vem) repetia o
  título e a troca para o fundador o reescrevia. O título já está na linha "História: “…”".
- **[falha 62 — média, corrigida em `52fe013`]** `registries_left_out` (regra `registry`) contou
  como "lista de irmãos" um comentário de `tests/abertura.test.js` que cita 4 módulos de `src/`.
  O Worker da `SF-027` gastou 30 chamadas procurando a lista. Só menções entre aspas contam.
- **[falha 63 — alta, corrigida em `0838d93`]** Duas tasks da `SF-027` leram 30 vezes sem escrever
  e ignoraram 5 avisos "write now" cada (ADR-0064 §3). O aviso sozinho não basta: depois de dois
  avisos sem nenhuma escrita, as consultas da task são recusadas (rodar, escrever e `blocked`
  seguem abertos).
- **[falha 64 — média, não corrigida: decisão de gasto]** Tier 1 (MiMo-V2.6-Pro) em espiral de
  raciocínio: chamadas de 15–25 min com 20–55 mil tokens de saída para uma edição (task 5 da
  `SF-027`: 70 min, 37 chamadas). Barato (US$ 0,05–0,08 por chamada), mas é o que segura o fim do
  sprint. Ver "Pendente: calibração do esforço de raciocínio" no `PLANO-2026-10.md`.
- **[falha 65 — média, não corrigida]** Desproporção nos bugfixes pequenos: `SB-011` = 5 linhas de
  CSS + 248 de teste, promovida a COMPLEX por uma task de teste no navegador (1 h no tier 1,
  US$ 0,41); `SB-007` = 4 linhas + 274 de teste. O teto de testes da ADR-0064 §8 só vale para
  plano SIMPLE. Proposta: o teto por critério vale também para bugfix STANDARD, e uma task só de
  teste não promove o plano a COMPLEX.
- **[falha 66 — baixa]** A conta Xiaomi segue com saldo insuficiente (402) para o mimo-flash; a
  pausa de 6 h e o desvio para outro provedor somam atraso. Ação do fundador.
- **[falha 67 — baixa]** Texto da entrega da `SF-027`: "a nota do trabalhador avisa que ninguém
  julgou a aparência" (bastidor da fábrica no texto ao fundador).
- **[observação]** A regra do §12 conta qualquer `.js` como mudança visível, então a entrega da
  `SB-010` (só `src/persistencia.js`) ainda veio com "As imagens abaixo…" depois de "Não houve
  mudanças visuais". Por desenho; fica anotado.
- **[observação]** A tela da `SF-027` tem "Presente do dia." sobreposto à barra de Energia no LCD
  (anterior a esta história).

## 3. As correções da ADR-0064 neste sprint

| Correção | Exercitada? | Funcionou? |
| --- | --- | --- |
| §1 duas orientações na mesma história | Sim, `SB-010` (null; depois gravar o save corrigido + teste do álbum) | **Sim.** 1ª nota → 1 task; 2ª → 3 tasks em ordem (testes → correção → telas), sem tarefa aberta duplicada. A task 8 refez um pedaço da task 6 já concluída (o §1 só retira tarefas abertas) — desperdício pequeno. |
| §2 tela aprovada com problemas como referência | Parcial | A `SB-011` (cita a SX-002, com 3 defeitos) saiu bugfix, sem fase de desenho; a `SF-027` herdou a SX-003 sem desenhar (`design.kept`). O texto do fundador chegou à spec ("siga a SX-002"), mas o `cited_screens_reference` do UX não rodou. **Não validado.** O resumo de telas da spec tinha o corte da falha 59. |
| §3 Worker que só lê é mandado escrever | Sim, `SF-027` tasks 1 e 3 | **Não bastou** (falha 63): 5 avisos ignorados duas vezes. A lista de arquivos lidos para a nova tentativa funcionou: as retentativas escreveram em 16 e 24 chamadas. Reforçado em `0838d93`. |
| §5 história retirada e readmitida | Sim, `SB-007` (reuniões C-063 e C-064) | **Sim** para o caminho (volta ao backlog, readmissão em SPEC/intake, rodou e foi aprovada). Não havia base nem worktree próprios para descartar, então essa metade não foi vista. Atrito: o commit exige o "pedir avaliação" formal mesmo depois de o PO concordar no chat. |
| §7 reescrita pior não é entregue | Não | A `SR-006` foi aprovada na 1ª revisão; não houve reescrita. |

## 4. Commits desta sessão (todos com teste em `tests/test_sp023.py`, suíte 1272 verde)

`ed53a53` entregues antigos na reunião + tipo decidido descarta `analytics` ·
`fd95f6d` corte das telas aprovadas em linha inteira com a pasta ·
`34ae970` cartão mostra o tier da última chamada ·
`812d0e0` resposta no intake volta à fila ·
`71ddcc8` resumo de reserva não repete o título ·
`52fe013` só menções entre aspas fazem uma lista de irmãos ·
`0838d93` consultas fechadas após dois avisos ignorados.

## 5. Próximos passos

1. Falha 65 (proporção de testes em bugfix e promoção a COMPLEX por task de teste) — mudança de
   regra; vale decidir antes do SP-024.
2. Falha 64 e 66: decisão do fundador sobre o modelo do tier 1 / esforço de raciocínio e o saldo
   da Xiaomi.
3. §2 e §7 seguem sem validação ao vivo: um card de **design** que cite tela aprovada com
   problemas, e um relatório que a revisão recuse.
4. Falhas baixas 54, 55, 57, 67 numa limpeza de texto.

## 6. Correções depois do sprint (19/10)

- **Falha 65** (`26623a3`): o teto de dois testes por critério vale também para bugfix STANDARD, e
  o plano recebe a regra; uma task cujo primeiro arquivo é de teste não promove a história a
  COMPLEX e roda no tier padrão do Worker.
- **Falha 57** (`bb5b5b2`): dia, semana e mês do orçamento começam à meia-noite local (a semana
  virava domingo 21h em São Paulo); a reunião conta todas as histórias do último sprint, diz
  quantas foram canceladas e de quando é o gasto.
- **Falhas 54, 55, 67** (`ef3b22b`): card de desenho entregue aparece fechado, com a construção
  como outra história; os prompts que nomeiam arquivo pelo papel nomeiam chave e variável pelo
  que guardam; frase sobre o Worker ou quem julgou o quê sai do resumo da entrega.
- **§1, task refeita** (`75329cb`): a causa era o corte do `tasks.md` em 3000 caracteres no ajuste
  do plano (a T6 começava no 3551); agora o ajuste vê todas as tasks.
- **Falha 66 e rota** (`2d8ec6e`): erro no primeiro da fila passa ao próximo na hora; o primeiro
  descansa 5 min (erro) ou 30 min (402).
- **Sugestão de modelos** (`3d30e6f`, `0580b03`, `e8a95c8`): teste ausente preenchido pelo
  índice de inteligência, cobertura de 70% em Geral e Engenharia, preço pela proporção da
  fábrica para modelos com 100+ chamadas e, como informação, pela média para os demais.

- **§5, "pedir avaliação"**: a fala do PO numa reunião do sprint em andamento vale como a avaliação
  dos cards que estão entrando (emenda da ADR-0018); card incluído depois dela ainda pede avaliação.
- **Falha 64**: o fundador trocou o modelo do tier 1 em 19/10. Corte de cobertura de Estratégia e
  Rotina mantido em 60% (decisão do fundador).

Seguem abertos: §2 e §7 sem caso ao vivo.
