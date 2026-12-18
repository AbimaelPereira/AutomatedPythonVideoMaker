# viewer/

Painel local, somente leitura, dos conteúdos por marca, exceto `/api/remote-assets` (proxy para a API). Sem login; escuta só em 127.0.0.1.

```bash
(cd viewer/web && npm install && npm run build)          # após mudar o front
uv run --project api python viewer/server.py             # http://127.0.0.1:8780 (VIEWER_PORT muda a porta)
```

- `server.py`: FastAPI só GET, reusa os models da `api/`; serve o build e `/storage` (`contents/`, `assets/`).
- Remote assets: `/api/remote-assets*` repassa GET/POST/PATCH/DELETE para `REMOTE_ASSETS_API` (default `http://127.0.0.1:8000`); escrita exige JSON (415 senão); API fora do ar → 502. A regra de negócio fica na API.
- Menu lateral (`components/Sidebar.tsx`): grupo Marca (Conteúdos, Publicações; usa a marca da URL ou a última) e Remote assets. O seletor de marca só aparece em `/m/:slug`.
- `web/`: React + Vite. `npm run dev` usa o servidor na 8780. Tipos em `web/src/types.ts` espelham o `server.py`.
- Nunca devolver token, credencial ou id remoto de conta.
- Testes: `cd api && uv run pytest tests/test_viewer.py`.
