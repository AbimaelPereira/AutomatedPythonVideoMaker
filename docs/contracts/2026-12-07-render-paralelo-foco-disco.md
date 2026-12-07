# Render paralelo, foco no rosto e checagem de disco (2026-12-07)

## 1. Objetivo
- Worker executa jobs de cenas diferentes em paralelo (`WORKER_CONCURRENCY`).
- `background.visual.focus: "face"`: API detecta o rosto no prepare; studio recorta o cover nesse ponto.
- Worker falha cedo, com erro claro, se o storage não tiver espaço para render_video/concat/mux.

## 2. Decisões
- **Paralelo = threads dentro de um worker**, 1 `Session` por thread (`SessionLocal()` próprio). Render é subprocess (`run_studio`), GIL não pesa. Vários workers continuam possíveis (SKIP LOCKED já garante).
- Dependências intocadas: `ready_jobs`/`is_ready` (`api/app/jobs/plan.py`) já seguram concat/mux até tudo `done`; claim continua 1 job por vez, por thread.
- `tick` de publicações só na thread 0.
- **Foco**: detecção no prepare (API) com `opencv-python-headless` (Haar `haarcascade_frontalface_default.xml`, vem em `cv2.data.haarcascades`). Hoje nada instalado no venv da api (sem cv2/numpy/mediapipe); mediapipe descartado (pesado).
- Resolved continua `version: 5` (campo novo opcional; api e studio mudam no mesmo commit).
- Fallback: sem rosto, `focus` ausente no resolved → crop central (comportamento atual).
- **Disco no worker (api)**: worker conhece storage, qualidade e tamanhos dos arquivos de entrada; studio sem mudança de erro. Erro não-retentável.
- Sem migration (`database/` não participa).

## 3. Contrato

### 3.1 Request (`api/app/contents/schemas.py`, `BackgroundVisual`)
- `focus: Literal["center", "face"] | None = None` (None = center).
- Válido só para `type` em `image`, `video`, `ai`, `remote_asset`, `directory`; outro tipo → `ValueError("`focus` não vale para type=<t>")` (422).

### 3.2 Resolved (`api/app/contents/resolved.py` e `studio/studio/schema.py`)
- Novo modelo:
```python
class RFocus(_S):
    x: float = Field(ge=0, le=1)  # centro do rosto, fração da largura da mídia original
    y: float = Field(ge=0, le=1)
```
- `RBackgroundVisual.focus: RFocus | None = None`
- `RSegment.focus: RFocus | None = None` (directory: por segmento)
- Só presente quando `focus == "face"` e rosto detectado.
```json
"settings": {"background": {"visual": {"type": "image", "key": "...", "width": 1080, "height": 1350,
  "focus": {"x": 0.48, "y": 0.22}}}}
```

### 3.3 Crop no studio (`studio/studio/segments.py`)
- Sem focus (igual hoje): `scale=W:H:force_original_aspect_ratio=increase,crop=W:H,setsar=1`
- Com focus `(fx, fy)`:
```
scale=W:H:force_original_aspect_ratio=increase,crop=W:H:x='clip({fx}*in_w-{W}/2,0,in_w-{W})':y='clip({fy}*in_h-{H}/2,0,in_h-{H})',setsar=1
```
- Não precisa de largura/altura da fonte (usa `in_w/in_h` após o scale).

### 3.4 Detecção (`api/app/generators/face_focus.py`, novo)
```python
def detect(path: Path) -> dict | None:  # {"x": float, "y": float} ou None
```
- Imagem: `cv2.imread`; vídeo: extrai 1 quadro em `min(1.0, dur/2)` s com `ffmpeg -ss T -i path -frames:v 1` para PNG temporário.
- Cinza, `detectMultiScale(scaleFactor=1.1, minNeighbors=5, minSize=(40,40))`; maior rosto (área); centro normalizado, arredondado a 4 casas.
- Qualquer exceção ou 0 rostos → `None`.

### 3.5 Worker paralelo
- Env `WORKER_CONCURRENCY` (int, default 1) em `api/app/core/config.py` (`settings.WORKER_CONCURRENCY`); CLI `--concurrency` sobrescreve.
- `api/worker/loop.py`, nova função:
```python
def serve(concurrency: int, session_factory, once: bool, interval: float,
          step_fn=step, storage: LocalStorage | None = None) -> int:
    """N threads; cada uma abre sua sessão e repete step_fn; thread 0 faz tick. Retorna jobs executados."""
```
- Threads != 0 chamam `run_one` (sem `tick`). `once=True`: thread termina na 1ª volta ociosa.
- Deadlock MySQL (`OperationalError` código 1213) em `claim` ou no commit final de `run_one`: `rollback` e tentar de novo (até 3x).
- `api/worker/__main__.py` chama `serve`.

### 3.6 Disco (`api/worker/disk.py`, novo)
```python
class DiskSpaceError(RuntimeError): ...
MBPS = {"low": 10, "medium": 14, "high": 20}  # referência 1080x1920
def need_render_bytes(resolved: dict) -> int   # dur_s * MBPS[q]*1e6/8 * (w*h)/(1080*1920) * 1.5
def need_files_bytes(paths: list[Path]) -> int  # soma dos tamanhos * 1.1
def ensure_free(root: Path, need: int) -> None  # shutil.disk_usage(root).free < need + WORKER_MIN_FREE_MB → DiskSpaceError
```
- Mensagem: `"sem espaço em disco: precisa ~{need_mb} MB (+{min_mb} MB reserva), livre {free_mb} MB em {root}"`.
- Env `WORKER_MIN_FREE_MB` (default 500).
- Chamado em `api/worker/executors.py`, **antes** do ramo `FAKE_STUDIO`:
  - `render_video`, `render_transition`: `need_render_bytes(scene.resolved)` (transition: duração = `_t_frames`/fps; aceitável usar resolved da cena A).
  - `concat_video`: `need_files_bytes` dos `output_key` das cenas + transições.
  - `mux`: `need_files_bytes([video, audio])`.
- `loop.run_one`: `DiskSpaceError` → `job.error = str(e)`, `attempts = MAX_RETRIES + 1` (failed, sem retry).

## 4. Tarefas

### api-dev A: paralelo
- Arquivos: `api/app/core/config.py`, `api/worker/loop.py`, `api/worker/__main__.py`, `api/.env.example`.
- Pronto: `uv run python -m worker --once --concurrency 3` esvazia a fila; default 1 sem mudança de comportamento.
- Testes `api/tests/test_worker_parallel.py`:
  - `serve` com `step_fn` falso e `session_factory` falso: 3 threads, 3 sessões distintas, `tick` só 1x por volta.
  - integração (commita de verdade, marca `default`, apaga o conteúdo no `finally`): 2 sessões chamando `claim` ao mesmo tempo nunca pegam o mesmo job; com `FAKE_STUDIO=1` e `serve(3, SessionLocal, once=True)` o conteúdo chega a `rendered` e `mux` tem `started_at` >= `finished_at` de todos os `render_video`.
  - deadlock simulado (mock levanta `OperationalError` 1213 1x) → claim tenta de novo e pega o job.

### api-dev B: foco (depende de studio-dev B só para o e2e)
- Arquivos: `api/pyproject.toml` (+`opencv-python-headless`), `api/app/generators/face_focus.py`, `api/app/contents/schemas.py`, `api/app/contents/resolved.py`, `api/app/contents/prepare.py` (bloco `r_bg_visual`, ~l.409-437: após montar o dict, se `v.get("focus") == "face"` e tipo image/video, `detect(storage.path(key))`; directory: por segmento do `plan`).
- Pronto: request com `focus:"face"` gera `focus` no resolved quando há rosto; sem rosto, campo ausente; `validate_resolved` aceita.
- Testes:
  - `api/tests/test_face_focus.py`: imagem com rosto (fixture nova em `api/tests/fixtures/`, foto livre pequena) → x,y em [0,1] perto do rosto; imagem lisa (gerada com numpy) → None; arquivo inválido → None; vídeo (gerar mp4 curto da imagem com ffmpeg) → ponto.
  - `api/tests/test_request_schema.py`: `focus` com `type=color` → 422.
  - `api/tests/test_resolved_schema.py`: `focus` com x=1.2 → erro; ausente → ok.
  - `api/tests/test_prepare.py`: `focus:"face"` com `detect` mockado → resolved tem `focus`; mock None → sem `focus`.

### api-dev C: disco
- Arquivos: `api/worker/disk.py`, `api/worker/executors.py`, `api/worker/loop.py`, `api/app/core/config.py`, `api/.env.example`.
- Pronto: com disco "cheio", job vai a `failed` na 1ª tentativa com a mensagem acima, sem chamar studio.
- Testes `api/tests/test_disk.py`:
  - `need_render_bytes`: 10 s, high, 1080x1920 → 10*20e6/8*1.5 = 37_500_000.
  - `need_files_bytes` com 2 arquivos temporários.
  - `ensure_free` com `shutil.disk_usage` mockado (pouco/muito espaço).
  - drain com `FAKE_STUDIO=1` e disk_usage mockado com 0 livre → `render_video` `failed`, `attempts == MAX_RETRIES+1`, `error` começa com "sem espaço em disco".

### studio-dev B: crop com foco
- Arquivos: `studio/studio/schema.py` (`RFocus`, campos em `RBackgroundVisual`, `RSegment`), `studio/studio/segments.py` (`Seg.focus: tuple[float,float] | None = None`; `bg_segments` repassa `vis.focus`/`s.focus`; `segments_chain` monta o crop da 3.3 por segmento), `studio/studio/elements/directory.py` (só repassar `focus` dos segmentos, se constrói `Seg`).
- Pronto: `render-scene`/`frame` com `focus` recortam no ponto; sem `focus` filtergraph idêntico ao atual (goldens não mudam).
- Testes `studio/tests/test_focus.py`:
  - `segments_chain` com focus (0,0) → string contém `x='clip(0*in_w-...` ; sem focus → `crop=W:H,setsar` igual hoje.
  - `frame` de imagem 2000x1000 com quadrado branco à esquerda, saída 1080x1920, `focus {x:0.1,y:0.5}` → quadrado visível (pixel branco na coluna esquerda); sem focus → não aparece.
  - `validate`: `focus.x=2` → exit 2.

## 5. Ordem
- Paralelo: api-dev A, api-dev C, studio-dev B, api-dev B (unitários).
- A e C tocam `loop.py`/`config.py`: rodar em sequência ou C rebaseia sobre A.
- e2e de foco (api B real + studio B) por último.
- Sem db-migration.

## 6. Validação qa
- `cd api && uv run pytest` e `cd studio && uv run pytest` verdes (goldens do studio inalterados).
- Manual (marca `default`): conteúdo de 5 cenas, `WORKER_CONCURRENCY=3 uv run python -m worker --once` → vários `render_video` com `started_at` sobrepostos em `app_jobs`; concat/mux depois de todos.
- Manual: cena com `background.visual {type:"image", source:<foto com rosto no alto>, focus:"face"}` → `scene.resolved.settings.background.visual.focus` presente; frame do preview mostra o rosto; com imagem sem rosto, recorte central.
- Manual: `WORKER_MIN_FREE_MB=99999999` → `render_video` `failed` com "sem espaço em disco", sem arquivo novo no storage.
