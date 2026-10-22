#!/usr/bin/env bash
set -euo pipefail
script_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
project_root="$(dirname -- "$script_dir")"
cd "$project_root"

# Do not depend on the caller's interactive shell having initialized Conda.
# The heartbeat is also started by schedulers and desktop launchers where
# `conda` is commonly absent from PATH.
conda_exe="${CONDA_EXE:-}"
if [[ -z "$conda_exe" ]] && command -v conda >/dev/null 2>&1; then
  conda_exe="$(command -v conda)"
fi
if [[ -z "$conda_exe" ]]; then
  for candidate in \
    "$HOME/opt/anaconda3/condabin/conda" \
    "$HOME/miniconda3/condabin/conda" \
    "/opt/anaconda3/condabin/conda" \
    "/opt/miniconda3/condabin/conda"; do
    if [[ -x "$candidate" ]]; then
      conda_exe="$candidate"
      break
    fi
  done
fi
if [[ -z "$conda_exe" ]]; then
  printf 'Cannot find conda. Add conda to PATH or set CONDA_EXE to its executable path.\n' >&2
  exit 127
fi

exec "$conda_exe" run --no-capture-output -n panfeng python tools/heartbeat.py "$@"
