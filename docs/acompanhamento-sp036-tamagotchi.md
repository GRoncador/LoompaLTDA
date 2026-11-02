# Acompanhamento do SP-036 — tamagotchi-retro (01–02/11/2026)

Sprint para fechar o E-004 ("Publicação sem loja: site gratuito e PWA"). Entraram 4 cartas e
saíram **4 de 4 entregas**:

- SF-054: esconder do jogador o Resumo do fundador. A ideia foi minha, levada pelo PM na C-110.
- SF-053: texto do site a partir das descrições da listagem.
- SD-005: custos no `business.md`.
- SD-006: referências à publicação como site.

Custo das histórias: **US$ 3,59** (SP-035: US$ 3,11). Mutação 5/5. O Wonka não achou defeito novo.

O sprint revelou três problemas que não eram do produto:

1. **O caminho de documentos estragava registros.** O Storyteller reescreveu o `business.md`
   inteiro para mudar uma linha. Depois relatou trabalho que não fez, e a revisão aprovou.
   Seis correções.
2. **O fornecedor Novita cobra cerca de 8 vezes mais tokens de entrada do que os outros
   fornecedores do MiMo Pro.** Fiz o teste reenviando a mesma conversa a cada um. O excesso
   vem de outubro (estimativa: cerca de US$ 8). A partir de agora, um fornecedor que cobre
   mais tokens do que caracteres enviados fica de fora automaticamente.
3. **Dois erros meus custaram tempo.** A espera da pausa lia o campo errado do painel, e a
   esteira ficou parada cerca de 10 horas sem gasto. Antes disso, reiniciei o painel com um
   documento estragado ainda fora do git, e ele foi commitado.

## 1. Resultado

| História | Rota | Custo | Desfecho |
|---|---|---|---|
| SD-005 | documento (`company/business.md`) | US$ 0,01 | **entregue** na 2ª rodada de ajustes. A 1ª entrega apagou 8 das 9 seções (achado 232). Restaurei mandando o texto original; só a linha de Custos mudou |
| SD-006 | documento (`docs/publicacao.md`) | US$ 0,02 | **entregue** na 5ª entrega. As entregas anteriores traziam meta-documento, caminho duplo, trabalho inventado e bloqueio da minha guarda (232–237) |
| SF-053 | código (`sobre.html`, link, cache) | US$ 0,18 | **entregue** (CONCERNS). Teste de 429 linhas para uma página de 70 (240) |
| SF-054 | telas (1 rodada) + código, 10 tarefas | US$ 3,38 | **entregue** (CONCERNS). Conferi com fotos minhas: sem parâmetro e com `?fundador=0` os três blocos somem; com `?fundador=1` aparecem; nenhum erro no console |

**Por papel** (janela do sprint): Worker US$ 3,13 em 383 chamadas · UX US$ 0,18 · Architect
US$ 0,16 · Inspector US$ 0,05 · Analyst US$ 0,05 · demais US$ 0,05.

**Por que a SF-054 custou e demorou:**

| Período | O que houve |
|---|---|
| 07:13–10:59 | A tarefa 2 (marcador `security`, por isso tier 1) rodou no MiMo Pro servido pelo DeepInfra: 20 a 40 tokens/s e de 15 a 48 mil tokens de saída por passo. Quase 4 horas numa tarefa de 3 arquivos |
| 10:59–20:52 | Linha pausada para aplicar 6e5a599, sem retomada por erro meu (seção 4) |
| 20:52–22:16 | Com a escolha por velocidade, as chamadas foram para o Novita. A entrada cresceu de 57 mil para 351 mil tokens em 21 chamadas, que custaram US$ 1,70. Contadas certo, teriam ficado em uns US$ 0,22 (achado 243) |
| 22:22–23:32 | Fornecedores StreamLake e Cohere. A entrada voltou a 35–85 mil tokens. A T6 do preflight ficou presa num laço; o diagnóstico do Arquiteto emendou o plano em 3 min, e a história terminou |

## 2. Achados (numeração global, a partir do 229)

| # | Sev. | Achado | Status |
|---|---|---|---|
| 229 | baixa | Na C-111, o PO voltou a propor a retirada do SR-009, que eu tinha recusado na C-110 | não corrigida |
| 230 | baixa | O PO disse "SF-053 depende do SD-004, então não entra" e manteve a carta na lista | não corrigida |
| 231 | média | A spec do SD-006 adiou o núcleo do próprio card ("registros que assumiam a loja"). É a mesma classe dos achados 210/211; a checagem `names_the_card` não pegou porque as palavras do título são outras | não corrigida |
| 232 | alta | O Storyteller reescreveu o `business.md` inteiro (46 → 12 linhas) para trocar uma linha | corrigida e4ba73d (edita o existente). e2a2665 e 19981a1 consertaram a guarda (abaixo) |
| 233 | alta | `record_company` commitou a sobrescrita como "documentos da empresa" quando reiniciei o painel (4b469e2) | corrigida 88b8389 (documento de história em andamento não é commitado) |
| 234 | baixa | `test_hygiene::test_the_worker_fixes_a_test_that_wrote_into_the_repository` falha às vezes na suíte em paralelo; sozinho, passa | não corrigida |
| 235 | média | Uma história aprovada sem branch (documento, telas, estudo) não ficava gravada no git | corrigida 697432f; vista ao vivo em 7f58bb3 |
| 236 | baixa | O documento foi para `.loompa/.loompa/docs/` (caminho duplo) | corrigida a91e304 |
| 237 | alta | O Storyteller escreveu "trocamos toda referência" e incluiu uma "prova de busca" sem ter mudado nada, e a revisão do PO aprovou | corrigida 59eecd6 (o Storyteller nunca relata trabalho; a revisão marca documento que relata) |
| 238 | média | O caminho de documentos grava 1 arquivo por história. Um pedido para "trocar referências em vários registros" vira um meta-documento | não corrigida; pede desenho (abaixo) |
| 239 | baixa | Ficaram arquivos fora do git: `docs/spec-publicacao.md`, `.loompa/.loompa/docs/…` e documentos de outubro (`como-jogar.html`, manual operacional), efeito do 235 | limpeza pelo fundador |
| 240 | baixa | SF-053: teste de 429 linhas para uma página de 70 (igual ao 226); o relatório dizia "3 de 2 tarefas" | não corrigida |
| 241 | baixa | As suposições das telas da SF-054 citam "telas do fundador" que não foram desenhadas | não corrigida |
| 242 | média | A OpenRouter escolhe o fornecedor pelo preço. O MiMo Pro foi para o DeepInfra (11% mais barato e o mais lento: 36 tok/s contra 48–60 dos outros) | 6e5a599: `upstream_sort` por provedor, nas configurações (custo na seção 5) |
| 243 | **alta** | **O Novita conta cerca de 8 vezes os tokens de entrada do MiMo Pro.** Reenviei a mesma conversa salva (180 mil caracteres): Novita 363 mil tokens e US$ 0,158; DeepInfra, GMICloud, Xiaomi e StreamLake 46 mil. Histórico: o Novita atendeu 1.358 chamadas do MiMo Pro desde 02/10 (US$ 16,72), com entrada média de 65 mil tokens, contra 32 a 35 mil dos outros. Excesso estimado em cerca de US$ 8, concentrado em 25–26/10 e 30/10 (os sprints caros SP-030/031) | corrigida 8de4f9d: fornecedor que cobra mais tokens do que caracteres enviados fica de fora por 6 h (`llm.overcounted`); `ignore_upstreams` pelas configurações; Novita ignorado na tamagotchi |
| 244 | baixa | O relatório do sprint contava a linha pausada como tempo de trabalho ("SF-054: 17h11 de trabalho", 10 h delas em pausa) | corrigida 24e6017 (`paused_s`) |
| 245 | baixa | Uma emenda vinda do diagnóstico do Arquiteto aparecia como "ajustando o plano ao pedido do Founder" | corrigida 1862adc |
| 246 | baixa | `test_finance::test_check_trends_warns_when_category_surges` falha quando a suíte atravessa a virada da semana (domingo 00:00 UTC) | não corrigida (rara) |
| 247 | média | O PO ainda não religa épicos ("troca de épico é campo do card") e afirmou "4 de 4 no E-004" com `epic_id` vazio. Repete os achados 203/207; religuei pelo seletor | não corrigida |

**Avisos que são decisão do Gustavo:**

- O modelo `minimax/minimax-m3.1-flash:free` saiu da OpenRouter (aviso 1629efb6d390).
- O Storyteller roda no tier 3 gratuito; a qualidade dos documentos sofreu.
- O MiMo Pro é lento para tarefas de tier 1.

## 3. Correções verificadas

| Commit | Exercitada? | Funcionou? |
|---|---|---|
| db64cbb alarme de contexto | sim, SF-054 | sim: `llm.context_capped` e a nota no inbox, uma vez por história |
| 2b184ef Ctrl+C no painel | sim, 4 reinícios | sim: o painel saiu limpo todas as vezes |
| 9486672 fechamento só sem motor | sim | sim: o SP-036 fechou com o motor rodando, sem pedido preso |
| e103797 decisão do time | não houve `team_decision` | — |
| 783186e partes reescritas | não ficou claro (SD-006 adiou partes novas) | — |
| e4ba73d / e2a2665 / 19981a1 guarda de documento | sim, SD-005 e SD-006 | sim, depois de dois ajustes da própria guarda |
| 88b8389, 697432f, a91e304, 59eecd6 | sim, SD-005/SD-006 | sim (7f58bb3 gravou o documento aprovado) |
| 6e5a599 + 8de4f9d fornecedor | sim, SF-054 | sim: StreamLake e Cohere, entrada de 35–85 mil tokens |
| diagnóstico do Arquiteto (ADR-0074) | sim, SF-054 T6 | sim: emendou em 3 min sem perguntar ao fundador |

## 4. Erros meus

- **A espera da pausa lia o campo errado.** O laço procurava `engine_state` no topo da
  resposta, mas ele fica em `factory.engine_state`. A linha ficou pausada das 10:59 às 20:52
  sem retomar, cerca de 10 h perdidas sem gasto. Corrigido no meu vigia; a regra do skill
  (`until <pausado e vazio>`) estava certa, o erro foi na implementação.
- **Reiniciei o painel com o `business.md` estragado ainda fora do git**, e o `record_company`
  o commitou. Eu tinha previsto isso. Recuperado com o texto original; defeito corrigido em
  88b8389.
- **Desenhei mal a guarda de documento duas vezes** (e2a2665, 19981a1).
- **Liguei a escolha por velocidade sem antes medir a contagem de cada fornecedor.** Isso
  mandou 23 chamadas para o Novita. Foi assim que o achado 243 apareceu, mas ao custo de cerca
  de US$ 1,48.
- **Encadeei um commit depois de `pytest | tail`**: o commit sai mesmo com a suíte vermelha. A
  falha era o 246, não a minha mudança, mas o encadeamento estava errado.

## 5. Custo da escolha por velocidade (pedido do Gustavo)

Comparei, chamada por chamada desde 01/11 20:52, o preço de lista do fornecedor que atendeu
com o do fornecedor mais barato do mesmo modelo. Os preços são da OpenRouter
(`/models/<id>/endpoints`); os tokens, os medidos.

| Fornecedor (modelo) | Chamadas | Custo real | A mais por não ser o mais barato |
|---|---|---|---|
| StreamLake (MiMo Pro) | 45 | US$ 0,46 | US$ 0,12 (o mais caro do MiMo Pro: +35% por token) |
| Cohere (MiMo Flash) | 184 | US$ 0,28 | US$ 0,10 |
| Makora (MiMo Flash) | 10 | US$ 0,01 | US$ 0,00 |
| DeepInfra (MiMo Pro) | 3 | US$ 0,03 | — |
| Novita (MiMo Pro) | 23 | US$ 1,70 | contagem errada (achado 243): uns US$ 1,48 a mais |

**Resultado:** sem contar o Novita, a escolha por velocidade custou **cerca de 40% a mais por
chamada** (US$ 0,22 sobre US$ 0,54). Em valor, foram US$ 0,22 em 4 horas. Num sprint como o
SP-036, isso dá algo entre US$ 0,50 e US$ 1,20 a mais. O ganho foi de 1,5 a 2 vezes em
velocidade: StreamLake cerca de 45 tok/s e GMICloud 60, contra 25–36 do DeepInfra. Decisão do
Gustavo: manter (`throughput`) ou voltar ao preço (`""`). Com o Novita fora, os dois caminhos
são seguros.

## 6. Oportunidades de otimização

- **Tier 1 em tarefa pequena.** O marcador `security` mandou para o MiMo Pro uma tarefa de 3
  arquivos. O Pro pensa de 15 a 48 mil tokens por passo; o Flash fez a T1 em 2 min.
- **Arquivo de teste de 1.404 linhas** (`escolha_inicio.test.js`). O Worker o leu em pedaços
  mais de dez vezes, porque a compactação jogava fora as leituras. Uma carta de débito para
  dividir o arquivo cortaria esse custo em toda história que toca a tela de escolha.
- **Caminho de documentos (238).** Um pedido para "trocar referências em N registros" precisa
  de um caminho que edite vários arquivos existentes, ou a fábrica deve mandá-lo para a rota
  de código. Hoje o resultado é um meta-documento.
- **Reconferir o histórico de outubro** com a contagem do Novita em mente: os custos altos do
  SP-030/031 (SF-036 retirada a US$ 8,32) foram inflados por ela.
