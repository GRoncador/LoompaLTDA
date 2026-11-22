# Medição: raciocínio do MiMo nas chamadas do Worker (item 7, 22/11)

Item 7 do plano aprovado em 20/11: medir um teto de raciocínio por tipo de tarefa na bancada, com os
prompts reais do Worker no S-001 da app-batucada. **Nenhuma rota foi mudada.** A decisão é do
Gustavo.

## 1. O que o fornecedor documenta

Os documentos da Xiaomi dizem:
- O MiMo não tem níveis de esforço: o raciocínio é **ligado ou desligado**.
- Na API de respostas, `reasoning.effort` "none" desliga; qualquer outro nível liga "com
  comportamento idêntico". Isso explica o achado do SP-044 ("low" não freou o MiMo).
- Para chamadas com ferramentas, a Xiaomi **recomenda desligar** o raciocínio, porque ele pode
  deixar instável a saída das chamadas de ferramenta.

Fontes: [deep thinking](https://mimo.mi.com/docs/en-US/quick-start/usage-guide/text-generation/deep-thinking),
[API de respostas](https://mimo.mi.com/docs/en-US/api/chat/responses),
[LiteLLM sobre o MiMo V2.6](https://docs.litellm.ai/blog/mimo_v2_6).

## 2. O que cada provedor aceita (sondagem, 9 chamadas curtas)

| Provedor | Modelo | `reasoning_effort: "none"` | `thinking: disabled` | `reasoning: {enabled: false}` |
|---|---|---|---|---|
| OpenCode Go | mimo-v2.6-flash | desliga (0 tokens) | **não desliga de forma confiável** (19 tokens, 23 s) | desliga |
| OpenCode Go | mimo-v2.6-pro | desliga | desliga | — |
| OpenRouter | xiaomi/mimo-v2.6-flash | — | — | desliga (`effort: none` também) |

`reasoning_effort: "none"` já é um valor que a fábrica sabe enviar, no campo `reasoning_effort` de
cada candidato da rota. Desligar o raciocínio não precisa de código novo: é configuração.

## 3. As chamadas mais pesadas do Worker, repetidas com o raciocínio desligado

Na repetição, as mensagens, as ferramentas, o modelo e o provedor (OpenCode Go) eram os mesmos.
Só mudou `reasoning_effort="none"`. Foram as 4 chamadas mais pesadas do Flash e as 4 do Pro no
S-001, entre 34 chamadas com mais de 25 mil tokens de saída.

| História | Modelo | Gravado: tokens / tempo | Desligado: tokens / tempo | Ação gravada → ação desligada |
|---|---|---|---|---|
| SF-006 | Flash | 46.067 / 12,3 min | 19 / 5,5 s | read_file + tests_covering → read_file |
| SF-004 | Flash | 42.619 / 23,2 min | 28 / 3,2 s | edit_file → run_tests |
| SF-004 | Flash | 38.774 / 17,1 min | 73 / 6,1 s | edit_file → 2× search no `node_modules` do Vite |
| SF-007 | Flash | 38.263 / 5,4 min | 38 / 7,2 s | 2× read_file + search → os mesmos 2× read_file |
| SF-004 | Pro | 84.972 / 28,8 min | 1.010 / 22,4 s | 3× read_file → edit_file (o teste do critério 10) |
| SF-004 | Pro | 83.523 / 27,8 min | 88 / 12,2 s | read_file → 2× read_file do mesmo teste |
| SF-004 | Pro | 79.796 / 30,1 min | 45 / 9,6 s | read_file + search → read_file |
| SF-004 | Pro | 73.098 / 17,5 min | 78 / 9,5 s | read_file + branch_diff → 4× read_file |

- As 8 chamadas terminaram numa chamada de ferramenta válida, sem nenhum corte.
- No total, 2h42 de modelo e 485 mil tokens de raciocínio viraram 76 segundos e 1.379 tokens.
- Em 6 das 8, o raciocínio gravado terminou só em ler arquivos ou buscar.
- No contexto do S-001, o Worker gastou 1.114 minutos em 637 chamadas. O MiMo Pro fez 84
  chamadas em 442 minutos, com média de 15 mil tokens de saída cada.

## 4. O que a medição não diz

- **A qualidade da tarefa inteira.** Uma chamada só mostra a próxima ação. Em uma das 8 (SF-004,
  Flash), a ação sem raciocínio foi procurar no código-fonte do Vite, um tipo de espiral que já
  vimos antes. Em outra, foi direto escrever o teste que destravava a história. Ações diferentes
  não são piores por si, mas também não provam que são melhores.
- **Os outros papéis.** Arquiteto, PO e Inspector julgam em uma chamada só. Ali o raciocínio pode
  valer o preço. Esta medição é só do Worker, que trabalha num laço de ferramentas.

## 5. Opções para o Gustavo decidir (nenhuma aplicada)

1. **Recomendado:** um teste A/B ao vivo no sprint 2, só no Worker. As tarefas do tier 2 rodam com
   `reasoning_effort: "none"` no MiMo Flash e no Pro, e o resto fica igual. Medimos tempo por
   tarefa, voltas do Inspector e entregas aprovadas contra o S-001. Muda a configuração da rota do
   Worker, por isso é decisão sua.
2. Desligar o raciocínio só nas passadas de correção, onde o S-001 perdeu 6 horas. Fica para o caso
   de você preferir não mexer nas tarefas do plano.
3. Não mudar nada, e só registrar.

O script da medição está em `scripts/bench_thinking_off.py <pasta da fábrica> <n> <saída.json>`.
Ele roda de novo com qualquer fábrica que tenha traces.
