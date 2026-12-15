# publisher/

Cloudflare Worker que publica no Instagram. Sem Telegram.

## Comandos (dentro de `publisher/`, Node >= 20.3)

- `npm install`
- `npx vitest run` — D1/R2 locais (miniflare) e Graph API simulada; sem rede.
- `npm run dry-run` — `wrangler deploy --dry-run`.
- `wrangler` fixado em 4.86.0 (as versões seguintes exigem Node 22).

## Regras

- Nunca publicar de verdade; nada de deploy, `secret put`, D1/R2 remoto sem o usuário pedir.
- Segredos só em `wrangler secret` ou `.dev.vars` (ignorado).
- Bucket R2 `general` é compartilhado: o worker só lê/apaga chaves `ig/`.

## Referências

- Contrato HTTP, cifra e comportamento: `.claude/rules/publisher-contrato.md`.
- Deploy, operação e logs: `docs/publicacao-instagram.md`.
