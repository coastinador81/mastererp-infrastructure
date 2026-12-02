"""Preserve live owner configuration and pin Cognito permission to its actual pool."""
import copy
import re


def reconcile_owner(template, config):
    props = template['Resources']['TenantCreatorFunction']['Properties']
    env = copy.deepcopy(config['Environment']['Variables'])
    required = ('DATABASE_HOST', 'DATABASE_SECRET_ARN', 'COGNITO_USER_POOL_ID',
                'COGNITO_APP_CLIENT_ID', 'COGNITO_ISSUER', 'CONTROL_PLANE_CALLER_ROLE_ARN')
    if any(not env.get(key) or env[key] == 'pending' for key in required):
        raise ValueError('Incomplete live owner configuration; refusing deployment')
    pool = env['COGNITO_USER_POOL_ID']
    if not re.fullmatch(r'us-west-1_[A-Za-z0-9]+', pool):
        raise ValueError('Invalid DEV Cognito pool')
    if env['COGNITO_ISSUER'] != 'https://cognito-idp.us-west-1.amazonaws.com/' + pool:
        raise ValueError('Issuer/pool mismatch')
    vpc = config.get('VpcConfig', {})
    if vpc.get('VpcId') != 'vpc-048771aa5c0e121bd' or not vpc.get('SubnetIds'):
        raise ValueError('Owner Lambda must have private database connectivity')
    props['Environment'] = {'Variables': env}
    props['VpcConfig'] = {key: copy.deepcopy(vpc[key]) for key in ('SubnetIds', 'SecurityGroupIds')}
    role = template['Resources']['TenantCreatorFunctionRole']['Properties']
    found = 0
    for policy in role['Policies']:
        for statement in policy['PolicyDocument']['Statement']:
            actions = statement.get('Action', [])
            if actions == 'cognito-idp:AdminGetUser' or actions == ['cognito-idp:AdminGetUser']:
                statement['Resource'] = 'arn:aws:cognito-idp:us-west-1:277352717693:userpool/' + pool
                found += 1
    if found != 1:
        raise ValueError('Expected exactly one existing owner Cognito permission')
