"""Single source of truth shared by CE/Pro init scripts and the LazyCat target."""

DEFAULT_IMAGES = {
    'seafile_ce': 'seafileltd/seafile-mc:13.0-latest',
    'seafile': 'seafileltd/seafile-pro-mc:13.0-latest',
    'db': 'mariadb:10.11',
    'redis': 'redis:7-alpine',
    'caddy': 'caddy:2-alpine',
    'seasearch': 'seafileltd/seasearch:1.0-latest',
    'seasearch_arm64': 'seafileltd/seasearch-nomkl:1.0-latest',
    'seadoc': 'seafileltd/sdoc-server:2.0-latest',
    'onlyoffice': 'onlyoffice/documentserver:8.1.0.1',
    'seafile-md-server': 'seafileltd/seafile-md-server:13.0-latest',
    'notification-server': 'seafileltd/notification-server:13.0-latest',
    'thumbnail-server': 'seafileltd/thumbnail-server:13.0-latest',
}

LIMITS = {
    'MD_FILE_COUNT_LIMIT': '100000',
    'THUMBNAIL_IMAGE_ORIGINAL_SIZE_LIMIT': '256',
}

SEAHUB_COMMON_SETTINGS = {
    'ENABLE_WIKI': True,
    'ENABLE_SEADOC': True,
    'ENABLE_ONLYOFFICE': True,
    'ONLYOFFICE_FILE_EXTENSION': [
        'doc', 'docx', 'ppt', 'pptx', 'xls', 'xlsx',
        'odt', 'fodt', 'odp', 'fodp', 'ods', 'fods',
        'pps', 'ppsx', 'csv',
    ],
    'ONLYOFFICE_EDIT_FILE_EXTENSION': ['docx', 'pptx', 'xlsx', 'csv'],
    'ENABLE_METADATA_MANAGEMENT': True,
    'ENABLE_VIDEO_THUMBNAIL': True,
}

SEAFDAV_SETTINGS = {
    'enabled': 'true',
    'port': '8080',
    'host': '0.0.0.0',
    'debug': 'false',
    'share_name': '/seafdav',
    'workers': '5',
    'timeout': '1200',
}

SEASEARCH_SETTINGS = {
    'enabled': 'true',
    'interval': '1m',
    'index_office_pdf': 'true',
}

MD_SERVER_ENV = {
    'MD_PORT': '8084',
    'MD_LOG_LEVEL': 'info',
    'MD_MAX_CACHE_SIZE': '1GB',
    'MD_CHECK_UPDATE_INTERVAL': '30m',
    'MD_STORAGE_TYPE': 'disk',
}

CADDY_SECURITY_HEADERS = [
    '-Server',
    '-Via',
    '-X-Powered-By',
    '-X-AspNet-Version',
    '-X-AspNetMvc-Version',
    '-X-Runtime',
    '-X-Version',
    '-X-Generator',
    'X-Content-Type-Options "nosniff"',
    'Referrer-Policy "same-origin"',
]

CADDY_BLOCKED_PATHS = [
    '/onlyofficeds/info/*',
]


def export_lazycat_baseline() -> dict:
    """Export JSON-serializable baseline consumed by the LazyCat target."""
    pro_images = {k: v for k, v in DEFAULT_IMAGES.items() if k not in ('seafile_ce', 'seasearch_arm64')}
    return {
        'schema_version': 1,
        'edition': 'pro',
        'images': pro_images,
        'limits': dict(LIMITS),
        'seahub_common_settings': dict(SEAHUB_COMMON_SETTINGS),
        'seafdav_settings': dict(SEAFDAV_SETTINGS),
        'seasearch_settings': dict(SEASEARCH_SETTINGS),
        'md_server_env': dict(MD_SERVER_ENV),
        'caddy_security_headers': list(CADDY_SECURITY_HEADERS),
        'caddy_blocked_paths': list(CADDY_BLOCKED_PATHS),
    }
