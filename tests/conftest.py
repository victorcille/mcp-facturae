"""pytest carga este fichero solo y comparte sus "fixtures" con todos los tests.

Una fixture es como el setUp() de PHPUnit, pero cada test pide la que necesita
poniendo su nombre como parámetro.
"""

from pathlib import Path

import pytest

EJEMPLOS = Path(__file__).parent / "ejemplos"


@pytest.fixture
def factura_simple() -> Path:
    return EJEMPLOS / "factura_simple.xml"


@pytest.fixture
def factura_retencion() -> Path:
    return EJEMPLOS / "factura_retencion.xml"


@pytest.fixture
def factura_administracion() -> Path:
    return EJEMPLOS / "factura_administracion.xml"
