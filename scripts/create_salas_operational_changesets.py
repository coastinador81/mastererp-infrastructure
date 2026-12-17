"""Validate a saved Salas configuration plan; --create only creates change sets.

Never executes a change set, changes a binding, or activates DynamoDB runtime.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from botocore.exceptions import ClientError, WaiterError
from prepare_salas_operational_targets import ACCOUNT, REGION, TABLE_ARN, TENANT, COMPANY, template_object


DEPENDENCY_FIELDS = {
    'AWS::ApiGatewayV2::Integration': {'IntegrationUri'},
    'AWS::IAM::Role': {'Policies'},
    'AWS::Lambda::Function': {'Role'},
    'AWS::Events::Rule': {'Targets'},
    'AWS::Lambda::Permission': {'SourceArn', 'FunctionName'},
}


def review_changes(changes, stack, before, candidate):
    allowed = set(stack['functions'])
    if stack.get('allowed_resource'):
        allowed.add(stack['allowed_resource'])
    pending = [item['ResourceChange'] for item in changes]
    result = []
    while pending:
        accepted = []
        for change in pending:
            name, kind = change['LogicalResourceId'], change['ResourceType']
            if change['Action'] != 'Modify':
                raise ValueError('Configuration plan attempted creation or deletion: ' + name)
            details = change.get('Details', [])
            if name in allowed:
                fields = {'Roles'} if name == stack.get('allowed_resource') else {'Environment'}
                if change.get('Replacement') != 'False' or any(
                        row.get('Target', {}).get('Name') not in fields for row in details):
                    raise ValueError('Unexpected configuration property/replacement: ' + name)
                accepted.append(change)
                continue
            unchanged = before['Resources'].get(name) == candidate['Resources'].get(name)
            dependency = unchanged and bool(details) and all(
                row.get('Evaluation') == 'Dynamic'
                and row.get('ChangeSource') == 'ResourceAttribute'
                and row.get('CausingEntity', '').split('.')[0] in allowed
                and row.get('Target', {}).get('Name') in DEPENDENCY_FIELDS.get(kind, set())
                for row in details)
            replacement = change.get('Replacement') == 'False' or (
                kind == 'AWS::Lambda::Permission' and change.get('Replacement') == 'Conditional'
                and all(row['Target']['Name'] in {'SourceArn', 'FunctionName'} for row in details))
            if dependency and replacement:
                accepted.append(change)
        if not accepted:
            raise ValueError('Unreviewed change-set resources: ' + ','.join(c['LogicalResourceId'] for c in pending))
        for change in accepted:
            pending.remove(change)
            allowed.add(change['LogicalResourceId'])
            result.append({k: change.get(k) for k in ('Action', 'LogicalResourceId', 'ResourceType', 'Replacement')})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', default='andrea_madriz_mastererp')
    parser.add_argument('--plan', required=True, type=Path)
    parser.add_argument('--create', action='store_true')
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    if (plan.get('schema_version') != 'salas-operational-target-plan-v1'
            or plan.get('target', {}).get('table_arn') != TABLE_ARN
            or plan['target']['tenant_id'] != TENANT):
        raise ValueError('Reviewed Salas operational plan required')
    import boto3
    session = boto3.Session(profile_name=args.profile, region_name=REGION)
    if session.client('sts').get_caller_identity()['Account'] != ACCOUNT:
        raise ValueError('Wrong AWS account')
    cf, client = session.client('cloudformation'), session.client('lambda')
    checked = []
    # Check every baseline before uploading or preparing any change set.
    for stack in plan['stacks']:
        folder = Path(stack['folder'])
        before = json.loads((folder / 'before.json').read_text())
        current = template_object(cf.get_template(StackName=stack['stack'], TemplateStage='Original')['TemplateBody'])
        if current != before:
            raise ValueError(stack['stack'] + ': template changed since review')
        prior_parameters = json.loads((folder / 'before-parameters.json').read_text())
        live_parameters = cf.describe_stacks(StackName=stack['stack'])['Stacks'][0]['Parameters']
        if {p['ParameterKey']: p.get('ParameterValue') for p in prior_parameters} != {
                p['ParameterKey']: p.get('ParameterValue') for p in live_parameters}:
            raise ValueError(stack['stack'] + ': parameters changed since review')
        for config in json.loads((folder / 'functions.json').read_text()).values():
            live = client.get_function_configuration(FunctionName=config['function_name'])
            if live['RevisionId'] != config['revision_id'] or live['CodeSha256'] != config['code_sha256']:
                raise ValueError(config['function_name'] + ': code or configuration changed since review')
        if not stack.get('use_previous_template'):
            blob = (folder / 'template.json').read_bytes()
            if hashlib.sha256(blob).hexdigest() != stack['template_sha256']:
                raise ValueError('Saved candidate template differs')
        checked.append(stack)
    if not args.create:
        print(json.dumps({'status': 'BASELINES_VERIFIED', 'read_only': True, 'stacks': [s['stack'] for s in checked]}))
        return
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')
    for index, stack in enumerate(checked):
        folder = Path(stack['folder'])
        request = {'StackName': stack['stack'], 'ChangeSetName': f'salas-targets-{stamp}-{index}',
                   'ChangeSetType': 'UPDATE', 'Capabilities': ['CAPABILITY_NAMED_IAM'],
                   'Parameters': json.loads((folder / 'parameters.json').read_text())}
        before = json.loads((folder / 'before.json').read_text())
        candidate = before
        if stack.get('use_previous_template'):
            request['UsePreviousTemplate'] = True
        else:
            blob = (folder / 'template.json').read_bytes()
            candidate = json.loads(blob)
            session.client('s3').put_object(Bucket=stack['artifact_bucket'], Key=stack['template_key'],
                Body=blob, ContentType='application/json', ServerSideEncryption='AES256')
            request['TemplateURL'] = f"https://{stack['artifact_bucket']}.s3.{REGION}.amazonaws.com/{stack['template_key']}"
        cf.create_change_set(**request)
        try:
            cf.get_waiter('change_set_create_complete').wait(StackName=request['StackName'],
                ChangeSetName=request['ChangeSetName'], WaiterConfig={'Delay': 2, 'MaxAttempts': 30})
        except WaiterError:
            status = cf.describe_change_set(StackName=request['StackName'], ChangeSetName=request['ChangeSetName'])
            if 'contain changes' not in status.get('StatusReason', '').lower():
                raise
            print(json.dumps({'stack': stack['stack'], 'status': 'NO_CHANGES'}))
            continue
        change_set = cf.describe_change_set(StackName=request['StackName'], ChangeSetName=request['ChangeSetName'])
        changes = review_changes(change_set.get('Changes', []), stack, before, candidate)
        result = {'stack': stack['stack'], 'change_set': request['ChangeSetName'], 'status': 'REVIEWED_NOT_EXECUTED',
                  'changes': changes, 'runtime_activation': False}
        (folder / 'change-set.json').write_text(json.dumps(result, indent=2))
        print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
