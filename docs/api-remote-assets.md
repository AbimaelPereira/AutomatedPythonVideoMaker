# API de remote assets

CRUD de `app_remote_assets` (por `slug`) e `app_remote_assets_midia` (mídias aninhadas). Código: `api/app/remote_assets/` (`router.py`, `service.py`, `schemas.py`).

- Sem autenticação e sem escopo de marca: qualquer cliente com acesso à rede lê e edita. Proteger por rede.
- `slug` é a chave usada no pedido de conteúdo (`{"type": "remote_asset", "slug": "..."}`, ver `docs/content-request.md`).
- Dados já existentes não são migrados nem validados: as regras valem só para escrita nova.

## Endpoints

Prefixo `/remote-assets`.

| Método | Rota | Body | Resposta | Erros |
|---|---|---|---|---|
| GET | `/remote-assets` | — (`q` opcional: busca em slug/name) | 200 `list[AssetOut]` | — |
| POST | `/remote-assets` | `AssetIn` | 201 `AssetDetail` | 409 slug existe; 422 |
| GET | `/remote-assets/{slug}` | — | 200 `AssetDetail` | 404 |
| PATCH | `/remote-assets/{slug}` | `AssetPatch` | 200 `AssetDetail` | 404; 422 |
| DELETE | `/remote-assets/{slug}` | — | 204 | 404 |
| GET | `/remote-assets/{slug}/media` | — | 200 `list[MediaOut]` | 404 |
| POST | `/remote-assets/{slug}/media` | `MediaIn` | 201 `MediaOut` | 404; 422 |
| GET | `/remote-assets/{slug}/media/{media_id}` | — | 200 `MediaOut` | 404 |
| PATCH | `/remote-assets/{slug}/media/{media_id}` | `MediaPatch` | 200 `MediaOut` | 404; 422 |
| DELETE | `/remote-assets/{slug}/media/{media_id}` | — | 204 | 404 |

## Schemas

- `AssetIn`: `{slug, name, description?: string|null}`
- `AssetPatch`: `{name?, description?: string|null}`. `slug` no body é 422 (campo extra).
- `AssetOut`: `{id, slug, name, description, created_at, updated_at, media_count, media_valid}`
- `AssetDetail`: `AssetOut` + `{media: MediaOut[]}`
- `MediaIn`: `{url, type?: "image"|"video" (default "image"), extension?: string|null}`
- `MediaPatch`: `{url?, type?, extension?, is_invalid?: bool}`
- `MediaOut`: `{id, asset_slug, url, type, extension, is_invalid, last_used, created_at}`

Regras:

- `slug`: `^[a-z0-9]+(?:_[a-z0-9]+)*$`, máx. 255. Imutável após criação.
- `name`: obrigatório, 1..255 (não aceita null). `description`: opcional.
- `url`: `http://` ou `https://`, máx. 2000.
- `type`: `image` | `video`.
- `extension`: `^[a-z0-9]{1,10}$` após normalizar para minúsculas. Null = o download sniffa o tipo.
- `is_invalid`: default `false`. Escrito via PATCH (reset manual para `false`). `last_used`: só leitura (o worker grava).
- Toda escrita em asset ou mídia atualiza `updated_at` do asset.
- `DELETE` do asset apaga as mídias (cascade).
- Datetimes: naive, como o resto da API.

## Exemplos

```bash
# criar asset
curl -s -X POST http://<host>:8000/remote-assets \
  -H 'Content-Type: application/json' \
  -d '{"slug":"lula","name":"Lula","description":null}'

# adicionar mídia
curl -s -X POST http://<host>:8000/remote-assets/lula/media \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://exemplo.test/a.jpg","type":"image","extension":"jpg"}'

# marcar mídia como inválida / reativar
curl -s -X PATCH http://<host>:8000/remote-assets/lula/media/900 \
  -H 'Content-Type: application/json' -d '{"is_invalid":true}'
curl -s -X PATCH http://<host>:8000/remote-assets/lula/media/900 \
  -H 'Content-Type: application/json' -d '{"is_invalid":false}'

# buscar, listar, apagar
curl -s "http://<host>:8000/remote-assets?q=lula"
curl -s http://<host>:8000/remote-assets/lula/media
curl -s -X DELETE http://<host>:8000/remote-assets/lula -o /dev/null -w '%{http_code}\n'
```

Resposta de `POST /remote-assets` (201):

```
{"id":42,"slug":"lula","name":"Lula","description":null,"created_at":"...","updated_at":"...","media_count":0,"media_valid":0,"media":[]}
```

## Erros

- 404: asset ou mídia inexistente; mídia de outro asset conta como inexistente.
- 409: slug já existe (criação).
- 422: validação (`detail[].loc` aponta o campo).

## Relação com o pedido de conteúdo

`POST /contents` valida `remote_asset.slug` contra esta tabela: slug inexistente ou sem mídia válida (`is_invalid=false`) -> 422. Ver `docs/content-request.md`.

## Seleção por uso (prepare)

- Cada uso do slug no pedido (fundo ou elemento, em qualquer cena) escolhe uma mídia válida diferente, da menos usada (`last_used asc, id asc`; nunca usada primeiro).
- Dentro da mesma cena, mídias já usadas ficam por último: repetem só quando não há mídia válida nova.
- Entre cenas, `last_used` (gravado pelo `touch`) faz o rodízio.
- Falha de download marca `is_invalid=true` e tenta a próxima.
- Com 1 mídia válida, todos os usos são a mesma mídia (mesma `key` dentro da cena).
- Sem alteração de schema nem de endpoint; o `resolved` não ganha campo novo.
