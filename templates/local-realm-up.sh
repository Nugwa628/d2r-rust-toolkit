#!/usr/bin/env bash
# local-realm-up.sh — Boot a parameterized local multi-node QUIC + PostgreSQL 16 realm [FORK].
#
# Starts rootless PG16, generates hub + node identities, registers 1-2 operator nodes,
# stages and activates Ed25519 ticket key 1, starts d2-gateway (--quic-only --link-bind)
# and 1-2 d2-server serve-realm nodes, and shuts everything down cleanly on SIGTERM/SIGINT.
#
# Usage:
#   ./local-realm-up.sh --data-dir /path/to/D2R [options]
#
# Options:
#   --data-dir DIR       Read-only retail D2R 3.4 install (.build.info + Data/) [required]
#   --mods-dir DIR       Mod packages dir (applied identically to gateway & nodes; omit for vanilla 3.4)
#   --run-dir DIR        Scratch runtime directory (default: /tmp/local-realm)
#   --nodes 1|2          Number of local d2-server game nodes (default: 1)
#   --realm NAME         Realm display name (default: LocalRealm)
#   --pg-bin DIR         PostgreSQL 16 bin directory (default: PATH / /usr/lib/postgresql/16/bin)
#   --pg-port PORT       Loopback PostgreSQL port (default: 54329)
#   --unix-pg            Run PG16 with listen_addresses='' and Unix socket --db-host (zero-TCP mode)
#   --gateway-bin PATH   Path to d2-gateway built with --features quic (default: d2-gateway)
#   --server-bin PATH    Path to d2-server built with --features quic (default: d2-server)
#   --dry-run            Print planned commands without launching processes

set -euo pipefail

DATA_DIR=""
MODS_DIR=""
RUN_DIR="/tmp/local-realm"
NODES=1
REALM_NAME="LocalRealm"
PG_BIN=""
PG_PORT=54329
UNIX_PG=0
GATEWAY_BIN="d2-gateway"
SERVER_BIN="d2-server"
DRY_RUN=0

usage() {
  sed -n '2,23p' "$0" | sed 's/^# \{0,1\}//'
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --data-dir)    DATA_DIR="$2"; shift 2 ;;
    --mods-dir)    MODS_DIR="$2"; shift 2 ;;
    --run-dir)     RUN_DIR="$2"; shift 2 ;;
    --nodes)       NODES="$2"; shift 2 ;;
    --realm)       REALM_NAME="$2"; shift 2 ;;
    --pg-bin)      PG_BIN="$2"; shift 2 ;;
    --pg-port)     PG_PORT="$2"; shift 2 ;;
    --unix-pg)     UNIX_PG=1; shift ;;
    --gateway-bin) GATEWAY_BIN="$2"; shift 2 ;;
    --server-bin)  SERVER_BIN="$2"; shift 2 ;;
    --dry-run)     DRY_RUN=1; shift ;;
    -h|--help)     usage; exit 0 ;;
    *)             echo "error: unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [ -z "$DATA_DIR" ]; then
  echo "error: --data-dir is required" >&2
  exit 2
fi

if [ "$NODES" != "1" ] && [ "$NODES" != "2" ]; then
  echo "error: --nodes must be 1 or 2 (got '$NODES')" >&2
  exit 2
fi

if [ -n "$PG_BIN" ]; then
  export PATH="$PG_BIN:$PATH"
elif ! command -v initdb >/dev/null 2>&1 && [ -d /usr/lib/postgresql/16/bin ]; then
  export PATH="/usr/lib/postgresql/16/bin:$PATH"
fi

if [ "$DRY_RUN" -eq 0 ]; then
  for bin in initdb pg_ctl createdb "$GATEWAY_BIN" "$SERVER_BIN"; do
    if ! command -v "$bin" >/dev/null 2>&1; then
      echo "error: required executable not found: $bin" >&2
      exit 2
    fi
  done
  if [ ! -d "$DATA_DIR" ]; then
    echo "error: --data-dir does not exist: $DATA_DIR" >&2
    exit 2
  fi
  if [ -n "$MODS_DIR" ] && [ ! -d "$MODS_DIR" ]; then
    echo "error: --mods-dir does not exist: $MODS_DIR" >&2
    exit 2
  fi
fi

PG_DATA="$RUN_DIR/pgdata"
PG_SOCK="$RUN_DIR/pgsock"
LOGS="$RUN_DIR/logs"
PKI="$RUN_DIR/pki"
BUNDLES="$RUN_DIR/bundles"
JOURNAL="$RUN_DIR/journal"
MIRROR="$RUN_DIR/mirror"
KEYS="$RUN_DIR/keys"

DB_NAME="d2local"
DB_HOST="127.0.0.1"
PG_LISTEN="127.0.0.1"
if [ "$UNIX_PG" -eq 1 ]; then
  DB_HOST="$PG_SOCK"
  PG_LISTEN=""
fi

PG_ARGS=(
  --postgres
  --db-host "$DB_HOST"
  --db-port "$PG_PORT"
  --db-user postgres
  --db-name "$DB_NAME"
  --link-journal-dir "$JOURNAL"
  --link-journal-mirror "$MIRROR"
)

MOD_ARGS=()
if [ -n "$MODS_DIR" ]; then
  # Always pass identical --mods-dir to gateway and nodes; omit manual --manifest-sha256
  # so d2-gateway auto-derives the canonical manifest digest.
  MOD_ARGS=(--mods-dir "$MODS_DIR")
fi

GW_PID=""
NODE_PIDS=()
PG_STARTED=0

stop_pid() {
  local pid="$1"
  local label="$2"
  if [ -z "$pid" ] || ! kill -0 "$pid" 2>/dev/null; then
    return 0
  fi
  echo "[teardown] SIGTERM $label (pid=$pid)"
  kill -TERM "$pid" 2>/dev/null || true
  local i=0
  while kill -0 "$pid" 2>/dev/null && [ "$i" -lt 40 ]; do
    sleep 0.25
    i=$((i + 1))
  done
  if kill -0 "$pid" 2>/dev/null; then
    echo "[teardown] SIGKILL $label (pid=$pid)"
    kill -KILL "$pid" 2>/dev/null || true
  fi
  wait "$pid" 2>/dev/null || true
}

cleanup() {
  local rc=$?
  trap - EXIT INT TERM
  # Strict ordered teardown: d2-server nodes -> d2-gateway -> PostgreSQL
  local idx
  for (( idx=${#NODE_PIDS[@]}-1; idx>=0; idx-- )); do
    stop_pid "${NODE_PIDS[$idx]}" "d2-server-n$((idx + 1))"
  done
  stop_pid "$GW_PID" "d2-gateway"
  if [ "$PG_STARTED" -eq 1 ] && [ -d "$PG_DATA" ]; then
    echo "[teardown] Stopping PostgreSQL 16 ($PG_DATA)"
    pg_ctl -D "$PG_DATA" -m fast -w stop >/dev/null 2>&1 || true
  fi
  exit "$rc"
}

wait_for_log() {
  local file="$1"
  local pattern="$2"
  local timeout="${3:-20}"
  local elapsed=0
  while [ "$elapsed" -lt "$((timeout * 4))" ]; do
    if [ -f "$file" ] && grep -qE "$pattern" "$file"; then
      return 0
    fi
    sleep 0.25
    elapsed=$((elapsed + 1))
  done
  echo "error: timed out waiting for '$pattern' in $file" >&2
  return 1
}

if [ "$DRY_RUN" -eq 1 ]; then
  echo "[dry-run] RUN_DIR=$RUN_DIR DATA_DIR=$DATA_DIR MODS_DIR=${MODS_DIR:-<vanilla>} NODES=$NODES"
  echo "[dry-run] initdb -D $PG_DATA -U postgres --auth=trust -E UTF8 --locale=C"
  echo "[dry-run] pg_ctl -D $PG_DATA -o \"-p $PG_PORT -c listen_addresses='$PG_LISTEN' -k $PG_SOCK\" -l $LOGS/postgres.log -w start"
  echo "[dry-run] createdb -h $DB_HOST -p $PG_PORT -U postgres $DB_NAME"
  echo "[dry-run] $SERVER_BIN node-identity --quic-identity $PKI/hub --print-fp"
  echo "[dry-run] $SERVER_BIN node-identity --quic-identity $PKI/n1 --print-fp"
  [ "$NODES" -eq 2 ] && echo "[dry-run] $SERVER_BIN node-identity --quic-identity $PKI/n2 --print-fp"
  echo "[dry-run] $GATEWAY_BIN node add ${PG_ARGS[*]} --id n1 --gsid 1 --tier operator --region reg-a --label RegionA --max-seats 64 --hub-endpoint 127.0.0.1:6114 --bundle-out $BUNDLES/n1.bundle"
  [ "$NODES" -eq 2 ] && echo "[dry-run] $GATEWAY_BIN node add ${PG_ARGS[*]} --id n2 --gsid 2 --tier operator --region reg-b --label RegionB --max-seats 64 --hub-endpoint 127.0.0.1:6114 --bundle-out $BUNDLES/n2.bundle"
  echo "[dry-run] $GATEWAY_BIN key stage ${PG_ARGS[*]} --key-id 1 --ticket-key-dir $KEYS"
  echo "[dry-run] $GATEWAY_BIN key activate ${PG_ARGS[*]} --key-id 1"
  echo "[dry-run] $GATEWAY_BIN --profile 3.4 --server-exe $SERVER_BIN --data-dir $DATA_DIR ${MOD_ARGS[*]} ${PG_ARGS[*]} --bind 127.0.0.1:6112 --realm $REALM_NAME --quic-only --quic-identity $PKI/hub --link-bind 127.0.0.1:6114 --link-public-endpoint 127.0.0.1:6114 --ticket-key-dir $KEYS --require-identity --advertise 127.0.0.1"
  echo "[dry-run] $SERVER_BIN ${MOD_ARGS[*]} serve-realm --d2r --shared-stash --data-dir $DATA_DIR --quic-only --listen 127.0.0.1:4000 --advertise 127.0.0.1 --quic-threads 1 --quic-identity $PKI/n1 --realm-proof --link-bundle $BUNDLES/n1.bundle --gsid 1 --game-id 1 --game-count unlimited --game-slots 8 --live-world --write-saves"
  exit 0
fi

trap cleanup EXIT INT TERM

mkdir -p "$PG_SOCK" "$LOGS" "$PKI" "$BUNDLES" "$JOURNAL" "$MIRROR" "$KEYS"
chmod 700 "$KEYS"

if [ ! -f "$PG_DATA/PG_VERSION" ]; then
  echo "[pg16] Initializing rootless cluster in $PG_DATA"
  initdb -D "$PG_DATA" -U postgres --auth=trust -E UTF8 --locale=C >"$LOGS/initdb.log" 2>&1
fi

echo "[pg16] Starting PostgreSQL 16 (host=$DB_HOST port=$PG_PORT)"
pg_ctl -D "$PG_DATA" \
  -o "-p $PG_PORT -c listen_addresses='$PG_LISTEN' -k $PG_SOCK" \
  -l "$LOGS/postgres.log" -w start
PG_STARTED=1

createdb -h "$DB_HOST" -p "$PG_PORT" -U postgres "$DB_NAME" 2>/dev/null || true

echo "[pki] Generating hub and node identities"
HUB_FP=$("$SERVER_BIN" node-identity --quic-identity "$PKI/hub" --print-fp | awk '{print $NF}')
N1_FP=$("$SERVER_BIN" node-identity --quic-identity "$PKI/n1" --print-fp | awk '{print $NF}')

echo "[admin] Registering operator node n1 (gsid=1, reg-a)"
"$GATEWAY_BIN" node add "${PG_ARGS[@]}" \
  --id n1 --fp "$N1_FP" --gsid 1 --tier operator \
  --region reg-a --label RegionA --max-seats 64 \
  --hub-endpoint 127.0.0.1:6114 --hub-fp "$HUB_FP" \
  --bundle-out "$BUNDLES/n1.bundle"

if [ "$NODES" -eq 2 ]; then
  N2_FP=$("$SERVER_BIN" node-identity --quic-identity "$PKI/n2" --print-fp | awk '{print $NF}')
  echo "[admin] Registering operator node n2 (gsid=2, reg-b)"
  "$GATEWAY_BIN" node add "${PG_ARGS[@]}" \
    --id n2 --fp "$N2_FP" --gsid 2 --tier operator \
    --region reg-b --label RegionB --max-seats 64 \
    --hub-endpoint 127.0.0.1:6114 --hub-fp "$HUB_FP" \
    --bundle-out "$BUNDLES/n2.bundle"
fi

echo "[admin] Staging and activating Ed25519 ticket signing key 1"
"$GATEWAY_BIN" key stage "${PG_ARGS[@]}" --key-id 1 --ticket-key-dir "$KEYS"
"$GATEWAY_BIN" key activate "${PG_ARGS[@]}" --key-id 1

echo "[gateway] Starting d2-gateway on 127.0.0.1:6112 (link 127.0.0.1:6114)"
"$GATEWAY_BIN" --profile 3.4 --server-exe "$(command -v "$SERVER_BIN")" \
  --data-dir "$DATA_DIR" "${MOD_ARGS[@]}" "${PG_ARGS[@]}" \
  --bind 127.0.0.1:6112 --realm "$REALM_NAME" \
  --quic-only --quic-identity "$PKI/hub" \
  --link-bind 127.0.0.1:6114 --link-public-endpoint 127.0.0.1:6114 \
  --ticket-key-dir "$KEYS" --require-identity --advertise 127.0.0.1 \
  >"$LOGS/gateway.log" 2>&1 &
GW_PID=$!

wait_for_log "$LOGS/gateway.log" "gateway quic listening" 20
wait_for_log "$LOGS/gateway.log" "link endpoint listening" 20

echo "[node1] Starting d2-server n1 on 127.0.0.1:4000"
"$SERVER_BIN" "${MOD_ARGS[@]}" serve-realm --d2r --shared-stash --data-dir "$DATA_DIR" \
  --quic-only --listen 127.0.0.1:4000 --advertise 127.0.0.1 --quic-threads 1 \
  --quic-identity "$PKI/n1" --realm-proof --link-bundle "$BUNDLES/n1.bundle" \
  --gsid 1 --game-id 1 --game-count unlimited --game-slots 8 --live-world --write-saves \
  >"$LOGS/node1.log" 2>&1 &
NODE_PIDS+=("$!")
wait_for_log "$LOGS/node1.log" "realm quic listening" 20

if [ "$NODES" -eq 2 ]; then
  echo "[node2] Starting d2-server n2 on 127.0.0.1:4001"
  "$SERVER_BIN" "${MOD_ARGS[@]}" serve-realm --d2r --shared-stash --data-dir "$DATA_DIR" \
    --quic-only --listen 127.0.0.1:4001 --advertise 127.0.0.1 --quic-threads 1 \
    --quic-identity "$PKI/n2" --realm-proof --link-bundle "$BUNDLES/n2.bundle" \
    --gsid 2 --game-id 100 --game-count unlimited --game-slots 8 --live-world --write-saves \
    >"$LOGS/node2.log" 2>&1 &
  NODE_PIDS+=("$!")
  wait_for_log "$LOGS/node2.log" "realm quic listening" 20
fi

echo ""
echo "[ready] Local realm '$REALM_NAME' is up (Ctrl+C or SIGTERM to stop cleanly)."
echo "  Logs:   $LOGS/{postgres,gateway,node1}.log"
echo "  Client: d2r-client --rust-gateway --d2r --shared-stash --quic-only \\"
echo "            --realm-ca-cert $PKI/hub.crt ${MOD_ARGS[*]} realm --server 127.0.0.1:6112"

wait "$GW_PID"
