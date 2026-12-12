"""Herramientas para trabajar con facturas electrónicas en formato Facturae."""

from mcp_facturae.lectura import ErrorLectura, leer_factura
from mcp_facturae.validacion import validar_factura

__all__ = ["ErrorLectura", "leer_factura", "validar_factura"]


def main() -> None:
    """Punto de entrada del comando `mcp-facturae` (el servidor MCP llega en la semana 2)."""
    print("mcp-facturae: el servidor MCP todavía no está implementado.")
