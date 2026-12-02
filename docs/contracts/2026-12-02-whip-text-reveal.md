# Whip, transições de câmera, `text_reveal` e marca-texto

## 1. Objetivo
- Transições do padrão de edição de referência (whip x4, zoom_in_through, zoom_out, diagonal), elemento `text_reveal` (letra/palavra com fade+blur+subida), props de motion `reveal_x`/`reveal_y`, elemento `highlight` e preset `highlight_wipe`.
- Nada do que já existe muda de quadro (xfade, presets, motion, counter, text_box).

## 2. Decisões
- **Transições novas = composição por quadro no ffmpeg** (não Pillow, não xfade). T ≤ 60 quadros: o grafo do `render-transition` ganha um ramo por quadro (`trim` de 1 quadro de A e/ou B -> transformações com parâmetros constantes calculados em Python -> `concat` dos T quadros). Justificativa: ffmpeg 4.4 local tem `dblur` (blur direcional com ângulo), `gblur`, `rotate`, `scale`, `overlay`, `mix`; mas `dblur`/`rotate`-ângulo/`scale` não aceitam expressão por quadro, e `xfade` não tem zoomin. Parâmetros por quadro em Python = curvas exatas (easing do `fx/easing.py` `py`), sem pipe raw, sem numpy no runtime, determinístico.
- Blur direcional: `dblur=angle=<0|90|45|..>:radius=<r>` com `r` = velocidade do quadro (px deslocados desde o anterior) × 0.5, teto 80. Blur radial (zoom_in_through): `mix` de 4 cópias com escalas `s, s·(1+k/3·b)` (k=1..3) centradas, `b` = Δescala do quadro; sem filtro radial no 4.4.
- Modelo de tempo das novas transições (dentro dos mesmos T quadros da emenda; N, keyframes, concat, timeline e plano de jobs inalterados):
  - `E = round(0.6·T)` quadros de saída (A, ease `in_cubic`), `I = round(0.6·T)` de entrada (B, ease `out_cubic`), entrada termina em T; sobreposição `E + I − T` (B por cima de A).
  - `flash_frames` F (0..2): quadros brancos no centro da sobreposição (substituem a composição); exige `T >= 2F + 2`.
  - T típico: `duration 0.4` -> T=12, E=I=7.
- `whip_<dir>`: A desloca de 0 a 1.0×(W ou H) no sentido `dir`; B entra do lado oposto de −1.0× a 0. Blur `dblur` no eixo do movimento. Referência de 3 quadros finais da saída em 1080 px ≈ 47 -> 143 -> 362 px (in_cubic em E=7 dá 3 -> 25 -> 85 -> 200 -> 391 -> 676 -> 1080; aceitável, teste só a monotonicidade e o fim).
- `zoom_in_through`: A escala 1.0 -> 1.03 -> 1.10 -> 1.20 -> ... até 2.0 (in_expo) com blur radial; B entra de 1.25 -> 1.0 (out_cubic) com opacidade 0 -> 1 nos 3 primeiros quadros de I.
- `zoom_out`: A encolhe 1.0 -> 0.78 (in_cubic) sobre fundo = B; B entra 1.08 -> 1.0 (out_cubic) e opacidade de A 1 -> 0 nos últimos 3 quadros de E.
- `diagonal`: A sai para cima-direita (dx=+0.8W, dy=−0.8H), rotação 0 -> 4°, escala 1 -> 1.1; B entra do canto oposto, rotação −4° -> 0, escala 1.1 -> 1; `dblur angle=45`.
- Catálogo: `CATALOG` (literal) = 13 atuais + `whip_up, whip_down, whip_left, whip_right, zoom_in_through, zoom_out, diagonal`. Novo `EDGE_CATALOG` (literal) = os 13 xfade: intro/outro continuam só xfade (custom em intro/outro -> 422 / studio 5).
- `flash_frames` só no nível do conteúdo (como `duration`); vale para os tipos custom; ignorado nos xfade.
- `text_reveal`: Pillow gera **um APNG por elemento** (só a janela de revelação, `ceil(stagger·(n−1) + unit_duration)` quadros), lido como um input ffmpeg; antes da janela o elemento está invisível, depois segura o último quadro (`tpad clone`). Sem dezenas de PNGs. Layout/quebra de linha = mesma regra do `text_box` (`textraster._layout`).
- `reveal_x`/`reveal_y`: borda de recorte a `v·w` (da esquerda) / `v·h` (do topo) da caixa do elemento; `v` 0..1.2; `v >= 1` mostra tudo do elemento normal. Implementação: `geq` no alfa com expressão do track (`if(lte(X, W*r(T)), alpha(X,Y), 0)`).
- `highlight`: elemento retângulo; raster com margem à direita = `(max(reveal_x)−1)·w` com a mesma cor, assim o pico 104% aparece e o fim volta a 100%. Rotação aplicada depois do recorte.
- Ordem de props no elemento: `zoom -> reveal -> scale -> rotation -> blur -> opacity`.
- Resolved `version` 4 -> 5 (studio aceita 3, 4, 5). Resolved v4 continua válido.
- Conteúdo `type=image`: `text_reveal` -> 422; `highlight` permitido (estático, revela por completo); tracks `reveal_*` proibidas em imagem (como todo motion).
- Banco: nenhuma migration (tudo no JSON). `db-migration` não participa.

## 3. Contrato

### 3.1 Pedido (`api/app/contents/schemas.py`)
```json
"settings": { "transitions": { "type": "whip_left", "duration": 0.4, "flash_frames": 1 } }
"scenes[].transitions": { "type": "zoom_in_through" }
```
- `Transitions.flash_frames: int | None (ge=0, le=2)`; em capítulo/cena -> 422 (mesma regra de `duration`).
- `type` em `TRANSITION_TYPES ∪ {"none"}`; `intro/outro.type` em `TRANSITION_EDGE_TYPES` (novo) senão 422.
- Defaults (`defaults.py`): `TRANSITIONS["flash_frames"] = 0`.

```json
{ "type": "text_reveal", "text": "O segredo do dinheiro", "unit": "letter",
  "reveal_start": { "word": "segredo", "offset": 0.07 },
  "font": "assets/fonts/x.ttf", "font_size": 96, "color": "#111",
  "stagger_frames": 1, "unit_duration_frames": 4, "blur_from": 8, "rise_px": 24, "ease": "out_cubic",
  "shadow": { "color": "#00000080", "blur": 6, "dx": 0, "dy": 4 },
  "align": "center", "stroke_color": null, "stroke_width": 0,
  "placement": { ... }, "start": 1.0, "end": 6.0, "motion": { ... } }
```
- `VisualTextReveal(_VisualBase)`: `text` (min 1), `unit` `letter|word` (default `word`), `reveal_start` s ou âncora (mesma resolução do `count_start`; default `visible.from`, senão `start`, senão 0), `stagger_frames` float ≥ 0 (default 1 letra / 2 palavra), `unit_duration_frames` int 1..30 (default 4 letra / 3 palavra), `blur_from` 0..40 (default 6), `rise_px` −200..200 (default 20), `ease` catálogo (default `out_cubic`), `shadow` `{color, blur 0..50, dx, dy}` ou null, `align`, `stroke_color`, `stroke_width`, `font`/`font_size`/`color` como `text_box`.
- 422: unidade fora, ease fora, `reveal_start` âncora não achada com `on_missing=strict`, > 400 unidades, conteúdo imagem.

```json
{ "type": "highlight", "color": "#FFE600", "padding": 8, "rotation": -1, "softness": 1.5, "radius": 4,
  "placement": { ... }, "start": 2.0,
  "motion": [ { "preset": "highlight_wipe", "at": { "word": "dinheiro" } } ] }
```
- `VisualHighlight(_VisualBase)`: `color` (obrigatório), `padding` px 0..200 (default 8, soma à caixa do `placement`), `rotation` graus −5..5 (default 0), `softness` px 0..10 (default 1; borda via `gblur` só no alfa), `radius` 0..100 (default 0), `opacity` 0..1 (default 1).
- Motion: `MOTION_PROPS` += `reveal_x`, `reveal_y` (`MOTION_BASE` 1). Fundo: proibidas (422). Valor número 0..1.2 (sem unidade); fora -> 422.
- Preset `highlight_wipe` (`motion_presets.py`): `duration` 14/30 s, `tracks.reveal_x` = `[0, .11, .30, .49, .65, .79, .89, .96, 1.01, 1.03, 1.04, 1.03, 1.02, 1.01, 1.00]`, ease `linear` (15 keys).
- Preset `scan_down`: `reveal_y` `[0, 1]`, `out_cubic`, 0.3 s (linha de varredura).

### 3.2 Resolved (`api/app/contents/resolved.py`, `studio/studio/schema.py`), version 5
```json
"settings": { "transitions": { "type": "whip_left", "frames": 12, "out_frames": 12, "flash_frames": 1, "intro": null, "outro": null } }
```
- `RTransitions.flash_frames: int = Field(0, ge=0, le=2)` (API omite quando 0).
```json
{ "type": "text_reveal", "text": "...", "unit": "letter", "reveal_t": 1.37,
  "font": {"key": "..."}, "font_size": 96, "color": "#111", "stagger_frames": 1.0, "unit_duration_frames": 4,
  "blur_from": 8, "rise_px": 24, "ease": "out_cubic", "shadow": {...}|null, "align": "center",
  "stroke_color": null, "stroke_width": 0, "placement": {...}, "start": 1.0, "end": 6.0, "animation": null, "motion": null }
{ "type": "highlight", "color": "#FFE600", "padding": 8, "rotation": -1, "softness": 1.5, "radius": 4, "opacity": 1,
  "placement": {...}, "start": 2.0, "end": null, "animation": null, "motion": { "tracks": { "reveal_x": { "keys": [...] } } } }
```
- `reveal_t`: s absolutos da cena, `0 <= reveal_t <= D`.
- `RTracks` += `reveal_x`, `reveal_y`.
- `ResolvedTextReveal`, `ResolvedHighlight` (+ `ResolvedImageHighlight` sem timing) na união discriminada.

### 3.3 `transition.json` (`studio/studio/transition.py`)
- `TransitionSpec.flash_frames: int = Field(0, ge=0, le=2)`. Executor (`api/worker/executors.py` `render_transition`) copia de `settings.transitions.flash_frames` da cena A.
- custom com `T < 2F + 2` ou `T < 4` -> 2 (InvalidInput).

### 3.4 Studio (módulos)
- `fx/transitions.py`: `CATALOG` e `EDGE_CATALOG` literais; `XFADE = EDGE_CATALOG`; `check(t)`, `check_edge(t)`; `apply(...)` despacha xfade vs `fx/camera.apply(ttype, T, fps, W, H, flash)`.
- `fx/camera.py` (novo): `plan(ttype, T, fps, W, H, flash) -> list[FrameSpec]` (Python puro: por quadro `a: {dx, dy, scale, rot, blur, angle, alpha}|None`, `b: idem|None`, `flash: bool`) + `chains(plan, a, b, out)` (grafo por quadro + `concat=n=T`). `plan` testável sem ffmpeg.
- `transition.py`: `build_transition_graph` recebe `W,H` (do probe) e `flash_frames`.
- `elements/text_reveal.py` (novo, `REGISTRY`): layout por unidade (bbox de letra/palavra no layout final), APNG da janela; chain `setpts=PTS-STARTPTS+reveal_t/TB`, `tpad=start_duration=reveal_t:color=0x00000000`, `tpad stop clone`, `trim=duration`.
- `elements/highlight.py` (novo): raster Pillow (cor, raio, margem de overshoot, alfa com `GaussianBlur(softness)`), rotação estática Pillow `expand=True`.
- `fx/motion.py`: `ALL_PROPS` += `reveal_x`, `reveal_y`; `reveal` via `geq` (`r(T)` = `track_expr` com `T`); valores fora 0..1.2 -> 2.
- `schema.py`: itens 3.2; `version Literal[3, 4, 5]`.

## 4. Testes
- Inalterados (sem `--update-golden`): todos os goldens de `studio/tests/golden/`, `test_transition.py` dos 13 xfade, `test_e2e_transitions.py`, `test_motion.py`, counter, text_box.
- Studio novos:
  - `tests/test_camera.py`: `plan` para cada tipo com T=12, F=0/1/2: tamanho T; whip: `|dx|` de A monotônico crescente até ±W, B termina em 0 com blur 0; flash na posição esperada; `T < 2F+2` -> erro.
  - `test_transition.py`: render dos 7 novos (T=12, F=1) -> T quadros, mesma assinatura; quadro com flash ≈ branco (média > 250); último quadro ≈ B (PSNR ≥ 35).
  - golden de quadro: `whip_right` no quadro 4; `zoom_in_through` quadro 3; `diagonal` quadro 6 (`tests/golden/`).
  - `tests/test_text_reveal.py`: golden em `reveal_t − 1f` (vazio), meio da janela, fim (= text_box equivalente sem fundo, PSNR ≥ 35); `unit=word` e `letter`; APNG único no `work_dir`.
  - `test_motion.py`: `reveal_x` 0.5 (metade direita transparente); 1.04 em `highlight` (largura colorida = 1.04·w ±2 px); `reveal_y` 0.5; valor 1.5 -> 2; `reveal_x` no fundo -> 2.
  - `test_validate.py`: v5 aceito; v4 fixtures aceitas; `intro.type=whip_up` -> 5.
- API novos/ajustados:
  - `test_transitions.py`: `ast` `CATALOG` == `TRANSITION_TYPES` e `EDGE_CATALOG` == `TRANSITION_EDGE_TYPES`; `flash_frames` em cena -> 422; `flash_frames: 3` -> 422; `intro.type: whip_up` -> 422; transition.json com `flash_frames`.
  - `tests/test_text_reveal.py` (novo): `reveal_start` âncora/segundos/default; defaults por `unit`; 422 da 3.1; imagem -> 422.
  - `test_motion.py`: `highlight_wipe` expande para 15 keys exatas; `reveal_x` no fundo -> 422; valor 1.3 -> 422; ast `MOTION_PROPS`/`ALL_PROPS` se existir comparação.
  - `test_resolved_schema.py`, `test_prepare.py`: version 5.
- Todos com a marca `default`.

## 5. Tarefas

### api-dev
- A1 catálogos/pedido: `catalogs.py` (`TRANSITION_TYPES` +7, `TRANSITION_EDGE_TYPES`, `MOTION_PROPS`/`MOTION_BASE` + reveal), `schemas.py` (`Transitions.flash_frames`, `TransitionEdge` usa edge, `VisualTextReveal`, `VisualHighlight` na união), `defaults.py`, `motion_presets.py` (`highlight_wipe`, `scan_down`), `motion.py` (validação 0..1.2, fundo proíbe). Pronto: testes de pedido/422 verdes.
- A2 prepare/resolved: `resolved.py` (v5, `RTransitions.flash_frames`, `RTextReveal`, `RHighlight`, `RTracks`), `prepare.py` (`reveal_start` -> `reveal_t` reusando a resolução de âncora do counter/motion; flash por escopo de conteúdo). Pronto: resolved v5 passa no `studio validate`.
- A3 worker: `api/worker/executors.py` grava `flash_frames` no transition.json. Pronto: teste de manifest.
- Docs: `docs/api-contents.md`, `docs/contracts/content-request.md`, `api/CLAUDE.md`.

### studio-dev
- S1 transições: `fx/transitions.py`, `fx/camera.py` (novo), `transition.py`, `schema.py` (`flash_frames`, edge check). Pronto: `test_camera.py` + render dos 7 tipos + goldens antigos inalterados.
- S2 `text_reveal`: `elements/text_reveal.py`, `elements/__init__.py`, `schema.py`, reuso de `textraster.py`. Pronto: `test_text_reveal.py`.
- S3 reveal/highlight: `fx/motion.py` (props + `geq`), `elements/highlight.py`, `schema.py` (v5). Pronto: testes de motion/highlight.
- S4: `tests/gen_resolved.py` v5, fixtures novas; `studio/CLAUDE.md`.

### db-migration
- Nenhuma tarefa.

## 6. Ordem
- A1 e S1/S2/S3 em paralelo (contrato fixo). A2 depois de A1; A3 depois de A2.
- S4 depois de S1–S3. Merge: studio primeiro, depois api (testes `ast` dependem do studio). QA por último.

## 7. QA
- `cd studio && uv run pytest`; `cd api && uv run pytest`; `uv run pytest -m studio`.
- Real (marca `default`, `run_one` com `content_id`): 5 cenas, `transitions {type: whip_left, duration: 0.4, flash_frames: 1}`, cena 2 `zoom_in_through`, cena 3 `diagonal`, cena 4 `zoom_out`.
  - frames finais = Σ N − 4·12 (ffprobe); A/V ≤ 1 quadro.
  - quadro do flash branco em cada emenda custom; whip com rastro horizontal visível (`studio frame`).
  - cena 1: `text_reveal` letra a letra ancorado numa palavra + `highlight` com `highlight_wipe` na palavra: quadros em `reveal_t`, `+6f`, `+14f`; marca-texto em ~104% no 10º quadro e 100% no 14º.
- Regressão: conteúdo antigo (xfade + intro/outro + counter) re-preparado -> mesmo mp4 em duração e quadros de amostra (PSNR ≥ 35).

## 8. Pendências
- Preset de composição `headline` (apoio palavra a palavra + título letra a letra + marca-texto, tempos 3.5 da referência): fora desta entrega; depende de `text_reveal` + `highlight` prontos.
- Ease `overshoot` próprio: não criado; usar `out_back` ou a curva tabelada do `highlight_wipe`.
- `E`/`I` fixos em 0.6·T; expor `exit_frames`/`enter_frames` se o QA visual pedir.
- Crossfade só do título (3.7 da referência): fora.
