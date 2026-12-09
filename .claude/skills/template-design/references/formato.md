# Formato

## Arquivos
- `templates/library/<9x16>/<id>.json`: um template. `id` = nome do arquivo, `<tipo>-<variacao>-NN`.
- Tema: `app_brands.theme` no banco (somente leitura). `prova` é dict em código (`tpl.py`).
- `templates/catalog.json`: gerado por `tpl.py catalog`; não editar.
- HTML: `templates/library/<9x16>/<id>.<parte>.html`.
- Proporções: 9:16 agora; 16:9 depois (pasta, `CANVAS` e `SAFE` em `tpl.py`).

## Template
```jsonc
{
  "id": "x-01", "name": "", "description": "", "use_when": "quando outra IA deve escolher",
  "tags": [], "ratio": "9:16", "kinds": ["image", "video"], "duration_ms": 6000,
  "subtitle": {"placement": {"anchor": ["center", "bottom"]}},   // ou null = sem legenda
  "slots": {
    "titulo": {"type": "text", "required": true, "max_chars": 60,
               "samples": {"min": "", "typical": "", "max": ""}},   // max >= 90% de max_chars
    "foto":   {"type": "image", "required": true, "aspect": "1:1"}   // 1:1 4:5 3:4 16:9 9:16
  },
  "direction": {"reading_order": ["titulo", "foto"], "feeling": "confianca", "highlight": "titulo"},  // opcional
  "background": {"type": "color", "color": "{{colors.bg}}"},
  "elements": [ { "id": "titulo", ... } ]
}
```
- `direction` = recado do designer ao animador; não vai para o pedido da API. `reading_order`: ids de elementos, na ordem de leitura; `feeling`: `impacto`, `urgencia`, `confianca`, `curiosidade`, `calma`, `tristeza`, `conquista` (tabela em `template-motion/references/direcao.md`); `highlight` (opcional): id ou frase que merece o momento autoral.
- `slots.<x>.long_word: false` pula o teste de palavra gigante (números, siglas).

## Elementos
Mesmos campos do pedido da API (`docs/content-request.md`), mais:
| campo | uso |
|---|---|
| `id` | obrigatório, único |
| `when` | nome de slot opcional: sem o slot, o elemento some |
| `allow_overlap` | ids que este elemento pode cobrir (ex.: marca-texto atrás do título) |
| `bleed` | decorativo que pode sair da área segura |
| `optional` | `true`: pode ser desligado por ajuste `off`. Sem o campo, não é desligável |
| `swap` | `{"color": ["fg", "accent", "alert", "warn"]}`: papéis que aceitam `paper`. O `color` do elemento é `{{colors.<papel>}}` com papel em `swap.color` |

- `swap`: papéis permitidos são `fg`, `accent`, `alert`, `warn`. `on_accent` e `muted` não entram. `lint` reprova `swap` fora disso.
- `optional` e `swap` não mudam os campos antigos (`when`, `allow_overlap`, `bleed`, `only`, `direction`).

- Tipos: `text_box`, `highlight`, `image`, `icon`, `html`; só vídeo: `text_reveal`, `progress_bar`.
- Texto exige `font`, `font_size`, `min_font_size` (>= 30), `color`, `max_lines`, `max_height`, `placement`.
- Cores e fontes só por token: `{{colors.*}}`, `{{fonts.title|body|label}}`. Conteúdo: `{{slot.*}}`. Movimento: `{{theme.*}}` (`values` do tema).
- `animation`, `start`, `end` são descartados quando o template é aplicado como imagem.

## Ícones
```jsonc
{"id": "ico", "type": "icon", "name": "ph:fire-fill", "color": "{{colors.accent}}", "size": 260,
 "placement": {"anchor": ["center", 260]}, "animation": "pop"}
```
- `name` = Iconify `prefixo:nome`. Buscar: `curl -s "https://api.iconify.design/search?query=fire&limit=30"`.
- Uma família por template (`ph`, `tabler`, `solar`, `mdi`, `game-icons`, `noto`...). Coloridos (`noto`, `fluent-emoji-flat`) ignoram `color`.

## HTML (elemento e fundo)
```jsonc
"background": {"type": "html", "html_file": "x-01.bg.html", "animated": true, "data": {"titulo": "{{slot.titulo}}"}}
{"id": "card", "type": "html", "html_file": "x-01.card.html", "data": {"titulo": "{{slot.titulo}}"},
 "placement": {"anchor": ["center", 640]}, "animation": "slide_up"}
```
```html
<!doctype html><html><head><meta charset="utf-8"><style>
@font-face{font-family:T;src:url({{ asset(fonts.title) }})}
html,body{margin:0;padding:0;background:transparent}
#__root{width:936px;height:420px;background:{{ colors.surface }}}
p{font:90px T;color:{{ colors.fg }};overflow-wrap:anywhere}
</style></head><body><div id="__root"><p>{{ titulo }}</p></div></body></html>
```
- Arquivo `<id>.<parte>.html` ao lado do JSON. Entra cru; é Jinja (autoescape): `{% if %}`, `{% for x in itens.split(';') %}`.
- Disponível: `colors`, `fonts`, o que estiver em `data`, e `asset(chave)` (fonte ou foto como data URI: `<img src="{{ asset(foto) }}">`).
- Proibido: cor `#RRGGBB` (derivar com `color-mix(in srgb, {{ colors.accent }} 30%, transparent)`), fonte fixa, recurso externo, `|safe`.
- Fundo: `#__root` = 1080x1920 (quadro inteiro, único jeito de sangrar até a borda). Elemento: no máximo 936x1440, tamanho fixo em `#__root`.
- Texto pode viver no HTML (>= 30px). `max_chars` é garantido pelo `check` (corte, colisão, contraste); trate palavra gigante (`overflow-wrap:anywhere` ou script que reduz a fonte).
- `data-deco` = texto decorativo (fora das verificações); `data-overlap` = sobreposição proposital.
- JS permitido (síncrono no load): ajuste de fonte, geração de SVG. Sem aleatoriedade sem semente.
- Ajuste de fonte: repetir em `document.fonts.ready.then(fit)`; no 1º passe a fonte do tema ainda pode não ter carregado.
- O `check` não vê texto cruzando desenho do HTML nem estouro de caixa com `overflow: visible`: conferir na folha.
- `animated: true` (só vira vídeo em `kind=video`): animações CSS/WAAPI ou `window.onFrame = t => {}` ao longo da cena. O `check`/`sheet` mostram o **estado final**; ele precisa ser a composição completa. Sem `setTimeout`/`requestAnimationFrame` próprio. Elemento animado: `"transparent": true` é o padrão; fundo é opaco.
- Elementos que cobrem outros de propósito: `allow_overlap: ["id"]` (ou `["*"]`).

## Geometria (9:16, 1080x1920)
- Os px valem só em `output.quality: high`; `low`/`medium` mudam a resolução sem escalar os px e o texto não cabe.
- Área segura: topo 140, base 340, laterais 72 -> útil 936 x 1440.
- `anchor` em px = canto superior esquerdo, relativo à área segura.
- y 0..120: faixa da marca (só temas). Conteúdo começa em y >= 144.
- Com legenda, o conteúdo termina em y <= 1230.
- Altura de um texto ~ `linhas * font_size * 1.2 + 2 * padding` (padding default 24).
- Cada bloco ocupa uma faixa fixa `[y, y + max_height]`; faixas não se cruzam.
- `placement.width` em texto = largura fixa da caixa; sem ele a caixa abraça o texto.
- `highlight` sem `text`: altura = largura / 5.

## Tema
```jsonc
{"id": "", "colors": {"bg","surface","fg","muted","accent","on_accent"},
 "fonts": {"title","body","label"},            // chaves em storage/assets/fonts
 "values": {"ease","ease_exit","ease_move","dur_fast","dur_normal","dur_slow"},  // movimento; todo tema define todos
 "subtitle": {"font","font_size","color","highlight_color","stroke_color","stroke_width","style","max_words"},
 "extras": []}                                  // camadas de marca, só na faixa y 0..120
```
- Template puro = aplicar com `--pure`.
- Tema = marca do banco. `load_theme(slug)` é a única leitura. Marca sem tema: erro.
- `prova` (código; cores berrantes, nunca publicar) só sob pedido.
- Validação: só a marca `default`. Não criar marca no banco.

## Ajustes (`--ajustes ajustes.json`, quem aplica)
```json
{
  "paper": {"titulo": "alert"},
  "off": ["selo"],
  "add": [
    {"id": "foto2", "type": "remote_asset", "slug": "<slug>", "aspect": "1:1", "focus": "face", "placement": {"anchor": ["center", 400]}},
    {"id": "foto3", "type": "image", "source": "assets/images/x.jpg", "aspect": "4:5", "placement": {"anchor": ["center", 900]}},
    {"id": "ico", "type": "icon", "name": "ph:fire-fill", "color": "{{colors.accent}}", "size": 180, "placement": {"anchor": ["center", 200]}}
  ]
}
```
- `paper`: `<el_id>` precisa ter `swap` com o papel; senão erro (exit 2).
- `off`: `<el_id>` precisa ser `optional`; senão erro.
- `add`: tipos `remote_asset`, `image`, `icon`. `id` único, sem repetir id do template. Outros tipos: fora (exit 2).
- Ordem: template -> `paper` -> `off` -> `add` -> pedido.
- Pedido final é validado: layout, geometria, colisão e schema da API. Erro: stderr `erro: ...`, exit 2.
- `--pure` continua valendo.
