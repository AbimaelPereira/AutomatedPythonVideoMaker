# text-limits-layout-report

## 1. Objetivo
- Elementos de texto ganham limites opcionais (máx. de linhas, fonte mínima, altura máxima). Se não couber: erro claro, não fonte de 6px.
- Novo `studio layout`: diz onde cada elemento ficou e se violou limite, sem abortar. Base do futuro validador de templates (pasta `templates/` + `resolved` local; fora deste contrato).

## 2. Tarefas

### db-migration
- Nenhuma (campos vivem no JSON `request`/`resolved`).

### api-dev
- `api/app/contents/schemas.py`: campos novos em `VisualTextBox` (446), `VisualTextReveal` (470), `VisualCounter` (655) (só `min_font_size`).
- `api/app/contents/resolved.py`: mesmos campos em `_TextFields` (310), `_RevealFields`, `ResolvedCounter` (329).
- `api/app/contents/prepare.py` / `defaults.py`: só repassar (sem default; ausente = ausente).
- Erro do studio: código 2 já está em `NO_RETRY_CODES` (`api/worker/studio.py`); a mensagem `text_overflow: ...` vai para `scene.error`/job `failed` sem retry. Conferir que nada mais muda.
- Testes: request com os campos chega igual no `resolved`; valores fora da faixa -> 422.
- Pronto quando: `uv run pytest` em `api/` passa.

### studio-dev
- `studio/studio/schema.py`: campos em `_TextFields`, `_TextRevealFields`, `_CounterFields`.
- `studio/studio/errors.py`: `class TextOverflow(StudioError): code, error = 2, "text_overflow"`.
- `studio/studio/textraster.py` `_layout`: recebe `max_lines`, `min_font_size`, `max_h` (já existe); devolve também `fits: bool` e `violations: list[str]`. Sem limites = loop atual idêntico (piso 6).
- `studio/studio/elements/text_box.py`, `text_reveal.py`, `counter.py`: em render/frame, `fits=False` -> `TextOverflow`. Expor `font_size`, `lines`, `fits`, `violations` em `ElementOut.extra`.
- `studio/studio/cli.py`: subcomando `layout`.
- Novo `studio/studio/report.py` (ou dentro de `graph.py`, se mais simples): monta o relatório chamando os mesmos `build` dos elementos com `strict=False` (não aborta).
- Testes: `tests/test_text_box.py`, `test_text_reveal.py`, novo `tests/test_layout.py`; fixtures novas em `tests/gen_resolved.py`. Goldens existentes não mudam (sem `--update-golden`).
- `studio/CLAUDE.md`: linha sobre limites e `layout`.
- Pronto quando: `uv run pytest` em `studio/` passa sem regravar goldens.

## 3. Contrato

### 3.1 Campos novos (request da API, `resolved` e `studio/schema.py`, mesmos nomes)
| campo | tipo | onde | regra |
|---|---|---|---|
| `max_lines` | int 1..20, opcional | text_box, text_reveal | nº de linhas após quebra não pode passar disso |
| `min_font_size` | int 6..500, opcional, `<= font_size` | text_box, text_reveal, counter | a redução de fonte para neste valor |
| `max_height` | size opcional (`"30%"` da safe area ou px int) | text_box, text_reveal | caixa final (com padding) não passa disso; o limite atual (altura da safe area) continua valendo |
- `highlight` fica de fora: com `text` a fonte é fixa e não reduz (nada a limitar). Reavaliar no validador.
- `min_font_size > font_size` -> API 422; studio 2 (`invalid_input`).
- Sem nenhum dos 3 campos: saída byte a byte igual à atual.

### 3.2 Regra de ajuste (`_layout`)
- Reduz a fonte de 1 em 1 (como hoje) até caber em largura, altura (`min(safe.h, max_height)`) e `max_lines`.
- Piso = `min_font_size` se informado, senão 6.
- Chegou no piso e não cabe:
  - Sem nenhum limite informado: comportamento atual (corta altura, sem erro).
  - Com algum limite informado: `fits=False`, `violations` com um ou mais de `"max_lines"`, `"max_height"`, `"min_font_size"` (este último = precisava de fonte menor que o piso).
- Counter: mesma regra, 1 linha fixa; só `min_font_size`.

- Com algum limite informado e `placement.width`, o texto quebra dentro dessa largura (sem limites: quebra pela largura da safe area, como antes).

### 3.3 Erro no render (`frame`, `render-scene`)
- Exit 2, stdout:
```json
{"ok": false, "code": 2, "error": "text_overflow",
 "message": "elemento 3 (text_box): não coube com min_font_size=40 (max_lines=2: 4 linhas)"}
```
- `validate` não roda o layout (não abre fontes); não muda.
- API: job falha sem retry (código 2), `scene.error` = mensagem acima.

### 3.4 `studio layout`
- `studio layout --input r.json|- --storage-root <dir> [--t-ms N] [--kind video|image]`
- Não roda ffmpeg nem grava saída (só rasters em `--work-dir`). Não aborta por `text_overflow`; demais erros (2/3/5) seguem iguais.
- `--t-ms`: só preenche `visible_at_t` (default: sem o campo).
- Saída (uma linha JSON):
```json
{"ok": true, "kind": "video", "canvas": {"w": 1080, "h": 1920},
 "safe": {"x": 60, "y": 120, "w": 960, "h": 1680}, "duration_ms": 5000, "t_ms": 2500,
 "elements": [
  {"index": 0, "type": "text_box",
   "rect": {"x": 60, "y": 300, "w": 960, "h": 210},
   "font_size": {"requested": 64, "effective": 52, "min": 40},
   "lines": 3, "max_lines": 3, "max_height_px": 400,
   "fits": true, "violations": [], "inside_safe": true,
   "visible": {"start_ms": 0, "end_ms": 5000}, "visible_at_t": true}
 ],
 "subtitle": {"enabled": true, "rect": {"x": 60, "y": 1500, "w": 960, "h": 180}, "font_size": 72, "estimated": true},
 "errors": 0}
```
- `index` = posição em `scene.visual_elements` (ordem do resolved).
- `rect` = posição/tamanho final no canvas, sem motion/animação (pose de repouso, igual a `ElementOut.rect`).
- `font_size`/`lines`/`fits`/`violations`/`max_*`: só em text_box, text_reveal, counter, highlight com texto (highlight: `fits` sempre true). Outros tipos: só `index`, `type`, `rect`, `inside_safe`, `visible`.
- `inside_safe` = `rect` dentro de `safe`.
- `visible.start_ms/end_ms` = `start/end` do elemento cruzados com `motion.visible` (mesma conta do `_enable` em `graph.py`); imagem: `null`.
- `subtitle`: caixa estimada pelo `placement` + `font_size` × `max_words` em linhas (`ass.py`); `estimated: true`. Se ficar caro, devolver só `placement` resolvido em px e `estimated: true`; sem legenda -> `null`.
- `errors` = nº de elementos com `fits=false` ou `inside_safe=false`. Exit 0 mesmo com `errors > 0` (o consumidor decide).

- Detalhes fixados na implementação:
  - A linha traz também `command` e `elapsed_ms` (como os outros subcomandos).
  - Sem `--t-ms`: sem `t_ms` e sem `visible_at_t`. Imagem: `duration_ms: null`, `visible: null`, `visible_at_t: true`.
  - Elementos com texto trazem sempre `font_size.min`, `max_lines`, `max_height_px` (`null` se não informados).
  - Janela vazia (`motion.visible` fora de `start/end`): `end_ms = start_ms`, `visible_at_t: false`.
  - `subtitle` = `null` se desligada, em imagem ou sem `narration.words`; `rect` = faixa do `placement` x a frase que quebra em mais linhas (medida PIL). Não conta em `errors`.
  - `violations`: `"min_font_size"` entra quando o campo foi informado, ou sozinho quando nenhum outro limite explica a sobra (largura / altura da safe area).
  - `index` na mensagem de `text_overflow` também é a posição em `visual_elements` (base 0).

### 3.5 Endpoints
- Nenhum. `layout` não é exposto na API.

## 4. Ordem
- `studio-dev` e `api-dev` em paralelo (o contrato de campos está fixado na seção 3.1).
- Merge do api-dev depois do studio-dev, para o teste real (render com limite) passar.
- Pode rodar em paralelo com `2026-12-03-preview-3-frames.md`. Arquivo em comum: `api/app/contents/schemas.py` (este mexe em `Visual*`; o outro em `SceneStatus`).

## 5. Como o qa valida
- `cd studio && uv run pytest` sem `--update-golden` (goldens iguais = sem regressão).
- `cd api && uv run pytest`.
- `studio layout` numa fixture 9:16 com: text_box que cabe; text_box com `max_lines=1` e texto longo; counter; image; elemento fora da safe area. Conferir `fits`, `violations`, `errors`, `rect` igual ao usado no `frame` (sobrepor o rect no PNG do `frame`).
- `studio frame` com o text_box que viola -> exit 2, `error=text_overflow`.
- Mesmo text_box sem os campos -> PNG igual ao de hoje.
- Real (marca `default`): conteúdo com text_box `max_lines=1` e texto longo -> job `preview` `failed`, sem retry, `scene.error` com `text_overflow`.
