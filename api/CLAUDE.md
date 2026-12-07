# api/

API nova da reestruturação (ver `docs/reestruturacao.md`). FastAPI + SQLAlchemy 2.0 + MySQL, Python 3.12 via `uv`.

- Ambiente: `uv sync` · testes: `uv run pytest` · dev: `uv run uvicorn app.main:app --reload`.
- Estrutura por domínio em `app/<domínio>/{models,schemas,router,service}.py`; `app/core/` tem config, db, auth e segurança. `worker/` é o processo que consome `app_jobs`.
- Conteúdos/jobs/worker: visão geral em `docs/api-contents.md`. Worker: `uv run python -m worker [--once]`.
- Models só **mapeiam** tabelas: estrutura do banco é só via Flyway (`database/`). Nada de `create_all`. Mudou o banco → ajustar o model correspondente.
- Auth: `Authorization: Bearer <token>` de `app_api_tokens` (compara sha256). Cada token = 1 usuário + 1 marca (`CurrentPrincipal`). Criar token: `uv run python -m app.cli create-token --email ... --brand <slug>`.
- Config em `app/core/config.py` (lê `.env`: `MYSQL_HOST/PORT/USER/PASS/DBNAME`). Nunca commitar `.env`. Nesta branch `MYSQL_DBNAME=anonimo_reestruturacao`.
- Testes usam o banco da branch (lido de `database/flyway.toml`) dentro de transação desfeita no fim: nada fica gravado.

## Prepare e geradores

- `prepare` é real (`app/contents/prepare.py` + `worker/executors.py`): merge -> geradores (`app/generators/`) -> `resolved` validado (`app/contents/resolved.py`, contrato em `docs/contracts/2026-11-27-prepare-resolved.md`). Render: `worker/studio.py` chama a CLI do studio (`STUDIO_BIN`, default `uv run --quiet --project <raiz>/studio studio`; `STUDIO_TIMEOUT_S`; `FAKE_STUDIO=1` = marcadores, ligado no `conftest.py`). Teste E2E real: `uv run pytest -m studio` (pula sem ffmpeg/uv).
- `FAKE_GENERATORS=1` troca todos os geradores por stubs determinísticos (os testes já ligam no `conftest.py`). Sem a flag, cada provedor exige a sua credencial.
- `.env` (todas opcionais; ver `.env.example`): `FAKE_GENERATORS`, `WHISPER_MODEL` (default `base`), `WHISPER_PYTHON`, `GOOGLE_APPLICATION_CREDENTIALS` (Google TTS e Veo), `GCP_PROJECT`, `GCP_LOCATION`, `AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY/AWS_REGION` (Polly), `GEMINI_API_KEY`, `MODELSCOPE_TOKEN`, `POLLINATIONS_API_TOKEN`, `HTML_ANIM_WORKERS`.
- Whisper e Kokoro rodam no venv isolado `api/.venv-whisper` (subprocesso, `app/generators/timestamps/runner.py`): `uv venv .venv-whisper && uv pip install --python .venv-whisper/bin/python openai-whisper 'kokoro>=0.9.4' soundfile`.
- html/icon/animated usam Playwright: `uv run playwright install chromium`. Templates html em `storage/assets/templates/html/`.
- Transições (`transitions`: mistura entre cenas + `intro`/`outro`, contratos `2026-11-28-transitions.md` e `2026-12-02-whip-text-reveal.md`): catálogos espelhados em `app/contents/catalogs.py` (`TRANSITION_TYPES` = xfade + câmera, `TRANSITION_EDGE_TYPES` = só xfade para intro/outro; teste compara com `CATALOG`/`EDGE_CATALOG` de `studio/studio/fx/transitions.py` por `ast`). `flash_frames` (0..2, só conteúdo) vai ao resolved (se > 0) e ao manifest do `render_transition`. Resolved v3: `settings.transitions {type, frames, out_frames, intro?, outro?}`; o lado de entrada é derivado de `out_frames` de N−1 pelo executor. Job `render_transition`, chaves `contents/<uid>/transitions/NN-MM.mp4`.
- Dedupe só dentro do conteúdo (`app/generators/dedupe.py`): hash em 2+ cenas -> `contents/{uid}/assets/{hash}.{ext}`; lock MySQL `dedupe:{uid}:{hash[:24]}`.
- Motion por keyframes/counter (resolved v4, contrato `docs/contracts/2026-11-30-motion-keyframes.md`): `app/contents/{motion,motion_presets,counter}.py`; `catalogs.py` (`EASINGS`, `SCENE_MOTION_TYPES`) é comparado por `ast` com `studio/studio/fx/{easing,motion}.py` (pula se o arquivo não existe). Detalhes em `docs/api-contents.md`.
- Pós-processamento da narração (`settings.narration_fx {silence_removal, voice_fx}`, contrato `docs/contracts/2026-11-30-narration-postprocess.md`): `app/generators/narration_fx.py`, chamado em `tts.narrate` (raw -> silêncio -> voice_fx -> `narration.wav` -> timestamps). Herança marca -> request -> capítulo -> cena; proibido em `type=image` (422); nunca vai ao `resolved`. `render-scene` é só vídeo (`-an`): áudio vem de `render-audio` + `mux`. Detalhes em `docs/api-contents.md`.
- `progress_bar` (contrato `2026-12-03-progress-bar.md`, resolved segue v5): `start` do pedido (segundos/âncora) vira `start_t`; o `start` do elemento no resolved é 0. Detalhes em `docs/api-contents.md`.
- Resolved v5 (contrato `2026-12-02-whip-text-reveal.md`): elementos `text_reveal` (`reveal_t`, defaults por `unit` no prepare) e `highlight`, props de motion `reveal_x`/`reveal_y` (0..1.2, proibidas no fundo), presets `highlight_wipe`/`scan_down`. `RESOLVED_VERSION = 5`; o studio aceita 3, 4 e 5. Detalhes em `docs/api-contents.md`.
- Thumb e publicação (contrato `2026-12-03-thumbnail-publicacoes.md`; regras do pedido em `content-request.md`):
  - Thumb = conteúdo `image` filho (`app_contents.parent_id`); `type=parent` resolvido no prepare (`app/contents/parent_ref.py`), o studio não muda. A espera pelo pai está em `ready_jobs`.
  - `app/publications/` (API + máquina de estados em `state.py`; `refresh_status` chama `state.sync_content`). `approved_at` só ao entrar em `queued` (`approval=auto`) ou no release. Datetimes das publicações e `token_expires_at` são UTC.
  - Worker: após cada job, `worker/publications.tick()` (`publish_youtube.py`, `publish_instagram.py`). `uploading` usa `next_attempt_at` como trava (futuro = enviando; vencida = retomar).
  - YouTube não duplica: sessão resumível salva antes do 1º byte, prefixo `final:` antes do último bloco, `external_id` gravado antes de thumb/playlist. Upload em fatias: `YOUTUBE_UPLOAD_BUDGET_S` (30) por volta, `YOUTUBE_CHUNK_MB` (8); o upload ao R2 não é fatiado (segura a fila enquanto dura).
  - Instagram: id novo por `POST` (`remote_id` = `<uid>-<hex>`); `remote_id` sem `sent_at` = não confirmado, cancelado no publisher (`publications/remote.py`) antes de reverter/editar/reenviar. O envio relê e renova a trava antes de cada passo. `DELETE` 409 ou resultado `failed` com "conferir no Instagram" = nunca reenviar.
  - Clientes externos em `app/core/{google,meta,publisher_client,r2}.py`, escolhidos em `clients.py`; `FAKE_PUBLISHERS=1` = `fakes.py` (ligado no `conftest.py`, com chaves de teste). Nunca logar URL/token.
  - Cifras (`app/core/crypto.py`): Fernet (`APP_SECRET_KEY`) no MySQL; AES-GCM (`PUBLISHER_TOKEN_KEY`) para o publisher.
  - Contas: `uv run python -m app.cli youtube-connect|instagram-connect|accounts-list --brand <slug>`. Instagram pelo login do Facebook (`graph.facebook.com`): `instagram-connect --token <EAA sem expiração> --ig-user-id <id>`; sem renovação. Variáveis em `.env.example`.
