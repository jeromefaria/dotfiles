# Dotfiles Scripts

This directory contains utility scripts for managing your dotfiles installation.

## Available Scripts

### Core Scripts

- **`install.sh`** - Main installation script that sets up symlinks and dependencies; also seeds `config/**/*.template` files to their non-.template destinations on first install (gitignored live copies for gh, op, beets, musikcube, nicotine, and the mpv Last.fm scrobbler)
- **`health-check.sh`** - Verifies installation and checks system health
- **`bootstrap.sh`** - One-liner bootstrap for new system setup
- **`restore.sh`** - Restores configuration from backups
- **`uninstall.sh`** - Removes dotfiles symlinks
- **`config.sh`** - Shared configuration and utilities (sourced by other scripts)

### Portable/Windows Scripts

- **`sync-portable-configs.sh`** - Syncs portable configs for systems without symlink support
- **`setup-portable-windows.sh`** - One-command Windows/Git Bash setup with portable configs

### Utility Scripts

- **`update-music-plugins.sh`** - Updates music plugin managers (Logic Pro, Ableton, etc.); pre-flights the Audio volume before opening any manager that installs onto it
- **`macos-setup.sh`** - macOS-specific system configuration; orchestrates the modular `macos/` scripts below
- **`arturia-fix-presets.py`** - Reorganizes the Arturia preset library on the external audio drive
- **`audio-plugin-cleanup.py`** - Detects and removes VST2 plugins that have a VST3 twin (dry-run / trash / rm modes)
- **`max-packages.sh`** - Moves Max packages out of `~/Documents/Max 9/Packages`, which is an iCloud Drive folder, into the system-wide `/Users/Shared/Max 9/Packages`. iCloud evicts the contents under "Optimize Mac Storage", so Max re-downloads them before it can resolve a package — 8,664 files / 1.76 GiB here, and two packages that never registered at all because Max scanned them as placeholders. Verifies each copy by recursive SHA-256 before retiring the original to the Trash, and refuses to move a package the running Max has open. Max's Package Manager always installs to the iCloud folder, so this is run after installing one

### macOS Modules (`macos/`)

Sourced by `macos-setup.sh`; can also be run individually.

- **`base.sh`** - Core OS settings
- **`apps.sh`** - Stock-app preferences
- **`developer.sh`** - Developer-oriented settings (Xcode, terminal, etc.)
- **`personal.sh`** - Per-machine personal preferences
- **`backup-settings.sh`** / **`restore-settings.sh`** / **`export-settings.sh`** - Backup, restore, and export of macOS defaults
- **`helpers.sh`** - Shared `log_*` / `print_*` helpers + macOS-specific utilities
- **`README.md`** - Reference for the modules, run order, and per-script settings inventory

### Shared Library (`lib/`)

- **`io.sh`** - TTY-aware colors + `print_header` / `print_success` / `print_error` / `print_warning` / `print_info` / `print_step` helpers, sourced by `install.sh`, `uninstall.sh`, `setup-portable-windows.sh`, `health-check.sh`, `config.sh`, `tm-fast-backup.sh`, `audio-backup-*.sh`, and `mail/scripts/manage-sync.sh`
- **`bounded.sh`** - `run_bounded SECONDS cmd...` — a wall-clock bound that prefers coreutils' `timeout` (or `gtimeout`) and falls back to pure bash rather than to running unbounded, since a machine without coreutils is the one most likely to hang. Exit status and output pass straight through, so `$(run_bounded ...)` captures what `$(cmd)` would. Sourced by `audio-backup-sync.sh`, `tm-fast-backup.sh`, `lib/notify.sh` and `mail/scripts/sync-mail.sh`; it replaced three hand-rolled copies that had drifted to three different fallbacks, one of which was "run unbounded"
- **`notify.sh`** - `notify_post TITLE MESSAGE` — a macOS notification under a bound, preferring terminal-notifier (its own app identity, so the "Alerts" toggle targets only these) and falling back to osascript. Returns `$NOTIFY_DELIVERED` / `$NOTIFY_FAILED` / `$NOTIFY_DISABLED`, because a caller that treats a failure as delivery will arm a cooldown against an alert nobody saw. Reads `NOTIFY_ENABLED`, `NOTIFIER_GROUP`, `NOTIFY_TIMEOUT_SECONDS`; sourced by `audio-backup-sync.sh`, `audio-volume-guard.sh` and `tm-backup-staleness-check.sh`
- **`launchd-svc.sh`** - Thin `launchctl load|unload|list` wrappers so service scripts don't reinvent the load-and-verify dance; consumers keep their own dispatch and messages
- **`sudo-keepalive.sh`** - `sudo_keepalive_start` / `sudo_keepalive_stop` primitives — refresh sudo up-front, then keep the timestamp warm via a background `sudo -n true` loop that self-terminates when the parent shell dies. Caller owns the trap composition (bash `trap` vs zsh `TRAP{EXIT,INT,TERM}`); sourced by `tm-fast-backup.sh` and `terminal/zsh/functions/dev.sh::update()`

### Time Machine

Version-controlled exclusion set + fast-backup runner that keep Time Machine on a healthy history chain instead of thrashing into fresh full backups. See [`time-machine.md`](time-machine.md) for the disk-sizing rationale.

- **`tm-backup.conf`** - Single source of truth: the exclusion list, fast-backup tunables (throttle knob, gate timeout), and the staleness-check thresholds
- **`tm-exclusions.sh`** - Applies the exclusion set via `tmutil addexclusion`; usually invoked as `tm-exclusions apply`. Beyond keeping the footprint down, one entry is a correctness fix: `~/Library/CloudStorage` holds Google Drive mount points published as `uchg` (immutable) symlinks, and a backup containing one can never be thinned
- **`tm-fast-backup.sh`** - Blocking backup runner that lifts the low-priority I/O throttle for the run (fast mode) or leaves it in place (`--gentle`)
- **`tm-backup-staleness-check.sh`** - Reads the last completed-backup timestamp and notifies via terminal-notifier / osascript when none has landed within `TM_STALE_ALERT_HOURS` (or when the timestamp can't be read at all). Prefers `tmutil latestbackup`, falling back to Time Machine's preferences via `defaults export` + `plutil` — `tmutil latestbackup` requires Full Disk Access, which a launchd agent does not have, so the fallback is the path the scheduled run actually takes. Cooldown-guarded to avoid spam
- **`tm-backup-manage.sh`** - Launchd lifecycle for the staleness check — `install`/`uninstall`/`status`/`check`/`verify`/`logs`. Usually invoked via the `tm-backup` shell alias
- **`test-tm-backup-staleness.sh`** - Test suite for the staleness check (mocked `tmutil` + `terminal-notifier`; preferences source pointed at a fixture plist via `TM_PREFS_PATH`)
- **`test-notify.sh`** - Test suite for `lib/bounded.sh` + `lib/notify.sh` — transparency of `run_bounded`, both bounding paths, and that a wedged notifier is abandoned rather than awaited

### Home Mirror (design only — not built)

A nightly local rsync mirror to the re-shelled EVO, as defence-in-depth beside Time Machine. **Config only:** the consumer scripts named in its header do not exist and `/Volumes/Mirror` has never been mounted. See [`home-mirror.md`](home-mirror.md) for the case, what it does *not* add (most of its roots are already in Time Machine — the value is format and mechanism independence), and the preconditions before building.

- **`home-mirror.conf`** - Scope, excludes, schedule and staleness threshold. Footprint ~102 GB, sizes from 2026-07-30 and spot-checked current on 2026-10-09
- **`home-mirror.md`** - Why it is worth finishing, what would make it fail, and the open question of whether the boot volume or the audio masters are the better target for the disk

### Audio Volume Guard

Protects the `/Volumes/Audio` mount point. Several vendors keep their libraries on the audio drive via symlinks out of `/Library` (`Arturia`, `Application Support/Softube`, `Application Support/iZotope`). When an installer runs as root while the volume is unmounted, macOS silently creates `/Volumes/Audio` on the boot disk, the payload lands on the internal SSD, and the real volume is pushed to `/Volumes/Audio 1` — so every one of those symlinks resolves to the wrong place until the squatting directory is removed.

- **`audio-volume-guard.conf`** - Configuration (single source of truth). Assigns with `:=` so an exported environment variable wins, which is what lets the test suite drive the guard against a sandboxed mount point
- **`audio-volume-guard.sh`** - Resolves four states: `mounted` / `unverified` / `squatter` / `absent`. `st_dev` against `/Volumes` separates a real mount from a squatting directory; a sentinel marker file (same mount-gate idea as `home-mirror.conf`) then separates the real drive from any other volume mounted at the same path, because a USB stick named `Audio` passes the `st_dev` test just as well. `--check` is the installer pre-flight and fails closed on anything but `mounted`; bare invocation is the launchd watcher (notifies on `squatter` and `unverified`, never on `absent`, so an unplugged drive doesn't cry wolf); `--repair` removes a squatter while it is still empty and refuses once it holds payload; `--init` writes the sentinel onto the mounted volume. `install`/`uninstall`/`--status` manage the `WatchPaths` agent
- **`test-audio-volume-guard.sh`** - Test suite (mocked `terminal-notifier` + `osascript`; attaches a throwaway disk image so mounted-state detection is exercised against a real mount)

`update-music-plugins.sh` calls `--check` before opening Arturia, iZotope, or Softube, and says so when the guard is missing rather than skipping silently.

Two properties worth preserving if you touch this: the content probe is deliberately **tri-state** (`empty` / `occupied` / `unreadable`) because a root-owned squatter this user cannot read must neither be reported as empty — which invites deleting an installer's payload — nor as occupied, which asserts a write that was never observed; and the notification cooldown must be armed **only** by a delivered notification — a launchd agent with no GUI session fails every delivery, and arming the cooldown there would swallow the next window of real alerts while the log claimed success. Both are covered by regression tests.

### Audio Backup

Automated rclone-based backup of `/Volumes/Audio/Audio` to Google Drive, scheduled by launchd with WiFi-allowlist + hotspot gates. See [`audio-backup.md`](audio-backup.md) for full guide.

- **`audio-backup.conf`** - Configuration (single source of truth)
- **`audio-backup-filters.txt`** - rclone include/exclude rules
- **`audio-backup-sync.sh`** - One-shot sync action (called by launchd or `audio-backup-manage now`). Six gates: source mounted, trusted router, filters present, rclone installed, remote configured, and Time Machine not mid-backup (its destination shares the same USB hub chain, so the two jobs starve each other). Then a pre-flight read probe, run through `rclone` so it tests the volume access the transfer actually uses rather than the shell's. The probe separates the two faults that look identical from the outside and send the reader to opposite places: a macOS permission denial, which names the grant to restore, and a genuinely unreadable source, which names the hardware. Both abort — an earlier version tried to cure the second by cycling the mount, which was never observed to fix anything and force-unmounted a healthy encrypted volume three nights running, so the script no longer touches the mount it is reading from. Finally a whole-sync retry for when the bus drops the source mid-run. The agent fires on mount changes as well as on the clock, so a run missed while the drive was away catches up the moment it returns; `MIN_RESYNC_INTERVAL_HOURS` stops those extra wake-ups each costing a full-tree scan
- **`audio-backup-manage.sh`** - Service controller — `start`/`stop`/`status`/`logs`/`now`/`wizard`/`pull`/`push`
- **`test-audio-backup.sh`** - Integration test suite (mocked Drive + launchctl)

## Script Quality & Linting

All bash scripts in this repository follow strict coding standards and are regularly checked with [ShellCheck](https://www.shellcheck.net/).

### ShellCheck Manual Workflow

#### Installation

ShellCheck is available via Homebrew:

```bash
brew install shellcheck
```

#### Running ShellCheck

To check all bash scripts in the repository:

```bash
# Check all main scripts
shellcheck scripts/*.sh bootstrap/*.sh packages/*.sh mail/scripts/*.sh

# Check ZSH files (with bash compatibility mode)
shellcheck --shell=bash terminal/zsh/aliases/*.sh terminal/zsh/functions/*.sh
```

#### Common Issues and Fixes

##### 1. SC2155: Declare and assign separately

**Issue:** Declaring and assigning in one line masks command return values.

```bash
# ❌ Bad
local filename=$(basename "$file")

# ✅ Good
local filename
filename=$(basename "$file")
```

##### 2. SC2164: Use 'cd ... || exit' or 'cd ... || return'

**Issue:** cd can fail and should be handled.

```bash
# ❌ Bad
cd "$directory"

# ✅ Good
cd "$directory" || exit
```

##### 3. SC2181: Check exit code directly

**Issue:** Using $? is indirect and harder to read.

```bash
# ❌ Bad
command
if [ $? -eq 0 ]; then

# ✅ Good
if command; then
```

##### 4. SC2162: read without -r will mangle backslashes

**Issue:** read should use -r flag to preserve backslashes.

```bash
# ❌ Bad
read -p "Enter value: " var

# ✅ Good
read -r -p "Enter value: " var
```

##### 5. SC2207: Prefer mapfile or read -a

**Issue:** Using `$()` in array assignment doesn't handle whitespace correctly.

**Note:** On macOS (bash 3.2), `mapfile` is not available. Use a while loop instead.

```bash
# ❌ Bad
local items=($(find . -name "*.txt"))

# ✅ Good (bash 4+)
mapfile -t items < <(find . -name "*.txt")

# ✅ Good (bash 3.2+ compatible - macOS)
local items=()
while IFS= read -r line; do
  items+=("$line")
done < <(find . -name "*.txt")
```

##### 6. SC2086: Double quote to prevent globbing

**Issue:** Unquoted variables can cause unexpected word splitting.

```bash
# ❌ Bad
if [ $count -eq $total ]; then

# ✅ Good
if [ "$count" -eq "$total" ]; then
```

#### Ignored Warnings

Some ShellCheck warnings are false positives for this codebase:

- **SC2034 (Unused variables)** - Many variables are exported or used in sourced files
- **SC1091 (Can't follow source)** - Dynamic sourcing is intentional
- **SC1090 (Can't follow non-constant source)** - Expected for modular configuration

These can be safely ignored during manual reviews.

#### Integration into Workflow

**Option 1: Manual Checks (Current)**

Run ShellCheck manually before committing changes:

```bash
# Quick check
shellcheck scripts/*.sh

# Full check
shellcheck scripts/*.sh bootstrap/*.sh packages/*.sh mail/scripts/*.sh
```

**Option 2: Pre-commit Hook (Future)**

Create `.git/hooks/pre-commit`:

```bash
#!/bin/bash
echo "Running ShellCheck..."
shellcheck scripts/*.sh bootstrap/*.sh || {
  echo "ShellCheck found issues. Commit aborted."
  exit 1
}
```

Make it executable:

```bash
chmod +x .git/hooks/pre-commit
```

## Error Handling

All scripts use strict error handling:

```bash
set -euo pipefail
```

This means:
- `-e`: Exit on any command failure
- `-u`: Treat undefined variables as errors
- `-o pipefail`: Return exit code of first failed command in pipeline

## Platform Support

- **macOS**: Full support (primary platform)
- **Linux**: Partial support (some features may require adaptation)
- **Windows (Git Bash)**: Full portable support via:
  - `scripts/setup-portable-windows.sh` - Complete setup for systems without symlink support
  - `scripts/sync-portable-configs.sh` - Manual config synchronization
  - `bootstrap/gitbash-setup.sh` - Quick bootstrap for first-time setup

See [Windows Setup Guide](../docs/WINDOWS-SETUP.md) for detailed instructions.

## Testing

Every script here that mutates external state has a suite next to it. They are
self-contained — a `mktemp -d` sandbox, mocked binaries on `$PATH`, no network
and nothing under `$HOME` touched:

```bash
scripts/test-install-symlink.sh          # install.sh::create_symlink
scripts/test-install-seed-templates.sh   # install.sh::seed_templates
scripts/test-install-profile.sh          # install.sh profile gating + packages
scripts/test-audio-backup.sh             # audio-backup-sync.sh end-to-end
scripts/test-audio-volume-guard.sh       # audio-volume-guard.sh state machine
scripts/test-tm-backup-staleness.sh      # tm-backup-staleness-check.sh
python3 scripts/test-audio-plugin-cleanup.py
```

See [../docs/TESTING.md](../docs/TESTING.md) for what each covers, what is
deliberately uncovered, and how to add a suite. All of them run in CI on push,
along with `check-docs.py` and a real fresh-machine install — see the
Continuous integration section there.

Then run the health check, which looks at the installed state rather than the
scripts:

```bash
./scripts/health-check.sh
```

This verifies:
- Repository structure
- Symlinks are correctly configured
- Required tools are installed
- Shell performance (startup time)
- No broken symlinks

Note that it checks *this* machine, so it cannot catch a defect that only
shows on a fresh clone — an absolute symlink that happens to resolve here
reads as healthy. For that, clone to a scratch directory and run
`install.sh --dry-run` against a throwaway `$HOME`.

## Contributing

When adding new scripts:

1. Add shebang: `#!/bin/bash`
2. Use strict mode: `set -euo pipefail`
3. Add descriptive comments
4. Run ShellCheck before committing
5. Test on clean system if possible
6. Update this README with new script description

## Maintenance

### Performance Monitoring

The `health-check.sh` script includes performance monitoring:

- ZSH startup time should be < 250ms (excellent)
- 250-500ms is acceptable
- \> 500ms indicates performance issues

### Backup Management

Backups are created automatically during installation:

- Format: `~/.dotfiles-backup-YYYYMMDD-HHMMSS`
- Use `restore.sh` to restore from backups
- Clean old backups manually when no longer needed

## Troubleshooting

### Common Issues

**"command not found"**
- Run `./scripts/health-check.sh` to verify dependencies
- Install missing tools via Homebrew

**"Permission denied"**
- Make scripts executable: `chmod +x scripts/*.sh`

**"Symlink already exists"**
- Run `./scripts/uninstall.sh` to clean up
- Then run `./scripts/install.sh` again

**"zsh: command not found: mapfile"**
- This is expected on macOS (bash 3.2)
- Scripts have been updated to use bash 3.2-compatible alternatives

## Resources

- [ShellCheck Wiki](https://www.shellcheck.net/wiki/)
- [Bash Best Practices](https://mywiki.wooledge.org/BashGuide/Practices)
- [Google Shell Style Guide](https://google.github.io/styleguide/shellguide.html)
