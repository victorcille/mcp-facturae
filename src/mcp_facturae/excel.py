"""Exporta el resumen de IVA a un libro de Excel, por ejemplo para la gestoría.

Los nombres y números vienen de facturas de terceros. Excel ejecutaría como fórmula
un texto que empiece por "=", así que todos los textos se marcan como texto.

El libro puede acabar en manos de otra persona, así que de cada fichero solo se pone
el nombre: la ruta completa delata el usuario y las carpetas del equipo.
"""

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.worksheet.worksheet import Worksheet

FORMATO_IMPORTE = "#,##0.00"


def guardar_excel(resumen: dict, destino: Path) -> Path:
    """Escribe el libro en `destino` y devuelve la ruta usada.

    Nunca sobrescribe: si el fichero existe, añade " (2)", " (3)"...
    """
    libro = Workbook()
    libro.properties.creator = "mcp-facturae"
    _hoja_resumen(libro.active, resumen)
    _hoja_proveedores(libro.create_sheet("Proveedores"), resumen)
    _hoja_facturas(libro.create_sheet("Facturas"), resumen)
    _hoja_avisos(libro.create_sheet("Avisos"), resumen)

    libre = destino
    numero = 1
    while libre.exists():
        numero += 1
        libre = destino.with_name(f"{destino.stem} ({numero}){destino.suffix}")
    libro.save(libre)
    return libre


def _fila(hoja: Worksheet, valores: list, negrita: bool = False, importes: tuple = ()) -> None:
    """Añade una fila. `importes` son las posiciones (desde 0) que son dinero."""
    hoja.append([float(v) if i in importes else v for i, v in enumerate(valores)])
    for i, celda in enumerate(hoja[hoja.max_row]):
        if isinstance(celda.value, str):
            celda.data_type = "s"  # texto, nunca fórmula
        if i in importes:
            celda.number_format = FORMATO_IMPORTE
        if negrita:
            celda.font = Font(bold=True)


def _anchos(hoja: Worksheet, *anchos: int) -> None:
    for letra, ancho in zip("ABCDEFGHIJKL", anchos, strict=False):
        hoja.column_dimensions[letra].width = ancho


def _hoja_resumen(hoja: Worksheet, resumen: dict) -> None:
    hoja.title = "Resumen"
    _anchos(hoja, 22, 16, 16, 16)
    _fila(hoja, ["Resumen de IVA"], negrita=True)
    _fila(hoja, ["NIF", resumen["nif"]])
    periodo = resumen["periodo"] or ", ".join(resumen["trimestres"]) or "sin facturas"
    _fila(hoja, ["Periodo", periodo])
    _fila(hoja, ["Facturas incluidas", resumen["facturas_incluidas"]])

    for titulo, bloque in (("IVA devengado", "devengado"), ("IVA deducible", "deducible")):
        datos = resumen[bloque]
        hoja.append([])
        _fila(hoja, [titulo], negrita=True)
        _fila(hoja, ["Tipo (%)", "Base", "Cuota", "Recargo"], negrita=True)
        for tipo in datos["por_tipo"]:
            _fila(
                hoja,
                # El porcentaje va como número: como texto, Excel lo marca en verde.
                [float(tipo["porcentaje"]), tipo["base"], tipo["cuota"], tipo["recargo"]],
                importes=(1, 2, 3),
            )
        totales = [datos["base_total"], datos["cuota_total"], datos["recargo_total"]]
        _fila(hoja, ["Total", *totales], negrita=True, importes=(1, 2, 3))

    hoja.append([])
    _fila(hoja, ["Diferencia", resumen["diferencia"]], negrita=True, importes=(1,))
    _fila(hoja, ["Positiva: a ingresar. Negativa: a compensar o devolver."])
    _fila(hoja, ["Cifras orientativas: no es la declaración. Revisa la hoja de avisos."])


def _hoja_proveedores(hoja: Worksheet, resumen: dict) -> None:
    _anchos(hoja, 14, 40, 10, 16, 16, 16)
    _fila(hoja, ["NIF", "Proveedor", "Facturas", "Base", "Cuota", "Recargo"], negrita=True)
    for p in resumen["deducible"]["por_proveedor"]:
        _fila(
            hoja,
            [
                p["nif"],
                p["nombre"],
                p["facturas"],
                p["base_total"],
                p["cuota_total"],
                p["recargo_total"],
            ],
            importes=(3, 4, 5),
        )


def _hoja_facturas(hoja: Worksheet, resumen: dict) -> None:
    """Una fila por cada importe sumado o restado: las columnas cuadran con el resumen."""
    _anchos(hoja, 10, 16, 12, 10, 14, 40, 14, 14, 12, 18, 50)
    _fila(
        hoja,
        ["Tipo", "Factura", "Fecha", "Trimestre", "NIF", "Cliente o proveedor"]
        + ["Base", "Cuota", "Recargo", "Restada por", "Fichero"],
        negrita=True,
    )
    for f in resumen["facturas"]:
        _fila(
            hoja,
            [f["tipo"], f["factura"], f["fecha"], f["trimestre"], f["nif"], f["nombre"]]
            + [f["base"], f["cuota"], f["recargo"], f["sustituida_por"], Path(f["fichero"]).name],
            importes=(6, 7, 8),
        )


def _hoja_avisos(hoja: Worksheet, resumen: dict) -> None:
    _anchos(hoja, 100, 16, 60)
    _fila(hoja, ["Avisos"], negrita=True)
    for aviso in resumen["avisos"] or ["Sin avisos."]:
        _fila(hoja, [aviso])
    hoja.append([])
    _fila(hoja, ["No incluidas: motivo", "Factura", "Fichero"], negrita=True)
    for e in resumen["excluidas"]:
        _fila(hoja, [e["motivo"], e["factura"], Path(e["fichero"]).name])
