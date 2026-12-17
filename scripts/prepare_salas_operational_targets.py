"""Prepare reviewed CF changes for the canonical Salas binding; never activate it.

Default: AWS reads and private local plan files only. Never activates runtime.
"""
import argparse
import base64
import copy
import hashlib
import io
import json
from pathlib import Path
import urllib.request
from uuid import UUID
import zipfile


ACCOUNT, REGION = '277352717693', 'us-west-1'
TENANT = '672a0493-5912-4a0d-8059-476f3289d631'
COMPANY = '8eea4288-9bfb-4968-87a4-b04ccc4203c4'
TABLE = 'mastererp-dev-salascorreia-staging-20261216-operations'
TABLE_ARN = f'arn:aws:dynamodb:{REGION}:{ACCOUNT}:table/{TABLE}'
INSTALLATION = '370b61df-bb92-433f-b002-2a0b112d1584'
MODULES = {
    'ecommerce': ('2.3-ecommerce/2.3.2-stores', 'ecommerce_api'),
    'orders': ('2.3-ecommerce/2.3.1-orders', 'orders_api'),
    'inventory': ('2.1-inventory/2.1.1-inventory', 'inventory_api'),
    'nodes': ('2.1-inventory/2.1.2-nodes', 'nodes_api'),
    'preparation': ('2.1-inventory/2.1.3-preparation', 'preparation_api'),
    'products': ('2.3-ecommerce/2.3.4-catalog/2.3.4.1-products', 'products_api'),
    'categories': ('2.3-ecommerce/2.3.4-catalog/2.3.4.2-categories', 'categories_api'),
    'attributes': ('2.3-ecommerce/2.3.4-catalog/2.3.4.3-attributes', 'attributes_api'),
    'brands': ('2.3-ecommerce/2.3.4-catalog/2.3.4.4-brands', 'brands_api'),
    'routes': ('2.10-transport/2.10.5-routes', 'routes_api'),
    'drivers': ('2.10-transport/2.10.1-drivers', 'drivers_api'),
    'delivery-methods': ('2.10-transport/2.10.6-delivery-methods', 'delivery_methods_api'),
    'nexus-authority': ('0-uonify/0.3-nexus', 'nexus_api'),
}


def target_from_context(context):
    if (context.get('read_only') is not True or context.get('status') != 'succeeded'
            or context.get('tenant_id') != TENANT or context.get('company_id') != COMPANY
            or context.get('companies_in_tenant') != 1):
        raise ValueError('Canonical Salas scope is not verified')
    bindings = context.get('bindings', [])
    if len(bindings) != 1:
        raise ValueError('Exactly one canonical Salas binding is required; do not invent resource IDs')
    binding = bindings[0]
    if (binding['installation_id'] != INSTALLATION or binding['profile'] != 'STANDARD_SERVERLESS'
            or binding['environment'] != 'DEV' or binding['region'] != REGION
            or binding['binding_status'] not in ('PLANNED', 'ACTIVE')
            or binding['resource_ref'] != 'salascorreia-staging-20261216'):
        raise ValueError('Binding is outside the approved Salas target')
    UUID(binding['resource_set_id'])
    version = binding['binding_version']
    if type(version) is not int or version < 1:
        raise ValueError('Invalid canonical binding version')
    # complete_adoption increments a PLANNED binding once, in the SQL transaction.
    return {'tenant_id': TENANT, 'resource_set_id': binding['resource_set_id'],
            'resource_ref': binding['resource_ref'],
            'binding_version': version + (binding['binding_status'] == 'PLANNED'), 'table_arn': TABLE_ARN}


def candidate_template(original, functions, target, collation):
    candidate = copy.deepcopy(original)
    values = {'StandardEnvironment': 'DEV', 'StandardStorageProtocol': 'standard-journal-v1'}
    registries = []
    for logical, config in functions.items():
        if config['FunctionName'].removeprefix('mastererp-dev-') not in MODULES:
            raise ValueError('Unreviewed operational consumer')
        registry = json.loads(config.get('Environment', {}).get('Variables', {}).get('STANDARD_OPERATIONAL_TARGETS', '{}'))
        if not isinstance(registry, dict):
            raise ValueError('Invalid deployed operational registry')
        registry[COMPANY] = target
        registries.append(registry)
    if not registries or any(registry != registries[0] for registry in registries):
        raise ValueError('Consumers have different registries; preserve and review their scopes separately')
    values['StandardOperationalTargets'] = json.dumps(registries[0], sort_keys=True, separators=(',', ':'))
    for logical, config in functions.items():
        resource = candidate['Resources'][logical]
        if resource['Type'] != 'AWS::Lambda::Function':
            raise ValueError('Function ownership differs')
        env = resource['Properties'].setdefault('Environment', {}).setdefault('Variables', {})
        env.update(STANDARD_OPERATIONAL_TARGETS={'Ref': 'StandardOperationalTargets'},
                   STANDARD_AWS_ACCOUNT_ID={'Ref': 'AWS::AccountId'},
                   STANDARD_ENVIRONMENT={'Ref': 'StandardEnvironment'},
                   STANDARD_STORAGE_PROTOCOL={'Ref': 'StandardStorageProtocol'})
        if config['FunctionName'] != 'mastererp-dev-nexus-authority':
            if not collation or not isinstance(collation, str):
                raise ValueError('Source database collation is required')
            values['StandardSourceCollation'] = collation
            env['STANDARD_SOURCE_COLLATION'] = {'Ref': 'StandardSourceCollation'}
    parameters = candidate.setdefault('Parameters', {})
    for name in values:
        parameters.setdefault(name, {'Type': 'String', 'Default': 'direct-v1' if name == 'StandardStorageProtocol' else '{}'
                                     if name == 'StandardOperationalTargets' else 'DEV' if name == 'StandardEnvironment' else ''})
        if parameters[name]['Type'] != 'String':
            raise ValueError('Unexpected operational parameter type')
    return candidate, values


def verify_artifact(blob, config, platform, suffix):
    if base64.b64encode(hashlib.sha256(blob).digest()).decode() != config['CodeSha256']:
        raise ValueError('Downloaded artifact hash differs from Lambda')
    module, package = MODULES[suffix]
    folders = {'standard_serverless': platform / 'backend/shared/standard-serverless/standard_serverless',
               package: platform / 'backend/modules' / module / package}
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        for prefix, folder in folders.items():
            for source in folder.glob('*.py'):
                name = f'{prefix}/{source.name}'
                if name not in archive.namelist() or archive.read(name) != source.read_bytes():
                    raise ValueError(f'{config["FunctionName"]}: publish reviewed source first ({name})')


def template_object(value):
    if isinstance(value, dict):
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        import yaml
        from deploy_integrated_frontend import Loader
        return yaml.load(value, Loader=Loader)


def prepare(session, output, platform):
    if session.client('sts').get_caller_identity()['Account'] != ACCOUNT:
        raise ValueError('Wrong AWS account')
    client, cf = session.client('lambda'), session.client('cloudformation')
    response = client.invoke(FunctionName='mastererp-dev-database-migrator', InvocationType='RequestResponse',
        Payload=json.dumps({'action': 'inspect_storefront_runtime_context', 'domain': 'salascorreia.pt',
                            'expected_tenant_id': TENANT}).encode())
    context = json.loads(response['Payload'].read())
    if response.get('FunctionError'):
        raise ValueError('Canonical context inspection failed')
    target = target_from_context(context)
    ddb = session.client('dynamodb')
    partition = f'TENANT#{TENANT}#COMPANY#{COMPANY}'
    marker = ddb.get_item(TableName=TABLE, ConsistentRead=True,
        Key={'PK': {'S': partition}, 'SK': {'S': 'MIGRATION#MANIFEST'}}).get('Item', {})
    if marker.get('status', {}).get('S') != 'VERIFIED':
        raise ValueError('The imported snapshot has not been reconciled and VERIFIED')
    runtime = ddb.get_item(TableName=TABLE, ConsistentRead=True,
        Key={'PK': {'S': partition}, 'SK': {'S': 'RUNTIME#STATE'}}).get('Item')
    if runtime and (runtime.get('storage_protocol', {}).get('S') != 'standard-journal-v1'
                    or runtime.get('resource_set_id', {}).get('S') != target['resource_set_id']
                    or runtime.get('binding_version', {}).get('N') != str(target['binding_version'])):
        raise ValueError('An existing runtime requires a separate protocol/version migration; never reset its journal')
    grouped, roles = {}, set()
    for suffix in MODULES:
        name = 'mastererp-dev-' + suffix
        result = client.get_function(FunctionName=name)
        config = result['Configuration']
        if config['State'] != 'Active' or config['LastUpdateStatus'] != 'Successful':
            raise ValueError(name + ': function is not stable')
        try:
            with urllib.request.urlopen(result['Code']['Location'], timeout=30) as response:
                artifact = response.read()
        except Exception:
            raise ValueError(name + ': artifact could not be downloaded') from None
        verify_artifact(artifact, config, platform, suffix)
        owners = cf.describe_stack_resources(PhysicalResourceId=name)['StackResources']
        owned = [r for r in owners if r.get('PhysicalResourceId') == name and r['ResourceType'] == 'AWS::Lambda::Function']
        if len(owned) != 1:
            raise ValueError(name + ': exactly one CloudFormation owner is required')
        owner = owned[0]
        grouped.setdefault(owner['StackName'], {})[owner['LogicalResourceId']] = config
        role = config['Role']
        if not role.startswith(f'arn:aws:iam::{ACCOUNT}:role/'):
            raise ValueError('Cross-account operational role')
        roles.add(role.rsplit('/', 1)[-1])
    plans = []
    policy_stack = 'mastererp-dev-salascorreia-standard-staging'
    policy_before = template_object(cf.get_template(StackName=policy_stack, TemplateStage='Original')['TemplateBody'])
    policy_owner = json.loads((Path(__file__).resolve().parents[1] /
        'modules/1.0-platform-base/1.1-tenant-onboarding/standard-serverless/resources.yml').read_text())
    if (policy_before['Resources']['OperationalAccessPolicy']['Properties']['PolicyDocument']
            != policy_owner['Resources']['OperationalAccessPolicy']['Properties']['PolicyDocument']):
        raise ValueError('Review the deployed table policy scope before changing its role list')
    policy_current = cf.describe_stacks(StackName=policy_stack)['Stacks'][0]['Parameters']
    policy_values = {p['ParameterKey']: p['ParameterValue'] for p in policy_current}
    if (policy_values.get('TenantId') != TENANT or policy_values.get('CompanyId') != COMPANY
            or policy_values.get('ResourceSetRef') != target['resource_ref']):
        raise ValueError('Operational table owner has a different tenant/company/resource scope')
    preserved_roles = {r.strip() for r in policy_values.get('OperationalRoleNames', '').split(',') if r.strip()}
    policy_parameters = [{'ParameterKey': p['ParameterKey'], 'UsePreviousValue': True}
                         for p in policy_current if p['ParameterKey'] != 'OperationalRoleNames']
    policy_parameters.append({'ParameterKey': 'OperationalRoleNames', 'ParameterValue': ','.join(sorted(preserved_roles | roles))})
    policy_folder = output / policy_stack
    policy_folder.mkdir(mode=0o700)
    (policy_folder / 'before.json').write_text(json.dumps(policy_before, indent=2))
    (policy_folder / 'before-parameters.json').write_text(json.dumps(policy_current, indent=2))
    (policy_folder / 'parameters.json').write_text(json.dumps(policy_parameters, indent=2))
    (policy_folder / 'functions.json').write_text('{}')
    plans.append({'stack': policy_stack, 'functions': [], 'folder': str(policy_folder),
                  'use_previous_template': True, 'allowed_resource': 'OperationalAccessPolicy'})
    for stack, functions in grouped.items():
        original = template_object(cf.get_template(StackName=stack, TemplateStage='Original')['TemplateBody'])
        candidate, overrides = candidate_template(original, functions, target, context['database_collation'])
        current = cf.describe_stacks(StackName=stack)['Stacks'][0]['Parameters']
        parameters = [{'ParameterKey': p['ParameterKey'], 'UsePreviousValue': True}
                      for p in current if p['ParameterKey'] not in overrides]
        parameters += [{'ParameterKey': key, 'ParameterValue': value} for key, value in overrides.items()]
        folder = output / stack
        folder.mkdir(mode=0o700)
        (folder / 'before.json').write_text(json.dumps(original, indent=2))
        (folder / 'before-parameters.json').write_text(json.dumps(current, indent=2))
        (folder / 'template.json').write_text(json.dumps(candidate, indent=2))
        (folder / 'parameters.json').write_text(json.dumps(parameters, indent=2))
        (folder / 'functions.json').write_text(json.dumps({key: {'function_name': value['FunctionName'], 'revision_id': value['RevisionId'],
            'code_sha256': value['CodeSha256'], 'previous_environment': {k: v for k, v in
                value.get('Environment', {}).get('Variables', {}).items() if k.startswith('STANDARD_')}}
            for key, value in functions.items()}, indent=2))
        params = {item['ParameterKey']: item.get('ParameterValue') for item in current}
        bucket = params.get('ArtifactBucket')
        if not bucket or bucket == '****':
            raise ValueError('Explicit existing artifact bucket is required for a reviewable template upload')
        digest = hashlib.sha256((folder / 'template.json').read_bytes()).hexdigest()
        plans.append({'stack': stack, 'functions': sorted(functions), 'folder': str(folder),
            'template_sha256': digest, 'artifact_bucket': bucket,
            'template_key': f'mastererp/dev/salas-target-plans/{digest}.json'})
    frozen = {'PK': {'S': partition}, 'SK': {'S': 'RUNTIME#STATE'},
              'status': {'S': 'FROZEN'}, 'binding_version': {'N': str(target['binding_version'])},
              'resource_set_id': {'S': target['resource_set_id']}, 'storage_protocol': {'S': 'standard-journal-v1'},
              'journal_revision': {'N': '0'}}
    if runtime:
        frozen = {**copy.deepcopy(runtime), 'status': {'S': 'FROZEN'}}
    (output / 'runtime-frozen.json').write_text(json.dumps(frozen, indent=2))
    (output / 'required-role-names.json').write_text(json.dumps(sorted(roles), indent=2))
    return {'schema_version': 'salas-operational-target-plan-v1', 'read_only': True,
            'target': target, 'stacks': plans, 'runtime_activation': False,
            'note': 'Review code/role/network/locale and reconcile the source under write freeze before activation'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', default='andrea_madriz_mastererp')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--platform-root', type=Path,
                        default=Path(__file__).resolve().parents[2] / 'mastererp-platform')
    args = parser.parse_args()
    import boto3
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = prepare(boto3.Session(profile_name=args.profile, region_name=REGION), args.output, args.platform_root)
    (args.output / 'plan.json').write_text(json.dumps(report, indent=2))
    print(json.dumps({'status': 'PREPARED_NOT_EXECUTED', 'directory': str(args.output),
                      'stacks': [p['stack'] for p in report['stacks']], 'runtime_activation': False}))


if __name__ == '__main__':
    main()
