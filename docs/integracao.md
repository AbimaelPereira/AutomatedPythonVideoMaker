# Integração

Envie um pedido JSON e receba um vídeo (MP4) ou uma imagem (PNG). A API gera narração, legendas, mídias de IA, música e efeitos, renderiza e, se pedido, publica no YouTube e no Instagram.

## Acesso

- Base: `http://<host>:8000` (dev: `cd api && uv run uvicorn app.main:app --reload`).
- Auth: `Authorization: Bearer <token>` em todas as rotas.
- O token pertence a 1 marca; tudo que é criado e listado é dessa marca. Conteúdo de outra marca → 404.
- Criar token: `cd api && uv run python -m app.cli create-token --email x@y.com --brand default` (imprime uma vez).
- Schema exato de cada rota: `GET /openapi.json` ou `/docs`.

## Fluxo

1. `GET /assets?kind=&q=` → chaves de fontes, músicas, SFX, imagens e vídeos disponíveis.
2. `POST /contents` → `201 {uid, status, scenes, jobs, thumbnail_uid}`.
3. `GET /contents/{uid}` (polling) até `status` = `rendered` ou `failed`.
4. Se `preview: "approve"`: em `awaiting_approval`, ver `scenes[].preview_keys` e chamar `POST /contents/{uid}/approve`.
5. Resultado: `output_key` (vídeo: `contents/{uid}/output.mp4`; imagem: PNG da cena), arquivo em `storage/<output_key>`. Carrossel: `scenes[].output_key`.
6. Opcional: publicar (ver "Publicação").

## Exemplo mínimo

```bash
curl -X POST http://localhost:8000/contents \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{
    "title": "Short de teste",
    "type": "video",
    "preview": "none",
    "output": {"ratio": "9:16", "quality": "medium"},
    "settings": {
      "subtitle": {"font": "assets/fonts/Inter/Inter-700.ttf", "font_size": 70},
      "background": {"audio": {"type": "directory", "source": "assets/music/inspiration", "volume": 0.1}}
    },
    "scenes": [
      {"narration": "Primeira cena.",
       "visual_elements": [{"type": "text_box", "text": "Primeira cena.",
         "font": "assets/fonts/Inter/Inter-700.ttf",
         "placement": {"anchor": ["center", "center"], "width": "80%"}}]},
      {"narration": "Segunda cena.", "motion": {"type": "zoom_in", "intensity": 0.5},
       "background": {"visual": {"type": "image", "source": "assets/images/1.png"}}}
    ]
  }'
```

Mais exemplos: `api/tests/fixtures/requests/` (capítulos, carrossel de imagens, 16:9).

## Pedido

- `type`: `video` | `image` (`image` aceita N cenas = carrossel; cada cena vira 1 PNG).
- Exatamente um de `scenes` ou `chapters` (`[{title, settings, scenes}]`).
- `settings` vale para o conteúdo todo; capítulo e cena sobrescrevem. Ordem: padrões da marca → `settings` → capítulo → cena.
- `preview`: `none` | `auto` (padrão) | `approve` (só vídeo).
- `output.ratio`: `9:16` | `16:9` | `1:1` | `4:5` | `2:3`; `output.quality`: `low` | `medium` | `high`.
- Assets são chaves de storage (`assets/...`); pasta + `type: "directory"` sorteia um arquivo.
- Campo desconhecido → 422. Schema completo: `docs/content-request.md`.

## Status

`GET /contents/{uid}` devolve:

```json
{
  "uid": "01J...", "type": "video", "status": "rendering",
  "progress": {"done": 7, "total": 9},
  "steps": [{"step": "prepare", "status": "done", "done": 2, "total": 2}],
  "scenes": [{"position": 1, "status": "rendered", "preview_keys": ["..."], "output_key": "...", "error": null}],
  "output_key": null, "error": null,
  "parent_uid": null, "children": [], "publications": []
}
```

- Conteúdo: `queued` → `preparing` → `prepared` → `awaiting_approval` (só `approve`) → `rendering` → `rendered` | `failed`.
- Cena: `pending` → `preparing` → `prepared` → `previewed` | `awaiting_approval` → `rendering` → `rendered` | `failed`.
- Falhas temporárias têm retry automático (2×). `failed` traz `error` na cena e/ou no conteúdo.

## Refazer uma cena

- `PUT /contents/{uid}/scenes/{position}` com `{"request": <Scene>|null, "force": false}`.
- Refaz só essa cena + junção, áudio e vídeo final. Mesmo pedido sem `force` → `replanned: false`.
- Algum job da cena em execução → 409.

## Thumbnail

- No pedido de vídeo: `"thumbnail": {"scenes": [Scene]}` cria uma imagem filha (`thumbnail_uid`).
- Pode reutilizar fundo/elementos do vídeo: `{"type": "parent", "scene": N, "asset": "background"}`.

## Publicação

- No pedido (`publish`) ou depois, por rota:

| Método | Rota |
|---|---|
| POST | `/contents/{uid}/publications/youtube` · `/instagram` |
| GET | `/contents/{uid}/publications` |
| PATCH | `/contents/{uid}/publications/{rede}/{pub_uid}` |
| POST | `/contents/{uid}/publications/{rede}/{pub_uid}/cancel` |
| POST | `/contents/{uid}/release` (aprova publicações em `awaiting_approval`) |

- `approval`: `required` (padrão; precisa de `release`) | `auto`.
- `scheduled_at` em ISO com fuso. YouTube agendado exige `privacy: public`.
- Instagram `media_type`: `reels` (vídeo), `image` (1 cena), `carousel` (2..10 cenas), `story`.
- Estados: `waiting_content` → `awaiting_approval` | `queued` → `uploading` → `scheduled` → `published` | `failed` | `canceled`.
- Campos completos: `docs/content-request.md`, seção "Thumb e publicação".

## Outras rotas

- `GET /assets?kind=&q=`: lista chave, tipo e tamanho.
- `GET /me`: usuário do token e a marca completa (todas as colunas de `app_brands`, inclui `defaults` e `theme`).
- `GET /brand/theme` · `PUT /brand/theme`: tema visual da marca (fontes, cores, logos).

## Erros

| Código | Quando |
|---|---|
| 401 | token ausente, inválido, revogado ou expirado |
| 404 | conteúdo inexistente ou de outra marca |
| 409 | ação incompatível com o estado (job rodando, nada a aprovar, publicação já enviada) |
| 422 | pedido inválido; `detail[].loc` aponta o campo (inclui asset inexistente) |
