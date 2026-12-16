# Geração IA avulsa (`/generations`)

Gera imagem/vídeo por IA fora de conteúdo. Contrato: `docs/contracts/2026-12-16-geracao-ia-avulsa.md`.

## Rotas (Bearer; escopo = marca do token; só o usuário que pediu vê)

| Método | Rota | Resposta |
|---|---|---|
| POST | `/generations` | 201 `GenerationOut` (`pending`); 422 provedor/prompt/dimensão inválidos; 429 quota diária |
| GET | `/generations?kind=&status=&limit=1..200&offset=` | 200 `{items, total, limit, offset}` |
| GET | `/generations/{uid}` | 200 `GenerationOut`; 404 (inexistente, outra marca ou outro usuário) |
| GET | `/generations/{uid}/file` | 200 bytes (`Content-Type` = mime); 409 não `done`; 410 expirado; 404 outro usuário |

Sem DELETE. Corpo do POST: `{kind: image|video, provider?, prompt (1..4000), width, height (16..4096), params?}`.
`provider` default `pollinations`; valores = `AI_IMAGE_PROVIDERS` / `AI_VIDEO_PROVIDERS` (`app/contents/schemas.py`).

## Status

`pending` -> `running` -> `done` | `failed`; `done|failed` -> `expired` (limpeza). `file_url` só com `done`.

## Quota

- Tabela `app_ai_generation_quotas` (marca, modelo, `daily_limit`). Sem linha = sem limite; `0` bloqueia.
- Modelo = `params.model` ou o padrão do provedor (`model`); `model_used` = o que respondeu.
- Conta por dia civil de America/Sao_Paulo, avulsa e de conteúdo, inclusive `failed` e retentativas.
- Checada só no POST (429 com corpo `{detail, limit, used, model}`). A geração de conteúdo só conta.
- POST trava a linha de quota (`SELECT ... FOR UPDATE`) antes de contar e inserir.

## Worker

- Fila = `app_ai_generations` com `origin='avulsa'` e `status='pending'` (não usa `app_jobs`).
- Threads próprias: `GENERATIONS_CONCURRENCY` (default 1), fora da thread de tick.
- Claim com `SKIP LOCKED`; `attempts+1`. Falha do provedor -> `failed` com `error` (truncado em 1000 chars).
- Arquivo: `storage/generations/<uid>/output.<ext>`.
- Partida do worker (`recover_orphans`): avulsa `running` -> `pending` se `attempts < 3`, senão `failed`;
  conteúdo `running` -> `failed` (o job de conteúdo que caiu é retentado e cria nova linha).

## Expiração

- `expires_at = finished_at + GENERATIONS_TTL_DAYS` (default 3), definido ao terminar. `0` = não expira.
- `purge_expired` (no tick do worker, a cada `CLEANUP_INTERVAL_MIN`; independe de `CLEANUP_MAX_AGE_H`):
  apaga `generations/<uid>` das avulsas vencidas, `status='expired'`, `storage_key NULL`, `expired_at`.
- Linhas `origin='content'` nunca entram nessa limpeza.

## Geração de conteúdo (registro)

- Cada chamada IA do `prepare` (`app/contents/prepare.py` `_generate_ai`) grava uma linha `origin='content'`
  (commit próprio, `status` `running` -> `done`/`failed`), com `content_id`, `brand_id`, `requested_by_user_id`.
- Retry do job gera linha nova. `expires_at` NULL. Arquivo fica na pasta do conteúdo.
- Conteúdo apagado (`DELETE /contents`) ou com pasta limpa pela limpeza: linhas viram `expired`,
  `storage_key NULL`, `content_id` NULL (FK `ON DELETE SET NULL`).

## Config

`GENERATIONS_TTL_DAYS=3`, `GENERATIONS_CONCURRENCY=1` (`app/core/config.py`, `.env.example`).

## Código

- `app/generations/{models,schemas,service,router}.py`; worker: `worker/generations.py`.
- Provedores devolvem o modelo usado: `ai_image/ai_video` `generate` -> `{key, width, height[, duration_ms], model}`.
