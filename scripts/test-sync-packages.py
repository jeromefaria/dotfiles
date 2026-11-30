#!/usr/bin/env python3
"""Tests for packages/sync-packages.py.

Focus: the two keying bugs that made the old report useless, and the promise
that --apply only ever appends.

Every test runs against a temporary Brewfile directory and a JSON state file via
SYNC_PACKAGES_DIR / SYNC_PACKAGES_STATE, so nothing here calls `brew`, reads the
real Brewfiles, or depends on what happens to be installed on the machine.

The keying bugs are the reason for most of the assertions below. Both produced a
plausible-looking report that was wrong in opposite directions:

  * comparing against `brew leaves` made `curl`, `tree`, `ffmpeg` and `tmux`
    read as uninstalled while sitting in the Cellar — they are installed, just
    no longer leaves, so the stale list has to be built from everything present

  * collapsing a name to its last path segment is right for a formula
    (`koekeishiya/formulae/skhd` is `skhd`) and wrong for a tap
    (`nikitabobko/aerospace` is not `aerospace`), which made every tap stale

Run:  python3 scripts/test-sync-packages.py
      python3 scripts/test-sync-packages.py -v
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "packages" / "sync-packages.py"
spec = spec_from_file_location("sync_packages", SCRIPT)
sync_packages = module_from_spec(spec)
sys.modules["sync_packages"] = sync_packages
spec.loader.exec_module(sync_packages)

Package = sync_packages.Package
BrewState = sync_packages.BrewState


def package(
    kind: str,
    name: str,
    description: str = "",
    executables: bool = True,
    identifier: str = "",
):
    return Package(
        kind=kind,
        name=name,
        description=description,
        has_executables=executables,
        identifier=identifier,
    )


class Sandbox:
    """A throwaway packages/ directory holding only the Brewfiles a test needs."""

    def __init__(self, brewfiles: dict[str, list[str]]):
        self._temp = tempfile.TemporaryDirectory()
        self.path = Path(self._temp.name)

        for category, lines in brewfiles.items():
            body = "\n".join([f"# {category} packages", ""] + lines) + "\n"
            (self.path / f"Brewfile.{category}").write_text(body)

    def read(self, category: str) -> str:
        return (self.path / f"Brewfile.{category}").read_text()

    def cleanup(self) -> None:
        self._temp.cleanup()


class ShortNameTests(unittest.TestCase):
    """Only formulae collapse to a bare name. Everything else keys in full."""

    def test_formula_drops_its_tap_prefix(self):
        entry = package("brew", "koekeishiya/formulae/skhd")
        self.assertEqual(entry.short_name, "skhd")

    def test_bare_formula_is_unchanged(self):
        self.assertEqual(package("brew", "ripgrep").short_name, "ripgrep")

    def test_tap_keeps_both_segments(self):
        """Collapsing this was the bug that made all nine taps read as stale."""
        entry = package("tap", "nikitabobko/aerospace")
        self.assertEqual(entry.short_name, "nikitabobko/aerospace")

    def test_two_taps_from_one_org_stay_distinct(self):
        old = package("tap", "nikitabobko/aerospace")
        new = package("tap", "nikitabobko/tap")
        self.assertNotEqual(old.short_name, new.short_name)

    def test_mas_name_with_spaces_is_untouched(self):
        self.assertEqual(package("mas", "Mirror for Samsung TV").short_name,
                         "Mirror for Samsung TV")


class ClassifyTests(unittest.TestCase):
    """Descriptions route a package; a weak match must refuse to guess."""

    def assert_category(self, name, description, expected):
        got = sync_packages.classify(package("brew", name, description))
        self.assertEqual(got, expected, f"{name}: {description!r}")

    def test_audio_plugin_goes_to_music(self):
        self.assert_category(
            "pluginval", "Cross-platform plugin validator and tester application",
            "music",
        )

    def test_github_actions_checker_goes_to_dev(self):
        self.assert_category(
            "actionlint", "Static checker for GitHub Actions workflow files", "dev"
        )

    def test_media_player_goes_to_media(self):
        self.assert_category("mpv", "Media player based on MPlayer and mplayer2",
                             "media")

    def test_vpn_goes_to_security(self):
        self.assert_category(
            "tailscale", "Easiest, most secure way to use WireGuard and 2FA",
            "security",
        )

    def test_monitor_brightness_goes_to_utilities(self):
        self.assert_category(
            "monitorcontrol",
            "Tool to control external monitor brightness & volume", "utilities",
        )

    def test_calculator_goes_to_productivity(self):
        self.assert_category("numi", "Calculator and converter application",
                             "productivity")

    def test_no_description_is_never_guessed(self):
        self.assertIsNone(sync_packages.classify(package("brew", "libfoo")))

    def test_nothing_routes_to_base(self):
        """`base` means "essential on any machine", which no description states."""
        self.assertEqual(sync_packages.KEYWORD_WEIGHTS["base"], [])


class FormatEntryTests(unittest.TestCase):
    """A written line has to be one `brew bundle` accepts."""

    def test_mas_entry_carries_its_app_store_id(self):
        """`mas "WireGuard"` with no id is a line brew bundle rejects."""
        line = sync_packages.format_entry(
            package("mas", "WireGuard", identifier="1451685025")
        )
        self.assertIn('mas "WireGuard", id: 1451685025', line)

    def test_formula_gets_no_id(self):
        line = sync_packages.format_entry(package("brew", "ripgrep", "Search tool"))
        self.assertNotIn("id:", line)

    def test_description_becomes_a_trailing_comment(self):
        line = sync_packages.format_entry(package("cask", "raycast", "Launcher"))
        self.assertTrue(line.startswith('cask "raycast"'))
        self.assertTrue(line.rstrip().endswith("# Launcher"))

    def test_no_description_leaves_no_dangling_hash(self):
        self.assertEqual(
            sync_packages.format_entry(package("cask", "font-sf-mono")),
            'cask "font-sf-mono"',
        )


class DependencyTests(unittest.TestCase):
    """Libraries and version pins are build details, not choices."""

    def test_formula_without_executables_is_a_dependency(self):
        entry = package("brew", "nlohmann-json", "JSON for modern C++",
                        executables=False)
        self.assertTrue(sync_packages.is_probably_a_dependency(entry))

    def test_version_pin_is_a_dependency(self):
        entry = package("brew", "node@20", "Platform built on V8")
        self.assertTrue(sync_packages.is_probably_a_dependency(entry))

    def test_ordinary_tool_is_not_a_dependency(self):
        entry = package("brew", "ripgrep", "Search tool like grep and The Silver Searcher")
        self.assertFalse(sync_packages.is_probably_a_dependency(entry))

    def test_a_cask_is_never_a_dependency(self):
        """Casks have no bin/ to inspect; the test would always say library."""
        entry = package("cask", "font-sf-mono", executables=False)
        self.assertFalse(sync_packages.is_probably_a_dependency(entry))


class DriftTests(unittest.TestCase):
    def setUp(self):
        self.sandbox = Sandbox({
            "dev": ['brew "ripgrep"', 'brew "tmux"'],
            "music": ['cask "ableton-live-suite"', 'mas "GarageBand", id: 682658836'],
            "utilities": ['tap "nikitabobko/aerospace"', 'brew "koekeishiya/formulae/skhd"'],
        })
        self.addCleanup(self.sandbox.cleanup)
        self.listed = sync_packages.read_listed(self.sandbox.path)

    def drift_for(self, chosen, present=None):
        state = BrewState(chosen=chosen, present=present if present is not None else chosen)
        return sync_packages.find_drift(state, self.listed)

    def test_a_listed_package_is_not_reported(self):
        drift = self.drift_for([package("brew", "ripgrep", "Search tool")])
        self.assertEqual(drift.writable_count, 0)
        self.assertEqual(drift.unclear, [])

    def test_tap_qualified_listing_matches_a_bare_install(self):
        """The Brewfile says koekeishiya/formulae/skhd; brew reports skhd."""
        drift = self.drift_for([package("brew", "skhd", "Hotkey daemon")])
        self.assertEqual(drift.writable_count, 0)

    def test_mas_app_is_matched_by_name(self):
        drift = self.drift_for([package("mas", "GarageBand")])
        self.assertEqual(drift.writable_count, 0)
        self.assertNotIn(("mas", "GarageBand"),
                         {(item.kind, item.name) for item in drift.stale})

    def test_missing_package_lands_in_its_category(self):
        drift = self.drift_for([
            package("brew", "mpv", "Media player based on MPlayer and mplayer2")
        ])
        self.assertEqual([item.name for item in drift.suggested["media"]], ["mpv"])

    def test_undescribed_package_lands_in_unclear(self):
        drift = self.drift_for([package("brew", "bento4", "Full-featured MP4 library")])
        self.assertEqual(drift.writable_count, 0)
        self.assertEqual([item.name for item in drift.unclear], ["bento4"])

    def test_tap_gets_its_own_bucket(self):
        drift = self.drift_for([package("tap", "steipete/tap")])
        self.assertEqual([item.name for item in drift.taps], ["steipete/tap"])
        self.assertEqual(drift.writable_count, 0)
        self.assertEqual(drift.unclear, [])

    def test_installed_tap_from_the_same_org_does_not_match_a_listed_one(self):
        drift = self.drift_for([package("tap", "nikitabobko/tap")])
        self.assertEqual([item.name for item in drift.taps], ["nikitabobko/tap"])
        self.assertIn(("tap", "nikitabobko/aerospace"),
                      {(item.kind, item.name) for item in drift.stale})

    def test_stale_is_judged_against_everything_installed(self):
        """tmux is listed and installed, but is not a leaf — not stale.

        This is the regression that made 13 live packages look uninstalled.
        """
        drift = self.drift_for(
            chosen=[package("brew", "ripgrep", "Search tool")],
            present=[package("brew", "ripgrep", "Search tool"),
                     package("brew", "tmux", "Terminal multiplexer")],
        )
        self.assertNotIn("tmux", {item.name for item in drift.stale})

    def test_a_genuinely_removed_package_is_stale(self):
        drift = self.drift_for([package("brew", "ripgrep", "Search tool")])
        self.assertIn(("brew", "tmux"),
                      {(item.kind, item.name) for item in drift.stale})

    def test_stale_reports_the_name_as_written(self):
        """Not the collapsed key — the line has to be findable in the file."""
        drift = self.drift_for([package("brew", "ripgrep", "Search tool")])
        names = {item.name for item in drift.stale}
        self.assertIn("koekeishiya/formulae/skhd", names)
        self.assertNotIn("skhd", names)


class IgnoreTests(unittest.TestCase):
    """packages/sync-ignore records a decision, so it must hold in both directions."""

    def setUp(self):
        self.sandbox = Sandbox({"dev": ['brew "ripgrep"', 'cask "google-chrome"']})
        self.addCleanup(self.sandbox.cleanup)
        (self.sandbox.path / sync_packages.IGNORE_FILE).write_text(
            "# a comment\n"
            "\n"
            "brew berkeley-db   # nothing links it\n"
            "cask google-chrome # installed by direct download\n"
        )
        self.ignored = sync_packages.read_ignored(self.sandbox.path)
        self.listed = sync_packages.read_listed(self.sandbox.path)

    def test_comments_and_blanks_are_skipped(self):
        self.assertEqual(
            self.ignored, {("brew", "berkeley-db"), ("cask", "google-chrome")}
        )

    def test_an_absent_file_ignores_nothing(self):
        empty = Sandbox({"dev": ['brew "ripgrep"']})
        self.addCleanup(empty.cleanup)
        self.assertEqual(sync_packages.read_ignored(empty.path), set())

    def test_an_ignored_package_is_not_suggested(self):
        state = BrewState(
            chosen=[package("brew", "berkeley-db", "High performance key/value database")],
            present=[],
        )
        drift = sync_packages.find_drift(state, self.listed, self.ignored)
        self.assertEqual(drift.writable_count, 0)
        self.assertEqual(drift.unclear, [])

        # Two, not one: the count is "decisions honoured" across both
        # directions, and the ignored google-chrome listing is also uninstalled
        # in this state, so it is honoured on the stale side as well.
        self.assertEqual(drift.ignored, 2)

    def test_an_ignored_listing_is_not_stale(self):
        """google-chrome is installed by hand, so brew will never report it."""
        state = BrewState(chosen=[], present=[])
        drift = sync_packages.find_drift(state, self.listed, self.ignored)
        self.assertNotIn("google-chrome", {item.name for item in drift.stale})

    def test_a_package_not_in_the_file_is_still_reported(self):
        state = BrewState(chosen=[], present=[])
        drift = sync_packages.find_drift(state, self.listed, self.ignored)
        self.assertIn("ripgrep", {item.name for item in drift.stale})


class ApplyTests(unittest.TestCase):
    """--apply appends and nothing else."""

    def setUp(self):
        self.sandbox = Sandbox({
            "dev": ['brew "ripgrep"  # Better grep', 'brew "fd"'],
            "media": ['cask "iina"'],
        })
        self.addCleanup(self.sandbox.cleanup)
        self.before = self.sandbox.read("dev")

        listed = sync_packages.read_listed(self.sandbox.path)
        state = BrewState(
            chosen=[
                package("brew", "colima", "Container runtimes on MacOS"),
                package("brew", "mystery"),
                package("brew", "zlib", "Compression library", executables=False),
            ],
            present=[],
        )
        self.drift = sync_packages.find_drift(state, listed)
        self.changes = sync_packages.apply_suggestions(self.drift, self.sandbox.path)

    def test_the_suggestion_is_appended(self):
        self.assertIn('brew "colima"', self.sandbox.read("dev"))

    def test_existing_lines_are_untouched_and_still_first(self):
        after = self.sandbox.read("dev")
        self.assertTrue(after.startswith(self.before),
                        "existing content must be a prefix of the result")

    def test_the_block_is_marked_for_review(self):
        self.assertIn(sync_packages.APPLIED_BLOCK_HEADER, self.sandbox.read("dev"))

    def test_an_unclear_package_is_never_written(self):
        self.assertNotIn("mystery", self.sandbox.read("dev"))
        self.assertNotIn("mystery", self.sandbox.read("media"))

    def test_a_dependency_is_never_written(self):
        self.assertNotIn("zlib", self.sandbox.read("dev"))

    def test_untouched_categories_are_left_alone(self):
        self.assertEqual(self.sandbox.read("media"), '# media packages\n\ncask "iina"\n')

    def test_the_change_is_reported(self):
        self.assertEqual(self.changes, ["Brewfile.dev: +1"])

    def test_a_second_pass_finds_the_package_listed(self):
        listed = sync_packages.read_listed(self.sandbox.path)
        self.assertIn(("brew", "colima"), listed)
        self.assertEqual(listed[("brew", "colima")].category, "dev")


class StateFileTests(unittest.TestCase):
    """The JSON hook has to accept both shapes the tests and CI use."""

    def test_separate_chosen_and_present_are_read(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump({
                "chosen": [{"kind": "brew", "name": "ripgrep"}],
                "present": [{"kind": "brew", "name": "ripgrep"},
                            {"kind": "brew", "name": "tmux"}],
            }, handle)
            path = Path(handle.name)

        self.addCleanup(path.unlink)
        state = sync_packages.load_state(path)
        self.assertEqual(len(state.chosen), 1)
        self.assertEqual(len(state.present), 2)

    def test_present_defaults_to_chosen_when_omitted(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump({"chosen": [{"kind": "brew", "name": "ripgrep"}]}, handle)
            path = Path(handle.name)

        self.addCleanup(path.unlink)
        state = sync_packages.load_state(path)
        self.assertEqual(
            [item.name for item in state.present], [item.name for item in state.chosen]
        )


class ExitCodeTests(unittest.TestCase):
    """CI reads the exit code, so drift must not look like success."""

    def run_main(self, brewfiles, chosen, argv):
        sandbox = Sandbox(brewfiles)
        self.addCleanup(sandbox.cleanup)

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump({"chosen": chosen, "present": chosen}, handle)
            state_path = Path(handle.name)

        self.addCleanup(state_path.unlink)

        previous_argv = sys.argv
        sys.argv = ["sync-packages.py", *argv]
        os.environ["SYNC_PACKAGES_DIR"] = str(sandbox.path)
        os.environ["SYNC_PACKAGES_STATE"] = str(state_path)
        try:
            return sync_packages.main()
        finally:
            sys.argv = previous_argv
            del os.environ["SYNC_PACKAGES_DIR"]
            del os.environ["SYNC_PACKAGES_STATE"]

    def test_clean_state_exits_zero(self):
        code = self.run_main(
            {"dev": ['brew "ripgrep"']},
            [{"kind": "brew", "name": "ripgrep"}],
            [],
        )
        self.assertEqual(code, 0)

    def test_drift_exits_two(self):
        code = self.run_main(
            {"dev": ['brew "ripgrep"']},
            [{"kind": "brew", "name": "ripgrep"},
             {"kind": "brew", "name": "colima",
              "description": "Container runtimes on MacOS"}],
            [],
        )
        self.assertEqual(code, 2)

    def test_undecided_packages_still_exit_zero(self):
        """Deliberate: these need a person, and a permanently red gate is noise.

        Pinned because the docstring originally claimed 0 meant "everything is
        categorised", which this case disproves.
        """
        code = self.run_main(
            {"dev": ['brew "ripgrep"']},
            [{"kind": "brew", "name": "ripgrep"},
             {"kind": "brew", "name": "bento4", "description": "MP4 library"}],
            [],
        )
        self.assertEqual(code, 0)

    def test_unlisted_tap_still_exits_zero(self):
        code = self.run_main(
            {"dev": ['brew "ripgrep"']},
            [{"kind": "brew", "name": "ripgrep"},
             {"kind": "tap", "name": "someone/tap"}],
            [],
        )
        self.assertEqual(code, 0)

    def test_apply_exits_zero(self):
        code = self.run_main(
            {"dev": ['brew "ripgrep"']},
            [{"kind": "brew", "name": "colima",
              "description": "Container runtimes on MacOS"}],
            ["--apply"],
        )
        self.assertEqual(code, 0)

    def test_missing_brewfiles_is_a_setup_error(self):
        empty = tempfile.TemporaryDirectory()
        self.addCleanup(empty.cleanup)

        os.environ["SYNC_PACKAGES_DIR"] = empty.name
        os.environ["SYNC_PACKAGES_STATE"] = "/nonexistent.json"
        previous_argv = sys.argv
        sys.argv = ["sync-packages.py"]
        try:
            self.assertEqual(sync_packages.main(), 1)
        finally:
            sys.argv = previous_argv
            del os.environ["SYNC_PACKAGES_DIR"]
            del os.environ["SYNC_PACKAGES_STATE"]


if __name__ == "__main__":
    unittest.main(verbosity=2 if "-v" in sys.argv else 1)
