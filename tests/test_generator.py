"""CE offline regressions: no image pulls, daemon access or third-party Python packages."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from base_generator import GeneratorTestMixin, ROOT


class GeneratorTests(GeneratorTestMixin, unittest.TestCase):
    SCRIPT = ROOT / 'init-seafile13ce.sh'
    EDITION = 'ce'
    DEFAULT_PREFIX = 'seafile13ce'
    EXPECTED_SERVICES = {
        'db', 'redis', 'seafile', 'caddy', 'onlyoffice', 'seadoc',
        'seafile-md-server', 'notification-server', 'thumbnail-server',
    }
    EXPECTED_IMAGE_MARKER = 'seafile-mc:'
    WRONG_KIND = 'seafile13-pro-v1'
    WRONG_IMAGE = 'seafileltd/seafile-pro-mc:13.0-latest'

    def test_ce_excludes_seasearch(self):
        self.generate()
        data = self.compose()
        self.assertNotIn('seasearch', json.dumps(data).lower())

    def test_configuration_is_idempotent_and_preserves_custom_settings(self):
        self.generate()
        conf = Path(self.tmp.name) / 'conf'
        conf.mkdir()
        settings = conf / 'seahub_settings.py'
        settings.write_text('CUSTOM_SETTING = "keep"\n')
        (conf / 'seafdav.conf').write_text('[WEBDAV]\nenabled = false\ncustom_option = keep\n')
        env = dict(self.env, **self.values())
        cmd = [shutil.which('python3'), str(self.target / 'configure.py'), str(conf)]
        subprocess.run(cmd, env=env, check=True, capture_output=True)
        before = {p.name: p.read_bytes() for p in conf.iterdir()}
        subprocess.run(cmd, env=env, check=True, capture_output=True)
        self.assertEqual(before, {p.name: p.read_bytes() for p in conf.iterdir()})
        self.assertIn('CUSTOM_SETTING = "keep"', settings.read_text())
        self.assertIn('enabled = true', (conf / 'seafdav.conf').read_text())
        self.assertIn('custom_option = keep', (conf / 'seafdav.conf').read_text())
        namespace = {}
        exec(compile(settings.read_text(), str(settings), 'exec'), namespace)
        self.assertTrue(namespace['ENABLE_VIDEO_THUMBNAIL'])
        self.assertTrue(namespace['ENABLE_METADATA_MANAGEMENT'])
        self.assertEqual(namespace['SERVICE_URL'], 'http://files.example.test:28080')


if __name__ == '__main__':
    unittest.main(verbosity=2)
