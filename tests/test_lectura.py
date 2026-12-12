import json
from decimal import Decimal

import pytest

from mcp_facturae.lectura import ErrorLectura, leer_documento, leer_factura, parsear


def test_lee_cabecera_y_partes(factura_simple):
    documento = leer_documento(factura_simple)

    assert documento.version == "3.2.2"
    assert documento.lote.numero_facturas == 1
    assert documento.emisor.nif == "B12345674"
    assert documento.emisor.nombre == "Suministros Ficticios SL"
    assert documento.receptor.nombre == "Persona De Ejemplo"
    assert documento.receptor.poblacion == "Sevilla"


def test_lee_lineas_impuestos_y_totales(factura_simple):
    factura = leer_documento(factura_simple).facturas[0]

    assert [linea.descripcion for linea in factura.lineas] == ["Monitor", "Transporte de viajeros"]
    assert [i.porcentaje for i in factura.impuestos_repercutidos] == [Decimal("21"), Decimal("10")]
    assert factura.totales.total_factura == Decimal("352.00")
    assert factura.totales.anticipos == Decimal("0")


def test_lee_retenciones(factura_retencion):
    factura = leer_documento(factura_retencion).facturas[0]

    assert factura.impuestos_retenidos[0].tipo_impuesto == "04"
    assert factura.impuestos_retenidos[0].cuota == Decimal("150.00")
    assert factura.lineas[0].impuestos_retenidos[0].porcentaje == Decimal("15")


def test_leer_factura_devuelve_json(factura_simple):
    datos = leer_factura(factura_simple)

    json.dumps(datos)  # falla si queda algún Decimal sin convertir
    assert datos["facturas"][0]["totales"]["total_factura"] == "352.00"


def test_fichero_inexistente(tmp_path):
    with pytest.raises(ErrorLectura, match="No se puede abrir"):
        leer_factura(tmp_path / "no_existe.xml")


@pytest.mark.parametrize(
    "contenido, mensaje",
    [
        (b"esto no es xml", "XML no v"),
        (b"<Pedido/>", "No es un Facturae"),
        (b'<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>', "XML no v"),
    ],
)
def test_rechaza_ficheros_que_no_son_facturae(contenido, mensaje):
    with pytest.raises(ErrorLectura, match=mensaje):
        parsear(contenido)


@pytest.mark.parametrize("valor", [b"mucho", b"NaN", b"Infinity"])
def test_rechaza_importes_no_numericos(factura_simple, valor):
    xml = factura_simple.read_bytes().replace(
        b"<InvoiceTotal>352.00<", b"<InvoiceTotal>" + valor + b"<"
    )

    with pytest.raises(ErrorLectura, match="InvoiceTotal"):
        parsear(xml)


def test_lee_pago_y_textos_legales(factura_retencion):
    factura = leer_documento(factura_retencion).facturas[0]

    assert factura.pagos[0].iban == "ES9121000418450200051332"
    assert factura.pagos[0].importe == Decimal("1060.00")
    assert factura.textos_legales == ["Texto legal de ejemplo para los tests."]
