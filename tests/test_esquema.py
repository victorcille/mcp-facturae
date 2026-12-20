"""Cumplimiento del XSD oficial: se estropea el XML de una factura correcta."""

import socket
from pathlib import Path

import pytest

from mcp_facturae import esquema
from mcp_facturae.validacion import validar_factura

FIRMA = b"""<ds:Signature xmlns:ds="http://www.w3.org/2000/09/xmldsig#">
<ds:SignedInfo>
<ds:CanonicalizationMethod Algorithm="http://www.w3.org/TR/2001/REC-xml-c14n-20010315"/>
<ds:SignatureMethod Algorithm="http://www.w3.org/2000/09/xmldsig#rsa-sha1"/>
<ds:Reference URI=""><ds:DigestMethod Algorithm="http://www.w3.org/2000/09/xmldsig#sha1"/>
<ds:DigestValue>AAAA</ds:DigestValue></ds:Reference>
</ds:SignedInfo>
<ds:SignatureValue>AAAA</ds:SignatureValue>
<ds:Object><x:QualifyingProperties xmlns:x="http://uri.etsi.org/01903/v1.3.2#" Target="#a"/>
</ds:Object>
</ds:Signature></fe:Facturae>"""


@pytest.fixture
def xml(factura_simple):
    return factura_simple.read_bytes()


def estropear(xml, viejo, nuevo):
    assert viejo in xml
    return xml.replace(viejo, nuevo, 1)


@pytest.mark.parametrize("ruta", sorted(Path(__file__).parent.glob("ejemplos/*.xml")))
def test_los_ejemplos_cumplen_el_esquema(ruta):
    assert esquema.comprobar(ruta.read_bytes()) == []


def test_la_version_3_2_tambien_tiene_esquema(factura_retencion):
    xml = factura_retencion.read_bytes()
    xml = xml.replace(b"2014/v3.2.1", b"2009/v3.2").replace(b">3.2.1<", b">3.2<")

    assert esquema.comprobar(xml) == []


def test_carga_los_esquemas_sin_conexion(monkeypatch, xml):
    def sin_red(*args, **kwargs):
        raise AssertionError("se ha intentado usar la red")

    monkeypatch.setattr(socket, "socket", sin_red)
    monkeypatch.setattr(socket, "create_connection", sin_red)
    esquema._esquema.cache_clear()

    assert esquema.comprobar(xml) == []


def test_una_factura_firmada_no_da_errores(xml):
    assert esquema.comprobar(estropear(xml, b"</fe:Facturae>", FIRMA)) == []


@pytest.mark.parametrize(
    "viejo, nuevo, esperado",
    [
        (
            b"<PersonTypeCode>J<",
            b"<PersonTypeCode>X<",
            "Parties/SellerParty/TaxIdentification/PersonTypeCode: "
            "valor no permitido: 'X' (admite F, J)",
        ),
        (
            b"<InvoiceNumber>001<",
            b"<InvoiceNumber>123456789012345678901<",
            "máximo 20 caracteres",
        ),
        (b"<Quantity>5.0<", b"<Quantity>cinco<", "InvoiceLine[2]/Quantity: formato no válido"),
        (b"<Modality>I</Modality>", b"", "antes se esperaba Modality"),
        (b"<InvoiceClass>OO</InvoiceClass>", b"", "está incompleto, falta InvoiceClass"),
        (
            b"<InvoiceClass>OO</InvoiceClass>",
            b"<InvoiceClass>OO</InvoiceClass><Otra/>",
            "sobra el elemento Otra",
        ),
    ],
)
def test_explica_cada_incumplimiento(xml, viejo, nuevo, esperado):
    [mensaje] = esquema.comprobar(estropear(xml, viejo, nuevo))

    assert esperado in mensaje


def test_no_lista_mas_de_veinte(xml):
    xml = estropear(xml, b"</Items>", b"<InvoiceLine/>" * 30 + b"</Items>")

    mensajes = esquema.comprobar(xml)

    assert len(mensajes) == 21
    assert mensajes[-1] == "Y 10 incumplimientos más"


@pytest.mark.parametrize("contenido", [b"<roto", b"<Otra/>"])
def test_lo_que_no_es_facturae_no_se_comprueba(contenido):
    assert esquema.comprobar(contenido) == []


def test_validar_factura_incluye_el_esquema(tmp_path, factura_administracion):
    fichero = tmp_path / "factura.xml"
    xml = factura_administracion.read_bytes()
    fichero.write_bytes(estropear(xml, b">EUR</TaxCurrencyCode>", b">XXQ</TaxCurrencyCode>"))

    resultado = validar_factura(fichero)

    assert not resultado["valida"]
    [error] = resultado["errores"]
    assert (error["codigo"], error["regla"], error["rechaza"]) == ("esquema", "1", "FACe")


def test_un_importe_ilegible_se_localiza(tmp_path, xml):
    fichero = tmp_path / "factura.xml"
    fichero.write_bytes(estropear(xml, b"<InvoiceTotal>352.00<", b"<InvoiceTotal>mucho<"))

    errores = validar_factura(fichero)["errores"]

    # La lectura no lo repite: el XSD ya dice dónde está.
    assert [e["codigo"] for e in errores] == ["esquema"]
    assert "InvoiceTotals/InvoiceTotal" in errores[0]["mensaje"]
