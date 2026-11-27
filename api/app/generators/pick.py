"""Escolha determinística de arquivos dentro de uma pasta de assets (`type: directory`)."""

import hashlib
import os
import random
from pathlib import Path

from app.core.config import settings
from app.generators import media_probe

AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv"}


def _files(directory_key: str, exts: set[str] | None) -> tuple[Path, list[Path]]:
    root = Path(os.path.abspath(settings.STORAGE_DIR))
    base = Path(os.path.normpath(root / directory_key))
    if not base.is_relative_to(root) or not base.is_dir():
        raise FileNotFoundError(f"pasta não encontrada: {directory_key}")
    files = sorted(
        f for f in base.rglob("*")
        if f.is_file() and not f.name.startswith(".") and (exts is None or f.suffix.lower() in exts)
    )
    if not files:
        raise FileNotFoundError(f"pasta sem arquivos utilizáveis: {directory_key}")
    return root, files


def _digest(seed: str, directory_key: str) -> int:
    return int(hashlib.sha256(f"{seed}|{directory_key}".encode()).hexdigest(), 16)


def pick_file(directory_key: str, *, seed: str, exts: set[str] | None = None) -> str:
    """Chave do arquivo escolhido. O seed fixa o resultado (mesmo seed + pasta = mesmo arquivo).
    Quem chama define o escopo no seed: `{uid}|s{position}` (cena), `{uid}|c{chapter_position}`
    (capítulo), `{uid}|content` (conteúdo todo), `...|sfx{i}`, `...|bg`, `...|el{i}`."""
    root, files = _files(directory_key, exts)
    return files[_digest(seed, directory_key) % len(files)].relative_to(root).as_posix()


def pick_playlist(directory_key: str, *, seed: str, exts: set[str] | None = None) -> list[str]:
    """Todos os arquivos da pasta em ordem embaralhada pelo seed, começando por `pick_file(seed)`."""
    root, files = _files(directory_key, exts)
    keys = [f.relative_to(root).as_posix() for f in files]
    first = keys[_digest(seed, directory_key) % len(keys)]
    rest = [k for k in keys if k != first]
    random.Random(_digest(f"{seed}|playlist", directory_key)).shuffle(rest)
    return [first, *rest]


def build_plan(
    directory_key: str,
    target_ms: int,
    *,
    seed: str,
    strategy: str = "prefer_single",
    image_duration_ms: int = 4000,
    max_clips: int | None = None,
    avoid: list[str] | tuple[str, ...] = (),
) -> list[dict]:
    """Plano de segmentos de uma pasta de vídeo/imagem que cobre `target_ms` (soma das durações == alvo).

    - `prefer_single`: um arquivo que cubra o alvo (imagem conta `image_duration_ms`); se nenhum cobre, `concat`.
    - `concat`: arquivos em ordem embaralhada, sem repetir na passada; nova volta com a pasta toda se não bastar;
      `max_clips` limita os trechos e estica o último em loop.
    - `single`: um arquivo; se for vídeo mais curto que o alvo, `loop=true`.
    - Trecho inicial aleatório quando o arquivo sobra. RNG = `Random(sha256(seed|directory_key))`.
    - `avoid`: chaves usadas há pouco (anti-repetição); saem do bolo, que volta inteiro se zerar.
    Só probe (ffprobe); nada é copiado nem renderizado. Segmento: key, kind, start_ms, duration_ms, loop, width, height.
    """
    root, files = _files(directory_key, IMAGE_EXT | VIDEO_EXT)
    keys = [f.relative_to(root).as_posix() for f in files]
    rng = random.Random(_digest(seed, directory_key))
    avoided = set(avoid)
    pool = [k for k in keys if k not in avoided] or keys

    cache: dict[str, dict] = {}

    def info(k: str) -> dict:
        if k not in cache:
            pr = media_probe.probe(root / k)
            if not pr.width:
                raise ValueError(f"asset sem dimensões: {k}")
            image = Path(k).suffix.lower() in IMAGE_EXT
            dur = image_duration_ms if image else pr.duration_ms
            if not dur:
                raise ValueError(f"asset sem duração: {k}")
            cache[k] = {"kind": "image" if image else "video", "dur": dur, "width": pr.width, "height": pr.height}
        return cache[k]

    def seg(k: str, start: int, dur: int, loop: bool) -> dict:
        i = info(k)
        return {"key": k, "kind": i["kind"], "start_ms": start, "duration_ms": dur, "loop": loop,
                "width": i["width"], "height": i["height"]}

    def cut(k: str, remaining: int) -> dict:
        i = info(k)
        if i["dur"] <= remaining:
            return seg(k, 0, i["dur"], False)
        start = rng.randint(0, i["dur"] - remaining) if i["kind"] == "video" else 0
        return seg(k, start, remaining, False)

    if strategy == "single":
        k = rng.choice(pool)
        i = info(k)
        if i["kind"] == "image":
            return [seg(k, 0, target_ms, False)]
        if i["dur"] >= target_ms:
            return [cut(k, target_ms)]
        return [seg(k, 0, target_ms, True)]

    if strategy == "prefer_single":
        covering = [k for k in pool if info(k)["dur"] >= target_ms]
        if covering:
            return [cut(rng.choice(covering), target_ms)]

    segs: list[dict] = []
    remaining = target_ms
    order = rng.sample(pool, len(pool))
    while remaining > 0:
        if max_clips is not None and len(segs) >= max_clips:
            last = segs[-1]  # estica o último; vídeo curto repete (loop) desde o início
            last["duration_ms"] += remaining
            if last["kind"] == "video":
                last["start_ms"], last["loop"] = 0, True
            break
        if not order:
            order = rng.sample(keys, len(keys))
            if len(order) > 1 and segs and order[0] == segs[-1]["key"]:
                order.append(order.pop(0))
        s = cut(order.pop(0), remaining)
        segs.append(s)
        remaining -= s["duration_ms"]
    return segs
