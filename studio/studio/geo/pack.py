"""Pacote geográfico (.npz gerado por `tools/geo_pack.py`): leitura e busca de regiões."""

import functools
import unicodedata

import numpy as np

from ..errors import InvalidInput, MissingFile

LEVEL_TOL = (0.02, 0.12)  # graus; igual a `tools/geo_pack.py:LEVELS`


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.strip().lower())
    return "".join(c for c in s if not unicodedata.combining(c))


class Level:
    def __init__(self, d, i: int):
        self.pts = d[f"pts{i}"].astype(np.float32)
        self.off = d[f"off{i}"].astype(np.int64)
        self.rfeat = d[f"rfeat{i}"]
        self.cap = d[f"cap{i}"]
        self.cap_r = np.arccos(np.clip(self.cap[:, 3], -1, 1)).astype(np.float32)
        self.starts = self.off[:-1]


class Pack:
    def __init__(self, path: str):
        try:
            d = np.load(path)
        except FileNotFoundError:
            raise MissingFile(path) from None
        except (OSError, ValueError) as e:
            raise InvalidInput(f"pacote geo inválido: {path}: {e}") from e
        self.levels = [Level(d, i) for i in range(len(LEVEL_TOL))]
        self.ids = [str(x) for x in d["ids"]]
        self.names = [str(x) for x in d["names"]]
        self.parent = [str(x) for x in d["parent"]]
        self.kind = d["kind"]
        self.label = d["label"]  # (lat, lon)
        self.fit = d["fit"]  # (x, y, z, raio angular)
        self._index: dict[str, list[int]] = {}
        for i, (fid, a2, name) in enumerate(zip(self.ids, d["a2"], self.names)):
            for k in {fid.lower(), str(a2).lower(), _norm(name)} - {""}:
                self._index.setdefault(k, []).append(i)

    def find(self, key: str) -> list[int]:
        """Id (ISO A3/A2, ISO 3166-2), `XX-*` (todos os estados do país XX) ou nome em português."""
        k = key.strip()
        if k.endswith("-*"):
            pre = k[:-1].upper()
            out = [i for i, fid in enumerate(self.ids) if fid.startswith(pre) and self.kind[i] == 1]
        else:
            out = self._index.get(k.lower()) or self._index.get(_norm(k)) or []
            # nome repetido (país e estado homônimos): prefere país
            if len(out) > 1:
                countries = [i for i in out if self.kind[i] == 0]
                out = countries[:1] or out[:1]
        if not out:
            raise InvalidInput(f"região desconhecida no mapa: {key!r}")
        return out

    def rings_of(self, feats: list[int], level: int) -> np.ndarray:
        lv = self.levels[level]
        return np.flatnonzero(np.isin(lv.rfeat, np.asarray(feats)))

    def label_latlon(self, key: str) -> tuple[float, float]:
        i = self.find(key)[0]
        return float(self.label[i][0]), float(self.label[i][1])


@functools.lru_cache(maxsize=2)
def load_pack(path: str) -> Pack:
    return Pack(path)
