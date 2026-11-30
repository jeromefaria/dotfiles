#!/usr/bin/env python3
"""Find installed packages missing from the categorised Brewfiles.

The old version of this script dumped `brew bundle dump` and diffed every line
of it against the Brewfiles. That reported 290 "new" packages on this machine,
because a dump lists dependencies too: 459 `brew` lines for the 230 formulae
that were actually asked for. A report that is 70% noise does not get read, so
nothing ever got categorised and the Brewfiles drifted for years.

This version asks a narrower question — which packages did I *choose* that are
not written down? — and then does the tedious part: guessing which of the nine
category files each one belongs in, from its own Homebrew description.

Three buckets come out:

  suggested     a category matched; `--apply` writes these in
  unclear       nothing matched with enough confidence; decide by hand
  dependencies  ships no executables, or is an @version pin — a library that
                something else pulled in, which does not belong in a Brewfile

Nothing is ever removed and nothing is reordered: `--apply` only appends, into a
dated block at the end of each file, so a bad guess is one line to move and the
diff stays readable.

Usage:
  sync-packages.py                 Report drift, grouped by suggested category
  sync-packages.py --apply         Write the suggested entries into the Brewfiles
  sync-packages.py --show-deps     Also list the dependency bucket in full
  sync-packages.py --json          Machine-readable output, for CI

Exit codes:
  0  nothing left that this script can place on its own
  1  a setup error: no brew, or no Brewfiles where expected
  2  placeable suggestions were found and left unwritten (report mode only)

Only the suggested bucket moves the exit code. A needs-a-decision or taps
entry still exits 0, deliberately: those need a person, and a gate that stays
red until someone triages thirty packages is a gate that gets switched off.
Read the summary, not the exit code, to judge whether the Brewfiles are
complete.

Testing hooks (used by scripts/test-sync-packages.py, never in normal use):
  SYNC_PACKAGES_DIR    directory holding the Brewfile.* files
  SYNC_PACKAGES_STATE  JSON file standing in for every `brew` query
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

# The nine category files, in the order a report should read: the ones a human
# is most likely to be adding to first.
CATEGORIES = (
    "dev",
    "music",
    "media",
    "utilities",
    "productivity",
    "communication",
    "security",
    "browsers",
    "base",
)

# Keyword → category, with a weight. Weights exist because single words overlap
# between categories ("monitor" is both a display and a process watcher) while
# phrases rarely do, so a phrase has to be able to outvote a word.
#
# Scored against "<name> <description>", lowercased. Highest total wins; a tie
# or a total below MINIMUM_SCORE lands in the "unclear" bucket rather than being
# guessed at, because a wrong category is worse than an unsorted one — it hides
# the package in a file nobody expects it in.
STRONG = 3
WEAK = 1

KEYWORD_WEIGHTS: dict[str, list[tuple[str, int]]] = {
    "music": [
        ("audio plugin", STRONG), ("plugin validator", STRONG), ("vst", STRONG),
        ("midi", STRONG), ("daw", STRONG), ("synthesiser", STRONG),
        ("synthesizer", STRONG), ("music", STRONG), ("sysex", STRONG),
        ("lossless", STRONG), ("soulseek", STRONG), ("cue sheet", STRONG),
        ("audio", WEAK), ("sound", WEAK), ("codec", WEAK), ("sampler", WEAK),
        ("mixer", WEAK), ("flac", WEAK), ("instrument", WEAK), ("tagger", WEAK),
    ],
    "media": [
        ("media player", STRONG), ("video", STRONG), ("transcode", STRONG),
        ("subtitle", STRONG), ("3d", STRONG), ("image", STRONG),
        ("photo", STRONG), ("screenshot", STRONG), ("thumbnail", STRONG),
        ("youtube", STRONG), ("hex editor", STRONG),
        ("png", WEAK), ("jpeg", WEAK), ("gif", WEAK), ("raw", WEAK),
        ("stream", WEAK), ("render", WEAK), ("graphics", WEAK),
        ("animation", WEAK), ("movie", WEAK),
    ],
    "dev": [
        ("github actions", STRONG), ("version control", STRONG),
        ("container", STRONG), ("compiler", STRONG), ("programming", STRONG),
        ("language", STRONG), ("linter", STRONG), ("static checker", STRONG),
        ("package manager", STRONG), ("build system", STRONG),
        ("text editor", STRONG), ("neovim", STRONG), ("git", STRONG),
        ("json", STRONG), ("http", STRONG), ("database", STRONG),
        ("repository", STRONG), ("debugger", STRONG), ("terminal", STRONG),
        ("development", STRONG), ("api", STRONG), ("bundler", STRONG),
        ("transpiler", STRONG), ("graph visualization", STRONG),
        ("runtime", WEAK), ("interpreter", WEAK), ("sql", WEAK),
        ("lint", WEAK), ("format", WEAK), ("commit", WEAK), ("diff", WEAK),
        ("benchmark", WEAK), ("parser", WEAK), ("compile", WEAK),
        ("certificate", WEAK), ("docker", WEAK), ("shell", WEAK),
    ],
    "security": [
        ("password manager", STRONG), ("vpn", STRONG), ("wireguard", STRONG),
        ("port scanner", STRONG), ("anonymity", STRONG), ("encrypt", STRONG),
        ("2fa", STRONG), ("firewall", STRONG), ("gpg", STRONG), ("pgp", STRONG),
        ("dns", WEAK), ("tls", WEAK), ("ssl", WEAK), ("secret", WEAK),
        ("wireless", WEAK), ("secure", WEAK), ("auth", WEAK),
    ],
    "communication": [
        ("email", STRONG), ("imap", STRONG), ("smtp", STRONG), ("irc", STRONG),
        ("messaging", STRONG), ("address book", STRONG), ("video call", STRONG),
        ("chat", STRONG), ("mail", WEAK), ("message", WEAK), ("voip", WEAK),
        ("meeting", WEAK), ("contacts", WEAK),
    ],
    "browsers": [
        ("web browser", STRONG), ("browser", STRONG),
    ],
    "productivity": [
        ("knowledge base", STRONG), ("note-taking", STRONG), ("bookmark", STRONG),
        ("task manager", STRONG), ("calendar", STRONG), ("spreadsheet", STRONG),
        ("disk usage", STRONG), ("duplicate", STRONG), ("calculator", STRONG),
        ("cloud storage", STRONG), ("file manager", STRONG), ("archive", STRONG),
        ("currency", STRONG), ("grammar", STRONG),
        ("note", WEAK), ("todo", WEAK), ("document", WEAK), ("writing", WEAK),
        ("tagging", WEAK), ("converter", WEAK), ("reminder", WEAK),
    ],
    "utilities": [
        ("window manager", STRONG), ("hotkey", STRONG), ("menu bar", STRONG),
        ("keyboard", STRONG), ("mouse", STRONG), ("bluetooth", STRONG),
        ("brightness", STRONG), ("external monitor", STRONG),
        ("uninstall", STRONG), ("cleaner", STRONG), ("launcher", STRONG),
        ("webcam", STRONG), ("font", STRONG), ("keystrokes", STRONG),
        ("download", WEAK), ("ping", WEAK), ("battery", WEAK),
        ("system", WEAK), ("disk", WEAK), ("clean", WEAK), ("display", WEAK),
    ],
    # Nothing routes to "base" automatically. It means "essential on any machine
    # I touch", which is a judgement about how the machine is used, not a fact
    # about the package — the description can never carry it.
    "base": [],
}

MINIMUM_SCORE = STRONG

# A formula with no executables is a library, and a library is in Homebrew
# because something else needed it: writing it down pins a build detail that
# changes under you. `brew install` fetches it again on its own.
VERSION_PIN = re.compile(r"@[\d.]+$")

BREWFILE_ENTRY = re.compile(r'^(brew|cask|mas|tap)\s+"([^"]+)"')

APPLIED_BLOCK_HEADER = "# Added by sync-packages.sh"

# Decisions that would otherwise be re-litigated on every run: a library the
# classifier keeps offering, or a Brewfile line whose app is installed outside
# Homebrew and so always reads as missing. Without somewhere to record "no",
# the report silts up again, which is the failure this script exists to undo.
IGNORE_FILE = "sync-ignore"
IGNORE_ENTRY = re.compile(r"^(brew|cask|mas|tap)\s+(\S.*?)\s*(?:#.*)?$")


@dataclass
class Package:
    kind: str          # brew | cask | mas | tap
    name: str
    description: str = ""
    has_executables: bool = True
    identifier: str = ""   # App Store id; `mas` lines are invalid without one

    @property
    def short_name(self) -> str:
        """The name both sides of the diff can agree on.

        `koekeishiya/formulae/skhd` and `skhd` are the same formula: a Brewfile
        may qualify it by tap while `brew leaves` reports it bare, so without
        collapsing, every tapped formula looks permanently missing.

        Only formulae collapse. A tap IS an `org/repo` pair — reduced to its
        last segment, `nikitabobko/aerospace` becomes `aerospace`, which matches
        no installed tap and made all six taps read as stale.
        """
        if self.kind != "brew":
            return self.name

        return self.name.rsplit("/", 1)[-1]


@dataclass
class BrewState:
    chosen: list[Package]    # installed on purpose — drives "not written down"
    present: list[Package]   # installed at all — drives "written down but gone"


@dataclass
class Drift:
    suggested: dict[str, list[Package]] = field(default_factory=dict)
    unclear: list[Package] = field(default_factory=list)
    dependencies: list[Package] = field(default_factory=list)
    taps: list[Package] = field(default_factory=list)
    stale: list[Package] = field(default_factory=list)
    ignored: int = 0

    @property
    def writable_count(self) -> int:
        return sum(len(items) for items in self.suggested.values())


# ─── Homebrew state ───────────────────────────────────────────────────────


def run_brew(*args: str) -> list[str]:
    result = subprocess.run(
        ["brew", *args], capture_output=True, text=True, check=False
    )

    if result.returncode != 0:
        return []

    return [line for line in result.stdout.splitlines() if line.strip()]


def read_descriptions() -> tuple[dict[str, str], dict[str, str]]:
    """Descriptions for everything installed, as (formulae, casks).

    `brew desc <names…>` would be the obvious call and is the wrong one: it
    resolves every name against the *available* formulae and aborts the whole
    invocation on the first one it cannot find, printing nothing. One formula
    that has since been dropped from homebrew/core — `alac`, here — therefore
    left every package in the report with a blank description.

    `brew info --json=v2 --installed` reads the local install receipts instead,
    so a package that no longer exists upstream still describes itself, and one
    call covers both formulae and casks.
    """
    payload = run_brew("info", "--json=v2", "--installed")
    if not payload:
        return {}, {}

    try:
        data = json.loads("\n".join(payload))
    except json.JSONDecodeError:
        return {}, {}

    formulae = {
        entry["name"]: entry.get("desc") or ""
        for entry in data.get("formulae", [])
    }
    casks = {
        entry["token"]: entry.get("desc") or ""
        for entry in data.get("casks", [])
    }

    return formulae, casks


def has_executables(name: str, brew_prefix: Path) -> bool:
    """True when the formula installs something runnable.

    Checked on the filesystem rather than with `brew list`, which would mean one
    subprocess per formula. `opt/<name>/bin` is the stable symlink Homebrew
    maintains for the active version.
    """
    binaries = brew_prefix / "opt" / name / "bin"

    return binaries.is_dir() and any(binaries.iterdir())


def collect_state() -> BrewState:
    """Two different questions need two different inventories.

    *What have I not written down?* must ignore dependencies, or the report is
    70% library noise — that is `brew leaves --installed-on-request`: installed
    deliberately, and not required by anything else.

    *What have I written down that is gone?* must NOT, because a Brewfile
    legitimately lists packages that later became somebody's dependency. Asked
    against leaves, `curl`, `tree`, `ffmpeg` and `tmux` all read as uninstalled
    here while sitting in the Cellar — they are simply no longer leaves.

    So `chosen` drives the missing direction and `present` the stale one.
    """
    state_file = os.environ.get("SYNC_PACKAGES_STATE")
    if state_file:
        return load_state(Path(state_file))

    chosen_formulae = run_brew("leaves", "--installed-on-request")
    every_formula = run_brew("list", "--formula")
    cask_names = run_brew("list", "--cask")
    tap_names = run_brew("tap")
    app_names = read_mas_apps()

    formula_descriptions, cask_descriptions = read_descriptions()

    prefix_lines = run_brew("--prefix")
    brew_prefix = Path(prefix_lines[0]) if prefix_lines else Path("/opt/homebrew")

    def describe(table: dict[str, str], name: str) -> str:
        """`brew leaves` may qualify a tapped formula; the receipts never do."""
        return table.get(name) or table.get(name.rsplit("/", 1)[-1], "")

    def formula(name: str) -> Package:
        return Package(
            kind="brew",
            name=name,
            description=describe(formula_descriptions, name),
            has_executables=has_executables(name.rsplit("/", 1)[-1], brew_prefix),
        )

    casks = [
        Package(kind="cask", name=name, description=describe(cask_descriptions, name))
        for name in cask_names
    ]
    taps = [Package(kind="tap", name=name) for name in tap_names]
    apps = [
        Package(kind="mas", name=name, identifier=identifier)
        for name, identifier in app_names
    ]

    return BrewState(
        chosen=[formula(name) for name in chosen_formulae] + casks + taps + apps,
        present=[formula(name) for name in every_formula] + casks + taps + apps,
    )


def read_mas_apps() -> list[tuple[str, str]]:
    """App Store apps from `mas list`, whose rows are `id  Name  (version)`.

    Returns (name, id). Without this every `mas` line in every Brewfile reads as
    uninstalled; without the id, a suggested line is one `brew bundle` rejects.
    The version is dropped — `mas` pins an id, not a version.
    """
    apps = []
    for row in run_brew_tool("mas", "list"):
        match = re.match(r"^\s*(\d+)\s+(.+?)\s+\([^)]*\)\s*$", row)
        if match:
            apps.append((match.group(2).strip(), match.group(1)))

    return apps


def run_brew_tool(command: str, *args: str) -> list[str]:
    if not shutil.which(command):
        return []

    result = subprocess.run(
        [command, *args], capture_output=True, text=True, check=False
    )

    return [line for line in result.stdout.splitlines() if line.strip()]


def load_state(path: Path) -> BrewState:
    raw = json.loads(path.read_text())

    def build(entries: list[dict]) -> list[Package]:
        return [
            Package(
                kind=entry["kind"],
                name=entry["name"],
                description=entry.get("description", ""),
                has_executables=entry.get("has_executables", True),
                identifier=entry.get("identifier", ""),
            )
            for entry in entries
        ]

    chosen = build(raw["chosen"])

    return BrewState(chosen=chosen, present=build(raw.get("present", raw["chosen"])))


# ─── Brewfiles ────────────────────────────────────────────────────────────


def brewfile_paths(directory: Path) -> list[Path]:
    """Every Brewfile.<category>, skipping the throwaway `.current` snapshot."""
    return sorted(
        path
        for path in directory.glob("Brewfile.*")
        if path.suffix != ".current"
    )


@dataclass
class Listing:
    category: str   # which Brewfile.<category> holds the line
    written: str    # the name exactly as the line spells it


def read_listed(directory: Path) -> dict[tuple[str, str], Listing]:
    """Map (kind, short name) → where it is listed and how it is written.

    The key is collapsed so a tap-qualified formula matches a bare install; the
    `written` name is kept beside it because that is what the stale report has
    to print. Reporting the key instead names `skhd` for a line that reads
    `brew "koekeishiya/formulae/skhd"` — not findable in the file.
    """
    listed: dict[tuple[str, str], Listing] = {}

    for path in brewfile_paths(directory):
        category = path.suffix.lstrip(".")

        for line in path.read_text().splitlines():
            match = BREWFILE_ENTRY.match(line)
            if not match:
                continue

            entry = Package(kind=match.group(1), name=match.group(2))
            listed.setdefault(
                (entry.kind, entry.short_name), Listing(category, entry.name)
            )

    return listed


def read_ignored(directory: Path) -> set[tuple[str, str]]:
    """Keys the report skips in both directions, from packages/sync-ignore."""
    path = directory / IGNORE_FILE
    if not path.exists():
        return set()

    ignored = set()
    for line in path.read_text().splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        match = IGNORE_ENTRY.match(stripped)
        if match:
            entry = Package(kind=match.group(1), name=match.group(2).strip('"'))
            ignored.add((entry.kind, entry.short_name))

    return ignored


# ─── Classification ───────────────────────────────────────────────────────


def classify(package: Package) -> str | None:
    """Best-matching category, or None when the match is too weak to trust."""
    haystack = f"{package.name} {package.description}".lower()

    scores = {
        category: sum(
            weight for keyword, weight in keywords if keyword in haystack
        )
        for category, keywords in KEYWORD_WEIGHTS.items()
    }

    best = max(scores.values())
    if best < MINIMUM_SCORE:
        return None

    winners = [category for category, score in scores.items() if score == best]
    if len(winners) != 1:
        return None

    return winners[0]


def is_probably_a_dependency(package: Package) -> bool:
    if package.kind != "brew":
        return False

    return not package.has_executables or bool(VERSION_PIN.search(package.name))


def find_drift(
    state: BrewState,
    listed: dict[tuple[str, str], Listing],
    ignored: set[tuple[str, str]] | None = None,
) -> Drift:
    ignored = ignored or set()
    drift = Drift()

    for package in state.chosen:
        key = (package.kind, package.short_name)

        if key in listed:
            continue

        if key in ignored:
            drift.ignored += 1
            continue

        if package.kind == "tap":
            drift.taps.append(package)
            continue

        if is_probably_a_dependency(package):
            drift.dependencies.append(package)
            continue

        category = classify(package)
        if category is None:
            drift.unclear.append(package)
            continue

        drift.suggested.setdefault(category, []).append(package)

    installed_keys = {(package.kind, package.short_name) for package in state.present}
    drift.stale = [
        Package(kind=kind, name=listing.written, description=listing.category)
        for (kind, name), listing in sorted(listed.items())
        if (kind, name) not in installed_keys and (kind, name) not in ignored
    ]
    drift.ignored += sum(
        1
        for (kind, name) in listed
        if (kind, name) not in installed_keys and (kind, name) in ignored
    )


    return drift


# ─── Output ───────────────────────────────────────────────────────────────


class Palette:
    def __init__(self, enabled: bool) -> None:
        self.blue = "\033[0;34m" if enabled else ""
        self.green = "\033[0;32m" if enabled else ""
        self.yellow = "\033[1;33m" if enabled else ""
        self.dim = "\033[0;90m" if enabled else ""
        self.off = "\033[0m" if enabled else ""


def format_entry(package: Package) -> str:
    """One Brewfile line, padded so the trailing comments line up.

    A `mas` entry carries its App Store id: `brew bundle` identifies the app by
    id, not by name, and rejects the line without one.
    """
    quoted = f'{package.kind} "{package.name}"'
    if package.kind == "mas" and package.identifier:
        quoted += f", id: {package.identifier}"

    if not package.description:
        return quoted

    return f"{quoted:<40} # {package.description}"


def render_report(drift: Drift, show_deps: bool, palette: Palette) -> None:
    for category in CATEGORIES:
        packages = drift.suggested.get(category)
        if not packages:
            continue

        print(f"\n{palette.blue}── Brewfile.{category} ──{palette.off}")
        for package in sorted(packages, key=lambda item: item.name):
            print(f"  {format_entry(package)}")

    if drift.unclear:
        print(f"\n{palette.yellow}── no category matched — decide by hand ──{palette.off}")
        for package in sorted(drift.unclear, key=lambda item: item.name):
            print(f"  {format_entry(package)}")

    if drift.dependencies:
        print(
            f"\n{palette.dim}── {len(drift.dependencies)} look like dependencies, "
            f"not choices — leaving them out{palette.off}"
        )
        if show_deps:
            for package in sorted(drift.dependencies, key=lambda item: item.name):
                reason = "version pin" if VERSION_PIN.search(package.name) else "no executables"
                print(f"  {palette.dim}{package.name:<38} {reason}{palette.off}")
        else:
            print(f"  {palette.dim}pass --show-deps to see them{palette.off}")

    if drift.taps:
        print(f"\n{palette.yellow}── taps not listed ──{palette.off}")
        print(
            f"  {palette.dim}a tap belongs in whichever file lists a package from "
            f"it, so these are not guessed at{palette.off}"
        )
        for package in sorted(drift.taps, key=lambda item: item.name):
            print(f'  tap "{package.name}"')

    if drift.stale:
        print(f"\n{palette.yellow}── listed but not installed ──{palette.off}")
        for package in drift.stale:
            print(f"  {package.kind} \"{package.name}\"  {palette.dim}(Brewfile.{package.description}){palette.off}")


def render_summary(drift: Drift, palette: Palette) -> None:
    print(f"\n{palette.blue}Summary{palette.off}")
    print(f"  to categorise:  {drift.writable_count}")
    print(f"  needs a decision: {len(drift.unclear)}")
    print(f"  taps:           {len(drift.taps)}")
    print(f"  dependencies:   {len(drift.dependencies)}")
    print(f"  stale entries:  {len(drift.stale)}")
    if drift.ignored:
        print(f"  ignored:        {drift.ignored}  (packages/{IGNORE_FILE})")


def as_json(drift: Drift) -> str:
    def dump(packages: list[Package]) -> list[dict[str, str]]:
        return [
            {
                "kind": item.kind,
                "name": item.name,
                "description": item.description,
                "identifier": item.identifier,
            }
            for item in sorted(packages, key=lambda item: item.name)
        ]

    return json.dumps(
        {
            "suggested": {
                category: dump(packages)
                for category, packages in sorted(drift.suggested.items())
            },
            "unclear": dump(drift.unclear),
            "taps": dump(drift.taps),
            "dependencies": dump(drift.dependencies),
            "stale": dump(drift.stale),
        },
        indent=2,
    )


# ─── Apply ────────────────────────────────────────────────────────────────


def apply_suggestions(drift: Drift, directory: Path) -> list[str]:
    """Append each suggestion to its category file; return what changed.

    Appended, never inserted into an existing section: placing a line under the
    right comment heading means guessing at a second taxonomy inside each file,
    and a guess that lands mid-file is far harder to spot than one sitting in a
    dated block at the end.
    """
    changes: list[str] = []

    for category, packages in sorted(drift.suggested.items()):
        path = directory / f"Brewfile.{category}"
        if not path.exists():
            continue

        lines = [
            "",
            f"{APPLIED_BLOCK_HEADER} on {date.today().isoformat()} — review and",
            "# move each line into the section above where it belongs.",
        ]
        lines += [
            format_entry(package)
            for package in sorted(packages, key=lambda item: item.name)
        ]

        with path.open("a") as handle:
            handle.write("\n".join(lines) + "\n")

        changes.append(f"Brewfile.{category}: +{len(packages)}")

    return changes


# ─── Entry point ──────────────────────────────────────────────────────────


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Find installed packages missing from the categorised Brewfiles.",
        epilog="Nothing is removed and nothing is reordered; --apply only appends.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write the suggested entries into their category files",
    )
    parser.add_argument(
        "--show-deps",
        action="store_true",
        help="list the packages judged to be dependencies rather than choices",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable output")

    return parser.parse_args()


def main() -> int:
    args = parse_args()

    directory = Path(os.environ.get("SYNC_PACKAGES_DIR", Path(__file__).resolve().parent))

    if not os.environ.get("SYNC_PACKAGES_STATE") and not shutil.which("brew"):
        print("Homebrew is not installed", file=sys.stderr)
        return 1

    if not brewfile_paths(directory):
        print(f"No Brewfile.* found in {directory}", file=sys.stderr)
        return 1

    drift = find_drift(
        collect_state(), read_listed(directory), read_ignored(directory)
    )

    if args.json:
        print(as_json(drift))
        return 0 if drift.writable_count == 0 else 2

    palette = Palette(sys.stdout.isatty())

    if not any(
        [drift.suggested, drift.unclear, drift.dependencies, drift.taps, drift.stale]
    ):
        print("Everything installed is categorised.")
        return 0

    render_report(drift, args.show_deps, palette)

    if args.apply and drift.writable_count:
        print(f"\n{palette.blue}Writing{palette.off}")
        for change in apply_suggestions(drift, directory):
            print(f"  {change}")
        print(f"\n{palette.green}Review the diff before committing.{palette.off}")
        render_summary(drift, palette)
        return 0

    render_summary(drift, palette)

    if drift.writable_count:
        print(f"\n{palette.dim}Re-run with --apply to write the suggestions in.{palette.off}")
        return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
