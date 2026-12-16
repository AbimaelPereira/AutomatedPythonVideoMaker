# Contrato: geração de imagem/vídeo por IA (avulsa + registro das gerações de conteúdo)

Data: 2026-12-16 · Branch: `reestruturacao` · Status: planejado (aguardando OK)

## 1. Objetivo

- Rotas `/generations` para gerar imagem/vídeo por IA fora de conteúdo, em job assíncrono no worker; arquivo em `storage/generations/<uid>/`, apagado 3 dias após terminar; quota diária por marca e modelo; só o autor vê.
- Toda chamada de IA (avulsa e a do `prepare` de conteúdo) grava uma linha em `app_ai_generations`.

## 2. Estado atual (base reaproveitada)

- Provedores: `api/app/generators/ai_image/{pollinations,gemini,modelscope}.py`, `api/app/generators/ai_video/{pollinations,gemini}.py`. Fachadas `ai_image/__init__.py` e `ai_video/__init__.py` já são "serviço isolado, pronto para um futuro `POST /generators/ai-video`" (docstring).
- Assinatura: `generate(spec, storage, dest_stem) -> {key, width, height[, duration_ms]}`. `spec = {provider, prompt, width, height, params}`. Grava via `LocalStorage.put` e mede via `media_probe`.
- Chamada real: `api/app/contents/prepare.py` `_generate()` (~linha 290) dentro do job `prepare` (`worker/executors.py`). Dedupe por hash: `api/app/generators/dedupe.py` `materialize`.
- Sem model no retorno: pollinations tenta fallback de modelos (`FALLBACK_MODELS`) e não devolve qual respondeu.
- Worker: `api/worker/loop.py` (`serve`, `step`; thread 0 faz `tick` de publicações, métricas e `cleanup`). Fila = `app_jobs` (exige `content_id` NOT NULL: não serve para avulsa).
- Limpeza: `api/worker/cleanup.py` apaga `contents/<uid>` após `CLEANUP_MAX_AGE_H` (não toca em `generations/`).
- Auth: `api/app/core/auth.py` `CurrentPrincipal` (token -> user + brand). Escopo sempre por marca (404 de outra marca).
- Padrão de POST assíncrono: `POST /contents` -> 201 e worker processa; status por `GET`.
- Storage: sem rota de download de arquivo hoje (`FileResponse` não existe no app).
- Config de provedores: `api/app/core/config.py` (`GEMINI_API_KEY`, `POLLINATIONS_API_TOKEN`, `GOOGLE_APPLICATION_CREDENTIALS`, `GCP_PROJECT`, `FAKE_GENERATORS`).
- Migrations: última = `database/migrations/V202612081002__youtube_publications_imported_source.sql`. Nova: `V202612161000`.

## 3. Decisões

- Avulsa é assíncrona (job no worker), mesmo para imagem. Motivo: Veo pode levar até 600 s (`timeout` padrão em `ai_video/gemini.py`), Pollinations tem timeout de 300 s por modelo com fallback. Síncrono travaria a requisição HTTP.
- Fila da avulsa = a própria tabela `app_ai_generations` (`status='pending'`). Não usa `app_jobs`.
- Execução: thread própria no worker (não a thread 0), `GENERATIONS_CONCURRENCY=1`, para não bloquear render/publicação.
- Registro de conteúdo: linha criada no momento da chamada ao provedor (não em `POST /contents`), com `origin='content'`. Gravação com sessão própria (commit independente, como `remote_assets/service.py` `_write`), para sobreviver ao rollback do job. Retry do job gera nova linha (uma por chamada).
- Expiração: só `origin='avulsa'`. `expires_at = finished_at + GENERATIONS_TTL_DAYS` (default 3), definido quando termina (done/failed). Linhas de conteúdo: `expires_at NULL`.
- Custo: `cost_usd` fica NULL/zerado por enquanto.
- Quota: tabela `app_ai_generation_quotas` (brand_id, model, daily_limit). Sem linha = sem limite. Chave `model` = modelo pedido resolvido (`params.model` ou default do provedor); `model_used` = o que respondeu.
- Contagem: linhas criadas no dia civil (America/Sao_Paulo) da marca e do modelo, `origin` avulsa e content, incluindo `failed` e retries (protege orçamento). Checada só no `POST /generations` (429); geração de conteúdo só conta, nunca bloqueia.
- Concorrência: `POST` trava a linha de quota (`SELECT ... FOR UPDATE`) antes de contar e inserir.
- Visibilidade: só o `requested_by_user_id` vê (GET lista, GET uid, GET file). Outro usuário da marca -> 404.
- Arquivo avulsa: `generations/<uid>/output.<ext>` (dest_stem `generations/<uid>/output`). Arquivo conteúdo: pasta do conteúdo (inalterado).
- Modelo: `model` = modelo que respondeu (provedores passam a retornar o modelo usado).

## 4. Contrato

### 4.1 Tabela (`database/migrations/V202612161000__create_app_ai_generations.sql`)

```sql
CREATE TABLE `app_ai_generations` (
  `id` int NOT NULL AUTO_INCREMENT,
  `uid` char(26) COLLATE utf8mb4_unicode_ci NOT NULL,
  `brand_id` int NOT NULL,
  `requested_by_user_id` int DEFAULT NULL,
  `origin` varchar(20) COLLATE utf8mb4_unicode_ci NOT NULL,
  `content_id` int DEFAULT NULL,
  `kind` varchar(10) COLLATE utf8mb4_unicode_ci NOT NULL,
  `provider` varchar(30) COLLATE utf8mb4_unicode_ci NOT NULL,
  `model` varchar(100) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `model_used` varchar(100) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `prompt` text COLLATE utf8mb4_unicode_ci NOT NULL,
  `width` int NOT NULL,
  `height` int NOT NULL,
  `aspect_ratio` varchar(10) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `resolution` varchar(20) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `duration_ms` int DEFAULT NULL,
  `params` json DEFAULT NULL,
  `status` varchar(20) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'pending',
  `storage_key` varchar(500) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `mime` varchar(60) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `size_bytes` bigint DEFAULT NULL,
  `cost_usd` decimal(10,4) DEFAULT NULL,
  `error` text COLLATE utf8mb4_unicode_ci,
  `attempts` int NOT NULL DEFAULT 0,
  `started_at` datetime(3) DEFAULT NULL,
  `finished_at` datetime(3) DEFAULT NULL,
  `expires_at` datetime(3) DEFAULT NULL,
  `expired_at` datetime(3) DEFAULT NULL,
  `created_at` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `updated_at` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`id`),
  UNIQUE KEY `app_ai_generations_uid_key` (`uid`),
  KEY `app_ai_generations_brand_created_idx` (`brand_id`, `created_at`),
  KEY `app_ai_generations_status_expires_idx` (`status`, `expires_at`),
  KEY `app_ai_generations_content_idx` (`content_id`),
  CONSTRAINT `app_ai_generations_brand_fkey` FOREIGN KEY (`brand_id`) REFERENCES `app_brands` (`id`),
  CONSTRAINT `app_ai_generations_user_fkey` FOREIGN KEY (`requested_by_user_id`) REFERENCES `app_users` (`id`) ON DELETE SET NULL,
  CONSTRAINT `app_ai_generations_content_fkey` FOREIGN KEY (`content_id`) REFERENCES `app_contents` (`id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
```

- `origin`: `avulsa` | `content`. `kind`: `image` | `video`. Valores validados no app (padrão do repo: varchar, sem ENUM).
- `status`: `pending` -> `running` -> `done` | `failed`; `done|failed` -> `expired` (só avulsa, pela limpeza; conteúdo também vira `expired` quando a pasta do conteúdo é apagada, com `storage_key NULL`).
- `content_id` NULL quando `origin='avulsa'` ou conteúdo apagado.
- Model: `api/app/generations/models.py` (mapeia a tabela; nada de `create_all`).

### 4.1b Quota (`database/migrations/V202612161001__create_app_ai_generation_quotas.sql`)

```sql
CREATE TABLE `app_ai_generation_quotas` (
  `id` int NOT NULL AUTO_INCREMENT,
  `brand_id` int NOT NULL,
  `model` varchar(100) COLLATE utf8mb4_unicode_ci NOT NULL,
  `daily_limit` int NOT NULL,
  `created_at` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `updated_at` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`id`),
  UNIQUE KEY `app_ai_generation_quotas_brand_model_key` (`brand_id`, `model`),
  CONSTRAINT `app_ai_generation_quotas_brand_fkey` FOREIGN KEY (`brand_id`) REFERENCES `app_brands` (`id`) ON DELETE CASCADE,
  CONSTRAINT `app_ai_generation_quotas_limit_chk` CHECK (`daily_limit` >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
```

- Sem linha para (marca, modelo) = sem limite. `daily_limit = 0` bloqueia.
- Carga inicial de quotas: MCP `mysql` (dados, não migration).

### 4.2 Endpoints (Bearer; marca do token)

Prefixo `/generations`. Schemas em `api/app/generations/schemas.py`.

| Método | Rota | Request | Response | Erros |
|---|---|---|---|---|
| POST | `/generations` | `GenerationIn` | 201 `GenerationOut` (status `pending`) | 422 (provider não existe para o `kind`, prompt vazio, width/height fora do limite); 429 (quota diária da marca/modelo atingida; corpo com `limit`, `used`, `model`) |
| GET | `/generations` | query `kind?`, `status?`, `limit` (1..200, default 50), `offset` | 200 `{items: GenerationOut[], total, limit, offset}` (só do usuário do token) | 422 |
| GET | `/generations/{uid}` | — | 200 `GenerationOut` | 404 (inexistente, outra marca ou outro usuário) |
| GET | `/generations/{uid}/file` | — | 200 bytes com `Content-Type` = `mime` (FileResponse) | 404 (também outro usuário); 409 (`status` != `done`); 410 (`expired`) |

`GenerationIn` (espelha o elemento `ai` do pedido de conteúdo):

```json
{
  "kind": "image",
  "provider": "pollinations",
  "prompt": "string (1..4000)",
  "width": 1080,
  "height": 1920,
  "params": {"model": "veo", "duration": 4, "aspect_ratio": "9:16", "resolution": "720p"}
}
```

- `provider` opcional: default = `DEFAULT_PROVIDER` do `kind` (`pollinations`). Valores = `AI_IMAGE_PROVIDERS` / `AI_VIDEO_PROVIDERS` de `api/app/contents/schemas.py` (reusar).
- `params` opcional, livre por provedor (mesmas chaves do pedido de conteúdo). Limites de width/height: os mesmos do `ai` do `ContentRequest` (conferir `schemas.py` antes de fixar).

`GenerationOut`:

```json
{
  "uid": "26 chars",
  "origin": "avulsa",
  "content_uid": null,
  "kind": "video",
  "provider": "pollinations",
  "model": "veo",
  "model_used": "veo",
  "prompt": "...",
  "width": 1080,
  "height": 1920,
  "duration_ms": 4000,
  "status": "done",
  "error": null,
  "cost_usd": null,
  "file_url": "/generations/<uid>/file",
  "created_at": "...",
  "finished_at": "...",
  "expires_at": "...",
  "expired_at": null
}
```

- `file_url`: só com `status='done'`; senão `null`.
- `content_uid`: preenchido em `origin='content'` (para listagem da marca).

### 4.3 Storage

- Avulsa: `generations/<uid>/output.<ext>`. Apagar = `LocalStorage.delete_tree("generations/<uid>")`.
- Conteúdo: chave devolvida pelo gerador (`contents/<uid>/scenes/NN/...`). Nada muda.

### 4.4 Config (`api/app/core/config.py`)

- `GENERATIONS_TTL_DAYS: int = 3` (0 = não expira).
- `GENERATIONS_CONCURRENCY: int = 1`.
- `GENERATIONS_CLEANUP_INTERVAL_MIN`: não criar; usar `CLEANUP_INTERVAL_MIN`.
- Atualizar `api/.env.example` (se existir).

### 4.5 Campos novos no JSON de vídeo (pedido de conteúdo)

- Nenhum. `ContentRequest` e `resolved` não mudam. Só o `prepare` passa a gravar em `app_ai_generations`.

## 5. Tarefas por agente

### db-migration

- Arquivos: `database/migrations/V202612161000__create_app_ai_generations.sql`; `database/migrations/V202612161001__create_app_ai_generation_quotas.sql`; `database/README.md` (se listar tabelas, conferir).
- Pronto quando: `./database/flyway.sh validate` ok; `bash database/test-from-zero.sh` ok; `migrate` aplicado no `anonimo_reestruturacao`; `SHOW CREATE TABLE app_ai_generations` confere com 4.1 (via MCP `mysql`).
- Cria também `api/app/generations/models.py` (só mapeamento). Commit local `db: app_ai_generations`.

### api-dev

Arquivos prováveis:
- Novo: `api/app/generations/{__init__,models,schemas,service,router,quota}.py` (quota: resolver model, contar do dia, lock + 429).
- Editar: `api/app/main.py` (include router); `api/app/core/config.py`.
- Editar provedores para devolver o modelo usado: `api/app/generators/ai_image/{pollinations,gemini,modelscope}.py`, `api/app/generators/ai_video/{pollinations,gemini}.py`, fachadas `ai_image/__init__.py` e `ai_video/__init__.py` (retorno ganha `model`). Atualizar monkeypatch em `api/tests/test_generators.py` (linhas ~196-260).
- Editar `api/app/contents/prepare.py` `_generate()`: envolver a chamada do gerador com registro `origin='content'` (sessão própria, commit independente). Pegar `brand_id`/`requested_by_user_id` de `content`. Não checa quota.
- Editar `api/app/contents/delete.py` e `api/worker/cleanup.py` (`_clear_keys` / `purge`): linhas `origin='content'` ficam `expired`, `storage_key NULL`, `expired_at = now`.
- Novo: `api/worker/generations.py` (`run_one`: claim `pending` com `SELECT ... FOR UPDATE SKIP LOCKED` (MySQL 8+) -> `running`, `attempts+1`; chama `ai_image.generate`/`ai_video.generate` com `dest_stem=generations/<uid>/output`; grava `done` (`storage_key`, `mime`, `size_bytes`, `width`, `height`, `duration_ms`, `model_used`; `expires_at = finished_at + 3d`) ou `failed` (`error`, truncado)).
- Editar `api/worker/loop.py`: thread extra que roda `generations.run_one` em loop (`GENERATIONS_CONCURRENCY`).
- Editar `api/worker/recovery.py`: `running` órfão de `app_ai_generations` -> `pending` (se `attempts` < 3) senão `failed`.
- Editar `api/worker/cleanup.py`: `purge_generations(session, storage, now)`: `origin='avulsa'`, `status IN ('done','failed')`, `expires_at <= now` -> apaga `generations/<uid>`, `status='expired'`, `storage_key NULL`, `expired_at=now`. Roda no mesmo tick de `cleanup`, mas não é desligado por `CLEANUP_MAX_AGE_H`; desligado só por `GENERATIONS_TTL_DAYS=0`.
- Testes novos: `api/tests/test_generations.py` (marca `default`, `FAKE_GENERATORS=1`).
- Docs: `docs/api-generations.md` (estado atual; rotas, status, limpeza).

Critério de pronto:
- POST cria `pending` (201), `expires_at` NULL até terminar; ao terminar, `finished_at + 3d`. GET reflete o status; `file` 200 só em `done`.
- POST acima da quota -> 429; sem linha de quota -> sem limite; quota por marca e modelo.
- Outro usuário da mesma marca -> 404 em todas as rotas.
- Worker processa avulsa (fake): `done`, arquivo em `generations/<uid>/output.*`, `file_url` preenchido.
- Falha de provedor -> `failed` com `error`; não derruba o worker.
- Limpeza apaga a pasta e marca `expired` só para avulsas vencidas; conteúdo nunca é tocado por ela.
- Geração do conteúdo (prepare) cria linha `origin='content'` com `content_id`, `brand_id`, `requested_by_user_id`, `expires_at NULL`, `storage_key` na pasta do conteúdo.
- Outra marca -> 404 em todas as rotas.
- `uv run pytest` verde na `api/`.

### studio-dev

- Não necessário (studio não muda).

## 6. Ordem e dependências

1. db-migration: duas migrations (`V202612161000`, `V202612161001`) + `models.py` mínimo -> commit local `db: app_ai_generations`. Aplicar (`flyway.sh migrate`).
2. api-dev (uma execução, na branch de trabalho após o commit do passo 1): tudo da seção 5. Não paraleliza com outro dev (mexe em `config.py`, `loop.py`, `cleanup.py`).
- Paralelo: nada além do próprio db-migration -> api-dev (studio-dev não entra).
- Depois do push: `./database/flyway.sh migrate` (já feito), reiniciar API (8000) e worker (`systemctl --user restart videomaker-worker.service`, após esperar job rodando terminar). Viewer: reiniciar, pois usa `api/app`.

## 7. Como o qa valida

- `./database/flyway.sh validate` e `bash database/test-from-zero.sh`.
- `cd api && uv run pytest`: cobertura nova em `test_generations.py`:
  - CRUD/lista/filtros/paginação; 422 provedor inválido para o kind; 404 outra marca; 409/410 no `/file`.
  - Worker com `FAKE_GENERATORS=1`: pending -> done; falha -> failed; recovery de órfão.
  - Limpeza: vencida apagada e `expired`; não vencida intocada; `origin='content'` nunca apagada por ela; `GENERATIONS_TTL_DAYS=0` desliga.
  - Quota: 429 no limite; conta avulsa+conteúdo do dia; virada do dia (America/Sao_Paulo) zera; sem linha = sem limite.
  - Visibilidade: outro usuário da marca -> 404.
  - Prepare de conteúdo (fake) grava linha `origin='content'` com brand/user/content_id corretos.
  - Delete de conteúdo marca linhas como `expired`, `content_id` NULL.
- Checagem manual: `SHOW CREATE TABLE` bate com 4.1; `ls storage/generations/` após job avulsa e após limpeza (vencido com `expires_at` forçado no MCP mysql).
- Revisão: nenhum log com prompt completo de URL assinada/token; `.env` não commitado.

## 8. Respostas do usuário (incorporadas)

1. Custo: `cost_usd` NULL/zerado.
2. Quota diária por marca e modelo (`app_ai_generation_quotas`); sem linha = sem limite; 429 no POST; conta avulsa+conteúdo do dia.
3. Expiração: `finished_at + 3 dias`.
4. Download: `GET /generations/{uid}/file`.
5. Sem DELETE.
6. Só quem pediu vê (`requested_by_user_id`); 404 para os outros.
