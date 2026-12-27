"""Lectura de facturas UBL 2.1 (Invoice y CreditNote) y conversión a los mismos modelos.

UBL es el formato europeo (EN 16931) que FACe admite junto a Facturae. A diferencia de
Facturae, todos sus elementos llevan namespace: `cbc` para los datos simples y `cac`
para los bloques. Por eso las rutas se escriben con prefijo ("cac:Party/cbc:ID") y se
pasa el diccionario `ESPACIOS` a ElementTree para que sepa qué es cada prefijo.

Una nota de crédito (CreditNote) se lee como una rectificativa por diferencias: con los
importes en negativo, igual que las de Facturae, para que se resten al sumar.

Este módulo solo lee. No valida: la validación de UBL aún no existe.
"""

import re
from decimal import Decimal
from xml.etree.ElementTree import Element

from mcp_facturae.lectura import _decimal, _texto
from mcp_facturae.modelos import (
    Centro,
    Documento,
    Factura,
    Impuesto,
    Linea,
    Lote,
    Pago,
    Parte,
    Totales,
)

ESPACIOS = {
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}

# Códigos UNTDID 1001 de InvoiceTypeCode que cambian la clase de factura.
TIPOS_DOCUMENTO = {"380": "FC", "389": "AF"}  # comercial y autofactura
CORREGIDA = "384"  # sustituye por completo a otra factura
NOTA_DE_CREDITO = "381"
CERO = Decimal("0")


def parsear_ubl(raiz: Element) -> Documento:
    receptor = _parte(raiz.find("cac:AccountingCustomerParty/cac:Party", ESPACIOS))
    # FACe lleva los DIR3 del receptor dentro de la BuyerReference.
    receptor.centros = _centros(_t(raiz, "cbc:BuyerReference"))
    return Documento(
        version=_texto(raiz, "cbc:UBLVersionID", ESPACIOS) or "2.1",
        modalidad=None,
        lote=Lote(),
        emisor=_parte(raiz.find("cac:AccountingSupplierParty/cac:Party", ESPACIOS)),
        receptor=receptor,
        facturas=[_factura(raiz)],
        formato="ubl",
        raiz_ubl=raiz.tag.rpartition("}")[2],
        especificacion=_t(raiz, "cbc:CustomizationID"),
    )


# --- Ayudas -------------------------------------------------------------------


def _t(nodo: Element | None, ruta: str) -> str | None:
    return _texto(nodo, ruta, ESPACIOS)


def _d(nodo: Element | None, ruta: str, signo: int = 1) -> Decimal | None:
    numero = _decimal(nodo, ruta, ESPACIOS)
    return None if numero is None else signo * numero


def _d0(nodo: Element | None, ruta: str, signo: int = 1) -> Decimal:
    numero = _d(nodo, ruta, signo)
    return CERO if numero is None else numero


# --- Bloques de UBL -----------------------------------------------------------


def _nif(nodo: Element) -> str | None:
    """El NIF, sin el prefijo "ES" del identificador de IVA ("ESB12345674" -> "B12345674")."""
    for ruta in (
        "cac:PartyTaxScheme/cbc:CompanyID",
        "cac:PartyLegalEntity/cbc:CompanyID",
        "cac:PartyIdentification/cbc:ID",
    ):
        valor = _t(nodo, ruta)
        if valor:
            valor = valor.replace(" ", "")
            return valor[2:] if re.fullmatch(r"ES[0-9A-Za-z]{9}", valor) else valor
    return None


def _parte(nodo: Element | None) -> Parte:
    if nodo is None:
        return Parte()
    direccion = nodo.find("cac:PostalAddress", ESPACIOS)
    return Parte(
        nif=_nif(nodo),
        nombre=_t(nodo, "cac:PartyLegalEntity/cbc:RegistrationName")
        or _t(nodo, "cac:PartyName/cbc:Name"),
        direccion=_t(direccion, "cbc:StreetName"),
        codigo_postal=_t(direccion, "cbc:PostalZone"),
        poblacion=_t(direccion, "cbc:CityName"),
        provincia=_t(direccion, "cbc:CountrySubentity"),
        pais=_t(direccion, "cac:Country/cbc:IdentificationCode"),
    )


def _centros(referencia: str | None) -> list[Centro]:
    """Lee los DIR3 de la BuyerReference de FACe: "01|oficina|02|gestor|03|tramitadora|".

    Si no tiene ese formato devuelve una lista vacía: la validación ya lo dirá.
    """
    if not referencia:
        return []
    trozos = referencia.strip().strip("|").split("|")
    roles, codigos = trozos[0::2], trozos[1::2]
    if len(roles) != len(codigos) or not all(re.fullmatch(r"\d{2}", r) for r in roles):
        return []
    return [Centro(codigo=c.strip() or None, rol=r) for r, c in zip(roles, codigos, strict=True)]


def _impuesto(subtotal: Element, signo: int, retenido: bool = False) -> Impuesto:
    categoria = "cac:TaxCategory"
    esquema = _t(subtotal, f"{categoria}/cac:TaxScheme/cbc:ID")
    if retenido:
        tipo = "04"  # retención, como el IRPF de Facturae
    else:
        tipo = "01" if esquema == "VAT" else esquema
    return Impuesto(
        tipo_impuesto=tipo,
        porcentaje=_d(subtotal, f"{categoria}/cbc:Percent"),
        base=_d(subtotal, "cbc:TaxableAmount", signo),
        cuota=_d(subtotal, "cbc:TaxAmount", signo),
    )


def _impuestos(raiz: Element, signo: int) -> tuple[list[Impuesto], list[Impuesto]]:
    """(repercutidos, retenidos). De los TaxTotal solo el primero: el segundo, si hay, es la
    misma cuenta en otra moneda."""
    total = raiz.find("cac:TaxTotal", ESPACIOS)
    repercutidos = [_impuesto(s, signo) for s in _subtotales(total)]
    retenidos = [
        _impuesto(s, signo, retenido=True)
        for retencion in raiz.findall("cac:WithholdingTaxTotal", ESPACIOS)
        for s in _subtotales(retencion)
    ]
    return repercutidos, retenidos


def _subtotales(total: Element | None) -> list[Element]:
    return [] if total is None else total.findall("cac:TaxSubtotal", ESPACIOS)


def _linea(nodo: Element, signo: int) -> Linea:
    importe = _d(nodo, "cbc:LineExtensionAmount", signo)
    descuentos = cargos = CERO
    for ajuste in nodo.findall("cac:AllowanceCharge", ESPACIOS):
        cuantia = signo * abs(_d0(ajuste, "cbc:Amount"))
        if _t(ajuste, "cbc:ChargeIndicator") == "true":
            cargos += cuantia
        else:
            descuentos += cuantia

    cantidad = _d(nodo, "cbc:InvoicedQuantity")
    if cantidad is None:
        cantidad = _d(nodo, "cbc:CreditedQuantity")
    if cantidad is not None:
        cantidad *= signo  # como en Facturae: una rectificativa por diferencias resta
    # El precio puede ser por varias unidades (BaseQuantity): aquí va siempre el de una.
    precio = _d(nodo, "cac:Price/cbc:PriceAmount")
    por_unidades = _d(nodo, "cac:Price/cbc:BaseQuantity")
    if precio is not None and por_unidades:
        precio /= por_unidades

    categoria = nodo.find("cac:Item/cac:ClassifiedTaxCategory", ESPACIOS)
    impuestos = []
    if categoria is not None:
        esquema = _t(categoria, "cac:TaxScheme/cbc:ID")
        impuestos = [
            Impuesto(
                tipo_impuesto="01" if esquema == "VAT" else esquema,
                porcentaje=_d(categoria, "cbc:Percent"),
                base=importe,
            )
        ]
    return Linea(
        descripcion=_t(nodo, "cac:Item/cbc:Name") or _t(nodo, "cac:Item/cbc:Description"),
        cantidad=cantidad,
        precio_unitario=precio,
        coste_total=None if importe is None else importe + descuentos - cargos,
        descuentos=descuentos,
        cargos=cargos,
        importe_bruto=importe,
        impuestos_repercutidos=impuestos,
        # La descripción larga solo se repite aquí si el nombre ya ocupa el título.
        informacion_adicional=(
            _t(nodo, "cac:Item/cbc:Description") if _t(nodo, "cac:Item/cbc:Name") else None
        ),
        motivo_exencion=_t(categoria, "cbc:TaxExemptionReason"),
    )


def _pagos(raiz: Element, signo: int) -> list[Pago]:
    medios = raiz.findall("cac:PaymentMeans", ESPACIOS)
    # Con un único medio de pago, el vencimiento es el total a pagar.
    importe = _d(raiz, "cac:LegalMonetaryTotal/cbc:PayableAmount", signo)
    return [
        Pago(
            fecha_vencimiento=_t(medio, "cbc:PaymentDueDate") or _t(raiz, "cbc:DueDate"),
            importe=importe if len(medios) == 1 else None,
            forma_pago=_t(medio, "cbc:PaymentMeansCode"),
            iban=_t(medio, "cac:PayeeFinancialAccount/cbc:ID"),
        )
        for medio in medios
    ]


def _totales(raiz: Element, signo: int) -> Totales:
    t = raiz.find("cac:LegalMonetaryTotal", ESPACIOS)
    retenido = sum(
        (
            _d0(s, "cbc:TaxAmount", signo)
            for r in raiz.findall("cac:WithholdingTaxTotal", ESPACIOS)
            for s in _subtotales(r)
        ),
        CERO,
    )
    return Totales(
        importe_bruto=_d(t, "cbc:LineExtensionAmount", signo),
        descuentos_generales=_d0(t, "cbc:AllowanceTotalAmount", signo),
        cargos_generales=_d0(t, "cbc:ChargeTotalAmount", signo),
        base_imponible=_d(t, "cbc:TaxExclusiveAmount", signo),
        impuestos_repercutidos=_d(raiz, "cac:TaxTotal/cbc:TaxAmount", signo),
        impuestos_retenidos=retenido,
        total_factura=_d(t, "cbc:TaxInclusiveAmount", signo),
        anticipos=_d0(t, "cbc:PrepaidAmount", signo),
        redondeo=_d0(t, "cbc:PayableRoundingAmount", signo),
        pendiente_de_pago=_d(t, "cbc:PayableAmount", signo),
        total_a_pagar=_d(t, "cbc:PayableAmount", signo),
    )


def _factura(raiz: Element) -> Factura:
    nota_de_credito = raiz.tag.endswith("}CreditNote")
    codigo = _t(raiz, "cbc:CreditNoteTypeCode" if nota_de_credito else "cbc:InvoiceTypeCode")
    abono = nota_de_credito or codigo == NOTA_DE_CREDITO
    signo = -1 if abono else 1
    rectificativa = abono or codigo == CORREGIDA

    repercutidos, retenidos = _impuestos(raiz, signo)
    lineas = raiz.findall("cac:CreditNoteLine" if nota_de_credito else "cac:InvoiceLine", ESPACIOS)
    notas = [
        t.text.strip() for t in raiz.findall("cbc:Note", ESPACIOS) if t.text and t.text.strip()
    ]
    return Factura(
        numero=_t(raiz, "cbc:ID"),
        tipo_documento=TIPOS_DOCUMENTO.get(codigo or ""),
        clase="OR" if rectificativa else "OO",
        fecha_expedicion=_t(raiz, "cbc:IssueDate"),
        fecha_operacion=_t(raiz, "cbc:TaxPointDate"),
        # Un abono ya es la diferencia (02); una factura corregida sustituye a la original (01).
        metodo_correccion=("02" if abono else "01") if rectificativa else None,
        numero_rectificada=_t(raiz, "cac:BillingReference/cac:InvoiceDocumentReference/cbc:ID"),
        moneda=_t(raiz, "cbc:DocumentCurrencyCode"),
        lineas=[_linea(linea, signo) for linea in lineas],
        impuestos_repercutidos=repercutidos,
        impuestos_retenidos=retenidos,
        totales=_totales(raiz, signo),
        pagos=_pagos(raiz, signo),
        informacion_adicional=" ".join(notas) or None,
        referencia_comprador=_t(raiz, "cbc:BuyerReference"),
        tipo_ubl=codigo,
    )
