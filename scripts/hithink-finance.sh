#!/usr/bin/env bash
set -euo pipefail

# Resolve the official CLI without relying on a login shell or the system
# Node.js version. The published CLI currently requires Node >= 22.12.
node_dir="${PANFENG_HITHINK_NODE_DIR:-}"
if [[ -z "$node_dir" ]]; then
  for candidate in \
    "$HOME/.nvm/versions/node/v26.1.0/bin" \
    "$HOME/.nvm/versions/node/v22.12.0/bin" \
    "$HOME/.nvm/versions/node/v22.18.0/bin"; do
    if [[ -x "$candidate/node" ]]; then
      node_dir="$candidate"
      break
    fi
  done
fi

if [[ -n "$node_dir" && -x "$node_dir/node" ]]; then
  export PATH="$node_dir:$PATH"
  cli_entry="${PANFENG_HITHINK_CLI_ENTRY:-$HOME/.local/lib/node_modules/@hithink-tech/hithink-finance-cli/dist/cli/main.js}"
  if [[ -f "$cli_entry" ]]; then
    exec "$node_dir/node" "$cli_entry" "$@"
  fi
fi

if [[ -n "${PANFENG_HITHINK_BIN:-}" && -x "$PANFENG_HITHINK_BIN" ]]; then
  exec "$PANFENG_HITHINK_BIN" "$@"
fi

for candidate in \
  "$HOME/.local/bin/hithink-finance" \
  "$HOME/.npm-global/bin/hithink-finance" \
  "/usr/local/bin/hithink-finance" \
  "/opt/homebrew/bin/hithink-finance"; do
  if [[ -x "$candidate" ]]; then
    exec "$candidate" "$@"
  fi
done

if command -v hithink-finance >/dev/null 2>&1; then
  exec "$(command -v hithink-finance)" "$@"
fi

printf 'Cannot find the official hithink-finance CLI. Install it or set PANFENG_HITHINK_BIN/PANFENG_HITHINK_CLI_ENTRY.\n' >&2
exit 127
