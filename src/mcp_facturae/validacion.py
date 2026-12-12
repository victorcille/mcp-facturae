"""Comprobaciones de contenido: campos obligatorios, NIF y cuadre de importes.

Un "error" es algo que está mal; un "aviso" es algo raro que conviene revisar.
No comprueba el fichero contra el esquema XSD ni la firma electrónica.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from mcp_facturae.lectura import NAMESPACES, ErrorLectura, leer_documento
from mcp_facturae.modelos import Documento, Factura, Impuesto, Parte
from mcp_facturae.nif import es_nif_valido

TOLERANCIA = Decimal("0.01")  # margen por redondeos

IVA = "01"
IRPF = "04"
TIPOS_IVA_HABITUALES = {Decimal(t) for t in ("0", "2", "4", "5", "7.5", "10", "21")}
TIPOS_IRPF_HABITUALES = {Decimal(t) for t in ("1", "2", "7", "15", "19", "24", "35")}


class Informe:
    """Acumula las incidencias encontradas."""

    def __init__(self) -> None:
        self.errores: list[dict] = []
        self.avisos: list[dict] = []

    def error(self, codigo: str, mensaje: str, factura: str | None = None) -> None:
        self.errores.append({"codigo": codigo, "mensaje": mensaje, "factura": factura})

    def aviso(self, codigo: str, mensaje: str, factura: str | None = None) -> None:
        self.avisos.append({"codigo": codigo, "mensaje": mensaje, "factura": factura})

    def obligatorio(self, valor, campo: str, factura: str | None = None) -> None:
        if valor is None:
            self.error("campo_obligatorio", f"Falta {campo}", factura)

    def cuadre(
        self,
        declarado: Decimal | None,
        calculado: Decimal | None,
        campo: str,
        factura: str | None = None,
    ) -> None:
        """Compara dos importes. Si falta alguno no hace nada: ya se avisa aparte."""
        if declarado is None or calculado is None:
            return
        if abs(declarado - calculado) > TOLERANCIA:
            self.error(
                "importe_no_cuadra",
                f"{campo}: figura {declarado:f} y debería ser {calculado:.2f}",
                factura,
            )

    def a_dict(self) -> dict:
        return {"valida": not self.errores, "errores": self.errores, "avisos": self.avisos}


def validar_factura(ruta: str | Path) -> dict:
    """Valida un fichero Facturae y devuelve {"valida", "errores", "avisos"}."""
    try:
        documento = leer_documento(ruta)
    except ErrorLectura as error:
        informe = Informe()
        informe.error("lectura", str(error))
        return informe.a_dict()
    return validar_documento(documento)


def validar_documento(documento: Documento) -> dict:
    informe = Informe()

    if documento.version not in NAMESPACES.values():
        informe.error("version", f"SchemaVersion no admitida: {documento.version}")

    _validar_parte(documento.emisor, "emisor", informe)
    _validar_parte(documento.receptor, "receptor", informe)

    if not documento.facturas:
        informe.error("campo_obligatorio", "El fichero no contiene ninguna factura")
    for factura in documento.facturas:
        _validar_factura(factura, informe)

    _validar_lote(documento, informe)
    return informe.a_dict()


def _validar_parte(parte: Parte, rol: str, informe: Informe) -> None:
    informe.obligatorio(parte.nif, f"el NIF del {rol}")
    informe.obligatorio(parte.nombre, f"el nombre del {rol}")
    if parte.direccion is None:
        informe.aviso("sin_direccion", f"El {rol} no tiene dirección")
    # El dígito de control solo se puede comprobar en los NIF españoles.
    es_extranjero = parte.tipo_residencia in ("U", "E")
    if parte.nif and not es_extranjero and not es_nif_valido(parte.nif):
        informe.error("nif_no_valido", f"El NIF del {rol} no es válido: {parte.nif}")


def _validar_factura(factura: Factura, informe: Informe) -> None:
    numero = f"{factura.serie or ''}{factura.numero or ''}" or None
    totales = factura.totales

    for valor, campo in [
        (factura.numero, "el número de factura"),
        (factura.tipo_documento, "el tipo de documento"),
        (factura.clase, "la clase de factura"),
        (factura.fecha_expedicion, "la fecha de expedición"),
        (factura.moneda, "la moneda"),
        (totales.importe_bruto, "TotalGrossAmount"),
        (totales.base_imponible, "TotalGrossAmountBeforeTaxes"),
        (totales.impuestos_repercutidos, "TotalTaxOutputs"),
        (totales.impuestos_retenidos, "TotalTaxesWithheld"),
        (totales.total_factura, "InvoiceTotal"),
        (totales.pendiente_de_pago, "TotalOutstandingAmount"),
        (totales.total_a_pagar, "TotalExecutableAmount"),
    ]:
        informe.obligatorio(valor, campo, numero)

    _validar_fecha(factura.fecha_expedicion, "fecha de expedición", numero, informe)
    _validar_fecha(factura.fecha_operacion, "fecha de operación", numero, informe)

    if not factura.lineas:
        informe.error("campo_obligatorio", "La factura no tiene líneas", numero)
    if not factura.impuestos_repercutidos:
        informe.error("campo_obligatorio", "Falta el desglose de impuestos", numero)

    _validar_lineas(factura, numero, informe)
    _validar_impuestos(factura, numero, informe)
    _validar_bases(factura, numero, informe)
    _validar_totales(factura, numero, informe)


def _validar_fecha(valor: str | None, campo: str, numero: str | None, informe: Informe) -> None:
    if valor is None:
        return
    try:
        # xs:date admite zona horaria ("2026-01-31+01:00"); aquí interesa el día.
        date.fromisoformat(valor[:10])
    except ValueError:
        informe.error("fecha_no_valida", f"La {campo} no es válida: {valor}", numero)


def _validar_lineas(factura: Factura, numero: str | None, informe: Informe) -> None:
    for i, linea in enumerate(factura.lineas, start=1):
        for valor, campo in [
            (linea.descripcion, "la descripción"),
            (linea.cantidad, "la cantidad"),
            (linea.precio_unitario, "el precio unitario"),
            (linea.coste_total, "TotalCost"),
            (linea.importe_bruto, "GrossAmount"),
        ]:
            informe.obligatorio(valor, f"{campo} en la línea {i}", numero)

        if linea.cantidad is not None and linea.precio_unitario is not None:
            informe.cuadre(
                linea.coste_total,
                linea.cantidad * linea.precio_unitario,
                f"Línea {i}, TotalCost",
                numero,
            )
        if linea.coste_total is not None:
            informe.cuadre(
                linea.importe_bruto,
                linea.coste_total - linea.descuentos + linea.cargos,
                f"Línea {i}, GrossAmount",
                numero,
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


def _validar_totales(factura: Factura, numero: str | None, informe: Informe) -> None:
    t = factura.totales

    brutos = [linea.importe_bruto for linea in factura.lineas]
    if brutos and None not in brutos:
        informe.cuadre(t.importe_bruto, sum(brutos), "TotalGrossAmount", numero)

    if t.importe_bruto is not None:
        informe.cuadre(
            t.base_imponible,
            t.importe_bruto - t.descuentos_generales + t.cargos_generales,
            "TotalGrossAmountBeforeTaxes",
            numero,
        )

    repercutido = sum(
        ((i.cuota or 0) + (i.cuota_recargo or 0) for i in factura.impuestos_repercutidos),
        Decimal("0"),
    )
    retenido = sum((i.cuota or 0 for i in factura.impuestos_retenidos), Decimal("0"))
    informe.cuadre(t.impuestos_repercutidos, repercutido, "TotalTaxOutputs", numero)
    informe.cuadre(t.impuestos_retenidos, retenido, "TotalTaxesWithheld", numero)

    if None not in (t.base_imponible, t.impuestos_repercutidos, t.impuestos_retenidos):
        informe.cuadre(
            t.total_factura,
            t.base_imponible + t.impuestos_repercutidos - t.impuestos_retenidos,
            "InvoiceTotal",
            numero,
        )
    if t.total_factura is not None:
        informe.cuadre(
            t.pendiente_de_pago,
            t.total_factura - t.subvenciones - t.anticipos,
            "TotalOutstandingAmount",
            numero,
        )
    if t.pendiente_de_pago is not None:
        informe.cuadre(
            t.total_a_pagar,
            t.pendiente_de_pago - t.retenciones_de_garantia + t.suplidos + t.gastos_financieros,
            "TotalExecutableAmount",
            numero,
        )


def _validar_lote(documento: Documento, informe: Informe) -> None:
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
        importes = [getattr(f.totales, campo_factura) for f in facturas]
        if importes and None not in importes:
            informe.cuadre(declarado, sum(importes), etiqueta)
