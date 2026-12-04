# Direção de movimento (o que fica bom)

Critério visual para vídeo vertical. Recursos e ciclo: `../SKILL.md`.
Parte dos princípios é adaptada de `LottieFiles/motion-design-skill` (MIT), com tempos reajustados de UI para vídeo.

## Antes de animar (3 respostas)
1. O que o espectador deve **sentir**? (tabela abaixo)
2. O que ele lê em 1º, 2º, 3º?
3. Qual é o **único** momento autoral?

## Sentimento -> movimento
A chave entre crases é o valor de `direction.feeling` no template.

| Sentimento | Fica bom | Easing | Entrada | Estraga |
|---|---|---|---|---|
| `impacto`: choque | `punch`, `pop_in`, `shake` curto no alvo | `out_expo` | 0,2-0,35 s | entrada lenta, flutuação mole |
| `urgencia`: alerta | entrada seca horizontal, `highlight_wipe` | `out_quart` | 0,2-0,3 s | quique, tudo tremendo |
| `confianca`: dado | barra que enche, `counter`, wipe lateral | `out_cubic` | 0,3-0,5 s | overshoot, rotação |
| `curiosidade`: mistério | `blur` -> nítido, `ken_burns_in`, revelação por partes | `in_out_sine` | 0,6-1 s | mostrar a resposta cedo |
| `calma`: reflexão | `fade_in`, `rise` curto, `float` lento | `out_sine` | 0,6-1 s | `punch`, `shake`, whip |
| `tristeza`: peso | fade longo, descida mínima, zoom lento | `in_out_cubic` | 0,8-1,2 s | cor piscando, pop |
| `conquista`: alegria | `pop_in` com leve passada, subida | `out_back` | 0,3-0,5 s | `out_elastic` em texto |

## Personalidade por tema
Um canal move sempre do mesmo jeito: uma curva principal e três durações (rápida, normal, lenta).

| Tema | Caráter | Curva principal | Durações (s) | Passada do ponto |
|---|---|---|---|---|
| `default` | editorial | `out_cubic` | 0,35 / 0,5 / 0,8 | nenhuma |
| `prova` | tema de validação (direto) | `out_quart` | 0,25 / 0,4 / 0,6 | mínima |

O template roda em vários temas: não fixe curva nem duração, use os valores do tema (`themes/*.json`, `values`) e confira no `default` e no `prova`.

| Token | O que é |
|---|---|
| `{{theme.ease}}` | curva principal (entrada) |
| `{{theme.ease_exit}}` | saída |
| `{{theme.ease_move}}` | movimento em cena, loop, fundo |
| `{{theme.dur_fast}}` / `{{theme.dur_normal}}` / `{{theme.dur_slow}}` | durações em segundos |

O token tem que ocupar a string inteira para virar número. O `tpl.py` resolve antes do pedido (a API não conhece tokens).

| Onde | Curva do tema | Duração do tema |
|---|---|---|
| `animation` | não: a API recusa easing (curvas fixas do studio) | `duration` |
| `motion` por ações (elemento e cena) | `ease` na ação ou no keyframe `[t, v, ease]` | `duration` na ação; `default_duration` |
| `text_reveal` | `ease` | não há (só quadros: `stagger_frames`, `unit_duration_frames`) |
| `counter`, `progress_bar` | `ease` | `duration` |
| `motion` de cena `{type, intensity}` | não | não (dura a cena) |
| HTML | via `data` (`"curva": "{{theme.ease}}"` é só o nome; converter no CSS/JS) | via `data` |

- Preset tem curva própria: `default_ease` **não** a troca; só `ease` na ação (que passa a valer em todas as propriedades do preset, opacidade inclusive).
- `default_duration` troca a duração de todos os presets das ações sem `duration` (menos `ken_burns_*`).
- Não pôr `ease` em `highlight_wipe` (curva tabelada). Em `punch`, `pop_*`, `shake` e `float` a curva é o gesto: trocar só com motivo.
- A passada do ponto não é token: vem do preset (`pop_in`) ou de `out_back` fixo.

## O que o movimento diz
| Movimento | Sentido |
|---|---|
| sobe | crescimento, ganho |
| desce | peso, queda, conclusão |
| esquerda -> direita | avanço, sequência, depois |
| direita -> esquerda | volta, antes, perda |
| cresce / aproxima | importância, foco |
| encolhe / afasta | descarte, contexto |
| expande do centro | revelação, explosão |
| treme na horizontal | erro, negação |

Direção contra o sentido (queda de preço subindo, "antes" vindo da direita) parece errado mesmo sem o público saber por quê.

## Hierarquia
- Herói: o maior deslocamento, a curva mais marcada. Apoios: tudo menor.
- No máximo 2-3 coisas se movendo ao mesmo tempo (fundo lento não conta).
- Elementos do mesmo grupo vêm do mesmo lado, com a mesma curva; muda só o instante.
- Origens misturadas (um de cada canto) = bagunça.
- Intervalo 40-120 ms; a cascata inteira em até ~0,5 s (fora itens que seguem a fala).
- Contraste de ritmo: algo rápido só parece rápido se o resto for calmo.
- Depois da batida forte, 0,1-0,2 s parado antes da próxima.

## Camadas
| Camada | Força | Exemplo |
|---|---|---|
| principal | 100% | título entra |
| secundária (0,05-0,1 s depois) | 30-50% | marca-texto, traço, ícone reage |
| ambiente | 10-20% | zoom lento no fundo |

- Só a principal: fica chapado. Três fortes: poluído.
- Ambiente se percebe só prestando atenção. Escala pulsando acima de ±3% vira pedido de atenção.
- Vários flutuando: períodos diferentes (ex.: 3,5 s e 5,5 s), nunca em uníssono.

## Amplitude
- Deslocamento de entrada curto (algo como 3-8% da largura); atravessar mais de 1/3 da tela só em transição ou momento autoral.
- Distância maior pede duração maior.
- Entrada `out_*`; saída `in_*` e ~30% mais curta; movimento em cena `in_out_*`; loop `in_out_sine`.
- `linear` só em barra, contador de tempo, rotação contínua e zoom lento de fundo.
- Até duas propriedades por entrada (posição + opacidade, escala + opacidade). Três ou mais embola.
- Passada do ponto: nunca em texto longo, alerta, luto ou tema sóbrio.

## Texto
| Situação | Fica bom | Não fica |
|---|---|---|
| título curto (até ~5 palavras) | `text_reveal` por palavra; `punch` | letra por letra em frase longa |
| uma palavra-chave | `highlight_wipe` depois que ela já foi lida | marcar várias |
| parágrafo / corpo | um fade ou `rise` do bloco inteiro | animar por palavra |
| lista | item a item, junto com a fala | todos de uma vez ou cascata mais rápida que a fala |
| número | `counter` 0,6-1,2 s, desacelerando, parado depois | contar número pequeno (1 -> 3), ano ou código |
| legenda ligada | título anima antes da fala engrenar | texto grande disputando com a legenda |

## Imagem e fundo
- `ken_burns_in` aproxima do assunto; `ken_burns_out` revela o contexto. Escolher pelo roteiro.
- Zoom em foto: o rosto/objeto continua no quadro até o fim.
- Camadas em profundidade: frente anda mais, fundo ~20% disso.
- Fundo andando para o lado oposto do herói (bem menos) dá profundidade.
- Fundo com textura fina ou grade + zoom: tende a cintilar; preferir parado.

## Estrutura da cena
1. **Abrir** (até ~1,5 s): leitura montada.
2. **Momento**: o gesto autoral, ligado à frase mais forte da fala (âncora `word`).
3. **Sustentar**: só ambiente. Cena longa pode ter uma segunda ênfase pequena; nada de reanimar tudo.

## Transições entre cenas
| Transição | Usar | Evitar |
|---|---|---|
| corte seco (`none`) | padrão; ritmo rápido | - |
| `dissolve`, `fade` | passagem de tempo, tom calmo | listas aceleradas |
| `fadeblack` | fim de bloco, virada séria | entre cenas curtas em série |
| `whip_*` | troca de assunto com energia; mesma direção na sequência | tema calmo; alternar direções ao acaso |
| `zoom_in_through` | mergulhar no detalhe | detalhe -> geral (usar `zoom_out`) |
| `diagonal` | momento único de virada | repetida |
| `flash_frames` | 1 no pico, raro | em toda emenda (cansa, incomoda) |

- Um vídeo usa 1 transição base + no máximo 1 especial.
- Transição forte pede entrada discreta na cena seguinte.

## Diagnóstico pela tira
| Parece | Causa provável | Correção |
|---|---|---|
| robótico | `linear`, tudo sincronizado | `out_*`, defasar |
| barato, chapado | só opacidade; sem camada secundária | somar posição/escala, um apoio |
| lento | duração longa, `in_out` na entrada | `out_*`, encurtar |
| nervoso | rápido demais, sem pouso | alongar, deixar respirar |
| poluído | vários heróis, amplitude alta | um herói, reduzir |
| sem identidade | mesmo fade-sobe em tudo | seguir o caráter do tema e o assunto |
| PowerPoint | um de cada lado, `out_elastic`, rotação em texto | mesma origem, tirar o enfeite |

## Conforto
- Sem piscadas repetidas, zoom grande e brusco em tela cheia ou giro de elemento grande.
- Informação importante nunca existe só durante o movimento: precisa estar no quadro parado.
