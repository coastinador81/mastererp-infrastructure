# Salas Correia: hosting independiente

Fuente frontend: Platform `frontend/modules/2.3-ecommerce/2.3.2-stores/salascorreia`. Recursos exclusivos en resources.yml: bucket privado, OAC, CloudFront y rol publicador con alcance al bucket y distribución nuevos. DNS no se administra en este stack: la zona de Salas está en otra cuenta. No desplegado por esta preparación.

1. Crear environment GitHub `salascorreia-dev`, solo rama dev y revisión de Andrea; desactivar bypass administrativo cuando sea posible. La comprobación actor/triggering_actor del workflow también exige andyvms. Confirmar el formato OIDC del repositorio antes de aplicar el rol; sigue el formato con IDs de las plantillas existentes.
2. Crear stack independiente con AttachDomain=false. Usar certificado válido de Salas en us-east-1, conservando el stack anterior. Configurar SALASCORREIA_BUCKET y SALASCORREIA_DISTRIBUTION_ID con sus outputs.
3. Publicar y probar por el dominio CloudFront con contexto Salas configurado: móvil, desktop, login, pago, carrito, callbacks y CORS. El dominio final aún sigue en la distribución anterior.
4. Coordinar retirada del alias Salas de la distribución anterior, activar AttachDomain=true y cambiar los alias A/AAAA en la cuenta DNS externa. No puede estar asociado simultáneamente a ambas distribuciones. Documentar rollback y ventana; conservar bucket anterior.
5. Solo tras verificar Salas en su distribución nueva, retirar Salas del tenant map de TuMandaito y quitar la restricción temporal de actor de publish-storefront-dev.yml. Antes de eso dicho workflow queda protegido para evitar sobrescrituras.

No se transfieren datos ni se duplican APIs. Permisos de repositorio y privilegios AWS pueden seguir permitiendo otras vías de modificación; el workflow no es una barrera contra administradores.
