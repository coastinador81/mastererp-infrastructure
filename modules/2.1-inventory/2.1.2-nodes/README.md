# Nodos

Objetivo específico: Gestionar nodos de operación y su contexto.

Responsabilidad: Nodos, dentro de Inventario.
Estado: desplegado en DEV dentro del stack propietario histórico
`mastererp-dev-operations`: Lambda privada, rutas JWT, rol mínimo, secreto de
aplicación y VPC. El 25-11-2026 se agregó `NodesRestoreRoute` mediante un change
set de una sola adición, sin reemplazos ni recursos manuales paralelos.


## Contrato y estado de esta capa

Código: 2.1.2. Nombre/ruta: `2.1.2-nodes`. Objetivo y alcance: los descritos arriba; esta carpeta no amplía las responsabilidades de su módulo padre. Propietario funcional: dominio Inventario; responsable nominal pendiente de asignación. Propietario de los datos: módulo que define sus entidades; no copiar datos de otros dominios.

Capa: infraestructura. Dependencias: contexto autenticado, tenant y contratos del padre cuando correspondan; contratos adicionales pendientes de definición. Exclusiones: lógica y recursos de otros módulos; conectores técnicos fuera de Digital Sales. APIs/eventos/MCP: no declarar disponibles por existir esta carpeta; revisar implementación y contrato antes de consumir. Propuestas sin contrato confirmado permanecen pendientes.

Estado verificable: `NodesRestoreRoute` quedó `CREATE_COMPLETE` con ID físico
`ispk13u`; la Lambda `mastererp-dev-nodes` quedó `Active/Successful`. La ruta
`POST /v1/companies/{company_id}/nodes/{node_id}/restore` usa el autorizador JWT
administrativo y la integración existente de Nodos.

Validaciones: estructura local mediante scripts/validate_structure.py. Pendientes: contratos específicos, responsable nominal y pruebas funcionales antes de habilitar esta capacidad.
