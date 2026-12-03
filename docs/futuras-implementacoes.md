# Futuras implementações

Efeitos vistos nos vídeos de referência (Luca Amann) que foram adiados. Registro iniciado em 2026-12-03. Nada aqui está aprovado para desenvolvimento.

Recortes de referência: pasta `Canais/Testes/Luca Amann/recortes-efeitos/` (fora deste repositório). Cada recorte toca em velocidade normal e depois 4x mais lento. Valores a 30 fps.

## 1. Digitação com cursor

**O que é:** o texto surge caractere a caractere, como alguém digitando, seguido de um cursor `|`.

**Referências**
- `02_digitacao-cursor_cta__video03_f1628-1692.mp4`: palavra-chave no campo de comentário.
- `02_digitacao-cursor_cartao__video02_f446-502.mp4`: frase dentro de um cartão.

**Comportamento medido**
- Palavra-chave: 1 letra a cada ~1,4 a 2,4 quadros.
- Texto em cartão: 26 a 60 caracteres por segundo, com quebra de linha.
- Cursor: acompanha o último caractere; no vídeo 03, pisca 12 quadros ligado e 12 desligado.

**Como difere do `text_reveal`:** não há fade, borrão nem subida; o caractere aparece pronto e existe o cursor.

**Esboço**
- Novo elemento (ex.: `typing`) ou novo modo do `text_reveal`.
- Parâmetros prováveis: `text`, fonte, tamanho, cor, velocidade, início (âncora de fala), cursor (cor, piscada), largura máxima.
- Alinhamento à esquerda, para o texto não se deslocar enquanto cresce.
- SFX de teclado opcional.

## 2. Cursor do mouse

**O que é:** uma seta que desliza até um alvo e clica, usada em passo a passo dentro de janelas.

**Referências**
- `04_cursor-mouse__video03_f655-722.mp4`: deslocamento até a linha do instalador.
- `04_cursor-clique-app__video04_f1038-1096.mp4`: clique no botão, seguido da barra de progresso.

**Comportamento observado**
- Trajeto em arco suave, não em linha reta.
- Borrão nos trechos rápidos.
- Clique no destino, com reação do alvo (botão).

**O que já existe:** imagem de seta movida por keyframes de `x`/`y` com easing.

**O que falta**
- Trajeto curvo a partir de uma lista de pontos.
- Borrão proporcional à velocidade.
- Animação de clique (encolhe e volta) e som opcional.
