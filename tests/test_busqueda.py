"""El titular es 12345678Z: recibe factura_simple (352 €, 15-11-2026) y emite
factura_retencion (1060 €, 31-10-2026)."""

import pytest

from mcp_facturae.busqueda import buscar_facturas

TITULAR = "12345678Z"


@pytest.fixture
def carpeta(tmp_path, factura_simple, factura_retencion):
    (tmp_path / "recibida.xml").write_bytes(factura_simple.read_bytes())
    (tmp_path / "emitida.xml").write_bytes(factura_retencion.read_bytes())
    return str(tmp_path)


def numeros(resultado):
    return [f["factura"] for f in resultado["facturas"]]


def test_lista_todo_ordenado_por_fecha_y_con_lo_esencial(carpeta):
    resultado = buscar_facturas([carpeta], nif=TITULAR)

    assert numeros(resultado) == ["007", "F2026001"]  # 31-10 antes que 15-11
    assert resultado["encontradas"] == resultado["devueltas"] == 2
    assert resultado["truncado"] is False
    assert resultado["ficheros_revisados"] == 2
    emitida, recibida = resultado["facturas"]
    assert (emitida["sentido"], recibida["sentido"]) == ("emitida", "recibida")
    assert recibida["fichero"] == "recibida.xml"
    assert recibida["emisor"] == {"nif": "B12345674", "nombre": "Suministros Ficticios SL"}
    assert (recibida["base"], recibida["iva"], recibida["total"]) == ("300.00", "52.00", "352.00")
    assert recibida["ruta"].endswith("recibida.xml")


def test_con_nif_descarta_las_facturas_ajenas(tmp_path, carpeta, factura_administracion):
    (tmp_path / "ajena.xml").write_bytes(factura_administracion.read_bytes())

    resultado = buscar_facturas([carpeta], nif=TITULAR)

    assert numeros(resultado) == ["007", "F2026001"]
    (excluida,) = resultado["excluidas"]
    assert excluida["fichero"].endswith("ajena.xml")
    assert "ni el del receptor" in excluida["motivo"]
    # Sin NIF no hay a quién descartar: aparecen todas.
    assert len(buscar_facturas([carpeta])["facturas"]) == 3


def test_sin_nif_no_hay_sentido(carpeta):
    resultado = buscar_facturas([carpeta])

    assert [f["sentido"] for f in resultado["facturas"]] == [None, None]


@pytest.mark.parametrize(
    "texto, esperadas",
    [
        ("suministros", ["F2026001"]),  # sin importar mayúsculas
        ("B12345674", ["F2026001"]),  # por NIF
        ("imaginario", ["007"]),
        ("inventado", []),
    ],
)
def test_filtra_por_contraparte(carpeta, texto, esperadas):
    assert numeros(buscar_facturas([carpeta], nif=TITULAR, contraparte=texto)) == esperadas


def test_con_nif_la_contraparte_es_solo_la_otra_parte(carpeta):
    # "Profesional" es el nombre del propio titular (emisor de la 007): no cuenta.
    assert numeros(buscar_facturas([carpeta], nif=TITULAR, contraparte="profesional")) == []
    # Sin NIF no sabemos cuál es la otra parte, así que se mira en las dos.
    assert numeros(buscar_facturas([carpeta], contraparte="profesional")) == ["007"]


def test_ignora_tildes(carpeta):
    # El nombre es "Cliente Imaginario SA": con tilde o sin ella, lo encuentra.
    assert numeros(buscar_facturas([carpeta], contraparte="Imaginário")) == ["007"]


@pytest.mark.parametrize(
    "filtros, esperadas",
    [
        ({"desde": "2026-11-01"}, ["F2026001"]),
        ({"hasta": "2026-10-31"}, ["007"]),  # los extremos cuentan
        ({"desde": "2026-10-31", "hasta": "2026-11-15"}, ["007", "F2026001"]),
        ({"importe_minimo": 500}, ["007"]),
        ({"importe_maximo": "352.00"}, ["F2026001"]),
        ({"importe_minimo": 352, "importe_maximo": 352}, ["F2026001"]),
        ({"numero": "f2026"}, ["F2026001"]),
        ({"numero": "007", "importe_maximo": 100}, []),  # todos los filtros a la vez
    ],
)
def test_filtros_de_fecha_importe_y_numero(carpeta, filtros, esperadas):
    assert numeros(buscar_facturas([carpeta], nif=TITULAR, **filtros)) == esperadas


def test_limita_y_avisa_de_que_hay_mas(carpeta):
    resultado = buscar_facturas([carpeta], limite=1)

    assert numeros(resultado) == ["007"]
    assert (resultado["encontradas"], resultado["devueltas"]) == (2, 1)
    assert resultado["truncado"] is True


def test_los_ficheros_ilegibles_se_cuentan_como_excluidos(tmp_path, carpeta):
    (tmp_path / "rota.xml").write_text("<roto")

    resultado = buscar_facturas([carpeta])

    assert resultado["encontradas"] == 2
    (excluida,) = resultado["excluidas"]
    assert excluida["fichero"].endswith("rota.xml")
    assert "XML no válido" in excluida["motivo"]


def test_una_carpeta_vacia_se_explica(tmp_path):
    resultado = buscar_facturas([str(tmp_path)])

    assert resultado["facturas"] == []
    assert "no contiene" in resultado["excluidas"][0]["motivo"]


def test_fecha_ilegible_no_se_confunde_con_fuera_de_rango(tmp_path, factura_simple):
    xml = factura_simple.read_text(encoding="utf-8").replace("2026-11-15", "ayer")
    (tmp_path / "f.xml").write_text(xml, encoding="utf-8")

    sin_filtro = buscar_facturas([str(tmp_path)])
    con_filtro = buscar_facturas([str(tmp_path)], desde="2026-01-01")

    assert sin_filtro["encontradas"] == 1
    assert con_filtro["encontradas"] == 0
    assert "fecha de expedición" in con_filtro["excluidas"][0]["motivo"]


@pytest.mark.parametrize(
    "filtros, mensaje",
    [
        ({"desde": "15/11/2026"}, "AAAA-MM-DD"),
        ({"hasta": "2026-13-01"}, "AAAA-MM-DD"),
        ({"desde": "2026-12-01", "hasta": "2026-11-01"}, "posterior"),
        ({"importe_minimo": "mucho"}, "número"),
        ({"importe_maximo": "NaN"}, "número"),
        ({"limite": 0}, "límite"),
        ({"limite": 201}, "límite"),
    ],
)
def test_rechaza_filtros_sin_sentido(carpeta, filtros, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        buscar_facturas([carpeta], **filtros)
