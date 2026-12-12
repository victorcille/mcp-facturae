"""Empaqueta la extensión de Claude Desktop (un .mcpb es un zip con un manifiesto).

Uso: uv run python scripts/construir_extension.py [carpeta_de_salida]
"""

import json
import re
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
# Lo que necesita `uv run` para instalar y arrancar el servidor. Es una lista
# cerrada para que no se cuele ningún fichero personal.
INCLUIDOS = ["pyproject.toml", "uv.lock", "README.md", "LICENSE"]
PATRONES = ["*.py", "esquemas/*"]  # dentro de src/


def construir(salida: Path) -> Path:
    pyproject = (RAIZ / "pyproject.toml").read_text(encoding="utf-8")
    version = re.search(r'^version = "([^"]+)"', pyproject, re.MULTILINE).group(1)

    manifiesto = json.loads((RAIZ / "extension" / "manifest.json").read_text(encoding="utf-8"))
    manifiesto["version"] = version

    salida.mkdir(parents=True, exist_ok=True)
    destino = salida / f"mcp-facturae-{version}.mcpb"
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as paquete:
        paquete.writestr("manifest.json", json.dumps(manifiesto, ensure_ascii=False, indent=2))
        for nombre in INCLUIDOS:
            paquete.write(RAIZ / nombre, nombre)
        fuentes = [f for p in PATRONES for f in (RAIZ / "src").rglob(p)]
        for fichero in sorted(fuentes):
            paquete.write(fichero, fichero.relative_to(RAIZ).as_posix())
    return destino


if __name__ == "__main__":
    print(construir(Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "dist"))
