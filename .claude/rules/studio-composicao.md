---
paths:
  - "studio/studio/{graph,schema,context,segments,layout,textraster,report,ass}.py"
  - "studio/studio/elements/**"
  - "studio/tests/{exact,test_exact_render}.py"
---
# studio: composição, elementos e layout

## Compositor

- `graph.py` `build_scene_graph(resolved, mode, ctx, t_ms) -> (inputs, filter_complex, maps)`: **único compositor, só orquestra** (ordem fixa: fundo -> elementos -> filtros -> legenda -> intro/outro; intro/outro cobrem a legenda); `frame` usa `mode="frame"` (mesmo grafo + `trim=start=t`, PTS absoluto, `-frames:v 1`); S2 usa `mode="video"`.
- `context.py` `Ctx`, `SceneEnv`, `ElementCtx`, `ElementOut` · `segments.py` `bg_segments` + `segments_chain` (concat de segmentos, reutilizável) · `timing.py` `sec`.
- `layout.py` placement/safe area · `ass.py` legenda (família nameID 1, calibração de tamanho PIL/libass, frases, classic/karaoke) · `quality.py` tabela de encode · `probe.py` ffprobe · `ffmpeg.py` execução.

## Elementos

- `elements/` registro `REGISTRY[type] = ElementSpec(build, check)`; `build(el, ec: ElementCtx) -> ElementOut(inputs, chains, rect)` (o último chain produz `[ec.label]` RGBA no tamanho de `rect`). Tipos: `image.py`, `text_box.py` (PNG RGBA via `textraster.py`, Pillow, cache por hash; fonte reduz até caber na safe area), `text_reveal.py`, `highlight.py` (v5, abaixo), `progress_bar.py` (abaixo), `video.py` (mp4 opaco / .mov alfa; curto congela no último quadro), `directory.py` (segmentos via `segments_chain`).
- Limites de texto + `layout`:
  - `max_lines`/`min_font_size`/`max_height` (text_box, text_reveal) e `min_font_size` (counter); `textraster.Limits` -> `_layout` devolve `Layout` (com `fits`/`violations`); piso = `min_font_size` ou 6. Sem os campos: loop antigo e mesmo hash de cache. `highlight` fora.
  - Texto que não cabe com algum limite informado -> `TextOverflow` (2, `text_overflow`) no `frame`/`render-scene`; `validate` não faz layout.
  - `report.py` (`studio layout`): chama os `build` com `ElementCtx.strict=False`; texto expõe métricas em `ElementOut.extra` (`context.text_extra`); janela visível = `graph.visible_window`; legenda é estimada com PIL.
  - Testes `test_layout.py`; fixture `layout_report`.
- `progress_bar` + blur com margem:
  - `elements/progress_bar.py`: `frac(el, t)` pura (limitada a 0..1, fim exato em `to`); um APNG por elemento, quadro k = `frac(start_t + k/fps)` com k = 0..`ceil(duration*fps)` (o 0 é `from`, clonado antes de `start_t` via `tpad start_mode=clone`; o último é clonado depois). Quadros todos iguais (`from == to`) -> PNG estático com `-loop 1`. Barra em 4x + LANCZOS; preenchimento recortado pela forma do trilho; `0 < p*W < height` = cápsula cortada à esquerda.
  - Canvas = trilho + texto: `right`/`left` reservam `gap` + largura de "100%"; `above` reserva linha + `gap` (texto centralizado no trilho); `inside` à direita do preenchimento (margem `gap`), ou logo depois dele se não couber. `placement.width` = trilho (% da safe area; default 100%), encurtado se trilho + texto passar da safe area; `anchor` posiciona o canvas.
  - `schema.py`: `radius` obrigatório (resolvido); `from > to` / faixas -> 2; `start_t > D` -> 2; easing fora do catálogo -> 5; não existe em cena de imagem (-> 2). Fixture `progress_bar_percent`; testes `test_progress_bar.py`.
  - Blur de elemento (`fx/motion.py`): só com sigma > 0, `pad` transparente de `m = ceil(3*sigma)` antes do `gblur`; o canvas cresce 2m e o `vrect` desloca o overlay em -m (centro não muda). O blur é pré-multiplicado (`premultiply`/`unpremultiply inplace` em gbrap); sem isso o preto da margem escurece a borda.

## Desempenho

- Otimização de render (saída igual, exceto a borda de 1 px acima):
  - Estáticos (`image`, `text_box`, `highlight`, `progress_bar` estática): `-i` sem `-loop`; no grafo `context.hold_static` (`loop=loop=-1:size=1,settb=1/fps,setpts=N,trim=duration=D`; `settb` obrigatório).
  - `graph.py`: stream do elemento é cortado (`trim` start-meio-quadro/end+1 quadro, PTS absoluto) à janela de `_enable` antes de motion/animação; overlay com `eof_action=pass`; `enable` mantido.
  - `fx/motion.py`: `geq` de opacity/reveal ganha `enable='lte(t,último_key+1/fps)'` só quando vira identidade (valor final 1; reveal cobrindo o raster), com ou sem zoom/rotação/blur antes. Saída igual à antiga exceto a última linha/coluna (1 px; ~3 px após o chroma 4:2:0) do raster do elemento depois da animação: o `geq` do ffmpeg 4.4 replica a vizinha ali, sem ele o pixel fica fiel à fonte. Cena real de 11,7 s: 311 de 352 quadros diferem só nessa borda; render 308 s -> ~30 s.
  - Teste de igualdade: `tests/exact.py` (md5 por quadro sem encode; `exact_baseline.json` = código de HEAD antes da otimização, regenerar só com `STUDIO_SRC=<checkout de HEAD>` e `python tests/exact.py`; `exact_baseline_edge.json` = chaves que diferem só na borda, `python tests/exact.py edge`) + `tests/test_exact_render.py` (`test_geq_off_differs_only_on_border`: contra o geq sempre ligado, diferença só na borda do raster).
