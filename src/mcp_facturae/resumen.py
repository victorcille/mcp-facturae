"""Resumen de IVA de un conjunto de facturas, como ayuda para el modelo 303.

- IVA devengado: facturas que emite el titular del NIF.
- IVA deducible: facturas que recibe, desglosadas además por proveedor.

Cada factura cuenta en el trimestre de su fecha de operación o, si no la tiene, de
expedición; las rectificativas, en el de expedición. Una rectificativa íntegra
sustituye a la original, así que se suma entera y se resta la original.

No es el modelo 303: da por deducible toda la cuota de las facturas recibidas y no
trata aparte casos como las operaciones intracomunitarias o la inversión del
sujeto pasivo. Lo que no puede resolver lo indica en "avisos".
"""

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from mcp_facturae.lectura import ErrorLectura, leer_documento
from mcp_facturae.modelos import Factura, Parte
from mcp_facturae.nif import es_nif_valido, normalizar
from mcp_facturae.validacion import IVA, validar_documento

EXTENSIONES = {".xml", ".xsig"}
CLASES_RECTIFICATIVAS = {"OR", "CR"}
# Códigos de CorrectionMethod en Facturae.
INTEGRA = "01"  # la rectificativa sustituye a la original
POR_DIFERENCIAS = {"02", "03"}  # sus importes ya son la diferencia
CERO = Decimal("0")


class Acumulado:
    """Suma base, cuota y recargo por cada porcentaje de IVA."""

    def __init__(self) -> None:
        # porcentaje -> [base, cuota, recargo]
        self.tipos: dict[Decimal, list[Decimal]] = defaultdict(lambda: [CERO, CERO, CERO])

    def sumar(self, factura: Factura, signo: int = 1) -> None:
        """Con signo -1 resta la factura."""
        for impuesto in factura.impuestos_repercutidos:
            if impuesto.tipo_impuesto != IVA or impuesto.porcentaje is None:
                continue
            totales = self.tipos[impuesto.porcentaje]
            totales[0] += signo * (impuesto.base or CERO)
            totales[1] += signo * (impuesto.cuota or CERO)
            totales[2] += signo * (impuesto.cuota_recargo or CERO)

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


@dataclass
class Entrada:
    """Una factura que se puede sumar, con lo que hace falta saber de ella."""

    fichero: Path
    factura: Factura
    emisor: Parte
    otra_parte: Parte  # el cliente si es emitida, el proveedor si es recibida
    emitida: bool
    errores: int
    sin_validar: bool = False  # UBL: aún no se valida

    @property
    def numero(self) -> str:
        return f"{self.factura.serie or ''}{self.factura.numero or ''}"


def resumen_iva(rutas: list[str], nif: str, trimestre: str | None = None) -> dict:
    """Resume el IVA de las facturas en `rutas` (ficheros o carpetas) para `nif`.

    Con `trimestre` ("2026-T4") solo suma las de ese periodo.
    Lanza ValueError si el NIF o el trimestre no son válidos.
    """
    if not es_nif_valido(nif):
        raise ValueError(f"El NIF no es válido: {nif}")
    if trimestre is not None:
        trimestre = trimestre.strip().upper()
        if not re.fullmatch(r"\d{4}-T[1-4]", trimestre):
            raise ValueError(f'El trimestre se escribe como "2026-T4", no {trimestre!r}')
    titular = normalizar(nif)

    devengado = Acumulado()
    deducible = Acumulado()
    proveedores: dict[str, dict] = {}
    excluidas: list[dict] = []
    detalle: list[dict] = []
    avisos: list[str] = []
    trimestres: set[str] = set()
    con_errores: set[Path] = set()
    sustituidas: set[int] = set()
    incluidas = 0

    def excluir(fichero: Path, motivo: str, factura: str | None = None) -> None:
        excluidas.append({"fichero": str(fichero), "factura": factura, "motivo": motivo})

    def anotar(entrada: Entrada, periodo: str | None, signo: int = 1, sustituida_por=None):
        """Suma (o resta) una factura en los totales y la apunta en el detalle."""
        factura = entrada.factura
        if entrada.emitida:
            devengado.sumar(factura, signo)
        else:
            deducible.sumar(factura, signo)
            proveedor = proveedores.setdefault(
                normalizar(entrada.emisor.nif or ""),
                {"nombre": entrada.emisor.nombre, "facturas": 0, "acumulado": Acumulado()},
            )
            proveedor["facturas"] += 1 if signo > 0 else 0
            proveedor["acumulado"].sumar(factura, signo)

        propio = Acumulado()
        propio.sumar(factura, signo)
        detalle.append(
            {
                "fichero": str(entrada.fichero),
                "factura": entrada.numero,
                "tipo": "emitida" if entrada.emitida else "recibida",
                "fecha": factura.fecha_expedicion,
                "trimestre": periodo,
                "nif": entrada.otra_parte.nif,
                "nombre": entrada.otra_parte.nombre,
                "base": _importe(propio.total(0)),
                "cuota": _importe(propio.total(1)),
                "recargo": _importe(propio.total(2)),
                "sustituida_por": sustituida_por,
            }
        )

    # Primero se leen todas: una rectificativa puede necesitar una original que está
    # en otro fichero o en otro trimestre.
    entradas = list(_entradas(rutas, titular, excluir))

    for entrada in entradas:
        factura = entrada.factura
        periodo = _trimestre(factura)
        if trimestre is not None and periodo != trimestre:
            motivo = f"Es de otro trimestre ({periodo})" if periodo else "No tiene fecha"
            excluir(entrada.fichero, motivo, entrada.numero)
            continue

        incluidas += 1
        if periodo:
            trimestres.add(periodo)
        if entrada.sin_validar and entrada.fichero not in con_errores:
            con_errores.add(entrada.fichero)  # un solo aviso por fichero
            avisos.append(
                f"{entrada.fichero.name} es UBL y no se valida: sus importes se han sumado "
                "tal como figuran, sin comprobar que cuadren."
            )
        if entrada.errores and entrada.fichero not in con_errores:
            con_errores.add(entrada.fichero)
            avisos.append(
                f"{entrada.fichero.name} tiene {entrada.errores} error(es) de validación; "
                "sus importes se han sumado tal como figuran. Revísalo con validar_factura."
            )
        avisos.extend(_avisos_factura(factura, entrada.numero, entrada.otra_parte))
        anotar(entrada, periodo)

        if factura.clase not in CLASES_RECTIFICATIVAS:
            continue
        if factura.metodo_correccion in POR_DIFERENCIAS:
            continue
        original, problema = _original(entrada, entradas)
        if original is not None and id(original) in sustituidas:
            original, problema = None, "ya la había sustituido otra rectificativa"
        if original is None:
            avisos.append(
                f"{entrada.numero} es rectificativa y se ha sumado tal cual: {problema}. "
                "Comprueba que la original no esté contada dos veces."
            )
            continue
        sustituidas.add(id(original))
        anotar(original, periodo, signo=-1, sustituida_por=entrada.numero)
        avisos.append(
            f"{entrada.numero} sustituye a {original.numero}: se ha restado "
            f"{original.numero} para contar solo la diferencia."
        )

    if trimestre is None and len(trimestres) > 1:
        avisos.append(
            f"Hay facturas de varios trimestres: {', '.join(sorted(trimestres))}. "
            "Para el 303, pide un solo trimestre."
        )
    if deducible.total(2):
        avisos.append("Hay recargo de equivalencia en facturas recibidas; no se ha deducido.")

    diferencia = devengado.total(1) + devengado.total(2) - deducible.total(1)
    return {
        "nif": titular,
        "periodo": trimestre,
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
        "facturas": detalle,
        "excluidas": excluidas,
        "avisos": avisos,
    }


def _entradas(rutas: list[str], titular: str, excluir) -> Iterator[Entrada]:
    """Lee los ficheros y descarta las facturas que no se pueden sumar."""
    vistas: set[tuple] = set()
    for fichero in ficheros(rutas, excluir):
        try:
            documento = leer_documento(fichero)
        except ErrorLectura as error:
            excluir(fichero, str(error))
            continue

        emisor, receptor = documento.emisor, documento.receptor
        es_emisor = _mismo_nif(emisor, titular)
        if es_emisor == _mismo_nif(receptor, titular):
            excluir(fichero, "El NIF indicado debe ser el del emisor o el del receptor")
            continue

        sin_validar = documento.formato == "ubl"
        errores = 0 if sin_validar else len(validar_documento(documento, False)["errores"])
        for factura in documento.facturas:
            entrada = Entrada(
                fichero=fichero,
                factura=factura,
                emisor=emisor,
                otra_parte=receptor if es_emisor else emisor,
                emitida=es_emisor,
                errores=errores,
                sin_validar=sin_validar,
            )
            if factura.moneda not in (None, "EUR"):
                excluir(fichero, f"Moneda distinta del euro: {factura.moneda}", entrada.numero)
                continue

            # Contar dos veces la misma factura falsearía la declaración.
            año = (factura.fecha_expedicion or "")[:4]
            clave = (normalizar(emisor.nif or ""), factura.serie, factura.numero, año)
            if factura.numero is not None and clave in vistas:
                excluir(fichero, "Factura repetida", entrada.numero)
                continue
            vistas.add(clave)
            yield entrada


def _original(rectificativa: Entrada, entradas: list[Entrada]) -> tuple[Entrada | None, str | None]:
    """Busca la factura que una rectificativa íntegra sustituye.

    Devuelve (original, None) o (None, motivo por el que no se puede restar).
    """
    factura = rectificativa.factura
    if factura.metodo_correccion != INTEGRA or factura.numero_rectificada is None:
        return None, "no indica que sustituya por completo a una factura concreta"
    base = factura.totales.base_imponible
    if base is not None and base < 0:
        return None, "sus importes son negativos, como en una rectificación por diferencias"

    candidatas = [
        e
        for e in entradas
        if e is not rectificativa
        and e.emitida == rectificativa.emitida
        and normalizar(e.emisor.nif or "") == normalizar(rectificativa.emisor.nif or "")
        and normalizar(e.otra_parte.nif or "") == normalizar(rectificativa.otra_parte.nif or "")
        and e.factura.numero == factura.numero_rectificada
        # La serie de la original es opcional en la rectificativa.
        and factura.serie_rectificada in (None, e.factura.serie)
    ]
    if len(candidatas) != 1:
        nombre = f"{factura.serie_rectificada or ''}{factura.numero_rectificada}"
        cuantas = "no está" if not candidatas else "aparece varias veces"
        return None, f"la original ({nombre}) {cuantas} entre las facturas indicadas"
    return candidatas[0], None


def ficheros(rutas: list[str], excluir) -> Iterator[Path]:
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
    if otra_parte.tipo_residencia in ("U", "E"):
        yield (
            f"{numero} es con un no residente ({otra_parte.nombre}); en el 303 puede "
            "ir en otra casilla."
        )
    if any(i.tipo_impuesto != IVA for i in factura.impuestos_repercutidos):
        yield f"{numero} incluye impuestos distintos del IVA, que no se han sumado."


def _importe(valor: Decimal) -> str:
    return f"{valor.quantize(Decimal('0.01'), ROUND_HALF_UP):f}"
