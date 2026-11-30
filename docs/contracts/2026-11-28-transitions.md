# Transições unificadas (substitui `2026-11-27-studio-junctions.md`)

## 1. Objetivo
- Um recurso só: `transitions` = mistura `xfade` entre cenas (antiga `junction`) + `intro`/`outro` contra cor no início da 1ª cena e no fim da última.
- Remove a transição de cor por cena antiga (`fx/transitions.py` fade/zoom/slide/blur, `Transitions.enabled`, `TRANSITIONS`).

## 2. Decisões
- Nome único `transitions` em pedido, defaults, resolved, timeline, concat, job (`render_transition`), CLI (`render-transition`, `--transition-frames`), módulos (`studio/studio/transition.py`, `studio/studio/fx/transitions.py`).
- `duration` (0..2 s) e `intro`/`outro` só no nível do conteúdo (brand.defaults ou `request.settings`); capítulo/cena só mudam `type` (senão 422).
- `type` efetivo da cena N governa N -> N+1; `none` = corte seco; última cena: ignorado.
- `T = round(duration * 30)`; `duration 0` = mistura desligada (default). Keyframes 0, T, N−T como hoje (T > 0); `N >= 2T+1` senão erro.
- `intro`/`outro`: `xfade` de cor sólida (`color`, default `black`) para a cena (intro, primeiros I quadros da cena 1) e da cena para cor (outro, últimos O quadros da última). Feito dentro do `render-scene` da cena; não altera N nem keyframes. Cena com intro+saída: `N >= I + T + 1`; cena com entrada+outro: `N >= T + O + 1` (senão 2 / ValueError no prepare). Cena única: `N >= I + O + 1`.
- Sem `in_frames` no resolved: o lado de entrada de N é derivado da `out_frames` de N−1 pelo executor (concat/timeline). Assim o resolved de N depende só do próprio `type` -> resolve pendência 2 (redo que muda `type` não deixa vizinho velho). `replan_scene` já recria `render_transition` de N−1 e N; manter.
- Catálogo (nomes `xfade` do ffmpeg 4.4): `fade`, `fadeblack`, `fadewhite`, `dissolve`, `wipeleft`, `wiperight`, `slideleft`, `slideright`, `slideup`, `slidedown`, `circleopen`, `smoothleft`, **`hblur`** (novo; substitui `blur`).
- **`zoomin` fora**: não existe no ffmpeg 4.4 local (`ffmpeg -h filter=xfade`). Entraria com ffmpeg >= 5.
- `type` aceita catálogo + `none`; `intro.type`/`outro.type` só catálogo (desligar = `duration 0`).
- Catálogo na API: tupla espelhada `TRANSITION_TYPES` em `api/app/contents/catalogs.py` (novo); teste da API lê `studio/studio/fx/transitions.py` por `ast` (sem importar o studio) e compara com `CATALOG`.
- Formato antigo -> 422: `enabled` (extra=forbid já dá), chave `junction` em qualquer nível (extra=forbid em `Settings`/cena).
- SFX `at.transition`: `in` -> 0 (ou fim do intro na cena 1: ancora em 0 mesmo); `out` -> `duration_ms − out_frames` (emenda ativa) ou `duration_ms − O` (outro na última) ou `duration_ms`.
- Narração: regra atual (+T na duração derivada da fala quando `out_frames > 0`); +O na última cena se outro ligado (fala não some no fade).
- Resolved `version` 2 -> 3 (schema mudou; resolved antigo exige novo prepare).
- Conteúdo `type=image`: `transitions` proibido (422), como hoje.

## 3. Contrato

### 3.1 Pedido (`api/app/contents/schemas.py`)
```json
"settings": { "transitions": { "type": "dissolve", "duration": 0.5,
  "intro": { "type": "fade", "duration": 0.6, "color": "black" },
  "outro": { "type": "fadewhite", "duration": 1.0, "color": "white" } } }
"chapters[].settings.transitions": { "type": "wipeleft" }
"scenes[].transitions": { "type": "none" }
```
- `TransitionEdge(Strict)`: `type: str | None`, `duration: float | None (ge=0, le=2)`, `color: str | None` (nome ffmpeg ou `#RRGGBB`).
- `Transitions(Strict)`: `type: str | None`, `duration: float | None (ge=0, le=2)`, `intro: TransitionEdge | None`, `outro: TransitionEdge | None`.
- 422: `duration`/`intro`/`outro` em capítulo/cena; `type` fora de `TRANSITION_TYPES ∪ {"none"}`; `intro/outro.type` fora de `TRANSITION_TYPES`; `enabled`; `junction`.
- Defaults (`api/app/contents/defaults.py`): remove `TRANSITIONS` antigo e `JUNCTION`;
  `TRANSITIONS = {"type": "fade", "duration": 0, "intro": {"type": "fade", "duration": 0, "color": "black"}, "outro": {"type": "fade", "duration": 0, "color": "black"}}`; `TRANSITION_FPS = 30`. `SETTINGS_KEYS` sem `"junction"`.

### 3.2 Resolved da cena (`api/app/contents/resolved.py`, `studio/studio/schema.py`)
```json
"settings": { "transitions": { "type": "dissolve", "frames": 15, "out_frames": 15,
  "intro": { "type": "fade", "frames": 18, "color": "black" },
  "outro": null } }
```
- Sempre presente em vídeo. `frames` = T do conteúdo; `out_frames` 0 ou T.
- `intro` só na 1ª cena com I > 0; `outro` só na última com O > 0; senão `null`/ausente.
- Studio valida `type` só se `out_frames > 0`; `intro/outro.type` se presentes (fora -> 5).

### 3.3 `timeline.json` (`studio/studio/timeline.py`)
- `junctions` -> `transitions: [{after_position, frames}]`. Resto igual (exclusivo com `overlap_frames` > 0).

### 3.4 `transition.json` e `studio render-transition` (`studio/studio/transition.py`)
```json
{ "version": 1, "type": "dissolve", "frames": 15, "quality": "medium",
  "a": { "position": 1, "key": "contents/<uid>/scenes/01/output.mp4" },
  "b": { "position": 2, "key": "contents/<uid>/scenes/02/output.mp4" } }
```
- Igual à `render-junction` atual (T quadros, mesma assinatura, erros 2/3/5). Arquivos em `contents/<uid>/transitions/<NN>-<NN+1>.{json,mp4}`.

### 3.5 `render-scene`
- `--junction-frames` -> `--transition-frames T`.
- `graph.py`: passo final = `fx/transitions.apply_edges` (intro/outro) — `color=c=<color>:s=WxH:r=fps` de I (O) quadros + `xfade=transition=<type>:duration=I/fps:offset=0` sobre os primeiros I (últimos O) quadros; total N inalterado. `frame` ignora (como hoje).
- Some: `RTransitions.enabled/in/out`, catálogo antigo, `RJunction`.

### 3.6 `concat.json` v2 (`studio/studio/concat.py`)
- `junctions` -> `transitions: [{after_position, key, frames}]`. Executor: `head_frames(N) = out_frames(N−1)`, `tail_frames(N) = out_frames(N)`.

### 3.7 Jobs (`api/app/jobs/plan.py`, `api/worker/executors.py`)
- `render_junction` -> `render_transition` (VIDEO_STEPS, SCENE_TYPES, DEPENDENCIES, is_ready, replan_scene, EXECUTORS). Resto do plano igual.
- `GET /contents/{uid}` passa a listar step `render_transition`.

### 3.8 Migration `database/migrations/V202611281200__unify_transitions.sql`
`app_jobs.type` é varchar(30): só dados. Estado atual (MCP): brand `default` com `transitions {type fade, enabled true, duration 0.4}`, sem `junction`; 7 conteúdos (4 com `request.settings.transitions`, `junction` em request/settings); 28 cenas com `request.junction`; 47 resolved com `settings.transitions`/`junction`; 32 jobs `render_junction`.
```sql
-- marca: transição antiga vira intro/outro; mistura desligada
UPDATE app_brands SET defaults = JSON_SET(JSON_REMOVE(defaults, '$.transitions'), '$.transitions',
  JSON_OBJECT('type','fade','duration',0,
    'intro', JSON_OBJECT('type','fade','duration', IF(JSON_EXTRACT(defaults,'$.transitions.enabled')=true, JSON_EXTRACT(defaults,'$.transitions.duration'), 0),'color','black'),
    'outro', JSON_OBJECT('type','fade','duration', IF(JSON_EXTRACT(defaults,'$.transitions.enabled')=true, JSON_EXTRACT(defaults,'$.transitions.duration'), 0),'color','black')))
WHERE JSON_CONTAINS_PATH(defaults,'one','$.transitions');
UPDATE app_brands SET defaults = JSON_REMOVE(defaults,'$.junction') WHERE JSON_CONTAINS_PATH(defaults,'one','$.junction');

-- conteúdos: remove transitions antigo; junction -> transitions
UPDATE app_contents SET request = JSON_REMOVE(request,'$.settings.transitions') WHERE JSON_CONTAINS_PATH(request,'one','$.settings.transitions');
UPDATE app_contents SET request = JSON_REMOVE(JSON_SET(request,'$.settings.transitions',JSON_EXTRACT(request,'$.settings.junction')),'$.settings.junction') WHERE JSON_CONTAINS_PATH(request,'one','$.settings.junction');
UPDATE app_contents SET settings = JSON_REMOVE(settings,'$.transitions') WHERE JSON_CONTAINS_PATH(settings,'one','$.transitions');
UPDATE app_contents SET settings = JSON_REMOVE(JSON_SET(settings,'$.transitions',JSON_EXTRACT(settings,'$.junction')),'$.junction') WHERE JSON_CONTAINS_PATH(settings,'one','$.junction');
-- idem para request.chapters[].settings se existir (hoje 0 capítulos) e app_content_chapters.settings

-- cenas: request.junction -> request.transitions; resolved antigo (v2) mantido (exige novo prepare)
UPDATE app_content_scenes SET request = JSON_REMOVE(JSON_SET(request,'$.transitions',JSON_EXTRACT(request,'$.junction')),'$.junction') WHERE JSON_CONTAINS_PATH(request,'one','$.junction');

UPDATE app_jobs SET type = 'render_transition' WHERE type = 'render_junction';
```
- Se `request.scenes[]` também estiver gravado dentro de `app_contents.request`, db-migration confere pelo MCP e aplica o mesmo rename por cena (JSON_TABLE ou script por id).
- Atualizar `COMMENT` de `app_jobs.type` se citar `render_junction` (`V202611271600__comment_tables_and_columns.sql`).

## 4. Tarefas

### db-migration
- D1: `V202611281200__unify_transitions.sql` conforme 3.8. Pronto: `./flyway.sh migrate` + `validate` + `bash test-from-zero.sh`; MCP: 0 linhas com `junction`/`enabled` em brands/contents/chapters/scenes.request; 0 jobs `render_junction`.

### api-dev
- A1 pedido: `schemas.py` (Transitions/TransitionEdge, remove Junction e `junction_duration_errors` -> `transitions_scope_errors`), `catalogs.py` novo, `defaults.py`, `settings.py`. Pronto: 422 para `enabled`, `junction`, type fora do catálogo, duration/intro/outro em cena/capítulo, image; teste `ast` catálogo API == studio.
- A2 prepare/resolved: `prepare.py` (`transition_frames`, `transition_out` sem in_frames, intro/outro na 1ª/última, +O na narração, SFX), `resolved.py` (v3, `RTransitions` novo), `_drop_null_v2_keys`. Pronto: resolved conforme 3.2.
- A3 jobs: `plan.py`, `executors.py` (`render_transition`, chaves `transitions/`, head derivado de N−1, timeline/concat `transitions`, `--transition-frames`). Pronto: testes de plano/replan; teste de redo que muda `type` de N de `dissolve` para `none` -> concat montado sem erro (ENGINE_FAKE).
- Renomear testes: `api/tests/test_junction.py` -> `test_transitions.py`; ajustar `test_worker.py`, `test_studio_worker.py`, `test_resolved_schema.py`, `test_audio_sfx.py`, `test_defaults_effective.py`.
- Docs: `docs/contracts/content-request.md`, `docs/api-contents.md`, `api/CLAUDE.md`.

### studio-dev
- S1: `fx/transitions.py` reescrito = catálogo xfade (+`hblur`) + `check` + `apply` (par) + `apply_edges` (intro/outro); apaga `fx/junction.py`. `schema.py` (`RTransitions` 3.2, version 3, sem `RJunction`). `graph.py`. Pronto: golden intro fade preto (quadro 0 preto, quadro I = cena) e outro fadewhite; N inalterado.
- S2: `junction.py` -> `transition.py`, CLI `render-transition`, `--transition-frames`. Pronto: teste por tipo do catálogo (inclui `hblur`).
- S3: `timeline.py`, `concat.py`: `junctions` -> `transitions`. Pronto: testes atuais renomeados passando.
- S4: fixtures `tests/fixtures/resolved/transition_*.json` antigas removidas; `gen_resolved.py` v3; `test_e2e_junctions.py` -> `test_e2e_transitions.py` com intro + outro. Pronto: duração = Σ N − ΣT exata.
- Docs: `studio/CLAUDE.md`.

### Docs (último a terminar, api-dev)
- `docs/reestruturacao.md`: remover problemas abertos 1 e 2; `render_junction` -> `render_transition` (linhas ~110, ~129).
- `docs/contracts/2026-11-27-studio-junctions.md`: cabeçalho "Substituído por 2026-11-28-transitions.md".

## 5. Ordem
- D1, A1, S1-S3 em paralelo (contrato fixo).
- A2 depois de A1; A3 depois de A2 e D1 (nome do job).
- S4 depois de S1-S3. QA depois de tudo.

## 6. QA
- `cd api && uv run pytest`; `cd studio && uv run pytest`; `cd database && ./flyway.sh validate`.
- 422: `{"settings":{"transitions":{"enabled":true}}}`, `{"settings":{"junction":{}}}`, `type:"zoom_in"`, `scenes[].transitions.duration`.
- Real (marca `default`, sem drenar a fila: `run_one` com `content_id`): 4 cenas, `settings.transitions {type: dissolve, duration: 0.5, intro {fade, 0.6, black}, outro {fadewhite, 1.0, white}}`, cena 2 `hblur`, cena 3 `none`.
  - jobs: 3 `render_transition` done; arquivos em `contents/<uid>/transitions/` só para pares 1-2 e 2-3.
  - frames finais = Σ N − 2·15 (ffprobe); A/V ≤ 1 frame.
  - quadro 0 preto; último quadro branco; corte seco entre 3 e 4.
  - redo cena 3 com `type: wipeleft` -> concat ok, frames = Σ N − 3·15.
