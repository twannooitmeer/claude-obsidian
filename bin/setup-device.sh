#!/usr/bin/env bash
# Set up an existing vault on this device: report what differs, and register the device.
# Runs in Git Bash on Windows, macOS, Linux and a cloud shell. Needs Python 3.8 or later.
#
#   bin/setup-device.sh                       # read-only report for the vault in this folder
#   bin/setup-device.sh --root /path/to/vault
#   bin/setup-device.sh register --label "Work laptop" --path client-files="C:/Users/you/CloudDrive/Client Files"
#
# It adds no git remote, installs no Obsidian plugin and copies no secret. See
# skills/device-setup/SKILL.md. For a NEW vault use bin/new-vault.* instead.
set -u
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
script="$here/../scripts/device-setup.py"

py=""
for cand in python3 python py; do
  if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys; sys.exit(sys.version_info < (3, 8))' >/dev/null 2>&1; then
    py="$cand"; break
  fi
done
if [ -z "$py" ]; then
  echo "Python 3.8 or later was not found. Install it (https://www.python.org/downloads/), then run this again." >&2
  exit 1
fi
[ -f "$script" ] || { echo "scripts/device-setup.py not found next to bin/." >&2; exit 1; }

# The global --root/--host options go before the subcommand; pass the rest through.
exec "$py" "$script" "$@"
