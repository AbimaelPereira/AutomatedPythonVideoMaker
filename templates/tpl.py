"""Ferramentas de template de cena. Uso: uv run --project studio python templates/tpl.py <cmd>

check [id ...|--all] [--quick]  valida no tema default (estrutura, geometria x textos, movimento, contraste, schema da API)
sheet <id> [--theme T] [--boxes]
                                folha de contato PNG em templates/out/<id>/sheet.png (padrão: default)
video <id> [--theme T] [--variant V] [--duration S]
                                mp4 de prova em templates/out/<id>/<tema>[_<variante>[_<S>s]].mp4
request <id> --theme T --content c.json [--kind K] [--ajustes a.json] [--pure]
                                gera o corpo do POST /contents; valida o pedido final
catalog                         regrava templates/catalog.json
Temas vêm de app_brands.theme (load_theme); `prova` é de código.
"""

import argparse
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import movement  # noqa: E402

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
LIB = ROOT / "library"
OUT = ROOT / "out"
STUDIO = str(Path(sys.executable).parent / "studio")

CANVAS = {"9:16": (1080, 1920)}
SAFE = {"9:16": {"top": 140, "bottom": 340, "side": 72}}
BRAND_H = 120  # faixa do topo da safe area reservada às camadas do tema
MIN_FONT = 30
MIN_GAP = 16
TEXT_TYPES = ("text_box", "text_reveal")
TYPES = {"video": ("text_box", "text_reveal", "highlight", "image", "progress_bar", "icon", "html", "counter"),
         "image": ("text_box", "highlight", "image", "icon", "html")}
GRAPHICS = ("icon", "html")
ASPECTS = {"1:1": (900, 900), "4:5": (800, 1000), "16:9": (1280, 720), "9:16": (1080, 1920), "3:4": (900, 1200)}
LONG_WORD = "Inconstitucionalissimamente"
NARRATION = "Esta é uma narração de exemplo para reservar o espaço da legenda"
WORD_MS = 509  # ritmo da narração de exemplo (11 palavras numa cena de 6 s)
VARIANTS = ("typical", "min", "max", "long_word", "caps")
QUICK_VARIANTS = ("typical", "max")  # `check --quick`
WORKERS = min(4, os.cpu_count() or 1)
# `direction.feeling`: chaves da tabela "Sentimento -> movimento" de template-motion/references/direcao.md
FEELINGS = ("impacto", "urgencia", "confianca", "curiosidade", "calma", "tristeza", "conquista")
TOKEN = re.compile(r"\{\{\s*([a-z]+)\.([a-z0-9_]+)\s*\}\}")
META = ("id", "allow_overlap", "bleed", "when", "html_file", "only", "optional", "swap")
SWAP_PAPERS = ("fg", "accent", "alert", "warn")  # papéis que `swap` pode trocar (BrandTheme: bg/surface)
ADD_TYPES = {"remote_asset": ("slug", "aspect"), "image": ("source", "aspect"), "icon": ("name", "color", "size")}
AJUSTES = ("paper", "off", "add")
# tema `prova` (validação de movimento): fixo em código; demais temas vêm do banco
PROVA_THEME = {
    "colors": {"bg": "#101070", "surface": "#000000", "fg": "#FFFFFF", "muted": "#00FFFF", "accent": "#FF40FF",
               "on_accent": "#000000"},
    "fonts": {"title": "assets/fonts/Montserrat/Montserrat-ExtraBold.ttf",
              "body": "assets/fonts/Poppins/Poppins-Medium.ttf", "label": "assets/fonts/Poppins/Poppins-Bold.ttf"},
    "values": {"ease": "out_quart", "ease_exit": "in_quart", "ease_move": "in_out_quart",
               "dur_fast": 0.25, "dur_normal": 0.4, "dur_slow": 0.6, "handle": "@canal"},
    "subtitle": {"font": "assets/fonts/Poppins/Poppins-Medium.ttf", "font_size": 58, "color": "#FFFFFF",
                 "highlight_color": "#00FF00", "stroke_color": "#101010", "stroke_width": 4, "style": "classic",
                 "max_words": 3},
    "extras": [{"id": "brand_handle", "type": "text_box", "text": "@canal", "font": "{{fonts.label}}",
                "font_size": 34, "min_font_size": 30, "max_lines": 1, "max_height": 100,
                "color": "{{colors.muted}}", "padding": 12, "placement": {"anchor": ["center", 20]}}],
}
# valida no python da api (BrandTheme + token_scope, como app/brands/theme.py); com "raw" não lê o banco
THEME_CODE = """import json,sys
from pydantic import ValidationError
from app.brands.theme import BrandTheme, token_scope
req=json.load(sys.stdin)
raw=req.get("raw")
if raw is None:
    from sqlalchemy import select
    from app.core.db import SessionLocal
    from app.brands.models import Brand
    with SessionLocal() as s:
        raw=s.execute(select(Brand.theme).where(Brand.slug==req["slug"], Brand.is_active.is_(True))).scalar()
    if raw is None:
        print(json.dumps({"error": "marca sem tema: "+req["slug"]})); sys.exit(0)
try:
    t=BrandTheme.model_validate(raw)
except ValidationError as e:
    print(json.dumps({"error": "tema inválido: "+str(e)[:400]})); sys.exit(0)
print(json.dumps({"theme": raw, "scope": token_scope(t)}))
"""
REMOTE_CODE = """import json,sys
from app.core.db import SessionLocal
from app.remote_assets.service import slug_has_media
slugs=json.load(sys.stdin)
with SessionLocal() as s:
    print(json.dumps([x for x in slugs if not slug_has_media(s, x)]))
"""


class TemplateError(Exception):
    pass


# ---------- carga e tokens ----------

def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise TemplateError(f"{path}: {e}") from e


def template_paths() -> dict[str, Path]:
    return {p.stem: p for p in sorted(LIB.glob("*/*.json"))}


def load_template(tid: str) -> dict:
    paths = template_paths()
    if tid not in paths:
        raise TemplateError(f"template desconhecido: {tid} (há: {', '.join(paths) or 'nenhum'})")
    return load_json(paths[tid])


def html_source(name: str) -> str:
    path = next(iter(LIB.glob(f"*/{name}")), None)
    if path is None or Path(name).name != name:
        raise TemplateError(f"html_file não encontrado: {name}")
    return path.read_text(encoding="utf-8")


def fill_html(node: dict, tpl: dict, content: dict, scope: dict) -> dict:
    """Preenche um nó `html` (elemento ou fundo): o arquivo entra cru; valores só via `data`."""
    data = {k: v for k, v in node.get("data", {}).items()
            if not (isinstance(v, str) and (m := TOKEN.fullmatch(v)) and m.group(1) == "slot"
                    and m.group(2) in tpl["slots"] and m.group(2) not in content)}
    out = fill({k: v for k, v in node.items() if k not in ("data", "html_file")}, scope)
    out["data"] = {"colors": scope["colors"], "fonts": scope["fonts"]} | fill(data, scope)
    out["html"] = html_source(node["html_file"])
    return out


def api_run(code: str, payload) -> object:
    """Roda `code` no python da api (usa o venv dela). stdout: última linha em JSON."""
    p = subprocess.run(["uv", "run", "--quiet", "--project", str(REPO / "api"), "python", "-c", code], cwd=REPO / "api",
                       input=json.dumps(payload), capture_output=True, text=True)
    if p.returncode != 0:
        raise TemplateError(f"não foi possível falar com a API: {p.stderr[-400:]}")
    return json.loads(p.stdout.strip().splitlines()[-1])


def load_theme(slug: str) -> dict:
    """Única porta de leitura de tema. `prova`: de código. Demais: `app_brands.theme` da marca ativa.
    Retorna o dict do tema com `id` e `_scope` (tokens, como `token_scope` da api)."""
    out = api_run(THEME_CODE, {"raw": PROVA_THEME} if slug == "prova" else {"slug": slug})
    if "error" in out:
        raise TemplateError(out["error"])
    return out["theme"] | {"id": slug, "_scope": out["scope"]}


def fill(value, scope: dict):
    if isinstance(value, dict):
        return {k: fill(v, scope) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, scope) for v in value]
    if not isinstance(value, str):
        return value

    def get(m):
        group, name = m.group(1), m.group(2)
        if name not in scope.get(group, {}):
            raise TemplateError(f"token sem valor: {m.group(0)}")
        return scope[group][name]

    whole = TOKEN.fullmatch(value)
    return get(whole) if whole else TOKEN.sub(lambda m: str(get(m)), value)


def scope_of(theme: dict, content: dict) -> dict:
    """Tokens do tema calculados pela api (`token_scope`, em `load_theme`)."""
    return {"slot": content} | theme["_scope"]


def scene_parts(tpl: dict, theme: dict, content: dict, brand: bool = True):
    """(fundo, elementos) já preenchidos, em formato de request + metadados."""
    scope = scope_of(theme, content)
    elements = []
    for el in tpl["elements"]:
        if el.get("when") and el["when"] not in content:
            continue
        elements.append(fill_html(el, tpl, content, scope) | {"html_file": el["html_file"]}
                        if el["type"] == "html" else fill(el, scope))
    if brand:
        for el in theme.get("extras", []):
            elements.append(fill(el, scope) | {"_brand": True})
    bg = tpl["background"]
    return fill_html(bg, tpl, content, scope) if bg["type"] == "html" else fill(bg, scope), elements


def clean(el: dict) -> dict:
    return {k: v for k, v in el.items() if k not in META and not k.startswith("_")}


# ---------- request (produção) ----------

def build_request(tpl: dict, theme: dict, content: dict, kind: str, brand: bool = True) -> dict:
    for name, slot in tpl["slots"].items():
        if slot.get("required", True) and name not in content:
            raise TemplateError(f"slot obrigatório ausente: {name}")
        if slot["type"] == "text" and len(content.get(name, "")) > slot["max_chars"]:
            raise TemplateError(f"slot {name}: {len(content[name])} caracteres (máx. {slot['max_chars']})")
    unknown = set(content) - set(tpl["slots"])
    if unknown:
        raise TemplateError(f"slots desconhecidos: {', '.join(sorted(unknown))}")
    background, elements = scene_parts(tpl, theme, content, brand)
    els = [clean(e) for e in elements if e.get("only", kind) == kind]
    for e in els:
        if e["type"] == "counter":
            for k in ("from", "to"):
                try:
                    e[k] = float(str(e[k]).replace(",", "."))
                except ValueError:
                    raise TemplateError(f"counter: `{k}` precisa ser número: {e[k]!r}") from None
    settings = {"placement": {"safe_area": SAFE[tpl["ratio"]]}}
    scene = {"background": {"visual": background}, "visual_elements": els}
    if kind == "image":
        for e in els:
            for k in ("animation", "start", "end", "motion"):
                e.pop(k, None)
    else:
        sub = tpl.get("subtitle")
        settings["subtitle"] = theme["subtitle"] | (sub or {}) | {"enabled": bool(sub)}
        scene["duration"] = tpl.get("duration_ms", 6000) / 1000
        if tpl.get("motion"):
            scene["motion"] = fill(tpl["motion"], scope_of(theme, content))
    if kind == "image":
        for node in [background, *els]:
            for k in ("animated", "sync", "fps"):
                node.pop(k, None)
    return {"title": tpl["name"], "type": kind, "output": {"ratio": tpl["ratio"], "quality": "high"},
            "settings": settings, "scenes": [scene]}


# ---------- ajustes: forma (papel, opcional, acréscimo) ----------

def paper_options(tpl: dict) -> list[str]:
    used = {p for e in tpl["elements"] for p in e.get("swap", {}).get("color", [])}
    return [p for p in SWAP_PAPERS if p in used]


def variant_ajustes(tpl: dict, vname: str) -> dict:
    """Ajustes de cada variante de check: `paper:<opção>` (todas as partes que aceitam, juntas) e `no_optional`."""
    if vname.startswith("paper:"):
        opt = vname[len("paper:"):]
        return {"paper": {e["id"]: opt for e in tpl["elements"] if opt in e.get("swap", {}).get("color", [])}}
    if vname == "no_optional":
        return {"off": [e["id"] for e in tpl["elements"] if e.get("optional")]}
    return {}


def adjust_variants(tpl: dict) -> list[str]:
    names = [f"paper:{p}" for p in paper_options(tpl)]
    if any(e.get("optional") for e in tpl["elements"]):
        names.append("no_optional")
    return names


def ajustar(tpl: dict, ajustes: dict) -> dict:
    """Template com os ajustes aplicados, na ordem paper -> off -> add. Inválido = TemplateError."""
    if not isinstance(ajustes, dict):
        raise TemplateError("ajustes: precisa ser um objeto JSON")
    unknown = set(ajustes) - set(AJUSTES)
    if unknown:
        raise TemplateError(f"ajustes: campo desconhecido: {', '.join(sorted(unknown))} (há: {', '.join(AJUSTES)})")
    paper, off, add = ajustes.get("paper") or {}, ajustes.get("off") or [], ajustes.get("add") or []
    if not isinstance(paper, dict) or not isinstance(off, list) or not isinstance(add, list):
        raise TemplateError("ajustes: paper é objeto; off e add são listas")
    t = copy.deepcopy(tpl)
    els = {e["id"]: e for e in t["elements"]}
    for eid, papel in paper.items():
        if eid not in els:
            raise TemplateError(f"paper: elemento desconhecido: {eid}")
        aceita = els[eid].get("swap", {}).get("color", [])
        if papel not in aceita:
            raise TemplateError(f"paper: {eid} não aceita o papel {papel} (aceita: {', '.join(aceita) or 'nenhum'})")
        els[eid]["color"] = "{{colors.%s}}" % papel
    for eid in off:
        if eid not in els:
            raise TemplateError(f"off: elemento desconhecido: {eid}")
        if not els[eid].get("optional"):
            raise TemplateError(f"off: {eid} não é optional")
    t["elements"] = [e for e in t["elements"] if e["id"] not in off]
    ids = {e["id"] for e in tpl["elements"]}
    for item in add:
        if not isinstance(item, dict) or item.get("type") not in ADD_TYPES:
            raise TemplateError(f"add: type não aceito (aceita: {', '.join(ADD_TYPES)})")
        eid = item.get("id")
        if not isinstance(eid, str) or not eid or eid in ids:
            raise TemplateError(f"add: `id` ausente ou repetido: {eid}")
        falta = [k for k in ("placement", *ADD_TYPES[item["type"]]) if k not in item]
        if falta:
            raise TemplateError(f"add {eid}: falta {', '.join(falta)}")
        ids.add(eid)
        t["elements"].append(copy.deepcopy(item))
    return t


def storage_has(key) -> bool:
    """Arquivo existe em storage/ do repo (chave relativa, sem sair da pasta)."""
    if not isinstance(key, str) or not key or key.startswith("/") or ".." in Path(key).parts:
        return False
    return (REPO / "storage" / key).is_file()


def layout_copy(sb: "Sandbox", tpl: dict) -> dict:
    """Template para medir layout sem o storage real. Usado por check e request (mesmo caminho).
    `remote_asset` vira imagem de amostra do aspect (slug conferido antes, em `check`/`validate_request`);
    `image` com source literal confere o arquivo no storage e vira amostra. Source `{{slot.x}}` fica com o conteúdo."""
    vt = copy.deepcopy(tpl)
    out = []
    for e in vt["elements"]:
        if e["type"] == "remote_asset":
            if "aspect" not in e:
                raise TemplateError(f"{e.get('id')}: remote_asset exige aspect")
            e = {k: v for k, v in e.items() if k not in ("slug", "focus", "aspect")} | {
                "type": "image", "source": sb.image(e["aspect"], "mid")}
        elif e["type"] == "image" and "{{" not in str(e.get("source", "")):
            if not storage_has(e.get("source")):
                raise TemplateError(f"{e.get('id')}: source não encontrado no storage: {e.get('source')}")
            if "aspect" not in e:
                raise TemplateError(f"{e.get('id')}: image com source exige aspect")
            e = {k: v for k, v in e.items() if k not in ("focus", "aspect")} | {"source": sb.image(e["aspect"], "mid")}
        out.append(e)
    vt["elements"] = out
    return vt


def remote_slugs_missing(tpl: dict) -> list[str]:
    """Slugs `remote_asset` do template sem mídia válida em app_remote_assets_midia (banco)."""
    slugs = [e["slug"] for e in tpl["elements"] if e["type"] == "remote_asset" and "slug" in e]
    return api_run(REMOTE_CODE, slugs) if slugs else []


def validate_request(tpl: dict, theme: dict, content: dict, kind: str, brand: bool, req: dict) -> None:
    """Pedido final: slugs no banco, arquivos de imagem no storage, layout com amostras, colisão e schema da API.
    Falha = TemplateError."""
    missing = remote_slugs_missing(tpl)
    if missing:
        raise TemplateError(f"remote_asset sem mídia válida em app_remote_assets_midia: {', '.join(missing)}")
    for name, slot in tpl["slots"].items():
        if slot["type"] == "image" and name in content and not storage_has(content[name]):
            raise TemplateError(f"slot {name}: arquivo não encontrado no storage: {content[name]}")
    sb = Sandbox()
    try:
        vt = layout_copy(sb, tpl)
        # imagens do conteúdo: amostra do aspect do slot (o storage real não é lido no layout)
        vc = {n: (sb.image(tpl["slots"][n]["aspect"], "mid") if tpl["slots"][n]["type"] == "image" else v)
              for n, v in content.items()}
        resolved, meta = resolved_of(sb, vt, theme, vc, kind, brand)
        report = studio(sb, resolved, "layout")
        errs, _ = geometry(report, meta, "typical")
        me, _ = movement.collisions(resolved, report, meta)
    finally:
        sb.close()
    problems = errs + [f"{k} ({v})" for k, v in me.items()]
    if problems:
        raise TemplateError("pedido final: " + "; ".join(problems))
    schema = api_schema([("request", req)])
    if schema:
        raise TemplateError("pedido final: " + "; ".join(schema))


# ---------- resolved local (teste) ----------

class Sandbox:
    """Storage temporário: fontes copiadas do storage/ do repo + imagens de exemplo geradas."""

    _renderer = None
    _count = 0

    def _send(self, job: dict) -> dict:
        if self._renderer is None:
            self._renderer = subprocess.Popen(
                ["uv", "run", "--quiet", "--project", str(REPO / "api"), "--with", "pillow", "python", str(ROOT / "htmlrender.py")],
                cwd=REPO / "api", stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            self._renderer.stdin.write(json.dumps(job) + "\n")
            self._renderer.stdin.flush()
            line = self._renderer.stdout.readline()
        except BrokenPipeError:
            line = ""
        if not line:
            raise TemplateError("renderizador html encerrou sem resposta")
        return json.loads(line)

    def api(self, job: dict) -> dict:
        """Resolve motion/counter com o código da API."""
        res = self._send(job | {"storage": str(self.root)})
        if not res["ok"]:
            raise TemplateError(f"{job['job']}: {res['error']}")
        return res

    def graphic(self, spec: dict, bg: str, **extra) -> dict:
        """PNG (ou mp4/mov se `animated`) de um html/ícone, pelo gerador da API."""
        for key in spec.get("data", {}).get("fonts", {}).values():
            self.font(key)
        memo = json.dumps([spec, bg, extra], sort_keys=True)
        if memo in self._memo:
            return self._memo[memo]
        self._count += 1
        key = f"assets/images/graphic_{self._count}.png"
        (self.root / key).parent.mkdir(parents=True, exist_ok=True)
        job = {"spec": spec, "storage": str(self.root), "out": str(self.root / key), "bg": bg} | extra
        res = self._send(job)
        if not res["ok"]:
            raise TemplateError(f"{spec['type']} {spec.get('name', '')}: {res['error']}")
        self._memo[memo] = {"key": key} | res
        return self._memo[memo]

    def __init__(self):
        self._memo: dict[str, dict] = {}
        self.root = Path(tempfile.mkdtemp(prefix="tpl-"))
        audio = self.root / "assets/narrations/sample.wav"
        audio.parent.mkdir(parents=True)
        with wave.open(str(audio), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(48000)
            w.writeframes(b"\0\0" * 48000)

    def close(self):
        if self._renderer:
            try:
                self._renderer.stdin.close()
            except BrokenPipeError:
                pass
            self._renderer.wait(timeout=60)
        shutil.rmtree(self.root, ignore_errors=True)

    def font(self, key: str) -> dict:
        dst = self.root / key
        if not dst.exists():
            src = REPO / "storage" / key
            if not src.is_file():
                raise TemplateError(f"fonte não encontrada: storage/{key}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        return {"key": key}

    def image(self, aspect: str, tone: str) -> str:
        if aspect not in ASPECTS:
            raise TemplateError(f"aspect desconhecido: {aspect} (há: {', '.join(ASPECTS)})")
        key = f"assets/images/sample_{aspect.replace(':', 'x')}_{tone}.png"
        dst = self.root / key
        if not dst.exists():
            w, h = ASPECTS[aspect]
            base, blob = {"light": ((232, 228, 218), (255, 255, 255)), "dark": ((28, 34, 48), (6, 8, 14)),
                          "mid": ((92, 122, 138), (190, 150, 110))}[tone]
            img = Image.new("RGB", (w, h), base)
            d = ImageDraw.Draw(img)
            for i in range(7):
                x, y, r = (i * 397) % w, (i * 631) % h, min(w, h) // (3 + i % 3)
                d.ellipse((x - r, y - r, x + r, y + r), fill=blob if i % 2 else base)
            dst.parent.mkdir(parents=True, exist_ok=True)
            img.save(dst)
        return key


def graphic_spec(node: dict) -> dict:
    drop = ("placement", "start", "end", "animation", "motion", "animated", "sync", "fps")
    return {k: v for k, v in node.items() if k not in drop and v is not None} | {"width": 1080}


def sample_words(dur_ms: int) -> list[dict]:
    """Narração de exemplo no mesmo ritmo em qualquer duração: repete/corta a frase."""
    base = NARRATION.split()
    n = max(3, round((dur_ms - 400) / WORD_MS))
    step = (dur_ms - 400) // n
    return [{"word": base[i % len(base)] + ("." if i % len(base) == len(base) - 1 or i == n - 1 else ""),
             "start_ms": 200 + i * step, "end_ms": 200 + (i + 1) * step - 20} for i in range(n)]


def resolved_of(sb: Sandbox, tpl: dict, theme: dict, content: dict, kind: str, brand: bool = True,
                animate: bool = False, duration_ms: int | None = None):
    """(resolved, metadados por elemento). `animate`: renderiza html animado de verdade (lento).
    `duration_ms`: força a duração da cena (a narração de exemplo acompanha)."""
    if duration_ms:
        tpl = tpl | {"duration_ms": duration_ms}
    req = build_request(tpl, theme, content, kind, brand)
    background, elements = scene_parts(tpl, theme, content, brand)
    elements = [e for e in elements if e.get("only", kind) == kind]
    out, meta = [], []
    dur = tpl.get("duration_ms", 6000)
    timed = sample_words(dur)

    def anchor(spec) -> float:
        if not isinstance(spec, dict):
            return min(float(spec), dur / 1000)
        t = sb.api({"job": "anchor", "spec": spec, "words": timed, "duration_ms": dur})["t"]
        return min(max(t or 0.0, 0.0), dur / 1000)

    def graphic(node: dict) -> tuple[dict, list[str]]:
        spec = graphic_spec(node)
        if animate and kind == "video" and node.get("animated"):
            extra = {k: node[k] for k in ("sync", "fps", "transparent") if node.get(k) is not None}
            r = sb.graphic(spec | extra | {"height": node.get("height", 1920)}, theme["colors"]["bg"],
                           animated=True, words=timed, duration_ms=dur)
            return {"type": "video", "key": r["key"], "width": r["width"], "height": r["height"],
                    "duration_ms": r["duration_ms"]}, r["errors"]
        r = sb.graphic(spec, theme["colors"]["bg"])
        return {"type": "image", "key": r["key"], "width": r["width"], "height": r["height"]}, r["errors"]

    for src, el in zip(elements, req["scenes"][0]["visual_elements"]):
        el = copy.deepcopy(el)
        t = el["type"]
        problems = []
        if t not in TYPES[kind]:
            raise TemplateError(f"elemento {src.get('id')}: type={t} não vale em {kind}")
        if t in GRAPHICS:
            media, problems = graphic(el)
            media.pop("duration_ms", None)
            el = {k: v for k, v in el.items() if k in ("placement", "start", "end", "animation", "motion")}
            el |= media | {"source_type": t}
        if "font" in el:
            el["font"] = sb.font(el["font"])
        if t == "image":
            key = el.pop("source")
            el.pop("aspect", None)  # o recorte já está na chave (prepare); o resolved não leva aspect/focus
            el.pop("focus", None)
            with Image.open(sb.root / key) as im:
                el |= {"source_type": "image", "key": key, "width": im.width, "height": im.height}
        if t == "counter":
            el = sb.api({"job": "counter", "el": el | {"font": el["font"]["key"]}, "words": timed,
                         "duration_ms": dur})["element"]
        if el.get("motion") is not None and kind == "video":
            el["motion"] = sb.api({"job": "motion", "motion": el["motion"], "words": timed,
                                   "duration_ms": dur})["motion"]
        if t == "text_reveal" and "reveal_start" in el:
            el["reveal_t"] = anchor(el.pop("reveal_start"))
        if t == "progress_bar":
            if "start" in el:  # no progress_bar o `start` do pedido é o início do enchimento
                el["start_t"] = anchor(el.pop("start"))
            el.setdefault("radius", el.get("height", 18) / 2)
            style = el.pop("percent_style", None)
            if el.pop("percent", False):
                el["percent"] = style | {"font": sb.font(style["font"])}
        anim = el.get("animation")
        if anim is not None:
            a = {"in": anim} if isinstance(anim, str) else anim
            norm = lambda n: re.sub(r"_(in|out)$", "", n) if n and not n.startswith("slide_") else n
            el["animation"] = {"in": norm(a.get("in")), "out": norm(a.get("out")),
                               "duration_ms": int(a.get("duration", 0.4) * 1000)}
        out.append(el)
        meta.append({"errors": problems, "id": src.get("id", f"brand{len(out)}"), "allow": src.get("allow_overlap", []),
                     "bleed": src.get("bleed", False), "brand": src.get("_brand", False)})

    bg_errors = []
    if background["type"] == "image":
        background = {"type": "image", "key": background["source"]}
    elif background["type"] == "html":
        background, bg_errors = graphic(background)
        if (background["width"], background["height"]) != CANVAS[tpl["ratio"]]:
            bg_errors = bg_errors + [f"html do fundo mede {background['width']}x{background['height']}; use o quadro inteiro"]
    w, h = CANVAS[tpl["ratio"]]
    settings = {"placement": {"safe_area": SAFE[tpl["ratio"]]}, "background": {"visual": background}}
    scene = {"position": 1, "chapter_position": None, "visual_elements": out}
    if kind == "video":
        sub = dict(req["settings"]["subtitle"])
        sub["font"] = sb.font(sub["font"])
        sub.setdefault("placement", {"anchor": ["center", "bottom"]})
        settings |= {"subtitle": sub, "transitions": {"type": "fade", "frames": 0, "out_frames": 0}}
        scene_motion = None
        if tpl.get("motion"):
            scene_motion = sb.api({"job": "motion", "motion": req["scenes"][0]["motion"], "words": timed,
                                   "duration_ms": dur, "background": True})["motion"]
        scene |= {"duration_ms": dur, "motion": scene_motion, "filters": None, "sfx": [], "narration": {
            "text": " ".join(w["word"] for w in timed), "audio_key": "assets/narrations/sample.wav", "timestamps_source": "native",
            "words": timed}}
    return {"version": 5, "output": {"ratio": tpl["ratio"], "quality": "high", "width": w, "height": h},
            "settings": settings, "scene": scene}, meta + [{"background_errors": bg_errors}]


def studio(sb: Sandbox, resolved: dict, cmd: str, *args: str) -> dict:
    p = subprocess.run([STUDIO, cmd, "--input", "-", "--storage-root", str(sb.root), *args],
                       input=json.dumps(resolved), capture_output=True, text=True)
    try:
        res = json.loads(p.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        raise TemplateError(f"studio {cmd} sem saída: {p.stderr[-500:]}") from None
    if not res.get("ok"):
        raise TemplateError(f"studio {cmd}: {res.get('error')}: {res.get('message')}")
    return res


# ---------- variantes de conteúdo ----------

def variants(sb: Sandbox, tpl: dict) -> dict[str, dict]:
    def make(sample: str, tone: str = "mid", only_required: bool = False) -> dict:
        c = {}
        for name, s in tpl["slots"].items():
            if only_required and not s.get("required", True):
                continue
            if s["type"] == "image":
                c[name] = sb.image(s["aspect"], tone)
            elif sample == "long_word":
                c[name] = (LONG_WORD[: s["max_chars"]] if s.get("long_word", True) else s["samples"]["typical"])
            elif sample == "caps":
                c[name] = s["samples"]["max"].upper()
            else:
                c[name] = s["samples"][sample]
        return c

    v = {n: make(n) for n in VARIANTS}
    if any(not s.get("required", True) for s in tpl["slots"].values()):
        v["only_required"] = make("max", only_required=True)
    if any(s["type"] == "image" for s in tpl["slots"].values()):
        v["img_light"] = make("typical", "light")
        v["img_dark"] = make("typical", "dark")
    return v


# ---------- verificações ----------

def lint(tpl: dict) -> list[str]:
    errs = []
    for key in ("id", "name", "description", "use_when", "tags", "ratio", "kinds", "slots", "background", "elements"):
        if key not in tpl:
            errs.append(f"campo obrigatório ausente: {key}")
    if errs:
        return errs
    if tpl["ratio"] not in CANVAS:
        errs.append(f"ratio {tpl['ratio']} ainda não suportado")
    for name, s in tpl["slots"].items():
        if s["type"] == "text":
            sm, mx = s.get("samples", {}), s.get("max_chars")
            if not mx or any(k not in sm for k in ("min", "typical", "max")):
                errs.append(f"slot {name}: exige max_chars e samples min/typical/max")
                continue
            if any(len(x) > mx for x in sm.values()):
                errs.append(f"slot {name}: sample maior que max_chars={mx}")
            if len(sm["max"]) < 0.9 * mx:
                errs.append(f"slot {name}: samples.max com {len(sm['max'])} caracteres não testa max_chars={mx}")
        elif s["type"] == "image":
            if "aspect" not in s:
                errs.append(f"slot {name}: imagem exige aspect")
        else:
            errs.append(f"slot {name}: type inválido")
    ids = [e.get("id") for e in tpl["elements"]]
    if None in ids or len(ids) != len(set(ids)):
        errs.append("todo elemento precisa de `id` único")
    for node in [e for e in tpl["elements"] if e.get("type") == "html"] + (
            [tpl["background"]] if tpl["background"].get("type") == "html" else []):
        where = node.get("id", "background")
        if "html" in node or "template" in node or "html_file" not in node:
            errs.append(f"{where}: html no template usa `html_file` (arquivo ao lado do JSON)")
            continue
        try:
            src = html_source(node["html_file"])
        except TemplateError as ex:
            errs.append(f"{where}: {ex}")
            continue
        if not node["html_file"].startswith(tpl["id"] + "."):
            errs.append(f"{where}: html_file deve começar com `{tpl['id']}.`")
        if 'id="__root"' not in src and "<body" not in src:
            errs.append(f"{node['html_file']}: falta <body>")
        if re.search(r"(?<![&\w])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6})\b", src):
            errs.append(f"{node['html_file']}: cor fixa; use {{{{ colors.x }}}}")
        if "assets/fonts/" in src:
            errs.append(f"{node['html_file']}: fonte fixa; use {{{{ asset(fonts.x) }}}}")
        if re.search(r"""(src|href)\s*=\s*["']?https?:|url\(\s*["']?https?:|@import""", src):
            errs.append(f"{node['html_file']}: recurso externo não é permitido")
        if re.search(r"\|\s*safe\b", src):
            errs.append(f"{node['html_file']}: `|safe` não é permitido")
    for e in tpl["elements"]:
        if e.get("type") == "icon" and not ("name" in e and "size" in e and "color" in e):
            errs.append(f"{e.get('id')}: icon exige name, color e size")
        if e.get("type") in GRAPHICS and "placement" not in e:
            errs.append(f"{e.get('id')}: {e['type']} exige placement")
    raw = json.dumps([tpl["elements"], tpl["background"]])
    if re.search(r'"#[0-9a-fA-F]{6}', raw):
        errs.append("cor fixa no template: use {{colors.x}}")
    if "assets/fonts/" in raw:
        errs.append("fonte fixa no template: use {{fonts.x}}")
    for e in tpl["elements"]:
        if e.get("when") and tpl["slots"].get(e["when"], {}).get("required", True):
            errs.append(f"{e.get('id')}: `when` deve apontar para slot opcional")
        if e["type"] == "counter":
            for k in ("from", "to", "font", "font_size", "color", "placement"):
                if k not in e:
                    errs.append(f"{e.get('id')}: counter exige `{k}`")
            if e.get("only") != "video" and "image" in tpl["kinds"]:
                errs.append(f"{e.get('id')}: counter em template com image exige `only: video`")
        if e["type"] in TEXT_TYPES:
            for k in ("max_lines", "min_font_size", "max_height", "font", "font_size", "color", "placement"):
                if k not in e:
                    errs.append(f"{e.get('id')}: texto exige `{k}`")
            if e.get("min_font_size", MIN_FONT) < MIN_FONT:
                errs.append(f"{e.get('id')}: min_font_size < {MIN_FONT} fica ilegível no celular")
    for e in tpl["elements"]:
        if "optional" in e and not isinstance(e["optional"], bool):
            errs.append(f"{e.get('id')}: `optional` é true/false")
        if "swap" in e:
            errs += lint_swap(e)
    if "direction" in tpl:
        errs += lint_direction(tpl["direction"], ids)
    return errs


def lint_swap(e: dict) -> list[str]:
    """`swap.color`: papéis que a forma aceita trocar; `color` do elemento é o token de um deles."""
    sw, where = e["swap"], e.get("id")
    if not isinstance(sw, dict) or set(sw) != {"color"}:
        return [f"{where}: swap aceita só a chave `color`"]
    papers = sw["color"]
    if not isinstance(papers, list) or not papers or not all(p in SWAP_PAPERS for p in papers):
        return [f"{where}: swap.color aceita só {', '.join(SWAP_PAPERS)}"]
    m = re.fullmatch(r"\{\{\s*colors\.([a-z_]+)\s*\}\}", str(e.get("color", "")))
    if not m or m.group(1) not in papers:
        return [f"{where}: swap exige color = {{{{colors.<papel>}}}} com papel em swap.color"]
    return []


def lint_direction(d, ids: list) -> list[str]:
    """Bloco opcional designer -> animador. Não vai para o pedido da API."""
    if not isinstance(d, dict):
        return ["direction: deve ser um objeto"]
    errs = [f"direction: campo desconhecido `{k}`" for k in sorted(set(d) - {"reading_order", "feeling", "highlight"})]
    order = d.get("reading_order")
    if not isinstance(order, list) or not order or not all(isinstance(x, str) for x in order):
        errs.append("direction.reading_order: lista de ids de elementos")
    else:
        errs += [f"direction.reading_order: id inexistente `{x}`" for x in order if x not in ids]
        if len(order) != len(set(order)):
            errs.append("direction.reading_order: id repetido")
    if d.get("feeling") not in FEELINGS:
        errs.append(f"direction.feeling: use um de {', '.join(FEELINGS)}")
    if "highlight" in d and not (isinstance(d["highlight"], str) and d["highlight"].strip()):
        errs.append("direction.highlight: id de elemento ou frase")
    return errs


def _cross(a: dict, b: dict) -> tuple[int, int]:
    return (min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]),
            min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]))


def _same_time(a, b) -> bool:
    if a is None or b is None:
        return True
    return min(a["end_ms"], b["end_ms"]) > max(a["start_ms"], b["start_ms"])


def geometry(report: dict, meta: list[dict], variant: str) -> tuple[list[str], list[str]]:
    errs, warns = [], []
    items = [(m, e) for m, e in zip(meta, report["elements"])]
    errs += [x for m in meta for x in m.get("background_errors", [])]
    errs += [f"{m['id']}: {x}" for m, _ in items for x in m["errors"]]
    safe = report["safe"]
    for m, e in items:
        r, name = e["rect"], m["id"]
        if e.get("fits") is False:
            errs.append(f"{name}: texto não cabe ({', '.join(e['violations'])}; {e['lines']} linhas)")
        if not e["inside_safe"] and not m["bleed"]:
            errs.append(f"{name}: fora da área segura {r}")
        if not m["brand"] and not m["bleed"] and r["y"] < safe["y"] + BRAND_H:
            errs.append(f"{name}: invade a faixa da marca (y={r['y']} < {safe['y'] + BRAND_H})")
        if m["brand"] and r["y"] + r["h"] > safe["y"] + BRAND_H:
            errs.append(f"{name}: camada do tema passa da faixa da marca")
        fs = e.get("font_size")
        if variant == "typical" and fs and fs["effective"] < 0.75 * fs["requested"]:
            warns.append(f"{name}: fonte caiu de {fs['requested']} para {fs['effective']} no texto típico")
    sub = report.get("subtitle")
    if sub:
        for m, e in items:
            dx, dy = _cross(e["rect"], sub["rect"])
            if dx > 0 and dy > 0 and not m["bleed"]:
                errs.append(f"{m['id']}: sobrepõe a legenda em {dy}px")
    for i, (ma, a) in enumerate(items):
        for mb, b in items[i + 1:]:
            if {mb["id"], "*"} & set(ma["allow"]) or {ma["id"], "*"} & set(mb["allow"]) or not _same_time(a.get("visible"), b.get("visible")):
                continue
            dx, dy = _cross(a["rect"], b["rect"])
            pair = f"{ma['id']} x {mb['id']}"
            if dx > 0 and dy > 0:
                errs.append(f"{pair}: sobreposição de {dx}x{dy}px")
                continue
            if dx > 0 and -MIN_GAP < dy <= 0:
                warns.append(f"{pair}: respiro vertical de {-dy}px (mín. {MIN_GAP})")
            ra, rb = a["rect"], b["rect"]
            left = abs(ra["x"] - rb["x"])
            center = abs((ra["x"] + ra["w"] / 2) - (rb["x"] + rb["w"] / 2))
            if 3 <= left <= 14 and center >= 3:
                warns.append(f"{pair}: quase alinhados à esquerda (diferença {left}px)")
            elif 3 <= center <= 14 and left >= 3:
                warns.append(f"{pair}: quase centralizados (diferença {center:.0f}px)")
    return errs, warns


def _rgba(c: str) -> tuple[int, int, int, float]:
    c = c.lstrip("#")
    if len(c) not in (6, 8):
        raise TemplateError(f"cor deve ser #RRGGBB[AA]: {c}")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), (int(c[6:8], 16) / 255 if len(c) == 8 else 1.0)


def _lum(rgb) -> float:
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(rgb[0]) + 0.7152 * ch(rgb[1]) + 0.0722 * ch(rgb[2])


def _ratio(a, b) -> float:
    x, y = sorted((_lum(a), _lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def contrast(sb: Sandbox, resolved: dict, report: dict, meta: list[dict]) -> list[str]:
    """Cor do texto contra o que fica atrás: quadro renderizado sem os textos nem a legenda."""
    bare = copy.deepcopy(resolved)
    bare["scene"]["visual_elements"] = [e for e in bare["scene"]["visual_elements"] if e["type"] not in TEXT_TYPES]
    args = []
    if "duration_ms" in bare["scene"]:
        bare["settings"]["subtitle"]["enabled"] = False
        args = ["--t-ms", str(int(bare["scene"]["duration_ms"] * 0.85))]
    png = sb.root / "bare.png"
    studio(sb, bare, "frame", "--out", str(png), "--scale", "0.25", *args)
    errs = []
    with Image.open(png) as im:
        im = im.convert("RGB")
        for m, el, e in zip(meta, resolved["scene"]["visual_elements"], report["elements"]):
            if el["type"] not in TEXT_TYPES:
                continue
            r = e["rect"]
            box = (r["x"] // 4, r["y"] // 4, max(r["x"] // 4 + 1, (r["x"] + r["w"]) // 4),
                   max(r["y"] // 4 + 1, (r["y"] + r["h"]) // 4))
            crop = im.crop(box)
            pixels = [crop.getpixel((x, y)) for y in range(crop.height) for x in range(crop.width)]
            if el.get("background_color"):
                br, bg, bb, a = _rgba(el["background_color"])
                pixels = [tuple(a * f + (1 - a) * p for f, p in zip((br, bg, bb), px)) for px in pixels]
            fg = _rgba(el["color"])[:3]
            ratios = sorted(_ratio(fg, px) for px in pixels)
            worst = ratios[len(ratios) // 10]
            if el.get("stroke_color") and el.get("stroke_width", 0) >= 3:
                worst = max(worst, _ratio(fg, _rgba(el["stroke_color"])[:3]))
            need = 3.0 if e["font_size"]["effective"] >= 48 else 4.5
            if worst < need:
                errs.append(f"{m['id']}: contraste {worst:.1f} (mín. {need})")
    return errs


def api_schema(requests: list[tuple[str, dict]]) -> list[str]:
    code = ("import json,sys\nfrom app.contents.schemas import ContentRequest\n"
            "out=[]\nfor w,r in json.load(sys.stdin):\n"
            "    try: ContentRequest.model_validate(r)\n"
            "    except Exception as e: out.append(f'api {w}: {str(e)[:600]}')\n"
            "print(json.dumps(out))")
    p = subprocess.run(["uv", "run", "--project", str(REPO / "api"), "python", "-c", code], cwd=REPO / "api",
                       input=json.dumps(requests), capture_output=True, text=True)
    if p.returncode != 0:
        return [f"não foi possível validar contra a API: {p.stderr[-400:]}"]
    return json.loads(p.stdout.strip().splitlines()[-1])


def check_one(tpl: dict, sb: Sandbox, kind: str, theme: dict, vname: str, with_contrast: bool) -> tuple:
    """(erros, alertas, erros de trajeto, alertas de trajeto) de uma combinação."""
    me, mw = {}, {}
    adjusted = vname.startswith("paper:") or vname == "no_optional"
    base = "typical" if adjusted else vname  # forma muda; conteúdo fica no típico
    try:
        vt = ajustar(tpl, variant_ajustes(tpl, vname)) if adjusted else tpl
        vt = layout_copy(sb, vt)  # mesmo caminho do request: remote_asset e image literal viram amostra
        resolved, meta = resolved_of(sb, vt, theme, variants(sb, tpl)[base], kind)
        report = studio(sb, resolved, "layout")
        e, w = geometry(report, meta, base)
        me, mw = movement.collisions(resolved, report, meta)
        if with_contrast and (vname in ("typical", "max", "img_light", "img_dark") or vname.startswith("paper:")):
            e += contrast(sb, resolved, report, meta)
    except TemplateError as ex:
        e, w = [str(ex)], []
    if vname == "caps":  # tudo em maiúsculas: alerta, não reprova
        e, w, me, mw = [], w + e, {}, mw | me
    return e, w, me, mw


def check(tid: str, with_contrast: bool = True, quick: bool = False) -> tuple[list[str], list[str]]:
    tpl = load_template(tid)
    errs = lint(tpl)
    if tpl.get("id") != tid:
        errs.append("`id` diferente do nome do arquivo")
    if errs:
        return errs, []
    if missing := remote_slugs_missing(tpl):
        errs.append(f"remote_asset sem mídia válida em app_remote_assets_midia: {', '.join(missing)}")
    found: dict[str, list[str]] = {}
    warned: dict[str, list[str]] = {}
    moved: dict[str, dict[str, list[str]]] = {"erro": {}, "alerta": {}}
    requests = []
    local = threading.local()
    sandboxes: list[Sandbox] = []

    def sandbox() -> Sandbox:  # um por thread: o renderizador html atende um pedido por vez
        if not hasattr(local, "sb"):
            local.sb = Sandbox()
            sandboxes.append(local.sb)
        return local.sb

    try:
        theme = load_theme("default")
        vs = variants(sandbox(), tpl)
        names = [n for n in vs if not quick or n in QUICK_VARIANTS]
        adjusts = [] if quick else adjust_variants(tpl)  # `paper:*` e `no_optional` só fora do `--quick`
        jobs = [(kind, theme, n) for kind in tpl["kinds"] for n in names + adjusts]
        with ThreadPoolExecutor(WORKERS) as pool:
            results = pool.map(lambda j: check_one(tpl, sandbox(), *j, with_contrast), jobs)
            for (kind, theme, vname), (e, w, me, mw) in zip(jobs, results):
                where = f"{kind}/{theme['id']}/{vname}"
                for level, msgs in (("erro", me), ("alerta", mw)):
                    for msg, detail in msgs.items():
                        moved[level].setdefault(msg, []).append(f"{where}, {detail}")
                for msg in e:
                    found.setdefault(msg, []).append(where)
                for msg in w:
                    warned.setdefault(msg, []).append(where)
        for kind in tpl["kinds"]:
            for n in ["typical"] + adjusts:
                try:
                    vt = ajustar(tpl, variant_ajustes(tpl, n)) if n in adjusts else tpl
                    requests.append((f"{kind}/{theme['id']}/{n}", build_request(vt, theme, vs["typical"], kind)))
                except TemplateError as ex:
                    found.setdefault(str(ex), []).append(f"{kind}/{theme['id']}/{n}")
    finally:
        for sb in sandboxes:
            sb.close()
    # imagens de exemplo não existem no storage real; o schema só olha a chave
    errs += api_schema(requests)

    def group(d):
        return [f"{m}  [{len(w)}x, ex.: {w[0]}]" for m, w in d.items()]

    return errs + group(found) + group(moved["erro"]), group(warned) + group(moved["alerta"])


# ---------- saídas visuais ----------

def sheet(tid: str, boxes: bool, theme_id: str = "default") -> Path:
    tpl = load_template(tid)
    theme = load_theme(theme_id)
    kind = tpl["kinds"][-1] if "video" not in tpl["kinds"] else "video"
    sb = Sandbox()
    tw, th = 270, 480
    cols = ["typical", "max", "min"] + (["only_required"] if any(
        not s.get("required", True) for s in tpl["slots"].values()) else [])
    canvas = Image.new("RGB", (len(cols) * (tw + 12) + 12, th + 30 + 12), (60, 60, 60))
    d = ImageDraw.Draw(canvas)
    label = ImageFont.load_default()
    try:
        vs = variants(sb, tpl)
        for col, vname in enumerate(cols):
            x, y = 12 + col * (tw + 12), 12
            d.text((x, y), f"{theme['id']} / {vname}", fill=(255, 255, 255), font=label)
            try:
                resolved, _ = resolved_of(sb, tpl, theme, vs[vname], kind)
                png = sb.root / "f.png"
                args = ["--t-ms", str(int(resolved["scene"]["duration_ms"] * 0.85))] if kind == "video" else []
                # frame é estrito: texto que não cabe aparece como quadro de erro
                studio(sb, resolved, "frame", "--out", str(png), "--scale", "0.25", *args)
                with Image.open(png) as im:
                    canvas.paste(im.convert("RGB").resize((tw, th)), (x, y + 16))
                if boxes:
                    report = studio(sb, resolved, "layout")
                    for r in [report["safe"]] + [e["rect"] for e in report["elements"]]:
                        d.rectangle((x + r["x"] // 4, y + 16 + r["y"] // 4, x + (r["x"] + r["w"]) // 4,
                                     y + 16 + (r["y"] + r["h"]) // 4), outline=(0, 255, 120))
            except TemplateError as ex:
                d.rectangle((x, y + 16, x + tw, y + 16 + th), fill=(120, 20, 20))
                d.multiline_text((x + 6, y + 24), "\n".join(re.findall(".{1,40}", str(ex))), font=label)
    finally:
        sb.close()
    out = OUT / tid / ("sheet_boxes.png" if boxes else "sheet.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    return out


def output_stem(theme_id: str, variant: str = "typical", duration: float | None = None) -> str:
    """Nome de saída que não se sobrescreve entre variantes e durações."""
    if variant == "typical" and duration is None:
        return theme_id
    return f"{theme_id}_{variant}" + ("" if duration is None else f"_{duration:g}s")


def video_scene(sb: Sandbox, tid: str, theme_id: str, variant: str = "typical", duration: float | None = None):
    """(template, resolved de vídeo pronto para render, meta)."""
    tpl = load_template(tid)
    if "video" not in tpl["kinds"]:
        raise TemplateError(f"{tid} não é template de vídeo")
    if duration is not None and not 1 <= duration <= 60:
        raise TemplateError("--duration vai de 1 a 60 segundos")
    vs = variants(sb, tpl)
    if variant not in vs:
        raise TemplateError(f"variante desconhecida: {variant} (há: {', '.join(vs)})")
    resolved, meta = resolved_of(sb, tpl, load_theme(theme_id), vs[variant], "video", animate=True,
                                 duration_ms=None if duration is None else round(duration * 1000))
    resolved["output"]["quality"] = "low"
    return tpl, resolved, meta


def video(tid: str, theme_id: str, variant: str = "typical", duration: float | None = None) -> Path:
    sb = Sandbox()
    try:
        _, resolved, _ = video_scene(sb, tid, theme_id, variant, duration)
        out = (OUT / tid / f"{output_stem(theme_id, variant, duration)}.mp4").resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        studio(sb, resolved, "render-scene", "--out", str(out))
    finally:
        sb.close()
    return out


def catalog() -> Path:
    entries = []
    for tid in template_paths():
        t = load_template(tid)
        entries.append({k: t[k] for k in ("id", "name", "description", "use_when", "tags", "ratio", "kinds")} | {
            "slots": {n: {k: v for k, v in s.items() if k not in ("samples", "long_word")}
                      | ({"example": s["samples"]["typical"]} if s["type"] == "text" else {})
                      for n, s in t["slots"].items()}})
    out = ROOT / "catalog.json"
    out.write_text(json.dumps({"templates": entries}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tpl", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("ids", nargs="*")
    c.add_argument("--all", action="store_true")
    c.add_argument("--no-contrast", action="store_true")
    c.add_argument("--quick", action="store_true", help="só typical e max; não vale como aprovação")
    s = sub.add_parser("sheet")
    s.add_argument("id")
    s.add_argument("--boxes", action="store_true")
    s.add_argument("--theme", default="default")
    v = sub.add_parser("video")
    v.add_argument("id")
    v.add_argument("--theme", default="default")
    v.add_argument("--variant", default="typical")
    v.add_argument("--duration", type=float, help="segundos")
    r = sub.add_parser("request")
    r.add_argument("id")
    r.add_argument("--theme", default="default")
    r.add_argument("--content", required=True)
    r.add_argument("--kind")
    r.add_argument("--pure", action="store_true", help="sem as camadas de marca do tema")
    r.add_argument("--ajustes", help="JSON com paper, off e add (troca de forma; ver contrato 3.3)")
    sub.add_parser("catalog")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check":
            ids = list(template_paths()) if a.all else a.ids
            if not ids:
                raise TemplateError("informe ids ou --all")
            failed = 0
            for tid in ids:
                errs, warns = check(tid, not a.no_contrast, a.quick)
                failed += bool(errs)
                print(f"{'REPROVADO' if errs else 'OK (rápido)' if a.quick else 'APROVADO'} {tid} "
                      f"(tema default; {len(errs)} erros, {len(warns)} alertas)")
                for m in errs:
                    print(f"  erro   {m}")
                for m in warns:
                    print(f"  alerta {m}")
            return 1 if failed else 0
        if a.cmd == "sheet":
            print(sheet(a.id, a.boxes, a.theme))
        elif a.cmd == "video":
            print(video(a.id, a.theme, a.variant, a.duration))
        elif a.cmd == "request":
            tpl = load_template(a.id)
            kind = a.kind or tpl["kinds"][0]
            theme = load_theme(a.theme)
            content = load_json(Path(a.content))
            ajustes = load_json(Path(a.ajustes)) if a.ajustes else {}
            tpl = ajustar(tpl, ajustes)
            req = build_request(tpl, theme, content, kind, not a.pure)
            validate_request(tpl, theme, content, kind, not a.pure, req)
            print(json.dumps(req, ensure_ascii=False, indent=2))
        else:
            print(catalog())
        return 0
    except TemplateError as e:
        print(f"erro: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
