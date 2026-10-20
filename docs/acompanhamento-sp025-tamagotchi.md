# Acompanhamento do SP-025 — Tamagotchi retrô (20/10/2026)

Sprint montado e acompanhado no papel de fundador, pela API do painel (:8765) e por `loompa inbox
reply`, para validar ao vivo as correções feitas depois do SP-024 (`18b521c..1e02f22`). Primeiro
sprint feito com a skill `/founder-sprint` (`.claude/skills/founder-sprint/SKILL.md`). O painel foi
reiniciado a cada correção (logs `~/.loompa/dashboard-1020a..c.log`).

**Resultado:** 3/3 entregues, 02:24 → 06:51 (4h26, −41% em relação ao SP-024). Histórias: US$ 3,57
(−13%). Retrabalho 9 (antes 1), 6 bloqueios, 13 respostas do fundador. Modelos: tier 2 GLM-5.3-flash,
tier 1 GPT-6.1-sol, Architect MiMo-v2.6-pro. O Haiku saiu da configuração.

| Card | Rota | Custo | Desfecho |
| --- | --- | --- | --- |
| SR-008 mecânicas de retorno depois do 7º dia | research | US$ 0,06 | 3 pedidos de ajuste; a 3ª versão saiu boa, com fontes |
| S-080 destinos finais por cuidado | code | US$ 2,57 | entregue só a 1ª fatia (histórico de cuidados); os finais não têm card (falha 82) |
| SF-024 ler dias passados no resumo | code com tela | US$ 0,94 | 1 ajuste de posição, depois aprovado |

## 1. Montagem

- Brainstorm (`POST /meeting`): 1 card novo, o `SR-008`, mais 1 pergunta de escopo, que foi para o
  inbox **depois** que o card já tinha entrado no sprint (falha 86).
- Sprint Meeting C-068: o PO propôs os 3 cards pedidos. **[baixa]** No mesmo turno, ele mandou antes
  uma mensagem não pedida, propondo dividir o S-072 em 3.

## 2. Falhas e correções

- **[80 — alta, corrigida `97bfb54`]** Depois de o fundador pedir aprofundamento, a reescrita perdeu as 16
  fontes que a 1ª rodada tinha verificado e entregou "não consegui verificar as fontes". A
  `b91282e` só guardava as fontes quando a rodada vinha da revisão. Agora qualquer reescrita guarda
  as fontes.
- **[81 — alta, corrigida `513108c`]** Depois do pedido do fundador, o brief ainda trazia a crítica
  **antiga** da revisão como "fix these first", e a rodada recebia um terço das consultas (o
  `handoff["research_review"]` nunca era limpo). O Analyst gastou as 4 iterações relendo arquivos e
  rebaixou os próprios achados. Agora o pedido do fundador substitui a crítica. A 3ª versão fez 21
  buscas e saiu "mais forte que a anterior".
- **[82 — alta, corrigida 20/10]** A spec do S-080 dividiu o pedido em "S-080A" (registrar o histórico
  de cuidados) e "S-080B" (finais feliz e triste, a decisão que o fundador tomou no inbox) e mandou o
  S-080B para `out_of_scope`. **Nenhum card foi criado** e a entrega não avisou o fundador. O núcleo
  do pedido se perdeu em silêncio. Proposta: um corte da spec que tire do escopo uma parte do
  título/pedido vira uma nota no inbox com opções (desdobrar com `parent` / manter dentro), como a
  ADR-0062 já faz com o `prerequisite` do Architect.
- **[83 — alta, corrigida `72d6f85`]** O juiz de aceite recebia o diff cortado em 16 mil caracteres. Os
  testes de "Novo ovo"/"Recomeçar", no fim de um arquivo de 661 linhas, nunca chegavam a ele, e o
  mesmo critério reprovou em todas as rodadas, inclusive no tier 1, enquanto os 1824 testes passavam.
  Agora o teto é 60 mil e, acima dele, o espaço se divide entre os arquivos (`fit_diff`): cada arquivo
  mantém o seu começo.
- **[84 — média, corrigida 20/10]** O desenho aprovado do SF-024 mostra um dia **escolhido** no campo
  (estado depois de uma interação). O `setup` só sabe `storage`, `clock` e `at_ms`, então a foto da
  página construída nunca alcança esse estado, e a comparação mostra estados diferentes. Opções:
  ações no `setup` (`fill`/`click`) ou recusar, na rodada, um estado que o `setup` não reproduz.
- **[85 — média, corrigida 20/10]** O texto da regra contra bastidor (`048bfdf`) está só no prompt, e o
  GLM-flash ignorou nas 3 versões ("Esta rodada recuperou…", "o rascunho anterior"). Proposta: uma
  checagem em código das frases de bastidor no texto ao fundador, com uma nova tentativa.
- **[86 — média, corrigida 20/10]** A pergunta de escopo do brainstorm ("só retorno ou também abandono?")
  chega ao inbox solta, e o card começa sem a resposta. Deveria ir junto com o card (nota do
  fundador) ou segurar o card até a resposta.
- **[87 — média, corrigida 20/10]** A T5 do SF-024 bateu no teto de 49 chamadas lendo `read_file` em
  janelas de 60–130 linhas (8 leituras de 120 linhas). A mensagem diz "Calls it kept repeating:
  read_file … (x1)", o que não descreve repetição nenhuma.
- **[88 — média, corrigida `0137143`]** A T5 se recusou a mexer em 9 falhas dos testes **da própria
  história** (de outra tarefa do mesmo plano) e perguntou ao fundador como agir. É uma decisão de
  orquestração: deveria ir ao Architect/reordenação, não ao inbox.
- **[89 — baixa, corrigida 20/10]** Texto ao fundador com ponto decimal: "US$ 0.01", "US$ 1.61", "teto de US$ 1.50"
  e o relatório do sprint inteiro. Em pt-BR é vírgula.
- **[90 — baixa, corrigida 20/10]** Cada reinício do painel cancelou a etapa de dev em curso do S-080 (4 min + 13 min
  perdidos), o que ajudou a passar o teto de US$ 1,50. Reiniciar só com a fila parada, ou retomar a
  tarefa em vez de cancelá-la.
- **Correções de 84–90 (20/10).** 84: o `setup` aceita `actions` (`click`, `fill`, `select`); a
  foto da página construída executa as ações, e uma ação que não acha o elemento vira nota na
  comparação. 85: código acha as frases de bastidor no relatório, pede uma reescrita e corta o que
  sobrar. 86: a pergunta do brainstorm vai num recado que nomeia os cards; eles só começam depois
  da resposta, que entra como nota do fundador. 89: todo valor em US$ de um recado e do relatório
  sai com vírgula. 90: uma tarefa retomada depois de um reinício recebe a lista do que a execução
  interrompida deixou sem commit e continua dali.
- **[64 — recorrente]** Uma chamada do Architect no MiMo-v2.6-pro levou 37 min (40 mil de saída) no
  plano do SF-024.

## 3. Correções verificadas

| Commit | Exercitada? | Funcionou? |
| --- | --- | --- |
| `b91282e` reescrita guarda as fontes | Sim, SR-008 | **Não** no caminho do fundador → `97bfb54` + `513108c`; depois sim |
| `048bfdf` sem bastidor no relatório | Sim | **Não** (só prompt; falha 85) |
| `672a846` toda parada passa pelo Architect | Sim, SF-024 T5 | Sim: revisões de cerca antes do inbox |
| `e039d81` UX com foto da página construída | Sim, SF-024 | Sim: o brief traz "The product as it is built today" e o desenho reproduz a página |
| `1e02f22` `first_visit:false` sem setup recusado | Em parte | O desenho veio com `setup` e `first_visit:false`; o estado precisa de interação (84) |
| `18b521c` vaga com limite próprio (128k) | Não | o Haiku saiu da configuração; 0 cortes |
| `fe661bd` 402 dobra a pausa | Não | nenhum 402 neste sprint |
| ADR-0061 sobreposição espera e replaneja | Sim | SF-024 esperou o S-080 e ajustou o plano |

## 4. Oportunidades

1. **82** é a maior: uma entrega "verde" sem o que o título promete. Vale também um sinal no
   relatório: critérios sem relação com o título.
2. Leitura de arquivos: `read_file` sem `lines` devolver o arquivo inteiro até N linhas, e o teto de
   chamadas contar leituras seguidas do mesmo arquivo como uma só.
3. O juiz de aceite agora lê 60 mil caracteres. Medir no próximo sprint quanto isso custa no tier 1.
4. Custos de 7 dias no `loompa costs` mostram US$ 24,32 em 11.555 chamadas, bem acima dos sprints
   somados: conferir o que entra em "Histórias" fora dos sprints.

## 5. Commits desta sessão

`97bfb54` reescrita do fundador guarda as fontes · `513108c` pedido do fundador tira a crítica
antiga · `72d6f85` juiz lê o começo de cada arquivo. Testes em `tests/test_research.py` e
`tests/test_sp025.py`.

## 6. Análise de custo e correções (20/10, depois do sprint)

O S-080 custou US$ 2,57. Cerca de US$ 1,2 disso foi retrabalho: tentativas perdidas nos reinícios
do painel (90), três rodadas do juiz que reprovava sem ver os testes (83) e duas tentativas da T4
no tier 2. O Worker foi para o tier 1 porque o Architect marcou as tarefas 1, 2 e 3 como COMPLEX,
e não por causa da história. Desde 15/10, o `src/casca.js` (1.920 linhas) foi lido 605 vezes, o
`tests/helpers/falsos.js` 215 vezes, e o Analyst, o Architect e o UX abriram 44 histórias com
`list_dir .`.

Correções:
- **Tiers:** a complexidade da história sobe o tier só fora da etapa DEV (`routing_complexity`).
  Na DEV, todo agente (Worker, UX de história de desenho, Analyst no relatório) segue a sua tarefa.
- **Contexto inicial:** todo laço com ferramentas de leitura recebe o contorno do repositório e os
  arquivos de configuração inteiros. O Worker e o Architect recebem também os ajudantes de teste
  inteiros (`agents/preload.py`), e cada tarefa recebe os arquivos que cita: inteiros se cabem,
  senão o contorno.
- **Releitura:** uma leitura cujo trecho já está no contexto é respondida com um ponteiro, mas só
  enquanto o arquivo não mudou (hash do conteúdo) e o resultado anterior continua inteiro, sem poda
  nem corte. Escrever em outro arquivo não invalida mais a leitura. Um arquivo que vai no prompt
  entra inteiro ou fica de fora. Rodadas seguidas que só leem o mesmo arquivo não gastam o teto
  (até +50%). "(x1)" saiu do diagnóstico (87).
- **82:** a spec declara `deferred`, e uma linha do `out_of_scope` que cita uma fatia da própria
  história também conta. Com a spec aprovada, o fundador decide no inbox: card no backlog
  (dependendo desta história), fazer dentro, ou deixar de fora.
- Card **SF-031** (dividir o `casca.js`) gravado pelo Product Owner.

## 7. Contexto dos laços: investigação e correções (20/10)

- A compactação existia e funcionava como escrita. O problema era o limite, contado em
  caracteres: 200 mil caracteres, supondo 4 por token. Nos rastros da tamagotchi, o código com
  números de linha e o português dão de 2 a 3 caracteres por token (GLM 2,9; GPT-6.1 3,2;
  MiMo 2,1 a 2,8; Haiku 2,1). Os históricos chegavam a ~100 mil tokens sem nada ser compactado:
  no SF-027, 40 de 265 chamadas do Worker passaram de 80 mil tokens; no SF-010, 140 de 439.
- O MiMo direto (provedor xiaomi) contou 221 mil tokens de entrada para 199 mil caracteres
  (SF-010, 15/10), menos de 1 caractere por token. A causa não está verificada: o raciocínio não
  é reenviado pela fábrica.
- Não havia tratamento para o erro de contexto excedido: ele caía para o próximo modelo, que
  recebia o mesmo pedido.

Correções:
- `context_compact_tokens` (64 mil): o limite vale também em tokens, convertido pela proporção
  medida na própria chamada (2,5 até a primeira resposta). Vale o que chegar primeiro.
- A cada compactação, uma nota de progresso montada em código, sem chamada de modelo, vai no
  resultado mais novo: arquivos alterados e lidos, última execução de testes e lint, causa
  declarada.
- `ContextOverflow`: o roteador não troca de modelo nesse erro. O laço compacta tudo menos os 2
  últimos resultados, põe a nota e chama de novo uma vez.

## 8. Menos rodadas de correção (20/10)

1. **Reinspeção:** a comparação com as telas aprovadas só roda de novo quando a correção mexeu em
   código que não é teste (`product_diff_key`). As fotos ficam numa pasta própria, porque cada
   rodada limpa a pasta de capturas. O juiz já reavaliava só os critérios abertos.
2. **Teste vermelho primeiro:** a correção pedida pelo Inspector começa com um teste que falha por
   causa do achado de comportamento (`RED_FIRST`).
3. **Evidência do juiz:** cada critério reprovado traz `needs` (a evidência que o provaria). Se o
   diff já tem essa evidência, um segundo olhar lê só aqueles arquivos, inteiros, antes de
   reprovar (`_second_look`, até 3 por julgamento). O `needs` também vai para a correção.
4. **Rastreabilidade em código:** ao fim de cada tarefa, os testes do plano ("Critério N → arquivo
   'nome'") que ficam num arquivo que a tarefa cita precisam existir. Só os nomes entre aspas são
   conferidos. O que faltar entra na rodada de complemento que a autoverificação já abre.
5. **Tentativa sem progresso:** uma tarefa que parou sem escrever nada no tier base vai direto
   para o tier de cima. Acima do base, as tentativas seguem como antes.
6. **Falha 88:** os testes que uma tarefa posterior cita são dela. O `run_tests` avisa quando
   todas as falhas são desses testes, e uma parada do Worker que os cita volta para ele com essa
   informação (uma vez por arquivo), sem ir ao fundador.
