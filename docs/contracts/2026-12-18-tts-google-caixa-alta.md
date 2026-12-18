# Contrato: normalização de caixa alta no TTS Google (Chirp3-HD)

## 1. Objetivo

Palavras em MAIÚSCULAS são soletradas/mal pronunciadas pelo Chirp3-HD. Normalizar só o texto enviado ao Google nessas vozes, com `keep_caps` para siglas. Legenda/timestamps seguem com o texto original.

## 2. Tarefas

### api-dev (único agente; sem db-migration, sem studio-dev)

Arquivos prováveis:
- `api/app/generators/tts/google.py`
- `api/app/contents/schemas.py` (`TtsGoogle`)
- `api/tests/test_generators.py` (já tem `test_google_payload_chirp_ignora_rate_pitch`, linha ~136) ou novo `api/tests/test_tts_google_caps.py`
- `docs/capacidades.md` (regenerado, não editar à mão)
- `docs/content-request.md` (linha 75, tabela Settings: `tts`)
- `docs/api-contents.md` (linha 102, ordem de `tts.narrate`)

Passos:
- Schema: `TtsGoogle.keep_caps: list[str] | None = None`. Sem default em `TTS_DEFAULTS` (`defaults.py`).
- Função pura `normalize_caps(text: str, keep_caps: list[str] | None) -> str` em `google.py`:
  - Token = `\w+` (unicode). Palavra "toda em maiúsculas" = contém letra, `s.upper() == s` e `s.lower() != s`. Vira `s.lower()`.
  - Sem limite de tamanho: "E" vira "e".
  - Palavra presente em `keep_caps` (comparação exata, case-sensitive) não muda.
  - Maiúscula no início do texto e após `. ! ?` seguidos de espaço/quebra de linha: primeira letra vira maiúscula (se minúscula).
  - Pontuação e espaços preservados.
- `build_payload`: aplicar `normalize_caps(text, cfg.get("keep_caps"))` em `input.text` somente se `"Chirp3-HD" in voice`. Neural2/Wavenet/Standard inalterados.
- Não mexer em `speaking_rate`, pitch, SSML, markup ou pausas no Chirp3-HD.
- `narrate` / `timestamps.route` continuam recebendo o `text` original (não alterar `api/app/generators/tts/__init__.py`). `sanitize` compara tokens em minúsculas, então o texto original é seguro.
- `settings.py` `_merge_tts`: lista substitui inteira (já é o comportamento de `_merge`); trocar de provider descarta `keep_caps`. Nenhuma alteração de código necessária; `resolved.py` usa o mesmo `Tts` (propaga sozinho).
- Docs:
  - Regenerar: `cd api && uv run python scripts/gen_capacidades.py` (gera `docs/capacidades.md`; `test_capacidades.py` exige igualdade).
  - `content-request.md`: descrever `keep_caps` (google, Chirp3-HD: normalização de caixa alta; siglas preservadas; comparação case-sensitive, palavra inteira).
  - `api-contents.md`: incluir no bullet de `tts.narrate` que, no google Chirp3-HD, o texto enviado é normalizado mas a legenda usa o original.

Pronto quando:
- `cd api && uv run pytest` verde.
- `normalize_caps("ELA ESTÁ EM ISAÍAS, CAPÍTULO QUARENTA E UM.") == "Ela está em isaías, capítulo quarenta e um."`
- `normalize_caps("JESUS INRI", ["INRI"]) == "Jesus INRI"`
- Payload Chirp3-HD com texto em caixa alta sai normalizado; payload Neural2 sai idêntico ao atual.
- `docs/capacidades.md` regenerado e idêntico ao render.

Testes (marca `default`, sem chamada ao Google; usar `http.post` monkeypatch se precisar de `synthesize`):
- normalização: caixa alta, início de frase, sigla isolada (`E`, `EU`), mistura de caixa mantida, números mantidos.
- keep_caps: sigla mantida; `Inri` (não listada, mas não é caixa alta) inalterada; lista vazia/None = sem exceção.
- payload Chirp3-HD normalizado; payload Neural2 não normalizado; `speaking_rate` continua ausente no Chirp3-HD.
- schema: `TtsGoogle` aceita `keep_caps`; `keep_caps` desconhecido continua 422 (`Strict`).
- narrate (fake ou mock de `timestamps.route`): `route` recebe o `text` original.

## 3. Contrato

### Schema `TtsGoogle` (campo novo)

```python
class TtsGoogle(Strict):
    provider: Literal["google"]
    voice: str
    language_code: str | None = None
    speaking_rate: float | None = Field(None, gt=0)
    pitch: float | None = None
    keep_caps: list[str] | None = None  # novo
```

### JSON de settings (exemplo)

```json
"tts": {"provider": "google", "voice": "pt-BR-Chirp3-HD-Puck", "keep_caps": ["INRI", "BR"]}
```

### Endpoints

Nenhum endpoint novo ou alterado. `keep_caps` entra pelos mesmos campos `settings`/`tts` de `POST /contents` e `PATCH`.

### Campos novos do JSON de vídeo

Nenhum no `resolved`/JSON do vídeo. Só o `tts` aceita `keep_caps`.

### Sem banco

Sem migration. `settings` é JSON livre validado por schema.

## 4. Ordem / dependências

- Uma tarefa só (`api-dev`). Sem paralelo.
- Ordem interna: schema -> `normalize_caps` + `build_payload` -> testes -> regenerar `capacidades.md` -> docs manuais.

## 5. Validação pelo qa

- `cd api && uv run pytest` (inclui `test_capacidades.py`).
- Conferir `docs/capacidades.md` contra `gen_capacidades.py` (já no teste).
- Conferir que o branch Chirp3-HD não envia `speakingRate`/`pitch` (teste existente).
- Conferir que `timestamps.route` recebe o texto original (teste).
- Exemplos do item 1 e 2 da seção Tarefas reproduzidos em teste.
- Reinício (CLAUDE.md, `api/app/` e `api/worker/` importam o gerador):
  - Conferir job em execução antes do worker.
  - API: encerrar PID da 8000 (`ss -ltnp`), subir com o comando do CLAUDE.md.
  - Worker: `systemctl --user restart videomaker-worker.service`.
  - Viewer: reiniciar (usa `api/app/`).
  - Confirmar porta 8000 escutando, `systemctl --user is-active videomaker-worker.service`, viewer na 8780.

## Decisões em aberto (confirmar com o usuário)

- Regra pedida lowercasa nomes próprios em caixa alta: "ISAÍAS" vira "isaías". Não há mecanismo para manter nome próprio capitalizado; `keep_caps` só preserva caixa alta. Implementar como especificado.
