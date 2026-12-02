"""Build distributable single-file CE and Pro init scripts and LazyCat baseline from src/."""
import json
from pathlib import Path
import stat
import sys

ROOT = Path(__file__).resolve().parent
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
from baseline import export_lazycat_baseline  # noqa: E402

COMMON_ENV_KEYS = [
    'DEPLOYMENT_KIND',
    'COMPOSE_PROJECT_NAME',
    'CONTAINER_PREFIX',
    'SEAFILE_SERVER_HOSTNAME',
    'SEAFILE_SERVER_PROTOCOL',
    'EXTERNAL_REVERSE_PROXY',
    'CADDY_HOST_PORT',
    'CADDY_CONTAINER_PORT',
    'CADDY_BIND_ADDRESS',
    'CADDY_SITE',
    'CADDY_TRUSTED_PROXIES',
    'TIME_ZONE',
    'INIT_SEAFILE_ADMIN_EMAIL',
    'INIT_SEAFILE_ADMIN_PASSWORD',
    'INIT_SEAFILE_MYSQL_ROOT_PASSWORD',
    'SEAFILE_MYSQL_DB_PASSWORD',
    'REDIS_PASSWORD',
    'JWT_PRIVATE_KEY',
    'ONLYOFFICE_JWT_SECRET',
    'IMAGE_PREFIX',
    'DOCKER_COMMAND',
    'DOCKER_COMPOSE_COMMAND',
    'SEAFILE_IMAGE',
    'SEAFILE_DB_IMAGE',
    'SEAFILE_REDIS_IMAGE',
    'SEAFILE_CADDY_IMAGE',
    'SEADOC_IMAGE',
    'ONLYOFFICE_IMAGE',
    'MD_IMAGE',
    'NOTIFICATION_SERVER_IMAGE',
    'THUMBNAIL_SERVER_IMAGE',
    'MD_FILE_COUNT_LIMIT',
    'THUMBNAIL_IMAGE_ORIGINAL_SIZE_LIMIT',
]

PRO_EXTRA_ENV_KEYS = [
    'SEASEARCH_IMAGE',
    'INIT_SS_ADMIN_USER',
    'INIT_SS_ADMIN_PASSWORD',
    'SEASEARCH_TOKEN',
]

COMMON_IMAGE_KEYS = [
    'SEAFILE_IMAGE',
    'SEAFILE_DB_IMAGE',
    'SEAFILE_REDIS_IMAGE',
    'SEAFILE_CADDY_IMAGE',
    'SEADOC_IMAGE',
    'ONLYOFFICE_IMAGE',
    'MD_IMAGE',
    'NOTIFICATION_SERVER_IMAGE',
    'THUMBNAIL_SERVER_IMAGE',
]

PRO_EXTRA_IMAGE_KEYS = ['SEASEARCH_IMAGE']

EDITIONS = {
    'ce': {
        'OUTPUT': 'init-seafile13ce.sh',
        'EDITION_UPPER': 'CE',
        'EDITION_FULL': 'Community Edition',
        'SCRIPT_NAME': 'init-seafile13ce.sh',
        'DEFAULT_DEPLOY_DIR': './deployments/seafile13-ce',
        'DEFAULT_CONTAINER_PREFIX': 'seafile13ce',
        'DEFAULT_SEAFILE_IMAGE': 'seafileltd/seafile-mc:13.0-latest',
        'SEAFILE_IMAGE_COMMENT': '社区版主服务（实测稳定版可锁定 13.0.28）',
        'DEPLOYMENT_KIND': 'seafile13-ce-v1',
        'EXTRA_CONFIG_BLOCK': '',
        'EXTRA_IMAGE_CONFIG_BLOCK': '',
        'PRO_INIT_BLOCK': '',
        'ENV_KEYS': ' '.join(COMMON_ENV_KEYS),
        'IMAGE_KEYS': ' '.join(COMMON_IMAGE_KEYS),
        'EDITION_ENV_VALIDATION': (
            "  [[ \"$DEPLOYMENT_KIND\" == seafile13-ce-v1 ]] || fail '不是本脚本的 CE 部署；禁止覆盖 Pro/未知数据'\n"
            "  [[ \"$SEAFILE_IMAGE\" != *seafile-pro* ]] || fail '社区版不接受 Pro 主镜像'"
        ),
        'COMPOSE_SEASEARCH_SERVICE': '',
        'COMPOSE_SEAFILE_EXTRA_ENV': '',
        'CONFIGURE_EXTRA_BLOCK': '',
        'CONFIGURE_MANAGED_TAG': 'SEAFILE13_CE',
        'CONFIGURE_DONE_MSG': 'CE 配置完成：SeaDoc / Wiki / Office / Metadata / 缩略图 / WebDAV。',
        'DEPLOY_PHASE1_SERVICES': 'db redis seafile',
        'VERIFY_EXTRA_PAYLOAD_INIT': "    payload = ('seafile CE deployment verification ' + name).encode()",
        'VERIFY_EXTRA_CHECK_BLOCK': '',
        'README_TITLE': 'Seafile 13 CE 部署（不含全文搜索）',
        'README_MIX_WARNING': '不要将 Pro 数据直接降级到 CE。',
    },
    'pro': {
        'OUTPUT': 'init-seafile13pro.sh',
        'EDITION_UPPER': 'Pro',
        'EDITION_FULL': 'Professional Edition',
        'SCRIPT_NAME': 'init-seafile13pro.sh',
        'DEFAULT_DEPLOY_DIR': './deployments/seafile13-pro',
        'DEFAULT_CONTAINER_PREFIX': 'seafile13pro',
        'DEFAULT_SEAFILE_IMAGE': 'seafileltd/seafile-pro-mc:13.0-latest',
        'SEAFILE_IMAGE_COMMENT': '专业版主服务（实测稳定版可锁定 13.0.28）',
        'DEPLOYMENT_KIND': 'seafile13-pro-v1',
        'EXTRA_CONFIG_BLOCK': (
            '# SeaSearch 目标架构：留空自动检测（GENERATE_ONLY=1 用本机架构，否则用 Docker 服务端架构）；跨架构生成可填 amd64 或 arm64。\n'
            'SEASEARCH_ARCH="${SEASEARCH_ARCH:-}"\n'
        ),
        'EXTRA_IMAGE_CONFIG_BLOCK': (
            'SEASEARCH_IMAGE="${SEASEARCH_IMAGE:-}" # 留空自动选架构；ARM 使用 nomkl 镜像\n'
        ),
        'PRO_INIT_BLOCK': (
            'INIT_SS_ADMIN_USER=seasearch-admin\n'
            'INIT_SS_ADMIN_PASSWORD="$(openssl rand -hex 24)"\n'
            'SEASEARCH_TOKEN="$(printf \'%s\' "$INIT_SS_ADMIN_USER:$INIT_SS_ADMIN_PASSWORD" | base64 | tr -d \'\\r\\n\')"\n'
            'if [[ -z "$SEASEARCH_IMAGE" ]]; then\n'
            '  arch="$SEASEARCH_ARCH"\n'
            '  if [[ -z "$arch" ]]; then\n'
            '    if [[ "$GENERATE_ONLY" == 1 ]]; then\n'
            '      arch="$(uname -m)"\n'
            '    else\n'
            '      command -v "$DOCKER_COMMAND" >/dev/null || fail "找不到 Docker 命令: $DOCKER_COMMAND"\n'
            '      arch="$("$DOCKER_COMMAND" info --format \'{{.Architecture}}\' 2>/dev/null)" || fail \'无法连接 Docker daemon 以检测服务端架构；请启动 Docker，或显式设置 SEASEARCH_ARCH / SEASEARCH_IMAGE\'\n'
            '    fi\n'
            '  fi\n'
            '  case "$arch" in\n'
            '    arm64|aarch64) SEASEARCH_IMAGE=seafileltd/seasearch-nomkl:1.0-latest ;;\n'
            '    amd64|x86_64) SEASEARCH_IMAGE=seafileltd/seasearch:1.0-latest ;;\n'
            '    *) fail "不支持的 SeaSearch 架构: $arch（可设置 SEASEARCH_ARCH=amd64/arm64 或显式指定 SEASEARCH_IMAGE）" ;;\n'
            '  esac\n'
            'fi\n'
        ),
        'ENV_KEYS': ' '.join(COMMON_ENV_KEYS + PRO_EXTRA_ENV_KEYS),
        'IMAGE_KEYS': ' '.join(COMMON_IMAGE_KEYS + PRO_EXTRA_IMAGE_KEYS),
        'EDITION_ENV_VALIDATION': (
            "  [[ \"$DEPLOYMENT_KIND\" == seafile13-pro-v1 ]] || fail '不是本脚本的 Pro 部署；禁止覆盖 CE/未知数据'\n"
            "  [[ \"$SEAFILE_IMAGE\" == *seafile-pro-mc* ]] || fail 'Pro 部署必须使用 seafile-pro-mc 镜像'\n"
            "  [[ \"$(printf '%s' \"$INIT_SS_ADMIN_USER:$INIT_SS_ADMIN_PASSWORD\" | base64 | tr -d '\\r\\n')\" == \"$SEASEARCH_TOKEN\" ]] || fail 'SeaSearch token 与账户密码不一致'"
        ),
        'COMPOSE_SEASEARCH_SERVICE': (
            '\n'
            '  seasearch:\n'
            '    image: ${SEASEARCH_IMAGE}\n'
            '    container_name: ${CONTAINER_PREFIX}-seasearch\n'
            '    restart: unless-stopped\n'
            '    logging: *default-logging\n'
            '    volumes:\n'
            '      - ./data/seasearch:/opt/seasearch/data\n'
            '    environment:\n'
            '      SS_FIRST_ADMIN_USER: ${INIT_SS_ADMIN_USER}\n'
            '      SS_FIRST_ADMIN_PASSWORD: ${INIT_SS_ADMIN_PASSWORD}\n'
            '      SS_MAX_OBJ_CACHE_SIZE: 2GB\n'
            '      SS_STORAGE_TYPE: disk\n'
            '      SS_LOG_TO_STDOUT: "true"\n'
            '      SS_LOG_LEVEL: info\n'
            '    networks:\n'
            '      - seafile-net\n'
        ),
        'COMPOSE_SEAFILE_EXTRA_ENV': '      SEASEARCH_TOKEN: ${SEASEARCH_TOKEN}\n',
        'CONFIGURE_EXTRA_BLOCK': (
            "path = conf / 'seafevents.conf'\n"
            'cfg = configparser.ConfigParser(interpolation=None, strict=False)\n'
            'cfg.read_string(path.read_text())\n'
            'for section, values in {\n'
            "    'INDEX FILES': {'enabled': 'false'},\n"
            "    'SEASEARCH': {'enabled': 'true', 'seasearch_url': 'http://seasearch:4080',\n"
            "                  'seasearch_token': os.environ['SEASEARCH_TOKEN'], 'interval': '1m',\n"
            "                  'index_office_pdf': 'true'},\n"
            '}.items():\n'
            '    if not cfg.has_section(section):\n'
            '        cfg.add_section(section)\n'
            '    for key, value in values.items():\n'
            '        cfg.set(section, key, value)\n'
            'buf = io.StringIO()\n'
            'cfg.write(buf)\n'
            '# Check strict parsing before replacing a potentially damaged old file.\n'
            'configparser.ConfigParser(interpolation=None).read_string(buf.getvalue())\n'
            'save(path, buf.getvalue())\n'
        ),
        'CONFIGURE_MANAGED_TAG': 'SEAFILE13_PRO',
        'CONFIGURE_DONE_MSG': 'Pro 配置完成：SeaDoc / Wiki / Office / Metadata / SeaSearch / 缩略图 / WebDAV。',
        'DEPLOY_PHASE1_SERVICES': 'db redis seasearch seafile',
        'VERIFY_EXTRA_PAYLOAD_INIT': (
            "    search_marker = 'seafilecontent' + uuid.uuid4().hex\n"
            "    payload = ('seafile Pro deployment verification ' + search_marker).encode()"
        ),
        'VERIFY_EXTRA_CHECK_BLOCK': (
            '\n'
            '    # The marker exists only in file contents, never in filename/library name.\n'
            '    def search_content():\n'
            "        result = request('GET', '/api2/search/', params={'q': search_marker, 'search_repo': repo, 'search_filename_only': 'false'}).json()\n"
            "        if 'check.txt' not in json.dumps(result):\n"
            "            raise CheckError('SeaSearch 尚未索引测试文件正文')\n"
            "    wait('SeaSearch 实际正文索引结果', search_content)\n"
        ),
        'README_TITLE': 'Seafile 13 Pro 部署（含 SeaSearch 全文搜索、缩略图、WebDAV）',
        'README_MIX_WARNING': '不要将 CE 数据直接混用到本目录。',
    },
}


def render(template_text: str, mapping: dict[str, str]) -> str:
    result = template_text
    for key, val in mapping.items():
        result = result.replace('@@' + key + '@@', val)
    if '@@' in result:
        # Check for unexpanded placeholders
        import re
        leftovers = re.findall(r'@@[A-Z0-9_]+@@', result)
        if leftovers:
            raise RuntimeError(f'Unexpanded placeholders: {leftovers}')
    return result


def build_edition(name: str) -> str:
    cfg = dict(EDITIONS[name])
    parts = {
        'COMMON_SH_BODY': (SRC / 'common.sh.tmpl').read_text(encoding='utf-8').rstrip('\n'),
        'DOCKER_COMPOSE_BODY': (SRC / 'docker-compose.yml.tmpl').read_text(encoding='utf-8').rstrip('\n'),
        'CONFIGURE_PY_BODY': (SRC / 'configure.py.tmpl').read_text(encoding='utf-8').rstrip('\n'),
        'DEPLOY_SH_BODY': (SRC / 'deploy.sh.tmpl').read_text(encoding='utf-8').rstrip('\n'),
        'VERIFY_SH_BODY': (SRC / 'verify.sh.tmpl').read_text(encoding='utf-8').rstrip('\n'),
        'VERIFY_PY_BODY': (SRC / 'verify.py.tmpl').read_text(encoding='utf-8').rstrip('\n'),
    }
    # First expand nested templates with edition config
    expanded_parts = {k: render(v, cfg) for k, v in parts.items()}
    full_mapping = {**cfg, **expanded_parts}
    main_tmpl = (SRC / 'init.sh.tmpl').read_text(encoding='utf-8')
    return render(main_tmpl, full_mapping)


def main(argv: list[str]) -> int:
    check_mode = '--check' in argv
    drifted = []
    for edition, cfg in EDITIONS.items():
        out_path = ROOT / cfg['OUTPUT']
        rendered = build_edition(edition)
        if check_mode:
            if not out_path.exists() or out_path.read_text(encoding='utf-8') != rendered:
                drifted.append(cfg['OUTPUT'])
        else:
            out_path.write_text(rendered, encoding='utf-8')
            out_path.chmod(out_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            print(f'Built {cfg["OUTPUT"]}')
    lazycat_baseline_path = SRC / 'lazycat' / 'content' / 'baseline.json'
    lazycat_baseline_text = json.dumps(export_lazycat_baseline(), ensure_ascii=False, indent=2) + '\n'
    if check_mode:
        if not lazycat_baseline_path.exists() or lazycat_baseline_path.read_text(encoding='utf-8') != lazycat_baseline_text:
            drifted.append('src/lazycat/content/baseline.json')
    else:
        lazycat_baseline_path.parent.mkdir(parents=True, exist_ok=True)
        lazycat_baseline_path.write_text(lazycat_baseline_text, encoding='utf-8')
        print('Built src/lazycat/content/baseline.json')
    if check_mode:
        if drifted:
            print(f'ERROR: Generated scripts are out of sync with src/: {", ".join(drifted)}', file=sys.stderr)
            print('Run `python3 build.py` to regenerate.', file=sys.stderr)
            return 1
        print('OK: Generated scripts match src/ templates.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
