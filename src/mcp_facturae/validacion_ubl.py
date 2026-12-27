"""Comprobaciones de contenido de una factura UBL: obligatorios, NIF y cuadre de importes.

Es la parte UBL de `validacion.py` y usa sus mismas ayudas. El esquema XSD se comprueba
aparte, en `esquema.py`. No se aplican las reglas de negocio de EN 16931 ni las de Peppol:
son reglas Schematron y aquí solo se comprueba lo que se explica abajo. Para FACe se aplican
algunas del CIUS-ES-FACE (`_validar_face`).

Los importes ya vienen con su signo (una nota de crédito es negativa), pero las
fórmulas son las mismas.
"""

from decimal import Decimal

from mcp_facturae import orden_hap
from mcp_facturae.informe import Informe
from mcp_facturae.modelos import Documento, Factura, Parte
from mcp_facturae.nif import es_nif_valido
from mcp_facturae.validacion import (
    IVA,
    TIPOS_IVA_HABITUALES,
    _cuota,
    _nombre,
    _sumar,
    _validar_bases,
    _validar_fecha,
)

CERO = Decimal("0")
CAMPOS_IMPUESTOS = (("impuestos_repercutidos", "repercutido"),)  # las líneas no llevan retenciones
TOTAL = "cac:LegalMonetaryTotal"
CIUS_FACE = "urn:cen.eu:en16931:2017#compliant#urn:face.gob.es:CIUS-ES-FACE:1.0.0"
TIPOS_FACE = ("380", "384")


def validar_ubl(documento: Documento, para_face: bool | None = None) -> Informe:
    # Con None se deduce de los DIR3 de la BuyerReference o del NIF del receptor.
    if para_face is None:
        para_face = orden_hap.parece_administracion(documento.receptor)
    informe = Informe(para_face)
    raiz = documento.raiz_ubl or "Invoice"

    _validar_parte(documento.emisor, "emisor", informe)
    _validar_parte(documento.receptor, "receptor", informe)
    for factura in documento.facturas:
        _validar_factura(factura, raiz, informe)

    informe.aviso(
        "ubl_reglas_europeas",
        "Se ha comprobado el esquema XSD de UBL 2.1, los campos obligatorios, el NIF y que "
        "cuadren los importes. No se aplican las reglas de negocio de EN 16931 ni de Peppol.",
    )
    if para_face:
        _validar_face(documento, informe)
    return informe


def _validar_face(documento: Documento, informe: Informe) -> None:
    """Reglas del CIUS-ES-FACE 1.0.0 (SGAD) para las facturas europeas que van a FACe.

    Solo las que no son un simple límite de longitud: tipo de factura, número, BuyerReference
    con los tres DIR3 e identificador de la especificación.
    """
    if not orden_hap.parece_administracion(documento.receptor):
        informe.aviso(
            "receptor_no_parece_administracion",
            "El receptor no parece una Administración (ni lleva DIR3 en la BuyerReference ni su "
            "NIF empieza por P, Q o S). Confirma que la factura va a FACe.",
        )
    if documento.especificacion != CIUS_FACE:
        informe.aviso(
            "sin_cius_face",
            f"El CustomizationID es {documento.especificacion!r} y el CIUS-ES-FACE indica "
            f"{CIUS_FACE!r}. Comprueba con tu programa de facturación que cumple el CIUS.",
        )

    for factura in documento.facturas:
        numero = factura.numero
        if factura.tipo_ubl not in TIPOS_FACE:
            informe.error(
                "tipo_no_admitido",
                f"FACe solo admite facturas UBL de tipo 380 (comercial) o 384 (corregida); "
                f"esta es {factura.tipo_ubl or 'sin tipo'}. Para rectificar una factura se usa el "
                "384 con la referencia a la anterior (CIUS-ES-FACE).",
                numero,
            )
        if numero and len(numero) > 20:
            informe.error(
                "numero_demasiado_largo",
                f"El número de factura tiene {len(numero)} caracteres y el CIUS-ES-FACE "
                "admite 20 como máximo",
                numero,
            )
        if factura.referencia_comprador is None:
            informe.error(
                "falta_buyer_reference",
                "Falta la BuyerReference (cbc:BuyerReference): FACe exige en ella los DIR3 de la "
                "oficina contable, el órgano gestor y la unidad tramitadora "
                "(01|código|02|código|03|código|)",
                numero,
                regla="8a",
            )
        elif not documento.receptor.centros:
            informe.error(
                "buyer_reference_formato",
                f"La BuyerReference {factura.referencia_comprador!r} no tiene el formato de FACe "
                "01|oficina contable|02|órgano gestor|03|unidad tramitadora|",
                numero,
                regla="8a",
            )
        else:
            orden_hap.comprobar_centros(documento.receptor, informe, "en la BuyerReference")

    informe.aviso(
        "dir3_sin_consultar",
        "Los códigos DIR3 solo se comprueban en su formato: no se consulta el directorio DIR3 "
        "ni se sabe si existen.",
    )


def _validar_parte(parte: Parte, rol: str, informe: Informe) -> None:
    informe.obligatorio(parte.nombre, f"el nombre del {rol}")
    if parte.nif is None:
        if rol == "emisor":
            informe.error("campo_obligatorio", "Falta el NIF del emisor")
        else:  # EN 16931 no exige el identificador fiscal del comprador, pero el IVA lo usa
            informe.aviso("sin_nif", "El receptor no tiene NIF")
    if parte.direccion is None:
        informe.aviso("sin_direccion", f"El {rol} no tiene dirección")
    # El dígito de control solo se puede comprobar en los NIF españoles.
    if parte.nif and parte.pais == "ES" and not es_nif_valido(parte.nif):
        informe.error("nif_no_valido", f"El NIF del {rol} no es válido: {parte.nif}")


def _validar_factura(factura: Factura, raiz: str, informe: Informe) -> None:
    numero = factura.numero
    t = factura.totales
    linea = "CreditNoteLine" if raiz == "CreditNote" else "InvoiceLine"

    informe.obligatorio(factura.numero, "el número de factura", numero, xsd=f"{raiz}/ID")
    informe.obligatorio(
        factura.fecha_expedicion, "la fecha de expedición", numero, xsd=f"{raiz}/IssueDate"
    )
    informe.obligatorio(factura.moneda, "la moneda (DocumentCurrencyCode)", numero)
    for valor, campo, xsd in [
        (t.importe_bruto, "LineExtensionAmount", ()),
        (t.base_imponible, "TaxExclusiveAmount", ()),
        (t.total_factura, "TaxInclusiveAmount", ()),
        (t.total_a_pagar, "PayableAmount", f"{TOTAL}/PayableAmount"),
    ]:
        informe.obligatorio(valor, campo, numero, xsd=xsd)
    _validar_fecha(
        factura.fecha_expedicion, "fecha de expedición", numero, informe, xsd="cbc:IssueDate"
    )

    if not factura.lineas:
        informe.error(
            "campo_obligatorio", "La factura no tiene líneas", numero, xsd=f"{raiz}/{linea}"
        )
    if not factura.impuestos_repercutidos:
        informe.error("campo_obligatorio", "Falta el desglose de impuestos", numero)

    _validar_lineas(factura, numero, informe)
    _validar_impuestos(factura, numero, informe)
    _validar_bases(factura, numero, informe, CAMPOS_IMPUESTOS)
    _validar_totales(factura, numero, informe)


def _validar_lineas(factura: Factura, numero: str | None, informe: Informe) -> None:
    for i, linea in enumerate(factura.lineas, start=1):
        informe.obligatorio(linea.descripcion, f"el nombre en la línea {i}", numero)
        informe.obligatorio(linea.cantidad, f"la cantidad en la línea {i}", numero)
        informe.obligatorio(linea.precio_unitario, f"el precio en la línea {i}", numero)
        informe.obligatorio(linea.importe_bruto, f"LineExtensionAmount en la línea {i}", numero)
        if linea.cantidad is not None and linea.precio_unitario is not None:
            informe.cuadre(
                linea.importe_bruto,
                linea.cantidad * linea.precio_unitario - linea.descuentos + linea.cargos,
                f"Línea {i}, LineExtensionAmount",
                numero,
            )


def _validar_impuestos(factura: Factura, numero: str | None, informe: Informe) -> None:
    repercutidos = [(i, "repercutido") for i in factura.impuestos_repercutidos]
    retenidos = [(i, "retenido") for i in factura.impuestos_retenidos]
    for impuesto, clase in repercutidos + retenidos:
        nombre = _nombre(impuesto, clase)
        informe.obligatorio(impuesto.base, f"la base de {nombre}", numero)
        informe.obligatorio(impuesto.cuota, f"la cuota de {nombre}", numero)
        # Las categorías sin porcentaje (no sujeto, por ejemplo) no se pueden recalcular.
        if impuesto.porcentaje is None:
            continue
        informe.cuadre(
            impuesto.cuota,
            _cuota(impuesto.base, impuesto.porcentaje),
            f"Cuota de {nombre}",
            numero,
        )
        if impuesto.tipo_impuesto == IVA and impuesto.porcentaje not in TIPOS_IVA_HABITUALES:
            informe.aviso("porcentaje_inusual", f"Porcentaje poco habitual: {nombre}", numero)


def _validar_totales(factura: Factura, numero: str | None, informe: Informe) -> None:
    """Recalcula los totales desde las líneas y los impuestos, y los compara.

    Fórmulas de UBL: base = líneas - descuentos + cargos; total = base + impuestos;
    a pagar = total - anticipos + redondeo.
    """
    t = factura.totales

    brutos = [linea.importe_bruto for linea in factura.lineas]
    bruto = sum(brutos, CERO) if brutos and None not in brutos else t.importe_bruto
    informe.cuadre(t.importe_bruto, bruto, "LineExtensionAmount", numero)

    base = _sumar(bruto, t.cargos_generales - t.descuentos_generales)
    informe.cuadre(
        t.base_imponible,
        base,
        "TaxExclusiveAmount",
        numero,
        tambien=_sumar(t.importe_bruto, t.cargos_generales - t.descuentos_generales),
    )

    repercutido = sum((i.cuota or CERO for i in factura.impuestos_repercutidos), CERO)
    informe.cuadre(t.impuestos_repercutidos, repercutido, "TaxAmount (total de impuestos)", numero)

    if factura.impuestos_retenidos:
        informe.aviso(
            "retenciones",
            "La factura tiene retenciones y UBL no dice cómo entran en el total: "
            "no se comprueban el total ni el importe a pagar.",
            numero,
        )
        return

    total = _sumar(base, repercutido)
    declarado = None
    if t.impuestos_repercutidos is not None:
        declarado = _sumar(t.base_imponible, t.impuestos_repercutidos)
    informe.cuadre(t.total_factura, total, "TaxInclusiveAmount", numero, declarado)

    ajuste = t.redondeo - t.anticipos
    informe.cuadre(
        t.total_a_pagar,
        _sumar(total, ajuste),
        "PayableAmount",
        numero,
        tambien=_sumar(t.total_factura, ajuste),
    )
