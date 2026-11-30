# CLAUDE.md

Monorepo com três módulos independentes. Cada um tem seu CLAUDE.md com comandos e regras — **leia o do módulo antes de mexer nele**.

| Módulo | O que é | Instruções |
|---|---|---|
| `api/` | API nova: FastAPI + SQLAlchemy 2.0 + MySQL (conteúdos, jobs, IA, uploads) | `api/CLAUDE.md` |
| `studio/` | Motor de render (estúdio): CLI Python + FFmpeg (V1) | `studio/CLAUDE.md` |
| `database/` | Migrations Flyway do MySQL (dono da estrutura do banco) | `database/CLAUDE.md` |

## Como os módulos conversam

- `api` → MySQL (só dados; a estrutura é do `database/`).
- `api` → `studio`: o worker chama a CLI `studio` por subprocess (`api/worker/studio.py`; `STUDIO_BIN`, default `uv run --project studio studio`). Entrada = `resolved` + chaves do storage; saída = arquivos no `storage/`. `FAKE_STUDIO=1` troca o render por marcadores nos testes.

## Storage

- `storage/` na raiz: object storage local (API e motores). Conteúdo fora do Git. Ver `docs/reestruturacao.md`.

## Banco

- Um banco por branch (MySQL local): `main` → `anonimo`, `reestruturacao` → `anonimo_reestruturacao` (ver `database/flyway.toml`). Agentes têm acesso livre: dados pelo MCP `mysql`, estrutura só por migration em `database/migrations/` (nada de `create_all`).
- Todo `./database/flyway.sh migrate` faz backup antes em `database/backups/`.

## Agentes e fluxo de feature

- `/feature <descrição>`: `planner` → `db-migration` → `api-dev` + `studio-dev` (worktree) → `qa`. Ver `.claude/skills/feature/SKILL.md`.
- Agentes em `.claude/agents/`; contratos entre módulos em `docs/contracts/`.
- Em worktree: `bash .claude/scripts/worktree-setup.sh` (liga venvs, `.env`, assets do repo principal).
- `.claude/settings.json`: bloqueia só leitura de `_videomaker/tokens/` e `api/tokens/`.

## Segredos (não commitar)

`api/.env`, `_videomaker/.env`, `_videomaker/tokens/`, `database/flyway.user.toml`, `database/backups/`.

## Testes

- Todo teste (pytest, manual, fixtures) usa a marca `default` (`app_brands.slug='default'`, seed em `database/migrations/V202611281000__seed_brand_default.sql`). Não criar outras marcas para teste.
- `_videomaker/` é o motor legado: não usar nem referenciar em código, contratos ou testes. `channels_config/` foi descartado.
