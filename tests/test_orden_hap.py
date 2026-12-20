"""Reglas de la Orden HAP/1650/2015, partiendo de una factura correcta a un ayuntamiento."""

from decimal import Decimal

import pytest

from mcp_facturae.lectura import leer_documento, parsear
from mcp_facturae.validacion import validar_documento, validar_factura


@pytest.fixture
def documento(factura_administracion):
    documento = leer_documento(factura_administracion)
    documento.firmado = True  # para que el aviso de firma no estorbe en el resto de tests
    return documento


def encontrados(resultado, codigo):
    return [e for e in resultado["errores"] if e["codigo"] == codigo]


def test_la_factura_de_ejemplo_es_valida_pero_no_esta_firmada(factura_administracion):
    resultado = validar_factura(factura_administracion)

    assert resultado["valida"]
    assert resultado["para_administracion"]
    assert resultado["errores"] == []
    assert [a["codigo"] for a in resultado["avisos"]] == ["sin_firma"]


def test_lee_los_codigos_dir3(documento):
    assert [(c.rol, c.codigo) for c in documento.receptor.centros] == [
        ("01", "L01999991"),
        ("02", "L01999992"),
        ("03", "L01999993"),
    ]


def test_lee_los_datos_de_una_rectificativa(factura_administracion):
    xml = factura_administracion.read_bytes().replace(
        b"<InvoiceClass>OO</InvoiceClass>",
        b"<InvoiceClass>OR</InvoiceClass><Corrective><InvoiceNumber>000</InvoiceNumber>"
        b"<CorrectionMethod>01</CorrectionMethod></Corrective>",
    )

    factura = parsear(xml).facturas[0]

    assert (factura.numero_rectificada, factura.metodo_correccion) == ("000", "01")


@pytest.mark.parametrize(
    "nif, centros, esperado",
    [
        ("P0000000J", False, True),
        ("ESQ0000000J", False, True),
        ("S0000000J", False, True),
        ("B12345674", False, False),
        ("B12345674", True, True),
    ],
)
def test_detecta_si_el_receptor_es_una_administracion(documento, nif, centros, esperado):
    documento.receptor.nif = nif
    if not centros:
        documento.receptor.centros = []

    assert validar_documento(documento)["para_administracion"] is esperado


def test_se_puede_forzar_o_descartar(factura_simple, factura_administracion):
    assert encontrados(validar_factura(factura_simple, para_face=True), "falta_dir3")

    documento = leer_documento(factura_administracion)
    documento.receptor.centros = []

    assert validar_documento(documento, para_face=False)["valida"]


@pytest.mark.parametrize(
    "indice, nombre",
    [
        (0, "oficina contable"),
        (1, "órgano gestor"),
        (2, "unidad tramitadora"),
    ],
)
def test_falta_un_codigo_dir3(documento, indice, nombre):
    del documento.receptor.centros[indice]

    [error] = validar_documento(documento)["errores"]

    assert nombre in error["mensaje"]
    assert (error["regla"], error["rechaza"]) == ("8a", "FACe")


def test_un_dir3_con_formato_raro_es_solo_un_aviso(documento):
    documento.receptor.centros[0].codigo = "123"

    resultado = validar_documento(documento)

    assert resultado["valida"]
    assert [a["codigo"] for a in resultado["avisos"]] == ["dir3_formato"]


@pytest.mark.parametrize(
    "metodo, rectificada, regla",
    [
        (None, "000", "4a"),
        ("09", "000", "4a"),
        ("01", None, "4b"),
        ("02", None, "4b"),
        ("03", None, None),
        ("01", "000", None),
    ],
)
def test_rectificativas(documento, metodo, rectificada, regla):
    factura = documento.facturas[0]
    factura.clase = "OR"
    factura.metodo_correccion = metodo
    factura.numero_rectificada = rectificada

    errores = validar_documento(documento)["errores"]

    assert [e["regla"] for e in errores] == ([regla] if regla else [])


def test_persona_fisica_sin_apellido(documento):
    documento.emisor.tipo_persona = "F"
    documento.emisor.nombre_pila = "Persona"

    [error] = validar_documento(documento)["errores"]

    assert error["regla"] == "5d"


def test_falta_el_tipo_de_persona(documento):
    documento.emisor.tipo_persona = None

    [error] = validar_documento(documento)["errores"]

    assert error["regla"] == "5a"


def test_fecha_de_expedicion_futura(documento):
    documento.facturas[0].fecha_expedicion = "2999-01-01"

    [error] = validar_documento(documento)["errores"]

    assert error["regla"] == "7a"


def test_retencion_negativa(documento):
    documento.facturas[0].totales.impuestos_retenidos = Decimal("-1.00")

    [error] = encontrados(validar_documento(documento), "retencion_negativa")

    assert error["rechaza"] == "registro contable"


@pytest.mark.parametrize("campo, regla", [("linea", "6a"), ("total", "6b")])
def test_mas_de_dos_decimales(documento, campo, regla):
    if campo == "linea":
        documento.facturas[0].lineas[0].importe_bruto = Decimal("200.001")
    else:
        documento.facturas[0].totales.total_factura = Decimal("352.001")

    [error] = validar_documento(documento)["errores"]

    assert (error["codigo"], error["regla"]) == ("decimales", regla)


def test_los_ceros_a_la_derecha_no_cuentan_como_decimales(documento):
    documento.facturas[0].lineas[0].importe_bruto = Decimal("200.000000")

    assert validar_documento(documento)["valida"]


def test_un_centimo_de_diferencia_se_rechaza_solo_para_la_administracion(documento):
    documento.facturas[0].totales.total_factura = Decimal("352.01")

    [error] = validar_documento(documento)["errores"]

    assert (error["codigo"], error["regla"]) == ("redondeo", "6f")
    assert validar_documento(documento, para_face=False)["valida"]


def test_el_coste_de_una_linea_se_redondea_al_centimo(documento):
    linea = documento.facturas[0].lineas[0]
    linea.cantidad = Decimal("3")
    linea.precio_unitario = Decimal("66.668333")  # 200.004999, que redondea a 200.00

    assert validar_documento(documento)["valida"]


def test_un_importe_mal_da_un_solo_error_con_su_regla(documento):
    documento.facturas[0].totales.total_factura += 5

    [error] = validar_documento(documento)["errores"]

    assert (error["codigo"], error["regla"], error["rechaza"]) == (
        "importe_no_cuadra",
        "6f",
        "registro contable",
    )


def test_sin_reglas_de_la_administracion_no_se_indica_quien_rechaza(factura_simple):
    documento = leer_documento(factura_simple)
    documento.emisor.nif = "B12345670"

    [error] = validar_documento(documento)["errores"]

    assert "regla" not in error and "rechaza" not in error


def test_avisa_si_se_pide_revisar_para_face_y_el_receptor_no_lo_parece(factura_simple):
    avisos = validar_factura(factura_simple, para_face=True)["avisos"]

    assert [a["codigo"] for a in avisos] == ["receptor_no_parece_administracion", "sin_firma"]


def test_no_avisa_si_el_nif_es_publico_aunque_falten_los_dir3(documento):
    documento.receptor.centros = []

    assert validar_documento(documento, para_face=True)["avisos"] == []


def test_detecta_la_firma(factura_administracion):
    xml = factura_administracion.read_bytes()
    firmado = xml.replace(
        b"</fe:Facturae>",
        b'<ds:Signature xmlns:ds="http://www.w3.org/2000/09/xmldsig#"/></fe:Facturae>',
    )

    assert not parsear(xml).firmado
    assert validar_documento(parsear(firmado))["avisos"] == []


def test_sin_administracion_no_se_avisa_de_la_firma(factura_simple):
    assert validar_factura(factura_simple)["avisos"] == []


def test_el_aviso_de_firma_dice_que_tipos_acepta_face(factura_administracion):
    [aviso] = validar_factura(factura_administracion)["avisos"]

    assert aviso["codigo"] == "sin_firma"
    assert "XAdES" in aviso["mensaje"] and "AutoFirma" in aviso["mensaje"]


def test_detecta_el_cesionario(factura_administracion):
    xml = factura_administracion.read_bytes()
    con_cesion = xml.replace(b"</Batch>", b"</Batch><FactoringAssignmentData/>")

    assert not parsear(xml).con_cesion
    assert parsear(con_cesion).con_cesion


@pytest.mark.parametrize("version, avisa", [("3.2", True), ("3.2.1", True), ("3.2.2", False)])
def test_el_cesionario_solo_se_admite_en_la_322(documento, version, avisa):
    documento.version = version
    documento.con_cesion = True

    codigos = [a["codigo"] for a in validar_documento(documento, para_face=True)["avisos"]]

    assert ("cesion_requiere_322" in codigos) is avisa


def test_sin_cesionario_o_sin_administracion_no_se_avisa(documento, factura_simple):
    documento.version = "3.2.1"
    assert validar_documento(documento, para_face=True)["avisos"] == []

    simple = leer_documento(factura_simple)
    simple.con_cesion, simple.version = True, "3.2.1"
    assert "cesion_requiere_322" not in [a["codigo"] for a in validar_documento(simple)["avisos"]]
