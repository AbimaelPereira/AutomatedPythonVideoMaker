# CLAUDE.md

Monorepo de vídeos automatizados. Cada pasta tem seu CLAUDE.md ou README com comandos e regras — leia antes de mexer nela.

| Pasta | O que é | Instruções |
|---|---|---|
| `api/` | FastAPI + SQLAlchemy 2.0 + MySQL (conteúdos, jobs, IA, uploads, publicação) e worker | `api/CLAUDE.md` |
| `studio/` | Motor de render: CLI Python + FFmpeg | `studio/CLAUDE.md` |
| `database/` | Migrations Flyway (dono da estrutura do banco) | `database/CLAUDE.md` |
| `publisher/` | Cloudflare Worker que publica no Instagram (deploy só a pedido) | `publisher/CLAUDE.md` |
| `viewer/` | Painel local somente leitura | `viewer/README.md` |
| `templates/` | Templates de cena 9:16 | `templates/README.md` |

## Como os módulos conversam

- `api` → MySQL (só dados; a estrutura é do `database/`).
- `api` → `studio`: o worker chama a CLI `studio` por subprocess (`api/worker/studio.py`; `STUDIO_BIN`; default: `studio/.venv/bin/studio` se existir, senão `uv run --project studio studio`; chama com `--work-dir` persistente em `storage/_studio_cache`). Entrada = `resolved` + chaves do storage; saída = arquivos no `storage/`. `FAKE_STUDIO=1` troca o render por marcadores nos testes.

## Storage

- `storage/` na raiz: object storage local (API e motores). Conteúdo fora do Git. Ver `docs/arquitetura.md`.

## Banco

- Banco local: `anonimo_reestruturacao` (ver `database/flyway.toml`). Agentes têm acesso livre: dados pelo MCP `mysql`, estrutura só por migration em `database/migrations/` (nada de `create_all`).
- Todo `./database/flyway.sh migrate` faz backup antes em `database/backups/`.

## Branches (trabalhamos na `main`)

- `main` é a única branch de longa duração: sempre estável, ligada ao banco `anonimo_reestruturacao`.
- Toda implementação nova sai de uma branch própria (`feature/<slug>`, `fix/<slug>`), nunca direto na `main`.
- Ao terminar (testes/QA ok): merge na `main`, `git push origin main`, reinício dos serviços afetados (seção abaixo) e só então está entregue. Apagar a branch depois.
- Sem worktree solto: worktree só durante o `/feature`. Todo worktree criado é apagado após o merge (`git worktree remove <path>`), junto com a branch dele e a da implementação (`git branch -d`).

## Agentes e fluxo de feature

- `/feature <descrição>`: `planner` → `db-migration` → `api-dev` + `studio-dev` (worktree) → `qa`. Ver `.claude/skills/feature/SKILL.md`.
- Agentes em `.claude/agents/`. `docs/contracts/` guarda só o contrato da feature em andamento; ao entregar, o que vale vai para `docs/` e o contrato é apagado.
- Em worktree: `bash .claude/scripts/worktree-setup.sh` (liga venvs, `.env`, assets do repo principal).

## Depois do merge na main: reiniciar

Os serviços ficam sempre ativos. Toda entrega (em qualquer parte do projeto) termina com merge na `main`, push **e** reinício do que mudou; só então está pronta.

| Mudou | Fazer |
|---|---|
| `database/` | `./database/flyway.sh migrate` (antes dos reinícios) |
| `api/app/` | reiniciar API, worker e viewer (os três usam o código) |
| `api/worker/` | `systemctl --user restart videomaker-worker.service` |
| `viewer/server.py` | reiniciar viewer |
| `viewer/web/` | `(cd viewer/web && npm install && npm run build)` |
| `studio/` | nada: o worker chama a CLI a cada job |

- API e viewer são processos soltos: encerrar o PID que escuta a porta (`ss -ltnp`, 8000 / 8780) e subir de novo, na raiz do repo:
  - API: `(cd api && setsid nohup .venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 >> ../storage/api.log 2>&1 &)`
  - Viewer: `setsid nohup api/.venv/bin/python viewer/server.py >> storage/viewer.log 2>&1 &`
- Antes de reiniciar o worker, conferir se há job em execução e esperar terminar.
- Depois, confirmar que voltaram (porta escutando / `systemctl --user is-active`).

## Segredos (não commitar)

`api/.env`, `database/flyway.user.toml`, `database/backups/`.

## Testes

- `api/` e `studio/`: `uv run pytest` na pasta · `publisher/`: `npx vitest run`.
- Todo teste (pytest, manual, fixtures) usa a marca `default` (`app_brands.slug='default'`, seed em `database/migrations/V202611281000__seed_brand_default.sql`). Não criar outras marcas para teste.
