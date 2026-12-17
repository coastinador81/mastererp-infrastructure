"""Validate an adoption-control bundle; --create uploads and prepares, never executes."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from prepare_salas_adoption_control import NAME, review_changes, host_role_candidate
from prepare_salas_operational_targets import ACCOUNT, REGION, template_object


def review_host(changes, before, candidate):
    if host_role_candidate(before) != candidate:
        raise ValueError('Host candidate differs from the single reviewed invocation grant')
    for item in changes:
        row = item['ResourceChange']
        if (row['LogicalResourceId'] != 'InstanceRole' or row['Action'] != 'Modify'
                or row['ResourceType'] != 'AWS::IAM::Role' or row.get('Replacement') != 'False'
                or not row.get('Details') or any(d.get('Target', {}).get('Name') != 'Policies'
                                               for d in row['Details'])):
            raise ValueError('Host change exceeds the managed-adoption invocation grant')
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--profile', default='andrea_madriz_mastererp')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--create', action='store_true')
    mode.add_argument('--review', action='store_true')
    args = parser.parse_args()
    folder = args.directory
    plan = json.loads((folder / 'plan.json').read_text())
    if (plan.get('schema_version') != 'salas-adoption-control-plan-v1'
            or plan.get('stack') != 'mastererp-dev-onboarding'
            or plan.get('host_stack') != 'uonify-dev-backend' or plan.get('runtime_activation') is not False):
        raise ValueError('Reviewed adoption-control plan required')
    artifact = (folder / 'artifact.zip').read_bytes()
    if hashlib.sha256(artifact).hexdigest() != plan['artifact_sha256']:
        raise ValueError('Artifact differs from reviewed plan')
    import boto3
    session = boto3.Session(profile_name=args.profile, region_name=REGION)
    if session.client('sts').get_caller_identity()['Account'] != ACCOUNT:
        raise ValueError('Wrong AWS account')
    cf = session.client('cloudformation')
    live = session.client('lambda').get_function_configuration(FunctionName=NAME)
    if live['RevisionId'] != plan['function_revision'] or live['CodeSha256'] != plan['previous_code_sha256']:
        raise ValueError('Onboarding function changed since preparation')
    bundles = []
    for prefix, stack in [('', plan['stack']), ('host-', plan['host_stack'])]:
        before = json.loads((folder / (prefix + 'before.json')).read_text())
        if template_object(cf.get_template(StackName=stack, TemplateStage='Original')['TemplateBody']) != before:
            raise ValueError(stack + ': deployed template changed')
        candidate = json.loads((folder / (prefix + 'template.json')).read_text())
        if prefix:
            review_host([], before, candidate)
        else:
            from prepare_salas_adoption_control import candidate_template
            if candidate != candidate_template(before, plan['artifact_key']):
                raise ValueError('Onboarding candidate differs from reviewed code/environment/route changes')
        bundles.append((prefix, stack, before, candidate))
    if args.review:
        for prefix, stack, before, candidate in bundles:
            path = folder / (prefix + 'change-set.json')
            saved = json.loads(path.read_text())
            if saved['stack'] != stack:
                raise ValueError('Change-set stack differs')
            result = cf.describe_change_set(StackName=stack, ChangeSetName=saved['change_set'])
            if result.get('Status') != 'CREATE_COMPLETE' or result.get('NextToken'):
                raise ValueError('Complete, unpaginated change set required before review')
            if prefix:
                review_host(result.get('Changes', []), before, candidate)
            else:
                review_changes(result.get('Changes', []), before, candidate)
            saved['status'] = 'REVIEWED_NOT_EXECUTED'
            path.write_text(json.dumps(saved, indent=2))
            print(json.dumps(saved))
        return
    if not args.create:
        print(json.dumps({'status': 'BASELINES_VERIFIED', 'read_only': True}))
        return
    session.client('s3').put_object(Bucket=plan['artifact_bucket'], Key=plan['artifact_key'],
        Body=artifact, ServerSideEncryption='AES256', ContentType='application/zip')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')
    for prefix, stack, before, candidate in bundles:
        blob = json.dumps(candidate, sort_keys=True).encode()
        key = 'mastererp/dev/onboarding/managed-adoption/templates/' + hashlib.sha256(blob).hexdigest() + '.json'
        session.client('s3').put_object(Bucket=plan['artifact_bucket'], Key=key, Body=blob,
            ServerSideEncryption='AES256', ContentType='application/json')
        name = 'salas-managed-adoption-' + (prefix or 'control-') + stamp
        cf.create_change_set(StackName=stack, ChangeSetName=name, ChangeSetType='UPDATE',
            TemplateURL=f"https://{plan['artifact_bucket']}.s3.{REGION}.amazonaws.com/{key}",
            Parameters=json.loads((folder / (prefix + 'parameters.json')).read_text()),
            Capabilities=['CAPABILITY_NAMED_IAM'])
        # Creation is asynchronous; review explicitly with --review after it completes.
        (folder / (prefix + 'change-set.json')).write_text(json.dumps({
            'stack': stack, 'change_set': name, 'status': 'CREATED_NOT_REVIEWED_NOT_EXECUTED'}, indent=2))
        print(json.dumps({'stack': stack, 'change_set': name, 'executed': False}))


if __name__ == '__main__':
    main()
