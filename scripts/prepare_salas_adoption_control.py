"""Prepare the existing Onboarding Lambda and narrow managed-adoption IAM route.

AWS reads + private files only. Does not recreate retired functions, deploy,
change secrets, approve plans, or activate traffic.
"""
import argparse
import base64
import copy
import hashlib
import io
import json
from pathlib import Path
import urllib.request
import zipfile

from prepare_salas_operational_targets import ACCOUNT, REGION, template_object
from prepare_installation_control_repair import unchanged_function_dependency


ROOT = Path(__file__).resolve().parents[1]
FUNCTION = 'OnboardingSessionManagerFunction'
NAME = 'mastererp-dev-onboarding-session-manager'
STACK = 'mastererp-dev-onboarding'
ADDITIONS = {'InstallationManagedAdoptionRoute', 'InstallationManagedAdoptionPermission'}


def make_artifact(blob, platform):
    with zipfile.ZipFile(io.BytesIO(blob)) as old:
        files = {name: old.read(name) for name in old.namelist() if not name.endswith('/')
                 and '__pycache__' not in name and not name.endswith('.pyc')}
    folders = {
        'tenant_onboarding': platform / 'backend/modules/1.0-platform-base/1.1-tenant-onboarding/tenant_onboarding',
        'tenant_security': platform / 'backend/shared/tenant-security/tenant_security',
    }
    for package, folder in folders.items():
        files = {name: value for name, value in files.items() if not name.startswith(package + '/')}
        for source in folder.rglob('*'):
            if source.is_file() and source.suffix in ('.py', '.pem') and '__pycache__' not in source.parts:
                files[package + '/' + source.relative_to(folder).as_posix()] = source.read_bytes()
    files['handler.py'] = (platform /
        'backend/modules/1.0-platform-base/1.1-tenant-onboarding/lambdas/onboarding-session-manager/handler.py').read_bytes()
    if not {'psycopg/__init__.py', 'jwt/__init__.py'} <= files.keys():
        raise ValueError('Deployed dependency set does not contain the required runtime modules')
    native = [value for name, value in files.items() if name.endswith('.so')]
    if not native or any(len(value) < 20 or value[:4] != b'\x7fELF' or int.from_bytes(value[18:20], 'little') != 183 for value in native):
        raise ValueError('Reviewed ARM64 native dependencies required')
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as archive:
        for name, value in sorted(files.items()):
            entry = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, value)
    return out.getvalue()


def candidate_template(before, artifact_key):
    value = copy.deepcopy(before)
    component = json.loads((ROOT /
        'modules/1.0-platform-base/1.1-tenant-onboarding/components/installation-control.json').read_text())
    if 'InstallationControlIntegration' not in value['Resources']:
        raise ValueError('Existing installation integration must be reconciled first')
    for name in ADDITIONS:
        if name in value['Resources'] and value['Resources'][name] != component['Resources'][name]:
            raise ValueError('Managed adoption route ownership differs')
        value['Resources'][name] = copy.deepcopy(component['Resources'][name])
    function = value['Resources'][FUNCTION]
    if function['Type'] != 'AWS::Lambda::Function':
        raise ValueError('Existing native function required; do not assemble/recreate retired Lambdas')
    function['Properties']['Code']['S3Key'] = artifact_key
    function['Properties']['Code'].pop('S3ObjectVersion', None)
    env = function['Properties'].setdefault('Environment', {}).setdefault('Variables', {})
    if 'CONTROL_PLANE_CALLER_ROLE_ARN' not in env:
        raise ValueError('IAM control-plane repair must already be deployed')
    env.update(MANAGED_SERVICE_ACCOUNT_ID={'Ref': 'AWS::AccountId'},
               MANAGED_SERVICE_REF={'Fn::Sub': 'mastererp-${Environment}'},
               MANAGED_SERVICE_GITHUB_OWNER='eticayservicios')
    # No other resources, parameters, role policies, networking or secrets change.
    changed = {name for name in before['Resources'] if before['Resources'][name] != value['Resources'][name]}
    if changed - {FUNCTION} or set(value['Resources']) - set(before['Resources']) - ADDITIONS:
        raise ValueError('Unexpected adoption control resource changes')
    return value


def review_changes(changes, before, candidate):
    reviewed = []
    for item in changes:
        change = item['ResourceChange']
        name = change['LogicalResourceId']
        if name == FUNCTION:
            valid = (change['Action'] == 'Modify' and change.get('Replacement') == 'False'
                     and all(d.get('Target', {}).get('Name') in ('Code', 'Environment') for d in change.get('Details', [])))
        elif name in ADDITIONS:
            valid = (name not in before['Resources'] and change['Action'] == 'Add'
                     and change['ResourceType'] == candidate['Resources'][name]['Type'])
        else:
            valid = (change['Action'] == 'Modify' and change.get('Replacement') == 'False'
                     and unchanged_function_dependency(change, before, candidate))
        if not valid:
            raise ValueError('Unreviewed adoption control change: ' + name)
        reviewed.append({k: change.get(k) for k in ('Action', 'LogicalResourceId', 'ResourceType', 'Replacement')})
    return reviewed


def host_role_candidate(before):
    value = copy.deepcopy(before)
    statements = value['Resources']['InstanceRole']['Properties']['Policies']
    matches = [statement for policy in statements for statement in policy['PolicyDocument']['Statement']
               if statement.get('Sid') == 'InvokeMasterErpInstallationControl']
    if len(matches) != 1 or matches[0]['Action'] != 'execute-api:Invoke':
        raise ValueError('Expected narrow host invocation policy not found')
    resources = matches[0]['Resource']
    source = [r for r in resources if isinstance(r, dict) and r.get('Fn::Sub', '').endswith('/POST/v1/installations/*/plans')]
    if len(source) != 1:
        raise ValueError('Existing installation plan invocation grant required')
    extra = {'Fn::Sub': source[0]['Fn::Sub'].removesuffix('/plans') + '/managed-adoption'}
    if extra not in resources:
        resources.append(extra)
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', default='andrea_madriz_mastererp')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--platform-root', type=Path, default=ROOT.parent / 'mastererp-platform')
    args = parser.parse_args()
    import boto3
    session = boto3.Session(profile_name=args.profile, region_name=REGION)
    if session.client('sts').get_caller_identity()['Account'] != ACCOUNT:
        raise ValueError('Wrong AWS account')
    cf = session.client('cloudformation')
    before = template_object(cf.get_template(StackName=STACK, TemplateStage='Original')['TemplateBody'])
    stack = cf.describe_stacks(StackName=STACK)['Stacks'][0]
    result = session.client('lambda').get_function(FunctionName=NAME)
    config = result['Configuration']
    if config['Runtime'] != 'python3.12' or config['Architectures'] != ['arm64'] or config['LastUpdateStatus'] != 'Successful':
        raise ValueError('Stable Python 3.12 ARM64 Lambda required')
    try:
        with urllib.request.urlopen(result['Code']['Location'], timeout=30) as response:
            blob = response.read()
    except Exception:
        raise ValueError('Could not download the deployed dependency artifact') from None
    if base64.b64encode(hashlib.sha256(blob).digest()).decode() != config['CodeSha256']:
        raise ValueError('Deployed artifact hash differs')
    artifact = make_artifact(blob, args.platform_root)
    digest = hashlib.sha256(artifact).hexdigest()
    key = 'mastererp/dev/onboarding/managed-adoption/' + digest + '.zip'
    candidate = candidate_template(before, key)
    code = candidate['Resources'][FUNCTION]['Properties']['Code']
    parameters = {p['ParameterKey']: p['ParameterValue'] for p in stack['Parameters']}
    bucket = code['S3Bucket']
    if isinstance(bucket, dict):
        bucket = parameters.get(bucket.get('Ref'))
    if not isinstance(bucket, str) or not bucket or bucket == '****':
        raise ValueError('Existing artifact bucket could not be resolved')
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    (args.output / 'artifact.zip').write_bytes(artifact)
    (args.output / 'before.json').write_text(json.dumps(before, indent=2))
    (args.output / 'template.json').write_text(json.dumps(candidate, indent=2))
    (args.output / 'parameters.json').write_text(json.dumps([
        {'ParameterKey': p['ParameterKey'], 'UsePreviousValue': True} for p in stack['Parameters']], indent=2))
    host_stack = 'uonify-dev-backend'
    host_before = template_object(cf.get_template(StackName=host_stack, TemplateStage='Original')['TemplateBody'])
    host_candidate = host_role_candidate(host_before)
    (args.output / 'host-before.json').write_text(json.dumps(host_before, indent=2))
    (args.output / 'host-template.json').write_text(json.dumps(host_candidate, indent=2))
    host = cf.describe_stacks(StackName=host_stack)['Stacks'][0]
    (args.output / 'host-parameters.json').write_text(json.dumps([
        {'ParameterKey': p['ParameterKey'], 'UsePreviousValue': True} for p in host.get('Parameters', [])], indent=2))
    signer_path = 'modules/0-uonify/0.2-app/host/control/uonify-control-signer.py'
    signer = (ROOT / signer_path).read_bytes()
    added_route = b"    rf'POST /v1/installations/{UUID}/managed-adoption',\n"
    if signer.count(added_route) != 1:
        raise ValueError('Expected exactly one managed-adoption signer addition')
    previous_signer = signer.replace(added_route, b'')
    old_hash, new_hash = hashlib.sha256(previous_signer).hexdigest(), hashlib.sha256(signer).hexdigest()
    instance = cf.describe_stack_resource(StackName=host_stack, LogicalResourceId='HostInstance')['StackResourceDetail']['PhysicalResourceId']
    script = '\n'.join([
        'set -euo pipefail', 'path=/usr/local/libexec/uonify-control-signer.py',
        'actual=$(sha256sum "$path" | cut -d " " -f 1)',
        f'test "$actual" = "{old_hash}" || test "$actual" = "{new_hash}"',
        'tmp=$(mktemp /tmp/uonify-control-signer.XXXXXX)', 'trap \'rm -f "$tmp"\' EXIT',
        "printf '%s' '" + base64.b64encode(signer).decode() + "' | base64 -d > \"$tmp\"",
        "python3 -c 'import pathlib,sys;compile(pathlib.Path(sys.argv[1]).read_bytes(),sys.argv[1],\"exec\")' \"$tmp\"",
        'install -o root -g root -m 0750 "$tmp" "$path"',
        'systemctl restart uonify-control-signer.service', 'systemctl is-active uonify-control-signer.service'])
    (args.output / 'host-signer-command.json').write_text(json.dumps({
        'DocumentName': 'AWS-RunShellScript', 'InstanceIds': [instance], 'TimeoutSeconds': 60,
        'Comment': 'Publish reviewed managed-adoption signer route only',
        'Parameters': {'commands': ["bash <<'SALAS_SIGNER'\n" + script + '\nSALAS_SIGNER']}}))
    plan = {'schema_version': 'salas-adoption-control-plan-v1', 'status': 'PREPARED_NOT_EXECUTED',
        'stack': STACK, 'function_revision': config['RevisionId'], 'previous_code_sha256': config['CodeSha256'],
        'artifact_bucket': bucket, 'artifact_key': key, 'artifact_sha256': digest,
        'host_stack': host_stack, 'signer_sha256': new_hash, 'previous_signer_sha256': old_hash,
        'runtime_activation': False}
    (args.output / 'plan.json').write_text(json.dumps(plan, indent=2))
    print(json.dumps({'status': plan['status'], 'directory': str(args.output), 'runtime_activation': False}))


if __name__ == '__main__':
    main()
