#!/usr/bin/env python3
"""Build a private LPK from the shared LazyCat adapter + a private profile directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import yaml

SCRIPT_DIR = Path(__file__).resolve().parent


def run(args, cwd):
    subprocess.run(args, cwd=cwd, check=True)


def main():
    parser = argparse.ArgumentParser(description='构建私有懒猫 LPK（不发布官方应用商店）')
    parser.add_argument('--profile', type=Path, required=True)
    parser.add_argument('--skip-verification-proof', action='store_true',
                        help='跳过 .local/verification.json 检查（仅用于预构建调试）')
    args = parser.parse_args()

    profile = args.profile.resolve()
    cli_root = Path(os.environ['LZC_CLI_ROOT']).resolve()
    cli_package = json.loads((cli_root / 'package.json').read_text(encoding='utf-8'))
    assert cli_package['name'] == '@lazycatcloud/lzc-cli', 'LZC_CLI_ROOT 必须指向 @lazycatcloud/lzc-cli'
    cli = [shutil.which('node'), str(cli_root / 'scripts/cli.js')]

    run([sys.executable, str(SCRIPT_DIR / 'render.py'), '--profile', str(profile)], cwd=profile)

    if not args.skip_verification_proof:
        proof = json.loads((profile / '.local/verification.json').read_text(encoding='utf-8'))
        content_hash = hashlib.sha256(b''.join(
            str(p.relative_to(profile)).encode() + p.read_bytes()
            for p in sorted((profile / 'content').glob('*')) if p.is_file()
        )).hexdigest()
        assert proof['content_sha256'] == content_hash, '运行脚本修改后必须重新完成集成验证'

    lock = json.loads((profile / 'images.lock.json').read_text(encoding='utf-8'))
    for name, item in lock['services'].items():
        verified = item.get('mirror_verification', {})
        assert verified.get('source_digest') == item['source_digest'] and verified.get('image') == item['lazycat_image'], f'{name}: 镜像内容尚未验证'

    bytecode = profile / 'content/__pycache__'
    if bytecode.exists():
        shutil.rmtree(bytecode)

    package = yaml.safe_load((profile / 'package.yml').read_text(encoding='utf-8'))
    assert set(package.get('unsupported_platforms', [])) <= {'ios', 'android', 'linux', 'windows', 'macos', 'tvos'}
    output = profile / 'dist' / f"seafile-pro-{package['version']}-amd64.lpk"
    output.parent.mkdir(exist_ok=True)
    run(cli + ['project', 'release', '-f', 'lzc-build.yml', '-o', str(output)], cwd=profile)
    run(cli + ['lpk', 'lint', str(output)], cwd=profile)

    with tarfile.open(output) as archive:
        members = archive.getmembers()
        assert not any('/.private/' in m.name or m.name.endswith('secrets.json') or m.name.endswith('.env') for m in members)
        manifest = yaml.safe_load(archive.extractfile('manifest.yml').read())
        images = [s['image'] for s in manifest['services'].values()]
        assert images and all(ref.startswith('registry.lazycat.cloud/') for ref in images)

    checksum = hashlib.sha256(output.read_bytes()).hexdigest()
    (output.parent / (output.name + '.sha256')).write_text(f'{checksum}  {output.name}\n', encoding='utf-8')
    shutil.copy2(profile / 'images.lock.json', output.parent / 'images.lock.json')
    print(f'私有安装包已生成：{output}；sha256={checksum}；未提交官方应用商店。')


if __name__ == '__main__':
    main()
