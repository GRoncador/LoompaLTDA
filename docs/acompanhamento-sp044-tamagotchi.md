# Acompanhamento do SP-044 — tamagotchi-retro (09/11/2026)

Sprint de teste de custo: refazer as mesmas duas histórias do SP-043 (cancelado para correções) e
ver se as correções `7b5b8ed`..`506f240` baixaram o custo. **1 de 2 entregas:**

- SF-065B: jogar pelo teclado no computador — **entregue**.
- SF-064C: focar o Guia de cuidados no que os jogadores esquecem — **retirada para o BACKLOG** a
  pedido do Gustavo. Ela recomeça no próximo sprint como base de comparação, já no código novo.

**Custo das histórias: US$ 1,25 a preço de tabela**, cerca de 2% do limite mensal do OpenCode
(SP-043: US$ 1,10):

- SF-065B: US$ 0,28. No SP-043 foram US$ 0,42, ou seja **−34%**.
- SF-064B: US$ 0,22, descartada no recomeço.
- SF-064C: US$ 0,74 até a retirada, na T6 de 7 tarefas.

O que encareceu a SF-064 não foram as correções do SP-043. Foram três coisas:

1. **A tela aprovada chegou cortada ao Arquiteto.** O plano devolveu a história para a spec já
   aprovada, e ela teve de recomeçar (281).
2. **O provedor do MiMo cola o raciocínio de cada rodada anterior.** A T6 chegou a 444 mil tokens
   lidos pelo modelo contra 85 mil enviados pela fábrica, sem que a compactação visse a diferença
   (285).
3. **A espiral de raciocínio da T6**, com respostas de 16 a 27 mil tokens (286).

## 1. Resultado

| História | Rota | Custo | Desfecho |
|---|---|---|---|
| SF-065B | código | US$ 0,28 | **entregue**. Spec aprovada na 1ª revisão; plano com 1 correção (US$ 0,001). Cache de 92% |
| SF-064B | código | US$ 0,22 | **descartada no recomeço**. A spec voltou 2 vezes, a primeira sem critério de aceitação testável (279). Depois a tela chegou cortada ao plano, que reabriu a spec (281). Recomeçou como SF-064C no código corrigido (`097fd22`) |
| SF-064C | código | US$ 0,74 | **retirada para o BACKLOG**, com 5 de 7 tarefas feitas. Plano aprovado com 2 correções; a história virou COMPLEX no plano (7 tarefas). Na T6, o raciocínio colado pelo provedor e a espiral levaram cada chamada a 200-445 mil tokens |

**Por papel** (preço de tabela, histórias do sprint):

| Papel | Custo | Chamadas |
|---|---|---|
| Worker (MiMo Flash) | US$ 0,49 | 259 |
| Worker (DeepSeek, tarefas simples) | US$ 0,06 | 42 |
| UX — **visão (MiMo Pro)** | **US$ 0,21** | 7 |
| UX — desenho (MiMo Flash) | US$ 0,14 | 77 |
| Architect | US$ 0,19 | 67 (5 no tier 1) |
| PO | US$ 0,08 | 16 (1 no tier 1) |
| Analyst (spec) | US$ 0,04 | 40 |
| Inspector, Deployer, Compliance, Diretor | US$ 0,03 juntos | 17 |

**Por modelo:**

| Modelo | Custo | Parte | Chamadas | Cache |
|---|---|---|---|---|
| MiMo v2.6 Flash | US$ 0,83 | 67% | 470 | 90% |
| MiMo v2.6 Pro | US$ 0,34 | 27% | 13 | 62% |
| DeepSeek v4.1 Flash | US$ 0,06 | 4% | 42 | 94% |

Composição do custo: entrada nova 44%, cache 7%, saída 49%.

## 2. Retrabalho de spec, plano e pesquisa (pedido do Gustavo)

| História | Etapa | Devoluções | Passou em | Custo da 1ª escrita | Custo das correções | Cache das correções |
|---|---|---|---|---|---|---|
| SF-064B | spec | 2 | 2ª correção | US$ 0,0065 | US$ 0,0095 | 93% |
| SF-064B | spec reaberta pelo plano | 1 | — (recomeço da história) | — | — | — |
| SF-064C | spec | 0 | 1ª revisão | US$ 0,0100 | — | — |
| SF-065B | spec | 0 | 1ª revisão | — | — | — |
| SF-065B | plano | 1 | 1ª correção | US$ 0,0126 | US$ 0,0014 | 95% |
| SF-064C | plano | 2 | 2ª correção | US$ 0,0136 | US$ 0,0463 | 83% |

- **Pesquisa:** nenhuma história do sprint passou pela rota de pesquisa.
- **Recomeço do zero depois de 2 correções:** não aconteceu. A ideia de levar um resumo de todas as
  devoluções no recomeço continua sem caso que a justifique.
- **Total do retrabalho de spec e plano:** cerca de US$ 0,06, uns 5% do sprint. A continuação da
  sessão de quem escreveu mantém o cache alto (83-95%), então corrigir sai barato. O caro foi a
  reabertura da spec pelo plano (281), que levou a história inteira de volta.

## 3. Achados (numeração global, a partir do 279)

| # | Achado | Gravidade | Situação |
|---|---|---|---|
| 279 | A spec da SF-064B saiu com um único critério de aceitação, "então funciona conforme descrito". A revisão do PO pegou, mas é uma devolução evitável | média | não corrigida |
| 280 | A checagem visual da UX aprovou uma tela da SF-064C sem os indicadores do LCD ("Fome" ausente; a da SF-064B tinha) | média | não corrigida |
| 281 | O `blocker` do plano tem um destino só, a spec. Com a tela cortada (defeito da fábrica), a spec aprovada foi reescrita e revista de novo, sem aviso ao fundador | alta | tela corrigida em `097fd22`; o destino do `blocker` não (PLANO, depois do SP-044) |
| 282 | A fase "Triagem" do card aparece com o Analista e na coluna Planejamento, mas é do PO e da coluna A fazer | baixa | não corrigida |
| 283 | Numa história COMPLEX, a UX, as Métricas e o Storyteller subiam ao tier 1. O Gustavo quer só spec, plano e revisores | média | corrigida `e475d6f` |
| 284 | As 7 chamadas da UX no MiMo Pro (US$ 0,21, 17% do sprint) são o espaço de **visão** da tela de modelos, não a subida por COMPLEX: a UX desenhou às 03-05 h e a história só virou COMPLEX às 06:28. A leitura da tela chega a 23 mil tokens de saída | média | escolha do fundador; ver §5 |
| 285 | A compactação não via o raciocínio que o provedor do MiMo cola (OpenCode 1,01; Xiaomi 1,06; OpenRouter 0,26). Perto da janela do modelo, a chamada estouraria sem defesa | alta | corrigida `ff6936f`: medição por rodada (`provider_tokens`), raciocínio antigo solto acima de 80% da janela e antes de repetir um estouro |
| 286 | Espiral de raciocínio na T6 da SF-064C: respostas de 16-27 mil tokens em entradas de 150-450 mil | média | estudada na bancada (§4); detecção da espiral fica para depois |

## 4. Bancada: corte do raciocínio e esforço (estudo de 09/11)

O teste rodou 12 momentos reais do Worker (SF-064C e SF-065B), com 3 a cada faixa de entrada, em 3
braços e 5 repetições cada. Foram 180 chamadas na OpenCode, com 0 erros e US$ 0,74. Os braços:

- **A:** como foi gravado.
- **B:** só as 2 últimas rodadas mantêm o raciocínio, que é o que um corte faria.
- **C:** como foi gravado, com esforço `low`.

| Faixa | Raciocínio mediano A / B / C (tokens) | US$ por chamada A / B / C | Cache A / B / C |
|---|---|---|---|
| 20-60k | 121 / 158 / 138 | 0,0013 / 0,0004 / 0,0002 | 81 / 97 / 100% |
| 60-150k | 121 / 70 / 77 | 0,0020 / 0,0012 / 0,0007 | 88 / 91 / 100% |
| 150-300k | 22.506 / 22.727 / 18.022 | 0,0072 / **0,0106** / 0,0099 | 98 / 73 / 88% |
| 300k+ | 190 / 7.815 / 19.079 | 0,0060 / 0,0046 / 0,0053 | 95 / 92 / 100% |
| **Total** | média 8.102 / 7.517 / 8.920 | US$ 0,248 / 0,251 / 0,242 | |

A mesma próxima ação da gravação apareceu em 63%, 60% e 63% das chamadas. Até 150k, os três braços
acertam 80-100%. Acima de 300k, nem a repetição exata (A) acerta a mesma ação (7%).

O que o estudo mostra:

- Cortar o raciocínio antigo **não faz o modelo pensar menos**. A espiral depende do momento da
  tarefa, não do tamanho do contexto. Onde ela mora (150-300k), o corte perde cache e encarece a
  chamada em 47%.
- O esforço `low` **não é um freio confiável** no MiMo. O raciocínio mediano mal muda e as pontas
  às vezes sobem.
- **Decisão por ROI:** nenhum limite de corte antes da janela; fica só a proteção de 80% da
  `ff6936f`. O limite antigo (64k tokens ou 200k caracteres) não chegou a disparar no sprint e não
  foi mexido. Não usar `low` como freio.
- O gasto da espiral se ataca detectando a espiral (o modelo pensando muito na mesma etapa sem
  avançar), não encolhendo o contexto.

## 5. Correções verificadas

| Commit | Exercitada? | Funcionou? | Evidência |
|---|---|---|---|
| `7b5b8ed` teto julga o que a fábrica envia | sim | sim | nenhuma reescrita do histórico no sprint (SP-043: 5) |
| `9359ee4` leitura em linhas inteiras | sim | sim | 211 leituras, 7 repetidas |
| `5d335c7`, `506f240` nenhum corte silencioso | sim | sim | 20 usos de `read_document` |
| `61fea7e` suíte lenta pela máquina | possível (duas histórias em paralelo) | sem caso | a SF-065B não voltou por "suíte mais lenta"; não medi se a regra chegou a ser consultada |
| `3c4e7c5` limite de testes ao Worker | não medido | — | conferir no próximo sprint (linhas de teste por história) |
| `176a157` tamanho na origem | sim | não disparou | nenhum `spec.tightened` nem `plan.tightened` |
| `097fd22` tela inteira ao Arquiteto | sim (SF-064C) | sim | o plano da SF-064C não reabriu a spec |
| `ff6936f` raciocínio colado | ainda não ao vivo | bancada e testes | entra no próximo sprint |

## 6. Erros meus

- **Disse que a Xiaomi direta "daria erro e não cola o raciocínio" e que a OpenRouter "não faz
  isso".** O histórico mostrou o contrário. Corrigi na hora.
- **Tratei o corte como defeito a corrigir "para disparar".** O Gustavo apontou que cortar perde
  cache, e o ROI confirmou que ele tinha razão.
- **Atribuí as 7 chamadas da UX no MiMo Pro à subida por COMPLEX.** Eram do espaço de visão (284).
  O comentário do roteador e o PLANO foram corrigidos.

## 7. Oportunidades de otimização

- **Espaço de visão (284):** decisão do Gustavo. A UX usa o MiMo Pro para ler a tela desenhada:
  7 chamadas, 17% do sprint, e uma delas com 23 mil tokens de saída. Ou se troca o modelo do espaço
  na tela de modelos, ou se limita o que a leitura escreve. Hoje ela devolve uma descrição longa
  quando bastaria a medida.
- **Detectar a espiral (286)**, em vez de cortar o contexto.
- **Entrada nova é 44% do custo.** Vale procurar desperdício: prompts que mudam no início e quebram
  o cache, e conversas novas por tarefa (A/B `worker.context`, ADR-0085, desligado).
- **Destino do `blocker` do plano (281)** e **critérios de aceitação na origem (279)**: corrigem
  devoluções evitáveis.

## 8. Próximos passos

1. Reiniciar o painel com `e475d6f` e `ff6936f`.
2. Próximo sprint: SF-064C recomeçada (cópia SF-064D) como base de comparação, a mesma história
   no código novo. Comparar o custo, o `provider_tokens` por rodada e se a proteção de 80% chega a
   disparar.
3. Itens do PLANO depois do SP-044: "rodada" → "versão" no card da UX, destino do `blocker`, testes
   por velocidade, reaproveitamento de código, coluna da triagem, A/B de devolver o raciocínio em
   todos os modelos.
