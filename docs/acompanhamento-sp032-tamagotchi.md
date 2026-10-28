# Acompanhamento do SP-032 — tamagotchi-retro (27-28/10/2026)

Sprint de teste do fluxo novo (P1-P7, Fase 21) com a escolha de espécie e carcaça ao começar um pet
novo. Começou só com a SF-038. Ela foi recomeçada do zero como SF-038B, dividida em partes, e
terminou com **3 entregas**: SF-038B, SF-040 e SB-014. A SF-039 voltou ao backlog para depois da
SF-036. A partir das 03:40 de 28/10 o sprint rodou no modo autônomo pedido pelo Gustavo, com teto
de US$ 5 de gasto novo. O gasto novo ficou em **US$ 2,62**.

## 1. Resultado

| História | Rota | Custo neste sprint | Desfecho |
|---|---|---|---|
| SF-038 | — | US$ 0,04 | recomeçada como SF-038B: carregava notas, código parcial e custo do sprint anterior |
| SF-038B | spec + telas + código, 14 critérios, 12 tarefas | US$ 4,05 | **entregue** (CONCERNS, 1 achado leve de teste) |
| SF-040 | código, 4 tarefas | US$ 0,45 | **entregue** (CONCERNS), sem retrabalho |
| SB-014 | correção da versão principal, 2 testes | US$ 0,28 | **entregue** (PASS) |
| SF-039 | spec + plano | US$ 0,10 | voltou ao backlog: desenhar o pet por espécie precisa dos sprites da SF-036 |
| SF-041 | — | — | retirada: duplicata da SF-040 criada pela divisão (achado 184) |

Sprint: US$ 4,92 em 1.704 chamadas, de 21:08 de 27/10 a 08:45 de 28/10. A SF-038B teve 7,8 h de
modelo e ferramentas.

## 2. Comparação com o histórico

| | SF-038 (SP-031) | Escolha de espécie no SP-032 |
|---|---|---|
| Entregue | 1 de 9 tarefas, nada em produção | escolha e casos de borda em produção (SF-038B + SF-040) |
| Custo | US$ 2,74 | US$ 4,78 (SF-038B + SF-040 + SB-014) |
| Laços / retrabalhos | 15 retrabalhos | SF-038B: 12 passadas encerradas por laço, 4 reprovações (3 falsas, de defeitos da fábrica); SF-040 e SB-014: nenhum |
| Tempo | ~7 h para 1 tarefa | 12 tarefas em ~7,8 h de trabalho; as 6 últimas em ~1 h, de primeira |

**Leitura honesta.** O começo da SF-038B pagou por defeitos da fábrica que só apareceram nela. A
tarefa 5 sozinha gastou ~2 h e ~US$ 0,70 em laços. Ela parou por quatro motivos em sequência:
- caminhos de teste absolutos, que impediam reconhecer as falhas como das tarefas seguintes;
- um aviso que mandava parar;
- uma autoconferência que exigia mudança em testes que já passavam;
- o DeepSeek no tier 1, que termina 12% das etapas.

Depois de corrigido cada um, o fluxo andou como planejado: tarefas 6 a 12 de primeira, SF-040 sem
retrabalho por US$ 0,45, SB-014 por US$ 0,28. **Resolveu os laços e ficou mais rápido no fim; o
custo da primeira história ainda foi alto pelo que ela descobriu.** O próximo sprint mede o fluxo
já sem esses defeitos.

## 3. Falhas e oportunidades (continuando a numeração)

- **[181 — alta, corrigida `938008c`]** Uma decisão antiga de "fazer tudo aqui" puxava cada parte
  nova para dentro e recriou a nota das espécies novas contra a decisão da reunião.
- **[182 — média, corrigida `d2783b0`]** O motivo do recomeço era cortado em 400 caracteres e
  perdeu duas decisões de produto.
- **[183 — baixa, meu; corrigida `50272eb`]** Respondi o inbox com `option` em vez de `option_key`.
  A API aceitou em silêncio e a aprovação das telas virou ajuste (4 telas redesenhadas). Agora
  recusa com 422.
- **[184 — média, corrigida `ee60179`]** A divisão da SF-039 criou a SF-041, duplicata da SF-040.
- **[185 — retirado]** Leitura minha: o tier 1 é o mais forte; a tarefa 3 era [COMPLEX].
- **[186 — média, corrigida `e8a4d74`]** O Arquiteto mandava editar um arquivo sem dar acesso a
  ele, e o arquivo ainda "pertencia" a uma tarefa posterior: duas paradas.
- **[187 — alta, corrigida `1136237`]** O resultado dos testes trazia caminhos absolutos (e de uma
  cópia temporária). Nenhuma falha era reconhecida como de uma tarefa posterior, e o aviso "fora dos
  seus arquivos, pare" aparecia no lugar.
- **[188 — alta, corrigida `d687da0`]** O prompt do Programador dizia "conclua quando estiver
  verde", contra o aviso de que as falhas eram de outra tarefa. O resgate também não aceitava esse
  caso.
- **[189 — alta, corrigida `1aa4636`]** A autoconferência exigia edição em testes que "só deviam ser
  ajustados se fixassem o comportamento antigo" e que passavam sem mudança.
- **[190 — alta, corrigida `9f34541`, `ab85f78`]** A tela nova cobriu o jogo na primeira abertura e
  quebrou testes antigos de página que nenhuma tarefa cobria. Agora o Arquiteto inclui a adaptação no
  plano, até 2 vezes por história.
- **[191 — alta, corrigida `47a7956`]** Uma passada que só conferia (lia, comparava, rodava testes)
  nunca era parada: o detector zerava a cada teste. Agora há aviso em 12 chamadas e parada em 24.
- **[192 — alta, corrigida `d91b234`]** A comparação visual clicou em "Recomeçar", o jogo abriu
  `confirm()` e a página travou. Foram três novas tentativas como "instabilidade de rede". O navegador
  da fábrica agora responde às caixas nativas.
- **[193 — alta, corrigida `b46ea1e`, `064b22a`]** A comparação visual reprovou por saudação do
  horário, presente do dia e escala, coisas que a história não tocou. Depois de corrigida, a revisão
  ainda reaproveitava o veredito antigo.
- **[194 — alta, corrigida `ce549f1`, `bc34bfb`]** O juiz leu uma execução antiga e reaproveitada,
  com testes de página pulados, e reprovou 9 critérios como "sem prova". A suíte real tinha 1889
  aprovados e nenhum pulado.
- **[195 — média, corrigida `e2b1c7c`]** Uma chamada a um modelo que responde em 2-14 s ficou 15 min
  em silêncio antes de passar ao próximo.
- **[196 — alta, decisão de configuração]** O DeepSeek V4.1 Flash termina 12% das etapas no tier 1,
  contra 83% do MiMo V2.6 Pro. O MiMo Pro passou a ser a 1ª vaga do tier 1 de engenharia.
- **[197 — média, decisão de configuração]** O reserva Claude Haiku com esforço fixo "max" gastou
  US$ 0,40 em 20 min. As vagas dele passaram a usar esforço automático.
- **[198 — média, corrigida `59b0525`]** O limite de 40 chamadas não vinha de dado nenhum. Agora é o
  p90 das passadas concluídas de mesma complexidade (25-80), com continuação enquanto escreve.
- **[199 — média, corrigida `ee60179`]** A divisão contava os critérios só depois de duas revisões
  por modelo. Agora conta antes; o alvo é 12 no prompt e a divisão vale acima de 15. As partes entram
  no mesmo sprint, e a 1ª não espera as specs das seguintes.
- **[200 — baixa, corrigida `4ed393e`, `dfdf9a0`, `68bfaf2`, `4fcc837`, `074a9e6`]** Painel:
  - rodada coerente entre card e bastidores, e "passada N";
  - espera de spec sem cadeado;
  - telas que abrem por cima do painel;
  - a verificação entre passadas aparece no "agora";
  - log sem `CancelledError`;
  - caixas de esforço e rota na vaga de visão.
- **[201 — baixa, corrigida `ad34ed3`]** Uma história com commits na branch que o registro não
  listava voltava ao backlog como se não tivesse código. As notas operacionais não venciam.

## 4. Correções verificadas ao vivo

| Commit | Exercida? | Funcionou? |
|---|---|---|
| P1 divisão (`9200a61`, `ee60179`) | sim: SF-038B (14 critérios) e SF-039 | sim; duplicata corrigida |
| P2 continuação no limite (`8d2df8d`, `59b0525`) | sim: tarefas 2, 4, 5 e 7 | sim: a tarefa 7 fez 27 edições numa conversa |
| P7 decisão do Arquiteto (`ae5edd6`) | sim: tarefa 3 | sim: respondeu em 6 s, sem perguntar ao fundador |
| Recomeço como cópia (`restart_story`) | sim: SF-038 → SF-038B | sim |
| Achados 187-191 | sim: tarefa 5 | sim: terminou com `done` em 3 min |
| Achado 190 (Arquiteto planeja testes antigos) | sim | sim: criou as tarefas 10 e 11 |
| Achados 192-194 | sim: revisão da SF-038B | sim: comparação visual aprovada, entrega com CONCERNS |

## 5. Oportunidades que ficam

- Cluster de visão: os tiers e o ranking próprio pelo benchmark seguem abertos. As caixas de esforço
  e rota já existem.
- Separar "escrever" de "olhar" no UX: o HTML vai à casa de engenharia, e só a conferência vai ao
  modelo que vê.
- Botão explícito "continuar / recomeçar" ao retirar uma história, se a regra automática errar.
- SF-042 no backlog: trocar os testes de lista fechada do produto (aprovado pelo Gustavo).
- SF-039 depende da SF-036 (sprites das espécies).
- Medir a nova 1ª vaga do tier 1 (MiMo Pro) e o esforço automático do Haiku nas próximas histórias.
