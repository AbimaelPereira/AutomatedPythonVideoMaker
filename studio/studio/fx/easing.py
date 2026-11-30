"""Easings (catálogo fechado de 21). `expr(name, p)` = expressão ffmpeg em `p` (0..1);
`py(name, p)` = versão Python espelhada (testes: |py - ff| < 0.004)."""

import math

C1 = 1.70158
C2 = C1 * 1.525
C3 = C1 + 1
C4 = 2 * math.pi / 3
N1, D1 = 7.5625, 2.75

CATALOG: tuple[str, ...] = (
    "linear",
    "in_sine", "out_sine", "in_out_sine",
    "in_quad", "out_quad", "in_out_quad",
    "in_cubic", "out_cubic", "in_out_cubic",
    "in_quart", "out_quart", "in_out_quart",
    "in_expo", "out_expo", "in_out_expo",
    "in_back", "out_back", "in_out_back",
    "out_elastic", "out_bounce",
)

# Templates ffmpeg; `{p}` é substituído pela expressão de progresso (já entre parênteses).
_FF: dict[str, str] = {
    "linear": "{p}",
    "in_sine": "(1-cos({p}*PI/2))",
    "out_sine": "sin({p}*PI/2)",
    "in_out_sine": "(-(cos(PI*{p})-1)/2)",
    "in_quad": "pow({p},2)",
    "out_quad": "(1-pow(1-{p},2))",
    "in_out_quad": "if(lt({p},0.5),2*pow({p},2),1-pow(-2*{p}+2,2)/2)",
    "in_cubic": "pow({p},3)",
    "out_cubic": "(1-pow(1-{p},3))",
    "in_out_cubic": "if(lt({p},0.5),4*pow({p},3),1-pow(-2*{p}+2,3)/2)",
    "in_quart": "pow({p},4)",
    "out_quart": "(1-pow(1-{p},4))",
    "in_out_quart": "if(lt({p},0.5),8*pow({p},4),1-pow(-2*{p}+2,4)/2)",
    "in_expo": "if(eq({p},0),0,pow(2,10*{p}-10))",
    "out_expo": "if(eq({p},1),1,1-pow(2,-10*{p}))",
    "in_out_expo": "if(eq({p},0),0,if(eq({p},1),1,if(lt({p},0.5),pow(2,20*{p}-10)/2,(2-pow(2,-20*{p}+10))/2)))",
    "in_back": f"({C3}*pow({{p}},3)-{C1}*pow({{p}},2))",
    "out_back": f"(1+{C3}*pow({{p}}-1,3)+{C1}*pow({{p}}-1,2))",
    "in_out_back": (
        f"if(lt({{p}},0.5),(pow(2*{{p}},2)*(({C2}+1)*2*{{p}}-{C2}))/2,"
        f"(pow(2*{{p}}-2,2)*(({C2}+1)*(2*{{p}}-2)+{C2})+2)/2)"
    ),
    "out_elastic": f"if(eq({{p}},0),0,if(eq({{p}},1),1,pow(2,-10*{{p}})*sin((10*{{p}}-0.75)*{C4})+1))",
    "out_bounce": (
        f"if(lt({{p}},{1 / D1}),{N1}*pow({{p}},2),"
        f"if(lt({{p}},{2 / D1}),{N1}*pow({{p}}-{1.5 / D1},2)+0.75,"
        f"if(lt({{p}},{2.5 / D1}),{N1}*pow({{p}}-{2.25 / D1},2)+0.9375,"
        f"{N1}*pow({{p}}-{2.625 / D1},2)+0.984375)))"
    ),
}


def expr(name: str, p: str) -> str:
    """Expressão ffmpeg do easing `name` para progresso `p` (expressão)."""
    return _FF[name].replace("{p}", f"({p})")


def py(name: str, p: float) -> float:
    p = min(1.0, max(0.0, p))
    if name == "linear":
        return p
    if name == "out_elastic":
        return 0.0 if p == 0 else 1.0 if p == 1 else 2 ** (-10 * p) * math.sin((10 * p - 0.75) * C4) + 1
    if name == "out_bounce":
        if p < 1 / D1:
            return N1 * p * p
        if p < 2 / D1:
            q = p - 1.5 / D1
            return N1 * q * q + 0.75
        if p < 2.5 / D1:
            q = p - 2.25 / D1
            return N1 * q * q + 0.9375
        q = p - 2.625 / D1
        return N1 * q * q + 0.984375
    if name.startswith("in_out_"):
        mode, fam = "in_out", name[7:]
    elif name.startswith("in_"):
        mode, fam = "in", name[3:]
    elif name.startswith("out_"):
        mode, fam = "out", name[4:]
    else:
        raise KeyError(name)
    if fam == "sine":
        return {"in": 1 - math.cos(p * math.pi / 2), "out": math.sin(p * math.pi / 2),
                "in_out": -(math.cos(math.pi * p) - 1) / 2}[mode]
    if fam in ("quad", "cubic", "quart"):
        n = {"quad": 2, "cubic": 3, "quart": 4}[fam]
        if mode == "in":
            return p**n
        if mode == "out":
            return 1 - (1 - p) ** n
        return 2 ** (n - 1) * p**n if p < 0.5 else 1 - (-2 * p + 2) ** n / 2
    if fam == "expo":
        if mode == "in":
            return 0.0 if p == 0 else 2 ** (10 * p - 10)
        if mode == "out":
            return 1.0 if p == 1 else 1 - 2 ** (-10 * p)
        if p == 0:
            return 0.0
        if p == 1:
            return 1.0
        return 2 ** (20 * p - 10) / 2 if p < 0.5 else (2 - 2 ** (-20 * p + 10)) / 2
    if fam == "back":
        if mode == "in":
            return C3 * p**3 - C1 * p**2
        if mode == "out":
            return 1 + C3 * (p - 1) ** 3 + C1 * (p - 1) ** 2
        if p < 0.5:
            return ((2 * p) ** 2 * ((C2 + 1) * 2 * p - C2)) / 2
        return ((2 * p - 2) ** 2 * ((C2 + 1) * (2 * p - 2) + C2) + 2) / 2
    raise KeyError(name)
