"""Lista de errores y avisos que va rellenando la validación."""

from decimal import Decimal

TOLERANCIA = Decimal("0.01")  # margen por redondeos

FACE = "FACe"
RCF = "registro contable"

# Reglas del anexo de la Orden HAP/1650/2015 y quién las aplica: FACe, al presentar la
# factura (si falla, no se admite), o el registro contable del organismo, después. Según
# FACe, es la oficina contable o la unidad tramitadora quien rechaza una factura ya
# registrada; FACe en sí solo da por válida o no la presentación.
REGLAS = {
    "1": FACE,  # esquema XSD
    "3a": FACE,  # número de factura
    "4a": FACE,  # método de corrección de las rectificativas
    "4b": FACE,  # número de la factura rectificada
    "5a": FACE,  # tipo de persona del emisor
    "5b": FACE,  # NIF
    "5d": FACE,  # nombre y primer apellido de una persona física
    "5e": FACE,  # razón social
    "6a": RCF,  # decimales y cálculo de las líneas
    "6b": RCF,  # decimales de los totales y suma de las líneas
    "6d": RCF,  # retenciones no negativas
    "6e": RCF,  # total bruto antes de impuestos
    "6f": RCF,  # total de la factura
    "7a": FACE,  # fecha de expedición
    "8a": FACE,  # códigos DIR3
    "9b": FACE,  # descripción de las líneas
}


class Informe:
    """Acumula las incidencias encontradas.

    Si la factura va a la Administración, cada incidencia que corresponda a una regla
    de la Orden indica además cuál es y quién la rechazaría.
    """

    def __init__(self, administracion: bool = False) -> None:
        self.administracion = administracion
        self.errores: list[dict] = []
        self.avisos: list[dict] = []
        # Campos del XSD (ver `esquema.Incumplimiento`) que ya señala algún error de aquí.
        self.cubiertos: dict[str, dict] = {}

    def error(
        self,
        codigo: str,
        mensaje: str,
        factura: str | None = None,
        regla: str | None = None,
        xsd: str | tuple[str, ...] = (),
    ) -> None:
        """`xsd` son las rutas de los campos del XSD a los que se refiere el error."""
        incidencia = {"codigo": codigo, "mensaje": mensaje, "factura": factura}
        if regla and self.administracion:
            incidencia |= {"regla": regla, "rechaza": REGLAS[regla]}
        self.errores.append(incidencia)
        for ruta in (xsd,) if isinstance(xsd, str) else xsd:
            self.cubiertos[ruta] = incidencia

    def aviso(self, codigo: str, mensaje: str, factura: str | None = None) -> None:
        self.avisos.append({"codigo": codigo, "mensaje": mensaje, "factura": factura})

    def obligatorio(
        self,
        valor,
        campo: str,
        factura: str | None = None,
        regla: str | None = None,
        xsd: str | tuple[str, ...] = (),
    ) -> None:
        if valor is None:
            self.error("campo_obligatorio", f"Falta {campo}", factura, regla, xsd)

    def ya_señalado(self, claves: tuple[str, ...]) -> bool:
        """Dice si algún error de aquí se refiere ya a uno de estos campos del XSD.

        Si es así, y el error no tenía regla de la Orden, se le pone la 1 (el XSD), que es
        la que habría dado el esquema: así no se pierde quién lo rechazaría.
        """
        for clave in claves:
            incidencia = self.cubiertos.get(clave)
            if incidencia is None:
                continue
            if self.administracion and "regla" not in incidencia:
                incidencia |= {"regla": "1", "rechaza": REGLAS["1"]}
            return True
        return False

    def cuadre(
        self,
        declarado: Decimal | None,
        calculado: Decimal | None,
        campo: str,
        factura: str | None = None,
        tambien: Decimal | None = None,
        regla: str | None = None,
    ) -> None:
        """Compara un importe con el calculado. Si falta alguno no hace nada: ya se avisa aparte.

        `tambien` es el resultado de calcularlo a partir de otros totales declarados.
        Si coincide con ese, el fallo viene de antes y ya está señalado allí.
        """
        validos = [v for v in (calculado, tambien) if v is not None]
        if declarado is None or not validos:
            return
        if all(abs(declarado - v) > TOLERANCIA for v in validos):
            self.error(
                "importe_no_cuadra",
                f"{campo}: figura {declarado:f} y debería ser {validos[0]:.2f}",
                factura,
                regla,
            )

    def a_dict(self) -> dict:
        return {
            "valida": not self.errores,
            "para_administracion": self.administracion,
            "errores": self.errores,
            "avisos": self.avisos,
        }
