# Shorts Hacker Patriota: recorte de elementos, papéis alert/warn/mono

## Objetivo

- Elementos `image`, `ai` (imagem) e `remote_asset` recortados por `aspect` e `focus` no prepare.
- Tema da marca ganha papéis opcionais `colors.alert`, `colors.warn` e `fonts.mono`.
- Tema `hacker-patriota` usa Montserrat Black no título.

## Achados (código)

- Tema: `app_brands.theme` (JSON, coluna da V202612041000). GET/PUT `/brand/theme` (`api/app/brands/router.py`, `service.set_theme` chama `check_theme`).
- `api/app/brands/theme.py`: `ThemeColors` (contraste só de `fg`/`on_accent` contra `bg`), `ThemeFonts` (title/body/label), `token_scope`, `check_theme`.
- Tokens `{{colors.x}}`/`{{fonts.x}}` só são resolvidos em `check_theme`; o prepare não aplica extras.
- `templates/themes/*.json` é lido pelo `templates/tpl.py` (`theme_of`, `scope_of`). Não vem do banco.
- Banco e JSON divergem em `hacker-patriota`: bg `#050E12` (banco) x `#0B0D0C` (JSON).
- `focus` existe só em `BackgroundVisual` (`api/app/contents/schemas.py`, `FOCUS_TYPES`). Elementos não têm.
- `api/app/contents/prepare.py`: ramo `image` de elementos (~L618) usa a key direta; ramo `else` (ai/remote_asset, ~L640) usa `material()`.
- `_apply_face_focus` (prepare.py ~L311) e `face_focus.detect` (`api/app/generators/face_focus.py`) retornam ponto `{x,y}` ou None.
- `studio/studio/elements/image.py` escala a imagem para o retângulo do placement (`scale=w:h`, sem cover). `layout.place_element` deriva a altura do `width/height` do resolved. Imagem já recortada na proporção certa não distorce. Studio não muda.
- `api/app/assets/service.py` `list_assets` faz `rglob("*")`: crops em `assets/` aparecem na listagem.
- Migration: não. Campos novos são só Pydantic; a coluna JSON já existe.

## Decisões a confirmar (o plano assume o default)

- `alert`/`warn` do `hacker-patriota`: ausentes (= accent) até o usuário informar cores.
- Qual bg vale para `hacker-patriota` (banco `#050E12` ou JSON `#0B0D0C`). Plano não muda bg.
- Crops de `image` (fonte em `assets/`) ficam ao lado do original; `list_assets` oculta arquivos com `.crop_`.
- `aspect` em `ai` com `content_type=video` ou `remote_asset` que resolva para vídeo: 422 no request (ai); erro de prepare (remote_asset).

## Tarefas

### db-migration

Não há tarefa. Sem DDL.

### api-dev

A1. Recorte de elementos
- Arquivos: `api/app/contents/schemas.py` (`VisualImage`, `VisualAi`, `VisualRemoteAsset`), `api/app/contents/crop.py` (novo), `api/app/contents/prepare.py` (ramos `image` e `else` dos elementos), `api/app/assets/service.py` (`list_assets`).
- Pronto:
  - Campos `aspect` e `focus` aceitos só nesses 3 tipos (ai só com `content_type=image`).
  - `focus` sem `aspect` = 422. `aspect` fora de `^[1-9]\d*:[1-9]\d*$` = 422.
  - Prepare grava o recorte e põe no resolved a key recortada com `width`/`height` recortados.
  - Original intacto (mesmo hash). Reexecução reaproveita o recorte existente.
  - `list_assets` não lista arquivos com `.crop_`.
  - Testes em `api/tests/test_request_schema.py`, `api/tests/test_prepare.py`, novo `api/tests/test_visual_crop.py`.

A2. Tema: papéis opcionais
- Arquivos: `api/app/brands/theme.py`, `templates/tpl.py` (`theme_of`/`scope_of`, fallback), `templates/themes/hacker-patriota.json`, `api/tests/test_brand_theme.py`.
- Pronto:
  - `colors.alert` e `colors.warn` opcionais (HexColor). Quando presentes: contraste >= 4.5 contra `bg` e `surface`.
  - `fonts.mono` opcional (FontKey, arquivo deve existir). Ausente não quebra `check_theme`.
  - `token_scope`: `colors.alert`/`colors.warn` = accent se ausentes; `fonts.mono` = `fonts.body` se ausente.
  - `tpl.py` aplica o mesmo fallback.
  - `hacker-patriota.json`: `fonts.title` = `assets/fonts/Montserrat/Montserrat-Black.ttf`; `fonts.mono` = `assets/fonts/Source Code Pro/SourceCodePro-Bold.ttf`.
  - Testes sem criar marca: só `default`.

A3. Dados da marca `hacker-patriota` (não é migration)
- Depois de A2. Via MCP em `anonimo_reestruturacao` (`UPDATE app_brands SET theme = JSON_SET(theme, '$.fonts.title', ..., '$.fonts.mono', ...) WHERE slug='hacker-patriota'`) ou PUT `/brand/theme` com a marca autenticada.
- Pronto: `GET /brand/theme` retorna `fonts.title` Montserrat Black e `fonts.mono`; `check_theme` vazio.

### studio-dev

Não necessário. Confirmar no QA que `image` de elemento com recorte renderiza sem distorção.

## Contrato

### Tabela

Nenhuma alteração. Nenhum SQL de migration.

### Endpoints

Nenhum novo. Afetados:
- `POST /contents` (`ContentRequest`, `visual_elements[]`): campos novos abaixo.
- `GET /brand/theme`, `PUT /brand/theme`: campos novos abaixo.

### Request: `visual_elements[]` (tipos `image`, `ai` imagem, `remote_asset`)

```json
{"type": "image", "source": "assets/images/hacker/foto.jpg", "aspect": "4:5", "focus": "face", "placement": {"anchor": ["center", "center"], "width": "90%"}}
```

- `aspect`: string `"W:H"`. Opcional.
- `focus`: `"center"` (default) ou `"face"`. Exige `aspect`.
- Sem `radius`, sem `border`.

### Geometria do recorte (`api/app/contents/crop.py`)

- `a = W/H`. Se `sw/sh > a`: `h = sh`, `w = sw_fit`. Senão: `w = sw`, `h = sh_fit`. Dimensões pares. Sem upscale.
- `fx, fy` = `focus=face` ? ponto de `face_focus.detect` : `0.5, 0.5` (sem rosto = center).
- `x = clamp(round(fx*sw - w/2), 0, sw-w)`; `y` idem.
- Ferramenta: ffmpeg `-vf crop=w:h:x:y`, saída PNG/JPG conforme original.

### Storage (key do recorte)

- Padrão: `<dir>/<stem>.crop_<W>x<H>_<focus>.<ext>`. Aspect com `x` no lugar de `:`.
- Exemplos:
  - `assets/images/hacker/foto.jpg` -> `assets/images/hacker/foto.crop_4x5_face.jpg`
  - ai/remote_asset -> `contents/<uid>/scenes/NN/assets/el_00.crop_1x1_center.png`
- Existe -> reaproveita. Não existe -> gera.

### Resolved (elemento recortado)

- Sem campo novo. `RESOLVED_VERSION` = 5 (não muda).
- `key` = recorte; `width`/`height` = dimensões recortadas; `type`/`source_type` iguais ao atual.

### Tema da marca (`app_brands.theme`, `GET/PUT /brand/theme`)

- `colors.alert`, `colors.warn`: HexColor opcional. Contraste >= 4.5 contra `bg` e `surface`.
- `fonts.mono`: FontKey opcional (`assets/fonts/...`, arquivo existente).
- Tokens novos: `{{colors.alert}}`, `{{colors.warn}}`, `{{fonts.mono}}`. Fallback: accent / accent / body.
- Erro: 422 no formato atual de `check_theme`.

### Tema `templates/themes/hacker-patriota.json` (alvo)

```json
"fonts": {"title": "assets/fonts/Montserrat/Montserrat-Black.ttf", "body": "assets/fonts/Source Code Pro/SourceCodePro-SemiBold.ttf", "label": "assets/fonts/Source Code Pro/SourceCodePro-Bold.ttf", "mono": "assets/fonts/Source Code Pro/SourceCodePro-Bold.ttf"}
```

## Ordem e dependências

- A1 e A2 em paralelo (arquivos disjuntos).
- A3 depois de A2.
- studio: nada.
- QA depois de A1, A2 e A3.

## QA

- `pytest api/tests/test_brand_theme.py api/tests/test_request_schema.py api/tests/test_prepare.py api/tests/test_visual_crop.py` (marca `default` apenas).
- Schema: `aspect` válido e inválido; `focus` sem `aspect`; `aspect` em `html`/`icon`/`video`; `ai` vídeo com `aspect`.
- Crop: dimensões exatas da proporção pedida; original com mesmo hash; reexecução reaproveita key; `focus=face` centraliza no rosto (fixture com rosto); sem rosto = center.
- `list_assets` sem `.crop_`.
- `validate_resolved` passa; `studio` renderiza cena com elemento recortado (fixture 9:16) sem distorção (conferir proporção do elemento no vídeo).
- Tema: `alert`/`warn` com contraste < 4.5 = 422; ausentes = accent nos tokens; `mono` ausente = body; `check_theme(hacker-patriota.json)` vazio.
- `tpl.py` sheet do `hacker-patriota` renderiza.
- DB: `SELECT JSON_EXTRACT(theme,'$.fonts') FROM app_brands WHERE slug='hacker-patriota'` mostra `title` Montserrat Black e `mono`.
