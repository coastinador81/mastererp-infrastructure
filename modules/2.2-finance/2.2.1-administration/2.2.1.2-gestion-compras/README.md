# Gestión de compras

Responsabilidad general: Organizar proveedores y documentos administrativos de compras.

Estado: borradores básicos implementados en DEV; validación HTTP/visual aprobada. Aprobación, emisión y efectos financieros pendientes.

Propietario funcional: Finanzas → Administración; responsable nominal pendiente de asignación.
Dependencias: contexto autorizado de tenant y contratos del padre; reglas y criterios de aceptación se definirán con el Product Owner al priorizar la tarea.

## Submódulos

- [Proveedores](2.2.1.2.1-proveedores/README.md)
- [Solicitudes de compra](2.2.1.2.2-solicitudes-compra/README.md)
- [Órdenes de compra](2.2.1.2.3-ordenes-compra/README.md)
- [Facturas de proveedores](2.2.1.2.4-facturas-proveedores/README.md)

El resources.yml raíz declara la Lambda Compras compartida, rol, logs, integración y opciones. Las tres capacidades hijas declaran sus rutas y permisos exclusivos en sus propios resources.yml raíz; la pantalla compartida no declara recursos AWS.


## Borradores conectados DEV

Solicitud → orden → factura de proveedor. Listado paginado, detalle, creación y edición con el maestro de proveedores existente. Una única Lambda Compras, Python 3.12, 256 MB, timeout 15 segundos y logs de 14 días. Las operaciones funcionales usan JWT, contexto validado y mastererp_app con comandos SQL controlados; no hay DML general. El diagnóstico GET /v1/administration/compras/health conserva su respuesta pública mínima.

API existente qx8nmypdhi y autorizador del stack mastererp-dev-onboarding. No se reimporta ni se cambia su CORS. El stack de Administración permanece anidado en Finanzas. Ver [contrato, despliegue y pruebas](../../../../docs/PURCHASE_DRAFTS_DEV.md) y la pantalla compartida [purchases](screens/purchases/README.md).

## Sugerencias desplegadas DEV

Seis rutas nativas JWT y sus permisos exclusivos permiten listar, crear,
consultar, ajustar, cancelar y aprobar mediante mastererp-dev-adm-compras,
API qx8nmypdhi e integración 8h8xxe1. Los stacks propietarios siguen siendo
mastererp-dev-finance → mastererp-dev-administration; no hubo eliminaciones,
reemplazos, reimportación OpenAPI ni cambios en otras funciones.

Database 114/115 pasó preflight y aplicación/reaplicación con pruebas reales.
CloudFormation actualizó únicamente el código de Compras, su referencia de
integración y las nuevas rutas. El ZIP incluye los metadatos del driver pg8000
puro Python; el empaquetador rechaza dependencias incompletas.

El hosting mastererp-dev-finance-frontend conserva distribución E1S38NCRMLNTNV,
DNS, certificado y orígenes. Añade solo lecturas sin caché para
/v1/catalog/suppliers* y /v1/products* hacia ExistingAdminApi, conservando
Authorization y validación backend. No abre S3 ni crea otra API.

Verificado el 27-11-2026 por HTTP y navegador publicado: persistencia,
idempotencia y concurrencia, aprobación a orden canónica, recarga y móvil.
La fixture QA aislada quedó suspendida; Tumandaito no recibió datos de prueba.
Siete health respondieron 200; Tesorería mantiene un 401 ajeno pendiente.
El ingreso automático desde Inventario sigue pendiente.

Despliegue reproducible: empaquetar Compras en Platform; ejecutar
scripts/deploy_purchases.py con prepare-finance y revisar el plan anidado antes
de execute-finance. Para hosting usar scripts/deploy_finance_frontend.py hosting
prepare/execute; nunca desplegar la plantilla completa de Finanzas como sustituto.
Recuperar código mediante la referencia previa ComprasArtifactKey conservando
las demás claves; no eliminar tablas o recursos para revertir esta entrega.
