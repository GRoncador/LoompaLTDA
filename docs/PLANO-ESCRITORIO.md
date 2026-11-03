# Plano — camada visual do escritório (sprites e animação)

Status: **aberto em 02/11/2026**, a pedido do Gustavo ("criar a camada visual do escritório; o que usamos
até agora foi só um esboço conceitual"). Substitui o escritório desenhado por retângulos em
`dashboard-ui/src/office/scene.ts`. Documento do Founder, em pt-BR; a ADR que sai daqui é em inglês.
As etapas são E0…E8 para não colidir com a numeração das fases do plano mensal. Ponto de retomada em
"Onde retomar", no fim.

## 1. O que foi decidido (02/11)

| Tema | Decisão |
|---|---|
| Perspectiva | Top-down 3/4 (ref. 1): planta aberta, tudo visível de uma vez, paredes do fundo mostram a face |
| Clima | Noite aconchegante (ref. 2): paleta escura e quente, luminárias, brilho de monitor, janelas noturnas |
| Personagem | Oompa chibi 32×32, cabeça grande (ref. 3: cabelo verde volumoso, pele laranja, sobrancelha branca, macacão) |
| Papéis | Um corpo base + **cor do cabelo** + **cor do macacão** + **acessório** por papel (o Diretor com cabelo verde quase branco) |
| Quantidade | Um Loompa por papel; cada tarefa em paralelo vira uma **engrenagem girando** sobre a cabeça (2 tarefas, 2 engrenagens…) |
| Tema | Escritório de tecnologia com toques Wonka: cano de chocolate na parede, máquina de chocolate, esteira levando pacotes até a doca |
| Divisão | Nada de salas por time. **Sala do Diretor** fechada + **um salão compartilhado** com mesões por função; lounge é só um canto (sofá, máquina de chocolate) |
| Espaços extras | Quadro do sprint, caixa de correio, doca de deploy com esteira; a "sala do Wonka" é só uma porta |
| Movimento | Andam pelos corredores (rota em grade, andar em 4 direções); os ociosos têm vida própria |
| Eventos | Passagem de bastão (um vai falar com o próximo), bloqueio vai ao Diretor (só o Diretor mostra o "!"), comemoração na entrega, luzes baixam com o motor parado, visita do Wonka |
| Orçamento | **US$ 0**: só ferramentas gratuitas e open source |
| Método | Pixel art escrita como **grade de texto** (cada letra é uma cor da paleta), compilada em PNG por script, revisada pela IA olhando o PNG ampliado |
| Fora | Isométrico; ciclo dia/noite; reunião coletiva de sprint; sala do Wonka desenhada; som |

### Decisões tomadas por padrão (mude se quiser)

- **Tela base 640×384** (40×24 ladrilhos de 16 px), quase o tamanho de hoje (648×432): o bloco do painel não muda.
- **Mesões**: Produto (PO, Analyst, Storyteller, Metrics) e Código (Architect, Worker, Inspector); o Deployer fica no console perto da esteira. **Mudado na execução (03/11):** todos sentam de frente para a câmera, numa fileira por mesão (ver 10).
- ~~Acessórios por papel~~ — **descartado no piloto (03/11)**: ficaram difíceis de reconhecer e só atrapalhavam. Quem distingue os papéis é o **penteado** (ver 1.1).
- **Cores do macacão** = as cores que cada papel já tem no painel (`ROLE_COLORS`), para a gaveta, o rótulo e o boneco combinarem. Exceção: o Diretor (o âmbar se confundia com a pele).
- **Wonka** em quadro de 32×48: adulto, mais alto que os Oompas, de cartola, casaco roxo e bengala, com desenho próprio e sem copiar figurino de filme.
- **Engrenagens**: até 3 lado a lado; a partir de 4, três engrenagens e um "+N" em dígito de pixel.
- **TESTING** deixa de ter lâmpada de laboratório: o Inspector testando mostra engrenagem como qualquer tarefa. ~~O monitor dele exibe a tela de testes~~: com todos de frente para a câmera, os monitores aparecem de costas (ver 10).

### 1.1 Piloto antes da E0 (02-03/11): o elenco aprovado

Antes de construir a ferramenta, um piloto testou até onde o método de grade de texto chega. A cena
noturna da primeira rodada foi aprovada como está ("a cena está perfeita, siga nesse tom"). O boneco
passou por três rodadas até a aprovação. Os arquivos ficam em `art/office/pilot/`: `base.py` (o
esqueleto), `roles.py` (penteados e roupas) e as prévias `cast.png` / `cast_walk.gif`.

**Boneco base (aprovado em 03/11).** É a cabeça e o corpo da primeira rodada, tirados da referência
`art/office/refs/oompa-ref.png`, com estas correções:
- pele `#ffb300` / `#ff8f00` igual para todos;
- mãos cor de pele em bloco 3×2;
- a gola cinza virou parte da camisa;
- macacão maior na frente e nas costas, com calça branca até o sapato;
- perfil um pouco mais redondo;
- braços que balançam nas 4 direções (de perfil, manga de 4 px e mão 3×2; no balanço para trás a mão vai 3 px).

Estilo cartunesco à Pokémon Emerald, não humanoide.

**Descartado no piloto (não tentar de novo):**
- cabeças montadas com formas 3D renderizadas (proporção e cabeça mudavam, o boneco ficava "lego/Roblox");
- tons de pele variados (pareciam pele humana);
- acessórios (chapéu, óculos, fone).

**Cabelo.** Um verde só para todos (`#33691e` / `#558b2f` / `#7cb342`); apenas o Diretor é grisalho. A
diferença está na forma do penteado, sempre da família "capacete Oompa", cobrindo a orelha e com a
mesma silhueta na frente, nas costas e no perfil. Cada penteado é uma cabeça inteira desenhada como
grade de texto em cada vista (S, N, W; o E sai do W). Dois deles (black power e moicano) são gerados
por uma função a partir da forma, porque a textura é repetitiva.

**Camisa.** Quanto mais alto no organograma, mais escura a camisa; quanto mais operacional, mais clara.
É regra branda.

| Papel | Penteado | Macacão | Camisa |
|---|---|---|---|
| Diretor (Master) | o da referência, grisalho | cobre `#b45309` | chocolate `#3e2723` |
| Product Owner | colmeia de dois rolos | violeta `#a78bfa` | azul-marinho `#2c3a5e` |
| Analyst | chanel "pajem" com franja reta | turquesa `#2dd4bf` | coral `#e2675a` |
| Architect | topete inclinado (pompadour) | azul `#60a5fa` | chocolate `#4e342e` |
| Worker | arrepiado em toda a volta | esmeralda `#34d399` | amarelo-claro `#f3e09a` |
| Inspector | black power | azul-céu `#38bdf8` | ardósia `#5f6f80` |
| Deployer | moicano | rosa `#f472b6` | azul-claro `#bcd7f5` |
| Storyteller | dois coques laterais em espiral | rosa-coral `#fb7185` | creme `#efe6d2` |
| Metrics | rabo de cavalo alto | cinza `#94a3b8` | mostarda `#d4a24a` |

**Engrenagens (aprovadas em 03/11, `gears.py`).** Cinza metálico, com dentes retos, aro e furo. A grande
tem 9 dentes e 17 px; a pequena, 6 dentes e 12 px.

O encaixe é calculado, e não desenhado:
- as duas têm o mesmo passo de dente;
- a distância entre os centros é a soma dos raios primitivos;
- a pequena gira ao contrário, na razão dos dentes, sempre com o vão diante de um dente da grande;
- cada uma gira um dente em 4 quadros, então o ciclo fecha.

Conjuntos possíveis: 1 (só a grande), 2 (grande + uma pequena) ou 3 (grande + uma pequena de cada lado).
Acima de 3 tarefas, os grupos ficam lado a lado, primeiro os de 3 e depois o resto (4 = 3+1, 5 = 3+2,
7 = 3+3+1). Isso substitui o "+N" de antes.

Mãos digitando: o braço inteiro vai até o teclado e as mãos alternam.

**Wonka (aprovado em 03/11, `wonka.py`, quadro de 32×48).**
- Cartola alta ameixa com fita vermelha, cuja aba esconde o rosto (aparecem só o queixo, o sorriso e, no perfil, a ponta do nariz), e cachos ruivos escapando.
- Fraque roxo com colete creme e gravata-borboleta.
- Luvas e bengala com castão dourado.
- De perfil, as pernas abrem a partir da cintura; os braços não balançam, porque ele passeia com a mão na bengala.

Com isso, o desenho da E7 está pronto e falta só o roteiro da visita.

## 2. Layout proposto

Esquema, fora de escala; o mapa exato sai em E3 como grade ASCII.

```
┌────────────────────────────────────────────────────────┬─────────────────────┐
│ ▓PORTA▓   [janela]   ╔═ QUADRO DO SPRINT ═╗   [janela] │ estante    [janela] │
│ ▓WONKA▓  ════════ cano de chocolate ══════════╗        │                     │
│                                               ║        │   ┌─────────────┐   │
│   ┌──── MESA DE PRODUTO ─────┐                ◊ visor  │   │ mesa do     │   │
│   │ PO            Analyst    │                         │   │ Diretor     │   │
│   │ Storyteller   Metrics    │                         │   └─────────────┘   │
│   └──────────────────────────┘                         │       Master        │
│                                                        │ planta    poltrona  │
│   ┌──── MESA DE CÓDIGO ──────┐                         └──────[porta]────────┤
│   │ Architect     Worker     │                              caixa de        │
│   │ Inspector                │                              correio         │
│   └──────────────────────────┘                                              │
│                                       Deployer [console]                    │
│ ┌─ canto do lounge ────────┐       ══════ esteira ══════════════════▶[DOCA] │
│ │ sofá   tapete   máquina  │                                                │
│ │        de chocolate      │                                                │
└─┴──────────────────────────┴────────────────────────────────────────────────┘
```

- Nos mesões, a fileira de cima senta virada para baixo (de frente para a câmera, monitor de costas) e a de baixo senta de costas (encosto da cadeira desenhado por cima do boneco).
- A esteira sai de perto da Mesa de Código e termina na doca. Quando uma entrega é integrada, um pacote com laço corre por ela e some pela comporta.
- O quadro do sprint é moldura e cortiça desenhadas; os post-its são retângulos de 3×3 px pintados pelo código conforme o Kanban (uma cor por coluna), então espelham o quadro real sem arte nova.
- A porta do Wonka fica na parede do fundo. Ele entra e sai por ali, e o escritório dele nunca aparece.

## 3. Mecânicas (o que cada coisa faz na tela)

| Gatilho (dado do painel) | O que se vê |
|---|---|
| Papel com N tarefas em andamento | Sentado à mesa digitando, com N engrenagens girando sobre a cabeça |
| Papel sem tarefa | Ocioso: de vez em quando levanta e vai à máquina de chocolate, ao sofá ou conversa com outro ocioso; depois volta à mesa |
| História passa do papel A para o B | A levanta, anda até B, os dois "conversam" (balão "…"), e A volta à mesa se ainda tiver tarefa ou fica ocioso; B ganha uma engrenagem |
| Tarefa trava (BLOCKED ou esperando o Founder) | O Loompa anda até a sala do Diretor, conversa, e volta ao trabalho ou fica ocioso. **Só o Diretor** passa a mostrar o "!" (com número se houver mais de um bloqueio) até resolver |
| Nova nota pendente no inbox | Quem escreveu a nota (se ela disser o papel; senão o Diretor) leva um envelope até a caixa de correio; a bandeira sobe e pisca enquanto houver nota pendente |
| História concluída | Quem fechou dá um pulinho com confete; se houve integração, o pacote corre na esteira. Sprint fechado: todos comemoram |
| Motor pausado/parado ou orçamento esgotado | As luzes baixam, os monitores apagam e os Loompas cochilam: até 3 no sofá, os demais com a cabeça na mesa (Zzz). Ao retomar, as luzes sobem e todos voltam |
| Wonka começa a investigar | A porta abre, ele vai à sala do Diretor e conversa, depois percorre pontos de interesse (esteira, quadro do sprint, mesões), para ao lado de Loompas para conversar e examina coisas com a lupa ("?"). Ao terminar, volta ao Diretor, entrega um papel (relatório), anda até a porta e some |
| Clique num Loompa | Abre a gaveta de hoje (sem mudança). Passar o mouse mostra o nome e a linha do que ele está fazendo (`nowState`, já existe) |

Regras de coreografia:
- Cada personagem tem uma **fila de ações** (andar até, virar, animar por X s, balão, sentar, esperar). A prioridade é bloqueio > passagem de bastão > comemoração > vida ociosa. Uma ação nova de prioridade maior interrompe a vida ociosa, nunca uma conversa pela metade.
- Se os eventos chegarem mais rápido do que dá para andar, a fila se comprime: a caminhada acelera quando há mais de 2 ações na fila, e ações vencidas (do mesmo personagem, já superadas por um estado mais novo) são descartadas. O que está na tela nunca fica mais de ~10 s atrás do estado real.
- `prefers-reduced-motion`: ninguém passeia, os deslocamentos são instantâneos e ficam só os ícones.
- A cena pausa quando a aba fica oculta.

## 4. Como os sprites são feitos (pipeline gratuita, pensada para IA de CLI)

### 4.1 Por que grade de texto

Uma IA de CLI não pinta, mas escreve e corrige texto estruturado com precisão e consegue olhar um PNG.
Um sprite de 32×32 é uma grade de 32 linhas com 32 caracteres, cada um apontando para uma cor da paleta.
Isso traz quatro vantagens:
- **Encaixe exato na grade de pixels**, sem anti-aliasing nem cores fora da paleta. É o defeito nº 1 de toda saída de gerador de imagem.
- **Diff legível no git**: dá para ver que um quadro mexeu só as pernas.
- **Derivar em vez de redesenhar**: um quadro de andar é o quadro parado com as pernas trocadas, e é o redesenho que faz a IA perder a consistência.
- **Troca de cor por código**: cabelo e macacão usam letras reservadas, e o compilador as substitui pela rampa de cada papel.

### 4.2 Arquivos

```
art/office/
  STYLE.md            guia de estilo + gabarito de construção do Oompa (linhas de cabeça, olhos, corpo, pés)
  palette.yaml        letra -> nome -> hex (≤ 48 cores)
  roles.yaml          papel -> rampa do cabelo, rampa do macacão, acessório
  sprites/oompa/*.yaml        corpo base, por animação
  sprites/accessories/*.yaml  acessórios por direção
  sprites/wonka/*.yaml
  sprites/icons/*.yaml
  tiles/*.yaml        ladrilhos 16×16
  props/*.yaml        móveis e objetos (múltiplos de 16)
  map/office.txt      mapa ASCII 40×24 (cada caractere = ladrilho ou âncora de móvel/assento/ponto de interesse)
scripts/office_art.py         compilador + validador + prévias (Pillow, que já é dependência)
dashboard-ui/public/office/   saída: atlas PNG + JSON no formato que o Phaser carrega (load.atlas), anims.json, map.json
tests/test_office_art.py
```

Exemplo de sprite (formato a fechar em E0):

```yaml
size: [32, 32]
anchor: [16, 31]                 # pés: o ponto que encosta no chão e define a profundidade
points: {head: [16, 8], hand_r: [23, 22], icon: [16, 0]}
frames:
  - id: idle_s_0
    grid: |
      ................................
      ............KKKKKKKK............
      ..........KKgGGGGGGgKK..........
      ...                             # 32 linhas de 32 caracteres; '.' = transparente, nunca espaço
  - id: idle_s_1
    from: idle_s_0
    shift: {rows: [0, 26], dy: 1}    # respiração: o tronco desce 1 px
  - id: walk_s_1
    from: idle_s_0
    patch: {at: [9, 26], grid: |     # só a região das pernas muda
        ..KKK....KKK..
        ...}
```

Operações do compilador: `grid` (quadro inteiro), `from` + `patch` (sobrepõe uma sub-grade), `shift` (desloca uma faixa de linhas), `mirror` (o lado E sai do W, a menos que o E seja dado) e `layer` (acessório desenhado no ponto `head` de cada quadro, o que faz o acessório acompanhar o balanço da cabeça sem quadro novo).

### 4.3 Paleta inicial (proposta, aprovada no portão E1)

A noite é pintada na própria paleta, sem película escura por cima. A camada de luz só soma brilho
(luminárias, monitores) e escurece tudo quando o motor para. Isso funciona no Canvas e no WebGL e
mantém o pixel art fiel.

| Grupo | Letras | Hex |
|---|---|---|
| Contorno/escuros | `K` `k` | #1a1423 #2e2238 |
| Pele Oompa | `o` `O` `q` | #c8642a #f08a3c #ffb870 |
| Cabelo (troca por papel) | `h` `g` `G` | #24502a #3f8a35 #6cc24a |
| Macacão (troca por papel) | `u` `U` `y` | #8f8aa0 #d8d4e0 #f4f2f8 |
| Branco / olhos / sobrancelha | `w` | #f4f2f8 |
| Camisa listrada | `b` `B` | #3b2620 #5e3b2a |
| Madeira | `n` `N` `e` | #2a1f24 #3a2b2e #8a5a3a |
| Chocolate | `c` `C` `m` | #3d2216 #6b3a22 #a0623a |
| Parede noturna | `a` `A` `s` | #1f2a3d #2e3d55 #4a5d7a |
| Metal | `z` `Z` `x` | #3a3f4a #6b7280 #a3acb9 |
| Luz quente | `l` `L` | #ffcf6b #fff1b8 |
| Brilho de tela | `t` `T` | #1f6f8b #4fd1e8 |
| Planta | `p` `P` `v` | #1f4d2c #2f7a3a #5fb04a |
| Vermelho ("!", correio, gravata) | `r` `R` | #b8323c #ff5a5f |
| Dourado (laço, maçaneta) | `d` `D` | #b8862b #f2c14e |
| Roxo (Wonka) | `i` `I` `j` | #3f2459 #6a3d8f #9d6bc4 |

Paletas de referência gratuitas, se quisermos trocar: Lospec (ex.: Endesga 32, Resurrect 64).

### 4.4 Ciclo de produção de cada asset (a receita que a IA segue)

1. Ler `STYLE.md`, o gabarito de construção e a **folha de referência** (o golden aprovado e a fila de papéis).
2. Escrever ou corrigir a grade, derivando de um quadro aprovado sempre que possível.
3. `uv run python scripts/office_art.py check`: o validador (abaixo) precisa passar.
4. `… preview <id>`: gera um PNG ampliado ×8 com linhas de grade, mais o asset ao lado do golden e sobre o piso noturno. A IA lê o PNG e confere contra a lista de critérios.
5. Fazer no máximo 3 rodadas por asset. Se não convergir, para e mostra ao Gustavo as prévias e a dúvida, em vez de seguir chutando.
6. Compilar e commitar a fonte (`art/`) e a saída (`public/office/`) juntas.

Opcional e gratuito: o Gemini CLI com a extensão Nano Banana (cota gratuita que circula em blogs, não
confirmada pelo Google) pode gerar uma **imagem de conceito** grande (mood do salão, Oompa em várias
vistas). O comando `office_art.py quantize conceito.png --size 32 --palette` reduz a imagem à grade e à
paleta e cospe uma grade inicial para a IA limpar. A imagem só serve de ponto de partida: nada sai do
gerador direto para o jogo.

Retoque manual pelo Gustavo, se quiser: Pixelorama (MIT) ou LibreSprite (GPL), ambos gratuitos.
`office_art.py import arte.png` volta o PNG editado para a grade, então a edição manual faz o caminho
de volta para a fonte.

### 4.5 Critérios de aceite (o validador checa o que dá; a revisão visual checa o resto)

Checados em código (`check`):
- Só cores da paleta; alfa só 0 ou 255.
- Tamanho exato; todas as linhas com a mesma largura; `.` e nunca espaço.
- Personagem: pés na linha da âncora em **todo** quadro (nada de boneco que "flutua" entre quadros); contorno `K`/`k` fechado em todo pixel opaco vizinho de transparente.
- Nenhum pixel órfão: um pixel isolado de cor diferente de todos os 8 vizinhos é sinalizado, salvo se marcado como detalhe.
- Letras de troca (`h g G`, `u U y`) só nas regiões de cabelo e macacão.
- Deriva entre quadros da mesma animação: se um quadro difere do anterior em mais de ~25% dos pixels opacos, é sinal de redesenho. O validador avisa e não reprova.
- No máximo ~14 cores por sprite de personagem.

Checados na revisão visual (prévia):
- **Silhueta**: na prévia em preto chapado, os 9 papéis se distinguem pelo acessório.
- **Leitura em 1×**: ainda se lê o que é sem zoom; rosto com olhos e sobrancelha visíveis.
- **Contraste** com o piso noturno: o contorno separa o boneco do chão (a prévia mostra o asset sobre o piso).
- Luz vindo de cima-esquerda em todos os assets; volume de 3 tons por material (sombra, base, luz).
- Animações: andar com 4 quadros a 8 fps (contato, passagem, contato, passagem); respirar com 2 quadros a 2 fps; digitar com 3 quadros a 10 fps; falar com 2 quadros a 4 fps; comemorar com 4 quadros a 10 fps; engrenagem com 4 quadros a 8 fps.

## 5. Inventário de assets

### 5.1 Oompa base (32×32) — desenhado uma vez, vale para os 9 papéis

O lado E sai do W por espelho.

| ID | Animação | Direções desenhadas | Quadros | Deriva de |
|---|---|---|---|---|
| OB-01 | parado (respira) | S, N, W | 2 | **golden** (desenho completo) |
| OB-02 | andar | S, N, W | 4 | OB-01 + patch de pernas e braços |
| OB-03 | sentado | S, N | 1 | OB-01 (pernas dobradas) |
| OB-04 | digitar | S, N | 3 | OB-03 + patch de braços |
| OB-05 | falar | S, N, W | 2 | OB-01 + patch de boca e braço |
| OB-06 | cochilar na mesa | S, N | 2 | OB-03 (cabeça baixa) |
| OB-07 | cochilar no sofá | S | 2 | OB-03 |
| OB-08 | comemorar (pulo) | S | 4 | OB-01 |

São 42 quadros desenhados e 56 com espelho. Itens carregados (envelope, relatório) são uma camada no
ponto `hand_r` do andar; não pedem quadro novo.

### 5.2 Papéis

| ID | O que | Quantidade |
|---|---|---|
| RL-01 | `roles.yaml`: cabelo (verde ou grisalho), macacão e camisa de cada papel | dados |
| HS-01…09 | penteado por papel: cabeça inteira nas vistas S, N e W, até 6 linhas acima da cabeça e 2 colunas além dela | 27 grades (já feitas no piloto, ver 1.1) |

### 5.3 Wonka (32×48)

| ID | Animação | Direções | Quadros |
|---|---|---|---|
| WK-01 | parado (golden do Wonka) | S, N, W | 2 |
| WK-02 | andar (com bengala) | S, N, W | 4 |
| WK-03 | falar | S, W | 2 |
| WK-04 | examinar com lupa | S, W | 2 |
| WK-05 | entregar relatório | S, W | 2 |

São 28 quadros.

### 5.4 Ícones e efeitos

| ID | O que | Tamanho | Quadros |
|---|---|---|---|
| IC-01 | engrenagem | 9×9 | 4 |
| IC-02 | balão "!" (só o Diretor) | 10×12 | 2 (pulsar) |
| IC-03 | balão de fala "…" | 12×9 | 3 |
| IC-04 | Zzz | 10×10 | 3 |
| IC-05 | "?" do Wonka investigando | 8×10 | 2 |
| IC-06 | envelope / relatório / pacote com laço | 8×6 / 7×9 / 12×10 | 1 cada |
| IC-07 | dígitos 0–9 e "+" (fonte de pixel) | 3×5 | 11 |
| — | confete, brilho, piscar | partículas do Phaser em cores da paleta | código |

### 5.5 Ladrilhos (16×16)

| ID | O que | Quantidade aprox. |
|---|---|---|
| TL-01 | piso de tábua escura (3 variações, sorteadas pelo mapa) | 3 |
| TL-02 | tapete da sala do Diretor (9 peças: cantos, bordas, miolo) | 9 |
| TL-03 | tapete do lounge (9 peças) | 9 |
| TL-04 | parede do fundo: arremate de cima + 2 linhas de face; lisa e com rodapé | 4 |
| TL-05 | divisória da sala do Diretor (vidro e madeira): horizontal, vertical, 4 cantos, vão da porta | 8 |
| TL-06 | sombra de parede no piso (faixa de contato) | 2 |

### 5.6 Móveis e objetos (múltiplos de 16; profundidade pela linha de base)

| ID | O que | Ladrilhos | Animação |
|---|---|---|---|
| PR-01 | mesão modular (ponta esq., miolo, ponta dir.), para variar o comprimento no mapa | 3 peças ×1×3 | — |
| PR-02 | monitor de frente e de costas | 1×1 cada | tela: código rolando (3), testes (2), desligado (1) |
| PR-03 | cadeira de escritório virada para S e para N + encosto por cima | 1×2 | — |
| PR-04 | mesa do Diretor + poltrona | 4×2, 2×2 | — |
| PR-05 | estante | 2×3 | — |
| PR-06 | planta pequena e grande | 1×2, 2×3 | — |
| PR-07 | luminária de chão e de mesa | 1×3, 1×1 | acesa/apagada |
| PR-08 | sofá de frente | 4×2 | — |
| PR-09 | máquina de chocolate | 2×3 | pingar/vapor (3) |
| PR-10 | caixa de correio | 1×2 | bandeira abaixada/levantada + piscar (3) |
| PR-11 | quadro do sprint (moldura + cortiça; post-its pelo código) | 6×3 | — |
| PR-12 | esteira: trecho reto, pontas | 1×1 | esteira andando (4) |
| PR-13 | doca com comporta | 2×3 | abrir/fechar (3) |
| PR-14 | console do Deployer | 2×2 | tela (2) |
| PR-15 | porta do Wonka (roxa, maçaneta dourada) | 2×3 | fechada → aberta (3) |
| PR-16 | porta de vidro do Diretor | 2×3 | fechada/aberta (2) |
| PR-17 | janela noturna (lua e estrelas) | 2×2 | estrela piscando (2) |
| PR-18 | cano de chocolate: reto H e V, 2 curvas, trecho de vidro, registro | 1×1 | vidro com fluxo (4) |
| PR-19 | relógio de parede (ponteiros pela hora real, desenhados pelo código) | 1×1 | código |
| PR-20 | miudezas: tigela de doces, lixeira, caixas, caneca | 1×1 | — |

Luz: as manchas de luz (luminárias, monitores, porta do Wonka abrindo) são texturas radiais em 3–4
faixas de alfa geradas pelo código, com mistura aditiva. Não pedem arte.

## 6. Mudanças fora da arte

**Backend (pequena, com teste):** o snapshot do painel ganha `agents[].tasks: [{story_id, stage}]`,
montado das histórias em execução (`scheduler.in_flight()`) e da etapa de cada uma, mapeada para o
papel que trabalha nela. Hoje o registro do agente guarda uma só história por papel, e as tarefas em
paralelo se sobrescrevem. O campo `room` sai, porque o assento passa a vir do mapa. O estado do Wonka
vem do que o painel já usa (`/wonka/activity` e a faixa de tarefas em segundo plano), a confirmar em E5.
Os serviços ocultos (ops, finance, kaizen) continuam fora.

**Frontend:** o escritório vira módulos em `dashboard-ui/src/office/`:
- `map.ts`: carrega `map.json` (ladrilhos, móveis, assentos por papel, pontos de interesse, grade de caminhada).
- `pathfind.ts`: A* numa grade de 40×24, código próprio de ~60 linhas, sem dependência.
- `actor.ts`: personagem com fila de ações, animação por direção, ícones sobre a cabeça e profundidade pela linha dos pés.
- `choreo.ts`: compara dois snapshots seguidos e produz eventos (passagem A→B, bloqueio, conclusão, nota nova, pausa, Wonka). É uma função pura, testável.
- `lights.ts`: manchas de luz e o "luzes baixam".
- `wonka.ts`: o roteiro da visita.
- `scene.ts`: monta tudo.

O componente `Office.tsx` mantém a mesma interface (`agents`, `onSelect`). Escala: zoom inteiro (2×,
3×) quando o bloco comporta e FIT com `roundPixels` quando não, para evitar pixels de tamanhos
desiguais.

**ADR nova** (inglês), escrita em E5 depois de ler a ADR-0004 (stack do painel): pipeline de arte em
grade de texto, modelo de coreografia por diferença de snapshots e o campo `tasks`.

A cada etapa: testes do que mudou, `ruff`, `npm run build` com o bundle commitado (CLAUDE.md) e commit
semântico em `dev`.

## 7. Ordem de execução e portões

Cada portão é uma aprovação do Gustavo sobre uma imagem concreta (PNG no chat ou o painel rodando).
Nada da etapa seguinte é produzido antes disso, porque tudo deriva do que foi aprovado: um golden ruim
multiplica o retrabalho por 56 quadros.

| Etapa | Entrega | Portão |
|---|---|---|
| **E0 — Ferramenta** | `office_art.py` (compilar, validar, prever, espelhar, camadas, quantizar, importar PNG), formato YAML, testes do compilador, sprite de teste | testes verdes; nada para aprovar |
| **E1 — Estilo** | `palette.yaml`, `STYLE.md` com gabarito de construção, cartela de cores, um **mock de clima**: piso, parede, janela e luminária com uma mancha de luz | **Gustavo aprova paleta e clima** |
| **E2 — Golden** | Oompa base parado em S (desenho completo), depois N e W derivados; `roles.yaml` + 10 acessórios; **folha da fila**: os 9 papéis lado a lado, em cor e em silhueta | **Gustavo aprova a fila** (o portão mais importante) |
| **E3 — Cenário** | ladrilhos, móveis, `map/office.txt`; **render estático do escritório inteiro** à noite, com os 9 parados nos assentos | **Gustavo aprova layout e clima** |
| **E4 — Animações** | OB-02…08, ícones IC-01…07; folhas de contato por animação; uma página de bancada só de desenvolvimento (`?office=sandbox`) que toca cada animação no Phaser | **Gustavo vê a bancada no painel** |
| **E5 — Motor** | `tasks` no backend (teste); `map`/`pathfind`/`actor`/`lights`/`scene` novos substituindo o `scene.ts` atual; assentos, engrenagens, digitar, vida ociosa; ADR | painel ao vivo com dry-run |
| **E6 — Coreografia** | `choreo.ts` com testes: passagem de bastão, bloqueio → Diretor "!", correio, quadro do sprint, esteira e doca, comemoração, luzes baixam | um sprint de verdade assistido no painel |
| **E7 — Wonka** | WK-01…05 + roteiro da visita (porta → Diretor → pontos de interesse → relatório → porta) | **Gustavo aprova o Wonka** numa investigação real ou simulada |
| **E8 — Acabamento** | animações de ambiente (cano com fluxo, vapor da máquina, estrela, relógio), movimento reduzido, pausa com a aba oculta, desempenho (≤ 2% de CPU parado), limpeza do código antigo | fechamento |

Esforço: E0–E1 cabem em uma sessão; E2 em uma ou duas (iterações de golden); E3 em uma ou duas; E4
em duas; E5 e E6 em uma ou duas cada; E7 e E8 em uma cada.

## 8. Riscos e como contornar

- **A IA desenha mal o golden.** É o maior risco. Para contornar: gabarito de construção com linhas
  fixas, o retrato do Oompa (ref. 3) como referência de forma, a grade inicial podendo sair do
  `quantize` de um conceito do Gemini, e no máximo 3 rodadas antes de pedir ajuda. Último recurso
  gratuito: o Gustavo retoca o golden no Pixelorama e o `import` devolve a grade, e daí em diante tudo
  deriva dele.
- **Deriva entre quadros.** Contornada com `from` + `patch`, o aviso de deriva do validador e a revisão
  ao lado do golden.
- **Baixo contraste à noite.** O contorno escuro mais uma rampa de luz no cabelo e no macacão
  resolvem; a prévia sempre mostra o asset sobre o piso noturno.
- **Escala não inteira deixa pixels desiguais.** Contornada com zoom inteiro quando cabe.
- **Mistura aditiva no Canvas.** O Phaser suporta (`lighter`). Se der problema, o jogo passa para `AUTO` (WebGL com recuo para Canvas).
- **Eventos rápidos demais.** Contornados com a compressão da fila e o limite de ~10 s de atraso.

## 9. Alternativas de terceiros (não escolhidas: o orçamento é zero)

Ficam registradas caso a decisão mude. Os preços circulam em comparações de set/2026 e precisam ser
confirmados no site de cada uma.

| Opção | O que resolve | Custo |
|---|---|---|
| PixelLab | Gera personagem com 4 ou 8 direções, animações e tilesets. Tem servidor MCP que o Claude Code chama direto. Os sprites de terno vieram daqui | ~US$ 12/mês (a confirmar), com algumas gerações de teste grátis |
| Aseprite | Editor de pixel art de referência, com folhas de animação | ~US$ 20 uma vez; ou compilar o código-fonte (gratuito para uso próprio) |
| Pacotes de interiores pixel art (itch.io, ex.: LimeZu) | Cenário pronto e consistente | alguns dólares, uso único; licença por pacote |
| Gemini API paga | Mais conceitos além da cota gratuita | ~US$ 0,04 por imagem (não confirmado) |

Gratuitos considerados e descartados como fonte principal:
- **ComfyUI + LoRA de pixel art (FLUX.2 Klein, Apache-2.0):** só tem modelos de 4 direções, é lento no Mac e precisa limpar a grade em toda saída.
- **Pacotes CC0 da Kenney:** não há um de escritório em 16 px, e o estilo não casaria com o nosso. Servem só de referência.

## 10. Execução (03/11): o que foi construído

O Gustavo pediu para seguir o plano até o fim e deixar para o final tudo que precisa de aprovação.
Tudo abaixo está feito e testado; os portões ficaram para a revisão no fim (ver "Onde retomar").

**E0 — Ferramenta** (`scripts/office_art.py`, `art/office/officeart/`, `tests/test_office_art.py`)
- Comandos: `check`, `build`, `sheet`, `preview`, `gate` (as imagens de aprovação), `quantize` e `import`.
- O formato não é YAML, como previa a 4.2: são módulos Python com as grades. O piloto mostrou que os
  personagens são montados (penteado de cabeça inteira sobre o boneco, black power e moicano gerados,
  engrenagens calculadas), e um formato de remendos não expressa isso.
- O piloto foi convertido sem mudar nenhum pixel (conferido quadro a quadro, 0 diferenças). Os
  scripts do piloto saíram; as folhas aprovadas foram para `art/office/refs/approved/`.
- Os quadros aprovados (parado e andando dos 9, o Wonka, as engrenagens) estão travados por um
  resumo no teste: mudar qualquer um deles passa a ser uma decisão, e não um acidente.

**E1 — Estilo**
- `art/office/STYLE.md`: guia, gabarito do boneco e a receita para a IA.
- A paleta da cena é a do piloto aprovado (`previews/palette.png`).

**E3 — Cenário** (`officeart/scene.py`)
- Mapa 40×24 com a sala do Diretor (tapete, estante, planta grande, poltrona, divisória de vidro
  com porta), dois mesões, o console do Deployer, a esteira até a doca, o canto do lounge (sofá,
  máquina de chocolate, tapete) e a parede do fundo (porta roxa do Wonka, janelas noturnas, quadro do
  sprint, relógio e cano de chocolate com trecho de vidro).
- **Mudança de layout:** todos sentam de frente para a câmera, numa fileira por mesão. Com metade
  sentada de costas, as engrenagens de quem estava de costas caíam em cima do colega da frente e o
  rosto e o penteado não apareciam. Por isso os monitores aparecem de costas e a "tela de testes"
  do Inspector saiu.
- Render estático: `art/office/previews/office_night.png` (e `.gif`, com a cena se mexendo).

**E4 — Animações**
- Falar (S, N, W, E), cochilar na mesa, sentar e cochilar no sofá, comemorar (o pulo é feito pelo
  painel, porque os penteados mais altos já tocam o topo do quadro), mãos digitando sobre a mesa.
- Ícones: "!" só do Diretor (com número a partir de 2 bloqueios), "…", Zzz, "?" do Wonka, envelope,
  relatório, pacote com laço e dígitos.
- Bancada no painel: `?office=sandbox` (clique para trocar de grupo).

**E5 — Motor**
- Backend: `agents[].tasks` (cada história em andamento vai para quem trabalha nela) no lugar de `room`.
- Frontend: `dashboard-ui/src/office/` com `map`, `pathfind`, `actor`, `choreo`, `lights`, `wonka`,
  `scene`, `sandbox` e `demo`.
- O escritório ocupa a área do bloco (maximizado e em tela cheia, com botão próprio) e roda a no máximo 20 quadros por segundo. Pedido do Gustavo em 03/11: o tamanho fixo com zoom inteiro ficava pequeno.
- Engrenagens: cada história em andamento vai para o Loompa que o cartão do Kanban mostra trabalhando nela.
- ADR-0081.

**E6 — Coreografia** (`choreo.ts`, com testes)
- Passagem de bastão, bloqueio levado ao Diretor, nota levada à caixa de correio (a bandeira sobe e
  pisca), entrega com comemoração e pacote na esteira até a doca, sprint fechado com todos
  comemorando e confete.
- Luzes baixam com o motor parado ou o orçamento esgotado: até 3 cochilam no sofá, os demais na
  mesa. Vida ociosa: máquina de chocolate, sofá, janela, doces, conversa com outro ocioso.
- `?office=demo` roda um dia simulado com tudo isso, sem precisar de sprint.

**E7 — Wonka**
- Gestos: falar, examinar com a lupa, entregar o relatório.
- Roteiro da visita: porta → Diretor → esteira → quadro → ao lado de Loompas trabalhando →
  Diretor com o relatório → porta. Se a investigação termina antes, ele encurta o caminho.

**E8 — Acabamento**
- Feito: cano com chocolate correndo, máquina pingando, estrelas piscando, relógio com a hora real,
  console piscando, movimento reduzido (ninguém passeia), pausa com a aba oculta (padrão do Phaser)
  e o escritório antigo removido.
- Desempenho medido: ~2,4% de um núcleo para a página inteira num Chrome sem GPU; com GPU deve
  ficar abaixo.

**Nova planta (03/11, esboço do Gustavo)**
- Sala do Diretor no canto superior esquerdo, com o Kanban na parede da frente, virado para a mesa do PM.
- Embaixo dela, as mesas do Product Owner e do Product Manager, separadas e lado a lado. A esteira sai da mesa do Deployer e vai até um portão na parede esquerda.
- As paredes que vão para o fundo (a esquerda e o vidro da sala) aparecem só pelo topo, vistas de cima, como nos jogos clássicos:
  - o portão é uma porta que desliza para dentro da parede, com faixas de alerta no chão;
  - a porta de vidro é uma folha que desliza para dentro do caixilho.
  - Primeiro tentei em 45 graus, mas ficou ruim (Gustavo, 03/11).
- Duas mesas compridas no meio, sem cadeiras: os Loompas trabalham em pé, de perfil e virados para a mesa, como nos balcões dos jogos do Pokémon. Sentados de perfil não ficavam bons.
- O Kanban fica mais à esquerda da parede da frente da sala do Diretor.
- A porta da sala fica nessa mesma parede, no canto direito, perto da caixa de correio. A lateral da sala virou uma parede comum, que vai até o teto.
- Lounge no canto inferior direito, arrumado em volta do tapete:
  - o sofá (agora com 5 lugares) em cima, no meio;
  - a poltrona à esquerda e a máquina de chocolate à direita;
  - uma mesinha de centro entre eles;
  - a parte de baixo do tapete fica livre para andar.
- Porta do Wonka no alto à direita.

**Vida no escritório (03/11)**
- Só fica na mesa quem está trabalhando. Os ociosos vão para o lounge e para as bordas direita e de baixo do escritório; o meio e o lado esquerdo ficam para quem trabalha. Lá eles:
  - sentam no sofá ou na poltrona por até 5 minutos;
  - conversam entre si, sempre com outro ocioso;
  - ficam parados num canto, pegam chocolate na máquina ou passeiam devagar.
- Quando chega trabalho, o Loompa volta andando mais rápido.
- Reunião também é trabalho: quem tem o modelo chamado (numa reunião, num brainstorm, numa consulta ou numa história) aparece ocupado, com engrenagem e na mesa (Gustavo, 03/11).
- As luzes ficam acesas enquanto houver atividade: a esteira rodando ou algum agente trabalhando em segundo plano com ela parada, como numa reunião. Só apagam, e os Loompas só dormem, com a esteira parada e nenhum agente ativo, depois de um minuto de silêncio para não piscar entre as chamadas.
- Product Owner, Product Manager, Diretor e Deployer ficam quase sempre na mesa: só de vez em quando dão uma volta curta e logo voltam.
- Um ocioso nunca envolve na animação um Loompa que está trabalhando.
- Os cards do Kanban do escritório só mudam de coluna quando o Product Owner vai até o quadro.
- A bandeira da caixa de correio só sobe quando há mensagem não lida na caixa de entrada.
- **Caixinhas no lugar dos computadores:** cada card é uma caixa com o ícone do tipo, o mesmo do Kanban (estrela para funcionalidade, inseto para correção, e assim por diante).
- Os cards do sprint que esperam ficam empilhados no canto da mesa do Product Owner. Cada Loompa busca a sua ali e, ao passar a história adiante, leva a caixa à mesa do próximo.
- Um card parado vai para a mesa do Diretor e é buscado de volta quando o fundador responde.
- Uma entrega vai para o Deployer, que põe a caixa na esteira; o portão abre e ela sai.
- As engrenagens continuam sobre quem está trabalhando, com metade do tamanho (pedido do Gustavo, 03/11): as caixas mostram os cards, e as engrenagens só mostram que o Loompa está trabalhando.
- Entraram os quatro Loompas que faltavam (pedido do Gustavo, 03/11), cada um com penteado próprio:
  - **Product Manager:** cabelo baixo de topo reto, macacão fúcsia; na mesa dele, ao lado da do Product Owner.
  - **Compliance:** cabelo curto com risca de lado, camisa branca, macacão cinza-claro; de frente para o Analista.
  - **UX:** cabelo comprido repartido no meio, macacão índigo.
  - **Designer:** franja de lado cobrindo um olho, gola alta preta, macacão laranja.
  - UX e Designer ficam frente a frente na segunda mesa: a área de Design.
- Lugares nas mesas compridas: a primeira mesa tem Analyst e Compliance frente a frente, Architect, e Worker e Inspector frente a frente; a segunda, Storyteller e Metrics frente a frente e, embaixo, UX e Designer. Três lugares ficam vagos.
- Os serviços ocultos (ops, finanças, kaizen) continuam sem boneco.

## Onde retomar

Todas as etapas estão construídas. Faltam só os portões do Gustavo, que ficaram para o fim:

1. **E3 — layout e clima:** `art/office/previews/office_night.png` e `.gif`, já na planta do esboço
   de 03/11, e as caixinhas (`previews/icons.png`, segunda linha).
2. **E4 — animações:** `previews/poses.png`, `poses.gif` e `icons.png`; no painel, `?office=sandbox`.
3. **E5/E6 — motor e coreografia:** no painel, `?office=demo` (um dia simulado); depois, um sprint
   de verdade assistido no painel.
4. **E7 — Wonka:** `previews/wonka_poses.png` e a visita dentro do `?office=demo`.

O que ele rejeitar volta pela receita do `STYLE.md` (no máximo 3 rodadas por asset).
