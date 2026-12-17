from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skill" / "scripts"
SCRIPT = SCRIPTS / "changelog.py"
DEFAULT_BACKEND = SCRIPTS / "cl-default.py"
KAC_BACKEND = SCRIPTS / "cl-kac.py"

sys.path.insert(0, str(SCRIPTS))


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


front = load_module("changelog_under_test", SCRIPT)
mod = load_module("default_backend_under_test", DEFAULT_BACKEND)
kac = load_module("kac_backend_under_test", KAC_BACKEND)
Document = mod.Document
Category = mod.Category
Entry = mod.Entry


def entry(breaking, scopes, summary, body):
    return Entry(
        breaking=breaking,
        scopes=list(scopes),
        summary=summary,
        body=body.splitlines(),
        heading_level=0,
        number=0,
    )


class DocumentTests(unittest.TestCase):
    def test_an_entry_opens_a_version_and_a_category(self) -> None:
        doc = Document.parse("")
        doc.add_entry("0.1.0", Category("bugfix"), entry(False, [], "Summary", "Content."))
        self.assertEqual(
            doc.render(),
            "# 0.1.0 (Unreleased)\n\n## Bugfix\n\n### 1. Summary\n\nContent.\n",
        )

    def test_only_used_categories_are_written(self) -> None:
        doc = Document.parse("")
        doc.add_entry("0.1.0", Category("bugfix"), entry(False, [], "Fixed", ""))
        rendered = doc.render()
        self.assertIn("## Bugfix", rendered)
        self.assertNotIn("## Optimized", rendered)
        self.assertNotIn("## Feature", rendered)
        self.assertNotIn("## Refactor", rendered)

    def test_breaking_entries_come_first_then_scopes_then_summaries(self) -> None:
        text = (
            "# 0.1.0 (Unreleased)\n\n## Bugfix\n\n"
            "### 1. [`zeta`] Later\n\n"
            "### 2. [`alpha`] First\n\n"
            "### 3. **\\[BREAKING!\\]** [`omega`] Breaking\n"
        )
        doc = Document.parse(text)
        doc.archive_newest("2026-10-25")
        self.assertEqual(
            doc.render(),
            "# 0.1.0 (2026-10-25)\n\n## Bugfix\n\n"
            "### 1. **\\[BREAKING!\\]** [`omega`] Breaking\n\n"
            "### 2. [`alpha`] First\n\n"
            "### 3. [`zeta`] Later\n",
        )

    def test_categories_are_written_in_order(self) -> None:
        text = "# 0.1.0 (Unreleased)\n\n## Feature\n\n### 1. F\n\n## Bugfix\n\n### 1. B\n"
        doc = Document.parse(text)
        doc.archive_newest("2026-10-25")
        rendered = doc.render()
        self.assertLess(rendered.index("## Bugfix"), rendered.index("## Feature"))

    def test_archived_and_stale_versions_are_refused(self) -> None:
        doc = Document.parse("# 0.1.0 (Unreleased)\n")
        doc.archive_newest("2026-10-25")
        with self.assertRaises(mod.ChangelogError) as raised:
            doc.add_entry("0.1.0", Category("bugfix"), entry(False, [], "S", ""))
        self.assertIn("already archived", str(raised.exception))

        doc = Document.parse("# 0.1.0 (Unreleased)\n")
        with self.assertRaises(mod.ChangelogError) as raised:
            doc.add_entry("0.2.0", Category("bugfix"), entry(False, [], "S", ""))
        self.assertIn("still has `0.1.0` unreleased", str(raised.exception))

    def test_archive_newest_seals_only_the_newest_open_version(self) -> None:
        text = (
            "# 0.2.0 (Unreleased)\n\n## Feature\n\n### 1. New\n\n"
            "# 0.1.0 (2025-01-01)\n\n## Bugfix\n\n### 1. Old\n"
        )
        doc = Document.parse(text)
        self.assertEqual(doc.archive_newest("2026-10-25"), "0.2.0")
        rendered = doc.render()
        self.assertIn("# 0.2.0 (2026-10-25)", rendered)
        self.assertIn("# 0.1.0 (2025-01-01)", rendered)
        self.assertIn("### 1. Old", rendered)

        doc = Document.parse("# 0.1.0 (2025-01-01)\n")
        with self.assertRaises(mod.ChangelogError) as raised:
            doc.archive_newest("2026-10-25")
        self.assertIn("no `(Unreleased)` section", str(raised.exception))

    def test_body_is_carried_through_a_rewrite(self) -> None:
        text = (
            "# 0.1.0 (Unreleased)\n\n## Bugfix\n\n### 1. Summary\n\n"
            "A body.\n\n#### A deeper heading\n\nMore.\n"
        )
        doc = Document.parse(text)
        doc.archive_newest("2026-10-25")
        rendered = doc.render()
        self.assertIn("A body.", rendered)
        self.assertIn("#### A deeper heading", rendered)
        self.assertIn("More.", rendered)

    def test_title_and_intro_are_preserved(self) -> None:
        text = "# Changelog\n\nAll notable changes.\n\n# 0.1.0 (Unreleased)\n"
        doc = Document.parse(text)
        doc.add_entry("0.1.0", Category("bugfix"), entry(False, [], "S", ""))
        self.assertTrue(doc.render().startswith("# Changelog\n\nAll notable changes."))

    def test_normalize_joins_duplicates_and_renumbers(self) -> None:
        text = (
            "# 0.5.0 (Unreleased)\n\n## Bugfix\n\n"
            "### 12. [`modules`] [`storage`] [`fsck`] Read tree nodes\n\nBody.\n\n"
            "## Bugfix\n\n"
            "### 12. [`modules`] [`layout`] Read a copy\n\nBody.\n"
        )
        doc = Document.parse(text)
        doc.normalize()
        self.assertEqual(
            doc.render(),
            "# 0.5.0 (Unreleased)\n\n## Bugfix\n\n"
            "### 1. [`modules`] [`layout`] Read a copy\n\nBody.\n\n"
            "### 2. [`modules`] [`storage`] [`fsck`] Read tree nodes\n\nBody.\n",
        )

    def test_normalize_joins_versions_and_merges_paragraphs(self) -> None:
        text = (
            "# 0.5.0 (Unreleased)\n\n## Bugfix\n\n### 1. Same\n\nFirst.\n\nSecond.\n\n"
            "# 0.5.0 (Unreleased)\n\n## Feature\n\n### 1. Feature\n\nBody.\n\n"
            "## Bugfix\n\n### 2. Same\n\nFirst.\n\nThird.\n"
        )
        doc = Document.parse(text)
        doc.normalize()
        rendered = doc.render()
        self.assertEqual(rendered.count("# 0.5.0 (Unreleased)"), 1)
        self.assertEqual(rendered.count("## Bugfix"), 1)
        self.assertEqual(rendered.count("### 1. Same"), 1)
        self.assertIn("First.\n\nSecond.\n\nThird.", rendered)
        self.assertIn("## Feature\n\n### 1. Feature", rendered)


class EntryTests(unittest.TestCase):
    def test_entry_title_is_read_back(self) -> None:
        parsed = Entry.from_heading("1. **\\[BREAKING!\\]** [`cli`] [`app`] Summary", 3)
        self.assertIsNotNone(parsed)
        self.assertTrue(parsed.breaking)
        self.assertEqual(parsed.scopes, ["cli", "app"])
        self.assertEqual(parsed.summary, "Summary")
        self.assertEqual(parsed.heading_level, 3)

    def test_non_entry_headings_are_not_entries(self) -> None:
        self.assertIsNone(Entry.from_heading("Summary", 3))
        self.assertIsNone(Entry.from_heading("1.5 Things", 3))
        self.assertIsNone(Entry.from_heading("2026-10-25", 3))

    def test_entry_renders_breaking_marker_before_scopes(self) -> None:
        parsed = entry(True, ["cli", "app"], "Summary", "")
        parsed.heading_level = 3
        self.assertEqual(
            parsed.render(2),
            "### 2. **\\[BREAKING!\\]** [`cli`] [`app`] Summary",
        )


class SummaryTests(unittest.TestCase):
    def test_summary_links_each_entry_to_the_details(self) -> None:
        text = (
            "# Changelog\n\nAll notable changes.\n\n# 0.1.0 (Unreleased)\n\n## Bugfix\n\n"
            "### 1. **\\[BREAKING!\\]** [`cli`] [`app`] Fix it\n\nThe body.\n\n"
            "### 2. [`api`] Summary\n\nMore.\n"
        )
        self.assertEqual(
            Document.parse(text).render_summary("CHANGELOG-DETAILS.md"),
            "# Changelog\n\nAll notable changes.\n\n# 0.1.0 (Unreleased)\n\n## Bugfix\n\n"
            "1. **\\[BREAKING!\\]** [`cli`] [`app`] Fix it. "
            "[See details](CHANGELOG-DETAILS.md#1-breaking-cli-app-fix-it)\n"
            "2. [`api`] Summary. [See details](CHANGELOG-DETAILS.md#2-api-summary)\n",
        )

    def test_summary_leaves_out_bodies(self) -> None:
        text = "# 0.1.0 (Unreleased)\n\n## Bugfix\n\n### 1. Summary\n\nA body.\n"
        summary = Document.parse(text).render_summary("details.md")
        self.assertIn("1. Summary. [See details](details.md#1-summary)", summary)
        self.assertNotIn("A body.", summary)

    def test_repeated_heading_gets_a_suffix(self) -> None:
        text = (
            "# 0.1.0 (Unreleased)\n\n## Bugfix\n\n### 1. Same\n\n"
            "## Feature\n\n### 1. Same\n"
        )
        summary = Document.parse(text).render_summary("details.md")
        self.assertIn("details.md#1-same)", summary)
        self.assertIn("details.md#1-same-1)", summary)

    def test_anchor_drops_punctuation_and_lowercases(self) -> None:
        self.assertEqual(
            mod.slug("1. **\\[BREAKING!\\]** [`app`] It's [done]."),
            "1-breaking-app-its-done",
        )


class KacDocumentTests(unittest.TestCase):
    def test_an_entry_creates_header_unreleased_and_category(self) -> None:
        doc = kac.Document.parse("")
        doc.add_entry(None, kac.Category("added"), kac.Entry("Add a flag", []))
        self.assertEqual(
            doc.render(),
            "# Changelog\n\n"
            "All notable changes to this project will be documented in this file.\n\n"
            "## [Unreleased]\n\n### Added\n\n- Add a flag\n",
        )

    def test_categories_are_rendered_in_keep_a_changelog_order(self) -> None:
        doc = kac.Document.parse("## [Unreleased]\n\n### Fixed\n\n- Fix.\n")
        doc.add_entry(None, kac.Category("added"), kac.Entry("Add.", []))
        doc.add_entry(None, kac.Category("security"), kac.Entry("Secure.", []))
        rendered = doc.render()
        self.assertLess(rendered.index("### Added"), rendered.index("### Fixed"))
        self.assertLess(rendered.index("### Fixed"), rendered.index("### Security"))

    def test_body_is_rendered_indented_and_read_back(self) -> None:
        doc = kac.Document.parse("")
        doc.add_entry(
            None,
            kac.Category("fixed"),
            kac.Entry("Fix it", ["The body.", "", "Second paragraph."]),
        )
        rendered = doc.render()
        self.assertIn("- Fix it\n\n  The body.\n\n  Second paragraph.", rendered)
        reparsed = kac.Document.parse(rendered)
        body = kac.VersionBody.parse(reparsed.versions[0].body, 2)
        entry = body.categories[0].entries[0]
        self.assertEqual(entry.body, ["The body.", "", "Second paragraph."])
        self.assertEqual(reparsed.render(), rendered)

    def test_archive_renames_unreleased_to_version_and_date(self) -> None:
        doc = kac.Document.parse("## [Unreleased]\n\n### Fixed\n\n- Fix.\n")
        self.assertEqual(doc.archive_newest("2026-12-18", "0.2.0"), "0.2.0")
        self.assertEqual(
            doc.render(),
            "## [0.2.0] - 2026-12-18\n\n### Fixed\n\n- Fix.\n",
        )

    def test_archive_refuses_missing_version_and_archived_version(self) -> None:
        doc = kac.Document.parse("## [Unreleased]\n\n### Fixed\n\n- Fix.\n")
        with self.assertRaises(kac.ChangelogError) as raised:
            doc.archive_newest("2026-12-18", None)
        self.assertIn("states no version", str(raised.exception))

        text = (
            "## [Unreleased]\n\n### Added\n\n- New.\n\n"
            "## [0.2.0] - 2026-01-01\n\n### Added\n\n- Old.\n"
        )
        doc = kac.Document.parse(text)
        with self.assertRaises(kac.ChangelogError) as raised:
            doc.archive_newest("2026-12-18", "0.2.0")
        self.assertIn("already archived", str(raised.exception))

        doc = kac.Document.parse("## [0.1.0] - 2026-01-01\n")
        with self.assertRaises(kac.ChangelogError) as raised:
            doc.archive_newest("2026-12-18", "0.2.0")
        self.assertIn("no `[Unreleased]` section", str(raised.exception))

    def test_normalize_merges_sections_and_duplicate_entries(self) -> None:
        text = (
            "## [Unreleased]\n\n### Fixed\n\n- Same\n\n  Body one.\n\n"
            "### Fixed\n\n- Same\n\n  Body two.\n\n### Added\n\n- New\n"
        )
        doc = kac.Document.parse(text)
        doc.normalize()
        self.assertEqual(
            doc.render(),
            "## [Unreleased]\n\n### Added\n\n- New\n\n### Fixed\n\n"
            "- Same\n\n  Body one.\n\n  Body two.\n",
        )

    def test_trailing_link_definitions_are_preserved(self) -> None:
        text = (
            "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- New.\n\n"
            "## [0.1.0] - 2026-01-01\n\n### Added\n\n- Old.\n\n"
            "[Unreleased]: https://example.com/compare/v0.1.0...HEAD\n"
        )
        doc = kac.Document.parse(text)
        doc.add_entry(None, kac.Category("fixed"), kac.Entry("Fix.", []))
        rendered = doc.render()
        self.assertIn("- New.", rendered)
        self.assertIn("- Fix.", rendered)
        self.assertIn("[Unreleased]: https://example.com/compare/v0.1.0...HEAD", rendered)

    def test_invalid_version_headings_are_not_versions(self) -> None:
        for line in (
            "## Unreleased",
            "## [Unreleased] - 2026-01-01",
            "## [1.0.0]",
            "## [1.0.0] - soon",
            "  ## [Unreleased]",
        ):
            with self.subTest(line=line):
                self.assertIsNone(kac.version_heading(line))
        self.assertEqual(kac.version_heading("## [Unreleased]"), (2, "Unreleased", "Unreleased"))
        self.assertEqual(kac.version_heading("## [1.0.0] - 2026-01-02"), (2, "1.0.0", "2026-01-02"))


class ConflictTests(unittest.TestCase):
    def test_text_without_conflicts_is_unchanged(self) -> None:
        result = front.resolve_conflicts("# Changelog\n\ntext\n")
        self.assertEqual(result.text, "# Changelog\n\ntext\n")
        self.assertEqual(result.conflicts, 0)

    def test_both_sides_are_kept(self) -> None:
        text = (
            "before\n<<<<<<< HEAD\n### 1. ours\nours body\n=======\n"
            "### 1. theirs\ntheirs body\n>>>>>>> branch\nafter\n"
        )
        result = front.resolve_conflicts(text)
        self.assertEqual(result.conflicts, 1)
        self.assertEqual(
            result.text,
            "before\n### 1. ours\nours body\n### 1. theirs\ntheirs body\nafter\n",
        )

    def test_diff3_base_is_discarded(self) -> None:
        text = "<<<<<<< HEAD\nours\n||||||| base\nbase\n=======\ntheirs\n>>>>>>> branch\n"
        result = front.resolve_conflicts(text)
        self.assertEqual(result.conflicts, 1)
        self.assertEqual(result.text, "ours\ntheirs\n")

    def test_two_conflicts_are_resolved(self) -> None:
        text = (
            "<<<<<<< HEAD\na\n=======\nb\n>>>>>>> one\nmiddle\n"
            "<<<<<<< HEAD\nc\n=======\nd\n>>>>>>> two\n"
        )
        result = front.resolve_conflicts(text)
        self.assertEqual(result.conflicts, 2)
        self.assertEqual(result.text, "a\nb\nmiddle\nc\nd\n")

    def test_malformed_conflicts_are_refused(self) -> None:
        for bad in (
            "<<<<<<< HEAD\nours\n",
            "ours\n=======\ntheirs\n",
            "<<<<<<< HEAD\nours\n>>>>>>> branch\n",
        ):
            with self.assertRaises(front.ChangelogError):
                front.resolve_conflicts(bad)


class DraftTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def read(self, name: str, text: str):
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return mod.read_draft(path)

    def test_draft_states_category_scopes_and_breaking(self) -> None:
        category, parsed = self.read(
            "stated.md",
            '---\nsummary: Fix the blocking read\ncategory: bugfix\n'
            'scope: ["cli", "app"]\nbreaking: true\n---\n\nThe body.\n',
        )
        self.assertEqual(category.heading, "Bugfix")
        self.assertTrue(parsed.breaking)
        self.assertEqual(parsed.scopes, ["cli", "app"])
        self.assertEqual(parsed.summary, "Fix the blocking read")
        self.assertEqual(parsed.body, ["The body."])

    def test_scope_may_be_one_string_or_left_out(self) -> None:
        _, one = self.read("one.md", "---\nsummary: S\ncategory: feature\nscope: cli\n---\n")
        _, none = self.read("none.md", "---\nsummary: S\ncategory: feature\n---\n")
        self.assertEqual(one.scopes, ["cli"])
        self.assertEqual(none.scopes, [])

    def test_folded_summary_becomes_one_line(self) -> None:
        _, parsed = self.read("folded.md", "---\nsummary: first\n  second\ncategory: bugfix\n---\n")
        self.assertEqual(parsed.summary, "first second")

    def test_invalid_drafts_are_refused(self) -> None:
        cases = [
            ("empty", ""),
            ("bare", "no front matter\n"),
            ("unclosed", "---\nsummary: S\ncategory: bugfix\n"),
            ("summary", "---\ncategory: bugfix\n---\n"),
            ("category", "---\nsummary: S\ncategory: nope\n---\n"),
            ("scope", '---\nsummary: S\ncategory: bugfix\nscope: ["a b"]\n---\n'),
            ("unknown", "---\nsummary: S\ncategory: bugfix\nbreking: true\n---\n"),
            ("breaking-category", "---\nsummary: S\ncategory: breaking-bugfix\nbreaking: true\n---\n"),
        ]
        for name, text in cases:
            with self.subTest(name=name):
                with self.assertRaises(mod.ChangelogError):
                    self.read(f"{name}.md", text)

    def test_breaking_is_a_flag(self) -> None:
        category, parsed = self.read(
            "flag.md",
            "---\nsummary: S\ncategory: optimized\nbreaking: true\n---\n",
        )
        self.assertEqual(category.heading, "Optimized")
        self.assertTrue(parsed.breaking)


class KacDraftTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def read(self, name: str, text: str):
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return kac.read_draft(path)

    def test_draft_states_summary_category_and_body(self) -> None:
        category, parsed = self.read(
            "stated.md",
            "---\nsummary: Fix the blocking read\ncategory: fixed\n---\n\nThe body.\n",
        )
        self.assertEqual(category.heading, "Fixed")
        self.assertEqual(parsed.summary, "Fix the blocking read")
        self.assertEqual(parsed.body, ["The body."])

    def test_folded_summary_becomes_one_line(self) -> None:
        _, parsed = self.read("folded.md", "---\nsummary: first\n  second\ncategory: fixed\n---\n")
        self.assertEqual(parsed.summary, "first second")

    def test_invalid_drafts_are_refused(self) -> None:
        cases = [
            ("empty", ""),
            ("summary", "---\ncategory: fixed\n---\n"),
            ("category", "---\nsummary: S\ncategory: bugfix\n---\n"),
            ("scope", '---\nsummary: S\ncategory: fixed\nscope: ["cli"]\n---\n'),
            ("breaking", "---\nsummary: S\ncategory: fixed\nbreaking: true\n---\n"),
        ]
        for name, text in cases:
            with self.subTest(name=name):
                with self.assertRaises(kac.ChangelogError):
                    self.read(f"{name}.md", text)


class VersionValidationTests(unittest.TestCase):
    def test_valid_versions(self) -> None:
        for value in (
            "0.1.0",
            "1.2.3",
            "10.20.30",
            "0.0.0",
            "1.0.0-alpha",
            "1.0.0-alpha.1",
            "1.0.0+build.7",
            "1.0.0-rc.1+build",
        ):
            with self.subTest(value=value):
                front.validate_version(value)

    def test_invalid_versions(self) -> None:
        for value in (
            "",
            "1",
            "1.2",
            "1.2.3.4",
            "1..3",
            "a.b.c",
            "1.2.x",
            "01.2.3",
            "1.2.3 ",
            "1.2.3\n",
            '1.2.3"',
            "1.2.3\\",
            "1.2.3-",
            "1.2.3-rc_1",
        ):
            with self.subTest(value=value):
                with self.assertRaises(front.ChangelogError):
                    front.validate_version(value)


class GitChangedTests(unittest.TestCase):
    def test_porcelain_matching(self) -> None:
        rewritten = ["CHANGELOG.md", "CHANGELOG-DETAILS.md"]
        self.assertEqual(front.changed_lines("", rewritten), [])
        self.assertEqual(front.changed_lines(" M CHANGELOG.md\n", rewritten), [" M CHANGELOG.md"])
        self.assertEqual(
            front.changed_lines("?? CHANGELOG-DETAILS.md\n", rewritten),
            ["?? CHANGELOG-DETAILS.md"],
        )
        self.assertEqual(front.changed_lines(" M README.md\n?? src/main.rs\n", rewritten), [])
        self.assertEqual(front.changed_lines(" M OLD-CHANGELOG.md\n", rewritten), [])
        self.assertEqual(
            len(front.changed_lines("R  CHANGELOG-DETAILS.md -> OLD.md\n", rewritten)),
            1,
        )


if __name__ == "__main__":
    unittest.main()
