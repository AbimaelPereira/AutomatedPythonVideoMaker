# Contrato: viewer web somente leitura

Data: 2026-12-14 · Branch: reestruturacao · Status: planejamento revisado (sem código)

## 1. Objetivo

Ver, sem alterar dados, conteúdos, cenas, narração, assets, jobs e publicações de uma marca. Uso local, um usuário, sem login. Atualiza sozinho enquanto houver produção.

## 2. Decisões fixas

- `viewer/server.py`: FastAPI, só GET. Roda no venv da api: `uv run --project api python viewer/server.py`. Bind `127.0.0.1:8780` (uvicorn).
- Reusa `app.core.config.settings`, `app.core.db` (engine/session), models, `app.core.storage.LocalStorage`, `app.contents.status.build_status` e `app.jobs.plan.current_jobs`. Não usa `get_principal` (faz commit) nem `refresh_status` (grava).
- Sessão: `SET SESSION TRANSACTION READ ONLY` em cada conexão (evento `connect` do engine próprio do viewer). Nunca `commit`.
- Nenhuma mudança em `api/app/**`, `database/**`. Sem migration.
- Sem login: marca na URL (`/m/:slug`). Só `app_brands.is_active = 1`.
- Marca `default` aparece, com etiqueta "teste" (`is_test`).
- Última marca usada: `localStorage` (só UI).
- Fora de escopo (cortado): gostei/não gostei, "copiar marcados", pastas de storage sem linha em `app_contents`, percentual de upload (não existe no banco).
- `viewer/index.html` (Tailwind CDN) é apagado quando `viewer/web/dist` existir (commit do frontend).
- Textos pt-BR. Datas exibidas no fuso do navegador.

## 3. Onde estão os dados (verificado no código e no banco)

- Marca: `app_brands(slug, name, description, theme, is_active)`. `theme.colors = {bg, fg, muted, accent, surface, on_accent}` (todas as marcas têm). `theme.logos` = `{symbol?: {light, dark}, full?: {light, dark}}` com chaves de storage; `default` = `null`; lojão e psychology têm `symbol` e `full`; devocional e hacker só `symbol`.
- Conteúdo: `app_contents(uid, brand_id, parent_id, title, type['video'|'image'], preview_mode['none'|'auto'|'approve'], status, request, settings, video_key, audio_key, output_key, error, created_at, updated_at)`.
- Cena: `app_content_scenes(position, chapter_id, request, resolved, status, preview_key, preview_keys, approved_at, output_key, preview_ms, render_ms, error, updated_at)`. `preview_keys` costuma ser `NULL` (fallback `[preview_key]`, como em `build_status`).
- `resolved` (schema `api/app/contents/resolved.py`): chaves raiz `version, scene, settings, output`.
  - `scene.duration_ms` (autoritativa; não há coluna). Duração do conteúdo = soma das cenas.
  - `scene.narration = {text, audio_key, timestamps_source['native'|'whisper'], words[{word,start_ms,end_ms}]}` ou ausente/null. `timestamps_key` obsoleto: ignorar.
  - `scene.sfx`, `scene.visual_elements`, `scene.motion`, `scene.filters` contêm chaves de storage (campos `key`).
  - `settings.subtitle = {enabled, style['classic'|'karaoke'], max_words, font{key}, ...}`; `settings.background.audio` (música).
  - Legenda é queimada pelo studio; não existe `.srt`/`.vtt`.
- Saídas no storage (`contents/<uid>/`): `video.mp4` (concat), `audio.m4a`, `output.mp4` (final, = `output_key`), `scenes/NN/output.mp4` (ou `.png` em image), `scenes/NN/preview*.png`, `scenes/NN/narration.*`, `transitions/NN-MM.mp4`, `assets/<sha256>.<ext>` (prepare), `assets/.meta/*.json` (oculto). Limpeza apaga `contents/<uid>` após 24 h: arquivo ausente = `url: null`.
- Thumb: conteúdo filho (`parent_id`) `type=image`; imagem = `output_key` do filho.
- Jobs: `app_jobs(id, content_id, scene_id, superseded_by, type, status, attempts, error, started_at, finished_at)`. `status ∈ pending|running|done|failed|superseded`. Vigentes = `current_jobs()` (`api/app/jobs/plan.py`).
- YouTube: `app_brand_account_youtube_publications(uid, account_id, content_id, source['api'|'imported'], thumbnail_content_id, status, approval, scheduled_at, published_at, external_url, attempts, next_attempt_at, error, title, description, tags, privacy, made_for_kids, created_at)`. Conta: `app_brand_account_youtube.channel_title`. Importados (169) têm `content_id NULL`.
- Instagram: `app_brand_account_instagram_publications(uid, account_id, content_id, thumbnail_content_id, status, approval, scheduled_at, published_at, external_url, attempts, next_attempt_at, error, media_type['reels'|'image'|'carousel'|'story'], caption, created_at)`. Conta: `app_brand_account_instagram.username`.
- Status de publicação: `waiting_content | awaiting_approval | queued | uploading | scheduled | published | failed | canceled`. `approval ∈ required|auto`.
- NUNCA expor: `access_token`, `refresh_token`, `token_expires_at`, `token_refreshed_at`, `upload_session_url`, `remote_id`, `media_urls`, `external_id`, `ig_user_id`, `channel_id`, `app_api_tokens.*`, `app_users.*`, `app_brands.defaults`, `request_hash`. O viewer monta dicts explícitos; nunca serializa model inteiro.

### Fusos (serialização: ISO 8601 sempre com offset)
- UTC (MySQL `@@system_time_zone = UTC`, default `CURRENT_TIMESTAMP(3)`): `created_at`, `updated_at` de todas as tabelas.
- UTC (`publications/state.py: utcnow`): `scheduled_at`, `published_at`, `next_attempt_at` de publicações. Saída com `Z`.
- Hora local do host (`datetime.now()`; host = `America/Sao_Paulo`, -03:00): `app_jobs.started_at/finished_at` (`worker/loop.py`, `worker/recovery.py`) e `app_content_scenes.approved_at` (`contents/service.py`). Saída com offset local via `dt.astimezone()` (naive tratado como local).

## 4. Em andamento (polling)

- Job ativo = vigente com `status ∈ {pending, running}`.
- Conteúdo `in_progress` = tem job ativo E status derivado ∉ {`failed`, `awaiting_approval`}. Cobre prepare, **preview** (status `prepared`/cena `previewed` com job `preview` ativo), render, concat, mux e thumb.
- Cena `in_progress` = tem job vigente da cena ativo E status ∉ {`failed`, `awaiting_approval`}.
- Publicação `in_progress` = `status ∈ {waiting_content, queued, uploading}`. `scheduled`/`awaiting_approval` = parado.
- Detalhe (E3): `in_progress` do conteúdo OU de algum filho OU de alguma publicação dele.
- Lista/fila: `any_in_progress` = algum item da página com `in_progress`.
- Cliente: intervalo 3 s enquanto `in_progress`/`any_in_progress`; senão 30 s (pega produção nova). Pausa com `document.visibilityState = hidden`, lê ao voltar. Erro de rede: retry em 10 s, indicador discreto "offline".
- Preservar estado:
  - Aba no path, cena no hash, filtros na query string. Rolagem e player fora do dado.
  - Reconciliar por chave estável (`uid`, `position`, `id`, `key`); nunca trocar a árvore por skeleton após a 1ª carga.
  - `<audio>`/`<video>`: `key` React fixa por URL; não reatribuir `src` se igual; arquivo que passou a existir só ganha `src` se o player estiver parado.
  - E4/E5/E6 recarregam só quando `updated_at` de E3 muda.

## 5. Telas

- `/`: cards de marca (logo `symbol`, fallback inicial do nome sobre `accent`; etiqueta "teste" em `default`).
- `/m/:slug`: lista de conteúdos (busca, filtros status/tipo, paginação, capa, status, progresso).
- `/m/:slug/publicacoes`: fila de publicações (título, destino = rede + conta, agendamento, publicado, status, link, thumb, erro). Filtros rede/status.
- `/m/:slug/c/:uid/:aba`, abas:
  - `video`: player do `output_url` (fallback `video_url`), `audio_url`, ratio/dimensões, duração, status, erro.
  - `cenas`: grade por cena: previews, render, duração, status, erro, `approved_at`, `preview_ms`, `render_ms`. Âncora `#cena-NN`.
  - `narracao`: por cena, player de áudio ao lado do texto; palavra atual destacada via `words` + `currentTime`; `timestamps_source`; config de legenda.
  - `assets`: arquivos do prepare + chaves usadas no `resolved` + transições; preview inline (imagem/vídeo/áudio), tamanho, cenas que usam.
  - `json`: `request`, `settings` e `request`/`resolved` por cena, colapsáveis; copiar bloco.
  - `publicacao`: publicações do conteúdo + thumbs filhas.
  - `jobs`: jobs vigentes (tipo, cena, status, tentativas, início, fim, duração, erro) + contagem de substituídos.
- Cabeçalho fixo da página do conteúdo: título, UID (copiar), tipo, status, progresso, timeline de cenas (largura ∝ `duration_ms`, miniatura `thumb_url`, clique → `/cenas#cena-NN`).
- Visual: tema claro neutro (`#E8EBEF` fundo, `#FFFFFF` superfície, `#161A23` tinta, `#5B6474` secundário); destaque = `accent` da marca, texto sobre ele = `on_accent`. Responsivo (375 e 1280 px), foco visível, `prefers-reduced-motion`.

## 6. Contrato de endpoints (somente GET)

- Prefixo `/api`. JSON UTF-8. Erros: `404 {"detail": string}` (marca inexistente/inativa, conteúdo de outra marca). Outros métodos: `405`. Query inválida: `422` padrão FastAPI.
- `*_url` = `"/storage/" + key` se a chave não é nula E o arquivo existe; senão `null`.
- `error` (jobs, conteúdo, cenas, publicações): passa por `sanitize()` antes de sair: substitui por `[oculto]` os trechos que casam `(?i)(bearer\s+\S+|(access_token|refresh_token|token|key|signature|sig)=[^&\s"]+|ya29\.[\w-]+|EAA[\w]+)` e corta em 2000 chars.

### Tipos (fonte da verdade para back e front)

```ts
type ISO = string;            // ISO 8601 com offset ("Z" ou "-03:00")
type Url = string | null;     // "/storage/<key>" ou null
type ContentStatus = "queued"|"preparing"|"prepared"|"awaiting_approval"|"rendering"|"rendered"|"failed";
type SceneStatus = "pending"|"preparing"|"prepared"|"previewed"|"awaiting_approval"|"rendering"|"rendered"|"failed";
type JobType = "prepare"|"preview"|"render_video"|"render_transition"|"render_image"|"render_audio"|"concat_video"|"mux";
type JobStatus = "pending"|"running"|"done"|"failed";
type PubStatus = "waiting_content"|"awaiting_approval"|"queued"|"uploading"|"scheduled"|"published"|"failed"|"canceled";
type Network = "youtube"|"instagram";

interface Brand {                    // E1
  slug: string; name: string; description: string | null; is_test: boolean;
  colors: { bg: string; fg: string; muted: string; accent: string; surface: string; on_accent: string };
  logo: { symbol_url: Url; full_url: Url } | null;   // light; null se theme.logos ausente
}
interface Progress { done: number; total: number }
interface ContentListItem {          // E2
  uid: string; title: string | null; type: "video"|"image";
  status: ContentStatus; in_progress: boolean; progress: Progress;
  created_at: ISO; updated_at: ISO; scene_count: number; duration_ms: number | null;
  cover_url: Url; parent_uid: string | null; children_count: number;
  publications: { network: Network; status: PubStatus }[];
  error: string | null;
}
interface ContentList { total: number; any_in_progress: boolean; items: ContentListItem[] }
interface Step { step: JobType; status: "pending"|"running"|"done"|"failed"; done: number; total: number }
interface Scene {
  position: number; chapter: number | null; status: SceneStatus; in_progress: boolean;
  duration_ms: number | null; approved_at: ISO | null; preview_ms: number | null; render_ms: number | null;
  error: string | null;
  preview_urls: Url[];       // [] se nenhum
  output_url: Url; thumb_url: Url;   // thumb = preview_urls do meio ?? output_url se .png ?? null
  has_narration: boolean; word_count: number;
}
interface Job {
  id: number; scene_position: number | null; type: JobType; status: JobStatus; attempts: number;
  error: string | null; started_at: ISO | null; finished_at: ISO | null; duration_ms: number | null;
}
interface Publication {
  network: Network; uid: string; status: PubStatus; in_progress: boolean; approval: "required"|"auto";
  imported: boolean;                  // youtube source='imported'
  account: string | null;             // channel_title | "@" + username
  content_uid: string | null; content_title: string | null;
  title: string | null;               // youtube title; instagram null
  text: string | null;                // youtube description | instagram caption
  tags: string[] | null; privacy: "public"|"unlisted"|"private" | null; made_for_kids: boolean | null;
  media_type: "reels"|"image"|"carousel"|"story" | null;
  scheduled_at: ISO | null; published_at: ISO | null; created_at: ISO;
  external_url: string | null; thumb_url: Url;   // output_key do thumbnail_content_id
  attempts: number; next_attempt_at: ISO | null; error: string | null;
}
interface ContentChild { uid: string; title: string | null; status: ContentStatus; in_progress: boolean; thumb_url: Url }
interface ContentDetail {            // E3
  uid: string; title: string | null; type: "video"|"image"; preview_mode: "none"|"auto"|"approve";
  status: ContentStatus; in_progress: boolean; progress: Progress; steps: Step[];
  created_at: ISO; updated_at: ISO; error: string | null;
  output: { ratio: string; width: number; height: number; quality: string | null } | null; // resolved.output da cena 1
  duration_ms: number | null;
  video_url: Url; audio_url: Url; output_url: Url;
  scenes: Scene[]; jobs: Job[]; superseded_jobs: number;
  parent: { uid: string; title: string | null } | null;
  children: ContentChild[];
  publications: Publication[];
}
interface ContentJson {               // E4
  request: unknown; settings: unknown;
  scenes: { position: number; chapter: number | null; request: unknown; resolved: unknown | null }[];
}
interface NarrationScene {            // E5
  position: number; duration_ms: number | null;
  text: string | null; audio_url: Url;
  timestamps_source: "native"|"whisper" | null;
  words: { word: string; start_ms: number; end_ms: number }[];
}
interface Narration {
  scenes: NarrationScene[];
  subtitle: { enabled: boolean; style: "classic"|"karaoke"; max_words: number } | null; // resolved.settings.subtitle da cena 1
}
interface AssetFile {                 // E6
  key: string; url: Url;
  kind: "image"|"video"|"audio"|"font"|"other";   // pela extensão
  origin: "prepare"|"library"|"transition";       // contents/<uid>/assets | assets/ | contents/<uid>/transitions
  size_bytes: number | null;          // null se não existe
  used_by: number[];                  // posições de cena (vazio p/ transição e arquivo não referenciado)
}
interface PublicationList { any_in_progress: boolean; total: number; items: Publication[] } // E7
```

### Endpoints

| # | Rota | Resposta |
|---|---|---|
| E1 | `GET /api/brands` | `Brand[]` (ordem: `name`; `default` por último) |
| E2 | `GET /api/brands/{slug}/contents?q=&status=&type=&limit=50&offset=0` | `ContentList` |
| E3 | `GET /api/brands/{slug}/contents/{uid}` | `ContentDetail` |
| E4 | `GET /api/brands/{slug}/contents/{uid}/json` | `ContentJson` |
| E5 | `GET /api/brands/{slug}/contents/{uid}/narration` | `Narration` |
| E6 | `GET /api/brands/{slug}/contents/{uid}/assets` | `{ files: AssetFile[] }` |
| E7 | `GET /api/brands/{slug}/publications?network=&status=&limit=100&offset=0` | `PublicationList` |
| E8 | `GET /storage/{key:path}` | arquivo |
| E9 | `GET /{qualquer}` | SPA |

Regras por endpoint:
- E2: `q` busca `uid` e `title` (LIKE, case-insensitive). `status` filtra a coluna cache `app_contents.status`; `type` ∈ `video|image`; `limit` 1–200. Ordem `created_at` desc. Exclui filhos (`parent_id IS NOT NULL`) da lista; aparecem em `children_count`. `status`/`progress`/`in_progress` vêm de uma query agregada de jobs vigentes (`superseded_by IS NULL AND status <> 'superseded'`) por `content_id` da página — sem N chamadas a `build_status`. `status` = coluna cache. `duration_ms` = soma de `JSON_EXTRACT(resolved,'$.scene.duration_ms')`, `null` se alguma cena sem `resolved`. `cover_url` = thumb filho ?? `output_key` se png ?? 1ª cena `thumb_url` ?? null.
- E3: base = `build_status()`; acrescenta o resto. `jobs` = vigentes ordenados por `scene_position`, `id`. `duration_ms` (job) = `finished_at - started_at`. Publicações do conteúdo (as duas redes), ordem `created_at`.
- E4: valores crus das colunas JSON, sem transformação.
- E5: `text` = `resolved.scene.narration.text` ?? `request.narration` (string) ?? null. Cena sem narração: `audio_url=null`, `words=[]`, `timestamps_source=null`.
- E6: lista `contents/<uid>/assets/*` (sem `.meta`, sem dotfiles) e `contents/<uid>/transitions/*`; soma toda string em campo `key` dentro de `resolved` (recursivo) como `library` se começar com `assets/` ou `prepare` se começar com `contents/<uid>/assets/`. Dedupe por `key`. Ordem: `origin`, `key`.
- E7: inclui importados. Ordem `COALESCE(published_at, scheduled_at, created_at)` desc. `total` = contagem com filtros.
- E8: allowlist de prefixos `contents/` e `assets/`; qualquer outro (`tmp/`, raiz) = 404. Algum segmento começando com `.` = 404. Caminho via `LocalStorage().path(key)` (`ValueError` → 404); só arquivo regular. Suporta `Range: bytes=a-b` → 206 + `Content-Range` + `Accept-Ranges: bytes` (`starlette.responses.FileResponse` já faz; usar ele). `Cache-Control: no-cache`.
- E9: caminho sem prefixo `/api` ou `/storage`: arquivo de `viewer/web/dist/` se existir, senão `dist/index.html`. Sem `dist`: 200 texto "rode npm run build em viewer/web".

### Exemplo E3 (resumo)

```json
{"uid":"01M9TD4VY8ZJCP1QS25ND20BCD","title":"ugc-casa 2026-12-14","type":"video","preview_mode":"auto",
 "status":"rendered","in_progress":false,"progress":{"done":9,"total":9},
 "steps":[{"step":"render_video","status":"done","done":3,"total":3}],
 "created_at":"2026-12-14T16:40:00.000Z","updated_at":"2026-12-14T16:52:00.000Z","error":null,
 "output":{"ratio":"9:16","width":1080,"height":1920,"quality":"high"},"duration_ms":30108,
 "video_url":"/storage/contents/01M9TD4VY8ZJCP1QS25ND20BCD/video.mp4",
 "audio_url":"/storage/contents/01M9TD4VY8ZJCP1QS25ND20BCD/audio.m4a",
 "output_url":"/storage/contents/01M9TD4VY8ZJCP1QS25ND20BCD/output.mp4",
 "scenes":[{"position":1,"chapter":null,"status":"rendered","in_progress":false,"duration_ms":10036,
   "approved_at":null,"preview_ms":null,"render_ms":20222,"error":null,"preview_urls":[],
   "output_url":"/storage/contents/01M9TD4VY8ZJCP1QS25ND20BCD/scenes/01/output.mp4","thumb_url":null,
   "has_narration":true,"word_count":40}],
 "jobs":[{"id":1,"scene_position":1,"type":"render_video","status":"done","attempts":1,"error":null,
   "started_at":"2026-12-14T13:51:02.110-03:00","finished_at":"2026-12-14T13:51:22.330-03:00","duration_ms":20220}],
 "superseded_jobs":0,"parent":null,"children":[],
 "publications":[{"network":"youtube","uid":"01M9TD4VYZJQP2HNZHN5XAQ78D","status":"scheduled","in_progress":false,
   "approval":"auto","imported":false,"account":"Lojão Preço Caído","content_uid":"01M9TD4VY8ZJCP1QS25ND20BCD",
   "content_title":"ugc-casa 2026-12-14","title":"Achadinhos ... #shorts","text":"...","tags":["casa"],
   "privacy":"public","made_for_kids":false,"media_type":null,"scheduled_at":"2026-12-15T00:34:00.000Z",
   "published_at":null,"created_at":"2026-12-14T16:40:01.000Z","external_url":"https://youtu.be/QzW_ghAeyog",
   "thumb_url":null,"attempts":0,"next_attempt_at":null,"error":null}]}
```

## 7. Tarefas por agente

### A. `api-dev` (haiku): `viewer/server.py`
- Arquivos: `viewer/server.py` (reescrita); `api/tests/test_viewer.py` (novo).
- Não tocar: `api/app/**`, `database/**`, `viewer/web/**`.
- Implementar E1–E9 exatamente com os tipos do §6; `in_progress` do §4; fusos do §3; `sanitize()`.
- Pronto quando:
  - `uv run --project api pytest api/tests/test_viewer.py` passa (marca `default`, sem escrita; usa a fixture de banco dos testes da api).
  - Teste de chaves: nenhuma resposta de E1–E7 contém chave da lista "NUNCA expor".
  - POST/PUT/PATCH/DELETE → 405; `/storage/../api/.env`, `/storage/%2e%2e/...`, `/storage/tmp/x`, `/storage/contents/<uid>/assets/.meta/x.json` → 404; Range → 206.
  - Sobe só em `127.0.0.1:8780`.

### B. `studio-dev` não participa. Frontend: agente `general-purpose` (sonnet), skill `frontend-design`
- Arquivos: `viewer/web/{package.json,vite.config.ts,tsconfig.json,index.html}`, `viewer/web/src/**` (tipos do §6 copiados em `src/types.ts`). Apagar `viewer/index.html`. `.gitignore`: adicionar `viewer/web/node_modules/` e `viewer/web/dist/`.
- Stack: Vite + React + TypeScript + React Router; CSS com variáveis; fontes `@fontsource` (Bricolage Grotesque, Instrument Sans, JetBrains Mono). Sem lib de UI pesada.
- Dev: proxy `/api` e `/storage` → `127.0.0.1:8780`. Até o backend existir: mocks em `src/mocks/` tipados com `src/types.ts` (sem dados de produção copiados; apagar na integração).
- Pronto quando:
  - `npm run build` e `npx tsc --noEmit` passam.
  - Todas as telas/abas do §5; aba na URL; timeline clicável.
  - Polling do §4 sem perder aba, rolagem ou áudio/vídeo tocando.
  - Logo de marca com fallback; `is_test` com etiqueta.
  - 375 px e 1280 px sem overflow horizontal; foco visível; `prefers-reduced-motion`.

## 8. Ordem e dependências

1. Pré-requisito (usuário): commitar `viewer/` atual e este contrato (sem commit não há worktree).
2. Em paralelo: A e B (worktrees separados; só dependem do §6).
3. Integração: `npm run build`; subir `viewer/server.py`; B remove mocks.
4. `qa`.

Mudança de campo = atualizar §6 antes.

## 9. Como o `qa` valida

- Estático: `git diff --stat -- api/app database` vazio; `viewer/server.py` só com `@app.get`; nenhum `commit()`.
- Automático: `pytest api/tests/test_viewer.py`; `npm run build`; `npx tsc --noEmit`.
- Contrato: `curl` E1–E8 e validar campos/tipos contra §6 com: `default`, `lojao-preco-caido` (logo `full`), `devocional-com-jesus`; conteúdos `01M9TD4VY8ZJCP1QS25ND20BCD` (rendered), `01M9TDV9Z8H2M24CNP6AD92RZR` (vídeo com narração), um `type=image` filho (`parent_uid`), uma publicação importada (`imported=true`, `content_uid=null`).
- Segredos: `grep -iE "access_token|refresh_token|upload_session_url|remote_id|media_urls|external_id|password|token_hash|defaults"` nas respostas de E1–E7 = vazio.
- Fusos: `started_at` de job bate com o valor do banco + `-03:00`; `scheduled_at` de publicação bate com o banco + `Z`.
- Segurança: traversal/prefixos/dotfiles → 404; `curl -X POST` → 405; porta não escuta em `0.0.0.0`.
- Polling (Playwright): conteúdo com job ativo (criar um de teste na marca `default` via API, ou preview `auto`) → requisição a cada ~3 s; aba, `scrollY` e `audio.currentTime` mantidos; cai para 30 s quando `in_progress=false`.
- Dados: contagens de E2/E7 batem com `SELECT` no banco.
- Relatório: PASS/FAIL por item com arquivo.
