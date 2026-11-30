#!/bin/bash
# Max packages — move them out of iCloud Drive.
#
# Max's Package Manager always installs to ~/Documents/Max 9/Packages, and
# ~/Documents is an iCloud Drive folder here (Desktop & Documents sync is on).
# With "Optimize Mac Storage" enabled, iCloud evicts the contents: the files
# become dataless placeholders, and Max has to re-download them before it can
# resolve a package. On this machine that was 8,664 files / 1.76 GiB, 77% of
# it evicted — a minutes-long stall on every cold launch of Max and Ableton.
#
# It was not only slow. Two packages (philip-meyer-max-tutorials and ppooll)
# never appeared in Max's own maxpackages.json at all, because Max scanned
# them while they were placeholders. Eviction was silently costing packages,
# not just time.
#
# Max also reads packages from a second, system-wide location — on macOS that
# is /Users/Shared/Max 9/Packages — which is outside iCloud and needs no
# symlink and no sudo. This script moves packages there.
#
# Usage:
#   max-packages.sh status            Show both locations and anything pending
#   max-packages.sh move              Move every package out of iCloud
#   max-packages.sh move --dry-run    Show what move would do, change nothing
#
# Why not simply point Max at the external Audio drive: that drive drops off
# the dock bus regularly, and a package that is merely slow to load is a far
# better failure than one that is absent when a Live set opens.
#
# The real root cause is the "Optimize Mac Storage" setting itself
# (`defaults read com.apple.bird optimize-storage`). Turning it off would make
# this script unnecessary, at the cost of pinning all iCloud Drive content to
# local disk. This script is the surgical alternative.
#
# Exit codes:
#   0  = nothing to do, or every package moved and verified
#   1  = setup error (missing directory, Max holding a package open)
#   2  = a package failed to copy or failed verification; nothing was deleted

set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/io.sh
source "${SCRIPT_DIR}/lib/io.sh"

# Overridable so the test suite can point both at a sandbox.
USER_PACKAGES="${MAX_USER_PACKAGES:-${HOME}/Documents/Max 9/Packages}"
SHARED_PACKAGES="${MAX_SHARED_PACKAGES:-/Users/Shared/Max 9/Packages}"
TRASH_DIR="${MAX_PACKAGES_TRASH:-${HOME}/.Trash}"

# How long to wait for iCloud to materialise a package before giving up. A
# dataless file is fetched on read, so rsync would pull it anyway — but one
# failed fetch mid-copy leaves a half-populated destination, which is harder
# to reason about than waiting here.
MATERIALISE_TIMEOUT_SECONDS="${MAX_MATERIALISE_TIMEOUT:-600}"
MATERIALISE_POLL_SECONDS=5

DRY_RUN=0

# ─── Helpers ───────────────────────────────────────────────────────────

# Count files iCloud has evicted. st_blocks == 0 with a non-zero size is the
# signature; `du` cannot see it, because a placeholder allocates nothing.
dataless_count() {
  local target="$1"

  find "$target" -type f -print0 2>/dev/null \
    | xargs -0 -n500 /usr/bin/stat -f "%Sf" 2>/dev/null \
    | grep -c dataless
}

# A content hash of the whole tree: every file's relative path and bytes, in a
# stable order. Stronger than comparing counts and sizes, which is what a
# truncated copy would still pass.
tree_checksum() {
  local target="$1"

  ( cd "$target" && find . -type f -print0 | sort -z | xargs -0 shasum -a 256 | shasum -a 256 | cut -d' ' -f1 )
}

# Max resolves externals lazily, so moving a package it has mapped leaves the
# running process pointing at files that no longer exist.
max_holds_open() {
  local target="$1"
  local max_pid

  max_pid="$(pgrep -f '/Applications/Max.app' | head -1)"
  [ -z "$max_pid" ] && return 1

  lsof -p "$max_pid" 2>/dev/null | grep -qF "$target"
}

# Ask iCloud for the real bytes, then wait for them to land.
materialise() {
  local target="$1"
  local waited=0
  local remaining

  remaining="$(dataless_count "$target")"
  [ "$remaining" -eq 0 ] && return 0

  print_step "Materialising ${remaining} evicted file(s)…"
  brctl download "$target" >/dev/null 2>&1

  while [ "$waited" -lt "$MATERIALISE_TIMEOUT_SECONDS" ]; do
    remaining="$(dataless_count "$target")"
    [ "$remaining" -eq 0 ] && return 0

    sleep "$MATERIALISE_POLL_SECONDS"
    waited=$(( waited + MATERIALISE_POLL_SECONDS ))
  done

  print_error "Still ${remaining} evicted file(s) after ${MATERIALISE_TIMEOUT_SECONDS}s"
  return 1
}

# ─── Commands ──────────────────────────────────────────────────────────

# Copy one package, prove the copy is identical, and only then retire the
# original to the Trash. Never `rm`: the copy is the only remaining version,
# and deleting from ~/Documents also deletes from iCloud and every other
# device syncing it.
move_one() {
  local source_path="$1"
  local package_name
  package_name="$(basename "$source_path")"

  if max_holds_open "$source_path"; then
    print_error "${package_name}: Max has this package open — quit Max first"
    return 1
  fi

  if [ "$DRY_RUN" -eq 1 ]; then
    print_step "would move  ${package_name}  ($(du -sh "$source_path" 2>/dev/null | cut -f1))"
    return 0
  fi

  materialise "$source_path" || return 1

  if ! rsync -a "$source_path" "${SHARED_PACKAGES}/" 2>/dev/null; then
    print_error "${package_name}: rsync failed"
    return 1
  fi

  local source_sum destination_sum
  source_sum="$(tree_checksum "$source_path")"
  destination_sum="$(tree_checksum "${SHARED_PACKAGES}/${package_name}")"

  if [ "$source_sum" != "$destination_sum" ]; then
    print_error "${package_name}: checksum mismatch — original left in place"
    return 1
  fi

  mv "$source_path" "${TRASH_DIR}/${package_name} (max-packages ${TODAY})"
  print_success "${package_name}  ${source_sum:0:12}"
}

cmd_status() {
  print_header "Max packages"

  local pending=0
  while IFS= read -r -d '' package_path; do
    pending=$(( pending + 1 ))
    print_warning "in iCloud  $(basename "$package_path")"
  done < <(find "$USER_PACKAGES" -mindepth 1 -maxdepth 1 -type d -print0 2>/dev/null)

  local shared_count
  shared_count="$(find "$SHARED_PACKAGES" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l | tr -d ' ')"

  echo ""
  print_info "iCloud  ${USER_PACKAGES}  — ${pending} package(s)"
  print_info "Shared  ${SHARED_PACKAGES}  — ${shared_count} package(s)"

  if [ "$pending" -gt 0 ]; then
    echo ""
    print_warning "Run 'max-packages.sh move' to move them out of iCloud."
  fi
}

cmd_move() {
  local moved=0
  local failed=0

  while IFS= read -r -d '' package_path; do
    if move_one "$package_path"; then
      moved=$(( moved + 1 ))
    else
      failed=$(( failed + 1 ))
    fi
  done < <(find "$USER_PACKAGES" -mindepth 1 -maxdepth 1 -type d -print0 2>/dev/null)

  echo ""
  if [ "$moved" -eq 0 ] && [ "$failed" -eq 0 ]; then
    print_success "Nothing in iCloud — all packages already moved."
    return 0
  fi

  print_info "${moved} moved, ${failed} failed"
  [ "$failed" -gt 0 ] && return 2
  print_warning "Relaunch Max: it scans packages at startup and still has the old paths cached."
  return 0
}

# ─── Args ──────────────────────────────────────────────────────────────

COMMAND=""
TODAY="$(date +%Y-%m-%d)"

while [ $# -gt 0 ]; do
  case "$1" in
    status|move)  COMMAND="$1"; shift ;;
    --dry-run)    DRY_RUN=1; shift ;;
    -h|--help)
      awk 'NR==1{next} /^#/{sub(/^# ?/,""); print; next} /^[[:space:]]*$/{next} {exit}' "$0"
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 1
      ;;
  esac
done

if [ -z "$COMMAND" ]; then
  print_error "Usage: max-packages.sh status|move [--dry-run]"
  exit 1
fi

if [ ! -d "$SHARED_PACKAGES" ]; then
  print_error "Shared packages folder not found: ${SHARED_PACKAGES}"
  print_info "Max creates it on first launch; otherwise: mkdir -p \"${SHARED_PACKAGES}\""
  exit 1
fi

case "$COMMAND" in
  status) cmd_status ;;
  move)   cmd_move ;;
esac
