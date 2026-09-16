#!/usr/bin/env bash
#
# The isolated E2E environment, in one place.
#
# A real-browser test run needs a backend of its own: its own database, its own
# cache, its own mailbox, its own port. Sharing the development stack works
# right up until the run needs to clean up after itself, and then it does not
# work at all - a run that deletes rows from a shared database is a run that can
# delete someone else's. So this script owns a second, disposable stack
# (ops/compose.e2e.yml, project `campus-market-e2e`) and is the *only* component
# that knows how to reach it. Everything else - the harness, a person at a
# terminal - goes through a command here rather than assembling DSNs by hand.
#
# Nothing in here touches the development stack: different Compose project,
# different volumes, different ports (55433/56380/51026/58026 and 8001, the
# dev stack's neighbours). Both can be up at once.
#
#   ./ops/e2e-backend.sh up         start Postgres, Valkey and Mailpit
#   ./ops/e2e-backend.sh wait       block until all three answer
#   ./ops/e2e-backend.sh migrate    apply migrations to the E2E database
#   ./ops/e2e-backend.sh collectstatic   collect the admin's assets (in start)
#   ./ops/e2e-backend.sh start      up + migrate + daphne on 127.0.0.1:8001
#   ./ops/e2e-backend.sh stop       stop that daphne (the stack stays up)
#   ./ops/e2e-backend.sh restart    stop + start (daphne has no auto-reload)
#   ./ops/e2e-backend.sh serve      run daphne in the foreground instead
#   ./ops/e2e-backend.sh status     ports, containers, backend health, run state
#   ./ops/e2e-backend.sh reset      destroy the E2E data and start clean
#
# Test helpers - these need E2E_RUN_ID, and only run against this environment:
#
#   ./ops/e2e-backend.sh admin      create this run's operator (see below)
#   ./ops/e2e-backend.sh cleanup    delete this run's accounts and their data
#
# Environment for `admin` (never passed as arguments - arguments are visible in
# `ps`, and two of these are credentials):
#
#   E2E_RUN_ID                 e.g. 20260913T101500-8f3a
#   E2E_ADMIN_PASSWORD         the password the harness will type
#   E2E_ADMIN_TOTP_SECRET      base32; the harness generates the codes from it
#   E2E_ADMIN_EMAIL            optional; defaults to the run-prefixed ops address
#
# The run prefix is `e2e-<run id>-` with each `-` of the run id written as `_`
# (`20260913t101500-8f3a` -> `e2e-20260913t101500_8f3a-`). Keeping the hyphens
# would make run `a`'s prefix `e2e-a-` a prefix of run `a-b`'s accounts, and a
# cleanup for `a` would then delete `a-b`'s data as well. See
# `users/management/commands/e2e_cleanup.py:encode_run_id`.
#
# The isolated browser run is also documented in ops/README.md.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API_DIR="$REPO_ROOT/api"
COMPOSE_FILE="$REPO_ROOT/ops/compose.e2e.yml"

PG_PORT="${CAMPUS_E2E_PG_PORT:-55433}"
VALKEY_PORT="${CAMPUS_E2E_VALKEY_PORT:-56380}"
MAILPIT_SMTP_PORT="${CAMPUS_E2E_MAILPIT_SMTP_PORT:-51026}"
MAILPIT_HTTP_PORT="${CAMPUS_E2E_MAILPIT_HTTP_PORT:-58026}"
BACKEND_PORT="${CAMPUS_E2E_BACKEND_PORT:-8001}"
FRONTEND_BASE_URL="${E2E_FRONTEND_BASE_URL:-http://127.0.0.1:5273}"

PG_USER="${CAMPUS_E2E_PG_USER:-campus_e2e}"
PG_PASSWORD="${CAMPUS_E2E_PG_PASSWORD:-campus_e2e_pw}"
PG_DB="${CAMPUS_E2E_PG_DB:-campus_market_e2e}"

STATE_DIR="${CAMPUS_E2E_STATE_DIR:-/tmp/campus-market-e2e}"
PID_FILE="$STATE_DIR/daphne.pid"
LOG_FILE="$STATE_DIR/daphne.log"
# The realtime outbox chain needs a worker (on_commit wake -> broker -> dispatch)
# and a beat (periodic sweep). Both live on this stack's Valkey, never the dev one.
WORKER_PID_FILE="$STATE_DIR/worker.pid"
WORKER_LOG_FILE="$STATE_DIR/worker.log"
BEAT_PID_FILE="$STATE_DIR/beat.pid"
BEAT_LOG_FILE="$STATE_DIR/beat.log"
UPLOAD_ROOT="${E2E_UPLOAD_ROOT:-$STATE_DIR/uploads}"
STATIC_ROOT="${E2E_STATIC_ROOT:-$STATE_DIR/staticfiles}"

compose() {
    docker compose -f "$COMPOSE_FILE" "$@"
}

port_open() {
    # bash's /dev/tcp, so this needs no nc/ss dependency - the same approach
    # ops/dev-services.sh uses.
    (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null
}

# Every Django invocation goes through this, so no command can accidentally
# fall back to config.settings.local and its development database.
with_e2e_env() {
    DJANGO_SETTINGS_MODULE=config.settings.e2e \
    E2E_DATABASE_URL="postgres://${PG_USER}:${PG_PASSWORD}@127.0.0.1:${PG_PORT}/${PG_DB}" \
    E2E_REDIS_URL="redis://127.0.0.1:${VALKEY_PORT}/0" \
    E2E_REDIS_CACHE_URL="redis://127.0.0.1:${VALKEY_PORT}/1" \
    E2E_EMAIL_HOST=127.0.0.1 \
    E2E_EMAIL_PORT="$MAILPIT_SMTP_PORT" \
    E2E_UPLOAD_ROOT="$UPLOAD_ROOT" \
    E2E_STATIC_ROOT="$STATIC_ROOT" \
    E2E_FRONTEND_BASE_URL="$FRONTEND_BASE_URL" \
    E2E_ALLOWED_HOSTS="127.0.0.1,localhost" \
    "$@"
}

manage() {
    (cd "$API_DIR" && with_e2e_env uv run python manage.py "$@")
}

endpoints() {
    cat <<EOF
  Backend        http://127.0.0.1:${BACKEND_PORT}
  Postgres       127.0.0.1:${PG_PORT}          (E2E_DATABASE_URL)
  Valkey         127.0.0.1:${VALKEY_PORT}       (E2E_REDIS_URL / E2E_REDIS_CACHE_URL)
  Mailpit SMTP   127.0.0.1:${MAILPIT_SMTP_PORT}       (E2E_EMAIL_PORT)
  Mailpit API    http://127.0.0.1:${MAILPIT_HTTP_PORT}/api/v1
  Mailpit UI     http://127.0.0.1:${MAILPIT_HTTP_PORT}
EOF
}

cmd_up() {
    compose up -d
    echo "E2E services starting. Endpoints:"
    endpoints
    cmd_wait
}

cmd_wait() {
    local deadline=$((SECONDS + 90))
    while ((SECONDS < deadline)); do
        if port_open "$PG_PORT" && port_open "$VALKEY_PORT" \
            && port_open "$MAILPIT_SMTP_PORT" && port_open "$MAILPIT_HTTP_PORT"; then
            echo "All E2E services are accepting connections."
            return 0
        fi
        sleep 1
    done
    echo "Timed out waiting for the E2E services; run '$0 logs'." >&2
    return 1
}

cmd_migrate() {
    # This is also the real readiness proof for Postgres: a port that accepts
    # connections is not the same as a database that can serve a query.
    manage migrate --noinput
}

cmd_collectstatic() {
    # The admin chain walks real pages, so the admin has to be styled. Django
    # serves STATIC_ROOT without DEBUG here, and that directory starts empty.
    manage collectstatic --noinput --verbosity 0
    echo "Static files collected into $STATIC_ROOT."
}

backend_running() {
    [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null
}

wait_for_health() {
    local deadline=$((SECONDS + 60))
    while ((SECONDS < deadline)); do
        if curl -fsS -o /dev/null "http://127.0.0.1:${BACKEND_PORT}/health/ready/"; then
            echo "Backend healthy on http://127.0.0.1:${BACKEND_PORT}."
            return 0
        fi
        sleep 1
    done
    echo "Backend did not become ready; see $LOG_FILE." >&2
    return 1
}

cmd_serve() {
    # Foreground. `serve` is for watching a run by hand; `start` is what a
    # harness wants.
    (cd "$API_DIR" && with_e2e_env uv run daphne \
        -b 127.0.0.1 -p "$BACKEND_PORT" config.asgi:application)
}

worker_running() {
    [[ -f "$WORKER_PID_FILE" ]] && kill -0 "$(cat "$WORKER_PID_FILE")" 2>/dev/null
}

beat_running() {
    [[ -f "$BEAT_PID_FILE" ]] && kill -0 "$(cat "$BEAT_PID_FILE")" 2>/dev/null
}

cmd_worker() {
    # Foreground worker, for hand inspection.
    (cd "$API_DIR" && with_e2e_env uv run celery -A config.celery_app worker --loglevel=WARNING)
}

cmd_beat() {
    # Foreground beat, for hand inspection.
    (cd "$API_DIR" && with_e2e_env uv run celery -A config.celery_app beat --loglevel=WARNING)
}

cmd_worker_start() {
    if worker_running; then
        echo "Worker already running (pid $(cat "$WORKER_PID_FILE"))."
        return 0
    fi
    mkdir -p "$STATE_DIR"
    (
        cd "$API_DIR"
        with_e2e_env exec nohup .venv/bin/celery -A config.celery_app worker \
            --loglevel=WARNING \
            >>"$WORKER_LOG_FILE" 2>&1 &
        echo $! >"$WORKER_PID_FILE"
    )
    echo "Worker starting (pid $(cat "$WORKER_PID_FILE"), log $WORKER_LOG_FILE)."
}

cmd_worker_stop() {
    if ! worker_running; then
        rm -f "$WORKER_PID_FILE"
        return 0
    fi
    local pid
    pid="$(cat "$WORKER_PID_FILE")"
    kill "$pid" 2>/dev/null || true
    # Celery is a prefork worker: the master drains its pool on SIGTERM, so give
    # it a moment before escalating, the same way the daphne stop does.
    for _ in $(seq 1 20); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 0.5
    done
    if kill -0 "$pid" 2>/dev/null; then
        echo "Worker did not stop on SIGTERM; killing."
        kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$WORKER_PID_FILE"
    echo "Worker stopped."
}

cmd_beat_start() {
    if beat_running; then
        echo "Beat already running (pid $(cat "$BEAT_PID_FILE"))."
        return 0
    fi
    mkdir -p "$STATE_DIR"
    (
        cd "$API_DIR"
        with_e2e_env exec nohup .venv/bin/celery -A config.celery_app beat \
            --loglevel=WARNING \
            >>"$BEAT_LOG_FILE" 2>&1 &
        echo $! >"$BEAT_PID_FILE"
    )
    echo "Beat starting (pid $(cat "$BEAT_PID_FILE"), log $BEAT_LOG_FILE)."
}

cmd_beat_stop() {
    if ! beat_running; then
        rm -f "$BEAT_PID_FILE"
        return 0
    fi
    local pid
    pid="$(cat "$BEAT_PID_FILE")"
    kill "$pid" 2>/dev/null || true
    for _ in $(seq 1 20); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 0.5
    done
    if kill -0 "$pid" 2>/dev/null; then
        echo "Beat did not stop on SIGTERM; killing."
        kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$BEAT_PID_FILE"
    echo "Beat stopped."
}

cmd_start() {
    if backend_running; then
        echo "Backend already running (pid $(cat "$PID_FILE"))."
        return 0
    fi
    cmd_up
    cmd_migrate
    cmd_collectstatic

    mkdir -p "$STATE_DIR" "$UPLOAD_ROOT"
    # Started from the virtualenv's own entry point rather than through `uv
    # run`, and deliberately: `uv run` would add a parent process, so the pid
    # in the pidfile would be uv's and `stop` would leave the server alive.
    # One process, one pid, one kill.
    (
        cd "$API_DIR"
        # ``exec`` so that the pid recorded below is daphne's own and not a
        # wrapper's: `stop` kills exactly what it started. ``nohup`` execs too,
        # so it costs no extra process and keeps the run alive if the terminal
        # that started it goes away.
        with_e2e_env exec nohup .venv/bin/daphne \
            -b 127.0.0.1 -p "$BACKEND_PORT" config.asgi:application \
            >>"$LOG_FILE" 2>&1 &
        echo $! >"$PID_FILE"
    )
    echo "Backend starting (pid $(cat "$PID_FILE"), log $LOG_FILE)."
    wait_for_health
    cmd_worker_start
    cmd_beat_start
}

cmd_stop() {
    cmd_worker_stop
    cmd_beat_stop
    if ! backend_running; then
        echo "Backend is not running."
        rm -f "$PID_FILE"
        return 0
    fi
    local pid
    pid="$(cat "$PID_FILE")"
    kill "$pid"
    # daphne shuts down its connections before exiting, so give it a moment
    # rather than escalating straight to SIGKILL.
    for _ in $(seq 1 20); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 0.5
    done
    if kill -0 "$pid" 2>/dev/null; then
        echo "Backend did not stop on SIGTERM; killing."
        kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$PID_FILE"
    echo "Backend stopped."
}

cmd_restart() {
    cmd_stop
    cmd_start
}

cmd_status() {
    echo "== containers =="
    compose ps
    echo
    echo "== ports =="
    local port
    for port in "$PG_PORT" "$VALKEY_PORT" "$MAILPIT_SMTP_PORT" "$MAILPIT_HTTP_PORT"; do
        if port_open "$port"; then
            echo "  127.0.0.1:${port}  open"
        else
            echo "  127.0.0.1:${port}  closed"
        fi
    done
    echo
    echo "== backend =="
    if backend_running; then
        echo "  daphne pid $(cat "$PID_FILE")"
        if curl -fsS "http://127.0.0.1:${BACKEND_PORT}/health/ready/"; then
            echo
        else
            echo "  health check failed"
        fi
    else
        echo "  not running"
    fi
    echo
    echo "== worker / beat =="
    if worker_running; then
        echo "  worker pid $(cat "$WORKER_PID_FILE")"
    else
        echo "  worker not running"
    fi
    if beat_running; then
        echo "  beat pid $(cat "$BEAT_PID_FILE")"
    else
        echo "  beat not running"
    fi
    echo
    echo "== last run state =="
    (cd "$API_DIR" && with_e2e_env uv run python manage.py shell -c "
from campus_market_api.users.models import User
from campus_market_api.listings.models import Listing
run = User.objects.filter(email__istartswith='e2e-')
print(f'  e2e accounts: {run.count()}')
print(f'  listings by them: {Listing.objects.filter(seller__in=run).count()}')
") || echo "  (could not query; is the stack up and migrated?)"
}

cmd_admin() {
    manage e2e_create_admin "$@"
}

cmd_cleanup() {
    manage e2e_cleanup "$@"
}

cmd_reset() {
    # `reset` is destructive by design and does not prompt: its whole purpose is
    # to be called at the start of a run. It cannot reach the development data -
    # a different Compose project means a different set of volumes.
    if backend_running; then
        cmd_stop
    fi
    compose down -v
    rm -rf "$STATE_DIR"
    cmd_start
}

cmd_env() {
    # For a caller that wants to run something against this stack directly
    # (pytest, a script). Print the same environment `manage` uses, so that the
    # values cannot drift apart - but with the password masked, because this
    # output ends up in terminals, logs and reports, and "it is only the E2E
    # password" is not a reason to start printing passwords. It is the value in
    # ops/compose.e2e.yml.
    echo "export DJANGO_SETTINGS_MODULE=config.settings.e2e"
    echo "export E2E_DATABASE_URL=postgres://${PG_USER}:<password from ops/compose.e2e.yml>@127.0.0.1:${PG_PORT}/${PG_DB}"
    echo "export E2E_REDIS_URL=redis://127.0.0.1:${VALKEY_PORT}/0"
    echo "export E2E_REDIS_CACHE_URL=redis://127.0.0.1:${VALKEY_PORT}/1"
    echo "export E2E_EMAIL_HOST=127.0.0.1"
    echo "export E2E_EMAIL_PORT=${MAILPIT_SMTP_PORT}"
    echo "export E2E_UPLOAD_ROOT=${UPLOAD_ROOT}"
    echo "export E2E_FRONTEND_BASE_URL=${FRONTEND_BASE_URL}"
}

cmd_down() {
    # The `if` form, not `backend_running && cmd_stop`: under `set -e` a failing
    # `&&` list would end the script before the compose call below ever ran.
    if backend_running; then
        cmd_stop
    fi
    compose down
}

cmd_wipe() {
    read -r -p "This deletes the E2E database, cache, mail and uploads. Type 'yes': " reply
    if [[ "$reply" != "yes" ]]; then
        echo "Cancelled."
        return 1
    fi
    if backend_running; then
        cmd_stop
    fi
    compose down -v
    rm -rf "$STATE_DIR"
    echo "E2E data destroyed."
}

case "${1:-}" in
    up)      cmd_up ;;
    wait)    cmd_wait ;;
    migrate) cmd_migrate ;;
    collectstatic) cmd_collectstatic ;;
    serve)   cmd_serve ;;
    start)   cmd_start ;;
    stop)    cmd_stop ;;
    restart) cmd_restart ;;
    status)  cmd_status ;;
    worker)  cmd_worker ;;
    beat)    cmd_beat ;;
    worker-start) cmd_worker_start ;;
    worker-stop)  cmd_worker_stop ;;
    beat-start)   cmd_beat_start ;;
    beat-stop)    cmd_beat_stop ;;
    reset)   cmd_reset ;;
    admin)   shift; cmd_admin "$@" ;;
    cleanup) shift; cmd_cleanup "$@" ;;
    env)     cmd_env ;;
    logs)    compose logs -f --tail=100 ;;
    backend-log) tail -f "$LOG_FILE" ;;
    ps)      compose ps ;;
    down)    cmd_down ;;
    wipe)    cmd_wipe ;;
    *)
        # Everything between the shebang and `set -euo pipefail` is the usage
        # banner, so this prints the header as written rather than a copy of it.
        sed -n '3,/^set -euo pipefail$/p' "${BASH_SOURCE[0]}" \
            | sed '$d' | sed 's/^# \{0,1\}//'
        exit 1
        ;;
esac
