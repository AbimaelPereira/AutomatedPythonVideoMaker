# Reestruturação do projeto

Resumo da conversa de planejamento (iniciada em 2026-11-26). Branch `reestruturacao`, banco `anonimo_reestruturacao`.

## Objetivo

Separar responsabilidades que hoje estão misturadas no motor legado (`_videomaker`):

- **studio** (motor novo) passa a ser só composição e renderização: recebe arquivos já prontos (imagens, vídeos, áudios, timestamps) e um JSON com caminhos, e gera o PNG ou o MP4. Nada de chamar API externa.
- **API nova**, criada do zero pelo usuário (não é adaptar a `api/` atual): tudo que é IA (imagem, vídeo, texto, TTS, transcrição), downloads, remote assets e uploads (YouTube, Instagram, R2, futuramente Pinterest).
- **Banco** no lugar dos JSONs espalhados (channels_config, caches, manifest etc.).

## Estado atual (2026-11-27, fim do dia)

Meta: o pedido entra na API e sai o MP4 (ou PNG) final. **Funciona de ponta a ponta** (testes E2E reais com o studio).

### Feito (tudo na branch `reestruturacao`, sem push)
- **API**: `POST/GET/PUT /contents`, plano de jobs, status derivado, `POST /contents/{uid}/approve`. Uso: `docs/api-contents.md`; pedido: `docs/contracts/content-request.md`.
- **Prepare real** (IA, TTS, timestamps, materiais): `docs/contracts/2026-11-27-prepare-resolved.md` (resolved v2).
- **Preview** `none | auto | approve` (padrão `auto`), mostra o meio da cena: `docs/contracts/2026-11-27-preview-approve.md`.
- **Áudio**: música sorteada por capítulo/conteúdo (`loop`/`playlist`), ducking opcional (desligado por padrão, só na música), SFX por cena, preenchimento de pasta por duração (`segments`): `docs/contracts/2026-11-27-audio-ducking-sfx.md`.
- **Motor `studio/`** (CLI Python + FFmpeg, chamado pelo worker via subprocess; `studio/CLAUDE.md`):
  - V1: `frame` (preview/imagem), `render-scene`, `render-audio`, `concat`, `mux` — `docs/contracts/2026-11-27-studio-v1.md`.
  - V2: `text_box`, elementos `video`/`directory`, animação de entrada/saída, motion de elemento, filtros, transições, sombra de legenda — `docs/contracts/2026-11-27-studio-v2.md`.
  - Emendas com mistura entre cenas (`render_junction`, concat v2 `-c copy`) — `docs/contracts/2026-11-27-studio-junctions.md`.
- Decisões do usuário: 30 fps fixo; a transição cobre a legenda (como no legado); ducking desligado por padrão.
- Testes: `api/` 389 (inclui 2 E2E `-m studio`), `studio/` 168.

### Problemas abertos
1. **Pastas apagadas no merge da A3 (`8c053da`)**: o branch trazia symlinks do `worktree-setup.sh`; o checkout trocou 8 pastas ignoradas por links para si mesmas. Conteúdo provavelmente perdido (não está no git): `database/backups`, `_videomaker/assets/sem-fundo`, `_videomaker/libs/Whisper/venv-whisper`, `_videomaker/tests/{_work,baseline,fixtures/assets}`, `.claude/projects`, `.claude/worktrees`. Os links foram trocados por pastas vazias às 19:11. Usuário vai verificar se tem cópia. Os caminhos agora estão no `.gitignore` (raiz).
   - Causa a corrigir: `.claude/scripts/worktree-setup.sh` cria symlinks que os agentes acabam commitando. Ajustar o script (ou `.gitignore`/`info/exclude`) e checar `git ls-files -s | awk '$1==120000'` antes de todo merge.
2. **Concat v2 com erro de 1 quadro**: conteúdo real `01M8FG2KF8ZG601QV5Q73C5DW1` (4 cenas, 3 emendas dissolve, durações de narração real) falhou no `concat_video`: "438 quadros, esperado 437". Cenas, emendas e `audio.m4a` estão prontos no storage; reproduzir com o `concat.json` dele e corrigir em `studio/studio/concat.py` com teste de regressão (4 cenas, durações não redondas). Prévia montada à mão: `ffmpeg xfade` fora do pipeline.
3. Icon exige nome Iconify `prefixo:nome` (ex.: `noto:rocket`); `rocket` falha no prepare. Considerar validar com 422 no pedido.
4. `junction.type` não é validado com 422 no pedido (só falha no job, erro 5).
5. Redo de cena que muda `junction.type` não reprepara a cena vizinha (`in_frames` fica velho; concat dá erro 2).
6. Narração mais longa que o slot da cena é truncada no `render-audio` (só loga aviso).

## Próximos passos
1. Resolver os problemas 1 e 2 acima.
2. **Endpoints isolados dos geradores** (gerar só uma imagem, um vídeo ou uma narração).
3. **Uploads/publicações** (usuário vai explicar), registro de IA e as pendências abaixo.
4. Performance do render em vídeos longos.

## Como um conteúdo é produzido (visão aprovada pelo usuário)

1. **Pedido chega na API** (vídeo ou imagem).
2. **Prepare** (na API): gera e obtém tudo que o conteúdo precisa.
   - imagens e vídeos de IA, narrações (TTS), elementos visuais (html/icon), remote assets baixados;
   - tudo salvo separado por cena;
   - ao final, gera o JSON resolvido (só caminhos/chaves) para o editor;
   - vale para vídeo e para imagem.
3. **Composição e render** (studio):
   - imagem: gera o PNG final;
   - vídeo: preview de baixa qualidade de todas as cenas (rápido) → MP4 de cada cena → MP4 final;
   - tem que ser possível refazer só uma cena (ex.: cena 5) e reconcatenar o vídeo.
4. **Thumbnail** de modo cena é só mais uma imagem gerada pelo pipeline, salva com o conteúdo e depois enviada ao destino.

## Aprovado

### API nova: base
- `api/` antiga apagada na branch (continua na `main`); recriada do zero no mesmo lugar.
- Python 3.12 via `uv`, FastAPI, **SQLAlchemy 2.0** (no lugar do SQLModel), pymysql síncrono. Models só mapeiam as tabelas do Flyway.
- Estrutura por domínio: `app/core` (config, db, auth, security), `app/{brands,users,contents,jobs}`, `worker/`, `tests/`.
- Auth: `Authorization: Bearer <token>` de `app_api_tokens` (sha256); token = 1 usuário + 1 marca. Criação via `uv run python -m app.cli create-token`.
- Testes no banco da branch, dentro de transação desfeita no fim.
- `api/.env`: `MYSQL_*`, `ENVIRONMENT` e as variáveis dos geradores (ver `api/.env.example`). JWT e `FRONTEND_URL` removidos.

### Motor de vídeo: tudo via FFmpeg
- O studio renderiza **tudo** por filtergraph do FFmpeg (`filter_complex`): fundo, zoom/pan, overlays, fade/transições, motion e áudio. Legendas em `.ass` (libass).
- **Sem MoviePy** e sem composição frame a frame em Python/numpy. Elemento que o FFmpeg não faz direto é pré-renderizado (PNG ou vídeo com alpha) e entra como overlay.
- Motivo (benchmark de 2026-11-27, cena de 18s em 1080p): render da cena levou ~27s pelo FFmpeg e ~155s pelo MoviePy.
- Linguagem continua Python: o ganho vem do FFmpeg, não da linguagem.
- **Um encode só**: cada cena já sai no formato final (codec, resolução, fps, preset) e o vídeo final é concatenado com `-c copy`, sem reencode. Hoje há dois encodes (cena em `ultrafast` crf12 + reencode final em `slow` crf18, ~25s a cada 18s de vídeo).

### Motor de vídeo e motor de áudio separados
1. **Timeline** primeiro: a duração de cada cena vem da narração; os dois motores leem os mesmos tempos.
2. **Motor de vídeo**: MP4 de cada cena **sem áudio** → concat com `-c copy`.
3. **Motor de áudio**: narração + música de fundo + SFX numa faixa só, com normalização de volume uma vez no vídeo inteiro.
4. **Mux** final: `-c:v copy -c:a aac` (segundos).
- Trocar música/volume refaz só áudio + mux; refazer uma cena refaz só ela + concat + mux. Os motores podem rodar em paralelo.
- Cuidados: duração de cada cena em frames inteiros (ex.: 538 frames a 30fps) e o áudio seguindo a mesma duração, senão a legenda escorrega; narração mudou → vídeo da cena também é refeito; SFX ligados ao visual (ex.: whoosh na transição) são eventos da timeline; preview de cena com som = mux da cena com o trecho dela do áudio.

### Divisão de responsabilidades
- TTS vai para a API como IA: endpoint tipo `/ai/tts`.
- Whisper vai para a API com endpoint próprio de transcrição, e também como etapa opcional dentro do TTS (para provedores que não geram timestamps por palavra) e para narração já gravada.
- Elementos `html/icon` (Chromium) e `SilenceRemover` ficam na API (parte do prepare); o studio recebe os arquivos já gerados.

### Branches e bancos
- `main` resetada para `b611a40` (force push) e usa o banco `anonimo`, restaurado ao estado desse commit.
- `reestruturacao` tem todo o trabalho novo e usa o banco `anonimo_reestruturacao` (definido no `database/flyway.toml` da branch).

### Tabelas criadas (migrations aplicadas)

**`app_brands`**: marca que publica conteúdo, com os padrões de criação.
- `id`, `slug` (único), `name`, `description`, `defaults` (JSON), `is_active`, `created_at`, `updated_at`

**`app_brand_account_youtube`**: canal do YouTube da marca.
- `id`, `brand_id`, `channel_id` (único), `channel_title`, `access_token`, `refresh_token`, `token_expires_at`, `default_privacy`, `default_category_id`, `is_active`, `created_at`, `updated_at`

**`app_brand_account_instagram`**: conta do Instagram da marca.
- `id`, `brand_id`, `ig_user_id` (único), `username`, `access_token`, `token_expires_at`, `is_active`, `created_at`, `updated_at`

**`app_contents`**: um vídeo ou uma imagem da marca.
- `id`, `uid` (ULID, único, identificador público usado na API), `brand_id`, `title`, `type` (video | image), `preview_mode` (none | auto | approve; copiado do pedido), `status` (queued | preparing | prepared | awaiting_approval | rendering | rendered | failed), `request` (JSON: pedido original inteiro), `settings` (JSON: padrões da marca + pedido, congelados), `video_key` (cenas concatenadas sem áudio), `audio_key` (faixa final: narração + música + SFX), `output_key` (chave do arquivo final no storage; mux de vídeo + áudio), `error`, `created_at`, `updated_at`

**`app_content_chapters`**: capítulos opcionais do conteúdo.
- `id`, `content_id`, `position` (único por conteúdo), `title`, `settings` (JSON: ex.: música própria do capítulo), `created_at`, `updated_at`

**`app_content_scenes`**: cenas do conteúdo.
- `id`, `content_id`, `chapter_id` (NULL quando não há capítulos), `position` (ordem global no conteúdo, única), `request` (JSON: cena como chegou no pedido), `request_hash`, `resolved` (JSON: cena com arquivos já gerados, entrada do studio), `status` (pending | preparing | prepared | previewed | awaiting_approval | rendering | rendered | failed), `preview_key` (PNG rápido de baixa qualidade, para revisar antes do render), `approved_at` (quando o preview foi aprovado; só `preview_mode=approve`; NULL = aguardando; zerado ao refazer a cena), `output_key` (MP4 da cena sem áudio, ou PNG se imagem), `preview_ms`, `render_ms` (tempo em ms de cada etapa), `error`, `created_at`, `updated_at`

**`app_jobs`**: fila de tarefas lida pelo worker (processo Python rodando em loop, separado da API).
- `id`, `content_id`, `scene_id` (NULL = conteúdo inteiro), `type` (prepare | preview | render_video | render_junction | render_audio | concat_video | mux | render_image), `status` (pending | running | done | failed), `attempts`, `error`, `started_at`, `finished_at`, `created_at`, `updated_at`
- Fluxo: ver "Jobs do conteúdo" abaixo.

### Jobs do conteúdo
`type` diz a etapa; `scene_id` diz o escopo (cena ou conteúdo inteiro). Vídeo com 10 cenas:

| Ordem | `type` | Escopo | Qtd | Pode começar quando |
|---|---|---|---|---|
| 1 | `prepare` | cena | 10 | o pedido chegar |
| 2 | `preview` | cena | 10 | `prepare` da mesma cena terminar (só se `preview_mode` != `none`) |
| 3 | `render_video` | cena | 10 | `prepare` da mesma cena terminar; em `preview_mode=approve`, também `preview` da cena `done` e `approved_at` preenchido |
| 4 | `render_junction` | cena (a da esquerda) | 9 | só com `junction.duration` > 0: `render_video` das cenas N e N+1 terminarem; par com `type: none` termina `done` sem arquivo (saída em `contents/<uid>/junctions/NN-MM.mp4`) |
| 5 | `render_audio` | conteúdo | 1 | todos os `prepare` terminarem (precisa das durações) |
| 6 | `concat_video` | conteúdo | 1 | todos os `render_video` e `render_junction` terminarem |
| 7 | `mux` | conteúdo | 1 | `concat_video` e `render_audio` terminarem |

- Imagem: `prepare` → `render_image`.
- A API cria o plano inteiro como `pending` quando o pedido chega; o usuário vê tudo desde o início.
- O worker só pega um job quando as dependências da coluna "Pode começar quando" terminaram. Regra no código, sem coluna nova.
- Refazer a cena 5: recria `prepare`(5), `render_video`(5), as `render_junction` vizinhas (4-5 e 5-6; só 1 nas pontas), `render_audio`, `concat_video`, `mux`. Mudou motion/SFX da cena: idem (áudio inteiro é remixado, custa segundos; sem `audio_key` na cena).
- `prepare` da cena de `position` N só começa quando os `prepare` das cenas com `position` < N do mesmo conteúdo estão `done` (a anti-repetição de `directory` depende da ordem). Refazer isolado não é afetado (as anteriores já estão `done`).
- Refazer uma cena NÃO refaz as cenas seguintes: o prepare novo não reescreve o resolved delas, então a anti-repetição de `directory` pode divergir do que um prepare sequencial do zero produziria.
- `resolved.version` = 2 (A1: `subtitle.style` e `subtitle.max_words` obrigatórios). Resolved v1 (conteúdos antigos) não valida mais: precisa de novo prepare.
- Status derivados dos jobs. Conteúdo: `queued` → `preparing` → `prepared` → (`awaiting_approval` no modo approve) → `rendering` → `rendered` (ou `failed`). Cena: `pending` → `preparing` → `prepared` → `previewed` | `awaiting_approval` → `rendering` → `rendered` (ou `failed`). Publicação tem status próprio (tabela futura), não fica no conteúdo.
- Capítulo é só agrupamento (título + `settings`, ex.: música própria); não tem status nem render. O `render_audio` lê o `settings` de cada capítulo.

`GET /contents/{uid}` (etapas sempre na mesma ordem, com contagem):

```json
{
  "uid": "01JD...",
  "status": "rendering",
  "progress": { "done": 17, "total": 33 },
  "steps": [
    { "step": "prepare",      "status": "done",    "done": 10, "total": 10 },
    { "step": "render_video", "status": "running", "done": 4,  "total": 10 },
    { "step": "render_audio", "status": "done",    "done": 1,  "total": 1 },
    { "step": "concat_video", "status": "pending", "done": 0,  "total": 1 },
    { "step": "mux",          "status": "pending", "done": 0,  "total": 1 }
  ],
  "scenes": [
    { "position": 1, "prepare": "done", "render_video": "done",   "error": null },
    { "position": 5, "prepare": "done", "render_video": "failed", "error": "..." }
  ],
  "output_key": null
}
```

### Object storage local
- Pasta `storage/` na raiz do monorepo = object storage local, compartilhado por API e motores de render.
- Todos os arquivos gerados (insumos do prepare, previews, MP4 de cena, áudio, final) ficam lá, organizados por chave: `storage/contents/{uid}/...`.
- A pasta vai para o Git (`storage/.gitkeep`); o conteúdo não (`.gitignore`).
- Banco guarda só a **chave** relativa (ex.: `contents/{uid}/scenes/05/output.mp4`), nunca caminho absoluto.

### Assets no storage
- Assets saíram de `_videomaker/assets/` para `storage/assets/{fonts,music,sfx,images,videos,narrations}/`. Ficaram no `_videomaker` só `models/`, `temp/` e `sem-fundo/`. Pastas de stock externas ficam fora da reestruturação.
- Sem tabela e sem vínculo com marca (vem depois, com identidade visual). O catálogo é a própria pasta.
- `GET /assets?kind=&q=` lista chave, tipo e tamanho. No JSON de conteúdo, o asset é referenciado pela chave (`assets/fonts/Inter/Inter-Bold.ttf`); pasta vale para `type: directory`. Chave inexistente → 422 (`resolve_key` em `api/app/assets/service.py`).
- Fontes ficam locais (29 MB); o render precisa do arquivo.
- Futuro: object storage real (R2/S3) trocando só o driver (`STORAGE=local|r2|s3`), mesma chave. Interface mínima do driver: `put`, `get`/`download`, `exists`, `delete`, `url`. Pendente: como os motores acessam no modo remoto (baixar para pasta temporária e subir o resultado).

### Decisões de modelagem
- Padrão de nome `app_brand_account_{integração}`: uma tabela por plataforma.
- `app_contents` usa `uid` (ULID) e não `slug`.
- Nada de caminho absoluto no banco: só **chaves de storage** (`contents/{uid}/scenes/05/preview.png`). Um driver (`STORAGE=local|r2|s3`) resolve a chave; o studio trabalha numa pasta temporária, baixa insumos, renderiza e sobe o resultado.
- `output_key` mantido como coluna (não derivado do `uid`).
- Capítulos são opcionais: short só tem cenas; vídeo longo pode ter capítulos com cenas dentro. Sem mistura no mesmo conteúdo (a API valida).
- Ordem de mesclagem: `brand.defaults` → `content.settings` → `chapter.settings` → `scene.request`.
- Refazer uma cena: muda o `request` → muda o `request_hash` → prepare e render só daquela cena → reconcatena.
- `status` e `type` como texto (sem enum); a API valida.
- Marca não é apagada (FK sem cascade em `app_contents` bloqueia); desativar com `is_active = 0`.
- Cena só aponta para capítulo do mesmo conteúdo: FK composta `(chapter_id, content_id)` garante no banco.
- `position` da cena é fixo por enquanto (sem reordenação).
- Timestamps por palavra ficam dentro do `resolved` da cena (sem tabela de transcrições).

## Rejeitado ou criticado pelo usuário

- **Não se basear no que existe hoje.** É estrutura nova e melhor, sem coisas não usadas.
- **Nada de JSON espalhado em arquivos**: usar o banco.
- Primeiro fluxo de vídeo proposto: estava errado (o fluxo correto é o descrito acima).
- Propostas de `jobs/` e `uploads/` como apresentadas: não gostou.
- Endpoints `prepare/`, `render/`, `channels/`, `credentials/` na lista da nova API: discordou.
- Nome `channel` / `app_channels`: passa a ideia de que é só YouTube. Trocado por `app_brands`.
- Nome `productions` / `app_productions`: soou estranho. Trocado por `app_contents`.
- Tabela única `app_accounts` com `platform`: preferiu uma tabela por integração.
- Tabela `app_files`: não viu sentido.
- `dir`, `thumbnail_path` e `duration` em `app_contents`: fora por enquanto.

## Pendente (ainda não revisado nem aprovado)

### Banco
- Tabela(s) de **uploads/publicações** (YouTube, Instagram, R2, Pinterest): título, descrição e tags por plataforma, status, id externo, URL.
- Armazenamento do **R2/object storage**: não é conta da marca; decidir se é tabela própria ou só `.env`.
- **Criptografia de tokens** nas tabelas de conta (chave no `.env`?).
- Marca com mais de um canal/conta por plataforma: hoje 1:N, sem `UNIQUE (brand_id)`.
- Registro de **chamadas de IA** (provedor, modelo, parâmetros, custo, cache por hash): proposto como `app_ai_generations`, não revisado.
- Registro de **execuções de render** para medir gargalos: proposto como `app_render_runs`, não revisado.
- `video_key` no capítulo (mp4 por capítulo com áudio de fundo mixado; final = concat dos capítulos).

- Thumbnail (ideia, não decidida): conteúdo `type=image` com `parent_id` apontando para o vídeo; precisa compartilhar os assets do prepare com o conteúdo pai.

### Arquitetura
- O usuário vai explicar como devem funcionar os **uploads**.
- Estrutura dos demais endpoints da API nova (a lista anterior foi parcialmente rejeitada).
- Modo imagem: o usuário acha a implementação atual gambiarra; redesenhar dentro do fluxo único.
- **Performance do render**: entender os gargalos (vídeos com capítulos ficam lentos) e acelerar sem perder qualidade.

### Prepare e testes
- Credenciais que faltam: Pollinations (sem crédito), Polly (AWS inválida), Google TTS e Veo (service account).
- Testar de verdade: prepare concorrente em vários workers (html `animated` já testado no vídeo real de 2026-11-27).
- Dados do teste E2E no banco `anonimo_reestruturacao`: usuários `e2e-*@example.com` (token na marca `default`) e contents "E2E prepare real", com arquivos em `storage/contents/`.

### Ambiente
- MCP `mysql` aponta para `anonimo_reestruturacao` (config do projeto em `~/.claude.json`); ao voltar para a `main`, trocar `MYSQL_DB` para `anonimo`. `api/.env` aponta para `anonimo_reestruturacao`.
