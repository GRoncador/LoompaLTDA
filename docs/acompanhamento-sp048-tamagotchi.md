# Acompanhamento do SP-048 — tamagotchi-retro (11/11/2026)

Sprint enxuto para ver ao vivo a auditoria dos prompts (`a794375..1335423`): higiene de Worker,
Inspector, Architect, SIMPLE, AMEND, perguntas do UX, Spec e revisão do PO; o parágrafo de testes
enxuto do Architect; o SIMPLE só nomeando os helpers; e o juiz com as regras da constituição.
Também as correções de 11/11 ainda não vistas: tamanho dos testes em número antes de escrever,
correções na conversa da tarefa e a última tarefa ouvindo as cópias da história (`8cefcaf`,
`a3615e3`, `08969c4`).

Rota de modelos: a do Gustavo, intocada. Quando o limite semanal do OpenCode Go acabar, o
roteador passa ao próximo candidato do tier (ver seção 4).

| Card | Rota | Custo (tabela) | Do plano Go | Pago | Relógio | Retrabalhos | Desfecho |
|---|---|---|---|---|---|---|---|
| SF-069 · atalhos de teclado no Como jogar | código, SIMPLE, sem telas | **US$ 0,128** | US$ 0,109 | US$ 0 | 1h34 | 2 | entregue |
| SF-070 · contagem para o aniversário de adoção | código, STANDARD→COMPLEX, sem telas | **US$ 0,570** | US$ 0,975 | US$ 0 | 4h22 | 10 | entregue |

Tudo passou pelo plano Go: US$ 0 pago. O MiMo Pro pesa 3,9× na cota, por isso o SF-070 usou mais
cota (US$ 0,975) do que custaria a preço de tabela.

**Comparação com histórias do mesmo porte:**
- **SF-069:** US$ 0,128 em 1,6 h. A SF-066B custou US$ 0,144 em 1,5 h; a SF-067, uma troca de texto,
  US$ 0,045 em 0,4 h.
- **SF-070:** terminou como COMPLEX, com 12 critérios, 10 tarefas e 1,1 mil linhas. Custou US$ 0,57 em
  4,4 h. As COMPLEX anteriores custaram US$ 5,18 em 20 h (SF-060B) e US$ 5,21 em 45 h (SB-018), e a
  SF-062 levou 31 h. As STANDARD custaram US$ 0,28 em 3,6 h (SF-065B) e US$ 0,51 em 7,5 h (SF-064D).

**Veredito:** o SF-070 custou uma fração das COMPLEX anteriores e ficou na faixa das STANDARD. O
SF-069 empatou com a SF-066B e ficou pior que a SF-067. O retrabalho dos dois veio do fluxo da
fábrica (achados 311, 319, 320, 321), não dos prompts.

## 1. Custo e tempo

**Onde foi o tempo do SF-070 (4h22):**
| Etapa | Tempo |
|---|---|
| Spec, em duas rodadas | 15 min |
| Telas puladas (mudança pequena), contando as fotos da página atual | 8 min |
| Plano, em duas rodadas, mais o Pre-flight | 33 min |
| Seis tarefas do plano | 1h55 |
| Tarefa 7, inútil (achado 319) | 24 min |
| Tarefa 8, inútil, e a decisão de equipe | 6 min |
| Tarefa 9 e a cópia travada (achado 320) | 10 min |
| Tarefa 10, que juntou as cópias | 21 min |
| Revisão, correção e 2ª revisão (achado 321) | 18 min |

Cerca de 1h15 do total veio de defeitos já corrigidos.

**SF-069 (1h34):** a primeira chamada do juiz levou 20,5 min (achado 316). A cadeia da cópia levou
~43 min (achado 311). O resto foi dentro do esperado: spec em 6 min, plano em 6 min.

**Por papel, a preço de tabela:**
- **Worker:** US$ 0,086 no SF-069 (42 chamadas) e US$ 0,096 no SF-070 (64 chamadas).
- **Architect:** US$ 0,011 e US$ 0,091. No SF-070, o tier 1 caiu para o MiMo Pro: diagnóstico,
  emendas e decisão de equipe.
- **Inspector:** US$ 0,014 no SF-069, pela chamada de 40 mil tokens.

## 2. Achados (numeração global, a partir do 311)

311. **[média] Juntar cópias com arquivos que a história não pode tocar.** Corrigida em `5ac8e30`.
     - **O que aconteceu na SF-069:** a checagem de pronto mandou "faça toda cópia chamar a parte
       comum". A gêmea de uma cópia estava em `tests/como_jogar.test.js`, fora das rotas do plano.
     - **A cadeia:**
       - o Worker levou a sua metade para um helper novo;
       - a consolidação ficou 20 min em `blocked`, sem escrever nada;
       - o juiz reprovou o helper por repetir o arquivo intocado;
       - a correção levou mais 16 min.
     - **A correção:** só se pede para juntar a cópia cuja gêmea a história pode escrever. A outra
       fica registrada, como a higiene já dizia.
     - **No SF-070:** as cópias eram de `tests/festa.test.js`, que o Pre-flight pôs nas rotas, então
       juntar era possível e o pedido foi feito, como deve ser.
312. **[baixa] O PO disse "SF-068 retirado do backlog" antes do botão do fundador.** O rascunho
     não tinha a retirada; ela só vale pelo botão da reunião. Corrigida em `9f210ad`: o contrato da reunião
     manda dizer o que propõe, nunca que já retirou.
313. **[baixa] O PM disse que a SF-060B "já está esperando no backlog".** Ela foi entregue em
     08/11. No material, as entregues vinham dentro da seção "## Backlog". Corrigida em
     `9f210ad`: as entregues viraram uma seção própria ("Already delivered, not in the backlog").
314. **[média] As imagens da entrega mostram outra página.** Corrigida em `26ee833`.
     - A SF-069 mudou `/como-jogar.html`, e as fotos de 1280 e 390 px são da página inicial (a
       escolha do ovo).
     - Mesmo assim, o relatório diz "as imagens abaixo mostram a página como ela abriu".
     - O fundador não vê a mudança sem abrir o ramo. Aconteceu de novo no SF-070.
     - **A causa:** a foto do ponto da mudança foi tirada na 1ª revisão. O smoke da 2ª revisão
       limpou a pasta, e o resultado de desenho reaproveitado não a devolveu. Agora devolve.
     - Quando só sobram as fotos de primeira visita, a nota diz isso.
315. **[baixa] O relatório de entrega descreve uma correção que não aconteceu.** Corrigida em
     `9f210ad`: os fatos do relatório trazem o que cada correção fez, separado do que o juiz pediu,
     e a troca de jargão mantém o plural.
     - Ele diz "o teste antigo passou a chamar o helper compartilhado". A correção tirou a cópia
       nova e não tocou no teste antigo.
     - Também diz "dois registro registrados": a troca de "commit" por "registro" deixou a frase
       errada.
316. **[média, oportunidade] Uma chamada do juiz durou 20,5 min.** A primeira revisão da SF-069
     escreveu 40,4 mil tokens de saída para 9,4 mil de entrada, com esforço `low` pedido. A
     segunda levou 29 s e 784 tokens. Já acontecia antes da auditoria: SF-065 44 mil tokens,
     SF-064 33,7 mil, SF-064D 23,8 mil. O teto de saída fica como está (decisão do Gustavo em
     10/11).
317. **[média, oportunidade] O plano STANDARD quase sempre perde a 1ª rodada para as listas
     fechadas.**
     - A SF-070 criou um módulo e não pôs em `files` o `sw.js` e cinco testes que listam os
       irmãos.
     - O código já sabe quais são: a checagem do plano os nomeia.
     - Em novembro, quase todo plano STANDARD teve esse achado na 1ª rodada.
     - Corrigida em `f11d2a5`: o material do plano traz as listas fechadas de cada pasta, a mesma
       leitura da checagem (os seis arquivos do SF-070, em 1,2 s).
318. **[baixa] O Worker redefiniu um helper que já existe no módulo compartilhado.** Foi o
     `marcacaoDaSecao`, mesmo com os helpers inteiros no prompt. Acontece em 25% das histórias
     desde 25/10 (11 de 44), então não veio da auditoria. A checagem pega, e a correção sai na
     mesma conversa (`warm`).
319. **[média] O Pre-flight acrescentou duas tarefas desnecessárias no SF-070.**
     - **Tarefa 7:** adaptar as varreduras de pixels de `tests/festa.test.js` e
       `tests/atalhos_teclado.test.js`.
       - O Worker ficou 22 min procurando "a linha `y` da mensagem de retorno", sem escrever, até o
         corte por laço.
       - O diagnóstico do Architect: "a tarefa pedia um ajuste que não é necessário; o cenário nunca
         tem o evento que ativa a contagem".
     - **Tarefa 8:** registrar os arquivos em `listagem/listagem.json`.
       - Ela travou, a emenda a retirou, e a decisão de equipe confirmou que não se aplica.
     - Somadas, foram ~35 min e duas emendas.
     - **Corrigida em parte em `8246cbb`:** uma tarefa do Pre-flight que só adapta testes roda
       esses testes antes. Se passam com a mudança, ela sai sem passada do Worker. Isso evitaria a
       tarefa 7.
     - A tarefa que cita um arquivo do produto (a 8) continua sendo trabalhada. A emenda a retirou
       em 2 min.
320. **[baixa] O pedido de juntar cópias não dizia que os helpers compartilhados podem ser
     escritos.** Corrigida em `da85664`.
     - A última tarefa do SF-070 leu as rotas do plano, que não listam `tests/helpers/`, e travou
       sem tentar escrever.
     - Isso custou uma emenda e uma tarefa a mais (~10 min) para uma escrita que já era permitida.
321. **[média] O juiz reprovava uma cópia que a história não pode juntar.** Corrigida em
     `1db968a`.
     - Nas duas histórias, o juiz deu um achado TEST médio para um helper que repete um teste fora
       das rotas, e cada um custou uma passada de correção. A higiene manda deixar esse caso para
       depois.
     - Agora essas cópias aparecem nas checagens como "deixadas para depois", e a rubrica do juiz
       diz que não são achado.
     - A mudança no prompt do juiz não passou pela bancada (a semana do Go está cheia).
     - Exercitada: a 2ª revisão do SF-070 passou direto, sem achado.
322. **[média] O relatório do sprint disse "sem retrabalho nem bloqueios".** Corrigida em `725b68a`.
     - Houve duas correções pedidas pelo juiz, dois planos devolvidos, uma tarefa em laço e três
       emendas.
     - O relatório contava só novas tentativas, replanejamentos, recomeços e ajustes do fundador.
     - Agora usa a contagem do card da história, que também passou a contar a correção pedida pelo
       juiz e o plano devolvido pela checagem: o SP-048 lê 12.
323. **[baixa] A Xiaomi direta, primeira do tier 1, segue sem saldo.**
     - Cada reinício do painel zera a pausa, e a primeira chamada de tier 1 leva um 402 de novo.
     - A rota é decisão do Gustavo. Fica o registro: a queda funciona, custa uma chamada recusada e
       manda um aviso na caixa de entrada.

Ficaram sem correção, por decisão:
- **316:** o teto de saída do juiz, decisão do Gustavo em 10/11.
- **318:** a cópia de helper já existe desde antes e é pega pela checagem da própria tarefa.

## 3. Correções verificadas

| Mudança | Exercitada? | Funcionou? | Evidência |
| --- | --- | --- | --- |
| SIMPLE só nomeia os helpers (decisão 4, `440bb1d`) | sim, SF-069 | sim | mensagem de sistema do plano com 16,1 mil caracteres (antes 46-54 mil), com o cabeçalho da lista e sem os arquivos inteiros; plano aprovado na 1ª rodada, em 6 min |
| Worker: qualidade uma vez, sem "400 lines" (`244902f`) | sim | sim | o rastro do Worker não tem a seção `## Code quality` da constituição, tem o bloco do prompt e não diz "up to 400 lines" |
| Tamanho dos testes em número antes de escrever (`8cefcaf`) | sim, SF-069 | sim | a mensagem da tarefa traz "Test size so far … under 300 lines"; os testes ficaram em ~203 linhas, sem passada de corte (a SF-066B teve uma de 18 min) |
| Correções na conversa da tarefa (`8cefcaf`) | sim, SF-069 | sim | `self_check` com `warm: true` |
| Pausa e retomada na mesma conversa | sim, SF-070 | sim | `worker.pause_resumed` na tarefa 4 depois do reinício do painel; 84% de cache na primeira chamada |
| Perguntas do UX (`21c8d12`) | sim, as duas | sim | uma chamada cada; `small` nas duas, telas puladas, nenhuma pergunta ao fundador |
| Revisão da spec com os `Why` gerais (`6818e12`) | sim, as duas | sim | SF-069 aprovada na 1ª rodada; SF-070 devolvida por um critério de virada do ano que faltava, motivo legítimo |
| Juiz com as regras da constituição (`244902f`) | sim, SF-069 | sim, sem achado de ARCH | veredito com um achado TEST legítimo (a duplicação do 311) |
| A rota passa ao próximo quando um provedor recusa | sim | sim | o tier 1 do PO: Xiaomi direta 402 → pausa de 30 min → MiMo Pro servido pelo Go (seção 4) |
| Lista do PM em "- " na janela (decisão 3) | sim | sim | a resposta do PM na reunião veio em "- " |
| `kind` como `feature` (C1.3) | sim | sim | as duas classificadas como código, sem pedido de troca de palavra |
| Juntar só cópias que a história alcança (`5ac8e30`) | sim, SF-070, tarefa 10 | sim | a higiene listou cópias de `tests/festa_adocao.test.js`, fora das rotas; não houve pedido de juntar nem consolidação, e a história foi direto para o teste |
| Juiz não reprova cópia deixada para depois (`1db968a`) | sim, 2ª revisão do SF-070 | sim | PASS sem achado, em 1,5 min |
| AMEND com os `Why` reescritos (`21c8d12`) | sim, SF-070 | sim | tirou as tarefas 7 e 8 (`drop_tasks`) e recusou abrir um teste que a tarefa não precisava |
| Decisão de equipe (`0683a12`) | sim, SF-070 | sim | cancelou a tarefa 8 com o motivo certo |
| Listas fechadas no material do plano (`f11d2a5`) | não, entrou depois dos planos | — | ver no próximo sprint |
| Tarefa do Pre-flight resolvida pelos testes (`8246cbb`) | não | — | ver no próximo sprint |
| Foto do ponto da mudança na 2ª revisão (`26ee833`) | não | — | ver no próximo sprint |

## 4. A rota quando o limite semanal do Go acaba

A rota é a do Gustavo, e não foi mudada. O que acontece quando um provedor recusa (`llm/router.py`):

- **429** (o que se relata do Go no limite):
  - aquele modelo descansa pelo tempo que o provedor indicar, ou 60 s;
  - a chamada vai ao próximo candidato do tier.
- **402** (sem saldo):
  - o provedor inteiro pausa por 30 min, e a pausa dobra a cada nova recusa;
  - o fundador recebe um aviso uma vez;
  - a chamada segue pelos outros provedores.
- **Outro erro**, com outro candidato pronto: o modelo descansa e a chamada passa adiante.

Ao vivo:
- O tier 1 do PO e do Architect é Xiaomi direta → OpenRouter. A Xiaomi direta recusou com 402
  ("Insufficient account balance") às 19h43 e às 22h10, e a chamada seguiu.
- O MiMo Pro do passo seguinte foi servido pelo Go, que tem o mesmo modelo e é preferido por ser
  assinatura.
- O Go não chegou a recusar por limite durante o sprint.

Documentação do Go (opencode.ai/docs/go):
- no limite, o Go bloqueia as chamadas, a menos que "Extra Usage" esteja ligado;
- com "Extra Usage", ele cobra do saldo avulso em vez de bloquear, e aí a rota não chega a mudar;
- conferir no Console do Go se essa opção está desligada.

## 5. Decisões minhas como fundador

- Retirei o SF-068 pelo botão da reunião (era o card que o Gustavo tinha recusado, achado 306).
- O SF-047 (compra da Edição Colecionador) ficou fora: grande demais para um sprint enxuto.
- Pedi duas ideias pequenas ao PM: a lista dos atalhos no Como jogar e a contagem para o
  aniversário de adoção.
- Aprovei o SF-069 depois de ler a seção nova no ramo: as imagens da entrega mostravam outra
  página (achado 314).
- Aprovei o SF-070 pela revisão, que conferiu os 12 critérios pelos pixels da página real: as
  fotos também eram da primeira visita.
- Parei a esteira duas vezes durante o sprint para corrigir a fábrica e retomar (`5ac8e30`, `1db968a`), sempre com
  a pausa esvaziando antes do reinício. As histórias continuaram na mesma conversa.

## 6. Oportunidades

1. **O juiz pensa demais em mudanças pequenas** (316): 40 mil tokens numa troca de texto. Se o
   esforço `low` não chega ao MiMo pelo Go, é um defeito a medir (comparar com o mesmo caso pela
   OpenRouter). Se chega, a escolha é do Gustavo.
2. **Dimensionar o pedido pequeno.** A ideia "mostre quantos dias faltam" virou 12 critérios e 10
   tarefas, e a história terminou COMPLEX. A spec pode ficar no teto de 12 critérios só quando o
   pedido justifica. Medir na bancada (a semana do Go libera em 13/11).
3. **O Pre-flight acerta pouco nas `after_tasks`.** Nas duas do SF-070 o diagnóstico foi "não
   precisa". Vale medir na bancada se ele deveria propor só o que viu quebrar.
4. **Confirmar com um 3º sprint.** As correções 317, 319 e 314 entraram depois dos planos e das
   revisões deste sprint; o próximo sprint mostra se a 1ª rodada do plano deixa de cair.
