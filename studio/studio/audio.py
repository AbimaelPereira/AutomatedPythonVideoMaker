"""`render-audio`: trilha do conteúdo (narração + música com ducking + SFX) -> m4a.

Contratos: 2026-11-27-studio-v1 (S3) e 2026-11-27-audio-ducking-sfx (3.3).
Tudo em amostras a 48 kHz (1 frame a 30 fps = 1600 amostras). Determinístico: sem sidechain,
o ducking é um envelope de ganho calculado aqui e aplicado por `amultiply`.
"""

import json
import os
import re
import subprocess
import sys
import wave
from array import array
from dataclasses import dataclass

from .errors import FfmpegFailed
from .ffmpeg import log, run_ffmpeg
from .paths import resolve_key
from .timeline import FPS, SAMPLE_RATE, SAMPLES_PER_FRAME, SceneSlot, build_slots, parse_timeline, total_frames

FMT = f"aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo"
EDGE_FADE = 480           # 10 ms: evita estalo em cortes de música sem crossfade
ENV_RATE = 2000           # taxa do envelope de ducking (reamostrado para 48k pelo ffmpeg)
LOUDNORM = "I=-14:TP=-1.5:LRA=11"
SILENT_I = -69.0          # abaixo disso não há o que normalizar


def _sec(samples: int) -> str:
    return f"{samples / SAMPLE_RATE:.6f}"


# ---------------------------------------------------------------- planejamento

@dataclass
class MusicBlock:
    key: str
    group: str | None
    volume: float
    strategy: str
    tracks: list[str]
    crossfade_ms: int
    start: int       # amostras (início da primeira cena)
    end: int         # amostras (fim do slot da última cena)
    head: int = 0    # extensão para trás (crossfade com bloco anterior)
    tail: int = 0    # extensão para frente (crossfade com bloco seguinte)
    fade_in: int = 0
    fade_out: int = 0


def music_blocks(slots: list[SceneSlot]) -> list[MusicBlock]:
    """Blocos contínuos de cenas consecutivas com mesma (key, group); volume/crossfade da 1a cena."""
    blocks: list[MusicBlock] = []
    cur: MusicBlock | None = None
    for s in slots:
        ba = s.scene.settings.background.audio
        end = (s.start_frame + s.slot_frames) * SAMPLES_PER_FRAME
        if ba is None:
            cur = None
            continue
        if cur is not None and cur.key == ba.key and cur.group == ba.group:
            cur.end = end
            continue
        audio = s.scene.settings.audio
        cf = audio.music_crossfade_ms if audio else 500
        strategy = ba.strategy or "loop"
        tracks = ba.tracks if strategy == "playlist" and ba.tracks else [ba.key]
        cur = MusicBlock(ba.key, ba.group, ba.volume, strategy, tracks, cf, s.start_samples, end)
        blocks.append(cur)
    # crossfade entre blocos colados: janela de `cf` centrada na fronteira
    for a, b in zip(blocks, blocks[1:]):
        if a.end != b.start:
            continue
        h = min(b.crossfade_ms * SAMPLE_RATE // 2000, (a.end - a.start) // 2, (b.end - b.start) // 2)
        if h <= 0:
            continue
        a.tail, a.fade_out = h, 2 * h
        b.head, b.fade_in = h, 2 * h
    for b in blocks:
        if not b.fade_in and b.start != 0:
            b.fade_in = min(EDGE_FADE, b.end - b.start)
        if not b.fade_out:
            b.fade_out = min(EDGE_FADE, b.end - b.start)
    return blocks


def duck_windows(slots: list[SceneSlot]) -> list[tuple[float, float, float, int, int]]:
    """(a_ms, b_ms, amount_db, attack_ms, release_ms) por janela de fala (config da cena da fala)."""
    out = []
    for s in slots:
        audio = s.scene.settings.audio
        nar = s.scene.scene.narration
        if audio is None or not audio.ducking.enabled or nar is None or not nar.words:
            continue
        d = audio.ducking
        cur: list[float] | None = None
        for w in sorted(nar.words, key=lambda w: w.start_ms):
            a, b = s.start_ms + w.start_ms, s.start_ms + w.end_ms
            if cur is not None and a - cur[1] < d.merge_gap_ms:
                cur[1] = max(cur[1], b)
            else:
                if cur is not None:
                    out.append((cur[0], cur[1], d.amount_db, d.attack_ms, d.release_ms))
                cur = [a, b]
        if cur is not None:
            out.append((cur[0], cur[1], d.amount_db, d.attack_ms, d.release_ms))
    return out


def write_envelope(path: str, windows, total_samples: int) -> None:
    """WAV estéreo int16 a ENV_RATE com o ganho linear da música (1.0 = sem ducking).

    Por janela: desce linear em dB de `a - attack` até `a`, mantém até `b`, sobe até `b + release`.
    """
    n = total_samples * ENV_RATE // SAMPLE_RATE + 2
    depth = [0.0] * n  # dB de redução (>= 0)
    for a, b, amount, att, rel in windows:
        lo = max(0, int((a - att) * ENV_RATE / 1000))
        hi = min(n - 1, int((b + rel) * ENV_RATE / 1000) + 1)
        for i in range(lo, hi + 1):
            t = i * 1000 / ENV_RATE
            rise = 1.0 if t >= a else ((t - (a - att)) / att if att > 0 else 0.0)
            fall = 1.0 if t <= b else (1 - (t - b) / rel if rel > 0 else 0.0)
            f = min(rise, fall, 1.0)
            if f > 0:
                v = amount * f
                if v > depth[i]:
                    depth[i] = v
    pcm = array("h")
    for d in depth:
        g = round(32767 * 10 ** (-d / 20))
        pcm.append(g)
        pcm.append(g)
    if sys.byteorder != "little":
        pcm.byteswap()
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(ENV_RATE)
        w.writeframes(pcm.tobytes())


# ---------------------------------------------------------------- ffprobe/ffmpeg

def _audio_duration(path: str, ffprobe: str) -> float:
    r = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "json", path],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise FfmpegFailed(f"ffprobe falhou em {path}: {r.stderr[-300:]}")
    try:
        return float(json.loads(r.stdout)["format"]["duration"])
    except (KeyError, ValueError):
        raise FfmpegFailed(f"sem duração em {path}") from None


def probe_audio(path: str, ffprobe: str) -> dict:
    r = subprocess.run([ffprobe, "-v", "error", "-show_entries",
                        "format=duration:stream=codec_name,sample_rate,channels,codec_type",
                        "-of", "json", path], capture_output=True, text=True)
    if r.returncode != 0:
        raise FfmpegFailed(f"ffprobe falhou em {path}: {r.stderr[-300:]}")
    info = json.loads(r.stdout)
    st = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    if st is None:
        raise FfmpegFailed(f"sem stream de áudio: {path}")
    return {"duration_ms": round(float(info["format"]["duration"]) * 1000), "codec": st["codec_name"],
            "sample_rate": int(st["sample_rate"]), "channels": int(st["channels"])}


def _loudness(ffmpeg: str, wav: str) -> dict:
    cmd = [ffmpeg, "-hide_banner", "-nostats", "-loglevel", "info", "-i", wav,
           "-af", f"loudnorm={LOUDNORM}:print_format=json", "-f", "null", "-"]
    log("$ " + " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise FfmpegFailed(f"ffmpeg saiu {r.returncode} (loudnorm): {r.stderr[-400:]}")
    m = re.findall(r"\{[^{}]*\}", r.stderr)
    if not m:
        raise FfmpegFailed("loudnorm sem medição na saída")
    return json.loads(m[-1])


# ---------------------------------------------------------------- grafo

def _fmt(path: str, ffprobe: str) -> str:
    """Normaliza para float estéreo 48k; mono é duplicado sem perda de nível (swr atenuaria 3 dB)."""
    r = subprocess.run([ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        raise FfmpegFailed(f"ffprobe falhou em {path}: {r.stderr[-300:]}")
    if r.stdout.strip().split(",")[0] == "1":
        return f"aresample={SAMPLE_RATE},pan=stereo|c0=c0|c1=c0,aformat=sample_fmts=fltp"
    return FMT


class _Graph:
    def __init__(self, ffprobe: str = "ffprobe") -> None:
        self.ffprobe = ffprobe
        self.fmts: dict[int, str] = {}
        self.inputs: list[str] = []
        self.n_inputs = 0
        self.lines: list[str] = []

    def add_input(self, path: str, loop: bool = False) -> int:
        if loop:
            self.inputs += ["-stream_loop", "-1"]
        self.inputs += ["-i", path]
        self.n_inputs += 1
        self.fmts[self.n_inputs - 1] = _fmt(path, self.ffprobe)
        return self.n_inputs - 1

    def add(self, line: str) -> None:
        self.lines.append(line)


def _music_source(g: _Graph, root: str, ffprobe: str, blk: MusicBlock, length: int, label: str) -> None:
    """Música com `length` amostras exatas em [label]: loop de `key` ou playlist com acrossfade."""
    if blk.strategy == "playlist" and len(blk.tracks) > 1:
        durs = {k: _audio_duration(resolve_key(root, k), ffprobe) for k in dict.fromkeys(blk.tracks)}
        if min(durs.values()) <= 0:
            raise FfmpegFailed("faixa de música sem duração")
        cf = blk.crossfade_ms / 1000
        need = length / SAMPLE_RATE
        seq: list[str] = []
        covered = 0.0
        while covered < need + 1 and len(seq) < 10000:
            k = blk.tracks[len(seq) % len(blk.tracks)]
            covered += durs[k] - (min(cf, durs[k] / 2) if seq else 0)
            seq.append(k)
        names = []
        for j, k in enumerate(seq):
            idx = g.add_input(resolve_key(root, k))
            g.add(f"[{idx}:a]{g.fmts[idx]}[{label}t{j}]")
            names.append(f"{label}t{j}")
        cur = names[0]
        for j in range(1, len(seq)):
            d = min(cf, durs[seq[j - 1]] / 2, durs[seq[j]] / 2)
            nxt = f"{label}x{j}"
            if d <= 0:
                g.add(f"[{cur}][{names[j]}]concat=n=2:v=0:a=1[{nxt}]")
            else:
                g.add(f"[{cur}][{names[j]}]acrossfade=d={d:.6f}:c1=qsin:c2=qsin[{nxt}]")
            cur = nxt
        g.add(f"[{cur}]atrim=end_sample={length},asetpts=PTS-STARTPTS[{label}]")
    else:
        idx = g.add_input(resolve_key(root, blk.tracks[0]), loop=True)
        g.add(f"[{idx}:a]{g.fmts[idx]},atrim=end_sample={length},asetpts=PTS-STARTPTS[{label}]")


def build_audio_graph(slots: list[SceneSlot], root: str, scratch: str, ffprobe: str):
    """-> (inputs, filter_complex, total_samples). Saída do grafo: [mix] float estéreo 48 kHz."""
    total = total_frames(slots) * SAMPLES_PER_FRAME
    g = _Graph(ffprobe)
    streams: list[str] = []

    # narração: um bus em sequência (cada cena cortada/preenchida ao seu slot)
    parts = []
    for i, s in enumerate(slots):
        slot = s.slot_frames * SAMPLES_PER_FRAME
        nar = s.scene.scene.narration
        if nar is None:
            g.add(f"anullsrc=r={SAMPLE_RATE}:cl=stereo,atrim=end_sample={slot},asetpts=PTS-STARTPTS[n{i}]")
        else:
            nar_path = resolve_key(root, nar.audio_key)
            idx = g.add_input(nar_path)
            try:
                nar_samples = _audio_duration(nar_path, ffprobe) * SAMPLE_RATE
            except Exception:  # só aviso; não bloqueia o render
                nar_samples = 0
            if nar_samples > slot + SAMPLES_PER_FRAME:
                log(f"aviso: narração da cena {s.scene.scene.position} ({nar_samples / SAMPLE_RATE:.2f} s) "
                    f"maior que o slot ({slot / SAMPLE_RATE:.2f} s); será truncada")
            g.add(f"[{idx}:a]{g.fmts[idx]},atrim=end_sample={slot},asetpts=PTS-STARTPTS,"
                  f"apad=whole_len={slot},atrim=end_sample={slot}[n{i}]")
        parts.append(f"[n{i}]")
    if len(parts) == 1:
        g.add(f"{parts[0]}anull[narr]")
    else:
        g.add(f"{''.join(parts)}concat=n={len(parts)}:v=0:a=1[narr]")
    streams.append("narr")

    # música
    blocks = music_blocks(slots)
    if blocks:
        mus = []
        for j, b in enumerate(blocks):
            start = b.start - b.head
            length = b.end + b.tail - start
            _music_source(g, root, ffprobe, b, length, f"m{j}s")
            fx = []
            if b.fade_in:
                fx.append(f"afade=t=in:st=0:d={_sec(b.fade_in)}:curve=qsin")
            if b.fade_out:
                fx.append(f"afade=t=out:st={_sec(length - b.fade_out)}:d={_sec(b.fade_out)}:curve=qsin")
            fx.append(f"volume={b.volume:.6f}")
            if start > 0:
                fx.append(f"adelay={start}S|{start}S")
            fx += [f"apad=whole_len={total}", f"atrim=end_sample={total}"]
            g.add(f"[m{j}s]{','.join(fx)}[m{j}]")
            mus.append(f"[m{j}]")
        if len(mus) == 1:
            g.add(f"{mus[0]}anull[mbus]")
        else:
            g.add(f"{''.join(mus)}amix=inputs={len(mus)}:dropout_transition=0,volume={len(mus)}[mbus]")
        windows = duck_windows(slots)
        if windows:
            env = os.path.join(scratch, "ducking_env.wav")
            write_envelope(env, windows, total)
            e = g.add_input(env)
            g.add(f"[{e}:a]aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
                  f"volume={32768 / 32767:.8f},apad=whole_len={total},atrim=end_sample={total}[env]")
            g.add("[mbus][env]amultiply[mduck]")
            streams.append("mduck")
        else:
            streams.append("mbus")

    # SFX (volume próprio; nunca duckados)
    k = 0
    for s in slots:
        for sfx in s.scene.scene.sfx:
            pos = max(0, s.start_samples + sfx.start_ms * SAMPLE_RATE // 1000)
            if pos >= total:
                continue
            idx = g.add_input(resolve_key(root, sfx.key))
            fx = [g.fmts[idx], f"volume={sfx.volume:.6f}"]
            if pos > 0:
                fx.append(f"adelay={pos}S|{pos}S")
            fx += [f"apad=whole_len={total}", f"atrim=end_sample={total}"]
            g.add(f"[{idx}:a]{','.join(fx)}[x{k}]")
            streams.append(f"x{k}")
            k += 1

    n = len(streams)
    if n == 1:
        g.add(f"[{streams[0]}]anull[mix]")
    else:
        g.add(f"{''.join(f'[{x}]' for x in streams)}amix=inputs={n}:dropout_transition=0,volume={n}[mix]")
    return g.inputs, ";".join(g.lines), total


# ---------------------------------------------------------------- comando

def render_audio(timeline: dict, root: str, out: str, scratch: str, ffmpeg: str, ffprobe: str) -> dict:
    tl = parse_timeline(timeline)
    slots = build_slots(tl)
    inputs, fc, total = build_audio_graph(slots, root, scratch, ffprobe)
    out = os.path.abspath(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)

    mix = os.path.join(scratch, "mix.wav")
    run_ffmpeg(ffmpeg, [*inputs, "-filter_complex", fc, "-map", "[mix]", "-c:a", "pcm_f32le",
                        "-ar", str(SAMPLE_RATE), "-ac", "2", "-f", "wav", mix])

    m = _loudness(ffmpeg, mix)
    try:
        measured_i = float(m["input_i"])
    except (KeyError, ValueError):
        measured_i = float("-inf")
    fixed = (f"aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
             f"apad=whole_len={total},atrim=end_sample={total}")
    if measured_i > SILENT_I:
        af = (f"loudnorm={LOUDNORM}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
              f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:"
              f"offset={m['target_offset']}:linear=true,{fixed}")
    else:
        af = fixed
    tmp = out + ".tmp"
    run_ffmpeg(ffmpeg, ["-i", mix, "-af", af, "-c:a", "aac", "-b:a", "192k", "-ar", str(SAMPLE_RATE),
                        "-ac", "2", "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:a", "+bitexact",
                        "-f", "ipod", tmp])
    os.replace(tmp, out)
    p = probe_audio(out, ffprobe)
    expect_ms = total * 1000 / SAMPLE_RATE
    if abs(p["duration_ms"] - expect_ms) > 1024 * 1000 / SAMPLE_RATE + 1:
        raise FfmpegFailed(f"duração do áudio {p['duration_ms']} ms != esperado {expect_ms:.0f} ms")
    return {"out": out, "probe": {**p, "frames": total // SAMPLES_PER_FRAME, "fps": FPS}}


def cmd_render_audio(a, work_dir: str, scratch: str) -> dict:
    from .cli import _read_json  # evita ciclo no import

    return render_audio(_read_json(a.input), a.storage_root, a.out, scratch, a.ffmpeg, a.ffprobe)
