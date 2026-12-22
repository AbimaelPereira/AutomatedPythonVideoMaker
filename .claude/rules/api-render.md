---
paths:
  - "api/app/contents/**"
  - "api/app/generators/**"
  - "api/worker/{executors,studio}.py"
---
# api: prepare, geradores e resolved

## Pipeline

- `prepare` é real (`app/contents/prepare.py` + `worker/executors.py`): merge -> geradores (`app/generators/`) -> `resolved` validado (`app/contents/resolved.py`). Render: `worker/studio.py` chama a CLI do studio (`STUDIO_BIN`, default `studio/.venv/bin/studio` se existir, senão `uv run --quiet --project <raiz>/studio studio`; `--work-dir` = `STUDIO_CACHE_DIR`; `STUDIO_TIMEOUT_S`; `FAKE_STUDIO=1` = marcadores, ligado no `conftest.py`). Teste E2E real: `uv run pytest -m studio` (pula sem ffmpeg/uv).
- `FAKE_GENERATORS=1` troca todos os geradores por stubs determinísticos (os testes já ligam no `conftest.py`). Sem a flag, cada provedor exige a sua credencial.
- `.env` (todas opcionais; ver `.env.example`): `FAKE_GENERATORS`, `WHISPER_MODEL` (default `base`), `WHISPER_PYTHON`, `GOOGLE_APPLICATION_CREDENTIALS` (Google TTS e Veo), `GCP_PROJECT`, `GCP_LOCATION`, `AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY/AWS_REGION` (Polly), `GEMINI_API_KEY`, `MODELSCOPE_TOKEN`, `POLLINATIONS_API_TOKEN`, `HTML_ANIM_WORKERS`.
- Whisper e Kokoro rodam no venv isolado `api/.venv-whisper` (subprocesso, `app/generators/timestamps/runner.py`): `uv venv .venv-whisper && uv pip install --python .venv-whisper/bin/python openai-whisper 'kokoro>=0.9.4' soundfile`.
- html/icon/animated usam Playwright: `uv run playwright install chromium`. Templates html em `storage/assets/templates/html/`.
- Dedupe só dentro do conteúdo (`app/generators/dedupe.py`): hash em 2+ cenas -> `contents/{uid}/assets/{hash}.{ext}`; lock MySQL `dedupe:{uid}:{hash[:24]}`.

## Recursos do resolved

- Transições (`transitions`: mistura entre cenas + `intro`/`outro`,): catálogos espelhados em `app/contents/catalogs.py` (`TRANSITION_TYPES` = xfade + câmera, `TRANSITION_EDGE_TYPES` = só xfade para intro/outro; teste compara com `CATALOG`/`EDGE_CATALOG` de `studio/studio/fx/transitions.py` por `ast`). `flash_frames` (0..2, só conteúdo) vai ao resolved (se > 0) e ao manifest do `render_transition`. Resolved v3: `settings.transitions {type, frames, out_frames, intro?, outro?}`; o lado de entrada é derivado de `out_frames` de N−1 pelo executor. Job `render_transition`, chaves `contents/<uid>/transitions/NN-MM.mp4`.
- Motion por keyframes/counter (resolved v4,): `app/contents/{motion,motion_presets,counter}.py`; `catalogs.py` (`EASINGS`, `SCENE_MOTION_TYPES`) é comparado por `ast` com `studio/studio/fx/{easing,motion}.py` (pula se o arquivo não existe). Detalhes em `docs/api-contents.md`.
- Pós-processamento da narração (`settings.narration_fx {silence_removal, voice_fx}`,): `app/generators/narration_fx.py`, chamado em `tts.narrate` (raw -> silêncio -> voice_fx -> `narration.wav` -> timestamps). Herança marca -> request -> capítulo -> cena; proibido em `type=image` (422); nunca vai ao `resolved`. `render-scene` é só vídeo (`-an`): áudio vem de `render-audio` + `mux`. Detalhes em `docs/api-contents.md`.
- `progress_bar`: `start` do pedido (segundos/âncora) vira `start_t`; o `start` do elemento no resolved é 0. Detalhes em `docs/api-contents.md`.
- Resolved v5: elementos `text_reveal` (`reveal_t`, defaults por `unit` no prepare) e `highlight`, props de motion `reveal_x`/`reveal_y` (0..1.2, proibidas no fundo), presets `highlight_wipe`/`scan_down`. `RESOLVED_VERSION = 5`; o studio aceita 3, 4 e 5. Detalhes em `docs/api-contents.md`.
