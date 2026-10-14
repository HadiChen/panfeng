#!/usr/bin/env bash
#
# panfeng scheduled-task runner.
#
# Wraps the operational pipeline so a scheduler (launchd on macOS) only has to
# trigger this one script at fixed times; the script picks the right mode from
# the current clock:
#
#   before 09:30   prefetch   pull the day's market / sector / pool facts
#   09:30-14:59    intraday   run the heartbeat decision for the live session
#   15:00+         close      close heartbeat, then the daily report
#
# An explicit mode may be passed on the command line to override the clock
# (prefetch | intraday | close | all) for manual runs or backfills.
#
# Resolves the Conda environment like panfeng-heartbeat.sh, because schedulers
# and desktop launchers often lack an initialized shell where `conda` is on PATH.
#
set -uo pipefail

script_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
project_root="$(dirname -- "$script_dir")"
cd "$project_root"

CONDA_ENV="${PANFENG_CONDA_ENV:-panfeng}"

log_dir="$project_root/data/logs"
mkdir -p "$log_dir"
log_file="$log_dir/panfeng-scheduler.log"

target_date="$(date +%F)"

# --- locate conda -----------------------------------------------------------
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
  printf 'Cannot find conda. Add conda to PATH or set CONDA_EXE.\n' >&2
  exit 127
fi

log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >>"$log_file"
}

run_tool() {
  local label="$1"
  shift
  log "=== start $label: $* (date=$target_date) ==="
  if "$conda_exe" run --no-capture-output -n "$CONDA_ENV" python "$@" --date "$target_date" >>"$log_file" 2>&1; then
    log "=== ok $label ==="
    return 0
  fi
  local rc=$?
  log "=== FAILED $label (rc=$rc) ==="
  return $rc
}

run_python() {
  local label="$1"
  shift
  log "=== start $label: $* ==="
  if "$conda_exe" run --no-capture-output -n "$CONDA_ENV" python "$@" >>"$log_file" 2>&1; then
    log "=== ok $label ==="
    return 0
  fi
  local rc=$?
  log "=== FAILED $label (rc=$rc) ==="
  return $rc
}

prefetch() {
  # Data fetch refuses non-trading days on its own; we let it log the refusal
  # rather than short-circuit here, so the schedule stays dull and predictable.
  run_tool "fetch_hithink" tools/fetch_hithink.py --root "$project_root"
}

intraday() {
  run_tool "heartbeat" tools/heartbeat.py --root "$project_root" --session intraday --format json
}

close() {
  run_tool "heartbeat_close" tools/heartbeat.py --root "$project_root" --session close --format json
  run_python "daily_report" tools/daily_report.py --root "$project_root"
}

infer_mode() {
  local hour minute
  hour="$(date +%H)"
  minute="$(date +%M)"
  local minutes=$((10#$hour * 60 + 10#$minute))
  if (( minutes < 9 * 60 + 30 )); then
    echo "prefetch"
  elif (( minutes < 15 * 60 )); then
    echo "intraday"
  else
    echo "close"
  fi
}

mode="${1:-$(infer_mode)}"

case "$mode" in
  prefetch) prefetch ;;
  intraday) intraday ;;
  close) close ;;
  all)
    prefetch
    intraday
    close
    ;;
  *)
    printf 'Unknown mode: %s (expected prefetch|intraday|close|all)\n' "$mode" >&2
    exit 2
    ;;
esac

log "scheduler mode=$mode finished"
