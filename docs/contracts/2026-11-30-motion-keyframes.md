# Motion por keyframes (paridade de recursos)

## 1. Objetivo
- `motion` (cena e elemento) ganha tracks por propriedade com keyframes, easing, ações com tempo absoluto/âncora de fala, `visible`, `hold`, `loop`, `stagger`.
- Elemento `counter` (número animado from->to) e `sfx` por ação de motion.
- Presets atuais `{type, intensity}` (zoom_in, zoom_out, pan_left, pan_right, pan_up, pan_down) continuam válidos e com o mesmo quadro (golden inalterado).

## 2. Inventário (referência de recursos; nada disto é importado)

| Recurso | Motor antigo | studio hoje | Decisão |
|---|---|---|---|
| Propriedades | `x`, `y` (deslocamento), `scale` (transborda), `zoom` (recorta, ken burns), `rotation` (graus), `opacity` (0..1), `blur` (sigma) | só zoom/pan fixo | todas as 7 |
| Formas de track | `[de, para]`, `[v0..vn]` espaçados, `[[t, v]]`, `[[t, v, ease]]`, valor único | — | API aceita as 5; resolved só forma canônica `[{t, v, ease}]` |
| Unidades de valor | número = px/graus/mult.; `"12px"`, `"30%"` (caixa em x/y; /100 em escalares), `"5vw"`, `"5vh"` | — | studio converte (só ele conhece o `rect`) |
| Tempo do keyframe | `0..1` fração, `"40%"`, `"0.2s"`, número > 1 = s | — | API converte para s absolutos da cena |
| Easings | 21: linear, in/out/in_out × sine, quad, cubic, quart, expo, back; out_elastic, out_bounce | linear | 21, catálogo fechado |
| Presets de ação | fade_in/out, slide_in/out_{left,right,up,down}, pop_in/out, punch, rise, shake, ken_burns_in/out, float | 6 presets de cena | API expande os 19 em tracks; os 6 de cena ficam no studio |
| Ação | `name`, `at`, `until`, `duration`, `ease`, `preset`, `tracks`, `hold`, `loop`, `sfx` | — | todos |
| `sfx` da ação | string (arquivo ou pasta), `{source, volume, offset}` ou `false`; toca no início da ação | — | API converte em `scene.sfx` (tempo absoluto); pasta = sorteio determinístico (`pick.pick_file`) |
| Âncoras `at`/`until` | segundos, `word`+`nth`, `word_index`, `phrase`, `sentence`, `after`/`at_end_of`, `offset`, `align` | — | API resolve com `narration.words` |
| `on_missing` | strict, proportional, start, skip | — | idem (default `proportional`) |
| `visible` | `{from, to}` -> `enable=between` | — | sim (intersecta `start/end` do elemento) |
| `stagger` / `stagger_group` | offset por elemento do grupo | — | API soma o offset nas ações |
| Defaults | `default_ease` (out_cubic), `default_duration` (0.5), `enabled` | — | sim; `fps_hint` descartado |
| Limites | 24 keyframes/track; `blur` só constante | — | iguais |
| `hold: false` | volta à base logo após a ação | — | API gera keyframe de retorno (+1 ms) |
| `loop` | repete o bloco por `mod()` até o fim | — | resolved `loop` por track |
| Contador (`counter`) | `from`, `to`, `start` (s ou âncora), `duration`, `ease`/`easing`, `steps` (default = 1 por quadro a 30 fps, máx. 60), `format` {prefix, suffix, decimals, decimal, thousands}, `sfx` {source, on: start/each}, `style`, `placement`, `motion`/`visible`/`actions` (também na raiz) | — | novo elemento `counter`: API calcula os valores; studio renderiza com fonte única |

## 3. Contrato

### 3.1 Pedido (`api/app/contents/schemas.py`)
`motion` (cena e `_VisualBase`) = um de:
```json
{ "type": "zoom_in", "intensity": 0.1 }
```
```json
{ "default_ease": "out_cubic", "default_duration": 0.5, "on_missing": "proportional",
  "visible": { "from": 1.2, "to": { "word": "fim" } },
  "stagger_group": "cards",
  "actions": [
    { "name": "entra", "at": { "word": "dinheiro", "nth": 1, "offset": -0.1 }, "preset": "pop_in" },
    { "at": { "after": "entra" }, "duration": 2, "tracks": { "rotation": [0, 8], "x": [[0, 0], ["0.5s", "10%", "out_back"], [1, 0]] }, "hold": false },
    { "at": 3.0, "preset": "float", "loop": true }
  ] }
```
- Atalho: `motion: [ação, ...]` = `{actions: [...]}`.
- Cena: `motion.stagger` (s, >= 0) = passo do grupo; elemento k do grupo recebe `k * stagger`.
- Proibido misturar `type` com `actions`/`visible` -> 422.
- Cena (fundo): props permitidas `zoom`, `x`, `y`, `rotation`; outra -> 422. `visible` no fundo -> 422.
- `type=image` (conteúdo imagem): `motion` continua proibido.

### 3.1b Pedido: `sfx` na ação
```json
{ "preset": "pop_in", "at": 2.0, "sfx": "assets/sfx/whoosh" }
{ "preset": "pop_in", "at": 2.0, "sfx": { "source": "assets/sfx/pop.wav", "volume": 0.6, "offset": -0.05 } }
```
- `sfx`: `AssetKey` (arquivo ou pasta) | `{source, volume (0..1, default 1), offset (s, default 0)}` | `false`.
- API: vira entrada em `scene.sfx` resolvido (`RSfx {key, volume, start_ms, anchor:"motion"}`), `start_ms = round((início_absoluto_da_ação + offset)*1000)`, clamp em `[0, duration_ms]`.
- Pasta: arquivo sorteado com `pick.pick_file(..., seed=f"{uid}|s{pos}|e{idx}|a{action_idx}|sfx", exts=pick.AUDIO_EXT)` (determinístico, igual ao `scene.sfx` de pasta).
- Ação com `loop`: um SFX só (no início), como no motor antigo.
- Ação descartada por `on_missing=skip`: sem SFX.

### 3.1c Pedido: elemento `counter`
```json
{ "type": "counter", "from": 300.51, "to": 89.90, "count_start": { "word": "caiu" }, "duration": 0.7,
  "ease": "out_expo", "steps": 7,
  "format": { "prefix": "R$ ", "suffix": "", "decimals": 2, "decimal": ",", "thousands": "." },
  "sfx": { "source": "assets/sfx/click", "on": "each", "volume": 0.5 },
  "font": "...", "font_size": 96, "color": "#fff", "background_color": null,
  "placement": { ... }, "start": 1.5, "end": 6.0,
  "motion": { "actions": [ { "preset": "pop_in", "at": 1.5 } ], "visible": { "from": 1.5, "to": 6 } } }
```
- `from`, `to`: número (obrigatórios). `count_start` (o `start` do motor antigo; renomeado porque `start` já é o início do elemento): s ou âncora (default = `visible.from`, senão `start`, senão 0). `duration` >= 0 (default 0.5). `ease` (alias `easing`) do catálogo (default `out_cubic`). `steps` 1..60 (ausente = `min(60, round(duration*30))`).
- `format`: `decimals` 0..6 (default 0), `decimal` default `","`, `thousands` default `"."`, `prefix`/`suffix` default `""`; negativo com `-` só se valor formatado != 0.
- `sfx.on`: `start` (default) | `each` (um por troca; sem `steps` cai para `start`). Vira `scene.sfx` como 3.1b.
- `visible`/`actions` na raiz do elemento = movidos para `motion`; os dois juntos -> 422.
- Campos de texto (`font`, `font_size`, `color`, `background_color`, `padding`, `radius`) iguais ao `text_box`. Conteúdo `type=image`: `counter` proibido (422).

### 3.2 Resolved (`api/app/contents/resolved.py` e `studio/studio/schema.py`), `version` 3 -> 4
`RMotion` = união discriminada por presença de `type`:
```json
{ "type": "zoom_in", "intensity": 0.1 }
```
```json
{ "tracks": {
    "scale":   { "keys": [ {"t": 1.1, "v": 0.82, "ease": "out_back"}, {"t": 1.55, "v": 1.0, "ease": "out_back"} ] },
    "opacity": { "keys": [ {"t": 1.1, "v": 0, "ease": "linear"}, {"t": 1.55, "v": 1, "ease": "linear"} ] },
    "y":       { "keys": [ {"t": 3.0, "v": 0, "ease": "in_out_sine"}, {"t": 4.0, "v": "-3%", "ease": "in_out_sine"}, {"t": 5.0, "v": 0, "ease": "in_out_sine"} ],
                 "loop": { "period": 2.0, "from": 3.0, "to": 8.0 } } },
  "visible": { "from": 1.2, "to": 7.4 } }
```
- `t`: segundos absolutos da cena, `0 <= t <= D`, estritamente crescente na track (API já clampa e deduplica).
- `v`: número (px / graus / multiplicador / 0..1 / sigma) ou string `"Npx"|"N%"|"Nvw"|"Nvh"` (studio converte com `rect` e resolução).
- `ease`: curva do trecho que começa no keyframe (último é ignorado).
- Antes do 1º keyframe vale o 1º valor; depois do último, o último (hold). Track ausente = base (`x,y,rotation,blur` 0; `scale,zoom,opacity` 1).
- `loop.from/to`: janela onde `t' = from + mod(t - from, period)`; `period > 0`.
- `visible` (só elemento): `enable=between(t,from,to)` no overlay, em interseção com `start/end`.
- `RSfx.anchor` ganha `"motion"` e `"counter"` (só informativo; o studio usa `start_ms`).
- Elemento `counter` resolvido (`studio/studio/schema.py` `ResolvedCounter`, discriminador `type`):
```json
{ "type": "counter", "values": [ {"t": 1.7, "text": "R$ 300,51"}, {"t": 1.8, "text": "R$ 212,40"}, {"t": 2.4, "text": "R$ 89,90"} ],
  "font": {...}, "font_size": 96, "color": "#fff", "background_color": null, "padding": 24, "radius": 16,
  "placement": {...}, "start": 1.5, "end": 6.0, "animation": null, "motion": { ... } }
```
- `values`: 1..61 itens, `t` (s absolutos da cena) estritamente crescente; antes do 1º `t` mostra o 1º texto; cada texto vale até o `t` seguinte; o último até `end`.
- Studio: rasteriza todos os textos com **o mesmo** tamanho de fonte (o que cabe no mais largo, regra de redução do `text_box`) e caixa do tamanho do mais largo (sem pular de layout); dígitos tabulares quando a fonte tiver `tnum`; troca por `overlay enable=between(t,ti,ti+1)` ou concat de quadros; motion/animation aplicados sobre o resultado como em qualquer elemento.
- Omissão: `tracks` vazio e sem `visible` -> API emite `null` (e omite como hoje).

### 3.3 Validação e erros
| Regra | API (prepare / pedido) | studio |
|---|---|---|
| chave desconhecida, `t` fora de ordem/fora de `[0,D]`, `period <= 0`, `v` mal formado | 422 com caminho JSON | 2 |
| `type` fora dos 6 presets de cena | 422 | 5 |
| preset de ação desconhecido | 422 (com sugestão) | n/a |
| easing fora do catálogo | 422 | 5 |
| prop fora das 7 (ou fora de zoom/x/y/rotation no fundo) | 422 | 2 |
| track com > 24 keyframes (após expansão; `loop` não multiplica) | 422 | 2 |
| `blur` com valores diferentes | 422 | 5 |
| `on_missing=strict` e âncora não achada | 422 no prepare (job falha com path) | n/a |
| `after` para ação inexistente/sem fim | 422 | n/a |
| `type` junto com `tracks`/`visible` | 422 | 2 |
| `sfx` da ação: `source` vazio, chave extra, `volume` fora de 0..1, offset não numérico | 422 | n/a |
| `sfx` de pasta sem áudio / arquivo inexistente | 422 no prepare | 3 (key inexistente) |
| counter: `from`/`to` ausente ou não numérico, `duration < 0`, `steps` fora de 1..60, `decimals` fora de 0..6, easing inexistente, chave extra, `visible` na raiz e em `motion` | 422 | n/a |
| counter resolvido: `values` vazio/>61, `t` fora de ordem ou de `[0,D]` | n/a | 2 |
| `type: counter` em resolved de imagem | n/a | 5 |

### 3.4 Semântica de render (studio)
- Ordem no elemento (após `elements/*` gerar `[label]` RGBA em `rect`): `zoom` (scale+crop dentro do rect, como `_chains` hoje) -> `scale` (scale `eval=frame`, transborda) -> `rotation` (`rotate` com `ow/oh` = diagonal, fundo transparente) -> `blur` (gblur constante) -> `opacity` (`fade alpha=1` quando trechos lineares 0<->1; senão `geq` no alfa) -> `animation` (inalterada) -> overlay com `x,y` = posição do layout + track x/y − compensação do centro da escala/rotação, `eval=frame`, `enable` de `visible`.
- Fundo: `zoom` + `x/y` (pan dentro do excedente de zoom) + `rotation`; mesma regra de arredondamento par do `_chains` atual.
- Easing: expressão ffmpeg inline por substituição de `{p}`; versão Python espelhada para testes (`|py - ff| < 0.004`).
- Preset `{type, intensity}`: caminho atual, sem alteração de expressão (golden atual tem de passar sem `--update-golden`).
- `frame` (PTS absoluto) funciona sem mudança: todas as expressões usam `t` da cena.

### 3.5 API: resolução (`app/contents/motion.py`, novo)
- Pipeline: normalizar atalho -> validar -> expandir preset (ação vence por propriedade) -> resolver âncoras (`narration.words`, `on_missing`) -> `until`/`duration` -> `after` (ordem de declaração) -> stagger -> converter tempos para s absolutos -> montar tracks (`hold`, `loop`) -> mesclar por prop (regra: `2026-11-30-motion-merge.md`) -> clamp em `[0, D]` -> checar 24.
- Valores (`v`) passam como vieram (número ou string de unidade); a API só valida o formato.
- Sem narração (`words` vazio) e âncora de fala: aplica `on_missing`.
- `intensity` default `MOTION_INTENSITY` (`app/contents/defaults.py`) mantido só para o formato preset.

- Counter: API resolve `count_start` (âncora), calcula `steps+1` valores `from + (to-from)*ease(k/steps)` em `t = count_start + duration*k/steps`, formata, monta `values`; `sfx` do counter e das ações -> `scene.sfx` resolvido (após o `scene.sfx` do pedido, mesma ordenação por `start_ms`).

### 3.6 Banco
- Nenhuma migration: `motion` vive no JSON do pedido/resolved. `db-migration` não participa.

## 4. Tarefas

### api-dev
- Arquivos: `api/app/contents/schemas.py` (`Motion` união + `MotionActions`, `Action`, `At`, `Visible`), `api/app/contents/motion.py` (novo: pipeline 3.5), `api/app/contents/motion_presets.py` (novo: 19 presets em tabela), `api/app/contents/catalogs.py` (`EASINGS`, `SCENE_MOTION_TYPES`, `MOTION_PROPS`), `api/app/contents/prepare.py` (`_element_motion` e `motion` da cena chamam `motion.resolve(..., words, D)`; stagger por cena), `api/app/contents/resolved.py` (`RMotion` união, `version=4`), `docs/api-contents.md`.
- Testes: `api/tests/test_motion.py` (novo): cada forma de track -> keyframes canônicos; preset + override por prop; âncora word/nth/phrase/sentence/after/offset/align; `on_missing` 4 modos; `hold:false`; `loop`; stagger; >24 -> 422; blur animado -> 422; fundo com `opacity` -> 422; `type`+`actions` -> 422; preset antigo idêntico ao resolved v3. Teste `ast` comparando `EASINGS`/`SCENE_MOTION_TYPES` com `studio/studio/fx/easing.py` e `fx/motion.py`. Ajustar `test_resolved_schema.py`, `test_prepare.py` para v4.
- Counter e sfx: `schemas.py` (`VisualCounter` no `VisualElement`, `ActionSfx`), `motion.py` (`action_sfx`), `app/contents/counter.py` (novo: `format_value`, `values`), `prepare.py` (counter -> resolved; sfx de ação/counter -> `scene.sfx`, pasta via `pick.pick_file`). Testes `api/tests/test_counter.py` (formato pt-BR/negativo/decimals, steps default e máx., `each` sem steps -> start, âncora de `count_start`, 422 da tabela) e em `test_motion.py`/`test_audio_sfx.py` (sfx de ação: tempo absoluto + offset, clamp, pasta determinística, `false`, `skip` sem sfx, loop = 1 sfx).
- Pronto: `uv run pytest` verde; prepare de conteúdo com ações gera resolved v4 válido no `studio validate`.

### studio-dev
- Arquivos: `studio/studio/schema.py` (`RMotionPreset | RMotionTracks`, `RTrack`, `RKey`, `RLoop`, `RVisible`; `version` 4), `studio/studio/fx/easing.py` (novo: `CATALOG` 21, `expr(name, p)`, `py(name, p)`), `studio/studio/fx/motion.py` (`check` estendido; `apply_background`/`apply_element` despacham preset x tracks; `units` px/%/vw/vh; `track_expr` com loop; `overlay_xy`, `enable`), `studio/studio/graph.py` (overlay usa `x/y` e `enable` vindos do motion), `studio/tests/gen_resolved.py`.
- Testes:
  - unidade (`tests/test_units.py` ou `tests/test_motion.py` novo): 21 easings py vs expressão avaliada (ffmpeg `-f lavfi` com `geq`/ou avaliador próprio) `< 0.004`; conversão de unidades; loop; validação -> códigos 2/5 da tabela 3.3.
  - golden de quadro (`tests/test_frame.py`, `tests/golden/`): goldens atuais dos 6 presets inalterados; novos: elemento com `scale` out_back em t meio; `rotation` 15°; `opacity` 0.5 (geq) e fade linear; `x` em `%`; `zoom` ken burns; `visible` fora da janela (elemento ausente); fundo com zoom+x+rotation; track com `loop` em t do 2º ciclo. PSNR >= 35 dB.
  - `render-scene` curto com elemento animado em todas as props: duração/fps iguais ao esperado.
- Counter: `studio/studio/elements/counter.py` (novo, registrado em `REGISTRY`; reusa `textraster.py` com tamanho fixo comum), `schema.py` (`ResolvedCounter`; `RSfx.anchor` + `motion`/`counter`). Testes: golden de quadro do counter em 3 tempos (antes, meio, fim) com caixa e tamanho de fonte iguais; unidade de validação (`values` vazio/ordem -> 2); `render-audio` com SFX `anchor:"motion"` no tempo certo (`test_audio.py`).
- Pronto: `uv run pytest` verde sem `--update-golden` nos goldens antigos.

## 5. Ordem
- Contrato -> `studio-dev` e `api-dev` em paralelo (o único acoplamento é o schema 3.2 e os catálogos; teste `ast` da API roda depois do merge do studio).
- Merge: studio primeiro, depois api.

## 6. QA
- `cd studio && uv run pytest`; `cd api && uv run pytest`; `uv run pytest -m studio` (E2E real).
- Conteúdo de teste na marca `default` com: counter `R$ 300,51 -> 89,90` com `sfx.on=each`, ação `pop_in` com `sfx` de pasta, cena com preset `zoom_in` (regressão), elemento com `pop_in` ancorado em palavra, elemento com tracks explícitas + `hold:false`, `float` com `loop`, 3 elementos em `stagger_group`.
- Conferir no mp4: quadros em t de cada ação via `studio frame --t-ms` vs esperado visual; elemento some fora de `visible`.
- Áudio: SFX de ação/counter no `start_ms` esperado (resolved) e audível no mp4; mesmo pedido 2x = mesmo arquivo sorteado.
- Negativos: counter sem `to`, `steps: 61`, sfx com `volume: 2`, pedido com 25 keyframes, easing inexistente, `blur` animado, `opacity` no fundo -> 422 com caminho; resolved adulterado -> `studio validate` sai 2/5.
