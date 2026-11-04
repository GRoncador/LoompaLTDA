# Análise de custos da fábrica — causas raízes e plano (03/11/2026)

Pedido do Gustavo em 03/11: entender por que a fábrica custa caro mesmo com modelos de entrada,
chegar às causas raízes (o que gera o retrabalho, se ele foi necessário, se foi falha da fábrica) e
propor correções de **fluxo, autocorreção e procedimento que valham para qualquer fábrica**, sem
overfit nos dados da tamagotchi e sem abrir mão da OpenRouter como conta única.

Este documento é a base do plano. Em 04/11, depois do SP-039, o Gustavo aprovou o plano com os
ajustes abaixo (C12, meta revisada e C3 junto do C1). Cada item da seção 5 tem uma linha **Status**
com o que já está feito e o commit.

**Revisão de 04/11:** a perda de cache foi medida de novo com o prefixo exato de cada chamada
(seção 2.6). O total se mantém (~44%), mas só 30 pontos são do upstream; 9 são da nossa compactação
e 6 de cache expirado. O C1 virou um plano detalhado de cache (seção 5, C1 e C2).

---

## 0. Resposta curta

**"O maior responsável são falhas de cache e muitas retentativas nos tiers mais altos?"**
Metade disso se confirma, a outra metade não.

- **Cache: sim.** É o maior mecanismo isolado. Depois das correções de 27/10, **~44% do gasto é
  excesso pago por cache perdido** dentro dos laços (seção 2.6):
  - **30 pontos são do upstream**, que não devolve um prefixo idêntico. A fábrica escolhe upstreams
    sem medir se eles cacheiam;
  - **9 pontos são nossos:** a compactação do histórico reescreve uma mensagem antiga quase toda
    rodada depois de passar do orçamento;
  - **6 pontos são cache expirado** (mais de 5 min entre duas chamadas).
- **Retentativas: são muitas, mas o tier não é a causa.**
  - Qualquer tentativa de uma tarefa depois da primeira soma **22% do gasto**. Isso inclui
    retomadas após pausa e reexecuções após replanejamento.
  - As tentativas logo depois de uma falha no tier 2 somam cerca de 12%.
  - A escada funciona: quando nada muda entre as tentativas, o tier 1 termina 74% das tarefas em que
    o tier 2 falhou.
  - As retentativas são a *forma* que o retrabalho toma. A *causa* é o motivo de a primeira
    tentativa não terminar.
- **O motor do custo é o retrabalho que a própria fábrica fabrica.** Só **20% do gasto é primeira
  passada que deu certo**. O resto vem de bloqueios, voltas e etapas refeitas. A maior parte nasce
  de defeitos estruturais que a fábrica produz sozinha:
  - testes que fixam listas inteiras do produto;
  - cerca do plano sem o arquivo necessário;
  - checagem de rastreabilidade que cobra nomes errados;
  - foto da tela num estado diferente do aprovado;
  - histórias grandes demais.
  Um modelo mais forte não resolve nenhum desses.
- **Um amplificador multiplica tudo:** 55% do custo do Worker são rodadas que só exploram (leem ou
  procuram). Cada rodada reenvia o contexto inteiro, que cresce. A suíte de testes da tamagotchi tem
  5,7 linhas de teste por linha de produto, e 43% das leituras são releituras do mesmo arquivo.

**É possível baixar o custo sem perder qualidade nem governança? Sim.** O custo é *chamadas
necessárias × preço por chamada*, e os dois eixos têm folga:

- preço por chamada: cache e exploração, cerca de −25 a −35%;
- chamadas necessárias: retrabalho estrutural, cerca de −25 a −35%.

Combinados, a estimativa é **−30 a −45% por entrega**. Os ganhos se sobrepõem em parte: menos
rodadas também perdem menos cache. A primeira versão dizia −40 a −55%, sem descontar a
sobreposição. É uma estimativa, a ser confirmada sprint a sprint com as métricas da seção 6. Nenhuma das correções propostas remove um portão: elas fazem os
portões dispararem menos, e sem falso positivo.

---

## 1. Base e método

- **Dados:**
  - tamagotchi-retro de 15/10 a 03/11: US$ 97, 19.950 chamadas, 88 histórias;
  - recorte "pós-correções de 27/10" (SP-032 a SP-039): US$ 21,9 e 24 entregas;
  - `contas`: só no nível de chamada, porque os traces foram apagados. Serve para validar o
    padrão de cache em outro produto e outra linguagem.
- **Junção:** cada chamada (`usage.span_id`) foi ligada ao seu laço (span `round`), à tarefa
  (span `task`: origem, desfecho, tier), à etapa (span `node`) e ao sprint. Eventos de causa usados:
  - `worker.task`, `story.blocked`, `inspector.verdict`, `worker.dod_incomplete`, `gate.outcome`,
    `plan.amended`, `spec.rejected`;
  - os 144 `blocked` que o Worker escreveu, lidos um a um nos sprints recentes.
- **Preço:** catálogo da OpenRouter por modelo. A estimativa por tokens (US$ 92) bate com o cobrado
  (US$ 97). Ler do cache custa cerca de 2% da entrada nova; por isso a entrada nova domina a conta.
- **Composição do custo:** entrada nova 58%, saída (texto e raciocínio) 35%, leitura de cache 7%.
- **Leitura de cache perdido:** em duas chamadas seguidas do mesmo laço e do mesmo modelo, tudo o
  que a anterior enviou deveria voltar do cache. O que não voltou é "perdido" e foi pago a preço
  cheio.
- **Atribuição do retrabalho:**
  - primeira passada = primeira visita de cada etapa + primeira tentativa de cada tarefa do plano
    que terminou;
  - excesso = o resto;
  - o excesso de cada história é repartido igualmente entre as famílias de causa presentes nela.
  Método simples e transparente. Os valores por família são aproximados; a ordem entre elas é
  robusta.
- **Limites:**
  - uma fábrica com traces completos;
  - a tamagotchi tem telas e pixels, o que pesa as famílias visuais;
  - as famílias genéricas foram escolhidas pelo mecanismo, não pelo produto;
  - os números da seção 5 são para medir em qualquer fábrica.

---

## 2. Eixo 1 — preço por chamada: cache

### 2.1 O que mudou ao longo do tempo

| Período | Cache perdido (% do gasto) | Tokens servidos do cache | Rota |
|---|---|---|---|
| SP-005 a SP-010 (até 06/10) | ~15% | ~90% | MiMo direto (chave Xiaomi) |
| SP-020 a SP-023 | 25–47% | ~86% | OpenRouter, upstreams variados |
| SP-034 a SP-039 | 51–78% | 61–73% | OpenRouter, Cohere dominante |

A falha de cache **piorou com o tempo**. Isso é uma regressão de roteamento, não uma propriedade
dos modelos.

### 2.2 Onde o cache se perde (pós-correções)

- **Excesso total por cache perdido nos laços: US$ 9,24 de 21,92 (42%).**
  - parcial (o upstream devolve só parte do prefixo): 25%;
  - zero (o upstream não devolve nada): 15%;
  - troca de upstream no meio do laço: 2%. O `session_id` por laço, de 02/10, funciona.
- **Primeira chamada de cada laço: 8,7% do gasto.**

Esta divisão em parcial e zero usa a medida simples da seção 1. A seção 2.6 separa a mesma perda por
causa (upstream, compactação, expiração) e corrige parte das seções 2.3 e 2.5.

### 2.3 Causa: a qualidade do cache é do upstream, e a fábrica não mede

Excesso por cache perdido, como fração do gasto em cada upstream (15/10 a 03/11), pela medida
simples. Ela inclui a perda causada pela nossa compactação, e a da Novita / MiMo Pro está inflada
pela contagem de tokens ~8× (8de4f9d). A taxa de erro por chamada, já sem isso, está na seção 2.6:

| Upstream / modelo | Cache perdido |
|---|---|
| Novita / MiMo Pro | 62% |
| Cohere / MiMo Flash | 63% |
| GMICloud / MiMo Pro | 46% |
| DeepInfra / MiMo Pro | 43% |
| OpenInference / GLM | 49% |
| OpenAI / GPT-6.1 Sol | 16% |
| DeepInfra / MiMo Flash | 9,5% (o piso observado) |
| Xiaomi direto | ~2% de chamadas com perda |

- **A maior parte da perda não é causada por nós.** No mesmo código e no mesmo laço, a Xiaomi
  direta e a DeepInfra-Flash perdem ~1–2%; a Novita-Pro, 8%; a OpenInference, 24%. Se fosse só o
  nosso prefixo mudando, a perda apareceria igual em todos os upstreams. A lista de ferramentas não
  muda dentro do laço (`toolbox.spec()`). Uma parte menor é nossa, sim: a compactação (seção 2.6).
- **O roteamento padrão da OpenRouter não protegeu.** Sozinho, ele já mandava muito MiMo Flash para
  a Cohere no SP-034 e SP-035, com 24–26% de chamadas com zero cache.
- **O `sort: throughput` (01/11) piorou.** Segundo a documentação da OpenRouter, `sort` **desliga o
  roteamento padrão**, que é o que pesa o "acerto real de cache" no preço efetivo. No SP-039, 100%
  do Flash foi para a Cohere (33% de zero cache).
- **O padrão se repete na `contas`:** cache perdido é 27–68% do custo conforme o upstream (Relace,
  Parasail, Together e Io Net no topo).

**Genérico:** vale para qualquer fábrica que rode laços longos de agente pela OpenRouter.

**Específico da tamagotchi:** quais upstreams são ruins (a lista muda com o tempo) e a escolha do
`throughput` feita nesta fábrica.

### 2.4 Primeira chamada do laço

- A sessão é um UUID por laço. Dois laços seguidos da mesma história e do mesmo papel podem cair em
  upstreams diferentes.
- Quando caem no mesmo upstream, a primeira chamada aproveita 22,6% do cache; quando caem em outro,
  6,4%.
- Ganho modesto (~2–4% da conta), mas barato de obter.

### 2.5 O que não é causa

- Troca de modelo no meio do laço: ~0%.
- *Corrigido em 04/11:* este item dizia que pausas longas e compactação não eram causa (1,7%). Em
  número de falhas, as pausas são raras: 98% acontecem com menos de 60 s desde a chamada anterior.
  Em dinheiro, porém, valem 6%, porque são chamadas de contexto grande. A compactação vale 9%: a
  medida antiga só contava o momento da primeira compactação, não o corte que se repete a cada
  rodada depois dela. Ver seção 2.6.

### 2.6 Medida exata (04/11): de quem é cada parte da perda

**Método.**
- Cada chamada registra no trace a lista de mensagens que enviou (hash de cada uma). Comparando com
  a chamada anterior do mesmo laço e do mesmo modelo, sabe-se exatamente até onde o prefixo é
  idêntico.
- **Reaproveitável esperado** = tokens desse prefixo idêntico (proporção de caracteres × tokens de
  entrada).
- Uma chamada **conta** para avaliar o upstream se: o reaproveitável passa de 4 mil tokens, ela veio
  menos de 5 min depois da anterior e o upstream é o mesmo.
- Ela é **erro do upstream** se ele devolveu do cache menos da metade do reaproveitável.
- 16.191 chamadas válidas da tamagotchi (01/10 a 03/11).

**Divisão da perda dentro dos laços, pós-27/10 (US$ 27,20 de gasto na OpenRouter):**

| Origem | US$ | % do gasto | De quem é |
|---|---|---|---|
| Upstream não devolveu um prefixo idêntico | 8,07 | **30%** | do upstream |
| Prefixo reescrito pela compactação | 2,35 | **9%** | nosso |
| Mais de 5 min entre chamadas (cache expirado) | 1,67 | **6%** | testes longos, Mac dormindo, esperas |
| Primeira chamada de cada laço (fora da soma) | — | 8,7% | nosso (sessão por laço) |

**Taxa de erro por chamada, por modelo e upstream (01/10 a 03/11, 30 chamadas ou mais):**

| Modelo | Upstream | Chamadas | Erro | Zero cache |
|---|---|---|---|---|
| GLM 5.3 Flash | OpenInference | 1.043 | 34% | 11% |
| GLM 5.3 Flash | Reka | 197 | 26% | 26% |
| MiMo Flash | **Cohere** | 1.981 | **22%** | 21% |
| MiMo Flash | Makora | 232 | 20% | 16% |
| Haiku 5.5 | Anthropic | 301 | 18% | 18% |
| Haiku 5.5 | Claude Platform on AWS | 428 | 15% | 15% |
| DeepSeek v4.1 Flash | OpenInference | 96 | 15% | 0% |
| MiMo Pro | DeepInfra | 1.199 | 11% | 8% |
| MiMo Pro | GMICloud | 394 | 9% | 7% |
| MiMo Flash | GMICloud | 429 | 7% | 5% |
| MiMo Pro | Novita | 1.073 | 7% | 3% |
| MiMo Pro | Xiaomi | 540 | 5% | 2% |
| MiMo Flash | Io Net | 673 | 5% | 5% |
| Haiku 5.5 | Google | 43 | 5% | 5% |
| MiMo Flash | Novita | 1.242 | 4% | 2% |
| MiMo Flash | Xiaomi | 995 | 3% | 2% |
| GPT-6.1 Sol | OpenAI | 1.104 | 1% | 0,5% |
| MiMo Flash | **DeepInfra** | 3.041 | **1%** | 0,3% |
| DeepSeek v4.1 Flash | Wafer, Morph, DigitalOcean, Parasail… | 47–176 cada | 0–2% | 0–2% |

- **Há upstreams ruins persistentes e oscilantes.** A Cohere / MiMo Flash erra todos os dias
  (17–39%, de 27/10 a 03/11); a DeepInfra / MiMo Flash fica em ~1% todos os dias. Os upstreams do
  MiMo Pro oscilam de 0% a 20–40% num dia. A regra de exclusão precisa, portanto, de volta
  automática.
- **O Haiku tem para onde ir.** Pela Anthropic e pela AWS, erra 15–18%; pelo Google, 5% (amostra
  pequena). Isso responde em parte ao ponto em aberto da seção 8.

**Como a nossa compactação corta o cache.**
- `prune_tool_history` não faz nada enquanto o histórico cabe no orçamento. Ao passar, compacta, mas
  o que sobra (os 6 últimos resultados, as leituras de arquivo ainda válidas e as mensagens do
  modelo) fica perto do teto.
- Na rodada seguinte passa de novo, e o resultado que saiu da janela dos 6 últimos vira resumo. O
  histórico é reescrito 7 mensagens para trás, e o cache se perde dali em diante, **quase toda
  rodada**.
- Nos 50 laços com 30 chamadas ou mais, a mediana é de 13 reescritas por laço, e 39% das chamadas
  vêm logo depois de uma. 94% das reescritas acontecem 7 ou mais mensagens para trás.
- Vimos também o prompt de sistema do PO, do PM e do Arquiteto mudar dentro do mesmo laço (cerca de
  pelo menos 64 casos desde 27/10), o que perde o cache inteiro.

**O preço de cada upstream também conta.** A OpenRouter publica, por upstream, o preço de entrada e
o de leitura de cache. Para o MiMo Flash, em 04/11:

| Upstream | Entrada (US$/M) | Leitura de cache (US$/M) | Leitura ÷ entrada |
|---|---|---|---|
| DeepInfra, Xiaomi | 0,14 | 0,0028 | 2% |
| Cohere, Makora | 0,14 | 0,003 | 2% |
| GMICloud | 0,112 | 0,0024 | 2% |
| Venice | 0,175 | 0,00375 | 2% |
| Darkbloom | **0,10** | **0,05** | **50%** |

Num laço com 95% do prompt em cache, o preço efetivo da entrada na Darkbloom é **~7× o da
DeepInfra**, embora a entrada dela seja a mais barata da lista. Ordenar upstreams por preço de
entrada escolhe justamente o pior para laços de agente.

---

## 3. Eixo 2 — chamadas necessárias: retrabalho

### 3.1 Tamanho do problema

| | 15/10 a 27/10 | Pós-correções (SP-032 a 039) |
|---|---|---|
| Primeira passada que deu certo | 23% | **20%** |
| US$ por entrega | 4,49 (SP-024 a 031) | **0,91** |
| Execuções de tarefa por entrega | 13,4 | 10,3 (o SP-018 a 023 tinha 6,0) |
| Reprovações (FAIL) por entrega | 1,4 | 0,8 |
| Devoluções do DoD por rastreabilidade | 17 | **27** |
| Ajustes do portão de lista fechada | 67 | **96** |
| Paradas por teto de custo | 17 | 0 |

- As correções de 27/10 (P2 a P6, `8d2df8d`, `e36168e`, `6836e89`, `3ada6a1`, `9a9b25d`) baixaram o
  US$ por entrega em cerca de 5×. Elas tratavam sintomas do laço de tarefa.
- As **causas que geram o laço continuam**: lista fechada e rastreabilidade **cresceram**.

### 3.2 O que separa história cara de história barata

Custo mediano por história entregue, com o sinal e sem ele:

| Sinal | Com | Sem |
|---|---|---|
| Alguma tarefa não terminou | US$ 2,47 | US$ 0,16 |
| História COMPLEX | US$ 1,15 | US$ 0,09 |
| Portão de lista fechada disparou | US$ 0,96 | US$ 0,15 |
| DoD devolveu 2 ou mais vezes | US$ 0,94 | US$ 0,09 |
| Inspector deu FAIL | US$ 0,57 | US$ 0,07 |
| Mais de 12 critérios | US$ 0,40 | US$ 0,23 |

- As 12 histórias acima de US$ 1,50 têm todas telas; 10 são COMPLEX, 9 tiveram tarefa não
  terminada e 8 dispararam o portão de lista fechada.
- **A governança em si é barata.**
  - As 10 histórias mais baratas passaram por todos os portões e custaram em média US$ 0,06.
  - Nas histórias acima de US$ 1,50, spec, plano, revisões, desenho e Inspector somam cerca de 30%;
    o DEV leva 70%.

### 3.3 Famílias de causa raiz (pós-correções)

Repartição aproximada, com o método da seção 1.

| # | Família | % do gasto | Necessário? | Falha da fábrica? | Genérica? |
|---|---|---|---|---|---|
| F1 | Testes de lista fechada fora da cerca | 13,5% | não | **sim**: a fábrica escreveu os testes e o portão só acomoda | sim |
| F6 | Rastreabilidade cobrando nomes errados | 9,8% | não | **sim**: defeito na checagem | sim |
| F2 | Cerca do plano sem um arquivo necessário | 8,7% | não | **sim**: plano incompleto e cerca sem autoatendimento | sim |
| F5 | Tarefa esgota (limite de chamadas ou laço) | 8,1% | em parte | sobretudo **sim**: exploração, arquivos grandes, contexto | sim |
| F7 | Suíte inchada (tamanho, arquivos longos) | 5,8% | não | **sim**: portões incentivam inflar e depois cortar | sim |
| F4 | Ferramenta ou ambiente quebrado na verificação | 5,2% | não | **sim** | sim |
| F3 | Foto da tela em estado diferente do aprovado | 5,2% | não | **sim**: o harness não reproduz o estado | sim, para produtos com telas |
| F10 | Ordem entre tarefas do plano | 1,1% | não | **sim** | sim |
| F8 | Lacunas de spec ou plano que pedem uma pessoa | 15,2% | **em parte** | misto | sim |
| F9 | Fundador mudou o rumo | 7,3% | **sim** | não | — |

**Soma das famílias que são falha da fábrica (F1–F7 e F10): cerca de 57% do gasto pós-correções.**

### 3.4 Cada família: mecanismo, evidência e situação

**F1 — testes de lista fechada**
- *Mecanismo:* a história acrescenta um item (um id, um botão, um módulo no pré-cache, um método do
  jogo). Um teste antigo compara a lista **inteira** (`deepEqual`) e quebra. O arquivo desse teste
  está fora da cerca, então o Worker se bloqueia ou entra em laço. O ciclo segue pelo Arquiteto,
  pelo fundador, por uma emenda do plano e por uma nova tentativa.
- *Evidência:*
  - 62 dos 144 bloqueios do Worker citam explicitamente "teste antigo" ou "fora dos caminhos";
  - nos sprints recentes, a maioria dos bloqueios é desse tipo (SF-038B 4×, SF-051, SF-052, SF-053,
    SF-054 2×, SF-046, SF-058);
  - 984 asserções `deepEqual` em 108 arquivos de teste, 422 delas contra listas literais;
  - o portão do plano ajustou 257 vezes (`registry` e `closed_set`) e **empacou 59 vezes**;
  - quando o portão dispara, a história custa 6× mais (mediana).
- *Causa raiz:*
  - a fábrica escreve testes que fixam inventários. O prompt do Worker desaconselha ("the current
    code's data pasted in as the expected value"), mas **nada verifica na escrita**;
  - o Pre-flight pede testes de caracterização que "fixam" o comportamento atual;
  - o portão `closed_set` só **acomoda**: manda o plano incluir os testes frágeis na cerca, a cada
    história, para sempre;
  - o estoque cobra juros em toda história nova.
- *Situação:* portão feito (`e36168e`). O card de dívida do produto ficou com o fundador. A SF-052
  trocou só parte das listas.

**F6 — rastreabilidade**
- *Mecanismo:* `untraced` (`worker.py:306-341`) trata **qualquer texto entre aspas** da linha
  "Critério N → arquivo" como nome de teste e exige que ele apareça literalmente no arquivo.
- *Evidência:*
  - 146 devoluções desde 15/10; 27 no período pós-correções, mais que antes;
  - casos de 29/10: "nomes" exigidos como `assert.deepEqual(erros, [])` e `), TypeError)`
    (SF-045, SB-016);
  - nomes de teste longos, em português, que diferem por um detalhe de redação (SF-038B).
- *Causa raiz:*
  - o plano dita nomes de teste em texto livre;
  - a checagem não distingue nome de trecho de código;
  - a correspondência é exata.
- *Situação:* B2 (`5ed27f8`) corrigiu *quando* a regra é cobrada, não *o que* ela cobra.

**F2 — cerca sem o arquivo**
- *Mecanismo:* o plano libera caminhos que não cobrem o trabalho. Exemplos: a SF-046 liberou só
  arquivos de teste para implementar uma tela; a SF-058 não liberou `sw.js`; a SF-038B não liberou
  `casca_jogo_boot.js`, que estava no checklist.
- *Causa raiz:*
  - o plano monta a cerca de memória, sem derivá-la do código (o achado 249 e o 23.4 do plano de
    novembro já apontam isso);
  - a cerca é uma parede: ampliá-la exige o Arquiteto e, muitas vezes, o fundador.
- *Situação:* aberta (Fase 23.4).

**F5 — tarefa esgota**
- *Mecanismo:* rodadas de exploração reenviam o contexto inteiro. Arquivos grandes são paginados
  (66% das leituras usam janela, 43% são releitura do mesmo arquivo no mesmo laço). A poda remove o
  que foi lido, o modelo relê, e o detector de laço para a tarefa.
- *Evidência:*
  - 55% do custo do Worker são rodadas só de exploração;
  - 1,45 ferramenta por rodada, embora o limite seja 20;
  - `find_symbol` foi usado 246 vezes, contra 10.943 `read_file`;
  - os arquivos mais relidos são os maiores (`casca.js`, `escolha_inicio.test.js`,
    `casca.test.js` com 4.619 linhas).
- *Situação:*
  - teto de contexto (21.1), continuação no limite (P2) e pausa sem recomeço (B4) estão feitos;
  - a exploração cara e os arquivos gigantes continuam.

**F7 — suíte inchada**
- *Mecanismo:* a suíte da tamagotchi tem 52.321 linhas de teste para 9.148 de produto, em 148
  arquivos. Várias regras empurram para escrever mais testes: um arquivo de teste por história,
  rastreabilidade por nome, RED_FIRST e caracterização. Depois o DoD "Test size" (mais de 6×)
  manda cortar, e o portão `long_test_file` manda mudar de arquivo. O resultado é uma passada extra.
- *Causa raiz:* um orçamento de teste que só é cobrado **no fim**, nunca no plano.

**F3 — estado da foto**
- *Mecanismo:* a tela aprovada mostra um estado (pet salvo, data, celular), e a captura abre a
  página com outra semente. Isso dá FAIL de UX em série, que nenhum código resolve.
- *Evidência:* SF-051 (3 bloqueios), SF-058 (2), SF-038B, SF-036 e SF-036B. A SF-030B teve 7 FAILs
  de UX seguidos.
- *Situação:* `08f61c5` (01/11) só **redireciona** o caso ao fundador. A causa (a tela não declara
  o estado que retrata) continua; a SF-058 parou nela em 03/11.

**F4, F10:** ferramenta quebrada na verificação (12 FAILs com `tooling_ok=false`) e tarefa que
depende de outra posterior. São menores e já têm correções parciais (B7, P5).

**F8 — lacunas que pedem uma pessoa (misto)**
- **Legítimo:** aprovação de telas (20 das 52 paradas pós-correções) é governança e fica.
- **Falha da fábrica:**
  - a spec adia o núcleo do card (achados 210 e 231; 9 paradas `deferred`);
  - `persistent_failure` que chega ao fundador (9);
  - perguntas técnicas (P7, parcial).
- **Retrabalho interno:** a revisão do PO recusou a spec 19 vezes em 24 entregas, por critérios sem
  origem ou com lacunas. Hoje o escritor da spec descobre a regra só na revisão.

**F9 — o fundador mudou o rumo.** Legítimo; não é para corrigir.

**Histórias canceladas (21% do gasto de 15/10 a 03/11; ~0% depois de 27/10):**
- SF-036: contexto de 640 mil tokens e arte aprovada cortada. Ambos corrigidos (21.1, `05ed022`,
  `79dc7a4`).
- SF-030: 47 critérios, grande demais. A P1 (dividir histórias grandes) **não foi feita**.
- SF-038: retirada de propósito, como experimento.
- SF-021: duplicata.

### 3.5 Tier 1: onde está e se vale

O tier 1 é 44% do gasto pós-correções. De 15/10 a 03/11:

| Destino | US$ |
|---|---|
| Etapas elevadas de histórias COMPLEX (spec, plano, revisões, Inspector) | 15,6 |
| Retentativas de tarefas já no tier 1 (metade só na SF-030B) | 14,7 |
| Tarefas COMPLEX desde a 1ª tentativa | 8,5 |
| Passes de correção do Inspector no tier 1 | 4,9 |

**A escada se justifica.** Depois de uma falha no tier 2, quando nada muda entre as tentativas:

| Próxima tentativa | Termina |
|---|---|
| tier 2 de novo | 37% |
| tier 1 | **74%** |

Quando a estrutura é corrigida (cerca, plano, resposta do fundador), o tier 2 termina 70%.

**O desperdício está na decisão, não na escada.** Uma segunda tentativa idêntica no tier 2 depois de
uma falha de capacidade custou US$ 3,54 e falhou em 63% dos casos. Uma tentativa no tier 1 depois de
uma falha estrutural sem conserto também não ajuda (38%).

A elevação por COMPLEX (US$ 15,6) **ainda não foi medida contra o retrabalho que ela evita**. Não
proponho cortá-la sem um A/B.

---

## 4. O que é particular da tamagotchi (não generalizar)

- Recarregar a chave direta da Xiaomi: resolveria o cache só para o MiMo. **Descartado** pelo
  Gustavo (a OpenRouter é a conta única).
- A lista concreta de upstreams ruins (Novita, Cohere, GMICloud, DeepInfra-Pro): muda com o tempo.
  O genérico é medir e rotear.
- O estoque atual de testes frágeis e os arquivos gigantes (`casca.test.js`, `src/casca.js`): é
  dívida desta fábrica. O genérico é o mecanismo que gera essa dívida.
- Pixel art e sprites (SF-036): domínio do produto.
- Intervenção frequente do fundador (F9): é o modo de validação.
- Outliers: SF-030B (US$ 14,44) e SF-036 (US$ 11,53). Por isso as metas da seção 6 usam o recorte
  pós-correções e medianas.

---

## 5. Plano proposto — correções genéricas

Cada item tem a causa que ataca, o mecanismo, o efeito na governança, a métrica e a forma de
validar. A ordem segue o retorno esperado por esforço.

### C0 — Medir antes de mexer (pré-requisito)
- **Status:** `loompa costs` consertado (1970d64) e com os indicadores da seção 6 (227208d): cache por fornecedor e modelo, gasto em reserva cara, tempo em chamadas acima de 4 min, devoluções por rastreabilidade, ajustes de lista fechada e paradas por entrega. A repartição do excesso por família ainda não está em código. Revisão de 04/11 (cd85b3a): cada chamada grava quanto pagou por prompt que o cache deveria ter servido, por causa (fornecedor, histórico reescrito, expirado, troca), e o relatório mostra essa divisão, o cache da 1ª chamada do laço, a primeira passada, as tentativas depois da primeira, as execuções por entrega e as rodadas só de leitura. Nos dados da tamagotchi dá 21%, 24%, 9,9 e 58%, contra 20%, 22%, 10,3 e 55% medidos nesta análise.
- **O quê:**
  - consertar `loompa costs` (hoje quebra com `ImportError: MIN_TASKS` de `llm/task_cost.py`);
  - transformar este método em código (`finance/cost_report.py`), rodado em cada fechamento de
    sprint e por fábrica no hub.
- **Saídas:**
  - primeira passada e excesso por família;
  - cache perdido em US$ por modelo e upstream;
  - taxa de resgate por degrau da escada;
  - fração de exploração;
  - US$ por entrega e por critério.
- **Governança:** nenhuma mudança. **Validação:** reproduzir os números deste documento.

### C1 — Roteamento que mede o cache (genérico, dentro da OpenRouter)
**Status:** feito em ffe11ce (04/11): camadas 1 e 2 (preço efetivo lido uma vez por dia; placar de cache por chamada com Wilson, 3 laços e liberdade condicional de 3, 6, 12 e 24 dias; nunca o último fornecedor) e camada 3 ("mais rápido" virou `preferred_min_throughput` de 40 tokens/s, que mantém o roteamento padrão; o piso veio das medições da própria fábrica). O placar soma as fábricas do mesmo painel, não do hub, e vive na memória: um restart perde as medidas (as exclusões ficam). Revisão de 04/11 (8709417): com a sessão por história e agente (C2), o placar e o evento de prompt trocado passaram a contar o laço, não a sessão. Ainda não visto ao vivo.

**Causa:** seções 2.3 e 2.6. A fábrica escolhe upstreams sem saber se eles cacheiam e sem olhar o
preço da leitura de cache. É a maior parcela isolada da perda: 30% do gasto. São três camadas, da
mais rápida para a mais lenta.

**Camada 1 — filtrar pelo preço, antes de qualquer chamada.**
- Uma vez por dia, e quando um modelo entra na escala, a fábrica lê `/models/<id>/endpoints` da
  OpenRouter. O endpoint já foi usado em 09/10 para conferir os nomes dos upstreams.
- Para cada upstream, calcula o **preço efetivo de um laço**:
  `entrada × (1 − acerto) + leitura de cache × acerto`, com o acerto de 95% de um laço típico.
- Exclui do modelo os upstreams que ficam mais de 1,5× acima do melhor nesse preço e os que não
  cobram leitura de cache (sem cache). Caso real: a Darkbloom / MiMo Flash (seção 2.6).
- **Velocidade: zero chamadas.** Pega o que o preço já denuncia.

**Camada 2 — medir o acerto em cada chamada, aprender e excluir.**
1. **Sinal por chamada, no roteador**, logo depois da resposta, com o método da seção 2.6:
   - reaproveitável esperado = tokens do prefixo idêntico ao da chamada anterior da mesma sessão;
   - a chamada só conta se o reaproveitável passar de 4 mil tokens, se vier menos de 5 min depois
     da anterior e se o upstream for o mesmo;
   - é erro se o upstream devolver menos da metade disso.
   Assim a nossa compactação e o cache expirado não contaminam a nota do upstream.
2. **Placar por modelo e upstream**, nas últimas 200 chamadas válidas, somando todas as fábricas pelo
   hub (ADR-0075). Uma fábrica nova já começa com o placar.
3. **Exclusão**, quando todas as condições valem:
   - pelo menos 20 chamadas válidas;
   - erros em pelo menos 3 laços diferentes, para um laço ruim não condenar o upstream;
   - limite inferior do intervalo de 95% (Wilson, unilateral) da taxa de erro acima de 10%;
   - outro upstream do mesmo modelo sai mais barato no preço efetivo medido.
4. **Ação na chamada seguinte, inclusive no meio do laço.**
   - O roteador já tem a peça: `_avoid_upstream` (`router.py:286`) põe o upstream em
     `provider.ignore` e sobrevive ao restart pelos eventos `llm.upstream_avoided`.
   - Falta pôr o modelo na chave (hoje é provedor e upstream: Cohere ruim no MiMo Flash não é Cohere
     ruim em outro modelo) e o motivo `cache` no evento.
   - Trocar no meio do laço custa uma chamada sem cache e se paga em duas.
5. **Volta em liberdade condicional.**
   - A exclusão dura 3 dias. Depois o upstream volta e é medido de novo.
   - Se cair outra vez, fica fora 6, 12, 24 dias.
   - Isso corrige exclusões injustas (os upstreams do MiMo Pro oscilam) e capta upstreams que
     melhoraram. Medir de novo custa ~20 chamadas.
6. **Travas.**
   - Nunca exclui o último upstream de um modelo. Se todos forem ruins, fica o melhor no preço
     efetivo.
   - Não mexe na lista permanente do fundador (`ignore_upstreams` nas Configurações).
   - Quando o modelo só tem um upstream (OpenAI), apenas registra no Wonka.

**Camada 3 — ordenação.**
- Segundo a documentação da OpenRouter, `sort` desliga o balanceamento padrão, que é o que respeita o
  cache. No SP-039, o `throughput` mandou 100% do MiMo Flash para a Cohere.
- Padrão passa a ser: rota padrão + sessão + lista de exclusão.
- Se throughput ou latência importarem, entram como **filtro**, não como ordenação. Antes de
  construir, conferir na documentação da OpenRouter qual parâmetro de filtro existe.

**Velocidade de detecção, medida.** A regra da camada 2, aplicada aos dados reais na ordem em que as
chamadas aconteceram (01/10 a 03/11):

| Modelo / upstream | Erro médio | Detectado após | Perda até detectar |
|---|---|---|---|
| GLM / OpenInference | 34% | 20 chamadas (30 min) | centavos |
| MiMo Flash / Makora | 20% | 20 chamadas (1 h) | centavos |
| DeepSeek / OpenInference | 15% | 20 chamadas | centavos |
| GLM / Reka | 26% | 61 chamadas | centavos |
| **MiMo Flash / Cohere** | **22%, todos os dias** | **60 chamadas** | **~US$ 0,10** (perdeu US$ 2,54 desde 27/10) |
| Haiku / Anthropic | 18% | 110 chamadas | ~US$ 0,05 |
| Haiku / AWS | 15% | 83 chamadas | ~US$ 0,05 |

- **Nunca excluídos, como deveria:**
  - DeepInfra / MiMo Flash (3.041 chamadas, 1% de erro), Xiaomi, Novita, Venice e Io Net no Flash;
  - Xiaomi, Novita, GMICloud e StreamLake no MiMo Pro;
  - OpenAI e os DeepSeek bons.
- **Limítrofes:** a liberdade condicional resolve. São GMICloud / Flash (7%, após 64 chamadas),
  Relace / Flash (12%) e DeepInfra / MiMo Pro (11%, só após 200 chamadas).
- **Resumo:** um upstream ruim é identificado em **20 a 60 chamadas válidas**, o equivalente a 1–3
  tarefas do Worker, e sai da rota na chamada seguinte. Com o hub somando fábricas, o tempo cai na
  proporção do número de fábricas ativas.
- **Teste:** a mesma reprodução vira o teste da regra, com o histórico real como entrada e as
  detecções acima como resposta esperada.

**Governança:** nenhuma mudança (é preço, não decisão). **Qualidade:** igual (mesmo modelo).
**Efeito esperado:** levar a perda por upstream de 30% para menos de 5% do gasto, **−20 a −25% da
conta**. **Métrica:** perda por upstream (% do gasto) e taxa de erro por modelo e upstream, por
sprint.

### C1b — Compactação com folga e prefixo fixo
- **Status:** compactação até 50% do orçamento feita (c732722). A troca do prompt de sistema no meio do laço não foi achada lendo o código: agora vira o evento `llm.system_changed` para achar onde acontece. Decisão de 04/11: corrigir só quando o evento aparecer e mostrar onde.
- **Causa:** seção 2.6. A compactação corta o cache quase toda rodada depois do orçamento: 9% do
  gasto.
- **O quê:**
  - ao passar do orçamento, compactar de uma vez até ~50% dele, e não mexer mais até passar de
    novo. Assim o cache se perde uma vez a cada várias rodadas, e não em toda rodada. É o que o
    comentário de `prune_tool_history` já pretende ("compacted once … grows again from there"),
    mas a sobra fica perto do teto;
  - prompt de sistema e lista de ferramentas fixos dentro do laço. O que muda (estado, data, notas)
    vai na última mensagem, como `add_progress_note` já faz. Um teste confere isso para todos os
    papéis;
  - cache expirado (6%): só a Anthropic tem remédio barato (cache de 1 h, a conferir na
    documentação). Nos outros, fica medido e visível no relatório.
- **Governança:** nenhuma. **Qualidade:** o modelo vê o mesmo conteúdo; muda só quando ele é
  resumido. Validar na bancada que a taxa de término das tarefas não cai.
- **Efeito:** **−5 a −7%.** **Métrica:** reescritas por laço (hoje mediana 13 nos laços longos) e
  perda por compactação (% do gasto).

### C2 — Sessão por história e papel
- **Status:** feito (0f86c36).
- **O quê:** a chave de sessão passa a ser (história, papel), em vez de um UUID por laço. Laços
  seguidos do mesmo agente ficam no mesmo upstream e reaproveitam o prefixo do sistema, das
  ferramentas e da spec. Depende do C1b: o prefixo precisa ser fixo para ser reaproveitado.
- **Efeito:** **−2 a −4%.** **Métrica:** cache aproveitado na 1ª chamada de cada laço (hoje 6–23%).

**C1 + C1b + C2, juntos: −25 a −35% da conta**, sem tocar em modelo, portão ou prompt de trabalho.
Ordem de construção: o sinal por chamada e o relatório (parte do C0), depois a camada 1 e a saída do
`sort` (rápidas), a camada 2 com a liberdade condicional, a compactação com folga e por fim a sessão
por papel.

### C3 — Rastreabilidade por identificador, não por frase
- **Status:** em parte. ec7c660 corrigiu *quando* a regra cobra (tarefa fora de ordem, cláusula de verificação) e as letras cirílicas; 8c842cb faz toda resposta de modelo sair com palavras mistas em letras latinas. Feito em f9942e6: o número do critério no arquivo prova o teste, trecho de código entre aspas nunca é nome, e o Arquiteto nomeia cada teste pelo número. Revisão de 04/11 (7da6e95): o número só vale nas linhas que a própria história acrescentou ao arquivo; antes, um "critério 3" de história antiga num arquivo compartilhado passava pelo desta.
- **Causa:** F6.
- **O quê:**
  - o plano marca cada teste planejado com o id do critério (por exemplo `[CA3]` no nome);
  - `untraced` confere a presença do id no arquivo e ignora trechos de código entre aspas;
  - o texto do nome fica livre.
- **Governança:** preservada. Continua provado que cada critério tem teste; some só o falso
  positivo.
- **Efeito:** −5 a −10%. **Métrica:** devoluções do DoD por rastreabilidade por entrega
  (hoje 1,1). Meta: abaixo de 0,2.

### C4 — Parar de fabricar testes de lista fechada, e pagar a dívida
- **Status:** 7da2895 tirou um falso positivo do portão. 2743988: a autoverificação avisa teste novo que compara um inventário inteiro, a caracterização do Pre-flight confere presença e o fechamento manda como dívida de teste um teste antigo ajustado 3 vezes (cdddb30 corrigiu a leitura do nome do teste na regra de registro: saía "O teste the…"; na tamagotchi, 20 testes já passam do limite e entram no primeiro fechamento). A edição só aditiva fora da cerca **não foi feita**: mexe na cerca de escrita e pede mais cuidado. Decisão de 04/11: construir só se, depois do sprint de medição, os ajustes de lista fechada continuarem acima de 1 por entrega (SP-039: 5,5).
- **Causa:** F1.
- **O quê:**
  - **Prevenção, na escrita:** o DoD do Worker recusa um teste **novo** que compare a lista
    inteira de um inventário do produto (o mesmo detector que `closed_sets_left_out` já usa no
    plano), salvo quando o critério pede a lista exata. Assim a regra do prompt passa a ser
    verificada em código.
  - **Caracterização sem congelar:** o Pre-flight pede caracterização por presença (o item existe,
    tem o atributo certo), não por igualdade de lista.
  - **Edição aditiva liberada:** um teste fora da cerca que falha só porque a lista dele ganhou o
    item que a história acrescenta pode receber esse item, se uma checagem em código confirmar que
    o diff naquele arquivo **só acrescenta elementos**. Assim o Worker não se bloqueia e nenhum
    teste é enfraquecido.
  - **Dívida:** cada vez que o portão `closed_set` dispara num arquivo, conta um ponto. Acima de um
    limiar, o achado vai ao fundador como nota com opção de card de dívida (sem criar card sozinho).
- **Governança:** preservada. A cerca continua; a exceção é verificada em código e só aditiva.
- **Efeito:** −8 a −12%. **Métricas:**
  - disparos do `closed_set`/`registry` por entrega (hoje 4,0);
  - bloqueios do Worker por "teste antigo" por entrega.

### C5 — Cerca derivada do código e ampliável pelo Arquiteto sem o fundador
- **Status:** a ampliação pelo Arquiteto sem o fundador já existia (diagnóstico e emenda automática, vista no SP-037). 4342dfc: o plano diz quando uma tarefa usa arquivo que outra posterior cria. A cerca derivada de busca no código, não feita.
- **Causa:** F2 e F10.
- **O quê:**
  - o plano monta a cerca a partir de uma busca no código pelos nomes que ele altera (a lista
    "Uses of what the plan changes" já existe no Pre-flight; levá-la ao plano);
  - um `blocked` do tipo "preciso do arquivo X" vai ao Arquiteto, que amplia a cerca uma vez, com
    registro, sem passar pelo fundador. O fundador só é chamado se o arquivo estiver fora do escopo
    da spec;
  - checar em código, no plano, que nenhuma tarefa depende de um arquivo que uma tarefa posterior
    cria.
- **Governança:** a ampliação fica registrada e é revisável; o fundador continua decidindo sobre
  escopo.
- **Efeito:** −5 a −8%. **Métricas:** bloqueios do Worker por "cerca" por entrega; emendas de plano
  vindas do Worker.

### C6 — Explorar barato
- **Status:** nada feito. Decisão de 04/11: é o próximo item depois do sprint de medição, com bancada (`--reproduce`) antes de ligar. Maior ganho que sobra (−10 a −20%).
- **Causa:** F5 e o amplificador da seção 0.
- **O quê:**
  - **Leitura estruturada:** um contorno do arquivo (símbolos e testes com número de linha) antes
    de qualquer leitura em janela de um arquivo grande; leitura por símbolo. `find_symbol` e
    `tests_covering` já existem; falta torná-los o caminho padrão para arquivos acima de N linhas.
  - **Leituras em lote:** o prompt e o guarda incentivam pedir os arquivos necessários numa única
    rodada (o limite já é 20; a média é 1,45).
  - **Explorador de contexto curto:** perguntas de exploração vão a um sub-laço só de leitura, com
    o modelo mais barato e contexto pequeno, que devolve um resumo com trechos. O laço principal
    não carrega cada leitura. Precisa de bancada antes.
  - **Orçamento de tamanho de arquivo:** acima de um limiar relativo à mediana do projeto, um
    arquivo de produto ou de teste vira achado de higiene com opção de divisão ao fundador.
- **Governança:** nenhuma mudança. **Qualidade:** validar na bancada (`--reproduce`) com tarefas
  reais.
- **Efeito:** −10 a −20%. **Métricas:** fração de exploração no custo do Worker (hoje 55%);
  releituras por laço (hoje 43%); rodadas por tarefa concluída.

### C7 — Orçamento de testes no plano, não no fim
- **Status:** em parte. 8c3fa70 faz o corte no fim valer na última tarefa aberta e repetir uma vez; eef0ad2 cobra na autoverificação os testes que conferem texto da página. 2163df9 põe o orçamento de testes nos prompts do plano; c4394dd acrescentou o teto absoluto de 800 linhas, que era o que parava a SF-059.
- **Causa:** F7.
- **O quê:**
  - o plano declara o volume de teste esperado, proporcional ao produto alterado (a mesma razão do
    DoD);
  - o revisor do plano cobra esse volume ali;
  - a regra "um arquivo de teste por história" passa a valer para comportamento novo, e não para
    cada ajuste.
- **Efeito:** −3 a −6%. **Métricas:** devoluções "Test size"; razão teste:produto da história.

### C8 — A tela aprovada declara o estado que retrata
- **Status:** em parte. 62e7ece completa o setup da tela a partir do código construído, na revisão, e nunca manda essa ressalva ao Worker; a regra do setup completo está no prompt do UX. A checagem antes do DEV **não foi feita de propósito**: na versão atual do produto, um setup incompleto e uma função ainda não construída dão a mesma foto, então a checagem não distingue os dois casos. Decisão de 04/11: fica assim.
- **Causa:** F3.
- **O quê:**
  - no desenho, cada tela aprovada leva o estado necessário (semente ou fixture: dados salvos,
    viewport, dispositivo);
  - a captura do Inspector usa esse estado;
  - antes do DEV, uma checagem fotografa a página atual nesse estado e confirma que ele é
    alcançável. Se não for, a pergunta vai ao desenho, e não ao Worker no meio do DEV.
- **Efeito:** −3 a −6% em produtos com telas. **Métricas:** FAILs de UX em série; bloqueios do
  tipo "foto".

### C9 — Escada de tentativas pela causa da falha
- **Status:** feito em 77f9a8d: capacidade sobe direto; estrutural (cerca recusou, autoverificação com pendências) fica no tier para o diagnóstico do Arquiteto mudar o que está no caminho. Revisão de 04/11 (636b497): esse diagnóstico só vinha antes do tier 1, e a 2ª tentativa no tier 2 batia no mesmo obstáculo; agora vem logo depois da 1ª falha estrutural, uma vez por tarefa.
- **Causa:** seção 3.5.
- **O quê:**
  - a falha é classificada em código pelos sinais que já existem:
    - **estrutural:** bloqueio por cerca ou teste antigo, suíte vermelha fora da tarefa, ferramenta
      quebrada, estado da foto;
    - **capacidade:** laço ou limite sem nenhum sinal estrutural;
  - falha estrutural → conserta a estrutura (C4, C5, C8) e repete no **mesmo** tier;
  - falha de capacidade → **pula a 2ª tentativa idêntica no tier 2** e sobe direto, depois do
    diagnóstico que a ADR-0074 já faz.
- **Governança:** a mesma escada, com o degrau escolhido pela evidência.
- **Efeito:** −3 a −5%. **Métricas:** taxa de término por degrau e causa; US$ em tentativas que
  falham.

### C10 — Dividir histórias grandes (a P1 de 27/10, nunca feita)
- **Status:** já existia: desde 28/10 a spec com mais de 15 critérios volta para ser dividida (`SLICE_AT`). O limiar é absoluto, não relativo à mediana da fábrica. Decisão de 04/11: fica assim (trocar por limiar relativo é ajuste fino de pouco retorno).
- **Causa:** cancelamentos e cauda. As histórias com 21 ou mais critérios custam 28,7% do gasto com
  8% das entregas (6 de 75).
- **O quê:** a revisão da spec divide acima de um limiar relativo à mediana da fábrica (por exemplo
  2× a mediana de critérios) em histórias encadeadas, cada uma entregável.
- **Efeito:** reduz a cauda, sem número confiável ainda. **Métrica:** p90 de US$ por entrega.

### C11 — A elevação por COMPLEX e o esforço de raciocínio, só com A/B
- **Status:** nada feito. Decisão de 04/11: depois do C6, como A/B (a estrutura já existe). Liga-se ao C13: no SP-039, 28% do tempo de modelo foi em chamadas acima de 4 min.
- **Contexto:** a saída é 35% do custo; no Worker, 28%. A elevação de etapas COMPLEX é 15,6 de
  US$ 45 do tier 1. A infraestrutura de A/B (ADR-0035, `effort_ab`, `prompt_ab`) já existe.
- **O quê:** medir se elevar spec, revisões e Inspector reduz o retrabalho seguinte; testar esforço
  por etapa.
- **Efeito:** desconhecido. Fica para depois de C1–C6.

### C12 — Cair no modelo reserva caro só com motivo forte (acrescentado em 04/11)
- **Causa:** no SP-039, o Claude Haiku, reserva do tier 2, levou **12% do gasto** (US$ 0,86 em 167
  chamadas). O motivo foram dois castigos: um laço de raciocínio deixava o modelo barato por último
  durante 1 h (141 chamadas no Haiku), e uma queda de rede ao acordar o Mac castigava o MiMo por 5
  min, mesmo com o reserva no mesmo provedor.
- **O quê:**
  - um laço só manda ao reserva aquela chamada; o castigo começa no 2º laço na mesma hora;
  - sem conexão nenhuma e com o reserva no mesmo provedor, a chamada tenta de novo o mesmo modelo e
    ninguém fica de castigo;
  - medir no relatório (C0) quanto do gasto cai num reserva mais caro que o titular, por motivo;
  - antes de castigar o titular, comparar o preço do próximo candidato pronto: com um reserva
    várias vezes mais caro, o castigo é mais curto.
- **Status:** os dois primeiros feitos (6cc7303 e 2d64566). A medida está no `loompa costs` (227208d). O castigo pelo preço não foi feito: com o castigo só no 2º laço, o caso que custou caro já não acontece.
- **Governança:** nenhuma. **Métrica:** gasto em reserva mais caro que o titular, % do gasto
  (SP-039: 12%). Meta: abaixo de 3%.

### C13 — Tempo, não só dinheiro (acrescentado em 04/11)
- **Causa:** no SP-039, as chamadas acima de 4 min foram 2% das chamadas e **29% do tempo de
  modelo**. Duas origens: upstreams lentos (Io Net a 22 tokens/s) e raciocínios de 20 a 50 mil tokens
  numa chamada.
- **O quê:** o C1 trata os upstreams lentos com um filtro de velocidade. O raciocínio longo fica
  para o C11, com A/B.
- **Métrica:** tempo de modelo em chamadas acima de 4 min, % do total.

### O que não fazer
- Cortar portões: a história pequena com todos eles custa US$ 0,06.
- Ordenar modelos por preço por milhão de tokens (decisão da ADR-0066).
- Tirar o tier 1 da escada: ele resgata 74% das falhas de capacidade.
- Apostar em tiers grátis: as funções pequenas somam menos de 2% do gasto.

---

## 6. Como medir que funcionou (sem overfit)

| Indicador | Linha de base (SP-032 a 039) | Meta depois de C0–C6 |
|---|---|---|
| US$ por entrega (mediana e p90) | 0,91 (média) | −30% |
| Primeira passada que deu certo, % do gasto | 20% | 40% ou mais |
| Cache perdido por upstream, % do gasto | 30% | abaixo de 5% |
| Cache perdido por compactação, % do gasto | 9% | abaixo de 3% |
| Cache aproveitado na 1ª chamada do laço | 6% | acima de 20% |
| Exploração, % do custo do Worker | 55% | 40% ou menos |
| Execuções de tarefa por entrega | 10,3 | 6 ou menos |
| Devoluções do DoD por rastreabilidade, por entrega | 1,1 | abaixo de 0,2 |
| Ajustes de lista fechada no plano, por entrega | 4,0 | abaixo de 1 |
| Paradas da história (`story.blocked`, exceto aprovação de tela), por entrega | 1,3 | abaixo de 0,5 |
| Retentativas de tarefa, % do gasto | 22% (15/10 a 03/11) | 10% ou menos |
| Gasto em reserva mais caro que o titular, % do gasto | 12% (SP-039) | abaixo de 3% |
| Tempo de modelo em chamadas acima de 4 min | 29% (SP-039) | abaixo de 15% |

Regras para não ajustar à tamagotchi:
- Limiares **relativos** à própria fábrica (mediana, percentil, razão contra o melhor upstream),
  nunca absolutos calibrados aqui.
- Cada correção é validada em **duas fábricas** antes de ser dada como boa: a tamagotchi e uma
  segunda de outro tipo (a `contas`, em Python, ou uma greenfield pequena nova).
- Mudanças de prompt passam pela bancada (`--reproduce` com tarefas reais de mais de uma fábrica),
  como nas Fases 14 e 20.
- O hub agrega os indicadores de todas as fábricas. A meta é atingida na média das fábricas, não
  numa só.
- Toda correção registra o commit e, no sprint seguinte, o indicador que deveria mover.

---

## 7. Ordem sugerida

1. **C0:** sem medição, nada se confirma. Inclui consertar `loompa costs`.
2. **C1, C1b, C2 e C3:** o maior ganho, risco zero de qualidade, código pequeno. O C3 veio para cá
   porque é pequeno e parou a SF-059 no SP-039. Ordem interna no fim do C2.
3. **C12:** o resto do reserva caro (medida e castigo pelo preço).
4. **C4 e C5:** o maior bloco de retrabalho; mexem em plano e DoD, então precisam de testes e
   ADR.
5. **C6:** maior potencial depois do cache; exige bancada.
6. **C8, C9, C7, C10:** nessa ordem.
7. **C11:** só com A/B, depois do resto.

## 8. Próximos passos (decididos em 04/11)

1. **Um sprint de medição.** C0, C1, C1b, C2, C3, C4 (sem a edição aditiva), C5, C7 e C9 mudaram
   roteamento, compactação, sessão, rastreabilidade e a escada, e nada disso rodou ao vivo. O sprint
   roda só com eles, para que um problema apareça sozinho, e o `loompa costs` é lido contra a seção 6.
   Conferir também: a primeira chamada real com `preferred_min_throughput`, os eventos
   `llm.upstream_avoided` com motivo `cache` e `llm.upstreams_priced`, e se aparece `llm.system_changed`.
2. **C6**, com bancada antes de ligar.
3. **C4, edição aditiva**, só se os ajustes de lista fechada passarem de 1 por entrega no sprint.
4. **C11**, como A/B.
5. Ficam como estão: C8 (checagem antes do DEV), C10 (limiar fixo) e o prompt de sistema trocado no
   meio do laço até o evento mostrar onde.

Riscos registrados: os prompts do Arquiteto mudaram no C3, no C4 (Pre-flight) e no C7 sem passar pela
bancada; o parâmetro novo do OpenRouter foi usado só pela documentação.

## 9. Pontos em aberto

- O Haiku 5.5 mostra 15–18% de chamadas com zero cache pela Anthropic e pela AWS, mesmo com
  `cache_control` no topo; pelo Google, 5% (só 43 chamadas). Parece do upstream, e o C1 já
  resolveria, mas reproduzir uma conversa salva antes de concluir.
- A repartição igual do excesso entre famílias é aproximada. O C0 deve registrar a causa no momento
  em que o retrabalho começa (o evento que o disparou), em vez de inferi-la depois.
- A `contas` não tem traces; a validação do retrabalho fora da tamagotchi depende do C0 rodar numa
  segunda fábrica.
