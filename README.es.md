# mcp-facturae

[English](https://github.com/victorcille/mcp-facturae/blob/main/README.md)

Servidor [MCP](https://modelcontextprotocol.io) para que un asistente de IA trabaje con
facturas electrónicas españolas en formato **Facturae** (XML, versiones 3.2, 3.2.1 y 3.2.2).

Facturae es el formato obligatorio para facturar al sector público a través de
[FACe](https://face.gob.es), y también se usa entre empresas. Las facturas en el formato europeo
**UBL 2.1** (`Invoice` y `CreditNote`), que FACe también admite, se pueden leer, buscar y sumar en
el IVA y se validan contra su esquema oficial; mira [Facturae y UBL](#facturae-y-ubl).

> **Proyecto independiente y no oficial**, sin relación con la Administración ni con FACe. Se
> ofrece sin garantías: lee el [aviso legal](#aviso-legal).

Puedes pedirle a tu asistente cosas como:

- *«¿Quién emite esta factura y de qué es?»*
- *«¿Hay algo mal en esta factura?»*
- *«Mi NIF es 12345678Z. Resume el IVA del cuarto trimestre de 2026 de esta carpeta».*
- *«Pásame ese resumen a un Excel para la gestoría».*

## Demostración

Claude usando el servidor, con facturas inventadas.

**Detectar errores en una factura**

![Claude señala una cuota de IVA mal calculada y un CIF no válido](https://raw.githubusercontent.com/victorcille/mcp-facturae/main/demo/validar_factura.png)

**Resumen de IVA de una carpeta**

![Claude muestra el IVA devengado, el deducible y la diferencia](https://raw.githubusercontent.com/victorcille/mcp-facturae/main/demo/resumen_iva.png)

## Herramientas

| Herramienta | Qué hace |
|---|---|
| `leer_factura` | Convierte un Facturae o un UBL en JSON legible: emisor, receptor, líneas, impuestos y totales. |
| `validar_factura` | En Facturae y UBL: comprueba los campos obligatorios, el dígito de control de NIF, NIE y CIF, y que cuadren líneas, IVA, retenciones y totales, y valida el fichero contra el esquema XSD oficial. En las facturas a la Administración aplica además reglas de la Orden HAP/1650/2015. Devuelve errores y avisos. |
| `buscar_facturas` | Busca facturas de una carpeta por proveedor o cliente (nombre o NIF), fechas, importe o número de factura y las lista en una línea cada una, para preguntar *«¿qué me facturó este proveedor?»*. |
| `resumen_iva` | Suma el IVA de varias facturas, separando el devengado (emitidas) del deducible (recibidas, también por proveedor). Puede limitarse a un trimestre y tiene en cuenta las rectificativas. Ayuda para preparar el modelo 303. |
| `exportar_resumen_iva` | Guarda ese resumen en un Excel con los totales, los proveedores, las facturas y los avisos. |
| `ver_factura` | Convierte una factura en una página HTML legible, para imprimirla o guardarla en PDF. |

## Instalación

Necesitas [uv](https://docs.astral.sh/uv/).

### Claude Code

```bash
claude mcp add facturae -- uvx mcp-facturae
```

### Claude Desktop (en un clic)

Descarga el fichero `.mcpb` de la [última versión](https://github.com/victorcille/mcp-facturae/releases/latest)
y ábrelo con Claude Desktop (o arrástralo a *Ajustes → Extensiones*).

### Claude Desktop (manual)

Añade esto a `claude_desktop_config.json` (*Ajustes → Desarrollador → Editar configuración*)
y reinicia:

```json
{
  "mcpServers": {
    "facturae": {
      "command": "uvx",
      "args": ["mcp-facturae"]
    }
  }
}
```

### Desde el código

```bash
git clone https://github.com/victorcille/mcp-facturae.git
claude mcp add facturae -- uv run --directory /ruta/absoluta/a/mcp-facturae mcp-facturae
```

## Uso

Las herramientas reciben **rutas de ficheros** de tu ordenador (`.xml` o `.xsig` firmados),
así que dale al asistente la ruta absoluta de una factura o de una carpeta. Puedes probarlo
con las facturas inventadas de
[`tests/ejemplos`](https://github.com/victorcille/mcp-facturae/tree/main/tests/ejemplos).

## Cómo funciona

[MCP](https://modelcontextprotocol.io) (Model Context Protocol) es un protocolo estándar para
dar herramientas a un asistente de IA. Este servidor es un programa de Python que se ejecuta
en tu ordenador y ofrece seis. **Dentro no hay ningún modelo de IA:** leer, validar y sumar
es código normal, con tests. El asistente decide qué herramienta usar y te explica el resultado.

```text
 Tú ──pregunta──▶ Asistente (Claude)  ◀──JSON por stdio──▶  mcp-facturae  ──lee──▶  factura.xml
                  elige la herramienta                      ejecuta Python
                  y redacta la respuesta                    en tu ordenador
```

1. El asistente arranca el servidor como un proceso y se comunica con él por la entrada y la
   salida estándar (`stdio`). No se abre ningún puerto.
2. Le pide la lista de herramientas. De cada una recibe el nombre, los parámetros y la
   descripción, que en el código es el *docstring* de la función.
3. Cuando preguntas algo, el modelo elige la herramienta y sus parámetros, por ejemplo
   `validar_factura` con la ruta del fichero.
4. El servidor ejecuta la función y devuelve JSON.
5. El modelo convierte ese JSON en una respuesta.

### Qué comprueba `validar_factura`

| Capa | Qué mira | Cuándo |
|---|---|---|
| Esquema XSD | Que el XML tenga la estructura y los valores que admite su versión (Facturae o UBL 2.1) | Siempre |
| Coherencia | Campos obligatorios, dígito de control de NIF/CIF y cuadre de importes | Siempre |
| Orden HAP/1650/2015 | Códigos DIR3, rectificativas, redondeo exacto y aviso de firma | Si va a la Administración |

Las tres capas devuelven errores y avisos en una misma lista. `resumen_iva` solo usa la de
coherencia.

### Facturae y UBL

| | Facturae 3.2.x | UBL 2.1 (`Invoice`, `CreditNote`) |
|---|---|---|
| `leer_factura`, `buscar_facturas`, `resumen_iva`, `exportar_resumen_iva`, `ver_factura` | Sí | Sí |
| `validar_factura` | Sí | Sí: XSD oficial, campos obligatorios, NIF e importes, y para FACe parte del CIUS-ES-FACE (`BuyerReference` con los tres DIR3, tipo de factura 380 o 384, número de hasta 20 caracteres). No las reglas de negocio de EN 16931 |

Ambos formatos acaban en el mismo modelo de datos y el resultado trae un campo `formato`
(`facturae` o `ubl`). Una `CreditNote` UBL se lee como rectificativa con los importes en
negativo, así que se resta en el resumen de IVA. UBL no tiene serie aparte: todo el `cbc:ID` es
el número. CII, el otro formato europeo que admite FACe, no está soportado.

### El código

| Fichero | Qué hace |
|---|---|
| [`servidor.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/servidor.py) | Publica las herramientas MCP. Es una capa fina sobre el resto. |
| [`lectura.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/lectura.py) | Convierte un XML Facturae en objetos de Python. |
| [`lectura_ubl.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/lectura_ubl.py) | Lo mismo para facturas y notas de crédito UBL 2.1. |
| [`validacion_ubl.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/validacion_ubl.py) | Comprobaciones de coherencia de UBL: obligatorios, NIF e importes. |
| [`modelos.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/modelos.py) | La forma de una factura, independiente del XML. |
| [`validacion.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/validacion.py) | Une las tres capas y comprueba la coherencia. |
| [`esquema.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/esquema.py) | Valida contra el XSD y explica los errores. |
| [`orden_hap.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/orden_hap.py) | Reglas para facturas a la Administración. |
| [`informe.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/informe.py) | La lista de errores y avisos. |
| [`nif.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/nif.py) | Dígito de control de NIF, NIE y CIF. |
| [`busqueda.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/busqueda.py) | Búsqueda de facturas por parte, fecha, importe o número. |
| [`resumen.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/resumen.py) | Resumen de IVA de varias facturas. |
| [`excel.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/excel.py) | Libro de Excel del resumen de IVA. |
| [`vista.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/vista.py) | Página HTML de una factura. |

## Privacidad

- El servidor se ejecuta en tu ordenador y no hace peticiones de red.
- **Lo que devuelven las herramientas se envía al modelo de IA que uses.** Incluye nombres,
  NIF, direcciones e importes. Asegúrate de que puedes compartirlos.
- El servidor nunca modifica tus facturas. Solo escribe la página `.html` de `ver_factura`,
  junto a la factura, y el Excel de `exportar_resumen_iva`, sin sobrescribir ficheros. Intentará leer cualquier ruta que le pida
  el asistente, así que revisa las llamadas a herramientas si tu cliente lo permite.

## Resumen de IVA por trimestre

- Cada factura cuenta en el trimestre de su fecha de operación o, si no la tiene, de
  expedición. Las rectificativas, en el de expedición. Una factura recibida puede deducirse
  más tarde: eso no se tiene en cuenta.
- Una **rectificativa íntegra** sustituye a la original: se suma entera y se resta la
  original, así solo cuenta la diferencia. Incluye la original en las rutas, aunque sea de
  otro trimestre.
- Una rectificativa **por diferencias** o por descuento por volumen se suma tal cual.

## Facturas a la Administración (FACe)

`validar_factura` aplica reglas adicionales cuando el receptor es público (lleva centros
DIR3 o su NIF empieza por P, Q o S), o cuando le dices que la factura va a FACe:

- Los tres códigos DIR3: oficina contable, órgano gestor y unidad tramitadora.
- Método de corrección y número de la factura original en las rectificativas.
- Tipo de persona y, si es física, nombre y primer apellido del emisor.
- Fecha de expedición no futura y retenciones no negativas.
- Máximo dos decimales y redondeo exacto, sin la tolerancia de un céntimo.
- Un aviso si el fichero aún no está firmado (FACe exige firma XAdES). La firma no se verifica.
- Un aviso si la factura tiene cesionario (cesión de crédito) y no es Facturae 3.2.2, la única
  versión con la que FACe lo admite.

Cada error indica quién lo rechazaría (`rechaza`): `FACe`, si no se podría presentar, o
`registro contable`, si la rechazaría después la oficina contable del organismo. Las reglas salen del
[anexo de validaciones de la Orden HAP/1650/2015](https://administracionelectronica.gob.es/comunidades/resources/Comunidades/201/Descargas/VALIDACIONES-ORDEN-HAP-1650-2015.pdf)
publicado el 30-09-2015; pueden haber cambiado desde entonces.

Los esquemas XSD oficiales van incluidos, así que la validación funciona sin conexión. No
están bajo la licencia MIT del proyecto: ver
[sus avisos](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/esquemas/AVISOS.md).

## Limitaciones

- No verifica la firma electrónica (XAdES).
- Las facturas UBL se comprueban contra el esquema XSD oficial, los campos obligatorios, el NIF
  y los importes y, para FACe, contra parte del CIUS-ES-FACE, pero no contra las reglas de negocio
  de EN 16931 o Peppol ni el resto de límites de longitud del CIUS. Igual que en Facturae, los
  códigos DIR3 solo se comprueban en su formato, no se consultan.
- No consulta los códigos DIR3 en el directorio oficial, así que un resultado «válido» no
  garantiza que FACe acepte la factura. Tampoco comprueba facturas duplicadas, los datos del
  cesionario ni las extensiones de Facturae.
- `resumen_iva` no es la declaración. Trata como deducible todo el IVA de las facturas
  recibidas, no contempla la prorrata ni las casillas de operaciones intracomunitarias o
  inversión del sujeto pasivo y deja fuera las facturas en otra moneda. Lee sus avisos y comprueba las cifras.
- No envía facturas a FACe ni cubre Verifactu.

## Desarrollo

```bash
uv run pytest
```

Todas las facturas de ejemplo son inventadas. No subas nunca facturas reales.

## Aviso legal

- Este es un proyecto personal e independiente. **No es un producto oficial** ni está
  afiliado, patrocinado o respaldado por el Ministerio de Hacienda, la Agencia Tributaria,
  FACe, Facturae ni ningún otro organismo público.
- Los nombres «FACe», «Facturae» y los de esos organismos pertenecen a sus titulares y se usan
  solo para describir con qué es compatible la herramienta.
- El software se ofrece **«tal cual», sin garantías de ningún tipo**, en los términos de la
  licencia MIT. Puede tener errores o quedarse desactualizado respecto a la normativa.
- Los resultados son orientativos y **no son asesoramiento fiscal, contable ni legal**. Que una
  factura salga como válida no garantiza que la acepte FACe ni ningún organismo.
- Comprueba las facturas y las cifras antes de presentarlas: la responsabilidad de lo que
  presentes es tuya.

## Licencia

[MIT](https://github.com/victorcille/mcp-facturae/blob/main/LICENSE)
