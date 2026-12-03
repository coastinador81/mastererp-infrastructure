# Nexus (0.3)

Hosting independiente DEV para `nexus-dev.uonify.com`, siguiendo el patrón de E-commerce y Transporte. El código editable pertenece a Platform `frontend/modules/0-uonify/0.3-nexus`.

`resources.yml` declara el inicio de conexiones de proveedores con dos Lambdas: el
conector sin VPC llama a Stripe y la autoridad dentro de la VPC valida permisos y escribe
en PostgreSQL. Sus roles son separados; solo el conector puede invocar la autoridad. La
configuración Stripe se crea en Secrets Manager mediante CloudFormation y comienza sin
credenciales externas. No se habilita hasta configurar la plataforma Connect.

El stack declara consulta de elegibilidad, inicio y finalización autenticados por empresa, además del webhook
Stripe público sin JWT. El webhook no queda abierto funcionalmente: la Lambda exige
`Stripe-Signature`, secreto de endpoint y ventana temporal antes de tocar la autoridad
VPC. CloudFront enruta `/v1/nexus/*` hacia el API existente y no almacena respuestas.

El mismo stack integra el conector en el API compartido del Storefront mediante dos
rutas JWT: crear la Checkout Session y consultar el resultado de un pedido. Los IDs del
API y del authorizer del Storefront son parámetros obligatorios; no se sustituyen por
valores hardcodeados. Stripe debe enviar `checkout.session.completed` para cuentas
conectadas al webhook NEXUS ya firmado.

CloudFront sirve el build privado en S3 y enruta `/v1/uonify/*` a Identity API y `/v1/companies/*` a Operations API. Cognito conserva autenticación y cada API vuelve a validar tenant, empresa, módulo y permisos.

Estado DEV (26-11-2026): stack `mastererp-dev-nexus-frontend` en `UPDATE_COMPLETE`, distribución `E27RZ8LDICFGJW` preservada, TLS 1.3, S3 privado y entrada HTTPS directa con HTTP 200. La CloudFront Function de redirección fue retirada mediante change set; ningún recurso restante fue reemplazado.

## Stacks

| Stack | Región | Plantilla |
| --- | --- | --- |
| `mastererp-dev-nexus-frontend-certificate` | us-east-1 | `nexus-frontend-certificate.json` |
| `mastererp-dev-nexus-frontend` | us-west-1 | `nexus-frontend-hosting.json` |

Scripts: `scripts/deploy_nexus_frontend.py`, `scripts/verify_nexus_frontend.py`.

## Publicación

El workflow `publish-nexus-uonify.yml` de **Platform** compila y publica exclusivamente el artefacto de `0.3-nexus`. La vista `/espacio/nexus` puede importar componentes y contratos de ese propietario sin mantener otro catálogo.

Ver `HOSTING.md` para detalle operativo.
