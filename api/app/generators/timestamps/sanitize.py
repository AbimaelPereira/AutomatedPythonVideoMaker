"""Limpa os word boundaries do Whisper contra o texto que foi falado.

O Whisper alucina no fim de áudios TTS curtos (repete as primeiras palavras do texto). Como o TTS
fala exatamente o `text`, a transcrição é alinhada a ele e o que não casa é descartado.
Só stdlib. Entrada/saída: `[{word, start_ms, end_ms}]`.
"""

import re
import unicodedata
from difflib import SequenceMatcher

_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)


def normalize_token(token: str) -> str:
    token = unicodedata.normalize("NFD", token or "")
    token = "".join(c for c in token if unicodedata.category(c) != "Mn")
    return _PUNCT_RE.sub("", token).lower().strip()


def _is_latin(word: str) -> bool:
    return all(ord(c) < 0x300 or c.isspace() or not c.isalpha() for c in word)


def filter_timestamps(words: list[dict], audio_duration_ms: int) -> list[dict]:
    """Remove tempos impossíveis; sobreposição pequena só empurra o start para o fim do anterior."""
    limit = audio_duration_ms + 100
    out: list[dict] = []
    prev_end = -1
    for w in sorted(words, key=lambda x: x["start_ms"]):
        if w["start_ms"] < 0 or w["end_ms"] <= w["start_ms"]:
            continue
        if w["start_ms"] >= limit:
            break
        if not _is_latin(w["word"]):
            continue
        w = dict(w)
        if w["start_ms"] < prev_end:
            w["start_ms"] = prev_end
        if w["end_ms"] <= w["start_ms"]:
            continue
        out.append(w)
        prev_end = w["end_ms"]
    return out


def _spread(words: list[str], start: int, end: int) -> list[dict]:
    weights = [max(1, len(normalize_token(w))) for w in words]
    total = float(sum(weights))
    out, t = [], float(start)
    for w, wt in zip(words, weights):
        dur = (end - start) * wt / total
        out.append({"word": w, "start_ms": int(round(t)), "end_ms": int(round(t + dur))})
        t += dur
    return out


def align_to_text(words: list[dict], text: str) -> list[dict]:
    """Mantém só o que casa, em ordem, com as palavras de `text` (grafia do texto original)."""
    expected = (text or "").split()
    if not expected or not words:
        return words
    exp_norm = [normalize_token(w) for w in expected]
    got_norm = [normalize_token(w["word"]) for w in words]
    aligned: list[dict] = []
    matched = 0
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, exp_norm, got_norm, autojunk=False).get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                wb = dict(words[j1 + k])
                wb["word"] = expected[i1 + k]
                aligned.append(wb)
            matched += i2 - i1
        elif tag == "replace":
            aligned.extend(_spread(expected[i1:i2], words[j1]["start_ms"], words[j2 - 1]["end_ms"]))
        # insert = alucinação (descarta); delete = sem tempo (não inventa)
    reference = min(len(expected), len(words))
    if reference and matched < reference * 0.5:
        return words  # texto não descreve o áudio: transcrição crua é melhor que nada
    return aligned


def sanitize(words: list[dict], text: str, audio_duration_ms: int) -> list[dict]:
    if not words:
        return []
    return align_to_text(filter_timestamps(words, audio_duration_ms), text)
