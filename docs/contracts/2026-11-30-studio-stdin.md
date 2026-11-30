# Contrato: entrada do studio por stdin (sem JSON intermediário no storage)

## 1. Objetivo
- O worker passa `resolved`/manifests à CLI `studio` por stdin e para de gravar JSON intermediário no storage. `timestamps_key` sai do contrato (as palavras já vêm em `narration.words`).

## 2. Tarefas

### studio-dev
- `studio/studio/cli.py`
  - `_read_json(path)`: se `path == "-"`, lê `sys.stdin`; senão abre o arquivo (como hoje).
  - Todos os `--input` (linhas ~128-150: video/frame/render-scene/render-transition/render-audio/concat) aceitam `-`.
  - JSON inválido ou stdin vazio: exit 2 `invalid_input`.
- `studio/studio/schema.py:190` `RNarration.timestamps_key: str | None = None` (aceita ausente; se vier, ignora).
- `studio/studio/paths.py:28` tira `timestamps_key` da tupla de chaves verificadas (fica `key`, `audio_key`).
- Legenda/ducking continuam lendo `r.scene.narration.words` (`graph.py:131`, `audio.py:93`); nenhum código lê o arquivo de timestamps.
- Testes: um caso por subcomando com `--input -` (stdin); fixture sem `timestamps_key` validando; manter testes com `--input <path>`.
- Pronto: `uv run --project studio pytest` verde; `cat resolved.json | studio frame --input - ...` gera o PNG.

### api-dev
- `api/worker/studio.py` `run_studio(cmd, args, stdin: dict | None = None)`
  - Com `stdin`: `Popen(..., stdin=PIPE)` e `communicate(input=json.dumps(stdin, ensure_ascii=False), timeout=...)`; sem: igual a hoje.
- `api/worker/executors.py`
  - `prepare` (~l.30): não grava `resolved.json`; só `scene.resolved = resolved`.
  - Remove `_resolved_path` (~l.39); `_studio_args` sempre passa `--input -`; chamadas usam `run_studio(cmd, args, stdin=scene.resolved)`.
  - Transições (~l.112, `transitions/NN-NN.json`), timeline (~l.145, `timeline.json`), concat (~l.175, `concat.json`): manifesto vai por `stdin=manifest`, sem `storage.put` do JSON.
  - `DEBUG_DUMP_INPUT=1` (em `app/core/config.py`, default 0): grava a entrada de cada chamada em scratch local (ex.: `storage/_debug/<content_uid>/<cmd>-<scene|NN-NN>.json`), fora de `contents/`; nunca lido de volta.
- `api/app/generators/tts/__init__.py` (~l.37-74): não grava `timestamps.json`; retorno sem `timestamps_key` (mantém `timestamps_source`, `words`, etc.).
- `api/app/contents/prepare.py:356`: `narration` sem `timestamps_key`.
- `api/app/contents/resolved.py:199`: `timestamps_key: str | None = None`; `:432` tira `timestamps_key` da checagem de chaves.
- Script `api/scripts/cleanup_intermediate_json.py` (`--dry-run` default, `--apply`):
  - Apaga sob `storage/contents/**`: `resolved.json`, `timestamps.json`, `transitions/*.json`, `junctions/*.json` (manifests), `timeline.json`, `concat.json`.
  - NÃO toca `storage/assets/**` nem `*.meta`/`.meta`; não apaga mídia (mp4/png/wav/mp3/ass).
  - Lista o que apagaria/apagou e total.
- Testes: `run_studio` com stdin (FAKE e real); após prepare/render nenhum desses JSON existe no storage; `DEBUG_DUMP_INPUT=1` cria o dump; script em dry-run não apaga, `--apply` não toca assets/.meta.
- Pronto: `pytest` da api verde (FAKE_STUDIO e E2E com studio real).

## 3. Contrato
- Sem migration, sem tabela, sem endpoint novo.
- CLI: `studio <cmd> --input -|<path> --storage-root R --out O [...]`; stdin = mesmo JSON que o arquivo continha.
- JSON `resolved.scene.narration`: `{text, audio_key, timestamps_source, words[]}`; `timestamps_key` opcional/obsoleto (studio aceita e ignora).
- Códigos de saída inalterados.

## 4. Ordem
- studio-dev e api-dev em paralelo.
- E2E da api com studio real só após merge do studio (`--input -`).
- Script de limpeza roda após o merge de ambos.

## 5. QA
- `pytest` em `studio/` e `api/`.
- E2E com marca `default`: criar conteúdo, prepare, preview, render final -> vídeo gerado; `find storage/contents -name '*.json'` vazio.
- Legenda e ducking presentes no vídeo (palavras vindas de `words`).
- `DEBUG_DUMP_INPUT=1` -> dumps em `storage/_debug/`.
- Script: dry-run lista; `--apply` apaga; `storage/assets/` e `.meta` intactos (comparar contagem antes/depois).
