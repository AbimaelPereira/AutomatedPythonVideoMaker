"""Presets de ação do motion (contrato motion-keyframes 3.1), em tabela.

Cada preset: `duration` (s, ou `None` = até o fim da cena) e `tracks` {prop: (valores espaçados 0..1, ease|None)}.
`ease=None` herda `default_ease`. Valores usam as mesmas unidades do pedido (`"-30%"`, números).
"""

from typing import Any

PRESETS: dict[str, dict[str, Any]] = {
    "fade_in": {"duration": 0.5, "tracks": {"opacity": ([0, 1], "linear")}},
    "fade_out": {"duration": 0.5, "tracks": {"opacity": ([1, 0], "linear")}},
    "pop_in": {"duration": 0.45, "tracks": {"scale": ([0.82, 1], "out_back"), "opacity": ([0, 1], "linear")}},
    "pop_out": {"duration": 0.35, "tracks": {"scale": ([1, 0.82], "in_back"), "opacity": ([1, 0], "linear")}},
    "punch": {"duration": 0.35, "tracks": {"scale": ([1, 1.15, 1], "out_cubic")}},
    "rise": {"duration": 0.6, "tracks": {"y": (["8%", 0], "out_cubic"), "opacity": ([0, 1], "linear")}},
    "shake": {"duration": 0.4, "tracks": {"x": ([0, -12, 12, -8, 8, 0], "in_out_sine")}},
    "ken_burns_in": {"duration": None, "tracks": {"zoom": ([1, 1.15], "in_out_sine")}},
    "ken_burns_out": {"duration": None, "tracks": {"zoom": ([1.15, 1], "in_out_sine")}},
    "float": {"duration": 2.0, "tracks": {"y": ([0, "-3%", 0], "in_out_sine")}},
    # marca-texto: pico em 104% e volta a 100% (curva tabelada, 15 keys a 30 fps)
    "highlight_wipe": {"duration": 14 / 30, "tracks": {"reveal_x": (
        [0, 0.11, 0.30, 0.49, 0.65, 0.79, 0.89, 0.96, 1.01, 1.03, 1.04, 1.03, 1.02, 1.01, 1.00], "linear")}},
    "scan_down": {"duration": 0.3, "tracks": {"reveal_y": ([0, 1], "out_cubic")}},
}

for _side, _axis, _in, _out in (("left", "x", "-30%", "-30%"), ("right", "x", "30%", "30%"),
                                ("up", "y", "-30%", "-30%"), ("down", "y", "30%", "30%")):
    PRESETS[f"slide_in_{_side}"] = {"duration": 0.5, "tracks": {_axis: ([_in, 0], "out_cubic"),
                                                                 "opacity": ([0, 1], "linear")}}
    PRESETS[f"slide_out_{_side}"] = {"duration": 0.5, "tracks": {_axis: ([0, _out], "in_cubic"),
                                                                  "opacity": ([1, 0], "linear")}}
