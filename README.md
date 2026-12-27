# mcp-facturae

<!-- mcp-name: io.github.victorcille/mcp-facturae -->

[Español](https://github.com/victorcille/mcp-facturae/blob/main/README.es.md)

An [MCP](https://modelcontextprotocol.io) server that lets an AI assistant work with Spanish
electronic invoices in **Facturae** format (XML, versions 3.2, 3.2.1 and 3.2.2).

Facturae is the format required to invoice the Spanish public sector through
[FACe](https://face.gob.es), and is also used between businesses. Invoices in the European
**UBL 2.1** format (`Invoice` and `CreditNote`), which FACe also accepts, can be read, searched and
added up for VAT too, and validated against their official schema; see
[Facturae and UBL](#facturae-and-ubl).

> **Independent, unofficial project**, not connected to the Spanish administration or to FACe.
> Provided without warranty: read the [disclaimer](#disclaimer).

Ask your assistant things like:

- *"Who issued this invoice and what is it for?"*
- *"Is there anything wrong with this invoice?"*
- *"My tax ID is 12345678Z. Summarise the VAT for Q4 2026 of the invoices in this folder."*
- *"Put that summary in an Excel file for my accountant."*

## Demo

Claude using the server, with invented invoices (in Spanish).

**Finding errors in an invoice**

![Claude reports a wrong VAT amount and an invalid tax ID](https://raw.githubusercontent.com/victorcille/mcp-facturae/main/demo/validar_factura.png)

**VAT summary of a folder**

![Claude shows output VAT, input VAT and the difference](https://raw.githubusercontent.com/victorcille/mcp-facturae/main/demo/resumen_iva.png)

## Tools

| Tool | What it does |
|---|---|
| `leer_factura` | Turns a Facturae or UBL file into readable JSON: parties, lines, taxes and totals. |
| `validar_factura` | For Facturae and UBL: checks required fields, Spanish tax ID check digits (NIF, NIE, CIF) and that lines, VAT, withholdings and totals add up, and validates the file against the official XSD schema. For invoices to the Spanish public administration it also applies rules from Order HAP/1650/2015. Returns errors and warnings. |
| `buscar_facturas` | Finds invoices in a folder by supplier or customer (name or tax ID), date range, amount or invoice number, and lists them one line each so you can ask *"what did this supplier invoice me?"*. |
| `resumen_iva` | Adds up VAT across many invoices, split into output VAT (issued) and input VAT (received, also by supplier). Can be limited to one quarter and takes corrective invoices into account. A helper for Spain's quarterly VAT return (*modelo 303*). |
| `exportar_resumen_iva` | Saves that summary as an Excel file with totals, suppliers, invoices and warnings. |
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

## How it works

[MCP](https://modelcontextprotocol.io) (Model Context Protocol) is a standard way to give tools
to an AI assistant. This server is a Python program that runs on your computer and offers six.
**There is no AI model inside it:** reading, validating and adding up are ordinary code, with
tests. The assistant decides which tool to use and explains the result to you.

```text
 You ──question──▶ Assistant (Claude)  ◀──JSON over stdio──▶  mcp-facturae  ──reads──▶  invoice.xml
                   picks the tool                             runs Python
                   and writes the answer                      on your computer
```

1. The assistant starts the server as a process and talks to it over standard input and output
   (`stdio`). No port is opened.
2. It asks for the list of tools. For each one it gets the name, the parameters and the
   description, which in the code is the function's docstring.
3. When you ask something, the model picks the tool and its arguments, for example
   `validar_factura` with the file path.
4. The server runs the function and returns JSON.
5. The model turns that JSON into an answer.

The tool names, their descriptions and the messages they return are in Spanish; the assistant
can answer you in your own language.

### What `validar_factura` checks

| Layer | What it looks at | When |
|---|---|---|
| XSD schema | That the XML has the structure and values its version allows (Facturae or UBL 2.1) | Always |
| Consistency | Required fields, NIF/CIF check digits and that amounts add up | Always |
| Order HAP/1650/2015 | DIR3 codes, corrective invoices, exact rounding and signature warning | Public administration invoices |

The three layers report errors and warnings in a single list. `resumen_iva` only uses the
consistency layer.

### Facturae and UBL

| | Facturae 3.2.x | UBL 2.1 (`Invoice`, `CreditNote`) |
|---|---|---|
| `leer_factura`, `buscar_facturas`, `resumen_iva`, `exportar_resumen_iva`, `ver_factura` | Yes | Yes |
| `validar_factura` | Yes | Yes: official XSD, required fields, tax ID and amounts, and for FACe some rules of the CIUS-ES-FACE (`BuyerReference` with the three DIR3 codes, invoice type 380 or 384, number up to 20 characters). Not the EN 16931 business rules |

Both formats end up in the same data model, and the output has a `formato` field (`facturae` or
`ubl`). A UBL `CreditNote` is read as a corrective invoice with negative amounts, so it is
subtracted in the VAT summary. UBL has no separate series: the whole `cbc:ID` is the number.
CII, the other European format FACe accepts, is not supported.

### The code

| File | What it does |
|---|---|
| [`servidor.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/servidor.py) | Exposes the MCP tools. A thin layer over the rest. |
| [`lectura.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/lectura.py) | Turns a Facturae XML into Python objects. |
| [`lectura_ubl.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/lectura_ubl.py) | Does the same for UBL 2.1 invoices and credit notes. |
| [`validacion_ubl.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/validacion_ubl.py) | Consistency checks for UBL: required fields, tax ID and amounts. |
| [`modelos.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/modelos.py) | The shape of an invoice, independent of the XML. |
| [`validacion.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/validacion.py) | Brings the three layers together and checks consistency. |
| [`esquema.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/esquema.py) | Validates against the XSD and explains the errors. |
| [`orden_hap.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/orden_hap.py) | Rules for public administration invoices. |
| [`informe.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/informe.py) | The list of errors and warnings. |
| [`nif.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/nif.py) | NIF, NIE and CIF check digits. |
| [`busqueda.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/busqueda.py) | Searches invoices by party, date, amount or number. |
| [`resumen.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/resumen.py) | VAT summary across invoices. |
| [`excel.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/excel.py) | Excel workbook for the VAT summary. |
| [`vista.py`](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/vista.py) | HTML page for an invoice. |

## Privacy

- The server runs on your computer and makes no network requests.
- **What the tools return is sent to the AI model you use.** That includes names, tax IDs,
  addresses and amounts. Check that you are allowed to share them.
- The server never modifies your invoices. It only writes the `.html` page from `ver_factura`,
  next to the invoice, and the Excel file from `exportar_resumen_iva`, never overwriting. It will try to read any path the assistant
  asks for, so review tool calls if your client lets you.

## Quarterly VAT summary

- Each invoice counts in the quarter of its operation date or, failing that, its issue date.
  Corrective invoices count by issue date. A received invoice may be deducted later: that is
  not handled.
- A **full corrective invoice** replaces the original: it is added and the original is
  subtracted, so only the difference counts. Include the original in the paths, even if it
  belongs to another quarter.
- A corrective invoice **by differences**, or for a volume discount, is added as it is.

## Invoices to the public administration (FACe)

`validar_factura` applies extra rules when the recipient is a public body (it has DIR3
centres, or its tax ID starts with P, Q or S), or when you say the invoice is meant for
FACe:

- The three DIR3 codes: accounting office, managing body and processing unit.
- Correction method and original invoice number on corrective invoices.
- Person type, and first name and surname for individuals, on the issuer.
- Issue date not in the future, no negative withholdings.
- At most two decimals and exact rounding, without the one cent tolerance.
- A warning if the file is not signed yet (FACe requires an XAdES signature). The signature
  itself is not verified.
- A warning if the invoice has an assignee (credit assignment) and is not Facturae 3.2.2, the
  only version FACe accepts it with.

Each error says who would reject it (`rechaza`): `FACe`, if it could not be submitted, or
`registro contable`, if the body's accounting office would reject it afterwards. The rules come from the
[validation annex of Order HAP/1650/2015](https://administracionelectronica.gob.es/comunidades/resources/Comunidades/201/Descargas/VALIDACIONES-ORDEN-HAP-1650-2015.pdf)
as published on 30 September 2015; they may have changed since.

The official XSD schemas are bundled, so validation works offline. They are not covered by
this project's MIT license: see
[their notices](https://github.com/victorcille/mcp-facturae/blob/main/src/mcp_facturae/esquemas/AVISOS.md).

## Limitations

- The digital signature (XAdES) is not verified.
- UBL invoices are checked against the official XSD schema, required fields, tax ID and amounts,
  and, for FACe, against part of the CIUS-ES-FACE, but not against the EN 16931 / Peppol business
  rules or the remaining length limits of the CIUS. As with Facturae, the DIR3 codes are only
  checked for format, not looked up.
- The DIR3 codes are not looked up in the official directory, so a "valid" result does not
  guarantee that FACe will accept the invoice. Duplicate invoices, factoring (assignee) data
  and Facturae extensions are not checked either.
- `resumen_iva` is not a tax return. It treats all VAT on received invoices as deductible,
  does not handle pro rata, intra-EU or reverse charge boxes and skips non-EUR invoices. Read its warnings and check the figures.
- It does not send invoices to FACe and does not cover Verifactu.

## Development

```bash
uv run pytest
```

All sample invoices are invented. Please never commit real ones.

## Disclaimer

- This is a personal, independent project. **It is not an official product** and is not
  affiliated with, sponsored or endorsed by the Spanish Ministry of Finance, the Tax Agency
  (*Agencia Tributaria*), FACe, Facturae or any other public body.
- The names "FACe", "Facturae" and those of these bodies belong to their owners and are used
  only to describe what the tool is compatible with.
- The software is provided **"as is", without warranty of any kind**, under the terms of the
  MIT license. It may contain errors or fall behind changes in the regulations.
- Results are for guidance only and are **not tax, accounting or legal advice**. A "valid"
  result does not guarantee that FACe or any public body will accept the invoice.
- Check your invoices and figures before submitting them: you are responsible for what you
  submit.

## License

[MIT](https://github.com/victorcille/mcp-facturae/blob/main/LICENSE)
