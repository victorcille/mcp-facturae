"""Prueban el servidor como lo usaría un asistente: a través de un cliente MCP.

MCP es asíncrono. `async`/`await` permite esperar respuestas sin bloquear; el
marcador `anyio` hace que pytest sepa ejecutar este tipo de tests.
"""

import sys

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

    assert {h.name for h in herramientas} == {"leer_factura", "validar_factura"}
    for herramienta in herramientas:
        assert herramienta.description
        assert herramienta.input_schema["required"] == ["ruta"]
        assert herramienta.annotations.read_only_hint


async def test_leer_factura(factura_simple):
    async with Client(mcp) as cliente:
        resultado = await cliente.call_tool("leer_factura", {"ruta": str(factura_simple)})

    assert not resultado.is_error
    assert resultado.structured_content["emisor"]["nif"] == "B12345674"


async def test_leer_factura_explica_el_error(tmp_path):
    ruta = str(tmp_path / "no_existe.xml")

    async with Client(mcp) as cliente:
        resultado = await cliente.call_tool("leer_factura", {"ruta": ruta})

    assert resultado.is_error
    assert "No se puede abrir el fichero" in resultado.content[0].text


async def test_arranca_como_proceso(factura_retencion):
    """De extremo a extremo: lanza el servidor y habla con él por stdio."""
    servidor = StdioServerParameters(command=sys.executable, args=["-m", "mcp_facturae.servidor"])

    async with Client(servidor) as cliente:
        resultado = await cliente.call_tool("validar_factura", {"ruta": str(factura_retencion)})

    assert resultado.structured_content == {"valida": True, "errores": [], "avisos": []}
