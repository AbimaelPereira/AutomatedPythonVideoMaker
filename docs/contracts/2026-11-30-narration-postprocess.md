# Contrato: pós-processamento da narração (remoção de silêncios + efeitos de voz)

## 1. Objetivo
- No prepare da API, depois do TTS (ou `local_file`): cortar silêncios e aplicar efeito de voz (pitch + compressor), remapeando as palavras com tempo. O studio recebe o áudio final pronto.

## 2. Decisões
- Tudo na API (`docs/reestruturacao.md:86`). Studio não muda; `resolved` continua v3, sem campo novo.
- Config em chave nova de `Settings`: `narration_fx` (não dentro de `tts`: `_merge_tts` em `api/app/contents/settings.py` zera a camada ao trocar de `provider`, e `settings.tts` é copiado inteiro para o `resolved`).
- Herança igual às outras chaves: system_defaults -> `app_brands.defaults` -> request.settings -> capítulo -> cena (`SETTINGS_KEYS`).
- Sem migration: `app_brands.defaults` e `app_content_scenes.request` já são JSON.
- Detecção de silêncio por `ffmpeg -af silencedetect` (sem pydub; a API já depende de ffmpeg/ffprobe via `media_probe`).
- Ordem: synth -> grava original -> silence_removal (remapeia palavras nativas) -> voice_fx -> timestamps.
  - Provedor nativo (edge/polly): palavras do provedor remapeadas.
  - Whisper (google/kokoro/local_file): Whisper roda no áudio **final** (sem remap).
- Storage (`contents/<uid>/scenes/NN/`):
  - `narration.raw.<ext>`: saída crua do TTS (só gravado se algum passo estiver ativo; `local_file` não copia, o original é o próprio `assets/narrations/...`).
  - `narration.wav`: áudio final (PCM 48 kHz mono) quando há pós-processamento; senão continua `narration.<ext>` como hoje.
  - `timestamps.json`: palavras finais (as que vão no `resolved`).
  - Nunca sobrescreve `audio_file` do usuário.
- `scene.duration_ms` = duração do áudio final (ffprobe), + emenda/outro como hoje.
- Legenda, `sfx.at.word_index`, `html animated` e motion por palavra já leem `narration.words` depois do TTS em `prepare_scene`: recebem os tempos remapeados sem mudança.

## 3. Contrato

### 3.1 Settings (request, marca, capítulo, cena)
```json
"narration_fx": {
  "silence_removal": {
    "preset": "normal",
    "threshold_db": -50,
    "min_silence_ms": 900,
    "keep_silence_ms": 110
  },
  "voice_fx": {
    "pitch_shift": 0.95,
    "compressor": 4
  }
}
```
- `narration_fx` ausente ou `null` = desligado. `silence_removal: null` / `voice_fx: null` desliga só o passo.
- `silence_removal`:
  - `preset`: `tight|normal|relaxed` (default `normal`). Campos explícitos sobrescrevem o preset.
  - Presets: tight {-45, 600, 80}; normal {-50, 900, 110}; relaxed {-55, 1500, 140}.
  - `threshold_db`: float, -90..0. `min_silence_ms`: int >= 100. `keep_silence_ms`: int >= 0.
- `voice_fx`:
  - `pitch_shift`: float 0.5..2.0 (fator; 1.0 = nada). Preserva duração.
  - `compressor`: número (atalho = `ratio`) ou objeto `{threshold_db (-60..0, default -18), ratio (1..20, default 4), attack_ms (default 20), release_ms (default 250), makeup_db (0..24, default 0)}`.
  - Sem `pitch_shift` e sem `compressor` = passo desligado.
- Só vídeo: proibido em `type=image` (somar a `_IMAGE_FORBIDDEN_SETTINGS`).
- Cena sem narração: ignorado.

### 3.2 Filtros ffmpeg
- Silêncio: `silencedetect=noise=<threshold_db>dB:d=<min_silence_ms/1000>` -> intervalos de fala = complemento, cada um expandido `keep_silence_ms` nas bordas (limitado a [0, dur] e sem sobrepor). Recorte com `atrim`+`concat` (ou `aselect`), saída PCM 48 kHz.
- Pitch: `aresample=48000,asetrate=48000*f,aresample=48000,atempo=1/f` (encadear `atempo` em fatores 0.5..2.0).
- Compressor: `acompressor=threshold=<dB>dB:ratio=<r>:attack=<ms>:release=<ms>:makeup=<dB>` (makeup em dB -> fator linear).
- Nenhum intervalo de fala detectado: mantém o áudio inteiro (não falha).

### 3.3 Remap de palavras (só silence_removal + palavras nativas)
- Entrada: `kept = [(src_start, src_end, dst_start)]` em ms.
- `map(t)`: t dentro de um trecho -> `dst_start + (t - src_start)`; t num corte -> `start_ms` vai para o `dst_start` do trecho seguinte, `end_ms` para o fim do trecho anterior.
- Garantias: `start_ms` não decresce; `end_ms >= start_ms + 1`; `end_ms <= duration_final`.
- Função pura, testável sem ffmpeg.

### 3.4 Retorno de `tts.narrate` (`api/app/generators/tts/__init__.py`)
- Mantém `{audio_key, timestamps_key, timestamps_source, words, duration_ms}` (valores finais).
- Novo: `raw_audio_key` (None se sem pós-processamento) e `postprocess: {silence_removed_ms, pitch_shift, compressor}` só para log.
- Nada disso vai para o `resolved`.

### 3.5 FAKE (`FAKE_TTS`/`common.is_fake()`)
- Sem ffmpeg. Silence: simula cortar 1 silêncio fixo (ex.: 200 ms no meio) e aplica o remap real nas palavras fake; voice_fx: copia bytes. Grava os mesmos arquivos (`narration.raw.*`, `narration.wav`).

### 3.6 Endpoints
- Nenhum novo. `POST /contents` (e preview/redo) aceitam `settings.narration_fx` e `chapters[].settings.narration_fx`, `scenes[].narration_fx`.

## 4. Tarefas

### db-migration
- Nada. (Estrutura não muda; marca `default` recebe a config pelo request nos testes.)

### api-dev
- `api/app/contents/schemas.py`: `SilenceRemoval`, `Compressor`, `VoiceFx`, `NarrationFx` (Strict); `Settings.narration_fx`; campo na cena; proibido em imagem.
- `api/app/contents/settings.py`: `narration_fx` em `SETTINGS_KEYS`.
- `api/app/contents/defaults.py`: `SILENCE_PRESETS`; sem default em `system_defaults` (desligado).
- `api/app/generators/narration_fx.py` (novo): `detect_speech`, `remove_silence`, `remap_words`, `voice_fx`; modo fake.
- `api/app/generators/tts/__init__.py`: `narrate(text, cfg, storage, scene_dir, fx=None)` com a ordem da seção 2.
- `api/app/contents/prepare.py`: passar `settings.get("narration_fx")` para `tts.narrate`; não copiar `narration_fx` para `r_settings`.
- Testes `api/tests/`: remap (cortes no meio, palavra dentro do corte, bordas, sem fala), presets/override, merge marca -> cena (cena `null` desliga), image recusa, prepare FAKE (duração encurta, `words` remapeadas, `raw` existe, `resolved` valida e sem `narration_fx`), um teste real com ffmpeg marcado/skip se sem binário.
- Pronto: `uv run pytest` verde; `resolved` idêntico ao atual quando `narration_fx` ausente.

### studio-dev
- Nada.

## 5. Ordem
- Só `api-dev`. Sem dependências.

## 6. Validação (qa)
- `cd api && uv run pytest` (FAKE).
- Manual com marca `default`, edge real: conteúdo 1 cena com narração com pausas ("Primeiro... ... segundo.") e `narration_fx.silence_removal.preset=tight` + `voice_fx.pitch_shift=0.95, compressor=4`:
  - `narration.raw.mp3` e `narration.wav` existem; `ffprobe` final < raw.
  - `scene.duration_ms` ~ duração final (+ emenda/outro).
  - `timestamps.json`: monotônico, último `end_ms <= duração final`.
  - Render: legenda sincronizada com a fala (ouvir 3 pontos).
- Mesma cena com `scenes[0].narration_fx: null`: resolved igual ao de antes da feature (só `narration.mp3`).
- `local_file`: `assets/narrations/...` intacto; Whisper roda no `narration.wav`.
- `type=image` com `narration_fx` -> 422.
