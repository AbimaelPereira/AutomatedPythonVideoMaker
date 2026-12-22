# Contrato: performance (preparo / preview / render)

## Objetivo

Reduzir tempo de preparo, preview e render sem aumentar concorrência (`WORKER_CONCURRENCY` fica como está).

## Linha de base (2026-12-22)

- `app_content_scenes` (render_ms > 1, n=1189): preview médio 11075 ms, render médio 14327 ms.
- Medir depois com a mesma query (`AVG(preview_ms)`, `AVG(render_ms)`) em conteúdos comparáveis, e `elapsed_ms` do JSON da CLI.

## Banco

- Sem migration. `preview_ms`/`render_ms` já existem (`api/app/contents/models.py:59-60`).
- Cache de TTS/Whisper fica em arquivo (`storage/_cache/`), não em tabela.

## Tarefas

### api-dev

A1. Cache de studio persistente (item 1, lado API)
- Arquivos: `api/worker/studio.py`, `api/app/core/config.py`, `api/worker/cleanup.py`.
- `run_studio` passa `--work-dir <STUDIO_CACHE_DIR>` em toda chamada (default `storage/_studio_cache`, novo setting).
- Cleanup: apagar em `_studio_cache` arquivos com mtime > `STUDIO_CACHE_MAX_AGE_D` (default 7) e, se passar de `STUDIO_CACHE_MAX_MB` (default 2048), remover os mais antigos (LRU por mtime).
- Pronto: teste confirma `--work-dir` na argv; cleanup remove só o que passou do limite; nenhum job apaga o cache de outro job em execução.

A2. STUDIO_BIN com venv direto (item 2)
- Arquivos: `api/app/core/config.py:44`, `api/worker/studio.py`, `docs/arquitetura.md` (deploy).
- Default: `<repo>/studio/.venv/bin/studio` se existir; senão `uv run --quiet --project <repo>/studio studio`.
- Env `STUDIO_BIN` explícito tem prioridade (sem fallback silencioso).
- Documentar `cd studio && uv sync` no deploy.
- Pronto: teste cobre venv presente e ausente; `test_progress_bar.py:134` continua passando.

A3. Preview em uma chamada (item 3, lado API) — depende de S2
- Arquivos: `api/worker/executors.py:75-88` (`preview`, `_scene_frame`).
- Uma chamada `studio frame` com `--scale 0.5 --t-ms <t1> --out <p1> --t-ms <t2> --out <p2> --t-ms <t3> --out <p3>`.
- `scene.preview_ms = resp["elapsed_ms"]` (uma vez). `preview_keys`/`preview_key` inalterados.
- `FAKE_STUDIO=1` mantém comportamento.
- Pronto: teste afirma 1 chamada ao `run_studio` por preview; as 3 chaves existem no storage.

A4. Plano intercalado (item 4)
- Arquivos: `api/app/jobs/plan.py` (`build_plan`, linhas 46-50), `api/tests/test_directory_fill.py`, `api/tests/test_worker.py` (asserts de ordem).
- Nova ordem: para cada cena i: `prepare_i`, `preview_i` (se preview_mode != none), `render_video_i`; depois `render_transition`, `render_audio`, `concat_video`, `mux`. Tipo `image`: `prepare_i` + `render_image_i` intercalados.
- `is_ready` não muda: prepare continua exigindo prepare de posição menor (anti-repetição de directory preservada).
- Conferir em `api/app/contents/status.py:73` que a aprovação de preview não depende da ordem do plano.
- Pronto: teste de plano cobre video com/sem preview e image; test_directory_fill verde.

A5. Cache de TTS e Whisper (item 5)
- Arquivos: `api/app/generators/tts/__init__.py` (`narrate`, `_synth`), `api/app/generators/timestamps/__init__.py` (`route`), `api/app/generators/timestamps/whisper.py` (`transcribe`).
- TTS: chave = sha256 de `{provider, voice, language_code, speaking params de cfg, text}`. Hit: copiar `_cache/tts/<sha>.<ext>` e `_cache/tts/<sha>.json` (words, duration_ms, timestamps_source) para `scene_dir`; sem chamada ao provedor. `local_file` não entra no cache. `FAKE` mantém comportamento.
- Whisper: chave = sha256 do conteúdo do áudio + `model` + `language`. Guarda palavras brutas (antes de `sanitize`) em `_cache/whisper/<sha>.json`.
- Modelo Whisper é recarregado a cada subprocess (`runner.py`). Cache de resultado elimina a maioria das chamadas; processo persistente fica fora deste escopo.
- Pronto: teste com provedor fake/mock contabiliza 1 síntese para 2 `prepare` iguais; hit devolve os mesmos `words`.

A6. Tarefa de teste da API
- Arquivos: `api/tests/test_studio_worker.py`, novos testes de cache (`api/tests/test_tts_cache.py`, `api/tests/test_studio_cache.py`).
- Pronto: `cd api && uv run pytest` verde.

### studio-dev

S1. Work dir persistente sem colisão (item 1, lado studio)
- Arquivos: `studio/studio/cli.py:194-214`, `studio/studio/context.py`, `studio/studio/ass.py:91-164` (`calibrate_scale`, `_store`), `studio/studio/audio.py:343-350` (`mix.wav`), `studio/studio/elements/counter.py:72` (`counter_{i}.ffconcat`), `studio/studio/concat.py`, `studio/studio/transition.py`.
- `--work-dir` vira raiz persistente. Cada chamada cria scratch próprio `mkdtemp(dir=<work_dir>, prefix="call-")` e apaga no `finally` (exceto `--keep-work`).
- Caches endereçados por hash (`textbox_*`, `progress_bar_*`, `text_reveal_*`, `highlight_*`, `font_scale.json`) ficam na raiz.
- Arquivos não-hash (`mix.wav`, `ducking_env.wav`, `counter_*.ffconcat`, listas de concat) vão para o scratch.
- Escrita atômica: PNG/APNG/JSON em `<nome>.tmp.<pid>` + `os.replace`. `_store` (`ass.py:159`) idem.
- Sem `--work-dir`: comportamento atual (tempdir descartável).
- Pronto: dois `studio frame` em paralelo com mesmo input não corrompem nada; `cli.py` remove o scratch; testes `test_text_box`, `test_progress_bar`, `test_text_reveal`, `test_render_scene` verdes.

S2. `studio frame` multi-instante (item 3, lado studio)
- Arquivos: `studio/studio/cli.py` (`cmd_frame`, `build_parser`), `studio/studio/graph.py` (`build_scene_graph`, `t_ms`).
- Interface (ver seção Contrato).
- Implementação preferida: 1 processo ffmpeg com N saídas (`-map` + filter_complex por saída, inputs compartilhados). Se inputs não puderem ser compartilhados, fallback: N grafos no mesmo processo Python (sem N startups de CLI/parse).
- Pronto: teste com 3 instantes gera 3 PNGs idênticos aos de 3 chamadas separadas (comparação pixel a pixel, `test_frame.py` como base); `elapsed_ms` medido: ≤ 60% de 3 chamadas separadas.

S3. Preset x264 (item 6)
- Arquivos: `studio/studio/quality.py:26` (`high`: `slow` → `medium`, crf 18 mantido).
- Atualizar `studio/tests/exact_baseline*.json` e goldens só se o teste comparar hash/bytes do encode (conferir `test_exact_render.py`). Goldens de PNG não mudam.
- Pronto: `cd studio && uv run pytest` verde; tamanho/tempo de render antes/depois registrado no relatório do qa.

## Interface da CLI nova (item 3)

```
studio frame --input - --storage-root <R> --out <P1> [--out <P2> --out <P3>] \
             [--t-ms <T1> --t-ms <T2> --t-ms <T3>] [--scale 0.5] [--work-dir <W>]
```
- `--out` e `--t-ms` repetíveis; quantidade igual. Um `--t-ms` com N `--out` = mesmo instante, N saídas (não usado).
- Sem `--t-ms` = meio da cena (comportamento atual).
- Saída (stdout, uma linha):
```json
{"ok": true, "command": "frame", "elapsed_ms": 1234,
 "frames": [{"out": "<P1>", "t_ms": 1200, "probe": {...}}, {"out": "<P2>", "t_ms": 4500, "probe": {...}}],
 "out": "<P1>", "probe": {...}}
```
- `out`/`probe` no topo = primeira saída (compatibilidade com `studio frame` atual).
- Erro: mesmo formato atual (`ok: false`, `code`, `error`, `message`). Quantidade de `--out` ≠ `--t-ms` = `invalid_input` (código 2).

## Contrato de cache (itens 1 e 5)

- Storage (`storage/`):
  - `_studio_cache/` — `--work-dir` do studio (hashes de PNG/APNG, `font_scale.json`).
  - `_cache/tts/<sha256>.{mp3,wav,...}` + `<sha256>.json` — narração e palavras.
  - `_cache/whisper/<sha256>.json` — palavras brutas do Whisper.
- Nada aqui entra em `contents/<uid>` (não é apagado pelo cleanup de conteúdo).
- Limpeza: `_studio_cache` por idade/tamanho (A1); `_cache/` por idade/tamanho com os mesmos settings de A1 (`STUDIO_CACHE_MAX_AGE_D`, `STUDIO_CACHE_MAX_MB`).

## Ordem e paralelismo

- Sem migration: db-migration não entra.
- Onda 1 (paralelo, arquivos disjuntos):
  - studio-dev: S1, S2, S3 (todos em `studio/`).
  - api-dev: A1, A2, A4, A5, A6 (todos em `api/`).
- Onda 2:
  - api-dev: A3 (depende de S2 para os testes reais; com `FAKE_STUDIO` pode ir na onda 1).
- Onda 3: qa.
- Sem conflito de arquivo entre api-dev e studio-dev. Ambos em worktree (`/feature`).

## Como o qa valida

- `cd api && uv run pytest`; `cd studio && uv run pytest`.
- Medição antes/depois (mesmo conteúdo, mesmo estado de cache frio/quente):
  - `render_ms` e `preview_ms` da query em `app_content_scenes` (média por tipo de render).
  - `elapsed_ms` de `studio frame` (1 vs 3 `--t-ms`) e de `studio render-scene` (perfil `high` antes/depois de S3).
  - Contagem de síntese TTS e chamadas Whisper em dois `prepare` do mesmo texto: esperado 1 e 0 na segunda vez.
- Critérios:
  - preview_ms médio cai ≥ 40% (fonte: 1 chamada + calibração em cache).
  - render_ms cai (S3 + cache de calibração); registrar o valor real.
  - PNG do preview idêntico ao pré-mudança (exceto quando S1 altera scratch).
  - Pico de CPU/RAM durante o worker igual ou menor (WORKER_CONCURRENCY=1 mantido).
- Entrega: merge na `main`, `git push origin main`, reinício conforme `CLAUDE.md` (api/app → API + worker + viewer; api/worker → worker; studio → nada; config mudou → API e worker).
