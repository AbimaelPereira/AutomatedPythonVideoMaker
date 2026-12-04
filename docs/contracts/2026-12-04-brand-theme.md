# Tema visual da marca no banco

## 1. Objetivo
- `app_brands.theme` (JSON) guarda a identidade visual da marca; a API lê/grava (validado) e aplica templates de arquivo com esse tema, devolvendo o corpo pronto do `POST /contents`.

## 2. Tarefas

### db-migration
- Arquivo: `database/migrations/V202612041000__add_theme_to_app_brands.sql`.
- Coluna + seed do tema da marca `default` em outra migration (`V202612041001__seed_theme_brand_default.sql`, `UPDATE app_brands SET theme=... WHERE slug='default'`; ver "Tema da `default`").
- Pronto: `./database/flyway.sh migrate` ok em `anonimo_reestruturacao`; `SHOW COLUMNS FROM app_brands` mostra `theme json YES`; `default` com tema gravado.

### studio-dev (só `templates/`, sem tocar em `studio/`)
- Extrair a lógica pura de aplicação de `templates/tpl.py` para `templates/apply.py` (stdlib apenas, sem PIL/subprocess):
  - `TemplateError`, `TOKEN`, `META`, `SAFE`, `BRAND_H`, `fill`, `scope_of`, `fill_html`, `html_source`, `scene_parts`, `clean`, `build_request`, `load_template`, `template_paths`, `_rgba`/`_lum`/`_ratio` (renomear p/ `rgba`, `luminance`, `contrast_ratio`).
  - Funções que hoje leem `LIB` passam a aceitar `lib: Path` (default `templates/library`).
- `tpl.py` importa de `apply.py` (já usa `sys.path.insert`); comportamento idêntico (fora as mudanças do tema `default` e dos tokens de logo).
- `templates/themes/default.json`: aplicar as cores de "Tema da `default`", `values.handle = "@canal"` e usar `{{theme.handle}}` no extra do @. Os outros temas só ganham `values.handle` se usarem o token.
- Tokens de logo: `scope_of` expõe `{{logos.symbol_light|symbol_dark|full_light|full_dark}}` a partir de `theme.logos` (ausente = token sem valor -> `TemplateError`). `TOKEN`/validações do `tpl.py` aceitam o grupo `logos`.
- Pronto: `uv run --project studio python templates/tpl.py check --all` e `request` sem regressão; `python -I -c "import ast"`-like: `apply.py` não importa nada fora da stdlib.

### api-dev
- `api/app/brands/models.py`: `theme: Mapped[dict | None] = mapped_column(JSON)`.
- `api/app/brands/theme.py` (novo): schema Pydantic `BrandTheme` + validação (ver contrato).
- `api/app/brands/router.py` (novo): `GET/PUT /brand/theme`.
- `api/app/templates/` (novo pacote; `router.py`, `service.py`): carrega `templates/apply.py` via `importlib` a partir de `settings.TEMPLATES_DIR`; sem copiar lógica.
- `api/app/core/config.py`: `TEMPLATES_DIR: Path = <repo>/templates`.
- `api/app/main.py`: incluir os dois routers.
- Testes novos: `api/tests/test_brand_theme.py`, `api/tests/test_templates_apply.py` (fixture de template em `api/tests/fixtures/templates/library/...` apontando `TEMPLATES_DIR` p/ ela, já que a biblioteca real está vazia).
- Pronto: testes passam; `pytest` inteiro verde; corpo devolvido por `/templates/{id}/request` passa em `ContentRequest`.

## 3. Contrato

### Migration
```sql
ALTER TABLE app_brands
  ADD COLUMN theme JSON NULL
    COMMENT 'Tema visual da marca (colors, fonts, subtitle, values, extras); mesmo formato de templates/themes/*.json'
    AFTER defaults;
```

### JSON `theme` (`BrandTheme`, `extra="forbid"` em todos os níveis exceto `extras[]`)
- `colors`: `bg, surface, fg, muted, accent, on_accent` — todos obrigatórios, regex `^#[0-9A-Fa-f]{6}$`.
- `fonts`: `title, body, label` — chaves do storage, prefixo `assets/fonts/`, `storage.exists(key)`.
- `subtitle`: `font` (mesma regra das fontes), `font_size` int>0, `color`/`highlight_color`/`stroke_color` (#RRGGBB), `stroke_width` int>=0, `style` (valores aceitos pelo schema de legenda atual em `app/contents/schemas.py`), `max_words` int>=1.
- `logos`: opcional (ausente ou null = marca sem logo). `{symbol: {light, dark}, full?: {light, dark}}`; `light` = para fundo claro, `dark` = para fundo escuro. Com `logos`, `symbol.light` e `symbol.dark` são obrigatórios; `full` é opcional mas, se vier, com os dois. Cada valor é chave do storage com prefixo `assets/images/brands/<slug da marca do token>/`, arquivo existente, PNG com canal alfa, dimensão exata: `symbol` 1024x1024, `full` 2048x512. Sem upload pela API: arquivos copiados para a pasta.
- `values`: `ease, ease_exit, ease_move` (easings aceitos pelo motion atual), `dur_fast, dur_normal, dur_slow` float>0, `handle` str (1..40).
- `extras`: lista (pode ser vazia) de elementos de request; cada um:
  - `type` em `text_box | icon | image | html`;
  - tokens só `{{colors.*}}`, `{{fonts.*}}`, `{{theme.*}}`, `{{logos.*}}` (logo existente; elemento `image` usa em `source`) (sem `{{slot.*}}`), resolvíveis pelo próprio tema;
  - `placement.anchor[1]` (y) entre 0 e `BRAND_H` (120) e, se houver `max_height`, `y + max_height <= 120`.
- Contraste (WCAG, `apply.contrast_ratio`): `fg/bg >= 4.5`; `on_accent/accent >= 4.5`.
- Erros: 422 com `detail` no formato padrão do FastAPI (`loc` aponta o campo).
- Campo `id` (dos arquivos) é aceito e ignorado/removido ao gravar.

### Endpoints (auth: token da marca, `CurrentPrincipal`)
| Método | Rota | Request | Response |
|---|---|---|---|
| GET | `/brand/theme` | — | 200 `{"theme": BrandTheme \| null}` |
| PUT | `/brand/theme` | `BrandTheme` | 200 `{"theme": BrandTheme}`; 422 se inválido |
| GET | `/templates` | — | 200 `templates/catalog.json` → `{"templates": [...]}` (sem `themes`) |
| POST | `/templates/{id}/request` | `{"content": {slot: valor}, "kind": "video"\|"image"}` | 200 corpo de `POST /contents` (`apply.build_request(tpl, brand.theme, content, kind)`) |

- `POST /templates/{id}/request`:
  - 404 template inexistente; 409 `{"detail": "marca sem tema"}` se `theme` NULL; 422 em `TemplateError` (slot ausente/excedido/desconhecido).
  - Não cria conteúdo; o cliente envia o corpo a `POST /contents` (sem rastreio de template).

### JSON de vídeo
- Nenhum campo novo; o corpo gerado já valida em `ContentRequest`.

### Tema da `default` (seed; base `templates/themes/default.json`)
- `colors`: `bg #FAF9F5`, `surface #E8E6DC`, `fg #141413`, `muted #55524C`, `accent #D97757`, `on_accent #141413`.
- `fonts`, `subtitle`, demais `values`: os de `default.json` (`subtitle.highlight_color` = accent). `values.handle = "@canal"`.
- `extras`: o de `default.json`, com `text: "{{theme.handle}}"`. Sem `logos`. Sem `id`.

## 4. Ordem
- Paralelo: `db-migration` e `studio-dev` (`templates/apply.py`).
- `api-dev` depois dos dois (precisa da coluna e de `apply.py`); schema `BrandTheme` pode começar em paralelo.
- `qa` por último.

## 5. Validação (qa)
- `SHOW COLUMNS FROM app_brands LIKE 'theme'` via MCP `mysql`.
- `tpl.py check --all` e `tpl.py request` sem regressão (comparar saída antes/depois).
- Marca `default` apenas:
  - `GET /brand/theme` → tema do seed (válido pelo `BrandTheme`); `PUT` com `templates/themes/default.json` → 200; `GET` devolve igual.
  - `PUT` inválido → 422: cor `#FFF`, fonte inexistente, `fg==bg`, `on_accent` sem contraste, extra com y=500, extra com `{{slot.x}}`, campo faltando, logo inexistente, logo com dimensão errada, sem alfa, de outra pasta, token de logo ausente.
  - `PUT` com logos válidos (PNGs gerados no teste, em storage temporário) → 200.
  - `POST /templates/{id}/request` com template de fixture → corpo com cores/fontes da marca e extras no topo; `POST /contents` com esse corpo → 201.
  - Tema NULL → 409; id inexistente → 404.
- Ao fim, restaurar `theme` da `default` ao valor anterior (o do seed).

## Decisões (usuário)
- Contraste 4.5 nos dois pares.
- `default` recebe tema por seed, no estilo Claude.
- `POST /templates/{id}/request` só devolve o corpo.
- Logos em `theme.logos` (sem tabela nova).

## Fora de escopo
- Upload de fontes/imagens/logos, download do resultado, CRUD de templates por HTTP, rastreio de template em conteúdos, preview de tema.
