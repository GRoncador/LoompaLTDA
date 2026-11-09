# Acompanhamento do SP-045 — tamagotchi-retro (09/11/2026)

Sprint de comparação: a SF-064C, retirada no SP-044 na T6 de 7, recomeçou do zero como **SF-064D**
no código novo (`e475d6f` tiers, `ff6936f` raciocínio colado, `1b24abd`). **1 de 1 entrega.**

**SF-064D entregue por US$ 0,60 a preço de tabela** (CONCERNS, só duplicação em código de teste).

| Tentativa | Sprint | Custo | Desfecho |
|---|---|---|---|
| SF-064 | SP-043 | US$ 0,77 | cancelada para corrigir a fábrica |
| SF-064B | SP-044 | US$ 0,22 | descartada no recomeço (tela cortada) |
| SF-064C | SP-044 | US$ 0,72 | retirada na T6 de 7, sem entregar |
| **SF-064D** | **SP-045** | **US$ 0,60** | **entregue** |

A mesma história ficou **17% mais barata que a SF-064C**, e desta vez chegou ao fim; a SF-064C
parou antes da última tarefa. A maior entrada de uma chamada do Worker caiu de 445 mil para 156 mil
tokens. Chamadas acima de 150 mil foram 1, contra 15 na SF-064C. Respostas de 10 mil tokens ou mais
caíram de 20 para 10.

Relógio: 7h28, das 15:11 às 22:39 (UTC). Desse tempo, 1h43 foi a história esperando a minha
primeira resposta, antes de eu começar a acompanhar. O modelo trabalhou 313 minutos.

## 1. Custo

**Por papel:**

| Papel | Custo | Chamadas |
|---|---|---|
| Worker (MiMo Flash) | US$ 0,28 | 151 |
| Worker (DeepSeek, tarefas simples) | US$ 0,03 | 20 |
| UX — **visão (MiMo Pro)** | **US$ 0,11** | 4 |
| UX — desenho (MiMo Flash) | US$ 0,08 | 41 |
| Architect | US$ 0,05 | 29 |
| PO, Analyst, Inspector | US$ 0,05 juntos | 22 |
| Compliance, Deployer, Diretor | US$ 0,004 | 8 |

Composição: entrada nova 47%, cache 8%, saída 45%. Cache de 90%.

**Onde foi o dinheiro que não virou produto** (cerca de US$ 0,15 a US$ 0,25 dos US$ 0,60):

| Trecho | Custo | Tempo | O que rendeu |
|---|---|---|---|
| Desenho em 3 tentativas (UX inteira) | US$ 0,19 | 1h11 | 1 tela; a 1ª tentativa não entregou nenhuma (290) |
| Consolidação de cópias | US$ 0,06 | 53 min | nada: 3 cópias antes, 3 depois (288) |
| T2 bloqueada pela cerca dos testes antigos | US$ 0,04 | 33 min | levou a 2 tarefas encaixadas (294) |
| Corte dos testes escritos a mais | US$ 0,02 | 14 min | 781 → 639 linhas, ainda mais de 5× o produto (287) |

## 2. Raciocínio colado pelo provedor (medição nova da `ff6936f`)

Rodadas medidas: 252. Para o Worker:

| Entrada da rodada | Rodadas | Enviado pela fábrica (média) | Colado pelo provedor (média) | Parte colada |
|---|---|---|---|---|
| 30-60k | 35 | 50 mil | 1,5 mil | 3% |
| 60-100k | 77 | 69 mil | 8,6 mil | 11% |
| 100k+ | 53 | 78 mil | 37 mil | 32% |

O maior total foi 156 mil tokens, com até 92 mil colados. A proteção de 80% da janela (cerca de
840 mil) não disparou, como esperado. O raciocínio colado entra quase todo pelo cache, então o
limite fica onde está. A medição fica no arquivo de trace de cada história. O trace do painel não
mostra esses dois campos da rodada (295).

## 3. Achados (numeração global, a partir do 287)

| # | Achado | Gravidade | Situação |
|---|---|---|---|
| 287 | O Worker escreveu de novo testes demais (781 linhas para 114 de produto) e teve de cortar. A `3c4e7c5`, que dá o limite ao Worker desde o início, não evitou: é o mesmo achado da T2 do SP-043 (929/146). Depois do corte ficaram 639 linhas, ainda mais de 5× o produto | média | não corrigida |
| 288 | A consolidação de cópias levou 53 min e US$ 0,06 e terminou como começou (3 → 3). Uma passada que não reduz nada deveria parar cedo | média | não corrigida |
| 289 | O espaço de visão (MiMo Pro) custou US$ 0,11, 18% da história, em 4 chamadas. Duas delas só leram as imagens atuais da página e escreveram 14,5 mil e 7,7 mil tokens | média | escolha do fundador (tela de modelos) |
| 290 | A 1ª tentativa de desenho levou 20 min e não entregou nenhuma tela. O desenho inteiro precisou de 3 tentativas | média | não corrigida |
| 291 | Texto ao fundador: "Reorientar o próprio um arquivo do projeto". O filtro trocou um caminho por "um arquivo do projeto" no meio da frase | baixa | não corrigida |
| 292 | O relatório de entrega diz que o destaque aparece "logo ao entrar na página do guia"; na verdade aparece na página inicial, abaixo do link | baixa | não corrigida |
| 293 | Na 1ª passada do Inspector, a checagem de design comparou 0 telas com a aprovada (`compared: 0`) | baixa | a conferir |
| 294 | A cerca do plano recusou 3 testes antigos que listam os elementos da página. A T2 bloqueou por 33 min e precisou de 2 decisões do time (T6, T7). A checagem do plano pegou um registro desses (`ciclo_imports`) mas não os outros | média | não corrigida |
| 295 | O trace do painel não mostra `sent_tokens` e `provider_tokens` da rodada, só o arquivo de trace | baixa | não corrigida |

## 4. Correções verificadas

| Commit | Exercitada? | Funcionou? | Evidência |
|---|---|---|---|
| `ff6936f` medição por rodada | sim | sim | 252 rodadas com enviado × colado |
| `ff6936f` proteção de 80% da janela | não (máximo de 156 mil) | — | esperado |
| `e475d6f` tiers em COMPLEX | não | — | a história ficou STANDARD |
| `097fd22` tela inteira ao Arquiteto | sim | sim | o plano não reabriu a spec |
| `3c4e7c5` limite de testes ao Worker | sim | **não** | 287 |
| ADR-0086 `read_document` | sim | sim | 11 usos |

## 5. Decisões minhas como fundador

- **Parte adiada pela spec** (reorientar o guia pelas contagens): escolhi criar um card. Era a
  opção recomendada e mantinha o escopo igual ao da SF-064C.
- **Telas:** aprovei. A linha aparece abaixo do link, no computador e no celular, e o visor mostra
  as barras; na SF-064C ele tinha vindo vazio.
- **Entrega:** aprovei depois de rodar `node --test tests/foco_cuidados.test.js` (14 de 14) e
  conferir no `index.html` que a linha nasce oculta logo abaixo do link.

## 6. O custo está normalizado?

Melhorou, e as correções do SP-043 e do SP-044 funcionaram no que mediam: nenhum histórico
reescrito, nenhuma espiral de 445 mil e a entrega concluída. Mas US$ 0,60 por uma linha de texto
ainda é caro. Cerca de um terço desse valor foi para trechos sem resultado (§1). Por retorno:

1. **Espaço de visão (289):** US$ 0,11, 18% da história. Decisão do Gustavo: trocar o modelo, ou
   limitar a leitura à medida.
2. **Desenho em 3 tentativas (290):** US$ 0,19 para uma tela.
3. **Consolidação sem resultado (288):** parar a passada que não reduz nada.
4. **Testes demais (287 e 294):** o limite não é respeitado na escrita. Ver também "testes por
   velocidade" no PLANO.
