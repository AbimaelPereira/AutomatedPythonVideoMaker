"""Consultas do YouTube Analytics por vídeo e conversão das respostas. Sem banco.

Totais base e monetários são consultas separadas (monetário vazio = `rows: []` = sem monetização).
Cada breakdown é uma consulta com `dimensions`; as linhas viram lista de dicts com as chaves de `BREAKDOWNS`."""

from datetime import date
from decimal import Decimal
from typing import Any

from app.core.external import ExternalError
from app.core.google import YouTube

SHORT_MAX_S = 180
RETENTION_POINTS = 100
SEARCH_TERMS_MAX = 25

BASE_METRICS = {
    "views": "views", "engagedViews": "engaged_views", "redViews": "red_views", "likes": "likes",
    "dislikes": "dislikes", "comments": "comments", "shares": "shares",
    "estimatedMinutesWatched": "estimated_minutes_watched", "averageViewDuration": "average_view_duration_s",
    "averageViewPercentage": "average_view_percentage", "subscribersGained": "subscribers_gained",
    "subscribersLost": "subscribers_lost", "videosAddedToPlaylists": "videos_added_to_playlists",
}
MONETARY_METRICS = {
    "estimatedRevenue": "estimated_revenue", "estimatedAdRevenue": "estimated_ad_revenue",
    "grossRevenue": "gross_revenue", "cpm": "cpm", "playbackBasedCpm": "playback_based_cpm",
    "adImpressions": "ad_impressions", "monetizedPlaybacks": "monetized_playbacks",
}
NUMERIC_COLUMNS = {
    "estimated_minutes_watched", "average_view_duration_s", "average_view_percentage", "estimated_revenue",
    "estimated_ad_revenue", "gross_revenue", "cpm", "playback_based_cpm",
}

# name: (dimensions, metrics, filtro extra, sort, maxResults, renomeio das colunas, limite de linhas)
BREAKDOWNS: dict[str, dict[str, Any]] = {
    "retention": {"dimensions": "elapsedVideoTimeRatio", "metrics": "audienceWatchRatio,relativeRetentionPerformance",
                  "rename": {"elapsedVideoTimeRatio": "ratio", "audienceWatchRatio": "audience_watch_ratio",
                             "relativeRetentionPerformance": "relative_retention_performance"},
                  "limit": RETENTION_POINTS},
    "traffic_sources": {"dimensions": "insightTrafficSourceType", "metrics": "views,estimatedMinutesWatched",
                        "rename": {"insightTrafficSourceType": "type", "estimatedMinutesWatched": "estimated_minutes_watched"}},
    "search_terms": {"dimensions": "insightTrafficSourceDetail", "metrics": "views,estimatedMinutesWatched",
                     "extra_filter": "insightTrafficSourceType==YT_SEARCH", "sort": "-views",
                     "rename": {"insightTrafficSourceDetail": "term", "estimatedMinutesWatched": "estimated_minutes_watched"},
                     "limit": SEARCH_TERMS_MAX},
    "countries": {"dimensions": "country", "metrics": "views,averageViewPercentage", "sort": "-views",
                  "rename": {"averageViewPercentage": "average_view_percentage"}},
    "age_gender": {"dimensions": "ageGroup,gender", "metrics": "viewerPercentage",
                   "rename": {"ageGroup": "age_group", "viewerPercentage": "viewer_percentage"}},
    "devices": {"dimensions": "deviceType", "metrics": "views,estimatedMinutesWatched",
                "rename": {"deviceType": "device", "estimatedMinutesWatched": "estimated_minutes_watched"}},
    "playback_locations": {"dimensions": "insightPlaybackLocationType", "metrics": "views,estimatedMinutesWatched",
                           "rename": {"insightPlaybackLocationType": "location",
                                      "estimatedMinutesWatched": "estimated_minutes_watched"}},
    "subscribed_status": {"dimensions": "subscribedStatus", "metrics": "views,averageViewPercentage",
                          "rename": {"subscribedStatus": "status", "averageViewPercentage": "average_view_percentage"}},
    "sharing_services": {"dimensions": "sharingService", "metrics": "shares",
                         "rename": {"sharingService": "service"}},
}


def window(published: date, today: date) -> dict[str, str]:
    return {"startDate": published.isoformat(), "endDate": today.isoformat()}


def _filter(video_id: str, extra: str | None = None) -> str:
    return f"video=={video_id}" + (f";{extra}" if extra else "")


def _rows(resp: dict, rename: dict[str, str]) -> list[dict]:
    names = [h["name"] for h in resp.get("columnHeaders", [])]
    keys = [rename.get(n, n) for n in names]
    return [dict(zip(keys, row)) for row in resp.get("rows", [])]


def _scalar(resp: dict, mapping: dict[str, str]) -> dict[str, Any]:
    """Consulta sem dimensão: uma linha (ou nenhuma -> todas None)."""
    names = [h["name"] for h in resp.get("columnHeaders", [])]
    row = resp["rows"][0] if resp.get("rows") else [None] * len(names)
    out = {}
    for name, value in zip(names, row):
        col = mapping[name]
        out[col] = None if value is None else (Decimal(str(value)) if col in NUMERIC_COLUMNS else value)
    return out


def collect(api: YouTube, token: str, video_id: str, published: date, today: date,
            duration_s: int) -> dict[str, Any]:
    """Todas as colunas de stats de um vídeo. Lança a exceção da API (quem chama decide o erro)."""
    win = window(published, today)
    base = api.analytics_report(token, {**win, "metrics": ",".join(BASE_METRICS),
                                        "filters": _filter(video_id)})
    try:
        money = api.analytics_report(token, {**win, "metrics": ",".join(MONETARY_METRICS),
                                             "filters": _filter(video_id)})
    except ExternalError as e:
        if e.status == 401:
            raise
        money = None  # sem escopo monetário ou erro pontual: grava as base e os campos monetários como NULL
    data: dict[str, Any] = {
        "duration_s": duration_s,
        "format": "short" if duration_s <= SHORT_MAX_S else "long",
        **_scalar(base, BASE_METRICS),
        **(_scalar(money, MONETARY_METRICS) if money is not None else dict.fromkeys(MONETARY_METRICS.values())),
    }
    breakdowns = {}
    for name, spec in BREAKDOWNS.items():
        params = {**win, "dimensions": spec["dimensions"], "metrics": spec["metrics"],
                  "filters": _filter(video_id, spec.get("extra_filter"))}
        if "sort" in spec:
            params["sort"] = spec["sort"]
        if "limit" in spec:
            params["maxResults"] = spec["limit"]
        try:
            rows = _rows(api.analytics_report(token, params), spec["rename"])
        except ExternalError as e:
            if e.status in (401, 403):
                raise
            breakdowns[name] = None  # o YouTube às vezes falha num detalhamento (ex.: 500): perde só ele
            continue
        breakdowns[name] = rows[: spec.get("limit", len(rows))]
    data["breakdowns"] = breakdowns
    return data
