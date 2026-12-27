# Origen de los esquemas

Los ficheros `.xsd` de esta carpeta no son obra de este proyecto ni están bajo su licencia
MIT. Se incluyen sin modificar, solo renombrados, y se descargaron el 2026-12-12.

## Facturae

`Facturaev3_2.xsd`, `Facturaev3_2_1.xsd` y `Facturaev3_2_2.xsd`.

Origen de los datos: Ministerio de Hacienda y Administraciones Públicas - Ministerio de
Industria, Energía y Turismo.

Descargados de `https://www.facturae.gob.es/content/dam/facturae/formato/versiones/`
(`Facturaev3_2.xml`, `Facturaev3_2_1.xml` y `Facturaev3_2_2.xml`). Condiciones de
reutilización: <https://www.facturae.gob.es/aviso-legal>. Los ministerios no participan,
patrocinan ni apoyan este proyecto.

## Firma XML

`xmldsig-core-schema.xsd`, de
<http://www.w3.org/TR/xmldsig-core/xmldsig-core-schema.xsd>. Su aviso de propiedad está
en la cabecera del fichero y la licencia en `LICENCIA-W3C.txt`.

## UBL 2.1

La carpeta `ubl/` contiene, sin modificar y con su estructura de carpetas original
(`maindoc/` y `common/`, para que los `import` entre ellos sigan funcionando), los
esquemas XSD de `UBL-Invoice-2.1.xsd`, `UBL-CreditNote-2.1.xsd` y los 14 de `common/` de los
que dependen, del paquete `UBL-2.1.zip`, descargado el 2026-12-27 de
<https://docs.oasis-open.org/ubl/os-UBL-2.1/UBL-2.1.zip>.

Universal Business Language (UBL) Version 2.1, OASIS Standard, 4 de noviembre de 2013.
Este proyecto es independiente y no está respaldado por OASIS.

Aviso de propiedad de OASIS, de la sección *Notices* de la especificación
(<https://docs.oasis-open.org/ubl/os-UBL-2.1/UBL-2.1.html>), que se reproduce porque la
licencia lo exige:

> Copyright © OASIS Open 2001-2013. All Rights Reserved.
>
> All capitalized terms in the following text have the meanings assigned to them in the OASIS
> Intellectual Property Rights Policy (the "OASIS IPR Policy"). The full Policy may be found at
> the OASIS website.
>
> This document and translations of it may be copied and furnished to others, and derivative
> works that comment on or otherwise explain it or assist in its implementation may be
> prepared, copied, published, and distributed, in whole or in part, without restriction of
> any kind, provided that the above copyright notice and this section are included on all such
> copies and derivative works. However, this document itself may not be modified in any way,
> including by removing the copyright notice or references to OASIS, except as needed for the
> purpose of developing any document or deliverable produced by an OASIS Technical Committee
> (in which case the rules applicable to copyrights, as set forth in the OASIS IPR Policy, must
> be followed) or as required to translate it into languages other than English.
>
> The limited permissions granted above are perpetual and will not be revoked by OASIS or its
> successors or assigns.
>
> This document and the information contained herein is provided on an "AS IS" basis and OASIS
> DISCLAIMS ALL WARRANTIES, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO ANY WARRANTY THAT
> THE USE OF THE INFORMATION HEREIN WILL NOT INFRINGE ANY OWNERSHIP RIGHTS AND ANY IMPLIED
> WARRANTIES OF MERCHANTABILITY OR FITNESS FOR A PARTICULAR PURPOSE.

El texto completo de esa sección, con lo relativo a patentes y marcas, está en la
especificación enlazada. Cada XSD lleva además su propia cabecera:
«Copyright (c) OASIS Open 2013. All Rights Reserved.».
