# publisher/

Cloudflare Worker que publica no Instagram. Contrato: `docs/contracts/2026-12-03-thumbnail-publicacoes.md` (3.8 e 4). Sem Telegram.

## Comandos (dentro de `publisher/`, Node >= 20.3)

- `npm install`
- `npx vitest run` — D1/R2 locais (miniflare) e Graph API simulada; sem rede.
- `npm run dry-run` — `wrangler deploy --dry-run`.
- `wrangler` fixado em 4.86.0 (as versões seguintes exigem Node 22).

## Regras

- Nunca publicar de verdade; nada de deploy, `secret put`, D1/R2 remoto sem o usuário pedir.
- Segredos só em `wrangler secret` ou `.dev.vars` (ignorado).
- Bucket R2 `general` é compartilhado: o worker só lê/apaga chaves `ig/`.

## Arquivos

| Arquivo | O quê |
|---|---|
| `src/api.js` | rotas HTTP |
| `src/publish.js` | cron (container → status → media_publish) |
| `src/graph.js` | cliente Graph (`GRAPH_BASE`, default `https://graph.facebook.com/v24.0`) |
| `src/crypto.js` | decifra `token_enc` |
| `migrations/` | D1 |

## Cifra `token_enc` (a API precisa reproduzir)

- AES-256-GCM, **sem AAD**.
- Chave: `TOKEN_KEY` (= `PUBLISHER_TOKEN_KEY` na API) = base64 padrão de 32 bytes.
- IV: 12 bytes aleatórios, novo a cada cifra.
- Texto claro: o access token em UTF-8.
- `token_enc` = base64 padrão (com `=`) de `IV (12) || ciphertext || tag (16)`.

```python
import base64, os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

def cifrar_token(token: str, key_b64: str) -> str:
    iv = os.urandom(12)
    ct = AESGCM(base64.b64decode(key_b64)).encrypt(iv, token.encode(), None)  # ciphertext || tag
    return base64.b64encode(iv + ct).decode()
```

Gerar a chave: `python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"`

Vetor de teste (IV fixo só para teste):

| Campo | Valor |
|---|---|
| chave | `AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=` (bytes 0..31) |
| IV | bytes 100..111 |
| token | `IGQ-token-de-teste` |
| token_enc | `ZGVmZ2hpamtsbW5vAVyPSw2GPftQTzuN9xEPjjanb2wbBvI85ImdaupaNl2h8Q==` |

## HTTP

Tudo exige `Authorization: Bearer PUBLISHER_API_KEY` (401), exceto `/m/*`. Erros: `{"error": "..."}`.

| Rota | Respostas |
|---|---|
| `PUT /accounts/{ig_user_id}` `{token_enc, expires_at}` | 204; 400 se não decifra |
| `POST /posts` `{id, ig_user_id, media_type, caption, share_to_feed, cover_offset_ms, r2_keys[], scheduled_at}` | 201 `{id, media_urls[]}`; id repetido: 200, nada muda; 400 |
| `DELETE /posts/{id}` | 204 (inclusive inexistente); 409 se publicado ou com `media_publish` já tentado (mesmo `failed`) |
| `GET /results` | até 100: `[{id, status, external_id, external_url, error, published_at}]` |
| `POST /results/ack` `{ids}` | 204; apaga só `published`/`failed` |
| `GET`/`HEAD /m/ig/...` | stream do R2, com `Range` |

Validação do `POST /posts`:
- `ig_user_id`: string numérica. `id`: `[A-Za-z0-9_-]{1,64}`.
- `r2_keys`: `ig/<id>/<arquivo>`; 1 arquivo, carousel 2..10; reels só `.mp4/.mov/.m4v`; vídeo é reconhecido pela extensão.
- `scheduled_at`: ISO **com fuso** (`Z` ou `-03:00`) ou null.

## Comportamento

- Cron de 1 min, até 10 posts, uma etapa por execução (criar container; publicar quando `FINISHED`).
- Falha: nova tentativa em 1, 5, 30, 30 min; a 5ª vira `failed`.
- Depois de tentar `media_publish`, o container nunca é recriado. Status `PUBLISHED` ou container inexistente = publicado (`external_id`/`external_url` null).
- `failed` com "conferir no Instagram antes de reenviar": pode ter publicado. `DELETE` responde 409 (não reenviar automaticamente); a linha segue em `/results` até o `ack`.
- Publicado: apaga os arquivos do R2. Story: `external_url` null.
- `DELETE` vira lápide `canceled` por 30 dias, inclusive para id desconhecido: `POST` repetido, atrasado ou concorrente não reativa.
- `POST` em id já cancelado: 200, nada é publicado; se a lápide nasceu no `DELETE`, `media_urls` vem `[]` e a mídia enviada fica para o lifecycle.
- `ack` apaga a linha; reenviar um `failed` depois do ack exige subir a mídia de novo se já expirou.

## Deploy manual (usuário)

Primeiro deploy feito em 2026-12-07 (passos abaixo só para recriar). Operação: `docs/publicacao-instagram.md`.

1. `cd publisher && npm install && npx wrangler login`
2. `npx wrangler d1 create publisher` → copiar o `database_id` para `wrangler.toml`.
3. `npx wrangler d1 migrations apply publisher --remote`
4. `npx wrangler deploy` → anotar a URL `https://publisher.<subdomínio>.workers.dev`.
5. `npx wrangler secret put PUBLISHER_API_KEY` e `npx wrangler secret put TOKEN_KEY` (mesmos valores de `api/.env`; antes disso o worker responde 401).
6. Lifecycle: `npx wrangler r2 bucket lifecycle add general expira-ig ig/ --expire-days 30`
7. Em `api/.env`: `PUBLISHER_URL` (URL do passo 4), `PUBLISHER_API_KEY`, `PUBLISHER_TOKEN_KEY`; token R2 S3 (leitura/escrita em `general`).
8. Logs: `npx wrangler tail`.
