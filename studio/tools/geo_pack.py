"""Monta o pacote geográfico do elemento `map` (Natural Earth -> .npz). Roda uma vez, offline.

Entrada (baixar de https://github.com/nvkelso/natural-earth-vector/tree/master/geojson, domínio público):
  ne_50m_admin_0_countries.geojson        países
  ne_10m_admin_1_states_provinces.geojson estados/províncias (filtrados por --states)

Uso:
  uv run --project studio python studio/tools/geo_pack.py \
      --countries ne_50m_admin_0_countries.geojson \
      --admin1 ne_10m_admin_1_states_provinces.geojson \
      --states BRA,USA --out storage/assets/geo/world.npz

Saída: pontos na esfera unitária (x, y, z) em 2 níveis de detalhe (L0 fino, L1 grosso), anéis com
calota envolvente (culling), e por região: id, nome, pai, ponto de rótulo e "fit" (centro + raio
angular do maior polígono, para a câmera enquadrar).
Ids: país = ISO A3 ("BRA", "USA"); estado = ISO 3166-2 ("BR-SP", "US-CA").
"""

import argparse
import json
import math

import numpy as np

LEVELS = (0.02, 0.12)  # tolerância (graus) de cada nível
MAX_STEP = 1.0  # densifica arestas maiores que isso (graus) para o recorte no horizonte


def _valid(code) -> bool:
    return isinstance(code, str) and len(code) == 3 and code != "-99"


def _uvec(lonlat: np.ndarray) -> np.ndarray:
    lon, lat = np.radians(lonlat[:, 0]), np.radians(lonlat[:, 1])
    return np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], 1)


def _decimate(ring: np.ndarray, tol: float) -> np.ndarray:
    """Mantém um ponto quando ele se afasta >= tol graus do último mantido (O(n))."""
    if tol <= 0 or len(ring) < 8:
        return ring
    keep = [0]
    last = ring[0]
    for i in range(1, len(ring) - 1):
        p = ring[i]
        dlon = (p[0] - last[0]) * math.cos(math.radians(p[1]))
        if dlon * dlon + (p[1] - last[1]) ** 2 >= tol * tol:
            keep.append(i)
            last = p
    keep.append(len(ring) - 1)
    out = ring[keep]
    return out if len(out) >= 4 else ring[[0, len(ring) // 3, 2 * len(ring) // 3, len(ring) - 1]]


def _densify(v: np.ndarray) -> np.ndarray:
    out = [v[:1]]
    for a, b in zip(v[:-1], v[1:]):
        ang = math.degrees(math.acos(float(np.clip(a @ b, -1, 1))))
        n = int(ang // MAX_STEP)
        if n:
            t = np.linspace(0, 1, n + 2)[1:-1, None]
            m = a * (1 - t) + b * t
            out.append(m / np.linalg.norm(m, axis=1, keepdims=True))
        out.append(b[None])
    return np.concatenate(out)


def _area(ring: np.ndarray) -> float:
    x = ring[:, 0] * np.cos(np.radians(ring[:, 1]))
    y = ring[:, 1]
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2


def _rings(geom) -> list[np.ndarray]:
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    return [np.asarray(r, dtype=np.float64) for p in polys for r in p if len(r) >= 4]


def load(countries_path: str, admin1_path: str | None, states: set[str]) -> list[dict]:
    feats = []
    for f in json.load(open(countries_path, encoding="utf-8"))["features"]:
        p = f["properties"]
        code = next((c for c in (p.get("ISO_A3"), p.get("ISO_A3_EH"), p.get("ADM0_A3")) if _valid(c)), None)
        if not code or not f.get("geometry"):
            continue
        feats.append({
            "id": code, "a2": (p.get("ISO_A2_EH") or p.get("ISO_A2") or "")[:2].replace("-9", ""),
            "name": p.get("NAME_PT") or p.get("NAME") or code, "parent": "", "kind": 0,
            "label": (p.get("LABEL_Y", 0.0), p.get("LABEL_X", 0.0)), "rings": _rings(f["geometry"]),
        })
    if admin1_path:
        for f in json.load(open(admin1_path, encoding="utf-8"))["features"]:
            p = f["properties"]
            if p.get("adm0_a3") not in states or not f.get("geometry"):
                continue
            feats.append({
                "id": p["iso_3166_2"], "a2": "", "name": p.get("name_pt") or p.get("name"),
                "parent": p["adm0_a3"], "kind": 1,
                "label": (p.get("latitude") or 0.0, p.get("longitude") or 0.0), "rings": _rings(f["geometry"]),
            })
    return feats


def pack(feats: list[dict], out: str) -> dict:
    data: dict[str, np.ndarray] = {}
    fit = np.zeros((len(feats), 4), np.float32)
    for li, tol in enumerate(LEVELS):
        pts, off, rfeat, cap = [], [0], [], []
        for fi, f in enumerate(feats):
            for ring in f["rings"]:
                v = _densify(_uvec(_decimate(ring, tol)))
                c = v.mean(0)
                c /= np.linalg.norm(c) or 1.0
                pts.append(v.astype(np.float32))
                off.append(off[-1] + len(v))
                rfeat.append(fi)
                cap.append([*c, float((v @ c).min())])
        data[f"pts{li}"] = np.concatenate(pts)
        data[f"off{li}"] = np.asarray(off, np.int32)
        data[f"rfeat{li}"] = np.asarray(rfeat, np.int32)
        data[f"cap{li}"] = np.asarray(cap, np.float32)
    for fi, f in enumerate(feats):
        main = max(f["rings"], key=_area)
        v = _uvec(main)
        c = v.mean(0)
        c /= np.linalg.norm(c)
        fit[fi] = [*c, math.acos(float(np.clip((v @ c).min(), -1, 1)))]
    data.update(
        ids=np.asarray([f["id"] for f in feats]), a2=np.asarray([f["a2"] for f in feats]),
        names=np.asarray([f["name"] for f in feats]), parent=np.asarray([f["parent"] for f in feats]),
        kind=np.asarray([f["kind"] for f in feats], np.int8),
        label=np.asarray([f["label"] for f in feats], np.float32), fit=fit,
    )
    np.savez_compressed(out, **data)
    return {"features": len(feats), **{f"points_L{i}": int(len(data[f"pts{i}"])) for i in range(len(LEVELS))}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--countries", required=True)
    ap.add_argument("--admin1")
    ap.add_argument("--states", default="BRA,USA", help="países (ISO A3) com estados no pacote")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    feats = load(a.countries, a.admin1, {s.strip() for s in a.states.split(",") if s.strip()})
    print(json.dumps(pack(feats, a.out)))


if __name__ == "__main__":
    main()
