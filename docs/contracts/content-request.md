# Contrato do `request` de conteúdo

Pedido aceito por `POST /contents`. Modelos Pydantic em `api/app/contents/schemas.py`, todos com `model_config = ConfigDict(extra="forbid")`. Gravado inteiro em `app_contents.request`; cada cena em `app_content_scenes.request`.

O de/para abaixo descreve o formato antigo só como histórico; não ler nem depender do motor legado.

## Estrutura

```jsonc
{
  "title": "Título interno",            // obrigatório -> app_contents.title
  "type": "video",                      // video | image
  "preview": "auto",                    // none | auto | approve (padrão auto); bool = 422. approve: render_video espera POST /contents/{uid}/approve
  "output": { "ratio": "9:16", "quality": "high" },   // sem `dir`
  "settings": { ... },                  // ver "Settings" (mesmo modelo de app_brands.defaults)
  "parent_uid": null,                   // só type=image: thumb de um vídeo existente (ver "Thumb e publicação")
  "thumbnail": { "output": {...}, "settings": {...}, "scenes": [ Scene ] },  // só type=video: cria a thumb filha
  "publish": { "approval": "required", "youtube": {...}, "instagram": {...} },
  // exatamente UM dos dois:
  "scenes":   [ Scene, ... ],
  "chapters": [ { "title": "...", "settings": { ... }, "scenes": [ Scene, ... ] } ]
}
```

- `scenes` e `chapters` juntos ou ambos ausentes -> 422.
- `type=image`: aceita N cenas (ex.: carrossel), cada cena = 1 PNG.
  - Recusa (422) na cena/settings: `narration`, `tts`, `subtitle`, `motion`, `transitions`, `background.audio`, `duration`; e `preview` (qualquer valor informado).
  - Texto/elementos: `visual_elements` como no vídeo (`text_box`, `html`, `icon` (nome Iconify `prefixo:nome`, senão 422), `image`, `remote_asset`, `ai`), sem animação/tempo.
  - Fundo `video`: usa o primeiro quadro.
  - Jobs: `prepare` + `render_image` por cena; sem `preview`, `concat_video`, `render_audio`, `mux`.
- `output.ratio` (vídeo e imagem): `9:16` | `16:9` | `1:1` | `4:5` | `2:3`.
- `position` não vem no pedido: é a ordem global da cena (1..N), também atravessando capítulos.
- `id` de cena/capítulo do formato antigo: removido (identidade = `position`).

## Thumb e publicação

Contrato: `docs/contracts/2026-12-03-thumbnail-publicacoes.md`.

### Thumb (conteúdo `image` filho de um `video`)

- `parent_uid`: só `type=image`, exatamente 1 cena; o pai é `video` da mesma marca e sem pai. Senão 422.
- `thumbnail` (só `type=video`; senão 422): `scenes` com exatamente 1 cena (regras de `type=image`), `settings` opcional (merge com a marca, **não** com o `settings` do vídeo), `output` opcional (default: o do vídeo). Cria o filho com `title` `"<título> (thumb)"`; a resposta traz `thumbnail_uid`.
- Referência ao pai, em `background.visual` e `visual_elements[]` (só em thumb; fora dela 422):
  `{"type": "parent", "scene": N, "asset": "background"|"element", "index": i, "at": s}`
  - `scene` = posição no pai (1-based); `index` 0-based, obrigatório com `asset=element` e proibido com `background`; `at` (s, default 0) só tem efeito se o arquivo for vídeo (limitado ao fim). Em elemento valem os campos normais (`placement`); tempo/animação/motion -> 422.
  - Fonte: fundo/elemento `image`, `video`, `ai`, `remote_asset`, `html`, `icon` (mesmo arquivo do `resolved` do pai; vídeo vira quadro em `contents/<uid>/thumb_frames/`), `directory` (o 1º segmento sorteado no pai; `at` conta do início do arquivo).
  - 422: fundo `color` ou ausente (efetivo: marca + pedido + capítulo + cena), elemento `text_box`/`highlight`/`text_reveal`/`progress_bar`/`counter`/`parent`, cena ou índice inexistente.
- Execução: o `prepare` da thumb só fica pronto quando as cenas citadas do pai têm `resolved` (até lá job `pending`, sem contar tentativa; conteúdo `queued`; se o `prepare` do pai falhar, a thumb segue esperando até ele ser refeito). No `resolved` vira `image` comum. Refazer o pai não refaz a thumb; refazer a thumb usa os arquivos atuais. Apagar o pai apaga os filhos.

### `publish`

- `approval`: `required` (default) | `auto`. Informe `youtube` e/ou `instagram`.
- `youtube` (só `type=video`): `account_id`, `scheduled_at` (ISO **com fuso**), `title` (<= 100; default título do conteúdo), `description` (<= 5000), sem `<`/`>` em ambos, `tags` (<= 500 caracteres), `category_id` (default da conta; no envio, `22`), `privacy` `public|unlisted|private` (default `default_privacy` da conta), `made_for_kids` (false), `synthetic_media` (false), `language`, `playlist_id`, `notify_subscribers` (true), `thumbnail` `"auto"` (default; filho do campo `thumbnail`; explícito sem esse campo -> 422) | `null`. Nos endpoints, também o `uid` de um filho image.
- `scheduled_at` futuro no YouTube exige privacidade efetiva `public` (o `publishAt` publica como público) -> senão 422.
- `instagram`: `account_id`, `media_type` (obrigatório) `reels|image|carousel|story`, `caption` (<= 2200), `scheduled_at`, `share_to_feed` (true), `cover_offset_ms`. `reels` exige `video`; `image` exige conteúdo image de 1 cena; `story` aceita vídeo ou image de 1 cena; `carousel` exige image de 2..10 cenas.
- `account_id`: conta ativa da marca; omitido = a única ativa (0 ou 2+ -> 422).

### Endpoints de publicação

| Método | Rota | Obs. |
|---|---|---|
| POST | `/contents/{uid}/publications/youtube` \| `/instagram` | objeto de `publish.<rede>` + `approval`; 201 `Publication` |
| GET | `/contents/{uid}/publications` | `{youtube: [], instagram: []}` |
| PATCH | `/contents/{uid}/publications/{rede}/{pub_uid}` | só `waiting_content`/`awaiting_approval`, ou `queued` com `scheduled_at` futuro, e não enviado; senão 409. `approval` não é editável |
| POST | `.../{pub_uid}/cancel` | `canceled` (final, idempotente). 409: publicada, em envio, YouTube já subido (ou último bloco enviado), publisher respondeu 409 |
| POST | `/contents/{uid}/release` | `{publications?: [uid]}` (vazio = todas em `awaiting_approval`). 409 se o conteúdo não está `rendered` ou uid pedido fora de `awaiting_approval`; 404 uid desconhecido. Responde a listagem completa |

- Estados: `waiting_content` -> `awaiting_approval` | `queued` -> `uploading` -> `scheduled` -> `published` | `failed` | `canceled`. Exigem o conteúdo (e a thumb da publicação) `rendered`; se voltar a renderizar antes do envio, volta a `waiting_content`.
- Instagram com envio ao publisher não confirmado: re-render/PATCH cancelam lá antes (PATCH: 502 se o cancelamento falhar, 409 se o publisher já publicou ou tentou publicar).
- Instagram `failed` com "conferir no Instagram": pode ter publicado; nunca reenvia sozinho. Pode ser cancelada.
- YouTube: falha de thumbnail/playlist depois do upload não vira `failed`; fica `scheduled`/`published` com `error` = `aviso: ...`.
- Datas das publicações são UTC (`...Z`). `GET /contents/{uid}` traz `parent_uid`, `children`, `publications [{network, uid, status}]`.

## Settings (`settings`, `chapters[].settings`, `app_brands.defaults`)

Modelo único `Settings`, todos os campos opcionais:

| Campo | Origem no formato antigo |
|---|---|
| `tts` | `global_settings.tts` (discriminado por `provider`: edge, google, polly, kokoro, local_file) |
| `subtitle` | `global_settings.subtitle` (`font_path` -> `font`, chave de storage) |
| `background.audio`, `background.visual` | idem |
| `transitions` | `{type, duration, flash_frames, intro, outro}` (contratos `2026-11-28-transitions.md` e `2026-12-02-whip-text-reveal.md`; substitui `junction`). `duration` (s, 0..2, default 0 = mistura desligada), `flash_frames` (int 0..2, default 0: quadros brancos no centro das transições de câmera; ignorado nas xfade) e `intro`/`outro` (`{type, duration 0..2, color}`: xfade contra cor no início da 1ª cena / fim da última; default `duration` 0) só em `settings`; capítulo e cena só trocam `type`. `type` = catálogo xfade (`fade`, `fadeblack`, `fadewhite`, `dissolve`, `wipeleft`, `wiperight`, `slideleft`, `slideright`, `slideup`, `slidedown`, `circleopen`, `smoothleft`, `hblur`), transições de câmera (`whip_up`, `whip_down`, `whip_left`, `whip_right`, `zoom_in_through`, `zoom_out`, `diagonal`) ou `none` (corte seco no par); o `type` da cena N governa N -> N+1; default `fade`. `intro/outro.type` só os 13 xfade (câmera -> 422). 422: `duration`/`flash_frames`/`intro`/`outro` em capítulo/cena, `flash_frames` fora de 0..2, `type` fora do catálogo, `enabled`, `junction`, `type=image` |
| `audio` | novo: `ducking` {`enabled` (false), `amount_db` 0..40 (10), `attack_ms` (150), `release_ms` (400), `merge_gap_ms` (300)} e `music_crossfade_ms` (500). Merge igual aos demais; só `type=video` |
| `placement.safe_area` | `padding_top/bottom/side` -> `{ "top": 960, "bottom": 960, "side": 60 }` |

- Cena pode sobrescrever qualquer um desses campos no próprio objeto (mesma forma).
- `audio` (ducking) vale só para a música de fundo; SFX e narração só têm `volume`. `audio` em `type=image` -> 422.

### Música de fundo (`background.audio`)

- `type: "file" | "directory"`, `source`, `volume`, `strategy: "loop" | "playlist"` (só `directory`; default `loop`; `file` + `strategy` -> 422).
- `directory`: a pasta é sorteada **uma vez por escopo**, não por cena: `scene` (a cena define `background.audio`), senão `chapter` (cena em capítulo), senão `content`. Mesmo escopo = mesma música.
- `playlist`: o `resolved` leva `tracks` (todos os arquivos da pasta, embaralhados pelo seed do escopo, começando pela sorteada).
- `null` explícito em `background.audio` remove a música herdada.

### Visual `directory` (`background.visual` e `visual_elements[]` com `type: "directory"`)

- `{"type": "directory", "source": "assets/bg/", "fill": {...}}` (elemento também aceita `placement`, `start`, `end`, `animation`).
- `fill` (só em `directory`; opcional): `strategy` `prefer_single` (default) | `concat` | `single`; `no_repeat_window` (20; 0 desliga; evita repetir arquivos já usados nas cenas anteriores do conteúdo); `image_duration_ms` (4000); `max_clips` (só `concat`).
- Em `type=image` o `directory` sorteia 1 imagem e `fill` é ignorado.

## Scene

Campos `narration`, `background`, `visual_elements`, `subtitle`, `motion`, `filters`, `transitions` etc., com as mesmas regras de de/para abaixo.

### `sfx` (só `type=video`; `type=image` -> 422)

```jsonc
"sfx": [{ "type": "file" | "directory", "source": "assets/sfx/whoosh/", "volume": 1.0,   // 0..1
          "at": { "ms": 1200 } | { "word_index": 3 } | { "transition": "in" | "out" },    // exatamente um
          "offset_ms": 0 }]                                                              // soma ao momento; pode ser negativo
```
- `word_index`: 0-based em `narration.words` (início da palavra). Fora do intervalo ou cena sem narração: o `prepare` falha (não dá para checar no POST).
- `directory`: arquivo sorteado de forma estável (redo mantém). `remote_asset` não vale para SFX.
- `source` inexistente -> 422 no POST (`asset not found`).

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

## Placement

Mesmo formato do motor antigo. Três modelos, cada um aceito só no seu lugar (campo fora do lugar -> 422):

| Onde | Modelo | Campos |
|---|---|---|
| `settings.placement` | `GlobalPlacement` | `safe_area` |
| `subtitle.placement` | `SubtitlePlacement` | `anchor`, `region` |
| `visual_elements[].placement` | `VisualPlacement` | `anchor`, `width` |

### Elementos: animação, motion, text_box, sombra da legenda (studio V2)

- `animation` (só vídeo; `type=image` -> 422): string = atalho de entrada (`"fade_in"` = `{"in": "fade_in"}`) ou `{"in": nome|null, "out": nome|null, "duration": 0.4}` (s). Nomes não são validados na API (desconhecido -> erro 5 no motor). O `resolved` traz sempre `{in, out, duration_ms}` com sufixo `_in`/`_out` removido (`fade_in` -> `fade`, `zoom_out` -> `zoom`; `slide_*` e `pop` intactos); `none`/ambos nulos -> `null`.
- `motion` do elemento (só vídeo; `type=image` -> 422): `{"type": "zoom_in|zoom_out|pan_*", "intensity": 0.1}`; `intensity` default 0.1 no `resolved`.
- `text_box`: `padding` (24), `radius` (16), `align` `left|center|right` (center), `stroke_color` (null), `stroke_width` (0). `font`, `font_size`, `color` omitidos herdam de `subtitle` (efetivo); `background_color` default null.
- Limites de texto (opcionais, sem default; contrato `2026-12-03-text-limits-layout-report.md`): `max_lines` 1..20 e `max_height` (`"30%"` da safe area ou px > 0; caixa com padding) em `text_box`/`text_reveal`; `min_font_size` 6..500 (`<= font_size`) em `text_box`/`text_reveal`/`counter`. `min_font_size > font_size` -> 422; com `font_size` herdado da legenda, a falha é no job `prepare`. Não coube com algum limite informado -> o render falha sem retry (`scene.error` com `text_overflow`). `highlight` não aceita.
- `text_reveal` (só vídeo; `type=image` -> 422): `text` (min 1), `unit` `letter|word` (default `word`; máx. 400 unidades), `reveal_start` (segundos ou âncora; default `motion.visible.from`, `start`, 0), `stagger_frames` (>= 0; default 1 letra / 2 palavra), `unit_duration_frames` (1..30; default 4 / 3), `blur_from` (0..40; 6), `rise_px` (-200..200; 20), `ease` (catálogo; `out_cubic`), `shadow {color "#00000080", blur 0..50 (6), dx (0), dy (4)}` ou null, `align` (center), `stroke_color`/`stroke_width`, `font`/`font_size`/`color` (herdam de `subtitle`).
- `highlight` (marca-texto; permitido em `type=image`, estático): `color` (obrigatório), `padding` 0..200 (8), `rotation` -5..5 (0), `softness` 0..10 (1), `radius` 0..100 (0), `opacity` 0..1 (1). Revelado por `reveal_x` (preset `highlight_wipe`).
- `progress_bar` (só vídeo; `type=image` -> 422; contrato `2026-12-03-progress-bar.md`): `from`/`to` 0..1 (0/1; `from <= to`), `start` = início do enchimento (segundos >= 0 ou âncora; default `motion.visible.from`, 0), `duration` 0.05..30 (2.2), `ease` (catálogo; `in_out_cubic`), `height` 2..200 px (18), `radius` px >= 0 ou null (= `height/2`, também o teto), `color` (`#0E0D0F`), `track_color` (`#E6E6E8`; null = sem trilho), `percent` (false), `percent_style {font (da legenda), font_size (round(1.6*height)), color (= color), position right|left|above|inside (right), gap 0..200 (12)}`, `placement.width` = comprimento do trilho (`height` do placement é ignorado), `end`, `animation`, `motion`.
- `subtitle.shadow`: `{"color": "#000000", "opacity": 0.6, "blur": 6, "offset": [0, 4]}`; campos omitidos recebem esses defaults; é mesclada campo a campo entre marca/pedido/capítulo/cena; `null` remove (sem sombra).

Legenda: `subtitle.style` = `classic`|`karaoke` (default `classic`), `subtitle.max_words` = 1..12 (default 3); valor inválido -> 422.

```jsonc
"anchor": ["right", "center"],   // [x, y]; x: left|center|right|"70%"|px · y: top|center|bottom|"50%"|px
"width":  "70%",                 // visual: % da área segura ou px (>0); é TETO, a proporção do elemento vence
"region": "30%",                 // legenda: largura da faixa (% ou px); começa onde anchor[0] indica
"safe_area": { "top": 960, "bottom": 960, "side": 60 }   // px; substitui padding_top/bottom/side
```

- Percentual: string `0%`..`100%` (decimais ok). Px: inteiro >= 0.
- `placement` ausente: o motor usa o layout padrão (stack + safe_area da marca/ratio).
- Regras de cálculo (anchor dentro da área segura, clamp de altura) são do motor; a API só valida forma.

## Chaves de asset

- Todo campo que aponta para arquivo/pasta usa o tipo `AssetKey` (str, prefixo `assets/`, sem `..`, sem `./`, sem caminho absoluto).
- `type: "directory"` -> chave de pasta; `type: "file"` (ou campo de arquivo) -> chave de arquivo.
- Existência validada no service com `resolve_key` (`api/app/assets/service.py`), não no schema.
- Erro: 422 com `loc` do campo (ex.: `["chapters",0,"scenes",1,"background","visual","source"]`) e `msg: "asset not found"`.
- `type: "remote_asset"` / `ai`: sem chave (resolvido no prepare); só valida forma.
- `remote_asset`: `{ "type": "remote_asset", "slug": "..." }` (`query` foi removido -> 422). Slug inexistente ou sem mídia válida (`is_invalid=0`) em `app_remote_assets_midia` -> 422 no POST (`loc` termina em `slug`). Vale em `background.visual` e `visual_elements`.
- `ai`: `{ "type": "ai", "prompt": "...", "content_type": "image"|"video" (default image), "provider": "...", "params": {...} }`. Provedores: imagem `pollinations` (default) | `gemini` | `modelscope`; vídeo `pollinations` | `gemini`. `content_type: video` é proibido em `type=image`.
- `html` também vale em `background.visual` (quadro inteiro: `html`|`template`, `data`, `animated`, `sync`, `fps`); estático vira `image` no `resolved`, animado vira `video` opaco. A raiz `#__root`/`body` deve ter o tamanho do quadro.
- No HTML, `{{ asset('assets/...') }}` devolve o arquivo do storage (fonte, foto) como data URI.
- `html` aceita `animated: true` (+ `sync`, `fps`, `transparent`): vira vídeo sincronizado com a narração; proibido em `type=image`. `template` = nome em `assets/templates/html/<nome>.html`.

## Regra de voz (POST)

- Cena com `narration` (não vazia) e `duration` juntas -> 422: com narração a duração vem da fala; `duration` só em cena sem narração. Vale também no `PUT` de cena.
- Cena de `type=video` sem `tts.voice` (ou `tts.audio_file`) efetivo e sem `duration` explícita -> 422 `{"detail": "scene N: cena de vídeo precisa de tts.voice ou duration"}` (merge em memória: defaults do sistema -> marca -> pedido -> capítulo -> cena). Vale também no `PUT` de cena.

## Merge -> `app_contents.settings` / cena

Ordem: `system_defaults(output)` -> `brand.defaults` -> `request.settings` -> `chapter.settings` -> campos da cena (`effective()` em `app/contents/settings.py`; defaults em `app/contents/defaults.py`). Trocar o `provider` do `tts` numa camada substitui o objeto (não herda campos do outro provedor).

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
| `short_scenes.json` | escrita à mão: cenas sem capítulo, 9:16, marca `default` |
| `chapters.json` | escrita à mão: com capítulos |
| `placement_16x9.json` | escrita à mão: 16:9 com `placement` |
| `image_carousel.json` | escrita à mão: `type=image`, 3 cenas, 4:5 |
| `invalid_*.json` | extra field, `scenes`+`chapters`, chave de asset inexistente, `../` |

Fixtures só podem citar chaves que existem em `storage/assets/` (conferir com `GET /assets`).

## Jobs: refazer e falha

- Refazer cena: cria jobs novos (cena + dependentes do conteúdo); antigos recebem `status=superseded` e `superseded_by=<novo id>`. 409 se algum estiver `running`.
- Status do conteúdo considera só jobs com `superseded_by IS NULL`.
- Falha: worker tenta de novo sozinho até 2 vezes (`attempts`); depois `failed` e libera reprocesso manual (cria job novo, mesma regra de `superseded`).
- `output.quality`: `low` | `medium` | `high` (preset de encoding no FFmpeg).
