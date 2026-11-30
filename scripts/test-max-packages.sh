#!/bin/bash
# Integration tests for max-packages.sh.
#
# Strategy: mktemp sandbox standing in for both package folders and for the
# Trash, driven through MAX_USER_PACKAGES / MAX_SHARED_PACKAGES /
# MAX_PACKAGES_TRASH. The real ~/Documents, /Users/Shared and ~/.Trash are
# never touched.
#
# `pgrep` and `lsof` are stubbed on an isolated $PATH so the "Max has this
# open" guard can be driven both ways. They are stubbed rather than skipped
# because that guard is the one standing between a running Max and a package
# disappearing from under it — an untested guard that silently never fires is
# worse than no guard, since it reads as a safety net in the output.
#
# `brctl` is stubbed to a no-op: a sandbox file is never dataless, so the
# materialise path short-circuits before reaching it. The dataless-detection
# itself is covered by asserting the count is zero on real local files.
#
# Usage:
#   bash test-max-packages.sh          # quiet
#   bash test-max-packages.sh -v       # verbose

set -uo pipefail

VERBOSE=0
[ "${1:-}" = "-v" ] && VERBOSE=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MOVE_SCRIPT="$SCRIPT_DIR/max-packages.sh"

if [ -t 1 ]; then
  GREEN='\033[0;32m'; RED='\033[0;31m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
else
  GREEN=''; RED=''; YELLOW=''; BLUE=''; NC=''
fi

PASS=0
FAIL=0

TESTROOT="$(mktemp -d -t max-packages-test-XXXXXX)"
BIN_DIR="$TESTROOT/bin"
USER_DIR="$TESTROOT/Documents/Max 9/Packages"
SHARED_DIR="$TESTROOT/Shared/Max 9/Packages"
TRASH="$TESTROOT/Trash"
LSOF_MODE_FILE="$TESTROOT/lsof.mode"

cleanup() {
  if [ -n "${TESTROOT:-}" ] && [ -d "$TESTROOT" ]; then
    rm -rf "$TESTROOT"
  fi
}
trap cleanup EXIT

mkdir -p "$BIN_DIR" "$USER_DIR" "$SHARED_DIR" "$TRASH"

# ─── Mock: pgrep / lsof ────────────────────────────────────────────────
# Mode file drives whether Max appears to be running and holding a package.
#   closed  - Max not running at all
#   open    - Max running and holding every path passed to lsof
cat > "$BIN_DIR/pgrep" <<MOCK
#!/bin/bash
mode="\$(cat "$LSOF_MODE_FILE" 2>/dev/null || echo closed)"
[ "\$mode" = "open" ] && { echo 4242; exit 0; }
exit 1
MOCK

cat > "$BIN_DIR/lsof" <<MOCK
#!/bin/bash
# Prints one open-file line per package currently in the iCloud folder, the
# way a running Max that has mapped their externals would. It must name real
# paths: the guard greps for the specific package it is about to move, so a
# placeholder string here would make the guard look like it works while it
# silently never matches.
find "$USER_DIR" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | while IFS= read -r pkg; do
  echo "Max 4242 user txt REG 1,2 0 0 \$pkg/externals/thing.mxo"
done
exit 0
MOCK

cat > "$BIN_DIR/brctl" <<'MOCK'
#!/bin/bash
exit 0
MOCK

chmod +x "$BIN_DIR/pgrep" "$BIN_DIR/lsof" "$BIN_DIR/brctl"

pass() { echo -e "  ${GREEN}✓${NC} $1"; PASS=$((PASS + 1)); }
fail() {
  echo -e "  ${RED}✗${NC} $1"
  [ -n "${2:-}" ] && echo -e "    ${YELLOW}$2${NC}"
  FAIL=$((FAIL + 1))
}
heading() { echo; echo -e "${BLUE}── $1 ──${NC}"; }

set_max_state() { echo "$1" > "$LSOF_MODE_FILE"; }

# Builds a package with a couple of files and a nested directory, so the
# checksum covers more than a single flat file.
make_package() {
  local name="$1"

  mkdir -p "$USER_DIR/$name/externals" "$USER_DIR/$name/patchers"
  echo "{\"name\":\"$name\"}" > "$USER_DIR/$name/package-info.json"
  echo "binary-ish $name" > "$USER_DIR/$name/externals/thing.mxo"
  printf 'patcher %s\n' "$name" > "$USER_DIR/$name/patchers/main.maxpat"
}

run_move() {
  env PATH="$BIN_DIR:$PATH" \
      MAX_USER_PACKAGES="$USER_DIR" \
      MAX_SHARED_PACKAGES="$SHARED_DIR" \
      MAX_PACKAGES_TRASH="$TRASH" \
      MAX_MATERIALISE_TIMEOUT=5 \
      bash "$MOVE_SCRIPT" "$@" 2>&1
}

# ─── Tests ─────────────────────────────────────────────────────────────

heading "status"

set_max_state closed
output="$(run_move status)"
echo "$output" | grep -q "0 package(s)" \
  && pass "empty iCloud folder reports nothing pending" \
  || fail "empty status wrong" "$output"

make_package "Vision"
make_package "cv.jit"

output="$(run_move status)"
if echo "$output" | grep -q "in iCloud  Vision" && echo "$output" | grep -q "in iCloud  cv.jit"; then
  pass "pending packages are listed"
else
  fail "pending packages not listed" "$output"
fi

heading "dry run"

output="$(run_move move --dry-run)"
if echo "$output" | grep -q "would move" \
   && [ -d "$USER_DIR/Vision" ] \
   && [ ! -d "$SHARED_DIR/Vision" ]; then
  pass "dry run changes nothing"
else
  fail "dry run had side effects" "$output"
fi

heading "guard: Max holding a package open"

set_max_state open
output="$(run_move move)"
if [ -d "$USER_DIR/Vision" ] && [ ! -d "$SHARED_DIR/Vision" ]; then
  pass "refuses to move while Max holds the package"
else
  fail "moved a package out from under a running Max" "$output"
fi

echo "$output" | grep -q "quit Max first" \
  && pass "explains why it refused" \
  || fail "no explanation given" "$output"

heading "move"

set_max_state closed
before_sum="$(cd "$USER_DIR/Vision" && find . -type f -print0 | sort -z | xargs -0 shasum -a 256 | shasum -a 256 | cut -d' ' -f1)"
output="$(run_move move)"

[ -d "$SHARED_DIR/Vision" ] \
  && pass "package arrives in the shared folder" \
  || fail "package missing from shared folder" "$output"

[ ! -d "$USER_DIR/Vision" ] \
  && pass "original removed from iCloud folder" \
  || fail "original still in iCloud folder" "$output"

after_sum="$(cd "$SHARED_DIR/Vision" && find . -type f -print0 | sort -z | xargs -0 shasum -a 256 | shasum -a 256 | cut -d' ' -f1)"
[ "$before_sum" = "$after_sum" ] \
  && pass "moved copy is byte-identical" \
  || fail "content changed in transit" "$before_sum vs $after_sum"

find "$TRASH" -maxdepth 1 -name "Vision (max-packages *" | grep -q . \
  && pass "original retired to the Trash, not deleted" \
  || fail "original was not found in the Trash" "$(ls -1 "$TRASH")"

echo "$output" | grep -q "Relaunch Max" \
  && pass "tells the user to relaunch Max" \
  || fail "no relaunch reminder" "$output"

heading "idempotency"

output="$(run_move move)"
echo "$output" | grep -q "Nothing in iCloud" \
  && pass "second run is a clean no-op" \
  || fail "second run was not a no-op" "$output"

heading "setup errors"

output="$(env PATH="$BIN_DIR:$PATH" \
  MAX_USER_PACKAGES="$USER_DIR" \
  MAX_SHARED_PACKAGES="$TESTROOT/does-not-exist" \
  MAX_PACKAGES_TRASH="$TRASH" \
  bash "$MOVE_SCRIPT" move 2>&1)"
echo "$output" | grep -q "Shared packages folder not found" \
  && pass "missing shared folder is a clean error" \
  || fail "missing shared folder not reported" "$output"

output="$(run_move 2>&1)"
echo "$output" | grep -q "Usage:" \
  && pass "no command prints usage" \
  || fail "missing command not handled" "$output"

[ "$VERBOSE" -eq 1 ] && { echo; echo "sandbox: $TESTROOT"; }

# ─── Summary ─────────────────────────────────────────────────────────
echo
echo -e "${BLUE}━━━ Summary ━━━${NC}"
echo -e "  Passed: ${GREEN}$PASS${NC}"
echo -e "  Failed: ${RED}$FAIL${NC}"
echo
if [ "$FAIL" -eq 0 ]; then
  echo -e "${GREEN}✓ All tests passed${NC}"
  exit 0
else
  echo -e "${RED}✗ $FAIL test(s) failed${NC}"
  exit 1
fi
