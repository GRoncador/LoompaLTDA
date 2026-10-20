# Acompanhamento do SP-024 — Tamagotchi retrô (19/10/2026)

Sprint acompanhado no papel de fundador pela API do painel (:8765) e por `loompa inbox reply`,
para validar as correções do SP-023 e os §2 e §7 da ADR-0064 ao vivo. Painel reiniciado a cada
correção (logs `~/.loompa/dashboard-1019e..i.log`).

**Resultado:** 3/3 entregues, 13:43 → 21:14 (7h31). Histórias US$ 4,10; com brainstorm e
reunião, US$ 4,82. O tier 2 passou a ser Claude Haiku 5.5 com raciocínio `max` (escolha do
fundador), e isso explica a maior parte do tempo e do custo.

| Card | Rota | Custo | Desfecho |
| --- | --- | --- | --- |
| SR-007 retenção D1/D7 de pet virtual | research | US$ 0,57 | recusado na 1ª revisão, aprovado na 2ª com ressalvas |
| SX-004 ficha de detalhe do Álbum (cita SX-002) | design | US$ 1,16 | 5 rodadas de desenho, aprovado |
| S-112 plano B do presente | code com tela | US$ 2,37 | 4 rodadas de desenho, passou do teto (liberado), aprovado |

## 1. Brainstorm C-065 e reunião C-066

- Brainstorm: 3 ideias → `SX-004`, `SR-007` novos, e a terceira ligada ao `S-112` existente, sem
  duplicata. O PM avisou sozinho que o jogo não guarda a data de obtenção — **acerto**.
- O turno do PM levou 9 min e o parecer do Analyst mais ~10 min, porque fez as buscas da própria
  pesquisa (limitado a 8 rodadas, por desenho).
- **[baixa]** A limpeza do backlog na reunião revisou SF-024 e SF-018 duas vezes, em dois turnos.

## 2. Falhas e correções

- **[68 — alta, corrigida `d86e9d4`]** Claude pela OpenRouter não usava cache de prompt:
  `cached_tokens` = 0 em todas as chamadas de um laço de ferramentas. A OpenRouter só usa o cache
  com `cache_control` no topo da requisição. Depois da correção, 31 de 43 chamadas usaram cache.
- **[69 — alta, não corrigida: decisão do fundador]** Haiku 5.5 com `reasoning_effort: max` gera
  50–66 mil tokens de saída por chamada, e várias bateram no teto de 96 mil (`cut`): 20–28 min
  perdidos em cada uma (spec, UX, Worker ×3, revisor). É o maior gargalo de velocidade do sprint.
- **[70 — alta, corrigida `d80643f`]** A rodada 1 do SX-004 tinha o conteúdo espremido em 204
  de 390 px: um `<svg>` só com definições de sprite, ao lado do `<main>` num `body` flex. Nada
  rolava de lado nem saía da caixa, então nem a checagem em código nem o olhar do modelo viram
  (zero problemas). A SX-002 aprovada tem o mesmo defeito, e é ele que causa "nomes quebram no
  meio da palavra". Agora um bloco ao lado do conteúdo, que o deixa com menos de 70% da largura no
  celular, é um problema de layout.
- **[71 — média, não corrigida]** Um relatório recusado volta à fase de pesquisa e refaz tudo
  (23 buscas, 40 min) em vez de corrigir só o que a revisão apontou.
- **[72 — baixa]** O texto do relatório ao fundador cita bastidor ("resolve a pendência da
  checagem anterior").
- **[73 — média, não corrigida]** Na 1ª rodada do S-112, o UX inventou outra tela do jogo (sem a
  carcaça, botões ao lado do LCD), mesmo tendo lido `index.html`. Para tela já construída, ele
  não recebe a foto ou o markup renderizado da página atual, como recebe das telas aprovadas (§2).
- **[74 — alta, corrigida `e7d65e9`]** Cada rodada de desenho recebia só o pedido de ajuste e
  redesenhava do zero: a rodada 3 do SX-004 desfez o sprite apagado da rodada 2. Agora a rodada n
  recebe o HTML da rodada n−1, inteiro, e o nome das pastas das anteriores.
- **[75 — alta, corrigida `492d864`]** Rodadas 3 e 4 do SX-004 desenharam de novo o sprite escuro
  porque os critérios 3 e 5 diziam "o mesmo sprite". Os critérios só são revistos antes do plano,
  o que não existe num card só de desenho. O prompt do UX agora diz que, quando o ajuste do
  fundador contradiz um critério, vale o fundador, e o UX nomeia o critério que muda. A rodada 5
  saiu certa.
- **[76 — alta, corrigida `2d6c81c`]** A task 3 do S-112 escreveu duas vezes e depois leu 45 vezes
  em 55 min, ignorando 9 avisos: o bloqueio de `0838d93` só valia para task sem nenhuma escrita.
  Agora conta as consultas desde a última escrita.
- **[77 — baixa]** Trocar `tama-retro-v4` por `v5` em dois testes de outras partes foi perguntado
  ao fundador, embora o Architect tivesse liberado sozinho outro arquivo fora do plano minutos
  antes.
- **[78 — média, corrigida `28613e8`]** `read_file` com `lines: "360,390"` levantou `ValueError`
  e derrubou a etapa de dev inteira (recuperada por nova tentativa). Agora argumento malformado
  é erro da chamada.
- **[79 — média, não corrigida]** O desenho aprovado do S-112 mostra o momento do presente, mas
  veio sem `setup`/`at_ms`. A página construída foi fotografada na primeira visita, sem caixinha,
  e o fundador recebeu uma comparação que não mostra a mudança.
- **[66 — recorrente]** Xiaomi 402 em quase toda passagem pela fila.

## 3. ADR-0064 §2 e §7

| Correção | Exercitada? | Funcionou? |
| --- | --- | --- |
| §2 tela aprovada com problemas como referência | Sim, `SX-004` cita a SX-002 | **Em parte.** O UX seguiu o visual e corrigiu o contraste listado, mas copiou a estrutura do markup e com ela a **causa** de outro defeito (falha 70): a lista de defeitos descreve sintomas. A checagem nova pega essa causa em qualquer rodada. |
| §7 reescrita pior não é entregue | Sim, `SR-007` | **Caminho certo, metade vista.** A 2ª revisão apontou 5 problemas contra 6 da 1ª, então a reescrita foi entregue com as ressalvas. O caso "a reescrita piorou" (restaurar a 1ª) segue sem caso ao vivo. |

## 4. Commits desta sessão

`d86e9d4` cache do Claude pela OpenRouter · `d80643f` conteúdo espremido no celular ·
`e7d65e9` rodada nova parte da anterior · `492d864` ajuste do fundador vale sobre o critério ·
`2d6c81c` consultas fechadas desde a última escrita · `28613e8` argumento malformado não derruba
a etapa. Testes em `tests/test_sp024.py`, `tests/test_smoke.py`, `tests/test_streaming.py`,
`tests/test_aci.py`. A suíte completa rodou verde (1290) depois das três primeiras correções; as
três últimas rodaram nos arquivos que tocam.

## 5. Próximos passos

1. **Falha 69**: decisão do fundador sobre o esforço do tier 2. Opções: `high` em vez de `max`,
   ou um teto de raciocínio, ou, depois de um `cut`, repetir no mesmo modelo com esforço menor em
   vez de passar adiante.
2. **73 e 79**: o UX recebe a página atual renderizada (markup e foto) para telas já
   construídas, e um desenho que mostra um estado diferente da primeira visita sem `setup` é
   recusado em código.
3. **71**: a reescrita do relatório parte do relatório recusado, não de uma pesquisa nova.
4. §7 com reescrita pior segue sem caso ao vivo.
