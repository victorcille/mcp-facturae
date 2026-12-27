"""Reglas propias de las facturas a la Administración (Orden HAP/1650/2015).

Fuente: "Validaciones a efectuar en fase de anotación en el Registro contable de
facturas", Intervención General de la Administración del Estado, 30-09-2015.

Aquí solo están las que no comprueba `validacion.py` para cualquier factura. Quedan
fuera las que necesitan consultar el registro (duplicados, existencia de los códigos
DIR3), el XSD (está en `esquema.py`), la verificación de la firma (solo se mira si
la hay) y los datos del cesionario.
"""

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from mcp_facturae.informe import TOLERANCIA, Informe
from mcp_facturae.modelos import Documento, Factura, Parte
from mcp_facturae.nif import normalizar

CENTROS_OBLIGATORIOS = {
    "01": "oficina contable",
    "02": "órgano gestor",
    "03": "unidad tramitadora",
}
RECTIFICATIVAS = ("OR", "CR")
METODOS_CORRECCION = ("01", "02", "03", "04")
CENTIMO = Decimal("0.01")


def parece_administracion(receptor: Parte) -> bool:
    """¿El receptor es una Administración? Lo es si lleva centros DIR3 o por su NIF.

    Los NIF que empiezan por P, Q o S son de entidades y organismos públicos.
    """
    if any(centro.rol in CENTROS_OBLIGATORIOS for centro in receptor.centros):
        return True
    if receptor.tipo_residencia in ("U", "E") or not receptor.nif:
        return False
    return normalizar(receptor.nif).removeprefix("ES")[:1] in ("P", "Q", "S")


def comprobar(documento: Documento, informe: Informe) -> None:
    # Solo puede pasar si se han pedido estas reglas expresamente con `para_face`.
    if not parece_administracion(documento.receptor):
        informe.aviso(
            "receptor_no_parece_administracion",
            "El receptor no parece una Administración (ni lleva centros DIR3 ni su NIF empieza "
            "por P, Q o S). Confirma que la factura va a FACe antes de añadir códigos DIR3.",
        )
    # Es un aviso y no un error porque es normal validar la factura antes de firmarla.
    if not documento.firmado:
        informe.aviso(
            "sin_firma",
            "El fichero no está firmado. FACe exige firma electrónica (XAdES con política de "
            "firma, XAdES-EPES o XAdES-XL, con certificado reconocido): fírmalo antes de "
            "presentarlo, por ejemplo con AutoFirma.",
        )
    # Según las preguntas frecuentes de FACe, solo admite el cesionario en la 3.2.2.
    if documento.con_cesion and documento.version != "3.2.2":
        informe.aviso(
            "cesion_requiere_322",
            f"La factura tiene cesionario (cesión de crédito) y es Facturae {documento.version}. "
            "FACe solo admite las facturas con cesionario en la versión 3.2.2.",
        )
    _emisor(documento.emisor, informe)
    comprobar_centros(documento.receptor, informe)
    for factura in documento.facturas:
        numero = f"{factura.serie or ''}{factura.numero or ''}" or None
        _rectificativa(factura, numero, informe)
        _fecha(factura, numero, informe)
        _importes(factura, numero, informe)


def _emisor(emisor: Parte, informe: Informe) -> None:
    if emisor.tipo_persona not in ("F", "J"):
        informe.error(
            "campo_obligatorio",
            "Falta el tipo de persona del emisor (F o J)",
            regla="5a",
            xsd="Parties/SellerParty/TaxIdentification/PersonTypeCode",
        )
    if emisor.tipo_persona == "F":
        informe.obligatorio(emisor.nombre_pila, "el nombre del emisor (persona física)", regla="5d")
        informe.obligatorio(emisor.primer_apellido, "el primer apellido del emisor", regla="5d")


def comprobar_centros(receptor: Parte, informe: Informe, donde: str = "en el receptor") -> None:
    """Los tres DIR3 obligatorios del receptor. `donde` es el sitio, para el mensaje."""
    for rol, nombre in CENTROS_OBLIGATORIOS.items():
        codigos = [c.codigo for c in receptor.centros if c.rol == rol and c.codigo]
        if not codigos:
            informe.error(
                "falta_dir3",
                f"Falta el código DIR3 de la {nombre} (rol {rol}) {donde}"
                if rol != "02"
                else f"Falta el código DIR3 del {nombre} (rol {rol}) {donde}",
                regla="8a",
            )
        for codigo in codigos:
            # La norma solo exige que el código exista en el directorio, que aquí no se
            # puede consultar: un formato raro se queda en aviso.
            if not re.fullmatch(r"[A-Z0-9]{9}", codigo):
                informe.aviso(
                    "dir3_formato",
                    f"El código DIR3 {codigo!r} no tiene 9 caracteres alfanuméricos; revísalo",
                )


def _rectificativa(factura: Factura, numero: str | None, informe: Informe) -> None:
    if factura.clase not in RECTIFICATIVAS:
        return
    if factura.metodo_correccion not in METODOS_CORRECCION:
        informe.error(
            "rectificativa",
            "Una factura rectificativa necesita CorrectionMethod con valor 01, 02, 03 o 04",
            numero,
            "4a",
        )
    elif factura.metodo_correccion in ("01", "02"):
        informe.obligatorio(
            factura.numero_rectificada, "el número de la factura que se rectifica", numero, "4b"
        )


def _fecha(factura: Factura, numero: str | None, informe: Informe) -> None:
    try:
        fecha = date.fromisoformat((factura.fecha_expedicion or "")[:10])
    except ValueError:
        return  # ya lo señala la validación general
    if fecha > date.today():
        informe.error(
            "fecha_futura",
            f"La fecha de expedición es posterior a hoy: {factura.fecha_expedicion}",
            numero,
            "7a",
        )


def _importes(factura: Factura, numero: str | None, informe: Informe) -> None:
    """Decimales y redondeo exacto. La norma solo los exige en facturas en euros."""
    t = factura.totales

    if (
        t.base_imponible is not None
        and t.base_imponible > 0
        and t.impuestos_retenidos is not None
        and t.impuestos_retenidos < 0
    ):
        informe.error(
            "retencion_negativa", "TotalTaxesWithheld no puede ser negativo", numero, "6d"
        )

    if factura.moneda != "EUR":
        return

    for i, linea in enumerate(factura.lineas, start=1):
        impuestos = linea.impuestos_repercutidos + linea.impuestos_retenidos
        importes = [
            ("TotalCost", linea.coste_total),
            ("DiscountAmount", linea.descuentos),
            ("ChargeAmount", linea.cargos),
            ("GrossAmount", linea.importe_bruto),
            *[("TaxableBase", tax.base) for tax in impuestos],
            *[("TaxAmount", tax.cuota) for tax in impuestos],
            *[("EquivalenceSurchargeAmount", tax.cuota_recargo) for tax in impuestos],
        ]
        # Si sobran decimales, la norma dice que no se siga con el cálculo.
        if _decimales(importes, f"Línea {i}, ", "6a", numero, informe):
            continue
        if linea.cantidad is not None and linea.precio_unitario is not None:
            exacto = linea.cantidad * linea.precio_unitario
            _exacto(linea.coste_total, exacto, f"Línea {i}, TotalCost", "6a", numero, informe)
        if linea.coste_total is not None:
            exacto = linea.coste_total - linea.descuentos + linea.cargos
            _exacto(linea.importe_bruto, exacto, f"Línea {i}, GrossAmount", "6a", numero, informe)

    cabecera = factura.impuestos_repercutidos + factura.impuestos_retenidos
    importes = [
        ("TotalGrossAmount", t.importe_bruto),
        ("TotalGeneralDiscounts", t.descuentos_generales),
        ("TotalGeneralSurcharges", t.cargos_generales),
        ("TotalGrossAmountBeforeTaxes", t.base_imponible),
        ("TotalTaxOutputs", t.impuestos_repercutidos),
        ("TotalTaxesWithheld", t.impuestos_retenidos),
        ("InvoiceTotal", t.total_factura),
        ("SubsidyAmount", t.subvenciones),
        ("TotalPaymentsOnAccount", t.anticipos),
        ("TotalOutstandingAmount", t.pendiente_de_pago),
        ("WithholdingAmount", t.retenciones_de_garantia),
        ("TotalReimbursableExpenses", t.suplidos),
        ("TotalFinancialExpenses", t.gastos_financieros),
        ("TotalExecutableAmount", t.total_a_pagar),
        *[("TaxableBase", tax.base) for tax in cabecera],
        *[("TaxAmount", tax.cuota) for tax in cabecera],
        *[("EquivalenceSurchargeAmount", tax.cuota_recargo) for tax in cabecera],
    ]
    if _decimales(importes, "", "6b", numero, informe):
        return

    brutos = [linea.importe_bruto for linea in factura.lineas]
    if brutos and None not in brutos:
        _exacto(t.importe_bruto, sum(brutos), "TotalGrossAmount", "6b", numero, informe)
    if t.importe_bruto is not None:
        exacto = t.importe_bruto - t.descuentos_generales + t.cargos_generales
        _exacto(t.base_imponible, exacto, "TotalGrossAmountBeforeTaxes", "6e", numero, informe)
    if None not in (t.base_imponible, t.impuestos_repercutidos, t.impuestos_retenidos):
        exacto = t.base_imponible + t.impuestos_repercutidos - t.impuestos_retenidos
        _exacto(t.total_factura, exacto, "InvoiceTotal", "6f", numero, informe)


def _decimales(
    importes: list[tuple[str, Decimal | None]],
    prefijo: str,
    regla: str,
    numero: str | None,
    informe: Informe,
) -> bool:
    """Señala los importes con más de dos decimales (sin contar ceros). True si hay alguno."""
    # En Python, `round(x, 2) != x` solo es cierto si hay cifras no nulas tras la segunda.
    mal = [(campo, v) for campo, v in importes if v is not None and round(v, 2) != v]
    for campo, valor in mal:
        informe.error(
            "decimales", f"{prefijo}{campo} tiene más de dos decimales: {valor:f}", numero, regla
        )
    return bool(mal)


def _exacto(
    declarado: Decimal | None,
    calculado: Decimal,
    campo: str,
    regla: str,
    numero: str | None,
    informe: Informe,
) -> None:
    """La norma no admite ni un céntimo de diferencia.

    Las diferencias mayores que la tolerancia ya las señala la validación general.
    """
    if declarado is None or abs(declarado - calculado) > TOLERANCIA:
        return
    redondeado = calculado.quantize(CENTIMO, rounding=ROUND_HALF_UP)
    if declarado != redondeado:
        informe.error(
            "redondeo",
            f"{campo}: figura {declarado:f} y con redondeo exacto es {redondeado:f}",
            numero,
            regla,
        )
