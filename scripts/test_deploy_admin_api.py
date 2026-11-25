"""Deployment review guards for additive Admin API installation routing."""
import unittest

from deploy_admin_api import INSTALLATION_ROUTE_KEYS, review, verify_additive_installation
from test_admin_api_model import fixture


def template(resource_type):
    return {'Resources': {'InstallationCreatePermission': {'Type': resource_type}}}


class DeploymentReviewTests(unittest.TestCase):
    def test_additive_verification_preserves_prior_graph_and_checks_new_routes(self):
        _,_,baseline=fixture()
        current=__import__('copy').deepcopy(baseline)
        current['integrations'].append({
            'IntegrationId':'new-integration','IntegrationType':'AWS_PROXY','IntegrationMethod':'POST',
            'IntegrationUri':'arn:aws:lambda:us-west-1:1:function:mastererp-dev-onboarding-session-manager/invocations',
            'PayloadFormatVersion':'2.0','TimeoutInMillis':30000,'ConnectionType':'INTERNET'})
        for index,key in enumerate(INSTALLATION_ROUTE_KEYS):
            current['routes'].append({'RouteId':'new-route-'+str(index),'RouteKey':key,
                'Target':'integrations/new-integration','AuthorizationType':'JWT','AuthorizerId':'auth'})
        baseline['authorizers']=[{'AuthorizerId':'auth'}]
        current['authorizers']=[{'AuthorizerId':'auth'}]
        self.assertEqual(verify_additive_installation(baseline,current),{'routes_added':6,'integrations_added':1})
        current['routes'][-1]['AuthorizationType']='NONE'
        with self.assertRaises(AssertionError):verify_additive_installation(baseline,current)

    def test_non_routing_mutations_are_rejected(self):
        resource={'Type':'AWS::Lambda::Function'}
        plan={'Changes':[{'ResourceChange':{'LogicalResourceId':'Function','ResourceType':resource['Type'],'Action':'Modify','Replacement':'False'}}]}
        with self.assertRaises(AssertionError):
            review(plan,{'Resources':{'Function':resource}},{'Resources':{'Function':resource}},False)

    def test_delete_and_replace_are_rejected(self):
        resource={'Type':'AWS::ApiGatewayV2::Route'}
        for action,replacement in [('Remove','False'),('Modify','True'),('Modify','Conditional')]:
            with self.subTest(action=action,replacement=replacement),self.assertRaises(AssertionError):
                review({'Changes':[{'ResourceChange':{'LogicalResourceId':'Route','ResourceType':resource['Type'],'Action':action,'Replacement':replacement}}]},
                       {'Resources':{'Route':resource}},{'Resources':{'Route':resource}},False)

    def test_routing_additions_require_explicit_scope(self):
        resource={'Type':'AWS::ApiGatewayV2::Route'}
        plan={'Changes':[{'ResourceChange':{'LogicalResourceId':'Route','ResourceType':resource['Type'],'Action':'Add'}}]}
        with self.assertRaises(AssertionError):
            review(plan,{'Resources':{}},{'Resources':{'Route':resource}},False)
        self.assertEqual(len(review(plan,{'Resources':{}},{'Resources':{'Route':resource}},True)),1)

    def test_allows_known_permission_only_as_explicit_addition(self):
        plan={'Changes':[{'ResourceChange':{
            'Action':'Add', 'LogicalResourceId':'InstallationCreatePermission',
            'ResourceType':'AWS::Lambda::Permission', 'Replacement':'False'}}]}
        self.assertEqual(len(review(plan,{'Resources':{}},template('AWS::Lambda::Permission'),True)),1)
        with self.assertRaises(AssertionError):
            review(plan,{'Resources':{}},template('AWS::Lambda::Permission'),False)

    def test_rejects_unknown_or_modified_lambda_permission(self):
        for name,action in [('OtherPermission','Add'),('InstallationCreatePermission','Modify')]:
            with self.subTest(name=name,action=action),self.assertRaises(AssertionError):
                review({'Changes':[{'ResourceChange':{
                    'Action':action, 'LogicalResourceId':name,
                    'ResourceType':'AWS::Lambda::Permission', 'Replacement':'False'}}]},
                    {'Resources':{}},{'Resources':{name:{'Type':'AWS::Lambda::Permission'}}},True)


if __name__=='__main__':
    unittest.main()
