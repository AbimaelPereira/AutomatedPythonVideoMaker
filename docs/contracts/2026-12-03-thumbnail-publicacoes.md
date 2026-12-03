# Thumbnail filha + publicação YouTube/Instagram

## 1. Objetivo
- Thumb = conteúdo `image` filho de um `video`, reaproveitando os arquivos do pai.
- Publicar no YouTube (worker local) e no Instagram (Cloudflare Worker `publisher/`), com aprovação, agenda e sincronização.

## 2. Tarefas por agente

### db-migration
- `database/migrations/V202612031000__add_parent_id_to_app_contents.sql`
- `V202612031001__create_app_brand_account_youtube_publications.sql`
- `V202612031002__create_app_brand_account_instagram_publications.sql`
- `V202612031003__account_tokens_encrypted.sql` (ajustes nas contas, ver 3.1)
- `V202612031004__add_approval_to_publications.sql` (coluna `approval` nas duas tabelas de publicação)
- Pronto: `./database/flyway.sh migrate` ok em `anonimo_reestruturacao`; `SHOW CREATE TABLE` igual ao 3.1.

### api-dev (depende do db-migration)
- Thumb: `api/app/contents/schemas.py`, `service.py`, `prepare.py`, `models.py`, `api/app/jobs/plan.py`, `api/worker/loop.py`.
- Publicações: novo pacote `api/app/publications/` (`models.py`, `schemas.py`, `service.py`, `router.py`), registrar em `api/app/main.py`.
- Worker local: `api/worker/publish_youtube.py`, `api/worker/publish_instagram.py` (cliente do `publisher/`), chamada no laço de `api/worker/loop.py`.
- Contas/tokens: `api/app/core/crypto.py` (Fernet), comandos novos em `api/app/cli.py`.
- R2: `api/app/core/r2.py` (boto3 S3) + variáveis em `api/.env.example`.
- Clientes externos atrás de interfaces com fake (`FAKE_PUBLISHERS=1`), como `FAKE_STUDIO`.
- Pronto: testes novos em `api/tests/` (marca `default`, sem rede) passam junto com os atuais.

### publisher-dev (pode começar em paralelo; só depende deste contrato)
- Módulo novo `publisher/`: `CLAUDE.md`, `wrangler.toml`, `src/index.js`, `migrations/0001_init.sql` (D1), `test/` (vitest + Graph API simulada), `package.json`.
- Base de código: fluxo já testado em `.../Lojão Preço Caído/desenvolvimento/worker/src/index.js` (container → status → media_publish, sem duplicar). Sem Telegram.
- Pronto: `npx vitest` passa; `wrangler deploy --dry-run` ok. Sem deploy real.

### studio-dev
- Não precisa. A API transforma a referência ao pai em imagem comum no `resolved` (ver 3.4).

### qa
- Ver seção 5.

## 3. Contrato

### 3.1 Banco (SQL esperado)

```sql
-- V202612031000
ALTER TABLE app_contents
  ADD COLUMN parent_id int NULL COMMENT 'Conteúdo pai (thumb image -> video). 1 nível, mesma marca.' AFTER brand_id,
  ADD KEY app_contents_parent_id_idx (parent_id),
  ADD CONSTRAINT app_contents_parent_id_fkey FOREIGN KEY (parent_id) REFERENCES app_contents (id) ON DELETE CASCADE;

-- V202612031001
-- status: waiting_content | awaiting_approval | queued | uploading | scheduled | published | failed | canceled
CREATE TABLE app_brand_account_youtube_publications (
  id int NOT NULL AUTO_INCREMENT,
  uid char(26) NOT NULL,
  account_id int NOT NULL,
  content_id int NOT NULL,
  thumbnail_content_id int NULL,
  status varchar(20) NOT NULL DEFAULT 'waiting_content',
  approval varchar(10) NOT NULL DEFAULT 'required' COMMENT 'required|auto',  -- V202612031004, após status
  scheduled_at datetime(3) NULL COMMENT 'UTC',
  approved_at datetime(3) NULL,
  published_at datetime(3) NULL,
  external_id varchar(64) NULL COMMENT 'videoId',
  external_url varchar(512) NULL,
  attempts int NOT NULL DEFAULT 0,
  next_attempt_at datetime(3) NULL COMMENT 'backoff de retry',
  error text NULL,
  title varchar(100) NOT NULL,
  description text NULL,
  tags json NULL,
  category_id varchar(10) NULL,
  privacy varchar(10) NOT NULL COMMENT 'public|unlisted|private',
  made_for_kids tinyint(1) NOT NULL DEFAULT 0,
  synthetic_media tinyint(1) NOT NULL DEFAULT 0,
  language varchar(10) NULL,
  playlist_id varchar(64) NULL,
  notify_subscribers tinyint(1) NOT NULL DEFAULT 1,
  upload_session_url text NULL COMMENT 'upload resumível em andamento',
  thumbnail_set_at datetime(3) NULL,
  last_synced_at datetime(3) NULL,
  created_at datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY app_byp_uid_key (uid),
  KEY app_byp_status_sched_idx (status, scheduled_at),
  KEY app_byp_content_idx (content_id),
  CONSTRAINT app_byp_account_fkey FOREIGN KEY (account_id) REFERENCES app_brand_account_youtube (id) ON DELETE CASCADE,
  CONSTRAINT app_byp_content_fkey FOREIGN KEY (content_id) REFERENCES app_contents (id) ON DELETE CASCADE,
  CONSTRAINT app_byp_thumb_fkey FOREIGN KEY (thumbnail_content_id) REFERENCES app_contents (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- V202612031002
CREATE TABLE app_brand_account_instagram_publications (
  -- mesmas colunas comuns (id ... error, last_synced_at, created_at, updated_at) e índices/FKs equivalentes
  -- (FK de account_id -> app_brand_account_instagram), mais:
  media_type varchar(10) NOT NULL COMMENT 'reels|image|carousel|story',
  caption varchar(2200) NULL,
  share_to_feed tinyint(1) NOT NULL DEFAULT 1,
  cover_offset_ms int NULL,
  media_urls json NULL COMMENT 'URLs servidas pelo publisher (preenchido no envio)',
  remote_id varchar(64) NULL COMMENT 'id da linha no D1',
  sent_at datetime(3) NULL COMMENT 'enviado ao publisher'
);

-- V202612031003
ALTER TABLE app_brand_account_youtube
  MODIFY access_token text NULL COMMENT 'criptografado (Fernet, APP_SECRET_KEY)',
  MODIFY refresh_token text NULL COMMENT 'criptografado (Fernet, APP_SECRET_KEY)';
ALTER TABLE app_brand_account_instagram
  MODIFY access_token text NULL COMMENT 'criptografado (Fernet, APP_SECRET_KEY)',
  ADD COLUMN token_refreshed_at datetime(3) NULL,
  ADD COLUMN publisher_synced_at datetime(3) NULL COMMENT 'última vez que o token foi enviado ao publisher';
```

### 3.2 Pedido do conteúdo (`POST /contents`) — campos novos

```json
{
  "type": "video",
  "parent_uid": null,
  "thumbnail": { "output": {...}, "scenes": [ { ...1 cena... } ] },
  "publish": {
    "approval": "required",
    "youtube":   { "account_id": 1, "scheduled_at": "2026-12-10T15:00:00Z", "title": "...", "description": "...",
                   "tags": [], "category_id": "22", "privacy": "public", "made_for_kids": false,
                   "synthetic_media": true, "language": "pt", "playlist_id": null, "notify_subscribers": true,
                   "thumbnail": "auto" },
    "instagram": { "account_id": 1, "media_type": "reels", "caption": "...", "scheduled_at": null,
                   "share_to_feed": true, "cover_offset_ms": 0 }
  }
}
```
- `parent_uid`: só com `type=image`; pai deve ser `video` da mesma marca e sem pai. Senão 422.
- `type=image` com `parent_uid`: exatamente 1 cena, senão 422.
- `thumbnail`: só com `type=video`; cria filho (`title` = `"<título> (thumb)"`, `type=image`). Resposta ganha `"thumbnail_uid"`.
- `publish.*.account_id`: conta ativa da mesma marca, senão 422. Omitido: única conta ativa da marca; se houver 0 ou 2+, 422.
- `youtube.thumbnail`: `"auto"` (= filho criado pelo campo `thumbnail`), um `uid` de filho image, ou `null`.
- `privacy` omitido: `default_privacy` da conta.
- Regras: `reels` exige `video`; `image`/`story` com image exige 1 cena; `carousel` exige image com 2..10 cenas. Violação: 422.

### 3.3 Referência ao pai (cena da thumb)
- Em `background.visual` e em `visual_elements[]`:
  `{"type":"parent","scene":N,"asset":"background"|"element","index":i,"at":s}`
- `scene`: posição da cena no pai (mesma numeração de `PUT /scenes/{position}`).
- `index`: 0-based, obrigatório só com `asset=element`. `at`: só se o asset for vídeo; default 0.
- Posição/tamanho/placement: campos normais do elemento na thumb. Sem animação (motion/transição ignorados ou 422 — ver decisões).
- Fonte aceita: image/ai/remote_asset/html/icon → mesmo arquivo; video → quadro em `at`; directory → 1º arquivo sorteado do pai.
- color/text_box/highlight/text_reveal/progress_bar/counter → 422. Cena/index inexistente → 422 (no POST, se o pai já tem o pedido).

### 3.4 Execução da thumb (API)
- `prepare` da thumb: se a cena do pai ainda não tem o asset pronto, o job volta a `pending` sem contar tentativa (status do conteúdo: `queued`).
- Com o asset pronto: troca a referência por `{"type":"image","source":<key>}`; vídeo vira quadro extraído com ffmpeg em `storage/.../thumb_frames/`.
- `resolved` final = image comum. Studio sem mudança.
- Refazer o pai não refaz a thumb. Refazer a thumb usa os arquivos atuais do pai.
- `DELETE` do pai: FK `ON DELETE CASCADE` apaga os filhos.

### 3.5 Endpoints de publicação (auth atual por token de marca)

| Método | Rota | Request | Response |
|---|---|---|---|
| POST | `/contents/{uid}/publications/youtube` | mesmo objeto de `publish.youtube` + `approval` | 201 `Publication` |
| POST | `/contents/{uid}/publications/instagram` | mesmo objeto de `publish.instagram` + `approval` | 201 `Publication` |
| GET | `/contents/{uid}/publications` | — | `{"youtube":[Publication],"instagram":[Publication]}` |
| PATCH | `/contents/{uid}/publications/{network}/{pub_uid}` | campos editáveis | `Publication`; só em `waiting_content`/`awaiting_approval`/`queued` com `scheduled_at` futuro e não enviado; senão 409 |
| POST | `/contents/{uid}/publications/{network}/{pub_uid}/cancel` | — | `Publication`; status `canceled`; IG já enviado: pede `DELETE` no publisher; YouTube já subido: 409 |
| POST | `/contents/{uid}/release` | `{"publications":[uid]?}` (vazio = todas) | `{"youtube":[...],"instagram":[...]}`; libera publicações em `awaiting_approval` (grava `approved_at`). Conteúdo não `rendered`: 409 |

- `Publication`: `uid, network, account_id, content_uid, thumbnail_uid, status, approval, scheduled_at, approved_at, published_at, external_id, external_url, attempts, error` + campos da rede.
- `/approve` existente (preview) não muda.
- Alterar antes de liberar: PATCH na publicação; conteúdo pelo `PUT /contents/{uid}/scenes/{position}` existente. Se o conteúdo voltar a renderizar, publicações não enviadas voltam a `waiting_content` (mantendo `approved_at` apagado se `approval=required`).
- `GET /contents/{uid}` ganha `parent_uid`, `children` (uids) e `publications` (resumo: network, uid, status).

### 3.6 Máquina de estados
- Criação: `waiting_content`.
- Conteúdo `rendered` (e thumb, se houver, `rendered`): → `awaiting_approval` (required) ou `queued` (auto, grava `approved_at`).
- `release`: `awaiting_approval` → `queued`.
- Worker pega `queued` (com `next_attempt_at` vencido) → `uploading`.
- YouTube: `scheduled_at` futuro → sobe `private` + `publishAt` → `scheduled`; sem data ou passada → privacidade pedida → `published`.
- Instagram: envia ao publisher → `scheduled`; resultado do publisher → `published`/`failed`.
- Erro: `attempts+1`, backoff (1, 5, 30 min); após 5 → `failed`. `canceled` é final.
- YouTube com `external_id` (vídeo já enviado): falha de thumbnail/playlist (tentativas esgotadas ou conta desconectada) não vira `failed`; segue para `scheduled`/`published`, com a falha em `error` como aviso (`aviso: ...`).
- Instagram com envio não confirmado (`remote_id` sem `sent_at`): re-render volta a `waiting_content` (inclusive durante o envio) e só sai dele depois do `DELETE /posts/{remote_id}`; PATCH e retry também cancelam antes. 409 no `DELETE` = publicado, em publicação ou `failed` depois de tentar `media_publish`: `scheduled`, aguarda o resultado, sem reenviar (PATCH responde 409). Falha no `DELETE`: nada é reenviado (PATCH 502).
- Resultado `failed` com "conferir no Instagram" no erro (pode ter publicado): a publicação fica `failed` com esse aviso, também se estava em `waiting_content`; nunca é reenviada automaticamente (reenviar = criar outra publicação). Sem esse trecho, em `waiting_content`, segue para o novo envio.
- Cancelar no Instagram: antes de conhecer o resultado, vale a resposta do `DELETE` (409 -> 409, aguardar). `failed` com resultado já recebido: cancela só na API (mantém `error`) e tenta o `ack` (falha ignorada).

### 3.7 Worker local (api/worker)
- Mesmo processo do laço atual; a cada volta, após jobs: `publications.tick()`.
- YouTube: upload resumível (`upload_session_url` salvo para retomar), depois `thumbnails.set` (JPEG ≤ 2 MB; recomprimir se passar), `playlistItems.insert` se `playlist_id`. `scheduled` → `published`: checa `videos.list` após `publishAt` e grava `published_at`.
- Instagram: só envia ao publisher quando `scheduled_at` ≤ agora + `PUBLISHER_WINDOW_DAYS` (default 7). Até lá fica `queued`.
- Envio IG: cada `POST /posts` usa um id novo `<pub_uid>-<12 hex>` (gravado em `remote_id`); sobe arquivos ao R2 (`ig/<remote_id>/<n>.<ext>`) via S3 API e chama o publisher. `/results` é casado por `remote_id`.
- Antes de cada arquivo e do `POST`, o worker relê a publicação e renova a trava; cancelada, refeita ou retomada no meio: não envia (POST já feito é cancelado).
- YouTube: falha depois do upload segue a regra de aviso do 3.6.
- Sync: `GET /results` → grava status/`external_id`/`external_url`/`error` → `POST /results/ack` (publisher apaga a linha).

### 3.8 publisher/ (Cloudflare Worker)
- `wrangler.toml`: `name="publisher"`, R2 binding `R2` → `general`, D1 binding `DB` → `publisher`, cron `* * * * *`, `workers_dev=true` (rotas HTTP necessárias para Graph baixar a mídia e para a API).
- Segredos (`wrangler secret put`): `PUBLISHER_API_KEY` (Bearer da API), `TOKEN_KEY` (AES-GCM 256, base64).
- D1:
```sql
CREATE TABLE accounts (ig_user_id TEXT PRIMARY KEY, token_enc TEXT NOT NULL, expires_at TEXT, updated_at TEXT NOT NULL);
CREATE TABLE posts (
  id TEXT PRIMARY KEY,            -- pub_uid da API (idempotente)
  ig_user_id TEXT NOT NULL,
  media_type TEXT NOT NULL,       -- reels|image|carousel|story
  caption TEXT, share_to_feed INTEGER, cover_offset_ms INTEGER,
  r2_keys TEXT NOT NULL,          -- JSON
  scheduled_at TEXT,              -- UTC ISO; null = já
  status TEXT NOT NULL,           -- pending|processing|published|failed|canceled
  container_id TEXT, children_ids TEXT, published_flag INTEGER DEFAULT 0,
  attempts INTEGER DEFAULT 0, next_attempt_at TEXT,
  external_id TEXT, external_url TEXT, error TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
```
- Rotas (todas exceto `/m/*` exigem `Authorization: Bearer PUBLISHER_API_KEY`):
  - `PUT /accounts/{ig_user_id}` `{token_enc, expires_at}` → 204. `token_enc` = AES-GCM com `TOKEN_KEY` (cifrado na API).
  - `POST /posts` `{id, ig_user_id, media_type, caption, share_to_feed, cover_offset_ms, r2_keys[], scheduled_at}` → 201 `{id, media_urls[]}`; repetir mesmo `id` → 200 sem duplicar.
  - `DELETE /posts/{id}` → 204 (só se não publicado; apaga R2). 409 se publicado, em publicação ou `failed` depois de tentar `media_publish`.
  - `GET /results` → `[{id, status, external_id, external_url, error, published_at}]` (só `published`/`failed`).
  - `POST /results/ack` `{ids:[]}` → apaga linhas.
  - `GET /m/{r2_key}` → stream do R2 (chave com uid não adivinhável) para a Graph API.
- Cron: posts `pending` com `scheduled_at` ≤ agora → container (reels/image/story/carousel com filhos) → status FINISHED → `media_publish` → busca `permalink` → `published`; apaga arquivos do R2. Retry com `next_attempt_at`; `published_flag` + checagem do container evitam post duplicado (mesma lógica do código de referência).
- Lifecycle do R2: prefixo `ig/` expira em 30 dias (garantia).
- Story: Graph não retorna permalink útil e some em 24h; gravar `external_id` e `external_url` = null.

## 4. Tokens e chaves

| Item | Onde fica | Vai ao Cloudflare? |
|---|---|---|
| Google OAuth client (id/secret) | `api/.env`: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` | Não |
| Tokens YouTube por conta | `app_brand_account_youtube.access_token/refresh_token` cifrados | Não |
| App Meta (id/secret) | `api/.env`: `META_APP_ID`, `META_APP_SECRET` | Não |
| Token IG por conta (long-lived 60 dias) | `app_brand_account_instagram.access_token` cifrado | Sim, cifrado em D1 `accounts` |
| Chave de cifra no MySQL | `api/.env`: `APP_SECRET_KEY` (Fernet) | Não |
| Chave de cifra no D1 | `api/.env`: `PUBLISHER_TOKEN_KEY` = segredo `TOKEN_KEY` do Worker | Sim (secret) |
| Acesso API → Worker | `api/.env`: `PUBLISHER_URL`, `PUBLISHER_API_KEY` = segredo do Worker | Sim (secret) |
| R2 S3 | `api/.env`: `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET=general` | — |

- `api/.env.example`: todas acima comentadas, sem valor; `FAKE_PUBLISHERS=0`, `PUBLISHER_WINDOW_DAYS=7`.
- Renovação YouTube: worker local usa refresh_token quando `token_expires_at` < agora+5 min. `invalid_grant` → conta `is_active=0`, publicações `failed` com erro "reconectar conta".
- Renovação IG: worker local, 1x/dia, renova se faltarem < 15 dias (`refresh_access_token`), grava e reenvia ao publisher (`PUT /accounts`). Expirado → publicações `failed` "reconectar conta".
- Conectar conta (CLI em `api/app/cli.py`):
  - `uv run python -m app.cli youtube-connect --brand default` → abre o fluxo OAuth (loopback local, escopos `youtube.upload` + `youtube`), lê o canal, grava/atualiza a conta.
  - `uv run python -m app.cli instagram-connect --brand default --token <curto>` → troca por long-lived, lê `ig_user_id`/username, grava e envia ao publisher.
  - `... accounts-list --brand default`.
- Passos manuais do usuário:
  1. Google Cloud: OAuth client tipo "Desktop", YouTube Data API ativada, usuário de teste/app publicado; copiar id/secret para `api/.env`.
  2. Meta: app com Instagram Graph (permissões `instagram_business_basic`, `instagram_business_content_publish`); gerar token curto; id/secret no `api/.env`.
  3. Cloudflare: criar token R2 (leitura/escrita em `general`) → `api/.env`; `wrangler d1 create publisher`; `wrangler d1 migrations apply`; `wrangler secret put PUBLISHER_API_KEY` e `TOKEN_KEY`; lifecycle `ig/` 30 dias; `wrangler deploy`.
  4. Gerar `APP_SECRET_KEY`, `PUBLISHER_API_KEY`, `PUBLISHER_TOKEN_KEY` localmente e colocar em `api/.env`.
  5. Rodar os comandos `*-connect`.

## 5. Ordem / dependências
- Paralelo: `db-migration` e `publisher-dev`.
- Depois do db: `api-dev`.
- `qa` no fim (API com fakes + testes do publisher).
- Deploy do publisher e passos manuais: usuário, depois do qa.

## 6. Como o qa valida
- `cd database && ./flyway.sh migrate` sem erro; `SHOW CREATE TABLE` das 3 tabelas.
- `cd api && FAKE_STUDIO=1 FAKE_GENERATORS=1 FAKE_PUBLISHERS=1 uv run pytest` verde. Casos mínimos:
  - thumb com 2 cenas → 422; image comum com N cenas → ok; `parent_uid` de outra marca/não-video → 422.
  - `thumbnail` no POST do vídeo cria filho; vários filhos permitidos.
  - ref `parent` a vídeo vira quadro; a directory usa o mesmo arquivo; a text_box → 422; index inexistente → 422.
  - thumb espera o pai (job volta a pending sem tentativa); refazer o pai não refaz a thumb; apagar pai apaga filhos.
  - fluxo de status: waiting_content → awaiting_approval → release → queued → uploading → scheduled/published.
  - YouTube fake: com data futura sobe `private`+`publishAt`; sem data, privacidade pedida; thumb > 2 MB recomprimida.
  - IG: fora da janela não envia; dentro envia; resultados sincronizados e ack chamado.
  - regras: reels com image → 422; carousel com 1 ou 11 cenas → 422; conta de outra marca → 422.
  - cancelar e PATCH após upload → 409.
- `cd publisher && npx vitest`: idempotência de `POST /posts`, publish que retorna erro mas publicou não duplica, R2 apagado após publicar, auth obrigatória, carousel com filhos.
- Nenhuma chamada de rede real (fakes/mocks).

## 7. Decisões assumidas
- Liberação do conteúdo pronto = `POST /contents/{uid}/release` (nome novo para não confundir com `/approve` de preview).
- Thumb: campos de animação (motion, transição) na cena da thumb → 422.
- Studio não muda: ref ao pai resolvida na API.
- Mídia IG servida por rota do Worker (`/m/*`), bucket fica privado.
- API sobe ao R2 direto via S3 (sem limite de corpo do Worker).
- Janela de envio ao publisher: 7 dias.
- Tokens cifrados no MySQL (Fernet) e no D1 (AES-GCM com chave separada).
- Retry: 5 tentativas, backoff 1/5/30 min.
- `account_id` omitido = única conta ativa da marca.

## 8. Perguntas que bloqueiam
- Nenhuma.
- A confirmar na implementação (não bloqueia): link de story da Graph API.
