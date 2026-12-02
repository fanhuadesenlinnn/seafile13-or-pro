#!/usr/bin/env python3
"""Render LazyCat manifest or local test compose from the shared baseline + profile."""
import argparse
import json
from pathlib import Path
import shutil
import yaml

SCRIPT_DIR = Path(__file__).resolve().parent
LAZYCAT_DIR = SCRIPT_DIR.parent
CONTENT_SRC = LAZYCAT_DIR / 'content'

DATA = {
    'db': [('mysql', '/var/lib/mysql')],
    'redis': [('redis', '/data')],
    'seasearch': [('seasearch', '/opt/seasearch/data')],
    'seafile': [('seafile', '/shared')],
    'seadoc': [('seadoc', '/shared')],
    'seafile-md-server': [('seafile', '/shared')],
    'notification-server': [('seafile/seafile/logs', '/shared/seafile/logs')],
    'thumbnail-server': [('seafile', '/shared')],
    'onlyoffice': [('onlyoffice/' + name, target) for name, target in (
        ('logs', '/var/log/onlyoffice'), ('data', '/var/www/onlyoffice/Data'),
        ('lib', '/var/lib/onlyoffice'), ('postgresql', '/var/lib/postgresql'),
        ('rabbitmq', '/var/lib/rabbitmq'), ('redis', '/var/lib/redis'),
        ('fonts', '/usr/share/fonts/truetype/custom'))],
    'gateway': [],
    'init': [],
}


def sync_content(profile_dir: Path):
    target = profile_dir / 'content'
    target.mkdir(parents=True, exist_ok=True)
    for src in sorted(CONTENT_SRC.iterdir()):
        if src.is_file() and src.name != '__pycache__':
            dst = target / src.name
            shutil.copy2(src, dst)
            if src.suffix == '.sh':
                dst.chmod(0o755)


def services(lock, app_id: str, local: bool, content_dir: Path):
    output = {}
    for role in DATA:
        image_key = {'init': 'seafile', 'gateway': 'caddy'}.get(role, role)
        record = lock['services'][image_key]
        image = record['source_digest'] if local else record['lazycat_image']
        if not local and (not image or not image.startswith('registry.lazycat.cloud/')):
            raise ValueError(f'{role}: 缺少已转存的懒猫镜像，拒绝生成安装配置')
        dependencies = [] if role == 'init' else ['init']
        if role in ('seafile', 'seadoc', 'seafile-md-server', 'notification-server', 'thumbnail-server'):
            dependencies += ['db']
        if role in ('seafile', 'seadoc', 'seafile-md-server', 'notification-server'):
            dependencies += ['redis']
        if role in ('seadoc', 'seafile-md-server', 'notification-server', 'thumbnail-server', 'gateway'):
            dependencies += ['seafile']
        command = f'/bin/sh /lzcapp/pkg/content/entrypoint.sh {role}'
        service = {'image': image, 'entrypoint': command}
        if dependencies:
            service['depends_on'] = dependencies
        health = {
            'init': 'test -f /lzcapp/var/config/ready',
            'db': '/usr/local/bin/healthcheck.sh --connect --mariadbupgrade --innodb_initialized',
            'redis': '. /lzcapp/var/config/redis.env; REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli ping | grep -qx PONG',
            'seafile': 'curl -fsS http://127.0.0.1:80/api2/ping/ >/dev/null',
            'seadoc': "bash -c 'echo > /dev/tcp/127.0.0.1/80'",
            'onlyoffice': 'curl -fsS http://127.0.0.1/healthcheck | grep -qx true',
            'notification-server': "bash -c 'echo > /dev/tcp/127.0.0.1/8083'",
            'seafile-md-server': "bash -c 'echo > /dev/tcp/127.0.0.1/8084'",
            'thumbnail-server': 'curl -fsS http://127.0.0.1:80/ping | grep -qx pong',
            'seasearch': "bash -c 'echo > /dev/tcp/127.0.0.1/4080'",
            'gateway': 'wget -q -O /dev/null http://127.0.0.1:8080/__app_health',
        }
        service['healthcheck'] = {'test': ['CMD-SHELL', health[role].replace('$', '$$')], 'interval': '10s',
                                  'timeout': '5s', 'retries': 30, 'start_period': '180s'}
        if role == 'onlyoffice':
            service['shm_size'] = '256m'
        if local:
            service['healthcheck']['test'] = [part.replace(':8080/__app_health', ':18880/__app_health')
                                              for part in service['healthcheck']['test']]
            service['platform'] = 'linux/amd64'
            service['entrypoint'] = command.split()
            service['restart'] = 'unless-stopped'
            if dependencies:
                service['depends_on'] = {name: {'condition': 'service_healthy'} for name in dependencies}
            service['environment'] = {
                'SEAFILE_LOCAL_TEST': '1',
                'SEAFILE_PUBLIC_URL': 'http://seafile-test.localhost:18880',
                'SEAFILE_APP_ID': app_id,
            }
            if role == 'onlyoffice':
                service['environment']['ERL_FLAGS'] = '+JPperf true'
            service['volumes'] = [
                {'type': 'bind', 'source': str(content_dir), 'target': '/lzcapp/pkg/content', 'read_only': True},
                {'type': 'volume', 'source': 'appvar', 'target': '/lzcapp/var'},
            ] + [
                {'type': 'volume', 'source': 'appvar', 'target': target, 'volume': {'subpath': source}}
                for source, target in DATA[role]
            ]
            if role == 'gateway':
                service['ports'] = ['127.0.0.1:18880:18880']
                service['networks'] = {'default': {'aliases': ['seafile-test.localhost']}}
        else:
            service['binds'] = [f'/lzcapp/var/{source}:{target}' for source, target in DATA[role]]
        output[role] = service
    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--profile', type=Path, required=True, help='私有配置目录（包含 package.yml 和 images.lock.json）')
    parser.add_argument('--local', action='store_true')
    parser.add_argument('--subdomain', default='seafilepro')
    args = parser.parse_args()

    profile = args.profile.resolve()
    sync_content(profile)
    package = yaml.safe_load((profile / 'package.yml').read_text(encoding='utf-8'))
    app_id = package['package']
    subdomain = package.get('x_subdomain', args.subdomain)
    lock = json.loads((profile / 'images.lock.json').read_text(encoding='utf-8'))
    values = services(lock, app_id, args.local, profile / 'content')
    if args.local:
        output = profile / '.local/compose.yml'
        data = {'name': 'lazycat-seafile-pro-test', 'services': values, 'volumes': {'appvar': {}}}
    else:
        output = profile / 'lzc-manifest.yml'
        data = {
            'usage': '首次启动可能需要数分钟。使用 Seafile 自身账号登录；初始凭据位于应用数据 credentials/seafile-admin.json。',
            'application': {
                'subdomain': subdomain,
                'background_task': True,
                'public_path': ['/'],
                'routes': [f'/=http://gateway.{app_id}.lzcapp:8080'],
            },
            'services': values,
        }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')
    print(output)


if __name__ == '__main__':
    main()
