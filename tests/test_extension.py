import json
import runpy
import zipfile
from pathlib import Path

from mcp import Client

from mcp_facturae.servidor import mcp

RAIZ = Path(__file__).parent.parent


def test_el_paquete_lleva_lo_necesario_y_nada_mas(tmp_path):
    construir = runpy.run_path(str(RAIZ / "scripts" / "construir_extension.py"))["construir"]

    with zipfile.ZipFile(construir(tmp_path)) as paquete:
        nombres = set(paquete.namelist())
        manifiesto = json.loads(paquete.read("manifest.json"))

    assert {"manifest.json", "pyproject.toml", "uv.lock", "src/mcp_facturae/servidor.py"} <= nombres
    assert {
        "src/mcp_facturae/esquemas/Facturaev3_2_2.xsd",
        "src/mcp_facturae/esquemas/xmldsig-core-schema.xsd",
        "src/mcp_facturae/esquemas/AVISOS.md",
    } <= nombres
    assert all(n.startswith("src/") or "/" not in n for n in nombres)
    assert "CLAUDE.md" not in nombres
    assert manifiesto["version"] != "0.0.0"


def test_el_manifiesto_declara_las_herramientas_del_servidor():
    import asyncio

    async def publicadas():
        async with Client(mcp) as cliente:
            return {h.name for h in (await cliente.list_tools()).tools}

    manifiesto = json.loads((RAIZ / "extension" / "manifest.json").read_text(encoding="utf-8"))

    assert {h["name"] for h in manifiesto["tools"]} == asyncio.run(publicadas())
