"""Convierte una factura en una página HTML legible, para imprimir o guardar en PDF.

Los datos de la factura vienen de terceros: todo texto pasa por `escape()`, igual
que `htmlspecialchars()` en PHP, y la página prohíbe scripts y recursos externos.
"""

import os
import subprocess
import sys
from decimal import ROUND_HALF_UP, Decimal
from html import escape
from pathlib import Path

from mcp_facturae.modelos import Documento, Factura, Impuesto, Parte

# Permite reconocer las páginas generadas aquí antes de sobrescribirlas.
MARCA = '<meta name="generator" content="mcp-facturae">'

IMPUESTOS = {"01": "IVA", "02": "IPSI", "03": "IGIC", "04": "IRPF"}
FORMAS_DE_PAGO = {
    "01": "Al contado",
    "02": "Domiciliación",
    "03": "Recibo",
    "04": "Transferencia",
    "11": "Cheque",
    "19": "Tarjeta",
}

ESTILO = """
body { font: 14px/1.45 system-ui, sans-serif; color: #1d1d1f; max-width: 800px;
       margin: 32px auto; padding: 0 24px; }
h1 { font-size: 22px; margin: 0 0 4px; }
h2 { font-size: 12px; text-transform: uppercase; color: #666; margin: 24px 0 6px; }
.partes { display: flex; gap: 32px; }
.partes > div { flex: 1; }
table { width: 100%; border-collapse: collapse; }
th, td { padding: 6px 8px; border-bottom: 1px solid #ddd; text-align: left;
         vertical-align: top; }
th { font-size: 12px; color: #666; }
.n { text-align: right; white-space: nowrap; }
.totales { width: 55%; margin-left: auto; margin-top: 16px; }
.final td { font-weight: 700; font-size: 16px; border-top: 2px solid #1d1d1f; }
.nota { color: #666; font-size: 12px; }
footer { margin-top: 32px; }
.factura + .factura { break-before: page; margin-top: 48px; }
@media print { body { margin: 0; } }
"""


def guardar_html(ruta: Path, documento: Documento) -> Path:
    """Escribe la página junto al fichero original y devuelve su ruta.

    Lanza FileExistsError si ya hay un .html con ese nombre que no sea nuestro.
    """
    destino = ruta.with_suffix(".html")
    if destino.exists() and MARCA.encode() not in destino.read_bytes()[:500]:
        raise FileExistsError(f"Ya existe {destino} y no lo ha generado mcp-facturae")
    destino.write_text(render(documento), encoding="utf-8")
    return destino


def abrir(fichero: Path) -> None:
    """Abre el fichero con el programa predeterminado (el navegador).

    En Linux y macOS se descarta la salida del programa, para que no se mezcle
    con los mensajes del protocolo MCP.
    """
    if sys.platform == "win32":
        os.startfile(fichero)
        return
    orden = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.Popen([orden, str(fichero)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def render(documento: Documento) -> str:
    cuerpo = "".join(_factura(f, documento) for f in documento.facturas)
    return (
        '<!DOCTYPE html>\n<html lang="es">\n<head>\n<meta charset="utf-8">\n'
        f"{MARCA}\n"
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">\n"
        f"<title>Factura</title>\n<style>{ESTILO}</style>\n</head>\n<body>\n"
        f"{cuerpo}"
        '<footer class="nota">Representación generada a partir de un fichero Facturae; '
        "puede no mostrar todos sus campos. El original es el fichero XML. "
        "La firma electrónica no se ha verificado.</footer>\n</body>\n</html>\n"
    )


def _factura(factura: Factura, documento: Documento) -> str:
    moneda = "€" if factura.moneda in (None, "EUR") else factura.moneda
    numero = "-".join(p for p in (factura.serie, factura.numero) if p) or "sin número"
    titulo = "Factura rectificativa" if factura.clase in ("OR", "CR") else "Factura"
    fechas = f"Fecha de expedición: {_fecha(factura.fecha_expedicion)}"
    if factura.fecha_operacion:
        fechas += f" · Fecha de operación: {_fecha(factura.fecha_operacion)}"

    return (
        f'<section class="factura">\n<h1>{titulo} {_t(numero)}</h1>\n<div>{fechas}</div>\n'
        '<div class="partes">'
        f"{_parte('Emisor', documento.emisor)}{_parte('Receptor', documento.receptor)}</div>\n"
        f"<h2>Detalle</h2>\n{_lineas(factura, moneda)}"
        f"{_totales(factura, moneda)}"
        f"{_pagos(factura, moneda)}"
        f"{_notas(factura)}"
        "</section>\n"
    )


def _parte(rotulo: str, parte: Parte) -> str:
    localidad = " ".join(p for p in (parte.codigo_postal, parte.poblacion) if p)
    lineas = [
        parte.nombre,
        parte.nif and f"NIF: {parte.nif}",
        parte.direccion,
        localidad,
        parte.provincia,
        parte.pais if parte.pais != "ESP" else None,
    ]
    contenido = "<br>".join(_t(linea) for linea in lineas if linea)
    return f"<div><h2>{rotulo}</h2>{contenido}</div>"


def _lineas(factura: Factura, moneda: str) -> str:
    hay_ajustes = any(linea.descuentos or linea.cargos for linea in factura.lineas)
    filas = []
    for linea in factura.lineas:
        descripcion = _t(linea.descripcion)
        for nota in (linea.informacion_adicional, linea.motivo_exencion):
            if nota:
                descripcion += f'<div class="nota">{_t(nota)}</div>'
        iva = ", ".join(_porcentaje(i) for i in linea.impuestos_repercutidos)
        ajuste = ""
        if hay_ajustes:
            ajuste = f'<td class="n">{_dinero(linea.cargos - linea.descuentos, moneda)}</td>'
        filas.append(
            f"<tr><td>{descripcion}</td>"
            f'<td class="n">{_cantidad(linea.cantidad)}</td>'
            f'<td class="n">{_dinero(linea.precio_unitario, moneda, maximo=6)}</td>'
            f"{ajuste}"
            f'<td class="n">{iva}</td>'
            f'<td class="n">{_dinero(linea.importe_bruto, moneda)}</td></tr>\n'
        )
    cabecera_ajuste = '<th class="n">Dto./cargo</th>' if hay_ajustes else ""
    return (
        '<table>\n<tr><th>Concepto</th><th class="n">Cantidad</th><th class="n">Precio</th>'
        f'{cabecera_ajuste}<th class="n">Impuesto</th><th class="n">Importe</th></tr>\n'
        f"{''.join(filas)}</table>\n"
    )


def _totales(factura: Factura, moneda: str) -> str:
    """Muestra los importes tal como figuran en el fichero; no recalcula nada."""
    t = factura.totales
    filas: list[tuple[str, Decimal | None]] = [("Importe bruto", t.importe_bruto)]
    if t.descuentos_generales:
        filas.append(("Descuentos", -t.descuentos_generales))
    if t.cargos_generales:
        filas.append(("Cargos", t.cargos_generales))
    filas.append(("Base imponible", t.base_imponible))

    for impuesto in factura.impuestos_repercutidos:
        base = _dinero(impuesto.base, moneda)
        filas.append((f"{_porcentaje(impuesto)} sobre {base}", impuesto.cuota))
        if impuesto.cuota_recargo:
            filas.append(("Recargo de equivalencia", impuesto.cuota_recargo))
    for impuesto in factura.impuestos_retenidos:
        cuota = None if impuesto.cuota is None else -impuesto.cuota
        filas.append((f"Retención {_porcentaje(impuesto)}", cuota))

    filas.append(("Total factura", t.total_factura))
    # Solo se muestran estos pasos si el total a pagar difiere del total.
    for rotulo, importe in [
        ("Subvenciones", -t.subvenciones),
        ("Anticipos", -t.anticipos),
        ("Retención de garantía", -t.retenciones_de_garantia),
        ("Suplidos", t.suplidos),
        ("Gastos financieros", t.gastos_financieros),
    ]:
        if importe:
            filas.append((rotulo, importe))
    filas.append(("Total a pagar", t.total_a_pagar))

    html = "".join(
        f"<tr{' class=final' if rotulo == 'Total a pagar' else ''}>"
        f'<td>{rotulo}</td><td class="n">{_dinero(importe, moneda)}</td></tr>\n'
        for rotulo, importe in filas
    )
    return f'<table class="totales">\n{html}</table>\n'


def _pagos(factura: Factura, moneda: str) -> str:
    if not factura.pagos:
        return ""
    filas = "".join(
        f"<tr><td>{_fecha(p.fecha_vencimiento)}</td>"
        f"<td>{_t(FORMAS_DE_PAGO.get(p.forma_pago, f'Código {p.forma_pago}'))}</td>"
        f"<td>{_t(p.iban)}</td>"
        f'<td class="n">{_dinero(p.importe, moneda)}</td></tr>\n'
        for p in factura.pagos
    )
    return (
        "<h2>Forma de pago</h2>\n<table>\n<tr><th>Vencimiento</th><th>Medio</th>"
        f'<th>IBAN</th><th class="n">Importe</th></tr>\n{filas}</table>\n'
    )


def _notas(factura: Factura) -> str:
    notas = [*factura.textos_legales, factura.informacion_adicional]
    parrafos = "".join(f"<p>{_t(nota)}</p>\n" for nota in notas if nota)
    return f"<h2>Observaciones</h2>\n{parrafos}" if parrafos else ""


# --- Formato ------------------------------------------------------------------


def _t(texto: str | None) -> str:
    return escape(texto or "")


def _fecha(iso: str | None) -> str:
    """ "2026-11-30" -> "30/11/2026". Si no tiene ese formato, la deja igual."""
    partes = (iso or "")[:10].split("-")
    return _t("/".join(reversed(partes)) if len(partes) == 3 else iso)


def _numero(valor: Decimal, minimo: int, maximo: int) -> str:
    """Formato español: 1234.5 -> "1.234,50"."""
    texto = f"{valor.quantize(Decimal(1).scaleb(-maximo), ROUND_HALF_UP):,f}"
    entero, _, decimales = texto.partition(".")
    decimales = decimales.rstrip("0").ljust(minimo, "0")
    entero = entero.replace(",", ".")
    return f"{entero},{decimales}" if decimales else entero


def _dinero(valor: Decimal | None, moneda: str, maximo: int = 2) -> str:
    if valor is None:
        return "—"
    return f"{_numero(valor, 2, maximo)}&nbsp;{_t(moneda)}"


def _cantidad(valor: Decimal | None) -> str:
    return "—" if valor is None else _numero(valor, 0, 6)


def _porcentaje(impuesto: Impuesto) -> str:
    nombre = IMPUESTOS.get(impuesto.tipo_impuesto, f"Impuesto {impuesto.tipo_impuesto}")
    if impuesto.porcentaje is None:
        return _t(nombre)
    return f"{_t(nombre)} {_numero(impuesto.porcentaje, 0, 2)}&nbsp;%"
