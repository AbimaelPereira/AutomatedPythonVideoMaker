# Design

Conceitos adaptados de skills públicas (`pbakaus/impeccable` layout e typeset, Apache-2.0; `wshobson/agents` visual-design-foundations, MIT; `charlie947/social-media-skills` graphic-designer, MIT), reescritos para vídeo vertical e para o `studio`.

## Impacto (pedido do usuário)
Template precisa parar o dedo: texto em balão sobre fundo liso não basta.
- Todo template tem uma peça visual protagonista: fundo composto em HTML/SVG/CSS, ícone grande, objeto construído (ticket, tela, placar, mapa, carta), gráfico, recorte de foto com máscara.
- Escala corajosa: formas e tipografia que sangram, cor em área grande, profundidade (camadas, sombra, textura do assunto).
- Vídeo: algo se move com intenção (fundo animado, traço que se desenha, contador, revelação).
- As regras de `anti-ia.md` continuam valendo.

## Antes de desenhar
- Diga em uma frase o que é lido primeiro. Só um elemento lidera.
- Escolha a estrutura pelo conteúdo: capa, citação, lista, dado, foto, comparação, passo a passo, pergunta.
- Varie a estrutura entre templates; trocar cor não cria template novo.

## Hierarquia e tipografia
- No máximo 3 níveis. Líder >= 1,6x o corpo (corpo 44-56; título 72-120; número 200+).
- 2 famílias: `title` para o líder, `body`/`label` para o resto.
- Mínimos no celular: corpo 36, rótulo 32, nada abaixo de 30.
- `min_font_size` ~ 60-70% do `font_size`: abaixo disso a hierarquia desaparece.
- Linhas curtas: título até 4, corpo até 5. Citação longa é exceção.
- `max_chars` honesto: menos texto e maior é melhor que caber tudo miúdo.
- Centralizado para blocos curtos; à esquerda para listas e parágrafos.

## Espaço
- Escala: 16, 24, 40, 64, 96. Relacionados ficam perto (16-40); grupos distintos longe (64+).
- Não repetir o mesmo intervalo em tudo.
- Eixo comum: bordas ou centros iguais. Quase alinhado é erro.
- O conjunto fica opticamente centrado ou levemente acima; sem metade vazia por acidente.
- Preferir proximidade a mais caixas.

## Cor
- Fundo e texto dominam; `accent` em 1 ou 2 pontos (~10%).
- Contraste: 4,5:1; texto >= 48 px: 3:1.
- Texto sobre foto: caixa com fundo ou contorno.
- Todo layout precisa funcionar em tema claro e escuro.

## Texto variável
- Texto curto não pode deixar buraco gritante; texto longo não pode espremer.
- Bloco que pode sumir (`when`) não pode desequilibrar o resto.
- Ícones, formas e imagens têm tamanho fixo; o risco está no texto.

## Movimento (vídeo)
- Entrada curta (0,3-0,5 s); entra na ordem de leitura.
- Tudo visível até ~1,5 s ou no ritmo dos itens; parado no final.

## Revisão visual (olhando a folha)
1. De olho semicerrado: líder, apoio e grupos aparecem nessa ordem?
2. Nas colunas `min`, `typical`, `max` o layout continua sendo o mesmo layout?
3. Funciona no `default` (e nos temas pedidos), com a marca sem disputar com o título?
4. Há vazio sem propósito, aperto, ou elemento solto?
5. Quebras de linha ruins (palavra sozinha, frase partida)?
6. Nada encosta nas bordas nem na legenda?

Qualquer "não": corrigir e repetir o ciclo.
