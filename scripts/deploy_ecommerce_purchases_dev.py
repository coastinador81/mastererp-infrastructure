"""Guarded DEV deploy of Ecommerce purchases (2.3.7): own Lambda stack plus the ecom-dev CloudFront /v1/ecommerce/* behavior.

Phases (each *-plan only creates a reviewable change set; nothing changes until the matching *-execute):
  stack-plan / stack-execute         mastererp-dev-ecommerce-purchases (create or code update)
  cloudfront-plan / cloudfront-execute  mastererp-dev-ecommerce-frontend (adds only /v1/ecommerce/*)
Requires Database migrations 138 and 139 (cost review) applied in DEV first. DEV only; never prod.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time
import zipfile
import boto3

ROOT = Path(__file__).resolve().parents[1]
ACCOUNT, REGION, PROFILE = '277352717693', 'us-west-1', 'mastererp-admin'
API_ID, API_NAME, API_OWNER = 'qx8nmypdhi', 'mastererp-dev-admin-api', 'mastererp-dev-onboarding'
STACK = 'mastererp-dev-ecommerce-purchases'
FUNCTION = 'mastererp-dev-ecommerce-purchases'
SOURCE_FUNCTION = 'mastererp-dev-adm-compras'  # proven pg8000 + mastererp_app configuration to mirror
FINANCE = 'mastererp-dev-finance'
FRONTEND_STACK = 'mastererp-dev-ecommerce-frontend'
TEMPLATE = ROOT / 'modules/2.3-ecommerce/2.3.7-purchases/resources.yml'
FRONTEND_TEMPLATE = ROOT / 'modules/2.3-ecommerce/resources.yml'
COST_REVIEW_ROUTE = 'POST /v1/ecommerce/purchases/orders/{order_id}/cost-review'
ROUTES = {'GET /v1/ecommerce/purchases/orders', 'GET /v1/ecommerce/purchases/orders/{order_id}',
          'PATCH /v1/ecommerce/purchases/orders/{order_id}/estado', COST_REVIEW_ROUTE}
# Resources added after the first release: on an update they may appear as Add (only these), never elsewhere.
UPDATE_ADDS = {'PurchasesCostReviewRoute': COST_REVIEW_ROUTE}
ALLOWED = {  # allowlist: logical id -> resource type
    'PurchasesLogs': 'AWS::Logs::LogGroup', 'PurchasesRole': 'AWS::IAM::Role',
    'PurchasesFunction': 'AWS::Lambda::Function', 'PurchasesIntegration': 'AWS::ApiGatewayV2::Integration',
    'PurchasesListRoute': 'AWS::ApiGatewayV2::Route', 'PurchasesDetailRoute': 'AWS::ApiGatewayV2::Route',
    'PurchasesStatusRoute': 'AWS::ApiGatewayV2::Route', 'PurchasesCostReviewRoute': 'AWS::ApiGatewayV2::Route',
    'PurchasesApiPermission': 'AWS::Lambda::Permission'}
REQUIRED_ENTRIES = {'handler.py', 'ecommerce_purchases_api/handler.py', 'tenant_security/identity_access.py',
                    'tenant_security/foundation_access.py', 'tenant_security/rds-us-west-1-bundle.pem', 'pg8000/__init__.py',
                    'scramp/__init__.py'}
BEHAVIOR = '/v1/ecommerce/*'


def clients():
    session = boto3.Session(profile_name=PROFILE, region_name=REGION)
    assert session.client('sts').get_caller_identity()['Account'] == ACCOUNT, 'Wrong AWS account'
    return {name: session.client(name) for name in ('cloudformation', 'apigatewayv2', 'lambda', 's3', 'cloudfront')}


def routes(api):
    items = [r for page in api.get_paginator('get_routes').paginate(ApiId=API_ID) for r in page['Items']]
    return {r['RouteKey']: r for r in items}


def stack_exists(cfn, name):
    try:
        status = cfn.describe_stacks(StackName=name)['Stacks'][0]['StackStatus']
    except cfn.exceptions.ClientError as error:
        if 'does not exist' in str(error):
            return None
        raise
    return status


def review_stack(plan, creating):
    reviewed = []
    for entry in plan.get('Changes', []):
        change = entry['ResourceChange']
        logical, kind, action = change['LogicalResourceId'], change['ResourceType'], change['Action']
        assert ALLOWED.get(logical) == kind, 'Resource outside allowlist: ' + logical
        expected = ('Add',) if creating else ('Add', 'Modify') if logical in UPDATE_ADDS else ('Modify',)
        assert action in expected, f'Unexpected {action} on {logical}'
        assert change.get('Replacement', 'False') == 'False', 'Replacement forbidden: ' + logical
        reviewed.append({'action': action, 'logical': logical, 'type': kind})
    return reviewed


def stack_plan(c, args):
    cfn, api, lam, s3 = c['cloudformation'], c['apigatewayv2'], c['lambda'], c['s3']
    assert api.get_api(ApiId=API_ID)['Name'] == API_NAME
    assert cfn.describe_stack_resource(StackName=API_OWNER, LogicalResourceId='AdminHttpApi')['StackResourceDetail']['PhysicalResourceId'] == API_ID
    status = stack_exists(cfn, STACK)
    creating = status is None
    assert creating or status in ('CREATE_COMPLETE', 'UPDATE_COMPLETE', 'UPDATE_ROLLBACK_COMPLETE'), 'Stack not stable: ' + str(status)
    before = routes(api)
    if creating:
        assert not ROUTES & set(before), 'Route keys already exist outside the stack'
    blob = args.artifact.read_bytes()
    with zipfile.ZipFile(args.artifact) as archive:
        names = set(archive.namelist())
    assert REQUIRED_ENTRIES <= names, 'Artifact incomplete: ' + ', '.join(sorted(REQUIRED_ENTRIES - names))
    source = lam.get_function_configuration(FunctionName=SOURCE_FUNCTION)
    env = source['Environment']['Variables']
    assert env.get('IDENTITY_DB_ENABLED') == 'true'
    finance = {p['ParameterKey']: p['ParameterValue'] for p in cfn.describe_stacks(StackName=FINANCE)['Stacks'][0]['Parameters']}
    bucket = finance['ArtifactBucket']
    assert s3.get_bucket_location(Bucket=bucket)['LocationConstraint'] == REGION
    assert all(s3.get_public_access_block(Bucket=bucket)['PublicAccessBlockConfiguration'].values())
    sha = hashlib.sha256(blob).hexdigest()
    key = f'mastererp/dev/ecommerce/purchases/{sha}.zip'
    outputs = cfn.describe_stacks(StackName=API_OWNER)['Stacks'][0]['Outputs']
    values = {
        'Environment': 'dev', 'ArtifactBucket': bucket, 'PurchasesArtifactKey': key, 'ExistingAdminApiId': API_ID,
        'AdminJwtAuthorizerId': next(o['OutputValue'] for o in outputs if o['OutputKey'] == 'AdminJwtAuthorizerId'),
        'DatabaseHost': env['DATABASE_HOST'], 'DatabaseSecretArn': env['DATABASE_SECRET_ARN'],
        'PrivateSubnetIds': ','.join(source['VpcConfig']['SubnetIds']),
        'SecurityGroupIds': ','.join(source['VpcConfig']['SecurityGroupIds']),
        'CognitoIssuer': env['COGNITO_ISSUER'], 'CognitoClientId': env['COGNITO_APP_CLIENT_ID']}
    template = json.loads(TEMPLATE.read_text(encoding='utf-8'))
    assert set(template['Parameters']) == set(values) and set(template['Resources']) == set(ALLOWED)
    s3.put_object(Bucket=bucket, Key=key, Body=blob, ContentType='application/zip', ServerSideEncryption='AES256')
    name = 'ecommerce-purchases-' + str(int(time.time()))
    cfn.create_change_set(StackName=STACK, ChangeSetName=name, ChangeSetType='CREATE' if creating else 'UPDATE',
                          TemplateBody=json.dumps(template), Capabilities=['CAPABILITY_IAM'],
                          Parameters=[{'ParameterKey': k, 'ParameterValue': v} for k, v in values.items()],
                          Tags=[{'Key': 'Project', 'Value': 'MasterERP'}, {'Key': 'Environment', 'Value': 'dev'},
                                {'Key': 'Component', 'Value': 'ecommerce-purchases'}])
    cfn.get_waiter('change_set_create_complete').wait(StackName=STACK, ChangeSetName=name, WaiterConfig={'Delay': 5, 'MaxAttempts': 120})
    plan = cfn.describe_change_set(StackName=STACK, ChangeSetName=name)
    review = review_stack(plan, creating)
    if not creating:
        added = {UPDATE_ADDS[r['logical']] for r in review if r['action'] == 'Add'}
        assert not added & set(before), 'Route keys already exist outside the stack: ' + ', '.join(sorted(added & set(before)))
    record = {'stack': STACK, 'change_set': name, 'creating': creating, 'artifact_sha256': sha, 'artifact_key': key,
              'source_commit': args.source_commit, 'review': review,
              'routes_before': {k: v['RouteId'] for k, v in before.items()}}
    args.plan.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(record['review'], indent=2))


def stack_execute(c, args):
    cfn, api, lam = c['cloudformation'], c['apigatewayv2'], c['lambda']
    record = json.loads(args.plan.read_text(encoding='utf-8'))
    plan = cfn.describe_change_set(StackName=record['stack'], ChangeSetName=record['change_set'])
    assert plan['ExecutionStatus'] == 'AVAILABLE'
    assert review_stack(plan, record['creating']) == record['review']
    assert {k: v['RouteId'] for k, v in routes(api).items()} == record['routes_before'], 'API routes changed since plan'
    cfn.execute_change_set(StackName=record['stack'], ChangeSetName=record['change_set'])
    waiter = 'stack_create_complete' if record['creating'] else 'stack_update_complete'
    cfn.get_waiter(waiter).wait(StackName=STACK, WaiterConfig={'Delay': 5, 'MaxAttempts': 180})
    after = {k: v['RouteId'] for k, v in routes(api).items()}
    assert all(after.get(k) == v for k, v in record['routes_before'].items()), 'Existing routes were modified'
    assert set(after) - set(record['routes_before']) <= ROUTES and ROUTES <= set(after)
    actual = lam.get_function_configuration(FunctionName=FUNCTION)
    assert actual['State'] == 'Active' and actual['LastUpdateStatus'] == 'Successful'
    record['result'] = {'status': 'COMPLETE', 'code_sha256': actual['CodeSha256']}
    args.plan.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(record['result']))


def cloudfront_plan(c, args):
    cfn = c['cloudformation']
    stack = cfn.describe_stacks(StackName=FRONTEND_STACK)['Stacks'][0]
    assert stack['StackStatus'] in ('CREATE_COMPLETE', 'UPDATE_COMPLETE')
    live = cfn.get_template(StackName=FRONTEND_STACK, TemplateStage='Original')['TemplateBody']
    local = FRONTEND_TEMPLATE.read_text(encoding='utf-8')
    normalize = lambda text: [line.rstrip() for line in text.replace('\r\n', '\n').split('\n') if line.strip()]
    live_lines, local_lines = normalize(live), normalize(local)
    added = [line for line in local_lines if line not in live_lines or local_lines.count(line) > live_lines.count(line)]
    assert any(BEHAVIOR in line for line in local_lines) and not any(BEHAVIOR in line for line in live_lines)
    # The local template must equal the live one plus exactly one 8-line behavior block for /v1/ecommerce/*.
    start = next(i for i, line in enumerate(local_lines) if BEHAVIOR in line)
    assert local_lines[:start] + local_lines[start + 8:] == live_lines, 'Frontend template differs beyond the new behavior: ' + json.dumps(added[:12])
    name = 'ecommerce-behavior-' + str(int(time.time()))
    cfn.create_change_set(StackName=FRONTEND_STACK, ChangeSetName=name, ChangeSetType='UPDATE', TemplateBody=local,
                          Capabilities=['CAPABILITY_IAM', 'CAPABILITY_NAMED_IAM'],
                          Parameters=[{'ParameterKey': p['ParameterKey'], 'UsePreviousValue': True} for p in stack.get('Parameters', [])])
    cfn.get_waiter('change_set_create_complete').wait(StackName=FRONTEND_STACK, ChangeSetName=name, WaiterConfig={'Delay': 5, 'MaxAttempts': 120})
    plan = cfn.describe_change_set(StackName=FRONTEND_STACK, ChangeSetName=name)
    review = review_cloudfront(plan)
    args.plan.write_text(json.dumps({'stack': FRONTEND_STACK, 'change_set': name, 'review': review}, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(review, indent=2))


def review_cloudfront(plan):
    """Only the distribution may change. CloudFormation also flags the DNS record group as a dynamic,
    attribute-only reference to FrontendDistribution.DomainName (the alias target stays identical); that
    single dependent entry is tolerated, anything else is rejected."""
    changes = [entry['ResourceChange'] for entry in plan.get('Changes', [])]
    by_id = {change['LogicalResourceId']: change for change in changes}
    assert len(by_id) == len(changes) and 'FrontendDistribution' in by_id and set(by_id) <= {'FrontendDistribution', 'FrontendDns'}, \
        'Only the distribution may change'
    for change in changes:
        assert change['Action'] == 'Modify' and change.get('Replacement', 'False') == 'False'
    if 'FrontendDns' in by_id:
        for detail in by_id['FrontendDns'].get('Details', []):
            assert (detail.get('ChangeSource') == 'ResourceAttribute' and detail.get('CausingEntity') == 'FrontendDistribution.DomainName'
                    and detail.get('Target', {}).get('Name') == 'RecordSets'), 'Unexpected DNS change'
    return [{'action': change['Action'], 'logical': logical} for logical, change in sorted(by_id.items())]


def cloudfront_execute(c, args):
    cfn = c['cloudformation']
    record = json.loads(args.plan.read_text(encoding='utf-8'))
    plan = cfn.describe_change_set(StackName=record['stack'], ChangeSetName=record['change_set'])
    assert plan['ExecutionStatus'] == 'AVAILABLE' and review_cloudfront(plan) == record['review']
    cfn.execute_change_set(StackName=record['stack'], ChangeSetName=record['change_set'])
    cfn.get_waiter('stack_update_complete').wait(StackName=FRONTEND_STACK, WaiterConfig={'Delay': 10, 'MaxAttempts': 180})
    print(json.dumps({'stack': FRONTEND_STACK, 'status': 'UPDATE_COMPLETE'}))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--phase', required=True, choices=['stack-plan', 'stack-execute', 'cloudfront-plan', 'cloudfront-execute'])
    parser.add_argument('--plan', type=Path, required=True, help='JSON record written by *-plan and read by *-execute')
    parser.add_argument('--artifact', type=Path, help='ZIP built by the Lambda package.py (stack-plan only)')
    parser.add_argument('--source-commit')
    args = parser.parse_args()
    if args.phase == 'stack-plan':
        assert args.artifact and args.source_commit, '--artifact and --source-commit are required'
    c = clients()
    {'stack-plan': stack_plan, 'stack-execute': stack_execute,
     'cloudfront-plan': cloudfront_plan, 'cloudfront-execute': cloudfront_execute}[args.phase](c, args)


if __name__ == '__main__':
    main()
