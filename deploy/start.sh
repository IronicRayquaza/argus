#!/usr/bin/env bash
set -euo pipefail

rm -rf /tmp/hydradb/store
mkdir -p /tmp/hydradb/store

AUTH_TOKEN=$(/argus/.venv/bin/python -c "import secrets; print(secrets.token_hex(16))")
printf '%s\n' "$AUTH_TOKEN" > /tmp/hydradb/auth-token
chmod 600 /tmp/hydradb/auth-token

export ARGUS_HYDRADB_AUTH="$AUTH_TOKEN"
export ARGUS_HYDRADB_URI="bolt://127.0.0.1:7687"
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-1}"
export MALLOC_ARENA_MAX="${MALLOC_ARENA_MAX:-2}"

# Cap HydraDB caches so the database and the app share 512 MB.
CLOUD_PROVIDER=local \
LOCAL_PATH=/tmp/hydradb/store \
GRAPH_NAMESPACE=default \
GRAPH_ID=default \
GRAPH_CELL_ID=cell-0 \
GRAPH_CELLS=cell-0 \
GRAPH_NODE_ID=node-0 \
GRAPH_ADVERTISED_BOLT_ADDR=127.0.0.1:7687 \
GRAPH_BOLT_NODE_ADDRESSES=node-0=127.0.0.1:7687 \
GRAPH_AUTH_TOKEN_FILE=/tmp/hydradb/auth-token \
GRAPH_ALLOW_PLAINTEXT=true \
GRAPH_SLATE_DB_CACHE_BYTES=33554432 \
GRAPH_MAX_GRAPHBLAS_BYTES=33554432 \
GRAPH_MAX_UNFLUSHED_BYTES=33554432 \
RUST_LOG=warn \
/usr/local/bin/graph-node &
HYDRA_PID=$!

cleanup() {
    kill "$HYDRA_PID" 2>/dev/null || true
}
trap cleanup EXIT

for _ in $(seq 1 30); do
    if ! kill -0 "$HYDRA_PID" 2>/dev/null; then
        echo "HydraDB graph-node exited unexpectedly" >&2
        exit 1
    fi
    if curl -sf http://127.0.0.1:9090/readyz >/dev/null 2>&1; then
        break
    fi
    sleep 1
done

if ! curl -sf http://127.0.0.1:9090/readyz >/dev/null 2>&1; then
    echo "HydraDB /readyz timed out after 30s" >&2
    exit 1
fi

# Exit when either process stops, so the platform restarts both instead of serving without a graph.
/argus/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 &
APP_PID=$!
trap 'kill "$APP_PID" 2>/dev/null || true; wait "$APP_PID" || true; cleanup' TERM INT
wait -n "$HYDRA_PID" "$APP_PID"
kill "$APP_PID" 2>/dev/null || true
exit 1
