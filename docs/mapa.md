# Elemento `map` (globo 3D)

Globo em perspectiva desenhado quadro a quadro em numpy + OpenCV (`studio/studio/geo/`) e enviado direto
ao ffmpeg por pipe. Sem navegador nem captura de HTML: ~30 quadros/s em 1080x1920 com 2 vCPUs
(render + x264 `ultrafast`); um PNG de prévia leva ~50 ms.

## Dados

Pacote `storage/assets/geo/world.npz` (fora do Git), gerado uma vez de Natural Earth (domínio público):

```bash
B=https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson
curl -LO $B/ne_50m_admin_0_countries.geojson
curl -LO $B/ne_10m_admin_1_states_provinces.geojson
uv run --project studio python studio/tools/geo_pack.py \
  --countries ne_50m_admin_0_countries.geojson \
  --admin1 ne_10m_admin_1_states_provinces.geojson \
  --states BRA,USA --out storage/assets/geo/world.npz
```

Países 1:50m (242) + estados 1:10m dos países em `--states` (BRA = 27 UFs, USA = 51), em 2 níveis de
detalhe (escolhidos pelo zoom). ~2 MB.

## Regiões

| Forma | Exemplo |
|---|---|
| País ISO A3 / A2 | `BRA`, `USA`, `BR` |
| Estado ISO 3166-2 | `BR-SP`, `BR-DF`, `US-CA` |
| Todos os estados de um país | `BR-*` |
| Nome em português (sem acento ok) | `São Paulo`, `Estados Unidos` |

## Campos (`visual_elements[]`)

```json
{"type": "map", "start": 0, "map": {
  "camera": [
    {"t": 0, "lat": -12, "lon": -40, "zoom": 1},
    {"t": 3, "fit": ["USA"], "padding": 0.08, "y": 0.55, "ease": "in_out_cubic"}
  ],
  "regions": [
    {"ids": ["USA"], "color": "#ff5c8a", "start": 3, "effect": "blink", "count": 3, "period": 0.5},
    {"ids": ["BR-SP", "BR-RJ"], "color": "#ffd23f", "effect": "fade", "start": 1}
  ],
  "routes": [{"points": [[-15.79, -47.88], [-34.6, -58.38]], "start": 0.5, "duration": 2}],
  "markers": [{"at": [-15.79, -47.88], "label": "Brasília"}],
  "style": {"state_borders": ["BRA"], "font": "assets/fonts/Inter/Inter-700.ttf"}
}}
```

- Tempo do mapa = segundos desde o `start` do elemento. Sem `placement`, ocupa o quadro inteiro (vira o
  fundo; texto e outros elementos vão por cima). Com `placement`, entra na área segura.
- `camera[]`: `fit` (enquadra regiões pelo maior polígono de cada uma; `padding` 0..0.45), ou `lat`/`lon`
  e `zoom` (1 = globo inteiro; 2-6 = país; 10+ = estado). O que faltar herda do keyframe anterior. `y` =
  altura do foco na tela (0.1..0.9). Entre keyframes: centro em arco de círculo máximo, zoom em escala log,
  `ease` do catálogo do studio; `hop` (padrão true) afasta a câmera no meio de deslocamentos longos.
- `regions[]`: `effect` `solid` | `fade` (padrão) | `blink` (`count` piscadas de `period` s, depois fica)
  | `pulse` (contínuo); `opacity`, `fade`, `end` (sai em fade), `outline` (cor do contorno).
- `routes[]`: `points` (2..24, `[lat, lon]` ou id de região = ponto de rótulo), arco com altura
  `0.03 + height * ângulo`, desenhado em `duration` s com `ease`; seta na ponta (`arrow`), setas correndo
  depois de pronta (`flow`). Some atrás do globo.
- `markers[]`: ponto pulsante + rótulo opcional (`label`, fonte de `style.font`).
- `style`: cores (`background` [centro, borda], `ocean`, `land`, `border`, `state_border`,
  `atmosphere`, `label_bg`, `label_text`), `stars`, `shading`, `state_borders` (países com divisas
  estaduais), `line_scale`.
- Cena de imagem: um quadro no instante em que tudo já entrou e parou.

## Prévia avulsa (sem resolved)

`uv run --project studio studio map --input m.json --storage-root storage --out m.mp4 [--t 2.5]`: mesmo
`map` com `width`, `height`, `fps`, `duration` no topo; `--t` grava um PNG.

## Pendente

- API: `VisualMap` no pedido (`api/app/contents/schemas.py`), `ResolvedMap` em `resolved.py`, repasse no
  `prepare.py` e `"map"` em `parent_ref._NO_FILE`.
- Cache do clipe entre renders (hoje: por execução, no work dir, pela hash do spec).
