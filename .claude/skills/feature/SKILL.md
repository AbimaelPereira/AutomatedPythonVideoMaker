---
name: feature
description: Fluxo completo de desenvolvimento de uma feature no monorepo - planner, devs em paralelo, qa. Use quando o usuário pedir /feature ou pedir para implementar uma funcionalidade que envolva api, studio ou banco.
---
# /feature <descrição>

1. **Planejar**: chame o agente `planner` com a descrição. Mostre ao usuário o resumo do contrato gerado em `docs/contracts/` e espere o OK.
2. **Branch de trabalho**: se estiver na `main`, crie `feature/<slug>` (`git switch -c`). Tudo da feature fica nela.
3. **Banco primeiro**: se o plano tiver tarefa de `db-migration`, rode-a **sem worktree**, na branch de trabalho. Ao terminar, faça um commit local com a migration + `models.py` (`db: <descrição>`).
   Motivo: worktrees nascem do último commit; sem esse commit os devs não enxergam a migration nem o model novo.
4. **Implementar**: chame `api-dev` e/ou `studio-dev` (só os do plano) em paralelo, cada um com `isolation: "worktree"`, passando o caminho do contrato e a tarefa dele. Cada um roda `bash .claude/scripts/worktree-setup.sh` no início e commita no próprio branch no fim.
5. **Juntar**: `git merge` dos branches dos worktrees na branch de trabalho; resolva conflitos.
6. **QA**: chame `qa`. Se `REPROVADO`, devolva os problemas ao dev responsável e repita até `APROVADO` (máx. 3 rodadas; depois pare e mostre ao usuário).
   Correção de migration desta feature: o `db-migration` pode editá-la (ainda não foi para a `main`), seguindo "Corrigir migration da feature" do `database/README.md`.
7. **Docs**: atualize `docs/` (estado atual, sem histórico) e apague o contrato de `docs/contracts/`.
8. **Entregar**: com `APROVADO`, `git switch main && git merge feature/<slug>`, `git push origin main`, reinicie os serviços afetados (tabela "Depois do merge na main: reiniciar" do `.claude/CLAUDE.md`; migrations antes) e confirme que voltaram. Após o merge, apague **todos** os worktrees criados (`git worktree remove <path>`) e as branches deles e a da implementação (`git branch -d`).
9. **Fim**: resumo curto (o que mudou, testes, migrations aplicadas, serviços reiniciados).
   Mensagens de commit sem linha `Co-Authored-By`.
