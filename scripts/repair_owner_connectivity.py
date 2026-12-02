"""Prepare an exact, reviewable DEV owner network repair; execute by saved change set."""
import argparse
import copy
import hashlib
import json
import time
from pathlib import Path

import boto3
import yaml

from admin_api_model import OWNER, fingerprint, guard
from owner_access_config import reconcile_owner
from stabilize_admin_api import inventory

STACK = 'mastererp-dev-onboarding'
FUNCTION = 'mastererp-dev-tenant-creator'
ENDPOINT = 'TenantOwnerCognitoEndpoint'
MODIFY = {'TenantCreatorFunction', 'TenantCreatorFunctionRole',
          'TenantCreatorFunctionPostTenantIntegration'}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def template(client):
    value = client.get_template(StackName=STACK, TemplateStage='Original')['TemplateBody']
    return yaml.safe_load(value) if isinstance(value, str) else value


def check_plan(plan):
    if plan['Status'] != 'CREATE_COMPLETE' or plan['ExecutionStatus'] != 'AVAILABLE':
        raise ValueError('Change set is not available')
    for entry in plan.get('Changes', []):
        change = entry['ResourceChange']
        name = change['LogicalResourceId']
        if name == ENDPOINT:
            assert change['Action'] == 'Add' and change['ResourceType'] == 'AWS::EC2::VPCEndpoint'
        else:
            assert name in MODIFY and change['Action'] == 'Modify', change
            assert change.get('Replacement') == 'False', change


def main():
    raise SystemExit(
        'Deployment disabled: Cognito private endpoint is an unapproved architecture/cost proposal. '
        'Do not execute the previously prepared owner-connectivity change set.'
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', default='andrea_madriz_mastererp')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--execute-reviewed', action='store_true')
    args = parser.parse_args()
    session = boto3.Session(profile_name=args.profile, region_name='us-west-1')
    assert session.client('sts').get_caller_identity()['Account'] == '277352717693'
    cfn, lam = session.client('cloudformation'), session.client('lambda')
    api, ec2 = session.client('apigatewayv2'), session.client('ec2')
    if args.execute_reviewed:
        review = json.loads((args.output / 'review.json').read_text())
        plan = cfn.describe_change_set(StackName=STACK, ChangeSetName=review['change_set'])
        check_plan(plan)
        assert digest(template(cfn)) == review['original_sha256'], 'Stack changed since review'
        current = lam.get_function_configuration(FunctionName=FUNCTION)
        assert current['RevisionId'] == review['revision'], 'Lambda changed since review'
        assert fingerprint(inventory(api)) == review['api_fingerprint'], 'API changed since review'
        cfn.execute_change_set(StackName=STACK, ChangeSetName=review['change_set'])
        print('Executing reviewed change set: ' + review['change_set'])
        return

    args.output.mkdir(parents=True, exist_ok=False)
    stack = cfn.describe_stacks(StackName=STACK)['Stacks'][0]
    assert stack['StackStatus'] == 'UPDATE_COMPLETE'
    config = lam.get_function_configuration(FunctionName=FUNCTION)
    assert config['LastUpdateStatus'] == 'Successful' and config['State'] == 'Active'
    original = template(cfn)
    candidate = copy.deepcopy(original)
    reconcile_owner(candidate, config)
    component = json.loads((OWNER / 'components/owner-cognito-private.json').read_text())
    assert ENDPOINT not in original['Resources'], 'Endpoint already managed'
    endpoints = ec2.describe_vpc_endpoints(Filters=[
        {'Name': 'vpc-id', 'Values': ['vpc-048771aa5c0e121bd']},
        {'Name': 'service-name', 'Values': ['com.amazonaws.us-west-1.cognito-idp']}])
    assert not endpoints['VpcEndpoints'], 'Existing endpoint requires ownership review'
    candidate['Resources'].update(component['Resources'])
    guard(candidate)
    for key, value in original.items():
        if key != 'Resources':
            assert candidate[key] == value
    for key, value in original['Resources'].items():
        if key not in ('TenantCreatorFunction', 'TenantCreatorFunctionRole'):
            assert candidate['Resources'][key] == value
    assert candidate['Resources']['TenantCreatorFunction']['Properties']['Code'] == original['Resources']['TenantCreatorFunction']['Properties']['Code']
    baseline = fingerprint(inventory(api))
    (args.output / 'original.json').write_text(json.dumps(original, indent=2))
    (args.output / 'candidate.json').write_text(json.dumps(candidate, indent=2))
    cfn.validate_template(TemplateBody=json.dumps(candidate))
    change = 'owner-connectivity-' + str(int(time.time()))
    result = cfn.create_change_set(StackName=STACK, ChangeSetName=change, ChangeSetType='UPDATE',
        TemplateBody=json.dumps(candidate), Capabilities=['CAPABILITY_IAM'],
        Parameters=[{'ParameterKey': p['ParameterKey'], 'UsePreviousValue': True}
                    for p in stack['Parameters']])
    cfn.get_waiter('change_set_create_complete').wait(StackName=STACK, ChangeSetName=change)
    plan = cfn.describe_change_set(StackName=STACK, ChangeSetName=change)
    (args.output / 'change-set.json').write_text(json.dumps(plan, default=str, indent=2))
    check_plan(plan)
    review = {'change_set': result['Id'], 'original_sha256': digest(original),
              'revision': config['RevisionId'], 'api_fingerprint': baseline,
              'code_sha256': config['CodeSha256']}
    (args.output / 'review.json').write_text(json.dumps(review, indent=2))
    print(json.dumps([{'logical': x['ResourceChange']['LogicalResourceId'],
                      'action': x['ResourceChange']['Action'],
                      'replacement': x['ResourceChange'].get('Replacement')}
                     for x in plan['Changes']], indent=2))


if __name__ == '__main__':
    main()
