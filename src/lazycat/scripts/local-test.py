#!/usr/bin/env python3
"""Operate isolated local test Compose project for LazyCat Seafile Pro."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
LAZYCAT_DIR = SCRIPT_DIR.parent


def docker_cmd():
    ctx = os.environ.get('SEAFILE_DOCKER_CONTEXT')
    return ['docker', '--context', ctx] if ctx else ['docker']


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('operation', choices=['up', 'status', 'stop', 'verify'])
    parser.add_argument('--profile', type=Path, required=True)
    parser.add_argument('--data-set', help='独立测试数据卷名称')
    args = parser.parse_args()

    profile = args.profile.resolve()
    compose = profile / '.local/compose.yml'
    base = docker_cmd() + ['compose', '-f', str(compose)]
    if args.data_set:
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,40}', args.data_set):
            parser.error('测试数据名称仅允许小写字母、数字及连字符，最多41字符')
        override = profile / '.local' / ('data-set-' + args.data_set + '.yml')
        override.parent.mkdir(exist_ok=True)
        override.write_text('volumes:\n  appvar:\n    name: lazycat-seafile-pro-test_appvar-' + args.data_set + '\n')
        base += ['-f', str(override)]

    if args.operation == 'up':
        subprocess.run([sys.executable, str(SCRIPT_DIR / 'render.py'), '--profile', str(profile), '--local'], check=True)
        subprocess.run(base + ['run', '--rm', '--no-deps', '-e', 'SEAFILE_INIT_ONCE=1', 'init'], check=True)
        subprocess.run(base + ['up', '-d', '--wait', '--wait-timeout', '900'], check=True)
    elif args.operation == 'status':
        subprocess.run(base + ['ps'], check=True)
    elif args.operation == 'stop':
        subprocess.run(base + ['stop'], check=True)
    else:
        subprocess.run(base + ['exec', '-T', 'seafile', 'python3', '-'],
                       input=(LAZYCAT_DIR / 'tests/integration.py').read_bytes(), check=True)


if __name__ == '__main__':
    main()
