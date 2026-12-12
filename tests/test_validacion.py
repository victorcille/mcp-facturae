"""Cada test parte de una factura correcta, le estropea algo y mira qué se detecta."""

from decimal import Decimal
from pathlib import Path

import pytest

from mcp_facturae.lectura import leer_documento
from mcp_facturae.modelos import Impuesto
from mcp_facturae.validacion import validar_documento, validar_factura


@pytest.fixture
def documento(factura_simple):
    return leer_documento(factura_simple)


def mensajes(resultado, clave="errores"):
    return " | ".join(incidencia["mensaje"] for incidencia in resultado[clave])


@pytest.mark.parametrize("nombre", ["factura_simple", "factura_retencion"])
def test_los_ejemplos_son_validos(request, nombre):
    resultado = validar_factura(request.getfixturevalue(nombre))

    assert resultado == {
        "valida": True,
        "para_administracion": False,
        "errores": [],
        "avisos": [],
    }


def test_fichero_ilegible(tmp_path):
    fichero = tmp_path / "roto.xml"
    fichero.write_text("<roto")

    resultado = validar_factura(fichero)

    assert not resultado["valida"]
    assert resultado["errores"][0]["codigo"] == "lectura"


def test_nif_no_valido(documento):
    documento.emisor.nif = "B12345670"

    assert "NIF del emisor no es válido" in mensajes(validar_documento(documento))


def test_no_comprueba_nif_extranjero(documento):
    documento.receptor.nif = "FR12345678901"
    documento.receptor.tipo_residencia = "U"

    assert validar_documento(documento)["valida"]


def test_campos_obligatorios(documento):
    documento.receptor.nombre = None
    documento.facturas[0].numero = None
    documento.facturas[0].lineas[0].descripcion = None

    texto = mensajes(validar_documento(documento))

    assert "el nombre del receptor" in texto
    assert "el número de factura" in texto
    assert "la descripción en la línea 1" in texto


def test_fecha_no_valida(documento):
    documento.facturas[0].fecha_expedicion = "2026-02-30"

    assert "fecha de expedición no es válida" in mensajes(validar_documento(documento))


@pytest.mark.parametrize(
    "campo, esperado",
    [
        ("importe_bruto", "TotalGrossAmount"),
        ("base_imponible", "TotalGrossAmountBeforeTaxes"),
        ("impuestos_repercutidos", "TotalTaxOutputs"),
        ("impuestos_retenidos", "TotalTaxesWithheld"),
        ("total_factura", "InvoiceTotal"),
        ("pendiente_de_pago", "TotalOutstandingAmount"),
        ("total_a_pagar", "TotalExecutableAmount"),
    ],
)
def test_totales_que_no_cuadran(documento, campo, esperado):
    totales = documento.facturas[0].totales
    setattr(totales, campo, getattr(totales, campo) + 5)

    errores = validar_documento(documento)["errores"]

    # Un solo importe mal puesto debe dar un solo error, el suyo.
    assert len(errores) == 1
    assert errores[0]["mensaje"].startswith(f"{esperado}: figura")


def test_un_total_mal_arrastrado_se_senala_solo_en_su_origen(documento):
    totales = documento.facturas[0].totales
    totales.total_factura = totales.pendiente_de_pago = Decimal("372.00")
    totales.total_a_pagar = documento.lote.total_facturas = Decimal("372.00")

    errores = validar_documento(documento)["errores"]

    assert [e["mensaje"] for e in errores] == ["InvoiceTotal: figura 372.00 y debería ser 352.00"]


def test_tolera_un_centimo_de_redondeo(documento):
    documento.facturas[0].impuestos_repercutidos[0].cuota = Decimal("42.01")

    assert validar_documento(documento)["valida"]


def test_cuota_de_iva_mal_calculada(documento):
    documento.facturas[0].impuestos_repercutidos[0].cuota = Decimal("40.00")

    assert "Cuota de IVA repercutido al 21.00 %" in mensajes(validar_documento(documento))


def test_retencion_mal_calculada(factura_retencion):
    documento = leer_documento(factura_retencion)
    documento.facturas[0].impuestos_retenidos[0].cuota = Decimal("70.00")

    assert "Cuota de IRPF retenido" in mensajes(validar_documento(documento))


def test_linea_mal_calculada(documento):
    documento.facturas[0].lineas[0].cantidad = Decimal("3")

    assert "Línea 1, TotalCost" in mensajes(validar_documento(documento))


def test_base_de_cabecera_distinta_de_las_lineas(documento):
    documento.facturas[0].lineas[1].impuestos_repercutidos[0].porcentaje = Decimal("21")

    texto = mensajes(validar_documento(documento))

    assert "Base de IVA repercutido al 21" in texto
    assert "Base de IVA repercutido al 10" in texto


def test_recargo_de_equivalencia(documento):
    impuesto = documento.facturas[0].impuestos_repercutidos[0]
    impuesto.porcentaje_recargo = Decimal("5.2")
    impuesto.cuota_recargo = Decimal("1.00")  # serían 10.40

    assert "Recargo de equivalencia" in mensajes(validar_documento(documento))


def test_porcentaje_de_iva_inusual_es_solo_un_aviso(documento):
    documento.facturas[0].impuestos_repercutidos.append(
        Impuesto("01", Decimal("18"), Decimal("0"), Decimal("0"))
    )

    resultado = validar_documento(documento)

    assert resultado["valida"]
    assert "Porcentaje poco habitual" in mensajes(resultado, "avisos")


def test_totales_del_lote(documento):
    documento.lote.numero_facturas = 2
    documento.lote.total_facturas = Decimal("999.00")

    texto = mensajes(validar_documento(documento))

    assert "InvoicesCount dice 2" in texto
    assert "TotalInvoicesAmount" in texto


def test_la_factura_de_demostracion_tiene_sus_dos_errores():
    ruta = Path(__file__).parent.parent / "demo" / "factura_con_errores.xml"

    errores = validar_factura(ruta)["errores"]

    assert [e["codigo"] for e in errores] == ["nif_no_valido", "importe_no_cuadra"]
    assert "figura 48.00 y debería ser 84.00" in errores[1]["mensaje"]
