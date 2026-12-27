"""Validación de UBL contra los XSD de OASIS que van dentro del paquete."""

from pathlib import Path

import pytest

from mcp_facturae import esquema

UBL = Path(__file__).parent / "ejemplos_ubl"


@pytest.mark.parametrize("fichero", ["factura_simple.xml", "nota_credito.xml"])
def test_los_ejemplos_cumplen_el_esquema(fichero):
    assert esquema.incumplimientos((UBL / fichero).read_bytes()) == []


def _factura(*cambios: tuple[str, str]) -> bytes:
    texto = (UBL / "factura_simple.xml").read_text(encoding="utf-8")
    for antes, despues in cambios:
        assert antes in texto
        texto = texto.replace(antes, despues, 1)
    return texto.encode()


def test_una_fecha_mal_escrita_se_explica_con_su_campo():
    fallos = esquema.incumplimientos(_factura(("2026-11-15", "15/11/2026")))

    assert [f.mensaje for f in fallos] == ["cbc:IssueDate: formato no válido: '15/11/2026'"]
    assert fallos[0].claves == ("cbc:IssueDate",)


def test_un_porcentaje_con_letras_se_senala_en_su_subtotal():
    fallos = esquema.incumplimientos(
        _factura(("<cbc:Percent>10</cbc:Percent>", "<cbc:Percent>diez</cbc:Percent>"))
    )

    assert len(fallos) == 1
    assert "cac:TaxSubtotal[2]/cac:TaxCategory/cbc:Percent" in fallos[0].mensaje


def test_un_elemento_obligatorio_que_falta_se_dice_en_espanol():
    fallos = esquema.incumplimientos(_factura(("<cbc:ID>F2026-001</cbc:ID>", "")))

    assert len(fallos) == 1
    assert fallos[0].mensaje.startswith("Invoice: ")
    assert "ID" in fallos[0].mensaje


def test_una_nota_de_credito_usa_su_propio_esquema():
    texto = (UBL / "nota_credito.xml").read_text(encoding="utf-8")
    texto = texto.replace("<cbc:IssueDate>2026-11-20</cbc:IssueDate>", "<cbc:Roto>1</cbc:Roto>")
    fallos = esquema.incumplimientos(texto.encode())

    assert fallos  # un elemento inexistente no lo admite el esquema de CreditNote
