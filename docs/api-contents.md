# API de conteúdos

Fluxo ponta a ponta funciona: `prepare` é real (gera TTS, IA, remote_asset, html/icon e grava o `resolved`); o render (`preview`, `render_*`, `concat_video`, `mux`) chama a CLI do `studio/` (`FAKE_STUDIO=1` = marcadores).
Pedido: `docs/content-request.md`. Schema do `resolved`: `api/app/contents/resolved.py`. Slugs de `remote_asset` são geridos em `/remote-assets` (sem auth): `docs/api-remote-assets.md`.

## Endpoints (Bearer token; marca vem do token)

| Método | Rota | Faz |
|---|---|---|
| `POST` | `/contents` | Valida (`ContentRequest`), checa assets, grava conteúdo + capítulos + cenas + jobs numa transação. 201 `{uid, status, scenes, jobs}`; 422 com `loc`. |
| `GET` | `/contents/{uid}` | Status derivado dos jobs: `steps` por etapa, `scenes[]`, chaves de saída. Outra marca -> 404. |
| `PUT` | `/contents/{uid}` | Substitui o pedido inteiro (mesmo body do `POST`). Replaneja só o que mudou (ver "Editar e refazer conteúdo"). 200 `ContentStatus`; 422 nada gravado. |
| `PATCH` | `/contents/{uid}` | Ajuste parcial: `{title?, output?, settings? (merge patch), force?}`. 200 `ContentStatus`; 422 nada gravado. |
| `POST` | `/contents/{uid}/redo` | Sem body. Refaz todas as cenas, emendas, conteúdo e thumb filho; o pedido não muda. 200 `ContentStatus`. |
| `PUT` | `/contents/{uid}/scenes/{position}` | Refaz cena. Body `{request: Scene\|null, force}`. Mesmo hash sem `force` -> `replanned: false`. Job `running` -> 409. |
| `POST` | `/contents/{uid}/approve` | Sem body. Só `preview_mode=approve`: grava `approved_at` nas cenas pendentes, libera `render_video`. 200 `ContentStatus`; 409 se não usa aprovação, nada a aprovar ou preview de alguma cena ainda não `done` (nada é aprovado). |
| `DELETE` | `/contents/{uid}` | Apaga conteúdo + thumb filho (banco por cascata, depois `contents/<uid>` e `_debug/<uid>`). 204; 404 (inexistente, outra marca, já apagado); 409 publicação `published` ("Publicação já publicada"), `scheduled`/`uploading`/enviada ("...cancele antes") ou thumb em publicação ativa de outro conteúdo; 502 publisher falhou ao cancelar Instagram não confirmado; 409 deadlock. Job `pending`/`running` não bloqueia. Ver "Excluir conteúdo". |
| `GET` | `/assets` | Lista chaves de asset. |
| `POST`/`GET`/`PATCH` | `/contents/{uid}/publications[...]`, `/contents/{uid}/release` | Publicações YouTube/Instagram: ver "Thumb e publicação" em `docs/content-request.md`. |
| `POST` | `/youtube/metrics/syncs` | Cria run de sincronização de métricas (`{account_id}` ou null = todas as contas ativas). 201 `SyncOut`; 422 conta inválida; 409 já há run `pending\|running` da marca. Worker processa (`worker/youtube_metrics.py`). |
| `GET` | `/youtube/metrics/syncs/{uid}` | Status do run (`total`, `processed`, `errors`, `error`). Outra marca -> 404. |
| `GET` | `/youtube/metrics/videos` | Publicações YouTube `published` da marca com métricas (`source` `api`/`imported`; importados têm `content_uid` null). Filtros `channel`, `format` (short/long), `published_from/to`; `order_by` (published_at ou métrica da whitelist, senão 422), `order`, `limit` (1..200), `offset`. NULL por último. `{items, total, limit, offset}`. |
| `GET` | `/youtube/metrics/videos/{pub_uid}` | Um vídeo + `breakdowns` (retention, traffic_sources, search_terms, countries, age_gender, devices, playback_locations, subscribed_status, sharing_services). 404 se não é da marca. |

- Importação de vídeos (métricas do YouTube): na 1ª volta de cada run, para cada conta ativa do escopo, lê os últimos 50 vídeos do canal (`channels.list mine` → uploads → `playlistItems`, uma página) e cria publicação `source='imported'`, `status='published'`, `content_id` NULL, para os `videoId` que não existem na conta (`UNIQUE account_id+external_id`). Vídeos já conhecidos não mudam. Idempotente. Código: `api/app/youtube_metrics/imports.py`.
- Publicações `imported` nunca são enviadas: o publisher (`worker/publications.py`) só reserva `source='api'`. Listagens de conteúdo não as incluem (não têm conteúdo).

## Jobs

- Vídeo: `prepare`×N, `preview`×N (se `preview` != `none`), `render_video`×N, `render_transition`×(N−1) (só com `transitions.duration` > 0), `render_audio`, `concat_video`, `mux` → 2N+3 (3N+3 com preview; +N−1 com mistura).
- Imagem: `prepare`×N, `render_image`×N.
- Dependências em `api/app/jobs/plan.py` (`DEPENDENCIES`, `ready_jobs`):
  - `preview`/`render_video`/`render_image` ← `prepare` da cena; `render_video` em `preview_mode=approve` ← também `preview` `done` + `approved_at`
  - `render_transition` (cena N) ← `render_video` de N e N+1 · `render_audio` ← todos `prepare` · `concat_video` ← todos `render_video` e `render_transition` · `mux` ← `concat_video` + `render_audio`
- Refazer cena: jobs novos; antigos `status=superseded`, `superseded_by=<novo>`. Status só conta jobs vigentes.

## Excluir conteúdo (DELETE)

Código: `api/app/contents/delete.py`; worker: `api/worker/loop.py` (`_apagado`).

- Ordem: lock (conteúdo, filho, jobs, publicações) -> regras -> Instagram não confirmado: `delete_post` no publisher -> `DELETE FROM app_contents` (cascata das FKs) -> COMMIT -> storage. Falha no storage após o COMMIT: log de erro, 204; `worker/cleanup.py` recolhe a pasta órfã.
- Publicações não enviadas (`waiting_content`, `awaiting_approval`, `queued`, `failed`, `canceled` sem envio) somem com o conteúdo. Thumb só sai sem publicação ativa de outro conteúdo.
- Job `running` não bloqueia: o worker descarta o job apagado (`_apagado`: check com `FOR UPDATE`, rollback) e remove `contents/<uid>` e `_debug/<uid>` que a execução tenha recriado. O loop não cai.
- Arquivos compartilhados (`storage/assets/**`), objetos R2 e `storage/tmp` não são apagados.

## Editar e refazer conteúdo (PUT, PATCH, redo)

Código: `api/app/contents/service.py` (`replace_content`, `edit_content`, `redo_content`), `settings.py` (`input_hash`, `merge_patch`), `api/app/jobs/plan.py` (`replan_scenes`, `replan_all`).

- Fingerprint por cena (`settings.input_hash`): sha256 da config efetiva (`effective`: marca -> conteúdo -> capítulo -> cena), do `output`, do tipo e da posição do capítulo. Mesmo fingerprint = saídas reaproveitadas.
- PUT: pareia cenas antigas e novas pelo fingerprint (multiconjunto, primeira ocorrência). Cena nova ou com fingerprint diferente é replanejada; as demais mantêm `resolved`/saídas, mesmo mudando de posição. Cena removida: jobs e linha apagados; o arquivo dela fica órfão em `storage/contents/{uid}/` até o cleanup do conteúdo.
- PATCH: `title` (só metadado); `output` substitui `settings.output` inteiro (muda o fingerprint de todas); `settings` é merge patch RFC 7396 (`null` remove a chave; lista e escalar substituem; `tts` com `provider` diferente substitui o bloco). `force: true` replaneja todas. Reescreve `app_contents.request` com o pedido resultante.
- Replanejamento: cena com `directory` (fundo ou elemento) depois da primeira replanejada também entra (o sorteio depende das anteriores).
- Mudança de `preview`: replaneja todas, mas mantém `prepare` e `resolved` (refaz preview/render/emendas).
- Emendas (`render_transition`) são refeitas quando o vizinho muda, a cena muda ou entra/sai; T muda -> todas.
- Remoção ou reordenação: refaz `render_audio`, `concat_video`, `mux` (`replanned: true`, `replanned_positions` só lista cenas com fingerprint novo).
- Thumb filho (`image` com `parent_uid`): se algo do pai é replanejado ou removido, todo o filho é replanejado.
- Redo: tudo replanejado (`replanned_positions` = todas); `approved_at` zerado em `preview=approve`.
- Antes de gravar: nenhum job `running` no conteúdo (e no thumb, se replanejado) -> 409 `Há jobs em execução neste conteúdo`. Publicação `published|scheduled|uploading` ou já enviada (`publications.state.maybe_sent`) e cena a replanejar/remover -> 409 `Publicação já enviada`.
- Validação do resultado final (PUT e PATCH): assets e slugs, `Settings`, `image_errors` (imagem), `voice_error` (vídeo), referências ao pai (thumb). 422 com `loc`; nada gravado.
- PUT: `type` e `parent_uid` não mudam (422); `thumbnail` e `publish` não são editáveis aqui (422).
- Renumeração de posições em duas fases (UNIQUE de `(content_id, position)`).
- Após o commit: `publication_remote.flush_stale` (envio não confirmado ao publisher é cancelado).
- Falha: retry automático até `MAX_RETRIES=2`, depois `failed`; dependentes ficam `pending`.

## Status

- Conteúdo: `queued` → `preparing` → `prepared` → `awaiting_approval` (só approve) → `rendering` → `rendered` | `failed`.
- Cena: `pending` → `preparing` → `prepared` → `previewed` | `awaiting_approval` → `rendering` → `rendered` | `failed`.
- Calculado em `api/app/contents/status.py`; o worker grava como cache nas colunas `status`.

## Worker

- `cd api && uv run python -m worker` (loop) ou `--once` (esvazia a fila e sai).
- Claim com `FOR UPDATE SKIP LOCKED`; executores em `api/worker/executors.py`: `prepare` real (chama `app/contents/prepare.py`), os demais chamam `worker/studio.py` (`run_studio`; códigos 2/3/5 falham sem retry, 1/4 usam o retry normal; `job.error = "studio <cmd> exit <code>: <msg>"`). Storage local em `app/core/storage.py`, pasta `settings.STORAGE_DIR` (`storage/contents/{uid}/...`).
- Falha simulada: env `FAKE_FAIL_JOB_TYPES=render_video`.

## Código

| Arquivo | Conteúdo |
|---|---|
| `api/app/contents/schemas.py` | `ContentRequest`, `Settings`, `Scene`, `VisualElement*`, `*Placement` |
| `api/app/contents/settings.py` | `deep_merge`, `brand_settings`, `effective` (merge com defaults) |
| `api/app/contents/defaults.py` | defaults do sistema, `safe_area` por ratio, resolução por qualidade |
| `api/app/contents/prepare.py` | prepare real: merge → geradores → `resolved` validado |
| `api/app/contents/resolved.py` | schemas estritos `ResolvedVideoScene`/`ResolvedImageScene` |
| `api/app/generators/narration_fx.py` | pós-processamento da narração: remoção de silêncio (ffmpeg `silencedetect`) + `voice_fx` (pitch/compressor) + `remap_words` |
| `api/app/generators/` | TTS, timestamps (Whisper), IA de imagem e vídeo, remote_asset, html/icon/animated, dedupe |
| `api/app/core/storage.py` | storage local (escrita atômica) |
| `api/app/contents/service.py` / `router.py` | POST/GET/PUT/PATCH/redo, approve, refazer cena |
| `api/app/contents/status.py` | status derivado |
| `api/app/jobs/plan.py` | `build_plan`, `replan_scene`, dependências, retry |
| `api/worker/` | `__main__`, `loop`, `executors` |
| `api/tests/` | 187 testes; fixtures em `tests/fixtures/requests/` |

## Pós-processamento da narração (`narration_fx`)

- `settings.narration_fx = {silence_removal, voice_fx}`; herança marca → request → capítulo → cena; `null` desliga; proibido em `type=image` (422). Fica fora de `tts` porque `_merge_tts` descarta o herdado ao trocar de provider.
- `silence_removal`: `preset` `tight` {-45 dB, 600 ms, keep 80} · `normal` {-50, 900, 110} · `relaxed` {-55, 1500, 140}; `threshold_db`/`min_silence_ms`/`keep_ms` sobrescrevem (`defaults.SILENCE_PRESETS`).
- `voice_fx`: `pitch_shift` (fator; asetrate+atempo, preserva duração; 1.0 = desligado) e `compressor` (número = ratio, ou objeto; `defaults.COMPRESSOR_DEFAULTS`).
- `voice_fx.layers`: lista de camadas `{pitch_shift` (0.5..2.0, default 1.0), `gain` (>0..2.0, obrigatório)}`; máximo 4 (`defaults.VOICE_LAYERS_MAX`); `null`/`[]` = desligado; gain 0 descartado. Cópias da narração já cortada, sem nova chamada TTS e sem mudar tempos das palavras. `pitch_shift` principal só na voz principal. Filtro: `filter_complex` (`apad` em cada perna, `amix normalize=0 duration=longest`, `atrim` na duração da entrada, compressor depois). Sem limitador: soma acima de 1.0 satura no s16 se não houver compressor (documentado, não tratado). Postprocess devolve `layers`. Herança: lista substitui inteira; `layers: null` na cena remove a herança.
- Ordem em `tts.narrate`: sintetiza → `narration.raw.<ext>` → silêncio → voice_fx (+ camadas) → `narration.wav` → timestamps. edge/polly: palavras remapeadas por `remap_words` (sempre limitadas à duração final); google/kokoro/local_file: Whisper no áudio final. Google Chirp3-HD: o texto enviado ao Google é normalizado (caixa alta → minúscula, exceto `keep_caps`; ver `docs/content-request.md`), mas a legenda e os timestamps usam o texto original.
- Sem fx ativo: `narration.<ext>`, sem raw/wav; `narration_fx` nunca vai para o `resolved`. `local_file`: original do usuário nunca é sobrescrito (`raw_audio_key` = o próprio arquivo).
- `scene.duration_ms` = áudio final (+ quadros de intro/outro nas pontas). Studio sem mudança.

## Decisões tomadas

- `output.quality`: `low|medium|high`; `output` opcional (padrão `9:16`/`high`).
- Defaults da marca não passam pela checagem de existência de assets.
- `loc` do 422 de asset inexistente sem prefixo `body`; erros de schema do FastAPI trazem `body`.

## Motion por keyframes e counter (resolved v4; v5 acrescenta câmera, `text_reveal`, `highlight`)

Código: `app/contents/motion.py` (validação + resolução), `motion_presets.py` (presets de ação em tabela), `counter.py`, catálogos em `catalogs.py` (`EASINGS`, `SCENE_MOTION_TYPES`, `MOTION_PROPS`).

- `motion` (cena e elemento): preset `{type, intensity}` (6 de cena) ou ações `{default_ease, default_duration, on_missing, visible, stagger_group|stagger, actions[]}`; atalho `motion: [ação, ...]`. Misturar `type` com `actions` -> 422.
- Ação: `name, at, until, duration, ease, preset, tracks, hold, loop, sfx`. Track: 5 formas (`[de,para]`, `[v0..vn]`, `[[t,v]]`, `[[t,v,ease]]`, valor único). Tempo do keyframe: `0..1`/`"40%"` = fração da ação, `"0.2s"`/número > 1 = segundos. Valores: número ou `"Npx"|"N%"|"Nvw"|"Nvh"` (px/vw/vh só em x/y).
- Âncoras (`at`/`until`/`visible`): segundos ou `{word, nth, word_index, phrase, sentence (1-based), after|at_end_of, offset, align: start|center|end}`. `on_missing`: `strict` (falha o prepare), `proportional` (default; espalha as âncoras não achadas ao longo da cena), `start` (t=0+offset), `skip` (descarta a ação e o sfx). `until`/`visible` não achados: usa duração/limites padrão.
- Resolução: ease = key > ação > preset > `default_ease`; duração = ação > `until` > `default_duration` explícito > preset > 0.5 (`ken_burns_*` = até o fim da cena); ações na mesma prop: a que começa depois (empate: a declarada depois) vence só entre o seu 1º e último keyframe, e encerra o `loop` anterior no seu início; `hold:false` = keyframe de retorno à base +1 ms; `loop` = `{period, from, to}` por track (um sfx só); clamp em `[0, D]`; máx. 24 keys/track; `blur` só constante.
- Fundo da cena: só `zoom,x,y,rotation`, sem `visible`. `scene.motion.stagger` (s) = passo do `stagger_group` dos elementos (elemento k do grupo recebe `k*stagger`, somado às ações).
- `sfx` da ação (`AssetKey` arquivo/pasta | `{source, volume, offset}` | `false`) e `sfx` do counter (`{source, on: start|each, volume}`; `volume` omitido = `audio.sfx_volume` ou 1.0) viram `scene.sfx` com `anchor: "motion"`/`"counter"`, depois do `sfx` do pedido (ordenados por `start_ms`). Pasta: `pick.pick_file(seed="{uid}|s{pos}|e{idx}|a{n}|sfx")`; fundo usa `bg` no lugar de `e{idx}`.
- `counter`: `from`, `to`, `count_start` (âncora; default `visible.from`, `start`, 0), `duration`, `ease|easing`, `steps` (default `min(60, round(duration*30))`), `format {prefix,suffix,decimals,decimal,thousands}` (pt-BR por default); `visible`/`actions` na raiz = movidos para `motion`. Resolved: `{type:"counter", values:[{t,text}], font, font_size, color, background_color, padding, radius, ...}`; textos repetidos em sequência são fundidos. Proibido em `type=image`.
- Resolved `version: 5` (a API grava só v5; v3/v4 ainda renderizam no studio; refazer: `force: true` na cena). `RMotion` = `{type,intensity}` | `{tracks:{prop:{keys:[{t,v,ease}],loop?}}, visible?}`.

## Preview de 3 quadros

Só cenas de vídeo.

- Job `preview`: 3 `frame --scale 0.5 --t-ms N` (15%, 50%, 85% da cena, fora de intro/outro/emenda; `executors.preview_times`, fps em `catalogs.STUDIO_FPS`). Cena curta demais: os 3 no meio.
- Chaves: `contents/{uid}/scenes/{NN}/preview-start.png`, `preview.png` (meio = `preview_key`), `preview-end.png`. `preview_ms` = soma.
- `ContentStatus.scenes[].preview_keys`. Refazer a cena zera ambos.

## Limites de texto

Campos em `docs/content-request.md`.

- `max_lines`, `min_font_size`, `max_height` vão ao `resolved` só quando informados (sem default).
- `text_overflow` (studio, código 2): job falha sem retry; `scene.error` = `studio <cmd> exit 2: text_overflow: <msg>`.
- `studio layout` não é exposto na API.

## `progress_bar` (resolved v5)

Sem migration; versão do resolved continua 5.

- Só vídeo (`type=image` -> 422). No pedido, `start` é o início do enchimento (segundos ou âncora), não a entrada do elemento: no resolved vai em `start_t` e o `start` do elemento fica 0 (visibilidade: `motion.visible`).
- `start_t` = `start` (`+` stagger do grupo) senão `motion.visible.from`, 0; clamp em `[0, D]`. Âncora não achada segue o `motion.on_missing` do elemento (default `proportional`; `strict` falha o prepare, não o POST).
- Defaults (prepare, `defaults.PROGRESS_BAR`/`PROGRESS_PERCENT`): `from 0, to 1, duration 2.2, ease in_out_cubic, height 18, color #0E0D0F, track_color #E6E6E8` (`null` = sem trilho). `radius` null = `height/2` (pode ser fracionário), limitado a `height/2`.
- `percent: true` -> objeto `{font {key}, font_size round(1.6*height), color = color, position right, gap 12}`, sobrescrito por `percent_style`; senão `percent: null` (`percent_style` é ignorado). Fonte default = a da legenda.
- `placement.height` é descartado no POST.

## Transições de câmera, `text_reveal`, `highlight` (resolved v5)

Sem migration (tudo no JSON).

- `transitions.type` (cena/capítulo/conteúdo) aceita os 13 xfade + `whip_up|down|left|right`, `zoom_in_through`, `zoom_out`, `diagonal` (`TRANSITION_TYPES`, 20). `intro/outro.type` só os 13 xfade (`TRANSITION_EDGE_TYPES`; câmera -> 422). Ambos espelham `CATALOG`/`EDGE_CATALOG` de `studio/studio/fx/transitions.py` (teste por `ast`).
- `transitions.flash_frames` (int 0..2, default 0 em `defaults.TRANSITIONS`): só no nível do conteúdo (422 em capítulo/cena). O resolved leva `settings.transitions.flash_frames` só quando > 0; `render_transition` copia da cena A para o manifest (`flash_frames`, sempre presente).
- Motion: props `reveal_x`/`reveal_y` (fração da caixa do elemento, número 0..1.2 sem unidade; `>= 1` mostra tudo; base 1). Proibidas no fundo. Presets `highlight_wipe` (15 keys, 14/30 s, `linear`, pico 1.04) e `scan_down` (`reveal_y` 0->1, `out_cubic`, 0.3 s).
- `text_reveal`: defaults por `unit` completados no prepare; `reveal_t` = `reveal_start` (âncora/segundos; `+` stagger do grupo) senão `motion.visible.from`, `start`, 0; clamp em `[0, D]`. `on_missing` vem do `motion` do elemento (como o `count_start`; `strict` falha o prepare). `shadow` parcial é completada; `null`/ausente = sem sombra.
- `highlight`: defaults `padding 8, rotation 0, softness 1, radius 0, opacity 1`. Em `type=image` é estático (sem tempo/motion). Opcionais `text`, `font` (chave no storage), `font_size`: com `text`, o studio mede a caixa pelo texto (largura + 2·padding; `placement.width` ignorado). Se `text` vier sem `font`/`font_size`, o prepare preenche com a fonte/tamanho da legenda da marca (mesmo default do `text_reveal`); sem `text`, nada muda e as chaves não vão ao resolved. No resolved, `text` exige `font` e `font_size`.

## Itálico

- `subtitle.italic` (bool, default `false`) e `italic` opcional em `text_box`, `text_reveal`, `highlight` (só com `text`) e `counter`.
- Elemento sem `italic` (ou `null`) herda `subtitle.italic`; `false` explícito vale. Resolved: `subtitle.italic` e `italic` dos elementos de texto são sempre bool.
- Sem migration. Campo desconhecido em outros tipos continua 422.

## Tema da marca (`/brand/theme`)

Código em `app/brands/`.

- `GET /brand/theme` -> `{"theme": ... | null}`; `PUT /brand/theme` (corpo `BrandTheme`) grava sem `id`, com os tokens sem resolver.
- `theme.py`: `BrandTheme` (forma e contraste) + `check_theme` (fontes e logos no storage; extras com tokens resolvidos e validados como elemento do pedido). Contraste e tokens ficam ali até existir `templates/apply.py`.
- Papéis opcionais: `colors.alert`, `colors.warn` (contraste validado contra `bg` e `surface`) e `fonts.mono`. Ausentes, os tokens caem em `accent` e na fonte `body`.
- Extras: `placement.anchor[1]` obrigatório, em px (0..120); `max_height`, se houver, em px. `subtitle.max_words` 1..12.
