#!/usr/bin/env python3
"""Compare copied LazyCat images with locked source digests."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


def docker_cmd():
    ctx = os.environ.get('SEAFILE_DOCKER_CONTEXT')
    return ['docker', '--context', ctx] if ctx else ['docker']


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--profile', type=Path, required=True)
    parser.add_argument('--inspect-json', type=Path, help='微服端按服务名导出的镜像 inspect JSON')
    args = parser.parse_args()
    native = json.loads(args.inspect_json.read_text(encoding='utf-8')) if args.inspect_json else None
    lock_path = args.profile.resolve() / 'images.lock.json'
    lock = json.loads(lock_path.read_text(encoding='utf-8'))
    dc = docker_cmd()

    def fingerprint(data):
        selected = {key: data[key] for key in ('Architecture', 'Os', 'Config', 'RootFS')}
        assert selected['Architecture'] == 'amd64' and selected['Os'] == 'linux'
        assert selected['RootFS'].get('Layers'), '必须检查 amd64 镜像内容，不能比较空的多架构索引'
        config = dict(selected['Config'])
        labels = dict(config.get('Labels') or {})
        for key in ('cloud.lazycat.image.maintainer', 'cloud.lazycat.image.origin_hash', 'cloud.lazycat.image.origin_image'):
            labels.pop(key, None)
        config['Labels'] = labels
        selected['Config'] = {k: v for k, v in config.items() if v not in (None, '', False, [], {})}
        return hashlib.sha256(json.dumps(selected, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

    for name, item in lock['services'].items():
        reference = item.get('lazycat_image', '')
        if not reference or not reference.startswith('registry.lazycat.cloud/'):
            raise ValueError(f'{name}: 未转存到懒猫仓库')
        verified = item.get('mirror_verification') or {}
        if verified.get('source_digest') == item['source_digest'] and verified.get('image') == reference:
            print(f'{name}: 已验证，跳过', flush=True)
            continue
        if subprocess.run(dc + ['image', 'inspect', item['source_digest']],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
            subprocess.run(dc + ['pull', '--platform', 'linux/amd64', item['source_digest']], check=True)
        original_data = json.loads(subprocess.check_output(
            dc + ['image', 'inspect', item['source_digest']]))[0]
        if native is None:
            subprocess.run(dc + ['pull', '--platform', 'linux/amd64', reference], check=True)
            mirrored = json.loads(subprocess.check_output(
                dc + ['image', 'inspect', reference]))[0]
        else:
            mirrored = native[name]
        assert reference in mirrored.get('RepoTags', []), f'{name}: 镜像检查记录与目标引用不匹配'
        assert mirrored['Config']['Labels']['cloud.lazycat.image.origin_image'] == item['source_digest'], f'{name}: 源摘要标签不匹配'
        original = fingerprint(original_data)
        assert original == fingerprint(mirrored), f'{name}: 内容或启动配置与固定源镜像不同'
        item['mirror_verification'] = {
            'source_digest': item['source_digest'],
            'image': reference,
            'rootfs_and_config_sha256': original,
            'architecture': 'amd64',
        }
        temporary = lock_path.with_suffix('.json.tmp')
        temporary.write_text(json.dumps(lock, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        temporary.replace(lock_path)
        print(f'{name}: 文件层与启动配置一致', flush=True)
    print('全部运行镜像已验证。')


if __name__ == '__main__':
    main()
