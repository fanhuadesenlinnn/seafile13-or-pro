"""Unit tests for the shared baseline and LazyCat adapter rendering."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
LAZYCAT = ROOT / 'src' / 'lazycat'


class LazyCatAdapterTests(unittest.TestCase):
    def test_baseline_json_matches_python_source(self):
        sys.path.insert(0, str(ROOT / 'src'))
        from baseline import export_lazycat_baseline
        loaded = json.loads((LAZYCAT / 'content' / 'baseline.json').read_text(encoding='utf-8'))
        self.assertEqual(loaded, export_lazycat_baseline())
        self.assertIn('thumbnail-server', loaded['images'])
        self.assertEqual(loaded['images']['caddy'], 'caddy:2-alpine')

    def test_render_generates_manifest_with_thumbnail_and_parameterized_app_id(self):
        baseline = json.loads((LAZYCAT / 'content' / 'baseline.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp)
            (profile / 'package.yml').write_text(
                'package: org.example.seafilepro\nversion: 13.0.31-1\nname: Seafile Pro\n',
                encoding='utf-8',
            )
            services = {}
            for name, tag in baseline['images'].items():
                repo = tag.split(':', 1)[0]
                services[name] = {
                    'source_tag_observed': tag,
                    'source_digest': f'{repo}@sha256:' + 'a' * 64,
                    'architecture': 'amd64',
                    'lazycat_image': f'registry.lazycat.cloud/demo/{repo}:deadbeef',
                }
            (profile / 'images.lock.json').write_text(
                json.dumps({'schema_version': 1, 'services': services}),
                encoding='utf-8',
            )
            subprocess.run(
                [sys.executable, str(LAZYCAT / 'scripts' / 'render.py'), '--profile', str(profile)],
                check=True,
                stdout=subprocess.PIPE,
            )
            manifest = yaml.safe_load((profile / 'lzc-manifest.yml').read_text(encoding='utf-8'))
            self.assertEqual(
                manifest['application']['routes'],
                ['/=http://gateway.org.example.seafilepro.lzcapp:8080'],
            )
            self.assertIn('thumbnail-server', manifest['services'])
            self.assertEqual(manifest['services']['thumbnail-server']['binds'], ['/lzcapp/var/seafile:/shared'])
            self.assertTrue((profile / 'content' / 'baseline.json').is_file())
            self.assertIn('lazycat-tls', (profile / 'content' / 'entrypoint.sh').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
