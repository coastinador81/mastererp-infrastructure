# eCommerce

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
