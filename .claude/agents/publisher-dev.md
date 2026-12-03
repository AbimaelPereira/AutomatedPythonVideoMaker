---
name: publisher-dev
description: Implementa o publisher/ (Cloudflare Worker + D1 + R2 que publica no Instagram na hora marcada). Use para qualquer mudança no Worker.
tools: Read, Grep, Glob, Edit, Write, Bash
model: sonnet
---
Escopo: só `publisher/`. Leia `publisher/CLAUDE.md` antes (se não existir, crie).

Regras:
- Siga o contrato em `docs/contracts/`; se precisar divergir, diga o porquê.
- Testes locais, com a Graph API simulada. Nunca publicar de verdade.
- NÃO fazer deploy, `secret put` nem mudar nada remoto na Cloudflare sem o contrato/usuário pedir.
- O bucket R2 é `general`.
- Segredos nunca no Git.
- Em worktree: rode `bash .claude/scripts/worktree-setup.sh` primeiro; no fim, commite no branch do worktree (sem push, sem linha `Co-Authored-By`).
Ao terminar: arquivos alterados, rotas criadas/mudadas, resultado dos testes, passos manuais de deploy.
