# Contrato: templates "forma de chocolate"

Branch: `feature/shorts-hacker-patriota`. Data: 2026-12-09.

## 1. Objetivo

Template vira forma reutilizável: quem aplica (`tpl.py request`) troca o papel de cor de partes, desliga peças opcionais e acrescenta elementos soltos. Temas vêm do banco (`app_brands.theme`); validação roda só no tema `default`.

## 2. Tarefas por agente

Nenhuma tarefa de `api-dev` nem de `db-migration` (ver seção 3 e 4). Dono de `templates/tpl.py` e `templates/*.py`: ver dúvida D1.

### studio-dev (proposto; ver D1)

T1. `templates/tpl.py`
- Arquivos: `templates/tpl.py`.
- Remover `themes()`, `THEMES`, `theme_of()` por arquivo. Adicionar `load_theme(slug)`:
  - `prova`: dict fixo em código (conteúdo de `templates/themes/prova.json`, `id` = `prova`).
  - demais: lê `app_brands.theme` da marca `slug` via subprocess `uv run --project api python -c ...` (mesmo padrão de `api_schema`), retorna o dict com `id` = slug. Marca inexistente ou `theme` NULL: `TemplateError`.
- `check`: `jobs` usa só o tema `default` (`load_theme("default")`). Não itera temas.
- `check`: variantes novas no `default`: uma `paper:<opção>` por opção de papel declarada no template (ver contrato 3.2) e uma `no_optional` (todos `optional` desligados).
- `catalog`: remove a chave `themes` de `catalog.json`.
- `sheet`: `--theme T` único (padrão `default`). Remover `--all-themes` e o modo multi-tema.
- `video`, `request`: `--theme` lê via `load_theme`.
- `request`: novo `--ajustes ajustes.json` (contrato 3.3). Valida o pedido final: resolve (`resolved_of`), roda `studio layout`, `geometry` e `movement.collisions`, e `api_schema`. Sem contraste.
- Remover `--all-themes` do `argparse` e da docstring.
- Pronto: `tpl.py --help` sem `--all-themes`; `request` com `--ajustes` gera JSON válido.

T2. `templates/motion.py`
- Arquivos: `templates/motion.py` (linhas 172-178: `a.theme.split(",")`).
- Tema único por chamada; `--theme` usa `tpl.load_theme`.
- Pronto: `motion.py <id> --matrix --theme prova` roda sem erro.

T3. Remoção e índices
- Apagar `templates/themes/` (6 arquivos).
- `templates/README.md`: remover "dois temas"; dizer que temas vêm do banco e `prova` é de código.
- Pronto: `ls templates/themes` falha; `grep -rn "themes/" templates .claude` sem resultado (exceto este contrato).

### Skills e agentes (dono a definir; ver D1)

T4. `.claude/skills/template-design/SKILL.md`, `references/formato.md`
- Designer: `optional` e `swap` em elementos (3.1); validar só `default`; remover `--all-themes`, `--theme T` repetível e "máx. 3 temas".
- Aplicar: passo novo com `--ajustes`; trocar papel/desligar/acrescentar só por ajustes, não editando o template.
- Pronto: `grep -n "all-themes\|máx. 3\|themes/" .claude/skills/template-design` sem resultado.

T5. `.claude/skills/template-motion/SKILL.md`, `references/direcao.md`
- Trocar `themes/*.json` por "tema da marca no banco; `prova` de código"; `--theme prova` continua válido.
- Pronto: `grep -n "themes/\*" .claude/skills/template-motion` sem resultado.

T6. `.claude/agents/template-designer.md`, `.claude/agents/template-animator.md`
- Designer: cria formas com partes trocáveis (`swap`) e opcionais (`optional`); não cria variações de cor como template novo (já era regra, reforçar: cor é do aplicador).
- Remover "Temas são arquivos; não crie marcas no banco" (tema agora vem do banco; só leitura).
- Validação: só `default`; nada de múltiplos temas.
- Animator: testar movimento em `default` e `prova`.
- Pronto: `grep -n "Temas são arquivos\|--all-themes" .claude/agents/template-*.md` sem resultado.

## 3. Contrato

### 3.0 Banco
- Sem migration. Coluna `app_brands.theme JSON` existe (`database/migrations/V202612041000__add_theme_to_app_brands.sql`).
- Leitura confirmada pelo MCP `mysql`: 5 marcas com `theme` OBJECT (`default`, `devocional-com-jesus`, `hacker-patriota`, `lojao-preco-caido`, `psychology-of-the-gospel`). `colors.alert` e `colors.warn` são NULL em todas.
- Query do `load_theme`: `SELECT theme FROM app_brands WHERE slug = :slug AND is_active = 1`.
- Sem endpoint novo. Sem mudança em `api/`.

### 3.1 Template: campos novos (JSON em `templates/library/9x16/<id>.json`)
- Elemento `"optional": true`: pode ser desligado com `ajustes.off`. Sem o campo, não é desligável.
- Elemento `"swap": {"color": ["fg", "accent", "alert", "warn"]}`:
  - `color` do elemento precisa ser `{{colors.<papel>}}` com `<papel>` em `swap.color`. Padrão = o papel escrito no template.
  - Papéis permitidos: os que o `BrandTheme` valida contra `bg`/`surface` (`fg`, `accent`, `alert`, `warn`). `on_accent` e `muted` não entram.
  - `lint` acusa `swap` fora desse conjunto ou com `color` que não é token de papel listado.
- Campos antigos (`when`, `allow_overlap`, `bleed`, `only`, `direction`) não mudam.

### 3.2 Check (tema `default`)
- Variantes: as atuais + `paper:<opção>` (todas as partes com `swap` que aceitam `<opção>` trocadas juntas; as outras no padrão) + `no_optional`.
- Contraste: como hoje, nas variantes `typical`, `max`, `img_light`, `img_dark`; em `paper:*` também (texto muda de cor).
- `api_schema`: valida o pedido de cada variante do `default`.

### 3.3 Ajustes (`--ajustes ajustes.json`)
```json
{
  "paper": {"titulo": "alert"},
  "off": ["selo"],
  "add": [
    {"id": "foto2", "type": "remote_asset", "slug": "<slug>", "aspect": "1:1", "focus": "face", "placement": {"anchor": ["center", 400]}},
    {"id": "foto3", "type": "image", "source": "assets/images/x.jpg", "aspect": "4:5", "placement": {"anchor": ["center", 900]}},
    {"id": "ico", "type": "icon", "name": "ph:fire-fill", "color": "{{colors.accent}}", "size": 180, "placement": {"anchor": ["center", 200]}}
  ]
}
```
- `paper`: `<el_id>` precisa ter `swap` com `<papel>`; senão erro.
- `off`: `<el_id>` precisa ser `optional`; senão erro.
- `add`: tipos `remote_asset`, `image`, `icon`. Campos = os da API (`docs/content-request.md`). `id` único, não pode repetir id do template. `add` de `text_box` e `html` fora deste contrato.
- Ordem de aplicação: template -> `paper` -> `off` -> `add` -> `request`.
- Erro de validação: stderr `erro: ...`, exit 2 (como hoje).
- `request` com `--pure`: continua valendo (sem camadas da marca).

### 3.4 Saída de `request`
- Mesmo formato atual (`title`, `type`, `output`, `settings`, `scenes`). Sem campo novo.

### 3.5 `catalog.json`
- Sem chave `themes`. Demais campos iguais.

### 3.6 Tema
- `load_theme(slug)` é a única porta de leitura de tema. `prova` = dict em código.
- Diferença conhecida: `templates/themes/default.json` (`#F5F4ED`) não bate com o banco (`#FAF9F5`). O banco é a fonte; o arquivo some.

## 4. Ordem e dependências

- Paralelo: T1+T2 (tpl.py/motion.py), T3 (README e remoção), T4-T6 (texto de skill/agente). T4-T6 dependem só deste contrato.
- Sequencial dentro de T1: `load_theme` -> `check` (tema único) -> `request --ajustes`. `paper:*` e `no_optional` dependem de `swap`/`optional` no `lint`.
- Sem dependência de `api-dev` nem `db-migration`.
- Fora de ordem: nenhum template novo; biblioteca continua vazia.

## 5. Como o `qa` valida

- Sem fixture, `check --all` retorna vazio (biblioteca vazia). O `qa` cria um template de teste em `templates/library/9x16/` (id `teste-chocolate-01`, com `swap`, `optional` e um elemento `when`), roda, e apaga ao final.
- `check teste-chocolate-01`: só tema `default` no cabeçalho do relatório; variantes `paper:*` e `no_optional` aparecem.
- Forçar erro: `swap` com `on_accent` -> `lint` reprova.
- `request` sem ajustes = `request` com `--ajustes` vazio (JSON idêntico).
- `request` com `paper`, `off`, `add` (os três tipos): JSON com token trocado, elemento removido e elementos acrescentados; `api_schema` passa.
- `request` com `paper` em elemento sem `swap`, `off` em elemento fixo, `add` com id repetido, `add` de tipo fora de 3.3: exit 2.
- `request` com colisão no pedido final: exit 2 com a mensagem de colisão.
- `request --theme prova`: não acessa banco (verificar com `--theme` de marca inexistente: erro só nas marcas).
- `request --theme <inexistente>`: exit 2 `marca sem tema`.
- `sheet <id>` gera um PNG (tema padrão); `sheet --all-themes` não existe (exit de argparse).
- `motion.py <id> --matrix --theme prova` sem erro.
- Grep final: `all-themes`, `themes/`, `máx. 3`, `Temas são arquivos` ausentes em `templates/` e `.claude/`.
- Teste com marca `default` (regra do projeto); nenhuma marca nova no banco.
- Limpar `templates/out/teste-chocolate-01/` e o JSON de teste.

## 6. Dúvidas abertas

- D1. Dono do código. Nenhum agente de `db-migration`, `api-dev`, `studio-dev` cobre `templates/` (tpl.py) nem `.claude/` (skills/agentes). Proposta: `studio-dev` para T1-T3; T4-T6 com o usuário ou com um agente novo.
- D2. `alert`/`warn` são NULL no tema `default` do banco: `swap` para esses papéis cai em `accent` (sem diferença visual). Preencher a marca (dado, não migration)?
- D3. `request` valida layout com imagem de amostra do aspect (como `check`), porque o storage real não é lido. Confirmar.
- D4. `remote_asset` no `request`: o `slug` não é checado (checagem está em `app/contents/service.py`). Proposta: aviso, sem reprovar. Confirmar.
- D5. Cobertura de papéis: uma variante por opção (todas trocadas juntas). Combinação cruzada (um elemento em `alert`, outro em `warn`) não é validada. Aceitar?
- D6. `api/app/brands/theme.py` tem `token_scope` com o mesmo mapeamento de `scope_of` em `tpl.py` (alert/warn -> accent). Manter duplicado (como hoje) ou expor na api? Proposta: manter.
