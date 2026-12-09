"""Renderizador do globo: um quadro BGR (numpy) por instante, só com numpy + OpenCV (sem navegador).

Projeção em perspectiva de uma esfera unitária vista de uma câmera a `D` raios do centro. Pontos atrás
do horizonte são presos ao limbo (preenchimentos fecham pela borda; contornos são cortados ali).
Ordem: fundo -> oceano -> terra -> regiões -> divisas -> luz/atmosfera -> rotas -> marcadores/rótulos.
"""

import math

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ..errors import Unsupported
from ..fx import easing
from .camera import CameraPath, uvec
from .pack import LEVEL_TOL, Pack
from .spec import MapSpec

SH = 4  # bits de subpixel do OpenCV
ONE = 1 << SH
AA = cv2.LINE_AA


def color(h: str) -> tuple[tuple[int, int, int], float]:
    h = h.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (b, g, r), (int(h[6:8], 16) / 255 if len(h) == 8 else 1.0)


def mix(a, b, k: float) -> tuple[int, int, int]:
    return tuple(int(round(x * (1 - k) + y * k)) for x, y in zip(a, b))


WHITE = (255, 255, 255)


def region_alpha(rg, t: float) -> float:
    s = t - rg.start
    if s < 0:
        return 0.0
    if rg.effect == "solid":
        a = 1.0
    elif rg.effect == "fade":
        a = min(1.0, s / rg.fade) if rg.fade > 0 else 1.0
    elif rg.effect == "blink":
        span = rg.count * rg.period
        if s < span:
            a = 0.5 - 0.5 * math.cos(2 * math.pi * s / rg.period)
        else:
            a = min(1.0, (s - span) / rg.fade) if rg.fade > 0 else 1.0
    else:  # pulse
        a = min(1.0, s / rg.fade) if rg.fade > 0 else 1.0
        a *= 0.55 + 0.45 * (0.5 + 0.5 * math.cos(2 * math.pi * s / rg.period))
    if rg.end is not None and t > rg.end:
        a *= max(0.0, 1 - (t - rg.end) / rg.fade) if rg.fade > 0 else 0.0
    return a * rg.opacity


class _Proj:
    """Projeção de um nível inteiro num quadro."""

    def __init__(self, r: "GlobeRenderer", li: int, M: np.ndarray, D: float, cx: float, cy: float):
        lv = r.pack.levels[li]
        self.lv = lv
        P = lv.pts @ M.T
        X, Y, Z = P[:, 0], P[:, 1], P[:, 2]
        self.hid = hid = Z < 1.0 / D
        k = r.f / (D - Z)
        sx, sy = cx + X * k, cy - Y * k
        if hid.any():
            Rl = r.f / math.sqrt(D * D - 1)
            q = np.maximum(np.hypot(X[hid], Y[hid]), 1e-6)
            sx[hid] = cx + Rl * X[hid] / q
            sy[hid] = cy - Rl * Y[hid] / q
        W, H = r.W, r.H
        np.clip(sx, -4 * W, 5 * W, out=sx)
        np.clip(sy, -4 * H, 5 * H, out=sy)
        self.S = np.empty((len(sx), 2), np.int32)
        self.S[:, 0] = np.rint(sx * ONE)
        self.S[:, 1] = np.rint(sy * ONE)
        st = lv.starts
        nvis = np.add.reduceat((~hid).astype(np.int32), st)
        self.full = nvis == np.diff(lv.off)
        x0, x1 = np.minimum.reduceat(sx, st), np.maximum.reduceat(sx, st)
        y0, y1 = np.minimum.reduceat(sy, st), np.maximum.reduceat(sy, st)
        self.bbox = np.stack([x0, y0, x1, y1], 1)
        self.ok = (nvis > 0) & (x1 > -2) & (x0 < W + 2) & (y1 > -2) & (y0 < H + 2) \
            & ((x1 - x0) + (y1 - y0) > 0.8)

    def pick(self, ring_mask: np.ndarray) -> np.ndarray:
        return np.flatnonzero(self.ok & ring_mask)

    def polys(self, idx: np.ndarray) -> list[np.ndarray]:
        off, S = self.lv.off, self.S
        return [S[off[i]:off[i + 1]] for i in idx]

    def strokes(self, idx: np.ndarray) -> tuple[list[np.ndarray], list[np.ndarray]]:
        """(anéis inteiros visíveis, trechos visíveis de anéis cortados pelo horizonte)."""
        off, S, hid = self.lv.off, self.S, self.hid
        closed, runs = [], []
        for i in idx:
            a, b = off[i], off[i + 1]
            if self.full[i]:
                closed.append(S[a:b])
                continue
            v = ~hid[a:b]
            d = np.diff(v.view(np.int8))
            s = list(np.flatnonzero(d == 1) + 1)
            e = list(np.flatnonzero(d == -1) + 1)
            if v[0]:
                s.insert(0, 0)
            if v[-1]:
                e.append(len(v))
            for s0, e0 in zip(s, e):
                runs.append(S[a + max(s0 - 1, 0):a + min(e0 + 1, len(v))])
        return closed, runs

    def roi(self, idx: np.ndarray, W: int, H: int, pad: int) -> tuple[int, int, int, int] | None:
        if len(idx) == 0:
            return None
        b = self.bbox[idx]
        x0 = max(0, int(b[:, 0].min()) - pad)
        y0 = max(0, int(b[:, 1].min()) - pad)
        x1 = min(W, int(math.ceil(b[:, 2].max())) + pad + 1)
        y1 = min(H, int(math.ceil(b[:, 3].max())) + pad + 1)
        return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None


def _fill(img, polys, col) -> None:
    if polys:
        cv2.fillPoly(img, polys, col, AA, SH)


_PASSES = {1: ((0, 0),), 2: ((0, 0), (9, 0), (0, 9)), 3: ((0, 0), (12, 0), (0, 12), (12, 12), (-6, 6))}


def _lines(img, polys, closed: bool, col, width: float) -> None:
    """Linha AA de 1 px desenhada em 1-5 passes deslocados (bem mais rápido que espessura > 1 com AA)."""
    if not polys:
        return
    if width > 3.5:
        cv2.polylines(img, polys, closed, col, int(round(width)), AA, SH)
        return
    for dx, dy in _PASSES[max(1, min(3, int(round(width))))]:
        ps = polys if (dx, dy) == (0, 0) else [p + np.array([dx, dy], np.int32) for p in polys]
        cv2.polylines(img, ps, closed, col, 1, AA, SH)


def _shift(polys: list[np.ndarray], x0: int, y0: int) -> list[np.ndarray]:
    o = np.array([x0 * ONE, y0 * ONE], np.int32)
    return [p - o for p in polys]


class GlobeRenderer:
    def __init__(self, spec: MapSpec, pack: Pack, font_path: str | None = None):
        self.spec, self.pack = spec, pack
        self.W, self.H = W, H = spec.width, spec.height
        self.camera = CameraPath(spec.camera, pack, W, H)
        self.f = self.camera.f
        st = spec.style
        self.lw = min(W, H) / 1080 * st.line_scale
        self.c_ocean = color(st.ocean)[0]
        self.c_land = color(st.land)[0]
        self.c_border = color(st.border)[0]
        self.c_state = color(st.state_border)[0]
        self.c_atm = np.array(color(st.atmosphere)[0], np.float32)
        self.bg = self._background()
        q = 4
        self.gx = ((np.arange(math.ceil(W / q)) + 0.5) * q).astype(np.float32)
        self.gy = ((np.arange(math.ceil(H / q)) + 0.5) * q).astype(np.float32)

        kind = pack.kind
        is_state = np.array([kind[i] == 1 and pack.parent[i] in set(st.state_borders) for i in range(len(kind))])
        self.m_country = [kind[lv.rfeat] == 0 for lv in pack.levels]
        self.m_state = [is_state[lv.rfeat] for lv in pack.levels]

        self.regions = []
        for rg in spec.regions:
            feats = sorted({i for key in rg.ids for i in pack.find(key)})
            fill, _ = color(rg.color)
            line = color(rg.outline)[0] if rg.outline else mix(fill, WHITE, 0.45)
            masks = [np.isin(lv.rfeat, feats) for lv in pack.levels]
            self.regions.append((rg, fill, line, masks))

        self.routes = []
        for rt in spec.routes:
            if rt.ease not in easing.CATALOG:
                raise Unsupported(f"easing={rt.ease}")
            self.routes.append((rt, *self._route_geom(rt)))

        self.markers = []
        for mk in spec.markers:
            lat, lon = mk.at if not isinstance(mk.at, str) else pack.label_latlon(mk.at)
            sprite = self._label(mk.label, font_path) if mk.label else None
            self.markers.append((mk, uvec(lat, lon).astype(np.float32), color(mk.color)[0], sprite))

    # ---------- preparação ----------
    def _background(self) -> np.ndarray:
        W, H = self.W, self.H
        c0 = np.array(color(self.spec.style.background[0])[0], np.float32)
        c1 = np.array(color(self.spec.style.background[1])[0], np.float32)
        y, x = np.ogrid[:H, :W]
        d = np.sqrt(((x - W / 2) / (0.75 * max(W, H))) ** 2 + ((y - H / 2) / (0.75 * max(W, H))) ** 2)
        k = np.clip(d, 0, 1)[..., None]
        bg = (c0 * (1 - k) + c1 * k).astype(np.uint8)
        if self.spec.style.stars:
            rng = np.random.default_rng(7)
            n = int(W * H / 4500)
            xs, ys = rng.uniform(0, W, n), rng.uniform(0, H, n)
            br = rng.uniform(70, 230, n)
            big = rng.random(n) < 0.08
            for x, y, b, g in zip(xs, ys, br, big):
                c = (int(b), int(b), int(min(255, b * 1.05)))
                cv2.circle(bg, (int(x * ONE), int(y * ONE)), int((1.4 if g else 0.8) * self.lw * ONE), c, -1, AA, SH)
        return bg

    def _point(self, p) -> np.ndarray:
        lat, lon = p if not isinstance(p, str) else self.pack.label_latlon(p)
        return uvec(lat, lon)

    def _route_geom(self, rt):
        vs = [self._point(p) for p in rt.points]
        pts, ground = [], [0.0]
        for a, b in zip(vs, vs[1:]):
            w = math.acos(max(-1.0, min(1.0, float(a @ b))))
            n = max(8, int(math.ceil(w * 160)))
            h = 0.03 + rt.height * w
            for k in range(n + 1):
                if pts and k == 0:
                    continue
                s = k / n
                v = a if w < 1e-6 else (math.sin((1 - s) * w) * a + math.sin(s * w) * b) / math.sin(w)
                pts.append(v * (1.003 + h * math.sin(math.pi * s)))
                if len(pts) > 1:
                    ground.append(ground[-1] + w / n)
        P = np.asarray(pts, np.float32)
        u = np.asarray(ground, np.float32)
        u /= max(float(u[-1]), 1e-9)
        return P, u

    def _label(self, text: str, font_path: str | None) -> np.ndarray:
        size = max(12, int(round(30 * self.lw)))
        try:
            font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default(size)
        except OSError:
            font = ImageFont.load_default(size)
        pad_x, pad_y = int(size * 0.6), int(size * 0.35)
        l, t, r, b = font.getbbox(text)
        w, h = r - l + 2 * pad_x, b - t + 2 * pad_y
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        bgc, bga = color(self.spec.style.label_bg)
        txc, _ = color(self.spec.style.label_text)
        d.rounded_rectangle([0, 0, w - 1, h - 1], radius=h // 2, fill=(bgc[2], bgc[1], bgc[0], int(bga * 255)))
        d.text((pad_x - l, pad_y - t), text, font=font, fill=(txc[2], txc[1], txc[0], 255))
        a = np.asarray(img)
        return np.dstack([a[..., 2], a[..., 1], a[..., 0], a[..., 3]])  # BGRA

    # ---------- quadro ----------
    def frame(self, t: float) -> np.ndarray:
        W, H, lw = self.W, self.H, self.lw
        cam = self.camera.at(t)
        M = cam.basis()
        D = cam.D
        cx, cy = W / 2, cam.y * H
        Rl = self.f / math.sqrt(D * D - 1)
        pxdeg = self.f / (D - 1) * math.pi / 180
        li = 0 if pxdeg * LEVEL_TOL[1] > 0.9 else 1
        pr = _Proj(self, li, M, D, cx, cy)

        img = self.bg.copy()
        cv2.circle(img, (int(cx * ONE), int(cy * ONE)), int(min(Rl, 8 * max(W, H)) * ONE), self.c_ocean, -1, AA, SH)
        land = pr.pick(self.m_country[li])
        _fill(img, pr.polys(land), self.c_land)

        for rg, fill, line, masks in self.regions:
            a = region_alpha(rg, t)
            if a <= 0.003:
                continue
            idx = pr.pick(masks[li])
            box = pr.roi(idx, W, H, int(4 * lw) + 2)
            if box is None:
                continue
            x0, y0, x1, y1 = box
            roi = img[y0:y1, x0:x1]
            tmp = roi.copy()
            _fill(tmp, _shift(pr.polys(idx), x0, y0), fill)
            closed, runs = pr.strokes(idx)
            th = (3 if rg.effect in ("blink", "pulse") else 2) * lw
            _lines(tmp, _shift(closed, x0, y0), True, line, th)
            _lines(tmp, _shift(runs, x0, y0), False, line, th)
            cv2.addWeighted(tmp, a, roi, 1 - a, 0, dst=roi)

        if self.m_state[li].any():
            closed, runs = pr.strokes(pr.pick(self.m_state[li]))
            _lines(img, closed, True, self.c_state, 1.0 * lw)
            _lines(img, runs, False, self.c_state, 1.0 * lw)
        closed, runs = pr.strokes(land)
        _lines(img, closed, True, self.c_border, 1.6 * lw)
        _lines(img, runs, False, self.c_border, 1.6 * lw)

        self._light(img, cx, cy, Rl)
        for rt, P, u in self.routes:
            self._route(img, rt, P, u, t, M, D, cx, cy)
        for mk in self.markers:
            self._marker(img, *mk, t, M, D, cx, cy)
        return img

    def _light(self, img: np.ndarray, cx: float, cy: float, Rl: float) -> None:
        W, H = self.W, self.H
        dx = (self.gx - cx) / Rl
        dy = (self.gy - cy) / Rl
        d2 = dy[:, None] ** 2 + dx[None, :] ** 2
        inside = d2 < 1
        d = np.sqrt(d2)
        glow_px = min(0.045 * Rl, 0.05 * min(W, H))
        halo = np.where(inside, d ** 10 * 0.42, np.exp(-(d - 1) * Rl / glow_px) * 0.55).astype(np.float32)
        add = cv2.resize((halo[..., None] * self.c_atm).astype(np.uint8), (W, H), interpolation=cv2.INTER_LINEAR)
        if self.spec.style.shading:
            nz = np.sqrt(np.clip(1 - d2, 0, 1))
            lam = np.clip(-0.45 * dx[None, :] - 0.5 * dy[:, None] + 0.74 * nz, 0, 1)
            shade = np.where(inside, 0.6 + 0.4 * lam, 1.0)
            s = (shade * 255).astype(np.uint8)
            s = cv2.resize(np.repeat(s[..., None], 3, 2), (W, H), interpolation=cv2.INTER_LINEAR)
            cv2.multiply(img, s, dst=img, scale=1 / 255)
        cv2.add(img, add, dst=img)

    def _cam_xy(self, P: np.ndarray, M, D, cx, cy):
        Q = P @ M.T
        den = np.maximum(D - Q[:, 2], 0.02)
        k = self.f / den
        sx, sy = cx + Q[:, 0] * k, cy - Q[:, 1] * k
        # oclusão: o raio câmera->ponto entra na esfera antes de chegar ao ponto?
        C = np.array([0, 0, D], np.float32)
        d = Q - C
        dd = (d * d).sum(1)
        cd = d[:, 2] * D
        disc = cd * cd - dd * (D * D - 1)
        s1 = (-cd - np.sqrt(np.maximum(disc, 0))) / np.maximum(dd, 1e-9)
        vis = ~((disc > 0) & (s1 > 1e-4) & (s1 < 1 - 1e-4))
        return sx, sy, vis

    def _route(self, img, rt, P, u, t, M, D, cx, cy) -> None:
        p = easing.py(rt.ease, (t - rt.start) / rt.duration) if t >= rt.start else 0.0
        if p <= 0:
            return
        lw, w = self.lw, rt.width * self.lw
        j = int(np.searchsorted(u, p, side="right"))
        if j < len(u):
            k = (p - u[j - 1]) / max(u[j] - u[j - 1], 1e-9)
            head = P[j - 1] * (1 - k) + P[j] * k
            part = np.vstack([P[:j], head[None]])
        else:
            part = P
        sx, sy, vis = self._cam_xy(part, M, D, cx, cy)
        S = np.stack([np.rint(np.clip(sx, -4 * self.W, 5 * self.W) * ONE),
                      np.rint(np.clip(sy, -4 * self.H, 5 * self.H) * ONE)], 1).astype(np.int32)
        runs, start = [], None
        for i, v in enumerate(vis):
            if v and start is None:
                start = i
            if (not v or i == len(vis) - 1) and start is not None:
                end = i + 1 if v else i
                if end - start >= 2:
                    runs.append(S[start:end])
                start = None
        col = color(rt.color)[0]
        if runs:
            pad = int(3 * w) + 4
            allp = np.vstack(runs) // ONE
            x0, y0 = max(0, int(allp[:, 0].min()) - pad), max(0, int(allp[:, 1].min()) - pad)
            x1, y1 = min(self.W, int(allp[:, 0].max()) + pad), min(self.H, int(allp[:, 1].max()) + pad)
            if x1 > x0 and y1 > y0:
                roi = img[y0:y1, x0:x1]
                tmp = roi.copy()
                cv2.polylines(tmp, _shift(runs, x0, y0), False, col, max(2, int(round(w * 3.2))), AA, SH)
                cv2.addWeighted(tmp, 0.3, roi, 0.7, 0, dst=roi)
            cv2.polylines(img, runs, False, col, max(1, int(round(w))), AA, SH)
            cv2.polylines(img, runs, False, mix(col, WHITE, 0.55), max(1, int(round(w / 3))), AA, SH)
        ac = color(rt.arrow_color)[0]
        if rt.arrow and vis[-1] and len(part) >= 2:
            self._arrow(img, part, len(part) - 1, sx, sy, 3.4 * w, 1.7 * w, ac, col)
        if rt.flow and p >= 1:
            sxa, sya, va = self._cam_xy(P, M, D, cx, cy)
            for kf in range(5):
                q = ((t - rt.start - rt.duration) * 0.22 + kf / 5) % 1
                uu = 0.04 + q * 0.84
                i = int(np.searchsorted(u, uu))
                if 1 <= i < len(P) and va[i] and va[i - 1]:
                    sc = 0.45 + 0.55 * math.sin(math.pi * q)
                    self._arrow(img, P, i, sxa, sya, 2.2 * w * sc, 1.2 * w * sc, ac, None)

    def _arrow(self, img, P, i, sx, sy, L, hw, fill, edge) -> None:
        j = max(0, i - 3)
        vx, vy = sx[i] - sx[j], sy[i] - sy[j]
        n = math.hypot(vx, vy)
        if n < 1e-3:
            return
        vx, vy = vx / n, vy / n
        tip = (sx[i], sy[i])
        bx, by = tip[0] - vx * L, tip[1] - vy * L
        tri = np.array([[tip[0], tip[1]], [bx - vy * hw, by + vx * hw], [bx + vx * L * 0.28, by + vy * L * 0.28],
                        [bx + vy * hw, by - vx * hw]])
        pts = np.rint(tri * ONE).astype(np.int32)
        cv2.fillPoly(img, [pts], fill, AA, SH)
        if edge is not None:
            cv2.polylines(img, [pts], True, edge, max(1, int(round(self.lw))), AA, SH)

    def _marker(self, img, mk, v, col, sprite, t, M, D, cx, cy) -> None:
        if t < mk.start or (mk.end is not None and t > mk.end):
            return
        Q = M @ v
        if Q[2] < 1.0 / D + 0.02:
            return
        k = self.f / (D - Q[2])
        x, y = cx + Q[0] * k, cy - Q[1] * k
        lw = self.lw
        a_in = min(1.0, (t - mk.start) / 0.3)
        R = int(60 * lw) + 4
        x0, y0, x1, y1 = max(0, int(x) - R), max(0, int(y) - R), min(self.W, int(x) + R), min(self.H, int(y) + R)
        if x1 > x0 and y1 > y0:
            roi = img[y0:y1, x0:x1]
            c = (int((x - x0) * ONE), int((y - y0) * ONE))
            if mk.pulse:
                ph = ((t - mk.start) / 1.6) % 1
                tmp = roi.copy()
                cv2.circle(tmp, c, int((10 + 40 * ph) * lw * ONE), col, max(1, int(round(3 * lw))), AA, SH)
                a = a_in * (1 - ph)
                cv2.addWeighted(tmp, a, roi, 1 - a, 0, dst=roi)
            tmp = roi.copy()
            cv2.circle(tmp, c, int(11 * lw * ONE), col, -1, AA, SH)
            cv2.circle(tmp, c, int(6 * lw * ONE), WHITE, -1, AA, SH)
            cv2.addWeighted(tmp, a_in, roi, 1 - a_in, 0, dst=roi)
        if sprite is not None:
            h, w = sprite.shape[:2]
            lx, ly = int(x + 20 * lw), int(y - h / 2)
            sx0, sy0 = max(0, -lx), max(0, -ly)
            ex, ey = min(w, self.W - lx), min(h, self.H - ly)
            if ex > sx0 and ey > sy0:
                sp = sprite[sy0:ey, sx0:ex]
                roi = img[ly + sy0:ly + ey, lx + sx0:lx + ex]
                al = sp[..., 3:4].astype(np.float32) * (a_in / 255)
                roi[:] = (sp[..., :3] * al + roi * (1 - al)).astype(np.uint8)
