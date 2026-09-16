#!/usr/bin/env bash
#
# Thin wrapper over compose.dev.yml.
#
# It exists so a new session can bring the backend's dependencies up without
# reading the compose file first, and so the port numbers used by the tests
# live in one place. It does not do anything compose cannot do - it is a
# convenience, not an abstraction.
#
#   ./ops/dev-services.sh up      start Postgres, Valkey and Mailpit
#   ./ops/dev-services.sh wait    block until all three answer
#   ./ops/dev-services.sh ps      show status and published ports
#   ./ops/dev-services.sh logs    follow the service logs
#   ./ops/dev-services.sh down    stop, keeping the data volumes
#   ./ops/dev-services.sh wipe    stop and DESTROY the data volumes
#
# Everything is bound to 127.0.0.1 and uses a Compose project name of its own,
# so it can never touch the legacy MySQL/nginx stack in ./compose.yml.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE_FILE="$REPO_ROOT/compose.dev.yml"

PG_PORT="${CAMPUS_DEV_PG_PORT:-55432}"
VALKEY_PORT="${CAMPUS_DEV_VALKEY_PORT:-56379}"
MAILPIT_SMTP_PORT="${CAMPUS_DEV_MAILPIT_SMTP_PORT:-51025}"
MAILPIT_HTTP_PORT="${CAMPUS_DEV_MAILPIT_HTTP_PORT:-58025}"

compose() {
    docker compose -f "$COMPOSE_FILE" "$@"
}

port_open() {
    # bash's /dev/tcp, so this needs no nc/ss dependency.
    (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null
}

cmd_up() {
    compose up -d
    echo "Services starting. Endpoints:"
    endpoints
    cmd_wait
}

endpoints() {
    cat <<EOF
  Postgres       127.0.0.1:${PG_PORT}          (DATABASE_URL)
  Valkey         127.0.0.1:${VALKEY_PORT}       (REDIS_URL / REDIS_CACHE_URL)
  Mailpit SMTP   127.0.0.1:${MAILPIT_SMTP_PORT}       (EMAIL_PORT)
  Mailpit UI     http://127.0.0.1:${MAILPIT_HTTP_PORT}
EOF
}

cmd_wait() {
    local deadline=$((SECONDS + 60))
    while ((SECONDS < deadline)); do
        if port_open "$PG_PORT" && port_open "$VALKEY_PORT" \
            && port_open "$MAILPIT_SMTP_PORT" && port_open "$MAILPIT_HTTP_PORT"; then
            echo "All services are accepting connections."
            return 0
        fi
        sleep 1
    done
    echo "Timed out waiting for the services; run '$0 logs'." >&2
    return 1
}

cmd_wipe() {
    read -r -p "This deletes the dev database, cache and captured mail. Type 'yes': " reply
    if [[ "$reply" != "yes" ]]; then
        echo "Cancelled."
        return 1
    fi
    compose down -v
}

case "${1:-}" in
    up)   cmd_up ;;
    wait) cmd_wait ;;
    ps)   compose ps ;;
    logs) compose logs -f --tail=100 ;;
    down) compose down ;;
    wipe) cmd_wipe ;;
    *)
        sed -n '2,20p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
        exit 1
        ;;
esac
