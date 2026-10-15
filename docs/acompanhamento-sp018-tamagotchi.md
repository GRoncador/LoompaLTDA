# Acompanhamento do SP-018 — Tamagotchi retrô (14/10/2026)

Sprint acompanhado pelo Claude no papel de fundador, logo depois das correções do SP-017
(ADR-0058). Foi aberto a partir do brainstorm C-050, montado para exercitar as rotas que ainda
não tinham sido testadas: design, documento, pesquisa, estudo, dado pessoal e métricas.
Decisões técnicas em `docs/adr/0059-what-sp018-taught-about-tiers-tests-and-origins.md`.

## 1. Resultado

- **Entrega:** 7 de 7 histórias, de 10h57 a 20:55 (hora local).
- **Tempo:** 9h57 no total, 8h50 ativas e 1h07 com o computador dormindo.
- **Custo:** US$ 1,98, ou US$ 0,28 por história.
- **Retrabalho e bloqueios:** 6 retrabalhos, 16 bloqueios e 26 respostas do fundador.
- **Linhas entregues:** +532 no produto e +1.601 nos testes.
- **SF-008 (apelido) concentrou quase tudo:** 8h25, US$ 1,34, 10 bloqueios, uma subida para o
  tier1 e um plano refeito.

| História | Rota | Resultado |
| --- | --- | --- |
| SF-003 tela de abertura | design | 4 rodadas de telas, aprovada |
| SF-004 botão Recomeçar | código com tela | entregue em 35 min |
| SF-005 Como jogar | documento, trocado para código | entregue |
| SF-006 relatório de lembretes | pesquisa | entregue |
| SF-007 estudo do lembrete | estudo | refeito sobre a SF-006, entregue |
| SF-008 apelido | dado pessoal + compliance + design | entregue depois de muitas voltas |
| SF-009 leitura do D1 | pesquisa + métricas | entregue |

## 2. O que se confirmou funcionando (correções do SP-017)

- Prefixo SP- nos sprints.
- Tier por tarefa.
- Um arquivo de teste por história na revisão do plano.
- Arquivos em comum virando dependência entre histórias.
- Pre-flight sem segundo arquivo de teste.
- Sem lockfile nas entregas.
- Tela não verificada não vira cartão.
- Cópias de código só como aviso.
- Rodada própria do portão da spec.
- Avisos que sobram do plano indo para notas.
- `setup` nas telas aprovadas.
- Rotas de compliance, documento e pesquisa.
- Relatório com o tempo próprio de cada história e as linhas mudadas, sem dizer "meta atingida".

## 3. O que deu errado (e foi corrigido)

1. **Escada de tiers.** Uma reprovação por cor levou ao replanejamento e ao recomeço do ramo, e
   todas as tarefas foram refeitas no tier1. Agora só sobe a tarefa que falhou, e uma falha
   pontual, com os testes verdes, é corrigida no mesmo ramo.
2. **Suíte rodando demais.** O Worker rodou a suíte de 100 s 19 vezes e o Inspector mais 3.
   98% desse tempo vinha de 4 testes que rodavam a suíte inteira dentro dela.
3. **Cores.** As duas cores do aparelho não estavam na paleta, e três regras passaram a se
   contradizer. Antes disso, o campo ficou invisível porque as variáveis de CSS nunca foram
   declaradas no produto.
4. **Testes de lista fechada.** Custaram quatro perguntas ao fundador. A liberação dada por ele
   se perdeu quando o plano foi refeito.
5. **Contexto.** Cresceu até 126 mil tokens porque a conta ignorava os arquivos escritos pelas
   ferramentas.
6. **Juiz do Inspector.** Levou 20 minutos relendo os 27 critérios a cada rodada.
7. **Pedido original.** Os cartões perdiam as palavras de origem, e o brainstorm duplicou um
   cartão.
8. **Detalhes:**
   - tarefas numeradas duas vezes;
   - mensagens do plano com soluções que se contradiziam;
   - bloqueio sem explicar o conflito entre regras;
   - telas aprovadas pedidas de novo;
   - telas refeitas três vezes pelo mesmo problema;
   - relatório sem os cartões do Kaizen;
   - erro técnico no fim do `inbox reply`;
   - testes inchados escapando da proporção.

## 4. Revisão dos 5 últimos sprints e dos achados da fábrica

- **SP-014 a SP-016:** os problemas já tinham sido corrigidos antes, nas ADRs 0043 e 0058.
  Voltaram só os testes de lista fechada e as regras de teste em conflito, e os dois foram
  corrigidos agora.
- **Achados da fábrica:**
  - contexto e juiz: corrigidos;
  - computador dormindo: tampa ou botão de energia, sem correção por software;
  - modelos lentos na fábrica antiga `contas`: a escolha de modelos é do Gustavo.

## 5. Correções (15/10)

| Commit | O que mudou |
| --- | --- |
| ff30d34 | Só a tarefa que falhou sobe de tier; falha com suíte verde sobe no mesmo ramo |
| 4c9b366 | Suíte roda uma vez por versão dos arquivos; teste não pode rodar a suíte |
| 5342493 | Cor que o produto já tinha não é nova; variável de CSS sem definição é acusada |
| bf21a24 | Liberação do fundador sobrevive ao replanejamento; teste citado vai ao Architect |
| 682897c | Mensagens mais claras, numeração única, telas aprovadas mantidas |
| ae3972c | Contexto conta os arquivos escritos; juiz relê só os critérios em aberto |
| bcf9c72, 3399743 | Relatório conta os cartões do Kaizen do fechamento |
| 86bdf2f | `inbox reply` sai sem o erro técnico |
| 4806f5a | Ideia do brainstorm não vira cartão duas vezes |
| 5aa66bb | Pedido original guardado e conferido em cada etapa; desvio por origem |
| ae35f07 | Testes inchados por tamanho e por tipo |
| bd0104e | Tela refeita só quando o problema muda |

**Ficou de fora:**
- modelo de visão: a escolha é do Gustavo;
- teste de mutação;
- bancada das linhas novas de prompt.

O cartão para apagar os 4 testes que rodam a suíte vai para o backlog depois do reinício do
motor, como o Gustavo pediu.
