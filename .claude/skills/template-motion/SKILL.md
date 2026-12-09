---
name: template-motion
description: Regras e ferramentas de animação dos templates de cena (templates/). Use ao animar, revisar ou corrigir o movimento de um template que já tem a composição estática aprovada.
---
Repositório: `/home/abimael/projetos/Canais Dark/AutomatedPythonVideoMaker`. Caminhos relativos (`templates/`, `studio`, `.claude/skills/...`) são relativos a ele; rode todo comando com `cd "/home/abimael/projetos/Canais Dark/AutomatedPythonVideoMaker" && ...`, mesmo chamado de outro projeto.


# Animação de templates

Segunda fase: o estático já está aprovado; aqui só entra movimento. Formato geral: skill `template-design`.
**Antes de animar, leia `references/direcao.md`** (o que fica bom e o que não fica).

## Os dois tipos de animação (nomes oficiais)
- **Motion**: o HTML (ou texto/imagem) é renderizado **uma vez como imagem estática** e o motor move o elemento inteiro com `motion`/`animation`/`counter`/`text_reveal` (posição, escala, rotação, opacidade, blur). Rápido. **É o padrão.**
- **HTML animado**: elemento com `"animated": true`; o navegador renderiza **quadro a quadro** (CSS/WAAPI ou `window.onFrame`). Muito lento. **Proibido** salvo pedido explícito do usuário para aquele template.
- O que o motion não faz (traço que se desenha, gráfico que cresce, partículas): divida em elementos separados e anime cada um com motion (ex.: barras como elementos próprios com `scale`), ou use `counter`/`highlight_wipe`. Sem saída: relate, não use HTML animado.

## Ciclo por template
0. Ler `direction` no JSON (ordem de leitura, sentimento, destaque do designer). Discordou: relate, não ignore calado.
1. `sheet <id>` e olhar: qual é a ordem de leitura? Se o estático estiver ruim, relate; não disfarce com movimento.
2. Roteiro em 3 linhas: o que entra primeiro, qual é o momento autoral, o que fica vivo depois.
3. Editar JSON/HTML.
4. `uv run --project studio python templates/motion.py <id> --theme <tema>` -> **olhar a tira** com Read. `--times 1.2,1.25,1.3` para dissecar um trecho.
5. Corrigir; no máximo 4 rodadas. Depois, `motion.py <id> --matrix` (texto `max` em 3 s e 12 s) sem erros.
6. `check <id>` APROVADO e `sheet <id>` igual à composição aprovada (a animação não muda o quadro final).
7. Conferir no tema `default` (marca do banco). `prova` só sob pedido.

## Comandos (`uv run --project studio python templates/motion.py`)
- `<id> --variant typical|min|max|long_word|caps --duration 12`: uma combinação; a saída leva o sufixo (`strip_<tema>_max_12s.png`).
- `<id> --matrix`: texto `max`, 3 s e 12 s, tema `default` (2 renders); apaga os vídeos se não houver erro. Outra variante só se houver suspeita (`--variant`). Tema `prova` (`--theme prova`) só sob pedido.
- `<id1> <id2> [...] --transition whip_left --transition-duration 0.4 [--flash 1] [--duration 3]`: prévia em sequência, sem áudio, em `templates/out/reel/`.
- Colisão no trajeto (`check` e `motion.py`): erro = sobreposição visível >= 0,2 s ou fora da área segura >= 0,5 s; alerta = a partir de 0,1 s. Sobreposição proposital: `allow_overlap`.
- Não vê: interior de HTML animado, transparência de html/caixa de largura fixa (pode alertar à toa), zoom interno, blur, fundo e emendas. A tira continua obrigatória.

## Ferramentas
| recurso | onde | notas |
|---|---|---|
| `animation` | elemento | `fade`, `zoom`, `pop`, `slide_up/down/left/right`; `{"in", "out", "duration"}` |
| `motion` (ações/keyframes) | elemento | presets `fade_in/out`, `slide_in/out_*`, `pop_in/out`, `punch`, `rise`, `shake`, `ken_burns_in/out`, `float`, `highlight_wipe`, `scan_down`; tracks `x y scale zoom rotation opacity blur`; `visible`, `loop`, `hold`, âncora na fala `{"word": ""}`, `{"after": "nome"}` |
| `motion` de cena | raiz do template | fundo: `zoom x y rotation` |
| `{{theme.*}}` | curva e duração | usar no lugar de valores fixos (tabela em `references/direcao.md`) |
| `text_reveal` | elemento, vídeo | por palavra ou letra |
| `counter` | elemento, vídeo | `from`/`to` (número ou `{{slot.x}}` numérico), `format`, `font`, `font_size`, `color`, `placement` |
| `progress_bar`, `highlight` + `highlight_wipe` | elemento | |
| HTML animado (`animated: true`) | elemento ou fundo | **proibido por padrão** (ver tipos acima) |

- `"only": "video"` / `"only": "image"` no elemento: usa-o só nesse tipo (ex.: `counter` no vídeo, `text_box` na imagem, mesmo lugar).
- `kinds` só de imagem: pode acrescentar `video` se o `check` passar.
- `stagger_group` não é suportado pelo `check`: escalone com `at`.

## Regras
- Quadro 0 já mostra algo (fundo, forma ou título): é a capa. Nunca tela lisa.
- Leitura completa até ~1,5 s (itens de lista podem seguir a fala).
- Um momento autoral por template; o resto discreto. Variar entre templates: não repetir o mesmo fade/slide-sobe na biblioteca.
- Entrada ease-out (0,3-0,6 s); intervalo 40-120 ms, irregular; escala parte de 0,8-0,95, nunca 0.
- Depois da entrada, algo continua vivo e lento (`ken_burns`, `float`, fundo) sem disputar com a leitura.
- Texto não se mexe enquanto é lido. Sem quique por reflexo.
- Nada atravessa texto, legenda ou sai da área segura durante o trajeto.
- Duração da cena vem da narração: funcionar em 3 s e em 12 s (loops fecham; nada depende do fim exato).
- Só motion. HTML animado só com pedido explícito do usuário.

## Revisão final (na tira)
1. A ordem de entrada é a ordem de leitura?
2. Algum quadro intermediário feio (sobreposição, corte, buraco)?
3. O movimento tem motivo ligado ao assunto?
4. Último quadro = composição aprovada?
