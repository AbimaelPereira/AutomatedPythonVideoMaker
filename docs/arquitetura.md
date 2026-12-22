# Arquitetura

Pedido entra na API → arquivos prontos no storage → MP4 (vídeo) ou PNG (imagem).

## Módulos

| Módulo | Papel |
|---|---|
| `api/` | FastAPI + SQLAlchemy 2.0 + MySQL. Recebe pedidos, roda o worker, chama IA (texto, imagem, vídeo, TTS, Whisper), baixa assets, gera html/icon, publica. |
| `studio/` | CLI Python + FFmpeg. Só compõe e renderiza a partir do `resolved` + arquivos do storage. Sem IA, rede ou banco. |
| `database/` | Migrations Flyway. Dono da estrutura do banco. |
| `publisher/` | Cloudflare Worker (D1, R2, cron) que publica no Instagram na hora marcada. |
| `templates/` | Templates de cena (9:16) prontos para preencher o pedido. |

## Fluxo

1. `POST /contents` valida o pedido (`docs/content-request.md`) e cria conteúdo, cenas e o plano inteiro de jobs como `pending`.
2. **Prepare** (API, por cena, em ordem de `position`): TTS, timestamps por palavra, IA, downloads, html/icon. Grava o `resolved` da cena (só chaves de storage; schema em `api/app/contents/resolved.py`).
3. **Render** (worker chama o `studio`): preview → MP4 de cada cena sem áudio → transições → concat `-c copy`; áudio (narração + música + SFX) em faixa separada; `mux` final.
4. Imagem: `prepare` → `render_image` (PNG).

## Jobs

| `type` | Escopo | Começa quando |
|---|---|---|
| `prepare` | cena | pedido chega; cenas anteriores com `prepare` `done` |
| `preview` | cena | `prepare` da cena (se `preview_mode` ≠ `none`) |
| `render_video` | cena | `prepare` da cena; em `approve`, também preview `done` + `approved_at` |
| `render_transition` | par N→N+1 | `render_video` de N e N+1 (só com `transitions.duration` > 0) |
| `render_audio` | conteúdo | todos os `prepare` |
| `concat_video` | conteúdo | todos os `render_video` e `render_transition` |
| `mux` | conteúdo | `concat_video` + `render_audio` |

- Dependências em `api/app/jobs/plan.py`. Worker: `FOR UPDATE SKIP LOCKED`, `WORKER_CONCURRENCY` threads, retry 2×.
- Partida do worker (`python -m worker`, antes das threads): `running` órfão (worker caiu) volta a `pending` (started/finished limpos) ou vira `failed` se `attempts > MAX_RETRIES` (`worker/recovery.py`). Assume um único processo de worker por banco (sem coluna de dono).
- Refazer cena N: recria `prepare`/`render_video` de N, transições vizinhas, `render_audio`, `concat_video`, `mux`. Cenas seguintes não mudam.
- Antes de render/concat/mux o worker checa disco (`WORKER_MIN_FREE_MB`, padrão 500); sem espaço = `failed` sem retry.
- Limpeza (`worker/cleanup.py`, a cada `CLEANUP_INTERVAL_MIN`): apaga `contents/<uid>` sem alteração há `CLEANUP_MAX_AGE_H` (24h), exceto com job pendente/rodando (dele ou de thumb filha) ou publicação não concluída; zera as chaves no banco.
- Gerações avulsas (`/generations`, ver `docs/api-generations.md`): rodam em thread própria do worker (`GENERATIONS_CONCURRENCY`); arquivo em `generations/{uid}/`, apagado `GENERATIONS_TTL_DAYS` (3) dias após o término. Toda IA de imagem/vídeo (avulsa ou do prepare) é registrada em `app_ai_generations`; quota diária por marca+modelo em `app_ai_generation_quotas` (sem linha = sem limite).

## Status (derivados dos jobs)

- Conteúdo: `queued` → `preparing` → `prepared` → `awaiting_approval` (só `approve`) → `rendering` → `rendered` | `failed`.
- Cena: `pending` → `preparing` → `prepared` → `previewed` | `awaiting_approval` → `rendering` → `rendered` | `failed`.

## Render

- Tudo por filtergraph do FFmpeg; legendas `.ass` (libass). O que o FFmpeg não faz direto é pré-renderizado (PNG ou vídeo com alpha) e entra como overlay.
- Um encode só: cada cena sai no formato final; o vídeo final é concat `-c copy`.
- Vídeo e áudio separados: duração de cada cena em quadros inteiros, vinda da narração. Trocar música refaz só áudio + mux.

## Storage

- `storage/` na raiz (local). Banco guarda só chaves relativas, nunca caminho absoluto.
- Saídas: `contents/{uid}/scenes/{NN}/...`, `contents/{uid}/transitions/NN-MM.mp4`, `generations/{uid}/output.<ext>` (avulsas, expiram).
- Assets: `assets/{fonts,music,sfx,images,videos,narrations}/`. No pedido, asset = chave; pasta vale para `type: directory`. Chave inexistente → 422. Listagem: `GET /assets?kind=&q=`.

## Banco

| Tabela | Conteúdo |
|---|---|
| `app_brands` | marca: `slug`, `defaults` (JSON), `theme` |
| `app_brand_account_youtube` / `_instagram` | contas da marca por plataforma |
| `app_api_tokens` | token Bearer (sha256) = 1 usuário + 1 marca |
| `app_contents` | conteúdo (`uid` ULID, `type`, `preview_mode`, `status`, `request`, `settings`, `video_key`, `audio_key`, `output_key`) |
| `app_content_chapters` | capítulos opcionais (agrupamento + `settings`) |
| `app_content_scenes` | cenas (`position`, `request`, `request_hash`, `resolved`, `status`, `preview_key`, `approved_at`, `output_key`) |
| `app_brand_account_*_publications` | publicações por plataforma (status próprio) |
| `app_jobs` | fila (`type`, `scene_id` ou NULL = conteúdo, `status`, `attempts`, `superseded_by`) |

- Merge de settings: defaults do sistema → `brand.defaults` → `request.settings` → `chapter.settings` → cena.
- Capítulos são opcionais; com capítulos, toda cena está em um.
- Marca não é apagada: `is_active = 0`.

## Deploy: studio (CLI do render)

- Worker chama `studio/.venv/bin/studio` se existir; senão `uv run --project studio studio` (mais lento: `uv` a cada chamada).
- No deploy, rodar `cd studio && uv sync` (cria o venv). Sem isso o worker cai no `uv run`.
- `STUDIO_BIN` no `api/.env` força um binário explícito (sem fallback).
- Cache persistente do studio: `storage/_studio_cache` (`STUDIO_CACHE_DIR`; limpeza por `STUDIO_CACHE_MAX_AGE_D` e `STUDIO_CACHE_MAX_MB`).
- Cache de TTS e Whisper fica dentro de cada conteúdo (`contents/<uid>/_cache/`) e some com ele.
