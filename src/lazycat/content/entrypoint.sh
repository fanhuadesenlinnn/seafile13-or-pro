#!/bin/sh
set -eu
role="${1:?missing service role}"
content=/lzcapp/pkg/content
if [ "$role" = init ]; then
    exec python3 "$content/bootstrap.py" init
fi
case "$role" in
  gateway) exec caddy run --config /lzcapp/var/config/Caddyfile --adapter caddyfile ;;
  db|redis|seasearch|seafile|seafile-md-server|notification-server|seadoc|thumbnail-server|onlyoffice) ;;
  *) echo '未知服务，拒绝启动' >&2; exit 1 ;;
esac
set -a
. "/lzcapp/var/config/$role.env"
set +a
# LCMD supplies /etc/timezone and /etc/localtime as read-only host mounts.
# Use process TZ rather than letting upstream init scripts overwrite them.
case "$role" in
  seafile|seadoc|thumbnail-server) export TZ="${TIME_ZONE:-Asia/Shanghai}"; unset TIME_ZONE ;;
esac
case "$role" in
  db) exec docker-entrypoint.sh mariadbd --lower-case-table-names=1 ;;
  redis) exec docker-entrypoint.sh redis-server --requirepass "$REDIS_PASSWORD" --save '' --appendonly yes ;;
  seasearch) exec /opt/scripts/entrypoint.sh ;;
  seafile)
    python3 "$content/bootstrap.py" install-hook
    exec /sbin/my_init -- /scripts/enterpoint.sh ;;
  seadoc) exec /sbin/my_init -- /scripts/enterpoint.sh ;;
  thumbnail-server) exec /sbin/my_init -- /scripts/enterpoint.sh ;;
  seafile-md-server) exec /bin/bash /opt/scripts/entrypoint.sh ;;
  notification-server) exec /opt/seafile/notification-server -c /opt/seafile -l /shared/seafile/logs/notification-server.log ;;
  onlyoffice)
    # LCMD mounts its host CA store over /etc/ssl/certs, hiding the image's snakeoil cert.
    # Store a persistent private localhost certificate alongside PostgreSQL data instead.
    tls=/var/lib/postgresql/lazycat-tls
    install -d -m 700 -o postgres -g postgres "$tls"
    if [ ! -s "$tls/server.key" ] || [ ! -s "$tls/server.crt" ]; then
      (
        umask 077
        openssl req -x509 -newkey rsa:3072 -nodes -days 3650 \
          -subj /CN=localhost -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1' \
          -keyout "$tls/server.key" -out "$tls/server.crt" >/dev/null 2>&1
      )
    fi
    chown postgres:postgres "$tls/server.key" "$tls/server.crt"
    chmod 600 "$tls/server.key" "$tls/server.crt"
    pg_conf=/etc/postgresql/14/main/postgresql.conf
    if [ -f "$pg_conf" ]; then
      sed -i "s|^ssl_cert_file = .*|ssl_cert_file = '$tls/server.crt'|; s|^ssl_key_file = .*|ssl_key_file = '$tls/server.key'|" "$pg_conf"
    fi
    python3 "$content/bootstrap.py" prepare-office
    if [ "${SEAFILE_LOCAL_TEST:-0}" = 1 ]; then
      # Debian's service launcher clears environment variables. Both RabbitMQ
      # and its CLI tools must load the OTP 24 emulation option from their file.
      grep -q 'lazycat-local-emulation' /etc/rabbitmq/rabbitmq-env.conf 2>/dev/null || \
        printf '\n# lazycat-local-emulation\nexport ERL_FLAGS="+JPperf true"\n' >> /etc/rabbitmq/rabbitmq-env.conf
    fi
    exec /app/ds/run-document-server.sh ;;
esac
