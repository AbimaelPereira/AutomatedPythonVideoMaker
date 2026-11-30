# studio/

Motor de render novo (desenho em `docs/reestruturacao.md`, contratos em `docs/contracts/2026-11-27-studio-v1.md` e `...-studio-v2.md` (V0 feita: estrutura pronta para V1-V6)). Só compõe e renderiza: recebe o `resolved` + arquivos já prontos no storage e grava arquivos. Sem IA, rede, banco nem import de `api/` ou `_videomaker/`.

## Stack
- Python 3.12 via `uv`; pydantic v2 (schema do resolved, `extra="forbid"`), Pillow (só medir fonte), FFmpeg/ffprobe do PATH (local: 4.4.2) por subprocess.
- CLI instalável: `studio` (`studio.cli:main`). stdout = uma linha JSON; stderr = log. Códigos: 0 ok, 1 interno, 2 invalid_input, 3 missing_file, 4 ffmpeg_failed, 5 unsupported.

## Comandos
- `uv sync` · `uv run pytest` (requer ffmpeg/ffprobe) · `uv run pytest --update-golden` (regrava `tests/golden/*.png`).
- `uv run studio validate --input r.json [--kind video|image]`
- `uv run studio frame --input r.json --storage-root <dir> --out x.png [--t-ms N] [--scale 0.5]`
- `--input -` lê JSON de stdin em todos os subcomandos (vazio/inválido -> 2); `timestamps_key` obsoleto (aceito e ignorado). Contrato `2026-11-30-studio-stdin.md`.
- Globais: `--work-dir`, `--keep-work`, `--ffmpeg`, `--ffprobe`. Feitos: S1 (`validate`, `frame`), S2 (`render-scene --input r.json --storage-root <dir> --out x.mp4 [--transition-frames T]`), S3 (`render-audio`), S4 (`concat --input c.json --storage-root <dir> --out v.mp4`, `mux --video v.mp4 --audio a.m4a --out o.mp4`). V1 do studio completa. Transições (contrato `2026-11-28-transitions.md`, substitui `studio-transitions`): `render-transition --input t.json --storage-root <dir> --out x.mp4`.

## Estrutura (`studio/studio/`)
- `cli.py` comandos e saída JSON · `errors.py` erros com código · `schema.py` resolved + `check_supported` (consulta `elements.REGISTRY` e catálogos `fx/*`; nome fora do catálogo ou ainda não implementado -> 5).
- `paths.py` chave -> caminho (normpath, sem symlink; fora da raiz -> 2, inexistente -> 3).
- `graph.py` `build_scene_graph(resolved, mode, ctx, t_ms) -> (inputs, filter_complex, maps)`: **único compositor, só orquestra** (ordem fixa: fundo -> elementos -> filtros -> legenda -> intro/outro; intro/outro cobrem a legenda); `frame` usa `mode="frame"` (mesmo grafo + `trim=start=t`, PTS absoluto, `-frames:v 1`); S2 usa `mode="video"`.
- `context.py` `Ctx`, `SceneEnv`, `ElementCtx`, `ElementOut` · `segments.py` `bg_segments` + `segments_chain` (concat de segmentos, reutilizável) · `timing.py` `sec`.
- `elements/` registro `REGISTRY[type] = ElementSpec(build, check)`; `build(el, ec: ElementCtx) -> ElementOut(inputs, chains, rect)` (o último chain produz `[ec.label]` RGBA no tamanho de `rect`). Tipos: `image.py`, `text_box.py` (PNG RGBA via `textraster.py`, Pillow, cache por hash; fonte reduz até caber na safe area), `video.py` (mp4 opaco / .mov alfa; curto congela no último quadro), `directory.py` (segmentos via `segments_chain`).
- `fx/` cada módulo com `CATALOG`, `check`, `apply`: `motion.py` (fundo e elemento), `animation.py` (fade, zoom, pop, slide_*; entrada/saída), `filters.py` (8 filtros), `transitions.py` (catálogo xfade + `hblur`; `check`, `apply` par, `apply_edges` intro/outro). `ass.py` desenha a sombra da legenda como evento separado (layer 0, estilo `Shadow`, `\blur`) abaixo do texto (layer 1).
- Transições: `transition.py` (`render-transition`: xfade dos últimos T quadros de A com os primeiros T de B, exatamente T quadros, assinatura = a das cenas). Catálogo (ffmpeg 4.4; `zoomin` só com ffmpeg >= 5): fade, fadeblack, fadewhite, dissolve, wipeleft, wiperight, slideleft, slideright, slideup, slidedown, circleopen, smoothleft, hblur; `none` = corte (não chega ao studio). `schema.RTransitions` (resolved v3): `type`, `frames` (T), `out_frames` (0 ou T), `intro`/`outro` `{type, frames, color}`; `type` só é validado se `out_frames > 0` (-> 5), `intro/outro.type` se presentes. `graph.py` aplica `apply_edges` por último: xfade de cor sólida sobre os primeiros I / últimos O quadros, N inalterado (`frame` ignora). `--transition-frames T` força keyframes em 0, T e N-T (N < 2T+1, ou N < I+T+1 / T+O+1, ou N < I+O+1 -> 2). O lado de entrada de N vem de `out_frames` de N-1 (executor), não do resolved.
- `timeline.py` manifesto + inícios em frames inteiros (1 frame = 1600 amostras a 48k) · `audio.py` `render-audio` (narração em bus, música por blocos loop/playlist, envelope de ducking em wav + `amultiply`, SFX `adelay`, loudnorm 2 passadas, AAC).
- `concat.py` `concat` v1 e v2 (v2: `head_frames`/`tail_frames` + `transitions[]`; assinatura ffprobe diferente -> 2; demuxer `-c copy` com `inpoint`/`outpoint`/`duration`) e `mux` (copia vídeo e áudio; diferença > 1 frame -> 4).
- `layout.py` placement/safe area · `ass.py` legenda (família nameID 1, calibração de tamanho PIL/libass, frases, classic/karaoke) · `quality.py` tabela de encode · `probe.py` ffprobe · `ffmpeg.py` execução.

## Testes
- `tests/fixtures/` é uma raiz de storage em miniatura (fonte Inter da marca `default`, PNG alpha, jpg, mp4 2 s, wav); regenerar binários: `python tests/make_fixtures.py` (só áudio: `--audio`), resolved: `python tests/gen_resolved.py`.
- Golden de quadro por PSNR >= 35 dB (depende da versão do ffmpeg/libass; regravar com `--update-golden` ao trocar de versão).
- Cuidado: caminhos em filtros ffmpeg vão entre aspas simples (`ass.fq`); expressões de motion usam `t` (scale `eval=frame` e `crop`).
- Concat sem reencode: o demuxer repete SPS/PPS por cena, então o tamanho dos pacotes difere ~1%; o teste usa tolerância de 3%.
- Contagem exata de quadros (ffmpeg 4.4 perde o último quadro após `trim → setpts → fps`): cada ramo de `apply_edges` e de `transition.py` fecha com `tpad=stop_mode=clone:stop=-1,trim=end_frame=<k>`; `graph.py` (modo video) fecha `[vout]` com `setpts=N/fps/TB,tpad,trim=end_frame=n` (o `setpts` é necessário para PTS irregular após `loop`/`concat`). `cli.py` mantém a checagem `frames != n`.
- `timeline.frames_of` delega a `quality.scene_frames` (regra única de N_i); `render-audio` loga aviso no stderr se a narração for maior que o slot da cena (truncada).
- Timeline: `transitions: [{after_position, frames}]` dá overlap por par (`start(i+1) = start(i) + N_i - ov_i`, slot = `N_i - ov_i`); exclusivo com `overlap_frames` > 0 (-> 2). Narração, música, ducking e SFX usam os slots.
- Concat v2 sem reencode: o `outpoint` do demuxer compara com o **dts** (adiantado ~2 quadros pelos B-frames), então usa-se o dts do pacote keyframe N-tail (via ffprobe; sem keyframe lá -> 2) e `duration` explícita para o offset da parte seguinte (senão pts duplicados e duração do mp4 menor).
- Motion por keyframes + counter (contrato `2026-11-30-motion-keyframes.md`, resolved v4; `version` aceita 3 e 4):
  - `schema.py`: `RMotion = RMotionPreset | RMotionTracks` (7 props opcionais; prop desconhecida = 2; `RKey` t/v/ease, `RLoop`, `RVisible`, máx. 24 keys); `RSfx.anchor` ganhou `motion`/`counter` (informativo); `ResolvedCounter` (em cena de imagem -> 5).
  - `fx/easing.py`: `CATALOG` (21), `expr(name, p)` ffmpeg, `py(name, p)` espelho (teste compara via `aevalsrc`).
  - `fx/motion.py`: preset = caminho antigo intacto (`_chains`). Tracks: `convert` (px/%/vw/vh), `track_expr` (`if` aninhado, loop por `mod`; `tvar="T"` no `geq`), `check(motion, D, background)` (2: t fora de [0,D], unidade, prop/`visible` no fundo; 5: easing fora do catálogo, blur animado), `_bg_tracks` (zoom + pan no excedente + rotation com escala de cobertura), `element_motion` -> `MotionOut` (zoom -> rotation (canvas = diagonal) -> blur -> opacity: `fade alpha` se linear 0<->1, senão `geq`); `scale_chain` roda DEPOIS da animação (escalas uniformes comutam; a animação enxerga o canvas em escala 1).
  - `graph.py`: overlay x/y = layout + dx/dy da track, centro compensado por `overlay_w/h` com `scale`; `_enable` intersecta `start/end` com `visible` (janela vazia -> `enable='0'`).
  - `elements/counter.py`: mesma fonte (maior corpo em que o mais largo cabe em UMA linha) e mesma caixa; PNGs trocados por um input `-f concat` + `fps`. Sem `tnum` (a caixa fixa evita pular layout).
  - Testes: `tests/test_motion.py` e fixtures `v4_cases` em `gen_resolved.py`.
- `tests/test_e2e_transitions.py`: 3 cenas, misturas dissolve e wipeleft + intro fade preto + outro fadewhite, duração = soma N - 2T, narração da cena 2 em N1-T, mux.
