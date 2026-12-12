"""El titular de los tests es 12345678Z: emite factura_retencion y recibe factura_simple."""

import pytest

from mcp_facturae.resumen import resumen_iva

TITULAR = "12345678Z"


def copia(origen, destino, *cambios):
    """Copia una factura de ejemplo sustituyendo textos."""
    xml = origen.read_text(encoding="utf-8")
    for viejo, nuevo in cambios:
        assert viejo in xml
        xml = xml.replace(viejo, nuevo)
    destino.write_text(xml, encoding="utf-8")
    return str(destino)


def test_separa_devengado_y_deducible(factura_simple, factura_retencion):
    resumen = resumen_iva([str(factura_simple), str(factura_retencion)], TITULAR)

    assert resumen["facturas_incluidas"] == 2
    assert resumen["trimestres"] == ["2026-T4"]
    assert resumen["devengado"]["cuota_total"] == "210.00"
    assert resumen["deducible"]["por_tipo"] == [
        {"porcentaje": "21", "base": "200.00", "cuota": "42.00", "recargo": "0.00"},
        {"porcentaje": "10", "base": "100.00", "cuota": "10.00", "recargo": "0.00"},
    ]
    assert resumen["diferencia"] == "158.00"
    assert resumen["excluidas"] == resumen["avisos"] == []


def test_desglosa_por_proveedor(tmp_path, factura_simple):
    segunda = copia(factura_simple, tmp_path / "b.xml", (">001<", ">002<"))

    resumen = resumen_iva([str(factura_simple), segunda], TITULAR)

    (proveedor,) = resumen["deducible"]["por_proveedor"]  # solo hay uno
    assert proveedor["nif"] == "B12345674"
    assert proveedor["facturas"] == 2
    assert proveedor["cuota_total"] == "104.00"
    assert resumen["diferencia"] == "-104.00"


def test_admite_una_carpeta(tmp_path, factura_simple):
    copia(factura_simple, tmp_path / "a.XSIG")
    (tmp_path / "notas.txt").write_text("esto se ignora")
    (tmp_path / "rota.xml").write_text("<roto")

    resumen = resumen_iva([str(tmp_path)], TITULAR)

    assert resumen["facturas_incluidas"] == 1
    (excluida,) = resumen["excluidas"]
    assert excluida["fichero"].endswith("rota.xml")


def test_no_cuenta_dos_veces_la_misma_factura(factura_simple):
    resumen = resumen_iva([str(factura_simple)] * 2, TITULAR)

    assert resumen["facturas_incluidas"] == 1
    assert resumen["excluidas"][0]["motivo"] == "Factura repetida"


@pytest.mark.parametrize(
    "cambio, motivo",
    [
        (("12345678Z", "A58818501"), "El NIF indicado"),
        (("Code>EUR</InvoiceCurrencyCode>", "Code>USD</InvoiceCurrencyCode>"), "Moneda"),
    ],
)
def test_excluye_lo_que_no_puede_sumar(tmp_path, factura_simple, cambio, motivo):
    ruta = copia(factura_simple, tmp_path / "a.xml", cambio)

    resumen = resumen_iva([ruta], TITULAR)

    assert resumen["facturas_incluidas"] == 0
    assert resumen["excluidas"][0]["motivo"].startswith(motivo)


@pytest.mark.parametrize(
    "cambio, aviso",
    [
        (("<InvoiceClass>OO<", "<InvoiceClass>OR<"), "rectificativa"),
        (("<InvoiceTotal>352.00<", "<InvoiceTotal>999.00<"), "error(es) de validación"),
        (("<ResidenceTypeCode>R<", "<ResidenceTypeCode>U<"), "no residente"),
    ],
)
def test_avisa_de_lo_que_hay_que_revisar(tmp_path, factura_simple, cambio, aviso):
    ruta = copia(factura_simple, tmp_path / "a.xml", cambio)

    resumen = resumen_iva([ruta], TITULAR)

    assert any(aviso in texto for texto in resumen["avisos"])


def test_avisa_si_mezcla_trimestres(tmp_path, factura_simple, factura_retencion):
    otra = copia(factura_simple, tmp_path / "a.xml", ("2026-11-15", "2026-03-15"))

    resumen = resumen_iva([otra, str(factura_retencion)], TITULAR)

    assert resumen["trimestres"] == ["2026-T1", "2026-T4"]
    assert "varios trimestres" in resumen["avisos"][-1]


def test_rechaza_un_nif_no_valido(factura_simple):
    with pytest.raises(ValueError, match="NIF no es v"):
        resumen_iva([str(factura_simple)], "12345678A")


def test_filtra_por_trimestre(tmp_path, factura_simple, factura_retencion):
    marzo = copia(
        factura_simple, tmp_path / "a.xml", ("2026-11-15", "2026-03-15"), (">001<", ">002<")
    )

    resumen = resumen_iva([marzo, str(factura_retencion)], TITULAR, "2026-t4")

    assert resumen["periodo"] == "2026-T4"
    assert resumen["facturas_incluidas"] == 1
    assert resumen["diferencia"] == "210.00"
    assert resumen["excluidas"][0]["motivo"] == "Es de otro trimestre (2026-T1)"
    assert resumen["avisos"] == []


@pytest.mark.parametrize("trimestre", ["2026", "2026-T5", "T4"])
def test_rechaza_un_trimestre_mal_escrito(factura_simple, trimestre):
    with pytest.raises(ValueError, match="trimestre"):
        resumen_iva([str(factura_simple)], TITULAR, trimestre)


def rectificativa(origen, destino, metodo, fecha="2026-11-15", original="001"):
    """Copia de la factura de ejemplo convertida en rectificativa de la `original`."""
    corrective = (
        f"<Corrective><InvoiceNumber>{original}</InvoiceNumber>"
        f"<CorrectionMethod>{metodo}</CorrectionMethod></Corrective>"
    )
    return copia(
        origen,
        destino,
        (">001<", ">R001<"),
        ("<InvoiceClass>OO</InvoiceClass>", f"<InvoiceClass>OR</InvoiceClass>{corrective}"),
        ("2026-11-15", fecha),
    )


def test_una_rectificativa_integra_sustituye_a_la_original(tmp_path, factura_simple):
    nueva = rectificativa(factura_simple, tmp_path / "r.xml", "01")

    resumen = resumen_iva([str(factura_simple), nueva], TITULAR)

    assert resumen["deducible"]["cuota_total"] == "52.00"  # una sola vez, no dos
    assert resumen["deducible"]["por_proveedor"][0]["facturas"] == 2
    assert [f["cuota"] for f in resumen["facturas"]] == ["52.00", "52.00", "-52.00"]
    assert any("sustituye a" in a for a in resumen["avisos"])


def test_la_original_de_otro_trimestre_se_resta_en_el_de_la_rectificativa(tmp_path, factura_simple):
    nueva = rectificativa(factura_simple, tmp_path / "r.xml", "01", fecha="2027-01-20")
    rutas = [str(factura_simple), nueva]

    assert resumen_iva(rutas, TITULAR, "2026-T4")["deducible"]["cuota_total"] == "52.00"
    enero = resumen_iva(rutas, TITULAR, "2027-T1")
    assert enero["deducible"]["cuota_total"] == "0.00"  # mismos importes: no hay diferencia
    assert enero["facturas_incluidas"] == 1


def test_una_rectificativa_por_diferencias_se_suma_tal_cual(tmp_path, factura_simple):
    nueva = rectificativa(factura_simple, tmp_path / "r.xml", "02")

    resumen = resumen_iva([str(factura_simple), nueva], TITULAR)

    assert resumen["deducible"]["cuota_total"] == "104.00"
    assert resumen["avisos"] == []


def test_avisa_si_falta_la_original(tmp_path, factura_simple):
    nueva = rectificativa(factura_simple, tmp_path / "r.xml", "01", original="999")

    resumen = resumen_iva([str(factura_simple), nueva], TITULAR)

    assert resumen["deducible"]["cuota_total"] == "104.00"
    assert any("(999) no está" in a for a in resumen["avisos"])
