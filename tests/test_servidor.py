"""Prueban el servidor como lo usaría un asistente: a través de un cliente MCP.

MCP es asíncrono. `async`/`await` permite esperar respuestas sin bloquear; el
marcador `anyio` hace que pytest sepa ejecutar este tipo de tests.
"""

import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

from mcp_facturae.servidor import mcp

pytestmark = pytest.mark.anyio  # se aplica a todos los tests del fichero


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_publica_las_herramientas():
    async with Client(mcp) as cliente:  # conexión en memoria, sin procesos
        herramientas = (await cliente.list_tools()).tools

    parametros = {h.name: h.input_schema["required"] for h in herramientas}
    assert parametros == {
        "leer_factura": ["ruta"],
        "validar_factura": ["ruta"],
        "buscar_facturas": ["rutas"],
        "resumen_iva": ["rutas", "nif"],
        "exportar_resumen_iva": ["rutas", "nif"],
        "ver_factura": ["ruta"],
    }
    for herramienta in herramientas:
        assert herramienta.description
        escribe = herramienta.name in ("ver_factura", "exportar_resumen_iva")
        assert herramienta.annotations.read_only_hint == (not escribe)


async def test_las_instrucciones_nombran_todas_las_herramientas():
    async with Client(mcp) as cliente:
        herramientas = (await cliente.list_tools()).tools

    # Si se añade una herramienta y se olvida explicarla, este test falla.
    for herramienta in herramientas:
        assert herramienta.name in mcp.instructions


async def test_leer_factura(factura_simple):
    async with Client(mcp) as cliente:
        resultado = await cliente.call_tool("leer_factura", {"ruta": str(factura_simple)})

    assert not resultado.is_error
    assert resultado.structured_content["emisor"]["nif"] == "B12345674"


async def test_leer_factura_ubl():
    ruta = Path(__file__).parent / "ejemplos_ubl" / "factura_simple.xml"
    async with Client(mcp) as cliente:
        resultado = await cliente.call_tool("leer_factura", {"ruta": str(ruta)})

    assert not resultado.is_error
    assert resultado.structured_content["formato"] == "ubl"
    assert resultado.structured_content["facturas"][0]["numero"] == "F2026-001"


async def test_leer_factura_explica_el_error(tmp_path):
    ruta = str(tmp_path / "no_existe.xml")

    async with Client(mcp) as cliente:
        resultado = await cliente.call_tool("leer_factura", {"ruta": ruta})

    assert resultado.is_error
    assert "No se puede abrir el fichero" in resultado.content[0].text


async def test_resumen_iva(factura_retencion):
    argumentos = {"rutas": [str(factura_retencion)], "nif": "12345678Z"}

    async with Client(mcp) as cliente:
        resultado = await cliente.call_tool("resumen_iva", argumentos)

    assert resultado.structured_content["diferencia"] == "210.00"


async def test_exportar_resumen_iva(tmp_path, factura_simple):
    (tmp_path / "f.xml").write_bytes(factura_simple.read_bytes())
    argumentos = {"rutas": [str(tmp_path)], "nif": "12345678Z", "trimestre": "2026-T4"}

    async with Client(mcp) as cliente:
        resultado = await cliente.call_tool("exportar_resumen_iva", argumentos)

    guardado = tmp_path / "resumen_iva_2026-T4.xlsx"
    assert resultado.structured_content["fichero"] == str(guardado.resolve())
    assert guardado.exists()


@pytest.mark.parametrize(
    "extra, mensaje",
    [({"trimestre": "2020-T1"}, "No hay ninguna factura"), ({"destino": "x.xml"}, ".xlsx")],
)
async def test_exportar_explica_por_que_no_puede(factura_simple, extra, mensaje):
    argumentos = {"rutas": [str(factura_simple)], "nif": "12345678Z"} | extra

    async with Client(mcp) as cliente:
        resultado = await cliente.call_tool("exportar_resumen_iva", argumentos)

    assert resultado.is_error
    assert mensaje in resultado.content[0].text


async def test_buscar_facturas(factura_simple, factura_retencion):
    argumentos = {
        "rutas": [str(factura_simple), str(factura_retencion)],
        "nif": "12345678Z",
        "contraparte": "suministros",
        "importe_minimo": 100,
    }

    async with Client(mcp) as cliente:
        resultado = await cliente.call_tool("buscar_facturas", argumentos)

    assert not resultado.is_error
    (factura,) = resultado.structured_content["facturas"]
    assert factura["factura"] == "F2026001"
    assert factura["sentido"] == "recibida"


async def test_buscar_facturas_explica_un_filtro_mal_escrito(factura_simple):
    argumentos = {"rutas": [str(factura_simple)], "desde": "ayer"}

    async with Client(mcp) as cliente:
        resultado = await cliente.call_tool("buscar_facturas", argumentos)

    assert resultado.is_error
    assert "AAAA-MM-DD" in resultado.content[0].text


async def test_ver_factura(tmp_path, factura_simple):
    ruta = tmp_path / "f.xml"
    ruta.write_bytes(factura_simple.read_bytes())

    async with Client(mcp) as cliente:
        resultado = await cliente.call_tool("ver_factura", {"ruta": str(ruta)})

    assert resultado.structured_content["errores"] == 0
    assert (tmp_path / "f.html").is_file()


async def test_arranca_como_proceso(factura_retencion):
    """De extremo a extremo: lanza el servidor y habla con él por stdio."""
    servidor = StdioServerParameters(command=sys.executable, args=["-m", "mcp_facturae.servidor"])

    async with Client(servidor) as cliente:
        resultado = await cliente.call_tool("validar_factura", {"ruta": str(factura_retencion)})

    assert resultado.structured_content == {
        "valida": True,
        "para_administracion": False,
        "errores": [],
        "avisos": [],
    }
