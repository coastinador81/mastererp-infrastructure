import importlib.util
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

SPEC = importlib.util.spec_from_file_location('control_signer', Path(__file__).with_name('uonify-control-signer.py'))
signer = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(signer)


class Response:
    status = 200
    def __enter__(self): return self
    def __exit__(self, *_): return None
    def read(self, _limit): return b'{"installation":{"id":"ok"}}'


class SignerTests(TestCase):
    def message(self, method='GET', path=None):
        return {'method': method, 'path': path or '/v1/installations/' + str(uuid4()),
                'tenant_id': str(uuid4()), 'admin_id': str(uuid4()), 'body': None}

    def identity_message(self, action='read'):
        return {'method':'POST', 'path':'/v1/identity-links/google/' + action,
                'admin_id':str(uuid4()), 'tenant_id':None,
                'body':{'username':'native-user'}}

    def test_identity_link_read_is_filtered_and_uses_only_the_fixed_pool(self):
        message = self.identity_message()
        user = {'Enabled':True, 'UserStatus':'CONFIRMED', 'UserAttributes':[
            {'Name':'sub','Value':'native-sub'}, {'Name':'email','Value':'private@example.test'}]}
        with patch.object(signer,'identity_link_enabled',return_value=True), \
             patch.object(signer,'credentials',return_value=('ACCESS','secret','token')), \
             patch.object(signer,'cognito_request',return_value=user) as remote:
            status, result = signer.signed_request(message)
        self.assertEqual(status,200)
        self.assertEqual(result['UserAttributes'],[{'Name':'sub','Value':'native-sub'}])
        remote.assert_called_once_with('AdminGetUser',{'Username':'native-user'},('ACCESS','secret','token'))
        self.assertNotIn('secret',json.dumps(result))

    def test_identity_link_apply_has_no_caller_selected_provider_pool_or_action(self):
        message = self.identity_message('apply')
        message['body']['google_subject'] = 'google-sub'
        with patch.object(signer,'identity_link_enabled',return_value=True), \
             patch.object(signer,'credentials',return_value=('ACCESS','secret','token')), \
             patch.object(signer,'cognito_request',return_value={}) as remote:
            self.assertEqual(signer.signed_request(message),(200,{}))
        remote.assert_called_once_with('AdminLinkProviderForUser',{
            'DestinationUser':{'ProviderName':'Cognito','ProviderAttributeValue':'native-user'},
            'SourceUser':{'ProviderName':'Google','ProviderAttributeName':'Cognito_Subject','ProviderAttributeValue':'google-sub'},
        },('ACCESS','secret','token'))

    def test_identity_link_disabled_does_not_load_credentials(self):
        with patch.object(signer,'identity_link_enabled',return_value=False), \
             patch.object(signer,'credentials',side_effect=AssertionError('must not load')):
            self.assertEqual(signer.signed_request(self.identity_message())[0],403)

    def test_cognito_signing_pins_pool_host_and_service(self):
        captured = {}
        def send(request, timeout):
            captured['request'] = request
            return Response()
        with patch.object(signer.urllib.request,'urlopen',side_effect=send):
            signer.cognito_request('AdminGetUser',{'Username':'native','UserPoolId':'other'},
                                   ('ACCESS','secret','token'))
        request = captured['request']
        self.assertEqual(request.full_url,'https://cognito-idp.us-west-1.amazonaws.com/')
        self.assertEqual(json.loads(request.data)['UserPoolId'],signer.COGNITO_POOL)
        headers = {key.lower():value for key,value in request.header_items()}
        self.assertEqual(headers['x-amz-target'],'AWSCognitoIdentityProviderService.AdminGetUser')
        self.assertIn('/us-west-1/cognito-idp/aws4_request',headers['authorization'])

    def test_identity_link_rejects_extra_fields_and_unknown_operations_before_credentials(self):
        for change in ('pool','method','operation','owner','subject'):
            message = self.identity_message('apply')
            message['body']['google_subject'] = 'google-sub'
            if change == 'pool': message['body']['UserPoolId'] = 'another-pool'
            if change == 'method': message['method'] = 'GET'
            if change == 'operation': message['path'] = '/v1/identity-links/google/delete'
            if change == 'owner': message['admin_id'] = 'invalid'
            if change == 'subject': message['body']['google_subject'] = ''
            with self.subTest(change=change), \
                 patch.object(signer,'credentials',side_effect=AssertionError('must not load')):
                self.assertIn(signer.signed_request(message)[0],(400,403))

    def test_rejects_every_route_outside_allowlist_without_credentials(self):
        with patch.object(signer, 'credentials', side_effect=AssertionError('must not sign')):
            status, body = signer.signed_request(self.message(path='/v1/orders'))
        self.assertEqual((status, body['code']), (403, 'route_denied'))

    def test_signs_context_headers_and_never_returns_credentials(self):
        captured = {}
        def open_request(request, timeout):
            captured['request'], captured['timeout'] = request, timeout
            return Response()
        with patch.object(signer, 'credentials', return_value=('ACCESS', 'secret', 'session-token')), \
             patch.object(signer.urllib.request, 'urlopen', side_effect=open_request):
            status, body = signer.signed_request(self.message())
        headers = {key.lower(): value for key, value in captured['request'].header_items()}
        self.assertEqual(status, 200); self.assertEqual(body['installation']['id'], 'ok')
        self.assertIn('aws4-hmac-sha256', headers['authorization'].lower())
        self.assertIn('x-mastererp-tenant-id', headers)
        self.assertIn('x-uonify-admin-id', headers)
        self.assertNotIn('secret', json.dumps(body).lower())

    def test_customer_creation_is_signed_without_fake_tenant_context(self):
        captured = {}
        def open_request(request, timeout):
            captured['request'] = request
            return Response()
        message = self.message(method='POST', path='/v1/tenants')
        message['tenant_id'] = None
        message['body'] = {'customer_ref': 'acc_example123456'}
        with patch.object(signer, 'credentials', return_value=('ACCESS', 'secret', 'token')), \
             patch.object(signer.urllib.request, 'urlopen', side_effect=open_request):
            status, _ = signer.signed_request(message)
        headers = {key.lower(): value for key, value in captured['request'].header_items()}
        self.assertEqual(status, 200)
        self.assertNotIn('x-mastererp-tenant-id', headers)

    def test_storefront_verification_uses_only_the_fixed_host_probe(self):
        message = self.message(path='/v1/storefront-domains/salascorreia.pt/verify')
        with patch.object(signer, 'storefront_ready', return_value=True) as ready, \
             patch.object(signer, 'credentials', side_effect=AssertionError('must not sign')):
            status, body = signer.signed_request(message)
        self.assertEqual((status, body), (200, {'active': True}))
        ready.assert_called_once_with('salascorreia.pt', message['tenant_id'])

    def test_storefront_verification_rejects_invalid_domains_before_network(self):
        message = self.message(path='/v1/storefront-domains/localhost/verify')
        with patch.object(signer, 'storefront_ready', side_effect=AssertionError('must not probe')), \
             patch.object(signer, 'credentials', side_effect=AssertionError('must not sign')):
            status, body = signer.signed_request(message)
        self.assertEqual((status, body['code']), (403, 'route_denied'))

    def test_owner_assignment_is_signed_with_tenant_context(self):
        captured = {}
        tenant_id = str(uuid4())
        message = self.message(method='PUT', path=f'/v1/tenants/{tenant_id}/owner')
        message['tenant_id'] = tenant_id
        message['body'] = {'email': 'owner@example.com'}

        def open_request(request, timeout):
            captured['request'] = request
            return Response()

        identity = {'issuer': signer.COGNITO_ISSUER, 'subject': 'subject',
                    'email': 'owner@example.com'}
        with patch.object(signer, 'credentials', return_value=('ACCESS', 'secret', 'token')), \
             patch.object(signer, 'confirmed_owner', return_value=identity), \
             patch.object(signer.urllib.request, 'urlopen', side_effect=open_request):
            status, _ = signer.signed_request(message)
        headers = {key.lower(): value for key, value in captured['request'].header_items()}
        self.assertEqual(status, 200)
        self.assertEqual(headers['x-mastererp-tenant-id'], tenant_id)
        self.assertEqual(captured['request'].method, 'PUT')
        sent = json.loads(captured['request'].data)
        self.assertEqual(sent['confirmed_identity'], identity)

    def test_owner_assignment_overwrites_untrusted_identity(self):
        tenant_id = str(uuid4())
        message = self.message(method='PUT', path=f'/v1/tenants/{tenant_id}/owner')
        message['tenant_id'] = tenant_id
        message['body'] = {'email': 'OWNER@example.com',
                           'confirmed_identity': {'subject': 'forged'}}
        verified = {'issuer': signer.COGNITO_ISSUER, 'subject': 'verified',
                    'email': 'owner@example.com'}
        captured = {}
        def open_request(request, timeout):
            captured['body'] = json.loads(request.data); return Response()
        with patch.object(signer, 'credentials', return_value=('ACCESS', 'secret', 'token')), \
             patch.object(signer, 'confirmed_owner', return_value=verified), \
             patch.object(signer.urllib.request, 'urlopen', side_effect=open_request):
            status, _ = signer.signed_request(message)
        self.assertEqual(status, 200)
        self.assertEqual(captured['body']['confirmed_identity']['subject'], 'verified')

    def test_owner_assignment_stays_pending_until_cognito_is_confirmed(self):
        tenant_id = str(uuid4())
        message = self.message(method='PUT', path=f'/v1/tenants/{tenant_id}/owner')
        message['tenant_id'] = tenant_id
        message['body'] = {'email': 'owner@example.com'}
        with patch.object(signer, 'credentials', return_value=('ACCESS', 'secret', 'token')), \
             patch.object(signer, 'confirmed_owner', return_value=None):
            status, body = signer.signed_request(message)
        self.assertEqual((status, body['code']), (409, 'owner_identity_not_registered'))


if __name__ == '__main__':
    import unittest
    unittest.main()
