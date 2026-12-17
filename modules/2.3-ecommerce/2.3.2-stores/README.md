# eCommerce

`NexusStripeMode` configura `NEXUS_STRIPE_MODE` para la lectura/publicación de
métodos Stripe Standard. Debe coincidir con `StripeMode` del stack NEXUS; el
valor inicial es `test`. Pasar a `live` requiere conexión live, claves y webhooks
verificados. La declaración no activa Standard ni cambia datos o secretos.

Objetivo específico: Gestionar venta online; catálogo y finanzas conservan sus datos propietarios.

Responsabilidad: eCommerce, dentro de Ecommerce.
Estado: Lambda, administración, catálogo, identidad y checkout desplegados en DEV.


## Contrato y estado de esta capa

Código: 2.3.2. Nombre/ruta: `2.3.2-stores`. Objetivo y alcance: los descritos arriba; esta carpeta no amplía las responsabilidades de su módulo padre. Propietario funcional: dominio Ecommerce; responsable nominal pendiente de asignación. Propietario de los datos: módulo que define sus entidades; no copiar datos de otros dominios.

Capa: infraestructura. Dependencias: contexto autenticado, tenant y contratos del padre cuando correspondan; contratos adicionales pendientes de definición. Exclusiones: lógica y recursos de otros módulos; conectores técnicos fuera de Digital Sales. APIs/eventos/MCP: no declarar disponibles por existir esta carpeta; revisar implementación y contrato antes de consumir. Propuestas sin contrato confirmado permanecen pendientes.

Estado verificable: plantilla parseada, permisos API acotados por ruta y
validador estructural aprobado. El authorizer Storefront usa Cognito MasterERP;
invitación, reclamación y checkout transaccional aprobaron E2E y observación en
DEV. No modifica el authorizer administrativo ni el chat de Uonify.

La tasa canónica USD/VES se obtiene fuera de la VPC a las 09:05 y 14:05 de
Venezuela (`cron(5 13,18 * * ? *)`). El recolector solo puede invocar la Lambda
de Ecommerce; esta valida y persiste la captura en PostgreSQL. Si el proveedor
falla, la ejecución falla de forma visible y conserva la última tasa válida. La
ruta autenticada `GET /v1/exchange-rates/current` permite que las aplicaciones
MasterERP consuman la misma lectura sin contactar al proveedor.

Validaciones: estructura local mediante scripts/validate_structure.py. Pendientes: contratos específicos, responsable nominal y pruebas funcionales antes de habilitar esta capacidad.
# Geocodificación de direcciones

El autocompletado de direcciones usa el Lambda `mastererp-${Environment}-address-geocoder`, fuera de la VPC del backend relacional. El Lambda consulta el Place Index de AWS Location configurado mediante `AddressPlaceIndexArn` (DEV: `us-east-1`) y la ruta protegida `GET /v1/storefront/address-suggestions` apunta a su integración API Gateway. El Lambda principal de E-commerce no realiza llamadas directas a proveedores de geocodificación.

El Place Index es regional y se administra fuera del stack `us-west-1`; el stack solo recibe su ARN como parámetro. No guardar textos de búsqueda; solo persistir la dirección/coordenadas cuando el cliente la seleccione.

## Publicación de métodos en Storefront

Transportes es el catálogo global de métodos. E-commerce publica las combinaciones `tienda + método + nodo` en `ventas_digitales.tienda_metodos_entrega`; Storefront solo consume `GET /v1/storefront/delivery-methods` para el nodo seleccionado. No existe un método Delivery implícito en frontend.

La respuesta vacía (`{"items":[]}`) significa que no hay una asignación válida para el `domain` y `node_id` solicitados en el tenant de la sesión. Revisar en E-commerce que la combinación esté habilitada y guardada para ese nodo; activar un método global en Transportes por sí solo no lo publica.

La creación del pedido mantiene las validaciones operativas (nodo activo, capacidad y ubicación cuando corresponda). No duplicar esas validaciones en la consulta de publicación.

## Estado DEV 2026-11-24

- Migración SQL aplicada: `9c2e5a2` (`metodos_entrega_publicos`).
- Storefront sin fallback Delivery: `8acbafc`.
- La consulta directa del nodo `f427c28a-3e9f-57c1-b2fa-670311389ea0` todavía devuelve `items: []`; queda pendiente revisar los registros de `tienda_metodos_entrega` en DEV para ese `tenant_id`, `store_id` y nodo. No borrar el geocoder manual hasta completar su adopción por CloudFormation.

## Registro de referencia comunicado por el comprador

StorefrontOrderPaymentReportRoute añade PATCH /v1/storefront/orders/{order_id}
al mismo gateway, autorizador JWT e integración pública existentes. Código y
validación pertenecen a Platform ecommerce_api; requiere Database 196. El frontend
Salas ofrece la acción en móvil y desktop. Orden de publicación: datos → API y
ruta → frontend. Este cambio no aplica recursos AWS ni modifica hosting/DNS.

El 17 de diciembre de 2026, Andrea confirmó la creación manual de la ruta
PATCH de pedidos en API Gateway DEV btqqku792c con autorización JWT.
La definición StorefrontOrderPaymentReportRoute está preparada localmente.
Antes de actualizar el stack debe adoptarse la ruta existente mediante importación
CloudFormation compatible con este recurso o coordinar su sustitución controlada.
Una actualización directa podría intentar crear una ruta duplicada.
La configuración CORS existente ya permite PATCH y el origen de Salas.
Queda pendiente comprobar el registro de referencia desde la tienda publicada.

La ruta kgkpbp5 fue adoptada como StorefrontOrderPaymentReportRoute en
mastererp-dev-digital-sales mediante un changeset de importación exclusivo.
CloudFormation confirmó IMPORT_COMPLETE. Se conserva DeletionPolicy Retain
en la definición. El registro de referencia fue validado por Andrea con PATCH 200.
