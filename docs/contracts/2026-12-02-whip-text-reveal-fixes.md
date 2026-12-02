# Adendo: correções de whip / reveal / highlight / zoom_out (2026-12-02)

Base: `docs/contracts/2026-12-02-whip-text-reveal.md`. Vídeo de teste: `storage/contents/01M8VH4V997CDA4W7JSGQYEQEQ`.

## 1. Objetivo
- Corrigir 4 defeitos vistos no vídeo de teste, sem mudar nº de quadros, concat nem goldens que não sejam afetados.

## 2. Decisões

### 2.1 Faixas pretas (whip_*, diagonal) — `studio/studio/fx/camera.py`
- Causa: `chains` usa `color=c=black` como base; onde A e B não cobrem, fica preto.
- Decisão: base = quadro `i` de **B** (sem deslocamento, escala 1.0; na diagonal escala 1.1 para cobrir cantos), com o mesmo `dblur` (ângulo/raio) da camada B daquele quadro; se B ainda não entrou (`f.b is None`), base = quadro `i` de A com o blur de A.
- Por quê: sem cor nova no contrato, sem quadros extras; o fundo borrado na direção do movimento é lido como rastro do whip, não como "buraco".
- `color=black` só sobra como rede de segurança (nunca usado se A ou B existem).
- Nº de quadros, `plan` e campos do JSON: inalterados. `split` de `[a]`/`[b]` passa a contar também os usos de base.

### 2.2 Sliver de 1 px com reveal_x≈0 — `studio/studio/fx/motion.py` (`element_motion`, ~l.256-268)
- Causa: condição `lt(X, bx + bw*r)`; com r=0 sobra tudo em `X < bx` (margem de `softness`/rotação do raster do highlight).
- Regra nova: `r <= 0` oculta o raster inteiro; `0 < r` corta em `bx + bw*r`, e a margem esquerda (`X < bx`) só aparece se `r > 0`.
  - Expressão: `gt(r,0)*lt(X, bx+bw*r)` (idem `reveal_y` com Y/by/bh).
- Mesmo vale para v negativo (já barrado pela validação 0..1.2, mas a expressão não depende disso).

### 2.3 Highlight medido pelo texto — schema api + studio `elements/highlight.py`
- Campos novos, todos opcionais, em `VisualHighlight` (api) e no highlight do resolved (studio):
  - `text: str | None` — texto que o marca-texto cobre.
  - `font: str | None` (chave no storage), `font_size: int | None` (px).
- Regra no studio (`build`):
  - Se `text` presente: `w0 = ceil(font.getlength(text))`, `h0 = ascent + descent` (Pillow `getmetrics`); caixa = `w0+2p × h0+2p`. `placement.width` é ignorado.
  - Se `text` ausente: comportamento atual (`placement.width`, altura = largura/5). Goldens atuais intactos; highlight sobre imagem (`ResolvedImageHighlight`) não muda.
  - `text` sem `font`/`font_size` no resolved -> 2 (resolved deve vir completo).
- Regra na api (`app/contents/resolved.py` / `prepare.py`): se o pedido tem `text` e não tem `font`/`font_size`, preencher com a fonte/tamanho do texto da cena (mesmo default usado no `text_reveal`/`text_box` da marca). `version` do resolved continua 5.

### 2.4 zoom_out com resíduo de A no último quadro — `studio/studio/fx/camera.py`
- Garantia exigida (testada no `plan` e no render):
  - Quadro `T-1`: só B, `scale == 1.0`, `alpha == 1.0`, sem A (`f.a is None` ou `alpha == 0`).
  - A com `alpha == 0` e fora do grafo a partir do quadro `E-1` (já calculado; conferir que `chains` não monta camada com alpha 0 nem resto de blend).
- Se o resíduo vier do pipeline (quadro trocado no `trim`/`concat`, ou do `transition.py` usando quadros errados de A/B), corrigir lá; o critério é o teste de PSNR abaixo, não a causa suposta.

## 3. Contrato (JSON)

Highlight (pedido e resolved), campos novos opcionais:
```json
{"type": "highlight", "color": "#FFE600", "padding": 8,
 "text": "TÍTULO DA CENA", "font": "brands/default/fonts/Inter-Bold.ttf", "font_size": 72}
```
- Sem migration. Sem endpoint novo.

## 4. Tarefas

### studio-dev
- `fx/camera.py`: base = B (ou A) borrado (2.1); invariante do último quadro do zoom_out (2.4).
- `fx/motion.py`: expressão de reveal (2.2).
- `elements/highlight.py` + `schema.py`: `text`/`font`/`font_size` (2.3).
- `tests/gen_resolved.py`: fixture nova `highlight_text` (com `text`).
- Testes:
  - `test_camera.py`: zoom_out — último quadro só B (scale 1, alpha 1); whip/diagonal — nenhum quadro usa base preta.
  - `test_transition.py`: para cada whip_* e diagonal, render e checar que nenhum quadro tem faixa preta (coluna/linha de borda com média < 10). Regravar só os goldens de transição whip/diagonal (`transition_whip_right_4.png`, `transition_diagonal_6.png`).
  - `test_transition.py`: zoom_out — PSNR do último quadro vs quadro T-1 de B >= 35 dB.
  - `test_motion.py`: reveal_x=0 -> alfa 0 em todo o raster (inclusive coluna 0); reveal_x=1 sem mudança (goldens de `highlight_wipe` intactos).
  - Golden novo `highlight_text` (caixa = largura do texto + 2·padding, altura = métrica da fonte + 2·padding).
- `studio/CLAUDE.md`: atualizar bloco v5.
- Pronto: `uv run pytest` verde; goldens antigos fora os 2 de whip/diagonal sem diff.

### api-dev
- `app/contents/schemas.py` (`VisualHighlight`): `text`, `font`, `font_size` opcionais.
- `app/contents/resolved.py` / `prepare.py`: repassar; preencher `font`/`font_size` quando `text` vier sem eles.
- `tests/test_text_reveal.py` (ou `test_resolved_schema.py`): highlight com `text` gera resolved válido com fonte; sem `text` igual a hoje.
- `docs/api-contents.md`: campos novos.
- Pronto: `uv run pytest` verde.

## 5. Ordem
- api-dev e studio-dev em paralelo (contrato fixo na seção 3).
- Depois: atualizar o pedido de teste (highlight com `text` igual ao título) e re-render.

## 6. Como o qa valida
- `pytest` verde em `api/` e `studio/`.
- Re-render de `01M8VH4V997CDA4W7JSGQYEQEQ` (pedido com highlight usando `text`):
  - Extrair todos os quadros das emendas whip_*/diagonal: nenhuma faixa preta (borda sem média < 10).
  - Quadro com reveal_x=0: nenhum pixel amarelo na coluna à esquerda do texto.
  - Highlight cobre o texto com sobra = padding de cada lado (diferença ≤ 4 px na medida).
  - Último quadro do zoom_out: sem título da cena anterior (PSNR vs 1º quadro estável de B >= 35 dB).
