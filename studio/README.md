# studio/ (motor de render, vazio)

Motor de render novo, ainda não começou. Vai ser refeito do zero.

- Nada no projeto deve depender desta pasta por enquanto. A API funciona sozinha: `prepare` real, `preview` e render falsos.
- Desenho do motor novo: `docs/reestruturacao.md` (render só FFmpeg, recebe arquivos prontos + JSON resolvido).
- `_videomaker/` é o motor antigo: legado, não usar nem referenciar em código, contratos ou testes.
