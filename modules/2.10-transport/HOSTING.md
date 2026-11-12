# Repartidores DEV hosting

`https://transporte-dev.uonify.com` es la aplicación independiente visible como
**Repartidores**. No comparte bucket, distribución, certificado ni rol de
publicación con Ecommerce, Finanzas, Inventario o Storefront.

- Certificado: stack `mastererp-dev-transport-frontend-certificate` en
  `us-east-1`, con validación DNS en la zona `Z08167243FAUSDUW0Z2KP`.
- Hosting: stack `mastererp-dev-transport-frontend` en `us-west-1`.
- S3 privado, cifrado, versionado, bloqueo público y acceso exclusivo por OAC.
- CloudFront con TLS 1.2, HTTPS, alias A/AAAA y proxys sin caché para
  `/v1/uonify/*` y `/v1/companies/*`.
- Rol OIDC exclusivo `mastererp-dev-transport-frontend-github-role`, limitado
  a Platform `dev`, su bucket y su distribución.
- Rol OIDC exclusivo `mastererp-dev-transport-routes-github-role`, limitado a
  actualizar `mastererp-dev-routes` y administrar únicamente las rutas del API
  HTTP de Operaciones. Platform lo consume desde un workflow backend separado;
  el pipeline del frontend no despliega Lambdas ni API Gateway.

Infrastructure aprovisiona únicamente mediante el workflow manual autorizado
`Provision transporte-dev.uonify.com`. Platform publica el build mediante su
workflow propio y conserva la única fuente editable de la interfaz.

El callback `https://transporte-dev.uonify.com/auth/callback` y el logout
`https://transporte-dev.uonify.com/` pertenecen al cliente Cognito compartido
del stack `mastererp-dev-identity`. Se actualizan únicamente mediante el
workflow manual protegido `Deploy connected application callbacks DEV`.

El workflow usa las credenciales DEV existentes del repositorio, valida que la
cuenta efectiva sea `277352717693` antes de operar y exige el texto de
confirmación `PROVISION_TRANSPORT_DEV`. Los roles OIDC de publicación no se
reutilizan para aprovisionar porque sus permisos están limitados al bucket y la
distribución de su aplicación.
