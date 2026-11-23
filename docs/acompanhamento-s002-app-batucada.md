# Acompanhamento do S-002 — app-batucada (22–23/11/2026)

Segundo sprint da app-batucada, acompanhado como fundador com /founder-sprint. As decisões de
produto foram minhas, por delegação do Gustavo (seção 5).

**Cards:**
- SF-008: treinar um corte com o apito.
- SF-011, SF-012 e SF-013: a página da grade do líder (criar tema; marcar viradas e cortes;
  editar e apagar). Foi o primeiro caso ao vivo de "uma página para várias histórias" (ADR-0093).

**Rota de modelos:** a do Gustavo, sem mudança. O Worker rodou com o raciocínio do MiMo desligado,
no A/B que o Gustavo aprovou em 22/11. A partir das 19:57 UTC, por decisão dele (achado 358), a
UX também rodou assim.

**A cota do OpenCode Go acabou às 01:33 UTC de 23/11.** Daí em diante, pela rota configurada,
as chamadas caíram na OpenRouter, que é paga.

| Card | Rota | Pago (API) | Vereditos do Inspector | Desfecho |
|---|---|---|---|---|
| SF-008 · treinar um corte | código + telas (bloco) | US$ 0,064 | FAIL, CONCERNS, PASS | entregue, igual à tela aprovada |
| SF-011 · criar tema na grade | código + página (dona) | US$ 0,187 | WAIVED, CONCERNS, CONCERNS | entregue |
| SF-012 · viradas e cortes | código (fatia da página) | US$ 0 | CONCERNS | entregue |
| SF-013 · editar e apagar | código (fatia da página) | US$ 0,726 | FAIL, CONCERNS ×3 | entregue depois de 1 ajuste |

**Total pago: US$ 0,985.** Foram 526 chamadas na OpenRouter: o resto das quedas do Go durante o
sprint e tudo o que veio depois que a cota acabou. Outras 1.453 chamadas saíram da cota do Go.

**Relógio:** de 22/11 13:25 a 23/11 02:31 UTC, **13h06**, contra 34h48 do S-001. Nesse tempo
entram seis pausas para corrigir a fábrica e as esperas pelo fundador.

**Veredito:** quatro de quatro entregues. Com o raciocínio desligado, o Worker gastou cerca de
7 vezes menos tempo de modelo por tarefa. A página única funcionou no essencial, mas mostrou
cinco defeitos novos (357 e 359 a 362), todos corrigidos durante o sprint.

## 1. O A/B do raciocínio (Worker sem raciocínio desde o início; UX desde 19:57 UTC)

| | S-001 (com raciocínio) | S-002 (sem raciocínio) |
|---|---|---|
| Worker: chamadas | 643 | 1.414 |
| Worker: tempo de modelo | 1.205 min | 166 min |
| Worker: média por chamada | 112 s | 7 s |
| Tarefas concluídas | 51 | 52 |
| Worker: minutos de modelo por tarefa | 23,6 | 3,2 |
| Vereditos do Inspector (4 histórias) | 15 | 11 |
| Entregas aprovadas | 4 de 4 | 4 de 4 |
| UX: média por chamada | 36 s (S-001); 290 s no S-002 antes da troca | 44 s depois da troca |

**Onde o raciocínio desligado custou:**
- **SF-011, tarefa 2:** um teste de tempo assíncrono travou o Flash. Ele repetiu a mesma edição
  até o detector de laço encerrar a tentativa, e a seguinte resolveu.
- **SF-013, tarefas 7, 8 e 9:**
  - T7: 24 chamadas seguidas sem mudar nenhum arquivo;
  - T8: estourou o limite de 34 chamadas;
  - T9: 24 execuções de teste repetidas.

  Nos três casos o Arquiteto diagnosticou e reescreveu a tarefa, e todas terminaram verdes.

**Leitura:** o ganho de tempo é grande e a qualidade da entrega não caiu (menos vereditos,
quatro de quatro). Os travamentos apareceram onde pensar ajuda: código assíncrono e tarefas com
o plano errado. Proposta para o Gustavo decidir: raciocínio desligado por padrão e ligado na
tentativa seguinte de uma tarefa que travou ou falhou. Se ele aprovar, isso entra de forma
agnóstica de modelo (a fábrica pede "pensar: desligado / leve / padrão" e o roteador traduz pela
ficha de cada modelo).

## 2. Achados (numeração global, a partir do 353)

1. **353 [alta]** A proposta do PO na reunião apagava as dependências dos cards deixados de fora.
   Corrigida em `5bc728b9`.
2. **354 [média]** Um trecho aplicado na página viva usava as classes `ui-*`, que a página não
   tem, e o botão saía sem estilo. Além disso, as classes do próprio produto deveriam ter
   prioridade. Corrigida em `5afde827`, antes da rodada de ajuste da SF-008.
3. **355 [alta]** A fábrica lia errado a linha FAIL do Vitest: as falhas chegavam sem nome e o
   Worker repetia `run_tests` às cegas. O defeito valia desde o S-001. Corrigida em `25a0f5ff`
   e vista ao vivo: as falhas chegam com o nome do teste.
4. **356 [média]** Os cards de um épico em "próximo" entraram no sprint e o épico não começou
   (apontado pelo Gustavo). Corrigida em `62b5f066`: o card que entra no sprint inicia o seu
   épico, e a reunião avisa antes.
5. **357 [alta]** No modo leve do MVP, uma página de várias histórias guardava só a primeira
   tela. A SF-011 desenhou três vezes e a revisão reprovou as três por "falta a grade".
   Corrigida em `f918969a`; vista ao vivo: a rodada seguinte guardou 4 telas.
6. **358 [média]** A UX com raciocínio ligado gastava de 32 a 52 mil tokens por chamada (7 a 22
   min) só para ler arquivos, e uma chamada deu erro. O Gustavo decidiu desligar.
   `schedule.thinking_off_roles` entrou em `0d69a4a9`; vista ao vivo: de 3 a 4 s por chamada.
7. **359 [alta]** Uma tela nova linkava o estilo do produto pela raiz (`/assets/…`) e era
   fotografada do disco, sem estilo, gerando um falso problema de contraste. Corrigida em
   `fb86e08d`; vista ao vivo: a rodada 2 saiu com estilo.
8. **360 [alta]** Duas das quatro telas eram só um marcador (`__HTML_LISTA__`) e chegaram ao
   fundador como telas. Corrigida em `fb86e08d`; vista ao vivo: a rodada 2 desenhou a lista e a
   edição.
9. **361 [média]** A checagem de layout acusava "casa fora da grade" numa grade que rola para o
   lado dentro do próprio bloco: 11 problemas falsos. Corrigida em `29ae40e3`.
10. **362 [alta]** A página não dizia de qual história era cada tela. A UX numerou os critérios
    do jeito dela e pulou a SF-012, e a fatia da SF-011 levou a lista e a edição da SF-013.
    Corrigida em `29ae40e3`: o prompt numera os critérios da página e pede a dona de cada tela.
    - Neste sprint, as fatias já tinham sido cortadas pelo código antigo, então o escopo de cada
      card foi corrigido pela orientação do fundador. Os planos respeitaram.
    - Ficou um custo: 23 min da UX procurando a lista no código da SF-011 (achado 364).
11. **363 [alta]** O texto antigo de uma edição terminava com quebra de linha e o novo não, então
    a linha seguinte grudava na editada. O Worker juntou e separou as mesmas duas linhas 10 vezes
    em 2 min; como o arquivo mudava a cada vez, o detector de laço não via. Corrigida em
    `03963214` (a ferramenta mantém a quebra) e `c2dcf578` (uma edição que não muda nada é
    recusada, com a indicação de onde olhar). Vista ao vivo.
12. **364 [média]** A conferência visual não alcança o estado preenchido de uma tela quando os
    passos da tela aprovada usam os nomes do desenho e o código usa outros (`#nome-tema-criacao`
    contra `#nome-tema-novo`). A UX tentou reescrever os passos e gerou uma chamada cortada 3
    vezes (16k, 32k e 65k tokens; 23 min, caindo na OpenRouter). **Não corrigida.**
13. **365 [baixa]** Uma história parada para o fundador no meio do caminho mostrava a barra de
    progresso cheia (apontado pelo Gustavo). Corrigida em `9a2474ad`.

## 3. Correções verificadas

| Commit | Exercitado? | Funcionou? |
|---|---|---|
| ADR-0093 página única (grupos na reunião, esperas, fatias, bloco) | sim: SF-011 dona, SF-012/013 membros, SF-008 bloco | sim, com os achados 357 e 359–362 corrigidos no caminho |
| ADR-0093 componentes `ui-*` | sim, SF-008 | sim, depois do 354 |
| `349` palavra do fundador | sim: escopo nas SF-011, SF-012 e SF-013 | sim: os três planos respeitaram; a barra mostrava errado (365) |
| `344` tela que já bate não é "não alcançada" | sim, SF-008 | sim: comparou e passou |
| `343` relatório com critérios e orientação do fundador | sim, nas quatro entregas | sim: as notas citaram as orientações |
| 23.1 épico na reunião | sim | em parte: a contagem por épico apareceu, mas o épico não começou (356) |
| 25.13 consolidação que não mescla é descartada | sim, SF-008 | sim: "a tentativa de mesclar no fechamento não deu certo", nada ficou |
| `worker.thinking_off` (A/B) | sim, o sprint todo | sim (seção 1) |
| `342` registro da decisão da equipe | não apareceu | — |
| `345/347` controles na tela, `348` critério reescrito no lugar | não deu para ver | — |
| ADR-0094 esqueleto em código, ADR-0095 tarefas em paralelo | não (fábrica já tinha código; paralelo desligado) | — |

## 4. Decisões minhas como fundador

1. Sprint: SF-011 → SF-012 → SF-013 (uma página) e SF-008. Ficaram fora SF-014, SF-009 e SF-010,
   porque o Gustavo adiou a publicação.
2. Tirei SF-014, SF-009 e SF-010 do rascunho, para não perder as dependências deles (353).
3. Telas da SF-008, rodada 1: pedi o "Treinar" no estilo do "Tocar" e os cortes como opções
   marcáveis. Rodada 2: aprovei. Entrega: aprovei.
4. Épico E-002: "Ainda medindo", porque o app não está publicado.
5. Telas da SF-011, rodada 1: pedi ajustes (lista e edição de verdade, 16 casas, Voltar no
   estilo do app). Rodada 2: aprovei, com três pontos para a construção.
6. Orientação de escopo nas SF-011, SF-012 e SF-013 (362) e, depois, as 16 casas na SF-013.
7. Entregas: aprovei a SF-011 e a SF-012. Na SF-013 pedi um ajuste (números das colunas
   espremidos) e aprovei a segunda entrega. Antes de cada aprovação, abri eu mesmo a tela
   construída.
8. Épico E-001: passei para "em andamento" a pedido do Gustavo. Com os três cards entregues, ele
   foi sozinho para "medindo", e respondi "Ainda medindo".

## 5. Para o Gustavo decidir

- **Banco de dados:** o banco real (projeto Supabase) ainda não existe. Por enquanto o Salvar
  mostra erro.
- **Publicação na Cloudflare:** adiada por você.
- **Cota e gasto:** a cota do Go acabou. Daqui em diante, cada sprint cai na OpenRouter (pago)
  até a cota voltar, ou vai para o modo harness (ADR-0096).
- **Raciocínio:** decidir sobre o modo híbrido da seção 1.

## 6. Oportunidades

- **364:** os passos da tela aprovada deveriam ser traduzidos do desenho para o código construído
  sem uma chamada de modelo sem limite, ou desistir cedo.
- **Testes demais:** a SF-013 ficou com 949 linhas de teste para 449 de produto, acima do limite
  de 800 da história.
- **Lição para o fundador:** uma orientação dada na aprovação de uma história, como a das 16
  casas na SF-011, não chega à história seguinte da mesma página. Ela teve que ser repetida na
  SF-013.
