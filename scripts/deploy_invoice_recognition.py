"""Reviewed DEV recognition update through Finance; no SQL or network resources."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import time
import boto3
import yaml
from deploy_administration import assemble
from finance_template import backend_template

ROOT=Path(__file__).resolve().parents[1]
PARENT='mastererp-dev-finance'
CHILD='mastererp-dev-administration'
ADDED={'InvoiceRecognition'+suffix for suffix in ('Function','Role','LogGroup','S3Permission','StartRoute','StartPermission','ReadRoute','ReadPermission')}


def review_templates(old,new,parent_old,parent_new):
    if set(new['Resources'])-set(old['Resources'])!=ADDED or set(old['Resources'])-set(new['Resources']):raise ValueError('Unexpected resource addition/removal')
    for name,resource in old['Resources'].items():
        expected=copy.deepcopy(resource)
        if name=='ComprasFunction':expected['Properties']['Environment']['Variables']['INVOICE_RECOGNITION_ENABLED']='true'
        elif name=='ComprasRole':
            policy=new['Resources'][name]['Properties']['Policies'][-1]
            if policy!={'PolicyName':'InvoiceRecognitionJobs','PolicyDocument':{'Version':'2012-10-17','Statement':[
                {'Effect':'Allow','Action':'s3:PutObject','Resource':{'Fn::Sub':'${AdministrationInvoiceBucket.Arn}/invoice-recognition/requests/tenants/*/companies/*/orders/*'}},
                {'Effect':'Allow','Action':'s3:GetObject','Resource':{'Fn::Sub':'${AdministrationInvoiceBucket.Arn}/invoice-recognition/results/tenants/*/companies/*/orders/*'}}]}}:raise ValueError('Unexpected Compras permission')
            expected['Properties']['Policies'].append(policy)
        elif name=='AdministrationInvoiceBucket':
            expected['DependsOn']=['InvoiceRecognitionS3Permission']
            expected['Properties']['NotificationConfiguration']=new['Resources'][name]['Properties']['NotificationConfiguration']
            expected['Properties']['LifecycleConfiguration']=new['Resources'][name]['Properties']['LifecycleConfiguration']
            notify=expected['Properties']['NotificationConfiguration']['LambdaConfigurations']
            if len(notify)!=1 or notify[0]['Filter']['S3Key']['Rules']!=[{'Name':'prefix','Value':'invoice-recognition/requests/'}]:raise ValueError('Unexpected S3 event prefix')
            lifecycle=expected['Properties']['LifecycleConfiguration']['Rules']
            if len(lifecycle)!=1 or lifecycle[0]['Prefix']!='invoice-recognition/':raise ValueError('Invoice retention cannot change')
        if expected!=new['Resources'][name]:raise ValueError('Foreign resource change: '+name)
    old_params=copy.deepcopy(old['Parameters']);old_params['InvoiceRecognitionArtifactKey']=new['Parameters']['InvoiceRecognitionArtifactKey']
    if old_params!=new['Parameters']:raise ValueError('Foreign child parameter change')
    expected=copy.deepcopy(parent_old);expected['Parameters']['InvoiceRecognitionArtifactKey']=parent_new['Parameters']['InvoiceRecognitionArtifactKey']
    expected['Resources']['Administration']['Properties']['Parameters']['InvoiceRecognitionArtifactKey']={'Ref':'InvoiceRecognitionArtifactKey'}
    if expected!=parent_new:raise ValueError('Foreign Finance parent change')
    worker=new['Resources']['InvoiceRecognitionFunction']['Properties']
    if 'VpcConfig' in worker or worker['Runtime']!='python3.12':raise ValueError('Worker must not access private RDS network')


def review_changes(changes,parent=False,worker_only=False):
    for entry in changes:
        item=entry['ResourceChange'];name=item['LogicalResourceId']
        if item.get('Replacement','False')!='False' or item['Action'] not in ('Add','Modify'):raise ValueError('Replacement/deletion forbidden')
        if parent:
            if name!='Administration' or item['Action']!='Modify':raise ValueError('Foreign parent change')
        elif worker_only:
            if item['Action']!='Modify':raise ValueError('Code update cannot add resources')
            if name=='InvoiceRecognitionFunction' and item.get('Details') and all(d.get('Target',{}).get('Name')=='Code' for d in item['Details']):continue
            references={'AdministrationInvoiceBucket':('NotificationConfiguration','InvoiceRecognitionFunction.Arn'),
                'AdministrationInvoiceBucketPolicy':('PolicyDocument','AdministrationInvoiceBucket.Arn'),
                'ComprasRole':('Policies','AdministrationInvoiceBucket.Arn'),
                'ComprasIntegrationRecovered':('IntegrationUri','ComprasFunction.Arn')}
            if name in references and item.get('Details') and all(d.get('Evaluation')=='Dynamic' and d.get('ChangeSource')=='ResourceAttribute' and (d.get('Target',{}).get('Name'),d.get('CausingEntity'))==references[name] for d in item['Details']):continue
            if name=='ComprasFunction' and item.get('Details') and all(d.get('Evaluation')=='Dynamic' and ((d.get('Target',{}).get('Name')=='Role' and d.get('CausingEntity')=='ComprasRole.Arn') or (d.get('Target',{}).get('Name')=='Environment' and d.get('CausingEntity')=='AdministrationInvoiceBucket')) for d in item['Details']):continue
            raise ValueError('Only worker code may change: '+name)
        elif item['Action']=='Add':
            if name not in ADDED:raise ValueError('Foreign added resource')
        else:
            if name=='AdministrationInvoiceBucketPolicy' and item.get('Details') and all(d.get('Target',{}).get('Name')=='PolicyDocument' and d.get('Evaluation')=='Dynamic' and d.get('ChangeSource')=='ResourceAttribute' and d.get('CausingEntity')=='AdministrationInvoiceBucket.Arn' for d in item['Details']):continue
            allowed={'AdministrationInvoiceBucket':{'NotificationConfiguration','LifecycleConfiguration'},'ComprasFunction':{'Code','Environment'},'ComprasRole':{'Policies'},'ComprasIntegrationRecovered':{'IntegrationUri'}}
            details=item.get('Details',[])
            if name=='ComprasFunction':details=[d for d in details if not (d.get('Target',{}).get('Name')=='Role' and d.get('ChangeSource')=='ResourceAttribute' and d.get('CausingEntity')=='ComprasRole.Arn')]
            if name not in allowed or not details or any(d.get('Target',{}).get('Name') not in allowed[name] for d in details):raise ValueError('Foreign modification: '+name)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('phase',choices=['prepare','prepare-worker-update','execute','verify'])
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--purchases',type=Path);parser.add_argument('--worker',type=Path)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    s=boto3.Session(profile_name='mastererp-admin',region_name='us-west-1')
    if s.client('sts').get_caller_identity()['Account']!='277352717693':raise ValueError('Wrong account')
    c=s.client('cloudformation');api=s.client('apigatewayv2');store=s.client('s3');lam=s.client('lambda')
    if api.get_api(ApiId='qx8nmypdhi')['Name']!='mastererp-dev-admin-api':raise ValueError('Wrong API')
    if c.describe_stack_resource(StackName='mastererp-dev-onboarding',LogicalResourceId='AdminHttpApi')['StackResourceDetail']['PhysicalResourceId']!='qx8nmypdhi':raise ValueError('API owner changed')
    def template(name):
        value=c.get_template(StackName=name,TemplateStage='Original')['TemplateBody'];return yaml.safe_load(value) if isinstance(value,str) else value
    def resources():return [x for p in c.get_paginator('list_stack_resources').paginate(StackName=CHILD) for x in p['StackResourceSummaries']]
    def routes(operation):return [x for p in api.get_paginator(operation).paginate(ApiId='qx8nmypdhi') for x in p.get('Items',[])]
    record=args.output/'plan.json'
    if args.phase=='prepare-worker-update':
        state=c.describe_stacks(StackName=PARENT)['Stacks'][0]
        if state['StackStatus']!='UPDATE_COMPLETE' or args.worker is None:raise ValueError('Stable parent and worker ZIP required')
        params={x['ParameterKey']:x['ParameterValue'] for x in state['Parameters']};bucket=params['ArtifactBucket']
        blob=args.worker.read_bytes();key='mastererp/dev/administration/invoice-recognition/worker/'+hashlib.sha256(blob).hexdigest()+'.zip'
        store.put_object(Bucket=bucket,Key=key,Body=blob,ContentType='application/zip',ServerSideEncryption='AES256')
        before={'resources':resources(),'routes':routes('get_routes'),'integrations':routes('get_integrations'),'cors':api.get_api(ApiId='qx8nmypdhi').get('CorsConfiguration')}
        (args.output/'before.json').write_text(json.dumps(before,default=str,indent=2))
        name='invoice-recognition-code-'+str(int(time.time()))
        values=[{'ParameterKey':p,**({'ParameterValue':key} if p=='InvoiceRecognitionArtifactKey' else {'UsePreviousValue':True})} for p in params]
        c.create_change_set(StackName=PARENT,ChangeSetName=name,ChangeSetType='UPDATE',UsePreviousTemplate=True,Parameters=values,Capabilities=['CAPABILITY_IAM','CAPABILITY_AUTO_EXPAND'],IncludeNestedStacks=True)
        c.get_waiter('change_set_create_complete').wait(StackName=PARENT,ChangeSetName=name)
        plan=c.describe_change_set(StackName=PARENT,ChangeSetName=name);review_changes(plan.get('Changes',[]),True)
        nested=[c.describe_change_set(ChangeSetName=x['ResourceChange']['ChangeSetId']) for x in plan.get('Changes',[])]
        (args.output/'review.json').write_text(json.dumps({'parent':plan,'nested':nested},default=str,indent=2))
        for part in nested:review_changes(part.get('Changes',[]),worker_only=True)
        record.write_text(json.dumps({'change_set':name,'worker_only':True}));print(json.dumps({'status':'prepared','change_set':name,'worker_code_only':True}))
    elif args.phase=='prepare':
        state=c.describe_stacks(StackName=PARENT)['Stacks'][0]
        if state['StackStatus'] not in ('UPDATE_COMPLETE','UPDATE_ROLLBACK_COMPLETE'):raise ValueError('Parent not stable')
        if c.describe_stacks(StackName=CHILD)['Stacks'][0]['ParentId']!=state['StackId']:raise ValueError('Child owner changed')
        old=template(CHILD);parent_old=template(PARENT);_,new=assemble();parent_new=backend_template(json.loads((ROOT/'modules/2.2-finance/resources.yml').read_text()))
        review_templates(old,new,parent_old,parent_new)
        params={x['ParameterKey']:x['ParameterValue'] for x in state['Parameters']};bucket=params['ArtifactBucket']
        invoice_bucket='mastererp-dev-finance-invoices-277352717693-us-west-1'
        notifications=store.get_bucket_notification_configuration(Bucket=invoice_bucket)
        if any(notifications.get(key) for key in ('LambdaFunctionConfigurations','TopicConfigurations','QueueConfigurations','EventBridgeConfiguration')):raise ValueError('Existing notification owner must be reconciled before adding recognition')
        try:
            if store.get_bucket_lifecycle_configuration(Bucket=invoice_bucket).get('Rules'):raise ValueError('Existing lifecycle owner must be reconciled')
        except store.exceptions.ClientError as error:
            if error.response.get('Error',{}).get('Code')!='NoSuchLifecycleConfiguration':raise
        if store.get_bucket_location(Bucket=bucket)['LocationConstraint']!='us-west-1' or not all(store.get_public_access_block(Bucket=bucket)['PublicAccessBlockConfiguration'].values()):raise ValueError('Artifact bucket must be private in California')
        updates={}
        for name,path in [('ComprasArtifactKey',args.purchases),('InvoiceRecognitionArtifactKey',args.worker)]:
            if path is None:raise ValueError('Both artifacts required')
            blob=path.read_bytes();key='mastererp/dev/administration/invoice-recognition/'+name+'/'+hashlib.sha256(blob).hexdigest()+'.zip'
            store.put_object(Bucket=bucket,Key=key,Body=blob,ContentType='application/zip',ServerSideEncryption='AES256');updates[name]=key
        blob=json.dumps(new,sort_keys=True,separators=(',',':')).encode();key='mastererp/dev/finance/templates/'+hashlib.sha256(blob).hexdigest()+'.json'
        store.put_object(Bucket=bucket,Key=key,Body=blob,ContentType='application/json',ServerSideEncryption='AES256');updates['AdministrationTemplateUrl']=f'https://{bucket}.s3.us-west-1.amazonaws.com/{key}'
        before={'resources':resources(),'routes':routes('get_routes'),'integrations':routes('get_integrations'),'cors':api.get_api(ApiId='qx8nmypdhi').get('CorsConfiguration')}
        (args.output/'before.json').write_text(json.dumps(before,default=str,indent=2));(args.output/'previous-child.json').write_text(json.dumps(old,indent=2));(args.output/'previous-parent.json').write_text(json.dumps(parent_old,indent=2))
        name='invoice-recognition-'+str(int(time.time()))
        values=[{'ParameterKey':key,**({'ParameterValue':updates[key]} if key in updates else {'UsePreviousValue':True})} for key in parent_new['Parameters']]
        c.create_change_set(StackName=PARENT,ChangeSetName=name,ChangeSetType='UPDATE',TemplateBody=json.dumps(parent_new),Parameters=values,Capabilities=['CAPABILITY_IAM','CAPABILITY_AUTO_EXPAND'],IncludeNestedStacks=True)
        c.get_waiter('change_set_create_complete').wait(StackName=PARENT,ChangeSetName=name)
        plan=c.describe_change_set(StackName=PARENT,ChangeSetName=name);review_changes(plan.get('Changes',[]),True)
        nested=[c.describe_change_set(ChangeSetName=x['ResourceChange']['ChangeSetId']) for x in plan.get('Changes',[])]
        (args.output/'review.json').write_text(json.dumps({'parent':plan,'nested':nested},default=str,indent=2))
        for part in nested:review_changes(part.get('Changes',[]))
        record.write_text(json.dumps({'change_set':name}));print(json.dumps({'status':'prepared','change_set':name,'changes':[[x['ResourceChange']['Action'],x['ResourceChange']['LogicalResourceId']] for part in nested for x in part.get('Changes',[])]}))
    elif args.phase=='execute':
        saved=json.loads(record.read_text());name=saved['change_set'];plan=c.describe_change_set(StackName=PARENT,ChangeSetName=name)
        if plan['ExecutionStatus']!='AVAILABLE':raise ValueError('Plan unavailable')
        review_changes(plan.get('Changes',[]),True)
        for x in plan.get('Changes',[]):review_changes(c.describe_change_set(ChangeSetName=x['ResourceChange']['ChangeSetId']).get('Changes',[]),worker_only=saved.get('worker_only',False))
        c.execute_change_set(StackName=PARENT,ChangeSetName=name);print('Execution started: '+name)
    else:
        if c.describe_stacks(StackName=PARENT)['Stacks'][0]['StackStatus']!='UPDATE_COMPLETE':raise ValueError('Stack not complete')
        before=json.loads((args.output/'before.json').read_text());after={r['LogicalResourceId']:r for r in resources()}
        for r in before['resources']:
            if after[r['LogicalResourceId']]['PhysicalResourceId']!=r['PhysicalResourceId']:raise ValueError('Physical ID changed')
        for field,operation,key in [('routes','get_routes','RouteId'),('integrations','get_integrations','IntegrationId')]:
            current={r[key]:r for r in routes(operation)}
            if any(current.get(r[key])!=r for r in before[field]):raise ValueError('Existing API resource changed')
        if api.get_api(ApiId='qx8nmypdhi').get('CorsConfiguration')!=before['cors']:raise ValueError('CORS changed')
        for name in ('mastererp-dev-adm-compras','mastererp-dev-adm-facturas-ia'):
            conf=lam.get_function_configuration(FunctionName=name)
            if conf['State']!='Active' or conf['LastUpdateStatus']!='Successful':raise ValueError('Lambda not ready')
            if name.endswith('facturas-ia') and conf.get('VpcConfig',{}).get('VpcId'):raise ValueError('Worker must remain outside RDS VPC')
        print(json.dumps({'status':'verified','existing_resources_preserved':True,'worker':'mastererp-dev-adm-facturas-ia','sql_changes':False,'new_network_resources':False}))


if __name__=='__main__':main()
