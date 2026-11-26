# 2.10.6 Métodos de entrega

Publica el API administrativo de métodos de entrega sobre el API Gateway Admin existente.
Incluye rutas JWT para listar, consultar, crear, actualizar, archivar y restaurar
configuraciones por empresa. Restaurar deja el método inactivo y no republica
asignaciones tienda/nodo.

La ruta `POST /v1/companies/{company_id}/delivery-methods/{delivery_method_id}/provider-binding`
vincula un `EXTERNAL_CARRIER` con una referencia opaca previamente acreditada por NEXUS.
No recibe credenciales y no activa ni publica automáticamente el método.

No publica todavía cotización Storefront ni modifica el checkout; esos contratos se habilitan
en una fase posterior cuando el cálculo canónico de tarifas esté validado.
