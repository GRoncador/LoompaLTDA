# Acompanhamento do SP-017 — Tamagotchi retrô (13/10/2026)

Claude como fundador, do fim do SP-016 até o fechamento do SP-017. Motor: `loompa run --watch -v`
iniciado às 14:04 (local), depois dos commits da Fase 20 (último às 13:45), então tudo o que segue
já roda com a Fase 20. Horários locais (-03); eventos do banco estão em UTC.

Legenda: **[F20]** testa algo da Fase 20 · **[gargalo]** tempo/custo · **[falha]** defeito ·
**[ideia]** melhoria proposta.

## 0. Fim do SP-016 (herdado, antes do SP-017)

Estado às 19:27: 4/5 prontas; S-078 e S-079 aprovadas às 19:21 "com visual não verificado".
Depois do aceite, a S-079 juntou a `main` (já com a S-078) e o Inspector achou 4 testes vermelhos
(913 ok / 4 falhas) → `story.reintegrating` → Worker corrigindo.

- **[falha] Captura de estado transitório é impossível.** O smoke (ADR-0030) fotografa só a
  primeira tela, com armazenamento limpo e relógio real. "Presente do dia." (janela curta, 1º abrir
  do dia) e o bloco "Enquanto você estava fora…" (precisa de um save antigo) nunca aparecem na foto.
  Resultado: 2 pedidos de ajuste por história, e no fim aprovação com "visual não verificado".
  **[ideia]** cenários de smoke por história: o spec/plano declara `localStorage` inicial, relógio
  fixo e espera, e o smoke fotografa cada cenário. Sem isso a Fase 20 (regra de tela aprovada) não
  tem como ser conferida em telas que dependem de estado.
- **[falha] Pedido de ajuste do fundador vira tarefa impossível.** Pedi (como fundador) "uma
  captura do primeiro abrir do dia"; o Architect emendou o plano com T8/T9 "regenerar
  shots/S-079/desktop.png". O Worker não tem navegador → 2 bloqueios seguidos na mesma pergunta
  ("Falta a captura…", "Como registrar a tela…"). **[ideia]** o plan_check deveria recusar tarefa
  cujo artefato é imagem/`shots/` (só o smoke produz) e o Architect, ao ler um pedido do fundador
  sobre captura, deveria responder com cenário de smoke, não com tarefa de Worker.
- **[falha] Testes antigos que fixam a lista exata de elementos da página** (`tests/casca.test.js`)
  quebram toda história de UI que acrescenta um elemento. S-078 parou 2× nisso (17:42, 19:33) e
  ainda deixou a mensagem de commit dizendo "restaurado" quando não estava (4778798).
- **[falha] Acoplamento entre histórias pelo armazenamento falso "cego"** de
  `tests/casca_campos_novos.test.js` (S-082): devolve o último valor gravado para qualquer chave.
  Duas histórias do mesmo sprint que gravam no boot (S-078, S-079) se quebram ao juntar — foi o que
  reprovou a S-079 depois do aceite.
- **[falha] 19:45: 3º bloqueio da S-079 pelo mesmo padrão** ("Liberar teste antigo para receber a
  chave"): `tests/resumo_volta_casca.test.js:72` (da S-078) espera exatamente
  `['metricas_eventos','registro_pet']` gravados no boot; a S-079 grava `ultimo_dia_presente` por
  exigência do critério 1. Mesmo ajuste já feito em outros 2 testes antigos. Respondi opt1 (liberar
  só essa lista). **[ideia]** (a) teste de "nenhuma chave nova" deveria ler a lista de chaves de um
  módulo de `src/` em vez de fixá-la; (b) quando a correção é só acrescentar à lista esperada um item
  que o critério da história exige, o Architect poderia liberar o arquivo sozinho (registrando no
  plano), sem ir ao fundador: é decisão técnica, não de produto. Cada ida custa ~20-40 min de espera.
- **[F20][falha] Falso positivo de "testes enfraquecidos" (20.6) contra a regra de cópias (20.3).**
  19:52: DoD acusou `tests/presente.test.js: 6 assertion(s) removed`. O Worker só tinha juntado a
  sequência repetida dos critérios 1/8/10 num helper `concederEm22DeOutubro` (3 asserts no helper,
  9 removidos dos testes). As duas regras novas puxam em sentidos opostos: a de cópias manda
  extrair, a de enfraquecimento conta linhas e acusa a extração. `hygiene.weakened_tests` compara só
  contagens (`removed > added`). **[ideia]** um assert removido cujo texto (sem espaços) aparece
  numa linha adicionada conta como substituído (conjunto, não multiconjunto): cobre helper e
  movimentação entre arquivos do mesmo diff.
  **Repetiu no SP-017 (SB-001 T2, 22:11):** a regra de cópias mandou mover a extração de
  `sw_modo_exibicao_cache.test.js` para `tests/helpers/pre_cache.js`; o Worker moveu, e a de
  enfraquecimento acusou "1 assertion removed" no arquivo de origem. A mesma tenaz, de novo.
  E na S-103 T4 (22:19): "3 assertions removed" em `index_pwa.test.js`, que é o objetivo da
  tarefa. As asserções de texto saíram porque a T3 criou `index_manifesto_pwa.test.js` com a
  versão comportamental. A regra conta **por arquivo**; numa história de trocar teste de texto por
  comportamento, toda tarefa de remoção dispara. **[ideia]** contar o saldo do diff inteiro da
  história (soma de todos os arquivos de teste), não arquivo a arquivo.
  **O aviso volta a cada tarefa seguinte:** a S-103 recebeu o mesmo "index_pwa.test.js: 3
  assertions removed" no DoD da T4 (22:19) e de novo no da T5 (22:36); a SB-001, o mesmo aviso
  na T2 (22:11) e na T3 (22:25). O DoD olha o diff do ramo inteiro, e uma explicação dada numa
  tarefa não fica registrada para a próxima, então cada tarefa paga de novo. **[ideia]** guardar o
  aviso já explicado (arquivo + tipo) e não repeti-lo nas tarefas seguintes.
  Confirmado às 19:58: o Worker usou `restore_file` e **desfez** a extração para calar o aviso, ou
  seja, a regra empurrou o código para mais cópia.
- **[falha] Comparação com a tela aprovada vira cartão Kaizen inútil.** 20:08: CONCERNS com
  `UX-1 … differs from the approved screen in 17%` → `kaizen.queued`. A diferença é a mesma do
  primeiro item (o smoke não chega ao estado "Presente do dia."), então o cartão nasce de uma premissa
  que o smoke não consegue verificar. **[ideia]** quando a tela aprovada descreve um estado que o
  smoke não reproduz, o achado deveria sair como "não verificável", não como diferença de 17% nem
  como cartão.
- **[gargalo] Aceite pedido duas vezes.** Já aprovada às 19:21, a S-079 voltou a "Entrega pronta
  para revisão" às 20:09 depois da reintegração. O texto não diz que já tinha sido aprovada nem o que
  mudou desde o aceite (só testes: lista de chaves + restauração do helper). **[ideia]** depois de
  uma reintegração pós-aceite, se o diff desde o aceite só toca testes e a suíte está verde, juntar
  direto e mandar uma nota INFO; se tocar `src/`, pedir de novo, mas dizendo "você aprovou às X;
  desde então mudou Y".
- **[falha/produto] Botão "Recomeçar" sem estilo** (`index.html:46`, `#btn-recomecar`): aparece
  como botão nativo do navegador ao lado dos outros, que têm estilo de carcaça. Está assim desde a
  S-026 e passou por várias capturas sem ninguém acusar. A comparação com a tela aprovada não pegou,
  porque a tela aprovada desenha o botão estilizado e a diferença se dilui nos 17%.
- **[gargalo] `loompa inbox reply` bloqueia >2 min** quando a resposta dispara o merge (o CLI
  espera a fila de merge). Um fundador no terminal fica preso sem saber o que acontece.
- **[gargalo]** S-079: ~3h na UX (51 chamadas, 1h09) e 318 chamadas de Worker (3h03), US$ 0,57 no
  total — barato em dinheiro, caro em relógio.

- **[F20] Kaizen em lote no fechamento (20.11-20.14) funcionou:** 20:11-20:15, o Architect julgou
  6 achados de uma vez (`card 1, chain 1, solved 1, repeat 2, not_worth 1`) e saiu 1 cartão (SF-002,
  extrair os helpers de teste duplicados para `tests/apoio/`). Foram 4 min e ~US$ 0,008. O cartão é
  coerente: é exatamente a dívida que o Worker não podia pagar dentro da S-079.
  Observação: os ids novos por tipo (`SF-`, `SB-`) convivem com os `S-` antigos e recomeçam em 001.
  Isso confunde quem lê o backlog (o SF-001 "Login" é um cartão vazio de 12/10).
- SP-016 encerrado às 20:15: 5/5.

## 1. Reunião e início do SP-017

Relatório do SP-016 (20:16): 5/5, 15 bloqueios, retrabalho 6 (4 pedidos do fundador), **4h57
esperando o fundador**, US$ 1,51 em 1d15h. Nenhuma sugestão do PO chega sozinha depois do
fechamento: é preciso abrir a reunião e pedir `/proposta`.

Reunião C-049 pelo terminal (`loompa chat meeting` com entrada canalizada):
- **[falha] A 1ª proposta do PO veio com o rascunho vazio.** O texto dizia "Sprint proposto com 4
  cartas…", mas `sprint.proposed {"in_sprint": 0}` e "O rascunho está vazio.". Pus as 4 à mão com
  `/incluir`; aí `/sprint` recusou com "entrou no rascunho depois da proposta do Product Owner;
  peça uma nova proposta". Na 2ª `/proposta` o rascunho veio certo (`in_sprint: 4`). Hipótese
  (não conferida): a 1ª rodada foi a revisão de cartões antigos (`reviewed: true`) e as ops de
  sprint não foram aplicadas ou foram descartadas na validação. Custo: uma volta inteira e a
  confusão de ler "4 cartas" ao lado de "rascunho vazio".
- **[falha/UX] O briefing do Master sai duas vezes** no `chat meeting` (o `say_aloud` inicial e de
  novo depois do 1º comando).
- **[ok] Revisão do backlog (ADR-0038):** o PO conferiu no código e propôs aposentar só a S-100. O
  Master discordou ("alegação não confirmada por fato") e deixou para o fundador. Mantive a S-100,
  porque não conferi.
- **[ok] O PO perguntou pelo SF-001 "Login"** (cartão vazio de 12/10, contra o "sem cadastro" do
  business.md). Não respondi, porque o cartão é do Gustavo. Fica para ele.
- Sprint aceito como proposto: SB-001 (bug offline), S-104, S-103, S-105 (enxugamento da suíte).
  Meta: "O jogo instalado volta a abrir offline e a suíte de testes para de sustentar regra de
  fábrica com texto parado." Começou às 20:23.
- **[falha] Id do sprint colide com id de história.** ADR-0049 trocou `SP-` por `S-` nos sprints,
  e na tamagotchi o novo sprint virou **S-017**, mas a história S-017 existe (DONE). Os ids `S-` antigos
  das histórias continuam no backlog (S-103, S-104…), então "S-105" pode ser sprint ou história
  daqui a 90 sprints, e já hoje "S-017" é os dois. **[ideia]** nas fábricas que já têm histórias
  `S-`, manter `SP-` para sprints (ou migrar os ids antigos de história).

## 2. Execução

- **[F20][falha grave] A checagem de bibliotecas no spec (20.4, `spec_rules._CITED`) lê
  "dependência nova" como a biblioteca `nova`.** 20:26: o spec da S-104 diz "sem dependência nova"
  (3×, exigência da própria constituição), e `spec.checked` devolveu "library `nova` is cited but
  neither the project declares it…" → spec volta ao escritor. O regex pega a palavra seguinte a
  "dependência/pacote/biblioteca", mas em português o adjetivo vem depois do substantivo. Todo spec em
  pt-BR que repete a regra "sem dependência nova" cai, e o escritor tende a repetir a frase.
  **[ideia]** só contar nome entre crases ou com cara de pacote (`@x/y`, `x-y`, `x.js`), ignorar
  quando antecedido de "sem"/"nenhuma"/"no", e ter uma lista de adjetivos comuns (nova, novo, new,
  externa, adicional, alguma, nenhuma).
  Visto depois (20:28-20:33), nas duas histórias que caíram (S-104, S-103):
  - O custo direto é limitado (o portão de código só devolve 1 vez, `spec_review_rounds < 1`;
    ~4-6 min e ~US$ 0,01 por história).
  - **Mas o falso positivo gasta a rodada que era da revisão do PO.** O contador é o mesmo: depois
    do portão, `spec_review_rounds` vale 1, a revisão do PO o leva a 2, e `not review.ok and rounds < 2`
    não devolve mais. A S-103 foi **recusada pelo PO** (`unsupported: 1`) e seguiu assim mesmo para o
    plano, com a recusa virando só nota. **[ideia]** contador separado para o portão de código.
  - **O spec do produto ficou contaminado:** `S-103/spec.md` agora diz "Adicionar bibliotecas ou
    dependências (inclusive a citada 'nova', inexistente na Constituição)" e "a biblioteca 'nova'
    citada na versão recusada é descartada". O escritor obedeceu a um erro do portão e gravou o erro
    no documento.
- **[ok/dúvida] plan_check (ADR-0026) devolveu SB-001 e S-103 uma vez cada.** SB-001: "critério 9
  ligado à revisão, mas a história muda código: planeje um teste". Isso está certo. S-103: o mesmo
  aviso para o **critério 13**, que diz "nenhum arquivo de src/… foi alterado e nenhuma dependência
  foi acrescentada". Esse critério é sobre o próprio diff, então a revisão é o lugar natural dele, e
  a S-103 só mexe em testes; parece falso positivo (a regra trata teste como "código de produto"?).
  O plano da S-103 também queria escrever em `specs/S-103/plan.md|tasks.md` na raiz do produto, e foi
  bem barrado. Mas a pasta `specs/` existe na raiz da tamagotchi (cópia antiga de registros da
  fábrica), e é ela que atrai o Architect.
- **[falha] plan_check da S-104 (20:43): dois falsos positivos na mesma tarefa T4** ("prova ponta
  a ponta: copiar a árvore para um tmpdir **sem .loompa** e sem specs/, rodar npm test…").
  1. `task 4 has a test read .loompa/`: é a **mesma família do defeito 1 da ADR-0043** (S-106). O
     conserto c7c79f0 ensinou "excluir/remover", mas "sem .loompa" (sem = without) não está em
     `_NOT_USED`, e a tarefa cita um arquivo de teste, então `refs and names_test` dispara. Numa história
     cujo objetivo é justamente que nenhum teste dependa de `.loompa/`, toda tarefa honesta cita os
     dois.
  2. `task 4 changes tests/documentos_fabrica.test.js, which is not in the repository`: o arquivo é
     **criado pela T1** da mesma história; a T4 só o cita na verificação ("o diff contém apenas
     tests/documentos_fabrica.test.js (criado)"). `missing_files` olha cada tarefa isolada e o disco,
     e não o que as tarefas anteriores criam. **[ideia]** acumular os caminhos que tarefas anteriores
     criam (cláusula com `_ADD`) e não acusá-los nas seguintes.
  O risco é a mesma cascata da S-106: o Architect reescreve para fugir do literal.
- **[falha] SB-001, 2ª rodada do plan_check (20:45): mais um "not in the repository" falso.** A T1
  diz "criar tests/helpers/pre_cache.js … e os dois testes novos: tests/sw_fechamento….test.js (…) e
  tests/sw_nome_cache_vigente.test.js (CA9: extrai… exige…)". `missing_files` corta as cláusulas
  também em `:`, então o "criar" fica numa cláusula e o caminho em outra, junto de um verbo de edição.
  A isenção de `_ADD` é por cláusula, e a frase "criar X e os dois testes novos: A e B" é o jeito
  normal de escrever. Junto com o item anterior, isso dá 3 de 6 devoluções de plano neste sprint por
  falso positivo.
  **[F20] reuso (20.2) acertou:** `corte_s108` não é símbolo, é nome de arquivo. Pediu para conferir com
  `find_symbol`.
- **[falha grave] S-104 voltou ao SPEC por `plan.records_to_spec` (20:51): a cascata da S-106 de
  novo.** 2ª rodada do plano, de novo "task 3 has a test read .loompa/". A T3 já tinha trocado "sem
  .loompa" por "nada de specs/, .loompa/ … muda" (que `_NOT_USED` aceita por "nada"), mas a
  verificação final diz `git diff -- specs/ .loompa/ src/ … → vazio`: "vazio" não está na lista, a
  cláusula cita `.loompa/` e a tarefa cita teste, então dispara. A regra lê prosa: quanto mais o
  Architect se protege contra os registros, mais cita `.loompa/` e mais o portão dispara. Numa
  história cujo objetivo é "nenhum teste lê `.loompa/`", a falha é estrutural.
  **[ideia]** exigir verbo de leitura perto do caminho (`readFileSync|existsSync|lê|abre|reads`)
  em vez de qualquer menção; `git diff -- .loompa/` é conferência de que nada mudou, não leitura.
  Na mesma rodada, os critérios 2, 9 e 10 ("o arquivo X não existe mais", "o diff em specs/ e
  .loompa/ é vazio", "o diff em src/… é vazio") foram acusados de "traced to the review, but the story
  changes product code". A cerca da S-104 inclui `src/metricas.js` só para a quebra temporária de
  prova (revertida), então `touches_no_code` diz não. **[ideia]** um critério do tipo "X fica
  intacto / o diff é vazio / o arquivo não existe" é de revisão por natureza; um teste para ele é
  justamente o teste-de-texto que o sprint quer cortar.
  20:58: no spec reescrito, a checagem de bibliotecas disparou de novo (o retorno ao spec zera a
  rodada), agora com `nova` **e `alguma`** ("dependência alguma"). Os dois portões falsos se somam:
  plano → spec → portão falso de novo → spec de novo.
  21:07: S-104 em DEV, 44 min depois do início (spec ×3, plano ×3). O plano passou limpo **porque
  agora escreve `.loompa` sem a barra** (`_FACTORY_PATH` exige `.loompa/`), não porque mudou de
  ideia. O portão foi driblado pela grafia, e esse é o pior desfecho: ensina o modelo a contornar.
  O spec final carrega mais lixo do portão ("as citações 'nova' e 'alguma' do spec anterior são
  descartadas", 2×).
  **[produto]** O plano aprovado da S-104 cria `tests/s104_suite_sem_loompa.test.js` com (a) mais
  uma varredura de texto dos testes e (b) uma cópia da árvore inteira para rodar o inventário dentro
  dela, com guarda de recursão. É o mesmo padrão que a ADR-0043 §6 chamou de inchaço da suíte (teste
  que roda a suíte numa cópia). A rota bugfix exige reprodutor, e a S-104 está classificada como
  `bugfix`, então o reprodutor vira teste permanente. Numa história de enxugamento, o resultado
  líquido pode ser mais teste de texto, não menos.
- **[falha] Aviso de reuso que sobrou do plano virou tarefa impossível do Worker e pergunta ao
  fundador** (S-103, 21:08, "Corrigir o plano ou seguir em frente"). O plan_check da 2ª rodada
  acusou que o Architect pôs `it` (o import do node:test) na seção "Reuso". O plano foi aprovado
  assim mesmo, porque as rodadas acabaram, mas o aviso chegou ao Worker como "ajuste pedido antes
  de tudo". O Worker achou os símbolos certos (`scriptDeRegistro`, `criarAmbiente`) com `find_symbol`,
  mas não pode editar `plan.md` (fora da cerca, e registro da fábrica) → bloqueio. O T1 estava
  verde (922 testes). Respondi opt3 (seguir). **[ideia]** problemas do plan_check que sobram depois das
  rodadas vão para `review_notes`/Kaizen, nunca para a fila do Worker. E aviso de reuso é dica, não
  obrigação.
  **Repetiu na SB-001 às 22:02** ("Corrigir entrada de Reuso no plano"), também respondida opt3.
  **Caminho no código:** `graph.py:873-879`. Quando o 2º plano ainda tem problemas, eles vão para
  `state.failure_history` como "Plan checks still failing: …", e o Worker lê isso como a última falha
  da história, que ele precisa resolver. O comentário diz que a intenção é evitar que o fundador ouça
  falar de caminhos; o efeito foi o contrário: 2 perguntas ao fundador neste sprint. O filtro já tira
  "not in the repository" (lição S-061); falta tirar `reuse:` (e qualquer coisa que só se conserta
  editando o plano).
- **[falha/texto] O título da história no inbox foi mutilado pela auditoria executiva:** "[Bug
  colateral] pré-cache de um arquivo do projeto e bump do um valor do código para não servir
  index.html antigo". A troca de caminho/nome por "um arquivo do projeto"/"um valor do código" deixou
  "bump do um valor", e o `index.html` sobreviveu. Título de história ao fundador deveria vir já em
  linguagem de produto desde o cartão ("O jogo instalado não abre offline").
- **[F20][falha] Regra de cópias (20.3) pede o impossível nesta base.** S-103 T1 (21:15): DoD
  incompleto com 4 cópias: trechos de `s068_spec_datas_d7.test.js` e `casca_body_scripts.test.js`, e
  `fetchFake` "já definido em 5 outros arquivos: importe o compartilhado". Não há módulo
  compartilhado de testes (é exatamente o cartão SF-002, que ficou fora do sprint), importar um
  `.test.js` re-registra os testes dele no node:test, e criar `tests/apoio/` está fora da cerca. É a
  mesma parede da S-079. Além disso, `s068_spec_datas_d7.test.js` está sendo **apagado pela S-104
  neste mesmo sprint**, e "chame o código dele" aponta para um arquivo condenado.
  **[ideia]** (a) a regra só exige "importe" quando existe de fato um módulo importável (não
  `.test.js`); senão vira aviso para o Kaizen, não DoD; (b) o PO deveria pôr SF-002 (módulo de apoio)
  **antes** das histórias de enxugamento: a ordem do sprint fez cada história de teste esbarrar na
  falta dele.
- **[risco] Duas histórias do sprint mexem no mesmo helper ao mesmo tempo.** SB-001 cria
  `tests/helpers/pre_cache.js` extraindo `extrairArquivosDePreCache` de
  `tests/sw_modo_exibicao_cache.test.js` (e a regra de cópias, às 21:15, já pede para "mover" de
  lá). A T6 da S-103 **apaga** essa mesma função desse mesmo arquivo. Nenhum portão de plano
  cruza as cercas das histórias de um sprint. **[ideia]** na proposta do sprint (ou no plan_check)
  acusar sobreposição de `allowed_paths` entre histórias do mesmo sprint e ordená-las
  (`depends_on`) em vez de deixar o conflito para o merge.
- **[gargalo] 21:24-21:54: meia hora com só duas tarefas fechadas** (SB-001 T1 em 35 min, S-103
  T1 em 29 min). Não é sono do Mac (na tomada, eventos contínuos); é volume de trabalho.
- **[falha grave] Os planos que saíram dos portões são maiores e piores que o pedido.** Listas de
  tarefas às 21:55:
  - **SB-001 (correção de 2 linhas no `sw.js`): 6 tarefas.** A T2 "Criar tests/helpers/pre_cache.js…"
    **repete a T1, que já criou esse arquivo** (veio do pre-flight). A T6 cria `loompa.run.yaml`
    (contrato de execução, ADR-0048), escopo que nada tem com o bug. A correção de verdade é a T4
    mais a T5.
  - **S-103 (trocar testes de texto por comportamento): 9 tarefas, 5 arquivos de teste novos + 1
    script `ferramentas/s103_sondas.mjs`** ("rodado uma vez", que fica no produto). A **T8 cria
    `tests/s103_escopo.test.js`, que testa o CA13 ("package.json sem dependências, nada em src/
    mudou") via `child_process`/git.** É consequência direta do falso positivo do plan_check
    ("criterion 13 is traced to the review… plan a test for it"): o portão obrigou a escrever um
    teste de escopo/texto, dentro da história cuja meta é remover esse tipo de teste.
  Somando ao que foi visto na S-104, o sprint de enxugamento está **aumentando** a suíte. **[ideia]**
  (a) o pre-flight não deveria acrescentar tarefa que repete outra (comparar o caminho criado com
  o das tarefas existentes); (b) critérios de escopo/diff são sempre de revisão (ver acima); (c)
  numa história com marcador `debt` de enxugamento, o plan_check deveria medir o saldo de arquivos
  e linhas de teste e recusar plano com saldo positivo.
- **[falha] Rota bugfix + "reprodutor que falha hoje" numa história de enxugamento** (S-104,
  21:58, "Decidir destino do teste novo sem leitor"). O Worker escreveu 316 linhas de teste
  (varredura + cópia da árvore) e descobriu que nenhum teste lê `.loompa/` hoje, então o reprodutor
  passa por construção. Recomendou manter como guarda. Respondi só com texto livre: descartar o
  arquivo novo (a prova já existe em `tests/suite_sem_registros.test.js`) e fazer o que falta (o
  `s068_spec_datas_d7.test.js` ainda lê `specs/S-068/spec.md`; critérios 2 e 5).
  Causas: (a) o classificador marcou a S-104 como `bugfix`, e enxugar a suíte não é bug; (b) o
  inventário que gerou o cartão (S-102) ficou velho: a S-108 e outras já tinham tirado os leitores;
  (c) a recomendação do próprio time (opt1) era manter 316 linhas que não conseguem falhar. Ninguém
  pesa o custo de manter um teste.
  **[ideia]** a rota bugfix deveria aceitar "o defeito não existe mais" como resultado (fechar com
  nota e o trecho restante), sem exigir reprodutor nem perguntar ao fundador.
- **[F20] "Teste apagado" (20.6) disparou na remoção pedida** (S-104 T5, 22:09): o
  `s068_spec_datas_d7.test.js` foi apagado por exigência do critério 2. A regra aceita "diga por quê",
  então é atrito pequeno, mas previsível: quando o critério da história manda remover o arquivo, o
  aviso não deveria nem nascer (cruzar com os critérios/tarefas que dizem "remover X").
- **[ok, tarde] Proporção de testes (ADR-0030) pegou o inchaço da SB-001 só na última tarefa**
  (22:59): "this story adds 451 lines of tests for 3 lines of product (over 6x). Cut the tests…".
  Confirma o diagnóstico acima, mas depois de 2h de DEV escrevendo esses testes: agora o Worker vai
  cortar o que acabou de escrever. **[ideia]** uma estimativa da mesma proporção no plan_check
  (arquivos de teste novos vs. caminhos de produto na cerca) evitaria escrever para depois apagar.
- **SB-001 entregue às 23:16** (CONCERNS, 924 testes verdes, US$ 0,21, 53 min da entrada ao DEV +
  1h27 de DEV). Diff: **4 linhas de produto** (`sw.js`: v1→v2 e dois módulos no pré-cache, certo)
  contra **391 linhas de teste** em 9 arquivos, mesmo depois do corte pedido pela regra de proporção.
  - **[falha] `package-lock.json` com `"name": "SB-001"` entrou no envio**, pelo commit
    `chore(sb-001): finalize story` da fábrica. Alguém rodou `npm install` na worktree (o
    `loompa.run.yaml` que a própria história criou manda `install: npm install`; provável smoke ou
    preparo do botão Testar), e o commit de fechamento varreu o arquivo gerado. Nem a higiene
    (`stray_data`) nem o Inspector acusaram. **[ideia]** o commit de fechamento só leva arquivos
    que o Worker escreveu; artefatos de instalação (`package-lock.json`, `node_modules`, `.venv`,
    `uv.lock` quando o projeto não tinha) entram na lista de resíduos da higiene.
  - **[falha] A entrega diz ao fundador que "a fábrica ganhou a configuração para subir o site"**,
    o que é o `loompa.run.yaml`, escopo que ninguém pediu num bug de cache.
  - Pedi ajuste (só remover o `package-lock.json`), para testar o ciclo "Pedir ajustes".
  - **[ok] O ciclo "Pedir ajustes" funcionou:** 23:17 pedido → 23:33 nova entrega sem o
    `package-lock.json`, PASS, nada além do pedido mudou. Foram 16 min. Aprovada às 23:34.
  - Captura: a mesma tela de sempre, com o botão "Recomeçar" sem estilo. Para um bug de offline,
    a captura não prova nada; o critério seria abrir com a rede cortada.
- **S-104 entregue às 23:29 (PASS) e aprovada.** Diff final: `s068_spec_datas_d7.test.js` −283
  linhas, `corte_s108.test.js` +12/−5, **saldo de −276 linhas**, US$ 0,25. O resultado bom saiu
  **só por causa da resposta do fundador às 21:58**. O plano aprovado pelos portões teria deixado
  +316 linhas (o reprodutor que não falha). Lição: neste sprint, o portão de código e o pre-flight
  empurraram para mais teste, e quem cortou foi a leitura humana. O texto da entrega tem um
  erro do modelo ("da méssuite").
- **S-103 entregue às 00:18 (PASS, 1.045 testes; a main tem 918).** Diff: testes **+754/−42**,
  + `ferramentas/s103_sondas.mjs` (165 linhas, "rodado uma vez") + **`package-lock.json` de novo**
  (commit `chore(s-103): finalize story`). O defeito do fechamento está confirmado: 2 de 2 histórias
  deste sprint que rodaram depois de criado o `loompa.run.yaml`.
  - **[falha grave] `tests/s103_escopo.test.js` (134 linhas) roda `git status --porcelain` em
    `src/`, `index.html` e `sw.js` e reprova se houver mudança pendente.** Como teste permanente,
    ele **quebra o `run_tests` de toda história futura que edita `src/`** antes do commit. Nasceu do
    falso positivo do plan_check sobre o critério 13 (ver acima). Nenhum portão (higiene, Inspector,
    proporção) o pegou.
  - Pedi ajuste: tirar os três arquivos (lockfile, script de sonda, teste de escopo). Os testes de
    comportamento novos ficam.
  - A meta "trocar teste de texto por comportamento" virou, na prática, "acrescentar teste de
    comportamento": só 42 linhas de texto saíram. O plano só removia asserções pontuais.
- **[ambiente] Mac dormiu na bateria** (desde 00:23, ciclos de ~16 min de sono profundo e 2 s
  acordado; às 02:18 continuava, 41% de bateria; notificação enviada ao Gustavo às 01:10) (00:23-00:39,
  `engine.slept 15.1 min`, duas chamadas perdidas com `ReadError`). O motor roda sob
  `caffeinate -s`, e **`-s` só segura o sono quando está na tomada**. Às 00:39 o Mac já estava
  "drawing from Battery Power". Isso é **de propósito** (`engine/awake.py`: "on battery the Mac
  still sleeps, as the founder expects", com o aviso `BATTERY_WARNING`). Não é defeito; só fica
  registrado que 15 min do sprint foram sono, e que o relatório deveria descontá-los.
- **[dúvida] O Architect procurou os arquivos a remover da S-103 e não achou** (00:22,
  `search "s103_escopo|s103_sondas|package-lock"` → vazio). Parece estar olhando o checkout
  principal, não a worktree da entrega. Se concluir que "não existem", o ajuste vira nada.
  **Resolvido:** mesmo assim ele emendou o plano (T10 com os três arquivos) e o Worker os removeu.
  Às 04:46 (de volta à tomada) os três estavam apagados na worktree.
- **[ok] O pedido de ajuste do fundador reescreveu o critério 13** no spec ("se confere na revisão
  do diff, não por teste permanente; o envio não contém package-lock.json, … s103_escopo"), e a nota
  diz "a test that pins a withdrawn criterion must go". O pedido virou regra rastreável.
- **[falha] Inspector não determinístico: FAIL na reinspeção de um diff que já tinha passado.**
  00:18: CONCERNS → PASS (o mesmo código). 04:58, depois de **só apagar três arquivos**: FAIL com
  `[acceptance]`: "IDS_DO_CRITERIO lista só 'tela-lcd', 'avisos' e 'btn-recomecar' e nenhum teste
  verifica 'retorno-acoes'". O achado é verdadeiro, mas já valia às 00:18, e lá passou. Veio também
  `TEST-2 (low): 620 lines of tests for 0 lines of product change (over 5x)`, que é a proporção
  enfim aplicada a uma história só de testes. Efeito: a história que o fundador já tinha avaliado
  volta ao DEV por algo que a primeira leitura deixou passar. **[ideia]** na reinspeção depois de
  um pedido do fundador, o juízo de critério ganha peso só no que o diff desde a última inspeção
  tocou; o resto, se mudou de veredito, vai como nota e não como FAIL. Ou a leitura do critério tem
  de ser estável (temperatura 0 e o mesmo prompt).
- **[gargalo] Uma chamada do Inspector levou 18,5 min e gerou 49.932 tokens** (S-103, 05:07-05:25,
  `mimo-v2.6-pro` tier1, US$ 0,046, `finish_reason: stop`). Na 2ª tentativa a story subiu para o tier1
  (`story.retry`), e o Inspector pensou 50k tokens para julgar um diff só de testes. O resultado foi FAIL
  outra vez. É a maior chamada do sprint, em tempo e em dinheiro. **[ideia]** teto de saída do
  Inspector proporcional ao diff (`models.output_scale` existe para a complexidade) e esforço de
  raciocínio baixo no julgamento de critérios. Ver [[loompa-reasoning-effort-findings]].
- **[falha] O critério do spec cita um elemento que não existe mais, e o Inspector reprova assim
  mesmo.** O CA10 da S-103 dá como exemplo o id `retorno-acoes`, que a S-057 tirou da página e do
  código. Na 1ª correção (05:00) o Worker descobriu isso e escreveu um teste afirmando que o id
  **não** existe, com comentário citando a S-057. O Inspector (tier1, 50k tokens) repetiu o mesmo
  achado palavra por palavra ("nenhum teste verifica 'retorno-acoes'"). O spec foi escrito sem ler a
  página atual, e nem o portão do spec nem o PO conferiram que os ids citados existem. O texto do
  `[acceptance]` é idêntico nas duas rodadas: pode ser o veredito anterior reaproveitado, ou o
  Inspector não lendo o teste novo. **[ideia]** (a) o portão do spec confere, no repositório, ids,
  caminhos e símbolos citados nos critérios (como o reuso faz no plano); (b) quando o Worker mostra
  que o critério pede algo que não existe, o caminho é emendar o critério, não outra volta de DEV.
  Na 3ª inspeção (05:54, de novo tier1, ~11 min) saiu CONCERNS, sem mudança relevante no teste.
- **S-103 aprovada às 05:56** (13 commits). Diff final: só testes, **+603/−42** em 6 arquivos, sem
  lockfile, sonda nem teste de escopo. O pedido de ajuste custou: 00:18 pedido → 05:54 nova entrega.
  Descontado o sono do Mac (~4h20), foram ~1h15, das quais ~40 min em duas chamadas do Inspector no
  tier1 e uma volta de DEV por causa do `retorno-acoes`.
- **S-105**: plano enxuto, de 4 tarefas (linha de base → consolidar → remoções → fechar), aprovado de
  primeira (`plan.checked` sem problemas). Mas a **T1 é "registrar a linha de base e o inventário
  (relatório da história, nenhum arquivo do repositório)"**, e o DoD respondeu às 06:02 "no code
  change was made for this task". O plano autorizou uma tarefa só de leitura que o DoD não aceita.
  **[ideia]** o plan_check deveria recusar tarefa sem arquivo, ou o DoD deveria aceitar tarefa
  marcada como relatório (o resultado vai para as notas da história).
  **Consequência às 06:57 (pergunta "Escolha como obter a lista de casos repetidos"):** o
  inventário da T1 **se perdeu**. Ele existia só na conversa da T1, e a T3 não tem como lê-lo
  ("não está em nenhum arquivo do projeto"). Sem ele, o Worker estava "redivinhando" os cortes, e
  dois deles (c, d) batiam com as regras da própria tarefa (alvo em `casca.test.js`, que exporta
  helpers e é proibido; ou alvo no único portador de 6 critérios da S-079). A recomendação do time
  era "**você** (fundador) entrega a lista", algo que o fundador não tem. Respondi em texto livre: não
  aplicar (c) e (d), manter os cortes verdes e fechar.
  **[ideia]** tarefa de inventário/relatório precisa de um lugar que dure entre tarefas: as notas da
  história (`state.extra` ou um anexo em `.loompa/specs/<id>/`), que o Worker escreve com uma
  ferramenta e as tarefas seguintes recebem no prompt. Hoje o que uma tarefa descobre e não vira
  arquivo morre com ela.
- **S-105 entregue às 07:54 (CONCERNS, 1.041 testes).** Diff: testes **+32/−57 (saldo −25)** em 2
  arquivos + **`package-lock.json` pela 3ª vez** (`chore(s-105): finalize story`). São 3 de 3
  histórias desde o `loompa.run.yaml`: o defeito é sistemático, e o fundador precisaria pedir ajuste
  em toda entrega. Pedi o ajuste de novo.
  **Caminho confirmado no código:** o Inspector abre o produto web pelo contrato
  (`inspector.py:293`, "none, or a broken one, fails", ADR-0048), e por isso a SB-001 teve de criar o
  `loompa.run.yaml`. O `_run_contract` chama `run_contract.install` (`npm install`) **dentro da
  worktree**, o npm grava `package-lock.json` com o nome da pasta, e o commit
  `chore(...): finalize story` leva tudo o que está sujo. **[ideia]** rodar a instalação numa cópia, ou
  apagar depois o que ela criou e não estava no git, ou pôr no `.gitignore` local da worktree
  (`.git/info/exclude`) os artefatos de instalação gerados pelo contrato.
- **[gargalo/falha] SB-001 (bug simples) passou pelo pre-flight. Não devia.** Pergunta do Gustavo
  às 20:46. Cadeia, pelos eventos:
  1. 20:23 intake: o classificador (modelo, `master.py:238`) marcou `kind=bugfix, SIMPLE, yolo`, mas
     com `markers: ["infra"]`. "Infra" no prompt é "deployment, CI/CD, build tools, server
     environment"; o `sw.js` é código do cliente, e o modelo leu "cache/PWA" como infra. Com o marcador, a
     rota já nasceu com `preflight`.
  2. 20:30-20:33: o Architect fez o plano curto (SIMPLE é lean), e o `node_plan` jogou-o fora
     (`plan.not_simple: "o plano toca schema, migração ou contrato"`) só por causa do marcador, e
     replanejou por inteiro (~5 min). O motivo escrito ao fundador é falso: não há schema, migração
     nem contrato.
  3. 20:38: `9 paths in the fence (over 8)` também promoveria a COMPLEX; a cerca inchou com
     `loompa.run.yaml` e seis `./src/*.js` que a história só lê (grafo de imports).
  4. 20:46: pre-flight (mais uma chamada do Architect) antes do DEV.
  Custo: ~10-15 min e 3 chamadas a mais numa correção de duas linhas no `sw.js`. **[ideia]** (a) o
  marcador `infra` do modelo só vale se `risk.touches_infra(paths)` concordar depois do plano, porque o
  código já tem a regra por caminho, que aqui diria "não"; (b) a cerca deveria separar "lê" de
  "escreve", e só o que escreve conta para os 8 caminhos; (c) a mensagem do `plan.not_simple` deveria
  dizer o motivo real (marcador infra), não um texto fixo.
- **[produto] O plano da SB-001 cria mais um teste de texto** (CA9 varre todos os `tests/*.test.js`
  procurando linhas com 'tama-retro-v1' sem 'v0'/'antig…'), no mesmo sprint cuja meta é a suíte parar
  de sustentar regra com texto parado (S-103/S-104/S-105). Nem a barra de qualidade (20.1) nem a
  revisão de plano ligam a meta do sprint ao plano de cada história.

## 3. Fechamento e balanço

**Sprint S-017 encerrado em 14/10 às 08:12: 4/4.** Relatório às 08:13.

| | |
|---|---|
| Duração | 11h48 de relógio (20:23 → 08:12), das quais **4h06 de Mac dormindo na bateria** (17 `engine.slept`): ~7h40 de trabalho |
| Custo | **US$ 1,08** em 947 chamadas (SB-001 0,21 · S-104 0,25 · S-103 0,45 · S-105 ~0,17) |
| Produto | `sw.js` **+3/−1** (o bug do offline, certo) + `loompa.run.yaml` |
| Testes | **+1015/−421 (saldo +594)**, 7 arquivos novos, 1 apagado; suíte de **918 → 1041** testes |
| Bloqueios | 4 perguntas: 2 sobre aviso de reuso do plano (defeito), 1 sobre o reprodutor inútil (S-104), 1 sobre o inventário perdido (S-105) |
| Pedidos de ajuste | 3 (SB-001, S-103, S-105), **todos para tirar o `package-lock.json`** (e mais 2 arquivos na S-103) |
| DoD incompletos | 24, a maioria o aviso de "assertions removed" repetido a cada tarefa |
| Entrada → DEV | 26 min (SB-001), 30 min (S-103), 44 min (S-104) |

**O relatório da fábrica:**
- **[falha] Diz que a meta foi atingida** ("a suíte de testes deixando de sustentar regra de fábrica
  com texto parado"), mas a suíte cresceu 123 testes e +594 linhas. Saíram de fato 1 arquivo de
  texto (s068) e algumas asserções. O relatório não confere a meta contra o diff.
- **[falha] "A que mais demorou foi S-105, com 11h48"**: é a duração do sprint inteiro. A S-105 ficou
  ~7h esperando a S-103 (dependência) e o sono do Mac, e trabalhou ~1h15. O tempo por história
  deveria descontar a espera por dependência e o sono (que o motor registra em `engine.slept`).
- "As histórias esperaram 5 minutos pelas suas respostas": verdade (respondi rápido). O número
  contrasta com as 4h57 do SP-016, quando o fundador era humano.
- **[F20] Kaizen em lote sem nada a julgar no fechamento** (nenhum `kaizen.batch_judged`, porque a
  fila estava vazia: o último `kaizen.queued` foi às 20:08, antes do julgamento do SP-016). Os três
  achados do Inspector foram descartados como "fala de um teste desta história". Os defeitos do processo
  (lockfile 3×, portões falsos) não viraram nenhum cartão: quem os registrou foi só este documento.
  A faixa de autodiagnóstico da fábrica (Fase 8) não os vê.

### O que a Fase 20 mostrou ao vivo

| Item | Resultado |
|---|---|
| 20.11-14 Kaizen em lote | **funcionou** (6 achados → 1 cartão coerente, 4 min) |
| 20.2 reuso nomeado no plano | acerta o diagnóstico, mas o aviso que sobra vira **pergunta ao fundador** (2×) |
| 20.3 cópias medidas | dispara onde não há módulo importável (pede o impossível) e **brigou com a 20.6** (3×) |
| 20.8 regras do spec | **falso positivo grave**: "dependência nova/alguma" lida como biblioteca (3 rodadas) e contamina o spec |
| 20.6 testes enfraquecidos | conta por arquivo e por linha; dispara em extração para helper, em substituição em outro arquivo e na remoção pedida; repete a cada tarefa |
| Proporção de testes (ADR-0030) | certa, mas só no fim do DEV |

### Conferência posterior: tier por tarefa (ADR-0053), 14/10

- **Todas as 54 tarefas do Worker rodaram no tier2** (o padrão do Worker). Nenhuma escalou por
  tentativa: nenhuma chegou à 3ª.
- **O pre-flight apaga a complexidade das tarefas.** `architect.py:844` reescreve o `tasks.md` com
  `t.text`, que vem sem a marca `[SIMPLE|STANDARD|COMPLEX]`, e as tarefas extras do pre-flight
  também chegam sem marca. SB-001 e S-103 perderam todas as marcas, e tudo virou STANDARD. Correção:
  reescrever com a marca de cada `TaskItem` e pedir a complexidade nas tarefas extras.
- A única tarefa COMPLEX (S-104 T4) foi retirada pela resposta do fundador, então a subida de tier
  por complexidade nunca foi exercida. `worker.simple_effort` está desligado e
  `effort_ab_low_share` está em 0, então o esforço baixo também não foi exercido.
- **Por história funcionou:** a S-103, promovida a COMPLEX por ter 7 tarefas, teve a revisão do
  Inspector e o aceite do PO no tier1 (6 chamadas). O custo veio junto: 442 a 1.114 s e de 20 a 50 mil
  tokens de saída por chamada do Inspector.
- O caderno de lições (20.15-20.16) segue vazio (0 lições, nenhum `lesson.*`) depois do julgamento
  em lote do SP-016. A 20.14 chegou ao hub: há 1 `flow.observed_by_agent` em `factory_health.db`.

### O padrão do sprint

A meta era **enxugar** a suíte, e a fábrica a **aumentou**: SB-001 +391 linhas de teste para 4 de
produto; S-103 +754/−42 mais um script avulso; só a S-104 ficou negativa (−276), e só porque o
fundador mandou descartar o teste de 316 linhas que o plano aprovado previa. As causas se somam:
(1) portões de código que leem prosa e exigem "um teste para cada critério", inclusive para
critérios de diff/escopo; (2) a rota bugfix exige reprodutor permanente mesmo em história de
limpeza; (3) o pre-flight acrescenta tarefas sem conferir as que já existem; (4) nenhum portão olha o
**saldo** de teste contra a meta do sprint.

### Prioridade sugerida de correção (do mais barato com mais efeito)

1. `spec_rules._CITED`: crases/forma de pacote, ignorar "sem"/adjetivos. Uma linha de regex
   evita 3 rodadas por história em pt-BR.
2. `graph.py:877`: não mandar ao Worker problemas do plano que só se corrigem no plano (`reuse:`).
   Eliminaria 2 das 3 perguntas do fundador.
3. Commit de fechamento sem artefatos de instalação (`package-lock.json` em 3 de 3 entregas;
   vem do `npm install` do Inspector na worktree) + higiene acusando-os.
4. `plan_check`: critério de diff/escopo ("intacto", "vazio", "não existe") é de revisão; `.loompa`
   só conta perto de verbo de leitura; arquivo criado por tarefa anterior não é "missing"; `:`
   não separa o "criar" dos caminhos.
5. `hygiene.weakened_tests`: saldo do diff inteiro, texto movido conta como substituído, aviso
   explicado não volta.
6. Marcador `infra` do classificador só com `touches_infra` concordando; cerca separando lê/escreve.
7. Pre-flight sem tarefas duplicadas; plan_check estimando a proporção de testes antes do DEV.
8. Sprint: acusar sobreposição de `allowed_paths` entre histórias e pôr dependência estrutural
   (SF-002) antes das histórias que precisam dela.
9. Smoke com cenários (estado/relógio) para telas transitórias; achado "não verificável" ≠ cartão.
10. Sprints `SP-` onde já há histórias `S-`.
11. Notas que duram entre tarefas (o inventário da T1 da S-105 se perdeu); DoD aceita tarefa de
    relatório.
12. Inspector: teto de saída e esforço baixo no juízo de critérios (50k tokens/18 min numa chamada);
    veredito estável entre reinspeções; portão do spec conferindo ids/caminhos citados nos critérios.
13. Relatório do sprint: conferir a meta contra o diff; tempo por história sem espera de dependência
    nem sono.

### O que funcionou

- Kaizen em lote no fechamento do SP-016 (1 cartão certo de 6 achados).
- O ciclo "Pedir ajustes" (3×): cada pedido fez exatamente o que foi pedido, sem efeito colateral,
  e na S-103 o pedido ainda reescreveu o critério 13 no spec.
- Regra de proporção (ADR-0030) e DoD que confere se a tarefa fez o que dizia (S-105 T3).
- Dependência dentro do sprint: a S-105 esperou a S-103 e planejou sobre a entrega dela.
- O plano da S-105 passou de primeira e foi o único com cara de enxugamento.
- O plan_check barrou certo as cópias de registro em `specs/` na raiz do produto.

### Lição principal

Neste sprint os portões de código da Fase 20 e o pre-flight **empurraram para mais teste e mais
cerimônia**, e o que segurou o resultado foram 7 intervenções do fundador (2 "siga", 1 "descarte o
teste", 1 "não corte o que é arriscado", 3 "tire o lockfile"). Sem elas, o sprint de enxugamento
teria deixado ~+1.200 linhas de teste, um teste que quebra toda história futura que edita `src/`, e
um lockfile falso em cada entrega. Os portões que leem prosa (spec_rules, plan_check de registros e
de critério de revisão, weakened_tests por arquivo) precisam de outra rodada de calibração com estes
textos reais antes do próximo sprint.

## 4. Correções feitas (14/10)

As 13 correções da lista e os defeitos menores foram construídos no `dev`, um commit por grupo, com
os textos reais deste sprint como casos de teste. A decisão está registrada na ADR-0058.

| Item | Commit |
|---|---|
| 1. `spec_rules`: adjetivos não são biblioteca; rodada própria do portão; ids e caminhos citados que não existem mais | `1fed6a7` |
| 2. Problemas que sobram do plano não vão para o Worker | `1fed6a7` |
| 3. `package-lock.json` da instalação fora da entrega (contrato, higiene, Deployer) | `1f491a2`, `13b8ed0` |
| 4. `plan_check`: `.loompa` só como leitura, arquivo criado antes, ":" e critério de diff | `6d6a40c` |
| 5. Testes enfraquecidos pelo saldo da história; cópias sem módulo são aviso; aviso não se repete | `44e4645` |
| 6. Marcador `infra` só com o código concordando; motivo real no `plan.not_simple`; cerca sem arquivos só lidos (prompt) | `6d6a40c` |
| 7. Pre-flight mantém a complexidade, não repete tarefa nem cria 2º arquivo de teste; um arquivo de teste por história | `6d6a40c` |
| 8. Histórias do sprint que escrevem o mesmo arquivo viram dependência; módulo compartilhado primeiro | `8d8bdc1`, `7fc9e0f` |
| 9. Telas aprovadas com `setup` (dados salvos e relógio); diferença que ninguém conferiu não vira cartão | `c4f69b3` |
| 10. `SP-` para sprints onde há histórias `S-` | `19bccdb` |
| 11. Resumo do `done` dura entre tarefas; tarefa de relatório aceita | `528c6b0` |
| 12. Inspector com esforço baixo e veredito mantido depois do pedido do fundador | `7712261` |
| 13. Relatório: tempo próprio da história, linhas mudadas, nunca "meta atingida" | `acd5580` |
| Título mutilado no inbox | `cec7b0f` |
| Briefing duplicado na reunião | `6c4bb43` |
| Proposta do PO com rascunho vazio | `45ed9c8` |
| Aceite pedido de novo depois da reintegração | `b599d3c` |
| `inbox reply` sem aviso durante a mescla | `376894a` |
| Bug que já não existe; limpeza não é bugfix; cache não é infra | `aa66075` |
| Pedido de captura do fundador virando tarefa do Worker | `f49019f` |
| Achado reescrito julgado 4 vezes | `c4f69b3`, `13b8ed0` |

Ficaram de fora:
- a estimativa da proporção de testes antes do DEV (a regra de um arquivo cobre a maior parte);
- a separação real entre o que a cerca lê e o que escreve (só o prompt pede);
- cenários de smoke para histórias sem tela aprovada;
- o botão "Recomeçar" sem estilo, que é defeito do produto (cartão para o fundador decidir).
