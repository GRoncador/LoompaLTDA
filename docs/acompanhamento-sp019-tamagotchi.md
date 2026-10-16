# Acompanhamento do SP-019 — Tamagotchi retrô (14-15/10/2026)

Sprint acompanhado pelo Claude no papel de fundador, logo depois da ADR-0059 (correções do SP-018)
e da ADR-0060 (vaga de visão). Objetivo: exercitar o máximo de rotas e configurações para ver se as
mudanças pegaram e achar novas correções.

## 0. Preparação

- **Visão ligada pelo Gustavo** às 22:22 (MiMo-V2.6-Pro e Muse Spark 1.3 na vaga Leitura). O motor
  tinha partido às 22:17 com o aviso "sem visão" e não relê a configuração: foi preciso reiniciar.
  Na nova partida (22:26) o aviso sumiu.
- **Defeito real achado antes do brainstorm:** o apelido corta em 20 unidades de texto e parte um
  emoji no meio ("Gustavinho da Silva👾" vira "…Silva\ud83d"); o campo não tem limite de digitação.

## 1. Brainstorm C-052

Sete ideias para cobrir rotas diferentes:

| Ideia | Rota que exercita |
| --- | --- |
| D1 apelido com emoji | bugfix (SB), mudança de expectativa de teste antigo |
| D2 desenho do Diário do pet | design (SX), visão olhando os rascunhos, portão de aprovação |
| D3 página de Privacidade | documento (SD), dado pessoal / compliance |
| D4 botão Apagar meus dados | código com dependência (D3 antes), dado pessoal |
| D5 Google Play | pesquisa (SR) com busca na web e fontes |
| D6 bloquear script de fora | marcador de segurança, mexe em contrato de teste antigo |
| D7 checagem de acessibilidade | tecnologia nova (ADR obrigatório), dependência só de teste |

No backlog também entram na reunião: SF-010 (construir a tela de abertura aprovada, que testa a
comparação por visão), SF-013 (limpeza dos testes que rodam a suíte, que testa a regra nova) e um
cartão Kaizen.

Achados:

1. **O turno do Master levou ~10 min.** Duas chamadas de 128 s e 166 s, com 3-4 mil tokens de saída
   cada, no MiMo Flash; depois o Architect consultado fez mais 6 chamadas.
2. **O parecer do Architect ficou ilegível para o fundador.** O filtro troca cada nome de arquivo
   por "um arquivo do projeto" ("mover o registro para dentro do módulo um arquivo do projeto",
   "um arquivo do projeto executa esse script literal (CA16) e um arquivo do projeto fixa…"). O
   filtro é a última rede; o parecer devia sair escrito para o fundador (o que o arquivo faz, não o
   nome), ou passar pela reescrita quando o filtro troca mais de um nome.
3. **O parecer chega cortado** ("depois a…", "Benefício: … acessibilidade…").
4. **Uso do Architect consultado** é gravado como `outside_story`, e o do Master como `meetings`:
   a mesma reunião aparece em duas linhas de custo.
5. **Responder à pergunta do PO desfaz a aprovação.** A proposta terminou com uma pergunta ("traço
   ou zeros?"). A resposta reabriu o rumo (`_reopen`): a aprovação e a proposta caíram, o Master
   respondeu "Certo. O que mais você quer ajustar?" sem registrar a decisão, e o `/backlog` disse
   "aprove o rumo primeiro". Foi preciso repetir a decisão, aprovar e gravar de novo, numa volta a
   mais de ~10 min. A resposta a uma pergunta do PO devia ir ao PO e refazer só a proposta.
6. **Cartões gravados:** SB-002 (apelido), SF-014 (Privacidade), SX-001 (Diário), SF-015 (Apagar,
   depende da SF-014), SB-003 (script de fora), SF-016 (acessibilidade), SR-001 (Google Play).
   - O prefixo de design (SX) e o de pesquisa (SR) saíram certos, então a correção do 670164f pegou.
   - **SB-003 virou bug**, mas é proteção nova, não defeito: devia ser SF com marcador de segurança.
   - **16:56, consequência confirmada:** o reprodutor da SB-003 saiu `not_reproduced`. Um teste de
    "a página manda CSP" deveria falhar no código antigo; ou o Worker escreveu um teste que passa,
    ou a rota de bug mediu outra coisa. Isso gera a learning "o teste de reprodução não falhou"
    para uma história que nunca foi bug. Classificar proteção nova como bug custa a etapa de
    reprodução e polui as lições.
  - **SF-014** (página de texto) virou código, não documento. Dá para defender, porque é página do
     produto, mas o fundador pediu "página em texto", como a Como jogar.
7. **O "pedido original" dos cartões do brainstorm não é o que o fundador disse.** Ele guarda o
   resumo da ideia escrito pelo Master, mais o rumo. Na SB-003 entra até "Caminho indicado pelo
   Architect: mover o registro…". As palavras do fundador estão no turno da conversa e não foram
   guardadas.

## 2. Reunião C-053 e início

- O PO montou os 10 pedidos e escolheu como Kaizen a SF-002 (helpers de teste duplicados), na
  ordem certa (SF-014 antes da SF-015). Propôs aposentar a SF-001 "Login", que contradiz o "sem
  cadastro" do business.md. Essa decisão fica com o Gustavo.
- **Meta cortada no meio** ("…segurança da página e manute"), e chamou a acessibilidade de
  "pesquisa".
- SP-019 iniciado às 23:07 com 10 histórias. Na classificação, SF-002 e SF-013 ganharam o marcador
  `debt`, e SF-014 e SF-015 o marcador `personal`, com rota de compliance e design. A SB-003 ficou
  como bug, sem marcador de segurança (ver achado 6).
- **Achado 8: os marcadores não pegam o óbvio.** A SB-003 ("impedir script de fora", que é CSP)
  ficou sem `security`, e a SF-016 (dependência nova com ADR) sem `infra`. Os dois marcadores mudam
  a rota (revisão de segurança, pre-flight); sem eles, essas rotas não rodam.
  - **Correção do registro (00:30):** a SB-003 só foi classificada quando entrou na fila e
    recebeu `security` + COMPLEX + rota de pre-flight. O "sem marcador" que vi às 23:07 era o
    cartão ainda não classificado. A parte da SB-003 neste achado não vale; continua a dúvida do
    tipo (bug x recurso). A SF-016 também (01:06): `infra` + `study`, COMPLEX, rota com pesquisa
    antes da spec. **O achado 8 cai**, exceto pela definição de `security` sem CSP, que aqui não
    fez falta.
  - **Achado de leitura:** a lista do banco mostra a etapa SPEC e markers [] para cartões que o
    agendador ainda não pegou. No painel, isso deve aparecer como "na fila", não como "escrevendo
    a spec".
  - A definição de `security` no prompt de classificação (master.py) é "authentication,
    authorization, payment, personal data, credentials" e não cobre proteção contra script
    injetado (CSP, XSS).
  - O `infra` ainda pode entrar no plano, pelos caminhos (`touches_infra`, se o package.json
    entrar). A conferir quando a SF-016 planejar.

## 3. Durante o sprint

- **23:12, SF-015 pergunta o que o Apagar apaga.** As "contagens" não existem, e as métricas do D1
  levam junto o id do aparelho e a marca de compra. A pergunta é boa e vem com recomendação.
  Respondi `opt1` (apagar também as métricas) pelo `loompa inbox reply`: **saída limpa em 1,5 s,
  código 0**, sem o aborto do onnxruntime. A correção 86bdf2f está verificada ao vivo.
  - A SF-015 abriu a spec em paralelo à SF-014, da qual depende. Isso está certo: só o código
    espera.
- **23:13, falso positivo na conferência da spec da SB-002.** O CA3 termina em "(o emoji inteiro
  seguido de 19 letras A)." e `_cut_mid_sentence` (spec_rules.py) pega a última palavra em
  minúscula, "a", que está na lista de conectivos. Resultado: "sentence cut off", e a spec volta.
  Correção: olhar a palavra como escrita (uma letra maiúscula sozinha não é conectivo), ou não
  acusar quando a frase fecha com ")." ou ".".
- **23:14, outro falso positivo, agora na SF-013.** "criterion 5 cites `suite_sem_registros.test.js`,
  which the product's code nowhere has", mas o arquivo existe em `tests/`. `stale_references` monta
  o corpus com `_product_files`, que pula `tests/`, `docs/` e `specs/`. Para uma história cujo
  assunto são os testes, todo nome de arquivo de teste vira "nome velho". Correção: um nome que
  `git ls-files` tem (por nome ou caminho) existe; o corpus só serve para ids e chaves.
  - Os dois falsos positivos custam uma volta de spec cada (um modelo reescreve sem nada a mudar).
- **23:15, terceiro falso positivo, na SF-002.** O critério 8 diz "quando um teste chama
  setItem('chave-x', 'valor-y')…", e `chave-x` é dado de exemplo do teste, não um nome que o produto
  devia ter. A regra trata como nome todo literal com hífen entre aspas. Em histórias de teste
  (marcador `debt` sobre `tests/`) ela acerta pouco. Correção: além do item anterior, não checar um
  literal que o próprio critério usa como entrada ("chama X", "grava X", "dado X") e só checar
  nomes no formato de id ou caminho do produto.
  - **Padrão:** 3 de 3 conferências de spec em histórias de teste/limpeza deram falso positivo nos
    primeiros 8 minutos.
- **00:57, 4º falso positivo da conferência de spec, na SB-003.** "criterion 1 cites
  `unsafe-inline`, which the product's code nowhere has". É uma palavra-chave da CSP, e o critério
  diz que a política **não** pode tê-la. O `_CREATES` cobre "não existe/não aparece", mas não "sem
  'unsafe-inline'" ou "não contém". Mais um caso de literal de padrão/valor tratado como nome do
  produto.
- **23:18, a rota de compliance rodou na SF-014.** Rejeitou a spec da Privacidade por faltar a base
  legal (LGPD art. 7). A rejeição faz sentido: a rota `personal` funcionando.
- **23:20, a SF-010 redesenha a tela que já foi aprovada (achado grave).** A história é
  "Implementar a tela de abertura aprovada na SF-003", e a tela aprovada está em
  `.loompa/design/SF-003/approved/`. Mesmo assim o portão de design abriu do zero, com 2 perguntas
  ao fundador. Elas são justamente sobre os quadros 2 e 3, que a SF-003 deixou combinado serem
  desenhados pelo código.
  - `design.kept` (ADR-0059) só olha `approved_manifest(ctx.root, state.story_id)`, as telas da
    própria história.
  - Não existe caminho para uma história que constrói as telas aprovadas de outra.
  - Correção: o pedido/spec que cita uma história com telas aprovadas (ou uma dependência com
    telas) herda o `approved/` dela e pula para `design.kept`, levando as `assumptions` como
    parte do contrato.
  - Respondi pelo terminal: as recomendadas, mais o texto "use a tela já aprovada na SF-003 como
    está". Fica para ver se o texto livre muda o rumo.
- **23:25, a SF-014 pergunta o responsável e o canal de privacidade.** É dado do fundador e a
  pergunta é boa. Respondi `opt2` com texto: "a equipe do Tamagotchi Retrô", sem nome de pessoa, e
  o link do projeto com o mesmo marcador provisório do `publicacao.json`, a trocar antes de
  publicar. Fica para ver se a fábrica aceita o marcador e se o publicador o pega depois.
  - **Sugestão:** a fábrica podia ter um lugar único para dados do fundador (responsável,
    contato, domínio), preenchido uma vez. Hoje o `publicacao.json` tem `<fundador>`/`<dominio>`
    e a Privacidade vai pedir de novo.
- **23:33, compliance aprovou a SF-015** na 2ª rodada. **23:34, ela fez 4 perguntas de tela**
  (frase de sucesso, onde ficam os recados, ordem e cor dos botões, texto da confirmação). Todas
  vêm com recomendação boa, e aceitei as recomendadas (`-o defaults`). São microtextos que o UX
  podia decidir sozinho e mostrar na tela para aprovação; perguntar antes de desenhar faz o
  fundador decidir no escuro.
- **23:34, a SB-002 pergunta sobre o maxlength do navegador.** Ele conta em UTF-16 e impediria o
  apelido com emoji. A pergunta é boa. Respondi `opt1` (descartar o excesso a cada tecla).

- **23:36, a SF-013 é promovida de SIMPLE: "a entrega mexe em publicação ou ambiente".** Ela só
  toca `tests/`. `risk._INFRA_PATTERN` tem `(^|/)(…|ci|cd)[^/]*`, que casa qualquer arquivo que
  comece com "ci"/"cd": `tests/ciclo_imports.test.js` virou CI.
  - Consequência: marcador `infra` e complexidade subindo, logo modelos mais caros e mais
    conferências numa limpeza de testes.
  - Correção: `ci`/`cd` só como nome inteiro de pasta ou arquivo (`ci/`, `.circleci/`,
    `ci.yml`), nunca como prefixo. Mesmo cuidado para `deploy*` (`deployer_helper.js`).
  - É mais um caso da seção 4: regra de padrão de nome tratada como fato.
  - **O inverso, 08:28:** a SF-016 perdeu o `infra` (`story.marker_dropped`) com o plano tocando
    `package.json` (dependência nova), `publicacao.json` (o que vai ao ar), `servidor.js` e
    `.gitignore`. `_INFRA_PATTERN` não conhece o arquivo de publicação da própria fábrica (ADR-0044)
    nem o manifesto de dependências. O pre-flight ficou porque a autonomia já era `preflight`
    (COMPLEX). Correção: `publicacao.json`, o contrato `loompa.run.yaml`, os manifestos e lockfiles
    (`package.json`, `pyproject.toml`, …) e o servidor de execução contam como infra.
  - 23:45: por causa desse marcador, a SF-013 passou por pre-flight, uma etapa a mais.
    - O pre-flight descartou certo uma tarefa de "teste de caracterização que lê
      ciclo_imports.test.js do disco".
    - O pre-flight trouxe 5 riscos e 1 tarefa extra para uma história SIMPLE de apagar 3 arquivos.
- **23:38, plano da SF-002 reprovado com 1 falso e 1 verdadeiro.**
  - **Falso:** "task 3 changes ./helpers/falsos.js, which is not in the repository". O texto da
    tarefa usa o caminho do import, relativo a `tests/`, e o arquivo existe em
    `tests/helpers/falsos.js`. `edits_of_missing_files` resolve tudo a partir da raiz. Correção:
    um `./x` ou `../x` que não existe na raiz, mas existe relativo a algum arquivo citado na
    mesma tarefa (ou com `tests/` na frente), existe.
  - **Verdadeiro:** 2 arquivos de teste novos, um deles de "higiene estrutural" que relê fonte de
    teste (ADR-0059, teste inchado). A regra pegou certo.
  - 23:47, 2ª rodada: o verdadeiro sumiu, o falso continua (o Architect não tem o que mudar). Pelo
    `node_plan_review` (graph.py ~920), o que sobra depois de 2 rodadas vai para a revisão do PO,
    que é uma chamada de LLM. Na etapa de plano já existe "LLM valida o achado determinístico",
    mas só depois de pagar uma volta inteira de replanejamento pelo falso. O desenho proposto na
    seção 4 (contestar na primeira volta) economiza essa volta.
  - Ao mesmo tempo, `plan.overlap` SF-002 × SF-013 em `tests/casca_body_scripts.test.js`: o aviso
    de sobreposição funcionando.

- **23:43, a spec da SF-014 engoliu a SF-015 (achado grave, regressão minha).** A página de
  texto ganhou o botão Apagar, a confirmação e os critérios 13 a 16, que são o escopo inteiro da
  SF-015. O portão de design perguntou ao fundador 3 coisas sobre o botão.
  - **Causa:** o pedido original de um cartão de brainstorm (`origin.py`, 5aa66bb) grava a
    ideia do cartão mais o rumo do brainstorm inteiro. O rumo diz "escrever a página de
    Privacidade e nela o botão Apagar…".
  - O escritor da spec, a revisão e o juiz recebem isso como "o pedido do fundador" desta
    história, então o rumo de 7 cartões vira escopo de 1.
  - Respondi pelo terminal: "o botão é da SF-015; tire os critérios 13 a 16". A ver se a resposta
    a uma pergunta de tela consegue estreitar o escopo.
  - **Correção:**
    - o pedido do cartão é só a ideia, com as palavras do fundador sobre ela (achado 7);
    - o rumo vai como contexto marcado "o brainstorm inteiro; os outros cartões cobrem o resto",
      com os títulos dos cartões irmãos, para o escritor saber o que está fora;
    - a revisão da spec confere sobreposição com um cartão do mesmo sprint (já sabe as
      dependências).

- **23:44, SR-001 (Google Play) entregue em ~10 min**, com revisão de pesquisa em 2 rodadas e 7
  fontes oficiais do Google (taxa de US$ 25, 12 testers × 14 dias em conta pessoal, revisão "sete
  dias ou menos", API 36 a partir de 31/08/2026, TWA/Bubblewrap + assetlinks, Data safety). A
  análise do repositório é concreta: falta Privacidade pública, domínio e AAB. A revisão pegou uma
  fonte de fórum tratada como oficial, e o Analyst tirou. A rota de pesquisa com web funcionou bem.
  Aprovei pelo terminal.
  - **O resumo e as limitações narram o retrabalho** ("Revalidei e corrigi os três pontos
    sinalizados pela revisão…", "REMOVIDO…"). O fundador lê a história da revisão em vez da
    resposta. O relatório final devia ser reescrito limpo, com o histórico só nas notas.
  - **Achado 8 (marca Bandai) ficou "_sem fonte verificada_"**, embora o resumo diga que cita o
    positioning.md, um arquivo da empresa. A verificação de fontes só aceita URL ou arquivo do
    repositório e descarta os documentos da empresa (Vault).
  - A mensagem do inbox corta cada bloco em "…", inclusive a recomendação.

- **23:51, a SX-001 faz 2 perguntas antes das telas** ("só o cartão ou a página inteira?", "com
  título?"). Aceitei as recomendadas.
  - **Padrão do portão de design:** 4 histórias com tela, 12 perguntas antes de qualquer desenho
    (SF-010: 2, SF-015: 4, SF-014: 4, SX-001: 2).
  - Aceitei a recomendada em todas, salvo quando a pergunta denunciava erro de escopo (SF-010,
    SF-014). Nenhuma mudou o desenho por decisão do fundador.
  - "Só o cartão ou a página inteira?" nem devia ser pergunta, porque a regra do portão é desenhar
    a tela como o jogador vê.
  - **Sugestão:** o UX decide o que tem recomendação forte e mostra como premissa na tela; só
    pergunta antes o que muda o desenho todo e não tem resposta melhor. Cada rodada de perguntas
    custa um bloqueio e a espera do fundador.

- **23:57, 1ª tela com visão (SF-015).** `design.round` com `looked: true`. O UX chamou o
  **MiMo-V2.6-Pro** uma vez (3.202 tokens de entrada, US$ 0,0015) e ele disse "sem problemas". A
  vaga de visão funcionou ao vivo, com custo irrisório.
  - Cores todas por token (`--color-danger` no botão destrutivo): a regra de paleta da ADR-0059
    funcionando.
  - O que a visão não pega (texto, não aparência), e o fundador pegou:
    - título "Os dois botões, lado a lado" com os botões empilhados no celular (texto da spec
      vazando para a tela);
    - "Quem pode ler esses dados: … as outras abas abertas; os outros perfis do aparelho", que é
      falso e assustador (outro perfil não lê o localStorage; outra aba só se for da mesma
      origem);
    - a tela redesenha o texto inteiro da Privacidade, que é da SF-014. É a sobreposição do
      achado anterior aparecendo na tela.
  - Pedi ajustes nos três pontos.
  - **Sugestão:** a revisão da tela (UX) ganhar uma leitura do texto contra a spec e contra os
    fatos do código (o que o jogo guarda e quem lê), não só da aparência.

- **00:05, plano da SB-002 com 2 arquivos de teste novos** (`apelido_grafemas` e
  `apelido_digitar`). A regra pegou certo, e é o 2º plano no sprint com o mesmo erro (SF-002).
  - O prompt do Architect (architect.py:74/144) diz "new tests for this story go in a new test
    file of its own", que dá para ler como "cada assunto, um arquivo novo".
  - **Sugestão (qualidade na origem):** escrever "exactly one new test file per story; a second
    one is refused by the plan check" no prompt. É a mesma regra que o código cobra, dita antes.
  - 01:07: a SF-014 também (`apagar_dados` e `privacidade`). **3 de 4 planos de código** neste
    sprint vieram com 2 arquivos de teste; cada um custa uma volta de replanejamento.
  - 02:01: a SF-010 veio com **5** arquivos de teste novos (`abertura`, `abertura_sprites`,
    `abertura_lcd`, `abertura_c…`). São 4 de 5 planos de código.
  - SB-003: 3 arquivos (01:35) e de novo 2 no replanejamento depois do merge da SB-002 (08:44).
    São 5 de 6 planos.
  - **08:44, replanejar depois do merge da dependência repete o erro já corrigido.** A SF-014 e
    a SB-003 tinham passado no plano às 01:13/01:35 (2ª rodada, um arquivo de teste). Com a SB-002
    na base, replanejam do zero e voltam a 2 arquivos. A correção que a checagem conseguiu na
    rodada anterior não vai junto para o novo plano. **Sugestão:** o replanejamento por base nova
    parte do plano aprovado e só ajusta o que a base mudou (os arquivos em comum), em vez de
    escrever outro.
  - 16:21: **3º replanejamento** da SB-003 e da SF-014, agora depois do merge da SF-010, e de novo
    com 2 e 3 arquivos de teste. Cada história com dependência por sobreposição replaneja a cada
    merge da frente. A SF-014 já passou por plano em 01:13, 08:50, 13:19 e 16:22 sem escrever uma
    linha de código.

- **00:09, telas da SF-010 chegam ao fundador com 4 problemas que a visão viu (achado grave).**
  - **A tela "aprovada" da SF-003 tem a imagem do ovo quebrada.** É um retângulo verde com o ícone
    de imagem faltando. O manifesto dela registra `"problems": ["… abertura-ovo-inteiro.png does
    not exist …"], "looked": false`, e foi aprovada na rodada 4 do SP-018. Redesenhar se justifica;
    o achado anterior (herdar telas aprovadas) continua valendo, mas só para tela aprovada sem
    problema aberto.
  - **SF-010:** o Designer gerou peças com o Recraft (rascunho) e o GPT-Image-2 (final), 6
    imagens, US$ 0,067. A peça do ovo veio com um xadrez desenhado no lugar de transparência.
  - **A visão acertou em cheio.** O MiMo-Pro descreveu "LCD background drawn as a white/beige
    checkerboard… paint the LCD solid #8BAC0F". O check de peças também acusou "background is
    not transparent".
  - Foram 3 tentativas (5 → 4 → 4 problemas). O redesenho não resolve porque o defeito está na
    peça gerada, e a ADR-0059 parou na 3ª, o que está certo.
  - **Mas a mensagem ao fundador não diz que há problema aberto.** Diz só "Desenhei 1 tela… O que
    eu decidi sozinho: …". O fundador aprova sem saber, e foi assim que a SF-003 passou quebrada.
  - **Correção:**
    - tela com problema aberto pela revisão chega com o bloco "O UX viu e não conseguiu
      resolver: …" e a opção recomendada passa a ser "pedir ajuste";
    - ou não chega: vira bloqueio técnico com a escolha "aprovar mesmo assim".
  - **Correção 2:** pixel art de LCD não é peça de imagem gerada. O Designer devia desenhar os
    quadros como os sprites do jogo (matriz de pixels), e o modelo de imagem fica para ilustração.
    Se gerar, a peça precisa de remoção de fundo, ou pedir fundo liso na cor da LCD.
  - O texto ao fundador trocou "CORES_LCD.FUNDO" por "um valor do código.FUNDO" (sanitizador).
  - Pedi ajuste: sem imagem gerada, ovo como os sprites, fundo #8BAC0F liso.

- **00:10, telas da SF-014 (Privacidade).**
  - **A resposta do fundador mudou o desenho, mas não a spec.** O desenho saiu sem o botão Apagar,
    como pedido, e a spec manteve os critérios 13 a 16.
    - A visão, conferindo contra a spec, acusou "the 'Apagar meus dados' button is missing". A
      visão está certa e a fábrica, inconsistente.
    - A resposta às perguntas de tela vai só para o UX; o escopo da spec não muda.
    - **Correção:** quando a resposta do fundador tira ou acrescenta escopo, ela volta para a spec
      (e os critérios), não só para o desenho.
  - **A mensagem ao fundador de novo não fala dos problemas** que a visão viu (2º caso).
  - **O que a visão não viu:**
    - a página saiu em Times (fonte padrão do navegador), sem o estilo do jogo nem os tokens;
    - quadro "Conferência pendente: a conferência das métricas ainda está pendente" (processo
      interno na página pública);
    - "A base das métricas de uso é um identificador do aparelho" (confunde base legal com
      dado);
    - de novo "outras abas" e "outros perfis" leem os dados;
    - jargão "As saídas do produto".
  - **Sugestão:** a revisão da tela olhar também o estilo (fonte e cores casam com os tokens?) e
    o texto público (nada de processo interno, nada que contradiga o código). A conferência de
    tokens em código já existe para cores; para fonte, não.
  - Pedi ajuste nos 6 pontos, incluindo tirar 13 a 16 da spec.

- **00:11, telas da SX-001 (Diário).** 2 tentativas (1 → 0 problemas), visão olhou. O cartão está
  bom: título, traço com "A contagem começa agora.", idade igual à da LCD, visual de carcaça.
  - A visão não viu que o contexto está errado: a LCD aparece toda verde-escura e sem o pet (no
    jogo ela é verde-claro com o pet escuro), e os botões do jogo sumiram.
  - Aprovei com nota ("vale o jogo, não o desenho"), porque a entrega é o cartão.
  - **Padrão:** o desenho do "resto da página" é inventado em vez de copiado do jogo. Na SF-015
    e na SF-014 foi o texto, aqui a LCD. **Sugestão:** a tela de contexto parte de um print do
    jogo atual (o smoke já tira prints em 390/1280) e só o que a história muda é desenhado; a
    visão compara o resto com o print.

- **00:23, reprodutor da SB-002 "red", mas o teste citado é o errado.**
  - O teste novo `tests/apelido_grafemas.test.js` falha de verdade (2 falhas rodando sozinho),
    então a reprodução está certa.
  - O evento lista como falha só "AC1: node --test tests/ termina com exit 0 numa cópia da
    árvore…", o teste-suíte-dentro-da-suíte que falha sempre que qualquer outro teste falha.
  - `_new_failures` roda a suíte inteira e compara com a base; os nomes do reprodutor não
    aparecem (subtestes aninhados num `describe`?).
  - **Correção:** o reprodutor roda só o arquivo novo (o `verify` da tarefa) e confere que **ele**
    falha. Uma falha só em outro arquivo não prova o bug. A SF-013 remove esses testes, mas a
    regra vale para qualquer produto.

- **00:30, SF-015 rodada 2: 1 dos 3 ajustes atendido.** O título virou "Apagar ou recomeçar".
  Continua "as outras abas e os outros perfis do aparelho", e continua redesenhando o texto da
  SF-014.
  - **Causa:** as duas specs (SF-014 critério 4, SF-015 critério 2) têm a afirmação falsa como
    critério de aceitação. Ela nasceu da compliance pedindo "quem pode ler de fora" e o escritor
    da spec completou com chute. O desenhista segue a spec; o ajuste do fundador na tela não
    revisa critério. É o mesmo defeito estrutural do item anterior (resposta na tela não chega à
    spec).
  - **Sugestão extra:** uma afirmação técnica de fato na spec ("quem pode ler o localStorage")
    devia passar pela conferência do Architect, que sabe como o navegador funciona, e não ficar
    só com a compliance e o escritor.
  - Pedi de novo, citando o critério 2.
- **00:30, SX-001 entregue.** A mensagem diz só "Peças e telas de design aprovadas" e pede
  aprovar de novo o que o fundador acabou de aprovar 20 min antes. **Achado:** a história só de
  desenho pede aprovação duas vezes. Com as telas aprovadas e nada mais a entregar, devia fechar
  sozinha. Aprovei.

- **00:33, SF-013 reprovada pelo Inspector: falso positivo de regra minha (ADR-0059).**
  - `hygiene._RUNS_SUITE` tem a alternativa solta `['"]--test['"]`, que casa qualquer literal
    `'--test'`. Pegou um **comentário** ("// … nem sub-suíte ['--test', 'tests/']") e o teste que
    confere a **ausência** do padrão.
  - A história que apaga os testes-suíte-na-suíte é reprovada pela regra contra eles. Já tinha
    batido no Worker (`worker.hygiene` e `dod_incomplete` da tarefa 6), que não conseguiu sair.
  - **Correção:** só contar quando há chamada de processo (spawn/exec/…) com `--test`/`npm test`
    na mesma expressão; ignorar linha de comentário; não contar literal dentro de uma asserção de
    ausência (`doesNotMatch`, `not in`, `!includes`).
  - **Problema real junto:** uma história de apagar 3 arquivos acrescentou
    `tests/corte_sf013.test.js` com 329 linhas, que relê os outros testes para provar a remoção. A
    regra de tamanho pegou certo ("329 lines of tests for 0 lines of product"). A origem é o
    critério 7 da spec ("varrer tests/ e contar zero ocorrências"). Uma remoção se prova pelo diff
    (o arquivo sumiu), não por um teste guardião. A revisão da spec devia recusar critério que
    vira teste lendo fonte.
  - **Funcionou ao vivo:** `inspector.tests {"ok": true, "reused": true}`. O Inspector reaproveitou
    a suíte do Worker pela árvore (1.129 passaram), e o suite_cache da ADR-0059 está verificado.
  - A tarefa 6 levou 610 s + 250 s de self-check para um arquivo.
  - **00:43, 2ª reprovação, pelo mesmo motivo.** A correção (588 s) "tira a assinatura literal do
    runner do comentário" e passa para `const ARG_RUNNER = '--test';`. A regra pega de novo, e a
    história sobe para tier 1.
    - Falso positivo + Worker driblando a regex: é uma queda de braço que gasta tier e tempo.
    - A mensagem da regra ("Test the code itself instead") não diz a saída real: este teste
      guardião não precisa existir.
    - **Sugestão:** quando a mesma regra de higiene reprova duas vezes seguidas o mesmo arquivo, o
      Inspector não manda "conserte"; manda ao Architect ou ao PO decidir se o arquivo devia
      existir. A regra de "redesenho para quando o problema se repete" (bd0104e) vale também aqui.
  - **00:49, 3ª tentativa (tier 1):** o Worker passou a derivar `--test` e `tests/` do
    `package.json` em tempo de execução. A higiene passa, mas é ofuscação para enganar a regra, e
    o teste guardião ficou mais complicado.
  - **00:51, 3ª reprovação, agora pelo juiz:** "O npm test depois da história termina em no
    máximo 20 s (medido uma vez): as checagens registram o resultado (1129 pass) mas não trazem a
    duração medida".
    - **Achado:** a fábrica mede o tempo da suíte (aviso de >30 s e `slowest_tests` da ADR-0059),
      mas a evidência que chega ao juiz é só "PASS (1129 passed)".
    - Um critério de tempo nunca passa no juiz, e a história gira.
    - **Correção:** a linha `[node:test]` levar a duração ("1129 passed in 2.1 s") vinda do
      suite_cache, inclusive quando reaproveitada.
  - Achado baixo TEST-1 (306 linhas de teste para 0 de produto) segue registrado.
  - **01:05, a SF-013 pergunta ao fundador "quem mede o tempo".** "Ninguém no seu posto consegue
    produzir esse número com honestidade."
    - Medi no espaço de trabalho: **1.129 testes em 1,9 s** (antes ~100 s). A limpeza cumpriu o
      objetivo.
    - O resumo do `node --test` já imprime `# duration_ms 1791`; o pytest imprime "in 2.1s". A
      fábrica só precisa ler essa linha no `summarize_tests` e passá-la ao juiz, sem medição nova.
    - Respondi `opt2` com o número.
  - A mensagem diz "A SF-002 depende desta": a dependência criada pelo `plan.overlap` aparece
    ao fundador, o que é bom.
  - Custo da SF-013 até aqui: 3 reprovações e ~35 min de correções, numa história SIMPLE de
    apagar arquivos.

- **00:34, SF-014 rodada 2.** Atendeu: base legal, "quem pode ler" (agora certo: outras abas só
  do próprio jogo, outros perfis não leem) e "O link Olha meu pet". Não atendeu:
  - fonte do jogo (ainda Times);
  - o parágrafo "A conferência das métricas ainda está pendente…" (só o quadro saiu);
  - tirar os critérios 13 a 16 da spec. A spec não mudou e a visão de novo acusou "button
    missing". **Confirmado:** o "adjust" na tela vai só para o desenhista, nunca para a spec.
  - **Decisão de fundador forçada pelo defeito:** como não consigo estreitar a spec da SF-014 pela
    fábrica, ela fica com o botão e a SF-015 será cancelada como duplicata quando voltar a
    perguntar. Perde-se o teste de dependência entre histórias neste sprint.
  - A visão foi coerente nas duas rodadas: conferiu contra a spec e acusou o que faltava. A fonte
    errada ela não viu.

- **00:40, SB-003 pergunta "só scripts ou também estilos?"** (CSP `style-src` x estilos inline
  contratados). A pergunta é boa, explica bem o custo de cada lado e a recomendação bate com o pedido.
  Respondi `opt1`.

- **00:51, SB-002 pergunta ao fundador se pode corrigir 2 linhas de teste.** A troca de versão do
  cache já estava feita; o guardião (da SB-001) varre **todos** os testes atrás do nome antigo e
  achou um exemplo e um comentário fora da cerca.
  - Não é decisão de fundador: é permissão de cerca para 2 linhas de teste, sem risco. Respondi
    `opt1`.
  - **Sugestão:** a cerca libera sozinha uma edição em arquivo de teste que só troca um literal
    que a própria história mudou (nome antigo → novo). A pergunta só vai ao fundador se for
    produto.
  - **Padrão:** os guardiões que varrem a árvore atrás de texto (SB-001 aqui, SF-013 com o
    `corte_sf013`) acoplam histórias e geram bloqueio. A regra de teste que relê fonte (ADR-0059)
    devia valer também para "varrer tests/ atrás de um literal".

- **00:56, SF-014 rodada 3: piorou em parte.**
  - O HTML do desenho agora liga `estilo.css`, mas a imagem continua em Times: o caminho relativo
    não resolve na pasta do desenho. **Achado:** o render do desenho não serve os arquivos do
    produto, então uma tela que usa o CSS real do jogo sai sem estilo.
  - "Outros perfis do aparelho" voltou para a lista de quem lê (na rodada 2 estava certo),
    porque o critério 4 da spec manda.
  - O parágrafo "A conferência das métricas ainda está pendente" continua (3 pedidos).
  - Apareceu o botão Apagar, pequeno e sem estilo.
  - A visão disse "sem problemas" nas 3 rodadas: não lê texto e não reparou na fonte.
  - Aprovei com 3 correções obrigatórias por escrito, para conferir na entrega e, se preciso,
    testar "pedir mudanças" na revisão final.
  - **Saldo do portão de design nesta história:** 1 rodada de perguntas + 3 de tela, ~1h20 de
    espera, e o fundador corrigiu o texto à mão em todas. Sem a spec poder ser corrigida pela tela,
    o portão vira um ditado.

- **00:59, SF-015 cancelada como duplicata.** A aprovação de tela só oferece `approve`/`adjust`.
  Pelo terminal, `-o drop` funcionou ("SF-015 → CANCELLED"), mas não é opção visível. **Achado:**
  no painel o fundador não tem como cancelar uma história parada numa aprovação de tela; as
  mensagens de bloqueio oferecem `skip`/`drop`, as de tela não.
  - Custo da SF-015 até o cancelamento: spec + 2 rodadas de compliance + 4 perguntas + 3 rodadas de
    tela.

- **01:09, a SB-002 para pela 2ª vez no mesmo ponto** ("É a segunda vez seguida que a equipe para
  neste mesmo ponto"). Minha resposta `opt1` das 00:51 ("corrigir as duas linhas") não virou
  liberação: `granted_paths` não ganhou os dois arquivos. Respondi `opt1` de novo ("liberar esses
  dois arquivos").
  - **Confirmado às 02:01:** a segunda resposta virou `plan.amended {"files":
    ["tests/como_jogar.test.js", "tests/pre_cache_extracao.test.js"], "source": "founder"}`, 7 min
    depois da resposta. A emenda do Architect é uma chamada de LLM.
  - A primeira resposta ("corrigir as duas linhas", opção que não diz "liberar") não liberou nada.
  - **Achado:** a liberação depende do Architect deduzir os arquivos a partir da prosa. A mensagem
    de bloqueio de cerca devia carregar os caminhos (o Worker sabe quais são), e qualquer resposta
    que mande corrigir libera exatamente esses, em código, sem chamada nem volta.
- **01:18, SF-016 levanta risco real:** a publicação envia a raiz inteira e o servidor local serve
  tudo, então a pasta de dependências de teste (com o navegador do axe/Playwright) iria para o jogo
  publicado. Pergunta muito boa, que a pesquisa antes da spec (marcador `study`) trouxe. Respondi
  `opt1` (fora da publicação e do servidor, com teste).
- **01:21, 5º falso positivo da conferência de spec, na SB-003:** "criterion 2 cites
  `Content-Security-Policy`, which the product's code nowhere has". É o nome do cabeçalho que a
  história **cria**, mas o `_CREATES` não reconhece "a página passa a enviar o cabeçalho…".
- **02:06, 6º falso positivo da conferência de spec, na SF-016:** "criterion 3 cites
  `scripts.test`, which the product's code nowhere has". É o caminho da chave `scripts` → `test`
  do package.json, que existe; o texto "scripts.test" literal é que não aparece. **Placar do
  sprint para `spec.checked`: 7 disparos, 0 verdadeiros** (SB-002, SF-013, SF-002, SB-003 ×2,
  SF-016, sendo a SB-003 duas vezes).
- **01:22, SF-013 entregue com CONCERNS** (achado baixo de tamanho), US$ 0,30, 10 commits:
  +361/−697 linhas.
  - `tests/helpers/codigo.js` junta o `removerComentarios` que estava copiado em 3 arquivos (de
    quebra resolve o Kaizen S-113).
  - `tests/corte_sf013.test.js` (187 linhas) é um guardião que varre `tests/` atrás dos nomes
    apagados.
  - Pedi ajustes: apagar o guardião e manter o helper. Testa a rota "fundador pede mudanças na
    entrega".
- **01:54, SF-010 rodada 2.** O mobile ficou bom (LCD verde, ovo escuro); no desktop a visão viu
  certo que a LCD vaza da carcaça.
  - **Meu pedido "não use imagem gerada" foi ignorado:** mais 4 imagens no GPT-Image-2, de novo
    com fundo não transparente. Total da história: 12 imagens, US$ 0,13. O ovo parece um sino.
  - Aprovei com 2 correções para o código (ovo oval, LCD do tamanho atual, quadros por código).
  - **Achado:** o ajuste do fundador chega como texto ao UX, mas as peças são pedidas pelo
    Designer, que não o lê.

- **02:02, SF-013 volta com o ajuste do fundador** em ~40 min: o guardião saiu e o helper ficou,
  +174/−697, **1.126 testes em 1,9 s**. A rota "pedir mudanças na entrega" funcionou. Aprovei.
  - O achado que sobra, "174 lines of tests for 0 lines of product change (over 5x)", é outro
    falso positivo determinístico: a regra de proporção conta só linhas adicionadas, numa história
    cujo saldo de teste é −523. Correção: em história que remove teste, a medida é o saldo, e um
    helper que junta cópias não conta como teste novo.

- **02:21 → 08:07, sprint parado ~6h por queda de rede (achado grave).**
  - 02:21: "nodename nor servname provided" (sem DNS; o Mac começou a dormir, com `engine.slept`
    em ciclos de ~15 min até de manhã).
  - O Ops tentou 3 vezes em 7 min (60, 120 e 240 s) e às 02:28 declarou `persistent_failure` na
    SB-002 e na SF-016, perguntando ao fundador.
  - SB-003, SF-002, SF-010 e SF-014 dependem da SB-002 (dependências criadas pelo `plan.overlap`)
    e ficaram paradas atrás dela. `"running": []` a noite toda.
  - **Defeitos:**
    1. **Falha de rede não é falha da história.** Sem DNS, a máquina está off-line: a fábrica devia
       pausar tudo, sondar a rede (o `probe_model` existe) e retomar sozinha quando voltar, sem
       gastar tentativas e sem perguntar ao fundador.
    2. **"2 delas com um modelo de IA mais forte"**: a recuperação subiu de tier (`lifted: true`)
       para erro de rede. Modelo mais forte não conserta rede; sobe o custo e queima o tier.
    3. **A mensagem diz "as demais entregas seguem normalmente"**, falso: 4 dependiam desta. O
       próprio IMPACT lista as dependentes na linha seguinte da SB-002, e a SF-016 diz o mesmo.
    4. **Uma história travada na frente para 4.** O `plan.overlap` serializa por arquivo comum;
       vale, mas o bloqueio da cabeça devia aparecer como "4 histórias paradas" no painel e no
       aviso ao fundador.
    4b. 08:50: depois da SB-002, a fila em série se refaz atrás da SF-016 (a mais longa: COMPLEX,
       ADR, dependência nova). A SF-014 espera por `index.html` e a SB-003 por
       `index.html`/`servidor.js`. Com 5 vagas de paralelismo, 3 histórias andam em fila.
       **Sugestão:** o `plan.overlap` põe primeiro a história menor ou mais adiantada, não a que
       chegou antes ao plano.
    5. O Mac dormiu com a fábrica rodando (lembrete da memória "Mac sleep stalls the engine").
  - 08:08: respondi `retry` nas duas.

- **08:36, SB-002 entregue (CONCERNS, 7 commits).** Conferi no código entregue:
  - "Gustavinho da Silva👾" fica inteiro (20 grafemas, sem surrogate solto), e a família de emoji
    também;
  - o campo corta a cada tecla, só quando passa do limite, sem pular o cursor;
  - cache v2 → v3;
  - 1.143 testes em 1,9 s.
  - Aprovei.
  - 413 linhas de teste para 85 de produto (achado TEST-1, baixo). O teste inchado continua
    passando como "baixo"; a ADR-0059 só corta acima de 800 linhas.

- **08:56, SF-016 pergunta ao fundador a ordem das tarefas.** O plano mandou registrar a
  auditoria inicial de acessibilidade antes da tarefa que instala a ferramenta. É ordem de plano
  (Architect/pre-flight), não decisão de fundador. Respondi `opt1` (inverter).
  - A mensagem diz "este ambiente não tem como instalar o que o projeto precisa nem executar a
    rotina temporária". **A ver:** se o Worker não roda o `install` do `loompa.run.yaml` quando o
    `package.json` muda, nenhuma história que adota dependência consegue entregar. É o teste da
    rota da ADR-0046 (adotar tecnologia).

- **09:35, SF-002 entregue com o mesmo padrão de guardião.**
  - Dois vereditos no mesmo segundo: CONCERNS (o juiz), e depois do alinhamento com a base, PASS
    (só a parte em código). Os achados foram mantidos no estado, o que está certo, mas o feed
    mostra dois vereditos contraditórios. O 2º devia sair como "re-checagem após alinhar com a
    base", não como `inspector.verdict`.
  - O plano foi reprovado por 2 arquivos de teste. Depois de 2 rodadas o PO deixou seguir "com
    ressalvas", e a entrega veio com os 2 (TEST-2, médio). O portão do plano não segura a regra até
    o fim.
  - `tests/resumo_volta_extracao.test.js` (121 linhas) relê o código de 4 arquivos de teste para
    provar a extração ("varredura textual"). A regra da ADR-0059 "teste que relê fonte de página"
    não cobre fonte de **teste**. Pedi para apagar (mesmo padrão da SF-013).
  - **Padrão do sprint:** 3 histórias de manutenção de teste (SF-013, SF-002 e o guardião herdado
    da SB-001) produziram guardiões de varredura textual. O prompt do Worker/Architect devia dizer
    que remoção e extração se provam pelo diff, nunca por teste que lê fonte.

- **09:42, SF-002 volta com o ajuste em ~6 min.** O guardião saiu, +194/−88, 1.150 testes em 2,5 s.
  Aprovei.
- **09:39, SF-016: a dependência entra no package.json mas nunca é instalada (achado grave).**
  - `devDependencies: @axe-core/playwright, playwright` foi acrescentado, e o espaço de trabalho
    não tem `node_modules`. O Worker não roda o `install` do `loompa.run.yaml` quando o manifesto
    muda.
  - O teste foi escrito para isso: "sem `node_modules` o import falha e os casos são pulados com
    skip". AC6 e AC7 (zero violação do axe; página sem `lang` falha) saem `# SKIP`, e a suíte fica
    verde.
  - Consequência: **a entrega principal da história nunca roda na fábrica**, e o juiz pode aprovar
    um verde vazio. É a rota da ADR-0046 (adotar tecnologia) sem a parte que instala.
  - **Correções:**
    1. Quando o diff muda um manifesto de dependências, o Worker e o Inspector rodam o `install` do
       contrato (com rede e cache) antes dos testes.
    2. Um teste ligado a um critério de aceitação que sai SKIP conta como **não verificado** para
       o juiz e para o resumo de testes ("1140 passed, 2 skipped: AC6, AC7"). Hoje o skip some no
       "PASS".
  - A ver na entrega se o juiz pega.
  - **Correção do registro (12:20):** `node_modules` apareceu às 11:47 no espaço de trabalho
    (nenhuma ferramenta do Worker rodou install). A instalação existe, mas acontece tarde (perto
    da inspeção / contrato de execução), não quando o Worker muda o manifesto. Depois disso, os 8
    testes de acessibilidade rodam de verdade: **0 skipped, 8 pass**, inclusive o "página sem
    `lang` falha". O achado vira: **instalar quando o manifesto muda, não só no fim**. Antes
    disso, o Worker trabalhou 2 h às cegas e a T9 de 72 min era impossível só por ordem.
  - **12:19, "quem escreve o documento de decisão?"** É a pergunta certa. Respondi `opt2` ("a
    equipe de arquitetura escreve o documento na pasta certa"), que testa se o caminho existe.
  - **12:40, o caminho existe, mas a numeração não bate.** A fábrica gravou
    `.loompa/decisions/0009-sf-016-…md`, porque o 0008 já era da SF-014, escrito no plano dela.
    A spec da SF-016 exige "exatamente um documento numerado **0008**". **Achado:** critério com
    número de registro fixo, entre histórias em paralelo, é corrida. A spec nunca devia fixar o
    número de um documento que a fábrica numera. A ver o veredito.
  - **09:45, outra pergunta interna ao fundador:** "uma tarefa pediu a reescrita de um registro
    de requisitos que não existe nesta versão e que só a fábrica pode editar", e a numeração das
    ADRs do produto (0001-0003, 0006, 0007, próximo livre 0008) não bate com o que a tarefa diz.
    - O `factory_records_in_tasks` do plano devia ter barrado antes do código.
    - O pedido do fundador ("via ADR aprovado") pede justamente um registro de decisão; a fábrica
      precisa de um caminho para o ADR de uma história nascer, sem a tarefa do Worker escrever em
      `.loompa/`.
    - Respondi `opt1` (nota da revisão), mais leve que reescrever a spec com 2 histórias esperando.
  - **11:36, a tarefa impossível custou 72 min.** A T9 da SF-016 ("rodada de linha de base do
    axe-core… gerado por script descartável", origem `founder`, criada pela minha resposta
    "inverter a ordem") não tem como ser feita sem a ferramenta instalada.
    - O Worker girou 75 min: 42 chamadas de modelo (4.423 s), 50 ferramentas (21 `read_file`, 7
      `run_tests`, 6 `tavily_extract`) e terminou em `ended_by: limit`.
    - As 5 maiores chamadas: 624 s, 532 s, 478 s, 365 s e 290 s, cada uma com 13-23 mil tokens de
      **raciocínio** e entrada de 47 a 168 mil tokens.
    - **Achados:**
      1. sem `install`, a tarefa nasce impossível e ninguém a corta;
      2. o detector de espiral (repeats=0) não pega "pensar 10 min por chamada"; um teto de
         raciocínio por chamada, ou um aviso de tarefa >20 min, teria parado antes;
      3. contexto de 168 mil tokens numa tarefa de baseline.
  - **11:54, SF-016 reprovada: a história é impossível como foi escrita (achado grave).**
    - 3 critérios exigem "`.loompa/decisions/` contém exatamente um documento numerado 0008…".
      `.loompa/` é registro da fábrica, que o Worker não pode escrever (cerca, ADR-0037). A spec
      pede o que a cerca proíbe.
    - Minha resposta "nota da revisão" às 09:45 não mudou o critério, e o juiz cobra igual.
    - ARCH-1 (alto): "Constituição §3 veta dependência nova sem ADR aprovado". Certo, mas quem
      escreve esse ADR? Nenhum papel tem esse caminho numa história normal.
    - **O juiz não contou os SKIP:** a evidência traz "1156 passed, **2 skipped**" (o resumo
      mostra o skip, ótimo), e AC6/AC7 são exatamente os dois pulados. O juiz não os marcou como
      não verificados.
    - **Correção:**
      1. quando o fundador aprova uma dependência nova, o Architect (ou o PO) escreve o ADR do
         produto como parte do plano, fora do Worker, e a spec não põe arquivo de `.loompa/`
         como critério;
      2. a conferência da spec recusa critério que exige escrever em `.loompa/` (já existe para
         testes que leem `.loompa/`; falta para "o diff contém .loompa/…");
      3. o juiz trata como não verificado um critério cujo teste saiu SKIP.
  - **SF-016 já fez 5 perguntas ao fundador** (vazamento da dependência, ordem das tarefas,
    registro de requisitos, mais as 2 de rede). Só a 1ª era decisão de produto.

- **10:14, SF-010 parada pela cerca: módulo novo fora da lista de pré-cache.**
  - O teste que confere a lista de arquivos do service worker não deixa o módulo da abertura
    entrar, e está fora da cerca. É o mesmo defeito da SB-001 (13/10, `resumo_volta.js`):
    todo módulo JS novo precisa entrar em `ARQUIVOS_PRE_CACHE` e o plano não prevê.
  - **Sugestão:** uma lição curada do produto ("módulo novo em src/ → sw.js precache + nome do
    cache + testes do sw na cerca"), mostrada ao Architect no plano. Melhor ainda: a cerca já
    inclui os arquivos que listam módulos (sw.js e o teste dele) quando o plano cria um
    `src/*.js`.
  - "O relatório mostra três falhas, mas só revela uma": o resumo de testes que o Worker recebe
    esconde falhas. Ver o corte do `summarize_tests` / `last_test_summary`.
  - Respondi `opt1` (liberar).
  - 11:26: a tarefa 4 da SF-010 levou 25 min. A higiene já acusa linhas repetidas em
    `tests/abertura.test.js` em torno da linha 950 (arquivo único, mas crescendo para ~1000 linhas).
  - 18:04: a SF-014 para no mesmo lugar (a lista exata de 26 endereços do `sw_pwa.test.js`). É a
    3ª história do sprint presa nessa lista (SB-002, SF-010, SF-014). Respondi `opt3`: liberar e
    trocar o nome do cache, que é a regra do produto desde a SB-001. A recomendada (`opt1`)
    esquecia o nome do cache.
  - 18:18: logo depois, a SF-014 para no **guardião do nome do cache** (`sw_nome_cache_vigente`, da
    SB-001), que varre todos os testes, comentários inclusive, atrás do nome antigo. Terceira
    parada por ele (SB-002 ×2, SF-014). Respondi `opt1`. **Sugestão para o Gustavo decidir:** um
    cartão para tirar esse guardião (ou restringi-lo a código, sem comentários). Ele trava toda
    história que muda o nome do cache.
  - **Contagem de perguntas de cerca no sprint:** 6 (+SF-014 ×2); antes 4 (SB-002 ×2, SF-010, SF-016 ordem/registro).
    Nenhuma era de produto.

- **13:04, SF-016 entregue (CONCERNS) e aprovada.** 1.158 testes, **0 skipped**, axe rodando de
  verdade.
  - O juiz aceitou o ADR 0009 no lugar do 0008 da spec, o que é sensato, mas mostra que o
    critério estava errado.
  - `node_modules/` foi para o `.gitignore`, e o `servidor.js` responde 404 para qualquer caminho
    com `node_modules`. É a proteção real.
  - `publicacao.json` ganhou `"excluir_da_publicacao": ["node_modules"]`, **um campo que ninguém
    lê**: o código da fábrica não lê nenhuma chave desse arquivo (`grep diretorio_saida` vazio em
    `src/loompa`). É um contrato inventado que parece proteção. **Achado:** o publicador
    (ADR-0044) devia validar as chaves do `publicacao.json` e recusar as desconhecidas, ou a
    fábrica não devia deixar a história "configurar" algo que não existe.
  - Achado médio verdadeiro, deixado como dívida: `tests/fixtures/axe-baseline.json` guarda o
    caminho da máquina e a porta efêmera.
  - **Custo da SF-016:** 6 perguntas ao fundador, 1 reprovação, a T9 de 72 min. É a história
    mais cara do sprint.

- **13:05, o merge da SF-016 trava num `.gitignore` sujo pela própria fábrica (achado grave).**
  - O checkout principal tem `.gitignore` modificado e não salvo, com dois blocos "# Loompa LTDA
    runtime state" (`.loompa/company/contracts/`, `.loompa/design/*/round-*/`,
    `.loompa/design/base/`). Foram escritos por `ensure_gitignore` (design) e pelos contratos, não
    pelo fundador. O bloco aparece duplicado.
  - O merge falha ("Your local changes … would be overwritten"), e o Deployer diagnostica "the
    founder's uncommitted work must never be discarded" e pergunta ao fundador.
  - **Correção:** o que a fábrica escreve no `.gitignore` do produto entra num registro dela
    (commit próprio, pelo Deployer) na hora, ou vai para `.git/info/exclude`, que não versiona e
    não suja a árvore. O Deployer reconhece os blocos que a fábrica escreveu.
  - Respondi `retry` explicando a origem. **O Deployer ignorou a orientação**: 2ª pergunta ("O
    mesmo problema voltou"), com o mesmo diagnóstico ("the founder's work"). A orientação escrita
    pelo fundador não chega ao diagnóstico do Deployer, ou ele não a leva em conta.
  - **Intervenção manual de fundador (13:08):** `git stash` só do `.gitignore`, `retry`, e o merge
    entrou (e436051). Depois recoloquei as linhas da fábrica no fim do arquivo, de novo não salvas
    como estavam (backup em scratchpad/gitignore.factory-dirty.bak). **A armadilha continua
    armada** para a próxima entrega que mexer no `.gitignore`.

- **13:21, falso positivo do `reuse` (Fase 20) no plano da SB-003:** "`criarServidor/iniciarServidor`
  is not defined in `servidor.js`". As duas funções existem (linhas 121 e 137); o plano escreveu
  os dois nomes com barra e a checagem procurou o símbolo literal com a barra. Correção: separar
  por `/`, `,` e " e " antes de procurar.
  - 16:28: de novo, na SF-014 (`gravarApelido / lerApelido / removerApelido`): 2 voltas de plano
    perdidas por essa regra.
  - A SB-003 também passa a esperar a SF-010 (5 arquivos em comum), e a SF-014 também (sw.js).
    As 3 histórias que sobram andam em fila.

- **13:48, SF-010 presa ~1h40 na T9:** ajustar 3 testes antigos de `tests/casca.test.js` (4.600+
  linhas) e `presente_casca.test.js`, que esperavam idade e presente na primeira pintura. A
  abertura mudou a primeira pintura.
  - 1ª tentativa: 65 min, `ended_by: loop`. 2ª: 15 min "done", mas o DoD acusa que os 3 testes não
    mudaram. Self-check: 18 min, loop.
  - **A regra nova de tier (ADR-0059) foi verificada ao vivo:** `story.escalated {"to_tier":
    "tier1", "after_attempts": 2, "task_level": true}`. Subiu só a tarefa, depois de 2 falhas
    dela, sem replanejar.
  - Causa provável da espiral: o arquivo gigante (o Worker relê 4.600 linhas a cada passo) e a
    tarefa nascida do Worker (`origin: worker`) sem plano próprio. O achado do sprint anterior
    (testes crescendo em arquivos antigos longos) continua: `tests_appended_to_long_files`
    impede o plano de crescer o arquivo, mas não ajuda a editar dentro dele.
  - 14:16: a T9 terminou em tier 1 (28 min). A **T10 voltou a tier 2**, sem herdar o tier 1 da T9,
    como manda a ADR-0059. A regra funcionou nos dois sentidos. A T10 (atualizar
    `CAMINHOS_ESPERADOS` do `sw_pwa.test.js`) também terminou em `loop` em 15 min na 1ª tentativa.
  - **14:59, falha persistente na T10, e o defeito estava em outro lugar.** 2ª tentativa: 28 min,
    `ended_by: limit` (58 ferramentas, "repetindo sempre a mesma checagem dos testes").
    - Rodei a suíte: as 2 falhas estão em `tests/abertura.test.js`, o teste novo da própria
      história (CA7 "sem abertura o mesmo estado desenha as camadas de texto"; CA8 "UMA rachadura
      de borda a borda" contou 2). Nada a ver com o `sw_pwa`, que era o alvo da T10.
    - **Achados:**
      1. a tarefa roda a suíte inteira e vê falhas fora da sua cerca, mas não tem foco nem
         permissão para a causa, e gira até o limite;
      2. o teste novo confere pixel (contagem de rachaduras), que a regra de testes desaconselha e
         que quebra em qualquer ajuste de sprite;
      3. a mensagem diz "nem com o especialista sênior foi possível", mas a T10 rodou as duas
         vezes em tier 2. Pela regra por tarefa, a próxima devia ser tier 1, mas foi direto ao
         fundador. A mensagem afirma o que não aconteceu.
    - Respondi `retry` apontando o arquivo e os dois casos, e pedindo para trocar o CA8 por teste
      de comportamento.

- **16:05, saldo da Xiaomi MiMo (chave direta) acabou** (402 "Insufficient account balance").
  - A fábrica pausou o provedor por 6 h e seguiu pelos outros da lista (OpenRouter), avisando no
    inbox como `finance`, com texto claro e sem perguntar. Funcionou como devia.
  - Recarregar é gasto, então fica para o Gustavo.
  - Nas chamadas antes do corte: uma de 26.837 tokens de saída (5 min) e outra de 15.027, no
    enxugamento de testes da SF-010. O raciocínio longo de novo.

- **16:11, primeira comparação por visão ao vivo (SF-010).** `inspector.design {"compared": 2,
  "findings": 2}`, MiMo-Pro com US$ 0,004 por tela. Os desvios viraram achados médios "seen by
  the vision model, not blocking", como o Gustavo escolheu (`vision_blocks=false`). **ADR-0060
  verificada ao vivo.**
  - **O que a visão viu é real, mas não é defeito:**
    - "a LCD mostra o ovo rachando/o pet em vez do ovo inteiro": o print da página construída foi
      tirado ~2-3 s depois de abrir (a abertura é animada, 0-999 ms ovo inteiro), e a tela
      aprovada é o quadro 0. **Achado:** tela animada precisa de print no instante do estado
      aprovado (o manifesto podia trazer `at_ms`), ou a comparação sempre acusa;
    - "botões bege em vez de brancos" e "botões em outra ordem": a página construída é que está
      certa (visual de carcaça da SF-004 e layout real). A maquete aprovada tinha inventado o
      resto da página (achado da SX-001 de novo).
  - Isso mostra por que o 1º sprint só avisar foi a escolha certa: com bloqueio, a SF-010 teria
    voltado por 2 falsos desvios.
  - **Pedido do fundador não atendido:** "o ovo deve ser oval" (nota da aprovação de tela) não
    entrou; o ovo continua em sino. A nota escrita na aprovação de tela não chega ao Worker como
    critério.
  - Aprovei (1.178 testes, abertura funcionando), porque duas histórias esperam por ela.

- **18:33, SB-003 em falha persistente, e a T2 estava pronta (achado grave da rota de bug).**
  - A T2 ("remover o script inline de registro e registrar no boot da casca") girou 2× em tier 2
    (loop) e 75 min em tier 1 até `ended_by: limit`.
  - Rodei a suíte: só falham os 6 testes **do reprodutor** (CA4-CA9, cabeçalho CSP no servidor),
    escritos vermelhos de propósito na T1 e que só passam na tarefa que põe o cabeçalho. Os
    contratos antigos (S-077) já estavam ajustados.
  - **Defeito:** na rota de bug, o reprodutor fica vermelho até a tarefa do conserto; cada tarefa
    intermediária roda a suíte, vê falhas que não são dela e gira até o limite, subindo de tier à
    toa. **Correção:** a tarefa intermediária ignora as falhas do reprodutor (os nomes estão em
    `extra.reproducer.failing`). Só a tarefa marcada como conserto precisa deixá-las verdes, e o DoD
    de uma intermediária não cobra o reprodutor.
  - Junta-se ao achado do reprodutor da SB-002 (que citava o teste errado): a rota de bug ainda
    não sabe distinguir o vermelho esperado.
  - Respondi `retry` dizendo que a T2 está feita.

- **18:33, SF-014 reprovada com razão: a regra de variável CSS indefinida (ADR-0059) funcionou ao
  vivo.** A página usa `var(--color-on-primary)` e `var(--color-success)`, que nenhuma folha do
  produto define, e a mensagem traz a lista dos tokens com os valores. Verdadeiro positivo.
  - **"1200 passed, 2 skipped":** a checagem de acessibilidade (SF-016, já na base) é pulada nos
    espaços de trabalho das outras histórias, porque `node_modules` não existe lá. **A checagem
    entregue só roda onde alguém instalou.** Isso reforça o achado da instalação: o espaço de
    trabalho de cada história devia rodar o `install` do contrato quando a base tem
    `devDependencies`, ou o Inspector devia tratar o SKIP desses testes como "não verificado".

- **19:07, SF-014 reprovada pelo juiz, cobrando as correções obrigatórias do fundador.**
  - O juiz recebeu a nota da aprovação de tela ("correção obrigatória 2… 3…") e reprovou porque a
    página ainda lista "outros perfis" e mantém o parágrafo "A conferência das métricas ainda está
    pendente".
  - **A nota chega ao juiz, mas não ao plano nem ao Worker**, que seguiram a spec (critério 4
    ainda manda listar "outros perfis"). Resultado: uma volta inteira de desenvolvimento perdida e
    a spec contradizendo o fundador. Corrige o achado anterior: a nota não é ignorada por todos,
    só por quem constrói.
  - ARCH-3 é um defeito real que o juiz achou sozinho: se o armazenamento falha, o catch engole o
    erro e a página mostra "Seus dados foram apagados do aparelho". Bom juiz.
  - **Correção:** as notas obrigatórias da aprovação de tela viram critérios (revisão da spec)
    antes do plano, e não só evidência para o juiz.

- **19:49, SF-014 entregue (CONCERNS) e aprovada.** A segunda volta, em tier 1, aplicou as 3
  correções obrigatórias: estilo.css, "outros perfis não leem", parágrafo interno fora. O ARCH-3
  também foi corrigido (falha de armazenamento mostra "Não foi possível apagar…"). Conferi no print
  e no código.
  - O achado médio de que o apagar remove **todas** as chaves do site e não só as do jogo é
    verdadeiro, mas aceitável: a origem só hospeda o jogo.
  - Os tokens foram declarados num `:root` dentro da própria página, não no estilo.css
    compartilhado. A regra de variável indefinida aceitou, mas é a 2ª cópia dos tokens no produto.
  - Do brainstorm à entrega: ~21 h, 4 planos, 3 rodadas de tela, 2 reprovações.
- **19:30, SB-003 reprovada por critério envelhecido.** O critério diz "ao fim da história, … o
  nome segue exatamente 'tama-retro-v2'". A spec foi escrita com a base em v2; a SB-002 (já na
  base) trocou para v3. O plano foi refeito 3× a cada merge da frente; **a spec, nunca**.
  - **Achado:** o replanejamento por base nova devia passar a spec pela conferência contra a base
    nova (os literais que ela fixa ainda existem/valem?). O `stale_references` existe para isso,
    mas só roda na escrita da spec. E um critério de "não mexer em X" devia ser escrito como "esta
    história não altera X", nunca com o valor de X.
  - 19:55: 2ª reprovação pelo mesmo critério. Às 19:57 rodou a revisão de critérios
    (`spec.criteria_reviewed {"changed": 0}`), **e manteve o critério do v2**, com a base já em v4
    (SF-014). O mecanismo de revisão existe e não pegou o caso óbvio: o próprio juiz explicou que
    o v3 é linha de contexto do diff (veio da base), não mudança da história. Depois a história
    subiu para tier 1 para tentar um critério impossível; o alinhamento com a base deu conflito
    em 2 testes, resolvido sozinho (`merged_base`).

- **21:17, a SB-003 finalmente pergunta** depois de 3 reprovações pelo critério do v2 (~1h30 em
  tier 1). O diagnóstico do Master está perfeito: "o trabalho desta história está correto… a
  descrição manda um nome antigo". Respondi `opt1` às 21:33 ("o nome do cache não muda nesta
  história", comparado ao valor vigente).
  - A pergunta esperou 16 min porque a **minha vigia** perdeu o aviso. O script avançava o
    marcador de eventos mesmo quando a consulta falhava (banco ocupado), e com isso pulava eventos.
    Corrigido (watch5). Não é defeito da fábrica.

- **22:02, SB-003 entregue e aprovada; o sprint fecha.** Conferi ao vivo:
  `content-security-policy: script-src 'self'` no servidor e no service worker (offline), nenhum
  script inline na página, smoke com os 20 módulos carregando, 1.209 testes.
  - O `inbox reply` da última aprovação ficou ~7 min preso: ele roda o fechamento do sprint no
    próprio processo (Kaizen, factory-health, relatório; 22:02 → 22:09). Não abortou e saiu com
    código 0, mas o fundador fica com o terminal travado. O fechamento devia ir para o motor.

## 6. Fechamento (relatório oficial SP-019)

- 9 de 10 entregues e 1 cancelada (SF-015, duplicata). 14/10 23:07 → 15/10 22:02 (22h55), sendo
  6h05 com o Mac dormindo. US$ 4,92 (SP-018: US$ 1,98), US$ 0,55 por história.
- 2.547 consultas aos modelos, 34 bloqueios, 45 respostas do fundador, 15h12 esperando o fundador
  (11 h delas são as 2 perguntas de rede da madrugada), 5 subidas de tier, 13 de retrabalho.
- Produto +833/−34 e testes **+3.264/−1.095**: o teste continua quase 4× o produto.
- Mais caras: SF-010 (9h21, US$ 1,54), SB-003 (7h05, US$ 1,15), SF-014 (6h08), SF-016 (5h43).
- Cartões do Kaizen no fechamento:
  - SB-004 (presente do 1º boot invisível durante a abertura): **bug real, boa pegada**;
  - SF-019 e SF-020 (acessibilidade do canvas e da página, achados pelo axe): bons;
  - SF-018 (empacotar TWA): da pesquisa, válido;
  - SF-017 ("definir e publicar o domínio"): é decisão e compra do fundador, não trabalho da
    fábrica;
  - **SB-005 ("corrigir desvios visuais apontados pelo modo visão")** nasceu dos 2 falsos desvios
    de tempo da animação, e tem prefixo de bug com rótulo "[Oportunidade]". Achado: desvio de
    visão com `vision_blocks=false` não devia virar cartão sem o fundador olhar.
- Texto do relatório: "1 canceladas", "6 cartões novas" (concordância).

## O que a ADR-0059/0060 mostrou ao vivo

| Mudança | Visto? | Como |
| --- | --- | --- |
| inbox reply sai limpo | ✅ | 45 respostas pelo terminal, código 0. A última ficou 7 min no fechamento do sprint |
| suite_cache (Inspector reaproveita) | ✅ | `inspector.tests {"reused": true}` várias vezes |
| tier por tarefa | ✅ | SF-010 T9 subiu só ela (`task_level`), a T10 voltou a tier 2 |
| variável CSS indefinida | ✅ | SF-014 reprovada com razão (`--color-on-primary`) |
| cor só por token | ✅ | telas da SF-015/SX-001 só com `var(--…)` |
| teste inchado >800 | ✅ | SF-010 com 1.306 linhas obrigada a cortar |
| liberação sobrevive ao replan | ⚠️ | liberou, mas depende do Architect deduzir os arquivos da prosa |
| runs_suite (higiene nova) | ❌ | falso positivo em comentário/literal; reprovou 2× a história que apagava esses testes |
| pedido original por cartão | ❌ | grava o rumo inteiro do brainstorm, e a SF-014 engoliu a SF-015 |
| visão: UX olha as telas | ✅ | toda rodada de design com `looked: true`, ~US$ 0,002; pegou o xadrez da SF-010 e o botão faltante da SF-014 |
| visão: compara construída × aprovada | ✅ | SF-010, 2 telas, desvios como aviso, mas os 2 eram de tempo da animação |
| aviso "sem visão" | ✅ | sumiu ao reiniciar o motor |

## 7. Numeração de ADR (observação do Gustavo, 16/10)

`ArchitectAgent.write_adr` (architect.py ~1102) numera com `len(glob("*.md")) + 1`:
- **conta arquivos, não pega o maior número.** Se um arquivo some ou a pasta tem buracos, o
  número repete um que já existe;
- **conta na pasta de quem chama.** O espaço de trabalho da SF-016 tinha 0001-0003, 0006 e 0007
  (por isso a mensagem dizia "próximo livre 0008"), enquanto o checkout principal tinha 0001-0008;
- **duas histórias em paralelo** contam a mesma coisa e gravam o mesmo número com nomes
  diferentes.

Correção: número dado num lugar só (checkout principal), maior + 1, com criação exclusiva (trava
de arquivo), e a spec citando a decisão pelo título, nunca pelo número.

## 8. Correções aplicadas (16/10, ADR-0061)

| Bloco | Commit | O que mudou |
| --- | --- | --- |
| Regras automáticas | c32df24 | Regras que leem texto reprovam uma vez e aceitam contestação; o acerto de cada regra é registrado e a regra que erra demais passa a só avisar. Consertados os 13 falsos positivos do sprint |
| Palavras do fundador | 24bfc39 | O pedido do cartão do brainstorm guarda só o escopo dele; notas da tela viram critério antes do plano; responder ao PO não desfaz a aprovação; critério envelhecido é reescrito |
| Planos | 512e7c6 | Espera todas as sobreposições de uma vez e replaneja a partir do plano aprovado; "um arquivo de teste" dito antes; listas que um arquivo novo precisa entram no plano |
| Menos perguntas | 8813d13 | "Sim" a uma pergunta de cerca libera os arquivos em código; ordem de tarefas vai ao Architect; o juiz vê o tempo e os testes pulados; número de ADR com trava |
| Execução | 309de54 | Instala dependências quando o manifesto muda; reprodutor só com os testes da história; vermelho esperado avisado; aviso de falha fora da área e de tarefa longa; proteção nova é recurso + segurança |
| Telas e visão | 2eb479b | UX pergunta menos e copia o produto; pixel art no HTML; estilo do produto embutido; foto no instante da animação; herança de telas aprovadas; fonte conferida; aviso de problema aberto; cancelar na tela; nota da visão não vira cartão |
| Infraestrutura | 0c3b71c | Sem internet: espera sem gastar tentativa; rede não sobe de modelo; .gitignore da fábrica vai para `.git/info/exclude`; Deployer lê o fundador; fechamento do sprint no motor |
| Textos e anfitriões | 1e0064b | Parecer reescrito sem nome de arquivo; meta cortada em palavra; concordância; "especialista sênior" só quando tentou; PM conduz o brainstorm; resposta ao PO na reunião vai direto ao PO |
| Fatos técnicos | 63f8cb9 | Regra compartilhada de spec: afirmação técnica como a plataforma realmente funciona |

Suíte completa: 1.209 passaram (antes da última regra, que tem teste próprio).

## 5. Pergunta do Gustavo: para onde vai o tempo? (10:50)

Medido nos rastros (`.loompa/traces/<story>.jsonl`, spans de node/task/llm/tool) das 10 histórias,
desde o início do sprint:
- **19,9 h de trabalho ativo somado** (histórias em paralelo, sem contar espera do fundador nem o
  Mac dormindo): **98% esperando resposta de modelo**, 1% em ferramentas (`run_tests` = 666 s no
  total; busca na web, 69 s), 1% em código da fábrica (testes e smoke do Inspector, git,
  imagens).
- 1.445 chamadas, média de 46 s cada; 2,74 M tokens de saída a **~39 tokens/s** (MiMo-V2.6
  Flash e Pro iguais, ~41-42 tok/s).
- **80% dos tokens de saída são raciocínio** (2,19 M de 2,74 M). Mais ou menos 3/4 do tempo da
  fábrica é o modelo pensando antes de responder.
- 17% das chamadas (as com >3 mil tokens de saída) levam 65% do tempo de modelo.
- Por papel (horas de modelo): Worker 6,7 · Architect 4,1 · UX 3,8 · Product 2,8 · PO 0,5 · resto
  <0,3 cada. UX e Product somam 6,6 h: spec, revisões e as rodadas de tela.
- Uma história de "2 h ativas" passou ~1h55 esperando modelo.

Alavancas, em ordem de efeito:
1. **Raciocínio:** esforço por tarefa (baixo onde a tarefa é conferir ou formatar; alto só em
   plano e código difícil), medido na bancada antes de adotar. A memória lembra que os rótulos
   de esforço não são escala entre provedores.
2. **Velocidade do provedor:** 39 tok/s é lento. O mesmo trabalho num provedor de 150-300 tok/s
   corta o tempo pela metade ou mais; vale medir por papel (roteamento por latência).
3. **Menos voltas:** cada volta à toa (falsos positivos, replanejamento do zero, rodadas de tela
   sem a spec mudar, perguntas de cerca) são vários minutos de modelo. A SF-010 tem 4,5 h ativas.
4. **Comandos não são gargalo:** a suíte caiu para 2 s (SF-013) e ferramentas somam 1%.

## 4. Pergunta do Gustavo: as regras determinísticas são rígidas demais?

Histórico inteiro da fábrica (banco da tamagotchi, 15/10):
- **`spec.checked`:** 7 disparos, 1 verdadeiro (SF-003, frase cortada em "ent") e 6 falsos:
  - "library `nova`/`alguma`" (S-103/S-104, palavras em português lidas como biblioteca);
  - SB-002 ("letras A");
  - SF-013 (arquivo de teste fora do corpus);
  - SF-002 (literal de exemplo).
  - Precisão ~15%.
- **`plan.checked`:** 59 de 107 rodadas com problema. A maioria é regra de política (teste lendo
  `.loompa/`, critério ligado só à revisão, teste em arquivo enorme). Não auditei caso a caso.
- **Higiene:** 80 eventos. Os conferidos são fatos (só espaço, asserção removida, ícone criado por
  teste, `console.log`).

Proposta (sem LLM validador):
1. As regras sobre fato continuam bloqueando. As que leem prosa (frase cortada, nome citado,
   biblioteca citada) viram nota com direito de contestar: quem escreveu responde "keep: motivo", o
   código aceita uma vez e registra.
2. Precisão medida por regra: o trecho apontado mudou ou foi contestado e passou. Ela aparece no
   `factory-health`, e a regra abaixo de ~70% rebaixa sozinha para aviso.
3. Cada falso positivo vira teste da regra.
