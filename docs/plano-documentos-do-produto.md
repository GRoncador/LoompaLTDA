# Plano — documentos do produto: o que muda na hora e o que vira card

Registrado em 02/11/2026, a pedido do Gustavo. Ainda não implementado. Vira ADR-0080 quando for
aprovado.

## 1. O problema, com o caso real

No brainstorm C-107 (31/10), o Gustavo decidiu que a tamagotchi não sairia mais na Play Store, e
sim como site gratuito sem domínio comprado. A decisão é de uma frase. Para os documentos
acompanharem, foi preciso:

- **3 cards de documentação** (SD-004, SD-005, SD-006), feitos ao longo de 2 sprints;
- **5 entregas da SD-006** e **2 rodadas de ajuste na SD-005**;
- **6 correções de fábrica no caminho**:
  - o redator reescreveu o `business.md` inteiro para mudar uma linha;
  - relatou um trabalho que não fez, e a revisão aprovou;
  - um documento foi gravado em caminho duplo;
  - um documento aprovado ficou fora do git;
  - mais duas falhas da guarda que deveria impedir essas perdas.

O custo em modelo foi pequeno (US$ 0,25). O custo em tempo e em interrupções do fundador foi
grande.

E durante esse tempo inteiro, **todos os agentes continuaram lendo o `business.md` antigo**: Master,
PO, PM, Analyst, Storyteller e Compliance o leem inteiro (`company.py:READERS`). Uma decisão
tomada numa conversa levou dias para virar verdade nos documentos que orientam a fábrica.

**A causa:** hoje todo documento é tratado igual. O chat de documentos (ADR-0050 §5) só propõe
cards, e o card segue a rota de documentação (ADR-0052): o redator escreve, o PO revisa, o
fundador aprova. Faz sentido para um contrato, que é uma entrega. Não faz sentido para "o modelo
de negócio agora diz que o domínio é gratuito".

## 2. Opinião

Concordo com a separação, com três cuidados:

1. **Na hora, mas confirmado.** Quem edita na conversa propõe a mudança como diferença visível
   ("antes → depois", por seção). O documento só muda quando o fundador confirma. Nunca a partir
   de uma fala solta: os agentes interpretam errado com frequência, e o SD-005 mostra o estrago de
   uma reescrita não pedida.
2. **Mudar o documento não basta: é preciso propagar.** A decisão "sem loja" também afetava
   cards do backlog (os 4 cards da loja, retirados na C-108), uma história em andamento e
   registros antigos. A edição na hora precisa de uma checagem de impacto que proponha, na mesma
   conversa, o que mais deve mudar.
3. **Histórico, sim, mas fora do texto que os agentes leem.** O documento mostra só o estado
   atual. O "por quê" e o "antes" ficam no git (um commit por mudança) e num registro de decisões
   do produto. Se o histórico ficar dentro do documento, os modelos leem frases antigas como se
   valessem, e cada chamada fica mais cara.

## 3. Dois tipos de documento

| | **A. Documentos de direção** (o que a fábrica sabe do produto) | **B. Documentos entregáveis** (o que o produto publica ou usa) |
|---|---|---|
| Para quê | orientar as decisões dos agentes | ser lido por clientes, testadores, parceiros, lojas, o público |
| Exemplos | modelo de negócio, cliente, posicionamento, **voz e marca**, preços, glossário, concorrentes, hipóteses, plano de marketing; **decisões do produto** (o caso "sem loja"); **constituição**; épicos e fases (já mudam na hora, na reunião) | contratos, termos de uso, política de privacidade, textos da landing page e do site, peças publicitárias, e-mails, guia do testador, manual, texto de loja, FAQ |
| Quem decide o conteúdo | o fundador, numa conversa | o fundador pede; a fábrica escreve e revisa |
| Como muda | **na hora**, pelo agente que conduz a conversa, com confirmação | **card** do tipo `docs` (rota do redator, revisão do PO, aprovação do fundador), como hoje |
| Por quê | é o registro de uma decisão já tomada; a demora deixa a fábrica trabalhando com informação errada | tem critério de aceite, risco jurídico ou de marca, e às vezes vira código ou página |
| Onde fica | `.loompa/company/`, `.loompa/decisions/produto/`, `constitution.md` | `.loompa/docs/` ou o próprio produto (página, arquivo publicado) |

**Regra de fronteira**, para os casos em dúvida: **se um documento sai da fábrica** (é publicado,
assinado, enviado ou entra no produto), **é B**. **Se só a fábrica lê, é A.**

Casos que já existem:
- `docs/publicacao.md` (SD-006) seria **A**: um registro interno da decisão.
- `guia-testador-beta.md` (SD-004) é **B**: os testadores leem.
- `como-jogar.html` é **B**: está no produto.

**A ADR de arquitetura de cada história** (`.loompa/decisions/NNNN-<história>-…`) não entra em
nenhum dos dois tipos. Continua sendo escrita pelo Arquiteto dentro da história, como registro
técnico. Quando uma decisão de produto contradiz uma ADR antiga, a ADR **não é reescrita**: ela
ganha uma linha "substituída por PD-NNN" (§6).

## 4. Como funciona a edição na hora (tipo A)

### 4.1 Onde

Em qualquer conversa: reunião de sprint, brainstorm, chat de documentos e conversa livre com o
Master. O agente que conduz (o PO na reunião, o PM no brainstorm, o Master no chat de documentos)
reconhece que a fala do fundador muda um fato de um documento A e propõe a edição. O fundador
também pode pedir diretamente: "atualize o modelo de negócio: o domínio agora é gratuito".

### 4.2 O que o modelo devolve

Uma operação nova no rascunho da conversa (ADR-0010), validada por `apply_ops`:

```json
{"op": "doc_edit", "doc": "business",
 "sections": [{"heading": "Custos", "before": "…texto atual…", "after": "…texto novo…"}],
 "why": "Publicação como site gratuito, sem domínio comprado (C-107)"}
```

- **A edição é por seção, nunca o documento inteiro.** O código aplica. Se o `before` não
  confere com o texto atual, a operação é recusada e o modelo tenta de novo com o texto atual.
  Isso reaproveita a lição da SD-005 e a guarda `lost_sections`.
- **Só documentos da lista A** (`company.DOCS`, `constitution`, `decisions/produto`). Um pedido
  sobre um documento B vira, na mesma conversa, uma proposta de card, como hoje.
- **Seção nova** é permitida (`before` vazio). **Remover uma seção** precisa de confirmação
  explícita, com o texto que sai à vista.

### 4.3 O que o fundador vê e confirma

No painel, a operação aparece como um cartão de diferença: o documento, cada seção com o antes
riscado e o depois destacado, e o motivo. Os botões são **Aplicar**, **Ajustar** (o fundador
escreve a correção e o agente refaz) e **Descartar**.

Nada é gravado antes de Aplicar. Numa reunião, a edição aplicada vale **na hora**: não espera o
OK final da reunião, porque é uma decisão independente do sprint.

### 4.4 O que acontece ao aplicar (tudo em código)

1. **Escreve** as seções no arquivo e atualiza o cabeçalho de versão do documento: uma linha só,
   por exemplo `Versão 7 · 02/11/2026 · C-112`.
2. **Commit** imediato, pelo Deployer (ADR-0008): `docs(empresa): business — custos sem domínio
   (C-112)`.
3. **Registro de decisão** (§6): se a mudança é uma decisão de produto, cria ou atualiza um
   `PD-NNN`.
4. **Memória:** reindexa o documento no índice de memória (FTS), para os agentes e o cofre
   acharem a versão nova.
5. **Evento** `doc.edited` (documento, versão, seções, conversa), visível no rastro e no cofre.
6. **Checagem de impacto** (§5).

### 4.5 Constituição

A constituição segue o mesmo caminho, com uma diferença: ela é a regra dos agentes. Por isso, a
prévia mostra também quais etapas e verificações leem a regra alterada (as seções da
constituição já têm dono por papel). O caderno de lições (ADR-0057) continua propondo regras
pelo caminho atual; a edição na hora é para o fundador.

### 4.6 Edição direta no cofre (a v2 que a ADR-0050 deixou para depois)

O botão **Editar** no leitor do cofre, só para documentos A, usa o mesmo caminho: diferença,
Aplicar, commit, impacto. É útil para corrigir um número sem abrir conversa.

## 5. Propagação: a checagem de impacto

Depois de Aplicar, uma chamada barata (tier de rotina) recebe a diferença aplicada e uma lista
montada em código. Ela devolve propostas, e o fundador decide na mesma conversa.

**O que ela lê, montado em código, sem modelo:**
- **Cards do backlog e do sprint** cujo título ou descrição citam os termos que saíram (busca
  FTS pelas palavras do `before` que não estão no `after`, por exemplo "Play Store", "conta de
  desenvolvedor", "domínio").
- **Épicos e fases** com a mesma busca.
- **Histórias em andamento**, com o pedido original e a etapa em que estão.
- **Outros documentos A** que repetem o fato (por exemplo, `pricing.md` citando o custo do
  domínio).
- **Documentos B publicados** que dependem do fato (o guia do testador citava a loja).

**O que ela pode propor** (operações no mesmo rascunho, cada uma com seu Aplicar):

| Alvo | Proposta | Quem executa |
|---|---|---|
| Outro documento A | `doc_edit` | na hora, como §4 |
| Card do backlog que perdeu o sentido | retirar, pelo caminho da ADR-0079 | PO, no commit da conversa |
| Card que precisa mudar | `amend` com o texto novo | PO |
| História em andamento | nota para a história (§7) | a fábrica, na próxima etapa |
| Documento B desatualizado | card `docs` de ajuste | PO; segue a rota de documentação |
| Registros antigos (specs, aprendizados, relatórios datados) | **nada**: são história | — |

Os registros antigos nunca são reescritos. É o que a SD-006 descobriu do jeito caro: "referências
vivas" e "registros datados" não são a mesma coisa. Para a busca não confundir as duas, ela ignora
specs de histórias encerradas, aprendizados e relatórios.

## 6. Histórico de versões e registro de decisões

**Três camadas, cada uma com seu leitor:**

1. **O documento (estado atual).** Os agentes leem só ele. Tem uma linha de cabeçalho com versão,
   data e conversa, e nenhum histórico no corpo.
2. **O git (cada versão, palavra por palavra).** Um commit por edição, com a conversa na
   mensagem. Desde c8c0f81, nada da pasta `.loompa/` fica fora do git, e a varredura de fechamento
   pega o que escapar.
3. **O registro de decisões do produto (o porquê).** `.loompa/decisions/produto/PD-NNN-<nome>.md`,
   um por decisão de direção, no formato curto de ADR: contexto, decisão, consequências,
   documentos alterados (com as versões), cards afetados, conversa de origem, data. O caso desta
   semana seria o `PD-001 — Publicação sem loja: site gratuito e PWA`.
   - Uma decisão revertida não é apagada: ganha o status "substituída por PD-NNN".
   - Os agentes não leem o registro inteiro em toda chamada. Ele entra quando a pergunta é
     "por quê", pelo índice de memória: tipo `decision`, pesquisável no cofre.

**No cofre (painel):**
- Na aba **Histórico** de cada documento A: a lista de versões (data, conversa, motivo, quem
  confirmou), lida do git.
- Ao clicar numa versão, a diferença em relação à anterior.
- O botão **Restaurar esta versão**, que gera um `doc_edit` com Aplicar, nunca um `git revert`
  escondido.
- Na pasta **Decisões do produto**: os `PD-NNN`, com os links para os documentos e as versões.

**Por que não um "## Histórico" dentro de cada documento:**
- os modelos leem a frase antiga como regra;
- cada chamada paga pelos tokens do passado;
- duas fontes do mesmo histórico (o texto e o git) divergem com o tempo.

## 7. Histórias em andamento quando um documento muda

Uma história lê os documentos a cada etapa. Se o documento muda no meio, a etapa seguinte lê a
versão nova. Isso é desejável, mas a história precisa saber.

- **Versão por etapa.** Ao começar a spec, o plano, o desenvolvimento e a revisão, a história
  registra a versão de cada documento A que o papel daquela etapa lê. O dado já está à mão:
  `company_block` monta o bloco por papel.
- **Mudou no meio:** a próxima etapa recebe uma nota no prompt, como "O documento `business`
  mudou da versão 6 para a 7 depois da spec: <diferença>. Confira se a spec ainda vale." Se a
  checagem de impacto (§5) marcou a história como afetada, ela vai à revisão de critérios
  (ADR-0063) antes de seguir.
- **Revisão final:** o Inspector julga a entrega contra a versão que a spec usou, mais as
  mudanças anotadas. Uma entrega correta para a versão 6 não é reprovada por uma mudança da
  versão 7 que ninguém pediu para ela incorporar. O caso vira nota para o fundador, não falha.

## 8. O que muda nos cards do tipo `docs` (tipo B)

- **A triagem do PO** (ADR-0017) passa a classificar o alvo. Um pedido de card `docs` para um
  documento A é recusado com o motivo "isso muda na hora; confirme a edição", e a conversa abre a
  `doc_edit` correspondente.
- **A rota de documentação** (ADR-0052) passa a valer só para documentos B. Ela continua com tudo
  o que foi corrigido no SP-036:
  - editar o existente;
  - a guarda de seções;
  - nunca relatar trabalho não feito;
  - gravar no git ao aprovar.
- **Documentos B que viram código ou página** (o texto do site, a página "Sobre" da SF-053)
  continuam na rota de código, como hoje.
- **O chat de documentos** (ADR-0050 §5) ganha os dois caminhos: Aplicar para documentos A e
  "Enviar ao PO" para documentos B.

## 9. Fases de implementação

| Fase | O quê | Arquivos principais | Teste |
|---|---|---|---|
| **D1** | ADR-0080 com esta separação. Lista de documentos A no código (`company.py`: `DIRECTION_DOCS`, mais constituição e decisões do produto). Regra de fronteira na triagem do PO | `company.py`, `product_owner.py` (triagem), `docs/adr/0080-…` | a triagem recusa card `docs` para `business.md` e aceita para `termos-de-uso.md` |
| **D2** | Operação `doc_edit` no rascunho, validada por `apply_ops`, aplicada em código por seção, com cabeçalho de versão. Commit pelo Deployer. Reindexação da memória. Evento `doc.edited` | `conversations.py`, `agents/conversation.py`, `company.py` (`apply_edit`), `agents/deployer.py` (`record_doc_edit`) | `before` que não confere é recusado; uma seção muda e as outras ficam intactas; um commit por Aplicar; dry-run com script |
| **D3** | Painel: o cartão de diferença com Aplicar, Ajustar e Descartar em todas as conversas | `ChatModal.tsx`, componente `DocEditCard` | build, mais a conferência visual no painel |
| **D4** | Registro de decisões do produto (`PD-NNN`), criado ao aplicar uma mudança de direção, e pasta "Decisões do produto" no cofre | `decisions/produto`, `vault.py`, `VaultModal.tsx` | `PD` com os documentos e as versões ligados; o status "substituída" |
| **D5** | Checagem de impacto: busca em código mais uma chamada de rotina; propostas como operações no rascunho | `doc_impact.py` (novo), `agents/conversation.py` | **reproduzir o caso C-107**: trocar "Play Store" por site no `business.md` propõe retirar os 4 cards da loja, a nota para a história em andamento e um card B para o guia do testador; não propõe nada para specs encerradas |
| **D6** | Versão por etapa nas histórias, nota quando o documento muda no meio, e o Inspector julgando contra a versão da spec | `engine/graph.py`, `agents/base.py` (`company_block` com versão), `agents/inspector.py` | uma história no plano recebe a nota; uma entrega para a v6 não é reprovada pela v7 |
| **D7** | Cofre: a aba Histórico (versões do git, diferença, Restaurar) e o botão Editar para documentos A | `vault.py`, `dashboard/app.py`, `VaultModal.tsx` | restaurar gera um `doc_edit`; editar no cofre passa pelo mesmo caminho |
| **D8** | Medição no sprint seguinte: quantas edições na hora, quantas propostas de impacto aceitas, cards `docs` evitados, custo | relatório do sprint | — |

**Ordem:** D1 → D2 → D3 já resolvem o caso principal: a decisão vira verdade na hora. D5 é o que
evita os SD-004/006 da vida. D4, D6 e D7 completam o histórico e a segurança.

**Custo esperado por edição:**
- a edição: uma chamada do agente que já está na conversa;
- a checagem de impacto: uma chamada de rotina, na casa de US$ 0,005;
- o resto é código e git.

Comparando: os três cards do caso "sem loja" custaram US$ 0,25 e cerca de dois sprints.

## 10. Riscos e cuidados

- **Edição errada aplicada na hora.** Mitigações: a confirmação com a diferença à vista, o
  Restaurar no cofre e o commit por edição.
- **Fala ambígua virando edição.** O agente só propõe `doc_edit` quando a fala afirma um fato ou
  uma decisão. Uma hipótese ("e se a gente…") vira pergunta, não edição. O prompt diz isso, e a
  bancada mede.
- **Documento A usado como entrega.** A regra de fronteira e a triagem do PO cuidam disso. Na
  dúvida, o agente pergunta ao fundador qual dos dois é.
- **Conflito com uma história que escreve o mesmo documento.** Hoje uma história de documentação
  pode escrever num documento da empresa (como a SD-005). Com D1, documento A não é mais alvo de
  card, e o conflito some. Até lá vale a guarda atual: documento em revisão não é commitado como
  edição do fundador (88b8389).
- **Prompts:** agnósticos e em inglês (regra do projeto), com os marcadores do dry-run
  preservados. O texto ao fundador é em pt-BR e passa por `audit_executive_text`.

## 11. Fora de escopo

- Escrever documentos B na hora: continuam como card, porque têm critério e risco.
- Reescrever registros datados (specs, aprendizados, relatórios).
- Edição colaborativa em tempo real ou comentários por linha no cofre.
