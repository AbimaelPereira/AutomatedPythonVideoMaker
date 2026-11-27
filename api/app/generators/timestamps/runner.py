#!/usr/bin/env python3
"""Executado DENTRO de `api/.venv-whisper` (numpy 2 + torch + openai-whisper + kokoro).

    python runner.py transcribe '{"audio": "/x.mp3", "model": "base", "language": "pt"}'
    python runner.py kokoro     '{"text": "...", "out": "/x.wav", "voice": "pf_dora", "speed": 1.0, "lang_code": "p"}'

Imprime uma linha `__RESULT__{json}` no stdout (o resto é ruído de torch/HF).
transcribe -> {"words": [{"word","start_ms","end_ms"}]}   kokoro -> {"audio": "/x.wav", "duration_ms": N}
Só importa libs pesadas aqui; a sanitização fica no processo principal.
"""

import json
import os
import sys
import warnings

# Rodando como script, a pasta deste arquivo entra no sys.path e o `whisper.py` vizinho
# esconde o pacote openai-whisper. Remove-a antes de qualquer import pesado.
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:] = [p for p in sys.path if os.path.abspath(p or os.getcwd()) != _HERE]

warnings.filterwarnings("ignore")
PREFIX = "__RESULT__"
SAMPLE_RATE = 24000


def transcribe(p: dict) -> dict:
    import whisper

    model = whisper.load_model(p.get("model", "base"))
    res = model.transcribe(
        p["audio"], word_timestamps=True, language=p.get("language", "pt"), condition_on_previous_text=False
    )
    words = []
    for seg in res.get("segments", []):
        for w in seg.get("words", []):
            word = (w.get("word") or "").strip()
            if word:
                words.append({"word": word, "start_ms": int(w["start"] * 1000), "end_ms": int(w["end"] * 1000)})
    return {"words": words}


def kokoro(p: dict) -> dict:
    import numpy as np
    import soundfile as sf
    from kokoro import KPipeline

    pipeline = KPipeline(lang_code=p.get("lang_code", "p"))
    chunks = [
        np.asarray(a, dtype=np.float32)
        for _g, _ps, a in pipeline(p["text"], voice=p.get("voice", "pf_dora"), speed=float(p.get("speed", 1.0)))
        if a is not None and len(a)
    ]
    if not chunks:
        raise RuntimeError("Kokoro não retornou áudio")
    full = np.concatenate(chunks)
    sf.write(p["out"], full, SAMPLE_RATE)
    return {"audio": p["out"], "duration_ms": int(len(full) / SAMPLE_RATE * 1000)}


def main() -> None:
    if len(sys.argv) < 3 or sys.argv[1] not in ("transcribe", "kokoro"):
        print("uso: runner.py transcribe|kokoro '<json>'", file=sys.stderr)
        sys.exit(2)
    params = json.loads(sys.argv[2])
    out = transcribe(params) if sys.argv[1] == "transcribe" else kokoro(params)
    print(PREFIX + json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
