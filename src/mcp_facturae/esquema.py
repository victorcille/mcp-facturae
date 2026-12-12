"""Validación contra el esquema XSD oficial de Facturae.

Los esquemas van dentro del paquete (ver `esquemas/AVISOS.md`), así que no hace falta
conexión y el contenido de la factura no sale del ordenador.
"""

from functools import lru_cache
from io import BytesIO
from pathlib import Path

import xmlschema
from defusedxml import DefusedXmlException
from defusedxml import ElementTree as SafeET

from mcp_facturae.lectura import NAMESPACES

CARPETA = Path(__file__).parent / "esquemas"
FIRMA = "http://www.w3.org/2000/09/xmldsig#"
MAXIMO = 20  # más errores que estos no ayudan a quien los lee


# `lru_cache` guarda el resultado: cada esquema se carga solo la primera vez.
@lru_cache
def _esquema(version: str) -> xmlschema.XMLSchema:
    return xmlschema.XMLSchema(
        str(CARPETA / f"Facturaev{version.replace('.', '_')}.xsd"),
        # El XSD de Facturae importa el de la firma desde w3.org: se usa la copia local.
        locations={FIRMA: str(CARPETA / "xmldsig-core-schema.xsd")},
        allow="local",
    )


def comprobar(contenido: bytes) -> list[str]:
    """Devuelve los incumplimientos del XSD, uno por campo y en español.

    Si el fichero no es un XML Facturae no devuelve nada: eso ya lo señala la lectura.
    """
    try:
        raiz = SafeET.fromstring(contenido)
    except (SafeET.ParseError, DefusedXmlException):
        return []
    namespace = raiz.tag.rpartition("}")[0].lstrip("{")
    version = NAMESPACES.get(namespace)
    if version is None:
        return []

    recurso = xmlschema.XMLResource(BytesIO(contenido), defuse="always")
    mensajes: dict[str, str] = {}  # por ruta: un campo mal puede incumplir varias reglas
    # `use_location_hints=False`: se ignoran los esquemas que proponga la propia factura.
    for error in _esquema(version).iter_errors(recurso, use_location_hints=False):
        # "/fe:Facturae/Invoices/..." -> "Invoices/..."
        ruta = (error.path or "").lstrip("/").partition("/")[2] or "Facturae"
        mensajes.setdefault(ruta, f"{ruta}: {_explicar(error)}")

    lista = list(mensajes.values())
    if len(lista) > MAXIMO:
        lista[MAXIMO:] = [f"Y {len(lista) - MAXIMO} incumplimientos más"]
    return lista


def _explicar(error: xmlschema.XMLSchemaValidationError) -> str:
    if isinstance(error, xmlschema.XMLSchemaChildrenValidationError):
        return _explicar_hijos(error.invalid_tag, _nombres(error.expected))

    validador = type(error.validator).__name__
    valor = repr(error.obj if len(str(error.obj)) <= 40 else f"{str(error.obj)[:40]}…")
    if validador == "XsdEnumerationFacets":
        permitidos = [str(v) for v in error.validator.enumeration]
        detalle = f" (admite {', '.join(permitidos)})" if len(permitidos) <= 12 else ""
        return f"valor no permitido: {valor}{detalle}"
    if validador == "XsdMaxLengthFacet":
        return f"demasiado largo: {valor} (máximo {error.validator.value} caracteres)"
    if validador == "XsdMinLengthFacet":
        return f"demasiado corto: {valor} (mínimo {error.validator.value} caracteres)"
    if isinstance(error.obj, str):
        return f"formato no válido: {valor}"
    return " ".join(str(error.reason).split())[:200]


def _explicar_hijos(sobrante: str | None, esperados: list[str]) -> str:
    esperado = " o ".join(esperados)
    if sobrante is None:
        return f"está incompleto, falta {esperado or 'algún elemento'}"
    sobrante = sobrante.rpartition("}")[2]
    if not esperado:
        return f"sobra el elemento {sobrante}"
    return f"{sobrante} no puede ir ahí; antes se esperaba {esperado}"


def _nombres(esperados) -> list[str]:
    if esperados is None:
        return []
    if not isinstance(esperados, list):
        esperados = [esperados]
    return [nombre for e in esperados if (nombre := getattr(e, "local_name", None))]
