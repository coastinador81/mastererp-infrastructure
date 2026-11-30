# Inventario

Objetivo específico: Consultar y controlar existencias; reglas de movimientos pendientes de contrato.

Responsabilidad: Inventario, dentro de Inventario.
Estado: Lambda `mastererp-dev-inventory-receipts` desplegada en DEV, con dos rutas JWT, rol mínimo, secreto de aplicación y VPC.


## Contrato y estado de esta capa

Código: 2.1.1. Nombre/ruta: `2.1.1-inventory`. Objetivo y alcance: los descritos arriba; esta carpeta no amplía las responsabilidades de su módulo padre. Propietario funcional: dominio Inventario; responsable nominal pendiente de asignación. Propietario de los datos: módulo que define sus entidades; no copiar datos de otros dominios.

Capa: infraestructura. Dependencias: contexto autenticado, tenant y contratos del padre cuando correspondan; contratos adicionales pendientes de definición. Exclusiones: lógica y recursos de otros módulos; conectores técnicos fuera de Digital Sales. APIs/eventos/MCP: no declarar disponibles por existir esta carpeta; revisar implementación y contrato antes de consumir. Propuestas sin contrato confirmado permanecen pendientes.

Estado verificable: plantilla validada y recurso desplegado en `mastererp-dev-catalog`; Cognito y CORS autorizan los orígenes de Inventario DEV y localhost.

La plantilla declara `mastererp-dev-inventory-receipts` y rutas JWT para listar y detallar órdenes, actualizar su estado y comenzar/leer/guardar el conteo ciego. Los artefactos usan `InventoryReceiptsArtifactKey`; la función emplea la conexión PostgreSQL de la aplicación y los contratos controlados de Finanzas/Database. Las tres rutas de conteo añadidas localmente aún no están desplegadas.

Validaciones: estructura local mediante scripts/validate_structure.py. Pendientes: sincronizar esta rama con los cambios remotos antes de publicar; desplegar solo con autorización separada. El conteo no compara con la orden ni registra entradas en stock.
