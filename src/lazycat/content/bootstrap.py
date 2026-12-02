#!/usr/bin/env python3
"""LazyCat runtime bootstrap driven by the shared Seafile 13 Pro baseline."""
import base64
import configparser
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import signal
import sys
import time
from urllib.parse import urlsplit

VAR = Path(os.environ.get('SEAFILE_APP_VAR', '/lzcapp/var'))
CONFIG = VAR / 'config'
PKG = Path(__file__).resolve().parent


def load_baseline():
    return json.loads((PKG / 'baseline.json').read_text(encoding='utf-8'))


def detect_app_id():
    if os.environ.get('SEAFILE_APP_ID'):
        return os.environ['SEAFILE_APP_ID'].strip()
    for candidate in (Path('/lzcapp/run/package.yml'), PKG.parent / 'package.yml'):
        if candidate.is_file():
            match = re.search(r'^package:\s*[\'"]?([A-Za-z0-9._-]+)[\'"]?\s*$',
                              candidate.read_text(encoding='utf-8'), re.M)
            if match:
                return match.group(1)
    raise ValueError('无法确定懒猫应用 package ID（请设置 SEAFILE_APP_ID 或提供 package.yml）')


def write_atomic(path, value, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, 'w') as output:
        output.write(value)
        output.flush()
        os.fsync(output.fileno())
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def public_url():
    value = os.environ.get('SEAFILE_PUBLIC_URL')
    if not value:
        domain = os.environ.get('LAZYCAT_APP_DOMAIN', '')
        if not domain:
            raise ValueError('LAZYCAT_APP_DOMAIN 未设置')
        value = 'https://' + domain
    if any(ord(char) <= 32 or ord(char) == 127 for char in value):
        raise ValueError('应用访问地址不能包含空白或控制字符')
    parsed = urlsplit(value)
    if (parsed.scheme not in ('http', 'https') or not parsed.hostname
            or parsed.username or parsed.password or parsed.path not in ('', '/')
            or parsed.query or parsed.fragment
            or not re.fullmatch(r'[A-Za-z0-9.:-]+', parsed.netloc)):
        raise ValueError('应用访问地址必须是完整的 HTTP(S) 域名地址，不能带路径或凭据')
    return parsed.scheme + '://' + parsed.netloc


def backend(name):
    # Local Docker network can use simple service names; LCMD needs the full name.
    return name if os.environ.get('SEAFILE_LOCAL_TEST') == '1' else f'{name}.{detect_app_id()}.lzcapp'


def envfile(role, values):
    write_atomic(CONFIG / (role + '.env'), ''.join(f'{k}={shlex.quote(str(v))}\n' for k, v in values.items()))


def initialize():
    os.umask(0o077)
    baseline = load_baseline()
    limits = baseline['limits']
    md_env = baseline['md_server_env']
    CONFIG.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (CONFIG / '.init.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        secret_file = CONFIG / 'secrets.json'
        if secret_file.exists():
            data = json.loads(secret_file.read_text())
            required = {'db_root', 'db_user', 'db_password', 'redis_password',
                        'jwt', 'office_jwt', 'search_user', 'search_password',
                        'admin_email', 'admin_password', 'django_secret'}
            if not required.issubset(data) or any(not isinstance(data[k], str) or not data[k] for k in required):
                raise ValueError('已保存的凭据不完整，停止初始化；不会自动重置')
        else:
            # Missing credentials beside an existing database must never silently rotate.
            populated = ('mysql', 'seasearch', 'onlyoffice/postgresql')
            core_markers = ('seafile/seafile/conf/seahub_settings.py', 'seafile/seafile/seafile-data')
            if (any((VAR / name).exists() and any((VAR / name).iterdir()) for name in populated)
                    or any((VAR / name).exists() for name in core_markers)):
                raise ValueError('发现已有数据但缺少凭据，停止；请恢复匹配的完整备份')
            data = {k: secrets.token_hex(32) for k in ('db_root', 'db_password', 'redis_password', 'jwt', 'office_jwt', 'search_password', 'django_secret')}
            data.update(db_user='seafile_' + secrets.token_hex(4), search_user='search_' + secrets.token_hex(4),
                        admin_email='admin@seafile.local', admin_password=secrets.token_urlsafe(24))
            write_atomic(secret_file, json.dumps(data, indent=2) + '\n')
        for directory in ('mysql', 'redis', 'seasearch', 'seafile', 'seafile/seafile/logs', 'seadoc', 'credentials',
                          'onlyoffice/logs', 'onlyoffice/data', 'onlyoffice/lib',
                          'onlyoffice/postgresql', 'onlyoffice/rabbitmq', 'onlyoffice/redis', 'onlyoffice/fonts'):
            (VAR / directory).mkdir(parents=True, exist_ok=True)
        credentials = VAR / 'credentials/seafile-admin.json'
        if not credentials.exists():
            write_atomic(credentials, json.dumps({'email': data['admin_email'], 'initial_password': data['admin_password'],
                         'note': '仅首次登录使用；用户修改密码后此初始密码不会恢复。'}, ensure_ascii=False, indent=2) + '\n')
        url = public_url()
        protocol, host = url.split('://', 1)
        db = {'SEAFILE_MYSQL_DB_HOST': backend('db'), 'SEAFILE_MYSQL_DB_PORT': '3306',
              'SEAFILE_MYSQL_DB_USER': data['db_user'], 'SEAFILE_MYSQL_DB_PASSWORD': data['db_password'],
              'SEAFILE_MYSQL_DB_CCNET_DB_NAME': 'ccnet_db', 'SEAFILE_MYSQL_DB_SEAFILE_DB_NAME': 'seafile_db',
              'SEAFILE_MYSQL_DB_SEAHUB_DB_NAME': 'seahub_db'}
        cache = {'CACHE_PROVIDER': 'redis', 'REDIS_HOST': backend('redis'), 'REDIS_PORT': '6379', 'REDIS_PASSWORD': data['redis_password']}
        search_token = base64.b64encode(f"{data['search_user']}:{data['search_password']}".encode()).decode()
        envfile('db', {'MYSQL_ROOT_PASSWORD': data['db_root'], 'MYSQL_ROOT_HOST': '%', 'MYSQL_LOG_CONSOLE': 'true', 'MARIADB_AUTO_UPGRADE': '1'})
        envfile('redis', {'REDIS_PASSWORD': data['redis_password']})
        envfile('seasearch', {'SS_FIRST_ADMIN_USER': data['search_user'], 'SS_FIRST_ADMIN_PASSWORD': data['search_password'],
                'SS_MAX_OBJ_CACHE_SIZE': '2GB', 'SS_STORAGE_TYPE': 'disk', 'SS_LOG_TO_STDOUT': 'true', 'SS_LOG_LEVEL': 'info'})
        envfile('seafile', {**db, **cache, 'TIME_ZONE': 'Asia/Shanghai', 'JWT_PRIVATE_KEY': data['jwt'],
                'INIT_SEAFILE_MYSQL_ROOT_PASSWORD': data['db_root'], 'SEAFILE_SERVER_HOSTNAME': host,
                'SEAFILE_SERVER_PROTOCOL': protocol, 'SEAFILE_SERVER_LETSENCRYPT': 'false',
                'INIT_SEAFILE_ADMIN_EMAIL': data['admin_email'], 'INIT_SEAFILE_ADMIN_PASSWORD': data['admin_password'],
                'MD_FILE_COUNT_LIMIT': limits['MD_FILE_COUNT_LIMIT'],
                'ONLYOFFICE_JWT_SECRET': data['office_jwt'],
                'SEASEARCH_TOKEN': search_token,
                'ENABLE_GO_FILESERVER': 'true', 'ENABLE_SEADOC': 'true', 'SEADOC_SERVER_URL': url + '/sdoc-server',
                'ENABLE_NOTIFICATION_SERVER': 'true', 'NOTIFICATION_SERVER_URL': url + '/notification',
                'INNER_NOTIFICATION_SERVER_URL': 'http://' + backend('notification-server') + ':8083',
                'ENABLE_SEAFILE_AI': 'false', 'ENABLE_FACE_RECOGNITION': 'false'})
        envfile('seafile-md-server', {**db, **cache, **md_env,
                'MD_FILE_COUNT_LIMIT': limits['MD_FILE_COUNT_LIMIT'],
                'JWT_PRIVATE_KEY': data['jwt'], 'SEAFILE_LOG_TO_STDOUT': 'true'})
        envfile('notification-server', {**db, 'JWT_PRIVATE_KEY': data['jwt'],
                'SEAFILE_LOG_TO_STDOUT': 'true', 'NOTIFICATION_SERVER_LOG_LEVEL': 'info'})
        envfile('thumbnail-server', {
                'TIME_ZONE': 'Asia/Shanghai',
                'SEAFILE_MYSQL_DB_HOST': backend('db'), 'SEAFILE_MYSQL_DB_PORT': '3306',
                'SEAFILE_MYSQL_DB_USER': data['db_user'], 'SEAFILE_MYSQL_DB_PASSWORD': data['db_password'],
                'SEAFILE_MYSQL_DB_CCNET_DB_NAME': 'ccnet_db', 'SEAFILE_MYSQL_DB_SEAFILE_DB_NAME': 'seafile_db',
                'JWT_PRIVATE_KEY': data['jwt'],
                'INNER_SEAHUB_SERVICE_URL': 'http://' + backend('seafile'),
                'THUMBNAIL_IMAGE_ORIGINAL_SIZE_LIMIT': limits['THUMBNAIL_IMAGE_ORIGINAL_SIZE_LIMIT'],
                'SEAF_SERVER_STORAGE_TYPE': 'disk',
                'NON_ROOT': 'false'})
        envfile('seadoc', {'DB_HOST': backend('db'), 'DB_PORT': '3306', 'DB_USER': data['db_user'], 'DB_PASSWORD': data['db_password'],
                'DB_NAME': 'seahub_db', 'TIME_ZONE': 'Asia/Shanghai', 'JWT_PRIVATE_KEY': data['jwt'], 'SEAHUB_SERVICE_URL': 'http://' + backend('seafile')})
        office_db_password = hashlib.sha256(('onlyoffice-db:' + data['jwt']).encode()).hexdigest()
        envfile('onlyoffice', {'JWT_ENABLED': 'true', 'JWT_SECRET': data['office_jwt'],
                'DB_HOST': 'localhost', 'DB_PORT': '5432', 'DB_NAME': 'onlyoffice',
                'DB_USER': 'onlyoffice', 'DB_PWD': office_db_password, 'ALLOW_PRIVATE_IP_ADDRESS': 'true'})
        write_atomic(CONFIG / 'runtime.json', json.dumps({'public_url': url, 'local_test': os.environ.get('SEAFILE_LOCAL_TEST') == '1'}) + '\n')
        caddy = (PKG / 'Caddyfile.template').read_text()
        for name in ('seafile', 'onlyoffice', 'seadoc', 'notification-server', 'thumbnail-server'):
            caddy = caddy.replace('@' + name + '@', backend(name))
        caddy = caddy.replace('@protocol@', protocol)
        caddy = caddy.replace('@listenport@', '18880' if os.environ.get('SEAFILE_LOCAL_TEST') == '1' else '8080')
        write_atomic(CONFIG / 'Caddyfile', caddy, 0o644)
        write_atomic(CONFIG / 'ready', 'ready\n')


def install_hook():
    path = Path('/scripts/start.py')
    text = path.read_text()
    marker = '# lazycat-private-app-configuration'
    if marker in text:
        return
    needle = '    init_seafile_server()\n'
    if text.count(needle) != 1:
        raise ValueError('固定镜像的启动脚本结构不匹配，停止，避免不完整配置')
    text = text.replace(needle, needle + f'    call("python3 {PKG}/bootstrap.py configure") {marker}\n')
    write_atomic(path, text, 0o755)


def configure():
    """Called after upstream creates configs, before any Seafile process starts."""
    baseline = load_baseline()
    data = json.loads((CONFIG / 'secrets.json').read_text())
    runtime = json.loads((CONFIG / 'runtime.json').read_text())
    url = runtime['public_url']
    conf = VAR / 'seafile/seafile/conf'
    settings = conf / 'seahub_settings.py'
    if not settings.is_file():
        raise ValueError('Seafile 上游配置尚未初始化')
    common = {}
    for k, v in baseline['seahub_common_settings'].items():
        common[k] = tuple(v) if isinstance(v, list) else v
    csrf_origins = [url]
    extra_origins_file = CONFIG / 'extra-origins.json'
    if extra_origins_file.is_file():
        extra_cfg = json.loads(extra_origins_file.read_text(encoding='utf-8'))
        for origin in extra_cfg.get('csrf_trusted_origins', []):
            if isinstance(origin, str) and origin and origin not in csrf_origins:
                csrf_origins.append(origin)
    favicon_src = PKG / 'favicon.png'
    favicon_setting = {}
    if favicon_src.is_file():
        custom_dir = VAR / 'seafile/seafile/seahub-data/custom'
        custom_dir.mkdir(parents=True, exist_ok=True)
        favicon_dst = custom_dir / 'favicon.png'
        shutil.copy2(favicon_src, favicon_dst)
        favicon_dst.chmod(0o644)
        favicon_setting['FAVICON_PATH'] = 'custom/favicon.png'
    managed = {
        'TIME_ZONE': 'Asia/Shanghai',
        'SERVICE_URL': url,
        'FILE_SERVER_ROOT': url + '/seafhttp',
        'CSRF_TRUSTED_ORIGINS': csrf_origins,
        'SECURE_PROXY_SSL_HEADER': ('HTTP_X_FORWARDED_PROTO', 'https'),
        **common,
        **favicon_setting,
        'SEADOC_SERVER_URL': url + '/sdoc-server',
        'ONLYOFFICE_APIJS_URL': url + '/onlyofficeds/web-apps/apps/api/documents/api.js',
        'ONLYOFFICE_JWT_SECRET': data['office_jwt'],
        'METADATA_SERVER_URL': 'http://' + backend('seafile-md-server') + ':8084',
        'LAZY_COMPONENT_BACKENDS': {'/onlyofficeds': 'http://' + backend('onlyoffice') + ':80',
                                    '/sdoc-server': 'http://' + backend('seadoc') + ':80'},
    }
    generated = CONFIG / 'seahub-managed.py'
    values = '\n'.join(f'{k} = {v!r}' for k, v in managed.items()) + '\n'
    values += f'import sys as _sys\n_sys.path.append({str(PKG)!r})\n'
    values += "EXTRA_MIDDLEWARE = tuple(globals().get('EXTRA_MIDDLEWARE', ())) + ('component_access.OfficeCallbackSignatureMiddleware',)\n"
    write_atomic(generated, values)
    original = settings.read_text()
    marker = '# lazycat-private-app-settings'
    if marker not in original:
        original += f'\n{marker}\nexec(compile(open({str(generated)!r}).read(), {str(generated)!r}, "exec"))\n'
        write_atomic(settings, original)
    events = conf / 'seafevents.conf'
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.read(events)
    for section in ('INDEX FILES', 'SEASEARCH'):
        if not parser.has_section(section):
            parser.add_section(section)
    parser['INDEX FILES']['enabled'] = 'false'
    seasearch_cfg = dict(baseline['seasearch_settings'])
    seasearch_cfg.update({
        'seasearch_url': 'http://' + backend('seasearch') + ':4080',
        'seasearch_token': base64.b64encode(f"{data['search_user']}:{data['search_password']}".encode()).decode(),
    })
    parser['SEASEARCH'].update(seasearch_cfg)
    output = io.StringIO()
    parser.write(output)
    write_atomic(events, output.getvalue())
    dav = configparser.ConfigParser(interpolation=None)
    dav.read(conf / 'seafdav.conf')
    if not dav.has_section('WEBDAV'):
        dav.add_section('WEBDAV')
    dav['WEBDAV'].update(baseline['seafdav_settings'])
    output = io.StringIO()
    dav.write(output)
    write_atomic(conf / 'seafdav.conf', output.getvalue())
    install_component_access()


def install_component_access():
    latest = Path('/opt/seafile/seafile-server-latest/seahub/seahub')
    if latest.is_dir():
        source = latest
    else:
        candidates = sorted(Path('/opt/seafile').glob('seafile-pro-server-*'))
        if not candidates:
            raise ValueError('未找到 /opt/seafile/seafile-pro-server-* 目录，停止启动')
        source = candidates[-1] / 'seahub/seahub'
    marker = '# lazycat-component-private-requests'
    for name in ('onlyoffice/views.py', 'onlyoffice/converter.py', 'seadoc/apis.py',
                 'seadoc/utils.py', 'seadoc/sdoc_server_api.py', 'api2/endpoints/utils.py'):
        path = source / name
        text = path.read_text()
        if marker in text:
            continue
        if text.count('import requests\n') != 1:
            raise ValueError(f'固定镜像 {name} 的 requests 导入结构不匹配，停止启动')
        text = text.replace('import requests\n', 'from component_access import component_requests as requests ' + marker + '\n')
        write_atomic(path, text, 0o644)
    path = source / 'urls.py'
    text = path.read_text()
    marker = '# lazycat-component-session-view'
    if marker not in text:
        if 'urlpatterns' not in text:
            raise ValueError('固定镜像 URLConf 结构不匹配，停止启动')
        text += (f'\n{marker}\nfrom django.urls import path as _lazy_path\n'
                 'from component_access import auth_view as _lazy_auth_view\n'
                 "urlpatterns += [_lazy_path('__component_auth/', _lazy_auth_view)]\n")
        write_atomic(path, text, 0o644)


def prepare_office():
    """Keep the bundled local PostgreSQL and Office config on the saved key."""
    if not re.fullmatch(r'[0-9a-f]{64}', os.environ.get('DB_PWD', '')):
        raise ValueError('OnlyOffice 内部数据库密码格式不匹配，停止启动')
    if os.environ.get('DB_HOST') != 'localhost' or os.environ.get('DB_USER') != 'onlyoffice':
        raise ValueError('仅支持本应用自带的 OnlyOffice 数据库')
    path = Path('/app/ds/run-document-server.sh')
    original = path.read_text()
    marker = '# lazycat-private-office-local-db'
    if marker in original:
        return
    branch = '    # change rights for postgres directory\n'
    after_start = 'if [ ${PG_NEW_CLUSTER} = "true" ]; then\n'
    if original.count(branch) != 1 or original.count(after_start) != 1:
        raise ValueError('固定 OnlyOffice 镜像的启动脚本结构不匹配，停止启动')
    original = original.replace(branch, '    update_db_settings ' + marker + '\n' + branch)
    reconcile = '''if [ "${PG_NEW_CLUSTER}" != "true" ] && [ "$DB_HOST" = "localhost" ]; then
  printf "ALTER ROLE \\"onlyoffice\\" WITH PASSWORD '%s';\\n" "$DB_PWD" | sudo -u postgres psql --no-psqlrc -v ON_ERROR_STOP=1 >/dev/null
fi

'''
    original = original.replace(after_start, reconcile + after_start)
    write_atomic(path, original, 0o755)


def hold_init():
    stop = False

    def handle(_signum, _frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, handle)
    signal.signal(signal.SIGINT, handle)
    while not stop:
        time.sleep(3600)


if __name__ == '__main__':
    action = sys.argv[1] if len(sys.argv) > 1 else ''
    if action == 'init':
        initialize()
        if os.environ.get('SEAFILE_INIT_ONCE') != '1':
            hold_init()
    elif action == 'install-hook':
        install_hook()
    elif action == 'configure':
        configure()
    elif action == 'prepare-office':
        prepare_office()
    else:
        raise SystemExit('未知动作')
