import copy
import unittest

from create_salas_operational_changesets import review_changes as review_targets
from create_salas_adoption_changesets import review_host
from prepare_salas_adoption_control import candidate_template, host_role_candidate, review_changes, FUNCTION


def change(name, kind='AWS::Lambda::Function', action='Modify', replacement='False', details=None):
    return {'ResourceChange': {'LogicalResourceId': name, 'ResourceType': kind,
        'Action': action, 'Replacement': replacement, 'Details': details or []}}


class ChangeReviewTests(unittest.TestCase):
    def test_environment_only_and_dynamic_dependency(self):
        before = {'Resources': {'F': {}, 'I': {'Type': 'AWS::ApiGatewayV2::Integration'}}}
        candidate = copy.deepcopy(before)
        candidate['Resources']['F'] = {'environment': 'new'}
        details = [{'Target': {'Name': 'IntegrationUri'}, 'Evaluation': 'Dynamic',
                    'ChangeSource': 'ResourceAttribute', 'CausingEntity': 'F.Arn'}]
        changes = [change('I', 'AWS::ApiGatewayV2::Integration', details=details),
                   change('F', details=[{'Target': {'Name': 'Environment'}}])]
        self.assertEqual(len(review_targets(changes, {'functions': ['F']}, before, candidate)), 2)
        for bad in [change('F', action='Add'), change('F', replacement='True'),
                    change('F', details=[{'Target': {'Name': 'Code'}}]),
                    change('Unrelated')]:
            with self.assertRaises(ValueError):
                review_targets([bad], {'functions': ['F']}, before, candidate)
        candidate['Resources']['I']['unexpected'] = True
        with self.assertRaises(ValueError):
            review_targets(changes, {'functions': ['F']}, before, candidate)

    def test_adoption_keeps_dependency_artifact_bucket_and_unrelated_resources(self):
        before = {'Resources': {FUNCTION: {'Type': 'AWS::Lambda::Function', 'Properties': {
            'Code': {'S3Bucket': 'existing', 'S3Key': 'old.zip', 'S3ObjectVersion': 'old-version'},
            'Environment': {'Variables': {'CONTROL_PLANE_CALLER_ROLE_ARN': 'existing-role', 'KEEP': 'value'}}}},
            'InstallationControlIntegration': {'Type': 'AWS::ApiGatewayV2::Integration'},
            'Other': {'Type': 'AWS::S3::Bucket'}}}
        saved = copy.deepcopy(before)
        result = candidate_template(before, 'reviewed.zip')
        self.assertEqual(before, saved)
        self.assertEqual(result['Resources']['Other'], before['Resources']['Other'])
        code = result['Resources'][FUNCTION]['Properties']['Code']
        self.assertEqual(code, {'S3Bucket': 'existing', 'S3Key': 'reviewed.zip'})
        env = result['Resources'][FUNCTION]['Properties']['Environment']['Variables']
        self.assertEqual(env['KEEP'], 'value')
        with self.assertRaises(ValueError):
            review_changes([change(FUNCTION, details=[{'Target': {'Name': 'Role'}}])], before, result)
        with self.assertRaises(ValueError):
            review_changes([change('Other', action='Remove')], before, result)

    def test_host_role_adds_only_one_narrow_route_and_is_idempotent(self):
        original = {'Resources': {'InstanceRole': {'Properties': {'Policies': [{'PolicyDocument': {
            'Statement': [{'Sid': 'InvokeMasterErpInstallationControl', 'Action': 'execute-api:Invoke',
                'Resource': [{'Fn::Sub': 'arn:aws:execute-api:${AWS::Region}:${AWS::AccountId}:api/*/POST/v1/installations/*/plans'}]}]}}]}},
            'HostInstance': {'Properties': {'Keep': 'unchanged'}}}}
        candidate = host_role_candidate(original)
        self.assertEqual(candidate['Resources']['HostInstance'], original['Resources']['HostInstance'])
        self.assertEqual(host_role_candidate(candidate), candidate)
        self.assertEqual(review_host([change('InstanceRole', 'AWS::IAM::Role', details=[{'Target': {'Name': 'Policies'}}])], original, candidate)[0]['ResourceChange']['LogicalResourceId'], 'InstanceRole')
        with self.assertRaises(ValueError):
            review_host([change('HostInstance', 'AWS::EC2::Instance')], original, candidate)
        old = original['Resources']['InstanceRole']['Properties']['Policies'][0]['PolicyDocument']['Statement'][0]['Resource']
        new = candidate['Resources']['InstanceRole']['Properties']['Policies'][0]['PolicyDocument']['Statement'][0]['Resource']
        self.assertEqual(new[:-1], old)
        self.assertTrue(new[-1]['Fn::Sub'].endswith('/POST/v1/installations/*/managed-adoption'))


if __name__ == '__main__':
    unittest.main()
