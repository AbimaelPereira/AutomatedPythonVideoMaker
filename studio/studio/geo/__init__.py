"""Mapa/globo 3D renderizado em numpy + OpenCV (sem navegador): regiões coloridas, câmera, rotas.

`spec` é leve (só pydantic; usado pelo schema). Render: `studio.geo.video` (importa numpy/OpenCV).
"""

from .spec import MapScene, MapSpec

__all__ = ["MapScene", "MapSpec"]
