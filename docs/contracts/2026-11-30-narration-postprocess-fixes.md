# Correções pós-teste: narration_fx (conteúdo 01M8PAB5822RP6PWKCKDW3CQHY)

## 1. Objetivo

- Bug B (real): `render-scene` sai 1 quadro curto em cenas com intro/outro → corrigir no `studio`.
- Bug A (não é bug de áudio): documentar a causa e travar com teste; nenhuma mudança de API/banco.

## 2. Bug A — "cenas 2 e 3 sem áudio"

### Evidência

- `scenes/{01,02,03}/output.mp4`: só stream `h264`, **nenhum** stream de áudio — inclusive a cena 1.
- Por contrato o `render-scene` é só vídeo: `studio/studio/quality.py:20` (`encode_args` com `-an`). O áudio vem de `render-audio` + `mux` no nível do conteúdo.
- Jobs (`app_jobs`): `render_video` cena 1 e 3 = `failed` (bug B), cena 2 = `done`, `render_audio` = `done`, `concat_video`/`mux` = `pending`. Não existe vídeo final com áudio.
- Narrações íntegras (volumedetect):
  - 01 `narration.wav` 3.752 s, mean -23.6 dB.
  - 02 `narration.mp3` 1.872 s, mean -24.5 dB (fx null, edge).
  - 03 `narration.raw.mp3` 1.872 s → `narration.wav` 1.075 s, mean -24.4 dB.
- `audio.m4a` (7.100 s = 3.752+1.872+1.475) contém a fala das três cenas:
  - janela fala cena 2 (3.90–5.50 s): -17.7 dB; janela fala cena 3 (5.72–6.57 s): -17.2 dB.
  - janelas sem fala (3.80–3.95; 6.75–7.10): -29/-30 dB (só música a 0.1).
- `studio/studio/audio.py` `build_audio_graph`: mp3 mono e wav mono tratados igual (`_fmt` → pan estéreo); sem diferença entre fx/sem fx.

### Causa raiz

- Nenhuma cena tem áudio no `output.mp4` (por design). O mux final não rodou porque o render das cenas 1 e 3 falhou (bug B). Edge, `narration_fx`, wav/mp3, volume e fake estão corretos.
- Corrigido o bug B, o `mux` gera o vídeo final com áudio.

### duration_ms 1475 ≠ wav 1075

- `api/app/contents/prepare.py:330-332`: com narração, `duration_ms += round((jn_out + outro_f) * 1000 / TRANSITION_FPS)`.
- Cena 3 é a última: `outro.frames=12` → +400 ms. 1075 + 400 = 1475. Esperado (o outro não come a fala).

### Correção

- api: nenhuma.
- studio: nenhuma (comportamento do contrato).
- qa: teste de regressão do fluxo completo (ver seção 6).

## 3. Bug B — "saída com 112 quadros, esperado 113" / "43, esperado 44"

### Hipótese do `-t` — refutada

- Entradas geram ≥ n quadros:
  - `-loop 1 -framerate 30 -t 1.475` → 44; `-t 3.752` → 113 (= `scene_frames`).
  - `color d=` → 45 / 113.
  - fundo passa por `tpad=stop_mode=clone:stop=-1,trim=duration=` (`graph.py:78`); overlays com `eof_action=repeat` default. A base nunca fica curta.
- Reproduzido: os mesmos `resolved.json` **sem** `intro`/`outro` renderizam 44 e 113 quadros (ok). Cena 2 (sem intro/outro) passou.

### Causa raiz

- `studio/studio/fx/transitions.py` `apply_edges`: cada ramo faz `trim=start_frame=…/end_frame=…,setpts=PTS-STARTPTS,{norm}` e `norm` começa com `fps={fps}`.
- No ffmpeg 4.4, `fps` após `trim+setpts` usa o EOF herdado do upstream e descarta o último quadro.
- Medido no grafo real da cena 3: `[sub]` = 44 quadros; `trim=start_frame=32,setpts` = 12; `…,fps=30` = **11** → xfade 11 → 32+11 = 43.
- Cena 1 (intro 12): mesmo efeito no ramo `ir` → 112.
- Não depende da fração de `duration_ms*fps/1000` (cena 3 tem fração 0.25 e falhou).

### Outros pontos com o mesmo padrão `trim → setpts → fps`

- `studio/studio/transition.py:52-53` (`render-transition`): mesmo padrão; hoje lê mp4 com duração de container, mas deve ser blindado.
- `studio/studio/segments.py:75`: `fps` após `trim=start`, mas seguido de `{loop}` + `trim=duration` e do `tpad` do `graph.py:78` → coberto.
- `elements/video.py:25` e `elements/counter.py:66`: já usam `tpad clone + trim` → ok.
- `elements/image.py:17`, `elements/text_box.py:32`, `graph.py:72`, `segments.py:62`: `-t`/`d=` ok (overlay repete o último quadro; base tem tpad).
- Áudio (`audio.py`): por amostras (`atrim end_sample`, `apad whole_len`) → ok.

### Correção (studio)

- `fx/transitions.py` `apply_edges`:
  - tirar `fps` dos ramos já cortados por quadro (entrada já está em 1/fps) **ou** fechar cada ramo com contagem exata: `…,{norm},tpad=stop_mode=clone:stop=-1,trim=end_frame=<k>` com k = `i`, `n-i`, `nn`, `o`.
  - na saída do bloco (`[{out}b]`/`[{out}a]`): `tpad=stop_mode=clone:stop=-1,trim=end_frame={n}`.
- `graph.py` (rede de segurança, modo video): antes de `[vout]`, `tpad=stop_mode=clone:stop=-1,trim=end_frame={n}`; `-frames:v n` continua.
- `transition.py:52-53`: mesmo fechamento (`tpad clone` + `trim=end_frame={T}`) nos ramos `[a]`/`[b]`.
- Manter a checagem `frames != n` em `cli.py` (não afrouxar).

### Testes de regressão (studio)

- `studio/tests/test_render_scene.py`:
  - cena imagem 1024x572 + text_box, `duration_ms=1475`, `outro {fade,12}` → 44 quadros.
  - cena cor sólida + text_box, `duration_ms=3752`, `intro {fade,12}` → 113 quadros.
  - parametrizar `duration_ms` com frações 0.25/0.5/0.56/0.75 × {intro, outro, intro+outro} → `frames == scene_frames`.
- `studio/tests/test_units.py`: `apply_edges` emite `trim=end_frame=` final em cada ramo.
- `studio/tests/test_transition.py`: caso T=12 com cena de fração > 0.5 → saída `T` quadros.
- Fixtures via `studio/tests/gen_resolved.py` (marca `default`, assets de `storage/assets/`).

## 4. Tarefas por agente

- `studio-dev`: seção 3 (arquivos `studio/studio/fx/transitions.py`, `studio/studio/graph.py`, `studio/studio/transition.py`, testes acima).
  - Pronto: `uv run --project studio pytest` verde; os dois `resolved.json` do conteúdo renderizam 113 e 44.
- `api-dev`: nenhuma.
- `db-migration`: nenhuma.

## 5. Contrato

- Sem mudança de schema, endpoints ou JSON de vídeo.
- Invariante reforçada (S2): `render-scene` emite exatamente `round(duration_ms*fps/1000)` quadros para qualquer combinação de intro/outro/T.

## 6. Ordem

- Só `studio-dev` → `qa`.

## 7. Validação (qa)

- Testes do studio verdes.
- Re-rodar `render_video` das cenas 1 e 3 do conteúdo 01M8PAB5822RP6PWKCKDW3CQHY (marca `default`): `done`; `concat_video` e `mux` `done`.
- Vídeo final: `ffprobe` com streams `h264` + `aac`; duração ≈ 7.10 s.
- `volumedetect` por janela no final: fala das cenas 2 (3.90–5.50 s) e 3 (5.72–6.57 s) ~10 dB acima das janelas sem fala.
- Cena 3 final: últimos 400 ms sem fala, fade para preto (outro).
