# mcp-facturae

[English](https://github.com/victorcille/mcp-facturae/blob/main/README.md)

Servidor [MCP](https://modelcontextprotocol.io) para que un asistente de IA trabaje con
facturas electrónicas españolas en formato **Facturae** (XML, versiones 3.2, 3.2.1 y 3.2.2).

Facturae es el formato obligatorio para facturar al sector público a través de
[FACe](https://face.gob.es), y también se usa entre empresas.

Puedes pedirle a tu asistente cosas como:

- *«¿Quién emite esta factura y de qué es?»*
- *«¿Hay algo mal en esta factura?»*
- *«Mi NIF es 12345678Z. Resume el IVA de las facturas de esta carpeta».*

## Demostración

Claude usando el servidor, con facturas inventadas.

**Detectar errores en una factura**

![Claude señala una cuota de IVA mal calculada y un CIF no válido](https://raw.githubusercontent.com/victorcille/mcp-facturae/main/demo/validar_factura.png)

**Resumen de IVA de una carpeta**

![Claude muestra el IVA devengado, el deducible y la diferencia](https://raw.githubusercontent.com/victorcille/mcp-facturae/main/demo/resumen_iva.png)

## Herramientas

| Herramienta | Qué hace |
|---|---|
| `leer_factura` | Convierte un Facturae en JSON legible: emisor, receptor, líneas, impuestos y totales. |
| `validar_factura` | Comprueba los campos obligatorios, el dígito de control de NIF, NIE y CIF, y que cuadren líneas, IVA, retenciones y totales. Devuelve errores y avisos. |
| `resumen_iva` | Suma el IVA de varias facturas, separando el devengado (emitidas) del deducible (recibidas, también por proveedor). Ayuda para preparar el modelo 303. |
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

## Privacidad

- El servidor se ejecuta en tu ordenador y no hace peticiones de red.
- **Lo que devuelven las herramientas se envía al modelo de IA que uses.** Incluye nombres,
  NIF, direcciones e importes. Asegúrate de que puedes compartirlos.
- El servidor nunca modifica tus facturas. Lo único que escribe es la página `.html` que
  `ver_factura` crea junto a la factura. Intentará leer cualquier ruta que le pida
  el asistente, así que revisa las llamadas a herramientas si tu cliente lo permite.

## Limitaciones

- No verifica la firma electrónica (XAdES).
- No valida contra el esquema XSD oficial, así que un resultado «válido» no garantiza que
  FACe acepte la factura.
- `resumen_iva` no es la declaración. Trata como deducible todo el IVA de las facturas
  recibidas, no contempla la prorrata ni las casillas de operaciones intracomunitarias o
  inversión del sujeto pasivo, deja fuera las facturas en otra moneda y suma las
  rectificativas tal cual. Lee sus avisos y comprueba las cifras.
- No envía facturas a FACe ni cubre Verifactu.

## Desarrollo

```bash
uv run pytest
```

Todas las facturas de ejemplo son inventadas. No subas nunca facturas reales.

## Licencia

[MIT](https://github.com/victorcille/mcp-facturae/blob/main/LICENSE)
