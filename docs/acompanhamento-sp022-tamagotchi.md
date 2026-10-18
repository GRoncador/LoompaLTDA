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

## 5. Plano de correções de tudo o que segue aberto (18/10)

Cópia integral de `docs/plano-correcoes-pos-sp022.md`.

Tudo o que foi achado no SP-022 (falhas 30–53, `docs/acompanhamento-sp022-tamagotchi.md`) e nos
sprints anteriores e que **ainda não foi corrigido**, com a correção proposta. O que já foi
corrigido no SP-022 (33, 40, 43, 49, 50) e no SP-021 (ADR-0063) não entra. A falha 30 sumiu
sozinha quando a SF-021 foi aposentada. As decisões viram a ADR-0064; cada item ganha um teste
que falha sem a correção, e a validação é o SP-023.

Ordem: primeiro o que **trava história ou custa horas** (onda 1), depois **custo e qualidade**
(onda 2), depois **texto ao fundador** (onda 3), por fim o que **depende de medida ou de decisão
do fundador** (onda 4).

---

### Onda 1 — travam histórias (alta)

#### 1. Ajuste do plano anexa tarefas repetidas e fora de ordem (falha 51)
**Visto:** cada orientação do fundador fez o `ArchitectAgent.amend` anexar tarefas no fim, sem
retirar as abertas que elas substituíam (T8–T10 = T11–T13 = T14–T15 na S-073). O Worker segue o
número, então rodou primeiro uma tarefa que dependia de outras ainda não feitas. O fundador teve
de ditar números de tarefa.
**Correção:**
- No amend, antes de anexar: comparar cada tarefa nova com as abertas (mesmos arquivos e texto
  parecido, `difflib` ≥ 0,6) e retirar a aberta substituída (`withdraw_tasks`), em código. Não
  depender do modelo preencher `drop_tasks`.
- Uma ordem de execução separada do número: `state.extra["task_order"]` com a lista de números.
  O amend põe as tarefas novas **antes** das abertas que dependem delas: uma aberta que cita
  "já criada em T3" ou "no fim" vai para o fim. O Worker escolhe a próxima tarefa por essa
  lista, e `tasks_done` continua por número, sem renumerar nada.
- Prompt do amend: "as tarefas que você escreve substituem as abertas que fazem a mesma coisa;
  diga quais em `drop_tasks`".
**Teste:** duas orientações seguidas sobre o mesmo pedido deixam um único conjunto de tarefas
abertas, na ordem certa.

#### 2. Tela aprovada com problema não serve nem de referência; a orientação do fundador não chega ao UX (falhas 46 e 36)
**Visto:** a SX-002 foi aprovada com 3 problemas abertos, e `_inherit_approved` (de propósito)
não herda. A S-073 desenhou o Álbum do zero, sem as carcaças e espécies aprovadas, e precisou
de 3 rodadas de telas. O "siga a SX-002" do fundador não entrou na spec nem no UX. Antes disso,
o brainstorm reaproveitou o card S-073 e perdeu o "conforme a SX-002 aprovada" (36).
**Correção:**
- Tela aprovada **com** problemas vira *referência*: `cited_screens_brief` passa o HTML e os
  elementos dela ao UX como "approved look to follow, with these known defects to fix". Não vira
  contrato, mas o conteúdo e as cores vêm de lá.
- O texto do fundador num "Pedir ajustes" de telas entra no `design_feedback` que o UX lê na
  próxima rodada e é anexado ao card (`amend` da origem), para que a spec reescrita cite o id
  da tela.
- Brainstorm: quando o PO mapeia uma ideia para um card existente, o texto da ideia (o que o
  fundador disse) é anexado ao card (`Backlog.amend`), não descartado.
- "Pedir ajustes" em telas volta para o **design**, não para a spec (45), a menos que o pedido
  mude critério.
**Teste:** um card que cita uma tela aprovada com problemas recebe os elementos dela no brief
do UX; um ajuste com texto chega ao prompt da rodada seguinte.

#### 3. O Worker gasta os 30 passos lendo sem escrever (falha 48)
**Visto:** na S-073, T1 levou 62 + 35 min e a T9 levou 27 min, todas paradas pelo detector de
laço com 30 chamadas de leitura e nenhuma escrita. Com a instrução concreta do fundador, a T9
saiu em 8 min.
**Correção:**
- Orçamento de exploração: depois de N leituras/buscas seguidas sem escrita (ex.: 12), o
  `loop guard` injeta a nudge "write the change now with what you have read; if something is
  missing, say what". Hoje as 3 nudges não dizem isso.
- A 2ª tentativa de uma tarefa parada por laço recebe o resumo do que a 1ª leu (arquivos e
  achados), para não reler tudo.
- Medir: `worker.task` já tem `tool_calls`; acrescentar `writes`. Tarefa com `writes = 0`
  entra no `factory-health`.
**Teste:** um roteiro de Worker que só lê recebe a nudge de escrita depois de N leituras.

#### 4. Rebaixamento de regra com evidência ruim (falha 52)
**Visto:** a regra `reuse` foi rebaixada na tamagotchi por 4 alarmes "mantidos", todos da
SF-022 na worktree velha. A regra estava certa sobre a árvore que olhou. Já a `registry` aparece
"perfeita" (60/0) porque é obedecida até quando erra (50).
**Correção:**
- `demoted` exige alarmes de **≥ 3 histórias diferentes** e conta cada (história, problema) uma
  vez só.
- Caminho do fundador para desfazer: no painel (Fábrica › Saúde), "voltar a valer" numa regra
  rebaixada, que grava `gate.restored` e zera a contagem.
- Desfecho: um `gate.outcome` com `stalled: true` quando a tarefa que a regra fez nascer termina
  *unfinished*/*blocked*. A precisão passa a contar isso como erro, mesmo obedecida.
- Na tamagotchi: desfazer o rebaixamento da `reuse` por esse caminho novo.
**Teste:** 4 alarmes mantidos numa história só não rebaixam; com 3 histórias, rebaixam.

#### 5. História que volta do backlog guarda a base antiga (resto da falha 43)
**Visto:** corrigido o código entrar, mas o `built_on`, a integração e a worktree do sprint
anterior continuam no estado. `gone_under` barraria a entrega dela no fim.
**Correção:** quando uma história é admitida de novo num sprint (`admit`), limpar `built_on`,
`integration` e o aviso do portão, e descartar a worktree limpa (sem commits próprios). Com
commits próprios, a história recomeça como cópia (regra "recomeço guarda o histórico").
**Teste:** retirar do sprint, readmitir e conferir que a história nasce sobre a `main`.

#### 6. `loompa sprint restart` ignora a pausa do painel (falha 44)
**Correção:** usar o mesmo `engine_paused(store, slug)` que a reunião já usa (ADR-0063 §4).
**Teste:** com o lock seguro e `engine.paused` como último evento, o restart roda.

---

### Onda 2 — custo e qualidade

#### 7. A reescrita do relatório de métricas piora (falha 42)
**Visto:** SR-005 recusada duas vezes; a 2ª versão tinha mais afirmações sem apoio (2 → 7).
**Correção:** conferir que o brief da 2ª rodada leva a lista de afirmações sem apoio da 1ª; se
a 2ª versão piora, entregar a 1ª com as ressalvas (em vez da última) e registrar.
**Teste:** com a 2ª pior que a 1ª, a entrega é a 1ª com as ressalvas.

#### 8. Testes 5–8× maiores que o produto (falha 47)
**Visto:** SB-009 trocou uma cor com 385 linhas de teste; SF-026 teve 405 de teste para 53 de
produto; a suíte do produto passou de 1593 testes. O Inspector aponta, mas não freia.
**Correção:** a proporção (ADR-0030) passa a ser um teto no plano: plano de história SIMPLE com
mais de 2 testes por critério ou "comparar a página inteira antes e depois" é recusado pela
checagem. No Inspector, testes que leem o texto da página mais de 10 vezes viram finding
bloqueante na 2ª ocorrência na mesma fábrica.
**Teste:** plano SIMPLE com teste de "página inteira" é recusado.

#### 9. Comparação visual contra rota de desenho herdada (falha 53)
**Correção:** ao herdar telas, reescrever `route` do manifesto para a rota do produto (a do
critério da história), ou pular a comparação de telas cuja rota é um arquivo de desenho
(`desenho-*.html`, fora do produto).

#### 10. O terminal não mostra as chaves das opções (falha 37)
**Correção:** `loompa inbox list` mostra `[opt1]`, `[skip]`… ao lado de cada rótulo, e
`inbox reply` sem `-o` numa mensagem com opções pergunta qual.

---

### Onda 3 — texto ao fundador

#### 11. "um arquivo do projeto" apaga o sentido (falhas 9, 31, 38, 41)
**Visto:** "Ler a chave 'um valor do código'" no título; `assetlinks.json` e `publicacao.json`
viraram "um arquivo do projeto" num relatório sobre esses arquivos.
**Correção:** antes da troca genérica do `audit`, o escritor (Master, Analyst, Metrics, PO no
grooming) recebe a regra "name a file by its job (the domain link file, the publishing
settings), never by its path". A troca genérica fica só como rede. Títulos de história nunca
passam pela troca: o título é do fundador.
**Teste:** um relatório que cita `assetlinks.json` sai com "o arquivo de vínculo do domínio".

#### 12. "As imagens abaixo mostram a página" em entrega sem tela (falha 39)
**Correção:** a frase só entra quando há screenshot anexado e a história mudou algo visível.

#### 13. Mensagens da reunião (falhas 32, 34, 35)
- 32: o PO disse que a S-073 "espera a SX-002 ser aprovada", mas ela já estava aprovada. O brief
  da proposta passa a dar o estado real das telas citadas.
- 34: `/depende X Y` com Y entregue diz "Y já foi entregue, X não precisa depender dela".
- 35: depois de `/incluir`, a coluna "obs" troca o "Fora: …" do PO por "incluído por você".

---

### Onda 4 — depende de medida ou de decisão do fundador (anteriores ao SP-021)

| Item | Origem | Proposta |
| --- | --- | --- |
| Medir a Fase 20 ao vivo | Fase 20 (20.18) | Rodar `scripts/linha_de_base_fase20.py` agora (SP-019 a SP-022 = 4 sprints) e comparar com `docs/fase20-linha-de-base.md` |
| Limpeza dos fakes de teste | Fase 20 (20.19) | Precisa de cards do fundador; propor no próximo brainstorm |
| Contador "ajudou" das lições | Fase 20 | Registrar quando uma lição citada vira tarefa terminada |
| Bancada de prompts para os prompts mudados | ADR-0034/0056 | Rodar `loompa prompts compare` nos prompts do pré-voo, amend e UX mudados neste plano |
| Esforço de raciocínio por tarefa, provedor mais rápido | ADR-0061 | Medir na bancada; a escolha de modelo é gasto do fundador |
| Um lugar só para os fatos do fundador (responsável, domínio) | ADR-0061 | Decisão do fundador |
| Palavras do fundador para a fase (objetivo, critério de saída) | ADR-0062 | Hoje só no painel do produto; decidir se a reunião pergunta |
| Replanejar em tier 1 quando o plano promove a COMPLEX | ADR-0063 §1 | Deixado de propósito; o SP-022 mostrou que revisão + pré-voo em tier 1 bastaram na S-073. Manter fora |

---

### Ordem de execução e custo estimado

1. Onda 1, itens 1–6: um commit por item, cada um com teste; suíte inteira antes de cada commit.
2. Onda 2 e 3: itens 7–13.
3. ADR-0064 com as decisões; atualizar `docs/STATUS.md`.
4. SP-023 de validação com cards que exercitem: orientação do fundador duas vezes na mesma
   história (1), um card que cite tela aprovada com problema (2), uma tarefa grande de
   exploração (3), uma história retirada e readmitida (5), um relatório de métricas (7).
5. Onda 4: medir a Fase 20 depois do SP-023.
