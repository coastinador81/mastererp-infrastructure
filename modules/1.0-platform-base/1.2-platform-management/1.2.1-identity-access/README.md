# Identidad y acceso

Objetivo específico: Identificar al actor y controlar su entrada al sistema.

Responsabilidad: Identidad y acceso, dentro de Plataforma Base.
Estado: pendiente de implementación en esta capa. Sin código vacío.


## Contrato y estado de esta capa

Código: 1.2.1. Nombre/ruta: `1.2.1-identity-access`. Objetivo y alcance: los descritos arriba; esta carpeta no amplía las responsabilidades de su módulo padre. Propietario funcional: dominio Plataforma Base; responsable nominal pendiente de asignación. Propietario de los datos: módulo que define sus entidades; no copiar datos de otros dominios.

Capa: infraestructura. Dependencias: contexto autenticado, tenant y contratos del padre cuando correspondan; contratos adicionales pendientes de definición. Exclusiones: lógica y recursos de otros módulos; conectores técnicos fuera de Digital Sales. APIs/eventos/MCP: no declarar disponibles por existir esta carpeta; revisar implementación y contrato antes de consumir. Propuestas sin contrato confirmado permanecen pendientes.

Estado verificable: la reserva documental no acredita implementación; conservar cualquier código/plantilla existente y revisar evidencia específica antes de marcar implementado.

Validaciones: estructura local mediante scripts/validate_structure.py. Pendientes: contratos específicos, responsable nominal y pruebas funcionales antes de habilitar esta capacidad.



## Managed Login DEV (2026-12-15)

El propietario autorizo Essentials y Managed Login 2 para mostrar el selector de cuentas Google mediante `prompt=select_account`. Stack propietario: `mastererp-dev-identity`, region `us-west-1`. Se conservaron el pool, dominio y clientes existentes; se agregaron estilos predeterminados para WebClient y StorefrontClient. La seleccion de cuentas pertenece a Google: no se enumeran correos desde JavaScript.

El cambio se preparo desde la plantilla desplegada, no publicando indiscriminadamente la plantilla local: existen diferencias previas de proveedores y callbacks. Antes de futuras actualizaciones, comparar plantilla desplegada y configuracion real; no eliminar callbacks ni recrear el proveedor Google existente. Las diferencias previas no quedan conciliadas por esta actualizacion. Revisar el change set: solo UserPoolTier, ManagedLoginVersion y recursos ManagedLoginBranding, sin reemplazos.

Verificacion: stack UPDATE_COMPLETE, ESSENTIALS, dominio version 2; redireccion HTTP a accounts.google.com con prompt=select_account. No equivale a probar un login completo de un usuario. Essentials puede modificar el costo y el cambio de interfaz puede requerir iniciar sesion de nuevo.

Recuperacion: preparar y revisar un cambio del mismo stack a la version anterior del dominio; evaluar por separado las condiciones AWS para reducir el plan. No borrar el pool, clientes ni proveedor Google. Conservar los snapshots y la plantilla previa antes de ejecutar.


## Corrección del acceso Google de Storefront (2026-12-15)

Se confirmó que el proveedor Google existía, pero StorefrontClient solo admitía COGNITO. Se habilitó Google en el mismo cliente mediante el stack mastererp-dev-identity, sin reemplazos ni cambios de usuarios. La plantilla del cliente recoge su configuración efectiva previa (callbacks, scopes y atributos predeterminados), para evitar restaurar configuraciones antiguas. La comparación posterior solo cambió SupportedIdentityProviders y LastModifiedDate; stack UPDATE_COMPLETE. Una redirección al selector no acredita el retorno y canje de tokens: el login completo debe comprobarse desde una nueva solicitud en la tienda, sin reutilizar la URL de error ni códigos anteriores.

El proveedor Google existente se reutiliza; no volver a crearlo mediante GoogleIdentityProvider sin conciliar explícitamente su propiedad. Los parámetros opcionales históricos del proveedor no son necesarios para habilitarlo en este cliente.
