import copy
import json
from pathlib import Path
import tempfile
import unittest

from prepare_installation_control_repair import (
    COMPONENT, FUNCTION, VARIABLE, candidate_template, review_changes, permission_report,
    permissions_allowed,
    review_saved_plan,
)


class RepairTests(unittest.TestCase):
    def original(self):
        resources = json.loads(COMPONENT.read_text())['Resources']
        resources = {key: copy.deepcopy(item) for key, item in resources.items()
                     if item['Type'] == 'AWS::ApiGatewayV2::Route'}
        for route in resources.values():
            route['Properties']['AuthorizationType'] = 'JWT'
            route['Properties']['AuthorizerId'] = {'Ref': 'AdminCognitoJwtAuthorizer'}
        resources[FUNCTION] = {'Type': 'AWS::Lambda::Function', 'Properties': {
            'Code': {'S3Bucket': 'existing', 'S3Key': 'existing.zip'},
            'Environment': {'Variables': {'DATABASE_NAME': 'mastererp'}}}}
        resources['OtherRoute'] = {'Type': 'AWS::ApiGatewayV2::Route', 'Properties': {
            'RouteKey': 'GET /other', 'AuthorizationType': 'JWT'}}
        return {'Resources': resources, 'Parameters': {}}

    def test_exact_six_routes_preserve_targets_code_and_unrelated_settings(self):
        original = self.original()
        before = copy.deepcopy(original)
        candidate, allowed = candidate_template(original, 'arn:aws:iam::277352717693:role/uonify-host')
        self.assertEqual(original, before)
        self.assertEqual(len(allowed), 7)
        for key in allowed - {FUNCTION}:
            props = candidate['Resources'][key]['Properties']
            self.assertEqual(props['AuthorizationType'], 'AWS_IAM')
            self.assertNotIn('AuthorizerId', props)
            self.assertEqual(props['Target'], original['Resources'][key]['Properties']['Target'])
        self.assertEqual(candidate['Resources']['OtherRoute'], original['Resources']['OtherRoute'])
        props = candidate['Resources'][FUNCTION]['Properties']
        self.assertEqual(props['Code'], original['Resources'][FUNCTION]['Properties']['Code'])
        self.assertEqual(props['Environment']['Variables'], {
            'DATABASE_NAME': 'mastererp', VARIABLE: {'Ref': 'ControlPlaneCallerRoleArn'}})

    def test_other_account_is_rejected(self):
        with self.assertRaises(ValueError):
            candidate_template(self.original(), 'arn:aws:iam::000000000000:role/host')

    def test_permission_diagnostic_preserves_denial_and_missing_context(self):
        result = permission_report('role', [{'EvalResourceName': 'route',
            'EvalDecision': 'implicitDeny', 'MissingContextValues': ['aws:RequestedRegion'],
            'MatchedStatements': [{'SourcePolicyId': 'not-for-output'}]}])
        self.assertEqual(result['evaluations'][0]['decision'], 'implicitDeny')
        self.assertEqual(result['evaluations'][0]['missing_context'], ['aws:RequestedRegion'])
        self.assertNotIn('MatchedStatements', result['evaluations'][0])

    def test_replacement_addition_and_unrelated_modification_are_rejected(self):
        for logical, action, replacement in [
            (FUNCTION, 'Modify', 'True'), (FUNCTION, 'Add', 'False'),
            ('OtherRoute', 'Modify', 'False')]:
            with self.assertRaises(ValueError):
                review_changes([{'ResourceChange': {'LogicalResourceId': logical,
                    'Action': action, 'Replacement': replacement}}], {FUNCTION})

    def grouped(self):
        return [{'EvalResourceName': 'arn:aws:execute-api:${Region}:${Account}:${ResourcePath}',
                 'EvalDecision': 'allowed', 'ResourceSpecificResults': [
                     {'EvalResourceName': f'route-{index}', 'EvalResourceDecision': 'allowed'}
                     for index in range(6)]}]

    def test_grouped_six_resources_are_accepted(self):
        expected = [f'route-{index}' for index in range(6)]
        self.assertTrue(permissions_allowed(self.grouped(), expected))
        self.assertEqual(len(permission_report('role', self.grouped())['evaluations']), 6)

    def dependent_integration(self):
        original = self.original()
        original['Resources']['DependentIntegration'] = {
            'Type': 'AWS::ApiGatewayV2::Integration', 'Properties': {'IntegrationUri': {
                'Fn::Sub': 'arn:${AWS::Partition}:apigateway:${AWS::Region}:lambda:path/2015-03-31/'
                          'functions/${OnboardingSessionManagerFunction.Arn}/invocations'}}}
        candidate, allowed = candidate_template(original, 'arn:aws:iam::277352717693:role/host')
        change = {'ResourceChange': {'LogicalResourceId': 'DependentIntegration',
            'ResourceType': 'AWS::ApiGatewayV2::Integration', 'Action': 'Modify', 'Replacement': 'False',
            'Details': [{'ChangeSource': 'ResourceAttribute', 'Evaluation': 'Dynamic',
                         'CausingEntity': FUNCTION + '.Arn',
                         'Target': {'Attribute': 'Properties', 'Name': 'IntegrationUri',
                                    'RequiresRecreation': 'Never'}}]}}
        return original, candidate, allowed, change

    def test_unchanged_integration_dependency_is_allowed(self):
        original, candidate, allowed, change = self.dependent_integration()
        review_changes([change], allowed, original, candidate)

    def test_actual_destination_change_is_rejected(self):
        original, candidate, allowed, change = self.dependent_integration()
        candidate['Resources']['DependentIntegration']['Properties']['IntegrationUri'] = 'another-function'
        with self.assertRaises(ValueError):
            review_changes([change], allowed, original, candidate)

    def test_unexplained_dependency_change_is_rejected(self):
        for target in ('TimeoutInMillis', 'IntegrationUri'):
            original, candidate, allowed, change = self.dependent_integration()
            detail = change['ResourceChange']['Details'][0]
            detail['Target']['Name'] = target
            detail['CausingEntity'] = 'OtherFunction.Arn'
            with self.assertRaises(ValueError):
                review_changes([change], allowed, original, candidate)

    def test_saved_plan_is_checked_against_original_without_writes(self):
        original, candidate, _, change = self.dependent_integration()
        report = {'stack': 'mastererp-dev-onboarding', 'change_set': 'existing',
                  'caller_role': 'arn:aws:iam::277352717693:role/host',
                  'changes': [change['ResourceChange']]}
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            for filename, value in [('original.json', original), ('candidate.json', candidate),
                                    ('plan.json', report)]:
                (folder / filename).write_text(json.dumps(value))
            self.assertEqual(review_saved_plan(folder)['change_set'], 'existing')
            candidate['Resources']['OtherRoute']['Properties']['AuthorizationType'] = 'NONE'
            (folder / 'candidate.json').write_text(json.dumps(candidate))
            with self.assertRaises(ValueError):
                review_saved_plan(folder)

    def test_denied_missing_or_duplicate_resources_are_rejected(self):
        expected = [f'route-{index}' for index in range(6)]
        for field, value in [('EvalResourceDecision', 'explicitDeny'),
                             ('MissingContextValues', ['aws:RequestedRegion']),
                             ('EvalResourceName', 'route-0')]:
            decisions = self.grouped()
            decisions[0]['ResourceSpecificResults'][1][field] = value
            self.assertFalse(permissions_allowed(decisions, expected))
        self.assertFalse(permissions_allowed(self.grouped(), expected + ['another']))


if __name__ == '__main__':
    unittest.main()
