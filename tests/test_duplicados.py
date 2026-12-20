"""Un mismo fallo no debe salir dos veces: una por el XSD y otra por nuestras reglas."""

import re

import pytest

from mcp_facturae.validacion import validar_factura


def quita(etiqueta, ocurrencia=0):
    """Borra la `ocurrencia`-ésima aparición de <etiqueta>…</etiqueta> (0 = la primera)."""

    def cambiar(xml):
        trozos = list(re.finditer(rf"<{etiqueta}>.*?</{etiqueta}>", xml, flags=re.S))
        assert trozos, etiqueta
        t = trozos[ocurrencia]
        return xml[: t.start()] + xml[t.end() :]

    return cambiar


def cambia(viejo, nuevo):
    def cambiar(xml):
        assert viejo in xml, viejo
        return xml.replace(viejo, nuevo, 1)

    return cambiar


def validar(tmp_path, ejemplo, cambio):
    ruta = tmp_path / "f.xml"
    ruta.write_text(cambio(ejemplo.read_text(encoding="utf-8")), encoding="utf-8")
    return validar_factura(ruta)


@pytest.mark.parametrize(
    "cambio, codigo",
    [
        (quita("TaxIdentificationNumber"), "campo_obligatorio"),
        (quita("CorporateName"), "campo_obligatorio"),
        (quita("InvoiceNumber"), "campo_obligatorio"),
        (quita("IssueDate"), "campo_obligatorio"),
        (quita("InvoiceDocumentType"), "campo_obligatorio"),
        (quita("InvoiceClass"), "campo_obligatorio"),
        (quita("InvoiceCurrencyCode", 1), "campo_obligatorio"),  # la de la factura, no la del lote
        (quita("InvoiceTotal"), "campo_obligatorio"),
        (quita("ItemDescription"), "campo_obligatorio"),
        (quita("Quantity"), "campo_obligatorio"),
        (quita("UnitPriceWithoutTax"), "campo_obligatorio"),
        (quita("Items"), "campo_obligatorio"),
        (cambia("<IssueDate>2026-11-15<", "<IssueDate>2026-13-45<"), "fecha_no_valida"),
        (cambia("<SchemaVersion>3.2.2<", "<SchemaVersion>9.9<"), "version"),
        (cambia("<InvoiceTotal>352.00<", "<InvoiceTotal>abc<"), "esquema"),
    ],
)
def test_un_fallo_sale_una_sola_vez(tmp_path, factura_simple, cambio, codigo):
    resultado = validar(tmp_path, factura_simple, cambio)

    assert [e["codigo"] for e in resultado["errores"]] == [codigo]


def test_una_factura_sin_facturas_no_repite_el_xsd(tmp_path, factura_simple):
    def sin_facturas(xml):
        return re.sub(r"<Invoices>.*</Invoices>", "<Invoices/>", xml, flags=re.S)

    resultado = validar(tmp_path, factura_simple, sin_facturas)

    codigos = [e["codigo"] for e in resultado["errores"]]
    assert "esquema" not in codigos
    assert "campo_obligatorio" in codigos


def test_sigue_avisando_de_lo_que_solo_ve_el_xsd(tmp_path, factura_simple):
    # El tipo de documento no es de los que comprobamos nosotros: solo lo ve el XSD.
    resultado = validar(tmp_path, factura_simple, cambia(">FC<", ">ZZ<"))

    (error,) = resultado["errores"]
    assert error["codigo"] == "esquema"


def test_los_fallos_distintos_no_se_confunden(tmp_path, factura_simple):
    def dos_fallos(xml):
        return cambia(">FC<", ">ZZ<")(quita("TaxIdentificationNumber")(xml))

    resultado = validar(tmp_path, factura_simple, dos_fallos)

    assert sorted(e["codigo"] for e in resultado["errores"]) == ["campo_obligatorio", "esquema"]


def test_para_la_administracion_el_error_conserva_quien_lo_rechaza(
    tmp_path, factura_administracion
):
    resultado = validar(tmp_path, factura_administracion, quita("InvoiceTotal"))

    (error,) = resultado["errores"]
    assert error["codigo"] == "campo_obligatorio"
    assert (error["regla"], error["rechaza"]) == ("1", "FACe")


def test_el_tipo_de_persona_invalido_sale_una_vez(tmp_path, factura_administracion):
    resultado = validar(
        tmp_path, factura_administracion, cambia("<PersonTypeCode>J<", "<PersonTypeCode>X<")
    )

    (error,) = resultado["errores"]
    assert (error["codigo"], error["regla"]) == ("campo_obligatorio", "5a")
