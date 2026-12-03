#!/usr/bin/env bash
# check.sh: are the prerequisites of obsidian-claude-wiki on this machine?
#
#   bash bin/check.sh
#
# Checks Claude Code, Git, Python 3.8 or later and Obsidian. Read-only: it
# installs, changes and creates nothing. Exit 0: ready. Exit 1: something is
# missing (each missing item says where to get it). Runs on macOS, Linux and
# Git Bash on Windows; in PowerShell, use bin/check.ps1.

missing=0

ok()   { printf 'ok       %s\n' "$1"; }
miss() { printf 'MISSING  %s\n         %s\n' "$1" "$2"; missing=1; }

# Claude Code
if command -v claude >/dev/null 2>&1; then
  ok "Claude Code: $(claude --version 2>/dev/null | head -n 1)"
elif [ -x "$HOME/.local/bin/claude" ] || [ -f "$HOME/.local/bin/claude.exe" ]; then
  ok "Claude Code: in ~/.local/bin (not on PATH; add that folder to PATH)"
else
  miss "Claude Code" "Install: https://docs.claude.com/en/docs/claude-code/setup"
fi

# Git
if command -v git >/dev/null 2>&1; then
  ok "Git: $(git --version 2>/dev/null)"
else
  miss "Git" "Install: https://git-scm.com/downloads (on Windows, Git for Windows also brings Git Bash)"
fi

# Python 3.8 or later. On Windows `python3` may be the Microsoft Store stub,
# which prints nothing useful, so each candidate is asked for its version.
py_found=""
for cand in python3 python "py -3"; do
  set -- $cand
  command -v "$1" >/dev/null 2>&1 || continue
  ver=$("$@" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>/dev/null) || continue
  case "$ver" in
    3.[89].*|3.[1-9][0-9].*) py_found="$cand $ver"; break ;;
    *) py_old="$cand $ver" ;;
  esac
done
if [ -n "$py_found" ]; then
  ok "Python: $py_found"
elif [ -n "${py_old:-}" ]; then
  miss "Python 3.8 or later (found $py_old)" "Install: https://www.python.org/downloads/"
else
  miss "Python 3.8 or later" "Install: https://www.python.org/downloads/ (on Windows, tick 'Add python.exe to PATH')"
fi

# Obsidian
obsidian=""
case "$(uname -s 2>/dev/null)" in
  Darwin)
    for p in "/Applications/Obsidian.app" "$HOME/Applications/Obsidian.app"; do
      [ -d "$p" ] && obsidian="$p" && break
    done ;;
  MINGW*|MSYS*|CYGWIN*)
    for p in "${LOCALAPPDATA:-}/Programs/Obsidian/Obsidian.exe" "${LOCALAPPDATA:-}/Obsidian/Obsidian.exe" \
             "${PROGRAMFILES:-}/Obsidian/Obsidian.exe"; do
      [ -f "$p" ] && obsidian="$p" && break
    done ;;
  *)
    if command -v obsidian >/dev/null 2>&1; then
      obsidian="$(command -v obsidian)"
    elif command -v flatpak >/dev/null 2>&1 && flatpak info md.obsidian.Obsidian >/dev/null 2>&1; then
      obsidian="flatpak md.obsidian.Obsidian"
    elif command -v snap >/dev/null 2>&1 && snap list obsidian >/dev/null 2>&1; then
      obsidian="snap obsidian"
    fi ;;
esac
if [ -n "$obsidian" ]; then
  ok "Obsidian: $obsidian"
else
  miss "Obsidian" "Install: https://obsidian.md/download (an AppImage outside PATH is not detected; ignore this line if you use one)"
fi

echo
if [ "$missing" -eq 0 ]; then
  echo "Ready. Next: bash bin/new-vault.sh <folder>, or open an existing vault folder and run claude there."
  exit 0
fi
echo "Not ready: install what is marked MISSING, then run this again."
exit 1
