# Preview: none | auto | approve

## 1. Objetivo
- `preview` do pedido vira modo (`none` | `auto` | `approve`, padrão `auto`); em `approve` o render da cena só começa após `POST /contents/{uid}/approve`.

## 2. Tarefas

### db-migration
- Arquivo: `database/migrations/V202611281100__preview_mode_and_scene_approval.sql`.
- Pronto: `./database/flyway.sh migrate` ok em `anonimo_reestruturacao`; colunas e comentários visíveis via MCP `mysql`; conteúdos antigos com `preview_mode` coerente com `request.preview`.

### api-dev
- `api/app/contents/schemas.py`: `ContentRequest.preview: Literal["none","auto","approve"] = "auto"`; em type=image só aceita ausente (erro se informado explicitamente != padrão; ver regra abaixo). `ContentStatus.preview_mode`; `SceneStatus.approved_at`.
- `api/app/contents/models.py`: `Content.preview_mode`, `Scene.approved_at`.
- `api/app/jobs/plan.py`: `build_plan(content, scenes)` lê `content.preview_mode`; jobs `preview` só se != `none`; `is_ready` com o gate de aprovação; `DEPENDENCIES` atualizado.
- `api/app/contents/service.py`: grava `preview_mode` no create (image → `none`); `redo_scene` zera `scene.approved_at`; função `approve(session, principal, uid)`.
- `api/app/contents/router.py`: `POST /{uid}/approve`.
- `api/app/contents/status.py`: `awaiting_approval` em cena e conteúdo.
- `api/worker/loop.py` / `executors.py`: só conferir que usam `ready_jobs` (sem mudança esperada).
- Testes (marca `default`): `api/tests/test_contents_create.py`, `test_contents_status.py`, `test_redo_scene.py`, `test_request_schema.py`, `test_worker.py`, novo `test_approve.py`.
- Docs: `docs/reestruturacao.md` (linha ~34 "Decidir": aprovação resolvida, preview = meio da cena; tabela de jobs linha ~118 com dependência de `render_video`; status de cena/conteúdo linhas ~100/106/128 com `awaiting_approval`; colunas novas), `docs/contracts/content-request.md` (campo `preview`), `docs/api-contents.md` (endpoint approve).
- Pronto: `uv run pytest` verde; critérios da seção 5 cobertos por teste.

## 3. Contrato

### Migration
```sql
ALTER TABLE `app_contents`
  ADD COLUMN `preview_mode` varchar(10) NOT NULL DEFAULT 'auto'
    COMMENT 'none | auto | approve. Copiado do pedido. approve = render_video da cena espera approved_at. A API valida.' AFTER `type`;

UPDATE `app_contents`
  SET `preview_mode` = CASE
    WHEN `type` = 'image' THEN 'none'
    WHEN JSON_EXTRACT(`request`, '$.preview') = true THEN 'auto'
    ELSE 'none' END;

ALTER TABLE `app_content_scenes`
  ADD COLUMN `approved_at` datetime(3) DEFAULT NULL
    COMMENT 'Quando o preview da cena foi aprovado (só preview_mode=approve). NULL = aguardando. Zerado ao refazer a cena.' AFTER `preview_key`,
  MODIFY `status` varchar(20) NOT NULL DEFAULT 'pending'
    COMMENT 'pending | preparing | prepared | previewed | awaiting_approval | rendering | rendered | failed. Derivado dos jobs + approved_at. A API valida.';

ALTER TABLE `app_contents`
  MODIFY `status` varchar(20) NOT NULL DEFAULT 'queued'
    COMMENT 'queued | preparing | prepared | awaiting_approval | rendering | rendered | failed. Derivado dos jobs + aprovação. A API valida.';
```

### Pedido (`POST /contents`)
- `preview`: `"none" | "auto" | "approve"`, padrão `"auto"`.
- Valor `bool` antigo: rejeitado (422). Sem compatibilidade.
- type=image: `preview` informado → 422 (`` `preview` não é permitido em type=image ``); gravado `preview_mode='none'`. Usar `model_fields_set` para distinguir ausente de padrão.

### Plano / dependências
- `none`: prepare → render_video (sem job preview).
- `auto`: prepare → preview; render_video depende só do prepare (igual a hoje).
- `approve`: render_video depende de `preview` da cena `done` **e** `scene.approved_at IS NOT NULL`.
- `is_ready` recebe o conteúdo/cenas (ou o worker passa `preview_mode` e `approved_at`); sem coluna de dependência em `app_jobs`.
- Demais dependências inalteradas (concat espera todos os render_video, logo o vídeo final só sai com tudo aprovado).

### Status
- Cena `awaiting_approval`: `preview_mode='approve'`, preview `done`, `approved_at IS NULL`, sem falha.
- Conteúdo `awaiting_approval`: alguma cena em `awaiting_approval`, nenhum job `running`, nenhum `failed`. Senão regras atuais.
- `GET /contents/{uid}` ganha: raiz `preview_mode`; por cena `approved_at` (ISO ou null).

### `POST /contents/{uid}/approve`
- Body: nenhum. Auth padrão (dono pela marca do token; 404 se não for).
- Cenas alvo: `approved_at IS NULL` do conteúdo.
- 409 se `preview_mode != 'approve'` ("Conteúdo não usa aprovação").
- 409 se nenhuma cena alvo ("Nada a aprovar") — decisão: erro explícito, não no-op.
- 409 se alguma cena alvo tem job `preview` vigente != `done` ("Preview ainda não pronto: cenas [n, ...]"); nada é aprovado (tudo ou nada).
- 200: grava `approved_at = now(3)` nas cenas alvo, `refresh_status`, commit; resposta = `ContentStatus` (mesmo do GET).

### `PUT /contents/{uid}/scenes/{n}` (mudança)
- Se replanejou e `preview_mode='approve'`: `scene.approved_at = NULL` só dessa cena. Outras cenas mantêm aprovação.
- Sem replan (hash igual, sem `force`): aprovação intacta.

### Preview (registro, motor futuro)
- Quadro do meio da cena (t = duração/2), com a frase da legenda daquele instante. Executor continua falso.

## 4. Ordem
1. `db-migration`.
2. `api-dev` (depende da 1; docs no mesmo PR).
3. `qa`.

## 5. Validação (qa)
- Banco: `SHOW CREATE TABLE app_contents` / `app_content_scenes` com colunas e comentários; conteúdos antigos com `preview_mode` coerente.
- Pedido: sem `preview` → `auto`; `preview: true` → 422; type=image com `preview` → 422.
- `none`: nenhum job `preview`; worker vai até `mux`.
- `auto`: worker roda tudo sem intervenção (igual ao antigo `true`).
- `approve`: worker para após previews; cenas e conteúdo `awaiting_approval`; nenhum `render_video` iniciado.
- approve antes do preview pronto → 409, nenhuma cena aprovada; após → 200, worker conclui até `rendered`.
- approve em conteúdo `auto`/`none` → 409; segundo approve sem nada pendente → 409.
- PUT cena 2 em conteúdo `approve` já aprovado: só cena 2 volta a `awaiting_approval` (após o preview novo); approve libera; outras cenas não refazem.
- Tudo com marca `default`; `uv run pytest` verde.
