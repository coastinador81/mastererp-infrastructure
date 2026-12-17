# Tenant Onboarding

Objetivo específico: Guiar el alta de tenants, conservar su progreso y aprovisionar las capacidades autorizadas.

- **Responsabilidad funcional:** alta y configuración inicial de tenants.
- **Propietario del dato:** Plataforma Base.
- **Dependencias:** identidad y módulos.
- **APIs futuras:** alta y configuración de tenant.
- **Herramientas MCP futuras:** tenant.setup.
- **Estado:** tres Lambdas reportadas en AWS; plantillas individuales enlazadas abajo, pendientes de completar equivalencia y transición de stacks. Código en platform. API Gateway compartidos en `modules/api-gateways.yml`. RDS y migrador en database.

Plantillas heredadas actuales (excepción pendiente de transición; no replicar este patrón para nuevas Lambdas):

- [Sesiones de onboarding](lambdas/onboarding-session-manager/resources.yml).
- [Progreso de onboarding](lambdas/onboarding-progress-tracker/resources.yml).
- [Aprovisionamiento de onboarding](lambdas/onboarding-provisioner/resources.yml).

Estas ubicaciones no acreditan un despliegue consolidado resuelto; la equivalencia e integración con los stacks existentes siguen pendientes.

## Contrato y estado de esta capa

Código: 1.1. Nombre/ruta: `1.1-tenant-onboarding`. Objetivo y alcance: los descritos arriba; esta carpeta no amplía las responsabilidades de su módulo padre. Propietario funcional: dominio Plataforma Base; responsable nominal pendiente de asignación. Propietario de los datos: módulo que define sus entidades; no copiar datos de otros dominios.

Capa: infraestructura. Dependencias: contexto autenticado, tenant y contratos del padre cuando correspondan; contratos adicionales pendientes de definición. Exclusiones: lógica y recursos de otros módulos; conectores técnicos fuera de Digital Sales. APIs/eventos/MCP: no declarar disponibles por existir esta carpeta; revisar implementación y contrato antes de consumir. Propuestas sin contrato confirmado permanecen pendientes.

Estado verificable: parcial: plantillas individuales en lambdas; migración de stacks e integraciones pendiente.

Validaciones: estructura local mediante scripts/validate_structure.py. Pendientes: contratos específicos, responsable nominal y pruebas funcionales antes de habilitar esta capacidad.

Convención vigente: las Lambdas exclusivas de onboarding deberán declararse en el resources.yml raíz del módulo cuando se prepare y autorice su transición. Los enlaces anteriores reflejan ubicaciones reales heredadas; esta corrección documental no mueve recursos ni cambia stacks.

## Reparación selectiva DEV de la base compartida (antecedente)

[resources.yml](resources.yml) es ahora el componente nativo de recursos exclusivos de Onboarding; se combina con el componente compartido de API mediante admin_api_model.py. La reparación selectiva cubre sesiones, progreso y el provisionador físicamente existente. Conserva declaraciones históricas de cinco funciones físicamente ausentes para no cambiar otros recursos. NO usar como CREATE ni desplegar sin el guard de [repair_onboarding.py](../../../scripts/repair_onboarding.py). Este script solo permite Modify sin reemplazo de esas tres funciones/roles; verifica el grafo completo y paginado del API y no permite volver a introducir SAM/Body.

No se declara completada la transición de stacks ni la reparación de las seis rutas hacia funciones retiradas. Las plantillas por Lambda enlazadas arriba siguen siendo históricas, excluidas de este despliegue. Aprovisionamiento interno y alta/configuración/módulos HTTP requieren reparación separada y evidencia funcional; no se recrean funciones.

`deployment-ownership-v1.json` es el mapa versionado inicial entre componentes
aprobados y stacks propietarios actuales. Se usa únicamente para comparar una
adopción; no transfiere ownership de CloudFormation. Los stacks atómicos que
abarcan varios componentes y los resource sets dedicados sin aislamiento
demostrado bloquean la creación del change set.

### Excepción controlada de tamaño y composición

Por autorización del Product Owner del 25-11-2026, el `resources.yml` heredado puede superar 500 líneas mientras se conserva como fuente adoptada del stack físico y no se amplía manualmente con capacidades nuevas. Los recursos nuevos de control de instalaciones se mantienen en [components/installation-control.json](components/installation-control.json), un fragmento no desplegable por separado que `admin_api_model.py` incorpora mediante una lista explícita, con rechazo de colisiones. La plantilla ensamblada puede superar el límite porque es un artefacto de composición; cada fuente nueva mantenida a mano debe permanecer por debajo de 500 líneas.

El componente reutiliza `AdminHttpApi` y `OnboardingSessionManagerFunction`; no declara otro API, Lambda, rol ni stack. Sus seis rutas exigen AWS IAM: el backend Uonify firma con su rol EC2, la Lambda verifica el rol y PostgreSQL exige una concesión explícita por tenant. Los JWT del navegador no pueden invocarlas. `ControlPlaneCallerRoleArn` debe recibir el ARN exacto del rol Uonify de cada ambiente; su valor vacío bloquea el acceso. Agregar el fragmento a Git no acredita despliegue: cualquier actualización DEV requiere change set revisado y smoke firmado posterior.

Procedimiento y recuperación: [reparación de la base DEV](../../../docs/FOUNDATION_REPAIR_DEV.md).

### Reparación acotada de autenticación de instalaciones

`scripts/prepare_installation_control_repair.py --output /tmp/installation-control-plan`
prepara un change set sobre la plantilla realmente desplegada en
`mastererp-dev-onboarding`. Corrige únicamente las seis rutas existentes de JWT a
AWS IAM y añade `CONTROL_PLANE_CALLER_ROLE_ARN` a la Lambda de sesiones mediante
el parámetro canónico. Reutiliza por defecto el rol configurado en Tenant Creator,
comprueba su identidad y simula `execute-api:Invoke` para las seis rutas. Si no
hay rol configurado, exige identificarlo y suministrar `--caller-role-arn`.

No modifica permisos IAM, código Lambda, otros recursos, datos, bindings ni
tráfico Standard. Guarda la plantilla anterior y el plan, rechaza adiciones,
eliminaciones y reemplazos, y nunca ejecuta el change set. La ejecución se hace
por separado después de revisar `plan.json`. Tras ejecutarlo hay que repetir la
consulta autenticada de Uonify. Una respuesta 403 posterior puede requerir revisar
la concesión SQL `installation.control`; el script no crea esa concesión ni
acredita que exista. No se debe usar como despliegue general del módulo.
`--diagnose-only` muestra las decisiones IAM y claves de contexto faltantes sin
subir plantillas ni crear un change set. Una simulación denegada no concede
autorización para ampliar permisos ni distingue por sí sola un problema de
contexto de una política ausente.
La guarda acepta reevaluaciones sin reemplazo de integraciones cuya definición
permanece idéntica y cuyos detalles de CloudFormation atribuyen exclusivamente
`IntegrationUri` a `OnboardingSessionManagerFunction.Arn`. Rechaza cambios reales
de destino, otras propiedades y dependencias no explicadas por esa referencia.
CloudFormation informa esa dependencia como `ResourceAttribute` con evaluación
`Dynamic`. `--review-existing --output /ruta/al/plan` permite volver a validar los
archivos guardados sin llamadas AWS ni otro change set. Compara la propuesta
completa con la reparación reconstruida desde su plantilla original. Esta
revisión local no acredita el estado actual del stack ni ejecuta el cambio.

## Routing nativo vigente

El Admin API se administra por recursos Route/Integration individuales y un ensamblado explícito de configuración compartida. Las referencias SAM/Body anteriores son históricas; no se usan para actualizar el API. Procedimiento y límites: docs/ADMIN_API_DEPLOYMENT.md en la raíz del repositorio. No desplegar directamente los fragmentos ni reimportar OpenAPI sobre rutas modulares.
