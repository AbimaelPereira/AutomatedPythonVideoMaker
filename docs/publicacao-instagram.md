# Publicação no Instagram

No ar desde 2026-12-07. Testado com um Reels real (marca `lojao-preco-caido`).

## Fluxo

1. A API cria a publicação (`POST /contents/{uid}/publications/instagram`).
2. O worker local (`uv run python -m worker`) sobe a mídia ao R2 e agenda no publisher.
3. O publisher (cron de 1 min) publica na hora marcada.
4. O worker local busca o resultado (`GET /results`, no máximo 1x/min), grava no MySQL e confirma (`ack`).

O post agendado sai com o computador desligado; o resultado espera no D1.
O worker local só envia ao publisher o que está a até `PUBLISHER_WINDOW_DAYS` (7) da data.

## Onde cada coisa fica

| O quê | Onde |
|---|---|
| Worker | Cloudflare Worker `publisher` (URL em `PUBLISHER_URL`) |
| Fila e token cifrado | D1 `publisher` |
| Mídia temporária | R2 `general`, prefixo `ig/` (apagada ao publicar; expira em 30 dias) |
| Conta | `app_brand_account_instagram` |
| Resultado | `app_brand_account_instagram_publications`: `status`, `external_id`, `external_url`, `published_at`, `error` |

`external_url` fica vazio em story, quando a consulta do link falha ou quando a publicação é confirmada depois de um erro (aí `external_id` também).

## Configuração (`api/.env`)

| Variável | Origem |
|---|---|
| `PUBLISHER_URL` | impressa pelo `wrangler deploy` |
| `PUBLISHER_API_KEY` | gerada localmente; = segredo `PUBLISHER_API_KEY` do Worker |
| `PUBLISHER_TOKEN_KEY` | gerada localmente (32 bytes em base64); = segredo `TOKEN_KEY` do Worker |
| `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` | token R2 com leitura e escrita em `general` |
| `R2_BUCKET` | `general` |

Não há `META_APP_ID` nem `META_APP_SECRET`.

## Conectar uma conta

Login do Facebook (`graph.facebook.com`), com token `EAA` **sem expiração**. Tokens `IG` (Instagram Login) não servem.

1. Em https://developers.facebook.com/apps, no app com o caso de uso do Instagram, abrir a configuração da API com **login unificado**.
2. A configuração precisa de `instagram_basic` e `instagram_content_publish`, com expiração "Nunca".
3. Em "Gerar tokens de acesso", gerar o token da conta. O número abaixo do nome é o `ig_user_id`.
4. Em `api/`, sem deixar o token no histórico:

```bash
read -rsp "Token EAA: " IG_TOKEN; echo
uv run python -m app.cli instagram-connect --brand <slug> --ig-user-id <id> --token "$IG_TOKEN"
unset IG_TOKEN
```

Conferir: `uv run python -m app.cli accounts-list --brand <slug>`.

O token não é renovado. Se for revogado, o erro só aparece na publicação: gerar outro e conectar de novo.

## Atualizar o Worker

Em `publisher/`:

```bash
npx vitest run
npx wrangler deploy
npx wrangler d1 migrations apply publisher --remote   # só se houver migration nova (antes do deploy)
npx wrangler tail                                     # logs
```

## Limites conhecidos

- Testado apenas Reels fora do feed. Imagem, carrossel, story e agendamento futuro não foram testados contra a Meta.
- Apagar um post publicado é manual, pelo app do Instagram.

## Recriar o publisher do zero (usuário)

Primeiro deploy feito em 2026-12-07 (passos abaixo só para recriar). Operação: `docs/publicacao-instagram.md`.

1. `cd publisher && npm install && npx wrangler login`
2. `npx wrangler d1 create publisher` → copiar o `database_id` para `wrangler.toml`.
3. `npx wrangler d1 migrations apply publisher --remote`
4. `npx wrangler deploy` → anotar a URL `https://publisher.<subdomínio>.workers.dev`.
5. `npx wrangler secret put PUBLISHER_API_KEY` e `npx wrangler secret put TOKEN_KEY` (mesmos valores de `api/.env`; antes disso o worker responde 401).
6. Lifecycle: `npx wrangler r2 bucket lifecycle add general expira-ig ig/ --expire-days 30`
7. Em `api/.env`: `PUBLISHER_URL` (URL do passo 4), `PUBLISHER_API_KEY`, `PUBLISHER_TOKEN_KEY`; token R2 S3 (leitura/escrita em `general`).
8. Logs: `npx wrangler tail`.
