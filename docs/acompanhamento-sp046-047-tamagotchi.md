# Acompanhamento do SP-046 e SP-047 — tamagotchi-retro (10/11/2026)

Sprint curto para verificar a ADR-0087 (fluxo de telas enxuto), as rotas por provedor e o custo
depois das correções de novembro. Ficou em dois sprints: o SP-046 foi encerrado para corrigir a
fábrica, e a SF-066 recomeçou do zero no SP-047 como **SF-066B**, para comparar.

| Card | Sprint | Rota | Custo (tabela) | Do plano Go | Relógio | Desfecho |
|---|---|---|---|---|---|---|
| SF-067 · texto do link da página Sobre | SP-046 | código, sem telas (mudança pequena) | **US$ 0,045** | US$ 0,006 | 23 min | entregue |
| SF-066 · guia de cuidados pelas contagens | SP-046 | código + telas | US$ 0,48 (US$ 0,027 pagos na OpenRouter) | US$ 0,079 | 7h20 | recomeçada como SF-066B |
| **SF-066B** (a mesma história) | SP-047 | código, sem telas (mudança pequena) | **US$ 0,14** | US$ 0,022 | **1h31** | entregue |

Comparação: a SF-064D (SP-045), uma linha de texto, custou US$ 0,60 em 7h28. Duas mudanças do
mesmo porte custaram agora US$ 0,045 e US$ 0,14, com cache de 85% a 90%.

## 1. Custo

**SF-066 × SF-066B, por papel (US$ a preço de tabela):**

| Papel | SF-066 | SF-066B | O que mudou |
|---|---|---|---|
| Worker | 0,316 (63 chamadas, entrada máxima de 542 mil) | 0,097 (69 chamadas, máxima de 97 mil) | o corte de testes terminou em 18 min (296) |
| UX (desenho + visão) | 0,098 (60 chamadas, 70 min) | 0,001 (1 chamada) | mudança pequena, sem telas (ADR-0087 item 6) |
| Analyst (spec) | 0,035 (3 versões) | 0,018 (2 voltas, as duas por falso positivo, 298) | |
| Architect | 0,019 | 0,013 | |
| Product Owner | 0,012 | 0,012 | revisões de spec com cerca de 10 mil tokens de saída cada |

**Visão:** 5 chamadas na SF-066, US$ 0,004 no MiMo Flash pelo Go. No SP-045, o espaço de visão
custou US$ 0,11 (MiMo Pro, descrevendo as imagens atuais). A ADR-0087 item 4 e a troca do modelo
eliminaram esse custo.

**Plano Go:** a SF-066B usou 0,24% do limite mensal do MiMo Flash. No ritmo de hoje, uma
história desse porte cabe umas 400 vezes no mês. O consumo de todas as fábricas está em 40% do
mês e 80% da semana (`loompa costs`).

## 2. Achados (numeração global, a partir do 296)

| # | Achado | Gravidade | Situação |
|---|---|---|---|
| 296 | Corte de testes sem meta. A mensagem dizia "505 linhas de teste para 4 de produto (mais de 6×, ou mais de 800)". O limite real (menos de 300) não aparecia, e pela letra a meta era 24 linhas, impossível. O Worker cortou 505 → 480 → 400 → 324 → 311 durante 4h20 numa passada só, sem saber que estava a 12 linhas da meta. Cada volta pensava de 15 a 96 mil tokens (uma bateu no teto de 96 mil e foi descartada), e o raciocínio colado pelo MiMo levou a entrada de 38 mil a 503 mil | alta | corrigida `2a95d3e`, **verificada** na SF-066B |
| 297 | A higiene chamava de "só espaço em branco; reverta" uma troca de posição de blocos: comparava todas as linhas adicionadas com todas as removidas. Gerou uma passada de autoverificação desperdiçada na SF-066 e outra na SF-066B (de 2 a 4 min cada; o Worker, com razão, não reverteu) | média | corrigida `66877bc` (ainda não vista ao vivo) |
| 298 | A checagem de frase cortada reprovou "…mudam de posição entre si." e "…reprova qualquer uma.": "si" e "uma" estão na lista de conectivos, e o ponto final era ignorado. Foram 2 voltas de spec na SF-066B | baixa | corrigida `733e90f` |
| 299 | As fotos da página construída que acompanham uma mudança pequena (`built-change.*.png`) eram recusadas pelo painel, e a Caixa de Entrada mostrava a imagem quebrada | média | corrigida `3423586`, **verificada** (HTTP 200; fotos da SF-066B abrem) |
| 300 | O texto de aprovação das telas levou ao fundador os problemas do revisor em inglês ("missing (not among the delivered pictures): The story SF-066 is about…"). Só os problemas de layout são traduzidos (`design_gate.py`). O 291 também se repete ("reorienting um arquivo do projeto") | média | não corrigida |
| 301 | A spec da SF-066B recomendou criar um card para a parte deixada de fora, que é a mesma parte que já tinha virado a própria SF-066 (adiada pela SF-064D). Aceito, isso viraria um ciclo de adiamentos. Uma história que já é a parte adiada de outra deveria resolver o conflito, e não adiar de novo | média | não corrigida |
| 302 | As opções dessa pergunta (criar card / fazer dentro / deixar de fora) não trazem a saída que o próprio texto descreve ("manter o guia igual para todos e reordenar de forma fixa"). Tive de escrevê-la à mão | baixa | não corrigida |
| 303 | A spec da SF-066 pediu ao fundador os "totais de cuidados esquecidos" para fixar a ordem: são números que não existem, porque a contagem fica no aparelho de cada jogador. Isso criou uma dependência de dados inexistentes | média | não corrigida |
| 304 | A UX da SF-066 desenhou na rodada 1, em 3 tentativas, só a linha da página inicial e não a página do guia, que é o centro da história. A revisão apontou a falta nas 3 vezes, sem convergir. Na rodada 2 houve um laço (`<link rel='x' href=` 87 vezes) e uma queda para a Xiaomi direta sem saldo (402). O desenho somou 70 min | média | não corrigida |
| 305 | Na reunião, "cancelar o sprint" e "recomeçar a SF-066" no mesmo rascunho: o cancelamento devolveu a SF-066 ao backlog e o recomeço foi descartado sem aviso (`restarted: []`) | baixa | não corrigida |
| 306 | O PO propôs um card "D1" (pré-requisito das contagens, que já existem). Eu recusei, saiu do sprint, e mesmo assim foi criado no backlog como SF-068. Contraria "nenhum card sem o fundador pedir" | média | não corrigida |
| 307 | Iniciar um sprint soltou a esteira, que estava pausada: a SF-066 retomou por 30 s até eu pausar de novo (nenhuma chamada gasta) | baixa | não corrigida (a decidir: pausa vale até o fundador soltar?) |
| 308 | A spec da SF-066B acrescentou um critério não pedido (empilhar os cartões no celular). Inofensivo, mas foi além do pedido | baixa | não corrigida |
| 309 | O texto do PM na reunião diz "Último sprint (SP-045): … US$ 0,00": o custo pelo plano aparece como zero, em vez do preço de tabela ou do uso do plano | baixa | não corrigida |
| 310 | O texto do PO citou a SB-017 (entregue em 02/11) como item do sprint; o rascunho real não a tinha | baixa | não corrigida |

## 3. Correções verificadas

| Commit | Exercitada? | Funcionou? | Evidência |
|---|---|---|---|
| `5382bc2` ADR-0087 item 6, mudança pequena sem telas | sim (SF-067, SF-066B) | sim | UX em 8 s, `design.skipped: small`; foto da página construída na entrega |
| `5382bc2` item 1, trecho na página viva | sim (SF-066) | sim | `design.live`; visor intacto na foto (o defeito 304 é de outra natureza) |
| `5382bc2` item 3, tentativa corrige a anterior | sim (SF-066 rodada 2) | sim | a UX leu `last-try/` |
| `5382bc2` item 4, sem descrição em prosa | sim | sim | visão a US$ 0,004 (SP-045: US$ 0,11) |
| `f842618` registros do plano | não | — | nenhuma cerca no caminho |
| `e34e3fd`/`8d1a515` rotas e custo por provedor | sim (rota) | sim | todas as chamadas no Go primeiro; quedas: Go cortado → Xiaomi 402 → OpenRouter |
| `6981415` custo medido em todos os usos | sim | sim | chamadas do plano a preço de tabela em `usage` |
| `ff6936f` proteção de 80% da janela | não | — | máximo de 542 mil, abaixo de 80% da janela |
| `2a95d3e` meta do corte de testes | sim (SF-066B) | **sim** | 335 → 208 linhas e parou: 18 min, 10 chamadas, 38,7 mil de saída, US$ 0,023 (SF-066: mais de 4h20, 25 chamadas, mais de 650 mil) |

## 4. Decisões minhas como fundador

- **Pedi a SF-067** (troca de texto) para ter um caso de mudança pequena. Aprovei depois de ver as
  fotos no computador e no celular.
- **Totais da SF-066:** respondi que não há números reais e fixei a ordem Alimentar, Banho,
  Brincar e Dormir.
- **Telas da SF-066, rodada 1:** pedi ajuste (faltava a página do guia). Rodada 2: aprovei.
- **SF-066 parada no corte de testes:** com o aval do Gustavo, pausei, corrigi (`2a95d3e`),
  encerrei o SP-046 e recomecei a história como SF-066B no SP-047, com um motivo neutro
  ("refazer para comparar"), para não influenciar os agentes.
- **Parte deixada de fora na SF-066B:** "fazer dentro desta história", com a mesma ordem fixa.
- **D1 recusado:** as contagens já existem (SF-062/SF-063). A SF-068 ficou no backlog contra a
  minha recusa (306) e deve ser retirada.
- **Entrega da SF-066B:** aprovei. Ordem certa, página íntegra no celular.

**Não baixei o teto de saída por chamada (96 mil).** Em 30.485 chamadas do Worker, só 1% passa
de 24 mil tokens. Mas o Haiku passa de 42 mil em 5% das chamadas e de 89 mil em 1%, e o MiMo Pro
de 37 mil em 1%. Um teto menor cortaria chamadas normais dos modelos verbosos, e cada corte
recomeça a chamada em outro provedor sem o cache. A causa estava na mensagem (296), não no teto.

## 5. O custo está normalizado?

**Sim, para histórias desse porte.**
- Uma troca de texto custou US$ 0,045 em 23 min, e a reordenação do guia US$ 0,14 em 1h31.
- Isso é de 4 a 13 vezes menos que a SF-064D (US$ 0,60).
- O cache ficou entre 85% e 90%, e o custo de visão praticamente sumiu.
- Pelo plano, é cerca de 0,2% do limite do mês por história.

O que ainda pesa, por retorno:

1. **Testes escritos demais e depois cortados.** Na SF-066B, a passada de corte custou 18 min e
   US$ 0,023. Hoje o Worker só recebe a meta depois de escrever. Se a mesma meta (`trim_target`)
   viesse no enunciado da tarefa que escreve os testes, o corte deixaria de existir.
2. **Revisões de spec verbosas.** O PO escreve cerca de 10 mil tokens de saída por revisão (SF-066B:
   28 mil em 5 chamadas, 16 min). A spec de uma troca de texto levou 7 min (SF-067).
3. **Telas de uma página que não está entre as imagens atuais (304).** A UX desenhou a página
   errada 3 vezes. A rodada de telas só tinha fotos da página inicial (`current/`: home e
   returning); o guia não estava entre elas.
4. **Medir de novo durante o corte.** Só se a meta escrita (296) não bastar para algum modelo:
   encerrar a passada assim que o tamanho ficar abaixo da meta.
5. **Xiaomi direta sem saldo na ordem de queda.** Duas quedas deram 402 e pausaram o provedor por
   30 a 60 min. A ordem das rotas é decisão do Gustavo; fica o registro.

Correções que estão no código e não foram vistas ao vivo: `66877bc` (297) e `733e90f` (298).
