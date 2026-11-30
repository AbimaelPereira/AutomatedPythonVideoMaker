"""Manifesto do conteúdo (`timeline.json`, contrato 2026-11-27-studio-v1 seção 3.2.2) e tempos.

Tudo em frames inteiros a `FPS`; a 48 kHz um frame = 1600 amostras exatas.
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .errors import InvalidInput
from .quality import fps_for, scene_frames
from .schema import ResolvedVideoScene

FPS = 30
SAMPLE_RATE = 48000
SAMPLES_PER_FRAME = SAMPLE_RATE // FPS  # 1600


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TimelineScene(_S):
    position: int = Field(ge=1)
    resolved: ResolvedVideoScene


class TimelineTransition(_S):
    after_position: int = Field(ge=1)  # transição entre `after_position` e a cena seguinte
    frames: int = Field(ge=0)


class Timeline(_S):
    version: Literal[1] = 1
    fps: int = FPS
    overlap_frames: int = Field(0, ge=0)
    transitions: list[TimelineTransition] = []
    scenes: list[TimelineScene] = Field(min_length=1)


@dataclass
class SceneSlot:
    scene: ResolvedVideoScene
    frames: int         # N_i
    start_frame: int    # início da cena
    slot_frames: int    # até o início da próxima (última: N_i)

    @property
    def start_samples(self) -> int:
        return self.start_frame * SAMPLES_PER_FRAME

    @property
    def start_ms(self) -> float:
        return self.start_frame * 1000 / FPS


def frames_of(duration_ms: int) -> int:
    """N_i: regra única de `quality.scene_frames` (a mesma do render-scene)."""
    return scene_frames(duration_ms, FPS)


def parse_timeline(data) -> Timeline:
    if not isinstance(data, dict):
        raise InvalidInput("timeline deve ser um objeto JSON")
    try:
        tl = Timeline.model_validate(data)
    except ValidationError as e:
        errs = "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()[:6])
        raise InvalidInput(f"timeline inválido: {errs}") from e
    for s in tl.scenes:
        if fps_for(s.resolved.output.quality) != tl.fps:
            raise InvalidInput(
                f"fps {tl.fps} diverge da tabela de qualidade ({fps_for(s.resolved.output.quality)})")
    if tl.transitions and tl.overlap_frames:
        raise InvalidInput("`transitions` e `overlap_frames` > 0 são excludentes")
    pos = {s.position for s in tl.scenes}
    jp = [j.after_position for j in tl.transitions]
    if len(set(jp)) != len(jp):
        raise InvalidInput("transitions duplicadas na timeline")
    for j in tl.transitions:
        if j.after_position not in pos:
            raise InvalidInput(f"transição após a cena {j.after_position}: posição inexistente")
    if tl.fps != FPS:
        raise InvalidInput(f"fps {tl.fps} não suportado (tabela 3.3: {FPS})")
    return tl


def build_slots(tl: Timeline) -> list[SceneSlot]:
    """Cenas em ordem de `position`; `start(i+1) = start(i) + N_i - ov_i` (ov por par: transitions[] ou
    `overlap_frames` global; par ausente = 0). Última cena: slot = N."""
    scenes = sorted(tl.scenes, key=lambda s: s.position)
    if len({s.position for s in scenes}) != len(scenes):
        raise InvalidInput("positions duplicadas na timeline")
    by_pos = {j.after_position: j.frames for j in tl.transitions}
    slots: list[SceneSlot] = []
    start = 0
    for i, s in enumerate(scenes):
        n = frames_of(s.resolved.scene.duration_ms)
        last = i == len(scenes) - 1
        ov = 0 if last else by_pos.get(s.position, tl.overlap_frames)
        if ov >= n and not last:
            raise InvalidInput(f"overlap de {ov} quadros >= duração da cena {s.position} ({n} quadros)")
        slots.append(SceneSlot(s.resolved, n, start, n - ov))
        start += n - ov
    return slots


def total_frames(slots: list[SceneSlot]) -> int:
    last = slots[-1]
    return last.start_frame + last.frames
