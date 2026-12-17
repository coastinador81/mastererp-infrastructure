from pathlib import Path
import unittest
import yaml

from deploy_integrated_frontend import Loader


ROOT = Path(__file__).resolve().parents[1]


class NexusStripeConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.template = yaml.load((ROOT / 'modules/0-uonify/0.3-nexus/resources.yml').read_text(), Loader=Loader)

    def test_modes_are_shared_by_connector_and_authority_and_default_to_test(self):
        self.assertEqual(self.template['Parameters']['StripeMode']['Default'], 'test')
        for name in ('AuthorityFunction', 'ConnectorFunction'):
            env = self.template['Resources'][name]['Properties']['Environment']['Variables']
            self.assertEqual(env['NEXUS_STRIPE_MODE'], {'Ref': 'StripeMode'})

    def test_live_requires_explicit_secret_reference(self):
        rule = self.template['Rules']['StripeLiveRequiresSeparateSecret']
        self.assertEqual(rule['RuleCondition'], {'Fn::Equals': [{'Ref': 'StripeMode'}, 'live']})
        self.assertEqual(rule['Assertions'][0]['Assert'], {
            'Fn::Not': [{'Fn::Equals': [{'Ref': 'StripeSecretArn'}, '']}]})
        env = self.template['Resources']['ConnectorFunction']['Properties']['Environment']['Variables']
        self.assertEqual(env['NEXUS_STRIPE_SECRET_ARN'], {'Fn::If': [
            'HasStripeSecretOverride', {'Ref': 'StripeSecretArn'}, {'Ref': 'StripeConfiguration'}]})

    def test_only_authority_receives_operational_registry(self):
        resources = self.template['Resources']
        authority = resources['AuthorityFunction']['Properties']['Environment']['Variables']
        connector = resources['ConnectorFunction']['Properties']['Environment']['Variables']
        self.assertEqual(authority['STANDARD_OPERATIONAL_TARGETS'], {'Ref': 'StandardOperationalTargets'})
        self.assertNotIn('STANDARD_OPERATIONAL_TARGETS', connector)
        self.assertEqual(self.template['Parameters']['StandardOperationalTargets']['Default'], '{}')
        statements = resources['ConnectorRole']['Properties']['Policies'][0]['PolicyDocument']['Statement']
        for statement in statements:
            actions = statement['Action']
            actions = [actions] if isinstance(actions, str) else actions
            self.assertFalse(any(action.startswith('dynamodb:') for action in actions))


if __name__ == '__main__':
    unittest.main()
