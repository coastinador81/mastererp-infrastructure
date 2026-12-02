"""Prepare/review/execute a guarded reconciliation of the DEV Onboarding stack."""
import argparse,base64,copy,hashlib,json,time
from pathlib import Path
import boto3,yaml
from admin_api_model import assemble, guard, fingerprint
from stabilize_admin_api import inventory
from owner_access_config import reconcile_owner
ROOT=Path(__file__).resolve().parents[1]
STACK='mastererp-dev-onboarding'
ALLOWED={'OnboardingSessionManagerFunction','OnboardingSessionManagerFunctionRole',
         'OnboardingProgressTrackerFunction','OnboardingProgressTrackerFunctionRole',
         'OnboardingProvisionerFunction','OnboardingProvisionerFunctionRole',
         'TenantCreatorFunction','TenantCreatorFunctionRole',
         'ModuleCatalogReaderFunction','TenantConfigManagerFunction',
         'TenantModuleManagerFunction'}
RETIRED={'DbMigratorFunction','DbMigratorFunctionRole'}
FUNCTIONS={'ModuleCatalogReaderFunction':'mastererp-dev-module-catalog-reader',
           'TenantConfigManagerFunction':'mastererp-dev-tenant-config-manager',
           'TenantModuleManagerFunction':'mastererp-dev-tenant-module-manager',
           'OnboardingSessionManagerFunction':'mastererp-dev-onboarding-session-manager',
           'OnboardingProgressTrackerFunction':'mastererp-dev-onboarding-progress-tracker',
           'OnboardingProvisionerFunction':'mastererp-dev-onboarding-provisioner',
           'TenantCreatorFunction':'mastererp-dev-tenant-creator'}
REQUIRED_PARAMETERS={
    'DatabaseHost':'mastererp-dev-data.ctoq2s2gkhm8.us-west-1.rds.amazonaws.com',
    'DatabaseName':'mastererp',
    'DatabaseSecretArn':'arn:aws:secretsmanager:us-west-1:277352717693:secret:mastererp/dev/database/application-kXansa',
    'CognitoUserPoolId':'us-west-1_oCn3VipDO',
    'CognitoAppClientId':'56psiha6rtmsu8qklace85k8m0',
    'EnableLambdaVpc':'true',
    'VpcSubnetIds':'subnet-03588dfad2cf9d1e1,subnet-06fc0b76f1e6167ad',
    'LambdaSecurityGroupIds':'sg-00d5917aa994d3753',
}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',default='mastererp-admin');parser.add_argument('--artifact',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--execute',action='store_true')
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    s=boto3.Session(profile_name=args.profile,region_name='us-west-1')
    assert s.client('sts').get_caller_identity()['Account']=='277352717693'
    c=s.client('cloudformation');l=s.client('lambda');a=s.client('apigatewayv2');s3=s.client('s3')
    stack=c.describe_stacks(StackName=STACK)['Stacks'][0]
    assert stack['StackStatus'] in ('CREATE_COMPLETE','UPDATE_COMPLETE','UPDATE_ROLLBACK_COMPLETE')
    original=c.get_template(StackName=STACK,TemplateStage='Original')['TemplateBody']
    original=yaml.safe_load(original) if isinstance(original,str) else original
    desired=assemble();candidate=copy.deepcopy(original)
    for key in REQUIRED_PARAMETERS:
        candidate['Parameters'][key]=copy.deepcopy(desired['Parameters'][key])
    for key in RETIRED:
        candidate['Resources'].pop(key,None)
    candidate['Outputs'].pop('DbMigratorFunctionName',None)
    candidate['Resources']['TenantCreatorFunction']['Properties']['Code'] = (
        desired['Resources']['TenantCreatorFunction']['Properties']['Code'])
    tenant_env=candidate['Resources']['TenantCreatorFunction']['Properties']['Environment']['Variables']
    tenant_env['DATABASE_HOST']=REQUIRED_PARAMETERS['DatabaseHost']
    tenant_env['DATABASE_NAME']=REQUIRED_PARAMETERS['DatabaseName']
    tenant_env['DATABASE_SECRET_ARN']=REQUIRED_PARAMETERS['DatabaseSecretArn']
    tenant_env['COGNITO_USER_POOL_ID']=REQUIRED_PARAMETERS['CognitoUserPoolId']
    tenant_env['COGNITO_APP_CLIENT_ID']=REQUIRED_PARAMETERS['CognitoAppClientId']
    tenant_env['COGNITO_ISSUER']=(
        'https://cognito-idp.us-west-1.amazonaws.com/'
        +REQUIRED_PARAMETERS['CognitoUserPoolId'])
    candidate['Resources']['TenantCreatorFunctionRole'] = desired['Resources']['TenantCreatorFunctionRole']
    reconcile_owner(candidate, l.get_function_configuration(FunctionName=FUNCTIONS['TenantCreatorFunction']))
    guard(original);guard(candidate)
    changed={k for k in original['Resources'] if original['Resources'][k]!=candidate['Resources'].get(k)}
    original_resources=set(original['Resources']);candidate_resources=set(candidate['Resources'])
    retired_present=RETIRED & original_resources
    unexpected=changed-ALLOWED-RETIRED
    if unexpected or original_resources-candidate_resources!=retired_present or candidate_resources-original_resources:
        raise ValueError('Unsafe stack drift: changed='+','.join(sorted(unexpected))
            +'; missing='+','.join(sorted(original_resources-candidate_resources))
            +'; added='+','.join(sorted(candidate_resources-original_resources)))
    for k in original:
        if k not in ('Resources','Parameters','Metadata','Outputs'): assert original[k]==candidate[k],k
    unchanged_parameters=set(original['Parameters'])-set(REQUIRED_PARAMETERS)
    assert all(original['Parameters'][key]==candidate['Parameters'][key]
        for key in unchanged_parameters)
    function_configs={}
    for logical,name in FUNCTIONS.items():
        assert c.describe_stack_resource(StackName=STACK,LogicalResourceId=logical)['StackResourceDetail']['PhysicalResourceId']==name
        config=l.get_function_configuration(FunctionName=name)
        assert config['Runtime']=='python3.12' and config['Architectures']==['x86_64']
        function_configs[name]=config
    api_id=c.describe_stack_resource(StackName=STACK,LogicalResourceId='AdminHttpApi')['StackResourceDetail']['PhysicalResourceId']
    assert api_id=='qx8nmypdhi' and a.get_api(ApiId=api_id)['Name']=='mastererp-dev-admin-api'
    baseline=inventory(a)
    (args.output/'original.json').write_text(json.dumps(original,indent=2))
    previous={x['ParameterKey']:x['ParameterValue'] for x in stack['Parameters']}
    bucket=previous.get('ReviewedArtifactBucket') or previous['OnboardingCodeUri'].removeprefix('s3://').split('/')[0]
    assert s3.get_bucket_location(Bucket=bucket)['LocationConstraint']=='us-west-1'
    raw=args.artifact.read_bytes();sha=hashlib.sha256(raw).hexdigest();key='mastererp-dev-onboarding/reviewed/'+sha+'.zip'
    s3.put_object(Bucket=bucket,Key=key,Body=raw,ContentType='application/zip',ServerSideEncryption='AES256')
    assert all(REQUIRED_PARAMETERS.values())
    params=[{'ParameterKey':x['ParameterKey'],'UsePreviousValue':True}
        for x in stack['Parameters']
        if x['ParameterKey'] not in set(REQUIRED_PARAMETERS)|{'ReviewedArtifactBucket','ReviewedArtifactKey'}]
    params += [{'ParameterKey':key,'ParameterValue':value}
        for key,value in REQUIRED_PARAMETERS.items()]
    params += [{'ParameterKey':'ReviewedArtifactBucket','ParameterValue':bucket},{'ParameterKey':'ReviewedArtifactKey','ParameterValue':key}]
    change='foundation-repair-'+str(int(time.time()))
    result=c.create_change_set(StackName=STACK,ChangeSetName=change,ChangeSetType='UPDATE',
        TemplateBody=json.dumps(candidate),Parameters=params,Capabilities=['CAPABILITY_IAM','CAPABILITY_AUTO_EXPAND'])
    c.get_waiter('change_set_create_complete').wait(StackName=STACK,ChangeSetName=change)
    plan=c.describe_change_set(StackName=STACK,ChangeSetName=change)
    (args.output/'change-set.json').write_text(json.dumps(plan,default=str,indent=2))
    changes=[x['ResourceChange'] for x in plan['Changes']]
    print(json.dumps([{'action':x['Action'],'logical':x['LogicalResourceId'],'replacement':x.get('Replacement')} for x in changes],indent=2))
    # Native API resources cannot regenerate routes on a function-code update.
    # Existing integration URI references may be predicted dynamically, but their
    # declarations and all API properties must remain identical.
    before=c.get_template(StackName=STACK,TemplateStage='Processed')['TemplateBody']
    after=c.get_template(StackName=STACK,ChangeSetName=change,TemplateStage='Processed')['TemplateBody']
    before=yaml.safe_load(before) if isinstance(before,str) else before
    after=yaml.safe_load(after) if isinstance(after,str) else after
    canonical=lambda value:json.loads(json.dumps(value,sort_keys=True))
    assert canonical(before['Resources']['AdminHttpApi'])==canonical(after['Resources']['AdminHttpApi']),'API definition changed'
    for item in changes:
        name=item['LogicalResourceId']
        if item['Action']=='Remove':
            assert name in RETIRED and item['ResourceType'] in {
                'AWS::Lambda::Function','AWS::IAM::Role'},'Unexpected removal'
            continue
        assert item['Action']=='Modify' and item.get('Replacement','False')=='False','Unsafe replacement/add/delete'
        if item['ResourceType']=='AWS::ApiGatewayV2::Integration':
            assert original['Resources'][name]==candidate['Resources'][name]
            assert item['Details'] and all(detail['Evaluation']=='Dynamic'
                and detail.get('CausingEntity') in {key+'.Arn' for key in FUNCTIONS}
                and detail['Target']['Name']=='IntegrationUri' for detail in item['Details'])
        else:
            assert name in ALLOWED,'Unexpected resource change'

    if not args.execute:
        print('Reviewed change set prepared, not executed: '+change);return
    c.execute_change_set(StackName=STACK,ChangeSetName=change)
    c.get_waiter('stack_update_complete').wait(StackName=STACK)
    deployed=c.describe_stacks(StackName=STACK)['Stacks'][0]
    deployed_parameters={item['ParameterKey']:item['ParameterValue']
        for item in deployed['Parameters']}
    assert all(deployed_parameters[key]==value
        for key,value in REQUIRED_PARAMETERS.items())
    assert fingerprint(inventory(a))==fingerprint(baseline), 'API graph/configuration changed'
    for logical,name in FUNCTIONS.items():
        conf=l.get_function_configuration(FunctionName=name)
        assert conf['State']=='Active' and conf['LastUpdateStatus']=='Successful'
        before=function_configs[name]
        assert conf['VpcConfig']['SubnetIds']==before['VpcConfig']['SubnetIds']
        assert conf['VpcConfig']['SecurityGroupIds']==before['VpcConfig']['SecurityGroupIds']
        if logical=='TenantCreatorFunction':
            code_changed=(original['Resources'][logical]['Properties']['Code']!=
                candidate['Resources'][logical]['Properties']['Code'])
            expected_sha=(base64.b64encode(hashlib.sha256(raw).digest()).decode()
                if code_changed else before['CodeSha256'])
            assert conf['CodeSha256']==expected_sha
            env=conf['Environment']['Variables']
            assert env['DATABASE_HOST']==REQUIRED_PARAMETERS['DatabaseHost']
            assert env['DATABASE_NAME']==REQUIRED_PARAMETERS['DatabaseName']
            assert env['DATABASE_SECRET_ARN']==REQUIRED_PARAMETERS['DatabaseSecretArn']
            assert env['COGNITO_USER_POOL_ID']==REQUIRED_PARAMETERS['CognitoUserPoolId']
            assert env['COGNITO_APP_CLIENT_ID']==REQUIRED_PARAMETERS['CognitoAppClientId']
            assert env['COGNITO_ISSUER']==(
                'https://cognito-idp.us-west-1.amazonaws.com/'
                +REQUIRED_PARAMETERS['CognitoUserPoolId'])
    print('Selective Onboarding repair complete; API routes/integrations/CORS preserved.')

if __name__=='__main__':main()
