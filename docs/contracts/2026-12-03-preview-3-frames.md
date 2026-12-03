# preview-3-frames

## 1. Objetivo
- O preview de cena de vídeo passa a gerar 3 PNGs (início 15%, meio 50%, fim 85%) em vez de 1. Cena `type=image` não muda (não tem preview; `render_image` continua com 1 PNG).

## 2. Tarefas

### db-migration
- Arquivo: `database/migrations/V202612031100__scene_preview_keys.sql`.
- Pronto quando: `./database/flyway.sh migrate` passa em `anonimo_reestruturacao` e a coluna aparece com comentário.

### api-dev
- `api/app/contents/models.py`: `preview_keys: Mapped[list[str] | None] = mapped_column(JSON)` em `Scene`.
- `api/worker/executors.py` `preview()`:
  - Calcula os 3 tempos (regra na seção 3.2) e chama `_scene_frame` 3 vezes (`frame --scale 0.5 --t-ms N`).
  - Grava `preview_keys` = as 3 chaves em ordem; `preview_key` = a do meio; `preview_ms` = soma dos `elapsed_ms`.
  - `FAKE_STUDIO=1`: 3 marcadores com as mesmas chaves.
  - Ver se `_scene_frame` aceita `--t-ms` (hoje só passa `--scale`); adicionar o parâmetro.
- `api/app/contents/service.py` (redo, perto da linha 287): zerar também `preview_keys`.
- `api/app/contents/schemas.py` `SceneStatus` (linha ~920): campo `preview_keys: list[str] | None = None`.
- `api/app/contents/status.py` (linha ~105): preencher `preview_keys`. Linha antiga sem `preview_keys` e com `preview_key` -> `[preview_key]`.
- `approve` (`service.py:309`): sem mudança de regra (continua valendo o job `preview` `done`).
- Testes: `api/tests/test_studio_worker.py` (linha 178-181) e um teste novo da função de tempos.
- `api/CLAUDE.md`: uma linha sobre `preview_keys`.
- Pronto quando: `uv run pytest` em `api/` passa; conteúdo de vídeo real (marca `default`) gera 3 PNGs por cena.

### studio-dev
- Nenhuma tarefa. `frame --t-ms N` já existe (`studio/studio/graph.py:83` limita t a `[0, D-1]`).

## 3. Contrato

### 3.1 Migration
```sql
ALTER TABLE `app_content_scenes`
  ADD COLUMN `preview_keys` json DEFAULT NULL
    COMMENT 'Chaves dos 3 PNGs do preview da cena de vídeo, em ordem: início (15%), meio (50%), fim (85%). NULL = sem preview ou preview antigo (só preview_key).'
    AFTER `preview_key`;
```
- `preview_key` continua (= PNG do meio), para não quebrar quem já lê.
- Sem backfill.

### 3.2 Tempos (função pura em `api/worker/executors.py`, ex.: `preview_times(resolved, in_frames) -> list[int]`)
- `D` = `resolved.scene.duration_ms`; `fps` = mesma tabela do studio por `resolved.output.quality` (`studio/studio/quality.py fps_for`; duplicar a tabela na API ou ler `settings.fps` se existir; não importar `studio/`).
- `f` = 1000/fps (1 quadro em ms).
- Reservas nas pontas (em quadros):
  - início: `max(intro.frames, in_frames)` + 1. `in_frames` = `out_frames` da cena anterior (mesmo jeito do executor hoje).
  - fim: `max(outro.frames, out_frames da própria cena)` + 1.
- `lo = início*f`, `hi = D - fim*f`.
- `t_k = clamp(round(p_k * D), lo, hi)` com `p = 0.15, 0.50, 0.85`.
- Cena curta (`lo > hi`): os 3 tempos = `D // 2`. Sempre 3 arquivos, mesmo se iguais.
- Nunca t = 0 (o `+1` garante pelo menos 1 quadro de margem).

### 3.3 Chaves no storage
- `contents/{uid}/scenes/{NN}/preview-start.png`
- `contents/{uid}/scenes/{NN}/preview.png` (meio; mesmo nome de hoje)
- `contents/{uid}/scenes/{NN}/preview-end.png`

### 3.4 API
- Sem endpoint novo. `GET /contents/{uid}` e respostas que usam `ContentStatus`: cada cena ganha
```json
{"position": 1, "preview_key": ".../preview.png",
 "preview_keys": [".../preview-start.png", ".../preview.png", ".../preview-end.png"]}
```
- `POST /contents/{uid}/approve`: igual.
- Redo de cena: `preview_key`, `preview_keys`, `preview_ms` = NULL; job `preview` recria os 3.

### 3.5 Consumidores de `preview_key` (grep no repo)
- `api/worker/executors.py`, `api/app/contents/models.py`, `schemas.py`, `service.py`, `status.py`, `api/tests/test_studio_worker.py`.
- `publisher/` e `studio/`: não usam. Nenhum outro consumidor.

## 4. Ordem
- `db-migration` -> `api-dev`. Sem `studio-dev`.
- Pode rodar em paralelo com o contrato `2026-12-03-text-limits-layout-report.md`.
- Arquivo em comum: `api/app/contents/schemas.py` (aqui só `SceneStatus`; o outro mexe nas classes `Visual*`). Conflito de merge fácil de resolver.

## 5. Como o qa valida
- `cd api && uv run pytest`.
- Teste unitário de `preview_times`: D=10000 sem bordas -> [1500, 5000, 8500]; intro 15 quadros a 30 fps -> primeiro >= 533; D=200 com T=6 -> 3 tempos iguais a 100; nenhum tempo = 0.
- Real (marca `default`, `FAKE_STUDIO=0`): conteúdo de vídeo com 2 cenas e intro -> 3 PNGs por cena no storage, diferentes entre si numa cena com movimento; `GET /contents/{uid}` mostra `preview_keys`.
- `preview_mode=approve`: cena fica `awaiting_approval` com os 3; `approve` libera render.
- Redo de uma cena: `preview_keys` volta NULL e depois 3 chaves novas.
- Conteúdo `type=image`: nada muda (`output.png` único).
