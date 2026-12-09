# Modo harness: a fábrica trabalhando na sessão do Claude Code que você abre

No modo harness, os papéis escolhidos fazem o trabalho de modelo numa sessão do Claude Code aberta por você, na cota do seu plano (Pro, Max ou Team). O Loompa continua igual:
- o mesmo fluxo;
- os mesmos arquivos, commits e portões;
- os mesmos sprints, épicos e histórias;
- o painel ao vivo.

A decisão técnica está na ADR-0096.

## O que o Loompa faz e o que ele nunca faz

- **Faz:** oferece cada trabalho numa fila, confere cada ferramenta antes de ela rodar, recebe a resposta e segue o fluxo.
- **Nunca faz:**
  - abrir o Claude Code ou usar o seu login;
  - chamar `claude -p`;
  - ler as suas credenciais.

  Quem abre e encerra a sessão é você. É isso que mantém o uso dentro dos termos da Anthropic.

## Instalar e ligar (uma vez por fábrica)

Desde 09/12, uma fábrica nova já nasce no modo harness, com todos os papéis (e o Wonka). Uma fábrica criada antes continua como estava. Para voltar às chaves de API, desmarque em **Configurações › Modo harness** ou rode `loompa setup` e escolha **1) Chaves de API**. O modo de simulação (`--dry-run`) nunca usa a sessão.

1. Instale o Claude Code e entre com a sua conta do plano.
2. Numa fábrica antiga, ligue o modo de um destes jeitos:
   - no painel: **Configurações › Modo harness**. Marque "Ligar o modo harness", escolha os papéis e salve.
   - no terminal: rode `loompa setup` e escolha **2) Modo harness** no primeiro passo. Isso liga todos os papéis.
3. Gere os arquivos da sessão:
   - no painel: botão **Gerar arquivos da sessão**;
   - no terminal: `loompa harness setup`.

   Os arquivos ficam em `.loompa/harness/`, fora do código do produto: o servidor MCP, os hooks e os dois subagentes. Não é preciso instalar nada no Claude Code: o comando de abrir carrega tudo.

## Abrir a sessão (sempre que a fábrica for trabalhar)

1. No seu terminal, na pasta da fábrica, rode o comando que o passo anterior mostrou. Ele começa com `claude --model sonnet --mcp-config ... --settings ... --agents ...`. A sessão principal só distribui o trabalho, e um modelo leve basta para isso. Cada subagente roda no modelo do tier dele.
2. Na sessão, digite `/mcp__loompa__run`. A sessão passa a esperar trabalho sem gastar nada, e só age quando a fábrica põe algo na fila.
3. Deixe a sessão aberta enquanto a fábrica trabalha. No topo do painel, o selo **Modo harness** mostra se há sessão aberta, o que está em andamento e o que espera.

## Conduzir a fábrica pela sessão (opcional)

O painel continua funcionando. Se preferir, a sessão também conduz:

| Comando | O que faz |
|---|---|
| `/mcp__loompa__founder` | mostra o status da fábrica e a caixa de entrada, e passa as suas respostas |
| `/mcp__loompa__sprint` | conduz a reunião de sprint com o PO, passando as suas mensagens |

A sessão leva as suas palavras e nunca decide por você.

## Configurar (Configurações › Modo harness)

- **Plano:** só o Claude Code por enquanto. Google Antigravity, Codex, DeepSeek, OpenCode e MiMo aparecem como "em breve".
- **Papéis:**
  - cada papel marcado roda na sessão; os outros seguem nas rotas de modelos;
  - cada chamada roda num subagente, e a sessão principal só distribui o trabalho, então o contexto dela fica pequeno;
  - o Worker, o Arquiteto, o Inspector, o UX e o Analista seguem no mesmo subagente durante as rodadas de uma etapa: um plano corrigido ou uma revisão confirmada continuam no contexto que já têm;
  - os outros papéis (PO, Product, PM, Deployer, Master) ganham um subagente novo a cada chamada.
- **Tier do Worker:** o mesmo subagente faz todas as tarefas da história, então o tier dele segue a complexidade da história, com a mesma escada do modo API:
  - simples começa no tier 3, sobe para o 2 na 3ª tentativa e depois para o 1;
  - padrão começa no tier 2 e sobe para o 1 na 3ª tentativa;
  - complexa começa no tier 2 e sobe para o 1 já na 2ª tentativa.

  Quando o tier sobe, um subagente novo assume no modelo de cima.
- **Vagas:** a fábrica entrega à sessão só o que cabe nas histórias em paralelo (`Histórias em paralelo`, nas Configurações). A história seguinte espera uma vaga, e o painel mostra "na fila do harness" sem a borda âmbar.
- **Limite do plano (5h ou semanal):** a sessão avisa a fábrica (`plan_limit`). Os trabalhos esperam, sem nada ser cancelado ou recomeçado, e os cards mostram "esperando a cota do plano voltar". Quando a cota volta, a sessão retoma de onde parou. Num limite de dias, chega uma nota na Caixa de Entrada. A fábrica nunca troca de rota sozinha.
- **Tokens:** os tokens de cada sessão são lidos do registro local da própria sessão do Claude Code e aparecem no Phoenix e nos relatórios.
- **Modelo e esforço por tier:** o tier de cada papel, definido em "Modelos e papéis", escolhe o modelo (haiku, sonnet, opus, fable) e o esforço (low a max).
- **Sem raciocínio:** é o esforço usado quando o raciocínio de um papel foi desligado. O Claude Code não tem "desligado", então o padrão é `low`.
- **Tempos:**
  - quanto tempo um trabalho espera por uma sessão;
  - quanto dura a sessão de um papel;
  - quanto dura uma tarefa do Worker.

## Alternar entre os modos

Pode alternar a qualquer momento. Tudo o que a fábrica guarda é o mesmo nos dois modos: histórias, specs, planos, commits, rodadas de correção e relatórios. Uma rodada começada num modo continua no outro.

## Pausar e parar

- **Pausar:** nenhum trabalho novo começa. O que está na sessão termina, e a história continua de onde parou quando você retoma.
- **Parar, recomeçar ou retirar uma história:**
  - o trabalho em andamento é cancelado;
  - a sessão é avisada na hora e encerra o subagente;
  - nenhuma escrita dele é aceita depois disso.

## Quando algo não está certo

O painel e a própria sessão avisam nestes casos:

| Situação | Aviso |
|---|---|
| Sessão aberta fora da pasta da fábrica | Feche e abra na pasta certa. |
| Mais de uma sessão aberta | Cada trabalho vai para uma só, mas todas gastam a cota. Mantenha uma. |
| Sessão aberta com o modo desligado | Nenhum trabalho vai chegar. |
| Trabalho esperando sem sessão | O selo fica vermelho e mostra o comando para abrir. |
| Sessão fechada no meio de um trabalho | Depois de 10 minutos em silêncio, o trabalho é cancelado e a história segue como se o modelo tivesse parado de responder. |
| Painel parado | A espera desiste em 5 minutos, e nenhuma mudança é aceita. |

## O que o modo harness não traz

- A contagem de tokens ao vivo enquanto um subagente pensa.
- O custo em dólar: o trabalho conta US$ 0 no teto da fábrica, porque sai da cota do seu plano.
- As figuras geradas por modelo de imagem, como o logo. Elas continuam no provedor de imagens, se houver um configurado.

## O Wonka no modo harness

Em **Fábrica › Wonka › Modelos**, numa fábrica em modo harness, aparece a opção **Rodar o Wonka no modo harness**.
- Ela já vem com o Opus 5.5 no esforço medium.
- Vale para todas as fábricas em modo harness. As outras continuam com a lista de modelos do Wonka.
- No harness, o Wonka roda na cota do seu plano e não gasta o saldo dele.
