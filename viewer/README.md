# viewer/

Painel local, somente leitura, dos conteúdos por marca. Sem login; escuta só em 127.0.0.1.

```bash
(cd viewer/web && npm install && npm run build)          # após mudar o front
uv run --project api python viewer/server.py             # http://127.0.0.1:8780 (VIEWER_PORT muda a porta)
```

- `server.py`: FastAPI só GET, reusa os models da `api/`; serve o build e `/storage` (`contents/`, `assets/`).
- `web/`: React + Vite. `npm run dev` usa o servidor na 8780. Tipos em `web/src/types.ts` espelham o `server.py`.
- Nunca devolver token, credencial ou id remoto de conta.
- Testes: `cd api && uv run pytest tests/test_viewer.py`.
