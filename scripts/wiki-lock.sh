#!/usr/bin/env bash
# wiki-lock.sh: per-file advisory locking for safe multi-writer vault mutation.
#
# Closes the latent multi-writer corruption bug in v1.6 where two parallel
# sub-agents writing to the same wiki page could silently trample each other.
# The README and skills/wiki-ingest/SKILL.md §259-264 documented "single-writer
# only" as a convention; this script makes it an enforceable guard.
#
# Design (age-based, not flock-style):
#   flock(2) advisory locks release when the holding process exits. That
#   doesn't fit our model where `acquire` and `release` are SEPARATE bash
#   invocations from the same skill (each Bash tool call is its own short-
#   lived process: neither's PID survives long enough to mean anything).
#   So we use atomic lockfile creation with `set -o noclobber` plus
#   epoch-timestamp AGE-based staleness detection. Race-safe because the
#   noclobber write itself is atomic on POSIX filesystems.
#
#   The PID written into the lockfile is informational only (helpful for
#   `list` and debugging). The acquire decision considers AGE only:
#     - If lockfile age < STALE_AFTER_SEC → refuse (return 75 EX_TEMPFAIL)
#     - If lockfile age >= STALE_AFTER_SEC → reap and acquire
#   Default STALE_AFTER_SEC=60. Long enough for any single skill operation
#   (page writes are milliseconds; a multi-write ingest pass is seconds);
#   short enough that a crashed holder unblocks quickly.
#
# Semantics:
#   acquire <vault-rel-path>
#     - Computes lock_file = .vault-meta/locks/<sha1(path)>.lock
#     - Atomically creates the lockfile with this process's PID + epoch
#     - Returns 0 if acquired, 75 (EX_TEMPFAIL) if held and age < threshold
#     - Auto-reaps locks older than STALE_AFTER_SEC
#   release <vault-rel-path>
#     - Removes the lockfile unconditionally (rm -f). Idempotent.
#     - Cross-process release IS allowed by design: acquire and release
#       are typically separate bash invocations from the same skill, and
#       PID-matching would never succeed. Skill authors are trusted not to
#       release locks they don't own; that's no weaker than `rm` on the
#       lockfile directly.
#   list
#     - Prints currently-held lock records (one per line: pid age path).
#   clear-stale [--max-age N]
#     - Removes lockfiles whose PID is dead OR whose age > N seconds.
#       Default N = 3600 (1h). Returns count removed via stdout.
#       (The N=3600 default is intentionally generous because clear-stale
#       is admin-grade cleanup, distinct from the per-acquire age threshold.)
#   peek <vault-rel-path>
#     - Prints holder info or "unheld"; exit 0; never mutates.
#
# Globals:
#   STALE_AFTER_SEC: default 60. Override via --stale-after-sec N on any cmd.
#
# Age-threshold naming (v1.7.2; closes audit L6):
#   - STALE_AFTER_SEC (default 60) is the PER-ACQUIRE threshold. A new
#     acquire that finds an existing lock will reap-and-take if the lock is
#     older than this; refuse otherwise. Tuned for "single skill operation
#     completes within 60s."
#   - `clear-stale --max-age N` (default 3600) is the ADMIN reaper threshold,
#     meant to be run periodically by an operator or hook to sweep abandoned
#     locks. Tuned for "anything older than an hour is definitely abandoned."
#   These are two distinct concerns; both are time-since-acquire but operate
#   at different scopes. Do not unify the defaults.
#
# Usage:
#   bash scripts/wiki-lock.sh acquire wiki/concepts/Foo.md
#   bash scripts/wiki-lock.sh release wiki/concepts/Foo.md
#   bash scripts/wiki-lock.sh list
#   bash scripts/wiki-lock.sh clear-stale --max-age 1800
#   bash scripts/wiki-lock.sh peek wiki/concepts/Foo.md
#
# Exit codes:
#   0 : success
#   2 : usage error
#   75: acquire failed (lock held by alive process)
#   3 : vault-meta/locks dir creation failed
#   4 : invalid vault-relative path (escape attempt)
#
# Portability (meta-lock):
#   The short-lived meta-lock that serialises commands takes flock(2) on fd 9.
#   Where the flock(1) binary exists (util-linux, i.e. Linux) it is used as
#   before. macOS ships no flock binary, so there the same lock is taken with
#   python3's fcntl.flock instead. Both lock the open file description the
#   subshell already holds on fd 9, so the lock outlives the helper process and
#   drops when the subshell exits, crash included: neither path leaves a stale
#   meta-lock to reap.
#   Windows (Git Bash / MSYS) has neither: no flock binary, no fcntl module,
#   and a native python3 does not even inherit bash's fd 9. There the helper
#   falls back to the same design as the per-path locks: an atomically created
#   lockfile (O_CREAT|O_EXCL on ${META_LOCK}.held) removed by the subshell's
#   EXIT trap, and reaped by any waiter once it is older than META_STALE_SEC
#   (30s; every command finishes in well under a second). Only that fallback
#   and the per-path lockfiles use age-based staleness. Process start-up is
#   slow there, so with that fallback a waiter gives up after META_WAIT_SEC=30
#   instead of 5.
#   `release` takes no meta-lock on any platform: it is one `rm -f`, and taking
#   the meta-lock let a crowd of retrying acquirers starve the one release they
#   were all waiting for. Path validation also runs before the meta-lock, so
#   the lock is held only for the few file operations that need it.
#   Liveness for clear-stale: `kill -0` only sees MSYS processes under Git
#   Bash, so there acquire records the Windows pid (/proc/$$/winpid) and
#   clear-stale asks Windows (OpenProcess via python3 ctypes) whether it lives.

set -euo pipefail

# Python: `python3` is absent on many Windows installs, or is the Microsoft Store stub that
# prints nothing useful; `python` or `py` works there. Each candidate must actually run.
PY=""
for cand in python3 python py; do
  if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys' >/dev/null 2>&1; then PY="$cand"; break; fi
done

VAULT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
META_DIR="${VAULT_ROOT}/.vault-meta"
LOCK_DIR="${META_DIR}/locks"
META_LOCK="${META_DIR}/.wiki-lock.meta"
STALE_AFTER_SEC=60
META_STALE_SEC=30
META_WAIT_SEC=5
# The pid written into a lockfile. Under Git Bash, the Windows pid, so that
# is_alive can ask Windows about it (MSYS pids mean nothing to OpenProcess).
MYPID=$$
case "${OSTYPE:-}" in
  msys*|cygwin*)
    # Only the lockfile fallback is slow (a python start-up per poll); a real
    # flock keeps the 5s.
    command -v flock >/dev/null 2>&1 || META_WAIT_SEC=30
    [ -r "/proc/$$/winpid" ] && read -r MYPID < "/proc/$$/winpid"
    ;;
esac

# ── helpers ──────────────────────────────────────────────────────────────────
die() { echo "ERR: $1" >&2; exit "${2:-2}"; }
log() { echo "$*" >&2; }

# Which vault: WIKI_LOCK_VAULT if set; else the current directory when it holds
# a wiki/ folder (the script then runs from the plugin, the vault is the cwd);
# else the folder above this script (the script was copied into the vault).
if [ -z "${WIKI_LOCK_VAULT:-}" ] && [ -d "$PWD/wiki" ]; then
  WIKI_LOCK_VAULT="$PWD"
fi
if [ -n "${WIKI_LOCK_VAULT:-}" ]; then
  VAULT_ROOT="$WIKI_LOCK_VAULT"
  META_DIR="${VAULT_ROOT}/.vault-meta"
  LOCK_DIR="${META_DIR}/locks"
  META_LOCK="${META_DIR}/.wiki-lock.meta"
fi

sha1_of() {
  if command -v sha1sum >/dev/null 2>&1; then
    printf '%s' "$1" | sha1sum | awk '{print $1}'
  else
    # macOS fallback
    printf '%s' "$1" | shasum -a 1 | awk '{print $1}'
  fi
}

ensure_dirs() {
  mkdir -p "$LOCK_DIR" 2>/dev/null || die "cannot create $LOCK_DIR" 3
}

validate_path() {
  # Reject empty, absolute, escape, or newline-bearing paths to prevent
  # lock-namespace pollution. v1.7.2 / closes audit M4: newlines would break
  # the meta-lock line format (key=value lines separated by literal \n).
  # v1.9.1 / closes audit M3 (symlink escape): when a vault-relative path
  # resolves through a symlink to outside VAULT_ROOT, treat as path traversal.
  local p="$1"
  [ -z "$p" ] && die "path cannot be empty" 4
  case "$p" in
    /*) die "path must be vault-relative, not absolute: $p" 4 ;;
    *..*) die "path may not contain '..': $p" 4 ;;
    *$'\n'*) die "path may not contain newlines (lockfile format would break)" 4 ;;
    *$'\r'*) die "path may not contain carriage returns" 4 ;;
  esac
  # Symlink canonicalization (only when the path or one of its parents exists).
  # Non-existent paths can pass; the lock acquire itself creates leaves under
  # LOCK_DIR, not the path itself. We resolve via python3 (portable across
  # GNU coreutils + macOS BSD where realpath flag semantics differ).
  if [ -n "$PY" ]; then
    local resolved root
    resolved=$(VAULT_ROOT_BASH="$VAULT_ROOT" P_BASH="$p" "$PY" -c '
import os, sys
root = os.path.realpath(os.environ["VAULT_ROOT_BASH"])
candidate = os.environ["P_BASH"]
target = os.path.realpath(os.path.join(root, candidate))
common = os.path.commonpath([root, target]) if target else ""
sys.stdout.write("INSIDE" if common == root else "OUTSIDE")
' 2>/dev/null)
    [ "$resolved" = "OUTSIDE" ] && die "path resolves outside vault via symlink: $p" 4
  fi
  return 0
}

now_epoch() { date +%s; }

is_alive() {
  case "${OSTYPE:-}" in
    msys*|cygwin*) ;;
    *) kill -0 "$1" 2>/dev/null; return ;;  # 0 if the process exists
  esac
  # Git Bash: lockfiles hold Windows pids, which kill -0 cannot see. Ask Windows.
  [ -n "$PY" ] || return 1
  "$PY" -c '
import ctypes, sys
k = ctypes.windll.kernel32
h = k.OpenProcess(0x1000, False, int(sys.argv[1]))  # PROCESS_QUERY_LIMITED_INFORMATION
if not h:
    sys.exit(0 if k.GetLastError() == 5 else 1)  # access denied: it exists
code = ctypes.c_ulong()
ok = k.GetExitCodeProcess(h, ctypes.byref(code))
k.CloseHandle(h)
sys.exit(0 if ok and code.value == 259 else 1)  # 259: STILL_ACTIVE
' "$1" 2>/dev/null
}

# Exclusive flock(2) on fd 9, waiting at most $1 seconds. Exit 0 on success,
# non-zero on timeout. See "Portability" in the header for why two paths.
lock_fd9() {
  if command -v flock >/dev/null 2>&1; then
    flock -x -w "$1" 9
  elif [ -n "$PY" ]; then
    "$PY" -c '
import os, sys, time
deadline = time.monotonic() + float(sys.argv[1])
try:
    import fcntl
except ImportError:
    fcntl = None

if fcntl is not None:
    # POSIX: lock the open file description bash holds on fd 9.
    while True:
        try:
            fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)
            sys.exit(0)
        except BlockingIOError:
            pass
        if time.monotonic() >= deadline:
            sys.exit(1)
        time.sleep(0.05)

# Windows: no fcntl, and fd 9 is not inherited by a native python. Take an
# atomically created lockfile instead, released by the caller and reaped by
# age (see "Portability" in the header).
held, stale, holder = sys.argv[2], float(sys.argv[3]), sys.argv[4]
while True:
    try:
        fd = os.open(held, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, ("%s %d\n" % (holder, int(time.time()))).encode("ascii"))
        os.close(fd)
        sys.exit(0)
    except FileExistsError:
        try:
            if time.time() - os.stat(held).st_mtime > stale:
                # Rename before removing so two reapers cannot both "win"
                # and one of them delete a lock the other just acquired.
                reaped = "%s.reap.%d" % (held, os.getpid())
                os.replace(held, reaped)
                os.remove(reaped)
                continue
        except OSError:
            pass
    if time.monotonic() >= deadline:
        sys.exit(1)
    time.sleep(0.05)
' "$1" "${META_LOCK}.held" "$META_STALE_SEC" "$$"
  else
    die "meta-lock needs flock or python3; neither is on PATH" 1
  fi
}

# Atomic meta-lock wrapper. Funcs that mutate LOCK_DIR call under this lock so
# acquire and clear-stale do not race each other (release is a lone rm -f).
with_meta_lock() {
  ensure_dirs
  # Lock fd 9 under bash's redirect; meta lock is short-lived per command.
  # The EXIT trap only matters for the lockfile fallback (Windows): on POSIX
  # the flock drops with fd 9 and the .held file never exists.
  (
    meta_held=""
    trap '[ -n "$meta_held" ] && rm -f "${META_LOCK}.held"' EXIT
    lock_fd9 "$META_WAIT_SEC" || die "could not acquire meta-lock within ${META_WAIT_SEC}s" 1
    meta_held=1
    "$@"
  ) 9>"$META_LOCK"
}

read_lockfile() {
  # Echoes: <pid> <epoch> <path>  (or empty if file missing/unreadable)
  local lf="$1"
  [ -f "$lf" ] || return 0
  head -1 "$lf" 2>/dev/null || true
}

# ── commands ─────────────────────────────────────────────────────────────────
_cmd_acquire() {
  local path="$1"
  ensure_dirs
  local lf="${LOCK_DIR}/$(sha1_of "$path").lock"
  local now
  now=$(now_epoch)

  # Try the cheap path first: noclobber-atomic create
  if (set -o noclobber; printf '%s %s %s\n' "$MYPID" "$now" "$path" > "$lf") 2>/dev/null; then
    return 0
  fi

  # Lockfile already exists: examine age, not PID
  local existing
  existing=$(read_lockfile "$lf")
  if [ -z "$existing" ]; then
    # Empty/unreadable; treat as stale, clean and retry once
    rm -f "$lf"
    if (set -o noclobber; printf '%s %s %s\n' "$MYPID" "$now" "$path" > "$lf") 2>/dev/null; then
      return 0
    fi
    return 75
  fi

  local eepoch
  eepoch=$(printf '%s' "$existing" | awk '{print $2}')
  # Numeric sanity (corrupt lockfile → treat as stale)
  case "$eepoch" in
    ''|*[!0-9]*) rm -f "$lf"
                 (set -o noclobber; printf '%s %s %s\n' "$MYPID" "$now" "$path" > "$lf") 2>/dev/null && return 0
                 return 75 ;;
  esac
  local age=$((now - eepoch))

  if [ "$age" -gt "$STALE_AFTER_SEC" ]; then
    # Age exceeds threshold → reap and re-acquire (regardless of holder PID)
    rm -f "$lf"
    if (set -o noclobber; printf '%s %s %s\n' "$MYPID" "$now" "$path" > "$lf") 2>/dev/null; then
      return 0
    fi
    return 75
  fi

  # Held and not yet stale by age: refuse
  return 75
}

_cmd_release() {
  local path="$1"
  ensure_dirs
  local lf="${LOCK_DIR}/$(sha1_of "$path").lock"
  # Unconditional remove: cross-process release is allowed by design
  # (acquire and release are typically separate bash invocations from the
  # same skill; PID-matching would never succeed). See header comment.
  rm -f "$lf"
  return 0
}

_cmd_list() {
  ensure_dirs
  local count=0
  for lf in "$LOCK_DIR"/*.lock; do
    [ -f "$lf" ] || continue
    local rec
    rec=$(read_lockfile "$lf")
    [ -n "$rec" ] || continue
    local pid epoch path now age
    pid=$(printf '%s' "$rec" | awk '{print $1}')
    epoch=$(printf '%s' "$rec" | awk '{print $2}')
    path=$(printf '%s' "$rec" | cut -d' ' -f3-)
    now=$(now_epoch)
    age=$((now - epoch))
    printf 'pid=%s age=%ss path=%s\n' "$pid" "$age" "$path"
    count=$((count + 1))
  done
  return 0
}

_cmd_clear_stale() {
  local max_age="$1"
  ensure_dirs
  local removed=0
  local now
  now=$(now_epoch)
  for lf in "$LOCK_DIR"/*.lock; do
    [ -f "$lf" ] || continue
    local rec
    rec=$(read_lockfile "$lf")
    if [ -z "$rec" ]; then
      rm -f "$lf"; removed=$((removed + 1)); continue
    fi
    local pid epoch age
    pid=$(printf '%s' "$rec" | awk '{print $1}')
    epoch=$(printf '%s' "$rec" | awk '{print $2}')
    age=$((now - epoch))
    if ! is_alive "$pid" || [ "$age" -gt "$max_age" ]; then
      rm -f "$lf"; removed=$((removed + 1))
    fi
  done
  echo "$removed"
  return 0
}

_cmd_peek() {
  local path="$1"
  ensure_dirs
  local lf="${LOCK_DIR}/$(sha1_of "$path").lock"
  if [ ! -f "$lf" ]; then
    echo "unheld"
    return 0
  fi
  local rec
  rec=$(read_lockfile "$lf")
  echo "$rec"
  return 0
}

# ── arg parsing (flags accepted in any position) ─────────────────────────────
if [ $# -lt 1 ]; then
  sed -n '2,46p' "$0" | sed 's/^# \{0,1\}//'
  exit 2
fi

CMD=""
ARGS=()
MAX_AGE_OVERRIDE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --stale-after-sec) STALE_AFTER_SEC="$2"; shift 2 ;;
    --max-age)         MAX_AGE_OVERRIDE="$2"; shift 2 ;;
    -h|--help)         sed -n '2,46p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    --) shift; while [ $# -gt 0 ]; do ARGS+=("$1"); shift; done ;;
    -*) die "unknown flag: $1" ;;
    *)
      if [ -z "$CMD" ]; then
        CMD="$1"
      else
        ARGS+=("$1")
      fi
      shift
      ;;
  esac
done

[ -n "$CMD" ] || die "no command given"

case "$CMD" in
  acquire)
    [ ${#ARGS[@]} -ge 1 ] || die "acquire needs a path"
    validate_path "${ARGS[0]}"
    with_meta_lock _cmd_acquire "${ARGS[0]}"
    ;;
  release)
    [ ${#ARGS[@]} -ge 1 ] || die "release needs a path"
    validate_path "${ARGS[0]}"
    _cmd_release "${ARGS[0]}"  # one rm -f; no meta-lock (see "Portability")
    ;;
  list)
    with_meta_lock _cmd_list
    ;;
  clear-stale)
    MAX="${MAX_AGE_OVERRIDE:-${ARGS[0]:-3600}}"
    with_meta_lock _cmd_clear_stale "$MAX"
    ;;
  peek)
    [ ${#ARGS[@]} -ge 1 ] || die "peek needs a path"
    validate_path "${ARGS[0]}"
    with_meta_lock _cmd_peek "${ARGS[0]}"
    ;;
  *)
    die "unknown command: $CMD (try acquire|release|list|clear-stale|peek)"
    ;;
esac
