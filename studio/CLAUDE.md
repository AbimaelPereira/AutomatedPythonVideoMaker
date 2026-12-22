# studio/

Motor de render (arquitetura em `docs/arquitetura.md`). Só compõe e renderiza: recebe o `resolved` + arquivos já prontos no storage e grava arquivos. Sem IA, rede, banco nem import de `api/`.

## Stack

- Python 3.12 via `uv`; pydantic v2 (schema do resolved, `extra="forbid"`), Pillow (só medir fonte), FFmpeg/ffprobe do PATH (local: 4.4.2) por subprocess.
- CLI instalável: `studio` (`studio.cli:main`). stdout = uma linha JSON; stderr = log. Códigos: 0 ok, 1 interno, 2 invalid_input, 3 missing_file, 4 ffmpeg_failed, 5 unsupported.

## Comandos

- `uv sync` · `uv run pytest` (requer ffmpeg/ffprobe) · `uv run pytest --update-golden` (regrava `tests/golden/*.png`).
- `uv run studio validate --input r.json [--kind video|image]`
- `uv run studio frame --input r.json --storage-root <dir> --out x.png [--t-ms N] [--scale 0.5]`; vários quadros em 1 ffmpeg: `--out a.png --t-ms 1 --out b.png --t-ms 2` (quantidades iguais; saída com `frames: [...]`, `out`/`probe` = 1º).
- `uv run studio layout --input r.json --storage-root <dir> [--t-ms N] [--kind video|image]` (relatório de layout; não roda ffmpeg).
- Em worktree, `studio/.venv` é link para o repo principal (editable aponta para lá): rode com `UV_PROJECT_ENVIRONMENT=<pasta temporária> uv run pytest`.
- `--input -` lê JSON de stdin em todos os subcomandos (vazio/inválido -> 2); `timestamps_key` obsoleto (aceito e ignorado).
- Globais: `--work-dir`, `--keep-work`, `--ffmpeg`, `--ffprobe`. `--work-dir` = raiz persistente (caches por hash, escrita atômica); cada chamada usa um `call-*` próprio para o resto (ass, mix.wav, ffconcat) e o apaga no fim.
- Subcomandos de render: `render-scene`, `render-audio`, `render-transition`, `concat`, `mux` (`--help` em cada um).

## Regras

- `graph.py` é o único compositor; `frame` e `render-scene` usam o mesmo grafo.
- Nome fora dos catálogos (`elements.REGISTRY`, `fx/*`) ou ainda não implementado -> código 5.
- `paths.py` chave -> caminho (normpath, sem symlink; fora da raiz -> 2, inexistente -> 3).
- Cuidado: caminhos em filtros ffmpeg vão entre aspas simples (`ass.fq`); expressões de motion usam `t` (scale `eval=frame` e `crop`).
- Contagem exata de quadros (ffmpeg 4.4 perde o último quadro após `trim → setpts → fps`): cada ramo de `apply_edges` e de `transition.py` fecha com `tpad=stop_mode=clone:stop=-1,trim=end_frame=<k>`; `graph.py` (modo video) fecha `[vout]` com `setpts=N/fps/TB,tpad,trim=end_frame=n` (o `setpts` é necessário para PTS irregular após `loop`/`concat`). `cli.py` mantém a checagem `frames != n`.

<!-- Detalhe por subsistema: .claude/rules/studio-*.md (carrega ao ler os arquivos). -->
