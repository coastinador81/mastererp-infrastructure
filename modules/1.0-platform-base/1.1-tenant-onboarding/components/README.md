# Componentes ensamblados de Tenant Onboarding

Estos archivos son fragmentos internos del propietario físico `mastererp-dev-onboarding`. No son plantillas CloudFormation autónomas y nunca se despliegan directamente.

`scripts/admin_api_model.py` selecciona cada componente por ruta explícita, rechaza recursos duplicados y lo combina con `resources.yml` y el componente compartido de Admin API. Los recursos nuevos mantenidos a mano permanecen por debajo de 500 líneas; la plantilla ensamblada puede superar ese límite.

- `installation-control.json`: routing IAM del control de instalaciones, evaluaciones y planes; solo el backend de Uonify firma las solicitudes y reutiliza la Lambda de onboarding.
