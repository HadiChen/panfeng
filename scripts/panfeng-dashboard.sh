#!/usr/bin/env bash
set -euo pipefail

script_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
project_root="$(dirname -- "$script_dir")"

conda_cmd=""
if conda_cmd="$(command -v conda 2>/dev/null)"; then
  :
else
  conda_cmd=""
fi
if [[ -z "$conda_cmd" ]]; then
  for candidate in \
    "${CONDA_EXE:-}" \
    "${HOME:-}/opt/anaconda3/bin/conda" \
    "${HOME:-}/miniconda3/bin/conda" \
    "/opt/anaconda3/bin/conda" \
    "/opt/miniconda3/bin/conda"; do
    if [[ -n "$candidate" && -x "$candidate" ]]; then
      conda_cmd="$candidate"
      break
    fi
  done
fi
if [[ -z "$conda_cmd" ]]; then
  printf 'Cannot find conda. Add conda to PATH or set CONDA_EXE to its executable path.\n' >&2
  exit 127
fi

cd "$project_root"
exec "$conda_cmd" run -n panfeng python -m tools.dashboard --root "$project_root" "$@"
