---
paths:
  - "studio/studio/fx/**"
  - "studio/studio/transition.py"
---
# studio: motion e transições

## Catálogos

- `fx/` cada módulo com `CATALOG`, `check`, `apply`: `motion.py` (fundo e elemento), `animation.py` (fade, zoom, pop, slide_*; entrada/saída), `filters.py` (8 filtros), `transitions.py` (`EDGE_CATALOG` = 13 xfade + `hblur`; `CATALOG` = EDGE + 7 de câmera; `check`, `check_edge`, `apply` par, `apply_edges` intro/outro), `camera.py` (whip/zoom/diagonal). `ass.py` desenha a sombra da legenda como evento separado (layer 0, estilo `Shadow`, `\blur`) abaixo do texto (layer 1).

## Transições

- Transições: `transition.py` (`render-transition`: xfade dos últimos T quadros de A com os primeiros T de B, exatamente T quadros, assinatura = a das cenas). Catálogo (ffmpeg 4.4; `zoomin` só com ffmpeg >= 5): fade, fadeblack, fadewhite, dissolve, wipeleft, wiperight, slideleft, slideright, slideup, slidedown, circleopen, smoothleft, hblur; `none` = corte (não chega ao studio). `schema.RTransitions` (resolved v3): `type`, `frames` (T), `out_frames` (0 ou T), `intro`/`outro` `{type, frames, color}`; `type` só é validado se `out_frames > 0` (-> 5), `intro/outro.type` se presentes. `graph.py` aplica `apply_edges` por último: xfade de cor sólida sobre os primeiros I / últimos O quadros, N inalterado (`frame` ignora). `--transition-frames T` força keyframes em 0, T e N-T (N < 2T+1, ou N < I+T+1 / T+O+1, ou N < I+O+1 -> 2). O lado de entrada de N vem de `out_frames` de N-1 (executor), não do resolved.
- v5:
  - Transições de câmera (`fx/camera.py`): `whip_up|down|left|right`, `zoom_in_through`, `zoom_out`, `diagonal`. `plan(ttype, T, fps, W, H, flash) -> list[FrameSpec]` (Python puro, testável sem ffmpeg) + `chains` (um ramo por quadro: `split` de `[a]`/`[b]` -> `trim` de 1 quadro -> escala/`dblur`/`rotate`/alfa -> `overlay` -> `concat=n=T,setpts=N/fps/TB`; sem o `setpts` o concat deixa todos os quadros em pts 0 e o encoder descarta). E=I=round(0.6T) (A sai em `in_cubic`, `in_expo` no zoom; B entra em `out_cubic` terminando em T); `flash_frames` F (0..2) = brancos no centro da sobreposição, exige T>=2F+2 e T>=4 (senão 2). Blur radial (zoom) = `mix` de 4 cópias entre a escala anterior e a atual. `TransitionSpec.flash_frames`; `build_transition_graph(spec, n_a, fps, W, H)`; intro/outro só `EDGE_CATALOG` (`check_edge`; câmera -> 5). PSNR do último quadro vs B limita-se a ~35 dB (reencode).
  - `elements/text_reveal.py`: um APNG por elemento (Pillow), só a janela `ceil(stagger*(n-1)+unit_duration)` quadros; progresso da unidade k no quadro f = `(f+1-k*stagger)/unit_duration` (ease do `fx/easing.py`), sem PNG por quadro; chain `fps,format=rgba,tpad=start=round(reveal_t*fps):start_mode=add (transparente),tpad stop clone,trim`. Layout = `textraster._layout` com `padding = margin(el)` (folga para sombra/blur/subida; um `text_box` com esse padding, sem fundo, dá o quadro final). Máx. 400 unidades (-> 2); ease fora do catálogo -> 5; `reveal_t > D` -> 2. Defaults por `unit` (stagger 1/2, duração 4/3) no próprio studio quando ausentes.
  - `reveal_x`/`reveal_y` (`fx/motion.py`): `geq` no alfa com `T` (`lt(X, bx + bw*r(T))`), depois do zoom e antes de rotação/blur/opacidade; valor fora de 0..1.2 ou com unidade -> 2; fundo -> 2. Caixa nominal = `ElementOut.extra["reveal_box"]` (x, y, w, h no raster; default o raster todo).
  - `elements/highlight.py`: largura = `placement.width` (default 40% da safe area), altura = largura/5, `padding` soma nos 4 lados; raster Pillow com raio, alfa `GaussianBlur(softness)`, rotação estática (`expand`, horária positiva) e, se o motion tem `reveal_x` > 1, faixa à direita `(max-1)*w` (escondida quando `reveal_x` volta a 1; cantos da faixa são retos). Imagem: `ResolvedImageHighlight` (estático).
  - Fixtures v5 em `gen_resolved.py` (`v5_cases`): `text_reveal_letter|word`, `highlight_wipe`, `highlight_image`, `transition_whip_left`. Testes: `test_camera.py`, `test_transition.py` (7 custom, flash, goldens de quadro), `test_text_reveal.py`, `test_motion.py` (reveal/highlight), `test_validate.py`.
- v5 adendo:
  - `fx/camera.py`: base de cada quadro (whip/diagonal/zoom_in) = quadro `i` de B com o mesmo `dblur` da camada B (escala 1.0; diagonal 1.1), ou de A se B ainda não entrou; `color=black` só como rede de segurança. `split` de `[a]`/`[b]` conta camadas (`as{i}`/`bs{i}`) e bases (`ax{i}`/`bx{i}`). zoom_out: último quadro = só B (scale 1, alpha 1), A fora do grafo desde E-1 (testado no `plan` e no grafo; no render, PSNR vs B >= 35 dB). Não reproduzi resíduo de A no último quadro do zoom_out (PSNR 43-54 dB nas emendas do vídeo de teste); o que aparecia perto era o fio amarelo do highlight (reveal_x=0).
  - `reveal_x/y`: expressão `gt(r,0)*lt(X, bx+bw*r)`; r <= 0 oculta o raster todo (sem sliver de softness/rotação).
  - `highlight` com `text` + `font` + `font_size`: caixa = `ceil(getlength)+2p` x `ascent+descent+2p`, `placement.width` ignorado; sem `text` = comportamento anterior; `text` sem font/font_size -> 2. Fixture `highlight_text`.

## Motion

- Motion por keyframes + counter:
  - `schema.py`: `RMotion = RMotionPreset | RMotionTracks` (7 props opcionais; prop desconhecida = 2; `RKey` t/v/ease, `RLoop`, `RVisible`, máx. 24 keys); `RSfx.anchor` ganhou `motion`/`counter` (informativo); `ResolvedCounter` (em cena de imagem -> 5).
  - `fx/easing.py`: `CATALOG` (21), `expr(name, p)` ffmpeg, `py(name, p)` espelho (teste compara via `aevalsrc`).
  - `fx/motion.py`: preset = caminho antigo intacto (`_chains`). Tracks: `convert` (px/%/vw/vh), `track_expr` (`if` aninhado, loop por `mod`; `tvar="T"` no `geq`), `check(motion, D, background)` (2: t fora de [0,D], unidade, prop/`visible` no fundo; 5: easing fora do catálogo, blur animado), `_bg_tracks` (zoom + pan no excedente + rotation com escala de cobertura), `element_motion` -> `MotionOut` (zoom -> rotation (canvas = diagonal) -> blur -> opacity: `fade alpha` se linear 0<->1, senão `geq`); `scale_chain` roda DEPOIS da animação (escalas uniformes comutam; a animação enxerga o canvas em escala 1).
  - `graph.py`: overlay x/y = layout + dx/dy da track, centro compensado por `overlay_w/h` com `scale`; `_enable` intersecta `start/end` com `visible` (janela vazia -> `enable='0'`).
  - `elements/counter.py`: mesma fonte (maior corpo em que o mais largo cabe em UMA linha) e mesma caixa; PNGs trocados por um input `-f concat` + `fps`. Sem `tnum` (a caixa fixa evita pular layout).
  - Testes: `tests/test_motion.py` e fixtures `v4_cases` em `gen_resolved.py`.
