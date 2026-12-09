# templates/

Templates de cena (9:16) para vídeo e imagem. Temas: o da marca vem de `app_brands.theme` (banco, só leitura); `prova` é de código (validação de movimento).

- Escolher: `catalog.json`.
- Aplicar, criar e validar: `.claude/skills/template-design/SKILL.md`.
- Agentes: `template-designer` (estático) e depois `template-animator` (movimento, skill `template-motion`).
- Ferramentas: `uv run --project studio python templates/tpl.py --help`.
- Aplicar forma (troca de papel, desligar opcional, acrescentar): `tpl.py request <id> --content c.json --ajustes a.json`.
- Requer as fontes em `storage/assets/fonts/`.
