"""Validación contra el esquema XSD oficial: el de Facturae o el de UBL 2.1 (OASIS).

Los esquemas van dentro del paquete (ver `esquemas/AVISOS.md`), así que no hace falta
conexión y el contenido de la factura no sale del ordenador.
"""

import re
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import NamedTuple

import xmlschema
from defusedxml import DefusedXmlException
from defusedxml import ElementTree as SafeET

from mcp_facturae.lectura import NAMESPACES, RAICES_UBL

CARPETA = Path(__file__).parent / "esquemas"
FIRMA = "http://www.w3.org/2000/09/xmldsig#"
MAXIMO = 20  # más errores que estos no ayudan a quien los lee


class Incumplimiento(NamedTuple):
    """Un campo que no cumple el XSD."""

    mensaje: str  # "Invoices/Invoice/InvoiceIssueData/IssueDate: formato no válido: ..."
    # Qué campos señala, sin índices ("Tax[1]" -> "Tax"): la ruta del campo mal escrito o,
    # si falta algo, la ruta de cada elemento que se esperaba. Sirve para saber si otra
    # comprobación ya ha dado el mismo aviso.
    claves: tuple[str, ...]


# `lru_cache` guarda el resultado: cada esquema se carga solo la primera vez.
@lru_cache
def _esquema(version: str) -> xmlschema.XMLSchema:
    return xmlschema.XMLSchema(
        str(CARPETA / f"Facturaev{version.replace('.', '_')}.xsd"),
        # El XSD de Facturae importa el de la firma desde w3.org: se usa la copia local.
        locations={FIRMA: str(CARPETA / "xmldsig-core-schema.xsd")},
        allow="local",
    )


@lru_cache
def _esquema_ubl(documento: str) -> xmlschema.XMLSchema:
    """`documento` es "Invoice" o "CreditNote". Sus XSD importan a los de `ubl/common`."""
    return xmlschema.XMLSchema(
        str(CARPETA / "ubl" / "maindoc" / f"UBL-{documento}-2.1.xsd"), allow="local"
    )


def comprobar(contenido: bytes) -> list[str]:
    """Devuelve los mensajes de `incumplimientos`, sin pasarse de `MAXIMO`."""
    return limitar([i.mensaje for i in incumplimientos(contenido)])


def limitar(mensajes: list[str]) -> list[str]:
    if len(mensajes) > MAXIMO:
        return mensajes[:MAXIMO] + [f"Y {len(mensajes) - MAXIMO} incumplimientos más"]
    return mensajes


def incumplimientos(contenido: bytes) -> list[Incumplimiento]:
    """Devuelve los incumplimientos del XSD, uno por campo y en español.

    Si el fichero no es un XML Facturae ni UBL no devuelve nada: eso ya lo señala la lectura.
    """
    try:
        raiz = SafeET.fromstring(contenido)
    except (SafeET.ParseError, DefusedXmlException):
        return []
    namespace, _, nombre = raiz.tag.rpartition("}")
    namespace = namespace.lstrip("{")
    if (namespace, nombre) in RAICES_UBL:
        esquema = _esquema_ubl(nombre)
    elif namespace in NAMESPACES:
        esquema = _esquema(NAMESPACES[namespace])
    else:
        return []

    recurso = xmlschema.XMLResource(BytesIO(contenido), defuse="always")
    encontrados: dict[str, Incumplimiento] = {}  # por ruta: un campo puede incumplir varias reglas
    # `use_location_hints=False`: se ignoran los esquemas que proponga la propia factura.
    for error in esquema.iter_errors(recurso, use_location_hints=False):
        # "/fe:Facturae/Invoices/..." -> "Invoices/...". En UBL llevan prefijo: "cbc:IssueDate".
        ruta = (error.path or "").lstrip("/").partition("/")[2] or nombre
        if ruta in encontrados:
            continue
        sin_indices = re.sub(r"\[\d+\]", "", ruta)
        claves = (sin_indices,)
        if isinstance(error, xmlschema.XMLSchemaChildrenValidationError):
            esperados = _nombres(error.expected)
            claves = tuple(f"{sin_indices}/{nombre}" for nombre in esperados) or claves
        encontrados[ruta] = Incumplimiento(f"{ruta}: {_explicar(error)}", claves)
    return list(encontrados.values())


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
