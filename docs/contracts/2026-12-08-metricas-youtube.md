# Métricas de vídeos do YouTube por marca

Objetivo: sincronizar métricas (Data API + YouTube Analytics) das publicações YouTube `published` e expor listagem filtrada/ordenada e detalhe com breakdowns. Sem studio.

## Base existente (lida)

- `api/app/publications/models.py`: `YoutubePublication` (`app_brand_account_youtube_publications`), `YoutubeAccount` (`app_brand_account_youtube`, `channel_id`, tokens Fernet).
- `api/app/core/google.py`: `SCOPES` (2 escopos), `Protocol YouTube`, `HttpYouTube` (`_send`/`_ok`, `send`/`fail` de `app/core/external.py`).
- `api/app/core/fakes.py`: `FakeYouTube` (`errors[nome]`, `named()`).
- `api/app/core/clients.py`: `youtube()` (fake se `FAKE_PUBLISHERS=1`).
- `api/worker/publish_youtube.py`: `access_token(session, account)` (refresh Fernet).
- `api/worker/publications.py`: `tick()` (passos com try/except, chamado por `worker/loop.py: step`).
- Jobs: não há endpoint genérico de jobs. `app_jobs` exige `content_id NOT NULL` e `ready_jobs` lê `Content`. Por isso a sincronização usa tabela própria (`app_youtube_metrics_syncs`). Status só via `GET`.
- Marca: sempre a do token (`CurrentPrincipal`). Publicação não tem `brand_id`: marca via `account.brand_id`.
- Última migration: `V202612041001__seed_theme_brand_default.sql`.

## Decisões (do usuário, mantidas)

- Stats = 1 linha por publicação, UPDATE sempre, sem histórico.
- Coleta manual: POST cria run; worker processa.
- Erro por vídeo grava `sync_error` e segue.
- Sem `videoThumbnailImpressions*`; sem `dimensions=video,creatorContentType`.
- Métrica de sort precisa estar em `metrics` (a sync pede sempre o conjunto completo).
- Testes: marca `default`, fakes Google (sem rede).

## 1. Tarefas

### db-migration
- Arquivos: `database/migrations/V202612081000__create_app_brand_account_youtube_publication_stats.sql`, `database/migrations/V202612081001__create_app_youtube_metrics_syncs.sql`.
- Pronto: `./database/flyway.sh migrate` + `validate` ok; `bash database/test-from-zero.sh` ok; tabelas conferidas no MCP `mysql`.

### api-dev
- `api/app/core/google.py`: `SCOPES` = youtube, youtube.upload, youtube.force-ssl, youtube.readonly, yt-analytics.readonly, yt-analytics-monetary.readonly. Novos métodos no `Protocol` e no `HttpYouTube`:
  - `video_details(access_token, ids: list[str]) -> dict[str, dict]` (Data API `videos?part=contentDetails,statistics`, lotes de 50, devolve `{id: {"duration_s": int}}`).
  - `analytics_report(access_token, params: dict) -> dict` (GET `https://youtubeanalytics.googleapis.com/v2/reports`, `ids=channel==MINE`).
- `api/app/core/fakes.py`: `FakeYouTube.video_details` e `analytics_report` (dados por `video_id` em atributo público; monetário vazio = `rows: []`).
- `api/app/youtube_metrics/` (novo domínio, padrão `models/schemas/service/router`):
  - `models.py`: `YoutubePublicationStats`, `YoutubeMetricsSync` (só mapeamento).
  - `schemas.py`: pedido/resposta de sync, item de listagem, detalhe.
  - `service.py`: criar run (409 se já há run `pending|running` da marca), listar (filtros, whitelist de `order_by`), detalhe.
  - `router.py`: endpoints abaixo. Incluir em `api/app/main.py`.
- `api/worker/youtube_metrics.py`: `tick(session)`. Chamar em `worker/loop.py: step` após `tick` de publicações, com try/except (nunca derruba o render).
- Testes: `api/tests/test_youtube_metrics.py` (ver QA).
- Docs: `docs/api-contents.md` (tabela de endpoints) ao entregar.
- Pronto: `uv run pytest` verde; nenhuma chamada Google real nos testes.

### studio-dev
- Não necessário.

## 2. Contrato

### Tabela `app_brand_account_youtube_publication_stats`

```sql
CREATE TABLE `app_brand_account_youtube_publication_stats` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT 'PK interna.',
  `publication_id` int NOT NULL COMMENT 'FK app_brand_account_youtube_publications.id. UNIQUE: 1 linha por publicação, sempre UPDATE.',
  `duration_s` int NULL COMMENT 'Duração do vídeo em segundos (Data API contentDetails).',
  `format` varchar(10) NULL COMMENT 'short (<=180 s) | long. NULL = nunca sincronizado.',
  `views` bigint NULL COMMENT 'Analytics: views',
  `engaged_views` bigint NULL COMMENT 'Analytics: engagedViews',
  `red_views` bigint NULL COMMENT 'Analytics: redViews',
  `likes` bigint NULL COMMENT 'Analytics: likes',
  `dislikes` bigint NULL COMMENT 'Analytics: dislikes',
  `comments` bigint NULL COMMENT 'Analytics: comments',
  `shares` bigint NULL COMMENT 'Analytics: shares',
  `estimated_minutes_watched` decimal(18,2) NULL COMMENT 'Analytics: estimatedMinutesWatched',
  `average_view_duration_s` decimal(12,2) NULL COMMENT 'Analytics: averageViewDuration (s)',
  `average_view_percentage` decimal(8,4) NULL COMMENT 'Analytics: averageViewPercentage',
  `subscribers_gained` int NULL COMMENT 'Analytics: subscribersGained',
  `subscribers_lost` int NULL COMMENT 'Analytics: subscribersLost',
  `videos_added_to_playlists` int NULL COMMENT 'Analytics: videosAddedToPlaylists',
  `estimated_revenue` decimal(16,4) NULL COMMENT 'Monetário. NULL = sem monetização (rows vazio).',
  `estimated_ad_revenue` decimal(16,4) NULL COMMENT 'Monetário. NULL = sem monetização.',
  `gross_revenue` decimal(16,4) NULL COMMENT 'Monetário. NULL = sem monetização.',
  `cpm` decimal(12,4) NULL COMMENT 'Monetário. NULL = sem monetização.',
  `playback_based_cpm` decimal(12,4) NULL COMMENT 'Monetário. NULL = sem monetização.',
  `ad_impressions` bigint NULL COMMENT 'Monetário. NULL = sem monetização.',
  `monetized_playbacks` bigint NULL COMMENT 'Monetário. NULL = sem monetização.',
  `breakdowns` json NULL COMMENT 'Breakdowns da última sincronização (ver seção JSON).',
  `synced_at` datetime(3) NULL COMMENT 'UTC. Última sincronização bem-sucedida.',
  `sync_error` text NULL COMMENT 'Erro da última tentativa. NULL = ok.',
  `created_at` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT 'Quando a linha foi criada.',
  PRIMARY KEY (`id`),
  UNIQUE KEY `app_bypst_publication_key` (`publication_id`),
  KEY `app_bypst_format_idx` (`format`),
  CONSTRAINT `app_bypst_publication_fkey` FOREIGN KEY (`publication_id`) REFERENCES `app_brand_account_youtube_publications` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Métricas de uma publicação YouTube (última sincronização).';
```

Observação: a falta de `updated_at` é intencional (README do database pede evitar `ON UPDATE`); o `synced_at` cobre o caso.

### Tabela `app_youtube_metrics_syncs`

```sql
CREATE TABLE `app_youtube_metrics_syncs` (
  `id` int NOT NULL AUTO_INCREMENT,
  `uid` char(26) NOT NULL COMMENT 'ULID público. Único.',
  `brand_id` int NOT NULL COMMENT 'FK app_brands.id.',
  `account_id` int NULL COMMENT 'FK app_brand_account_youtube.id. NULL = todas as contas ativas da marca.',
  `status` varchar(20) NOT NULL DEFAULT 'pending' COMMENT 'pending | running | done | failed.',
  `total` int NULL COMMENT 'Publicações a sincronizar; preenchido na 1ª volta do worker.',
  `processed` int NOT NULL DEFAULT 0 COMMENT 'Publicações já tratadas (com ou sem erro).',
  `errors` int NOT NULL DEFAULT 0 COMMENT 'Publicações com sync_error nesta execução.',
  `last_publication_id` int NULL COMMENT 'Cursor: última publicação tratada (id).',
  `error` text NULL COMMENT 'Erro que abortou o run (ex.: conta desconectada).',
  `started_at` datetime(3) NULL COMMENT 'UTC. Início (1ª volta).',
  `finished_at` datetime(3) NULL COMMENT 'UTC. Fim (done/failed).',
  `created_at` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`id`),
  UNIQUE KEY `app_yms_uid_key` (`uid`),
  KEY `app_yms_status_created_idx` (`status`, `created_at`),
  KEY `app_yms_brand_idx` (`brand_id`),
  CONSTRAINT `app_yms_brand_fkey` FOREIGN KEY (`brand_id`) REFERENCES `app_brands` (`id`) ON DELETE CASCADE,
  CONSTRAINT `app_yms_account_fkey` FOREIGN KEY (`account_id`) REFERENCES `app_brand_account_youtube` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Execução manual de sincronização de métricas YouTube por marca.';
```

### JSON `breakdowns` (por publicação)

- `retention`: lista de 100 pontos `{ratio, audience_watch_ratio, relative_retention_performance}` (`elapsedVideoTimeRatio`).
- `traffic_sources`: `[{type, views, estimated_minutes_watched}]` (`insightTrafficSourceType`).
- `search_terms`: top 25 `[{term, views, estimated_minutes_watched}]` (`insightTrafficSourceDetail`, filtro `insightTrafficSourceType==YT_SEARCH`).
- `countries`: `[{country, views, average_view_percentage}]`.
- `age_gender`: `[{age_group, gender, viewer_percentage}]`.
- `devices`: `[{device, views, estimated_minutes_watched}]` (`deviceType`).
- `playback_locations`: `[{location, views, estimated_minutes_watched}]` (`insightPlaybackLocationType`).
- `subscribed_status`: `[{status, views, average_view_percentage}]`.
- `sharing_services`: `[{service, shares}]` (`sharingService`).
- Chamadas Analytics por vídeo: totais base, totais monetários (separado; `rows` vazio = sem monetização), e 1 por breakdown. Dimensões sempre com `dimensions=...` e `filters=video==<id>`.

### Endpoints (prefixo `/youtube/metrics`, auth Bearer, marca do token)

| Método | Rota | Request | Response |
|---|---|---|---|
| POST | `/youtube/metrics/syncs` | `{account_id: int \| null}` | 201 `SyncOut`. 422 conta inexistente/inativa/de outra marca. 409 já existe run `pending\|running` da marca. |
| GET | `/youtube/metrics/syncs/{uid}` | — | 200 `SyncOut`. 404 outra marca/inexistente. |
| GET | `/youtube/metrics/videos` | query abaixo | 200 `{items: [VideoOut], total, limit, offset}` |
| GET | `/youtube/metrics/videos/{pub_uid}` | — | 200 `VideoOut` + `breakdowns` (objeto). 404 |

`SyncOut`: `{uid, status, account_id, total, processed, errors, error, started_at, finished_at, created_at}`.

`VideoOut`: `{uid, content_uid, account_id, title, external_id, external_url, published_at, format, duration_s, metrics: {...}, synced_at, sync_error}`. `metrics` = colunas `*` de stats (nomes snake_case, null quando faltam).

Query de `GET /youtube/metrics/videos`:
- `channel` (int, `account_id`), opcional.
- `format` = `short` | `long`.
- `published_from`, `published_to`: ISO 8601 (UTC) sobre `published_at`.
- `order_by`: `published_at` (default) ou métrica da whitelist: `duration_s, views, engaged_views, red_views, likes, dislikes, comments, shares, estimated_minutes_watched, average_view_duration_s, average_view_percentage, subscribers_gained, subscribers_lost, videos_added_to_playlists, estimated_revenue, estimated_ad_revenue, gross_revenue, cpm, playback_based_cpm, ad_impressions, monetized_playbacks`. Fora da lista = 422.
- `order` = `asc` | `desc` (default `desc`). NULL sempre por último (`ORDER BY (col IS NULL), col DESC`).
- `limit` (1..200, default 50), `offset` (>=0, default 0).
- Escopo: publicações `status='published'` com `external_id` da marca.

### Worker (`worker/youtube_metrics.py`)

- Pega o run mais antigo `pending|running` (`FOR UPDATE SKIP LOCKED`). `pending` -> `running`, `started_at`.
- Cada volta: até 50 publicações (`id > last_publication_id`, `status='published'`, conta do run ou todas ativas), agrupadas por conta.
- Por conta: `access_token` de `publish_youtube`; `video_details` (1 chamada por lote de 50) para `duration_s`/`format`; Analytics por vídeo.
- Por vídeo: upsert em `..._publication_stats` (create na 1ª vez, UPDATE depois); erro -> `sync_error` = `"{Tipo}: {msg}"` truncado, `errors+1`, segue.
- Conta sem escopo de Analytics (403) ou `AuthRevoked`: run `failed` com `error` (reconectar via `youtube-connect`), sem marcar todos os vídeos.
- Fim: sem mais publicações -> `done`, `finished_at`. `total` na 1ª volta.
- Nunca logar URL nem token.

### Google

- Contas já conectadas não têm os escopos de Analytics: reconectar (`uv run python -m app.cli youtube-connect --brand <slug>`) antes do primeiro sync.

## 3. Ordem / paralelismo

1. `db-migration` (bloqueante: `migrate` antes de qualquer teste).
2. `api-dev` pode começar código (models, schemas, worker, fakes) em paralelo com a migration, desde que o SQL acima seja o oficial. Testes só após `migrate`.

## 4. Como o `qa` valida

- `./database/flyway.sh validate` e `bash database/test-from-zero.sh`.
- `cd api && uv run pytest tests/test_youtube_metrics.py` e depois `uv run pytest` completo (sem regressão em `test_publications.py`).
- Casos mínimos:
  - SCOPES contém os 6 escopos.
  - POST cria run (201) e 409 com run ativo; conta de outra marca = 422.
  - Worker: `duration_s<=180` -> `short`; `>180` -> `long`.
  - Monetário com `rows: []` grava NULL; `monetized_playbacks` NULL.
  - Erro de um vídeo grava `sync_error`, os outros são sincronizados, run `done`.
  - 403/`AuthRevoked` marca run `failed`.
  - Upsert: 2ª sincronização atualiza a mesma linha (sem duplicar).
  - GET lista: filtros `channel`, `format`, `published_from/to`, paginação `total/limit/offset`, `order_by` fora da whitelist = 422, NULL por último.
  - GET detalhe: `breakdowns` presentes; outra marca = 404.
  - `search_terms` no máximo 25; `retention` com 100 pontos.
- Todos os testes na marca `default` (`tests/helpers.py: default_brand`), fakes (`FAKE_PUBLISHERS=1`), sem rede.

## Pendências

- Moeda dos campos de receita (USD assumido pelo Analytics; confirmar no retorno real).
- Custo: ~10 chamadas Analytics por vídeo por sync; sem rate-limit próprio além do `sync_error`.
