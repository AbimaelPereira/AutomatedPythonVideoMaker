# Contrato: viewer com menu lateral e gerenciador de remote assets

## 1. Objetivo

- Menu lateral fixo no viewer: Conteúdos e Publicações (por marca, grupo colapsável) e Remote assets (global).
- Select de marca só em Conteúdos e Publicações.
- Gerenciador de remote assets: listar, abrir, ver mídias em modal, criar/editar/apagar asset e mídias.
- Escrita liberada só em `/remote-assets`, via proxy no `viewer/server.py` para a API.

## 2. Decisões (confirmar antes de implementar)

- Escrita pelo proxy → API (`REMOTE_ASSETS_API`, default `http://127.0.0.1:8000`). A sessão MySQL do viewer continua READ ONLY; a regra fica na API.
- Sem upload de arquivo: a API só aceita `url` (`MediaIn`). Upload exigiria endpoint novo na API (fora do escopo).
- Sem bulk na API: "Adicionar URLs" faz um POST por URL. A página antiga usava `/midia/bulk` e `/toggle-invalid`, que não existem mais.
- Slug: a API exige `^[a-z0-9]+(?:_[a-z0-9]+)*$` (underscore). A página antiga gerava com hífen; o auto-slug aqui usa `_`.
- Ícones: adicionar `lucide-react` em `viewer/web/package.json` (só os ícones usados). Alternativa: SVG inline, como o `BrandSwitcher`.
- Agente: `.claude/agents/` não tem agente web (`web-dev` saiu em e6df20b). Proposta: criar `viewer-dev`.
- Teste: `api/tests/test_viewer.py::test_metodos_nao_get_405` (linha 105) hoje afirma 405 para POST/PATCH/DELETE em `/api/brands`. Continua válido; só acrescentar caso novo. Editar um arquivo em `api/tests/` é exceção ao escopo "só viewer/".

## 3. Tarefas

### viewer-dev (único agente; sem db-migration, api-dev, studio-dev)

Arquivos prováveis:
- `viewer/server.py`
- `viewer/web/package.json` (+ `lucide-react`)
- `viewer/web/src/App.tsx`
- `viewer/web/src/pages/BrandLayout.tsx`
- `viewer/web/src/components/TopBar.tsx`
- `viewer/web/src/components/BrandSwitcher.tsx` (sem mudança de lógica)
- `viewer/web/src/components/AppShell.tsx` (novo)
- `viewer/web/src/components/Sidebar.tsx` (novo)
- `viewer/web/src/components/MediaPreviewModal.tsx` (novo)
- `viewer/web/src/components/ConfirmDialog.tsx` (novo)
- `viewer/web/src/components/remote-assets/AssetDialog.tsx` (novo)
- `viewer/web/src/pages/remote-assets/RemoteAssetsPage.tsx` (novo)
- `viewer/web/src/pages/remote-assets/RemoteAssetDetailPage.tsx` (novo)
- `viewer/web/src/api.ts`, `viewer/web/src/types.ts`
- `viewer/README.md`
- `api/tests/test_viewer.py` (só casos novos do proxy)

Passos (nesta ordem):

A. Proxy (`server.py`)
- Rotas `GET/POST/PATCH/DELETE /api/remote-assets` e `/api/remote-assets/{path:path}`, registradas antes do catch-all `spa`.
- Sufixo validado com regex `^(?:[a-z0-9]+(?:_[a-z0-9]+)*(?:/media(?:/\d+)?)?)?$`; fora disso, 404.
- Escrita (POST/PATCH) exige `Content-Type: application/json`; senão 415. Bloqueia form cross-origin.
- Repassa método, body JSON e query `q` (só em GET da lista). Nenhum header além de `Content-Type`.
- Usa `httpx` (já é dep de `api/`), timeout 10 s.
- Devolve status e corpo da API (inclusive 404/409/422 com `detail`). 204 sem corpo.
- API inacessível: 502 `{"detail": "API de remote assets indisponível"}`.
- Demais métodos fora de `/api/remote-assets` seguem 405 (rota catch-all só GET).

B. Menu e shell
- `App.tsx`: layout route `AppShell` envolvendo todas as rotas.
- `AppShell.tsx`: desktop `aside` `w-56` fixo à esquerda (`hidden lg:flex`); mobile (<lg) drawer com overlay `bg-black/40`, botão menu na header, fecha ao navegar e com Esc.
- `Sidebar.tsx`: grupo "Marca" colapsável (abre sozinho se a rota ativa estiver dentro) com Conteúdos e Publicações; item "Remote assets" no nível de cima.
- Slug da marca no menu: slug da URL; fora de `/m/:slug`, usa `localStorage["viewer:ultima-marca"]`; sem marca, grupo oculto.
- Ativo: `NavLink`; estilo com tokens atuais (`bg-soft`, `text-fg`, borda `ink`). Sem as cores navy.
- `TopBar.tsx`: sai o `<nav>` de abas; fica BrandSwitcher (só em rotas de marca), status ao vivo e ThemeToggle.
- `BrandLayout.tsx`: mantém `brand-scope` e `ALL_BRAND`; passa a ser só a camada de marca.

C. Remote assets (front)
- `api.ts`: helper `send<T>(method, path, body?)` que lança `HttpError` (reusa `HttpError`); paths `/api/remote-assets...`.
- `types.ts`: `RemoteAssetItem`, `RemoteAssetDetail`, `RemoteMedia` (ver seção 4).
- `RemoteAssetsPage`: título e contagem; busca (`q`, debounce 300 ms, server-side); filtros Todos / Sem válidas / Vazios (`media_count`, `media_valid`); alternância grid/tabela; "Novo asset" abre `AssetDialog`. Grid: nome, slug mono, total e válidas. Tabela: Asset, Total, Válidas, Inválidas (= total − válidas), ações editar/apagar. Clique em linha/card abre `/remote-assets/:slug`.
- `RemoteAssetDetailPage`: cabeçalho (nome, slug com `CopyButton`, descrição, Editar, Apagar asset); bloco "Adicionar URLs" (textarea, uma por linha, extrai `http(s)://` e deduplica; POST por URL, relata quantas falharam); filtros Todas / Válidas / Inválidas; alternância tabela/grid; cada mídia abre `MediaPreviewModal`, tem toggle inválida (PATCH `is_invalid`) e apagar (com `ConfirmDialog`).
- `MediaPreviewModal`: vídeo com `controls`, imagem com `object-contain`; Esc e clique fora fecham; botão remover no rodapé.
- `AssetDialog`: criar (name obrigatório; slug gerado do name, editável) e editar (slug travado; PATCH só `name`/`description`). Mostra 409/422.
- Após cada mutação, recarrega a lista/detalhe.

D. Visual (mapa navy → tokens do viewer)
- `#141920`/`#0d1117` → `bg-surface` / `bg-bg`
- `navy-800`/`navy-900` → `bg-soft`
- `border-navy-*` → `border-line` / `border-edge`
- `text-white` → `text-fg`; `text-navy-400` → `text-muted`
- emerald → `text-ok`; red → `text-bad`; botão primário → `bg-ink text-on-accent`
- Inputs: classe `control`; títulos `font-display`.

E. Docs
- `viewer/README.md`: "somente leitura" vira "somente leitura, exceto `/api/remote-assets` (proxy para a API)".

## 4. Contrato

### 4.1 Schema de banco

Nenhum. Sem migration. Tabelas `app_remote_assets` e `app_remote_assets_midia` já existem.

### 4.2 Rotas do front

| Rota | Tela | Marca no menu |
|---|---|---|
| `/` | redirect para última marca | — |
| `/m/:slug` | Conteúdos | sim (BrandSwitcher) |
| `/m/:slug/publicacoes` | Publicações | sim (BrandSwitcher) |
| `/m/:slug/c/:uid/:tab` | Conteúdo (sem mudança) | sim |
| `/remote-assets` | Lista de assets | não (global) |
| `/remote-assets/:slug` | Detalhe do asset e mídias | não (global) |
| `*` | 404 | — |

### 4.3 Endpoints do proxy (viewer `server.py`)

Base: `http://127.0.0.1:8780`. Repassa para `${REMOTE_ASSETS_API}/remote-assets...`.

| Método | Rota viewer | Repassa para API | Request | Resposta |
|---|---|---|---|---|
| GET | `/api/remote-assets?q=` | GET `/remote-assets` | — | 200 `RemoteAssetItem[]` |
| POST | `/api/remote-assets` | POST `/remote-assets` | `{slug, name, description?}` | 201 `RemoteAssetDetail` |
| GET | `/api/remote-assets/{slug}` | GET `/remote-assets/{slug}` | — | 200 `RemoteAssetDetail` |
| PATCH | `/api/remote-assets/{slug}` | PATCH | `{name?, description?}` | 200 `RemoteAssetDetail` |
| DELETE | `/api/remote-assets/{slug}` | DELETE | — | 204 |
| GET | `/api/remote-assets/{slug}/media` | GET | — | 200 `RemoteMedia[]` |
| POST | `/api/remote-assets/{slug}/media` | POST | `{url, type?, extension?}` | 201 `RemoteMedia` |
| PATCH | `/api/remote-assets/{slug}/media/{id}` | PATCH | `{url?, type?, extension?, is_invalid?}` | 200 `RemoteMedia` |
| DELETE | `/api/remote-assets/{slug}/media/{id}` | DELETE | — | 204 |

Erros: 404 (sufixo fora da allowlist ou recurso inexistente), 409 (slug existe), 415 (escrita sem JSON), 422 (validação, `detail[].loc`), 502 (API inacessível). Corpo sempre JSON, exceto 204.

Não expostos: `GET .../media/{id}` (não usado pelo front).

### 4.4 Tipos (`viewer/web/src/types.ts`)

```ts
export interface RemoteAssetItem {          // GET /api/remote-assets
  id: number; slug: string; name: string; description: string | null;
  created_at: ISO; updated_at: ISO; media_count: number; media_valid: number;
}
export interface RemoteMedia {
  id: number; asset_slug: string; url: string; type: "image" | "video";
  extension: string | null; is_invalid: boolean; last_used: ISO | null; created_at: ISO;
}
export interface RemoteAssetDetail extends RemoteAssetItem { media: RemoteMedia[] }
```

### 4.5 Componentes novos

- `AppShell`, `Sidebar`, `ConfirmDialog`, `MediaPreviewModal`, `AssetDialog`, `RemoteAssetsPage`, `RemoteAssetDetailPage`.
- Alterados: `App`, `BrandLayout`, `TopBar`.

### 4.6 Campos novos no JSON de vídeo

Nenhum.

## 5. Ordem e dependências

- Banco: nenhuma tarefa.
- API: nenhuma tarefa (exceto caso de teste em `api/tests/test_viewer.py`, que pode ir junto do viewer-dev).
- Único agente `viewer-dev`; passos A → B → C → D → E. B é entregável sozinho (menu sem remote assets).
- Pós-entrega: `(cd viewer/web && npm install && npm run build)`, reiniciar viewer (`viewer/server.py` mudou). Não há worker nem API a reiniciar.

## 6. Como o qa valida

Automático:
- `cd api && uv run pytest tests/test_viewer.py`: proxy com 404 fora da allowlist, 415 sem JSON, 502 com API fora (httpx mockado), repasse de 201/204/409/422 e `q`; `POST /api/brands` segue 405.
- `(cd viewer/web && npm run build)`: tsc e vite sem erro.

Manual (`http://127.0.0.1:8780`):
- Desktop (≥1024 px): aside fixo; grupo Marca colapsa/abre; item ativo destacado.
- Mobile (<1024 px): botão menu abre drawer com overlay; fecha por overlay, Esc e navegação.
- `/remote-assets`: sem BrandSwitcher; `/m/:slug...`: com BrandSwitcher, que troca só a marca.
- Criar asset com slug `qa_teste` (nunca marca nova); slug com hífen → 422 visível; editar não altera slug.
- Adicionar 2 URLs (uma inválida) → total e válidas corretos; toggle inválida; apagar mídia com confirmação.
- Preview: imagem e vídeo abrem no modal; Esc fecha.
- Apagar asset `qa_teste` no fim (limpeza).
- Tema claro e escuro: sem cor navy residual.
- `POST /api/brands` e `PUT /api/remote-assets` → 405/404; nenhuma rota de storage aceita escrita.

Decisões em aberto para o usuário:
- Criar agente `viewer-dev`?
- Autorizar um caso novo em `api/tests/test_viewer.py`?
- Aceitar `lucide-react` como dependência?
