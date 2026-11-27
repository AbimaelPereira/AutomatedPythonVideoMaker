# Fluxo de conteúdo ponta a ponta com worker falso

> **Status: implementado** (2026-11-27, branch `reestruturacao`). Onde este plano diverge de `content-request.md`, vale o contrato. Visão geral: `docs/api-contents.md`.

## 1. Objetivo
- `POST /contents` valida e grava pedido, capítulos, cenas e jobs; worker falso executa o plano respeitando dependências; `GET /contents/{uid}` mostra status; refazer cena recria só o necessário.
- Sem videomaker (decisão de 2026-11-27). Contrato do pedido: `docs/contracts/content-request.md`.

## 2. Tarefas

### db-migration
- D1: feito (`V202611281000__seed_brand_default.sql`, marca `default`; `V202611281001__add_superseded_to_app_jobs.sql`).
  - Pronto: `./flyway.sh validate` + `bash test-from-zero.sh` ok; `SELECT slug FROM app_brands` traz 5 linhas.
- Nenhuma mudança de estrutura necessária: `app_contents`, `app_content_chapters`, `app_content_scenes`, `app_jobs` já cobrem tudo.

### api-dev
- A1 Schemas (`api/app/contents/schemas.py`): `ContentRequest`, `Settings`, `Output`, `Tts*`, `Subtitle`, `Placement`, `SafeArea`, `Background`, `Transitions`, `Chapter`, `Scene`, `VisualElement*`, `AssetKey`; respostas `ContentCreated`, `ContentStatus`.
  - Pronto: 3 fixtures válidas passam; inválidas falham; `extra="forbid"` em todos.
- A2 Fixtures: `api/tests/fixtures/requests/*.json` (lista no contrato).
- A3 Merge (`api/app/contents/settings.py`): `deep_merge(*layers)` com regras do contrato; `brand_settings(brand, request)`.
  - Pronto: testes unitários de dict/lista/null.
- A4 Plano de jobs (`api/app/jobs/plan.py`): `build_plan(content, scenes, preview)` e `DEPENDENCIES` (tabela "Jobs do conteúdo" de `docs/reestruturacao.md`); `ready_jobs(session)`.
- A5 `POST /contents` (`api/app/contents/{router,service}.py`, registrar em `api/app/main.py`): valida, checa assets com `resolve_key`, gera ULID, grava tudo numa transação.
- A6 `GET /contents/{uid}` (mesmo router): status derivado (`api/app/contents/status.py`), só conteúdo da marca do token (outra marca -> 404).
- A7 Worker (`api/worker/__main__.py`, `api/worker/executors.py`, `api/worker/storage.py`): loop `claim -> executar -> done/failed -> atualizar status`; executores falsos por `type`.
  - Pronto: `uv run python -m worker --once` esvazia um conteúdo até `rendered`.
- A8 Refazer cena: `PUT /contents/{uid}/scenes/{position}` (`api/app/contents/router.py`, `api/app/jobs/plan.py: replan_scene`).
- A9 Testes: `api/tests/test_contents_create.py`, `test_contents_status.py`, `test_worker.py`, `test_redo_scene.py`, `test_settings_merge.py`, `test_request_schema.py`.

## 3. Contrato

### Banco
- Sem DDL. Colunas usadas: `app_contents.{uid,brand_id,requested_by_user_id,title,type,status,request,settings,video_key,audio_key,output_key,error}`, `app_content_scenes.{position,chapter_id,request,request_hash,resolved,status,preview_key,output_key,error}`, `app_jobs.*`.
- Seed D1 (formato):
```sql
INSERT INTO app_brands (slug, name, defaults) VALUES
('hacker_patriota', 'Hacker Patriota', JSON_OBJECT(...)),  -- Settings do contrato
...;
```

### `POST /contents`
- Auth: Bearer (`CurrentPrincipal`, `api/app/core/auth.py`); `brand_id`/`requested_by_user_id` vêm do token.
- Body: `ContentRequest`.
- Gravação (1 transação):
  - `app_contents`: `status='queued'`, `request`=body, `settings`=merge(brand.defaults, body.settings)+`output`.
  - `app_content_chapters`: `position` 1..N, `title`, `settings`.
  - `app_content_scenes`: `position` global, `chapter_id`, `request`, `request_hash`, `status='pending'`.
  - `app_jobs` todos `pending`: vídeo = `prepare`×N, `preview`×N (se `preview`), `render_video`×N, `render_audio`, `concat_video`, `mux`; imagem = `prepare`, `render_image`.
- 201:
```json
{ "uid": "01JD...", "status": "queued", "scenes": 10, "jobs": 33 }
```
- 422: schema, asset inexistente, `scenes`+`chapters`, imagem com != 1 cena.

### `GET /contents/{uid}`
- Formato do exemplo em `docs/reestruturacao.md` ("Jobs do conteúdo"), mais `type`, `title`, `error`, `video_key`, `audio_key`.
- `steps` na ordem fixa: `prepare, preview, render_video, render_audio, concat_video, mux` (vídeo) ou `prepare, render_image` (imagem); omite etapa com `total=0`.
- Status da etapa: `failed` se algum falhou; `done` se todos; `running` se algum running ou parte done; senão `pending`.
- `scenes[]`: `position`, `chapter` (position ou null), `status`, um campo por etapa de cena, `preview_key`, `output_key`, `error`.
- Status do conteúdo (derivado): `failed` se algum job falhou; `rendered` se todos done; `rendering` se todos os `prepare` done e algum job de render iniciou; `prepared` se todos `prepare` done; `preparing` se algum job iniciou; senão `queued`.
- Status da cena: `failed` / `rendered` (render_video ou render_image done) / `rendering` / `previewed` / `prepared` / `preparing` / `pending`.
- Worker grava os status derivados nas colunas `status` (cache); o GET recalcula dos jobs.

### `PUT /contents/{uid}/scenes/{position}`
- Body: `{ "request": Scene | null, "force": false }`. `request` null = refaz com o mesmo pedido.
- Novo `request_hash` igual ao atual e `force=false` -> 200 sem mudança (`"replanned": false`).
- Caso contrário, numa transação:
  - atualiza `request`, `request_hash`; limpa `resolved`, `preview_key`, `output_key`, `error`, `status='pending'` da cena;
  - jobs da cena (`prepare`, `preview` se existir, `render_video`/`render_image`) e do conteúdo (`render_audio`, `concat_video`, `mux`) voltam para `pending`, `attempts=0`, `error/started_at/finished_at=NULL` (UPDATE nas linhas existentes, sem duplicar);
  - conteúdo: limpa `video_key`, `audio_key`, `output_key`, `error`; recalcula status.
- 409 se algum desses jobs estiver `running`. 404 para cena/uid inexistente ou de outra marca.
- 200: mesmo corpo do `GET`.

### Worker
- Claim: `SELECT ... FROM app_jobs WHERE status='pending' ORDER BY id FOR UPDATE SKIP LOCKED`, filtra por `ready` em Python, `UPDATE status='running', started_at=NOW(3), attempts=attempts+1`, commit.
- Dependências (regra em código, `api/app/jobs/plan.py`):
  - `preview(s)`, `render_video(s)`, `render_image(s)` <- `prepare(s)`
  - `render_audio` <- todos `prepare`
  - `concat_video` <- todos `render_video`
  - `mux` <- `concat_video` + `render_audio`
- Falha: `status='failed'`, `error`, `finished_at`; retry automático até `MAX_RETRIES=2` (`plan.py`), depois `failed`. Dependentes ficam `pending`.
- Executores falsos (driver de storage local, `settings.STORAGE_DIR`), chaves gravadas:

| type | arquivo | coluna |
|---|---|---|
| `prepare` | `contents/{uid}/scenes/{pos:02d}/resolved.json` | `scene.resolved` = merge final da cena + `{"fake": true, "duration_ms": 3000}` |
| `preview` | `contents/{uid}/scenes/{pos:02d}/preview.png` | `scene.preview_key`, `preview_ms` |
| `render_video` | `contents/{uid}/scenes/{pos:02d}/output.mp4` | `scene.output_key`, `render_ms` |
| `render_image` | `contents/{uid}/scenes/01/output.png` | `scene.output_key`; `content.output_key` |
| `render_audio` | `contents/{uid}/audio.m4a` | `content.audio_key` |
| `concat_video` | `contents/{uid}/video.mp4` | `content.video_key` |
| `mux` | `contents/{uid}/output.mp4` | `content.output_key` |

- Arquivo fake = bytes com marcador (`FAKE <type> <job_id>`); não precisa ser mídia válida.
- Falha simulada para teste: cena com `"_fake_fail": true` não passa no schema; usar env `FAKE_FAIL_JOB_TYPES=render_video` ou monkeypatch no teste.

## 4. Ordem
1. A1+A2+A3 (paralelo com D1).
2. A4.
3. A5 -> A6 (paralelo com A7).
4. A8 (depende de A4, A6).
5. qa.

## 5. Validação do qa
- `cd api && uv run pytest` verde.
- `./database/flyway.sh validate` + `bash database/test-from-zero.sh` (se D1 existir).
- Manual: token via `uv run python -m app.cli create-token`; `POST /contents` com cada fixture -> 201; inválidas -> 422 com `loc`.
- `GET` logo após POST: `status=queued`, todos `pending`, `progress.total` = 2N+3 (sem preview; 3N+3 com preview).
- Rodar worker até esvaziar: arquivos da tabela existem em `storage/contents/{uid}/`; conteúdo `rendered`; nenhum job roda antes das dependências (conferir `started_at` vs `finished_at` das deps).
- Forçar falha em `render_video` da cena 2: conteúdo `failed`, `concat_video`/`mux` continuam `pending`.
- `PUT .../scenes/2` com request alterado: 5 jobs novos `pending` (antigos `superseded`, `superseded_by`=novo); outros continuam `done`; worker leva de volta a `rendered`. Mesmo request sem `force` -> sem mudança. Job `running` -> 409.
- Token de outra marca -> 404 em GET/PUT.
- `SELECT` via MCP em `anonimo_reestruturacao.*` não deixa resíduo dos testes.

## Decisões em aberto
- Seed das marcas: migration versionada (recomendado, reprodutível) ou dado via MCP/CLI.
- `type=image`: 1 cena fixa? Formato do pedido de imagem/thumbnail ainda não desenhado.
- Refazer cena: reset das linhas de job (recomendado) ou inserir novas e manter histórico (exigiria coluna `superseded_at` ou tabela de execuções).
- Dados de `youtube` dos `channels_config` (privacy, category): vão para `app_brand_account_youtube` depois, fora deste plano.
- `quality` em `output`: lista de presets aceita (copiar de `reference/output_quality.md`).
- Retry automático de job falho e endpoint para reexecutar job falho sem mudar a cena.
