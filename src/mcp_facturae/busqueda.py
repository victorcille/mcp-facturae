"""Busca facturas en ficheros o carpetas por proveedor/cliente, fecha, importe o número.

Devuelve una línea corta por factura (no el contenido entero) para que el asistente
pueda listar muchas sin llenar la conversación; el detalle de una concreta lo da
leer_factura con la "ruta" que aparece en cada resultado.
"""

import unicodedata
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

from mcp_facturae.lectura import ErrorLectura, leer_documento
from mcp_facturae.modelos import Factura, Parte
from mcp_facturae.nif import normalizar
from mcp_facturae.resumen import CLASES_RECTIFICATIVAS, ficheros

LIMITE_MAXIMO = 200


def buscar_facturas(
    rutas: list[str],
    nif: str | None = None,
    contraparte: str | None = None,
    numero: str | None = None,
    desde: str | None = None,
    hasta: str | None = None,
    importe_minimo: float | str | None = None,
    importe_maximo: float | str | None = None,
    limite: int = 50,
) -> dict:
    """Lista las facturas que cumplen todos los filtros indicados (los vacíos no filtran).

    Lanza ValueError si un filtro no tiene sentido (fecha mal escrita, límite fuera de rango).
    """
    if not 1 <= limite <= LIMITE_MAXIMO:
        raise ValueError(f"El límite debe estar entre 1 y {LIMITE_MAXIMO}")
    fecha_desde = _fecha(desde, "desde")
    fecha_hasta = _fecha(hasta, "hasta")
    if fecha_desde and fecha_hasta and fecha_desde > fecha_hasta:
        raise ValueError("'desde' es posterior a 'hasta'")
    minimo = _decimal(importe_minimo, "importe_minimo")
    maximo = _decimal(importe_maximo, "importe_maximo")
    titular = normalizar(nif) if nif else None

    excluidas: list[dict] = []

    def excluir(fichero: Path, motivo: str, factura: str | None = None) -> None:
        excluidas.append({"fichero": str(fichero), "factura": factura, "motivo": motivo})

    encontradas: list[dict] = []
    revisados = 0
    for fichero in ficheros(rutas, excluir):
        revisados += 1
        try:
            documento = leer_documento(fichero)
        except ErrorLectura as error:
            excluir(fichero, str(error))
            continue

        emisor, receptor = documento.emisor, documento.receptor
        sentido = _sentido(emisor, receptor, titular)
        for factura in documento.facturas:
            nombre = f"{factura.serie or ''}{factura.numero or ''}"
            if titular and sentido is None:  # igual que resumen_iva
                excluir(fichero, "El NIF indicado no es el del emisor ni el del receptor", nombre)
                continue
            if not _coincide_parte(contraparte, emisor, receptor, sentido):
                continue
            if numero and _plano(numero) not in _plano(nombre):
                continue

            if fecha_desde or fecha_hasta:
                fecha = _leer_fecha(factura.fecha_expedicion)
                if fecha is None:
                    excluir(fichero, "No tiene una fecha de expedición válida", nombre)
                    continue
                if (fecha_desde and fecha < fecha_desde) or (fecha_hasta and fecha > fecha_hasta):
                    continue

            total = factura.totales.total_factura
            if minimo is not None or maximo is not None:
                if total is None:
                    excluir(fichero, "No tiene importe total, no se puede filtrar", nombre)
                    continue
                if (minimo is not None and total < minimo) or (
                    maximo is not None and total > maximo
                ):
                    continue

            encontradas.append(_fila(fichero, factura, nombre, emisor, receptor, sentido))

    encontradas.sort(key=lambda f: (f["fecha"] or "", f["fichero"], f["factura"]))
    return {
        "encontradas": len(encontradas),
        "devueltas": min(len(encontradas), limite),
        "truncado": len(encontradas) > limite,
        "ficheros_revisados": revisados,
        "facturas": encontradas[:limite],
        "excluidas": excluidas,
    }


def _fila(
    fichero: Path,
    factura: Factura,
    nombre: str,
    emisor: Parte,
    receptor: Parte,
    sentido: str | None,
) -> dict:
    totales = factura.totales
    return {
        "fichero": fichero.name,
        "ruta": str(fichero.resolve()),
        "factura": nombre,
        "rectificativa": factura.clase in CLASES_RECTIFICATIVAS,
        "fecha": factura.fecha_expedicion,
        "sentido": sentido,
        "emisor": {"nif": emisor.nif, "nombre": emisor.nombre},
        "receptor": {"nif": receptor.nif, "nombre": receptor.nombre},
        "moneda": factura.moneda,
        "base": _importe(totales.base_imponible),
        "iva": _importe(totales.impuestos_repercutidos),
        "total": _importe(totales.total_factura),
    }


def _sentido(emisor: Parte, receptor: Parte, titular: str | None) -> str | None:
    """ "emitida" o "recibida" respecto al titular; None si no se indicó o no aparece."""
    if titular is None:
        return None
    if emisor.nif and normalizar(emisor.nif) == titular:
        return "emitida"
    if receptor.nif and normalizar(receptor.nif) == titular:
        return "recibida"
    return None


def _coincide_parte(texto: str | None, emisor: Parte, receptor: Parte, sentido: str | None) -> bool:
    """Busca el texto en el nombre o NIF de la otra parte (o de ambas, sin NIF del titular)."""
    if not texto:
        return True
    if sentido == "emitida":
        partes = [receptor]
    elif sentido == "recibida":
        partes = [emisor]
    else:
        partes = [emisor, receptor]
    buscado = _plano(texto)
    nif_buscado = normalizar(texto)
    return any(
        buscado in _plano(parte.nombre or "") or nif_buscado in normalizar(parte.nif or "")
        for parte in partes
    )


def _plano(texto: str) -> str:
    """Minúsculas y sin tildes, para que "garcia" encuentre "García"."""
    descompuesto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in descompuesto if not unicodedata.combining(c)).casefold()


def _fecha(texto: str | None, campo: str) -> date | None:
    if not texto:
        return None
    fecha = _leer_fecha(texto)
    if fecha is None:
        raise ValueError(f"'{campo}' debe ser una fecha AAAA-MM-DD, no {texto!r}")
    return fecha


def _leer_fecha(texto: str | None) -> date | None:
    try:
        return date.fromisoformat((texto or "")[:10]) if len(texto or "") >= 10 else None
    except ValueError:
        return None


def _decimal(valor: float | str | None, campo: str) -> Decimal | None:
    if valor is None or valor == "":
        return None
    try:
        numero = Decimal(str(valor))
    except InvalidOperation:
        numero = None
    if numero is None or not numero.is_finite():  # "NaN" e "Infinity" también son Decimal
        raise ValueError(f"'{campo}' debe ser un número, no {valor!r}")
    return numero


def _importe(valor: Decimal | None) -> str | None:
    return None if valor is None else f"{valor.quantize(Decimal('0.01'), ROUND_HALF_UP):f}"
