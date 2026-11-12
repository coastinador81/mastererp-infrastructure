# Transport

> Numeración vigente: consultar docs/MODULE_RENUMBERING.md desde la raíz. Las ubicaciones fuente cambian; los contratos SQL/API y stacks efectivos se conservan. Los apartados históricos no alteran la distribución nueva.


Objetivo específico: Gestionar repartidores y proveedores de transporte.

- **Responsabilidad funcional:** repartidores, transportistas, Chipipro y MRW.
- **Propietario del dato:** Transport.
- **Dependencias:** Operations.
- **APIs futuras:** gestión de repartidores y transportistas.
- **Herramientas MCP futuras:** transport.assign_delivery.
- **Estado:** APIs candidatas declaradas; hosting independiente de Repartidores aprovisionado en DEV y publicación operativa desde Platform.

El acceso frontend objetivo es `transporte-dev.uonify.com`, con nombre visible
**Repartidores**. Platform es la única fuente del código. Esta capa debe declarar
S3 privado, CloudFront, certificado, DNS y rol OIDC para habilitar su enlace;
no se reutilizan recursos de Ecommerce, Finanzas ni Storefront.

## Contrato y estado de esta capa

Código: 2.10. Nombre/ruta: `2.10-transport`. Objetivo y alcance: los descritos arriba; esta carpeta no amplía las responsabilidades de su módulo padre. Propietario funcional: dominio Transporte; responsable nominal pendiente de asignación. Propietario de los datos: módulo que define sus entidades; no copiar datos de otros dominios.

Capa: infraestructura. Dependencias: contexto autenticado, tenant y contratos del padre cuando correspondan; contratos adicionales pendientes de definición. Exclusiones: lógica y recursos de otros módulos; conectores técnicos fuera de Digital Sales. APIs/eventos/MCP: no declarar disponibles por existir esta carpeta; revisar implementación y contrato antes de consumir. Propuestas sin contrato confirmado permanecen pendientes.

Estado verificable: la reserva documental no acredita implementación; conservar cualquier código/plantilla existente y revisar evidencia específica antes de marcar implementado.

Validaciones: estructura local mediante scripts/validate_structure.py. Pendientes: contratos específicos, responsable nominal y pruebas funcionales antes de habilitar esta capacidad.
