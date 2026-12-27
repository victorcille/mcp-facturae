"""Estructura de datos de una factura, independiente del XML.

Una `@dataclass` es como un DTO de PHP: se declaran las propiedades con su tipo y
Python genera el constructor. `str | None` equivale a `?string`.

Los importes usan `Decimal` y no `float`, para no arrastrar errores de redondeo.
Un valor `None` significa que el dato no venía en el XML.
"""

from dataclasses import dataclass, field
from decimal import Decimal


@dataclass
class Centro:
    """Un centro administrativo del receptor: en la Administración, un código DIR3."""

    codigo: str | None = None
    rol: str | None = None  # 01 oficina contable, 02 órgano gestor, 03 unidad tramitadora


@dataclass
class Parte:
    """Emisor o receptor."""

    nif: str | None = None
    nombre: str | None = None
    tipo_persona: str | None = None  # F = física, J = jurídica
    tipo_residencia: str | None = None  # R = España, U = resto UE, E = extranjero
    direccion: str | None = None
    codigo_postal: str | None = None
    poblacion: str | None = None
    provincia: str | None = None
    pais: str | None = None
    nombre_pila: str | None = None  # solo personas físicas
    primer_apellido: str | None = None  # solo personas físicas
    centros: list[Centro] = field(default_factory=list)


@dataclass
class Impuesto:
    tipo_impuesto: str | None = None  # "01" = IVA, "04" = IRPF
    porcentaje: Decimal | None = None
    base: Decimal | None = None
    cuota: Decimal | None = None
    porcentaje_recargo: Decimal | None = None  # recargo de equivalencia
    cuota_recargo: Decimal | None = None


@dataclass
class Linea:
    descripcion: str | None = None
    cantidad: Decimal | None = None
    precio_unitario: Decimal | None = None
    coste_total: Decimal | None = None  # cantidad x precio
    descuentos: Decimal = Decimal("0")
    cargos: Decimal = Decimal("0")
    importe_bruto: Decimal | None = None  # coste_total - descuentos + cargos
    impuestos_repercutidos: list[Impuesto] = field(default_factory=list)
    impuestos_retenidos: list[Impuesto] = field(default_factory=list)
    informacion_adicional: str | None = None
    motivo_exencion: str | None = None


@dataclass
class Pago:
    """Un vencimiento del bloque PaymentDetails."""

    fecha_vencimiento: str | None = None
    importe: Decimal | None = None
    forma_pago: str | None = None  # código Facturae: "04" = transferencia
    iban: str | None = None


@dataclass
class Totales:
    """Nombres según el bloque InvoiceTotals de Facturae."""

    importe_bruto: Decimal | None = None
    descuentos_generales: Decimal = Decimal("0")
    cargos_generales: Decimal = Decimal("0")
    base_imponible: Decimal | None = None
    impuestos_repercutidos: Decimal | None = None
    impuestos_retenidos: Decimal | None = None
    total_factura: Decimal | None = None
    subvenciones: Decimal = Decimal("0")
    anticipos: Decimal = Decimal("0")
    pendiente_de_pago: Decimal | None = None
    retenciones_de_garantia: Decimal = Decimal("0")
    suplidos: Decimal = Decimal("0")
    gastos_financieros: Decimal = Decimal("0")
    total_a_pagar: Decimal | None = None
    redondeo: Decimal = Decimal("0")  # solo UBL: PayableRoundingAmount


@dataclass
class Factura:
    numero: str | None = None
    serie: str | None = None
    tipo_documento: str | None = None  # FC completa, FA simplificada, AF autofactura
    clase: str | None = None  # OO original, OR rectificativa, ...
    fecha_expedicion: str | None = None  # AAAA-MM-DD
    fecha_operacion: str | None = None
    metodo_correccion: str | None = None  # solo rectificativas: 01 a 04
    numero_rectificada: str | None = None
    serie_rectificada: str | None = None
    moneda: str | None = None
    lineas: list[Linea] = field(default_factory=list)
    impuestos_repercutidos: list[Impuesto] = field(default_factory=list)
    impuestos_retenidos: list[Impuesto] = field(default_factory=list)
    totales: Totales = field(default_factory=Totales)
    pagos: list[Pago] = field(default_factory=list)
    textos_legales: list[str] = field(default_factory=list)
    informacion_adicional: str | None = None
    referencia_comprador: str | None = None  # solo UBL: BuyerReference, que FACe exige
    tipo_ubl: str | None = None  # solo UBL: InvoiceTypeCode (380, 384...) tal como viene


@dataclass
class Lote:
    """Totales de la cabecera del fichero, que puede llevar varias facturas."""

    identificador: str | None = None
    numero_facturas: int | None = None
    total_facturas: Decimal | None = None
    total_pendiente: Decimal | None = None
    total_a_pagar: Decimal | None = None


@dataclass
class Documento:
    """Un fichero de factura completo: Facturae o UBL, ambos con este mismo modelo."""

    version: str | None
    modalidad: str | None  # I = individual, L = lote
    lote: Lote
    emisor: Parte
    receptor: Parte
    facturas: list[Factura]
    firmado: bool = False  # lleva firma dentro del XML; no se verifica
    con_cesion: bool = False  # tiene cesionario (FileHeader/FactoringAssignmentData)
    formato: str = "facturae"  # "facturae" o "ubl"
    raiz_ubl: str | None = None  # "Invoice" o "CreditNote"
    especificacion: str | None = None  # solo UBL: CustomizationID
