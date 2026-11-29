# Compras de Ecommerce (infraestructura)

Objetivo específico: Publicar la API de órdenes de compra del Ecommerce (Catálogo > Orden de compra).

Responsabilidad: stack propio `mastererp-<env>-ecommerce-purchases` con Lambda privada
`mastererp-<env>-ecommerce-purchases` (Python 3.12, arm64, VPC), rol mínimo (logs, secreto de la
aplicación, ENI), log group, integración y cuatro rutas JWT sobre el API Admin existente (`qx8nmypdhi` en DEV):

- `GET /v1/ecommerce/purchases/orders`
- `GET /v1/ecommerce/purchases/orders/{order_id}`
- `PATCH /v1/ecommerce/purchases/orders/{order_id}/estado`
- `POST /v1/ecommerce/purchases/orders/{order_id}/cost-review` (revisión de costo vs catálogo, migración 139)

El scope `mastererp-<env>/identity.spaces.read` lo valida la Lambda (`REQUIRED_API_SCOPE`), igual que
Compras de Finanzas. El frontend `ecom-dev` llega por el comportamiento CloudFront `/v1/ecommerce/*`
declarado en `../resources.yml`.

Estado: desplegada en DEV con tres rutas; la ruta `cost-review` está pendiente de desplegar. Despliegue DEV con
`scripts/deploy_ecommerce_purchases_dev.py` (plan revisable y luego `--execute`), solo con autorización.
Requisito previo: migraciones 138 y 139 de Database aplicadas en DEV. En una actualización la guarda
solo acepta `Modify` y, como única alta, la ruta `PurchasesCostReviewRoute`.

## Contrato y estado de esta capa

Código: 2.3.7. Nombre/ruta: `2.3.7-purchases`. Capa: infraestructura. Propietario de los datos:
Administración (documentos de compra); esta capa no crea almacenamiento. Validaciones:
`python -m json.tool resources.yml` y `python scripts/validate_structure.py`.
