"""Verify isolated LazyCat Seafile Pro app (including thumbnail & header hardening)."""
import base64
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import secrets
import sys
import time
import uuid
import zipfile

import requests

native = sys.argv[1:] == ['--native']
if native:
    runtime = json.loads(Path('/lzcapp/var/config/runtime.json').read_text())
    assert runtime['local_test'] is False
    BASE = runtime['public_url']
else:
    assert os.environ.get('SEAFILE_LOCAL_TEST') == '1', '只能在隔离的本机测试环境执行'
    BASE = 'http://seafile-test.localhost:18880'

login = json.loads(Path('/lzcapp/var/credentials/seafile-admin.json').read_text())
test_login = Path('/lzcapp/var/config/test-login.json')
password = json.loads(test_login.read_text())['password'] if not native and test_login.exists() else login['initial_password']
session = requests.Session()
session.trust_env = False
result = {}


def check(name, value):
    assert value, name
    result[name] = True
    print(name + ': PASS', flush=True)


def request(method, route, **kwargs):
    response = session.request(method, BASE + route if route.startswith('/') else route, timeout=90, **kwargs)
    assert response.ok, f'{method} {route} returned HTTP {response.status_code}'
    return response


ping = request('GET', '/api2/ping/')
check('gateway', ping.json() == 'pong')
ping_headers = {k.lower(): v for k, v in ping.headers.items()}
leaked = [h for h in ('server', 'via', 'x-powered-by') if h in ping_headers]
check('fingerprint_headers_stripped', not leaked and ping_headers.get('x-content-type-options') == 'nosniff')
check('onlyoffice_info_blocked', session.get(BASE + '/onlyofficeds/info/info.json', timeout=20, allow_redirects=False).status_code == 404)

protected = ['/onlyofficeds', '/onlyofficeds/healthcheck',
             '/onlyofficeds/web-apps/apps/api/documents/api.js',
             '/sdoc-server', '/sdoc-server/', '/socket.io/?EIO=4&transport=polling',
             '/notification/ping', '/thumbnail/ping']
for path in protected:
    response = session.get(BASE + path, timeout=20, allow_redirects=False)
    assert response.status_code == 401, '匿名组件访问未拒绝: ' + path
    response = session.get(BASE + path, headers={'Cookie': 'sessionid=forged'}, timeout=20, allow_redirects=False)
    assert response.status_code == 401, '伪造会话未拒绝: ' + path
for path in ['/__component_auth/', '/__app_health']:
    assert session.get(BASE + path, timeout=20).status_code == 404
check('anonymous_and_forged_component_access_denied', True)

token = request('POST', '/api2/auth-token/', data={'username': login['email'], 'password': password}).json()['token']
session.headers['Authorization'] = 'Token ' + token
check('seafile_login', request('GET', '/api2/account/info/').json().get('email') == login['email'])
check('notification_ping', 'pong' in request('GET', '/notification/ping').text)
check('thumbnail_ping', 'pong' in request('GET', '/thumbnail/ping').text)

name = 'LPK integration ' + uuid.uuid4().hex[:12]
repo = request('POST', '/api2/repos/', data={'name': name, 'desc': 'Isolated local app verification'}).json()['repo_id']
payload = b'Private LazyCat Seafile Pro upload/download verification.\n' * 100
link = request('GET', f'/api2/repos/{repo}/upload-link/').json()
request('POST', link, data={'parent_dir': '/'}, files={'file': ('probe.txt', payload)})
download = request('GET', f'/api2/repos/{repo}/file/', params={'p': '/probe.txt'}).json()
check('upload_download_integrity', hashlib.sha256(request('GET', download).content).digest() == hashlib.sha256(payload).digest())

# Real PNG thumbnail generation through independent thumbnail-server.
from PIL import Image
png_buf = io.BytesIO()
Image.new('RGB', (640, 480), (40, 120, 200)).save(png_buf, format='PNG')
request('POST', link, data={'parent_dir': '/'}, files={'file': ('probe.png', png_buf.getvalue(), 'image/png')})
thumb_resp = request('GET', f'/thumbnail/{repo}/256/probe.png')
assert thumb_resp.headers.get('Content-Type', '').startswith('image/')
thumb_im = Image.open(io.BytesIO(thumb_resp.content))
thumb_im.load()
check('thumbnail_generation', max(thumb_im.size) <= 256 and min(thumb_im.size) > 0)

dav = request('PROPFIND', '/seafdav/', auth=(login['email'], password), headers={'Depth': '0'})
check('webdav_authentication', dav.status_code == 207 and 'multistatus' in dav.text.lower())
check('onlyoffice_api', request('GET', '/onlyofficeds/web-apps/apps/api/documents/api.js').status_code == 200)
check('onlyoffice_health', request('GET', '/onlyofficeds/healthcheck').text.strip() == 'true')

document = io.BytesIO()
with zipfile.ZipFile(document, 'w') as archive:
    archive.writestr('[Content_Types].xml', '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    archive.writestr('_rels/.rels', '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    archive.writestr('word/document.xml', '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Private app document verification.</w:t></w:r></w:p></w:body></w:document>')
request('POST', link, data={'parent_dir': '/'}, files={'file': ('probe.docx', document.getvalue())})
document_url = request('GET', f'/api2/repos/{repo}/file/', params={'p': '/probe.docx'}).json()
conversion = {'async': False, 'filetype': 'docx', 'outputtype': 'pdf', 'key': uuid.uuid4().hex,
              'title': 'probe.docx', 'url': document_url}
encode = lambda value: base64.urlsafe_b64encode(value).rstrip(b'=')
header = encode(b'{"alg":"HS256","typ":"JWT"}')
body = encode(json.dumps(conversion, separators=(',', ':')).encode())
secret = json.loads(Path('/lzcapp/var/config/secrets.json').read_text())['office_jwt'].encode()
signature = encode(hmac.new(secret, header + b'.' + body, hashlib.sha256).digest())
conversion['token'] = b'.'.join([header, body, signature]).decode()
converted = request('POST', '/onlyofficeds/converter', json=conversion, headers={'Accept': 'application/json'}).json()
check('onlyoffice_document_fetch_and_conversion', converted.get('endConvert') is True and converted.get('fileUrl', '').startswith(BASE + '/onlyofficeds/'))
check('onlyoffice_converted_download', request('GET', converted['fileUrl']).content.startswith(b'%PDF'))

poll = request('GET', '/socket.io/', params={'EIO': '4', 'transport': 'polling'})
check('seadoc_socketio', poll.text.startswith('0') and 'sid' in poll.text)

request('PUT', f'/api/v2.1/repos/{repo}/metadata/', json={})
check('metadata_backend_initialization', request('GET', f'/api/v2.1/repos/{repo}/metadata/').json().get('enabled') is True)

deadline = time.monotonic() + 180
while True:
    search = request('GET', '/api2/search/', params={'q': 'probe', 'search_repo': repo, 'search_filename_only': 'true'}).json()
    if 'probe.txt' in json.dumps(search):
        check('seasearch_file_index', True)
        break
    assert time.monotonic() < deadline, 'SeaSearch 在限定时间内未返回新文件'
    time.sleep(5)

if native:
    request('DELETE', f'/api2/repos/{repo}/')
    check('temporary_library_cleanup', True)
elif test_login.exists():
    old = session.post(BASE + '/api2/auth-token/', data={'username': login['email'], 'password': login['initial_password']}, timeout=30)
    check('initial_password_not_restored', old.status_code == 400)
else:
    changed = secrets.token_urlsafe(24)
    request('POST', '/api/v2.1/user/reset-password/', json={'old_password': password, 'new_password': changed})
    test_login.write_text(json.dumps({'password': changed}) + '\n')
    test_login.chmod(0o600)
    check('user_password_change', True)

filename = 'native-integration-result.json' if native else 'integration-result.json'
Path('/lzcapp/var/config/' + filename).write_text(json.dumps({'checks': result, 'repository': repo, 'name': name}) + '\n')
print('已验证核心登录、文件校验、缩略图、指纹加固和文档组件。', flush=True)
