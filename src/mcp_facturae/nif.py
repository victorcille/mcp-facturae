"""Comprobación del dígito de control de NIF, NIE y CIF."""

import re

LETRAS_DNI = "TRWAGMYFPDXBNJZSQVHLCKE"
LETRAS_CIF = "JABCDEFGHI"  # la posición es el dígito de control equivalente

# Tipos de entidad cuyo control es obligatoriamente letra o número.
CIF_CONTROL_LETRA = "NPQRSW"
CIF_CONTROL_NUMERO = "ABEH"


def normalizar(nif: str) -> str:
    """Quita espacios, guiones, puntos y el prefijo de país "ES"."""
    limpio = re.sub(r"[\s.\-]", "", nif).upper()
    if len(limpio) == 11 and limpio.startswith("ES"):
        limpio = limpio[2:]
    return limpio


def es_nif_valido(nif: str) -> bool:
    nif = normalizar(nif)

    # [0-9] y no \d, porque \d también acepta dígitos de otros alfabetos.
    if re.fullmatch(r"[0-9]{8}[A-Z]", nif):  # DNI
        return nif[8] == _letra_dni(nif[:8])
    if re.fullmatch(r"[XYZ][0-9]{7}[A-Z]", nif):  # NIE: X=0, Y=1, Z=2
        return nif[8] == _letra_dni(str("XYZ".index(nif[0])) + nif[1:8])
    if re.fullmatch(r"[KLM][0-9]{7}[A-Z]", nif):  # NIF especiales de personas físicas
        return nif[8] == _letra_dni(nif[1:8])
    if re.fullmatch(r"[ABCDEFGHJNPQRSUVW][0-9]{7}[0-9A-J]", nif):  # CIF
        return _control_cif_correcto(nif)
    return False


def _letra_dni(numero: str) -> str:
    return LETRAS_DNI[int(numero) % 23]


def _control_cif_correcto(cif: str) -> bool:
    digitos = [int(c) for c in cif[1:8]]

    # `digitos[1::2]` toma desde la posición 1 de dos en dos (2º, 4º y 6º dígito).
    suma = sum(digitos[1::2])
    # 1º, 3º, 5º y 7º: se doblan y se suman las cifras del resultado.
    for digito in digitos[0::2]:
        suma += sum(divmod(digito * 2, 10))

    control = (10 - suma % 10) % 10
    como_numero = str(control)
    como_letra = LETRAS_CIF[control]

    if cif[0] in CIF_CONTROL_LETRA:
        return cif[8] == como_letra
    if cif[0] in CIF_CONTROL_NUMERO:
        return cif[8] == como_numero
    return cif[8] in (como_numero, como_letra)
