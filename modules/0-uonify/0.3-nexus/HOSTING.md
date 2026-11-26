# Hosting Nexus DEV

Entrada histórica: **https://nexus-dev.uonify.com/**

Destino canónico: **https://dev.uonify.com/espacio/nexus**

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

La interfaz se publica como parte de Uonify. La entrada histórica responde con una redirección 308 generada por CloudFront Function; no sirve un frontend propio ni reenvía parámetros.

El bucket y el rol OIDC se conservan temporalmente para que este cambio no elimine recursos. No publicar HTML desde este repositorio ni desde el workflow histórico de Platform.
