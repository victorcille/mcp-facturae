"""Comprobaciones de contenido: campos obligatorios, NIF y cuadre de importes.

Un "error" es algo que está mal; un "aviso" es algo raro que conviene revisar.
Al validar un fichero se comprueba además el esquema XSD (`esquema.py`) y, si la
factura va a la Administración, las reglas de `orden_hap.py`. No se verifica la firma.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from mcp_facturae import esquema, orden_hap
from mcp_facturae.informe import Informe
from mcp_facturae.lectura import NAMESPACES, ErrorLectura, parsear
from mcp_facturae.modelos import Documento, Factura, Impuesto, Parte
from mcp_facturae.nif import es_nif_valido

# Rutas de los campos en el XSD, para reconocer lo que el esquema ya habría dicho.
FACTURA = "Invoices/Invoice"
CABECERA = f"{FACTURA}/InvoiceHeader"
EMISION = f"{FACTURA}/InvoiceIssueData"
TOTALES = f"{FACTURA}/InvoiceTotals"
LINEA = f"{FACTURA}/Items/InvoiceLine"
PARTES = {"emisor": "Parties/SellerParty", "receptor": "Parties/BuyerParty"}

IVA = "01"
IRPF = "04"
TIPOS_IVA_HABITUALES = {Decimal(t) for t in ("0", "2", "4", "5", "7.5", "10", "21")}
TIPOS_IRPF_HABITUALES = {Decimal(t) for t in ("1", "2", "7", "15", "19", "24", "35")}


class Recalculado(NamedTuple):
    """Totales de una factura calculados desde su detalle."""

    total_factura: Decimal | None
    pendiente_de_pago: Decimal | None
    total_a_pagar: Decimal | None


def validar_factura(ruta: str | Path, para_face: bool | None = None) -> dict:
    """Valida un fichero Facturae.

    Devuelve {"valida", "para_administracion", "errores", "avisos"}. `para_face` fuerza
    o descarta las reglas de la Administración; con None se deducen del receptor.
    """
    try:
        contenido = Path(ruta).read_bytes()
    except OSError as error:
        informe = Informe(bool(para_face))
        informe.error("lectura", f"No se puede abrir el fichero: {error}")
        return informe.a_dict()

    # Aunque no se pueda leer (p. ej. un importe con letras), el XSD dice dónde está.
    # Un UBL no se compara con los XSD de Facturae: se lee, pero aún no se valida.
    if b"urn:oasis:names:specification:ubl" in contenido:
        try:
            if parsear(contenido).formato == "ubl":
                return _sin_validacion(para_face).a_dict()
        except ErrorLectura:
            pass
    del_xsd = esquema.incumplimientos(contenido)
    try:
        informe = _validar_documento(parsear(contenido), para_face)
    except ErrorLectura as error:
        informe = Informe(bool(para_face))
        # Si el XSD ya señala el importe mal escrito, la lectura no lo repite.
        repetido = str(error).startswith("Importe no numérico") and any(
            "formato no válido" in i.mensaje for i in del_xsd
        )
        if not repetido:
            informe.error("lectura", str(error))

    # El XSD va primero. Lo que ya ha dicho alguna de nuestras comprobaciones no se repite.
    nuevos = Informe(informe.administracion)
    mensajes = [i.mensaje for i in del_xsd if not informe.ya_señalado(i.claves)]
    for mensaje in esquema.limitar(mensajes):
        nuevos.error("esquema", mensaje, regla="1")
    informe.errores = nuevos.errores + informe.errores
    return informe.a_dict()


def validar_documento(documento: Documento, para_face: bool | None = None) -> dict:
    return _validar_documento(documento, para_face).a_dict()


def _sin_validacion(para_face: bool | None) -> Informe:
    informe = Informe(bool(para_face))
    informe.error(
        "formato_no_validable",
        "Es una factura UBL: se puede leer (leer_factura), buscar y sumar en el IVA, "
        "pero esta herramienta aún no valida UBL, así que no se sabe si es correcta.",
    )
    return informe


def _validar_documento(documento: Documento, para_face: bool | None = None) -> Informe:
    if documento.formato == "ubl":
        return _sin_validacion(para_face)
    if para_face is None:
        para_face = orden_hap.parece_administracion(documento.receptor)
    informe = Informe(para_face)

    if documento.version not in NAMESPACES.values():
        informe.error(
            "version",
            f"SchemaVersion no admitida: {documento.version} "
            f"(se admiten {', '.join(NAMESPACES.values())})",
            xsd="FileHeader/SchemaVersion",
        )

    _validar_parte(documento.emisor, "emisor", informe)
    _validar_parte(documento.receptor, "receptor", informe)

    if not documento.facturas:
        informe.error("campo_obligatorio", "El fichero no contiene ninguna factura", xsd=FACTURA)
    recalculados = [_validar_factura(factura, informe) for factura in documento.facturas]

    _validar_lote(documento, recalculados, informe)
    if para_face:
        orden_hap.comprobar(documento, informe)
    return informe


def _validar_parte(parte: Parte, rol: str, informe: Informe) -> None:
    # La Orden detalla las reglas del emisor, no las del receptor.
    es_emisor = rol == "emisor"
    ruta = PARTES[rol]
    informe.obligatorio(
        parte.nif,
        f"el NIF del {rol}",
        regla="5b" if es_emisor else None,
        xsd=f"{ruta}/TaxIdentification/TaxIdentificationNumber",
    )
    regla_nombre = "5e" if es_emisor and parte.tipo_persona == "J" else None
    informe.obligatorio(
        parte.nombre,
        f"el nombre del {rol}",
        regla=regla_nombre,
        xsd=(f"{ruta}/LegalEntity/CorporateName", f"{ruta}/Individual/Name"),
    )
    if parte.direccion is None:
        informe.aviso("sin_direccion", f"El {rol} no tiene dirección")
    # El dígito de control solo se puede comprobar en los NIF españoles.
    es_extranjero = parte.tipo_residencia in ("U", "E")
    if parte.nif and not es_extranjero and not es_nif_valido(parte.nif):
        informe.error(
            "nif_no_valido",
            f"El NIF del {rol} no es válido: {parte.nif}",
            regla="5b" if es_emisor else None,
        )


def _validar_factura(factura: Factura, informe: Informe) -> Recalculado:
    numero = f"{factura.serie or ''}{factura.numero or ''}" or None
    totales = factura.totales

    informe.obligatorio(
        factura.numero, "el número de factura", numero, "3a", f"{CABECERA}/InvoiceNumber"
    )
    informe.obligatorio(
        factura.fecha_expedicion,
        "la fecha de expedición",
        numero,
        "7a",
        f"{EMISION}/IssueDate",
    )
    for valor, campo, ruta in [
        (factura.tipo_documento, "el tipo de documento", f"{CABECERA}/InvoiceDocumentType"),
        (factura.clase, "la clase de factura", f"{CABECERA}/InvoiceClass"),
        (factura.moneda, "la moneda", f"{EMISION}/InvoiceCurrencyCode"),
        (totales.importe_bruto, "TotalGrossAmount", f"{TOTALES}/TotalGrossAmount"),
        (
            totales.base_imponible,
            "TotalGrossAmountBeforeTaxes",
            f"{TOTALES}/TotalGrossAmountBeforeTaxes",
        ),
        (totales.impuestos_repercutidos, "TotalTaxOutputs", f"{TOTALES}/TotalTaxOutputs"),
        (totales.impuestos_retenidos, "TotalTaxesWithheld", f"{TOTALES}/TotalTaxesWithheld"),
        (totales.total_factura, "InvoiceTotal", f"{TOTALES}/InvoiceTotal"),
        (
            totales.pendiente_de_pago,
            "TotalOutstandingAmount",
            f"{TOTALES}/TotalOutstandingAmount",
        ),
        (totales.total_a_pagar, "TotalExecutableAmount", f"{TOTALES}/TotalExecutableAmount"),
    ]:
        informe.obligatorio(valor, campo, numero, xsd=ruta)

    _validar_fecha(
        factura.fecha_expedicion,
        "fecha de expedición",
        numero,
        informe,
        "7a",
        EMISION + "/IssueDate",
    )
    _validar_fecha(
        factura.fecha_operacion,
        "fecha de operación",
        numero,
        informe,
        xsd=f"{EMISION}/OperationDate",
    )

    if not factura.lineas:
        informe.error(
            "campo_obligatorio",
            "La factura no tiene líneas",
            numero,
            xsd=(f"{FACTURA}/Items", f"{FACTURA}/Items/InvoiceLine"),
        )
    if not factura.impuestos_repercutidos:
        informe.error(
            "campo_obligatorio",
            "Falta el desglose de impuestos",
            numero,
            xsd=(f"{FACTURA}/TaxesOutputs", f"{FACTURA}/TaxesOutputs/Tax"),
        )

    _validar_lineas(factura, numero, informe)
    _validar_impuestos(factura, numero, informe)
    _validar_bases(factura, numero, informe)
    return _validar_totales(factura, numero, informe)


def _validar_fecha(
    valor: str | None,
    campo: str,
    numero: str | None,
    informe: Informe,
    regla: str | None = None,
    xsd: str = "",
) -> None:
    if valor is None:
        return
    try:
        # xs:date admite zona horaria ("2026-01-31+01:00"); aquí interesa el día.
        date.fromisoformat(valor[:10])
    except ValueError:
        informe.error("fecha_no_valida", f"La {campo} no es válida: {valor}", numero, regla, xsd)


def _validar_lineas(factura: Factura, numero: str | None, informe: Informe) -> None:
    for i, linea in enumerate(factura.lineas, start=1):
        informe.obligatorio(
            linea.descripcion,
            f"la descripción en la línea {i}",
            numero,
            "9b",
            f"{LINEA}/ItemDescription",
        )
        for valor, campo, elemento in [
            (linea.cantidad, "la cantidad", "Quantity"),
            (linea.precio_unitario, "el precio unitario", "UnitPriceWithoutTax"),
            (linea.coste_total, "TotalCost", "TotalCost"),
            (linea.importe_bruto, "GrossAmount", "GrossAmount"),
        ]:
            informe.obligatorio(
                valor, f"{campo} en la línea {i}", numero, xsd=f"{LINEA}/{elemento}"
            )

        if linea.cantidad is not None and linea.precio_unitario is not None:
            informe.cuadre(
                linea.coste_total,
                linea.cantidad * linea.precio_unitario,
                f"Línea {i}, TotalCost",
                numero,
                regla="6a",
            )
        if linea.coste_total is not None:
            informe.cuadre(
                linea.importe_bruto,
                linea.coste_total - linea.descuentos + linea.cargos,
                f"Línea {i}, GrossAmount",
                numero,
                regla="6a",
            )


def _validar_impuestos(factura: Factura, numero: str | None, informe: Informe) -> None:
    """Cada cuota debe ser base x porcentaje, y el porcentaje debería ser uno conocido."""
    repercutidos = [(i, "repercutido") for i in factura.impuestos_repercutidos]
    retenidos = [(i, "retenido") for i in factura.impuestos_retenidos]

    for impuesto, clase in repercutidos + retenidos:
        nombre = _nombre(impuesto, clase)
        informe.obligatorio(impuesto.porcentaje, f"el porcentaje de {nombre}", numero)
        informe.obligatorio(impuesto.base, f"la base de {nombre}", numero)
        if impuesto.porcentaje is None:
            continue
        # La cuota solo se puede omitir si el tipo es 0.
        if impuesto.porcentaje != 0:
            informe.obligatorio(impuesto.cuota, f"la cuota de {nombre}", numero)
        informe.cuadre(
            impuesto.cuota,
            _cuota(impuesto.base, impuesto.porcentaje),
            f"Cuota de {nombre}",
            numero,
        )
        informe.cuadre(
            impuesto.cuota_recargo,
            _cuota(impuesto.base, impuesto.porcentaje_recargo),
            f"Recargo de equivalencia de {nombre}",
            numero,
        )

        habituales = {IVA: TIPOS_IVA_HABITUALES, IRPF: TIPOS_IRPF_HABITUALES}
        tipos = habituales.get(impuesto.tipo_impuesto)
        if tipos and impuesto.porcentaje not in tipos:
            informe.aviso("porcentaje_inusual", f"Porcentaje poco habitual: {nombre}", numero)


def _cuota(base: Decimal | None, porcentaje: Decimal | None) -> Decimal | None:
    if base is None or porcentaje is None:
        return None
    return base * porcentaje / 100


def _nombre(impuesto: Impuesto, clase: str) -> str:
    etiquetas = {IVA: "IVA", IRPF: "IRPF"}
    etiqueta = etiquetas.get(impuesto.tipo_impuesto, f"impuesto {impuesto.tipo_impuesto}")
    porcentaje = "?" if impuesto.porcentaje is None else f"{impuesto.porcentaje:f}"
    return f"{etiqueta} {clase} al {porcentaje} %"


def _validar_bases(factura: Factura, numero: str | None, informe: Informe) -> None:
    """La base de cada tipo en la cabecera debe ser la suma de la de sus líneas.

    Con descuentos o cargos generales no se comprueba, porque Facturae no dice
    cómo repartirlos entre las líneas.
    """
    totales = factura.totales
    if totales.descuentos_generales or totales.cargos_generales or not factura.lineas:
        return

    for campo, clase in [
        ("impuestos_repercutidos", "repercutido"),
        ("impuestos_retenidos", "retenido"),
    ]:
        en_cabecera = _bases_por_tipo(getattr(factura, campo))
        en_lineas = _bases_por_tipo([i for linea in factura.lineas for i in getattr(linea, campo)])
        # `|` une las claves de los dos diccionarios, para detectar tipos que sobran o faltan.
        for tipo, porcentaje in en_cabecera.keys() | en_lineas.keys():
            ejemplo = Impuesto(tipo_impuesto=tipo, porcentaje=porcentaje)
            informe.cuadre(
                en_cabecera.get((tipo, porcentaje), Decimal("0")),
                en_lineas.get((tipo, porcentaje), Decimal("0")),
                f"Base de {_nombre(ejemplo, clase)} (cabecera frente a líneas)",
                numero,
            )


def _bases_por_tipo(impuestos: list[Impuesto]) -> dict:
    bases = defaultdict(Decimal)  # las claves nuevas empiezan en Decimal(0)
    for impuesto in impuestos:
        bases[(impuesto.tipo_impuesto, impuesto.porcentaje)] += impuesto.base or Decimal("0")
    return bases


def _validar_totales(factura: Factura, numero: str | None, informe: Informe) -> Recalculado:
    """Recalcula los totales desde las líneas y los impuestos, y los compara.

    Así un único importe mal puesto produce un único error, en lugar de arrastrarse
    a todos los totales que dependen de él.
    """
    t = factura.totales

    brutos = [linea.importe_bruto for linea in factura.lineas]
    bruto = sum(brutos) if brutos and None not in brutos else t.importe_bruto
    informe.cuadre(t.importe_bruto, bruto, "TotalGrossAmount", numero, regla="6b")

    ajustes = t.cargos_generales - t.descuentos_generales
    base = _sumar(bruto, ajustes)
    informe.cuadre(
        t.base_imponible,
        base,
        "TotalGrossAmountBeforeTaxes",
        numero,
        tambien=_sumar(t.importe_bruto, ajustes),
        regla="6e",
    )

    repercutido = sum(
        ((i.cuota or 0) + (i.cuota_recargo or 0) for i in factura.impuestos_repercutidos),
        Decimal("0"),
    )
    retenido = sum((i.cuota or 0 for i in factura.impuestos_retenidos), Decimal("0"))
    informe.cuadre(t.impuestos_repercutidos, repercutido, "TotalTaxOutputs", numero)
    informe.cuadre(t.impuestos_retenidos, retenido, "TotalTaxesWithheld", numero)

    total = _sumar(base, repercutido - retenido)
    declarados = None
    if t.impuestos_repercutidos is not None and t.impuestos_retenidos is not None:
        declarados = _sumar(t.base_imponible, t.impuestos_repercutidos - t.impuestos_retenidos)
    informe.cuadre(t.total_factura, total, "InvoiceTotal", numero, declarados, "6f")

    descontado = -t.subvenciones - t.anticipos
    pendiente = _sumar(total, descontado)
    informe.cuadre(
        t.pendiente_de_pago,
        pendiente,
        "TotalOutstandingAmount",
        numero,
        tambien=_sumar(t.total_factura, descontado),
    )

    otros = t.suplidos + t.gastos_financieros - t.retenciones_de_garantia
    a_pagar = _sumar(pendiente, otros)
    informe.cuadre(
        t.total_a_pagar,
        a_pagar,
        "TotalExecutableAmount",
        numero,
        tambien=_sumar(t.pendiente_de_pago, otros),
    )

    return Recalculado(total, pendiente, a_pagar)


def _sumar(importe: Decimal | None, ajuste: Decimal) -> Decimal | None:
    return None if importe is None else importe + ajuste


def _validar_lote(documento: Documento, recalculados: list[Recalculado], informe: Informe) -> None:
    """Los totales de la cabecera del fichero deben ser la suma de las facturas."""
    lote = documento.lote
    facturas = documento.facturas

    if lote.numero_facturas is not None and lote.numero_facturas != len(facturas):
        informe.error(
            "lote",
            f"InvoicesCount dice {lote.numero_facturas} y hay {len(facturas)} facturas",
        )

    for declarado, campo_factura, etiqueta in [
        (lote.total_facturas, "total_factura", "TotalInvoicesAmount"),
        (lote.total_pendiente, "pendiente_de_pago", "TotalOutstandingAmount del lote"),
        (lote.total_a_pagar, "total_a_pagar", "TotalExecutableAmount del lote"),
    ]:
        informe.cuadre(
            declarado,
            _suma_completa([getattr(r, campo_factura) for r in recalculados]),
            etiqueta,
            tambien=_suma_completa([getattr(f.totales, campo_factura) for f in facturas]),
        )


def _suma_completa(importes: list[Decimal | None]) -> Decimal | None:
    """Suma, o None si no hay importes o falta alguno."""
    if not importes or None in importes:
        return None
    return sum(importes)
