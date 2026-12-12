import pytest

from mcp_facturae.nif import es_nif_valido


@pytest.mark.parametrize(
    "nif",
    [
        "12345678Z",  # DNI
        "X1234567L",  # NIE
        "Y1234567X",
        "K1234567L",  # NIF especial
        "B12345674",  # CIF con control numérico
        "A58818501",
        "Q2826000H",  # CIF con control alfabético
        "ES12345678Z",  # con prefijo de país
        " 12345678-z ",  # con espacios, guion y minúscula
    ],
)
def test_validos(nif):
    assert es_nif_valido(nif)


@pytest.mark.parametrize(
    "nif",
    [
        "12345678A",  # letra incorrecta
        "X1234567A",
        "B12345670",  # control incorrecto
        "B1234567D",  # las SL llevan número, no letra
        "Q28260008",  # los organismos públicos llevan letra, no número
        "1234567Z",  # corto
        "I12345674",  # tipo de entidad inexistente
        "١٢٣٤٥٦٧٨Z",  # dígitos no latinos
        "",
    ],
)
def test_no_validos(nif):
    assert not es_nif_valido(nif)
