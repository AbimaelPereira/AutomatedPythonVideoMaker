# Contrato do `request` de conteúdo

Pedido aceito por `POST /contents`. Modelos Pydantic em `api/app/contents/schemas.py`, todos com `model_config = ConfigDict(extra="forbid")`. Gravado inteiro em `app_contents.request`; cada cena em `app_content_scenes.request`.

Referência do formato antigo (só leitura): `_videomaker/.claude/skills/pyvideomaker/reference/*.md` e `examples/*.json`.

## Estrutura

```jsonc
{
  "title": "Título interno",            // obrigatório -> app_contents.title
  "type": "video",                      // video | image
  "preview": false,                     // true = cria jobs `preview` por cena
  "output": { "ratio": "9:16", "quality": "high" },   // sem `dir`
  "settings": { ... },                  // ver "Settings" (mesmo modelo de app_brands.defaults)
  // exatamente UM dos dois:
  "scenes":   [ Scene, ... ],
  "chapters": [ { "title": "...", "settings": { ... }, "scenes": [ Scene, ... ] } ]
}
```

- `scenes` e `chapters` juntos ou ambos ausentes -> 422.
- `type=image`: aceita N cenas (ex.: carrossel), cada cena = 1 PNG.
  - Recusa (422) na cena/settings: `narration`, `tts`, `subtitle`, `motion`, `transitions`, `background.audio`, `duration`; e `preview: true`.
  - Texto/elementos: `visual_elements` como no vídeo (`text_box`, `html`, `icon`, `image`, `remote_asset`, `ai`), sem animação/tempo.
  - Fundo `video`: usa o primeiro quadro.
  - Jobs: `prepare` + `render_image` por cena; sem `preview`, `concat_video`, `render_audio`, `mux`.
- `output.ratio` (vídeo e imagem): `9:16` | `16:9` | `1:1` | `4:5` | `2:3`.
- `position` não vem no pedido: é a ordem global da cena (1..N), também atravessando capítulos.
- `id` de cena/capítulo do formato antigo: removido (identidade = `position`).

## Settings (`settings`, `chapters[].settings`, `app_brands.defaults`)

Modelo único `Settings`, todos os campos opcionais:

| Campo | Origem no formato antigo |
|---|---|
| `tts` | `global_settings.tts` (discriminado por `provider`: edge, google, polly, kokoro, local_file) |
| `subtitle` | `global_settings.subtitle` (`font_path` -> `font`, chave de storage) |
| `background.audio`, `background.visual` | idem |
| `transitions` | idem |
| `placement.safe_area` | `padding_top/bottom/side` -> `{ "top": 960, "bottom": 960, "side": 60 }` |

- Cena pode sobrescrever qualquer um desses campos no próprio objeto (mesma forma).

## Scene

Campos como no formato antigo (`narration`, `background`, `visual_elements`, `subtitle`, `motion`, `filters`, `transitions` etc., ver `reference/scenes.md`), com as mesmas regras de de/para abaixo.

## De/para (formato antigo -> novo)

| Antigo | Novo |
|---|---|
| `global_settings` | `settings` |
| `chapters[].global_settings` | `chapters[].settings` |
| `padding_top` / `padding_bottom` / `padding_side` | `settings.placement.safe_area.{top,bottom,side}` |
| `output_ratio` | `output.ratio` |
| `output.dir` | removido |
| `slug`, `channel_name`, `debug` | removidos (marca vem do token; identidade = `uid`) |
| `youtube`, `instagram` | removidos (publicação é tabela futura) |
| `channels_config/*.json` | descartados; marca de teste única `default` (seed) |
| chaves terminadas em `/` (comentário) | removidas |
| `./assets/fonts/X/Y.ttf` | `assets/fonts/X/Y.ttf` |
| `./assets/audio/background/<p>` | `assets/music/<p>` |
| `./assets/audio/effects/<p>` | `assets/sfx/<p>` |
| `./assets/video/...` | `assets/videos/...` |
| `./assets/images/...` | `assets/images/...` |
| `tts.audio_file` (`local_file`) | chave em `assets/narrations/...` |

## Chaves de asset

- Todo campo que aponta para arquivo/pasta usa o tipo `AssetKey` (str, prefixo `assets/`, sem `..`, sem `./`, sem caminho absoluto).
- `type: "directory"` -> chave de pasta; `type: "file"` (ou campo de arquivo) -> chave de arquivo.
- Existência validada no service com `resolve_key` (`api/app/assets/service.py`), não no schema.
- Erro: 422 com `loc` do campo (ex.: `["chapters",0,"scenes",1,"background","visual","source"]`) e `msg: "asset not found"`.
- `type: "remote_asset"` / `ai`: sem chave (resolvido no prepare); só valida forma.

## Merge -> `app_contents.settings` / cena

Ordem: `brand.defaults` -> `request.settings` -> `chapter.settings` -> campos da cena.

- Dict: merge profundo, recursivo.
- Lista: substitui inteira.
- `null` explícito: remove a chave herdada.
- `app_contents.settings` = `deep_merge(brand.defaults, request.settings)` + `output`, congelado na criação.
- Capítulo e cena guardam só o que veio no pedido; o merge final da cena é feito no `prepare` (vai para `resolved`).
- Resultado do merge é revalidado com `Settings` (defaults inválidos da marca -> 500 com log, não 422).

## Hash da cena

`request_hash = sha256(json.dumps(scene_request, sort_keys=True, separators=(",",":"), ensure_ascii=False))`.

## Fixtures (`api/tests/fixtures/requests/`)

| Arquivo | Origem |
|---|---|
| `short_scenes.json` | `examples/teste_motion_narracao.json` (cenas sem capítulo, 9:16) |
| `chapters.json` | `examples/teste_chapters.json` |
| `placement_16x9.json` | `examples/teste_placement_16x9.json` |
| `invalid_*.json` | extra field, `scenes`+`chapters`, chave de asset inexistente, `../` |

Fixtures só podem citar chaves que existem em `storage/assets/` (conferir com `GET /assets`).

## Jobs: refazer e falha

- Refazer cena: cria jobs novos (cena + dependentes do conteúdo); antigos recebem `status=superseded` e `superseded_by=<novo id>`. 409 se algum estiver `running`.
- Status do conteúdo considera só jobs com `superseded_by IS NULL`.
- Falha: worker tenta de novo sozinho até 2 vezes (`attempts`); depois `failed` e libera reprocesso manual (cria job novo, mesma regra de `superseded`).
- `output.quality`: `low` | `medium` | `high` (preset de encoding no FFmpeg).
