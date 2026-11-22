# Acompanhamento do S-001 — app-batucada (20–22/11/2026)

Primeiro sprint da primeira fábrica greenfield aberta pela abertura guiada (ADR-0089). Cards
SF-004 (ouvir um tema com play e pause), SF-005 (isolar o meu instrumento), SF-006 (ajustar o
andamento) e SF-007 (escolher entre os 3 temas), todos na mesma tela. Acompanhado como fundador
com /founder-sprint; o Gustavo me delegou todas as decisões de produto em 20/11 (seção 5).

Rota de modelos: a do Gustavo, intocada. O MiMo direto ficou sem saldo (402) o sprint todo e foi
pulado; quase tudo rodou pelo plano OpenCode Go, e o resto pela OpenRouter.

| Card | Rota | Pago (API) | Chamadas | Tempo de modelo | Vereditos do Inspector | Notas ao fundador | Desfecho |
|---|---|---|---|---|---|---|---|
| SF-004 · tocar e pausar | código + telas, base visual | US$ 0,094 | 360 | 16h18 | 2 FAIL, 2 WAIVED, 2 CONCERNS | 9 | entregue |
| SF-005 · Como ouvir | código + telas | US$ 0 | 234 | 1h38 | 1 CONCERNS | 5 | entregue |
| SF-006 · Velocidade | código + telas | US$ 0,018 | 188 | 6h22 | 2 FAIL, 3 PASS, 1 CONCERNS | 6 | entregue após 2 ajustes |
| SF-007 · 3 temas | código + telas | US$ 0 | 192 | 4h42 | 1 FAIL, 1 PASS | 6 | entregue |

**Total pago: ~US$ 0,13.**
- O resto saiu da cota do OpenCode Go: 1071 chamadas que custariam US$ 6,65 pela tabela.
- Esta fábrica usou **34% da cota do mês**. Somando todas as fábricas, o mês está em **76%** e a
  semana em **69%**. Isso pesa na decisão de quando rodar o sprint 2.
- Relógio: de 20/11 18:50 a 22/11 05:39 (UTC), **34h48**.

**Veredito:** quatro de quatro entregues e iguais às telas aprovadas. A SF-004 sozinha consumiu
16h de modelo e 2,56 milhões de tokens gerados, mais do que as outras três somadas. Quase tudo
veio de uma passada de correção que girou em falso sobre um critério impossível (achado 339). As
três histórias seguintes andaram com as correções feitas durante o sprint; o retrabalho que
sobrou veio da mesma tela desenhada e especificada em quatro histórias paralelas (achados 347 a
349).

## 1. Custo e tempo

**Onde foi o tempo da SF-004:**
- 6 tarefas do plano: de 6 a 41 min cada.
- 1ª rodada de correção: ~4h. O Inspector tinha reprovado pela pasta `dist` e por uma cor falsa
  (achados 331 e 341).
- 2ª rodada de correção: ~6h. O tempo foi para o critério impossível, as chamadas cortadas por
  estouro de raciocínio, as edições escritas de memória e as passadas retomadas com 800 mil
  tokens contados (achado 339).
- Depois das correções e da instrução do fundador: 6 min para o critério, 105 min até o limite de
  tempo, e rodadas de 3 a 20 min até a entrega.

**Velocidade dos modelos:**
- **MiMo Pro (Worker no tier 1):** 15 a 30 min por chamada, 20 a 85 mil tokens de raciocínio cada.
- **MiMo Flash (Arquiteto):** chamadas de 19 a 23 min com até 54 mil tokens gerados, mesmo
  quando só precisava ajustar um plano já escrito.
- **Comparação das telas no Inspector:** 19 min em uma rodada da SF-007.

## 2. Achados (numeração global, a partir do 324)

324. **[alta] Cada revisão lia a spec do zero.** Na SF-004 apontou 2 faltas, depois 4 outras, e
     levantou de novo um ponto já decidido pelo fundador. Corrigida em `f360d353` (ADR-0091): a
     revisão lembra o que devolveu e o que foi assentado, em todos os laços de revisão.
325. **[média] A constituição da abertura não nomeava o framework de testes nem as bibliotecas da
     stack aprovada.** A revisão perguntou se podia usar Vitest. Corrigida em `bd910234`.
326. **[alta] Tokens de espaçamento sem unidade (`16` em vez de `16px`).** As duas bases visuais
     saíram sem espaçamento. Corrigida em `aaa31a09`.
327. **[alta] Duas histórias propuseram a base visual ao mesmo tempo.** A SF-006 sobrescreveu a
     rodada 1. Corrigida em `7bbff8b6`.
328. **[alta] Lockfile perdido.** A instalação apagava o lockfile que a própria história criou, e
     o carimbo da instalação pulava a reinstalação. Corrigida em `cdbc4866` e `820fb590`.
329. **[alta] `node_modules` versionado (2451 arquivos).** A exclusão `:!**/node_modules/**` sem
     glob não pega a raiz. Corrigida em `4dbd433f`.
330. **[baixa] A falha de porta do smoke não dizia qual porta o app abriu.** Corrigida em
     `3e2fe1d4`.
331. **[média] Cor "fora dos tokens" vinda do CSS minificado em `dist`.** O Worker desligou a
     minificação para contornar. Corrigida em `953e4c04`; o contorno saiu na correção da SF-004.
332. **[média] O Worker continuava procurando depois dos testes verdes.** Corrigida em `7bb8546d`.
     A parada contava como tarefa não terminada; isso foi corrigido em `0ef8c77e` (achado 342).
333. **[alta] Conversa retomada longa demais e orçamento de chamadas reabastecido a cada pausa.**
     Corrigida em `13c22dee` e `e51b2717`. O travão em chamadas não bastava com chamadas de 20 min
     (achado 339).
334. **[alta] Critério que as telas aprovadas tornam impossível.** Corrigida em `c054bbd2` e
     `38c455f6`: a aprovação manda as premissas da tela para o PO revisar os critérios. Não valia
     para aprovações feitas antes.
335. **[média] Partes adiadas perguntadas de novo.** Corrigida em `6f03b04c`: o PO lê as notas do
     fundador antes.
336. **[baixa] Perguntas de tela sobre palavras, sem as notas do fundador e sem as escolhas das
     outras histórias.** Corrigidas em `6036c3a9`, `f93571f5` e `8c91fa97`. A última é um remendo
     para o problema da mesma tela (seção 6).
337. **[alta] Passada de correção de 6 horas na SF-004.** Corrigida em `3fa99af3` (ADR-0092):
     - limite de 90 min de trabalho por passada, contando as pausas;
     - critério marcado como inalcançável vai ao PO já na primeira reprovação;
     - corte por estouro de raciocínio não repete o mesmo modelo em outro provedor;
     - edição que falha devolve o trecho como ele está no arquivo.
338. **[média] Texto do fundador junto do "Continuar" no teto de custo virava só nota.** Os
     critérios não acompanhavam. Corrigida em `e99c1465`.
339. **[alta] `dist` versionado.** O Inspector deu achado alto duas rodadas seguidas, e o Worker
     não tem git para desfazer. Corrigida em `5f0c121b`, `8d7eeb73` e `0a6e1972`:
     - a pasta gerada fica fora dos commits, do diff e do status;
     - o git não falha quando ela já está ignorada;
     - linha de `.gitignore` que só ignora pasta gerada não é achado.
340. **[média] O travão de "verde e só conferindo" contava a parada como falha.** A história subia
     de nível. Corrigida em `0ef8c77e`.
341. **[alta] `jsdom` tratado como dependência proibida.** O Worker não pode escrever ADR, então
     parou e pediu decisão. Corrigida em `3b83d8da`: a lista da constituição inclui o que só serve
     às ferramentas aprovadas.
342. **[média] Liberação de caminho que não valeu e recomendação errada.** A liberação do
     Arquiteto para a ADR não chegou a valer. A nota do Wonka recomendou "Deixar para depois", o
     que travaria as três histórias dependentes. Corrigida em `24db8da1`: o Arquiteto grava o
     registro que o Worker não pode gravar, e o Wonka sabe quais histórias esperam.
343. **[média] O relatório de entrega não é fiel.**
     - SF-004: ignorou a instrução do fundador sobre o `jsdom`.
     - SF-005: disse que a escolha fica guardada entre visitas, contra a spec.
     - SF-007: disse que o controle de velocidade já existia.

     Corrigida em `ef68b369`: o relatório lê os critérios, a spec e as orientações do fundador.
344. **[média] Falso "outro estado" na comparação de telas da SF-005.** As telas eram idênticas.
     Corrigida em `b413d7ba`: tela que já bate com a aprovada é comparada, sem setup.
345. **[média] Erro de conta no alinhamento do PO na SF-007.** Converteu 0,50 s por casa em
     "100%". O Arquiteto pegou e devolveu para a spec, ao custo de uma rodada.
     Corrigida em `a3518691`: o alinhamento lê os controles das telas aprovadas e mostra a conta.
346. **[alta] Plano sem arquivos passou "com ressalvas".** O Worker parou duas vezes, e a checagem
     de sobreposição não viu que a SF-007 dependia da SF-005 e da SF-006. Corrigida em
     `cf9f86e4`: o plano é refeito mais uma vez, e a decisão da equipe libera o arquivo novo que
     nomear. Ainda não vista ao vivo.
347. **[média] SF-006: a spec continuou em segundos depois da tela aprovada em %.**
     - O Arquiteto inventou "75% = 0,50 s".
     - O alinhamento converteu para 33,3%, que o controle não alcança.
     - O Worker mudou o passo do controle para 0,1%.
     - Resultado: dois pedidos de ajuste do fundador.

     Corrigida em `a3518691` (valores no passo do controle) e `bf0e89ac` (ADR-0093: a página é
     desenhada uma vez).
348. **[baixa] A spec.md fica com os critérios antigos.** Os revisados só estão no estado da
     história. Corrigida em `a3518691`: a revisão reescreve os critérios na spec.md.
349. **[baixa] O fundador não consegue falar com uma história sem nota aberta.** Corrigida em `f7c679f5`:
     "Falar com esta história" no card.
350. **[média] A abertura guiada não usa o esqueleto do preset web.** A tarefa 1 da SF-004 gastou
     32 mil tokens e 16 min para escrever 5 arquivos de configuração. Corrigida em `ce050c5a` (ADR-0094):
     o esqueleto do preset é escrito em código na abertura.
351. **[média] Tempo de raciocínio do MiMo.** Ver a seção 1. Medido em `085d7871` (item 7):
     desligar o raciocínio é a alavanca; a rota é decisão do Gustavo.
352. **[baixa] O provedor conta a entrada inflada.** Reportou cerca de 800 mil tokens para uma
     conversa salva de cerca de 25 mil. Só registro: o custo real é a saída de raciocínio.

## 3. Correções verificadas

| Commit | Exercitado? | Funcionou? |
|---|---|---|
| `f360d353` memória da revisão | sim, revisões de spec e plano | sim: a spec da SF-007 passou na 1ª rodada depois do retorno |
| `bd910234` bibliotecas na constituição | sim | em parte: faltava o `jsdom` (`3b83d8da`) |
| `aaa31a09` tokens com unidade | sim | sim |
| `7bbff8b6` corrida da base visual | sim, rodada 2 | sim |
| `cdbc4866`, `820fb590` lockfile | sim | sim: lockfile de 31 KB |
| `4dbd433f` `node_modules` | sim | sim |
| `953e4c04` cor do `dist` | sim | sim |
| `7bb8546d` + `0ef8c77e` verde e parado | sim, SF-004 e SF-007 (×2) | sim, depois do `0ef8c77e` |
| `e51b2717` → `3fa99af3` limite por tempo | sim, SF-004 | sim: parou em 105 min e foi ao Inspector |
| `3fa99af3` mesmo modelo depois do corte | SF-006: só havia o mesmo modelo | conforme o desenho (tentou o mesmo) |
| `3fa99af3` critério inalcançável ao PO | não; resolvido pela instrução do fundador | — |
| `c054bbd2` alinhamento na aprovação | sim, SF-007 (5) e SF-006 (1) | em parte: achados 345 e 347 |
| `e99c1465` texto no teto de custo | sim, SF-004 | sim: o critério 10 foi reescrito |
| `5f0c121b`, `8d7eeb73`, `0a6e1972` `dist` | sim | sim, depois do `0a6e1972` |
| `3b83d8da` dependências das ferramentas | sim | sim: o `jsdom` não voltou na SF-006 nem na SF-007 |
| `cf9f86e4` plano sem arquivos | não | — |
| `13c22dee` teto da conversa retomada | não disparou | — |
| `3e2fe1d4` porta do smoke | não | — |

## 4. A mesma tela em quatro histórias

As quatro histórias desenharam e especificaram a mesma página em paralelo. O custo disso:
- 4 rodadas de perguntas e mais de 3 rodadas de ajuste de tela;
- contratos que divergiram: segundos contra %, dois botões contra um, títulos diferentes;
- SF-007 construída antes das histórias cujos controles usa;
- dois ajustes de entrega na SF-006.

O plano aprovado em 20/11 (itens 1 a 5: um desenho da página por sprint, componentes base, a
reunião marcando a mesma tela, desenho só do bloco novo e fila de construção por página) ataca
exatamente isso.

## 5. Decisões minhas como fundador

Entre 20 e 22/11 tomei 26 decisões. A lista completa vai no relatório ao Gustavo. As principais:
- **Base visual:** escolhi a Roda Quente, por delegação dele.
- **Telas:** aprovei ou ajustei as telas das quatro histórias, sempre puxando para a SF-004
  aprovada. Escolhi Velocidade em %, título "Como ouvir" e um botão Tocar/Pausar.
- **SF-004:** recomeçar só a correção, e não a construção. O critério 10 foi corrigido por
  instrução minha, e dispensei a ADR do `jsdom`.
- **Única decisão de gasto:** liberar +US$ 1,00 no teto da SF-004. Ela foi do Gustavo.
- **SF-006:** dois ajustes, um para a porcentagem ser a velocidade de fato e outro para o passo
  voltar a 5%.

## 6. Oportunidades

1. **A mesma tela** (seção 4): itens 1 a 5 do plano aprovado, antes do sprint 2.
2. **Esqueleto do app por código** (achado 350): item 6.
3. **Teto de raciocínio medido na bancada** (achado 351): item 7. A rota é decisão do Gustavo.
4. **Fidelidade do relatório de entrega** (achado 343): o relatório deve partir do que a
   história fez e da spec, não do resumo de cada passada.
5. **Comparação de telas** (achado 344): o falso "outro estado" e os 19 min por rodada.
6. **Alinhamento de critérios** (achados 345 e 347): converter para valores que a tela aprovada
   consegue mostrar, e reescrever também a spec.md (achado 348).
7. **Nota do Wonka** (achado 342): não recomendar "deixar para depois" quando há histórias
   dependentes esperando.

## 7. Depois do sprint (22/11)

Todos os achados abertos e os itens 1 a 8 do plano aprovado foram feitos:
- Achados 342 a 349: `24db8da1`, `ef68b369`, `b413d7ba`, `a3518691` e `f7c679f5`.
- Itens 1 a 5, a mesma tela: ADR-0093, `bf0e89ac`.
- Item 6, o esqueleto em código (achado 350): ADR-0094, `ce050c5a`.
- Item 7, o raciocínio medido (achado 351): `085d7871`. Com o raciocínio desligado, as 8 chamadas
  mais pesadas do Worker caíram de 5 a 30 min para 3 a 22 s. A rota não mudou: a decisão é do
  Gustavo (`docs/medicao-raciocinio-mimo-2026-11-22.md`).
- Item 8, as tarefas em paralelo: ADR-0095, `9a38df1b`. Fica desligado até ser medido.
