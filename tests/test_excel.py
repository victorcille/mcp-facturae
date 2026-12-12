from decimal import Decimal

from openpyxl import load_workbook

from mcp_facturae.excel import guardar_excel
from mcp_facturae.resumen import resumen_iva

TITULAR = "12345678Z"


def test_crea_las_hojas_y_las_cifras_cuadran(tmp_path, factura_simple, factura_retencion):
    resumen = resumen_iva([str(factura_simple), str(factura_retencion)], TITULAR)

    fichero = guardar_excel(resumen, tmp_path / "r.xlsx")

    libro = load_workbook(fichero)
    assert libro.sheetnames == ["Resumen", "Proveedores", "Facturas", "Avisos"]
    valores = {fila[0]: fila[1] for fila in libro["Resumen"].iter_rows(values_only=True)}
    assert valores["Diferencia"] == 158
    # La columna de cuotas del detalle suma lo devengado y lo deducible.
    cuotas = [c.value for c in libro["Facturas"]["H"][1:]]
    assert sum(cuotas) == Decimal("262")


def test_el_tipo_de_iva_es_un_numero(tmp_path, factura_simple):
    resumen = resumen_iva([str(factura_simple)], TITULAR)

    libro = load_workbook(guardar_excel(resumen, tmp_path / "r.xlsx"))

    tipos = [c.value for c in libro["Resumen"]["A"] if c.value in (21, 10, "21", "10")]
    assert tipos == [21, 10]


def test_no_incluye_rutas_del_equipo(tmp_path, factura_simple, factura_administracion):
    resumen = resumen_iva([str(factura_simple), str(factura_administracion)], TITULAR)

    libro = load_workbook(guardar_excel(resumen, tmp_path / "r.xlsx"))

    assert libro["Facturas"]["K2"].value == "factura_simple.xml"
    avisos = [c.value for fila in libro["Avisos"] for c in fila]
    assert "Sin avisos." in avisos
    assert "factura_administracion.xml" in avisos


def test_un_nombre_no_se_convierte_en_formula(tmp_path, factura_simple):
    resumen = resumen_iva([str(factura_simple)], TITULAR)
    peligroso = '=HYPERLINK("http://example.com","pincha")'
    resumen["deducible"]["por_proveedor"][0]["nombre"] = peligroso

    libro = load_workbook(guardar_excel(resumen, tmp_path / "r.xlsx"))

    celda = libro["Proveedores"]["B2"]
    assert celda.value == peligroso
    assert celda.data_type == "s"


def test_no_sobrescribe(tmp_path, factura_simple):
    (tmp_path / "r.xlsx").write_text("mis notas")
    resumen = resumen_iva([str(factura_simple)], TITULAR)

    fichero = guardar_excel(resumen, tmp_path / "r.xlsx")

    assert fichero.name == "r (2).xlsx"
    assert (tmp_path / "r.xlsx").read_text() == "mis notas"
