"""Pro offline regressions: first initialization only."""
import base64
from pathlib import Path
import shutil
import subprocess
import unittest

from base_generator import GeneratorTestMixin, ROOT


class ProGeneratorTests(GeneratorTestMixin, unittest.TestCase):
    SCRIPT = ROOT / 'init-seafile13pro.sh'
    EDITION = 'pro'
    DEFAULT_PREFIX = 'seafile13pro'
    EXPECTED_SERVICES = {
        'db', 'redis', 'seafile', 'seasearch', 'onlyoffice', 'seadoc',
        'caddy', 'seafile-md-server', 'notification-server', 'thumbnail-server',
    }
    EXPECTED_IMAGE_MARKER = 'seafile-pro-mc:'
    WRONG_KIND = 'seafile13-ce-v1'
    WRONG_IMAGE = 'seafileltd/seafile-mc:13.0-latest'

    def test_seasearch_credentials_and_arch_override(self):
        self.generate(SEASEARCH_ARCH='arm64')
        vals = self.values()
        self.assertEqual(vals['SEASEARCH_IMAGE'], 'seafileltd/seasearch-nomkl:1.0-latest')
        self.assertEqual(
            base64.b64decode(vals['SEASEARCH_TOKEN']).decode(),
            vals['INIT_SS_ADMIN_USER'] + ':' + vals['INIT_SS_ADMIN_PASSWORD'],
        )
        data = self.compose()['services']
        self.assertEqual(data['seasearch']['environment']['SS_FIRST_ADMIN_PASSWORD'], vals['INIT_SS_ADMIN_PASSWORD'])
        self.assertIn('--appendonly yes', data['redis']['command'][-1])

        shutil.rmtree(self.target)
        self.generate(SEASEARCH_ARCH='amd64')
        self.assertEqual(self.values()['SEASEARCH_IMAGE'], 'seafileltd/seasearch:1.0-latest')

        shutil.rmtree(self.target)
        self.generate(good=False, SEASEARCH_ARCH='riscv64')

    def test_configure_idempotence(self):
        self.generate()
        conf = Path(self.tmp.name) / 'conf'
        conf.mkdir()
        (conf / 'seahub_settings.py').write_text('CUSTOM = 42\n')
        (conf / 'seafevents.conf').write_text('[OTHER]\nkeep=true\n')
        (conf / 'seafdav.conf').write_text('[WEBDAV]\nenabled = false\ncustom_option = keep\n')
        cmd = ['python3', str(self.target / 'configure.py'), str(conf)]
        for _ in range(2):
            subprocess.run(cmd, env=dict(self.env, **self.values()), check=True, capture_output=True)
        text = (conf / 'seahub_settings.py').read_text()
        self.assertIn('CUSTOM = 42', text)
        self.assertEqual(text.count('# BEGIN SEAFILE13_PRO MANAGED'), 1)
        self.assertEqual(len(list(conf.glob('seahub_settings.py.before-deploy-*'))), 1)
        self.assertIn('ENABLE_VIDEO_THUMBNAIL = True', text)
        self.assertIn('[SEASEARCH]', (conf / 'seafevents.conf').read_text())
        dav = (conf / 'seafdav.conf').read_text()
        self.assertIn('enabled = true', dav)
        self.assertIn('custom_option = keep', dav)
        self.assertEqual(len(list(conf.glob('seafdav.conf.before-deploy-*'))), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
