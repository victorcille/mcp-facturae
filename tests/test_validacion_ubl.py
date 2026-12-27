"""Validación de facturas UBL: esquema XSD, campos obligatorios, NIF y cuadre de importes."""

from pathlib import Path

import pytest

from mcp_facturae.validacion import validar_factura

UBL = Path(__file__).parent / "ejemplos_ubl"

RETENCION = (
    '<cac:WithholdingTaxTotal><cbc:TaxAmount currencyID="EUR">45.00</cbc:TaxAmount>'
    '<cac:TaxSubtotal><cbc:TaxableAmount currencyID="EUR">300.00</cbc:TaxableAmount>'
    '<cbc:TaxAmount currencyID="EUR">45.00</cbc:TaxAmount><cac:TaxCategory><cbc:ID>S</cbc:ID>'
    "<cbc:Percent>15</cbc:Percent><cac:TaxScheme><cbc:ID>IRPF</cbc:ID></cac:TaxScheme>"
    "</cac:TaxCategory></cac:TaxSubtotal></cac:WithholdingTaxTotal>\n  <cac:LegalMonetaryTotal>"
)


def eur(etiqueta: str, valor: str) -> str:
    return f'<cbc:{etiqueta} currencyID="EUR">{valor}</cbc:{etiqueta}>'


def validar(tmp_path, *cambios: tuple[str, str], base="factura_simple.xml", **opciones) -> dict:
    texto = (UBL / base).read_text(encoding="utf-8")
    for antes, despues in cambios:
        assert antes in texto, antes
        texto = texto.replace(antes, despues, 1)
    ruta = tmp_path / "factura.xml"
    ruta.write_text(texto, encoding="utf-8")
    return validar_factura(ruta, **opciones)


def codigos(informe: dict, clave: str = "errores") -> list[str]:
    return [i["codigo"] for i in informe[clave]]


@pytest.mark.parametrize("fichero", ["factura_simple.xml", "nota_credito.xml"])
def test_los_ejemplos_son_validos(fichero):
    informe = validar_factura(UBL / fichero)

    assert informe["errores"] == []
    assert informe["valida"] is True
    assert informe["para_administracion"] is False


def test_avisa_de_lo_que_no_comprueba():
    informe = validar_factura(UBL / "factura_simple.xml")

    assert codigos(informe, "avisos") == ["ubl_reglas_europeas"]
    assert "EN 16931" in informe["avisos"][0]["mensaje"]


def test_para_face_avisa_de_lo_que_exige_frente_a_ubl(tmp_path):
    informe = validar(tmp_path, para_face=True)
    assert codigos(informe, "avisos") == ["ubl_reglas_europeas", "ubl_face_sin_comprobar"]

    sin_referencia = validar(
        tmp_path,
        ("<cbc:BuyerReference>REF-COMPRADOR-1</cbc:BuyerReference>", ""),
        para_face=True,
    )
    assert "falta_buyer_reference" in codigos(sin_referencia, "avisos")


def test_un_total_mal_puesto_da_un_unico_error(tmp_path):
    informe = validar(
        tmp_path, (eur("TaxInclusiveAmount", "352.00"), eur("TaxInclusiveAmount", "350.00"))
    )

    assert codigos(informe) == ["importe_no_cuadra"]
    assert "TaxInclusiveAmount" in informe["errores"][0]["mensaje"]


def test_una_cuota_que_no_es_base_por_porcentaje(tmp_path):
    informe = validar(tmp_path, (eur("TaxAmount", "42.00"), eur("TaxAmount", "40.00")))

    mensajes = [e["mensaje"] for e in informe["errores"]]
    assert any("Cuota de IVA repercutido al 21" in m for m in mensajes)
    assert any("TaxAmount" in m and "52" in m for m in mensajes)  # el total de impuestos


def test_una_linea_que_no_cuadra(tmp_path):
    linea = eur("LineExtensionAmount", "200.00") + "\n    <cac:Item>"
    informe = validar(tmp_path, (linea, linea.replace("200.00", "210.00")))

    assert any("Línea 1" in e["mensaje"] for e in informe["errores"])


def test_nif_espanol_con_digito_de_control_incorrecto(tmp_path):
    informe = validar(tmp_path, ("ES12345678Z", "ES12345678A"))

    assert codigos(informe) == ["nif_no_valido"]
    assert "receptor" in informe["errores"][0]["mensaje"]


def test_nif_extranjero_no_se_comprueba(tmp_path):
    # La primera dirección del fichero es la del emisor.
    pais = "<cbc:IdentificationCode>ES<"
    informe = validar(tmp_path, ("ESB12345674", "FR12345678901"), (pais, pais.replace("ES", "FR")))

    assert informe["errores"] == []


def test_falta_el_numero_y_se_dice_una_sola_vez(tmp_path):
    informe = validar(tmp_path, ("<cbc:ID>F2026-001</cbc:ID>", ""))

    assert codigos(informe) == ["campo_obligatorio"]
    assert "número" in informe["errores"][0]["mensaje"]


def test_una_fecha_mal_escrita_se_dice_una_sola_vez(tmp_path):
    informe = validar(tmp_path, ("2026-11-15", "15/11/2026"))

    assert len(informe["errores"]) == 1


def test_un_porcentaje_con_letras_no_se_repite(tmp_path):
    informe = validar(tmp_path, ("<cbc:Percent>10<", "<cbc:Percent>diez<"))

    assert len(informe["errores"]) == 1


def test_con_retenciones_no_se_comprueba_el_total_y_se_avisa(tmp_path):
    informe = validar(tmp_path, ("<cac:LegalMonetaryTotal>", RETENCION))

    assert informe["errores"] == []
    assert "retenciones" in codigos(informe, "avisos")


def test_el_redondeo_a_pagar_cuenta(tmp_path):
    informe = validar(
        tmp_path,
        (
            eur("PayableAmount", "352.00"),
            eur("PayableRoundingAmount", "0.40") + eur("PayableAmount", "352.40"),
        ),
    )

    assert informe["errores"] == []


def test_el_precio_puede_ser_por_varias_unidades(tmp_path):
    # 20 monitores a 100 € cada 10 unidades = 10 € la unidad: 200 €.
    precio = eur("PriceAmount", "100.00")
    informe = validar(
        tmp_path,
        (
            f"<cac:Price>{precio}</cac:Price>",
            f"<cac:Price>{precio}<cbc:BaseQuantity>10</cbc:BaseQuantity></cac:Price>",
        ),
        ('unitCode="C62">2<', 'unitCode="C62">20<'),
    )

    assert informe["errores"] == []


def test_una_nota_de_credito_con_descuento_en_la_linea(tmp_path):
    # 2 monitores a 100 € con 20 € de descuento: 180 € de línea.
    ajuste = (
        "<cac:AllowanceCharge><cbc:ChargeIndicator>false</cbc:ChargeIndicator>"
        + eur("Amount", "20.00")
        + "</cac:AllowanceCharge>"
    )
    linea = eur("LineExtensionAmount", "100.00") + "\n    <cac:Item>"
    informe = validar(
        tmp_path,
        ('unitCode="C62">1<', 'unitCode="C62">2<'),
        (linea, eur("LineExtensionAmount", "180.00") + ajuste + "<cac:Item>"),
        base="nota_credito.xml",
    )

    # La línea cuadra; los totales de la cabecera (100) ya no, y eso sí se dice.
    assert not any("Línea 1" in e["mensaje"] for e in informe["errores"])
    assert informe["errores"]
