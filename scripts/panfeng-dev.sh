#!/usr/bin/env bash
set -euo pipefail

script_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
project_root="$(dirname -- "$script_dir")"
api_port="${PANFENG_API_PORT:-8765}"
web_port="${PANFENG_WEB_PORT:-5173}"

usage() {
  printf 'Usage: %s [--api-port PORT] [--web-port PORT]\n' "$0" >&2
}

valid_port() {
  [[ "$1" =~ ^[0-9]+$ ]] && ((10#$1 >= 1 && 10#$1 <= 65535))
}

while (($# > 0)); do
  case "$1" in
    --api-port)
      (($# >= 2)) || { usage; exit 2; }
      api_port="$2"
      shift 2
      ;;
    --web-port)
      (($# >= 2)) || { usage; exit 2; }
      web_port="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      usage
      exit 2
      ;;
  esac
done

if ! valid_port "$api_port" || ! valid_port "$web_port"; then
  printf 'Ports must be integers between 1 and 65535.\n' >&2
  exit 2
fi

port_is_listening() {
  command -v lsof >/dev/null 2>&1 || return 1
  lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1
}

if port_is_listening "$api_port"; then
  printf 'API port %s is already in use. Stop the existing process or use --api-port.\n' "$api_port" >&2
  exit 1
fi
if port_is_listening "$web_port"; then
  printf 'Web port %s is already in use. Stop the existing process or use --web-port.\n' "$web_port" >&2
  exit 1
fi

backend_pid=""
frontend_pid=""

cleanup() {
  status=$?
  trap - EXIT INT TERM

  if [[ -n "$frontend_pid" ]] && kill -0 "$frontend_pid" 2>/dev/null; then
    kill "$frontend_pid" 2>/dev/null || true
  fi
  if [[ -n "$backend_pid" ]] && kill -0 "$backend_pid" 2>/dev/null; then
    kill "$backend_pid" 2>/dev/null || true
  fi
  [[ -z "$frontend_pid" ]] || wait "$frontend_pid" 2>/dev/null || true
  [[ -z "$backend_pid" ]] || wait "$backend_pid" 2>/dev/null || true
  exit "$status"
}

trap cleanup EXIT
trap 'exit 130' INT TERM

cd "$project_root"
scripts/panfeng-dashboard.sh --host 127.0.0.1 --port "$api_port" &
backend_pid=$!

attempt=0
until curl --max-time 1 -fsS "http://127.0.0.1:${api_port}/api/v1/health" >/dev/null 2>&1; do
  if ! kill -0 "$backend_pid" 2>/dev/null; then
    wait "$backend_pid"
    exit 1
  fi
  ((attempt += 1))
  if ((attempt >= 60)); then
    printf 'FastAPI did not become ready on 127.0.0.1:%s.\n' "$api_port" >&2
    exit 1
  fi
  sleep 0.5
done

(
  cd "$project_root/web"
  pnpm exec rspack dev --config rspack.config.ts --host 127.0.0.1 --port "$web_port"
) &
frontend_pid=$!

while kill -0 "$backend_pid" 2>/dev/null && kill -0 "$frontend_pid" 2>/dev/null; do
  sleep 1
done

if ! kill -0 "$backend_pid" 2>/dev/null; then
  wait "$backend_pid" || exit $?
fi
wait "$frontend_pid"
