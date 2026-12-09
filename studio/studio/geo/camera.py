"""Câmera do globo: keyframes (centro na esfera + distância) com slerp, zoom em log e "hop"."""

import math
from dataclasses import dataclass

import numpy as np

from ..errors import Unsupported
from ..fx import easing

D0 = 3.0  # distância da câmera (raios) no zoom 1
GLOBE_FRAC = 0.44  # raio do globo no zoom 1 / min(W, H)
D_MIN, D_MAX = 1.03, D0 * 1.3


def focal(W: int, H: int) -> float:
    return GLOBE_FRAC * min(W, H) * math.sqrt(D0 * D0 - 1)


def uvec(lat: float, lon: float) -> np.ndarray:
    la, lo = math.radians(lat), math.radians(lon)
    return np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])


def latlon(v: np.ndarray) -> tuple[float, float]:
    v = v / np.linalg.norm(v)
    return math.degrees(math.asin(max(-1.0, min(1.0, v[2])))), math.degrees(math.atan2(v[1], v[0]))


def slerp(a: np.ndarray, b: np.ndarray, p: float) -> np.ndarray:
    w = math.acos(max(-1.0, min(1.0, float(a @ b))))
    if w < 1e-6:
        return a.copy()
    return (math.sin((1 - p) * w) * a + math.sin(p * w) * b) / math.sin(w)


@dataclass
class Cam:
    c: np.ndarray  # centro (vetor unitário) que fica no foco da tela
    D: float  # distância da câmera ao centro da Terra (raios)
    y: float  # altura do foco na tela (fração de H)

    def basis(self) -> np.ndarray:
        """Linhas: leste, norte, frente (para a câmera). Norte sempre para cima."""
        lat, lon = latlon(self.c)
        lat = max(-89.0, min(89.0, lat))
        la, lo = math.radians(lat), math.radians(lon)
        e = np.array([-math.sin(lo), math.cos(lo), 0.0])
        n = np.array([-math.sin(la) * math.cos(lo), -math.sin(la) * math.sin(lo), math.cos(la)])
        c = np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])
        return np.stack([e, n, c]).astype(np.float32)


class CameraPath:
    def __init__(self, keys, pack, W: int, H: int):
        self.f = focal(W, H)
        self.W, self.H = W, H
        self.keys = []
        c = D = None
        for k in keys:
            if k.ease not in easing.CATALOG:
                raise Unsupported(f"easing={k.ease}")
            if k.fit:
                feats = [i for key in k.fit for i in pack.find(key)]
                cs = pack.fit[feats, :3].astype(np.float64)
                cen = cs.sum(0)
                cen = cen / (np.linalg.norm(cen) or 1.0)
                rho = max(math.acos(max(-1.0, min(1.0, float(cen @ ci)))) + float(r)
                          for ci, r in zip(cs, pack.fit[feats, 3]))
                c, D = cen, self.dist_for(rho, k.padding)
            if k.lat is not None and k.lon is not None:
                c = uvec(k.lat, k.lon)
            if k.zoom is not None:
                D = 1 + (D0 - 1) / k.zoom
            if D is None:
                D = D0
            self.keys.append((k.t, c, D, k.y, k.ease, k.hop, k.padding))

    def dist_for(self, rho: float, pad: float) -> float:
        """Distância em que uma calota de raio angular `rho` ocupa (1-2*pad) da menor dimensão."""
        r_px = (1 - 2 * pad) * min(self.W, self.H) / 2
        rho = min(rho, 1.45)
        return min(max(math.cos(rho) + self.f * math.sin(rho) / r_px, D_MIN), D_MAX)

    def at(self, t: float) -> Cam:
        ks = self.keys
        if t <= ks[0][0] or len(ks) == 1:
            return Cam(ks[0][1], ks[0][2], ks[0][3])
        if t >= ks[-1][0]:
            return Cam(ks[-1][1], ks[-1][2], ks[-1][3])
        j = next(i for i in range(1, len(ks)) if t < ks[i][0])
        t0, c0, d0, y0, _, _, _ = ks[j - 1]
        t1, c1, d1, y1, ease, hop, pad = ks[j]
        p = easing.py(ease, (t - t0) / (t1 - t0))
        a0, a1 = math.log(d0 - 1), math.log(d1 - 1)
        a = a0 + (a1 - a0) * p
        if hop:
            w = math.acos(max(-1.0, min(1.0, float(c0 @ c1))))
            need = math.log(self.dist_for(w / 2 + 0.08, 0.1) - 1)
            mid = (a0 + a1) / 2
            if need > mid:
                a += (need - mid) * math.sin(math.pi * p)
        return Cam(slerp(c0, c1, p), 1 + math.exp(a), y0 + (y1 - y0) * p)
