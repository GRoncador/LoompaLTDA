# Acompanhamento do SP-030 — Tamagotchi retrô (25–27/10/2026)

Sprint montado e acompanhado no papel de fundador (`/founder-sprint`), pela API do painel, com as
três partes em que a S-072 (Edição Colecionador) foi dividida: SF-036 (sprites das três espécies),
SF-037 (seis carcaças pintadas no ovo) e SF-038 (escolher espécie e carcaça ao começar). Objetivo
técnico: ver ao vivo a correção 146 (grooming vê os cards do rascunho, `bca94cf`), a previsão de
custo por história (p90, `0c66f05`) e a vaga de teste do Haiku.

**Resultado:** 1 de 3 entregue. SF-037 entregue e aprovada; SF-036 tirada do sprint pelo fundador a
US$ 8,32 sem terminar (teto combinado com o Gustavo: US$ 8); SF-038 saiu junto (depende da SF-036).
US$ 12,10 no sprint, 707 chamadas. O sprint fechou pela reunião C-085, com a linha pausada.

| Card | Rota | Custo | Desfecho |
| --- | --- | --- | --- |
| SF-037 carcaças pintadas no ovo | code com tela | US$ 3,02 | entregue: 3 rodadas de tela, 1 refazer de telas, 1 conflito de critério resolvido pelo fundador |
| SF-036 sprites das três espécies | code com tela | US$ 8,32 | **devolvida ao backlog**; T5 (redesenhar o Dragão) custou US$ 5,10 em ~10 h sem terminar |
| SF-038 escolher espécie e carcaça | code com tela | US$ 0,76 | devolvida ao backlog junto (depende da SF-036); parou no plano |

## 1. Correções verificadas

| Correção | Exercitada? | Funcionou? | Evidência |
| --- | --- | --- | --- |
| 146 grooming vê o rascunho (`bca94cf`) | sim | **sim** | C-083: o PO reconheceu as partes da S-072 no rascunho e não as chamou de ausentes |
| Previsão de custo p90 (`0c66f05`) | sim | **sim** | SF-037 pausou em US$ 2,14 > p90 US$ 2,08 (13 entregas parecidas) |
| Refazer telas aprovadas (`5362207`, nova no sprint) | sim | **sim** | resposta `redesign` → design rodada 3 → aprovada → direto para `test` (sem replanejar) |
| Palavras vencem o "guide" do Master (`83a66c7`, nova) | sim | sim | "atualizar a referência visual" virou `redesign`, não guia para o Worker |
| Rota sem saldo cai na próxima (152) | sim | sim | Xiaomi 402 → OpenRouter, sem parar |
| Vaga de teste do Haiku | sim | — | 27 chamadas, US$ 1,02, todas na T5 da SF-036; ver 160 |

## 2. Falhas e oportunidades

- **[154 — alta, corrigida `1a7b37b`]** O Worker recebia o HTML da tela aprovada cortado em 12 000
  caracteres. Na SF-036 o pet era um SVG de 201 quadradinhos entre os caracteres 5 626 e 16 465: o
  corte caía no meio do Dragão, sem aviso. A pergunta da equipe ("a tela aprovada está cortada antes
  dos pixels do pet") era verdadeira; eu, como fundador, respondi que não estava (olhei o PNG) e
  descrevi o Dragão em palavras. O Worker redesenhou por texto, foi reprovado pela comparação e
  gastou US$ 5,10. Agora vai inteiro até 40 000 caracteres (Arquiteto 30 000) e um corte diz onde.
- **[155 — alta, corrigida `cee92a4`]** A compactação do histórico apagava o texto de escritas
  antigas pelos nomes `new_string`/`old_string`, mas o `edit_file` usa `old`/`new`. Edições de grade
  de pixels de 40–90 mil tokens ficavam inteiras: a T5 foi de 126 mil a 640 mil tokens de entrada por
  chamada (orçamento: 64 mil). Quase todo o custo do xiaomi na T5 foi reler o próprio histórico.
- **[156 — média, corrigida `6fa6712`]** A UX via só fotos da página atual e reescrevia o HTML/CSS
  de memória: ovo redondo na SF-036, barras do LCD sumidas na rodada 1 da SF-037, layout diferente
  (apelido, título, botões). A comparação depois apontava diferenças que o produto não tinha. Agora
  a captura guarda o HTML montado pelo navegador e a UX parte dele.
- **[157 — média, não corrigida]** O fundador não tem como adiar ou cancelar uma história **em
  andamento** pelo painel, só por pergunta no inbox ou por uma Sprint Meeting ("ajustar o sprint em
  andamento") com a linha pausada. Funcionou (C-085), mas é um caminho escondido; um "Deixar para
  depois" no card ajudaria.
- **[158 — média, não corrigida]** Conflito de exigências na SF-037: a mensagem dizia "você decide
  qual exigência vale", mas as opções eram só tentar de novo, adiar ou cancelar. A decisão foi pelo
  texto livre ("vale a tela aprovada; troque o critério 'formato redondo'"); deu certo. A origem do
  critério "formato redondo" é o mesmo desenho que não partia da página real (156).
- **[159 — baixa, não corrigida]** A mensagem de entrega da SF-037 dizia "as imagens abaixo mostram
  a página" e veio sem imagem (`screens: []`). Conferi pelo diff do CSS.
- **[160 — média, não corrigida]** Saídas enormes por chamada: Haiku ~62 mil tokens de saída por
  chamada na T5, 3 chamadas cortadas por tamanho (96 000); xiaomi até 86 mil. O modelo reescreve
  grades inteiras de pixels em vez de editar trechos. Vaga de teste do Haiku: sem conclusão (uma
  tarefa só, e ela sofria de 154/155).
- **[161 — baixa, não corrigida]** Provedor lento: xiaomi/mimo-v2.6-pro a 7–30 tokens/s pela
  OpenRouter. A T2 da SF-036 levou ~9 h (US$ 1,89) só por isso. Custa tempo, não dinheiro.
- **[162 — baixa, não corrigida]** Referência da SF-037 usava formato de jogo salvo e estilos
  antigos; nota de bloqueio afirmou "decisão anterior continua pendente" sem estar.
- **[163 — baixa, não corrigida]** Falhas de rede (`ConnectError`) e um Gemini que respondeu
  `tool_calls` vazio num passo de JSON: caíram na rota seguinte sem parar.

## 3. Decisões do fundador (tomadas por mim, registradas)

- SF-037: perguntas antes das telas com as respostas padrão; rodada 1 ajuste (barras), rodada 2
  aprovada; "corrigir a leitura do jogo salvo antigo" autorizado; telas refeitas com a página de
  hoje (rodada 3 aprovada); conflito: vale a tela aprovada; entrega aprovada.
- SF-036: telas aprovadas (Dragão adulto); pergunta da arte → descrição em texto (errada em
  premissa, ver 154); depois de US$ 6,18 o Gustavo autorizou até US$ 8; a US$ 8,09 linha pausada e
  SF-036 + SF-038 tiradas do sprint (C-085).
- SF-038: perguntas com as respostas padrão; rodada 1 ajuste, rodada 2 aprovada.

## 4. Custos e tempo

US$ 12,10 em 707 chamadas. Por papel: Worker 9,74 · UX 1,43 · Arquiteto 0,45 · Produto 0,30 ·
PO 0,11. Por modelo: xiaomi/mimo-v2.6-pro 8,90 (588 chamadas) · gpt-6.1-sol 1,47 · Haiku 1,02 ·
gemini-3.8-flash 0,70.

SF-036 sem a T5 teria ficado em ~US$ 3,2, perto do previsto (US$ 2,08 + a T2 lenta).

## 5. Oportunidades

- Custo: 154 e 155 juntos explicam ~US$ 4 dos US$ 8,32 da SF-036.
- Interrupções: 156 removeria a maioria das rodadas de ajuste de tela e do conflito da SF-037.
- Tarefas de sprite: pedir edições por trecho (uma linha da grade) em vez de reescrever a grade.
- Um botão "Deixar para depois" no card em andamento (157).

## 6. Próximos passos

- Refazer SF-036 + SF-038 num sprint curto para ver 154–156 ao vivo.
- Pergunta aberta do PO para o Gustavo: a compra da Edição Colecionador (R$ 14,90) vem antes ou
  depois do lançamento público?
- A/Bs seguem esperando significância.
