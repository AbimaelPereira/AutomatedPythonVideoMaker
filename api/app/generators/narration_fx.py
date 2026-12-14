"""Pós-processamento da narração: corte de silêncios + efeito de voz (ffmpeg) e remap das palavras. Funções puras (`speech_intervals`,
`build_kept`, `remap_words`, `resolve`) não precisam de ffmpeg.
"""

import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from app.contents.defaults import COMPRESSOR_DEFAULTS, DEFAULT_SILENCE_PRESET, SILENCE_PRESETS
from app.generators import media_probe

SAMPLE_RATE = 48000
FAKE_CUT_MS = 200  # modo fake: silêncio simulado (no meio da fala)
FFMPEG_TIMEOUT_S = 300

Kept = list[tuple[int, int, int]]  # (src_start_ms, src_end_ms, dst_start_ms)


# ---------- config ----------


def resolve(fx: dict | None) -> dict[str, Any]:
    """`narration_fx` mesclado -> `{silence, pitch, compressor, layers}`; `layers` = lista normalizada ou None."""
    fx = fx or {}
    silence = None
    sr = fx.get("silence_removal")
    if sr is not None:
        base = SILENCE_PRESETS[sr.get("preset") or DEFAULT_SILENCE_PRESET]
        silence = {k: (sr[k] if sr.get(k) is not None else v) for k, v in base.items()}
    pitch = comp = layers = None
    vf = fx.get("voice_fx")
    if vf:
        p = vf.get("pitch_shift")
        pitch = float(p) if p is not None and abs(float(p) - 1.0) > 1e-9 else None
        c = vf.get("compressor")
        if c is not None:
            c = {"ratio": c} if not isinstance(c, dict) else c
            comp = {k: (c[k] if c.get(k) is not None else v) for k, v in COMPRESSOR_DEFAULTS.items()}
        layers = [
            {"pitch_shift": float(l.get("pitch_shift") if l.get("pitch_shift") is not None else 1.0),
             "gain": float(l["gain"])}
            for l in (vf.get("layers") or []) if float(l["gain"]) > 0
        ] or None
    return {"silence": silence, "pitch": pitch, "compressor": comp, "layers": layers}


def is_active(cfg: dict[str, Any]) -> bool:
    return bool(cfg["silence"] or cfg["pitch"] or cfg["compressor"] or cfg["layers"])


# ---------- funções puras ----------


def speech_intervals(silences: list[tuple[float, float]], dur_ms: int, keep_ms: int) -> list[tuple[int, int]]:
    """Complemento dos silêncios (s) em [0, dur_ms], cada trecho expandido `keep_ms` e sem sobreposição."""
    speech: list[tuple[int, int]] = []
    pos = 0
    for s, e in sorted(silences):
        s_ms, e_ms = int(round(s * 1000)), int(round(e * 1000))
        if s_ms > pos:
            speech.append((pos, s_ms))
        pos = max(pos, e_ms)
    if pos < dur_ms:
        speech.append((pos, dur_ms))
    out: list[tuple[int, int]] = []
    for a, b in speech:
        a, b = max(0, a - keep_ms), min(dur_ms, b + keep_ms)
        if b <= a:
            continue
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def build_kept(intervals: list[tuple[int, int]]) -> Kept:
    kept: Kept = []
    dst = 0
    for a, b in intervals:
        kept.append((a, b, dst))
        dst += b - a
    return kept


def kept_duration(kept: Kept) -> int:
    return sum(b - a for a, b, _ in kept)


def remap_words(words: list[dict], kept: Kept, duration_final_ms: int) -> list[dict]:
    """Move `start_ms`/`end_ms` do áudio original para o áudio cortado.

    Palavra num corte: `start_ms` vai para o início do trecho seguinte, `end_ms` para o fim do anterior.
    `start_ms` não decresce, `end_ms >= start_ms + 1`, `end_ms <= duration_final_ms`.
    """
    final = max(1, int(duration_final_ms))

    def map_start(t: int) -> int:
        for s, e, d in kept:
            if t < e:
                return d + (t - s) if t >= s else d
        return final

    def map_end(t: int) -> int:
        for s, e, d in reversed(kept):
            if t > s:
                return d + (min(t, e) - s)
        return 0

    out: list[dict] = []
    prev = 0
    for w in words:
        st = min(max(map_start(int(w["start_ms"])), prev, 0), final - 1)
        en = min(max(map_end(int(w["end_ms"])), st + 1), final)
        prev = st
        out.append({**w, "start_ms": st, "end_ms": en})
    return out


def pitch_filter(f: float) -> str:
    """`asetrate` muda tom+duração; `atempo` (encadeado em 0.5..2.0) devolve a duração."""
    tempo, chain = 1.0 / f, []
    while tempo < 0.5 - 1e-9:
        chain.append(0.5)
        tempo /= 0.5
    while tempo > 2.0 + 1e-9:
        chain.append(2.0)
        tempo /= 2.0
    chain.append(tempo)
    at = ",".join(f"atempo={t:.6f}" for t in chain)
    return f"aresample={SAMPLE_RATE},asetrate={SAMPLE_RATE}*{f:.6f},aresample={SAMPLE_RATE},{at}"


def compressor_filter(c: dict) -> str:
    makeup = 10 ** (float(c["makeup_db"]) / 20)
    return (f"acompressor=threshold={c['threshold_db']}dB:ratio={c['ratio']}:"
            f"attack={c['attack_ms']}:release={c['release_ms']}:makeup={makeup:.4f}")


def voice_filters(pitch: float | None, compressor: dict | None) -> str:
    parts = []
    if pitch:
        parts.append(pitch_filter(pitch))
    if compressor:
        parts.append(compressor_filter(compressor))
    return ",".join(parts)


def voice_graph(pitch: float | None, compressor: dict | None, layers: list[dict], duration_ms: int) -> str:
    """filter_complex: voz principal (pitch só nela) + camadas (pitch próprio, volume=gain) -> amix -> compressor.

    Cada perna recebe `apad` e o mix é cortado em `duration_ms` (`atrim`): `amix duration=first` encurtava ~30 ms
    por latência do atempo. `amix normalize=0`: sem limitador, soma acima de 1.0 satura no s16 sem compressor (documentado).
    """
    n = len(layers)
    labels = "".join(f"[s{i}]" for i in range(n + 1))
    parts = [f"[0:a]asplit={n + 1}{labels}"]
    parts.append(f"[s0]{pitch_filter(pitch) if pitch else 'anull'},apad[m]")
    for i, layer in enumerate(layers, start=1):
        chain = pitch_filter(layer["pitch_shift"]) if abs(layer["pitch_shift"] - 1.0) > 1e-9 else "anull"
        parts.append(f"[s{i}]{chain},volume={layer['gain']:.4f},apad[l{i}]")
    mix_in = "[m]" + "".join(f"[l{i}]" for i in range(1, n + 1))
    parts.append(f"{mix_in}amix=inputs={n + 1}:normalize=0:duration=longest,"
                 f"atrim=duration={duration_ms / 1000:.3f},asetpts=PTS-STARTPTS"
                 + (f"[mix];[mix]{compressor_filter(compressor)}[out]" if compressor else "[out]"))
    return ";".join(parts)


# ---------- ffmpeg ----------


def _ffmpeg(args: list[str]) -> str:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", *args],
                         capture_output=True, text=True, timeout=FFMPEG_TIMEOUT_S)
    if out.returncode != 0:
        raise RuntimeError(f"ffmpeg falhou: {out.stderr.strip()[-400:]}")
    return out.stderr


def detect_speech(src: Path | str, dur_ms: int, threshold_db: float, min_silence_ms: int,
                  keep_silence_ms: int) -> list[tuple[int, int]]:
    """Trechos de fala (ms) via `silencedetect`. Vazio = nenhuma fala detectada."""
    log = _ffmpeg(["-i", str(src), "-af", f"silencedetect=noise={threshold_db}dB:d={min_silence_ms / 1000}",
                   "-f", "null", "-"])
    silences: list[tuple[float, float]] = []
    start: float | None = None
    for m in re.finditer(r"silence_(start|end): (-?[0-9.]+)", log):
        v = float(m.group(2))
        if m.group(1) == "start":
            start = max(0.0, v)
        elif start is not None:
            silences.append((start, v))
            start = None
    if start is not None:  # silêncio até o fim do arquivo
        silences.append((start, dur_ms / 1000))
    return speech_intervals(silences, dur_ms, keep_silence_ms)


def remove_silence(src: Path | str, dst: Path | str, dur_ms: int, silence: dict) -> Kept:
    """Grava `dst` (WAV 48 kHz mono) sem os silêncios; devolve `kept`. Sem fala/sem silêncio: áudio inteiro."""
    intervals = detect_speech(src, dur_ms, silence["threshold_db"], silence["min_silence_ms"],
                              silence["keep_silence_ms"])
    if not intervals:
        intervals = [(0, dur_ms)]
    kept = build_kept(intervals)
    parts = [f"[0:a]atrim=start={a / 1000:.3f}:end={b / 1000:.3f},asetpts=PTS-STARTPTS[s{i}]"
             for i, (a, b, _) in enumerate(kept)]
    cat = "".join(f"[s{i}]" for i in range(len(kept)))
    graph = ";".join([*parts, f"{cat}concat=n={len(kept)}:v=0:a=1,aresample={SAMPLE_RATE}[out]"])
    _ffmpeg(["-i", str(src), "-filter_complex", graph, "-map", "[out]", "-ac", "1", "-ar", str(SAMPLE_RATE),
             "-c:a", "pcm_s16le", str(dst)])
    return kept


def voice_fx(src: Path | str, dst: Path | str, pitch: float | None, compressor: dict | None,
             layers: list[dict] | None = None) -> None:
    """Pitch + compressor (+ camadas via filter_complex), saída WAV 48 kHz mono."""
    out = ["-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(dst)]
    if layers:
        graph = voice_graph(pitch, compressor, layers, media_probe.duration_ms(src))
        _ffmpeg(["-i", str(src), "-filter_complex", graph, "-map", "[out]", *out])
    else:
        _ffmpeg(["-i", str(src), "-af", voice_filters(pitch, compressor), *out])


def to_wav(src: Path | str, dst: Path | str) -> None:
    _ffmpeg(["-i", str(src), "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(dst)])


# ---------- orquestração ----------


def process(src: Path, dur_ms: int, cfg: dict[str, Any], fake: bool, src_bytes: bytes | None = None
            ) -> tuple[bytes, int, Kept | None]:
    """Aplica silêncio -> voz. `(wav_bytes, duration_final_ms, kept|None)`; kept None = sem corte.

    `fake`: sem ffmpeg; corta `FAKE_CUT_MS` no meio e copia os bytes (`src_bytes`).
    """
    if fake:
        data = src_bytes if src_bytes is not None else src.read_bytes()
        if cfg["silence"] and dur_ms >= 2 * FAKE_CUT_MS:
            mid = dur_ms // 2
            kept = build_kept([(0, mid - FAKE_CUT_MS // 2), (mid + FAKE_CUT_MS // 2, dur_ms)])
            return data, kept_duration(kept), kept
        return data, dur_ms, None
    with tempfile.TemporaryDirectory(prefix="narration-fx-") as tmp:
        cur, kept = src, None
        if cfg["silence"]:
            cut = Path(tmp) / "cut.wav"
            kept = remove_silence(cur, cut, dur_ms, cfg["silence"])
            cur = cut
        if cfg["pitch"] or cfg["compressor"] or cfg["layers"]:
            fxp = Path(tmp) / "fx.wav"
            voice_fx(cur, fxp, cfg["pitch"], cfg["compressor"], cfg["layers"])
            cur = fxp
        if cur == src:  # nada a fazer além de normalizar o formato
            raise ValueError("process sem passo ativo")
        if kept is not None and kept_duration(kept) == dur_ms and len(kept) == 1:
            kept = None  # nada cortado
        final = media_probe.duration_ms(cur)
        return cur.read_bytes(), final, kept
