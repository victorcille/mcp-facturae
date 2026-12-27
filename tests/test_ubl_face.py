"""Reglas del CIUS-ES-FACE para las facturas UBL que van a la Administración."""

from pathlib import Path

import pytest

from mcp_facturae.lectura import leer_documento
from mcp_facturae.validacion import validar_factura

UBL = Path(__file__).parent / "ejemplos_ubl"
REFERENCIA = "01|L01999991|02|L01999992|03|L01999993|"


def validar(tmp_path, *cambios: tuple[str, str], base="factura_administracion.xml", **opciones):
    texto = (UBL / base).read_text(encoding="utf-8")
    for antes, despues in cambios:
        assert antes in texto, antes
        texto = texto.replace(antes, despues, 1)
    ruta = tmp_path / "factura.xml"
    ruta.write_text(texto, encoding="utf-8")
    return validar_factura(ruta, **opciones)


def codigos(informe, clave="errores"):
    return [i["codigo"] for i in informe[clave]]


def test_la_referencia_del_comprador_se_lee_como_centros_dir3():
    receptor = leer_documento(UBL / "factura_administracion.xml").receptor

    assert [(c.rol, c.codigo) for c in receptor.centros] == [
        ("01", "L01999991"),
        ("02", "L01999992"),
        ("03", "L01999993"),
    ]


def test_sin_pipe_final_y_en_otro_orden_tambien_vale():
    # Es el formato del ejemplo oficial de la SGAD.
    from mcp_facturae.lectura import parsear

    texto = (UBL / "factura_administracion.xml").read_text(encoding="utf-8")
    texto = texto.replace(REFERENCIA, "03|L01999993|02|L01999992|01|L01999991")
    centros = parsear(texto.encode()).receptor.centros

    assert {c.rol: c.codigo for c in centros} == {
        "01": "L01999991",
        "02": "L01999992",
        "03": "L01999993",
    }


def test_una_factura_correcta_a_la_administracion(tmp_path):
    informe = validar(tmp_path)

    assert informe["errores"] == []
    assert informe["para_administracion"] is True  # se deduce de los DIR3
    assert "sin_firma" not in codigos(informe, "avisos")  # UBL va sin firma


def test_se_deduce_la_administracion_solo_si_hay_dir3(tmp_path):
    informe = validar(tmp_path, base="factura_simple.xml")
    assert informe["para_administracion"] is False


def test_falta_la_referencia_del_comprador(tmp_path):
    informe = validar(tmp_path, (f"<cbc:BuyerReference>{REFERENCIA}</cbc:BuyerReference>", ""))

    assert codigos(informe) == ["falta_buyer_reference"]
    assert informe["errores"][0]["rechaza"] == "FACe"


def test_una_referencia_que_no_tiene_el_formato(tmp_path):
    informe = validar(tmp_path, (REFERENCIA, "REF-COMPRADOR-1"), para_face=True)

    assert codigos(informe) == ["buyer_reference_formato"]


def test_falta_uno_de_los_tres_dir3(tmp_path):
    informe = validar(tmp_path, (REFERENCIA, "01|L01999991|02|L01999992|"))

    assert codigos(informe) == ["falta_dir3"]
    assert "unidad tramitadora" in informe["errores"][0]["mensaje"]
    assert "BuyerReference" in informe["errores"][0]["mensaje"]


def test_un_dir3_con_formato_raro_solo_es_aviso(tmp_path):
    informe = validar(tmp_path, (REFERENCIA, "01|L01999991|02|L01999992|03|ABC|"))

    assert informe["errores"] == []
    assert "dir3_formato" in codigos(informe, "avisos")


def test_solo_se_admiten_los_tipos_380_y_384(tmp_path):
    informe = validar(tmp_path, ("<cbc:InvoiceTypeCode>380<", "<cbc:InvoiceTypeCode>389<"))

    assert codigos(informe) == ["tipo_no_admitido"]
    assert "380" in informe["errores"][0]["mensaje"]


def test_una_nota_de_credito_no_se_admite_en_face(tmp_path):
    informe = validar(tmp_path, base="nota_credito.xml", para_face=True)

    assert "tipo_no_admitido" in codigos(informe)
    assert (
        "384" in [e for e in informe["errores"] if e["codigo"] == "tipo_no_admitido"][0]["mensaje"]
    )


def test_la_factura_corregida_384_es_la_forma_de_rectificar(tmp_path):
    informe = validar(
        tmp_path,
        ("<cbc:InvoiceTypeCode>380<", "<cbc:InvoiceTypeCode>384<"),
        (
            "<cac:AccountingSupplierParty>",
            "<cac:BillingReference><cac:InvoiceDocumentReference><cbc:ID>F2026-000</cbc:ID>"
            "</cac:InvoiceDocumentReference></cac:BillingReference>"
            "\n  <cac:AccountingSupplierParty>",
        ),
    )

    assert informe["errores"] == []


def test_el_numero_de_factura_no_pasa_de_20_caracteres(tmp_path):
    informe = validar(tmp_path, ("<cbc:ID>F2026-001<", "<cbc:ID>F2026-0000000000000001<"))

    assert codigos(informe) == ["numero_demasiado_largo"]


@pytest.mark.parametrize("especificacion", ["urn:cen.eu:en16931:2017", "otra-cosa"])
def test_avisa_si_no_declara_el_cius_de_face(tmp_path, especificacion):
    informe = validar(
        tmp_path,
        (
            "urn:cen.eu:en16931:2017#compliant#urn:face.gob.es:CIUS-ES-FACE:1.0.0",
            especificacion,
        ),
    )

    assert informe["errores"] == []
    assert "sin_cius_face" in codigos(informe, "avisos")


def test_el_aviso_dice_que_el_dir3_no_se_consulta(tmp_path):
    informe = validar(tmp_path)

    mensajes = " ".join(a["mensaje"] for a in informe["avisos"])
    assert "no se consulta el directorio DIR3" in mensajes


def test_sin_para_face_no_se_aplican_las_reglas_de_face(tmp_path):
    informe = validar(
        tmp_path, ("<cbc:InvoiceTypeCode>380<", "<cbc:InvoiceTypeCode>389<"), para_face=False
    )

    assert informe["errores"] == []
