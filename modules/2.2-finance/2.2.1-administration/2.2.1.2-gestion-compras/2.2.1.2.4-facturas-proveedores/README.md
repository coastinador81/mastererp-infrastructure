# Facturas de proveedores

Responsabilidad general: Organizar las facturas recibidas de proveedores.

Estado: borradores básicos implementados en DEV; aprobación, emisión y efectos financieros pendientes.

Propietario funcional: Finanzas → Administración; responsable nominal pendiente de asignación.
Dependencias: contexto autorizado de tenant y contratos del padre; reglas y criterios de aceptación se definirán con el Product Owner al priorizar la tarea.

El YAML raíz contiene las rutas privadas del submódulo. El bucket común se declara una sola vez en Administración.

## Entrega básica de compras

Listado paginado, detalle, creación y edición de borradores conectados a documentos existentes. Secuencia solicitud → orden → factura, sin aprobación ni efectos financieros automáticos. Lambda Compras existente; recursos exclusivos en el YAML raíz propietario. Ver [contrato y validación](../../../../../docs/PURCHASE_DRAFTS_DEV.md).

## Archivos de facturas como objetos

Carga privada desde el detalle de Órdenes mediante Compras y S3, sin registrar una factura financiera. Inventario reutiliza el mismo API para adjuntar y descargar, y agrega `/cierre`, que recibe un objeto obtenido del listado privado antes de cerrar la recepción. La ruta nueva requiere revisión y despliegue junto con Database 143 y Platform. Ver [contrato, despliegue y límites](../../../../../docs/PURCHASE_INVOICE_FILES_DEV.md).

## Reconocimiento y revisión

Textract Forms/Tables propone datos de los archivos para revisión humana; no hay escrituras SQL ni operaciones financieras automáticas. Ver [contrato, límites y despliegue](../../../../../docs/INVOICE_RECOGNITION_DEV.md).
