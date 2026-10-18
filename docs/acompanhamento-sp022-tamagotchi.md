# Acompanhamento do SP-022 — Tamagotchi retrô (18/10/2026)

Sprint de validação das correções da ADR-0063 (SP-021), acompanhado no papel de fundador pelo
painel e pelo terminal, sem editar a fábrica à mão. Painel reiniciado às 00:45 de 18/10 no código
`8728bbd` (log `~/.loompa/dashboard-1018.log`); `config.yaml` da tamagotchi ainda na revisão 7 no
disco, mas carregado com a 8 (tiers por tarefa vazios → `architect.plan`, `plan_review`,
`spec_review`, `amend` em tier 1 nas histórias COMPLEX, conferido).

## O que este sprint precisa mostrar

| Correção (ADR-0063) | Como conferir no SP-022 |
| --- | --- |
| §1 tiers em COMPLEX | `llm.call` por papel × tier das histórias COMPLEX: Architect/PO em tier 1 |
| §2 portão e desdobramento | nenhuma história planeja sobre branch vazia; nenhum card duplicado |
| §3 herança de tela | card de código cita a `SX-002` aprovada e herda; o card de design desenha |
| §4 correção de rota | aposentar `SF-021` e incluir `SF-022` (base `SF-023`) pela reunião |
| §5 regras do plano | sem idas e voltas de "irmãos listados"; testes de lista inteira já no plano |
| §7 cadeia | a dependente só escreve a spec depois da spec aprovada da base |
| §8 métricas | 2ª rodada lê a crítica; sem "busca na web indisponível"; remetente certo |
| §9 compliance | sem base legal para contadores anônimos; FACT_RULE |
| §10 textos | PM não se consulta; sem "fontes descartadas" falsas; épicos nos cards; contagem certa |

## 1. Brainstorm C-058 (18/10, ~00:50–01:05) — pausado antes do 2º OK

Sete ideias, uma por rota: (1) bug do som no iPhone, `interrupted` (bugfix); (2) construir o
Álbum conforme a `SX-002` aprovada (código com tela aprovada, COMPLEX esperado); (3) contador do
Álbum no Diário (cadeia); (4) desenhar a tela de ajustes de som (design); (5) guia do testador
beta (docs); (6) Play Store como TWA (pesquisa web); (7) quantos pets chegam a adulto (métricas).

- **[acerto, §10]** O anfitrião (PM) consultou PO, UX e Metrics, não a si mesmo; nenhuma
  "fonte descartada" falsa.
- **[acerto]** O PO achou duplicatas reais: ideia 1 = `SB-008`, ideia 2 = `S-073` (backlog), e
  6/7 sobrepostas a `SR-001`/`SR-003`. O fundador mandou reusar os cards e estreitar os relatórios.
- **[falha 30 — baixa]** O PO achava que o cartão do Diário "ainda não foi construído", porque a
  `SF-021` (duplicata) ainda está aberta no backlog com o título do cartão. Some quando ela for
  aposentada na reunião.
- **[falha 31 — baixa, recorrente]** "um arquivo do projeto" ainda aparece no parecer do UX
  (a reescrita em linguagem simples não pegou esse caso).
- Proposta do PO (aguardando o 2º OK, `/backlog`, em `loompa chat resume C-058`): C1 desenho da
  tela de som (P1), C2 contador do Álbum no Diário (P2, depende da `S-073`), C3 guia do testador,
  C4 relatório do delta TWA, C5 relatório de pets adultos. Pergunta aberta do PO: o guia entra
  antes dos relatórios?

Pausado a pedido do Gustavo; retomado em 18/10 com "pode seguir". Painel reiniciado no código
`cf7d564` (log `~/.loompa/dashboard-1018b.log`). Resposta ao PO: o guia entra antes dos relatórios;
`/backlog` gravou `SX-003`, `SF-026`, `SD-002`, `SR-004`, `SR-005`.

## 2. Reunião C-059 — SP-022 iniciado com 11 cards, `SF-021` aposentada

- Proposta do PO: só achados (`SB-008`, `SB-009` contraste = Kaizen UX-1, `SF-025` leitura única
  da chave no boot = PERF-1, `SF-017`, `SB-007`). Os cards novos ficaram de fora por "não servir
  ao objetivo de corrigir achados", objetivo que o fundador não deu.
- **[falha 32 — baixa]** O PO disse que a `S-073` "espera o desenho SX-002 ser aprovado", mas a
  `SX-002` já está aprovada. A conferir no portão de design.
- **[falha 33 — média, corrigida em `7a93da2`]** `/depende SF-022` (sem base) respondeu "ajustei",
  mas `/aposentar SF-021` seguiu recusado: fora de uma reunião do sprint em curso, a checagem só
  lia as bases do backlog, embora o commit grave as do rascunho em qualquer reunião. Teste novo em
  `test_sprint_meeting.py`. Painel reiniciado de novo (`dashboard-1018c.log`).
- **[falha 34 — baixa]** `/depende SF-022 SF-023` recusa "SF-023 não está aberto". Ela está
  entregue, então ficar sem base é o certo, mas a mensagem devia dizer "já entregue, não precisa".
- **[falha 35 — baixa]** A coluna "obs" segue "Fora: …" depois de `/incluir`.
- Fundador: `/aposentar SF-021`, `/depende SF-022` (sem base), incluiu `SX-003`, `S-073`, `SF-026`,
  `SD-002`, `SR-004`, `SR-005` e `SF-022`, tirou `SB-007`. `/sprint`: **SP-022 rodando com 11
  histórias** (bugfix, código com tela aprovada, cadeia, design, docs, pesquisa web, métricas,
  Kaizen e débito).

## 3. Primeiras respostas (18/10, ~04:35)

- `SB-008` (bug do som no iPhone): entrega a US$ 0,01, aprovada pelo fundador → DONE.
- **[falha 36 — média]** O UX mandou 5 perguntas para desenhar o Álbum (`S-073`), mas a `SX-002`
  (o desenho do Álbum) já está aprovada. A spec da `S-073` não cita a `SX-002`: o brainstorm
  reusou o card antigo (ideia 2 → `S-073`) e o "conforme a SX-002 aprovada" do fundador não
  chegou ao card. Resposta do fundador: "siga a SX-002; no resto, a opção marcada".
- **[falha 37 — média]** `SF-017` (domínio) pediu uma escolha entre 5 opções. `loompa inbox list`
  mostra os rótulos sem as chaves de `-o`, então o fundador respondeu em texto ("deixar para
  depois"). A história voltou a SPEC em vez de voltar ao backlog. Acompanhar o que o Analyst faz
  com isso.
- `SX-003`: o UX fez 4 perguntas pertinentes, sem repetir o brainstorm. Respondidas.
- `SF-026`: perguntou o que o contador conta. Fundador: "só espécie e carcaça atuais". **[acerto,
  §7]** A spec da `SF-026` começou às 04:33, depois da spec da `S-073` aprovada às 04:30.
- **[observação, §1]** Nenhuma história do sprint é COMPLEX: a `S-073` também saiu STANDARD. Todas
  rodam no tier 2, o padrão, o que está certo. A subida só pode ser conferida se o plano promover
  alguma.
- `SF-025` (leitura única no boot): entrega aprovada. **[falha 38 — baixa, mesma família da 31]**
  O título no inbox virou "Ler a chave 'um valor do código'": a reescrita para o fundador trocou o
  nome da chave `contagens_diario` por um rótulo genérico, até no título da história.
- `SF-017`: com o "deixar para depois" em texto, o Analyst reduziu o card ao que o código pode
  fazer: validar o campo `dominio`, manter o marcador e listar compra, DNS e deploy como operação
  do fundador. O desfecho é bom. A falha 37 fica só como "o terminal não mostra as chaves das opções".
- `SD-002` (guia do testador): 155 linhas em `docs/guia-testador-beta.md`, com as três partes e um
  campo para o domínio sem endereço inventado. Aprovado. **[falha 39 — baixa]** A mensagem de
  entrega de um card só de documento ainda diz "as imagens abaixo mostram a página".
- **[falha 40 — alta, corrigida em `1a9566f`]** A `SF-022` parou em `plan_review` com erro interno
  quatro vezes (`FrozenInstanceError: cannot assign to field 'problems'`). Quando uma regra de
  prosa do plano está rebaixada a nota (ADR-0061, `gates.split`), o nó escrevia num `PlanReport`
  congelado. O defeito vem de `c32df24` e só apareceu agora porque é a primeira vez que uma regra
  do plano foi rebaixada nesta fábrica. A autocura tentou três vezes, duas com modelo mais forte,
  o que não ajuda num erro de código. Teste novo em `tests/test_sp022.py` (falha sem a correção);
  suíte inteira com 1243 testes verdes. Painel reiniciado (`dashboard-1018d.log`), `SF-022`
  retomada com "tentar novamente".
- `SF-017`: entregou só testes de validação do campo `dominio` (149 linhas) e foi aprovada.
- **[acerto, falha 40]** Depois da correção, a `SF-022` passou o `plan_review` e foi para DEV.
- `SR-004` (delta TWA): pesquisa boa e acionável, com a ordem certa (domínio → Play Console →
  `assetlinks`) e as duas chaves de assinatura. Aprovada. **[falha 41 — média, mesma família de
  9/31/38]** No texto ao fundador, `assetlinks.json` e `publicacao.json` viraram "um arquivo do
  projeto". A troca é do `audit` (texto ao fundador sem caminhos), e está certa como regra, mas
  apaga o sentido quando o arquivo é o assunto. Proposta para a próxima revisão: o prompt de quem
  escreve ao fundador nomeia o arquivo pelo papel ("o arquivo de vínculo do domínio") antes de a
  reescrita genérica entrar.
- `SR-005` (pets adultos): resposta certa e útil. Dá para calcular por aparelho; não dá para somar
  os 40 testadores, porque não há backend. Aprovada. **[acerto, §8]** O remetente é o Metrics
  Loompa e não aparece "busca na web indisponível". **[falha 42 — média]** As duas revisões do
  relatório o recusaram, e a 2ª veio *pior* que a 1ª (sem apoio 2 → 7, faltando 2 → 4). A
  reescrita não convergiu, e o relatório chegou ao fundador pelo teto de rodadas. Falta conferir
  se a 2ª versão leu a crítica da 1ª (o `_brief` deveria levá-la, §8). Fica para a revisão.
  `#resumo-fundador` (um seletor) passou pelo audit no texto ao fundador.
- **[falha 43 — alta, corrigida em `7daefbf` + `57ddb14`]** A `SF-022` pediu ao fundador "a etapa
  anterior do Diário", que já estava na `main` desde a SF-023. Ela saiu do SP-021 com a worktree de
  16/10 (base `f673d7f`, sem commits próprios) e voltou no SP-022 sobre ela. Planejou e construiu
  sobre um retrato de dois dias antes, porque a sincronização com a base só roda quando a história
  *volta* ao DEV (com `baseline` já gravado).
  - Correção 1 (`7daefbf`): uma worktree limpa e sem commits próprios, reaproveitada, é
    sincronizada com a base em `_ensure_worktree`.
  - **Efeito colateral visto ao vivo**: a sincronização seguiu o `built_on: SF-021` que ficou no
    estado da SF-022 desde o SP-021 e trouxe para a branch 546 linhas da `SF-021`, que tinha sido
    aposentada como duplicata. Pausei a esteira.
  - Correção 2 (`57ddb14`): `sync_refs` só traz a branch de um pai *ativo*. Um pai cancelado ou de
    volta ao backlog não é entrega.
  - O `built_on` antigo ainda faria `gone_under` barrar a entrega da SF-022 no fim. Por isso, o
    caminho do fundador é recomeçar a SF-022 do zero (cópia nova, worktree nova).
  - Fica para a revisão: uma história que volta do backlog deveria perder `built_on`, a integração
    e a worktree antiga.
- **[falha 44 — média]** `loompa sprint restart` recusa com "a esteira está rodando" mesmo com o
  painel pausado (a correção da falha 27 cobriu só a reunião). Caminho usado: reunião `/atual` →
  `/recomecar SF-022` → `/aplicar`, depois de a pausa terminar (uma chamada do UX da SX-003 levou
  mais de 7 min para fechar).
- `SF-022` recomeçada pela reunião C-060 (`/atual` → `/recomecar` → `/aplicar`): a original foi
  encerrada com o histórico, e a `SF-022B` nasceu limpa (sem `built_on`, sem worktree, dependendo
  só da `SF-025`). Painel reiniciado no `57ddb14` (`dashboard-1018f.log`).
- `S-073`: o UX desenhou o Álbum do zero, em vez de herdar a `SX-002` aprovada (consequência da
  falha 36), com carcaças genéricas `carcaca1..6`. A própria revisão de telas viu contraste
  insuficiente em 7 elementos e mandou assim mesmo, recomendando "pedir ajuste". Fundador pediu
  ajuste: contraste e seguir a `SX-002`. **[falha 45 — média]** "Pedir ajustes" nas telas levou a
  história para SPEC, não para o design. A conferir se a spec é reescrita à toa.
- **[acerto, 43]** A `SF-022B` está em DEV sobre a `main` atual: tem `src/diario.js` da SF-023 e
  nenhum `contagens_diario.js` da SF-021.
- `SX-003` (tela de som): o desenho segue as quatro respostas, com o LCD com o pet, o botão Som
  abaixo de Dormir, os três estados empilhados e a nota no fim. Faltava o controle de ligar e
  desligar; o fundador pediu ajuste. O ajuste de uma história só de desenho voltou para DEV (o
  design dela). O da `S-073`, de código com tela, voltou para SPEC (falha 45).
- `SF-022B`: a correção é uma linha em `privacidade.html` (`'contagens_diario'` na lista de
  chaves que "Apagar meus dados" limpa), com 253 linhas de testes e um helper extraído. Aprovada.
  A cadeia SF-021 → SF-022 do SP-021 fechou sem duplicata e sem código da cancelada.
- **[falha 46 — alta]** 2ª rodada de telas da `S-073`: só a tela do pet com o botão "Álbum". A
  tela do Álbum sumiu, e a spec reescrita continua sem citar a `SX-002`.
  - Causa da não herança: a `SX-002` foi aprovada com 3 problemas abertos na revisão (contraste,
    layout espremido a 390 px, faixa "Desenho para aprovação"). `_inherit_approved` só herda tela
    sem problema aberto, de propósito.
  - O resultado é ruim: o desenho que o fundador aprovou para ser a base do Álbum não serve nem de
    referência visual, e o "siga a SX-002" do fundador, dado na resposta das telas, não chega à
    spec nem ao UX.
  - Fundador pediu ajuste de novo, descrevendo em texto o conteúdo da SX-002 e pedindo layout de
    celular de verdade.
  - Fica para a revisão: uma tela aprovada com problemas deveria entrar como *referência* (cores,
    conteúdo) mesmo sem virar contrato, e a orientação do fundador num ajuste de telas tem de
    chegar ao UX.
- `SB-009` (contraste, Kaizen UX-1): uma cor (`--color-accent` #8BAC0F → #2C6E31). O token só é
  usado pelo aviso de fome, e o LCD tem constante própria (conferido na `main`). Aprovada.
  **[falha 47 — baixa, custo]** Foram 385 linhas de teste para trocar uma cor. A suíte do produto
  passa de 1559 testes. A proporção de testes (ADR-0030) não freia testes que comparam a página
  inteira antes e depois.
- `S-073` rodada 3: o Álbum com o conteúdo da `SX-002` (3 espécies, 6 carcaças com cores e anos,
  itens), layout de celular legível, "Obtidos: 2 de 9" e "Voltar". Aprovado. Com a orientação
  descrita em texto, o UX acertou. Foram três rodadas de telas onde uma bastaria, se a SX-002
  tivesse servido de referência (falha 46).
- **[acerto, §1]** A `S-073` foi promovida a COMPLEX no plano. Depois disso: Architect em tier 1
  (5 chamadas), revisão do plano do PO em tier 1, e as tarefas do Worker em tier 2 (cada uma pela
  sua complexidade). As chamadas anteriores à promoção ficaram no tier 2, sem refazer. É a regra
  do fundador funcionando ao vivo.
- **[falha 48 — média, tempo]** `S-073` T1 ("atualizar as listas fixadas da estrutura do
  index.html…", a tarefa que o `closed_set` da §5 manda planejar) levou **62 min** no Worker
  (tier 2, mimo-flash, 30 chamadas de ferramenta, 3 empurrões). Foi encerrada pelo detector de
  laço como *unfinished*, por US$ 0,05. Uma tarefa de "somar etiquetas a listas de teste" não
  deveria levar uma hora. A conferir na revisão: o texto da tarefa (longo, com 4 pedidos numa
  frase) e o tempo por chamada do modelo (~3 min cada).
- **[falha 49 — alta, corrigida em `0e73b68`]** Causa da falha 48: o T1 da `S-073` veio do
  pré-voo e pedia para somar às listas fixadas as etiquetas de uma seção que só o T3 desenha. Foram
  duas tentativas (62 + 35 min) sem uma linha alterada na worktree. O prompt do pré-voo pedia
  tarefas "BEFORE the change" e, na mesma lista, uma tarefa para adaptar um uso fora do plano que a
  mudança quebra, que só pode vir *depois*. O código punha todas no começo. Agora há `after_tasks`
  (0–2), anexadas ao fim do plano. Teste novo em `test_preflight.py` (falha sem a correção); suíte
  com 1245 testes verdes. O plano da S-073 já existia; não recomecei a história para não perder as
  três rodadas de telas aprovadas. Se ela travar, a resposta do fundador será "faça o T1 depois do
  T3".
- **[falha 50 — alta, corrigida em `e11e8c7`]** Com o T1 pulado, a `S-073` travou no T2. A tarefa
  mandava "somar src/album.js às listas de irmãos" de quatro testes que só *importam* módulos
  (`import … from '../src/casca.js'`). O Worker gastou 30 buscas por "irmãos" e foi parado pelo
  limite. Causa: `registries_left_out` contava qualquer menção ao caminho, inclusive linhas de
  import. Agora ignora `import`/`from … import`/`export … from`/`require(` (com o fecho de import
  em várias linhas). Teste novo em `test_sp022.py` (falha sem a correção); suíte com 1246 testes
  verdes. Fundador: "tentar de novo", com a orientação de não mexer nesses testes.
  Leitura: a regra `registry` (SP-019) e a `closed_set` (ADR-0063 §5) agora pesam mais que o
  trabalho na S-073: das 6 tarefas, a 1ª (closed_set, ordem) e parte da 2ª (registry, falso
  positivo) eram ruído das regras. Vale medir a precisão das duas na revisão
  (`gates.precision`).
- **[falha 51 — alta, não corrigida ainda]** As orientações do fundador, passando pelo
  `ArchitectAgent.amend`, embaralharam o checklist da `S-073`:
  - o amend retirou T3–T5 (marcados `[x]` com "retirada pelo ajuste") e anexou versões
    "reescopadas" no fim;
  - a 2ª orientação anexou de novo as mesmas três tarefas (T8–T10 e T11–T13 são cópias), sem
    retirar as do 1º amend, ainda abertas;
  - a T7, anexada antes por um pedido do próprio Worker ("atualizar as listas com as etiquetas
    da seção já criada em T3"), ficou numericamente antes das tarefas que criam a seção. O
    Worker rodou T2 → T6 → T7, e na T7 travou porque a tela não existia.
  - O fundador (`opt1`) mandou criar a tela primeiro e fazer cada tarefa repetida uma vez só.
  - Causa: o amend sempre anexa no fim (depois de qualquer tarefa aberta) e não deduplica contra
    tarefas abertas. Não corrigi ao vivo, porque inserir no meio renumera tarefas que o estado
    referencia por número (`tasks_done`). Proposta para a revisão: o amend retira as tarefas
    abertas que as novas substituem (em código, por semelhança de texto) e a execução segue a
    ordem do plano, não o número.
- `S-073`, falha 51 ao vivo: a 3ª orientação também só anexou (T14–T15), e o Worker voltou à T7
  pela ordem dos números. Caminho que funcionou: a orientação do fundador listou os *números* a
  retirar ("retire T7, T11–T15; fiquem T8, T9, T10; não acrescente tarefas"). O amend usou o
  `drop_tasks` e o Worker começou a T8. O fundador não deveria precisar ler o checklist e ditar
  números de tarefa; reforça a proposta da falha 51.
- `S-073`: depois da orientação concreta, a T9 saiu em 8 min e a T10 em seguida. Entrega com
  1124 linhas, 11 arquivos e a suíte do produto com 1593 testes, a US$ 0,73. Inspector: CONCERNS.
  O modelo de visão comparou com a tela aprovada e viu o aparelho do pet ainda visível embaixo
  do Álbum, o h1 faltando e o Voltar com outro estilo. TEST-1 apontou 18 leituras do texto da
  página no teste. Fundador pediu ajustes nos três pontos visuais. **[acerto, ADR-0061]** A
  comparação com a tela aprovada pegou o defeito que os testes deixaram passar.

### Para a revisão do fim do sprint (decidido pelo fundador em 18/10)

**[falha 52 — média] Rebaixamento de regras (ADR-0061) com evidência ruim.** A regra `reuse` do
plano foi rebaixada a aviso na tamagotchi depois de 5 alarmes com 4 "mantidos". Os 4 vieram
todos da `SF-022`, que planejava na worktree de 16/10 (falha 43): o Architect estava certo ao
manter as funções do Diário, mas o defeito era a árvore, não a regra. A única outra vez (SF-023)
a regra acertou. No sentido oposto, a `registry` tem 60 alarmes e 0 mantidos, logo parece
perfeita, mas errou na S-073 (falha 50), e o Architect obedeceu. Obediência conta como acerto.
Propostas:
- rebaixar só com alarmes de ≥ 3 histórias diferentes;
- dar ao fundador um caminho para desfazer um rebaixamento (hoje não há), e desfazer o da
  `reuse` na tamagotchi;
- medir a precisão também pelo desfecho: a tarefa que a regra fez nascer terminou ou travou.
- `S-073` 2ª entrega: os três ajustes foram feitos (aparelho escondido, h1 no topo, Voltar
  embaixo, largura total). Sobraram detalhes de estilo que o modelo de visão apontou (traço das
  bordas, cor do rótulo do Voltar, estilo do h1) e TEST-2 (25 leituras de texto no teste).
  Aprovada assim; os detalhes não viram card sem o fundador pedir.
- `SF-026` (contador no Diário): a linha "Álbum 0 de 9" ficou depois de "Dormiu", e a dependência
  da `S-073` foi respeitada (a SF-026 esperou o retrabalho da base). Inspector PASS com rechecagem.
  Aprovada. Observações:
  - **[falha 53 — baixa]** O achado UX comparou contra a rota `/desenho-diario-pet.html` da
    `SX-001` herdada, um arquivo de desenho que não existe no produto. É um falso desvio.
  - Foram 405 linhas de teste para 53 de produto (TEST-1, mais de 5x), outra vez a falha 47.

## 4. Fechamento do SP-022 (18/10, 12:27 de Brasília)

**11 de 12 entregues** (SF-022 cancelada e refeita como SF-022B). Duração 11h01 (SP-021: 1d 3h),
US$ 1,60 (SP-021: US$ 2,84), US$ 0,145 por entrega (−49%), 1.440 consultas (−20%), 16 bloqueios
e 27 respostas do fundador. A S-073 sozinha custou US$ 0,81 e levou 8h27, com 9 bloqueios.
Produto +786/−59 linhas; testes +2488/−113.

### As correções do SP-021 seguraram?

| Correção (ADR-0063) | Resultado no SP-022 |
| --- | --- |
| §1 tiers em COMPLEX | **Sim.** S-073 promovida: Architect e revisão do plano em tier 1; Worker pela tarefa |
| §2 portão e desdobramento | **Sim.** Nenhuma duplicata. A SF-026 esperou a base e o retrabalho dela |
| §3 herança de tela | **Parcial.** Design desenha (SX-003 ok); a S-073 não herdou a SX-002 (falha 46) |
| §4 correção de rota | **Sim, depois de `7a93da2`.** `/aposentar`, `/depende` e `/recomecar` pela reunião |
| §5 regras do plano | **Não.** `closed_set` virou tarefa fora de ordem (49) e `registry` contou imports (50) |
| §7 cadeia | **Sim.** A spec da SF-026 começou depois da spec aprovada da S-073 |
| §8 métricas | **Parcial.** Remetente certo e sem "web indisponível"; a reescrita piorou (42) |
| §9 compliance | Sem disparo neste sprint (nenhuma spec com dado pessoal) |
| §10 textos | **Parcial.** "um arquivo do projeto" segue apagando o sentido (38, 41) |

### Erros graves novos (todos corrigidos no sprint, com teste e suíte verde)
- 40 `1a9566f`: a revisão do plano quebrava ao rebaixar uma regra (relatório congelado).
- 43 `7daefbf` + `57ddb14`: a história de volta do backlog usava worktree velha, e a
  sincronização trouxe código de pai cancelado.
- 49 `0e73b68`: as tarefas do pré-voo vinham antes da mudança que adaptam.
- 50 `e11e8c7`: a regra `registry` tratava `import` como lista.
- 33 `7a93da2`: `/aposentar` ignorava a base trocada com `/depende`.

### Para a revisão do fim do sprint (abertos)
- **51 (alta)**: o amend anexa tarefas repetidas no fim e o Worker segue o número. O fundador
  precisou ditar números de tarefa.
- **52 (média)**: rebaixamento de regra com evidência ruim (`reuse` rebaixada por causa da
  worktree velha; `registry` "perfeita" porque é obedecida).
- **46 (alta)**: tela aprovada com problemas não serve nem de referência; a orientação do fundador
  num ajuste de telas não chega ao UX (3 rodadas de telas na S-073).
- **48**: o Worker em tier 2 gasta o orçamento de 30 passos lendo sem escrever (T9 da S-073
  só andou com a instrução concreta do fundador).
- 36 (brainstorm perde o "conforme a SX-002" ao reusar card), 37 (CLI sem as chaves das opções),
  42 (reescrita de relatório piora), 44 (`sprint restart` ignora a pausa do painel), 45, 47
  (testes 5–8x o produto), 53 (comparação com rota de desenho herdada), 32/34/35/38/39/41.
