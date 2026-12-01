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

    def test_owner_assignment_is_signed_with_tenant_context(self):
        captured = {}
        tenant_id = str(uuid4())
        message = self.message(method='PUT', path=f'/v1/tenants/{tenant_id}/owner')
        message['tenant_id'] = tenant_id
        message['body'] = {'email': 'owner@example.com'}

        def open_request(request, timeout):
            captured['request'] = request
            return Response()

        with patch.object(signer, 'credentials', return_value=('ACCESS', 'secret', 'token')), \
             patch.object(signer.urllib.request, 'urlopen', side_effect=open_request):
            status, _ = signer.signed_request(message)
        headers = {key.lower(): value for key, value in captured['request'].header_items()}
        self.assertEqual(status, 200)
        self.assertEqual(headers['x-mastererp-tenant-id'], tenant_id)
        self.assertEqual(captured['request'].method, 'PUT')


if __name__ == '__main__':
    import unittest
    unittest.main()
