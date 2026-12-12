# mcp-facturae

[Español](https://github.com/victorcille/mcp-facturae/blob/main/README.es.md)

An [MCP](https://modelcontextprotocol.io) server that lets an AI assistant work with Spanish
electronic invoices in **Facturae** format (XML, versions 3.2, 3.2.1 and 3.2.2).

Facturae is the format required to invoice the Spanish public sector through
[FACe](https://face.gob.es), and is also used between businesses.

Ask your assistant things like:

- *"Who issued this invoice and what is it for?"*
- *"Is there anything wrong with this invoice?"*
- *"My tax ID is 12345678Z. Summarise the VAT of the invoices in this folder."*

## Demo

Claude using the server, with invented invoices (in Spanish).

**Finding errors in an invoice**

![Claude reports a wrong VAT amount and an invalid tax ID](https://raw.githubusercontent.com/victorcille/mcp-facturae/main/demo/validar_factura.png)

**VAT summary of a folder**

![Claude shows output VAT, input VAT and the difference](https://raw.githubusercontent.com/victorcille/mcp-facturae/main/demo/resumen_iva.png)

## Tools

| Tool | What it does |
|---|---|
| `leer_factura` | Turns a Facturae file into readable JSON: parties, lines, taxes and totals. |
| `validar_factura` | Checks required fields, Spanish tax ID check digits (NIF, NIE, CIF) and that lines, VAT, withholdings and totals add up, and validates the file against the official XSD schema. For invoices to the Spanish public administration it also applies rules from Order HAP/1650/2015. Returns errors and warnings. |
| `resumen_iva` | Adds up VAT across many invoices, split into output VAT (issued) and input VAT (received, also by supplier). A helper for Spain's quarterly VAT return (*modelo 303*). |
| `ver_factura` | Turns an invoice into a readable HTML page you can print or save as PDF. |

Tool names, field names and messages are in Spanish, like the invoices themselves.

## Installation

You need [uv](https://docs.astral.sh/uv/).

### Claude Code

```bash
claude mcp add facturae -- uvx mcp-facturae
```

### Claude Desktop (one click)

Download the `.mcpb` file from the [latest release](https://github.com/victorcille/mcp-facturae/releases/latest)
and open it with Claude Desktop (or drag it onto *Settings → Extensions*).

### Claude Desktop (manual)

Add this to `claude_desktop_config.json` (*Settings → Developer → Edit Config*) and restart:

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

### Run from source

```bash
git clone https://github.com/victorcille/mcp-facturae.git
claude mcp add facturae -- uv run --directory /absolute/path/to/mcp-facturae mcp-facturae
```

## Usage

The tools take **file paths** on your computer (`.xml` or signed `.xsig`), so give the
assistant the absolute path of an invoice or a folder. You can try it with the made-up
invoices in [`tests/ejemplos`](https://github.com/victorcille/mcp-facturae/tree/main/tests/ejemplos).

## Privacy

- The server runs on your computer and makes no network requests.
- **What the tools return is sent to the AI model you use.** That includes names, tax IDs,
  addresses and amounts. Check that you are allowed to share them.
- The server never modifies your invoices. The only thing it writes is the `.html` page that
  `ver_factura` creates next to the invoice. It will try to read any path the assistant
  asks for, so review tool calls if your client lets you.

## Invoices to the public administration (FACe)

`validar_factura` applies extra rules when the recipient is a public body (it has DIR3
centres, or its tax ID starts with P, Q or S), or when you say the invoice is meant for
FACe:

- The three DIR3 codes: accounting office, managing body and processing unit.
- Correction method and original invoice number on corrective invoices.
- Person type, and first name and surname for individuals, on the issuer.
- Issue date not in the future, no negative withholdings.
- At most two decimals and exact rounding, without the one cent tolerance.
- A warning if the file is not signed yet. The signature itself is not verified.

Each error says who would reject it: FACe on submission, or the body's accounting registry
afterwards. The rules come from the
[validation annex of Order HAP/1650/2015](https://administracionelectronica.gob.es/comunidades/resources/Comunidades/201/Descargas/VALIDACIONES-ORDEN-HAP-1650-2015.pdf)
as published on 30 September 2015; they may have changed since.

The official XSD schemas are bundled, so validation works offline. They are not covered by
this project's MIT license: see
[their notices](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/esquemas/AVISOS.md).

## Limitations

- The digital signature (XAdES) is not verified.
- The DIR3 codes are not looked up in the official directory, so a "valid" result does not
  guarantee that FACe will accept the invoice. Duplicate invoices, factoring (assignee) data
  and Facturae extensions are not checked either.
- `resumen_iva` is not a tax return. It treats all VAT on received invoices as deductible,
  does not handle pro rata, intra-EU or reverse charge boxes, skips non-EUR invoices and adds
  corrective invoices as they are. Read its warnings and check the figures.
- It does not send invoices to FACe and does not cover Verifactu.

## Development

```bash
uv run pytest
```

All sample invoices are invented. Please never commit real ones.

## License

[MIT](https://github.com/victorcille/mcp-facturae/blob/main/LICENSE)
