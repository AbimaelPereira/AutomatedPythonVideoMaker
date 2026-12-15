---
name: videomaker-api
description: Cria vídeo, imagem, carrossel, thumb ou publicação pela API do Video Maker. Use quando o usuário pedir um vídeo, short, carrossel, thumbnail ou publicação no YouTube/Instagram via API.
---
# Video Maker: criar vídeo/imagem pela API

- Base: `http://<host>:8000`. Auth em todas as rotas, exceto `/remote-assets*`: `Authorization: Bearer $TOKEN`.
- Antes de montar o pedido: consultar `docs/capacidades.md` (campos, limites, catálogos) e `docs/content-request.md` (regras cruzadas). Não ler o código.
- Assets são chaves `assets/...` (listar com `GET /assets?kind=&q=`).

## Fluxo

1. `POST /contents` com o pedido JSON → `201 {uid, status}`.
2. `GET /contents/{uid}` em polling até `status` = `rendered`, `failed` ou `awaiting_approval`.
3. Se `preview: "approve"` e `awaiting_approval`: revisar `scenes[].preview_keys` e `POST /contents/{uid}/approve`.
4. Editar ou refazer (depois, volta ao passo 2):
   - `PATCH /contents/{uid}` com `{"title"?, "output"?, "settings"? (merge patch: `null` remove a chave), "force"?}`: só replaneja o que mudou.
   - `PUT /contents/{uid}` com o pedido inteiro (mesmo body do `POST`): replaneja só o que mudou. Não muda `type`, `parent_uid`, `thumbnail` nem `publish` (422).
   - `POST /contents/{uid}/redo` (sem body): refaz tudo, o pedido não muda.
   - `PUT /contents/{uid}/scenes/{position}` com `{"request": <Scene> | null, "force": false}`: refaz uma cena.
   - Resposta traz `replanned` e `replanned_positions`. Não edite com job `running`: 409.
5. Publicar (opcional): `POST /contents/{uid}/publications/youtube` ou `/instagram`, ou já no pedido em `publish`.
6. Resultado: `output_key` (vídeo: MP4; imagem: PNG; carrossel: `scenes[].output_key`) em `storage/<output_key>`.

## Exemplo 1: vídeo 9:16 sem preview

```json
{
  "title": "Short de teste",
  "type": "video",
  "preview": "none",
  "output": {"ratio": "9:16", "quality": "medium"},
  "scenes": [
    {
      "duration": 4,
      "visual_elements": [
        {"type": "text_box", "text": "Primeira cena", "placement": {"anchor": ["center", "center"], "width": "80%"}}
      ],
      "background": {"visual": {"type": "image", "source": "assets/images/1.png"}}
    }
  ]
}
```

## Exemplo 2: imagem (carrossel de 2 cenas)

```json
{
  "title": "Carrossel de teste",
  "type": "image",
  "output": {"ratio": "4:5", "quality": "high"},
  "scenes": [
    {
      "visual_elements": [{"type": "text_box", "text": "Slide 1"}],
      "background": {"visual": {"type": "image", "source": "assets/images/1.png"}}
    },
    {
      "visual_elements": [{"type": "text_box", "text": "Slide 2"}],
      "background": {"visual": {"type": "image", "source": "assets/images/2.png"}}
    }
  ]
}
```

## Exemplo 3: vídeo com aprovação e publicação no YouTube

```json
{
  "title": "Vídeo com aprovação",
  "type": "video",
  "preview": "approve",
  "output": {"ratio": "16:9", "quality": "medium"},
  "scenes": [
    {
      "duration": 5,
      "visual_elements": [{"type": "text_box", "text": "Aprovar antes de renderizar"}],
      "background": {"visual": {"type": "image", "source": "assets/images/1.png"}}
    }
  ],
  "publish": {"approval": "required", "youtube": {"title": "Vídeo com aprovação", "privacy": "private"}}
}
```

## Remote assets (sem auth)

- Slug de `remote_asset` no pedido: criar em `/remote-assets` antes. Detalhes: `docs/api-remote-assets.md`.
- Criar asset: `curl -s -X POST http://<host>:8000/remote-assets -H 'Content-Type: application/json' -d '{"slug":"lula","name":"Lula","description":null}'`.
- Adicionar mídia: `curl -s -X POST http://<host>:8000/remote-assets/lula/media -H 'Content-Type: application/json' -d '{"url":"https://exemplo.test/a.jpg","type":"image","extension":"jpg"}'`.

## Regras

- `publish.approval: "required"` exige `POST /contents/{uid}/release` antes de enviar (só com conteúdo `rendered`; senão 409).
- Campo desconhecido → 422 (`detail[].loc` aponta o campo). Corrigir e reenviar.
- Conteúdo de outra marca → 404. Estado incompatível → 409 (job `running`; publicação já enviada ao editar ou refazer).
