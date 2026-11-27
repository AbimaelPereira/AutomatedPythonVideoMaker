# Prepare real na API + contrato do `resolved`

## 1. Objetivo
- O `prepare` passa a ser real na api: faz o merge com defaults, gera e obtém todos os materiais (TTS, timestamps, IA, remote_asset, html/icon, directory) e grava um `resolved` validado que aponta só para arquivos que já existem no storage.
- O motor só junta materiais prontos e renderiza.

## 2. Tarefas

### db-migration
- Sem tarefa: nada de colunas novas; áudio, timestamps e duração ficam só no `resolved`.

### api-dev
- **Defaults** — `api/app/contents/defaults.py` (novo):
  - tabela de defaults do sistema: tts, subtitle, transitions, duração sem narração;
  - `safe_area` por ratio de `Output.ratio`;
  - `system_defaults(output) -> dict`.
- **Merge** — `api/app/contents/settings.py`:
  - ordem: `system_defaults → brand.defaults → request.settings → chapter.settings → cena`, com o `deep_merge` atual;
  - função pura `effective(content_settings, output, chapter_settings, scene_request) -> (settings, scene)`, separando config da cena.
- **Schema do pedido** — `api/app/contents/schemas.py` + `service.py`:
  - `BackgroundVisual` e `VisualRemoteAsset`: trocar `query` por `slug`;
  - slug inexistente ou sem mídia válida em `app_remote_assets_midia` → 422 no POST;
  - `VisualAi` e `BackgroundVisual` type `ai`: novo `content_type: "image"|"video"` (default `image`); `video` proibido em `type=image`;
  - atualizar `docs/contracts/content-request.md`.
- **Regra de voz (POST)** — `api/app/contents/schemas.py` + `service.py`:
  - cena `type=video` sem `tts.voice` efetivo e sem `duration` explícita → 422;
  - o 422 cita a cena (merge em memória no POST).
- **Schema do resolved** — `api/app/contents/resolved.py` (novo):
  - modelos Pydantic estritos `ResolvedVideoScene` e `ResolvedImageScene` (seção 3.2), com `extra="forbid"`;
  - todo material tem `key` obrigatória.
- **Geradores** — `api/app/generators/` (novo), serviços puros (sem `Job`/`Session`; recebem spec + storage + destino e devolvem `{key, ...meta}`). Portar todos os provedores que já funcionam:
  - `tts/`:
    - `edge`: timestamps nativos (WordBoundary);
    - `polly`: timestamps nativos (speech marks `word`);
    - `google`: sem timestamps, passa por Whisper;
    - `kokoro`: sem timestamps, passa por Whisper;
    - `local_file`: áudio do usuário, passa por Whisper.
    - Cada um devolve `{audio bytes, words|None}`.
  - `timestamps/`:
    - `route(provider, words)`: provider com timestamps nativos usa as `words` dele; os demais chamam `whisper.py`;
    - Whisper e kokoro rodam num venv isolado (`api/.venv-whisper`), chamados por subprocesso;
    - modelo do Whisper via `.env` `WHISPER_MODEL` (default `base`);
    - `sanitize.py`: limpa as word boundaries (fala vs palavras do texto);
    - saída: `[{word, start_ms, end_ms}]`.
  - `ai_image/`: provedores `pollinations` (default), `gemini` e `modelscope`, escolhidos pelo `provider` do pedido.
  - `ai_video/`: provedores `pollinations` e `gemini`.
    - Serviço isolado, pronto para um futuro endpoint `POST /generators/ai-video`.
    - Devolve `{key, width, height, duration_ms}`.
    - O prepare usa quando `content_type: "video"`.
  - `remote_asset.py` (pedido usa `slug`, não `query`):
    - escolhe uma mídia em `app_remote_assets` / `app_remote_assets_midia` (tabelas já existentes no V1) pelo slug: a menos usada, ignorando `is_invalid`;
    - baixa o arquivo, grava no storage e atualiza `last_used`;
    - falha de download marca `is_invalid=1` e tenta a próxima.
  - `animated.py`: html `animated: true` vira mp4 sincronizado com as `words`. Roda no prepare depois do TTS da cena.
  - `graphics.py` (html/icon → PNG):
    - Playwright/Chromium, como antes; icon via SVG do Iconify (`prefixo:nome`);
    - melhoria: um Chromium por processo do worker, reaproveitado entre cenas (lock + página nova por elemento). Corta o custo de subir o navegador a cada cena.
  - `pick.py`: escolhe um arquivo de `directory`, determinístico (seed = `content.uid + position + caminho`).
  - `media_probe.py`: dimensões/duração (ffprobe).
  - `http.py`: retry com backoff em 429/5xx para todos os provedores remotos.
- **Dedupe dentro do conteúdo** (sem cache entre conteúdos):
  - hash = sha256 do spec normalizado (ai: provider+prompt+params; remote_asset: slug; html/icon: spec+dimensões);
  - antes do `prepare`, calcular os hashes de todas as cenas do conteúdo:
    - hash usado por 2+ cenas: destino `contents/{uid}/assets/{hash}.{ext}`;
    - hash usado por 1 cena: destino na pasta da cena.
  - Escrita idempotente com cenas em paralelo:
    - lock por `(content_uid, hash)` via `GET_LOCK('dedupe:{uid}:{hash}')` do MySQL;
    - dentro do lock: se a key já existe no storage, reaproveita; se não, gera, grava em `.tmp` e faz `rename` atômico;
    - remote_asset compartilhado usa a mesma mídia escolhida (gravada no próprio arquivo, sem nova seleção).
- **Executor** — `api/worker/executors.py:prepare`:
  - chama `effective`, depois os geradores por material, depois monta o `resolved`;
  - valida com `Resolved*`: se inválido, levanta erro e o job falha;
  - grava `scene.resolved` e `resolved.json` (único registro de áudio, timestamps e duração);
  - os outros executores continuam falsos.
- **Storage** — `api/worker/storage.py` → mover para `api/app/core/storage.py`, para os geradores não dependerem do worker; o worker reimporta.
- **Config/credenciais** — `api/app/core/config.py`:
  - credenciais de Google TTS, Polly, Gemini, ModelScope e Pollinations via `.env`;
  - nenhuma chave nova em código;
  - `FAKE_GENERATORS=1` troca todos os geradores por stubs determinísticos (testes/CI).
- **Testes** — `api/tests/`:
  - merge + defaults;
  - regra de voz (422);
  - schema do resolved;
  - `prepare` com `FAKE_GENERATORS=1`;
  - cada gerador isolado com stub.
- Pronto quando:
  - pytest verde;
  - POST de vídeo da marca `default` gera `resolved` válido com todas as `key` existentes no storage;
  - `duration_ms` real vem do TTS (stub em teste).

### studio-dev
- Nenhuma tarefa (motor vazio). O contrato da seção 3.2 é a entrada futura do motor.

## 3. Contrato

### 3.1 Migration
- Nenhuma.

### 3.2 `resolved` (por cena; gravado em `scene.resolved` e `contents/{uid}/scenes/NN/resolved.json`)
```jsonc
{
  "version": 2,   // v2: subtitle.style e subtitle.max_words obrigatórios; resolved v1 exige re-prepare
  "output": { "ratio": "9:16", "quality": "high", "width": 1080, "height": 1920 },
  "settings": {                       // config efetiva, defaults já aplicados, nada nulo
    "tts": { "provider": "edge", "voice": "...", "rate": "+15%", "pitch": "+0Hz" } | null,   // null quando a cena não tem narração (aí subtitle.enabled=false)
    "subtitle": { "enabled": false, "font": { "key": "assets/fonts/..." }, "font_size": 64,
                  "color": "#FFFFFF", "highlight_color": "...", "stroke_color": "#000000",
                  "stroke_width": 4, "style": "classic", "max_words": 3, "placement": { "anchor": ["center","70%"], "region": "90%" } },
    "transitions": { "enabled": false, "type": "fade", "duration": 0.5 },
    "placement": { "safe_area": { "top": 0, "bottom": 0, "side": 0 } },
    "background": {
      "audio":  { "key": "assets/music/...", "volume": 0.2,
                  "scope": "scene|chapter|content", "group": "s2|c1|content",
                  "strategy": "loop|playlist", "tracks": ["k1", "k2"] } | null,   // tracks só em playlist (tracks[0] == key)
      "visual": { "type": "color|image|video|ai|remote_asset|directory", "color": "...",
                  "key": "...", "width": 0, "height": 0, "duration_ms": 0,
                  "source": "assets/bg/", "segments": [ /* só directory, sem key */ ] } | null
    },
    "audio": { "ducking": { "enabled": false, "amount_db": 10, "attack_ms": 150,
                            "release_ms": 400, "merge_gap_ms": 300 },
               "music_crossfade_ms": 500 }                       // sempre completo em type=video
  },
  "scene": {
    "position": 1,
    "chapter_position": 1 | null,
    "duration_ms": 5230,             // real: TTS ou duration explícita
    "narration": { "text": "...", "audio_key": "contents/{uid}/scenes/01/narration.mp3",
                   "timestamps_key": "contents/{uid}/scenes/01/timestamps.json",
                   "timestamps_source": "native|whisper",
                   "words": [ { "word": "Essa", "start_ms": 0, "end_ms": 310 } ] } | null,
    "visual_elements": [
      { "type": "image|video|text_box", "source_type": "image|html|icon|ai|remote_asset",
        "key": "contents/{uid}/scenes/01/assets/el_00.png", "width": 0, "height": 0,
        "placement": { "anchor": [..], "width": ".." }, "start": 0.0, "end": null, "animation": null }
    ],
    "motion": { ... } | null,
    "sfx": [ { "key": "assets/sfx/whoosh/w2.mp3", "volume": 0.8, "start_ms": 1200,
               "anchor": "ms|word|transition_in|transition_out" } ]   // [] sem SFX
  }
}
```
- `visual_elements[]` também aceita `{ "type": "directory", "source": "assets/bg/", "segments": [...], "placement", "start", "end", "animation" }` (sem `key`, `source_type`).
- `segment`: `{ "key", "kind": "video|image", "start_ms", "duration_ms", "loop", "width", "height" }`; em ordem, contíguos; a soma de `duration_ms` == duração alvo (fundo: `scene.duration_ms`; elemento: `(end ou duration) - start`). O motor só materializa (trim/concat/loop), não sorteia. Validado no schema.
- `sfx[].start_ms`: relativo à cena (pode ser < 0 ou > `duration_ms`); `transition_out` = `duration_ms - transitions.duration*1000` (transições ligadas) ou `duration_ms`; sempre `+ offset_ms`. Referencia a chave do storage, sem copiar.
- Música: o motor agrupa cenas consecutivas com mesma `key` **e** mesmo `group` (música contínua), faz crossfade de `music_crossfade_ms` na troca; `loop` repete `key`, `playlist` toca `tracks` em ordem. Ducking: janelas derivadas de `narration.words` (fala = união dos intervalos, fundindo gaps < `merge_gap_ms`), só na música; usa a config da cena em que a fala está.
- `tracks` e `segments[].key` entram na checagem de existência no storage.
- `type=image`: sem `tts`, `subtitle`, `transitions`, `audio`, `sfx`, `background.audio`, `narration`, `duration_ms`, `start/end/animation` (`ResolvedImageScene`).
- `text_box` não tem `key`; vai `text`, `font.key`, `font_size`, `color`, `background_color`, `padding`, `radius`, `align`, `stroke_color`, `stroke_width` (sempre preenchidos pela API; `font`/`font_size`/`color` herdam da legenda).
- Studio V2 (campos opcionais, `RESOLVED_VERSION` continua 2): elemento de vídeo `animation: {"in": str|null, "out": str|null, "duration_ms": int} | null` e `motion: {"type", "intensity"}` (chave `motion` omitida quando null); `settings.subtitle.shadow: {"color", "opacity", "blur", "offset": [x, y]}` (chave omitida quando sem sombra). Ver `2026-11-27-studio-v2.md`.
- Material compartilhado entre cenas (dedupe): `contents/{uid}/assets/{hash}.{ext}`.
- Chaves geradas em `contents/{uid}/scenes/NN/` (`narration.mp3`, `timestamps.json`, `assets/<slot>.<ext>`).
- Assets locais mantêm a própria chave `assets/...`.
- Placement fica como o usuário escreveu; quem converte é o motor.
- Congelado: só é recalculado por redo do `prepare`.

### 3.3 Endpoints
- Nenhum novo nesta etapa.
- `GET /contents/{uid}` já expõe `scene.resolved`; sem colunas novas na resposta.
- `POST /contents`: novo 422 da regra de voz:
  `{"detail": "scene N: cena de vídeo precisa de tts.voice ou duration"}`.
- Geradores isolados (`POST /generators/...`) ficam para etapa futura; a interface de 2. já permite.

### 3.4 Pedido de vídeo
- `remote_asset`: `query` sai e entra `slug` (obrigatório).
- `ai` (background e visual_elements): novo `content_type: "image"|"video"`, default `image`.

## 4. Ordem
1. `api-dev`: defaults, merge, schema do pedido (slug/content_type), regra de voz, schema do resolved, storage em `core/`.
2. `api-dev`: geradores; podem rodar em paralelo com 1 e entre si, exceto `animated`, que depende de tts/timestamps.
3. `api-dev`: executor `prepare` (depende de 1 e 2).
4. `qa`.

## 5. QA
- `cd api && FAKE_GENERATORS=1 pytest`.
- `POST /contents` (marca `default`):
  - cena de vídeo sem voz e sem duration → 422;
  - com duration e sem voz → 201.
- Rodar o worker e conferir:
  - `scene.resolved` valida em `ResolvedVideoScene`;
  - toda `key` existe em `storage/`;
  - `duration_ms` > 0;
  - `narration.audio_key`/`timestamps_key` existem no storage;
  - `type=image` sem campos de áudio/tempo.
- Gerador com falha simulada → job `prepare` falha com `error` preenchido e a cena não fica com `resolved` parcial.
- Redo do `prepare` regrava o `resolved`; mudar `brand.defaults` sem redo não altera o `resolved`.
- POST com `remote_asset.slug` inexistente → 422; com `query` → 422 (campo removido).
- `ai` com `content_type: video` → `key` mp4 com `duration_ms`.
- html `animated` → mp4 com duração igual à da narração.
- Dedupe:
  - 2 cenas com o mesmo prompt de IA → um arquivo em `contents/{uid}/assets/{hash}.*`, e as duas `key` são iguais;
  - prompt único → arquivo na pasta da cena, sem pasta `assets/` do conteúdo.
- Timestamps:
  - edge/polly → `timestamps_source=native`;
  - google/kokoro/local_file → `whisper`;
  - `words` inline no resolved é igual ao conteúdo de `timestamps_key`.
- Teste manual com cada provedor real que tiver credencial no `.env`.
