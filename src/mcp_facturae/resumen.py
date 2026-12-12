"""Resumen de IVA de un conjunto de facturas, como ayuda para el modelo 303.

- IVA devengado: facturas que emite el titular del NIF.
- IVA deducible: facturas que recibe, desglosadas además por proveedor.

No es el modelo 303: da por deducible toda la cuota de las facturas recibidas y no
trata aparte casos como las operaciones intracomunitarias o la inversión del
sujeto pasivo. Lo que no puede resolver lo indica en "avisos".
"""

from collections import defaultdict
from collections.abc import Iterator
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from mcp_facturae.lectura import ErrorLectura, leer_documento
from mcp_facturae.modelos import Factura, Parte
from mcp_facturae.nif import es_nif_valido, normalizar
from mcp_facturae.validacion import IVA, validar_documento

EXTENSIONES = {".xml", ".xsig"}
CLASES_RECTIFICATIVAS = {"OR", "CR"}
CERO = Decimal("0")


class Acumulado:
    """Suma base, cuota y recargo por cada porcentaje de IVA."""

    def __init__(self) -> None:
        # porcentaje -> [base, cuota, recargo]
        self.tipos: dict[Decimal, list[Decimal]] = defaultdict(lambda: [CERO, CERO, CERO])

    def sumar(self, factura: Factura) -> None:
        for impuesto in factura.impuestos_repercutidos:
            if impuesto.tipo_impuesto != IVA or impuesto.porcentaje is None:
                continue
            totales = self.tipos[impuesto.porcentaje]
            totales[0] += impuesto.base or CERO
            totales[1] += impuesto.cuota or CERO
            totales[2] += impuesto.cuota_recargo or CERO

    def total(self, posicion: int) -> Decimal:
        return sum((t[posicion] for t in self.tipos.values()), CERO)

    def a_dict(self) -> dict:
        return {
            "por_tipo": [
                {
                    "porcentaje": f"{porcentaje.normalize():f}",
                    "base": _importe(base),
                    "cuota": _importe(cuota),
                    "recargo": _importe(recargo),
                }
                # De mayor a menor porcentaje.
                for porcentaje, (base, cuota, recargo) in sorted(self.tipos.items(), reverse=True)
            ],
            "base_total": _importe(self.total(0)),
            "cuota_total": _importe(self.total(1)),
            "recargo_total": _importe(self.total(2)),
        }


def resumen_iva(rutas: list[str], nif: str) -> dict:
    """Resume el IVA de las facturas en `rutas` (ficheros o carpetas) para `nif`.

    Lanza ValueError si el NIF no es válido.
    """
    if not es_nif_valido(nif):
        raise ValueError(f"El NIF no es válido: {nif}")
    titular = normalizar(nif)

    devengado = Acumulado()
    deducible = Acumulado()
    proveedores: dict[str, dict] = {}
    excluidas: list[dict] = []
    avisos: list[str] = []
    vistas: set[tuple] = set()
    trimestres: set[str] = set()
    incluidas = 0

    def excluir(fichero: Path, motivo: str, factura: str | None = None) -> None:
        excluidas.append({"fichero": str(fichero), "factura": factura, "motivo": motivo})

    for fichero in _ficheros(rutas, excluir):
        try:
            documento = leer_documento(fichero)
        except ErrorLectura as error:
            excluir(fichero, str(error))
            continue

        emisor, receptor = documento.emisor, documento.receptor
        es_emisor = _mismo_nif(emisor, titular)
        es_receptor = _mismo_nif(receptor, titular)
        if es_emisor == es_receptor:
            excluir(fichero, "El NIF indicado debe ser el del emisor o el del receptor")
            continue

        errores = validar_documento(documento, para_face=False)["errores"]
        if errores:
            avisos.append(
                f"{fichero.name} tiene {len(errores)} error(es) de validación; "
                "sus importes se han sumado tal como figuran. Revísalo con validar_factura."
            )

        for factura in documento.facturas:
            numero = f"{factura.serie or ''}{factura.numero or ''}"
            if factura.moneda not in (None, "EUR"):
                excluir(fichero, f"Moneda distinta del euro: {factura.moneda}", numero)
                continue

            # Contar dos veces la misma factura falsearía la declaración.
            año = (factura.fecha_expedicion or "")[:4]
            clave = (normalizar(emisor.nif or ""), factura.serie, factura.numero, año)
            if factura.numero is not None and clave in vistas:
                excluir(fichero, "Factura repetida", numero)
                continue
            vistas.add(clave)

            incluidas += 1
            if trimestre := _trimestre(factura):
                trimestres.add(trimestre)
            avisos.extend(_avisos_factura(factura, numero, receptor if es_emisor else emisor))

            if es_emisor:
                devengado.sumar(factura)
            else:
                deducible.sumar(factura)
                proveedor = proveedores.setdefault(
                    normalizar(emisor.nif or ""),
                    {"nombre": emisor.nombre, "facturas": 0, "acumulado": Acumulado()},
                )
                proveedor["facturas"] += 1
                proveedor["acumulado"].sumar(factura)

    if len(trimestres) > 1:
        avisos.append(f"Hay facturas de varios trimestres: {', '.join(sorted(trimestres))}")
    if deducible.total(2):
        avisos.append("Hay recargo de equivalencia en facturas recibidas; no se ha deducido.")

    diferencia = devengado.total(1) + devengado.total(2) - deducible.total(1)
    return {
        "nif": titular,
        "facturas_incluidas": incluidas,
        "trimestres": sorted(trimestres),
        "devengado": devengado.a_dict(),
        "deducible": deducible.a_dict()
        | {
            "por_proveedor": [
                {"nif": nif_proveedor, "nombre": p["nombre"], "facturas": p["facturas"]}
                | p["acumulado"].a_dict()
                for nif_proveedor, p in sorted(proveedores.items())
            ]
        },
        # Positiva: a ingresar. Negativa: a compensar o devolver.
        "diferencia": _importe(diferencia),
        "excluidas": excluidas,
        "avisos": avisos,
    }


def _ficheros(rutas: list[str], excluir) -> Iterator[Path]:
    """Recorre las rutas; de una carpeta toma sus .xml y .xsig (sin subcarpetas).

    `yield` convierte la función en un generador, como en PHP.
    """
    for ruta in map(Path, rutas):
        if not ruta.is_dir():
            yield ruta
            continue
        try:
            encontrados = sorted(f for f in ruta.iterdir() if f.suffix.lower() in EXTENSIONES)
        except OSError as error:
            excluir(ruta, f"No se puede leer la carpeta: {error}")
            continue
        if not encontrados:
            excluir(ruta, "La carpeta no contiene ficheros .xml ni .xsig")
        yield from encontrados


def _mismo_nif(parte: Parte, titular: str) -> bool:
    return parte.nif is not None and normalizar(parte.nif) == titular


def _trimestre(factura: Factura) -> str | None:
    """ "2026-T4" según la fecha de operación o, si no hay, la de expedición."""
    fecha = factura.fecha_operacion or factura.fecha_expedicion or ""
    año, mes = fecha[:4], fecha[5:7]
    if not (año.isdigit() and mes.isdigit() and 1 <= int(mes) <= 12):
        return None
    return f"{año}-T{(int(mes) - 1) // 3 + 1}"


def _avisos_factura(factura: Factura, numero: str, otra_parte: Parte) -> Iterator[str]:
    if factura.clase in CLASES_RECTIFICATIVAS:
        yield (
            f"{numero} es rectificativa y se ha sumado tal cual. Si sustituye por completo "
            "a la original, no incluyas la original."
        )
    if otra_parte.tipo_residencia in ("U", "E"):
        yield (
            f"{numero} es con un no residente ({otra_parte.nombre}); en el 303 puede "
            "ir en otra casilla."
        )
    if any(i.tipo_impuesto != IVA for i in factura.impuestos_repercutidos):
        yield f"{numero} incluye impuestos distintos del IVA, que no se han sumado."


def _importe(valor: Decimal) -> str:
    return f"{valor.quantize(Decimal('0.01'), ROUND_HALF_UP):f}"
