#!/usr/bin/env bash
# new-vault.sh: create an empty folder for a new vault, and say what to do next.
#
#   bash bin/new-vault.sh [folder]        (default: ~/Vault)
#
# It creates the folder and nothing in it: the /wiki skill scaffolds the vault
# itself, after asking what the vault is for. It never runs `git init`; /wiki
# asks about git. Runs on macOS, Linux and Git Bash on Windows; in PowerShell,
# use bin/new-vault.ps1.

set -u

target="${1:-$HOME/Vault}"

if [ -e "$target" ] && [ ! -d "$target" ]; then
  echo "new-vault: $target exists and is not a folder." >&2
  exit 1
fi

if [ -d "$target" ] && [ -n "$(ls -A "$target" 2>/dev/null)" ]; then
  echo "$target already exists and is not empty; nothing was changed."
  if [ -d "$target/wiki" ] || [ -d "$target/.obsidian" ]; then
    echo "It looks like a vault already. Open it in Obsidian with 'Open folder as vault'."
  fi
elif [ -d "$target" ]; then
  echo "Using the empty folder $target"
else
  mkdir -p "$target" || { echo "new-vault: could not create $target" >&2; exit 1; }
  echo "Created $target"
fi

abs="$(cd "$target" && pwd)"

# A .git folder inside a cloud-synced folder: the sync tool and git both
# rewrite files under .git, and the repository tends to break.
case "$abs" in
  *OneDrive*|*Dropbox*|*"Google Drive"*|*GoogleDrive*|*iCloud*|*"Mobile Documents"*|*CloudStorage*|*pCloud*|*Nextcloud*)
    echo
    echo "Note: this folder is inside a cloud-synced folder."
    echo "  That works without git: the sync service keeps the history."
    echo "  Do not put a .git folder here; sync and git together tend to corrupt it."
    echo "  When /wiki asks about git, say no. For git history, keep the vault outside the synced folder."
    [ -d "$abs/.git" ] && echo "  Warning: $abs/.git already exists."
    ;;
esac

cat <<EOF

Next:
  1. Obsidian: choose "Open folder as vault" and pick
       $abs
     Not "Create new vault": that creates another folder inside the one you
     pick, and Obsidian and Claude would then work in two different folders.
  2. In a terminal:
       cd "$abs"
       claude
     and type /wiki. It asks what the vault is for and scaffolds it (PARA by default).
EOF
