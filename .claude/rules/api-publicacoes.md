---
paths:
  - "api/app/publications/**"
  - "api/app/youtube_metrics/**"
  - "api/worker/{publications,publish_youtube,publish_instagram}.py"
  - "api/app/core/{clients,crypto,fakes,google,meta,publisher_client,r2}.py"
  - "api/app/cli.py"
---
# api: thumb e publicação

- Thumb = conteúdo `image` filho (`app_contents.parent_id`); `type=parent` resolvido no prepare (`app/contents/parent_ref.py`), o studio não muda. A espera pelo pai está em `ready_jobs`.
- `app/publications/` (API + máquina de estados em `state.py`; `refresh_status` chama `state.sync_content`). `approved_at` só ao entrar em `queued` (`approval=auto`) ou no release. Datetimes das publicações e `token_expires_at` são UTC.
- Worker: após cada job, `worker/publications.tick()` (`publish_youtube.py`, `publish_instagram.py`). `uploading` usa `next_attempt_at` como trava (futuro = enviando; vencida = retomar).
- YouTube não duplica: sessão resumível salva antes do 1º byte, prefixo `final:` antes do último bloco, `external_id` gravado antes de thumb/playlist. Upload em fatias: `YOUTUBE_UPLOAD_BUDGET_S` (30) por volta, `YOUTUBE_CHUNK_MB` (8); o upload ao R2 não é fatiado (segura a fila enquanto dura).
- Instagram: id novo por `POST` (`remote_id` = `<uid>-<hex>`); `remote_id` sem `sent_at` = não confirmado, cancelado no publisher (`publications/remote.py`) antes de reverter/editar/reenviar. O envio relê e renova a trava antes de cada passo. `DELETE` 409 ou resultado `failed` com "conferir no Instagram" = nunca reenviar.
- Clientes externos em `app/core/{google,meta,publisher_client,r2}.py`, escolhidos em `clients.py`; `FAKE_PUBLISHERS=1` = `fakes.py` (ligado no `conftest.py`, com chaves de teste). Nunca logar URL/token.
- Cifras (`app/core/crypto.py`): Fernet (`APP_SECRET_KEY`) no MySQL; AES-GCM (`PUBLISHER_TOKEN_KEY`) para o publisher.
- Contas: `uv run python -m app.cli youtube-connect|instagram-connect|accounts-list --brand <slug>`. Instagram pelo login do Facebook (`graph.facebook.com`): `instagram-connect --token <EAA sem expiração> --ig-user-id <id>`; sem renovação. Variáveis em `.env.example`.
