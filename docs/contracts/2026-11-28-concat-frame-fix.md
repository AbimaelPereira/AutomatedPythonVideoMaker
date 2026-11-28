# Concat v2: erro de 1 quadro (Problema 1)

## Objetivo
- `concat v2` corta exatamente `n - head - tail` quadros por cena, independente da duração da narração.

## Causa (com evidência)
- `studio/studio/concat.py` `concat_scenes`: `outpoint` = dts do keyframe em `n - tail`, escrito com `:.6f`.
- O demuxer concat mantém pacotes com `dts < outpoint`. Arredondar para 6 casas pode jogar o `outpoint` **acima** do dts real do keyframe, e aí o keyframe entra.
- Conteúdo 01M8FG2KF8ZG601QV5Q73C5DW1 (ffprobe, 30 fps):
  - Quadros: cenas 135/127/132/88, emendas 15/15/15. Esperado 120+15+97+15+102+15+73 = 437.
  - Cena 01: dts do K = 3.9333333 -> `3.933333` (arredonda para baixo) -> 120 quadros, ok.
  - Cena 02: dts do K = 3.6666667 -> `3.666667` (arredonda para cima, > dts real) -> **98** quadros (esperado 97). O último pacote da saída é o K (pts 3.733 na fonte).
  - Cena 03: 3.8333333 -> `3.833333`, ok. Cena 04: sem tail, ok.
  - Total 438: bate com o erro do job.
- Depende do arredondamento (frame `k/30` com dízima ...6667), por isso só aparece com durações não redondas.
- `inpoint`/`duration`, `junction.py`, `timeline.py`, `api/worker/studio.py`: sem culpa (head/tail/frames do `concat.json` estão corretos).

## Tarefas
### studio-dev
- Arquivo: `studio/studio/concat.py` (`concat_scenes`, `_keyframe_dts`).
- Correção: `outpoint` = dts do keyframe **menos meio quadro** (`dts_k - 0.5/fps`), escrito com `:.6f`. Fica sempre entre o dts do pacote anterior e o do K, sem depender do arredondamento.
- Aplicar a mesma margem ao `inpoint` (`head/fps - 0.5/fps`) só se o teste mostrar que é preciso. Hoje não é (o demuxer busca o keyframe em `head`).
- Manter a checagem final `pr.frames != total`.
- Testes em `studio/tests/test_concat_mux.py` (ou `test_e2e_junctions.py`):
  - Regressão sintética: 4 cenas com durações não redondas (quadros que caem em dízima ...6667 no dts do corte, ex.: 127 e 132 quadros a 30 fps, renderizadas com `--junction-frames`) + 3 emendas dissolve de 15 quadros. Exige `frames == soma esperada`.
  - Teste unitário do `concat.txt` gerado: `outpoint < dts_k` e `outpoint > dts_(k-1)` em toda cena com tail.
  - Caso real (skip se o diretório não existir): `concat.json` de `storage/contents/01M8FG2KF8ZG601QV5Q73C5DW1` -> 437 quadros.
- Pronto quando: `uv run --project studio pytest` passa (inclusive os testes novos).

### api-dev
- Nada.

### db-migration
- Nada.

## Contrato
- Sem mudança de schema, endpoints, `concat.json` ou JSON de vídeo.

## Ordem
- Só studio-dev, depois qa.

## Validação do qa
- `uv run --project studio pytest studio/tests`.
- Reprocessar os jobs `concat_video` e `mux` do conteúdo 01M8FG2KF8ZG601QV5Q73C5DW1 (reabrir via MCP `mysql` e rodar o worker; executores em `api/worker/executors.py`).
- Aceite:
  - `concat_video` termina sem erro e `video.mp4` tem 437 quadros (`ffprobe -count_packets`).
  - `mux` gera o MP4 final, com duração de vídeo e áudio dentro de 1 quadro.
