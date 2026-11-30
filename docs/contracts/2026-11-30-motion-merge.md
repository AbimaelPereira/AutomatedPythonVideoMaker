# Motion: mescla de ações na mesma prop

## 1. Objetivo
- Corrigir a mescla de 2+ ações que animam a mesma prop (`api/app/contents/motion.py` `resolve`): nenhuma ação perde keyframes fora da janela da outra. Só API; resolved v4 inalterado.

## 2. Diagnóstico
- Local: `api/app/contents/motion.py:448-455` (loop de mescla em `resolve`):
  ```python
  for first, keys, lp in sorted(items, key=lambda x: x[0]):
      merged = [k for k in merged if k["t"] < first] + keys
  ```
- Regra atual = "a mais tardia (pelo 1º keyframe) vence do seu início até o fim da cena". Perdas:
  - P1: A (track explícita `x` 0..4 s) + B (`shake`/`punch` em 2 s, 0.3 s): keys de A em t >= 2 s somem; depois de 2.3 s fica o último valor de B (A não volta).
  - P2: A contém B inteira (`ken_burns_in` 0..D + `punch` em `zoom` no meio): o resto do ken burns some; zoom congela após o punch.
  - P3: `hold:false` de A: o keyframe de retorno à base (+1 ms) some se B começa antes dele.
  - P4: `loop` de A (`loop.from = início de A`, `to = D`): keys de B dentro da janela são remapeados por `mod` no studio (`studio/studio/fx/motion.py` `track_expr`) e nunca são alcançados; B não aparece.
  - P5: a ordem é pelo 1º keyframe, não pela declaração; empate = declaração (sort estável). Ok, só documentar.
- Contrato `2026-11-30-motion-keyframes.md`: 3.5 só diz "mesclar por prop"; "ação vence por propriedade" vale para preset x `tracks` **dentro** da mesma ação. Não há regra para ações diferentes; `docs/api-contents.md:84` documenta o comportamento atual ("vence a partir do seu início").

## 3. Contrato

### 3.1 Regra nova (substitui "vence a partir do seu início")
- Janela de uma ação na prop = `[t do 1º key, t do último key]` (já com `hold:false` e stagger; antes do clamp).
- Ordenar por `(t do 1º key, índice de declaração)`.
- Mescla (override por janela): ao aplicar B sobre o acumulado M:
  `M = [k em M com t < B.first] + B.keys + [k em M com t > B.last]`.
- Efeito: B vence só dentro da sua janela; depois dela, a track anterior continua a partir do seu próximo keyframe (interpolação do último key de B até esse key, com o `ease` do último key de B).
- `hold` da ação posterior: `hold` (default true) só segura até o próximo keyframe de outra ação na mesma prop; sem keys depois, segura até o fim (igual hoje).
- Sem amostragem numérica pela API (valores com unidade `"10%"`/`"5vw"` passam intactos).

### 3.2 Loop
- Ação A com `loop` e ação B posterior na mesma prop com `B.first > A.first`: `loop.to = B.first` (era `D`). Após `to`, t normal (semântica atual do studio, contrato 3.2).
- Ação anterior com key depois de `loop.from`, ou ação posterior com `first <= loop.from <= last` -> 422 `{path}.tracks.{prop}: ação sobrepõe o loop`. Ação anterior que termina exatamente em `loop.from` é aceita.
- Duas ações com loop na mesma prop: 422, mesmo sequenciais (o resolved só tem 1 `loop` por track).

### 3.3 Limites
- 24 keys/track: contado após a mescla (como hoje); keys de A dentro da janela de B não contam.
- Clamp/dedupe em `[0, D]`: inalterado (`motion.py:456-462`).

### 3.4 Schema / endpoints / banco
- Resolved: sem mudança (v4). Pedido: sem campo novo. Endpoints: nenhum. Migration: nenhuma.

## 4. Tarefas

### api-dev
- Arquivos: `api/app/contents/motion.py` (mescla em `resolve`; `segs` guarda `(first, last, idx, keys, lp)`; corte de `loop.to`), `docs/api-contents.md:84` (texto da regra), `docs/contracts/2026-11-30-motion-keyframes.md` 3.5 (remeter a este contrato), `docs/reestruturacao.md` (tirar o item de "Problemas abertos").
- Testes em `api/tests/test_motion.py` (marca `default` onde houver banco):
  - P1: track `x` `[[0,0],[2,50],[4,0]]` + `punch`/`shake` em 3.0 -> keys de A em 0, 2 presentes; keys de B; key de A em 4 presente.
  - P2: `ken_burns_in` + `punch` em zoom no meio -> último key = valor final do ken burns em D.
  - P3: A `hold:false` termina antes de B começar -> retorno à base presente.
  - P4: `float` com loop em 1 s + `fade_out`/track em `y` em 5 s -> `loop.to == 5.0`, keys de B presentes.
  - B sobrepondo início do loop -> 422.
  - Empate de início: declaração posterior vence.
  - Regressão: ações em props distintas e ação única: resolved idêntico ao atual.
- Pronto: `cd api && uv run pytest` verde; `studio validate` aceita o resolved dos casos.

### studio-dev / db-migration
- Não participam.

## 5. Ordem
- Só `api-dev`. Sem dependências.

## 6. QA
- `cd api && uv run pytest`; `uv run pytest -m studio`.
- Conteúdo na marca `default`: elemento com track `x` explícita 0..4 s + `shake` em 2 s; cena com `ken_burns_in` + track `zoom` curta no meio; elemento `float` (loop) + `fade_out` posterior.
- Conferir no resolved (job `prepare`) os keys esperados; `studio frame --t-ms` antes, dentro e depois da janela da 2ª ação: depois da janela o elemento segue a 1ª track (não congela).
