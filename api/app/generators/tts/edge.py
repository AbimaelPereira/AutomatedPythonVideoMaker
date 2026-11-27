"""Edge TTS: timestamps nativos (WordBoundary)."""

import asyncio
import time


async def _synth(text: str, cfg: dict) -> tuple[bytes, list[dict]]:
    import edge_tts

    kw = {k: cfg[k] for k in ("rate", "pitch", "volume") if cfg.get(k)}
    comm = edge_tts.Communicate(text, cfg["voice"], boundary="WordBoundary", **kw)
    audio = b""
    words: list[dict] = []
    async for chunk in comm.stream():
        if chunk["type"] == "audio":
            audio += chunk["data"]
        elif chunk["type"] == "WordBoundary" and {"offset", "duration", "text"} <= chunk.keys():
            start = int(chunk["offset"] / 10000)
            words.append({"word": chunk["text"], "start_ms": start, "end_ms": start + int(chunk["duration"] / 10000)})
    words.sort(key=lambda w: w["start_ms"])
    return audio, words


def _run(text: str, cfg: dict) -> tuple[bytes, list[dict]]:
    """asyncio.run em thread própria: a thread do worker pode já ter um loop ativo (Playwright sync API)."""
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(1) as ex:
        return ex.submit(lambda: asyncio.run(_synth(text, cfg))).result()


def synthesize(text: str, cfg: dict, *, attempts: int = 4, sleep=time.sleep) -> tuple[bytes, list[dict]]:
    """O serviço às vezes responde sem áudio (transitório): tenta de novo com espera crescente."""
    for n in range(1, attempts + 1):
        try:
            audio, words = _run(text, cfg)
            if not audio or not words:
                raise ValueError("Edge TTS sem áudio/word boundaries")
            return audio, words
        except Exception:  # noqa: BLE001
            if n == attempts:
                raise
            sleep(1.5 * n)
    raise AssertionError("inalcançável")
