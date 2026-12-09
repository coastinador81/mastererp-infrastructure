#!/usr/bin/env bash
# Uonify DEV · desplegar la api (o solo la conversación) desde el Mac del dueño, con su usuario IAM
# (D-DESPLIEGUE-DESDE-MAC-20261124, F1.8).
# Uso:  bash desplegar-dev.sh sha256:<digest> [--con-clips]   el digest del resumen del run de la CI (F1.5b);
#       con --con-clips despliega también el clips-worker (Destino=api-y-clips, F1.9)
#       bash desplegar-dev.sh --conv            solo la conversación: conversation-worker pasa al digest que ya corre
#                                               la api (uonify-dev-desplegar-conv-v1), sin parar la api
#       bash desplegar-dev.sh --foto            solo la foto del host, sin tocar nada
# Pasos:
#   1) pone en SSM los documentos de ssm/ que usa si no están o cambiaron en git;
#   2) foto del host (uonify-dev-comprobar-v1, solo lectura): digests en marcha, compose, base y copias;
#   3) la imagen nueva, bajada y nunca arrancada: FsManifiesto y HuellaImagen (con --conv no: es la de la api);
#   4) uonify-dev-desplegar-v1 (con --conv, uonify-dev-desplegar-conv-v1) en Modo=ensayo (no toca servicios) y, si da
#      ENSAYO_OK, en Modo=desplegar.
# desplegar-v1 hace el volcado con la api parada, despliega por digest, comprueba la salud y vuelve atrás solo si
# algo no arranca; nunca restaura la base. Destino=api (api, materials-worker y billing-worker) o, con --con-clips,
# api-y-clips (además clips-worker, que tiene que estar en marcha y sin clips en curso). desplegar-conv-v1 solo
# cambia la línea CONV_DIGEST: para el worker con margen para el turno en curso, lo recrea, mira su latido y vuelve
# atrás si falla.
# Todo queda en ~/uonify-despliegues/<fecha>/ (sin secretos: los documentos nunca los imprimen). Sale con el código
# del documento de despliegue: 0 bien, 3 paró sin cambios, 4 volvió atrás, 5 vuelta atrás fallida y 6 volvió atrás
# con la base por delante (o, con --conv, distinta); 1 si para antes de desplegar. Compatible con el bash 3.2 de macOS.
set -euo pipefail
export AWS_PAGER='' AWS_REGION=eu-west-1 AWS_DEFAULT_REGION=eu-west-1
readonly INSTANCIA=i-0c7e4e7041a7cfc7e CUENTA=277352717693 COMPROBAR=uonify-dev-comprobar-v1 DESPLEGAR=uonify-dev-desplegar-v1
readonly DESPLEGAR_CONV=uonify-dev-desplegar-conv-v1
AQUI=$(cd "$(dirname "$0")" && pwd)
SALIDA="$HOME/uonify-despliegues/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$SALIDA"

di() { printf '%s\n' "$*"; }
para() { di "PARADO: $*"; di "Detalle en $SALIDA"; exit 1; }

case ${1:-} in
  --foto) MODO=foto DIGEST=ninguno ;;
  --conv) MODO=conv DIGEST=ninguno ;;
  sha256:*) MODO=api DIGEST=$1; [[ $DIGEST =~ ^sha256:[0-9a-f]{64}$ ]] || para "digest no válido: $DIGEST" ;;
  *) di "Uso: bash desplegar-dev.sh sha256:<digest> [--con-clips]   (o --conv, o --foto)"; exit 1 ;;
esac
case ${2:-} in
  '') DESTINO=api QUIENES='la api, materials-worker y billing-worker' ;;
  --con-clips) [[ $MODO != conv ]] || { di "--con-clips no va con --conv"; exit 1; }
    DESTINO=api-y-clips QUIENES='la api, materials-worker, billing-worker y clips-worker' ;;
  *) di "Opción desconocida: $2 (solo --con-clips)"; exit 1 ;;
esac

cuenta=$(aws sts get-caller-identity --query Account --output text) || para "el CLI de AWS no responde con tu usuario"
[[ $cuenta == "$CUENTA" ]] || para "estás en la cuenta $cuenta, no en $CUENTA"

json() {  # FICHERO CLAVE: el valor de una clave de primer nivel de un JSON, tal cual
  python3 -I -c 'import json, sys; v = json.load(open(sys.argv[1])).get(sys.argv[2]); sys.stdout.write("" if v is None else str(v))' "$1" "$2"
}

VERSIONES_CI="$SALIDA/versiones-ssm.txt"
asegurar() {  # NOMBRE FICHERO: el documento de SSM igual que el de git
  local version
  if aws ssm get-document --name "$1" --document-format YAML --output json >"$SALIDA/$1.actual.json" 2>/dev/null; then
    json "$SALIDA/$1.actual.json" Content >"$SALIDA/$1.actual.yml"
    if cmp -s "$SALIDA/$1.actual.yml" "$2"; then
      if [[ ${UONIFY_SSM_EXISTING_ONLY:-0} == 1 ]]; then
        version=$(json "$SALIDA/$1.actual.json" DocumentVersion)
        [[ "$version" =~ ^[0-9]+$ ]] || para "no se pudo fijar la versión publicada de $1"
        printf '%s %s\n' "$1" "$version" >> "$VERSIONES_CI"
      fi
      di "  $1: igual que git"
      return 0
    fi
    [[ ${UONIFY_SSM_EXISTING_ONLY:-0} != 1 ]] || para "$1 difiere del documento validado en git"
    if ! version=$(aws ssm update-document --name "$1" --document-format YAML --content "file://$2" \
        --document-version '$LATEST' --query DocumentDescription.DocumentVersion --output text 2>"$SALIDA/$1.error"); then
      grep -q DuplicateDocumentContent "$SALIDA/$1.error" || { cat "$SALIDA/$1.error" >&2; para "no se pudo poner al día $1"; }
      version=$(aws ssm describe-document --name "$1" --query Document.LatestVersion --output text)
    fi
    aws ssm update-document-default-version --name "$1" --document-version "$version" >/dev/null
    di "  $1: puesto al día (versión $version)"
  else
    [[ ${UONIFY_SSM_EXISTING_ONLY:-0} != 1 ]] || para "$1 no está disponible en SSM"
    aws ssm create-document --name "$1" --document-type Command --document-format YAML --content "file://$2" >/dev/null
    di "  $1: creado"
  fi
  for _ in $(seq 1 30); do
    [[ $(aws ssm describe-document --name "$1" --query Document.Status --output text) == Active ]] && return 0
    sleep 2
  done
  para "$1 no queda activo en SSM"
}

correr() {  # DOCUMENTO PARÁMETROS NOMBRE: lanza el documento, espera y deja su salida en $SALIDA/NOMBRE.txt
  local id estado=Pending version='$DEFAULT'
  if [[ ${UONIFY_SSM_EXISTING_ONLY:-0} == 1 ]]; then
    version=$(awk -v nombre="$1" '$1 == nombre {print $2}' "$VERSIONES_CI")
    [[ "$version" =~ ^[0-9]+$ ]] || para "$1 no se comprobó antes de ejecutarlo"
  fi
  id=$(aws ssm send-command --instance-ids "$INSTANCIA" --document-name "$1" --document-version "$version" \
    --parameters "$2" --comment "uonify $3" --query Command.CommandId --output text)
  for _ in $(seq 1 480); do  # hasta 40 min; desplegar-v1 tiene su propio plazo de 30
    sleep 5
    estado=$(aws ssm get-command-invocation --command-id "$id" --instance-id "$INSTANCIA" --query Status \
      --output text 2>/dev/null) || estado=Pending
    case $estado in Pending | InProgress | Delayed | Cancelling) ;; *) break ;; esac
  done
  aws ssm get-command-invocation --command-id "$id" --instance-id "$INSTANCIA" --output json >"$SALIDA/$3.json"
  json "$SALIDA/$3.json" StandardOutputContent >"$SALIDA/$3.txt"
  CODIGO=$(json "$SALIDA/$3.json" ResponseCode)
  ESTADO=$(json "$SALIDA/$3.json" Status)
}

valor() {  # NOMBRE ELEMENTO CLAVE: de la línea «OK <elemento> … CLAVE=valor»
  awk -v e="OK $2 " -v k="$3=" 'index($0, e) == 1 { for (i = 3; i <= NF; i++) if (index($i, k) == 1) {
    print substr($i, length(k) + 1); exit } }' "$SALIDA/$1.txt"
}

if [[ ${UONIFY_SSM_EXISTING_ONLY:-0} == 1 ]]; then : > "$VERSIONES_CI"; fi
di "1/4 · Documentos de SSM"
asegurar "$COMPROBAR" "$AQUI/ssm/$COMPROBAR.yml"
case $MODO in
  api) asegurar "$DESPLEGAR" "$AQUI/ssm/$DESPLEGAR.yml" ;;
  conv) asegurar "$DESPLEGAR_CONV" "$AQUI/ssm/$DESPLEGAR_CONV.yml" ;;
esac

di "2/4 · Foto del host (solo lectura, 1-3 min)"
correr "$COMPROBAR" '{"Digest":["ninguno"],"Repo":["api"],"Parte":["0"]}' foto
grep -E '^(FALLO|PARAR)' "$SALIDA/foto.txt" | sed 's/^/  aviso: /' || true
API_ACTUAL=$(valor foto compose_env API_DIGEST)
CLIPS_ACTUAL=$(valor foto compose_env CLIPS_DIGEST)
CONV_ACTUAL=$(valor foto compose_env CONV_DIGEST)
ENV_RESTO=$(valor foto compose_env EnvRestoSha)
COMPOSE_SHA=$(valor foto ficheros ComposeSha)
HUELLA_BASE=$(valor foto migraciones HuellaBase)
di "  api en marcha: ${API_ACTUAL:-?} · base: $(valor foto migraciones filas) migraciones (última $(valor foto migraciones ultima))"
di "  conversación en marcha: ${CONV_ACTUAL:-?}"
edad=$(valor foto volcado nocturno_edad_s)
[[ $edad =~ ^[0-9]+$ ]] && nocturna="hace $(( edad / 3600 )) h" || nocturna=${edad:-desconocida}
di "  clips en curso: $(valor foto gasto running) · reservados: $(valor foto gasto reserved) · copia nocturna: $nocturna"
di "  agente SSM: $(valor foto versiones agente_ssm) · almacén: $(valor foto versiones almacen) · killmode: $(valor foto agente killmode)"
if [[ $MODO == foto ]]; then di "Foto hecha$([[ $ESTADO == Success ]] || echo ' con avisos (arriba)'). No se ha tocado nada."; exit 0; fi
for v in API_ACTUAL CLIPS_ACTUAL; do [[ ${!v} =~ ^sha256:[0-9a-f]{64}$ ]] || para "la foto no trae $v"; done
for v in ENV_RESTO COMPOSE_SHA HUELLA_BASE; do [[ ${!v} =~ ^[0-9a-f]{64}$ ]] || para "la foto no trae $v"; done

if [[ $MODO == conv ]]; then  # sin la imagen del paso 3: es la de la api, que ya se comprobó al desplegarla
  [[ $CONV_ACTUAL =~ ^sha256:[0-9a-f]{64}$ ]] || para "la foto no trae CONV_ACTUAL"
  DIGEST=$API_ACTUAL
  if [[ $CONV_ACTUAL == "$DIGEST" ]]; then
    di "Nada que hacer: conversation-worker ya corre $DIGEST, el de la api."; exit 0
  fi
  di "3/4 · La conversación pasa al digest de la api: ${DIGEST:0:19}… (hoy ${CONV_ACTUAL:0:19}…)"
  conv() {  # MODO (todos los valores ya validados: solo hex y sha256)
    printf '{"Modo":["%s"],"Digest":["%s"],"ClipsDigestActual":["%s"],"ConvDigestActual":["%s"],' \
      "$1" "$DIGEST" "$CLIPS_ACTUAL" "$CONV_ACTUAL"
    printf '"ComposeSha":["%s"],"EnvRestoSha":["%s"]}' "$COMPOSE_SHA" "$ENV_RESTO"
  }
  di "4/4 · Ensayo (no toca servicios) y despliegue de la conversación (la api sigue en marcha)"
  correr "$DESPLEGAR_CONV" "$(conv ensayo)" ensayo
  sed 's/^/  /' "$SALIDA/ensayo.txt"
  grep -q '^ENSAYO_OK' "$SALIDA/ensayo.txt" \
    || para "el ensayo no salió bien ($ESTADO, código ${CODIGO:-?}); no se ha tocado nada"
  correr "$DESPLEGAR_CONV" "$(conv desplegar)" despliegue
  sed 's/^/  /' "$SALIDA/despliegue.txt"
  case ${CODIGO:-} in
    0) di "LISTO: conversation-worker corre $DIGEST, el mismo digest que la api."
       grep -q '^RESULTADO=OK .*cortados=0 ' "$SALIDA/despliegue.txt" \
         || di "  aviso: algún turno quedó a medias al parar el worker (cortados arriba); pásaselo al CEO." ;;
    3) di "PARADO sin cambios: la conversación sigue como estaba. Avisa al CEO con la línea PARAR de arriba." ;;
    4) di "VUELTA ATRÁS: el worker nuevo no quedó bien y volvió solo el anterior; la api no se tocó. Avisa al CEO." ;;
    6) di "VUELTA ATRÁS, pero schema_migrations cambió: no restaures nada; avisa al CEO, que mira esquema." ;;
    5) di "URGENTE: la vuelta atrás no terminó bien y el chat puede no responder. Avisa al CEO ya." ;;
    *) di "Resultado no reconocido ($ESTADO, código ${CODIGO:-?}). Avisa al CEO." ;;
  esac
  di "Detalle en $SALIDA"
  exit "${CODIGO:-1}"
fi

di "3/4 · Imagen nueva, sin arrancarla (2-5 min)"
correr "$COMPROBAR" "{\"Digest\":[\"$DIGEST\"],\"Repo\":[\"api\"],\"Parte\":[\"0\"]}" imagen
grep -q "^OK imagen id=$DIGEST tipo=manifiesto" "$SALIDA/imagen.txt" || para "la imagen no está en uonify-dev/api o no es un manifiesto"
FS=$(valor imagen listado FsManifiesto)
HI=$(valor imagen listado HuellaImagen)
[[ $FS =~ ^[0-9a-f]{64}$ && $HI =~ ^[0-9a-f]{64}$ ]] || para "la imagen no da FsManifiesto o HuellaImagen"
di "  $(valor imagen listado entradas) ficheros en /app · migraciones de la imagen: huella ${HI:0:12}…"

parametros() {  # MODO (todos los valores ya validados: solo hex y sha256)
  printf '{"Modo":["%s"],"Destino":["%s"],"Digest":["%s"],"FsManifiesto":["%s"],"HuellaImagen":["%s"],' \
    "$1" "$DESTINO" "$DIGEST" "$FS" "$HI"
  printf '"ApiDigestActual":["%s"],"ClipsDigestActual":["%s"],"ComposeSha":["%s"],"EnvRestoSha":["%s"],"HuellaBase":["%s"]}' \
    "$API_ACTUAL" "$CLIPS_ACTUAL" "$COMPOSE_SHA" "$ENV_RESTO" "$HUELLA_BASE"
}

di "4/4 · Ensayo (no toca servicios) y despliegue"
hora=$(date -u +%H)
(( 10#$hora < 2 || 10#$hora >= 4 )) || para "entre las 02:00 y las 04:00 UTC no se despliega (copias nocturnas); vuelve a lanzarlo después"
correr "$DESPLEGAR" "$(parametros ensayo)" ensayo
sed 's/^/  /' "$SALIDA/ensayo.txt"
grep -q '^ENSAYO_OK' "$SALIDA/ensayo.txt" || para "el ensayo no salió bien ($ESTADO, código ${CODIGO:-?}); no se ha tocado nada"
correr "$DESPLEGAR" "$(parametros desplegar)" despliegue
sed 's/^/  /' "$SALIDA/despliegue.txt"
case ${CODIGO:-} in
  0) di "LISTO: $QUIENES corren $DIGEST." ;;
  3) di "PARADO sin cambios: la api sigue con la versión anterior y sana. Avisa al CEO con la línea PARAR de arriba." ;;
  4) di "VUELTA ATRÁS: algo no arrancó y volvió solo a la versión anterior; la base no cambió. Avisa al CEO." ;;
  6) di "VUELTA ATRÁS con la base por delante: no restaures nada; avisa al CEO, que mira huella_base." ;;
  5) di "URGENTE: la vuelta atrás no terminó bien. Avisa al CEO ya." ;;
  *) di "Resultado no reconocido ($ESTADO, código ${CODIGO:-?}). Avisa al CEO." ;;
esac
di "Detalle en $SALIDA"
exit "${CODIGO:-1}"
