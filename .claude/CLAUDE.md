# CLAUDE.md

Monorepo com três módulos independentes. Cada um tem seu CLAUDE.md com comandos e regras — **leia o do módulo antes de mexer nele**.

| Módulo | O que é | Instruções |
|---|---|---|
| `api/` | API nova: FastAPI + SQLAlchemy 2.0 + MySQL (conteúdos, jobs, IA, uploads) | `api/CLAUDE.md` |
| `videomaker/` | Motor de render: **vazio, será refeito** (nome provisório) | `videomaker/README.md` |
| `database/` | Migrations Flyway do MySQL (dono da estrutura do banco) | `database/CLAUDE.md` |

## Como os módulos conversam

- `api` → MySQL (só dados; a estrutura é do `database/`).
- `api` e motor sem ligação por enquanto: o `prepare` (IA, TTS, materiais) é real na API; `preview` e render ainda são falsos, aguardando o motor.

## Storage

- `storage/` na raiz: object storage local (API e motores). Conteúdo fora do Git. Ver `docs/reestruturacao.md`.

## Banco

- Um banco por branch (MySQL local): `main` → `anonimo`, `reestruturacao` → `anonimo_reestruturacao` (ver `database/flyway.toml`). Agentes têm acesso livre: dados pelo MCP `mysql`, estrutura só por migration em `database/migrations/` (nada de `create_all`).
- Todo `./database/flyway.sh migrate` faz backup antes em `database/backups/`.

## Agentes e fluxo de feature

- `/feature <descrição>`: `planner` → `db-migration` → `api-dev` (worktree; `videomaker-dev` suspenso até o motor novo existir) → `qa`. Ver `.claude/skills/feature/SKILL.md`.
- Agentes em `.claude/agents/`; contratos entre módulos em `docs/contracts/`.
- Em worktree: `bash .claude/scripts/worktree-setup.sh` (liga venvs, `.env`, assets do repo principal).
- `.claude/settings.json`: bloqueia edição dos `.env` e leitura de `tokens/`.

## Segredos (não commitar)

`api/.env`, `_videomaker/.env`, `_videomaker/tokens/`, `database/flyway.user.toml`, `database/backups/`.

## Testes

- Todo teste (pytest, manual, fixtures) usa a marca `default` (`app_brands.slug='default'`, seed em `database/migrations/V202611281000__seed_brand_default.sql`). Não criar outras marcas para teste.
- `_videomaker/` é o motor legado: não usar nem referenciar em código, contratos ou testes. `channels_config/` foi descartado.
