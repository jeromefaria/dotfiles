# Testing

This repo ships test suites for the scripts that mutate external state — file sync, plugin trees, `$HOME` symlinks, and launchd services. Everything else (one-shot installers, `defaults write` chains, simple aliases) is intentionally not covered.

## Suites

| Suite | Cases | Target |
|---|---|---|
| `scripts/test-audio-backup.sh` | 36 tests / 57 assertions | `scripts/audio-backup-sync.sh` end-to-end + `audio-backup-manage.sh` dispatch and plist generation |
| `scripts/test-audio-volume-guard.sh` | 14 tests / 35 assertions | `scripts/audio-volume-guard.sh` — four-state resolution (mounted/unverified/squatter/absent), fail-closed `--check`, `--repair` refusing a populated *or* unreadable squatter, notification cooldown armed only by a delivered notification, honest `--status` during a squatter; mocks `terminal-notifier` + `osascript` and attaches a throwaway disk image so mounted-state detection runs against a real mount |
| `scripts/test-audio-plugin-cleanup.py` | 22 unittest cases | `scripts/audio-plugin-cleanup.py` suffix stripping, dupe detection, no-twin invariant, scan/candidate filtering |
| `scripts/test-install-symlink.sh` | 11 tests / 32 assertions | `scripts/install.sh::create_symlink` — first-time creation, idempotency, file backup, `--dry-run`, source-is-symlink guard, a symlink owned by another dotfiles manager being replaced without aborting the install and its mapping recorded to `replaced-symlinks.txt` (TEST 7), the same-path guard that stops a target reached through a symlinked parent from being `rm -rf`'d (TEST 8), the whole-directory `~/.config` link with its re-run (TEST 9), a pre-existing real `~/.config` being backed up rather than lost to that link (TEST 10), and that a failure inside a function reaches `on_error` at all (TEST 11) |
| `scripts/test-macos-dry-run.sh` | 14 tests | `scripts/macos/helpers.sh` + `macos-setup.sh --dry-run` — that no mutating command reaches its binary during a dry run, that a real run is unaffected, that reads (`defaults read`, `scutil --get`, `systemsetup -get*`) still pass through, that `sudo` itself is shadowed so `sudo defaults write` cannot slip past, that mutations in a child process are still counted, that the flag is exported and skips the sudo prompt and pre-apply backup, and that no mutating command is left without a shadow |
| `scripts/test-notify.sh` | 14 tests / 29 assertions | `scripts/lib/bounded.sh` + `scripts/lib/notify.sh` — that `run_bounded` is transparent (exit status and captured stdout/stderr pass through, which the pre-flight probe depends on), that it kills what outlives its bound and reports 124, that the `gtimeout` and pure-bash paths bound too (a machine without coreutils is the one most likely to hang), that a killed child leaks no "Terminated" into a caller's capture, and that `notify_post` prefers terminal-notifier, falls through to osascript when it fails *or wedges*, reports delivered/failed/disabled honestly, and honours the kill switch without invoking anything |
| `scripts/test-install-profile.sh` | 23 tests | `scripts/install.sh` profile gating — default profile, `~/.dotfiles-profile` persistence (and not under `DRY_RUN`), `personal` linking `config/` as one directory (and a config added afterwards being live with no `install.sh` change), `work` linking named items only, neomutt skipped on `work`, the placeholder git identity (`.invalid` TLD, no personal address, existing file untouched), package-profile selection via a stubbed `install-packages.sh`, a regression guard that no bare `brew bundle` is attempted, and `--profile` validation |
| `scripts/test-health-check.sh` | 7 tests / 14 assertions | `scripts/health-check.sh` — that a finding does not end the run (it used to: `set -e` plus a bare `check_symlink` returning 1 killed the script at its first warning, summary included), that an installed app whose config this repo tracks but nothing links is reported, that a documentation-only config directory is not, that linking it clears the report, that the whole-directory link short-circuits the check, and — against the real repo — that `required_items` still names the same configs `link_dotfiles` links and that every one of them still exists |
| `scripts/test-yazi-keymap.sh` | 6 tests / 9 assertions | `config/yazi/keymap.toml` — that it parses, that every section only `prepend_keymap`s rather than replacing the default keymap (it used to replace it in all six sections, restating 63 defaults while 102 others went silently unavailable), that no renamed section name (`[select]`, `[completion]`, `[manager]`) or renamed command (`peek`, `tasks_show`, `copy dirname`, `search fd`, `--dir_first`, `--confirm`, `--state=true`) comes back, and — against `terminal/zsh/zshrc` — that every `$VAR` the keymap names is exported there and that no `folders.sh` alias spells out a path zshrc already names. yazi ignores a binding it cannot parse without reporting anything, which is why the shape needs a gate |
| `scripts/test-install-seed-templates.sh` | 7 tests / 15 assertions | `scripts/install.sh::seed_templates` — new-destination copy + content fidelity, destination-exists skip, `DRY_RUN` no-write, mixed-state counts + summary, filenames-with-spaces round-trip, cp-failure isolation (one failure doesn't abort the loop), and — against the real repo, not the sandbox — that every `config/**/*.template` has a gitignored destination, since seeding writes into the working tree (TEST 7) |
| `scripts/test-tm-backup-staleness.sh` | 12 tests / 20 assertions | `scripts/tm-backup-staleness-check.sh` — fresh-within-threshold no-op, stale-beyond-threshold notify (title + body), destination-unreachable path (both sources dry), cooldown suppression within window, cooldown-expired re-notify + marker-lives-in-STATE_DIR assertion, `--check` mode exit code by freshness + no notify, one-time LOG_DIR → STATE_DIR marker migration (old marker removed, new marker keeps original timestamp, cooldown honoured post-migration), `TM_NOTIFY_ENABLED=0` silences everything, and the Full-Disk-Access fallback: tmutil refused + fresh preferences raises no false alarm and logs its source, tmutil refused + stale preferences still detects staleness from SnapshotDates rather than the newer AttemptDates, tmutil preferred over preferences when permitted, newest success across destinations beats the first listed. `tmutil` and `terminal-notifier` mocked; `defaults`/`plutil` real, driven by a fixture plist |
| `scripts/test-max-packages.sh` | 13 tests | `scripts/max-packages.sh` — status on an empty and a populated iCloud folder, `--dry-run` leaving both folders untouched, the guard that refuses to move a package a running Max holds open (and says why), a move verified by recursive SHA-256 with the original retired to the Trash rather than deleted, the relaunch reminder, idempotency on a second run, and clean errors for a missing shared folder and a missing command. `pgrep`/`lsof` stubbed on an isolated PATH so the open-file guard is driven both ways — the mock emits real package paths, because a placeholder string made the guard read as working while it silently never matched |
| `scripts/test-sync-packages.py` | 52 unittest cases | `packages/sync-packages.py` — the two keying rules the report depends on (a formula collapses to its bare name so a tap-qualified Brewfile line matches a bare install; a tap does not, since `nikitabobko/aerospace` reduced to `aerospace` made all nine taps read as stale), that staleness is judged against everything installed rather than `brew leaves` (which made `curl`, `tree`, `ffmpeg` and `tmux` read as uninstalled while in the Cellar), description-based routing per category, that a weak match refuses to guess, that nothing routes to `base`, the library/version-pin dependency filter, that `--apply` only ever appends and never writes the unclear or dependency buckets, that `packages/sync-ignore` suppresses a package in both directions, and the exit codes CI reads — including that a needs-a-decision or taps entry exits 0 on purpose, since only the placeable bucket moves the code |
| `mail/scripts/test-manage-sync.sh` | 10 tests / 10 assertions | `mail/scripts/manage-sync.sh` lifecycle (status/start/stop/restart/logs) with a mocked `launchctl` |
| `terminal/zsh/test-config.sh` | 53 assertions | zsh config loads cleanly with the modular `aliases/` + `functions/` layout |
| `terminal/zsh/test-newgig.sh` | 7 tests / 14 assertions | `functions/dev.sh::newgig` — scaffold shape (with/without project), refuses existing dir, input validation for client + project names, template interpolation, rollback on mid-write failure |
| `terminal/zsh/test-media-stack.sh` | 32 tests | `functions/media-stack.sh::plex` — subcommand dispatch routing (boot/halt/up/down/restart/status/update/fix/web/autostart), help & per-command usage, unknown-command handling (`help`/`-h`/`--help`/bare all print help; a typo writes usage to stderr and returns 2), with `docker`/`colima`/`brew`/`open`/`launchctl` mocked |

## Continuous integration

`.github/workflows/ci.yml` runs all of this on push and on pull requests, in
three jobs on `macos-latest`:

| Job | What it does |
|---|---|
| `lint` | shellcheck at warning level, `bash -n` / `zsh -n`, `py_compile`, `actionlint` over the workflows (schema, expressions, and shellcheck inside every `run:` block, at the same warning level), and `scripts/check-docs.py` |
| `test` | the twelve hermetic suites below |
| `fresh-install` | a real `install.sh --yes --profile work` on the runner's own `$HOME`, then asserts what was linked, what was not, that the shell starts without plugin warnings, that profile gating holds, and that the package profile resolves |

`fresh-install` is the job that justifies the rest. Every defect worth fixing
in this repo has been one that could only fail on a machine that was not the
author's, so a green local run proved nothing about it. A runner is a genuinely
clean macOS install, which is the one thing a laptop cannot simulate.

Two things it deliberately does not do: install the 147 packages of the `work`
profile (it dry-runs the selection instead, which would have caught the bug
that was there), and apply the 192 `defaults write` calls, which tell you
nothing on a VM about to be destroyed. The packages are covered separately by
`.github/workflows/full-install.yml` — see below. `chsh` is left to run and to fail: a runner has no
password to give it, which is exactly the corporate-machine case, and the
install is required to warn and finish rather than discard its own work.

Note that suites have to be machine-independent to run here. The profile cases
in `test-config.sh` originally asserted that an undeclared profile means
`personal`, which held only because the development machine had no
`~/.dotfiles-profile`; it failed the first time it ran after a work install.
They now build a throwaway `$HOME` per probe and test the precedence rule
itself.

### The weekly full install

`.github/workflows/full-install.yml` is the one job that installs the packages
for real: Mondays for the `work` profile, Thursdays for `personal`, and on
demand with a profile to pick. It is not a push gate, because 144 formulae and
casks take longer than everything else in CI put together and a slow gate
stops being used.

Two scheduled runs rather than one, because the two profiles are different
installs and picking either as *the* weekly profile leaves the other
uninstalled: `work` resolves to 144 packages, `personal` to 326 — it maps to
the `full` package profile, since there is no `profiles/personal.txt`. Which
profile a scheduled run wants is read back off `github.event.schedule`. The
run then asserts the link layout its profile implies, which is the only place
the personal whole-directory `~/.config` is installed against a real `$HOME`
rather than a `mktemp -d` sandbox; `fresh-install` covers the `work` layout on
every push. A failure here is a report,
not a block — upstream casks move and mirrors go down, so read a red run as
"go and look", not "the repo is broken".

It exists because the package step was broken for months without anyone
noticing — a bare `brew bundle install` in a directory holding no Brewfile —
and a step nothing ever runs is a step nobody can trust.

It also installs `rclone` before running the suites, which no profile does and
no profile should: the remote needs an interactive `rclone config` OAuth round
trip, so `audio-backup` gates on it at runtime and
[`../scripts/audio-backup.md`](../scripts/audio-backup.md) tells the user to
install it by hand. Installing the full profile is not the same as satisfying
the test harness — which is what its own first run discovered.

That first run also showed why a per-step `timeout-minutes` is worth setting:
it spent 81 of its 90 minutes wedged inside a single notification call, and
all the job could report afterwards was `cancelled`.

## Documentation checks

`scripts/check-docs.py` verifies the markdown against the tree: that
repo-relative path references resolve, that relative links resolve, that every
referenced script exists, and that nothing refers to a directory that has been
renamed away. It runs in CI and takes under a second.

It exists because a sweep of all 54 docs found drift in 14 of them — including
17 references to a `shell/` directory renamed long ago and two scripts that
had been deleted — all of it mechanically detectable.

```sh
python3 scripts/check-docs.py        # 0 clean, 1 on any problem
```

## Running

Each suite is self-contained — no shared fixtures, no test runner, no install step.

```sh
# From repo root
scripts/test-audio-backup.sh
scripts/test-audio-volume-guard.sh
scripts/test-install-symlink.sh
scripts/test-install-seed-templates.sh
scripts/test-install-profile.sh
scripts/test-health-check.sh
scripts/test-yazi-keymap.sh
scripts/test-notify.sh
scripts/test-tm-backup-staleness.sh
scripts/test-max-packages.sh
python3 scripts/test-audio-plugin-cleanup.py
python3 scripts/test-sync-packages.py
mail/scripts/test-manage-sync.sh
terminal/zsh/test-config.sh
terminal/zsh/test-newgig.sh
terminal/zsh/test-media-stack.sh
```

The three `terminal/zsh/` suites are zsh scripts and declare it in their
shebang; invoking them with `bash` will report spurious failures.

Exit code is `0` on success, non-zero on any failure. The shell suites print per-test `PASS`/`FAIL` lines and end with a summary; the Python suite uses `unittest`'s default reporter.

## Conventions

- **Sandboxed tempdirs.** Every suite creates a `mktemp -d` workspace and runs entirely inside it. Nothing under `$HOME` or the live filesystem is touched.
- **Mock binaries on `$PATH`.** `launchctl`, `tmutil`, `networksetup`, `route`, `docker`, `colima`, `terminal-notifier` and `osascript` are shadowed by shell-script stubs in the sandbox's `bin/`, so the script under test runs unmodified but talks to fakes. This claim was once broader than the code: `test-audio-backup.sh` stubbed `launchctl`, `tmutil` and `networksetup` but not the notifiers, which went unnoticed only because no CI job had terminal-notifier installed to find. The first full-install run did, and the suite wedged inside a notification for 81 minutes.
- **`defaults` and `plutil` are deliberately real.** `test-tm-backup-staleness.sh` points `TM_PREFS_PATH` at a fixture plist in its sandbox instead of stubbing them, because they are deterministic readers and the thing under test is how the check parses a real plist. The override is not optional: the staleness check falls back to preferences whenever `tmutil` is unavailable, so without it the destination-unreachable tests would read the host's live Time Machine state and pass or fail depending on who ran them.
- **`rclone` is the exception, and is real.** `test-audio-backup.sh` writes an rclone config declaring `[testdrive] type = local` and exports `RCLONE_CONFIG`, so real rclone syncs between two directories inside the sandbox. That is deliberate: the suite is asserting rclone's own sync, `--filter-from` and `--backup-dir` semantics, which a stub would only restate. It does mean the suite needs rclone installed — CI installs it, and that absence is what made the first CI run fail.
- **No network.** The local backend means no Drive call is ever made, despite rclone being genuine.
- **Production-script BASH_SOURCE guards.** Scripts that get sourced for testing (`audio-backup-manage.sh`, `install.sh`) gate their dispatch on `[[ "${BASH_SOURCE[0]}" == "${0}" ]]` so the test can import internal functions without triggering the CLI.

## What's covered, what isn't

**Covered (the risk-bearing paths):**
- rclone/rsync push/pull with junk excludes (Live regeneratables, `.DS_Store`, `Analysis Files/`, `Autosaves/`)
- Sync gates: missing mount sentinel, untrusted router, missing filters file, missing rclone remote
- Forced-run bandwidth logic: hotspot cap, untrusted-router cap, explicit `--bwlimit` override
- Notification delivery under a wall-clock bound — terminal-notifier preferred, osascript as the fallback, and neither allowed to block the launchd job it is reporting on
- Plist generation (`plutil -lint` on the emitted file)
- launchd lifecycle for both `audio-backup` and `mail` sync via mocked `launchctl`
- Symlink creation, idempotent re-link, file backup, dry-run, source-is-symlink rejection
- Template seeding — copy-on-empty, destination-exists skip, dry-run no-write, mixed-state counter accuracy, filenames-with-spaces round-trip, cp-failure isolation
- TM staleness monitor — fresh/stale threshold gating, destination-unreachable detection, cooldown-guarded notify, `--check` mode contract, notification kill switch (`TM_NOTIFY_ENABLED=0`), and the Full-Disk-Access fallback in both directions (no false alarm on a healthy backup, real staleness still caught) with `tmutil` and `terminal-notifier` mocked and the preferences source driven by a fixture plist
- Plugin-cleanup keep/dupe invariants — the 7 paid VST2 plugins (FM8 FX, Lounge Lizard, Reaktor 6 FX, Strum, Ultra Analog, VCV Rack 2 FX, ZOOM MS Decoder) live in the keep list and never appear in `--list`
- `newgig` scaffold shape, input validation (rejects `../`, leading dots, slashes, empty), template interpolation (`$client`, today's date), and trap-based rollback when a heredoc write fails mid-scaffold — proven via a mocked `cat` that returns non-zero on the CLAUDE.md write
- `plex` media-stack dispatcher — every subcommand routes to the correct `docker`/`colima`/`brew`/`open` invocation (verified against a call-log of mocked binaries); help/usage/unknown-command paths; and the composite `boot` (Colima → compose up → gluetun-health wait → qB reconnect) and `halt` (graceful stop → brew stop → agent-safe `colima stop`) sequences

**Not covered (by design):**
- The *specific values* each of the 192 `defaults write` calls sets — asserting that `com.apple.dock tilesize` should be 36 would just restate the script. What a dry run writes (nothing) is covered by `test-macos-dry-run.sh`; what it would write is now printable with `macos-setup.sh --dry-run`.
- `scripts/bootstrap.sh` — curl|bash entry point, runs before the repo exists locally
- `scripts/uninstall.sh`, `scripts/restore.sh` — admin/repair tools, one-shot
- `scripts/update-music-plugins.sh`, `scripts/sync-portable-configs.sh`, `scripts/arturia-fix-presets.py`
- `mail/scripts/sync-mail.sh` (drives real `mbsync`), `mail/scripts/setup-gmail-sync.sh` (one-shot setup)
- `packages/install-packages.sh` (thin wrapper over `brew bundle`)
- Individual zsh `aliases/` and `functions/` shims beyond config-load

The shape is deliberate: every script that mutates external state has a test; the ones that wrap `defaults write` or one-shot install commands don't.

**Known gaps (worth a suite, not yet written):**
- `scripts/tm-fast-backup.sh` — the `--gentle`/`--fast` path split and the pre-run throttle knob capture/restore. A hermetic suite would mock `tmutil`, `sysctl`, `timeout`, and `sudo` in a `TESTROOT_BIN` directory the same way the audio-backup suite does, then drive the entry point through the happy path, the gate-wedge fallback, and each early-exit. The bounding of its destination-info gate is no longer part of this gap: the three hand-rolled copies of that helper are now one `scripts/lib/bounded.sh`, covered by `test-notify.sh`.

## Adding a suite

1. Name it `test-<thing>.sh` (or `.py`) and put it next to the script under test.
2. Create a `mktemp -d` sandbox and a `TESTROOT_BIN` directory; prepend `TESTROOT_BIN` to `$PATH`.
3. Mock any external binary by writing a small shell stub into `TESTROOT_BIN`.
4. Source the script under test (or invoke it with a fake `$HOME`) — never let it touch the real filesystem.
5. Add it to the suites table above.
