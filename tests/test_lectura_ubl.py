"""Lectura de facturas UBL 2.1 (Invoice y CreditNote) al mismo modelo que Facturae."""

from decimal import Decimal
from pathlib import Path

import pytest

from mcp_facturae.lectura import ErrorLectura, leer_documento, leer_factura, parsear

UBL = Path(__file__).parent / "ejemplos_ubl"
FACTURA = UBL / "factura_simple.xml"
NOTA_CREDITO = UBL / "nota_credito.xml"


def test_lee_la_cabecera_de_una_factura():
    documento = leer_documento(FACTURA)
    factura = documento.facturas[0]

    assert documento.formato == "ubl"
    assert documento.version == "2.1"
    assert documento.firmado is False
    assert len(documento.facturas) == 1
    assert factura.numero == "F2026-001"
    assert factura.fecha_expedicion == "2026-11-15"
    assert factura.moneda == "EUR"
    assert factura.clase == "OO"
    assert factura.referencia_comprador == "REF-COMPRADOR-1"
    assert factura.informacion_adicional == "Factura de ejemplo"


def test_lee_emisor_y_receptor_sin_el_prefijo_es_del_nif():
    documento = leer_documento(FACTURA)

    assert documento.emisor.nif == "B12345674"
    assert documento.emisor.nombre == "Suministros Ficticios SL"
    assert documento.emisor.poblacion == "Madrid"
    assert documento.emisor.codigo_postal == "28001"
    assert documento.emisor.direccion == "Calle Inventada 1"
    assert documento.receptor.nif == "12345678Z"
    assert documento.receptor.nombre == "Persona De Ejemplo"


def test_lee_lineas_impuestos_y_totales():
    factura = leer_documento(FACTURA).facturas[0]

    assert [linea.descripcion for linea in factura.lineas] == ["Monitor", "Transporte de viajeros"]
    monitor = factura.lineas[0]
    assert monitor.cantidad == Decimal("2")
    assert monitor.precio_unitario == Decimal("100.00")
    assert monitor.importe_bruto == Decimal("200.00")
    assert monitor.informacion_adicional == "Monitor de 24 pulgadas"
    assert monitor.impuestos_repercutidos[0].porcentaje == Decimal("21")

    iva = {i.porcentaje: (i.base, i.cuota) for i in factura.impuestos_repercutidos}
    assert iva == {
        Decimal("21"): (Decimal("200.00"), Decimal("42.00")),
        Decimal("10"): (Decimal("100.00"), Decimal("10.00")),
    }
    assert {i.tipo_impuesto for i in factura.impuestos_repercutidos} == {"01"}

    totales = factura.totales
    assert totales.base_imponible == Decimal("300.00")
    assert totales.impuestos_repercutidos == Decimal("52.00")
    assert totales.total_factura == Decimal("352.00")
    assert totales.total_a_pagar == Decimal("352.00")


def test_lee_el_pago():
    pago = leer_documento(FACTURA).facturas[0].pagos[0]

    assert pago.fecha_vencimiento == "2026-12-15"
    assert pago.iban == "ES9121000418450200051332"
    assert pago.importe == Decimal("352.00")


def test_una_nota_de_credito_es_una_rectificativa_con_importes_negativos():
    documento = leer_documento(NOTA_CREDITO)
    factura = documento.facturas[0]

    assert factura.numero == "A2026-001"
    assert factura.clase == "OR"
    assert factura.metodo_correccion == "02"  # por diferencias: ya es la diferencia
    assert factura.numero_rectificada == "F2026-001"
    assert factura.totales.base_imponible == Decimal("-100.00")
    assert factura.totales.total_factura == Decimal("-121.00")
    assert factura.impuestos_repercutidos[0].base == Decimal("-100.00")
    assert factura.impuestos_repercutidos[0].cuota == Decimal("-21.00")
    assert factura.lineas[0].importe_bruto == Decimal("-100.00")
    assert factura.lineas[0].cantidad == Decimal("-1")  # la cantidad resta, como en Facturae


def test_el_json_de_ubl_tiene_la_misma_forma_que_el_de_facturae():
    ubl = leer_factura(FACTURA)
    facturae = leer_factura(Path(__file__).parent / "ejemplos" / "factura_simple.xml")

    assert ubl.keys() == facturae.keys()
    assert ubl["formato"] == "ubl"
    assert facturae["formato"] == "facturae"
    assert ubl["facturas"][0]["totales"]["total_factura"] == "352.00"


def test_la_factura_corregida_384_sustituye_a_la_original():
    xml = FACTURA.read_text(encoding="utf-8")
    xml = xml.replace("<cbc:InvoiceTypeCode>380<", "<cbc:InvoiceTypeCode>384<")
    xml = xml.replace(
        "<cbc:BuyerReference>",
        "<cac:BillingReference><cac:InvoiceDocumentReference><cbc:ID>F2026-000"
        "</cbc:ID></cac:InvoiceDocumentReference></cac:BillingReference>"
        "<cbc:BuyerReference>",
    )
    factura = parsear(xml.encode()).facturas[0]

    assert factura.clase == "OR"
    assert factura.metodo_correccion == "01"
    assert factura.numero_rectificada == "F2026-000"
    assert factura.totales.total_factura == Decimal("352.00")  # sin cambiar de signo


def test_un_nif_extranjero_conserva_su_prefijo():
    xml = FACTURA.read_text(encoding="utf-8").replace("ESB12345674", "FR12345678901")
    assert parsear(xml.encode()).emisor.nif == "FR12345678901"


def test_un_importe_no_numerico_da_error():
    xml = FACTURA.read_text(encoding="utf-8").replace(">352.00<", ">mucho<", 1)
    with pytest.raises(ErrorLectura, match="Importe no numérico"):
        parsear(xml.encode())


def test_otro_xml_sigue_dando_error():
    with pytest.raises(ErrorLectura, match="Facturae 3.2.x o UBL 2.1"):
        parsear(b"<Order xmlns='urn:oasis:names:specification:ubl:schema:xsd:Order-2'/>")
