"""Deploy only purchase invoice objects through the existing Finance parent (DEV)."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import time
import boto3
import yaml
from deploy_administration import assemble

ROOT = Path(__file__).resolve().parents[1]
PARENT = 'mastererp-dev-finance'
CHILD = 'mastererp-dev-administration'
ADDED = {'InvoiceReceiptCloseRoute', 'InvoiceReceiptClosePermission'}


def review_templates(old,new):
    if set(new['Resources'])-set(old['Resources']) != ADDED or set(old['Resources'])-set(new['Resources']):
        raise ValueError('Only the receipt-close route and Lambda permission may be added')
    for name,resource in old['Resources'].items():
        expected=copy.deepcopy(resource)
        if name=='AdministrationInvoiceBucket':
            actual=copy.deepcopy(new['Resources'][name]['Properties'].get('CorsConfiguration'))
            origins=actual['CorsRules'][0]['AllowedOrigins']
            additions=[{'Fn::Sub':'https://inventario-${Environment}.uonify.com'},
                       {'Fn::If':['InvoiceFilesDev','http://127.0.0.1:5182',{'Ref':'AWS::NoValue'}]}]
            for addition in additions:
                if origins.count(addition)!=1:raise ValueError('Expected Inventory invoice CORS origin missing or duplicated')
                origins.remove(addition)
            if expected['Properties'].get('CorsConfiguration')!=actual:
                raise ValueError('Invoice CORS may only add the Inventory DEV origins')
            expected['Properties']['CorsConfiguration']=new['Resources'][name]['Properties']['CorsConfiguration']
        if name=='ComprasFunction':
            expected['Properties']['Environment']['Variables']['INVOICE_FILES_BUCKET']={'Ref':'AdministrationInvoiceBucket'}
        if name=='ComprasRole':
            def canonical(policies):
                normalized=copy.deepcopy(policies)
                for policy in normalized:
                    for statement in policy.get('PolicyDocument',{}).get('Statement',[]):
                        if isinstance(statement.get('Action'),str):statement['Action']=[statement['Action']]
                return normalized
            if canonical(expected['Properties']['Policies'])!=canonical(new['Resources'][name]['Properties']['Policies']):
                raise ValueError('Compras IAM permissions must remain exactly as deployed')
        if expected!=new['Resources'][name]:raise ValueError('Foreign change: '+name)
    if old['Parameters']!=new['Parameters']:raise ValueError('Parameter changes forbidden')


def review_changes(changes,parent=False):
    for wrapper in changes:
        item=wrapper['ResourceChange'];name=item['LogicalResourceId']
        if item.get('Replacement','False')!='False' or item['Action'] not in ('Add','Modify'):
            raise ValueError('Deletion/replacement forbidden: '+name)
        if parent:
            if name!='Administration' or item['Action']!='Modify':raise ValueError('Foreign parent change')
        elif item['Action']=='Add':
            if name not in ADDED:raise ValueError('Unexpected addition: '+name)
        else:
            allowed={'ComprasFunction':{'Code','Environment'},'ComprasRole':{'Policies'},'ComprasIntegrationRecovered':{'IntegrationUri'},
                     'AdministrationInvoiceBucket':{'CorsConfiguration'},'AdministrationInvoiceBucketPolicy':{'PolicyDocument'}}
            details=item.get('Details',[])
            if name=='ComprasFunction':
                details=[d for d in details if not (d.get('Target',{}).get('Name')=='Role' and d.get('ChangeSource')=='ResourceAttribute' and d.get('CausingEntity')=='ComprasRole.Arn' and d.get('Evaluation')=='Dynamic')]
            if name in ('ComprasRole','AdministrationInvoiceBucketPolicy'):
                target='Policies' if name=='ComprasRole' else 'PolicyDocument'
                preserved=[d for d in details if d.get('Target',{}).get('Name')==target
                           and d.get('ChangeSource')=='ResourceAttribute'
                           and d.get('CausingEntity')=='AdministrationInvoiceBucket.Arn'
                           and d.get('Evaluation')=='Dynamic']
                if len(preserved)!=len(details):raise ValueError('IAM change beyond the existing invoice bucket reference')
                details=preserved
            if name not in allowed or not details or any(d.get('Target',{}).get('Name') not in allowed[name] for d in details):
                raise ValueError('Foreign child modification: '+name)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase',choices=['prepare','execute','verify'])
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--artifact',type=Path)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    session=boto3.Session(profile_name='mastererp-admin',region_name='us-west-1')
    if session.client('sts').get_caller_identity()['Account']!='277352717693':raise ValueError('Wrong account')
    cfn=session.client('cloudformation');api=session.client('apigatewayv2');s3=session.client('s3');lam=session.client('lambda')
    if api.get_api(ApiId='qx8nmypdhi')['Name']!='mastererp-dev-admin-api':raise ValueError('Wrong API')
    owner=cfn.describe_stack_resource(StackName='mastererp-dev-onboarding',LogicalResourceId='AdminHttpApi')['StackResourceDetail']
    if owner['PhysicalResourceId']!='qx8nmypdhi':raise ValueError('API ownership changed')
    def template(name):
        body=cfn.get_template(StackName=name,TemplateStage='Original')['TemplateBody']
        return yaml.safe_load(body) if isinstance(body,str) else body
    def items(operation):
        return [v for page in api.get_paginator(operation).paginate(ApiId='qx8nmypdhi') for v in page.get('Items',[])]
    def resources():
        return [v for page in cfn.get_paginator('list_stack_resources').paginate(StackName=CHILD) for v in page['StackResourceSummaries']]
    record=args.output/'plan.json'
    if args.phase=='prepare':
        state=cfn.describe_stacks(StackName=PARENT)['Stacks'][0]
        if state['StackStatus']!='UPDATE_COMPLETE':raise ValueError('Finance stack not stable')
        child=cfn.describe_stacks(StackName=CHILD)['Stacks'][0]
        if child.get('ParentId')!=state['StackId']:raise ValueError('Nested ownership changed')
        old=template(CHILD);_,new=assemble();review_templates(old,new)
        params={p['ParameterKey']:p['ParameterValue'] for p in state['Parameters']}
        bucket=params['ArtifactBucket']
        if s3.get_bucket_location(Bucket=bucket)['LocationConstraint']!='us-west-1':raise ValueError('Wrong artifact region')
        if not all(s3.get_public_access_block(Bucket=bucket)['PublicAccessBlockConfiguration'].values()):raise ValueError('Artifact bucket must be private')
        if not args.artifact:raise ValueError('Compras artifact required')
        blob=args.artifact.read_bytes();digest=hashlib.sha256(blob).hexdigest()
        key='mastererp/dev/administration/invoice-objects/'+digest+'.zip'
        s3.put_object(Bucket=bucket,Key=key,Body=blob,ContentType='application/zip',ServerSideEncryption='AES256')
        body=json.dumps(new,sort_keys=True,separators=(',',':')).encode();tkey='mastererp/dev/finance/templates/'+hashlib.sha256(body).hexdigest()+'.json'
        s3.put_object(Bucket=bucket,Key=tkey,Body=body,ContentType='application/json',ServerSideEncryption='AES256')
        updates={'ComprasArtifactKey':key,'AdministrationTemplateUrl':f'https://{bucket}.s3.us-west-1.amazonaws.com/{tkey}'}
        values=[{'ParameterKey':name,**({'ParameterValue':updates[name]} if name in updates else {'UsePreviousValue':True})} for name in params]
        before={'routes':items('get_routes'),'integrations':items('get_integrations'),
                'cors':api.get_api(ApiId='qx8nmypdhi').get('CorsConfiguration'),
                'resources':resources()}
        (args.output/'before.json').write_text(json.dumps(before,default=str,indent=2))
        (args.output/'previous-child-template.json').write_text(json.dumps(old,indent=2))
        (args.output/'rollback-parameters.json').write_text(json.dumps({k:params[k] for k in updates},indent=2))
        name='invoice-objects-'+str(int(time.time()))
        cfn.create_change_set(StackName=PARENT,ChangeSetName=name,UsePreviousTemplate=True,ChangeSetType='UPDATE',
                              Parameters=values,Capabilities=['CAPABILITY_IAM','CAPABILITY_AUTO_EXPAND'],IncludeNestedStacks=True)
        cfn.get_waiter('change_set_create_complete').wait(StackName=PARENT,ChangeSetName=name)
        plan=cfn.describe_change_set(StackName=PARENT,ChangeSetName=name);review_changes(plan.get('Changes',[]),True)
        nested=[]
        for entry in plan.get('Changes',[]):
            change_id=entry['ResourceChange'].get('ChangeSetId')
            if change_id:
                part=cfn.describe_change_set(ChangeSetName=change_id);review_changes(part.get('Changes',[]));nested.append(part)
        if not nested:raise ValueError('Nested change set required for review')
        (args.output/'review.json').write_text(json.dumps({'parent':plan,'nested':nested},default=str,indent=2))
        record.write_text(json.dumps({'change_set':name,'zip_sha256':digest,'bucket':f'mastererp-dev-finance-invoices-277352717693-us-west-1'}))
        print(json.dumps({'status':'prepared','change_set':name,'changes':[[x['ResourceChange']['Action'],x['ResourceChange']['LogicalResourceId']] for part in nested for x in part.get('Changes',[])]}))
    elif args.phase=='execute':
        saved=json.loads(record.read_text());plan=cfn.describe_change_set(StackName=PARENT,ChangeSetName=saved['change_set'])
        if plan['ExecutionStatus']!='AVAILABLE':raise ValueError('Plan unavailable')
        review_changes(plan.get('Changes',[]),True)
        for entry in plan.get('Changes',[]):
            part=cfn.describe_change_set(ChangeSetName=entry['ResourceChange']['ChangeSetId']);review_changes(part.get('Changes',[]))
        cfn.execute_change_set(StackName=PARENT,ChangeSetName=saved['change_set'])
        print(json.dumps({'status':'execution_started','change_set':saved['change_set']}))
    else:
        saved=json.loads(record.read_text());before=json.loads((args.output/'before.json').read_text())
        if cfn.describe_stacks(StackName=PARENT)['Stacks'][0]['StackStatus']!='UPDATE_COMPLETE':raise ValueError('Stack not complete')
        routes={r['RouteId']:r for r in items('get_routes')};integrations={r['IntegrationId']:r for r in items('get_integrations')}
        if any(routes.get(r['RouteId'])!=r for r in before['routes']):raise ValueError('Existing route changed')
        if any(integrations.get(r['IntegrationId'])!=r for r in before['integrations']):raise ValueError('Existing integration changed')
        if api.get_api(ApiId='qx8nmypdhi').get('CorsConfiguration')!=before['cors']:raise ValueError('CORS changed')
        after={r['LogicalResourceId']:r for r in resources()}
        for r in before['resources']:
            if after[r['LogicalResourceId']]['PhysicalResourceId']!=r['PhysicalResourceId']:raise ValueError('Physical ID changed')
        conf=lam.get_function_configuration(FunctionName='mastererp-dev-adm-compras')
        if conf['State']!='Active' or conf['LastUpdateStatus']!='Successful':raise ValueError('Lambda not ready')
        block=s3.get_public_access_block(Bucket=saved['bucket'])['PublicAccessBlockConfiguration']
        if not all(block.values()) or s3.get_bucket_versioning(Bucket=saved['bucket'])['Status']!='Enabled':raise ValueError('Bucket protection missing')
        print(json.dumps({'status':'verified','lambda':conf['FunctionArn'],'api':'qx8nmypdhi','bucket':saved['bucket'],'existing_ids_routes_integrations_cors':'preserved'}))


if __name__=='__main__':main()
