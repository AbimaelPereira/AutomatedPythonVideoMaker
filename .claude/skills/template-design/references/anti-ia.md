# Fugir da cara de IA

Compilado e adaptado das skills `impeccable` (pbakaus, Apache-2.0), `frontend-design` (Anthropic) e `emil-design-eng` (emilkowalski, MIT). Complementa `design.md`. Pedido explícito do usuário ou identidade já definida no tema vencem estas regras; limites de `formato.md` e do `check` continuam valendo.

## Princípio
- Padrão usado por reflexo não é decisão. Se o mesmo layout sairia para qualquer assunto, refazer.
- Evitar também o "oposto previsível" do clichê.
- Ousadia em um ponto só: um elemento memorável, o resto quieto. Mas esse ponto é assumido por inteiro.

## Antes do JSON: direção
1. Uma frase: assunto, público e o que a cena precisa provar.
2. Listar 5-7 referências visuais concretas do mundo desse público (publicação, cartaz, embalagem, documento, sinalização, ritual, gráfico de dados), de pelo menos 3 famílias de material.
3. Descartar a leitura literal e o template óbvio da categoria.
4. Escolher uma e definir: fundo e cores, vozes tipográficas, estrutura, assinatura.
5. Teste: "eu chegaria nisso com um briefing parecido?" Se sim, trocar a parte genérica.
6. Teste do esqueleto: sem o texto, a estrutura ainda mostra o que lidera?

## Três visuais que a IA repete
Não usar quando a escolha é livre:
- fundo creme (perto de `#F4F1EA`), serifa de alto contraste e destaque terracota;
- fundo quase preto com um único destaque verde-ácido ou vermelhão;
- cara de jornal: fios finos, cantos retos, colunas densas.

## Evitar
| Clichê | No lugar |
|---|---|
| Rótulo pequeno acima do título (kicker): proibido | o título se sustenta sozinho |
| 01 / 02 / 03 sem sequência real | numerar só quando a ordem informa |
| Cartões iguais com ícone + título + texto | proximidade, tamanho, uma estrutura própria do conteúdo; nunca cartão dentro de cartão |
| Número gigante + legenda + dados de apoio + destaque | só se o dado for a melhor abertura |
| Texto com gradiente | ênfase por peso ou tamanho |
| Vidro/desfoque decorativo, halo colorido | superfície com função |
| Barra lateral em caixa arredondada | borda inteira, fundo tingido ou nada |
| Sombra dura deslocada fora de um estilo neobrutalista | sem sombra, ou sombra suave com deslocamento |
| Borda fina + sombra larga juntas | escolher uma |
| Emoji ou glifo como ícone | ícone desenhado, traço único |
| Listras, grade ou textura sem relação com o assunto | fundo liso ou textura do mundo do assunto |
| Ilustração "rabiscada" em SVG | foto real, ilustração de verdade ou nada |
| Monoespaçada para parecer "técnico" | só em código, dado ou medida |
| Claro/escuro escolhido pela categoria | escolher pela cena de uso |
| Dado, preço ou depoimento inventado | só o que foi fornecido; exemplo marcado como exemplo |

## Tipografia
- Escolher o par pelo assunto; não repetir o mesmo em todo canal.
- Fonte do tema com personalidade; fonte genérica de sistema como título é falha. Fonte ausente em `storage/assets/fonts`: relatar, não trocar pela parecida.
- Contraste evidente entre níveis (tamanho, peso, espaço e tom juntos).
- Texto claro sobre escuro: um pouco mais de peso e respiro.
- Quebra de linha entre frases; quebra proposital é rara e conferida em `min`/`typical`/`max`.

## Cor
- Definir 4-6 cores com papel, tiradas do assunto, não da associação óbvia da categoria.
- A cor forte pode dominar uma área inteira; não espalhar pontinhos. (Se dominar, é como fundo do tema; `accent` segue a regra de `design.md`.)
- Texto secundário sobre fundo colorido: derivar do tom do fundo, não cinza.
- Tema escuro e claro compostos cada um, não invertidos.

## Layout
- Estrutura nasce do conteúdo; repetir só o que é equivalente.
- Alternar intervalos apertados e generosos; mais espaço acima do título que abaixo.
- Assimetria é bem-vinda quando guia a leitura.
- "Texto centralizado + subtítulo + botão" ou "fileira de blocos iguais" é o template, em qualquer pele.

## Movimento (vídeo)
- Um momento autoral por cena; não repetir o mesmo fade-sobe em tudo.
- Toda animação tem motivo: ordem de leitura, relação, mudança de estado.
- Entrada desacelerando (ease-out); nunca começando lenta (ease-in).
- Nada nasce de escala 0: partir de 0,9-0,95 com opacidade.
- Intervalo entre itens curto (40-120 ms) e irregular; item de lista que acompanha a fala segue a fala.
- Sem quique ou elástico por reflexo.
- Só usar o que o `studio` suporta; falta de recurso: relatar.

## Texto
- Específico vale mais que esperto; verbo simples, sem enfeite promocional.
- Cada elemento faz um trabalho; cortar o que não serve.

## Só para sites (fora dos templates)
- Usar as skills `impeccable` ou `frontend-design`.
- Cuidar do que vem de fábrica no navegador: seleção, cursor, barra de rolagem, foco, sublinhado.
- Estados: hover, foco, desabilitado, carregando, erro, vazio.
- Botão responde ao toque (`scale(0.97)`); UI anima em menos de 300 ms; ação de teclado não anima.
- Nunca `transition: all`; respeitar `prefers-reduced-motion`.

## Revisão final (olhando a folha)
1. Algum item da tabela "Evitar" apareceu sem pedido?
2. Caiu em um dos três visuais repetidos?
3. Trocando o texto por outro assunto, o design ainda "serviria igual"? Se sim, falta identidade.
4. Qual é o único elemento memorável?
5. Dá para tirar um enfeite sem perda? Tirar.
