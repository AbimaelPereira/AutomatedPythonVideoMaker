# Barra de progresso (`progress_bar`) e blur de elemento com margem

## 1. Objetivo
- Novo elemento `progress_bar`: uma barra que enche da esquerda para a direita, com ponta arredondada e porcentagem opcional.
- O `blur` do motion passa a desfocar o elemento sem deixar borda dura (o raster ganha uma margem antes do blur).

## 2. Decisões
- `progress_bar` é um elemento próprio. Não reaproveita o `highlight`, porque no highlight a altura depende da largura e a ponta é reta.
- O studio desenha cada quadro com Pillow: trilho + preenchimento com ponta redonda, com antialias (desenho em 4x e redução com LANCZOS). Gera **um APNG por elemento**, só com a janela de enchimento, como no `text_reveal`.
  - Quadros = `ceil(duration·fps)`. Antes de `start_t`, mostra a barra parada em `from`. Depois do fim, segura o último quadro (`tpad clone`).
- Fração em cada quadro: `p(t) = from + (to − from)·ease((t − start_t)/duration)`, com t limitado ao intervalo. O fim é sempre exato em `to`.
- Largura preenchida = `p·W`. Se `0 < p·W < height`, desenha uma cápsula de largura `height` cortada à esquerda, para não aparecer um ponto deformado. Com `p = 0`, não desenha preenchimento.
- A porcentagem é calculada a partir do mesmo `p` no mesmo quadro, por isso fica sempre sincronizada: `round(p·100)` + `"%"`.
- Para várias barras em sequência, usa-se um elemento por barra, cada um com seu `start`/`to`. Não há elemento de grupo.
- `start` aceita segundos ou uma âncora de fala, igual a `count_start`/`reveal_start` (`motion_mod.anchor_time` em `api/app/contents/prepare.py`). `motion` e `visible` continuam funcionando normalmente.
- Ficam de fora: cartão de fundo e rótulos de texto.
- O resolved **continua na versão 5**. Ganha só um tipo novo na união; o studio rejeita tipos desconhecidos, então o merge é feito primeiro no studio.
- Blur (F2): problema confirmado no código. Em `studio/studio/fx/motion.py` (~l.276-281), `gblur` é aplicado direto no raster do elemento, sem margem. Um asset opaco até a borda é cortado na borda do raster e fica com contorno duro.
  - Correção: `pad=iw+2m:ih+2m:m:m:color=0x00000000` antes do `gblur`, com `m = ceil(3·sigma)`. O deslocamento do overlay recebe `−m` em x e em y, então o centro do elemento não muda de lugar.
  - O padding entra só quando há blur (`sigma > 0`). Sem blur, nada muda.
  - Golden afetado: `studio/tests/golden/motion_all_1250.png` (o caso `motion_all` tem `blur: 2`). Regerar e listar no PR. `filter_blur.png` é um filtro de cena, não muda.
- Banco: não precisa de migration (tudo fica no JSON). `db-migration` não participa.

## 3. Contrato

### 3.1 Pedido (`api/app/contents/schemas.py`)
```json
{ "type": "progress_bar", "from": 0, "to": 1, "start": { "word": "baixando" }, "duration": 2.2,
  "ease": "in_out_cubic", "height": 18, "color": "#0E0D0F", "track_color": "#E6E6E8",
  "radius": null, "percent": true,
  "percent_style": { "font": "assets/fonts/x.ttf", "font_size": 28, "color": "#0E0D0F",
                     "position": "right", "gap": 16 },
  "placement": { "width": "60%" }, "end": null, "motion": null }
```
- `VisualProgressBar(_VisualBase)`:
  - `from` (alias de `from_`) e `to`: números 0..1, com `from <= to`. Defaults: 0 e 1.
  - `start`: segundos (≥ 0) ou `MotionAnchor`. Default: `visible.from`; senão 0.
  - `duration`: 0.05..30 s. Default 2.2.
  - `ease`: do catálogo de easing. Default `in_out_cubic`.
  - `height`: px 2..200. Default 18.
  - `radius`: px ou null. Null significa `height/2` (cápsula). Fica limitado a `height/2`.
  - `color` (preenchimento): default `#0E0D0F`. `track_color`: default `#E6E6E8`; use `null` para não ter trilho.
  - `percent`: bool, default false.
  - `percent_style` (opcional): `font` (default = fonte de texto da marca, igual a `text_reveal`), `font_size` (default `round(1.6·height)`), `color` (default = `color`), `position` (`right` | `left` | `above` | `inside`, default `right`), `gap` px 0..200 (default 12).
  - `placement`: largura = comprimento total do trilho; a altura vem de `height`. Altura do `placement`, se enviada, é ignorada.
- Erros 422:
  - `from > to`;
  - valores fora das faixas;
  - `ease` fora do catálogo;
  - âncora de `start` não encontrada com `on_missing=strict`;
  - conteúdo `type=image`.
- `position=inside`: o texto fica centralizado verticalmente, alinhado à direita, dentro da parte preenchida. Se não couber, fica à direita do preenchimento.

### 3.2 Resolved (`api/app/contents/resolved.py`, `studio/studio/schema.py`), version 5
```json
{ "type": "progress_bar", "from": 0.0, "to": 1.0, "start_t": 1.37, "duration": 2.2, "ease": "in_out_cubic",
  "height": 18, "radius": 9, "color": "#0E0D0F", "track_color": "#E6E6E8",
  "percent": { "font": {"key": "assets/fonts/x.ttf"}, "font_size": 28, "color": "#0E0D0F",
               "position": "right", "gap": 12 },
  "placement": {...}, "start": 0.0, "end": null, "animation": null, "motion": null }
```
- `start_t`: segundos absolutos da cena, com `0 <= start_t <= D`.
- `percent`: objeto completo, ou `null` quando não há porcentagem.
- `radius`: já resolvido (sem null).
- `ResolvedProgressBar` entra na união discriminada, nos dois lados.

### 3.3 Studio
- `studio/studio/elements/progress_bar.py` (novo, uma linha em `REGISTRY` de `elements/__init__.py`):
  - `frac(el, t)`: função pura, testável sem ffmpeg.
  - `build_apng(el, font_path, work_dir, fps)`: canvas = trilho + área do texto (`right`/`left` reservam a largura de `"100%"`; `above` reserva a altura da linha).
  - Chain igual ao `text_reveal` (`setpts`, `tpad start` com o 1º quadro clonado em vez de transparente, `tpad stop clone`, `trim`).
- `studio/studio/fx/motion.py`: padding antes do `gblur` e compensação `−m` no overlay (procurar onde `element_motion` devolve offset/tamanho do raster).

## 4. Testes (marca `default` em tudo)
- Studio:
  - `tests/test_progress_bar.py` (novo):
    - `frac` em `start_t − 1f` = `from`; meio da janela ≈ ease(0.5); fim = `to`;
    - largura preenchida no quadro ≈ `p·W` (±2 px);
    - ponta arredondada: pixel do canto do preenchimento é transparente ou do trilho;
    - texto `"50%"` no quadro do meio (golden);
    - um único APNG no `work_dir`;
    - `from > to` -> 2.
  - Goldens novos: `progress_bar_percent_<ms>.png` no início, no meio e no fim.
  - `test_motion.py`:
    - elemento opaco até a borda com `blur: 6`: o alfa na borda externa decai (sem degrau; pixel a `m` px fora da caixa original tem alfa < 10);
    - o centro do elemento continua na mesma posição (±1 px).
  - Regerar só `motion_all_1250.png`. Os outros goldens não mudam (rodar sem `--update-golden`).
  - `tests/gen_resolved.py`: caso `progress_bar_percent`.
- API:
  - `tests/test_progress_bar.py` (novo): `start` por âncora, por segundos e pelo default; defaults de `percent_style`; `radius` null vira `height/2`; casos de 422 da 3.1; conteúdo imagem -> 422.
  - `test_resolved_schema.py` / `test_prepare.py`: resolved com `progress_bar` passa no `studio validate`.

## 5. Tarefas

### studio-dev
- S1 `progress_bar`:
  - Arquivos: `elements/progress_bar.py`, `elements/__init__.py`, `schema.py`, `tests/test_progress_bar.py`, `tests/gen_resolved.py`, goldens.
  - Pronto quando: os testes da seção 4 passam.
- S2 blur com margem:
  - Arquivos: `fx/motion.py`, `test_motion.py`, `golden/motion_all_1250.png`.
  - Pronto quando: os testes de borda e de posição passam e nenhum outro golden mudou.
- S3: atualizar `studio/CLAUDE.md` (elemento novo e regra do blur).

### api-dev
- A1 pedido:
  - Arquivos: `app/contents/schemas.py` (`VisualProgressBar` na união `VisualElement`), defaults e validações.
  - Pronto quando: os testes de 422 passam.
- A2 prepare/resolved:
  - Arquivos: `app/contents/resolved.py` (`ResolvedProgressBar`), `app/contents/prepare.py` (`start` -> `start_t` com `anchor_time`; preenche `percent` completo e `radius`; fonte padrão igual ao `text_reveal`).
  - Pronto quando: o resolved passa no `studio validate`.
- Docs: `docs/api-contents.md`, `docs/contracts/content-request.md`, `api/CLAUDE.md`.

### db-migration
- Nenhuma tarefa.

## 6. Ordem
- S1, S2 e A1 rodam em paralelo. A2 começa depois de A1.
- Merge do studio primeiro, depois da api. QA por último.

## 7. Critério de aceite (qa)
- `cd studio && uv run pytest`; `cd api && uv run pytest`; `uv run pytest -m studio`.
- Vídeo real curto (marca `default`, `run_one` com `content_id`), 1 cena de cerca de 8 s:
  - Barra 1:
    - `placement` central, `percent: true`, `start` ancorado numa palavra, `duration` cerca de 2.2 s, `in_out_cubic`;
    - o texto acompanha o enchimento e termina em `100%`;
    - ponta redonda e sem serrilhado (`studio frame` no meio).
  - Barras 2-4 em sequência:
    - três `progress_bar` empilhadas (y diferentes), `duration` cerca de 65/30 s;
    - `start` com 5 quadros de diferença entre elas;
    - quadros mostram a defasagem e cada barra termina no seu `to`.
  - Objeto desfocado no canto:
    - `image` opaca até a borda, placement no canto + `x`/`y`, `tracks.blur` constante 8;
    - borda suave, sem contorno duro, na mesma posição da versão sem blur.
  - Comparar visualmente com `Testes/Luca Amann/recortes-efeitos/03_barra-download__video02_f1245-1328.mp4` e `03_barras-em-sequencia__video04_f752-795.mp4`.
- Regressão: conteúdo antigo com `text_reveal`/`highlight` re-preparado -> mesmos quadros de amostra (PSNR ≥ 35), exceto elementos com blur.

## 8. Pendências
- Cartão de fundo e rótulos da barra: fora desta entrega.
- Blur animado continua proibido (código 5). A margem usa o sigma constante.
- Formato da porcentagem (casas decimais, sufixo) é fixo em `NN%`. Expor só se pedirem.
