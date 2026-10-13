# Fase 20 — linha de base (plano 20.0)

Medida em 13/10/2026, antes de qualquer mudança da fase, com
`scripts/linha_de_base_fase20.py` sobre as duas fábricas reais (`.loompa/state.db` em modo
somente leitura). A mesma conta é refeita no 20.18 para julgar a fase. As definições estão no
cabeçalho do script.

## Devolução por revisão

| Revisão | Tamagotchi: aprovadas / devolvidas (taxa) | contas: aprovadas / devolvidas (taxa) |
|---|---|---|
| Inspector (veredito FAIL) | 92 (42 com ressalvas) / 21 (19%) | 31 (15 com ressalvas) / 23 (43%) |
| Spec (PO) | 45 / 12 (21%) | 18 / 5 (22%) |
| Plano (Architect) | 24 / 1 (4%) | — |
| Pesquisa | 7 / 5 (42%) | — |
| Documento | — | — |
| Compliance | — | — |

Tamagotchi: 113 veredictos do Inspector, igual ao que o plano de 13/10 já dizia.
Documento e compliance ainda não têm história nas duas fábricas.

## Proporção teste × produto

| Fábrica | Teste (linhas) | Produto (linhas) | Proporção |
|---|---:|---:|---:|
| Tamagotchi | 25.004 | 4.740 | 5,3× |
| contas | 6.367 | 1.469 | 4,3× |

As regras atuais controlam o tamanho por história (aviso acima de 5×, corte acima de 6×); nenhuma
pede reaproveitamento.

## Helpers de teste duplicados (definidos em 3 ou mais arquivos)

- Tamagotchi: `criarArmazenamentoFake` 19 arquivos, `criarAgendadorFake` 10, `criarBotaoFalso` 10,
  `montarCenario` 9, `payloadDe` 8, `criarCanvasFalso` 7, `renderizar` 6, `observarRenderizacoes` 6.
- contas: `data_dir` 3, `_registrar` 3, `_definir_limite` 3 (sem `conftest.py`).

## Custo do Kaizen por classe

Classificação **por palavras do título** (heurística do script; a leitura manual de 13/10 é a
referência, e a classe muda com a amostra). Os números são a foto, não a verdade de cada card.

| Fábrica | Cards | Produto | Teste | Fluxo | Custo total |
|---|---:|---|---|---|---:|
| Tamagotchi | 56 (26 entregues, 25 cancelados, 5 no backlog) | 18 cards, US$ 3,36 | 29 cards, US$ 1,68 | 9 cards, US$ 0,23 | US$ 5,28 |
| contas | 36 (2 entregues, 30 cancelados, 4 no backlog) | 13 cards, US$ 0,00 | 20 cards, US$ 0,34 | 3 cards, US$ 0,00 | US$ 0,34 |

Custo por origem na tamagotchi: brainstorm US$ 5,85 (29 histórias), Kaizen US$ 5,28 (56), fundador
US$ 4,94 (28). A leitura manual de 13/10 dizia: cerca de 9 defeitos reais do produto, 12 sobre os
próprios testes, o resto de fluxo, entre os 26 entregues.

## Aprendizados

- Tamagotchi: `learnings.md` com 231 linhas e 69 KB, só cresce. Na tabela: 65 oportunidades, 27
  débitos técnicos, 18 bugs, 6 arquiteturas, 16 resoluções.
- contas: `learnings.md` com 99 linhas e 21 KB. Na tabela: 33 oportunidades, 12 débitos, 6
  resoluções, 2 arquiteturas.

## O que esta linha não mede ainda

- Revisões de documento e compliance (sem história nas duas fábricas).
- Mutação e cobertura: não existe medição de qualidade dos testes (entra no 20.18).
- Custo do Kaizen por fase do cartão: só o custo do próprio card; o custo de triagem do PO não é
  separado.
