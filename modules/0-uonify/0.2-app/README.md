# Aplicación Uonify

Antes de trabajar aquí, leer el README de [`modules/0-uonify`](../README.md): sus Reglas comunes y su sección «Esta capa: infrastructure» rigen también en esta carpeta. Este README solo añade lo propio de `0.2-app`.

Objetivo específico: la infraestructura AWS del DEV de Uonify en https://dev.uonify.com: el host de la API y los workers, sus imágenes y su operación, y el inventario del borde (CloudFront, puerta y bucket web), cuyo código está en platform `frontend/modules/0-uonify/0.2-app/edge`.

Responsabilidad: declarar, desplegar y operar el host y sus imágenes, y documentar el estado real de los recursos AWS del DEV, también los del borde. El código de la web, la API y los workers es de platform `0.2-app`, igual que la puerta y los scripts de publicación (`frontend/modules/0-uonify/0.2-app/edge`); las migraciones, de database `0.2-app`.
Estado: en git desde el 08-11-2026: plantilla del stack y host (PR #4, `9595886`). `edge/` (la puerta y los scripts de publicación) salió de aquí con el PR #5 (`ab8496d`, fusionado en `cb515f6`) y está en platform desde el PR #9 (`59ae0eb`), junto a las páginas legales de la puerta. Decisión del dueño (08-11-2026, `4136003`): dev.uonify.com se publica a mano con su usuario de AWS desde un clon de platform; no hay rol ni workflow de CI para la web. Fusionar aquí no despliega nada. `resources.yml` declara desde el 24-11-2026 las piezas del motor de montaje de F2 (stack `uonify-dev-recursos`, ver «Motor de montaje (F2)»), sin aplicar hasta que el dueño lance `ops/montaje-medida.sh`. Lo que ya vive en esta carpeta lo declara `stack/uonify-dev-backend.yaml` (stack `uonify-dev-backend`), y lo creado a mano no está en ninguna plantilla. Es una excepción transitoria a `AGENTS.md:19`, ligada al sustrato de DEV (D6). Como con las plantillas preexistentes (`docs/FOLDER_STANDARD.md:26`), no se mueve ni se copia a `resources.yml` sin una transición revisada (change set, IMPORT y `Retain`) y sin decisión del dueño.

## Contrato y estado de esta capa

Código: 0.2. Nombre/ruta: `modules/0-uonify/0.2-app`. Propietario funcional: el dueño de Uonify, que decide todo gasto nuevo. Propietario de los datos: Uonify; su base de DEV vive en el disco de datos de la EC2 y en sus copias.

Capa: infraestructura. Dependencias: la cuenta 277352717693 y la zona `uonify.com` del equipo; platform `0.2-app` (web, API y workers y, en `frontend/modules/0-uonify/0.2-app/edge`, la puerta y su publicación) y database `0.2-app` (migraciones). Exclusiones: los recursos del equipo (hosting de app-dev, Cognito, API Gateway y RDS) y el código, la web y el SQL. APIs/eventos/MCP: ninguno; `https://dev.uonify.com/api/*` es de platform backend `0.2-app`.

Estado verificable: alta en `docs/MODULE_REGISTRY.md:9`, igual en los 3 repos. Los 44 ficheros de código (`stack/` y `host/`) son copia exacta de la copia durable de DEV del 08-11. `host/runtime/nginx.conf` (sha256 `fa56fbb53dcbb247…`) es el que se aplicó el 08-11. Lo hecho a mano aún no está declarado en ninguna plantilla del repo.

Validaciones: Reglas comunes, sección 10, más las pruebas de cada carpeta (tabla de «Estructura técnica»).

## Inventario del DEV (foto del 08-11-2026)

Según la decisión de hosting del dueño del 07-11-2026 (D-DEV-HOSTING-20261107, que las Reglas comunes recogen como D6) y la plantilla del stack. Antes de actuar, se comprueba en vivo. eu-west-1 y arm64 son la excepción D6 (ver Reglas comunes, sección 3); el bucket web y el certificado de CloudFront están en us-east-1. «(platform)» señala los scripts de platform `frontend/modules/0-uonify/0.2-app/edge/`.

| Recurso | Identificador | Región | ¿Código o hecho a mano? |
| --- | --- | --- | --- |
| Cuenta AWS | `277352717693`, compartida con el equipo | — | Del equipo |
| Stack CloudFormation | `uonify-dev-backend`, con protección contra borrado en el stack y en la EC2 | eu-west-1 | Código: `stack/` |
| EC2 | `i-0c7e4e7041a7cfc7e`: t4g.medium, arm64, Ubuntu 24.04; sin SSH ni par de claves, solo SSM; IMDSv2 | eu-west-1 | Código (stack) |
| Red y disco | VPC `10.77.0.0/16`; entrada 443 solo desde CloudFront (`pl-4fa04526`); disco de datos de 30 GiB cifrado; IP elástica (salida `ElasticIp`) | eu-west-1 | Código (stack) |
| Cifrado, copias y logs | KMS `alias/uonify-dev`; DLM diario a las 03:00 UTC con 7 copias; bucket `uonify-dev-backups-277352717693-eu-west-1`; logs `/uonify/dev/{api,workers,nginx}`, 30 días | eu-west-1 | Código (stack) |
| Servicios del host | Compose `uonify-dev`: db (Postgres 17), redis, mailpit, api, conversation-, materials-, billing- y clips-worker (perfil `armed`: armado, sin tarifa) y nginx | eu-west-1 | Código: `host/runtime/`, instalado con `host/bootstrap/` por SSM |
| CloudFront | `E4N1UCPZZ2F0`, alias `dev.uonify.com`: web desde S3 y `/api/*` (voz incluida, sin caché) hacia el origen `uonify-dev-origin` | Global | A mano, sin stack; se cambia con `deploy_edge.mjs` (platform) |
| Puerta | Funciones `uonify-dev-gate-default` y `uonify-dev-gate-api` (usuario y contraseña, cookie firmada); KVS `uonify-dev-gate`, cuyos valores solo están en el KVS | Global | Código en platform `frontend/modules/0-uonify/0.2-app/edge/`, publicado con su `deploy_edge.mjs`; los valores, el dueño |
| Cabeceras | Política `uonify-dev-security-headers`: HSTS de 1 año sin subdominios, nosniff, sin marcos y noindex | Global | Script (`deploy_edge.mjs`, platform) |
| Bucket web | `uonify-dev-web-277352717693`, con versiones | us-east-1 | A mano; el contenido, con `upload_dist.mjs` (platform) |
| Origen | `origin-dev.uonify.com`: registro A hacia la IP elástica; nginx responde 403 si falta `X-Origin-Verify` | eu-west-1 | Registro a mano, fuera del stack; nginx, código |
| ECR | `uonify-dev/api`, `uonify-dev/clips` y `uonify-dev/conv`, etiquetas inmutables. En uso, `devorigin-20261107` (digests `7e3743d0cbc9…`, `40562e4368bb…` y `1ba56906ee0d…`) | eu-west-1 | A mano (CLI) |
| SSM | Prefijo `/uonify/dev/`: `run/*` para el backend y `edge/origin-verify` para el borde; SecureString con `alias/uonify-dev` | eu-west-1 | Script (`host/secrets/upload_dev_secrets.sh`) |
| DNS | Zona compartida `uonify.com` (`Z08167243FAUSDUW0Z2KP`): `dev.uonify.com` A y AAAA hacia E4N1, `origin-dev.uonify.com` A y el TXT temporal `_acme-challenge.origin-dev` | Global | A mano; el TXT lo escribe el host al renovar |
| Certificados | ACM de `dev.uonify.com` en E4N1: su ARN se anota aquí tras comprobarlo en vivo. Let's Encrypt de `origin-dev.uonify.com` en el host: DNS-01, `certbot.timer`, vence el 05-02-2027 | us-east-1 y host | ACM, sin plantilla; Let's Encrypt, script |
| Cliente OAuth | «Uonify · DEV» de Google, en Testing; vuelta `https://dev.uonify.com/api/auth/google/callback`; su JSON solo está en SSM | Google Cloud | A mano (consola) |

Estado de la puerta: pide credenciales en la app, `/api/*`, la voz y, desde el 08-11-2026, también en «/» (`ROOT_PUBLIC = false` en `gate-default.js`); `/web/…`, `/privacidad` (sin el JS de la app) y `/api/health` responden sin ellas. Lo comprueba `deploy_edge.mjs verify` (platform), con 12 pruebas sin credenciales: el 08-11 dio 12/12.

⚠ Riesgo aceptado por el dueño el 08-11-2026: cualquier administrador de la cuenta compartida puede descifrar los secretos y las copias y abrir un shell de root por SSM. La base de DEV empezó vacía y con claves nuevas; desde el 08-11 guarda la cuenta del dueño y sus tokens de Google, cifrados con `encryption-key`. La aceptación cubre solo su cuenta: en DEV no se conectan cuentas de clientes, y cualquier otra cuenta necesita su OK.

## Estructura técnica

Carpetas sin número (ver Reglas comunes, sección 11). `images/` está prevista y se creará cuando llegue su contenido.

| Carpeta | Qué hay | Pruebas |
| --- | --- | --- |
| `stack/` | `uonify-dev-backend.yaml` y su stack policy | Ninguna automática: cada cambio, por change set revisado |
| `host/runtime/` | `compose.yaml`, `compose.env.example`, `nginx.conf`, `nginx-entrypoint.sh` y `validate-local.sh` | `validate-local.sh`, solo en la estación de trabajo |
| `host/bootstrap/` | `bootstrap.sh`, `make_host_bundle.sh`, `files/` (apt, Docker, certbot y copia nocturna de PostgreSQL) y `tests/` | `tests/run_*.sh`, `tests/test_pg_backup.sh` y `python3 tests/lint_units.py` |
| `host/secrets/` | `uonify-secrets-sync.sh` y su servicio, `uonify_secrets_render.py`, `upload_dev_secrets.sh` y `tests/` | `tests/run_*.sh` y `tests/test_upload_dev_secrets.sh` |
| `images/` (prevista) | Los digests que se despliegan, que hoy solo están en `/etc/uonify/compose.env` del host | — |
| `ops/` | `base.yml` y `ci.yml` (CI de F1, aplicados el 20-11) y `ecr.yml` (F1.2, sin aplicar); `ssm/` y `desplegar-dev.sh` (F1.8); `montaje-medida.sh` (F2). Ver «Publicación y CI»; después, alarmas | Ninguna automática: cada cambio, por change set. `montaje-medida.sh` enseña cada uno y no lo ejecuta si borra o reemplaza algo |
| `resources.yml` | Piezas del motor de montaje (F2): repo ECR, cubo de medida, logs, rol de ejecución y función de pruebas | Ninguna automática: se aplica con `ops/montaje-medida.sh` |

Los `run_*.sh` y `test_pg_backup.sh` de `host/` usan contenedores desechables, sin salida a internet ni AWS, y necesitan Docker con las imágenes ya descargadas (`--pull never`): las de `TEST_IMAGE` y `TEST_IMAGES` (por defecto, `uonify-dev-*:devorigin-20261107`, las mismas de ECR) y `postgres:17-alpine`. `test_upload_dev_secrets.sh` corre con el bash 3.2 de macOS y una AWS CLI falsa.

## Lo que nunca se sube

Además de lo de las Reglas comunes (sección 8). El `.gitignore` de esta carpeta cubre estos casos, pero no sustituye a la revisión.

- ⚠ `get-distribution`, `get-distribution-config` y `list-distributions` devuelven `X-Origin-Verify` en claro. No se ejecutan a mano (como mucho, `get-distribution-config` con `--query ETag`, `deploy_edge.mjs:27-29`) ni se pegan sus salidas en PR, issues o chats; las copias de E4N1 se hacen solo con `deploy_edge.mjs backup` (platform), que deja el secreto en blanco.
- `host/bootstrap/dist/`, el paquete autoextraíble que genera `make_host_bundle.sh`.
- Salidas de verificación y de pruebas: `out-*.txt`, `validate-out.txt`, `resumen-revision.json`, `tmp/` y `.run-*/`.
- Los ficheros que lee `upload_dev_secrets.sh` (`--oauth-json`, `--local-dir` y `--extra-file`), entre ellos las listas piloto (llevan UUID de usuarios); los valores de SSM o del KVS; el `compose.env` real del host, y los objetos de la copia de la base (`.dump`, `.roles.sql` y `.manifest`).

## Publicación y CI

Decisión del dueño (08-11-2026, `4136003`): dev.uonify.com se publica a mano con su usuario de AWS desde un clon de platform (procedimiento en platform `frontend/modules/0-uonify/0.2-app/README.md`). No hay rol ni workflow de CI para la web. Los roles de CI que sí hay (F1 y F2, en `ops/ci.yml`) y los que lleguen cumplen esto:

- Sus roles se declaran en esta carpeta y no reutilizan `mastererp-dev-uonify-frontend-github-role`, que es del hosting de app-dev.
- Sus roles no pueden: leer la configuración de la distribución (`cloudfront:GetDistribution`, `GetDistributionConfig` ni `ListDistributions*`, que devuelven `X-Origin-Verify` en claro); usar el KVS `uonify-dev-gate`; cambiar, probar o publicar las funciones `uonify-dev-gate-*` (leen el KVS al ejecutarse: cambiarlas equivale a leer la clave HMAC o a abrir la puerta); usar `ssm:StartSession` ni `ssm:SendCommand` con documentos de AWS (`AWS-RunShellScript`, `AWS-RunRemoteScript`…), solo con un documento propio cerrado que acepte únicamente digests `sha256:` de `uonify-dev/*`; leer `/uonify/dev/*`, usar `kms:Decrypt` con `alias/uonify-dev` ni leer el bucket de copias.
- Atar la confianza a la rama `dev` y al workflow (`job_workflow_ref`) no basta: `dev` no tiene protección y cualquiera con push puede editar ese workflow. Lo que dé root en la EC2 o toque la puerta o la distribución sigue a mano mientras `eticayservicios` no configure un entorno con aprobación del dueño.

### `ops/`: CI de F1 y despliegue desde el Mac del dueño

Excepción a `AGENTS.md:19`, como `stack/` (D6): `ops/base.yml`, `ops/ci.yml`, `ops/ecr.yml` declaran recursos fuera de `resources.yml`. El arquitecto aprobó el 20-11-2026 iniciar F1 con las desviaciones de su diseño, y esta es una de ellas; es transitoria mientras siga D6. Las piezas propias del motor de montaje (F2) no son de la CI y van en `resources.yml`, como pide `docs/FOLDER_STANDARD.md` («Propiedad de recursos»).

- `base.yml`: el límite `uonify-dev-limite`, techo de todos los roles `/uonify/` de la CI (como mucho, el bucket de artefactos, `uonify-dev/api` y `/clips` y, para `uonify-dev-gha-montaje`, lo justo de F2: subir y leer `uonify-dev-montaje/motor`, leer, escribir y listar el cubo de medida, 5 acciones sobre la función `uonify-dev-montaje-medida`, leer sus logs y, solo a través de Lambda, 6 acciones de KMS sobre la clave de Lambda; niega iam, `sts:AssumeRole`, ssm, ec2, ebs, el resto de KMS (llamadas directas, por otros servicios o sobre otras claves), CloudFront y su KVS, el resto de Lambda, cloudformation, secretsmanager, codebuild, escribir en CloudTrail, cambiar políticas de S3 y ECR, el bucket de copias y toda región que no sea eu-west-1); el rol de servicio `uonify-dev-cfn`, que solo crea roles `/uonify/uonify-dev-gha-*` con ese límite y el bucket de artefactos, con las acciones justas de la plantilla, y un presupuesto opcional, solo con avisos.
- `ci.yml`: el bucket `uonify-dev-artefactos-277352717693-eu-west-1` (solo `migraciones/`, escritura única con `If-None-Match`, sin replicación entrante, y borrados, ciclo de vida y replicación solo del dueño), 3 roles OIDC, `uonify-dev-gha-lectura`, `-build` y `-migraciones`, que leen o suben migraciones y suben imágenes a `uonify-dev/api` y `/clips` y no despliegan, y `uonify-dev-gha-montaje` (F2), que solo cambia y lanza la función de pruebas (ver «Motor de montaje (F2)»).
- `ecr.yml` (F1.2, escrito y sin aplicar): adopta por IMPORT, en el stack `uonify-dev-ops-ecr`, los repos `uonify-dev/api`, `/clips` y `/conv`, creados a mano el 07-11. Lleva `DeletionPolicy` y `UpdateReplacePolicy: Retain`, así que ni borrar el stack ni un reemplazo borran un repo ni sus imágenes. La plantilla copia lo vivo (IMMUTABLE, AES256, escaneo al subir y las etiquetas `Env=dev`, `Project=uonify` y `ManagedBy=cli`); si la lectura previa del plan no coincide, se corrige por PR antes del IMPORT.
  - Tres change sets con la misma plantilla y el mismo sha256, cambiando solo `Fase`, que no tiene valor por defecto: `Importar` (los repos tal cual), `Politica` y `PoliticaYCiclo`. Antes, el plan los ensaya en un stack y un repo desechables. Tras el IMPORT, protección contra borrado y stack policy (Deny de `Update:Replace` y `Update:Delete` en los 3 repos). Procedimiento: `F1.2-PLAN-ECR-20261121.json`, que ejecuta el propio dueño en CloudShell, comando a comando: ningún agente usa una sesión de administrador (C3a de ciberseguridad, 21-11).
  - Política de repositorio solo de Deny, con `Principal "*"` y `ArnNotEquals` sobre `aws:PrincipalArn`; nunca un Allow, que saltaría `uonify-dev-limite`. Quién puede hacer cada cosa:
    - Subir capas y `PutImage`: el dueño (`UsuarioDuenoArn`) y `uonify-dev-gha-build`, este solo en api y clips.
    - Importar por pull through cache, replicar, borrar o archivar imágenes y cambiar ciclo de vida, mutabilidad, escaneo o etiquetas: solo el dueño.
    - Borrar el repo: nadie, ni el dueño (antes habría que quitar la política).
    - Cambiar o quitar la política: el dueño y root, como salida de emergencia. El plan comprueba que root tiene MFA y no tiene claves de acceso.
    - Las lecturas quedan libres (host, REA, CI y CloudFormation). Nunca `--force` en `set-repository-policy`.
  - Ciclo de vida, el mismo en los 3:
    - `desplegado-*` y `devorigin-*` no caducan nunca. Son escudos de prioridad 1 y 2 por antigüedad (`sinceImagePushed` a 36500 días) y nunca por recuento: con `imageCountMoreThan`, quien suba miles de imágenes con esas etiquetas empujaría fuera las reales. Un patrón por regla.
    - De `git-*` quedan las 30 más recientes; lo que no lleva etiqueta caduca a los 14 días, y lo demás no se toca.
    - Antes de aplicarlo, el plan lee en el host lo que corre y marca `desplegado-*` lo que no lleva escudo: desde el 10-11, en api y conv no corre `devorigin-20261107`. Cualquier cambio, antes, por vista previa del texto exacto.
  - ⚠ Quitar `RepositoryPolicyText` o `LifecyclePolicy` de la plantilla los borra en ECR en el siguiente UPDATE.
  - El dueño se cambia siempre en dos UPDATE, nunca en uno, que dejaría fuera a quien lo lanza. Primero lo lanza el dueño actual con `UsuarioDuenoSiguienteArn` = el nuevo; después, el nuevo, tras probar su ARN en un repo desechable, con `UsuarioDuenoArn` = él. Un rol como dueño (Identity Center o la identidad de C3a) pide además ampliar el patrón de `UsuarioDuenoArn`, y `ci.yml` tiene su propio `UsuarioDuenoArn`.
  - Ninguna Lambda usa estos repos. Si alguna lo hiciera, su lectura va en su rol de ejecución, nunca en esta política: Lambda añade sola su sentencia si quien crea la función puede cambiar la política, y el siguiente UPDATE la borraría.
  - Vuelta atrás: `Fase=Politica` quita el ciclo de vida y `Fase=Importar`, también la política; lo ya caducado no vuelve. Si una vista previa con el ciclo de vida puesto muestra una imagen de más, el dueño ejecuta al momento `delete-lifecycle-policy` y después `Fase=Politica`. Borrar el stack deja los repos como estén en ese momento.
- `ssm/` y `desplegar-dev.sh` (F1.8; decisión del dueño D-DESPLIEGUE-DESDE-MAC-20261124): el documento `uonify-dev-comprobar-v1` (foto de solo lectura del host y de una imagen bajada y nunca arrancada) y el documento `uonify-dev-desplegar-v1` (despliegue por digest con volcado previo a demanda y vuelta atrás si algo no arranca; nunca restaura la base), más el guion que los pone en SSM si cambian en git y los lanza. Lo ejecuta el dueño en su Mac con su usuario IAM, sin rol acotado ni MFA por despliegue: `bash modules/0-uonify/0.2-app/ops/desplegar-dev.sh sha256:<digest>` (el digest que deja la CI del backend en el resumen del run) o `--foto` para solo mirar. Deja todo en `~/uonify-despliegues/<fecha>/` y sale con el código de desplegar-v1 (0 bien, 3 paró sin cambios, 4 volvió atrás, 5 vuelta atrás fallida, 6 volvió atrás con la base por delante). Con `--con-clips` despliega también el clips-worker (Destino=api-y-clips, F1.9), que tiene que estar en marcha y sin clips en curso.
- Nada de esto se aplica al fusionar. `uonify-dev-ops-base` y, con `--role-arn` de `uonify-dev-cfn`, `uonify-dev-ops-ci` los creó el dueño el 20-11 (F1.1), con su sesión y su sí, por change set revisado por cibersegurity, con el sha256 de la plantilla anotado y con protección contra borrado; los `sub` de la confianza salen de la sonda F1.0. Desde el 24-11, sus cambios los aplica el dueño desde su Mac con `ops/montaje-medida.sh` (D-DESPLIEGUE-DESDE-MAC-20261124), que conserva sus parámetros.
- `uonify-dev-cfn` no se amplía: CloudFormation usa el rol de servicio de un stack con cualquiera que pueda operarlo, tenga o no `iam:PassRole`. F1.6, que iba a llevar el suyo, se canceló el 24-11. `uonify-dev-ops-ecr` y `uonify-dev-recursos` no llevan ninguno: se operan con la sesión del dueño. En `ecr.yml`, así ECR ve al dueño y la política de los repos no exceptúa a ningún rol, que podría usar cualquiera que operara el stack; un change set de ese stack lanzado con otra identidad choca con esa política. El comentario de `ops/base.yml` sobre esto se corrigió en F2. Regla: solo el dueño opera los stacks `uonify-dev-ops-*` y `uonify-dev-recursos` (`cloudformation:CreateChangeSet`, `ExecuteChangeSet`, `UpdateStack` y `DeleteStack`).
- ⚠ Riesgo residual hasta K: 10 confianzas OIDC del equipo en las plantillas de este repo (por ejemplo, `mastererp-dev-uonify-frontend-github-role` en `modules/0-uonify/resources.yml:180-198` y `mastererp-dev-ecommerce-backend-github-role` en `modules/2.3-ecommerce/resources.yml:175-188`) solo exigen `aud` y el `sub` de dev de platform, sin `job_workflow_ref` ni `actor_id`. Cualquier job de platform en dev con `id-token: write`, también uno de Uonify, puede asumirlas, y el límite no lo frena: el job usa su token de GitHub, no la sesión de un rol. Regla para los workflows de Uonify (F1.3-F1.5): `permissions: {}` en el workflow e `id-token: write` solo en los jobs que asumen un rol de Uonify. Añadir `job_workflow_ref` a esas confianzas es parte de K (Miguel).

### Motor de montaje (F2)

Decisiones del dueño del 24-11-2026: D-MONTAJE-F2-ARRANQUE-20261124 (el motor vive en `0.2-app`; GitHub prueba solo la función de pruebas; sin VPC en F2), D-MONTAJE-F2-DECISIONES-3-4-20261124 (solo vídeos sintéticos; FilmCraft 0.9.0 descargado por la CI con su huella) y D-DESPLIEGUE-DESDE-MAC-20261124. Estado: el dueño aplicó las piezas y la función el 24-11 (imagen `sha256:f5e4678c…`); KMS a través de Lambda y la política del repo (abajo) se aplican cuando vuelva a lanzar `ops/montaje-medida.sh`, sin digest. El código del motor y su workflow van en platform (`backend/modules/0-uonify/0.2-app/lambdas/uonify-dev-montaje/` y `.github/workflows/uonify-montaje-medida.yml`, paso 4 del plan).

- `resources.yml` (stack `uonify-dev-recursos`, sin rol de servicio):
  - el repo ECR `uonify-dev-montaje/motor`: IMMUTABLE, escaneo al subir y AES256; caduca solo lo que no lleva etiqueta, a los 7 días. Su política es la sentencia que Lambda puso sola al crear la función, declarada tal cual en `RepositoryPolicyText` (ver «KMS a través de Lambda y política del repo»). ⚠ Quitarla de la plantilla la borra en ECR en el siguiente UPDATE. Lambda lee la imagen también con el rol de ejecución;
  - el cubo `uonify-dev-montaje-medida-277352717693-eu-west-1`: privado, SSE-S3 con SSE-C bloqueado, solo TLS y sin versiones; todo caduca a los 14 días y las subidas por partes a medias, al día;
  - el grupo `/aws/lambda/uonify-dev-montaje-medida`, con 30 días;
  - el rol de ejecución `/uonify/uonify-dev-montaje-medida-ejecucion`, sin límite: solo escribe en su grupo y lee el repo del motor. Sin S3, como pide el plan: la función baja y sube por URL que firma la CI (paso 9);
  - la función `uonify-dev-montaje-medida`, solo si se pasa `MotorDigest`: imagen por digest, arm64, sin VPC ni concurrencia reservada, 3.008 MB, 1.800 s y 10.240 MB de `/tmp`, y la invocación asíncrona sin reintentos.
  - Repo y cubo llevan `DeletionPolicy: RetainExceptOnCreate`: si la creación del stack falla se borran, y si no, borrar el stack los conserva. `UpdateReplacePolicy` es `Retain`, porque ese atributo no admite `RetainExceptOnCreate`.
- `uonify-dev-gha-montaje` (`ops/ci.yml`): la confianza de `gha-build`, con `job_workflow_ref` `eticayservicios/mastererp-platform/.github/workflows/uonify-montaje-medida.yml@refs/heads/dev` (push a dev o lanzado a mano en dev, siempre por la cuenta `uonify`). Sube y lee el motor, invoca, lee y cambia el código y la configuración de la función de pruebas, lee sus logs y lee, escribe y lista su cubo; de KMS, solo lo que Lambda pide con su sesión sobre la clave de Lambda. No tiene `iam:PassRole` ni alcanza la api, la base o el producto. Un UPDATE de `uonify-dev-recursos` que toque la función puede devolverle la memoria y el digest de la plantilla; la CI lo vuelve a ajustar.
- `ops/montaje-medida.sh`, el guion del dueño, en su Mac y con su usuario IAM:
  - `bash modules/0-uonify/0.2-app/ops/montaje-medida.sh` (paso 3 del plan): amplía el límite, crea el rol de la CI y las piezas, sin la función;
  - `bash modules/0-uonify/0.2-app/ops/montaje-medida.sh sha256:<digest>` (paso 5): además, crea la función con el digest del resumen del run de la CI o, si el digest es otro que el de la vez anterior, le cambia la imagen, y exige que quede Active con él. CloudFormation no corrige lo que haya cambiado la CI (la imagen o la memoria): con el mismo digest no ve cambios, y el guion avisa del digest que corre y acaba en LISTO.
  - Comprueba la cuenta y aplica, en este orden, `uonify-dev-ops-base`, `uonify-dev-ops-ci` (con `--role-arn` de `uonify-dev-cfn`, el rol con que se creó) y `uonify-dev-recursos`. Cada uno, por change set con sus parámetros (`UsePreviousValue`) y sus etiquetas: sin digest, la función sigue como esté. Enseña los cambios y no ejecuta un change set que borre o reemplace algo.
  - No crea `uonify-dev-ops-base` ni `-ci`, y no toca la base de datos ni la EC2. Tras crear `uonify-dev-recursos`, le activa la protección contra borrado.
  - Si un stack está en curso o en un estado roto, para. Si `uonify-dev-recursos` quedó en `ROLLBACK_COMPLETE` (falló al crearse), lista lo que quedó, borra el stack vacío y para.
  - Deja todo en `~/uonify-despliegues/<fecha>/` (`resumen.txt` y los JSON de cada stack). Sale con 0 y LISTO, con el URI del repo, el cubo, el ARN de `uonify-dev-gha-montaje` y, si hay función, su estado y su digest; o con 1 y PARADO.
- KMS a través de Lambda y política del repo (24-11-2026):
  - La primera «configurar» de la CI falló en `UpdateFunctionCode`: el límite negaba `kms:DescribeKey`. Al cambiar el código, Lambda llama a KMS con la sesión de quien llama (sesión de acceso reenviado) sobre la clave con que cifra la imagen optimizada, la del error (`key/2646b1a4-…`). Por eso el límite y `uonify-dev-gha-montaje` permiten `DescribeKey`, `CreateGrant`, `Decrypt`, `Encrypt`, `GenerateDataKey` y `GenerateDataKeyWithoutPlaintext` solo sobre esa clave y solo con `kms:ViaService` igual a `lambda.eu-west-1.amazonaws.com`. Dos Deny explícitos del límite niegan el resto de KMS: llamadas directas, por otros servicios o sobre otras claves. A través de Lambda y sobre esa clave, lo que Lambda pida lo limita la política de la clave: si concede algo más (por ejemplo `ReEncrypt*`), ningún Deny lo frena. La CI no decide qué pide Lambda, y los otros 3 roles no pueden llamar a Lambda.
  - La clave: sin `KMSKeyArn`, casi seguro es la que AWS administra para Lambda en la cuenta (alias `aws/lambda`), pero no está comprobado en AWS. Las plantillas usan la ARN exacta del error, así que no dependen de eso. El dueño lo confirma en solo lectura con `aws kms describe-key --key-id alias/aws/lambda --region eu-west-1 --query 'KeyMetadata.[KeyId,KeyManager]' --output text`, que debe devolver `2646b1a4-…` y `AWS`.
  - Al crear la función con la sesión del dueño, Lambda añadió su sentencia a la política del repo (`LambdaECRImageRetrievalPolicy`: su principal de servicio, 5 acciones y `aws:sourceArn` de las funciones de esta cuenta y región). Va declarada tal cual en `resources.yml` para que un UPDATE del repo no la borre. Con digest, el guion sigue avisando de que el repo tiene política, la guarda en `politica-repo.json` y pide pasársela al CEO, aunque ya sea la declarada; que la compare con la de la plantilla queda para un PR aparte.
  - Para aplicarlo, el dueño lanza el guion sin digest (`bash modules/0-uonify/0.2-app/ops/montaje-medida.sh`): la función sigue como está y no sale ese aviso. Lo esperado: `Modify LimiteCi`, `Modify RolMontaje` y `Modify RepoMotor`, los tres con `reemplazo=False`, y LISTO. CloudFormation puede listar además `Modify RolEjecucion` y `Modify FuncionMedida`, que referencian el repo: con `reemplazo=False` son aceptables y el guion sigue. Si salen con `reemplazo=Conditional`, el guion para sin ejecutar `uonify-dev-recursos`, con base y ci ya aplicados (lo que desbloquea la CI) y la política del repo intacta: se avisa al CEO y no se fuerza.
  - Antes de relanzar «configurar», uno o dos minutos tras el LISTO, porque los cambios de IAM tardan en propagarse. Riesgo abierto y sin evidencia, por eso la plantilla no lo cubre: AWS no publica todas las llamadas que Lambda hace con la sesión de quien llama en `UpdateFunctionCode`. Según su guía de imágenes, si la política del repo no le da `BatchGetImage` y `GetDownloadUrlForLayer`, Lambda intenta añadírselos, y solo puede si quien llama tiene `ecr:GetRepositoryPolicy` y `ecr:SetRepositoryPolicy`, que el límite no da a la CI. Como la sentencia ya está, lo probable es que no lo intente. Para salir de dudas sin otra vuelta de corrección, el dueño mira antes en CloudTrail, en solo lectura, qué pidió Lambda a ECR y a KMS con la sesión de quien llama desde el 24-11 a las 18:55Z (al crear la función y en el intento de la CI). Si «configurar» vuelve a fallar, se para y se investiga la causa; no se repite.

## Operación

- Al host solo se entra por SSM; no hay SSH. `host/runtime/` vive en `/opt/uonify/runtime`; como root: `docker compose -f /opt/uonify/runtime/compose.yaml --env-file /etc/uonify/compose.env up -d`, y para el clips-worker, además, `--profile armed`. Las imágenes se fijan siempre por digest en ese `compose.env`, nunca por etiqueta.
- ⚠ No se reinicia ni se despliega con un clip de pago en curso. Antes, se comprueba en la base que no hay filas `running` en `creative_execution_attempts` ni `reserved` en `creative_generation_attempts` (README de platform `backend/modules/0-uonify/0.2-app`).
- ⚠ Antes de desplegar, copia de la base en dos pasos, como pide el README de database `modules/0-uonify/0.2-app`: volcado a demanda por SSM (`sudo systemctl start uonify-pg-backup.service`, comprobando su `.manifest`) y snapshot del disco de datos desde fuera del host (`aws ec2 create-snapshot --volume-id <salida DataVolumeId>`), porque el rol del host no tiene permiso. El volcado nocturno (`uonify-pg-backup.timer`, 02:15 UTC) y el snapshot DLM de las 03:00 UTC no tienen alarmas: la copia programada del 08-11 falló sin avisar.
- Palancas del dueño, que nadie acciona sin su OK: la contraseña de la puerta (`set_gate_credentials.sh`, platform; la ejecuta él), abrir «/» u otra ruta de la puerta, los secretos de SSM, la tarifa del clip, las URI del cliente OAuth, restaurar la base y borrar o recrear el stack.
- Vuelta atrás. ⚠ Abrir la puerta, restaurar la base o borrar recursos solo con OK expreso del dueño. Los scripts manuales se conservan aunque llegue una CI:
  - Backend: los digests anteriores en `/etc/uonify/compose.env` y recrear los servicios. Si se aplicaron migraciones, restaurar la copia previa sustituye todo lo escrito después: solo con OK del dueño (README de database `0.2-app`).
  - Stack: otro change set con la plantilla y todos los parámetros anteriores. El «DELIBERATE DELETE» de la cabecera de la plantilla (`stack/uonify-dev-backend.yaml:33-43`) destruye el DEV y no es una vuelta atrás. La stack policy frena reemplazos y borrados en las actualizaciones, no `delete-stack`.
  - Web, puerta y distribución: con los scripts de platform `frontend/modules/0-uonify/0.2-app/edge/`, junto a su procedimiento de publicación, y siempre con «/» cerrada. ⚠ Restaurar E4N1 con una copia anterior a la puerta (paso 13, 08-11-2026) quita la puerta y `/api/*` y deja público el JavaScript de la app. `rollback` solo comprueba CallerReference y alias (`deploy_edge.mjs:600-601`), así que también aceptaría el fixture real `edge/test/fixtures/e4n1-config.json`.

## Coste aproximado

Unos 41 USD/mes, aprobados por el dueño el 07-11 (D-DEV-HOSTING-20261107). La plantilla estima unos 38 USD/mes para el stack en el primer año (EC2, discos, IPv4 pública, KMS, snapshots, logs y S3). Pasar a `t4g.large` (unos 27 USD/mes más) o a `CpuCredits=unlimited` (hasta unos 47 USD/mes más) es decisión de gasto del dueño.

F2 (`resources.yml`): céntimos al mes de almacenamiento (imágenes del motor, un cubo que se vacía solo a los 14 días y logs de 30 días) y lo que cobra Lambda por cada prueba. La decisión 3 del dueño fija el ensayo en menos de 1 USD de AWS (D-MONTAJE-F2-DECISIONES-3-4-20261124).

## Excepción de 500 líneas: lista cerrada de esta capa

Las reglas están en las Reglas comunes, sección 3 (D3). En infraestructura la norma alcanza también a las plantillas mantenidas a mano (`docs/IMPLEMENTATION_PATTERN.md:12-13`). El resto de la carpeta tiene 500 líneas o menos (los dos documentos de `ops/ssm/`, justo 500).

| Fichero | Líneas | sha256 en git (inicio) |
| --- | --- | --- |
| `stack/uonify-dev-backend.yaml` | 850 | `71d34e07f131` |
| `host/bootstrap/bootstrap.sh` | 660 | `7c8d3f0b6cd6` |
| `host/secrets/upload_dev_secrets.sh` | 525 | `0f376165768e` |

`edge/test_gate.mjs` y `edge/deploy_edge.mjs` salieron de esta capa con `edge/` (PR #5, `ab8496d`) y figuran en la lista de platform `frontend/modules/0-uonify/0.2-app`.

## Pendientes

- La cabecera de `stack/uonify-dev-backend.yaml` aún dice «DRAFT, NOT DEPLOYED», aunque el stack existe desde el 07-11. Corregirla obliga a partir la plantilla sin reemplazar recursos vivos, con un diseño revisado; mientras, manda este README.
- Adoptar por IMPORT y `Retain` lo hecho a mano (E4N1, bucket web, ECR, DNS y certificado ACM), comprobando antes qué admite IMPORT y en qué región y stack va cada pieza.
- Quién revisa los change sets de Uonify (el repo pide revisión humana, `CONTRIBUTING.md:9-11`): lo decide el dueño con el arquitecto.
- Despliegue del backend desde git (imágenes construidas desde el repo y desplegadas por digest): sin CI y pendiente de decisión del dueño.
- `images/`: construir las imágenes desde git; hoy son overlays selladas por ID sobre imágenes que solo existen en el Mac.
- `ops/`: ⚠ alarmas, simulacro de copia y comprobaciones de seguridad por SSM, que no existen (ver «Operación»); la paridad de imágenes irá en el documento `uonify-dev-comprobar` de `despliegue.yml`. El presupuesto, solo con avisos, es opcional en `ops/base.yml` y no está desplegado.
- Correo saliente: no hay salida SMTP (587, para SES); hoy el correo se queda en mailpit.
- Anotar el ARN del certificado ACM de `dev.uonify.com` que usa E4N1, comprobado en vivo.
- Alinear con el estándar (D6) exige otra plantilla: esta solo se despliega en la cuenta 277352717693 y en eu-west-1 (regla `OnlyUonifyAccountInIreland`).
