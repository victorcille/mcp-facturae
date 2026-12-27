"""Las herramientas (resumen, búsqueda, validación, vista, servidor) con facturas UBL."""

import shutil
from decimal import Decimal
from pathlib import Path

from mcp_facturae.busqueda import buscar_facturas
from mcp_facturae.lectura import leer_documento
from mcp_facturae.resumen import resumen_iva
from mcp_facturae.validacion import validar_factura
from mcp_facturae.vista import render

UBL = Path(__file__).parent / "ejemplos_ubl"
FACTURA = UBL / "factura_simple.xml"
NOTA_CREDITO = UBL / "nota_credito.xml"
TITULAR = "12345678Z"  # el cliente de las facturas de ejemplo


def test_resumen_de_iva_suma_la_factura_y_resta_la_nota_de_credito():
    resumen = resumen_iva([str(UBL)], TITULAR, "2026-T4")

    assert resumen["facturas_incluidas"] == 2
    # Recibidas: 21 % -> 42 - 21 = 21; 10 % -> 10.
    assert Decimal(resumen["deducible"]["cuota_total"]) == Decimal("31.00")
    assert Decimal(resumen["deducible"]["base_total"]) == Decimal("200.00")
    assert resumen["excluidas"] == []
    # Son válidas y la nota de crédito no necesita su original: sin avisos.
    assert resumen["avisos"] == []


def test_el_resumen_avisa_de_una_ubl_con_importes_que_no_cuadran(tmp_path):
    texto = FACTURA.read_text(encoding="utf-8")
    texto = texto.replace(
        '<cbc:TaxAmount currencyID="EUR">42.00', '<cbc:TaxAmount currencyID="EUR">40.00', 1
    )
    (tmp_path / "mala.xml").write_text(texto, encoding="utf-8")

    resumen = resumen_iva([str(tmp_path)], TITULAR)

    assert any("mala.xml tiene" in a and "error(es) de validación" in a for a in resumen["avisos"])


def test_busca_facturas_ubl():
    resultado = buscar_facturas([str(UBL)], nif=TITULAR, desde="2026-11-16")

    assert resultado["encontradas"] == 1
    factura = resultado["facturas"][0]
    assert factura["factura"] == "A2026-001"
    assert factura["rectificativa"] is True
    assert factura["sentido"] == "recibida"
    assert factura["total"] == "-121.00"


def test_una_factura_ubl_corregida_sustituye_a_la_original(tmp_path):
    corregida = FACTURA.read_text(encoding="utf-8")
    corregida = corregida.replace("<cbc:ID>F2026-001<", "<cbc:ID>F2026-002<", 1)
    corregida = corregida.replace("<cbc:InvoiceTypeCode>380<", "<cbc:InvoiceTypeCode>384<")
    corregida = corregida.replace(
        "<cbc:BuyerReference>",
        "<cac:BillingReference><cac:InvoiceDocumentReference><cbc:ID>F2026-001"
        "</cbc:ID></cac:InvoiceDocumentReference></cac:BillingReference><cbc:BuyerReference>",
    )
    (tmp_path / "corregida.xml").write_text(corregida, encoding="utf-8")
    shutil.copy(FACTURA, tmp_path / "original.xml")

    resumen = resumen_iva([str(tmp_path)], TITULAR)

    # Cuenta una sola vez: 42 + 10, no el doble.
    assert Decimal(resumen["deducible"]["cuota_total"]) == Decimal("52.00")
    assert any("sustituye a F2026-001" in a for a in resumen["avisos"])


def test_validar_acepta_una_ubl_correcta_tambien_para_face():
    informe = validar_factura(NOTA_CREDITO, para_face=True)

    assert informe["errores"] == []
    assert informe["para_administracion"] is True


def test_la_vista_dibuja_una_factura_ubl():
    html = render(leer_documento(FACTURA))

    assert "F2026-001" in html
    assert "Suministros Ficticios SL" in html
    assert "352" in html
