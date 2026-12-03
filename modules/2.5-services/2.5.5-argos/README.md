# Argos — infraestructura DEV

Ruta funcional: 2.5-services/2.5.5-argos. Propietario funcional: Argos; responsable nominal pendiente de asignación. Infrastructure posee los recursos AWS y la provisión del hosting; el código fuente pertenece a Platform.

`resources.yml` declara un bucket S3 privado, Origin Access Control, una distribución CloudFront, política de acceso exclusiva desde esa distribución, registros A/AAAA de Route 53, rol OIDC de publicación y parámetros/salidas del hosting. El flujo reutiliza automáticamente un certificado ACM `ISSUED` que cubra Argos en us-east-1; si no encuentra uno, crea el certificado declarado en `certificate.yml`, valida el dominio en la zona existente `Z08167243FAUSDUW0Z2KP` y pasa su ARN a `resources.yml`. Se puede indicar un ARN de certificado existente para validarlo explícitamente.

El flujo manual `provision-argos-frontend.yml` puede aprovisionar certificado y hosting únicamente al confirmarse expresamente con su palabra de control. No se ejecutó. La plantilla DNS está declarada, pero no se aplicó en AWS. Platform construye y entrega un artefacto inmutable; este repositorio publica ese artefacto con `publish-argos-frontend.yml`, asumiendo el rol limitado declarado aquí e invalidando CloudFront. El llamador Platform consume `FrontendBucketName` y `FrontendDistributionId` como variables `ARGOS_DEV_BUCKET` y `ARGOS_DEV_DISTRIBUTION_ID`. GitHub debe permitir a Platform llamar este workflow reusable en Infrastructure. No copiar frontend ni sus builds a Infrastructure.

No se declara API Gateway ni endpoint de Argos. Las integraciones de backend permanecen pendientes de contrato.
