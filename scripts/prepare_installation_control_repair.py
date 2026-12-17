"""Prepare, never execute, the bounded DEV installation-control IAM repair."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import time


ROOT = Path(__file__).resolve().parents[1]
STACK = 'mastererp-dev-onboarding'
ACCOUNT = '277352717693'
REGION = 'us-west-1'
API = 'qx8nmypdhi'
PARAMETER = 'ControlPlaneCallerRoleArn'
VARIABLE = 'CONTROL_PLANE_CALLER_ROLE_ARN'
FUNCTION = 'OnboardingSessionManagerFunction'
COMPONENT = ROOT / 'modules/1.0-platform-base/1.1-tenant-onboarding/components/installation-control.json'


def candidate_template(original, role):
    if not re.fullmatch(r'arn:aws:iam::277352717693:role/[A-Za-z0-9+=,.@_/-]+', role):
        raise ValueError('Expected an exact IAM role in the DEV account')
    expected = json.loads(COMPONENT.read_text())['Resources']
    routes = {key: resource for key, resource in expected.items()
              if resource['Type'] == 'AWS::ApiGatewayV2::Route' and key != 'InstallationManagedAdoptionRoute'}
    if len(routes) != 6:
        raise ValueError('Expected exactly six canonical routes')
    candidate = copy.deepcopy(original)
    resources = candidate['Resources']
    for key, canonical in routes.items():
        actual = resources[key]
        if (actual['Type'] != canonical['Type'] or actual['Properties']['RouteKey']
                != canonical['Properties']['RouteKey']):
            raise ValueError('Installation route ownership differs')
        props = actual['Properties']
        if props.get('AuthorizationType') not in ('JWT', 'AWS_IAM'):
            raise ValueError('Unexpected installation route authentication')
        props['AuthorizationType'] = 'AWS_IAM'
        props.pop('AuthorizerId', None)
        props.pop('AuthorizationScopes', None)
    props = resources[FUNCTION]['Properties']
    if resources[FUNCTION]['Type'] != 'AWS::Lambda::Function':
        raise ValueError('Unexpected function type')
    props.setdefault('Environment', {}).setdefault('Variables', {})[VARIABLE] = {'Ref': PARAMETER}
    parameters = candidate.setdefault('Parameters', {})
    parameters.setdefault(PARAMETER, {'Type': 'String', 'Default': '',
                                     'Description': 'Exact Uonify host role for IAM control requests'})
    if parameters[PARAMETER]['Type'] != 'String':
        raise ValueError('Unexpected caller-role parameter type')
    allowed = set(routes) | {FUNCTION}
    changed = {key for key in resources if resources[key] != original['Resources'][key]}
    if changed - allowed or set(resources) != set(original['Resources']):
        raise ValueError('Repair touches unrelated resources')
    return candidate, allowed


def unchanged_function_dependency(change, original, candidate):
    key = change['LogicalResourceId']
    before = (original or {}).get('Resources', {}).get(key)
    after = (candidate or {}).get('Resources', {}).get(key)
    if (not before or before != after or before.get('Type') != 'AWS::ApiGatewayV2::Integration'
            or change.get('ResourceType') != 'AWS::ApiGatewayV2::Integration'):
        return False
    uri = before.get('Properties', {}).get('IntegrationUri', {})
    expected = ('arn:${AWS::Partition}:apigateway:${AWS::Region}:lambda:path/2015-03-31/'
                'functions/${OnboardingSessionManagerFunction.Arn}/invocations')
    if uri != {'Fn::Sub': expected}:
        return False
    details = change.get('Details', [])
    return bool(details) and all(
        row.get('ChangeSource') == 'ResourceAttribute'
        and row.get('Evaluation') == 'Dynamic'
        and row.get('CausingEntity') == FUNCTION + '.Arn'
        and row.get('Target', {}).get('Attribute') == 'Properties'
        and row.get('Target', {}).get('Name') == 'IntegrationUri'
        and row.get('Target', {}).get('RequiresRecreation') == 'Never'
        for row in details)


def review_changes(changes, allowed, original=None, candidate=None):
    for change in changes:
        resource = change['ResourceChange']
        scoped = (resource['LogicalResourceId'] in allowed
                  or unchanged_function_dependency(resource, original, candidate))
        if (not scoped or resource['Action'] != 'Modify'
                or resource.get('Replacement') != 'False'):
            raise ValueError('Change set exceeds the reviewed repair scope: '
                             + resource['LogicalResourceId'] + ', action=' + resource['Action']
                             + ', replacement=' + str(resource.get('Replacement')))


def resource_decisions(decisions):
    """IAM groups resource evaluations under one result for each action."""
    result = []
    for decision in decisions:
        nested = decision.get('ResourceSpecificResults')
        if not nested:
            result.append(decision)
            continue
        for row in nested:
            result.append({**row, 'EvalDecision': row['EvalResourceDecision'],
                           'MissingContextValues': sorted(set(
                               decision.get('MissingContextValues', [])
                               + row.get('MissingContextValues', [])))})
    return result


def permissions_allowed(decisions, expected):
    rows = resource_decisions(decisions)
    return (len(rows) == len(expected)
            and {row['EvalResourceName'] for row in rows} == set(expected)
            and all(row['EvalDecision'] == 'allowed'
                    and not row.get('MissingContextValues') for row in rows)
            and all(row['EvalDecision'] == 'allowed' for row in decisions))


def permission_report(role, decisions):
    return {'status': 'IAM_DIAGNOSTIC_ONLY', 'caller_role': role,
            'evaluations': [{'resource': row['EvalResourceName'],
                             'decision': row['EvalDecision'],
                             'missing_context': row.get('MissingContextValues', []),
                             'permissions_boundary': row.get('PermissionsBoundaryDecisionDetail'),
                             'organizations': row.get('OrganizationsDecisionDetail')}
                            for row in resource_decisions(decisions)]}


def review_saved_plan(folder):
    original = json.loads((folder / 'original.json').read_text())
    candidate = json.loads((folder / 'candidate.json').read_text())
    report = json.loads((folder / 'plan.json').read_text())
    expected, allowed = candidate_template(original, report['caller_role'])
    if candidate != expected or report['stack'] != STACK:
        raise ValueError('Saved candidate differs from the bounded repair')
    review_changes([{'ResourceChange': change} for change in report['changes']],
                   allowed, original, candidate)
    return {'status': 'SAVED_PLAN_REVIEW_PASSED_NOT_EXECUTED',
            'stack': STACK, 'change_set': report['change_set']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', default='andrea_madriz_mastererp')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--caller-role-arn', help='If omitted, reuse the configured Tenant Creator caller role')
    parser.add_argument('--diagnose-only', action='store_true',
                        help='Print IAM decisions without uploading or creating a change set')
    parser.add_argument('--review-existing', action='store_true',
                        help='Validate saved original/candidate/plan locally; no AWS calls')
    args = parser.parse_args()
    if args.review_existing:
        print(json.dumps(review_saved_plan(args.output), indent=2))
        return
    import boto3
    import yaml
    session = boto3.Session(profile_name=args.profile, region_name=REGION)
    if session.client('sts').get_caller_identity()['Account'] != ACCOUNT:
        raise ValueError('Wrong AWS account')
    cfn, functions = session.client('cloudformation'), session.client('lambda')
    stack = cfn.describe_stacks(StackName=STACK)['Stacks'][0]
    if stack['StackStatus'] not in ('CREATE_COMPLETE', 'UPDATE_COMPLETE', 'UPDATE_ROLLBACK_COMPLETE'):
        raise ValueError('Stack is not ready for a reviewed update')
    live = functions.get_function_configuration(FunctionName='mastererp-dev-onboarding-session-manager')
    role = args.caller_role_arn
    if not role:
        owner = functions.get_function_configuration(FunctionName='mastererp-dev-tenant-creator')
        role = owner.get('Environment', {}).get('Variables', {}).get(VARIABLE)
    if not role:
        raise ValueError('Caller role unavailable; identify the Uonify host role before preparing a change')
    original = cfn.get_template(StackName=STACK, TemplateStage='Original')['TemplateBody']
    if isinstance(original, str):
        original = yaml.safe_load(original)
    candidate, allowed = candidate_template(original, role)
    for logical in allowed:
        physical = cfn.describe_stack_resource(StackName=STACK, LogicalResourceId=logical)['StackResourceDetail']
        if logical == FUNCTION:
            if physical['PhysicalResourceId'] != live['FunctionName']:
                raise ValueError('Function physical ownership differs')
            continue
        route = session.client('apigatewayv2').get_route(ApiId=API, RouteId=physical['PhysicalResourceId'])
        if route['RouteKey'] != original['Resources'][logical]['Properties']['RouteKey']:
            raise ValueError('Route physical ownership differs')
    # Read the role and its effective simulation; do not add IAM permissions here.
    iam = session.client('iam')
    if iam.get_role(RoleName=role.rsplit('/', 1)[-1])['Role']['Arn'] != role:
        raise ValueError('Caller role identity differs')
    route_keys = [candidate['Resources'][key]['Properties']['RouteKey'] for key in allowed if key != FUNCTION]
    invocation_arns = []
    for route in route_keys:
        method, path = route.split(' ', 1)
        invocation_arns.append(f'arn:aws:execute-api:{REGION}:{ACCOUNT}:{API}/$default/{method}'
                               + path.replace('{id}', '00000000-0000-4000-8000-000000000001'))
    decisions, simulation = [], dict(PolicySourceArn=role,
        ActionNames=['execute-api:Invoke'], ResourceArns=invocation_arns)
    while True:
        page = iam.simulate_principal_policy(**simulation)
        decisions.extend(page['EvaluationResults'])
        if not page.get('IsTruncated'):
            break
        simulation['Marker'] = page['Marker']
    if args.diagnose_only:
        print(json.dumps(permission_report(role, decisions), indent=2))
        return
    if not permissions_allowed(decisions, invocation_arns):
        print(json.dumps(permission_report(role, decisions), indent=2))
        raise ValueError('Caller IAM simulation does not allow all six routes; no change set created')
    output = args.output
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    (output / 'original.json').write_text(json.dumps(original, indent=2))
    raw = json.dumps(candidate, separators=(',', ':')).encode()
    (output / 'candidate.json').write_bytes(raw)
    params = {item['ParameterKey']: item['ParameterValue'] for item in stack.get('Parameters', [])}
    bucket = params.get('ReviewedArtifactBucket')
    if not bucket:
        finance = cfn.describe_stacks(StackName='mastererp-dev-finance')['Stacks'][0]
        bucket = next(item['ParameterValue'] for item in finance['Parameters']
                      if item['ParameterKey'] == 'ArtifactBucket')
    s3 = session.client('s3')
    if s3.get_bucket_location(Bucket=bucket)['LocationConstraint'] != REGION:
        raise ValueError('Artifact bucket region differs')
    if not all(s3.get_public_access_block(Bucket=bucket)['PublicAccessBlockConfiguration'].values()):
        raise ValueError('Artifact bucket is not private')
    key = 'mastererp/dev/admin-api/installation-repair/' + hashlib.sha256(raw).hexdigest() + '.json'
    s3.put_object(Bucket=bucket, Key=key, Body=raw, ContentType='application/json',
                  ServerSideEncryption='AES256')
    parameters = [{'ParameterKey': name, 'UsePreviousValue': True} for name in params if name != PARAMETER]
    parameters.append({'ParameterKey': PARAMETER, 'ParameterValue': role})
    name = 'installation-control-iam-' + str(int(time.time()))
    cfn.create_change_set(StackName=STACK, ChangeSetName=name, ChangeSetType='UPDATE',
        TemplateURL=f'https://{bucket}.s3.{REGION}.amazonaws.com/{key}', Parameters=parameters,
        Capabilities=['CAPABILITY_NAMED_IAM'])
    cfn.get_waiter('change_set_create_complete').wait(StackName=STACK, ChangeSetName=name)
    changes, request = [], {'StackName': STACK, 'ChangeSetName': name}
    while True:
        page = cfn.describe_change_set(**request)
        changes.extend(page.get('Changes', []))
        if not page.get('NextToken'):
            break
        request['NextToken'] = page['NextToken']
    report = {'status': 'BLOCKED_NOT_EXECUTED', 'stack': STACK, 'change_set': name,
              'caller_role': role, 'lambda_code_sha256': live['CodeSha256'],
              'changes': [item['ResourceChange'] for item in changes]}
    (output / 'plan.json').write_text(json.dumps(report, indent=2))
    try:
        review_changes(changes, allowed, original, candidate)
    except ValueError:
        print(json.dumps(report, indent=2))
        raise
    report['status'] = 'PREPARED_NOT_EXECUTED'
    (output / 'plan.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
