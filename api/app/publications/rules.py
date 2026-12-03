"""Regras puras de publicação (formato do conteúdo x rede). Sem banco."""

CAROUSEL = (2, 10)


def format_error(network: str, media_type: str | None, content_type: str, n_scenes: int) -> str | None:
    if network == "youtube":
        return None if content_type == "video" else "youtube exige conteúdo type=video"
    if media_type == "reels":
        return None if content_type == "video" else "instagram reels exige conteúdo type=video"
    if media_type == "story":
        return None if content_type == "video" or n_scenes == 1 else "instagram story de imagem exige exatamente 1 cena"
    if content_type != "image":
        return f"instagram {media_type} exige conteúdo type=image"
    if media_type == "image":
        return None if n_scenes == 1 else "instagram image exige exatamente 1 cena"
    lo, hi = CAROUSEL
    return None if lo <= n_scenes <= hi else f"instagram carousel exige de {lo} a {hi} cenas"
