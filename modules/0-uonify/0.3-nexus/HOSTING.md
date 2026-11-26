# Hosting Nexus DEV

Aplicación DEV: **https://nexus-dev.uonify.com/**

Fuente editable: `mastererp-platform/frontend/modules/0-uonify/0.3-nexus`.

## Despliegue de infraestructura

```powershell
cd mastererp-infrastructure
python scripts/deploy_nexus_frontend.py certificate prepare --profile mastererp-admin --output .cursor-deploy-plans/nexus
python scripts/deploy_nexus_frontend.py certificate execute --profile mastererp-admin --output .cursor-deploy-plans/nexus
# Esperar certificado ISSUED en ACM us-east-1
python scripts/deploy_nexus_frontend.py hosting prepare --profile mastererp-admin --output .cursor-deploy-plans/nexus
python scripts/deploy_nexus_frontend.py hosting execute --profile mastererp-admin --output .cursor-deploy-plans/nexus
```

## Verificación

```powershell
python scripts/verify_nexus_frontend.py --profile mastererp-admin --output .cursor-deploy-plans/nexus/verify.json
```

## Publicación de contenido

Platform compila y publica el frontend mediante `.github/workflows/publish-nexus-uonify.yml`. Infrastructure no contiene copias editables ni artefactos compilados. Antes de retirar la redirección, el bucket debe contener el `index.html` y los assets del mismo commit revisado.
