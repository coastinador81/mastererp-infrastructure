#!/usr/bin/python3
"""Narrow host signer: fixed API, fixed routes, IMDSv2 credentials, Unix socket only."""
import datetime
import hashlib
import hmac
import json
import os
import re
import socketserver
import urllib.error
import urllib.request
from urllib.parse import urlencode, urlsplit

SOCKET = '/run/uonify-control/control.sock'
ENDPOINT = 'https://qx8nmypdhi.execute-api.us-west-1.amazonaws.com'
STOREFRONT_ENDPOINT = 'https://btqqku792c.execute-api.us-west-1.amazonaws.com'
REGION = 'us-west-1'
SERVICE = 'execute-api'
COGNITO_SERVICE = 'cognito-idp'
COGNITO_POOL = 'us-west-1_oCn3VipDO'
COGNITO_ISSUER = f'https://cognito-idp.{REGION}.amazonaws.com/{COGNITO_POOL}'
UUID = r'[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}'
DOMAIN = r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+'
ROUTES = tuple(re.compile(value) for value in (
    r'POST /v1/tenants', r'POST /v1/installations', rf'GET /v1/installations/{UUID}',
    rf'PUT /v1/tenants/{UUID}/owner',
    rf'POST /v1/installations/{UUID}/assessments', rf'POST /v1/assessments/{UUID}/decision',
    rf'POST /v1/installations/{UUID}/managed-adoption',
    rf'POST /v1/installations/{UUID}/plans', rf'POST /v1/deployment-plans/{UUID}/decision',
    rf'GET /v1/storefront-domains/{DOMAIN}/verify',
))


def _fetch(url, *, method='GET', headers=None, data=None, timeout=3):
    request = urllib.request.Request(url, method=method, headers=headers or {}, data=data)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def credentials():
    token = _fetch('http://169.254.169.254/latest/api/token', method='PUT',
                   headers={'X-aws-ec2-metadata-token-ttl-seconds': '300'}).decode()
    headers = {'X-aws-ec2-metadata-token': token}
    role = _fetch('http://169.254.169.254/latest/meta-data/iam/security-credentials/', headers=headers).decode().strip()
    if not re.fullmatch(r'[A-Za-z0-9+=,.@_-]{1,128}', role):
        raise RuntimeError('invalid_role')
    value = json.loads(_fetch('http://169.254.169.254/latest/meta-data/iam/security-credentials/' + role,
                              headers=headers))
    if value.get('Code') != 'Success':
        raise RuntimeError('credentials_unavailable')
    return value['AccessKeyId'], value['SecretAccessKey'], value['Token']


def _key(secret, date, service=SERVICE):
    date_key = hmac.new(('AWS4' + secret).encode(), date.encode(), hashlib.sha256).digest()
    region_key = hmac.new(date_key, REGION.encode(), hashlib.sha256).digest()
    service_key = hmac.new(region_key, service.encode(), hashlib.sha256).digest()
    return hmac.new(service_key, b'aws4_request', hashlib.sha256).digest()


def cognito_request(action, payload, credentials_value):
    """Fixed pool and actions; never a caller-selected AWS endpoint or signed request."""
    if action not in ('AdminGetUser', 'AdminLinkProviderForUser'):
        raise ValueError('invalid_cognito_action')
    access, secret, token = credentials_value
    host = f'cognito-idp.{REGION}.amazonaws.com'
    body = json.dumps({**payload, 'UserPoolId': COGNITO_POOL},
                      separators=(',', ':'), sort_keys=True).encode()
    now = datetime.datetime.now(datetime.timezone.utc)
    amz_date, short_date = now.strftime('%Y%m%dT%H%M%SZ'), now.strftime('%Y%m%d')
    headers = {'content-type': 'application/x-amz-json-1.1', 'host': host,
               'x-amz-date': amz_date, 'x-amz-security-token': token,
               'x-amz-target': 'AWSCognitoIdentityProviderService.' + action}
    signed = ';'.join(sorted(headers))
    canonical_headers = ''.join(key + ':' + headers[key] + '\n' for key in sorted(headers))
    canonical = '\n'.join(('POST', '/', '', canonical_headers, signed,
                            hashlib.sha256(body).hexdigest()))
    scope = f'{short_date}/{REGION}/{COGNITO_SERVICE}/aws4_request'
    to_sign = '\n'.join(('AWS4-HMAC-SHA256', amz_date, scope,
                         hashlib.sha256(canonical.encode()).hexdigest()))
    signature = hmac.new(_key(secret, short_date, COGNITO_SERVICE), to_sign.encode(),
                         hashlib.sha256).hexdigest()
    headers['authorization'] = (f'AWS4-HMAC-SHA256 Credential={access}/{scope}, '
                                f'SignedHeaders={signed}, Signature={signature}')
    request = urllib.request.Request(f'https://{host}/', method='POST', headers=headers, data=body)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            user = json.loads(response.read(128_001))
    except urllib.error.HTTPError as error:
        raw = error.read(128_001)
        try:
            code = str(json.loads(raw).get('__type') or '').split('#')[-1]
        except (json.JSONDecodeError, AttributeError):
            code = ''
        if code == 'UserNotFoundException':
            return None
        raise
    return user


def confirmed_owner(email, credentials_value):
    """Read one confirmed Cognito identity; never trust identity fields from Docker."""
    user = cognito_request('AdminGetUser', {'Username': email}, credentials_value)
    if user is None:
        return None
    attributes = {item.get('Name'): item.get('Value') for item in user.get('UserAttributes', [])
                  if isinstance(item, dict)}
    if (user.get('UserStatus') != 'CONFIRMED' or attributes.get('email_verified') != 'true'
            or str(attributes.get('email') or '').lower() != email or not attributes.get('sub')):
        return None
    return {'issuer': COGNITO_ISSUER, 'subject': attributes['sub'], 'email': email}


def storefront_ready(domain, tenant):
    """Probe the fixed Storefront API from the host; Docker never receives network access."""
    query = urlencode({'domain': domain, 'limit': 1})
    request = urllib.request.Request(
        f'{STOREFRONT_ENDPOINT}/v1/storefront/catalog?{query}', method='GET',
        headers={'Accept': 'application/json', 'X-Tenant-Id': tenant})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status == 200
    except urllib.error.HTTPError:
        return False


def identity_link_enabled(owner):
    try:
        with open('/run/uonify/identity-linking-pilot-users.json') as source:
            raw = source.read(4097)
        if len(raw) > 4096:
            return False
        data = json.loads(raw)
        users = data.get('userIds') if isinstance(data, dict) else None
        return (isinstance(users, list) and set(data) == {'userIds'}
                and all(isinstance(user, str) and re.fullmatch(UUID, user) for user in users)
                and owner in users)
    except (OSError, ValueError):
        return False


def identity_link_request(message):
    """Transport for BFF-verified intents. Proofs and pilot admission remain in Platform."""
    path, body = message.get('path'), message.get('body')
    read = path == '/v1/identity-links/google/read'
    apply = path == '/v1/identity-links/google/apply'
    expected = {'username'} if read else {'username', 'google_subject'}
    if (message.get('method') != 'POST' or not (read or apply)
            or message.get('tenant_id') is not None
            or not re.fullmatch(UUID, str(message.get('admin_id', '')))
            or not isinstance(body, dict) or set(body) != expected):
        return 403, {'code': 'identity_route_denied'}
    username = body.get('username')
    if (not isinstance(username, str) or not 0 < len(username) <= 128
            or any(ord(char) < 32 for char in username)):
        return 400, {'code': 'invalid_identity_request'}
    subject = body.get('google_subject')
    if apply and (username.lower().startswith('google_') or not isinstance(subject, str)
                  or not re.fullmatch(r'[A-Za-z0-9_-]{1,255}', subject)):
        return 400, {'code': 'invalid_identity_request'}
    if not identity_link_enabled(message['admin_id']):
        return 403, {'code': 'identity_link_disabled'}
    creds = credentials()
    if read:
        user = cognito_request('AdminGetUser', {'Username': username}, creds)
        if user is None:
            return 404, {'code': 'identity_not_found'}
        return 200, {
            'Enabled': user.get('Enabled', False), 'UserStatus': user.get('UserStatus'),
            'UserAttributes': [item for item in user.get('UserAttributes', [])
                if isinstance(item, dict) and item.get('Name') in ('sub', 'identities')],
        }
    cognito_request('AdminLinkProviderForUser', {
        'DestinationUser': {'ProviderName': 'Cognito', 'ProviderAttributeValue': username},
        'SourceUser': {'ProviderName': 'Google', 'ProviderAttributeName': 'Cognito_Subject',
                       'ProviderAttributeValue': subject},
    }, creds)
    return 200, {}


def signed_request(message):
    if str(message.get('path', '')).startswith('/v1/identity-links/'):
        return identity_link_request(message)
    method, path = message.get('method'), message.get('path')
    if not isinstance(method, str) or not isinstance(path, str) or not any(
            pattern.fullmatch(method + ' ' + path) for pattern in ROUTES):
        return 403, {'code': 'route_denied', 'error': 'Control route denied'}
    tenant, admin = str(message.get('tenant_id') or ''), str(message.get('admin_id', ''))
    customer_creation = method == 'POST' and path == '/v1/tenants'
    if (not customer_creation and not re.fullmatch(UUID, tenant)) or not re.fullmatch(UUID, admin):
        return 400, {'code': 'invalid_context', 'error': 'Invalid control context'}
    storefront_match = re.fullmatch(rf'/v1/storefront-domains/({DOMAIN})/verify', path)
    if method == 'GET' and storefront_match:
        return 200, {'active': storefront_ready(storefront_match.group(1), tenant)}
    body_value = message.get('body')
    credentials_value = credentials()
    if method == 'PUT' and path.endswith('/owner'):
        if not isinstance(body_value, dict):
            return 400, {'code': 'invalid_owner_email', 'error': 'Invalid owner request'}
        email = str(body_value.get('email') or '').strip().lower()
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email) or len(email) > 254:
            return 400, {'code': 'invalid_owner_email', 'error': 'Invalid owner email'}
        identity = confirmed_owner(email, credentials_value)
        if identity is None:
            return 409, {'code': 'owner_identity_not_registered',
                         'error': 'Owner must complete the first sign in'}
        body_value = {**body_value, 'email': email, 'confirmed_identity': identity}
    body = b'' if body_value is None else json.dumps(body_value, separators=(',', ':'), sort_keys=True).encode()
    now = datetime.datetime.now(datetime.timezone.utc)
    amz_date, short_date = now.strftime('%Y%m%dT%H%M%SZ'), now.strftime('%Y%m%d')
    access, secret, token = credentials_value
    host = urlsplit(ENDPOINT).netloc
    headers = {'content-type': 'application/json', 'host': host, 'x-amz-date': amz_date,
               'x-amz-security-token': token, 'x-uonify-admin-id': admin}
    if tenant:
        headers['x-mastererp-tenant-id'] = tenant
    signed = ';'.join(sorted(headers))
    canonical_headers = ''.join(key + ':' + headers[key].strip() + '\n' for key in sorted(headers))
    canonical = '\n'.join((method, path, '', canonical_headers, signed, hashlib.sha256(body).hexdigest()))
    scope = f'{short_date}/{REGION}/{SERVICE}/aws4_request'
    to_sign = '\n'.join(('AWS4-HMAC-SHA256', amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()))
    signature = hmac.new(_key(secret, short_date), to_sign.encode(), hashlib.sha256).hexdigest()
    headers['authorization'] = (f'AWS4-HMAC-SHA256 Credential={access}/{scope}, '
                                f'SignedHeaders={signed}, Signature={signature}')
    request = urllib.request.Request(ENDPOINT + path, method=method, headers=headers,
                                     data=body if method != 'GET' else None)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            raw, status = response.read(2_000_001), response.status
    except urllib.error.HTTPError as error:
        raw, status = error.read(2_000_001), error.code
    if len(raw) > 2_000_000:
        return 503, {'code': 'response_too_large', 'error': 'Control response too large'}
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        return 503, {'code': 'invalid_upstream_response', 'error': 'Invalid control response'}


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            raw = self.rfile.readline(512_001)
            if not raw.endswith(b'\n') or len(raw) > 512_000:
                raise ValueError('invalid_size')
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError('invalid_request')
            status, body = signed_request(value)
        except (ValueError, TypeError, KeyError, urllib.error.URLError, OSError, RuntimeError):
            status, body = 503, {'code': 'signer_unavailable', 'error': 'Control signer unavailable'}
        self.wfile.write(json.dumps({'status': status, 'body': body}, separators=(',', ':')).encode() + b'\n')


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == '__main__':
    os.makedirs(os.path.dirname(SOCKET), mode=0o750, exist_ok=True)
    try:
        os.unlink(SOCKET)
    except FileNotFoundError:
        pass
    with Server(SOCKET, Handler) as server:
        os.chown(SOCKET, 1000, 1000); os.chmod(SOCKET, 0o600)
        server.serve_forever()
