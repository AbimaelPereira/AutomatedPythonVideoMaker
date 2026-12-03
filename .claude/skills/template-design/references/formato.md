# Formato

## Arquivos
- `templates/library/<9x16>/<id>.json`: um template. `id` = nome do arquivo, `<tipo>-<variacao>-NN`.
- `templates/themes/<tema>.json`: identidade visual. Arquivos de teste; não criam marca no banco.
- `templates/catalog.json`: gerado por `tpl.py catalog`; não editar.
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
  "background": {"type": "color", "color": "{{colors.bg}}"},
  "elements": [ { "id": "titulo", ... } ]
}
```
- `slots.<x>.long_word: false` pula o teste de palavra gigante (números, siglas).

## Elementos
Mesmos campos do pedido da API (`docs/contracts/content-request.md`), mais:
| campo | uso |
|---|---|
| `id` | obrigatório, único |
| `when` | nome de slot opcional: sem o slot, o elemento some |
| `allow_overlap` | ids que este elemento pode cobrir (ex.: marca-texto atrás do título) |
| `bleed` | decorativo que pode sair da área segura |

- Tipos: `text_box`, `highlight`, `image`; só vídeo: `text_reveal`, `progress_bar`.
- Texto exige `font`, `font_size`, `min_font_size` (>= 30), `color`, `max_lines`, `max_height`, `placement`.
- Cores e fontes só por token: `{{colors.*}}`, `{{fonts.title|body|label}}`. Conteúdo: `{{slot.*}}`.
- `animation`, `start`, `end` são descartados quando o template é aplicado como imagem.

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
 "subtitle": {"font","font_size","color","highlight_color","stroke_color","stroke_width","style","max_words"},
 "extras": []}                                  // camadas de marca, só na faixa y 0..120
```
- Template puro = aplicar com `--pure`.
- Canal novo = tema novo; depois rodar `check --all`, porque fonte diferente muda a largura do texto.
