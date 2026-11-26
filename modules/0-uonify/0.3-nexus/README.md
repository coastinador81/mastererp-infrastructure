# Nexus (0.3)

Entrada de compatibilidad DEV para `nexus-dev.uonify.com`. CloudFront redirige a la única interfaz canónica: `https://dev.uonify.com/espacio/nexus`.

El stack conserva temporalmente S3, OAC y el rol publicador para evitar eliminaciones destructivas en este corte. Ninguno participa en la respuesta al usuario después de asociar la función de redirección. Su retiro requiere un change set separado.

## Stacks

| Stack | Región | Plantilla |
| --- | --- | --- |
| `mastererp-dev-nexus-frontend-certificate` | us-east-1 | `nexus-frontend-certificate.json` |
| `mastererp-dev-nexus-frontend` | us-west-1 | `nexus-frontend-hosting.json` |

Scripts: `scripts/deploy_nexus_frontend.py`, `scripts/verify_nexus_frontend.py`.

## Publicación

El workflow histórico en **Platform** no publica la interfaz canónica. NEXUS sale con el build de Uonify; el subdominio histórico solo redirige y no reenvía rutas, query strings ni tokens.

Ver `HOSTING.md` para detalle operativo.
