import shutil

import pytest

from mcp_facturae.lectura import leer_documento
from mcp_facturae.vista import guardar_html, render


def test_muestra_los_datos_de_la_factura(factura_retencion):
    html = render(leer_documento(factura_retencion))

    for esperado in [
        "Factura 007",
        "31/10/2026",
        "Cliente Imaginario SA",
        "Consultoría",
        "IVA 21&nbsp;% sobre 1.000,00&nbsp;€",
        "-150,00&nbsp;€",
        "1.060,00&nbsp;€",
        "Transferencia",
        "ES9121000418450200051332",
        "Texto legal de ejemplo",
    ]:
        assert esperado in html


def test_escapa_el_texto_de_la_factura(factura_simple):
    documento = leer_documento(factura_simple)
    documento.facturas[0].lineas[0].descripcion = '<script>alert("x")</script>'
    documento.emisor.nombre = "<img src=x>"

    html = render(documento)

    assert "<script>" not in html and "<img" not in html
    assert "&lt;script&gt;" in html


def test_guarda_junto_al_original_y_puede_repetirse(tmp_path, factura_simple):
    ruta = tmp_path / "f.xml"
    shutil.copy(factura_simple, ruta)
    documento = leer_documento(ruta)

    assert guardar_html(ruta, documento) == tmp_path / "f.html"
    guardar_html(ruta, documento)  # sobrescribe su propia página


def test_no_pisa_un_html_ajeno(tmp_path, factura_simple):
    (tmp_path / "f.html").write_text("mi página")

    with pytest.raises(FileExistsError):
        guardar_html(tmp_path / "f.xml", leer_documento(factura_simple))

    assert (tmp_path / "f.html").read_text() == "mi página"
