#!/usr/bin/env python3
"""Fast preflight check verifying image hook points before full local integration tests."""
import argparse
import json
import os
from pathlib import Path
import subprocess

SEAFILE_CHECK = r'''
from pathlib import Path
start = Path("/scripts/start.py").read_text()
assert start.count("    init_seafile_server()\n") == 1, "start.py hook mismatch"
latest = Path("/opt/seafile/seafile-server-latest")
if latest.exists():
    src = latest / "seahub/seahub"
else:
    candidates = sorted(Path("/opt/seafile").glob("seafile-pro-server-*"))
    assert candidates, "seafile-pro-server-* not found"
    src = candidates[-1] / "seahub/seahub"
for name in (
    "onlyoffice/views.py",
    "onlyoffice/converter.py",
    "seadoc/apis.py",
    "seadoc/utils.py",
    "seadoc/sdoc_server_api.py",
    "api2/endpoints/utils.py",
):
    text = (src / name).read_text()
    assert text.count("import requests\n") == 1, f"{name} import requests mismatch"
assert "urlpatterns" in (src / "urls.py").read_text(), "urls.py mismatch"
print("PASS seafile hooks")
'''

OFFICE_CHECK = r'''
from pathlib import Path
text = Path("/app/ds/run-document-server.sh").read_text()
assert text.count("    # change rights for postgres directory\n") == 1, "office branch mismatch"
assert text.count('if [ ${PG_NEW_CLUSTER} = "true" ]; then\n') == 1, "office PG_NEW_CLUSTER mismatch"
assert Path("/etc/postgresql/14/main/postgresql.conf").is_file(), "postgresql.conf missing"
print("PASS onlyoffice hooks")
'''


def docker_cmd():
    ctx = os.environ.get('SEAFILE_DOCKER_CONTEXT')
    return ['docker', '--context', ctx] if ctx else ['docker']


def main():
    parser = argparse.ArgumentParser(description='校验目标镜像中的启动脚本和补丁点是否与 LazyCat 适配层兼容')
    parser.add_argument('--profile', type=Path, required=True)
    args = parser.parse_args()
    lock = json.loads((args.profile.resolve() / 'images.lock.json').read_text(encoding='utf-8'))
    dc = docker_cmd()

    seafile_img = lock['services']['seafile']['source_digest']
    subprocess.run(dc + ['run', '--rm', '--platform', 'linux/amd64', '--entrypoint', 'python3',
                         seafile_img, '-c', SEAFILE_CHECK], check=True)

    caddy_img = lock['services']['caddy']['source_digest']
    subprocess.run(dc + ['run', '--rm', '--platform', 'linux/amd64', '--entrypoint', 'sh',
                         caddy_img, '-c', 'command -v caddy >/dev/null && caddy version'], check=True)
    print('PASS caddy binary')

    thumb_img = lock['services']['thumbnail-server']['source_digest']
    subprocess.run(dc + ['run', '--rm', '--platform', 'linux/amd64', '--entrypoint', 'sh',
                         thumb_img, '-c', 'test -x /sbin/my_init && test -x /scripts/enterpoint.sh && echo "PASS thumbnail entrypoint"'], check=True)

    office_img = lock['services']['onlyoffice']['source_digest']
    if subprocess.run(dc + ['image', 'inspect', office_img],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        subprocess.run(dc + ['run', '--rm', '--platform', 'linux/amd64', '--entrypoint', 'python3',
                             office_img, '-c', OFFICE_CHECK], check=True)
    else:
        print('SKIP onlyoffice (image not cached locally; pinned at 8.1.0.1)')


if __name__ == '__main__':
    main()
