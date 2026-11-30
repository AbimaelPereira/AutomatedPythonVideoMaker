> **Substituído por `2026-11-28-transitions.md`.**

# Emendas com mistura entre cenas (junctions)

## 1. Objetivo
- Mistura (`xfade`) entre cenas vizinhas sem reencodar o vídeo inteiro: cena inteira renderizada como hoje, job `render_junction` reencoda só a emenda, `concat -c copy` monta miolo + emenda + miolo.
- Extra: `subtitle.shadow: {}` passa a virar a sombra default.

## 2. Decisões
- **Duração única por conteúdo**: `junction.duration` só no nível do conteúdo (brand.defaults ou `request.settings`); chapter/cena só mudam `junction.type`. Motivo: keyframes de cada cena ficam independentes dos vizinhos (redo de N não obriga re-render de N±1).
- `T = round(duration * fps)` frames (fps 30). `duration = 0` = recurso desligado (default).
- **Quem declara**: `junction.type` efetivo da cena N (merge normal) governa a emenda N -> N+1. Última cena: ignorado.
- `type: "none"` = corte seco naquele par (overlap 0 nesse par). Overlap é por par: `0` ou `T`.
- Catálogo xfade: `fade`, `fadeblack`, `fadewhite`, `dissolve`, `wipeleft`, `wiperight`, `slideleft`, `slideright`, `slideup`, `slidedown`, `circleopen`, `smoothleft` (nomes = nomes do `xfade` do ffmpeg 4.4).
- **Keyframes**: com `T > 0`, toda cena força keyframe em `0`, `T` e `N - T` (sempre, mesmo se o par for `none`). Restrição: `N >= 2T + 1`, senão erro 2 (`invalid_input`) no render-scene/prepare.
- **Coexistência com `transitions`**: lado com emenda ativa (par != `none`) desliga a transição de cor daquele lado. Resolved ganha `transitions.in` / `transitions.out` (bool); a API calcula; o studio aplica só os lados `true`.
- **Narração na sobreposição**: narração de N toca até o início da N+1 (slot = `N - T_par`, truncada como hoje); narração de N+1 começa no início da sua cena (início da sobreposição), sem deslocar legenda/palavras. Para não cortar fala: quando a duração da cena vem da narração (sem `duration` explícita), o prepare soma `T_par/fps` à `duration_ms` da cena N. Duração explícita não é alterada (studio só avisa no stderr, já existe).
- **Música/ducking/SFX**: usam os slots novos (start da N+1 = start N + N − T_par). SFX `at.transition: "out"` ancora em `duration_ms - T_par` quando a emenda está ativa (senão regra atual).
- **Emenda** reencoda a partir dos `output.mp4` das cenas (perda de geração só em T frames), com `encode_args(quality)` idêntico e `-force_key_frames expr:eq(n,0)`.
- **Sem migration**: `app_jobs.type` é `varchar(30)` (`V202611271300__create_app_jobs.sql`); saída da emenda em chave determinística, sem coluna nova.
- Conteúdo `type=image`: `junction` proibido (422), como `transitions`.

## 3. Contrato

### 3.1 Pedido (`api/app/contents/schemas.py`, `docs/contracts/content-request.md`)
```json
"settings": { "junction": { "type": "dissolve", "duration": 0.5 } }   // conteúdo
"chapters[].settings.junction": { "type": "wipeleft" }                 // só type
"scenes[].junction": { "type": "none" }                                 // só type
```
- `Junction(Strict)`: `type: str | None`, `duration: float | None (ge=0, le=2)`. `duration` em chapter/cena -> 422.
- Default (`api/app/contents/defaults.py`): `JUNCTION = {"type": "fade", "duration": 0}`. `SETTINGS_KEYS` ganha `"junction"`.

### 3.2 Resolved da cena (`api/app/contents/resolved.py` e `studio/studio/schema.py`)
```json
"settings": {
  "transitions": { "enabled": true, "type": "fade", "duration": 0.5, "in": false, "out": true },
  "junction": { "type": "dissolve", "frames": 15, "in_frames": 15, "out_frames": 0 }
}
```
- `junction.type` = emenda de saída (N -> N+1); `frames` = T do conteúdo; `in_frames`/`out_frames` = overlap efetivo de cada lado (0 ou T).
- `transitions.in = not in_frames`, `transitions.out = not out_frames` (default `true`; resolved antigo sem os campos continua válido).
- `junction` opcional no schema (ausente = T 0). Studio valida `type` contra o catálogo só se `out_frames > 0` (fora -> 5).

### 3.3 `timeline.json` (render-audio, `studio/studio/timeline.py`)
```json
{ "version": 1, "fps": 30, "overlap_frames": 0,
  "junctions": [ { "after_position": 1, "frames": 15 }, { "after_position": 2, "frames": 0 } ],
  "scenes": [ ... ] }
```
- `junctions` opcional; com ele, `overlap_frames` deve ser 0 (senão 2). Par ausente = 0.
- `build_slots`: overlap por par. `start(N+1) = start(N) + N_N − ov_N`; `slot_frames(N) = N_N − ov_N`.
- Total = Σ N_i − Σ ov.

### 3.4 `junction.json` (novo) e `studio render-junction`
```json
{ "version": 1, "type": "dissolve", "frames": 15, "quality": "medium",
  "a": { "position": 1, "key": "contents/<uid>/scenes/01/output.mp4" },
  "b": { "position": 2, "key": "contents/<uid>/scenes/02/output.mp4" } }
```
- CLI: `studio render-junction --input j.json --storage-root <dir> --out x.mp4`.
- Grafo: `[a] trim=start_frame=N_a−T, setpts` + `[b] trim=end_frame=T, setpts` -> `xfade=transition=<type>:duration=T/fps:offset=0`.
- Saída: exatamente T frames, mesma assinatura de `_video_signature` das cenas (senão 4). stdout: `{"out", "probe", "elapsed_ms"}`.
- Erros: arquivo ausente 3; `N_a < 2T+1` ou `N_b < 2T+1` 2; tipo fora do catálogo 5.

### 3.5 `render-scene`
- Novo `--junction-frames T` (default 0): `-force_key_frames expr:eq(n,0)+eq(n,T)+eq(n,N−T)`.
- `--overlap-frames` removido (nunca foi suportado > 0).
- Transições aplicam por lado conforme `transitions.in/out` (`studio/studio/fx/transitions.py`).

### 3.6 `concat.json` v2 (`studio/studio/concat.py`)
```json
{ "version": 2,
  "scenes": [ { "position": 1, "key": ".../01/output.mp4", "head_frames": 0, "tail_frames": 15 }, ... ],
  "junctions": [ { "after_position": 1, "key": "contents/<uid>/junctions/01-02.mp4", "frames": 15 } ] }
```
- Lista do demuxer: por cena `file` + `inpoint head/fps` + `outpoint (N−tail)/fps`; emenda entre as cenas.
- Valida: `head`/`tail` de cada cena batem com `frames` das emendas vizinhas; frames finais = Σ(N − head − tail) + Σ T (senão 4).
- `version: 1` continua aceito (sem emendas). `overlap_frames` sai.
- Implementação: head/tail que não batem com as emendas, ou cena sem keyframe em `head`/`N−tail` (render sem `--junction-frames`), dão erro 2. O `outpoint` escrito é o dts do keyframe (B-frames adiantam o dts ~2 quadros) e cada cena cortada leva `duration` explícito, para a emenda seguinte entrar sem pts duplicados.

### 3.7 Jobs (`api/app/jobs/plan.py`, `api/worker/executors.py`)
- Tipo novo `render_junction`, `scene_id` = cena da esquerda (N). Criado para todo par (N, N+1) quando T > 0 (independe de `type`).
- `SCENE_TYPES` ganha `render_junction`.
- `DEPENDENCIES["render_junction"] = "render_video das cenas N e N+1"`.
- `concat_video`: todos os `render_video` e todos os `render_junction`.
- Ordem no `build_plan`: prepare, preview, render_video, render_junction, render_audio, concat_video, mux.
- `replan_scene(N)`: cena N (prepare/preview/render_video), `render_junction` de N−1 e de N, e CONTENT_TYPES.
- Executor `render_junction`: lê resolved de N e N+1; `out_frames == 0` -> done sem arquivo; senão escreve `contents/<uid>/junctions/<NN>-<NN+1>.json` e chama `render-junction` para `.../<NN>-<NN+1>.mp4`. `ENGINE_FAKE`: arquivo falso, como os demais.
- Executor `render_video`: passa `--junction-frames T`.
- Executor `render_audio`: monta `junctions` a partir de `out_frames` de cada cena.
- Executor `concat_video`: monta concat v2.

### 3.8 Sombra (`api/app/contents/prepare.py:70`)
- Bug: `_resolve_shadow` usa `not shadow`, então `{}` vira sem sombra.
- Regra: `None` -> sem sombra; dict (inclusive `{}`) -> `{**SUBTITLE_SHADOW, **shadow}`. Conferir que `deep_merge` preserva `{}` sobre `null` da marca.

## 4. Tarefas

### db-migration
- Nenhuma.

### api-dev
- A1 (sombra): `api/app/contents/prepare.py`, `api/app/contents/settings.py` se o merge descartar `{}`. Pronto: teste com `subtitle.shadow: {}` -> resolved com `SUBTITLE_SHADOW` completo; `null`/omitido -> sem sombra.
- A2 (junction no pedido/resolved): `schemas.py`, `defaults.py`, `settings.py` (`SETTINGS_KEYS`), `resolved.py`, `prepare.py` (in/out_frames, `transitions.in/out`, +T na duração derivada da narração, âncora SFX out), `docs/contracts/content-request.md`. Pronto: testes de merge (type por cena, duration em cena -> 422, image -> 422) e resolved conforme 3.2.
- A3 (jobs): `api/app/jobs/plan.py`, `api/worker/executors.py`. Pronto: testes de plano (3 cenas -> 2 `render_junction`), `is_ready`, `replan_scene` (cena do meio substitui 2 emendas; cena 1 substitui 1), executores com `ENGINE_FAKE`.

### studio-dev
- S1: `schema.py` (`RTransitions.in/out`, `RJunction`), `fx/transitions.py` (lado a lado), `cli.py` (`--junction-frames`, remover `--overlap-frames`). Pronto: keyframes em 0, T, N−T (ffprobe); golden de transição só-saída.
- S2: novo `studio/studio/junction.py` + catálogo em `fx/` + comando `render-junction`. Pronto: T frames, assinatura igual à das cenas, teste por tipo do catálogo.
- S3: `timeline.py`/`audio.py` com `junctions`. Pronto: starts/slots por par; música e ducking alinhados.
- S4: `concat.py` v2. Pronto: frames = Σ(N−head−tail)+ΣT; v1 ainda passa.
- S5: e2e 3 cenas, 2 emendas (uma `dissolve`, uma `wipeleft`), marca `default`. Pronto: duração = Σ N − 2T (exato em frames); `mux` passa (áudio ±1 frame); a narração da cena 2 começa no frame `N_1 − T` (±1 frame, medido por onset do áudio).
- Atualizar `studio/CLAUDE.md`.

## 5. Ordem
- Paralelo: A1, A2, S1-S4 (contrato fixo).
- A3 depois de A2 (usa os campos do resolved) e precisa de S2/S4 para rodar sem `ENGINE_FAKE`.
- S5 depois de S1-S4.

## 6. QA
- `cd api && uv run pytest`; `cd studio && uv run pytest`.
- Manual (marca `default`): conteúdo com 3 cenas, `settings.junction {type: dissolve, duration: 0.5}`, cena 2 `junction.type: wipeleft`, `transitions.enabled: true`. Conferir:
  - jobs: 2 `render_junction`, todos `done`; arquivos em `contents/<uid>/junctions/`.
  - final: frames = Σ N − 30 (ffprobe); áudio e vídeo com diferença ≤ 1 frame.
  - a transição de cor aparece só no início da cena 1 e no fim da cena 3.
  - refazer cena 2 -> substitui prepare/render_video da 2, as 2 emendas, render_audio, concat, mux; cenas 1 e 3 não re-renderizam.
  - `subtitle.shadow: {}` -> sombra default no resolved.
