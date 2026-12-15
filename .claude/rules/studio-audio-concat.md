---
paths:
  - "studio/studio/{timeline,audio,concat,quality}.py"
---
# studio: timeline, áudio e concat

## Módulos

- `timeline.py` manifesto + inícios em frames inteiros (1 frame = 1600 amostras a 48k) · `audio.py` `render-audio` (narração em bus, música por blocos loop/playlist, envelope de ducking em wav + `amultiply`, SFX `adelay`, loudnorm 2 passadas, AAC).
- `concat.py` `concat` v1 e v2 (v2: `head_frames`/`tail_frames` + `transitions[]`; assinatura ffprobe diferente -> 2; demuxer `-c copy` com `inpoint`/`outpoint`/`duration`) e `mux` (copia vídeo e áudio; diferença > 1 frame -> 4).

## Armadilhas

- `timeline.frames_of` delega a `quality.scene_frames` (regra única de N_i); `render-audio` loga aviso no stderr se a narração for maior que o slot da cena (truncada).
- Timeline: `transitions: [{after_position, frames}]` dá overlap por par (`start(i+1) = start(i) + N_i - ov_i`, slot = `N_i - ov_i`); exclusivo com `overlap_frames` > 0 (-> 2). Narração, música, ducking e SFX usam os slots.
- Concat v2 sem reencode: o `outpoint` do demuxer compara com o **dts** (adiantado ~2 quadros pelos B-frames), então usa-se o dts do pacote keyframe N-tail (via ffprobe; sem keyframe lá -> 2) e `duration` explícita para o offset da parte seguinte (senão pts duplicados e duração do mp4 menor).
- Concat sem reencode: o demuxer repete SPS/PPS por cena, então o tamanho dos pacotes difere ~1%; o teste usa tolerância de 3%.
