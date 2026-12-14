"""Gera `docs/capacidades.md` a partir do schema de `ContentRequest` e dos catálogos.

Uso: `cd api && uv run python scripts/gen_capacidades.py`. Saída determinística (sem timestamp, sem DB).
"""

import json
import sys
from pathlib import Path

API_DIR = Path(__file__).resolve().parents[1]
OUT_PATH = API_DIR.parent / "docs" / "capacidades.md"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.contents import catalogs, defaults, schemas  # noqa: E402
from app.contents.schemas import ContentRequest  # noqa: E402

# Constantes exibidas (lista explícita: não auto-descoberta).
CONSTANTS = [
    (catalogs, "TRANSITION_TYPES"), (catalogs, "TRANSITION_EDGE_TYPES"), (catalogs, "TRANSITION_CAMERA_TYPES"),
    (catalogs, "EASINGS"), (catalogs, "SCENE_MOTION_TYPES"), (catalogs, "MOTION_PROPS"), (catalogs, "REVEAL_PROPS"),
    (catalogs, "REVEAL_MAX"), (catalogs, "BACKGROUND_MOTION_PROPS"), (catalogs, "MOTION_BASE"),
    (catalogs, "MOTION_MAX_KEYS"), (catalogs, "STUDIO_FPS"),
    (schemas, "AI_IMAGE_PROVIDERS"), (schemas, "AI_VIDEO_PROVIDERS"), (schemas, "FOCUS_TYPES"),
    (schemas, "TEXT_REVEAL_MAX_UNITS"),
    (defaults, "VOICE_LAYERS_MAX"),
]

# Seções nomeadas: (título, [modelos]). Modelos não listados aqui vão para "Modelos auxiliares".
GROUPS = [
    ("ContentRequest", ["ContentRequest"]),
    ("Output", ["Output"]),
    ("Scene", ["Scene"]),
    ("Settings", ["Settings"]),
    ("Transitions", ["Transitions", "TransitionEdge"]),
    ("Motion", ["Animation", "MotionPreset", "MotionAnchor", "MotionAction", "MotionActions", "MotionVisible",
                "ActionSfxObj"]),
    ("VisualElement", ["VisualTextBox", "VisualTextReveal", "VisualHighlight", "VisualProgressBar", "VisualHtml",
                       "VisualIcon", "VisualImage", "VisualDirectory", "VisualRemoteAsset", "VisualAi",
                       "VisualParent", "VisualCounter"]),
    ("Tts", ["TtsEdge", "TtsGoogle", "TtsPolly", "TtsKokoro", "TtsLocalFile"]),
    ("Publish", ["PublishBlock", "YoutubeSpec", "InstagramSpec"]),
]
LIMIT_KEYS = ("pattern", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "minLength", "maxLength",
              "minItems", "maxItems")


def _anchor(name: str) -> str:
    return name.lower()


def _ref_name(ref: str) -> str:
    return ref.rsplit("/", 1)[-1]


def _esc(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def _union_group(refs: set[str], ctx: dict) -> str | None:
    """Nome do grupo cujo conjunto de modelos é exatamente `refs` (união inteira vira link p/ o grupo)."""
    for title, names in GROUPS:
        if len(names) > 1 and set(names) == refs:
            return title
    return None


def _tipo(s: dict, ctx: dict) -> str:
    if "$ref" in s:
        n = _ref_name(s["$ref"])
        return f"[{n}](#{_anchor(n)})"
    if "allOf" in s and len(s["allOf"]) == 1:
        return _tipo(s["allOf"][0], ctx)
    members = s.get("anyOf") or s.get("oneOf")
    if members:
        refs = {_ref_name(m["$ref"]) for m in members if "$ref" in m}
        others = [m for m in members if "$ref" not in m]
        group = _union_group(refs, ctx) if refs else None
        if group and not others:
            return f"[{group}](#{_anchor(group)})"
        parts: list[str] = []
        for m in members:
            p = _tipo(m, ctx)
            if p not in parts:
                parts.append(p)
        return " \\| ".join(parts)
    if "const" in s:
        return f"literal `{json.dumps(s['const'], ensure_ascii=False)}`"
    if "enum" in s:
        name = ctx["catalogs"].get(tuple(s["enum"]))
        if name:
            return f"literal, catálogo `{name}`"
        return "literal " + ", ".join(f"`{json.dumps(v, ensure_ascii=False)}`" for v in s["enum"])
    t = s.get("type")
    if t == "array":
        return f"array[{_tipo(s.get('items', {}), ctx)}]"
    if t == "object":
        ap = s.get("additionalProperties")
        return f"object[{_tipo(ap, ctx)}]" if isinstance(ap, dict) else "object"
    return t or "any"


def _limites(s: dict) -> str:
    found: dict[str, object] = {}
    for node in [s, *(s.get("anyOf") or s.get("oneOf") or [])]:
        for k in LIMIT_KEYS:
            if k in node and k not in found:
                found[k] = node[k]
    return "; ".join(f"{k}=`{_esc(str(v))}`" for k, v in found.items())


def _default(prop: dict) -> str:
    if "default" not in prop:
        return "—"
    return f"`{_esc(json.dumps(prop['default'], ensure_ascii=False))}`"


def _model_section(name: str | None, model: dict, ctx: dict) -> list[str]:
    """`name=None`: corpo sem heading (modelo que já tem o heading do grupo)."""
    lines = [f"### {name}"] if name else []
    if model.get("description"):
        lines += ["", _esc(model["description"]), ""]
    required = set(model.get("required", []))
    props = model.get("properties", {})
    if not props:
        return lines + ["_Sem campos._", ""]
    lines += ["| campo | tipo | obrigatório | default | limites | descrição |", "|---|---|---|---|---|---|"]
    for key, prop in props.items():
        desc = _esc(prop.get("description", ""))
        cells = [f"`{key}`", _tipo(prop, ctx), "sim" if key in required else "não", _default(prop),
                 _limites(prop), desc]
        lines.append("| " + " | ".join(cells) + " |")
    return lines + [""]


def _catalog_line(name: str, value) -> str:
    if isinstance(value, (set, frozenset)):
        value = sorted(value)
    if isinstance(value, (list, tuple)):
        items = ", ".join(f"`{v}`" for v in value)
    elif isinstance(value, dict):
        items = f"`{json.dumps(value, sort_keys=True, ensure_ascii=False)}`"
    else:
        items = f"`{value}`"
    return f"- `{name}`: {items}"


def render() -> str:
    root = ContentRequest.model_json_schema()
    defs = dict(root.pop("$defs", {}))
    defs["ContentRequest"] = root
    defs = {k: defs[k] for k in sorted(defs)}

    # Listas de catálogo (tuplas de str) com nome: enum igual a uma delas vira referência, não lista repetida.
    catalog_names = {}
    for mod, name in CONSTANTS:
        value = getattr(mod, name)
        if isinstance(value, (list, tuple)) and value and all(isinstance(v, str) for v in value):
            catalog_names.setdefault(tuple(value), name)
    ctx = {"catalogs": catalog_names}

    out = [
        "# Capacidades do pedido de conteúdo",
        "",
        "Gerado por `api/scripts/gen_capacidades.py` a partir de `ContentRequest` e dos catálogos. Não editar à mão.",
        "Regras cruzadas (ex.: `type=image` recusa `tts`; `narration` + `duration` = 422) não aparecem aqui: ver `docs/content-request.md`.",
        "",
    ]
    placed: set[str] = set()
    for title, names in GROUPS:
        for n in names:
            if n not in defs:
                raise KeyError(f"modelo `{n}` não existe no schema de ContentRequest")
        placed.update(names)
        out += [f"## {title}", ""]
        for n in names:
            out += _model_section(None if n == title else n, defs[n], ctx)

    rest = [n for n in defs if n not in placed]
    if rest:
        out += ["## Modelos auxiliares", ""]
        for n in rest:
            out += _model_section(n, defs[n], ctx)

    out += ["## Catálogos", ""]
    for mod, name in CONSTANTS:
        out.append(_catalog_line(name, getattr(mod, name)))
    return "\n".join(out).rstrip("\n") + "\n"


def main() -> None:
    OUT_PATH.write_text(render(), encoding="utf-8")
    print(f"gravado: {OUT_PATH}")


if __name__ == "__main__":
    main()
