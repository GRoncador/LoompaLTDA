# Revisão do SP-020 — Tamagotchi retrô (16/10/2026)

Sprint rodado pelo Gustavo (reunião C-054), revisado depois nos dados: `state.db` (eventos, uso,
caixa de entrada), rastros em `.loompa/traces/` e o git do produto.

## 0. Contexto que muda a leitura

- **O SP-020 rodou no motor antigo.** O motor que rodou o sprint subiu em 15/10 às 22:26
  (`tamagotchi-run-2226.log`). Os commits da ADR-0061 são de 23:53 a 00:35, e o sprint começou
  01:31. O motor só foi reiniciado com o código novo às 09:06, depois do fim. Assim, o SP-020
  **não valida a ADR-0061**: os defeitos que ela já corrige apareceram de novo, como esperado.
- 4 de 4 entregues: S-081, S-099, SB-004 e SB-005. Começou 01:31 e terminou 09:05 (7h34). US$ 0,88
  e 6,2 h de modelo, tudo pela OpenRouter, porque a Xiaomi direta deu 402 (sem saldo, pausa de
  6 h).
- SB-004 levou 3h13 ativas e US$ 0,56. SB-005 levou 2h46 e US$ 0,25. Cerca de 4h20 foram de espera
  pelo aceite (o fundador dormia).

## 1. Falhas novas (o código atual ainda tem)

### 1.1 O sprint fechou sem relatório, Kaizen, health e aviso ao fundador — grave

- `sprints.closed_at` = 12:05:09, mas não houve `sprint.done`, `kaizen.batch_judged`,
  `factory.health` nem `sprint.report`. Não existe `reports/SP-020.md`, não chegou a nota "Sprint
  SP-020 concluído" e falta a chave `sprint_report_pending:SP-020`.
- O Architect estava julgando o lote do Kaizen (lendo `src/casca.js`) de 12:05:13 a 12:05:40. O
  motor foi parado às 12:06:04 para o reinício.
- Causa (`MasterAgent.close_finished_sprints`, master.py ~402):
  1. `board.close()` grava CLOSED;
  2. `KaizenAgent.close_batch()` roda, com chamadas de modelo que levam minutos;
  3. **só depois** grava `REPORT_PENDING`.

  Uma parada no passo 2 deixa o sprint fechado e sem nada pendente, e nenhuma passada retoma. O
  comentário do SP-010 ("set before the report") protege só o relatório, não o lote do Kaizen.
- Os achados do Kaizen não se perdem: seguem em `pending_learnings` e serão julgados no próximo
  fechamento. Perdem-se o relatório, o health, a nota ao fundador e a revisão de fase
  (`_review_phase`).
- **Correção sugerida:**
  - gravar `REPORT_PENDING` junto com o `board.close()`, antes do Kaizen;
  - mover o `close_batch` para dentro do caminho retomável (`_report_closed`). Ele é idempotente,
    porque julga só o que está pendente;
  - teste: interromper o `close_batch` com `EnginePaused` e conferir que a passada seguinte
    escreve o relatório.
- **Conserto pontual do SP-020:** gravar `sprint_report_pending:SP-020 = 1` no kv da tamagotchi.
  A próxima passada do motor gera o relatório. Falta a revisão de fase, que só roda quando
  `closed` não está vazio.

### 1.2 A saída de testes é cortada e as falhas somem — grave, causa principal do tempo da SB-004

- **Sintoma:**
  - T1 da SB-004 (reprodutor): 82 min, três `reproducer_retry` (dois no tier de cima) e
    `bugfix.reproducer: not_reproduced, failing []`;
  - o Worker chegou a escrever um "marcador temporário de diagnóstico" para descobrir se o arquivo
    dele rodava;
  - a fábrica gravou um aprendizado falso: "o teste de reprodução não falhou antes da correção".
- **O que de fato aconteceu:** reproduzi `9272cec` num diretório à parte. O reprodutor estava
  **vermelho, como devia**: 6 falhas, todas em `tests/abertura_retorno_adiado.test.js`.
- **Causa, em duas partes:**
  1. **`run_command` guarda só os últimos 200 KB** (`aci/runner.py:81`, `max_output=200_000`). O
     TAP da suíte tem 424 KB (1.335 testes). Os `not ok` de arquivos que vêm cedo na ordem
     alfabética ("abertura…") caem fora, e o rodapé `# fail 6` fica. O resultado foi
     `[node:test] FAIL (1327 passed, 6 failed, 2 skipped)`, sem nenhum nome. Conferido:
     `summarize_tests(saída_inteira)` acha as 6 falhas, e `summarize_tests(saída[-200_000:])` acha 0.
  2. **O seletor não estreita.** `run_tests(selector)` e `_new_failures` montam
     `"{command} {arquivos}"`, e com `npm test` = `node --test tests/` o resultado é
     `node --test tests/ tests/x.test.js`: a suíte inteira, sempre (o rastro com
     `tests/nao_existe.test.js` mostra o comando). Por isso a saída é enorme, e a "rodada só com
     os testes da história" da ADR-0061 (309de54) também não estreita neste produto.
- **Afeta também** o Inspector e o juiz (contagem sem nomes quando a suíte falha) e o aviso "falha
  fora da sua área" da ADR-0061, que depende dos nomes.
- **Correção sugerida:**
  1. Resumir **antes** de cortar: `run_command` devolve a saída inteira para o resumidor (ou
     guarda o começo e o fim), e só a cópia guardada é cortada.
  2. Seletor de verdade para node:test: quando o comando (ou o script `npm test`) passa uma pasta,
     a rodada com seletor troca a pasta pelos arquivos (`node --test <arquivos>`). Onde não der
     para estreitar, o resultado diz "suíte inteira rodou; o seletor foi ignorado".
  3. No reprodutor, `failed > 0` sem nenhum nome lido vira `status: "unverified"`, sem rodada nova,
     sem subir de tier e sem o aprendizado falso.
  4. Teste com uma saída TAP real de mais de 200 KB e a falha no começo.

### 1.3 A SB-005 tirou o produto da tela aprovada — o produto regrediu

- A SB-005 nasceu de uma nota da visão (com `vision_blocks=false`) no fechamento do SP-019. A
  revisão anterior já a marcava como cartão falso.
- A spec admite: "Não há arquivo de mockup no material: a fonte dos três desvios é o texto do
  Inspector". Mas **a tela aprovada da SF-010 existe** (`.loompa/design/SF-010/approved/
  abertura-quadro-1/main.html`) e tem `.botao-fisico { background-color: var(--color-surface) }`.
  É exatamente o "tan" que a visão chamou de desvio.
- O que foi para a `main`:
  - `estilo.css`: `.botao-fisico` e `#campo-apelido` trocaram `var(--color-surface)` por
    `#FFFFFF` literal;
  - a T4, acrescentada pelo Worker com a cerca liberada pelo Architect, reescreveu
    `tests/apelido.test.js`, o teste que guardava o token, para "o campo usa o branco aprovado".
    A própria spec dizia que nenhum teste existente seria ajustado para passar;
  - a correção do primeiro quadro (reancorar o relógio da abertura) mudou `src/casca.js`, mas o
    reprodutor **não** deu vermelho no CA3. Só CA7-CA10 falharam. O "desvio" do primeiro quadro
    era a foto tirada fora do instante (corrigido na ADR-0061 com `setup.at_ms`).
- **Por que nenhuma checagem pegou:**
  - `stray_colours` aceita `#FFFFFF` porque ele existe nos tokens (`on-primary`, que é cor de
    texto sobre o primário, não de superfície);
  - nada compara a troca de `var(--x)` por um literal;
  - nada compara a mudança com as telas aprovadas de histórias entregues.
- **Já corrigido na ADR-0061 (falta ver ao vivo):** nota da visão não vira cartão; foto no
  instante da animação.
- **Correção sugerida (fábrica):**
  1. `stray_colours`: um literal que substitui um `var(--token)` na mesma propriedade é achado
     ("use o token"), mesmo que o valor exista nos tokens.
  2. Uma spec que cita uma história com telas aprovadas lê o `main.html` aprovado. Um critério de
     cor ou tamanho que contradiz a tela aprovada é refutado na revisão do PO, como os critérios
     fora da paleta da ADR-0059.
  3. Revisão de cerca do Architect: liberar um teste existente que guarda um valor da tela
     aprovada pede o motivo do fundador.
- **Produto (decisão do Gustavo):** voltar os botões e o campo para `var(--color-surface)` e
  `tests/apelido.test.js` para o token, e decidir se a reancoragem do relógio fica (é inofensiva,
  mas não corrigiu nada provado). O título "Resumo do fundador" (CA9) e o `line-height` (CA10)
  foram reais e ficam. O ARCH-1 do Inspector sobre o título escrito por JS está na fila do Kaizen.
  Não abri cartão (regra: só com a resposta do fundador).

## 2. Repetições que a ADR-0061 já corrige (ver ao vivo no próximo sprint)

| O que se viu no SP-020 | Correção da ADR-0061 |
| --- | --- |
| SB-005: "o plano cria 3 arquivos de teste novos" recusado em 3 planos seguidos | "exatamente um arquivo de teste novo" no prompt do Architect |
| SB-005: replanejou do zero depois de cada `gate_open` (rodada 1 de novo às 07:53) | re-plano a partir do plano aprovado |
| SB-005 esperou S-099, depois SB-004 (duas esperas em série) | sobreposição espera todas de uma vez |
| SB-004: `reuse` com nomes separados por `/` dado como inexistente | entrada de reuso com vários símbolos |
| SB-004: testes em arquivos de 703/543 linhas | um arquivo de teste novo por história |
| SB-005 virou cartão a partir de nota da visão | nota da visão não vira cartão |

## 3. Menores

- **S-081 (remover asserções redundantes):** a higiene "2 asserções removidas" disparou numa
  história cujo objetivo era removê-las. Custou uma volta de self-check (~40 s). Sugestão: quando
  um critério manda remover asserções, a regra vira nota.
- **S-099:** `spec.checked` alarmou com `tama-retro-v0..v3`, que só existem em `tests/` (6
  ocorrências). A 2ª versão disse "fixture criada por esta história" e passou: uma volta, ~4 min.
  Sugestão: procurar o nome também nos testes antes de alarmar.
- **Inchaço de teste:** SB-004 com 552 linhas de teste para 54 de produto, SB-005 com 517 para 39.
  Cada corte custou ~20 min de Worker. A regra funciona, mas a causa é a mesma do SP-019 (teste ≈
  4× o produto).
- **Velocidade:** 6,2 h de modelo para 4 histórias pequenas. Só o Worker da SB-004 somou 2,3 h,
  boa parte por causa do 1.2.
- **402 da Xiaomi:** a OpenRouter assumiu sem perda, mas a reunião (PO) bateu no 402 antes. O
  saldo segue pendente com o Gustavo.

## 4. Ordem sugerida

1. 1.2 (saída cortada + seletor), que cega o Worker, o reprodutor, o Inspector e o aviso de área.
2. 1.1 (fechamento retomável) + chave do SP-020.
3. 1.3: as checagens de cor e de tela aprovada; a volta do produto é decisão do Gustavo.
4. Um sprint no motor novo para ver a ADR-0061 ao vivo (seção 2).

## 5. Correções aplicadas (16/10)

| Falha | Commit | O que mudou |
| --- | --- | --- |
| 1.1 fechamento sem relatório | 817d702 | O relatório fica pendente junto com o fechamento; o lote do Kaizen roda na parte retomável |
| 1.2 saída cortada e seletor | 8dd0e13 | O resumidor lê a saída inteira; o seletor troca a pasta do `node --test`/pytest pelos arquivos; falhas sem nome deixam o reprodutor "não verificado", sem rodada extra |
| 1.3 tela aprovada | 822bbd0 | A spec e a revisão do PO recebem as regras de estilo das telas aprovadas citadas; o Inspector recusa cor literal onde havia variável, e a mudança que tira o produto de uma tela aprovada (problema se a história cita a tela, achado se não cita) |

- `sprint_report_pending:SP-020 = 1` gravado: o motor escreveu `reports/SP-020.md` e a nota do inbox
  às 11:14. O lote do Kaizen não rodou (o motor ainda estava no código anterior), e os achados
  seguem na fila para o próximo fechamento.
- No histórico de `estilo.css` da tamagotchi, a checagem de tela aprovada só pega a mudança da
  SB-005.
- O motor (pid 60950, das 09:06) roda o código anterior a estas correções: precisa ser reiniciado.
- Suíte: 1.215 passaram.
