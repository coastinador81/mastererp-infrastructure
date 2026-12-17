import copy
import json
from unittest import TestCase
from uuid import uuid4

from prepare_salas_operational_targets import (
    candidate_template, target_from_context, TENANT, COMPANY, INSTALLATION, TABLE_ARN)


class OperationalTargetTests(TestCase):
    def context(self):
        return {'status': 'succeeded', 'read_only': True, 'tenant_id': TENANT, 'company_id': COMPANY,
            'companies_in_tenant': 1, 'bindings': [{'installation_id': INSTALLATION,
                'profile': 'STANDARD_SERVERLESS', 'environment': 'DEV', 'region': 'us-west-1',
                'binding_status': 'PLANNED', 'resource_ref': 'salascorreia-staging-20261216',
                'resource_set_id': str(uuid4()), 'binding_version': 1}]}

    def test_target_comes_only_from_one_canonical_binding(self):
        context = self.context()
        target = target_from_context(context)
        self.assertEqual(target['binding_version'], 2)
        self.assertEqual(target['table_arn'], TABLE_ARN)
        context['bindings'][0]['binding_status'] = 'ACTIVE'
        self.assertEqual(target_from_context(context)['binding_version'], 1)
        for change in ({'bindings': []}, {'company_id': str(uuid4())}, {'companies_in_tenant': 2}):
            with self.assertRaises(ValueError):
                target_from_context({**context, **change})

    def test_only_environment_changes_and_other_company_registry_is_preserved(self):
        original = {'Resources': {'F': {'Type': 'AWS::Lambda::Function', 'Properties': {
            'Code': {'S3Bucket': 'existing', 'S3Key': 'reviewed.zip'},
            'Environment': {'Variables': {'DATABASE_HOST': {'Ref': 'Host'}, 'NEXUS_STRIPE_MODE': 'live'}}}},
            'Unrelated': {'Type': 'AWS::S3::Bucket', 'Properties': {'BucketName': 'untouched'}}},
            'Parameters': {'Host': {'Type': 'String'}}}
        config = {'FunctionName': 'mastererp-dev-ecommerce', 'Environment': {'Variables': {
            'STANDARD_OPERATIONAL_TARGETS': json.dumps({'other-company': {'keep': True}})}}}
        before = copy.deepcopy(original)
        target = target_from_context(self.context())
        result, overrides = candidate_template(original, {'F': config}, target, 'en_US.UTF-8')
        self.assertEqual(original, before)
        self.assertEqual(result['Resources']['Unrelated'], original['Resources']['Unrelated'])
        self.assertEqual(result['Resources']['F']['Properties']['Code'], original['Resources']['F']['Properties']['Code'])
        env = result['Resources']['F']['Properties']['Environment']['Variables']
        self.assertEqual(env['NEXUS_STRIPE_MODE'], 'live')
        self.assertEqual(env['DATABASE_HOST'], {'Ref': 'Host'})
        registry = json.loads(overrides['StandardOperationalTargets'])
        self.assertEqual(registry['other-company'], {'keep': True})
        self.assertEqual(registry[COMPANY], target)
        self.assertEqual(overrides['StandardStorageProtocol'], 'standard-journal-v1')

    def test_different_existing_company_scopes_are_not_silently_unified(self):
        original = {'Resources': {}, 'Parameters': {}}
        configs = {key: {'FunctionName': 'mastererp-dev-' + name, 'Environment': {'Variables': {
            'STANDARD_OPERATIONAL_TARGETS': json.dumps({name: {'preserve': True}})}}}
            for key, name in [('A', 'orders'), ('B', 'nodes')]}
        with self.assertRaises(ValueError):
            candidate_template(original, configs, target_from_context(self.context()), 'en_US.UTF-8')
