#!/usr/bin/env bash
set -euo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tool="${1:?tool name is required}"
shift

if [[ -x "$project_root/.venv/bin/$tool" ]]; then
  exec "$project_root/.venv/bin/$tool" "$@"
fi

conda_exe="${CONDA_EXE:-}"
if [[ -z "$conda_exe" ]] && command -v conda >/dev/null 2>&1; then
  conda_exe="$(command -v conda)"
fi
if [[ -z "$conda_exe" ]]; then
  for candidate in \
    "${HOME:-}/opt/anaconda3/condabin/conda" \
    "${HOME:-}/miniconda3/condabin/conda" \
    "/opt/anaconda3/condabin/conda" \
    "/opt/miniconda3/condabin/conda"; do
    if [[ -x "$candidate" ]]; then
      conda_exe="$candidate"
      break
    fi
  done
fi

if [[ -n "$conda_exe" ]]; then
  exec "$conda_exe" run --no-capture-output -n panfeng "$tool" "$@"
fi

printf 'Cannot find %s. Install project dependencies into .venv or configure CONDA_EXE.\n' "$tool" >&2
exit 1
