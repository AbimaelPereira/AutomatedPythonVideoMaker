---
name: template-design
description: Regras de design e formato dos templates de cena (templates/). Use ao criar, revisar, corrigir ou APLICAR um template de vídeo/imagem deste projeto (escolher no catálogo, preencher slots, gerar o pedido do POST /contents).
---
Repositório: `/home/abimael/projetos/Canais Dark/AutomatedPythonVideoMaker`. Caminhos relativos (`templates/`, `studio`, `.claude/skills/...`) são relativos a ele; rode todo comando com `cd "/home/abimael/projetos/Canais Dark/AutomatedPythonVideoMaker" && ...`, mesmo chamado de outro projeto.

# Templates de cena

Conteúdo para celular: lido em 1-2 s, em tela pequena, com a interface da rede por cima.

## Aplicar um template (sem criar)
1. `templates/catalog.json`: escolher por `use_when`, `tags`, `kinds`.
2. Preencher os `slots` respeitando `max_chars`. Texto longo demais: reescrever, nunca cortar no meio.
3. `uv run --project studio python templates/tpl.py request <id> --theme <tema> --content c.json [--kind image] [--pure]` -> corpo do `POST /contents`.
   - `c.json` = `{"slot": "texto" | "assets/images/x.jpg"}`. Imagem na proporção do `aspect` do slot.
   - `--pure` = sem as camadas de marca do tema.
   - Vídeo: acrescentar `narration` na cena e remover `duration` (a duração vem da fala).

## Criar um template
Legenda é opcional: decidir por template. Sem legenda (`"subtitle": null`), não reservar a faixa: usar a área segura inteira para o visual e os trechos mais fortes da fala.

Duas fases: composição estática (`template-designer`, esta skill) e depois movimento (`template-animator`, skill `template-motion`). Na fase 1, valide cada preview e deixe em elementos separados o que será animado. HTML é sempre estático (sem `animated: true`, sem `<script>` de animação): o movimento vem do **motion** (ver "Os dois tipos de animação" em `template-motion`).
1. Ler `references/formato.md` (arquivo, slots, temas), `references/design.md` (regras visuais) e `references/anti-ia.md` (direção e clichês a evitar).
2. Conferir `catalog.json`: não duplicar um layout; variação de cor/fonte é tema, não template.
3. Escrever o esqueleto no papel antes do JSON: o que é lido primeiro, segundo, terceiro; faixa vertical de cada bloco.
4. Escrever o JSON, com `direction` (ordem de leitura do passo 3, sentimento, destaque) para o animador (`references/formato.md`).
5. Ciclo (do barato ao caro):
   - `check <id> --quick` (só textos típico e máximo) até zerar erros.
   - `check <id>` (contraste + schema da API).
   - `sheet <id>` (só tema `default`) e **olhar o PNG** com Read. Outros temas só se a tarefa pedir: `--theme T` (repetível, máx. 3) ou `--all-themes` se pedir todos; `sheet <id> --boxes` se algo parecer torto.
   - Vídeo com animação: `video <id> [--variant max --duration 12]` só na versão final. O `check` também acusa colisão no trajeto.
6. `catalog` para atualizar o índice.

Comando base: `uv run --project studio python templates/tpl.py <cmd>`.

## Aprovação
Só está pronto quando:
- `check` = APROVADO, e cada alerta restante foi justificado;
- a folha foi olhada no `default` (e nos temas que a tarefa pediu) e passa em `references/design.md` ("Revisão visual") e `references/anti-ia.md` ("Revisão final").

`check` aprovado não significa bonito: ele não julga hierarquia, equilíbrio nem vazio.
Nunca "consertar" o validador ou afrouxar limites para um template passar.
