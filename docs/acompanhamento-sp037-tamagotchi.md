# Acompanhamento do SP-037 — tamagotchi-retro (02/11/2026)

Sprint de correção e débito, com **3 de 3 entregas**:

- SB-017: a saudação vazia que deixava um buraco no cartão do apelido. Ideia nova, pelo PM.
- SF-052: as listas fechadas dos testes passaram a ser conferidas item a item. Já estava no
  backlog.
- SF-055: divisão do arquivo de teste de 1.404 linhas que o Worker relia por pedaços. Ideia
  nova, pelo PM.

**Custo das histórias: US$ 1,64** (SP-036: US$ 3,59), em 1h52 de trabalho ativo. Mutação 4/5.

Durante o sprint, o Gustavo baixou o orçamento pelo painel (08:27): **US$ 5 por semana e US$ 1
por história**. As três histórias couberam; a SF-055 chegou perto (US$ 0,94).

O fechamento mostrou dois problemas de fluxo, os dois corrigidos:

1. **O fechamento travava a esteira e escondia o que fazia.** O sprint aparecia feito no painel
   enquanto mutação, diagnóstico e Wonka rodavam por 25 min dentro do laço principal da esteira.
   Agora o painel mostra cada etapa, o relatório sai antes do Wonka, e o Wonka roda à parte,
   com a própria faixa.
2. **Uma conversa com o PM que vira duas cartas punha a conversa inteira como pedido de cada
   uma.** A SB-017 também dividiu o arquivo de testes (escopo da SF-055), e a SF-055 parou para
   perguntar sobre a correção do apelido (escopo da SB-017).

## 1. Resultado

| História | Rota | Custo | Desfecho |
|---|---|---|---|
| SB-017 | correção de defeito | US$ 0,35 | **entregue**. Conferi com fotos minhas: sem apelido, o cartão começa no rótulo; com apelido, "Bom dia, Gu" aparece. Mas o plano dela também dividiu `escolha_inicio.test.js` (T3a–c), escopo da SF-055 (achado 248). Aprovei sem olhar o diff, erro meu |
| SF-052 | código (testes) | US$ 0,34 | **entregue** depois de FAIL, FAIL, CONCERNS e PASS. O plano ligou 2 das 4 categorias aos arquivos errados (achado 249); o revisor pegou. Rodei `npm test`: 2.234 verdes |
| SF-055 | código (testes) | US$ 0,94 | **entregue**. Os 41 testes do arquivo antigo viraram 42 em 9 arquivos, o maior com 256 linhas; os 58 dos arquivos vizinhos passam, nenhum pulado. Duas paradas: a parte "adiada" que era a SB-017 (248) e uma pergunta técnica (250) |

**Por papel** (janela do sprint): Worker US$ 1,26 em 509 chamadas · Inspector US$ 0,21 ·
Architect US$ 0,14 · Wonka US$ 0,05 · demais US$ 0,05.

**Fechamento:**

| Hora (UTC) | Etapa |
|---|---|
| 09:50 | sprint fechado |
| 09:51 | conferência da versão principal: verde |
| 09:52–09:56 | mutação 4/5. Sobreviveu `src/casca_navegacao.js:58` (`&&` → `||` na condição do resumo da volta): nenhum teste do produto pega essa troca |
| 09:56 | diagnóstico da fábrica: 10 sintomas, 1 novo |
| 09:56–10:21 | Wonka lendo 2 sintomas: tarefa lenta e contexto acima do orçamento. Achou 1 defeito (254). US$ 0,05, numa única chamada de 11+ min no MiMo Pro servido pelo DeepInfra |
| ~10:22 | relatório e nota "Sprint SP-037 concluído" |

## 2. Achados (numeração global, a partir do 248)

| # | Sev. | Achado | Status |
|---|---|---|---|
| 248 | média | Uma conversa com o PM que gerou 2 cartas gravou a conversa inteira como pedido de cada carta (`extra.request` e `founder_notes`). A SF-055 parou com a correção do apelido como "parte adiada"; a SB-017 planejou e fez a divisão dos testes | corrigida dbbc633 (o pedido de cada carta é a própria ideia; as outras cartas entram como contexto, com o mesmo marcador do brainstorm) |
| 249 | média | O plano da SF-052 ligou "arquivos irmãos" ao grafo de imports e "botões" às etiquetas do body. Todo critério apontava para um arquivo do plano, então a checagem em código passou, e o revisor do plano não roda sem sinal (ADR-0026). Custou 2 FAIL e cerca de 1 h | não corrigida. Oportunidade: em histórias de "varredura", o plano monta a lista de arquivos procurando o padrão no código |
| 250 | baixa | A SF-055 perguntou ao fundador uma decisão técnica: uma lista JSON de conferência de 264 linhas e uma referência do plano a um caso inexistente | não corrigida |
| 251 | baixa | A regra `test_files` avisou "8 arquivos de teste novos" numa história cujo objetivo era dividir testes | não corrigida (só aviso) |
| 252 | baixa | A nota de entrega da SF-052 cita as "listas de pixels do visor", que a 3ª correção desfez | não corrigida |
| 253 | média | O fechamento rodava dentro do laço da esteira: travava a esteira e o relatório por 25 min enquanto o Wonka lia o código, e o painel não mostrava nada | corrigida 4d1cb3f (faixa de fechamento com a etapa e o relógio) + 1ac21a5 (fechamento ao lado da esteira; relatório antes do Wonka; sessão do Wonka em tarefa própria, com faixa, sem dois lendo o mesmo sintoma) |
| 254 | baixa | Wonka: o alarme de contexto não usava a mesma regra de orçamento da compactação | corrigida 7c65261 (sinal da varredura) e cec28cb (teto de corte). A sugestão dele de teto em 1,25× não foi aceita: tarefas saudáveis chegam a 85 mil tokens antes da compactação de rotina. Resolvida no hub |
| 255 | baixa | A 2ª correção da SF-052 subiu de nível (MiMo Pro) e levou 44 min para descobrir que faltavam arquivos fora da área permitida | não corrigida |
| 256 | baixa | Mutação: o mutante de `casca_navegacao.js:58` sobreviveu (lacuna de teste no resumo da volta). A fábrica só media isso: o defeito sobrevivente não entrava na fila de achados | corrigida 71edba9 (o sobrevivente vira débito de teste julgado no fechamento; a amostra roda antes do julgamento). Carta SF-056 criada a pedido do Gustavo |
| 257 | baixa | `test_wonka_sees_the_loompa_commits_after_the_stops` dependia de um sha fixo que saiu da janela de commits | corrigida 1ac21a5 |
| 258 | baixa | Na C-112, a primeira resposta do PO ignorou o pedido ("Não há cards antigos esperando…") | não corrigida |

**Depois do sprint (02/11), a pedido do Gustavo:**
- **Seletor "Rota da OpenRouter"** nas configurações (860d91a): balanceado, mais barato, mais
  rápido ou menor espera, que é o `provider.sort` da própria OpenRouter. Fica em "mais rápido"
  por enquanto.
- **Registros fora do git (achado 239, 350 arquivos):**
  - Causas:
    - as telas aprovadas nunca eram gravadas;
    - uma história cancelada não tem merge, então nada a gravava;
    - histórias sem código só passaram a ser gravadas em 697432f;
    - specs reescritas depois do merge;
    - o `lessons.md` ficava de fora;
    - o sinal da varredura só reconhecia ids `S-`.
  - Corrigido em c8c0f81 e 31ad481:
    - telas e peças aprovadas entram com o registro da história;
    - uma varredura na partida e em cada fechamento grava as sobras das histórias encerradas;
    - a configuração vai num commit próprio (decisão do Gustavo);
    - o sinal reconhece todo prefixo de história;
    - `engine.paused`, as fotos `current/` e o cache `seen/` foram para o `.gitignore`.
  - Na tamagotchi: a partida gravou tudo em b94e884, 4db54e8 e 62176c7. O lixo (o caminho
    duplo, a cópia velha de `como-jogar.html`, o `state.db` vazio na raiz e o meta-documento da
    SD-006) foi movido para fora do repositório, sem apagar. Sobraram só os 3 modelos vazios da
    empresa, de propósito.

**Pedidos do Gustavo registrados no plano:**
- revisão de telas atrás de login (21add0f);
- coluna Concluído durante o sprint (1ddcb61);
- fluxo do Wonka: história × fechamento, leituras duplicadas e detalhes ao vivo (39a648b).

## 3. Correções verificadas

| Commit | Exercitada? | Funcionou? |
|---|---|---|
| 8de4f9d Novita fora | sim | sim: nenhuma chamada pelo Novita no SP-037 |
| 6e5a599 escolha por velocidade | sim | parcial: a OpenRouter mandou o MiMo Pro ao DeepInfra pela medição dela, e o Wonka e a SF-052 ficaram lentos |
| 1862adc emenda rotulada | sim, SF-052 | sim: "ajustando o plano ao pedido da equipe" |
| 24e6017 pausa fora do tempo ativo | não houve pausa | — |
| diagnóstico do Arquiteto e emenda automática da área permitida | sim, SF-052 | sim: 4 arquivos e 3 tarefas sem perguntar, 9 min |
| dbbc633, 4d1cb3f, 1ac21a5, cec28cb, 7c65261 | feitas no fechamento, ainda não vistas ao vivo | a confirmar no SP-038 |

## 4. Erros meus

- **Aprovei a SB-017 olhando só a tela.** O diff trazia a divisão dos testes, que era de outra
  carta. Numa entrega de correção, conferir também os arquivos tocados.

## 5. Oportunidades de otimização

- Fluxo do Wonka (plano 39a648b):
  - ligar a causa achada numa história aos sintomas dela, para o fechamento não reler;
  - reaproveitar uma causa conhecida antes de uma leitura automática;
  - gaveta de detalhes ao vivo.
- Planos de "varredura" (249) e perguntas técnicas que não precisavam chegar ao fundador (250).
- A lacuna de teste do resumo da volta (256) pode virar carta, se o Gustavo quiser.
