#!/usr/bin/env bash
set -euo pipefail
script_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
project_root="$(dirname -- "$script_dir")"
cd "$project_root"
exec conda run -n panfeng python tools/heartbeat.py "$@"
