#!/usr/bin/env bash
# setup-mode.sh: interactive methodology mode selector (v1.8+).
#
# Sets the vault's .vault-meta/mode.json and optionally seeds template
# folders for the chosen mode. Idempotent; safe to re-run to switch modes.
# Existing files are NOT auto-migrated; the new mode only affects future
# filing operations.
#
# Usage:
#   bash bin/setup-mode.sh                    # interactive
#   bash bin/setup-mode.sh --mode lyt          # non-interactive (CI / scripts)
#   bash bin/setup-mode.sh --mode generic --no-seed
#   bash bin/setup-mode.sh --check             # diagnostics only, no write
#
# Flags:
#   --mode MODE     Skip the interactive prompt; pick MODE directly.
#                   Valid: para (default) | generic | lyt | zettelkasten
#   --no-seed       Skip the optional folder-seeding step
#   --check         Print current mode + diagnostics; write nothing
#
# Exit codes:
#   0: success
#   2: usage error
#   3: invalid mode string

set -euo pipefail

# Python: `python3` is absent on many Windows installs, or is the Microsoft Store stub that
# prints nothing useful; `python` or `py` works there. Each candidate must actually run.
PY=""
for cand in python3 python py; do
  if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys' >/dev/null 2>&1; then PY="$cand"; break; fi
done
[ -n "$PY" ] || { echo "ERR: no Python interpreter found (tried python3, python, py)." >&2; exit 2; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WM="$(dirname "$SCRIPT_DIR")/scripts/wiki-mode.py"
# The vault is $WIKI_VAULT, else the current directory. The plugin may live
# elsewhere (installed) or inside the vault (vendored).
VAULT="${WIKI_VAULT:-$(pwd)}"

REQUESTED_MODE=""
NO_SEED=false
CHECK_ONLY=false

while [ $# -gt 0 ]; do
  case "$1" in
    --mode)     REQUESTED_MODE="${2:-}"; shift 2 ;;
    --no-seed)  NO_SEED=true; shift ;;
    --check)    CHECK_ONLY=true; shift ;;
    -h|--help)
      sed -n '2,25p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *) echo "ERR: unknown flag: $1" >&2; exit 2 ;;
  esac
done

say() { printf '%s\n' "$@"; }
warn() { printf 'WARN: %s\n' "$@" >&2; }

say "═══ wiki-mode setup (v1.8+) ═══"
say "Vault: $VAULT"
say ""

# ── Sanity check ────────────────────────────────────────────────────────────
if [ ! -f "$WM" ]; then
  warn "scripts/wiki-mode.py not found: $WM"
  exit 3
fi

# ── Diagnostics ─────────────────────────────────────────────────────────────
CURRENT=$("$PY" "$WM" --vault "$VAULT" get 2>/dev/null || echo "para")
say "Current mode: $CURRENT"

if $CHECK_ONLY; then
  say ""
  "$PY" "$WM" --vault "$VAULT" config
  exit 0
fi

# ── Mode selection ──────────────────────────────────────────────────────────
if [ -z "$REQUESTED_MODE" ]; then
  say ""
  say "Pick a methodology mode for this vault:"
  say "  1) para          (default) 1. Projects / 2. Areas / 3. Resources / 4. Archives"
  say "  2) generic       wiki/sources/, entities/, concepts/ (the v1.7 layout)"
  say "  3) lyt           Linking Your Thinking: MOCs plus atomic notes in wiki/notes/"
  say "  4) zettelkasten  timestamped IDs, flat under wiki/, dense linking"
  say ""
  printf "Pick [1-4, default 1]: "
  read -r choice || choice="1"
  case "${choice:-1}" in
    1|para)          REQUESTED_MODE="para" ;;
    2|generic)       REQUESTED_MODE="generic" ;;
    3|lyt)           REQUESTED_MODE="lyt" ;;
    4|zettelkasten)  REQUESTED_MODE="zettelkasten" ;;
    *) warn "invalid choice: $choice"; exit 3 ;;
  esac
fi

case "$REQUESTED_MODE" in
  para|generic|lyt|zettelkasten) ;;
  *) warn "invalid mode: $REQUESTED_MODE (valid: para|generic|lyt|zettelkasten)"; exit 3 ;;
esac

# ── Write the mode ──────────────────────────────────────────────────────────
"$PY" "$WM" --vault "$VAULT" set "$REQUESTED_MODE"

# ── Seed template folders (optional) ────────────────────────────────────────
if ! $NO_SEED; then
  if [ -t 0 ]; then
    say ""
    printf "Seed template folders for %s? [y/N]: " "$REQUESTED_MODE"
    read -r seed || seed="n"
  else
    seed="n"
  fi
  case "${seed:-n}" in
    [yY]|[yY][eE][sS])
      # Folder list comes from the mode's config, so a customised mode.json
      # seeds its own folders.
      "$PY" "$WM" --vault "$VAULT" folders --mode "$REQUESTED_MODE" | while IFS= read -r d; do
        [ -n "$d" ] && mkdir -p "$VAULT/$d" && say "  created $d/"
      done
      ;;
    *) say "(skipped folder seeding)" ;;
  esac
fi

say ""
say "═══ Done. Mode is: $REQUESTED_MODE ═══"
say ""
say "Other skills (wiki-ingest, save, autoresearch) will consult this mode automatically."
say "Existing files are NOT auto-migrated. New files will follow the new mode's conventions."
say ""
say "To switch modes later: re-run \`bash bin/setup-mode.sh\`."
