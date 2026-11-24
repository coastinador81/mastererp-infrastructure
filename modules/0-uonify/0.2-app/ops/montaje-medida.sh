#!/usr/bin/env bash
# Uonify DEV · piezas AWS del motor de montaje (F2) desde el Mac del dueño, con su usuario IAM
# (D-DESPLIEGUE-DESDE-MAC-20261124 y D-MONTAJE-F2-ARRANQUE-20261124).
# Uso:  bash montaje-medida.sh                    límite, rol de la CI y piezas, sin cambiar la imagen
#       bash montaje-medida.sh sha256:<digest>    además crea la función de pruebas con esa imagen
#                                                 (el digest del resumen del run) o se la cambia si
#                                                 es otro digest que la vez anterior. Con el mismo,
#                                                 CloudFormation no ve cambios y no deshace lo que
#                                                 haya cambiado la CI: lo avisa y acaba en LISTO.
# Pasos, cada uno con un change set que solo se ejecuta si no borra ni reemplaza nada:
#   1) la cuenta tiene que ser 277352717693 (región eu-west-1);
#   2) uonify-dev-ops-base (ops/base.yml): el límite uonify-dev-limite admite el rol nuevo;
#   3) uonify-dev-ops-ci (ops/ci.yml), con --role-arn de uonify-dev-cfn, como se creó: el rol
#      uonify-dev-gha-montaje;
#   4) uonify-dev-recursos (resources.yml): repo del motor, cubo de medida, grupo de logs, rol de
#      ejecución, red privada sin salida con su filtro DNS y, con digest, la función
#      uonify-dev-montaje-medida.
# Con función, espera a que Lambda acabe lo que esté aplicando (meterla en la red tarda minutos) y
# exige Successful, con Active o Inactive, y que esté en su red (salida RedDeLaFuncion). Si el
# change set toca la red, avisa de que Lambda tarda hasta 20 min en borrar sus ENI cuando se quita.
# Conserva los parámetros (UsePreviousValue) y las etiquetas de cada stack: sin digest, la imagen
# de la función sigue como esté. No crea uonify-dev-ops-base ni -ci (son de F1.1) y no toca la base
# de datos ni la EC2. Si un stack nuevo falla al crearse (ROLLBACK_COMPLETE), lista lo que quedó,
# borra el stack vacío y para. Todo queda en ~/uonify-despliegues/<fecha>/. Sale con 0 y LISTO o
# con 1 y PARADO.
# Compatible con el bash 3.2 de macOS.
set -euo pipefail
export AWS_PAGER='' AWS_REGION=eu-west-1 AWS_DEFAULT_REGION=eu-west-1
readonly CUENTA=277352717693 BASE=uonify-dev-ops-base CI=uonify-dev-ops-ci RECURSOS=uonify-dev-recursos
readonly ROL_CFN=arn:aws:iam::277352717693:role/uonify-dev-cfn FUNCION=uonify-dev-montaje-medida
readonly REPO=uonify-dev-montaje/motor
AQUI=$(cd "$(dirname "$0")" && pwd)
APP=$(dirname "$AQUI")
SALIDA=

di() { printf '%s\n' "$*"; [[ -z $SALIDA ]] || printf '%s\n' "$*" >>"$SALIDA/resumen.txt"; }
para() { di "PARADO: $*"; [[ -z $SALIDA ]] || di "Detalle en $SALIDA"; exit 1; }
uso() { di "Uso: bash montaje-medida.sh [sha256:<digest>]"; para "$1"; }

DIGEST=
case $# in
  0) ;;
  1) [[ $1 =~ ^sha256:[0-9a-f]{64}$ ]] || uso "argumento no válido: $1"; DIGEST=$1 ;;
  *) uso "sobran argumentos: solo se admite un digest" ;;
esac

# JSON con python3 -I, como desplegar-dev.sh. Lee las salidas que el guion guarda en $SALIDA.
read -r -d '' PY <<'FIN' || true
import json, sys

def leer(ruta):
    try:
        with open(ruta) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}

def pila(ruta):
    return (leer(ruta).get("Stacks") or [{}])[0]

orden, a = sys.argv[1], sys.argv[2:]
if orden == "estado":
    print(pila(a[0]).get("StackStatus", "NO_EXISTE"))
elif orden == "rol":
    print(pila(a[0]).get("RoleARN", ""))
elif orden == "salida":
    print(next((o.get("OutputValue", "") for o in pila(a[0]).get("Outputs", []) if o.get("OutputKey") == a[1]), ""))
elif orden == "parametro":
    print(next((p.get("ParameterValue", "") for p in pila(a[0]).get("Parameters", []) if p.get("ParameterKey") == a[1]), ""))
elif orden == "parametros":  # RESUMEN_PLANTILLA PILA [CLAVE=VALOR...]: el nuevo o UsePreviousValue
    claves = [p["ParameterKey"] for p in leer(a[0]).get("Parameters", [])]
    previas = set(p["ParameterKey"] for p in pila(a[1]).get("Parameters", []))
    nuevos = dict(x.split("=", 1) for x in a[2:])
    sobran = sorted(set(nuevos) - set(claves))
    if sobran:
        sys.exit("la plantilla no tiene el parámetro " + ", ".join(sobran))
    print(json.dumps([{"ParameterKey": k, "ParameterValue": nuevos[k]} if k in nuevos
                      else {"ParameterKey": k, "UsePreviousValue": True}
                      for k in claves if k in nuevos or k in previas]))
elif orden == "etiquetas":  # las del stack o, si es nuevo, las 3 de siempre
    print(json.dumps(pila(a[0]).get("Tags") or [{"Key": "Project", "Value": "uonify"},
          {"Key": "Env", "Value": "dev"}, {"Key": "ManagedBy", "Value": "cloudformation"}]))
elif orden == "cambios":  # una línea por cambio; sale con 3 si borra o reemplaza algo
    cambios, peligro = leer(a[0]).get("Changes", []), False
    for c in cambios:
        r = c.get("ResourceChange", {})
        accion, repl = r.get("Action", "?"), r.get("Replacement") or ""
        peligro = peligro or accion == "Remove" or repl in ("True", "Conditional")
        print("%s %s (%s)%s" % (accion, r.get("LogicalResourceId"), r.get("ResourceType"),
                                " reemplazo=" + repl if repl else ""))
    if not cambios:
        print("ningún recurso cambia")
    sys.exit(3 if peligro else 0)
elif orden == "motivo":
    print(leer(a[0]).get("StatusReason", ""))
elif orden == "fallos":  # de los eventos recientes, los *_FAILED, del más antiguo al más nuevo
    for e in reversed(leer(a[0]).get("StackEvents", [])):
        if e.get("ResourceStatus", "").endswith("_FAILED"):
            print("%s %s: %s" % (e.get("LogicalResourceId"), e.get("ResourceStatus"), e.get("ResourceStatusReason", "")))
elif orden == "recursos":
    for r in leer(a[0]).get("StackResourceSummaries", []):
        print("%s (%s) %s %s" % (r.get("LogicalResourceId"), r.get("ResourceType"), r.get("ResourceStatus"),
                                 r.get("PhysicalResourceId") or "-"))
elif orden == "funcion":  # estado, última actualización, imagen y VPC («-» si no tiene)
    f = leer(a[0])
    c = f.get("Configuration", {})
    print("%s %s %s %s" % (c.get("State", "?"), c.get("LastUpdateStatus", "?"), f.get("Code", {}).get("ResolvedImageUri", "?"),
                           (c.get("VpcConfig") or {}).get("VpcId") or "-"))
elif orden == "red":  # «quita» si el change set borra piezas de red o del filtro DNS; «toca» si cambia una VpcConfig
    quita = toca = False
    for c in leer(a[0]).get("Changes", []):
        r = c.get("ResourceChange", {})
        quita = quita or (r.get("Action") == "Remove" and
                          r.get("ResourceType", "").startswith(("AWS::EC2::", "AWS::Route53Resolver::")))
        toca = toca or (r.get("ResourceType") == "AWS::Lambda::Function" and
                        any((d.get("Target") or {}).get("Name") == "VpcConfig" for d in r.get("Details") or []))
    print("quita" if quita else "toca" if toca else "")
FIN
py() { python3 -I -c "$PY" "$@"; }
lineas() { while IFS= read -r l; do di "    $l"; done; }

leer_pila() {  # STACK FICHERO: describe-stacks en FICHERO ({} si el stack no existe)
  if ! aws cloudformation describe-stacks --stack-name "$1" --output json >"$2" 2>"$2.error"; then
    grep -q 'does not exist' "$2.error" || para "no se pudo leer el stack $1: $(head -c 300 "$2.error")"
    echo '{}' >"$2"
  fi
}

eventos() {  # STACK: los motivos de sus fallos recientes
  aws cloudformation describe-stack-events --stack-name "$1" --max-items 60 --output json \
    >"$SALIDA/$1.eventos.json" 2>/dev/null || return 0
  py fallos "$SALIDA/$1.eventos.json" | lineas
}

a_medias() {  # STACK en ROLLBACK_COMPLETE: su creación falló; lista lo que quedó, borra el stack vacío y para
  local f="$SALIDA/$1"
  di "  $1 está en ROLLBACK_COMPLETE: su creación falló y CloudFormation la deshizo. Motivos:"
  eventos "$1"
  aws cloudformation list-stack-resources --stack-name "$1" --output json >"$f.recursos.json" 2>/dev/null \
    || echo '{}' >"$f.recursos.json"
  di "  Lo que quedó (DELETE_SKIPPED sigue en la cuenta y su nombre chocaría al repetir):"
  py recursos "$f.recursos.json" | lineas
  aws cloudformation delete-stack --stack-name "$1" 2>"$f.error" || para "no se pudo borrar el stack vacío $1"
  aws cloudformation wait stack-delete-complete --stack-name "$1" 2>"$f.error" \
    || para "el stack vacío $1 no terminó de borrarse"
  para "$1 había fallado al crearse; el stack vacío ya está borrado. Avisa al CEO con este detalle y, cuando lo arregle, vuelve a lanzar el mismo comando."
}

aviso_red() {  # el change set quita piezas de la red o cambia la VpcConfig de la función
  di "  aviso: este cambio toca la red de la función. Si algún día se quita, Lambda tarda hasta 20 min en"
  di "         borrar sus ENI, y lo hace con el rol de ejecución: primero se saca la función de la VPC y, cuando"
  di "         no quede ninguna ENI de Lambda en ella, se quitan el filtro DNS, subredes, grupo y la sentencia de"
  di "         red del rol (README de 0.2-app, «Red privada sin salida»)."
}

leer_funcion() {  # f_estado, f_ultima, f_imagen y f_vpc de la función, según Lambda
  aws lambda get-function --function-name "$FUNCION" --output json >"$SALIDA/funcion.json" 2>"$SALIDA/funcion.error" \
    || para "no se puede leer la función $FUNCION"
  read -r f_estado f_ultima f_imagen f_vpc <<<"$(py funcion "$SALIDA/funcion.json")"
}

esperar_funcion() {  # mientras Lambda aplica el cambio (Pending o InProgress): cada 10 s, unos 20 min como mucho
  local n=0
  while [[ $f_estado == Pending || $f_ultima == InProgress ]]; do
    [[ $n -gt 0 ]] || di "  $FUNCION: $f_estado/$f_ultima; se espera a que Lambda acabe (con la red puede tardar varios minutos)"
    n=$((n + 1))
    [[ $n -le 120 ]] || para "la función sigue $f_estado/$f_ultima tras 20 minutos de espera. Avisa al CEO."
    sleep 10
    leer_funcion
  done
}

aplicar() {  # STACK PLANTILLA ROL|- [CLAVE=VALOR...]
  local pila=$1 plantilla=$2 rol=$3 f="$SALIDA/$1" tipo estado cs sha motivo espera previo red
  local -a extra=()
  shift 3
  leer_pila "$pila" "$f.antes.json"
  estado=$(py estado "$f.antes.json")
  case $estado in
    CREATE_COMPLETE | UPDATE_COMPLETE | UPDATE_ROLLBACK_COMPLETE | IMPORT_COMPLETE | IMPORT_ROLLBACK_COMPLETE) tipo=UPDATE ;;
    NO_EXISTE | REVIEW_IN_PROGRESS) tipo=CREATE ;;
    *) [[ $estado == ROLLBACK_COMPLETE && $pila == "$RECURSOS" ]] && a_medias "$pila"
       para "$pila está en $estado; no se toca. Avisa al CEO." ;;
  esac
  [[ $tipo == UPDATE || $pila == "$RECURSOS" ]] || para "$pila no existe y este guion no lo crea (es de F1.1). Avisa al CEO."
  if [[ $rol != - ]]; then
    [[ $(py rol "$f.antes.json") == "$rol" ]] || para "$pila no tiene el rol de servicio $rol. Avisa al CEO."
    extra=(--role-arn "$rol")
  fi
  aws cloudformation get-template-summary --template-body "file://$plantilla" --output json >"$f.plantilla.json" \
    2>"$f.error" || para "CloudFormation no acepta $(basename "$plantilla"): $(head -c 300 "$f.error")"
  previo="$f.antes.json"
  [[ $tipo == UPDATE ]] || previo=/dev/null  # un CREATE no admite UsePreviousValue
  py parametros "$f.plantilla.json" "$previo" "$@" >"$f.parametros.json" 2>"$f.error" \
    || para "parámetros de $pila: $(head -c 300 "$f.error")"
  py etiquetas "$f.antes.json" >"$f.etiquetas.json"
  sha=$(shasum -a 256 "$plantilla" | cut -c1-64)
  cs=montaje-$(date -u +%Y%m%dT%H%M%SZ)
  di "  $pila: change set $cs ($tipo, $(basename "$plantilla") sha256 ${sha:0:12}…)"
  aws cloudformation create-change-set --stack-name "$pila" --change-set-name "$cs" --change-set-type "$tipo" \
    --template-body "file://$plantilla" --parameters "file://$f.parametros.json" --tags "file://$f.etiquetas.json" \
    --capabilities CAPABILITY_NAMED_IAM --description "montaje-medida.sh $(basename "$plantilla") sha256 $sha" \
    ${extra[@]+"${extra[@]}"} --output json >"$f.change-set.json" 2>"$f.error" \
    || para "no se pudo crear el change set de $pila: $(head -c 300 "$f.error")"
  if ! aws cloudformation wait change-set-create-complete --stack-name "$pila" --change-set-name "$cs" 2>"$f.error"; then
    aws cloudformation describe-change-set --stack-name "$pila" --change-set-name "$cs" --output json \
      >"$f.cambios.json" 2>/dev/null || echo '{}' >"$f.cambios.json"
    motivo=$(py motivo "$f.cambios.json")
    case $motivo in
      *"didn't contain changes"* | *"No updates are to be performed"*)
        aws cloudformation delete-change-set --stack-name "$pila" --change-set-name "$cs" >/dev/null 2>&1 || true
        di "  $pila: sin cambios"
        return 0 ;;
    esac
    para "el change set de $pila no se pudo preparar: ${motivo:-sin motivo}"
  fi
  aws cloudformation describe-change-set --stack-name "$pila" --change-set-name "$cs" --output json >"$f.cambios.json" \
    2>"$f.error" || para "no se pudo leer el change set $cs de $pila, que queda sin ejecutar: $(head -c 300 "$f.error")"
  red=$(py red "$f.cambios.json")
  if ! py cambios "$f.cambios.json" >"$f.cambios.txt"; then
    lineas <"$f.cambios.txt"
    [[ -z $red ]] || aviso_red
    para "el change set $cs de $pila borra o reemplaza algo y no se ha ejecutado. Avisa al CEO."
  fi
  lineas <"$f.cambios.txt"
  [[ -z $red ]] || aviso_red
  aws cloudformation execute-change-set --stack-name "$pila" --change-set-name "$cs" 2>"$f.error" \
    || para "no se pudo ejecutar el change set de $pila: $(head -c 300 "$f.error")"
  espera=stack-update-complete
  [[ $tipo == UPDATE ]] || espera=stack-create-complete
  if ! aws cloudformation wait "$espera" --stack-name "$pila" 2>"$f.error"; then
    leer_pila "$pila" "$f.despues.json"
    estado=$(py estado "$f.despues.json")
    [[ $estado != ROLLBACK_COMPLETE ]] || a_medias "$pila"
    di "  Motivos:"
    eventos "$pila"
    [[ $estado != UPDATE_ROLLBACK_COMPLETE ]] || para "$pila no se aplicó; CloudFormation volvió atrás solo y sigue como antes. Avisa al CEO."
    para "$pila no se aplicó y quedó en $estado. Avisa al CEO."
  fi
  if [[ $tipo == CREATE ]]; then
    aws cloudformation update-termination-protection --enable-termination-protection --stack-name "$pila" >/dev/null \
      || di "  aviso: no se pudo activar la protección contra borrado de $pila"
  fi
  di "  $pila: aplicado"
}

SALIDA="$HOME/uonify-despliegues/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$SALIDA"
di "Uonify · piezas del motor de montaje (F2)${DIGEST:+, función con $DIGEST}"

di "1/4 · Cuenta"
cuenta=$(aws sts get-caller-identity --query Account --output text 2>"$SALIDA/sts.error") \
  || para "el CLI de AWS no responde con tu usuario"
[[ $cuenta == "$CUENTA" ]] || para "estás en la cuenta $cuenta, no en $CUENTA"
di "  $cuenta, eu-west-1"

di "2/4 · Límite uonify-dev-limite ($BASE)"
aplicar "$BASE" "$AQUI/base.yml" -
di "3/4 · Rol de la CI uonify-dev-gha-montaje ($CI, con el rol de servicio uonify-dev-cfn)"
aplicar "$CI" "$AQUI/ci.yml" "$ROL_CFN"
if [[ -n $DIGEST ]]; then
  di "4/4 · Piezas del motor, su red y función de pruebas ($RECURSOS)"
  aplicar "$RECURSOS" "$APP/resources.yml" - "MotorDigest=$DIGEST"
else
  di "4/4 · Piezas del motor y su red ($RECURSOS), sin cambiar la imagen de la función"
  aplicar "$RECURSOS" "$APP/resources.yml" -
fi

leer_pila "$CI" "$SALIDA/$CI.despues.json"
leer_pila "$RECURSOS" "$SALIDA/$RECURSOS.despues.json"
ROL=$(py salida "$SALIDA/$CI.despues.json" RolMontajeArn)
URI=$(py salida "$SALIDA/$RECURSOS.despues.json" RepoMotorUri)
CUBO=$(py salida "$SALIDA/$RECURSOS.despues.json" CuboMedidaNombre)
[[ -n $ROL && -n $URI && -n $CUBO ]] || para "los stacks no devuelven el rol, el repo o el cubo"
FUNC=
RED=
if [[ -n $(py salida "$SALIDA/$RECURSOS.despues.json" FuncionMedidaArn) ]]; then
  RED=$(py salida "$SALIDA/$RECURSOS.despues.json" RedDeLaFuncion)
  leer_funcion
  # Lambda puede seguir aplicando un cambio (de este change set, como meterla en la red, o de la CI)
  # cuando CloudFormation ya ha acabado: se espera siempre a que termine (Pending o InProgress).
  esperar_funcion
  FUNC="$FUNCION $f_estado ($f_ultima) con ${f_imagen##*@}"
  if [[ -n $DIGEST && $DIGEST != "$(py parametro "$SALIDA/$RECURSOS.antes.json" MotorDigest)" ]]; then
    # Este change set creó la función o le cambió la imagen: tiene que haber quedado con ese digest.
    [[ $f_estado == Active && $f_ultima == Successful && $f_imagen == *"@$DIGEST" ]] \
      || para "la función está $f_estado/$f_ultima con ${f_imagen##*@}; se esperaba Active con $DIGEST. Avisa al CEO."
  else
    # Siempre, aunque esta vuelta no la toque: Successful, y Active o Inactive. Con Failed, Lambda
    # sigue invocando con la configuración anterior (quizá fuera de la red), aunque GetFunction
    # enseñe la pedida, y la comprobación de red de abajo no lo vería.
    [[ $f_ultima == Successful && ( $f_estado == Active || $f_estado == Inactive ) ]] \
      || para "la función está $f_estado/$f_ultima; se esperaba Active (Successful). Con Failed, Lambda sigue con la configuración anterior. Avisa al CEO."
    [[ $f_estado == Active ]] \
      || di "  aviso: la función está Inactive (Lambda suelta sus ENI tras 14 días sin uso); el primer «ping» de la CI la despierta."
    if [[ -n $DIGEST && $f_imagen != *"@$DIGEST" ]]; then
      # Mismo digest que la vez anterior: CloudFormation no ve cambios ni corrige lo que cambió la CI.
      di "  aviso: la función corre ${f_imagen##*@}, no $DIGEST (la habrá cambiado la CI). Con el mismo digest, CloudFormation no la devuelve; no es un fallo."
    fi
  fi
  # Decisión (c): la función de pruebas corre en la red privada sin salida. Si no está en ella (la
  # habrán sacado fuera de CloudFormation, que no lo ve), su proceso hijo tendría red.
  [[ -z $RED || $f_vpc == "$RED" ]] \
    || para "la función no está en su red privada (VPC $f_vpc; se esperaba $RED): su proceso hijo tendría red. Avisa al CEO."
  if [[ -n $DIGEST ]]; then
    # La sentencia que Lambda añadió al repo al crear la función (24-11) va declarada tal cual en
    # resources.yml (RepositoryPolicyText). El aviso sale haya la política que haya; que la compare
    # con la declarada queda para un PR aparte.
    if aws ecr get-repository-policy --repository-name "$REPO" --output json >"$SALIDA/politica-repo.json" \
        2>"$SALIDA/politica-repo.error"; then
      di "  aviso: Lambda puso una política en $REPO (guardada en politica-repo.json); pásasela al CEO"
    elif grep -q RepositoryPolicyNotFoundException "$SALIDA/politica-repo.error"; then
      di "  $REPO sigue sin política: Lambda lee la imagen con el rol de ejecución"
    else
      di "  aviso: no se pudo leer la política de $REPO"
    fi
  fi
fi

di "LISTO: piezas del motor de montaje aplicadas."
di "  repo:          $URI"
di "  cubo:          $CUBO"
di "  rol de la CI:  $ROL"
[[ -z $FUNC ]] || di "  función:       $FUNC"
[[ -z $RED ]] || di "  red:           $RED, privada: sin ruta a internet y el DNS solo resuelve S3"
di "Detalle en $SALIDA"
