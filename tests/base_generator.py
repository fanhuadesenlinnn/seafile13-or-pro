"""Shared offline regression test base for CE and Pro init scripts."""
import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
STRIP_PREFIXES = (
    'SEAFILE_', 'CADDY_', 'INIT_', 'DOCKER_', 'COMPOSE_', 'ONLYOFFICE_',
    'MD_', 'THUMBNAIL_', 'REDIS_', 'JWT_', 'CONTAINER_', 'IMAGE_',
    'EXTERNAL_', 'DEPLOY_', 'GENERATE_', 'SEASEARCH_', 'SEADOC_',
)


class GeneratorTestMixin:
    SCRIPT: Path
    EDITION: str
    DEFAULT_PREFIX: str
    EXPECTED_SERVICES: set[str]
    EXPECTED_IMAGE_MARKER: str
    WRONG_KIND: str
    WRONG_IMAGE: str

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix=f'seafile-{self.EDITION}-test-')
        self.target = Path(self.tmp.name) / 'deployment with spaces'
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(STRIP_PREFIXES)}
        self.env.update(
            GENERATE_ONLY='1',
            SEAFILE_SERVER_HOSTNAME='files.example.test',
            DOCKER_COMMAND='docker',
            DOCKER_COMPOSE_COMMAND='docker compose',
        )

    def tearDown(self):
        self.tmp.cleanup()

    def generate(self, good=True, **env):
        r = subprocess.run(
            ['bash', str(self.SCRIPT), str(self.target)],
            env=dict(self.env, **env),
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode == 0, good, r.stderr + r.stdout)
        return r

    def values(self):
        return dict(
            line.split('=', 1)
            for line in (self.target / '.env').read_text().splitlines()
            if line and not line.startswith('#')
        )

    def edit(self, **changes):
        data = self.values()
        data.update(changes)
        (self.target / '.env').write_text(''.join(f'{k}={v}\n' for k, v in data.items()))

    def reject_saved_env(self):
        r = subprocess.run(
            ['bash', str(self.target / 'compose.sh'), 'config'],
            env=self.env,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(r.returncode, 0)
        return r

    def compose(self, **extra_env):
        if not shutil.which('docker'):
            self.skipTest('Docker CLI required for Compose rendering (no daemon needed)')
        r = subprocess.run(
            ['bash', str(self.target / 'compose.sh'), 'config', '--format', 'json'],
            env=dict(self.env, **extra_env),
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_complete_stack_and_static_caddyfile(self):
        self.generate()
        data = self.compose()
        services = data['services']
        self.assertEqual(set(services), self.EXPECTED_SERVICES)
        self.assertFalse(data.get('volumes'))
        for name, service in services.items():
            self.assertEqual(service['container_name'], f'{self.DEFAULT_PREFIX}-{name}')
            self.assertEqual(service['restart'], 'unless-stopped')
            self.assertEqual(service['logging']['driver'], 'json-file')
            self.assertEqual(service['logging']['options']['max-size'], '10m')
            self.assertEqual(service['logging']['options']['max-file'], '3')
            self.assertFalse(service.get('labels'))
            for mount in service.get('volumes', []):
                self.assertEqual(mount['type'], 'bind')
                self.assertNotEqual(mount['target'], '/var/run/docker.sock')
                if mount['target'] == '/etc/caddy/Caddyfile':
                    self.assertEqual(mount['source'], str(self.target / 'Caddyfile'))
                    self.assertTrue(mount.get('read_only'))
                else:
                    self.assertTrue(mount['source'].startswith(str(self.target / 'data') + '/'))
        self.assertIn('/var/lib/postgresql', {v['target'] for v in services['onlyoffice']['volumes']})
        self.assertIn(self.EXPECTED_IMAGE_MARKER, services['seafile']['image'])
        self.assertIn('healthcheck', services['caddy'])
        self.assertIn('healthcheck', services['onlyoffice'])
        self.assertEqual(services['thumbnail-server']['environment']['INNER_SEAHUB_SERVICE_URL'], 'http://seafile')
        self.assertEqual(services['seafile']['environment']['REDIS_PASSWORD'], services['redis']['environment']['REDIS_PASSWORD'])
        self.assertEqual([n for n, v in services.items() if v.get('ports')], ['caddy'])
        self.assertEqual((self.target / '.env').stat().st_mode & 0o777, 0o600)
        self.assertFalse(list(self.target.glob('.generated.*')))

        caddyfile = (self.target / 'Caddyfile').read_text()
        self.assertIn('trusted_proxies static 127.0.0.1/32', caddyfile)
        self.assertIn('trusted_proxies_strict', caddyfile)
        self.assertIn('-Server', caddyfile)
        self.assertIn('-X-Powered-By', caddyfile)
        self.assertIn('handle /onlyofficeds/info/*', caddyfile)
        self.assertIn('@seafdav path /seafdav /seafdav/*', caddyfile)
        self.assertIn('reverse_proxy seafile:8080', caddyfile)
        self.assertIn('handle_path /onlyofficeds/*', caddyfile)
        self.assertIn('handle /socket.io/*', caddyfile)
        self.assertIn('handle_path /sdoc-server/*', caddyfile)
        self.assertIn('handle_path /notification*', caddyfile)
        self.assertIn('handle /thumbnail/ping', caddyfile)
        self.assertIn('handle /thumbnail/*', caddyfile)

        for path in self.target.glob('*.sh'):
            subprocess.run(['bash', '-n', str(path)], check=True)
        for path in self.target.glob('*.py'):
            ast.parse(path.read_text())

    def test_existing_deployment_refused_without_changes(self):
        self.generate()
        before = (self.target / '.env').read_bytes()
        (self.target / 'data').mkdir()
        sentinel = self.target / 'data' / 'keep.txt'
        sentinel.write_text('untouched')
        self.generate(
            good=False,
            SEAFILE_SERVER_HOSTNAME='evil.example.test',
            CADDY_HOST_PORT='2222',
            INIT_SEAFILE_ADMIN_PASSWORD='changed',
            IMAGE_PREFIX='changed.example',
        )
        self.assertEqual(before, (self.target / '.env').read_bytes())
        self.assertEqual(sentinel.read_text(), 'untouched')

    def test_ambient_settings_cannot_redirect_internal_services(self):
        self.generate()
        services = self.compose(
            SEAFILE_MYSQL_DB_HOST='unrelated-db',
            CACHE_PROVIDER='memcached',
            REDIS_HOST='unrelated-cache',
            MD_PORT='9999',
            SEADOC_VOLUME='/unrelated/data',
            COMPOSE_FILE='/unrelated.yml',
            ONLYOFFICE_JWT_SECRET='wrong',
        )['services']
        self.assertEqual(services['seafile-md-server']['environment']['SEAFILE_MYSQL_DB_HOST'], 'db')
        self.assertEqual(services['seafile-md-server']['environment']['REDIS_HOST'], 'redis')
        self.assertEqual(services['seafile-md-server']['environment']['MD_PORT'], '8084')
        self.assertEqual(services['onlyoffice']['environment']['JWT_SECRET'], self.values()['ONLYOFFICE_JWT_SECRET'])
        self.assertTrue(services['seadoc']['volumes'][0]['source'].endswith('/data/seadoc'))

    def test_external_proxy_multiple_sites_and_ipv6_proxies(self):
        self.generate(
            SEAFILE_SERVER_PROTOCOL='https',
            EXTERNAL_REVERSE_PROXY='1',
            CADDY_SITE='http://files.example.test,http://192.168.1.22',
            CADDY_HOST_PORT='28080',
            CADDY_BIND_ADDRESS='::1',
            CADDY_TRUSTED_PROXIES='127.0.0.1/32 ::1/128 10.0.0.0/8',
        )
        self.assertEqual(self.values()['CADDY_SITE'], 'http://files.example.test, http://192.168.1.22')
        self.assertEqual(self.values()['SEAFILE_SERVER_HOSTNAME'], 'files.example.test')
        caddyfile = (self.target / 'Caddyfile').read_text()
        self.assertIn('http://files.example.test, http://192.168.1.22 {', caddyfile)
        self.assertIn('trusted_proxies static 127.0.0.1/32 ::1/128 10.0.0.0/8', caddyfile)
        self.assertIn('header_up X-Forwarded-Proto https', caddyfile)
        data = self.compose()['services']
        self.assertEqual(data['caddy']['ports'][0]['target'], 80)
        self.assertEqual(data['caddy']['ports'][0]['host_ip'], '::1')

    def test_https_and_smart_image_prefix(self):
        self.generate(
            SEAFILE_SERVER_PROTOCOL='https',
            IMAGE_PREFIX='mirror.example:5000',
            CONTAINER_PREFIX=f'{self.EDITION}-second',
            ONLYOFFICE_IMAGE='ghcr.io/custom/documentserver:8.1.0.1',
        )
        data = self.compose()['services']
        self.assertEqual({p['target'] for p in data['caddy']['ports']}, {80, 443})
        # Official library images get library/ prefix under proxy registry.
        self.assertEqual(data['db']['image'], 'mirror.example:5000/library/mariadb:10.11')
        self.assertEqual(data['redis']['image'], 'mirror.example:5000/library/redis:7-alpine')
        self.assertEqual(data['caddy']['image'], 'mirror.example:5000/library/caddy:2-alpine')
        # Docker Hub org images get registry prefix directly.
        self.assertTrue(data['seafile']['image'].startswith('mirror.example:5000/seafileltd/'))
        # Explicit custom registry image is preserved untouched.
        self.assertEqual(data['onlyoffice']['image'], 'ghcr.io/custom/documentserver:8.1.0.1')
        self.assertTrue(all(s['container_name'].startswith(f'{self.EDITION}-second-') for s in data.values()))

    def test_invalid_inputs_and_strict_network_validation(self):
        bad_cases = [
            ('CADDY_HOST_PORT', '65536'),
            ('CADDY_HOST_PORT', '080'),
            ('SEAFILE_SERVER_HOSTNAME', 'https://bad'),
            ('DOCKER_COMPOSE_COMMAND', 'docker compose; touch /tmp/bad'),
            ('SEAFILE_SERVER_PROTOCOL', 'ftp'),
            ('CONTAINER_PREFIX', '../bad'),
            ('EXTERNAL_REVERSE_PROXY', '2'),
            ('CADDY_BIND_ADDRESS', '999.999.999.999'),
            ('CADDY_BIND_ADDRESS', '01.2.3.4'),
            ('CADDY_BIND_ADDRESS', '1:2:3'),
            ('CADDY_TRUSTED_PROXIES', '127.0.0.1/33'),
            ('CADDY_TRUSTED_PROXIES', '::1/129'),
            ('CADDY_TRUSTED_PROXIES', '256.0.0.1/24'),
        ]
        for key, value in bad_cases:
            with self.subTest(key=key, value=value):
                self.generate(good=False, **{key: value})
                self.assertFalse((self.target / '.env').exists())
                shutil.rmtree(self.target)

    def test_hostname_out_of_range_port_rejected_in_saved_env(self):
        self.generate(EXTERNAL_REVERSE_PROXY='1', SEAFILE_SERVER_PROTOCOL='https')
        self.edit(SEAFILE_SERVER_HOSTNAME='files.example.test:70000')
        self.reject_saved_env()

    def test_missing_env_with_existing_data_rejected(self):
        (self.target / 'data').mkdir(parents=True)
        self.generate(good=False)
        self.assertFalse((self.target / '.env').exists())

    def test_deployer_refuses_existing_data_before_docker(self):
        self.generate()
        (self.target / 'data').mkdir()
        r = subprocess.run(
            ['bash', str(self.target / 'deploy.sh')],
            env=self.env,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('仅支持首次初始化', r.stderr)
        self.assertFalse((self.target / '.operation-lock').exists())

    def test_nonempty_directory_and_broken_symlink_refused(self):
        self.target.mkdir()
        keep = self.target / 'common.sh'
        keep.write_text('user content')
        self.generate(good=False)
        self.assertEqual(keep.read_text(), 'user content')
        keep.unlink()
        (self.target / '.env').symlink_to(self.target / 'missing')
        self.generate(good=False)
        self.assertTrue((self.target / '.env').is_symlink())

    def test_lock_refuses_concurrent_operation(self):
        (self.target / '.operation-lock').mkdir(parents=True)
        self.generate(good=False)

    def test_untrusted_env_never_executes(self):
        self.generate()
        marker = Path(self.tmp.name) / 'should-not-exist'
        self.edit(TIME_ZONE=f'$(touch {marker})')
        self.reject_saved_env()
        self.assertFalse(marker.exists())

    def test_wrong_edition_directory_is_rejected(self):
        self.generate()
        self.edit(DEPLOYMENT_KIND=self.WRONG_KIND, SEAFILE_IMAGE=self.WRONG_IMAGE)
        self.reject_saved_env()

    def test_missing_and_duplicate_keys_rejected(self):
        self.generate()
        env = self.target / '.env'
        original = env.read_text()
        env.write_text(original + 'TIME_ZONE=UTC\n')
        self.reject_saved_env()
        env.write_text('\n'.join(l for l in original.splitlines() if not l.startswith('REDIS_PASSWORD=')) + '\n')
        self.reject_saved_env()
