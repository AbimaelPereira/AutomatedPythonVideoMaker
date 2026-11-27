# Áudio no prepare (música por capítulo + ducking) e SFX no resolved

## 1. Objetivo
- A: música de fundo de pasta sorteada uma vez por escopo (cena/capítulo/conteúdo), não por cena; config de ducking na hierarquia do merge, levada ao `resolved`.
- C: `directory` de visual (background e elemento) vira plano de segmentos que cobre a cena (mesma lógica do legado: fill_strategy, anti-repetição); música de fundo ganha estratégia `loop`|`playlist`.
- B: SFX declarados por cena no pedido, resolvidos para chaves existentes em `storage/assets/sfx/...` com tempo em ms relativo à cena.

## 2. Tarefas

### db-migration
- Sem tarefa: tudo vive em `request`/`settings` (JSON) e `scene.resolved`.

### api-dev — Parte A (antes da B; mesmos arquivos)
- **Escopo do sorteio** — `api/app/contents/settings.py`, `api/app/contents/prepare.py` (~l.190):
  - `effective` devolve também `audio_scope`: `"scene"` se a cena define `background.audio`; senão `"chapter"` se a cena tem capítulo; senão `"content"`.
  - seed de `pick.pick_file`: `scene` → `{uid}|s{position}`; `chapter` → `{uid}|c{chapter_position}`; `content` → `{uid}|content`.
  - `null` explícito em `background.audio` continua removendo a música (merge atual).
  - Atualizar docstring de `api/app/generators/pick.py` (seed não é mais só position).
- **Settings `audio`** — `api/app/contents/schemas.py`, `defaults.py`, `settings.py`:
  - novo bloco `Settings.audio` (seção 3.1); `"audio"` entra em `SETTINGS_KEYS`; proibido em `type=image` (`_IMAGE_FORBIDDEN_SETTINGS`).
  - defaults do sistema em `defaults.py` (`AUDIO`), só para `type=video`.
- **Música loop/playlist** (parte de C, feita em A por tocar o mesmo trecho) — `schemas.py` (`BackgroundAudio.strategy`), `pick.py` (`pick_playlist`), `prepare.py`:
  - `strategy` só com `type=directory`; default `loop`.
  - `playlist`: `tracks` = todos os arquivos da pasta em ordem embaralhada por seed do escopo, começando pela `key` sorteada.
- **Resolved** — `api/app/contents/resolved.py`, `prepare.py`:
  - `RBackgroundAudio` ganha `scope`, `group`, `strategy`, `tracks`; `RVideoSettings` ganha `audio` (seção 3.2).
- **Testes** — `api/tests/` (marca `default`, `FAKE_GENERATORS=1`):
  - pasta de música com 2+ arquivos: todas as cenas do mesmo capítulo têm a mesma `key`; sem capítulos, todas iguais;
  - cena com música própria: usa a dela (`scope=scene`);
  - música `loop`: `tracks` ausente; `playlist`: `tracks[0]==key`, mesma lista em todas as cenas do escopo; `strategy` com `type=file` → 422;
  - ducking: merge sistema → marca → pedido → capítulo → cena (cena sobrescreve `amount_db`);
  - `audio` em `type=image` → 422.
- **Critério de pronto**: testes passam; `resolved` de vídeo sempre tem `settings.audio` completo.

### api-dev — Parte B
- **Schema do pedido** — `api/app/contents/schemas.py`: `Scene.sfx: list[Sfx] | None` (seção 3.1); proibido em `type=image`.
- **Validação no POST** — `api/app/contents/service.py`: `word_index` fora do intervalo não dá para checar no POST (narração ainda não existe) → checado no prepare.
- **Prepare** — `api/app/contents/prepare.py`:
  - `directory` → `pick.pick_file(..., seed=f"{uid}|s{position}|sfx{i}", exts=AUDIO_EXT)`;
  - calcula `start_ms` (seção 3.3); referencia a chave, sem copiar;
  - `word_index` inválido ou cena sem narração com `word_index` → erro, job falha.
- **Resolved** — `api/app/contents/resolved.py`: `RSfx`; `ResolvedVideoSceneBody.sfx: list[RSfx]` (default `[]`); `resolved_keys` já cobre `key` → existência validada pelo check atual.
- **Testes**: sfx `file` com `start_ms`; `directory` estável entre execuções; `word_index`; `transition: out`; chave inexistente → prepare falha; `sfx` em `type=image` → 422.
- **Docs** (fim de A+B): `docs/contracts/content-request.md` (`audio`, `sfx`), `docs/contracts/2026-11-27-prepare-resolved.md` (seção do resolved), `docs/reestruturacao.md` (música por escopo, ducking, SFX).
- **Critério de pronto**: testes passam; docs atualizadas.

### api-dev — Parte C (após B)
- **Plano de preenchimento** — `api/app/generators/pick.py` (nova `build_plan`), usa `api/app/generators/media_probe.py` (`duration_ms`, só probe):
  - mesma lógica do legado: `prefer_single` (default), `concat`, `single`; imagens = `image_duration_ms` (default 4000); trecho inicial aleatório quando o arquivo sobra; `concat` sem repetir na passada, nova volta se a pasta não bastar; `max_clips` estica o último em loop.
  - RNG = `random.Random(sha256(seed|directory_key))`; seed `{uid}|s{position}|bg` / `|el{i}`.
- **Anti-repetição** — `prepare.py`: histórico = chaves dos `segments` com mesmo `directory` nos `resolved` das cenas do mesmo conteúdo com `position` menor (ordem de position, últimas `no_repeat_window`); remove do bolo salvo se zerar.
- **Pedido** — `schemas.py`: `BackgroundVisual` (`type=directory`) e novo elemento `DirectoryElement` (`type: "directory"`) aceitam `fill` (seção 3.1); `fill` proibido fora de `directory`; em `type=image` (conteúdo) `fill` ignorado: sorteia só imagem (1 arquivo, comportamento atual).
- **Prepare** — `prepare.py` (~l.200-210 e loop de elementos): `directory` → `build_plan(duração alvo)`; alvo = `duration_ms` da cena (background) ou `(end or dur) - start` (elemento).
- **Resolved** — `resolved.py`: `RBackgroundVisual.type` ganha `"directory"` com `segments` e sem `key`; elemento `type: "directory"` idem; `RSegment`; validator: soma de `duration_ms` == alvo; `resolved_keys` cobre `segments[].key`.
- **Testes** — pasta fixture com vídeos curtos/longos + imagem (marca `default`):
  - `prefer_single` com arquivo que cobre → 1 segmento; sem cobertura → concat;
  - `single` curto → 1 segmento `loop=true`;
  - soma de `duration_ms` == duração da cena em todas as estratégias;
  - redo da cena → plano idêntico;
  - 3 cenas, pasta com 3+ arquivos, `no_repeat_window` ≥3 → sem repetição entre cenas; pasta com 1 arquivo → repete sem erro.
- **Docs**: mesmas de A+B + `fill` e `segments`.
- **Critério de pronto**: testes passam; nenhum `directory` de vídeo no resolved com `key` único.

## 3. Contrato

### 3.1 Pedido (novos campos)
```jsonc
// settings / chapter.settings / scene (mesmo merge)
"audio": {
  "ducking": {
    "enabled": false,       // default false
    "amount_db": 10,        // quanto a música abaixa durante a fala (dB, 0..40), default 10
    "attack_ms": 150,       // rampa de descida, default 150
    "release_ms": 400,      // rampa de subida após a fala, default 400
    "merge_gap_ms": 300     // pausas menores que isso não sobem a música, default 300
  },
  "music_crossfade_ms": 500 // crossfade na troca de música, default 500
}
// background.audio (type=directory)
"strategy": "loop" | "playlist"   // default loop
// background.visual type=directory  e  visual_elements[] {"type":"directory","source":...,placement,start,end,animation}
"fill": {
  "strategy": "prefer_single" | "concat" | "single", // default prefer_single
  "no_repeat_window": 20,      // default 20; 0 desliga
  "image_duration_ms": 4000,   // default 4000
  "max_clips": null            // opcional, só concat
}
// scene
"sfx": [
  {
    "type": "file" | "directory",
    "source": "assets/sfx/whoosh/",
    "volume": 0.8,                       // 0..1, default 1.0; nunca recebe ducking
    "at": {"ms": 1200}                   // exatamente um de:
       // | {"word_index": 3}              índice 0-based em narration.words (início da palavra)
       // | {"transition": "in" | "out"}   início da cena / início da transição de saída
    , "offset_ms": 0                     // opcional, soma ao momento (pode ser negativo)
  }
]
```
- remote_asset para SFX: fora (o catálogo é de imagem/vídeo).

### 3.2 Resolved (cena de vídeo)
```jsonc
"settings": {
  "background": {"audio": {"key": "...", "volume": 0.15,
                           "scope": "scene" | "chapter" | "content",
                           "group": "c2"}},  // s{pos} | c{pos} | content
  "visual": {"type": "directory", "source": "assets/bg/",
             "segments": [{"key": "assets/bg/a.mp4", "kind": "video" | "image",
                           "start_ms": 3200,      // ponto de entrada no arquivo (0 p/ imagem)
                           "duration_ms": 5000,   // tempo na cena
                           "loop": false,         // true: arquivo curto repetido até duration_ms
                           "width": 1920, "height": 1080}]},
  // background.audio playlist: + "strategy": "playlist", "tracks": ["k1","k2",...]; loop: "strategy": "loop"
  "audio": {"ducking": {"enabled": true, "amount_db": 10, "attack_ms": 150,
                        "release_ms": 400, "merge_gap_ms": 300},
            "music_crossfade_ms": 500}
},
"scene": {
  "sfx": [{"key": "assets/sfx/whoosh/w2.mp3", "volume": 0.8, "start_ms": 1200,
           "anchor": "ms" | "word" | "transition_in" | "transition_out"}]
}
```

### 3.3 Regras
- `start_ms` (relativo à cena, pode ser < 0 ou > `duration_ms`; o motor mixa na timeline global):
  - `ms`: valor; `word_index`: `words[i].start_ms`; `transition in`: 0; `transition out`: `duration_ms - transitions.duration*1000` se transições ligadas, senão `duration_ms`; depois `+ offset_ms`.
- Motor deriva (não vai no resolved): início de cada cena (soma de durações em frames inteiros); música contínua entre cenas consecutivas com mesma `key` **e** mesmo `group`; crossfade de `music_crossfade_ms` na troca; janelas de ducking a partir de `narration.words` (fala = união dos intervalos, fundindo gaps < `merge_gap_ms`); ducking usa a config da cena em que a fala está.
- `segments`: em ordem, contíguos, soma == duração alvo; motor só materializa (trim/concat/loop), não sorteia.
- Música: motor calcula a duração do escopo (soma das cenas do `group`); `loop` repete `key` (equivalente a `-stream_loop -1`) e corta; `playlist` toca `tracks` em ordem, crossfade `music_crossfade_ms` entre faixas, volta ao início se acabar; recorte no `render_audio`.
- Ducking só na música de fundo; SFX e narração só `volume`.

## 4. Ordem
- A (inclui música loop/playlist) → B → C; mesmo api-dev, sequencial (`schemas.py`, `prepare.py`, `resolved.py` compartilhados).
- A → B (ambos em `schemas.py`, `prepare.py`, `resolved.py`); mesmo api-dev, sequencial.

## 5. QA
- `pytest` em `api/` com `FAKE_GENERATORS=1`, marca `default`.
- Manual: POST com 2 capítulos, música `directory` em `assets/music/`, ducking ligado no pedido e `amount_db` sobrescrito numa cena, SFX nas 3 formas de `at`; após prepare, conferir em `anonimo_reestruturacao.app_content_scenes.resolved`: mesma `key` dentro do capítulo, `group` correto, `settings.audio` mesclado, `sfx[].start_ms` coerente, chaves existentes no storage, nada copiado para `contents/{uid}/` em sfx/música.
- Manual C: background `directory` de vídeos com `concat` e `prefer_single`, 3+ cenas; conferir `segments` (soma == `duration_ms`, chaves existentes, sem repetição entre cenas enquanto há alternativa); música `playlist`: `tracks` iguais no capítulo.
- Regressão: redo de uma cena mantém a mesma música e os mesmos SFX sorteados.
