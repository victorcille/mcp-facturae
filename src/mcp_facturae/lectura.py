"""Lectura de un XML Facturae 3.2.x y conversión a los modelos.

Este módulo solo lee: no comprueba que los importes cuadren (eso es `validacion.py`).
Solo falla si no puede interpretar el fichero.

En Facturae únicamente el elemento raíz lleva namespace; los hijos no. Por eso las
rutas como "Parties/SellerParty" se escriben sin prefijos.
"""

from dataclasses import asdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree.ElementTree import Element, ParseError

# defusedxml protege frente a XML maliciosos (XXE, "billion laughs").
from defusedxml import DefusedXmlException
from defusedxml import ElementTree as SafeET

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

NAMESPACES = {
    "http://www.facturae.es/Facturae/2009/v3.2/Facturae": "3.2",
    "http://www.facturae.es/Facturae/2014/v3.2.1/Facturae": "3.2.1",
    "http://www.facturae.gob.es/formato/Versiones/Facturaev3_2_2.xml": "3.2.2",
}

# UBL 2.1: (namespace, elemento raíz). Una nota de crédito es un documento distinto.
RAICES_UBL = {
    ("urn:oasis:names:specification:ubl:schema:xsd:Invoice-2", "Invoice"),
    ("urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2", "CreditNote"),
}


class ErrorLectura(Exception):
    """El fichero no se puede interpretar como Facturae 3.2.x ni como UBL 2.1."""


def leer_factura(ruta: str | Path) -> dict:
    """Lee un fichero Facturae y devuelve un diccionario apto para JSON."""
    return a_json(leer_documento(ruta))


def leer_documento(ruta: str | Path) -> Documento:
    try:
        contenido = Path(ruta).read_bytes()
    except OSError as error:
        raise ErrorLectura(f"No se puede abrir el fichero: {error}") from error
    return parsear(contenido)


def parsear(contenido: bytes) -> Documento:
    try:
        raiz = SafeET.fromstring(contenido)
    except (ParseError, DefusedXmlException) as error:
        raise ErrorLectura(f"XML no válido: {error}") from error

    # ElementTree representa la raíz como "{namespace}Facturae".
    namespace, _, nombre = raiz.tag.rpartition("}")
    namespace = namespace.lstrip("{")
    if (namespace, nombre) in RAICES_UBL:
        # Import local: lectura_ubl usa las ayudas de este módulo y no puede importarse arriba.
        from mcp_facturae.lectura_ubl import parsear_ubl

        return parsear_ubl(raiz)
    if nombre != "Facturae" or namespace not in NAMESPACES:
        raise ErrorLectura(f"No es un Facturae 3.2.x o UBL 2.1 (elemento raíz: {raiz.tag})")

    return Documento(
        version=_texto(raiz, "FileHeader/SchemaVersion"),
        modalidad=_texto(raiz, "FileHeader/Modality"),
        lote=_lote(raiz),
        emisor=_parte(raiz.find("Parties/SellerParty")),
        receptor=_parte(raiz.find("Parties/BuyerParty")),
        facturas=[_factura(nodo) for nodo in raiz.findall("Invoices/Invoice")],
        firmado=raiz.find("{http://www.w3.org/2000/09/xmldsig#}Signature") is not None,
        con_cesion=raiz.find("FileHeader/FactoringAssignmentData") is not None,
    )


def a_json(documento: Documento) -> dict:
    """Convierte el documento en dict/list/str. Los Decimal pasan a texto ("121.00")."""
    return _serializar(asdict(documento))


def _serializar(valor):
    if isinstance(valor, dict):
        return {clave: _serializar(v) for clave, v in valor.items()}
    if isinstance(valor, list):
        return [_serializar(v) for v in valor]
    if isinstance(valor, Decimal):
        return format(valor, "f")
    return valor


# --- Ayudas para leer nodos ---------------------------------------------------


def _texto(nodo: Element | None, ruta: str, espacios: dict | None = None) -> str | None:
    """Texto del hijo en `ruta`. `espacios` (prefijo -> namespace) es para rutas con prefijos."""
    if nodo is None:
        return None
    texto = nodo.findtext(ruta, namespaces=espacios)
    if texto is None:
        return None
    return texto.strip() or None


def _decimal(nodo: Element | None, ruta: str, espacios: dict | None = None) -> Decimal | None:
    texto = _texto(nodo, ruta, espacios)
    if texto is None:
        return None
    try:
        numero = Decimal(texto)
    except InvalidOperation:
        numero = None
    # Decimal admite "NaN" e "Infinity", que aquí no tienen sentido.
    if numero is None or not numero.is_finite():
        raise ErrorLectura(f"Importe no numérico en {ruta}: {texto!r}")
    return numero


def _decimal_o_cero(nodo: Element | None, ruta: str) -> Decimal:
    numero = _decimal(nodo, ruta)
    return Decimal("0") if numero is None else numero


def _suma(nodo: Element, ruta: str, campo: str) -> Decimal:
    return sum((_decimal_o_cero(hijo, campo) for hijo in nodo.findall(ruta)), Decimal("0"))


# --- Bloques de Facturae ------------------------------------------------------


def _lote(raiz: Element) -> Lote:
    batch = raiz.find("FileHeader/Batch")
    numero = _decimal(batch, "InvoicesCount")
    return Lote(
        identificador=_texto(batch, "BatchIdentifier"),
        numero_facturas=None if numero is None else int(numero),
        total_facturas=_decimal(batch, "TotalInvoicesAmount/TotalAmount"),
        total_pendiente=_decimal(batch, "TotalOutstandingAmount/TotalAmount"),
        total_a_pagar=_decimal(batch, "TotalExecutableAmount/TotalAmount"),
    )


def _parte(nodo: Element | None) -> Parte:
    if nodo is None:
        return Parte()

    # La parte es una empresa (LegalEntity) o una persona física (Individual).
    entidad = nodo.find("LegalEntity")
    nombre_pila = primer_apellido = None
    if entidad is not None:
        nombre = _texto(entidad, "CorporateName")
    else:
        entidad = nodo.find("Individual")
        trozos = [_texto(entidad, c) for c in ("Name", "FirstSurname", "SecondSurname")]
        nombre = " ".join(t for t in trozos if t) or None
        nombre_pila, primer_apellido = trozos[0], trozos[1]

    parte = Parte(
        nif=_texto(nodo, "TaxIdentification/TaxIdentificationNumber"),
        nombre=nombre,
        nombre_pila=nombre_pila,
        primer_apellido=primer_apellido,
        tipo_persona=_texto(nodo, "TaxIdentification/PersonTypeCode"),
        tipo_residencia=_texto(nodo, "TaxIdentification/ResidenceTypeCode"),
        centros=[
            Centro(codigo=_texto(c, "CentreCode"), rol=_texto(c, "RoleTypeCode"))
            for c in nodo.findall("AdministrativeCentres/AdministrativeCentre")
        ],
    )
    if entidad is None:
        return parte

    direccion = entidad.find("AddressInSpain")
    if direccion is not None:
        parte.codigo_postal = _texto(direccion, "PostCode")
        parte.poblacion = _texto(direccion, "Town")
    else:
        direccion = entidad.find("OverseasAddress")
        parte.poblacion = _texto(direccion, "PostCodeAndTown")
    parte.direccion = _texto(direccion, "Address")
    parte.provincia = _texto(direccion, "Province")
    parte.pais = _texto(direccion, "CountryCode")
    return parte


def _impuestos(nodo: Element, ruta: str) -> list[Impuesto]:
    return [
        Impuesto(
            tipo_impuesto=_texto(tax, "TaxTypeCode"),
            porcentaje=_decimal(tax, "TaxRate"),
            base=_decimal(tax, "TaxableBase/TotalAmount"),
            cuota=_decimal(tax, "TaxAmount/TotalAmount"),
            porcentaje_recargo=_decimal(tax, "EquivalenceSurcharge"),
            cuota_recargo=_decimal(tax, "EquivalenceSurchargeAmount/TotalAmount"),
        )
        for tax in nodo.findall(f"{ruta}/Tax")
    ]


def _linea(nodo: Element) -> Linea:
    return Linea(
        descripcion=_texto(nodo, "ItemDescription"),
        cantidad=_decimal(nodo, "Quantity"),
        precio_unitario=_decimal(nodo, "UnitPriceWithoutTax"),
        coste_total=_decimal(nodo, "TotalCost"),
        descuentos=_suma(nodo, "DiscountsAndRebates/Discount", "DiscountAmount"),
        cargos=_suma(nodo, "Charges/Charge", "ChargeAmount"),
        importe_bruto=_decimal(nodo, "GrossAmount"),
        impuestos_repercutidos=_impuestos(nodo, "TaxesOutputs"),
        impuestos_retenidos=_impuestos(nodo, "TaxesWithheld"),
        informacion_adicional=_texto(nodo, "AdditionalLineItemInformation"),
        motivo_exencion=_texto(nodo, "SpecialTaxableEvent/SpecialTaxableEventReason"),
    )


def _pago(nodo: Element) -> Pago:
    return Pago(
        fecha_vencimiento=_texto(nodo, "InstallmentDueDate"),
        importe=_decimal(nodo, "InstallmentAmount"),
        forma_pago=_texto(nodo, "PaymentMeans"),
        iban=_texto(nodo, "AccountToBeCredited/IBAN"),
    )


def _totales(nodo: Element | None) -> Totales:
    if nodo is None:
        return Totales()
    return Totales(
        importe_bruto=_decimal(nodo, "TotalGrossAmount"),
        descuentos_generales=_decimal_o_cero(nodo, "TotalGeneralDiscounts"),
        cargos_generales=_decimal_o_cero(nodo, "TotalGeneralSurcharges"),
        base_imponible=_decimal(nodo, "TotalGrossAmountBeforeTaxes"),
        impuestos_repercutidos=_decimal(nodo, "TotalTaxOutputs"),
        impuestos_retenidos=_decimal(nodo, "TotalTaxesWithheld"),
        total_factura=_decimal(nodo, "InvoiceTotal"),
        subvenciones=_suma(nodo, "Subsidies/Subsidy", "SubsidyAmount"),
        anticipos=_decimal_o_cero(nodo, "TotalPaymentsOnAccount"),
        pendiente_de_pago=_decimal(nodo, "TotalOutstandingAmount"),
        retenciones_de_garantia=_decimal_o_cero(nodo, "AmountsWithheld/WithholdingAmount"),
        suplidos=_decimal_o_cero(nodo, "TotalReimbursableExpenses"),
        gastos_financieros=_decimal_o_cero(nodo, "TotalFinancialExpenses"),
        total_a_pagar=_decimal(nodo, "TotalExecutableAmount"),
    )


def _factura(nodo: Element) -> Factura:
    cabecera = nodo.find("InvoiceHeader")
    emision = nodo.find("InvoiceIssueData")
    return Factura(
        numero=_texto(cabecera, "InvoiceNumber"),
        serie=_texto(cabecera, "InvoiceSeriesCode"),
        tipo_documento=_texto(cabecera, "InvoiceDocumentType"),
        clase=_texto(cabecera, "InvoiceClass"),
        fecha_expedicion=_texto(emision, "IssueDate"),
        fecha_operacion=_texto(emision, "OperationDate"),
        metodo_correccion=_texto(cabecera, "Corrective/CorrectionMethod"),
        numero_rectificada=_texto(cabecera, "Corrective/InvoiceNumber"),
        serie_rectificada=_texto(cabecera, "Corrective/InvoiceSeriesCode"),
        moneda=_texto(emision, "InvoiceCurrencyCode"),
        lineas=[_linea(linea) for linea in nodo.findall("Items/InvoiceLine")],
        impuestos_repercutidos=_impuestos(nodo, "TaxesOutputs"),
        impuestos_retenidos=_impuestos(nodo, "TaxesWithheld"),
        totales=_totales(nodo.find("InvoiceTotals")),
        pagos=[_pago(pago) for pago in nodo.findall("PaymentDetails/Installment")],
        textos_legales=[
            t.text.strip() for t in nodo.findall("LegalLiterals/LegalReference") if t.text
        ],
        informacion_adicional=_texto(nodo, "AdditionalData/InvoiceAdditionalInformation"),
    )
