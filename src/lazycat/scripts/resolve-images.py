#!/usr/bin/env python3
"""Resolve latest source digests from the shared baseline into images.lock.json."""
import argparse
import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
LAZYCAT_DIR = SCRIPT_DIR.parent
BASELINE_PATH = LAZYCAT_DIR / 'content' / 'baseline.json'


def resolve_digest(ref: str, crane_bin: str) -> str:
    digest = subprocess.check_output([crane_bin, 'digest', ref], text=True).strip()
    if not digest.startswith('sha256:') or len(digest) != 71:
        raise ValueError(f'无法解析有效 digest: {ref} -> {digest}')
    repo = ref.split(':', 1)[0]
    return f'{repo}@{digest}'


def main():
    parser = argparse.ArgumentParser(description='按公共基线刷新 images.lock.json 中的 source_digest')
    parser.add_argument('--profile', type=Path, required=True, help='私有配置目录（包含 images.lock.json）')
    parser.add_argument('--crane', default=shutil.which('crane') or 'crane', help='crane 可执行文件路径')
    parser.add_argument('--pin', action='append', default=['onlyoffice', 'db', 'redis'],
                        help='保持原 digest 不刷新的服务名（可重复指定）')
    parser.add_argument('--seafile-version', help='显式记录的 Seafile Pro 版本号，例如 13.0.31')
    parser.add_argument('--apply', action='store_true', help='写入 images.lock.json（默认仅打印计划）')
    args = parser.parse_args()

    baseline = json.loads(BASELINE_PATH.read_text(encoding='utf-8'))
    lock_path = args.profile.resolve() / 'images.lock.json'
    lock = json.loads(lock_path.read_text(encoding='utf-8'))
    pinned = set(args.pin)
    changed = []

    for name, channel_tag in baseline['images'].items():
        current = lock['services'].get(name)
        if name in pinned and current and current.get('source_digest'):
            print(f'{name}: pinned ({current["source_digest"]})')
            continue
        new_digest = resolve_digest(channel_tag, args.crane)
        old_digest = current.get('source_digest') if current else None
        if old_digest == new_digest:
            print(f'{name}: unchanged ({new_digest})')
            continue
        changed.append(name)
        print(f'{name}: {old_digest or "<new>"} -> {new_digest}')
        if args.apply:
            record = dict(current or {})
            record['source_tag_observed'] = channel_tag
            record['source_digest'] = new_digest
            record['architecture'] = 'amd64'
            if old_digest != new_digest:
                record.pop('mirror_verification', None)
            lock['services'][name] = record

    if args.apply:
        lock['observed_on'] = datetime.date.today().isoformat()
        if args.seafile_version:
            lock['seafile_pro_version'] = args.seafile_version
        tmp = lock_path.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(lock, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        tmp.replace(lock_path)
        print(f'已更新 {lock_path}（变更 {len(changed)} 项：{", ".join(changed) or "无"}）')
    else:
        print(f'计划完成（待变更 {len(changed)} 项）；加 --apply 写入。')


if __name__ == '__main__':
    main()
