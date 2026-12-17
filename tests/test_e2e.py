from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "skill"
INSTALL_SH = ROOT / "install.sh"
INSTALL_PS1 = ROOT / "install.ps1"
POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")

DRAFT_OK = """---
summary: Fix the blocking read in sync
category: bugfix
scope: ["app", "cli", "sync"]
breaking: false
---

The `sync` command no longer blocks.
"""

DRAFT_FEATURE = """---
summary: Add export flag
category: feature
scope: ["app", "cli"]
breaking: false
---

Adds an export flag.
"""

KAC_DRAFT_ADDED = """---
summary: Add export flag
category: added
---
"""

KAC_DRAFT_FIXED = """---
summary: Fix the blocking read in sync
category: fixed
---
"""

INTEGRATED_VERSION = """from pathlib import Path

VERSION_FILES = ("VERSION",)


def get_version(root: Path):
    path = root / "VERSION"
    return path.read_text(encoding="utf-8").strip() if path.exists() else None


def set_version(root: Path, version: str) -> None:
    (root / "VERSION").write_bytes((version + "\\n").encode("utf-8"))
"""


def write_text(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))


def read_text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def run_cli(
    args: list[str],
    cwd: Path,
    script: Path,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {result.stderr}")
    return result


def init_repo(path: Path) -> None:
    git(path, "init", "-q")
    git(path, "config", "user.email", "test@example.com")
    git(path, "config", "user.name", "Test")


def commit_all(path: Path, message: str) -> None:
    git(path, "add", "-A")
    git(path, "commit", "-qm", message)


def copy_tool(base: Path, backend: str = "cl-default.py", name: str = "tool") -> Path:
    tool = base / name
    shutil.copytree(SKILL_DIR, tool)
    for path in (tool / "scripts").glob("cl-*.py"):
        if path.name != backend:
            path.unlink()
    return tool


class ToolCase(unittest.TestCase):
    backend = "cl-default.py"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.root = base / "repo"
        self.root.mkdir()
        init_repo(self.root)
        self.tool = copy_tool(base, self.backend)
        self.script = self.tool / "scripts" / "changelog.py"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return run_cli(args, self.root, script=self.script)


class CliTests(ToolCase):
    def test_help_and_unknown_commands(self) -> None:
        no_args = self.cli([])
        self.assertEqual(no_args.returncode, 1)
        self.assertIn("USAGE:", no_args.stdout)

        help_page = self.cli(["--help"])
        self.assertEqual(help_page.returncode, 0)
        self.assertIn("COMMANDS:", help_page.stdout)

        unknown = self.cli(["nope"])
        self.assertEqual(unknown.returncode, 2)
        self.assertIn("no such command: nope", unknown.stdout)

        extra = self.cli(["write-reset", "extra"])
        self.assertEqual(extra.returncode, 1)
        self.assertIn("does not take extra", extra.stderr)

    def test_get_version_and_set_version_stub(self) -> None:
        inside = self.cli(["get-version"])
        self.assertEqual(inside.returncode, 0)
        self.assertEqual(inside.stdout.strip(), "0.1.0")

        with tempfile.TemporaryDirectory() as outside_dir:
            outside = run_cli(["get-version"], Path(outside_dir), script=self.script)
        self.assertEqual(outside.returncode, 10)
        self.assertEqual(outside.stdout, "")

        tmp_version = Path(tempfile.gettempdir()) / "changelog-skill-version.tmp"
        tmp_version.unlink(missing_ok=True)
        try:
            set_result = self.cli(["set-version", "0.2.0"])
            self.assertEqual(set_result.returncode, 0, set_result.stderr)
            self.assertIn("version = 0.2.0", set_result.stderr)
            self.assertEqual(read_text(tmp_version), "0.2.0\n")
        finally:
            tmp_version.unlink(missing_ok=True)

        invalid = self.cli(["set-version", "nope"])
        self.assertEqual(invalid.returncode, 1)
        self.assertIn("is not a version", invalid.stderr)

        missing = self.cli(["set-version"])
        self.assertEqual(missing.returncode, 1)
        self.assertIn("needs a version", missing.stderr)

    def test_write_reset_write_and_summary(self) -> None:
        reset = self.cli(["write-reset"])
        self.assertEqual(reset.returncode, 0, reset.stderr)
        draft = self.root / "__CHANGELOG_DRAFT.md"
        self.assertIn('summary: ""', read_text(draft))

        write_text(draft, DRAFT_OK)
        result = self.cli(["write"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("wrote `Fix the blocking read in sync` into 0.1.0 (Unreleased)", result.stderr)
        self.assertFalse(draft.exists())

        details = read_text(self.root / "CHANGELOG-DETAILS.md")
        self.assertEqual(
            details,
            "# 0.1.0 (Unreleased)\n\n## Bugfix\n\n"
            "### 1. [`app`] [`cli`] [`sync`] Fix the blocking read in sync\n\n"
            "The `sync` command no longer blocks.\n",
        )
        summary = read_text(self.root / "CHANGELOG.md")
        self.assertIn(
            "1. [`app`] [`cli`] [`sync`] Fix the blocking read in sync. "
            "[See details](CHANGELOG-DETAILS.md#1-app-cli-sync-fix-the-blocking-read-in-sync)",
            summary,
        )

        again = self.cli(["write"])
        self.assertEqual(again.returncode, 0)
        self.assertIn("no draft", again.stderr)

    def test_write_dirty_refusal_and_allow_dirty(self) -> None:
        self.cli(["write-reset"])
        write_text(self.root / "__CHANGELOG_DRAFT.md", DRAFT_OK)
        self.assertEqual(self.cli(["write"]).returncode, 0)
        commit_all(self.root, "first entry")

        self.cli(["write-reset"])
        write_text(self.root / "__CHANGELOG_DRAFT.md", DRAFT_FEATURE)
        with (self.root / "CHANGELOG-DETAILS.md").open("a", encoding="utf-8") as handle:
            handle.write("\nStray change.\n")

        refused = self.cli(["write"])
        self.assertEqual(refused.returncode, 1)
        self.assertIn("has changes in it", refused.stderr)
        self.assertIn("--allow-dirty", refused.stderr)

        allowed = self.cli(["write", "--allow-dirty"])
        self.assertEqual(allowed.returncode, 0, allowed.stderr)
        details = read_text(self.root / "CHANGELOG-DETAILS.md")
        self.assertIn("### 1. [`app`] [`cli`] [`sync`] Fix the blocking read in sync", details)
        self.assertIn("## Feature\n\n### 1. [`app`] [`cli`] Add export flag", details)
        self.assertTrue(details.index("## Bugfix") < details.index("## Feature"))

    def test_archive_and_archived_refusal(self) -> None:
        self.cli(["write-reset"])
        write_text(self.root / "__CHANGELOG_DRAFT.md", DRAFT_OK)
        self.assertEqual(self.cli(["write"]).returncode, 0)
        commit_all(self.root, "entry")

        archived = self.cli(["archive"])
        self.assertEqual(archived.returncode, 0, archived.stderr)
        self.assertRegex(archived.stderr.strip(), r"^archived 0\.1\.0 \(\d{4}-\d{2}-\d{2}\)$")
        details = read_text(self.root / "CHANGELOG-DETAILS.md")
        summary = read_text(self.root / "CHANGELOG.md")
        self.assertNotIn("(Unreleased)", details)
        self.assertRegex(details, r"# 0\.1\.0 \(\d{4}-\d{2}-\d{2}\)")
        self.assertNotIn("(Unreleased)", summary)
        commit_all(self.root, "archived")

        self.cli(["write-reset"])
        write_text(self.root / "__CHANGELOG_DRAFT.md", DRAFT_OK)
        refused = self.cli(["write"])
        self.assertEqual(refused.returncode, 1)
        self.assertIn("already archived", refused.stderr)

        no_open = self.cli(["archive"])
        self.assertEqual(no_open.returncode, 1)
        self.assertIn("no `(Unreleased)` section", no_open.stderr)

    def test_render_summary_after_hand_edit_and_missing_details(self) -> None:
        missing = self.cli(["render-summary"])
        self.assertEqual(missing.returncode, 1)
        self.assertIn("details are missing", missing.stderr)

        write_text(
            self.root / "CHANGELOG-DETAILS.md",
            "# 0.1.0 (Unreleased)\n\n## Bugfix\n\n### 1. [`cli`] First\n\nBody.\n",
        )
        rendered = self.cli(["render-summary"])
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        self.assertIn("rendered", rendered.stderr)
        summary = read_text(self.root / "CHANGELOG.md")
        self.assertIn("1. [`cli`] First. [See details](CHANGELOG-DETAILS.md#1-cli-first)", summary)

        again = self.cli(["render-summary"])
        self.assertEqual(again.returncode, 0)
        self.assertIn("already up to date", again.stderr)

    def test_solve_conflict(self) -> None:
        conflicted = (
            "# 0.1.0 (Unreleased)\n\n## Bugfix\n\n"
            "### 1. [`cli`] Ours\n\nOurs body.\n\n"
            "<<<<<<< HEAD\n"
            "### 2. [`cli`] Duplicate\n\nShared.\n"
            "=======\n"
            "### 2. [`cli`] Duplicate\n\nShared.\n\n"
            "### 3. [`api`] Theirs\n\nTheirs body.\n"
            ">>>>>>> feature\n"
        )
        write_text(self.root / "CHANGELOG-DETAILS.md", conflicted)

        solved = self.cli(["solve-conflict"])
        self.assertEqual(solved.returncode, 0, solved.stderr)
        self.assertIn("resolved 1 conflict in CHANGELOG-DETAILS.md", solved.stderr)
        self.assertIn("rendered CHANGELOG.md from CHANGELOG-DETAILS.md", solved.stderr)

        details = read_text(self.root / "CHANGELOG-DETAILS.md")
        self.assertNotIn("<<<<<<<", details)
        self.assertNotIn("=======", details)
        self.assertNotIn(">>>>>>>", details)
        self.assertEqual(details.count("### "), 3)
        self.assertIn("### 1. [`api`] Theirs", details)
        self.assertIn("### 2. [`cli`] Duplicate", details)
        self.assertIn("### 3. [`cli`] Ours", details)
        self.assertEqual(details.count("Duplicate"), 1)
        summary = read_text(self.root / "CHANGELOG.md")
        self.assertIn("CHANGELOG-DETAILS.md#1-api-theirs", summary)
        self.assertIn("CHANGELOG-DETAILS.md#2-cli-duplicate", summary)
        self.assertIn("CHANGELOG-DETAILS.md#3-cli-ours", summary)

        clean = self.cli(["solve-conflict"])
        self.assertEqual(clean.returncode, 0)
        self.assertIn("nothing to solve", clean.stderr)

    def test_archive_sorts_entries_and_summary_anchors(self) -> None:
        messy = (
            "# 0.1.0 (Unreleased)\n\n"
            "## Feature\n\n### 7. [`zeta`] Later feature\n\nFeature body.\n\n"
            "### 5. [`alpha`] Alpha thing\n\nAlpha body.\n\n"
            "### 8. **\\[BREAKING!\\]** [`ui`] Breaking feature\n\nBreaking feature body.\n\n"
            "### 2. Same title\n\nSame body.\n\n"
            "## Bugfix\n\n### 9. [`cli`] Normal fix\n\nFix body.\n\n"
            "### 3. **\\[BREAKING!\\]** [`api`] Breaking fix\n\nBreaking body.\n\n"
            "### 4. Same title\n\nSame body.\n"
        )
        write_text(self.root / "CHANGELOG-DETAILS.md", messy)
        commit_all(self.root, "messy details")

        archived = self.cli(["archive"])
        self.assertEqual(archived.returncode, 0, archived.stderr)
        details = read_text(self.root / "CHANGELOG-DETAILS.md")
        details = re.sub(r"# 0\.1\.0 \(\d{4}-\d{2}-\d{2}\)", "# 0.1.0 (DATE)", details)
        self.assertEqual(
            details,
            "# 0.1.0 (DATE)\n\n"
            "## Bugfix\n\n"
            "### 1. **\\[BREAKING!\\]** [`api`] Breaking fix\n\nBreaking body.\n\n"
            "### 2. Same title\n\nSame body.\n\n"
            "### 3. [`cli`] Normal fix\n\nFix body.\n\n"
            "## Feature\n\n"
            "### 1. **\\[BREAKING!\\]** [`ui`] Breaking feature\n\nBreaking feature body.\n\n"
            "### 2. Same title\n\nSame body.\n\n"
            "### 3. [`alpha`] Alpha thing\n\nAlpha body.\n\n"
            "### 4. [`zeta`] Later feature\n\nFeature body.\n",
        )
        summary = read_text(self.root / "CHANGELOG.md")
        self.assertIn("1. **\\[BREAKING!\\]** [`api`] Breaking fix.", summary)
        self.assertIn("CHANGELOG-DETAILS.md#1-breaking-api-breaking-fix", summary)
        self.assertIn("CHANGELOG-DETAILS.md#2-same-title", summary)
        self.assertIn("CHANGELOG-DETAILS.md#2-same-title-1", summary)
        self.assertIn("4. [`zeta`] Later feature.", summary)

    def test_version_hook_integration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            tool = copy_tool(base)
            write_text(tool / "scripts" / "version.py", INTEGRATED_VERSION)

            repo = base / "repo"
            repo.mkdir()
            init_repo(repo)
            write_text(repo / "VERSION", "0.4.0\n")
            commit_all(repo, "init")

            script = tool / "scripts" / "changelog.py"
            version = run_cli(["get-version"], repo, script=script)
            self.assertEqual(version.returncode, 0)
            self.assertEqual(version.stdout.strip(), "0.4.0")

            run_cli(["write-reset"], repo, script=script)
            write_text(repo / "__CHANGELOG_DRAFT.md", DRAFT_OK)
            wrote = run_cli(["write"], repo, script=script)
            self.assertEqual(wrote.returncode, 0, wrote.stderr)
            self.assertIn("0.4.0 (Unreleased)", wrote.stderr)

            write_text(repo / "VERSION", "9.9.9\n")
            refused = run_cli(["set-version", "0.5.0"], repo, script=script)
            self.assertEqual(refused.returncode, 1)
            self.assertIn("has changes in it", refused.stderr)

            allowed = run_cli(["set-version", "0.5.0", "--allow-dirty"], repo, script=script)
            self.assertEqual(allowed.returncode, 0, allowed.stderr)
            self.assertEqual(read_text(repo / "VERSION"), "0.5.0\n")

    def test_config_controls_file_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            tool = copy_tool(base)
            config_path = tool / "scripts" / "config.py"
            config_text = read_text(config_path)
            config_text = config_text.replace(
                'DETAILS = "CHANGELOG-DETAILS.md"', 'DETAILS = "docs/NOTES.md"'
            ).replace(
                'CHANGELOG = "CHANGELOG.md"', 'CHANGELOG = "docs/NOTES-SUMMARY.md"'
            )
            write_text(config_path, config_text)

            repo = base / "repo"
            repo.mkdir()
            init_repo(repo)
            script = tool / "scripts" / "changelog.py"

            help_page = run_cli(["--help"], repo, script=script)
            self.assertEqual(help_page.returncode, 0)
            self.assertIn("docs/NOTES.md", help_page.stdout)

            run_cli(["write-reset"], repo, script=script)
            write_text(repo / "__CHANGELOG_DRAFT.md", DRAFT_OK)
            wrote = run_cli(["write"], repo, script=script)
            self.assertEqual(wrote.returncode, 0, wrote.stderr)
            self.assertTrue((repo / "docs" / "NOTES.md").is_file())
            self.assertTrue((repo / "docs" / "NOTES-SUMMARY.md").is_file())
            self.assertFalse((repo / "CHANGELOG-DETAILS.md").exists())
            self.assertFalse((repo / "CHANGELOG.md").exists())
            summary = read_text(repo / "docs" / "NOTES-SUMMARY.md")
            self.assertIn("docs/NOTES.md#1-app-cli-sync-fix-the-blocking-read-in-sync", summary)

    def test_write_without_version_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            tool = copy_tool(base)
            write_text(
                tool / "scripts" / "version.py",
                "def get_version(root):\n    return None\n\ndef set_version(root, version):\n    pass\n",
            )
            repo = base / "repo"
            repo.mkdir()
            init_repo(repo)
            script = tool / "scripts" / "changelog.py"
            run_cli(["write-reset"], repo, script=script)
            write_text(repo / "__CHANGELOG_DRAFT.md", DRAFT_OK)
            result = run_cli(["write"], repo, script=script)
            self.assertEqual(result.returncode, 1)
            self.assertIn("states no version", result.stderr)


class KacCliTests(ToolCase):
    backend = "cl-kac.py"

    def test_help_and_write_reset_template(self) -> None:
        help_page = self.cli(["--help"])
        self.assertEqual(help_page.returncode, 0)
        self.assertIn("Keep a Changelog", help_page.stdout)
        self.assertIn("COMMANDS:", help_page.stdout)
        self.assertIn("CHANGELOG.md", help_page.stdout)

        reset = self.cli(["write-reset"])
        self.assertEqual(reset.returncode, 0, reset.stderr)
        draft = self.root / "__CHANGELOG_DRAFT.md"
        template = read_text(draft)
        self.assertIn("category: added", template)
        self.assertIn("added | changed | deprecated | removed | fixed | security", template)

    def test_write_and_archive_flow(self) -> None:
        self.cli(["write-reset"])
        write_text(self.root / "__CHANGELOG_DRAFT.md", KAC_DRAFT_ADDED)
        wrote = self.cli(["write"])
        self.assertEqual(wrote.returncode, 0, wrote.stderr)
        self.assertIn("wrote `Add export flag` into Unreleased", wrote.stderr)
        self.assertFalse((self.root / "__CHANGELOG_DRAFT.md").exists())
        changelog = read_text(self.root / "CHANGELOG.md")
        self.assertEqual(
            changelog,
            "# Changelog\n\n"
            "All notable changes to this project will be documented in this file.\n\n"
            "## [Unreleased]\n\n### Added\n\n- Add export flag\n",
        )
        commit_all(self.root, "first entry")

        self.cli(["write-reset"])
        write_text(self.root / "__CHANGELOG_DRAFT.md", KAC_DRAFT_FIXED)
        wrote_fixed = self.cli(["write"])
        self.assertEqual(wrote_fixed.returncode, 0, wrote_fixed.stderr)
        changelog = read_text(self.root / "CHANGELOG.md")
        self.assertLess(changelog.index("### Added"), changelog.index("### Fixed"))
        self.assertIn("- Fix the blocking read in sync", changelog)
        commit_all(self.root, "second entry")

        archived = self.cli(["archive"])
        self.assertEqual(archived.returncode, 0, archived.stderr)
        self.assertRegex(archived.stderr.strip(), r"^archived 0\.1\.0 \(\d{4}-\d{2}-\d{2}\)$")
        changelog = read_text(self.root / "CHANGELOG.md")
        self.assertNotIn("[Unreleased]", changelog)
        self.assertRegex(changelog, r"## \[0\.1\.0\] - \d{4}-\d{2}-\d{2}")
        commit_all(self.root, "archived")

        no_open = self.cli(["archive"])
        self.assertEqual(no_open.returncode, 1)
        self.assertIn("no `[Unreleased]` section", no_open.stderr)

        self.cli(["write-reset"])
        write_text(self.root / "__CHANGELOG_DRAFT.md", KAC_DRAFT_ADDED)
        wrote_next = self.cli(["write"])
        self.assertEqual(wrote_next.returncode, 0, wrote_next.stderr)
        changelog = read_text(self.root / "CHANGELOG.md")
        self.assertLess(changelog.index("## [Unreleased]"), changelog.index("## [0.1.0]"))
        commit_all(self.root, "next unreleased")

        already = self.cli(["archive"])
        self.assertEqual(already.returncode, 1)
        self.assertIn("already archived", already.stderr)

    def test_write_refuses_entry_details(self) -> None:
        self.cli(["write-reset"])
        write_text(
            self.root / "__CHANGELOG_DRAFT.md",
            "---\nsummary: Add export flag\ncategory: added\n---\n\nAdds an export flag.\n",
        )
        refused = self.cli(["write"])
        self.assertEqual(refused.returncode, 1)
        self.assertIn("no entry details", refused.stderr)
        self.assertFalse((self.root / "CHANGELOG.md").exists())

    def test_dirty_refusal_and_allow_dirty(self) -> None:
        self.cli(["write-reset"])
        write_text(self.root / "__CHANGELOG_DRAFT.md", KAC_DRAFT_ADDED)
        self.assertEqual(self.cli(["write"]).returncode, 0)
        commit_all(self.root, "first entry")

        with (self.root / "CHANGELOG.md").open("a", encoding="utf-8") as handle:
            handle.write("\nStray change.\n")
        self.cli(["write-reset"])
        write_text(self.root / "__CHANGELOG_DRAFT.md", KAC_DRAFT_FIXED)

        refused = self.cli(["write"])
        self.assertEqual(refused.returncode, 1)
        self.assertIn("has changes in it", refused.stderr)

        allowed = self.cli(["write", "--allow-dirty"])
        self.assertEqual(allowed.returncode, 0, allowed.stderr)
        changelog = read_text(self.root / "CHANGELOG.md")
        self.assertIn("- Fix the blocking read in sync", changelog)

    def test_write_needs_no_version_but_archive_does(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            tool = copy_tool(base, "cl-kac.py")
            write_text(
                tool / "scripts" / "version.py",
                "def get_version(root):\n    return None\n\ndef set_version(root, version):\n    pass\n",
            )
            repo = base / "repo"
            repo.mkdir()
            init_repo(repo)
            script = tool / "scripts" / "changelog.py"
            run_cli(["write-reset"], repo, script=script)
            write_text(repo / "__CHANGELOG_DRAFT.md", KAC_DRAFT_ADDED)
            wrote = run_cli(["write"], repo, script=script)
            self.assertEqual(wrote.returncode, 0, wrote.stderr)
            commit_all(repo, "entry")
            archived = run_cli(["archive"], repo, script=script)
            self.assertEqual(archived.returncode, 1)
            self.assertIn("states no version", archived.stderr)

    def test_render_summary_normalizes_single_file(self) -> None:
        write_text(
            self.root / "CHANGELOG.md",
            "## [Unreleased]\n\n### Fixed\n\n- First fix.\n\n"
            "### Fixed\n\n- Second fix.\n\n### Added\n\n- New thing.\n",
        )
        rendered = self.cli(["render-summary"])
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        self.assertIn("rendered", rendered.stderr)
        changelog = read_text(self.root / "CHANGELOG.md")
        self.assertLess(changelog.index("### Added"), changelog.index("### Fixed"))
        self.assertEqual(changelog.count("### Fixed"), 1)
        self.assertIn("- First fix.\n- Second fix.", changelog)

        again = self.cli(["render-summary"])
        self.assertEqual(again.returncode, 0)
        self.assertIn("already up to date", again.stderr)

    def test_render_summary_missing_changelog(self) -> None:
        missing = self.cli(["render-summary"])
        self.assertEqual(missing.returncode, 1)
        self.assertIn("the changelog is missing", missing.stderr)

    def test_solve_conflict_in_changelog(self) -> None:
        conflicted = (
            "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- Ours addition.\n\n"
            "<<<<<<< HEAD\n- Shared addition.\n=======\n"
            "- Shared addition.\n- Theirs addition.\n>>>>>>> feature\n"
        )
        write_text(self.root / "CHANGELOG.md", conflicted)

        solved = self.cli(["solve-conflict"])
        self.assertEqual(solved.returncode, 0, solved.stderr)
        self.assertIn("resolved 1 conflict in CHANGELOG.md", solved.stderr)

        changelog = read_text(self.root / "CHANGELOG.md")
        self.assertNotIn("<<<<<<<", changelog)
        self.assertNotIn(">>>>>>>", changelog)
        self.assertEqual(changelog.count("Shared addition."), 1)
        self.assertIn("- Ours addition.", changelog)
        self.assertIn("- Theirs addition.", changelog)

        clean = self.cli(["solve-conflict"])
        self.assertEqual(clean.returncode, 0)
        self.assertIn("nothing to solve", clean.stderr)

    def test_config_controls_kac_file_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            tool = copy_tool(base, "cl-kac.py")
            config_path = tool / "scripts" / "config.py"
            config_text = read_text(config_path)
            config_text = config_text.replace(
                'CHANGELOG = "CHANGELOG.md"', 'CHANGELOG = "docs/CHANGES.md"'
            )
            write_text(config_path, config_text)

            repo = base / "repo"
            repo.mkdir()
            init_repo(repo)
            script = tool / "scripts" / "changelog.py"

            help_page = run_cli(["--help"], repo, script=script)
            self.assertEqual(help_page.returncode, 0)
            self.assertIn("docs/CHANGES.md", help_page.stdout)

            run_cli(["write-reset"], repo, script=script)
            write_text(repo / "__CHANGELOG_DRAFT.md", KAC_DRAFT_ADDED)
            wrote = run_cli(["write"], repo, script=script)
            self.assertEqual(wrote.returncode, 0, wrote.stderr)
            self.assertTrue((repo / "docs" / "CHANGES.md").is_file())
            self.assertFalse((repo / "CHANGELOG.md").exists())

    def test_missing_or_multiple_backends_are_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "repo"
            repo.mkdir()
            init_repo(repo)
            raw = base / "raw-tool"
            shutil.copytree(SKILL_DIR, raw)
            script = raw / "scripts" / "changelog.py"

            multiple = run_cli(["--help"], repo, script=script)
            self.assertEqual(multiple.returncode, 1)
            self.assertIn("multiple changelog backends", multiple.stderr)

            for path in (raw / "scripts").glob("cl-*.py"):
                path.unlink()
            missing = run_cli(["--help"], repo, script=script)
            self.assertEqual(missing.returncode, 1)
            self.assertIn("no changelog backend", missing.stderr)


@unittest.skipIf(os.name == "nt", "install.sh requires a POSIX shell")
class InstallerTests(unittest.TestCase):
    def test_install_sh_installs_into_cwd_and_excludes_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            result = subprocess.run(
                ["sh", str(INSTALL_SH), "--yes"],
                cwd=project,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            dest = project / ".agents" / "skills" / "changelog-entry"
            self.assertTrue((dest / "SKILL.md").is_file())
            self.assertTrue((dest / "scripts" / "changelog.py").is_file())
            self.assertTrue((dest / "scripts" / "cl-default.py").is_file())
            self.assertTrue((dest / "scripts" / "cl-kac.py").is_file())
            self.assertFalse((dest / "scripts" / "document.py").exists())
            self.assertTrue((dest / "scripts" / "draft.py").is_file())
            self.assertTrue((dest / "scripts" / "conflict.py").is_file())
            self.assertTrue((dest / "scripts" / "errors.py").is_file())
            self.assertTrue((dest / "scripts" / "util.py").is_file())
            self.assertTrue((dest / "scripts" / "config.py").is_file())
            self.assertTrue((dest / "scripts" / "version.py").is_file())
            self.assertTrue((dest / "LICENSE").is_file())
            self.assertTrue((dest / "README.md").is_file())
            self.assertTrue((dest / "scripts" / ".gitignore").is_file())
            self.assertIn("__pycache__/", read_text(dest / "scripts" / ".gitignore"))
            self.assertIn("*.pyc", read_text(dest / "scripts" / ".gitignore"))
            self.assertEqual(read_text(dest / "LICENSE"), read_text(ROOT / "LICENSE"))
            self.assertEqual(read_text(dest / "README.md"), read_text(ROOT / "README.md"))
            self.assertFalse((dest / "tests").exists())
            self.assertFalse((dest / "install.sh").exists())

            both_help = subprocess.run(
                [sys.executable, str(dest / "scripts" / "changelog.py"), "--help"],
                cwd=project,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
                check=False,
            )
            self.assertEqual(both_help.returncode, 1)
            self.assertIn("multiple changelog backends", both_help.stderr)

            (dest / "scripts" / "cl-kac.py").unlink()
            help_page = subprocess.run(
                [sys.executable, str(dest / "scripts" / "changelog.py"), "--help"],
                cwd=project,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
                check=False,
            )
            self.assertEqual(help_page.returncode, 0)
            self.assertIn("COMMANDS:", help_page.stdout)

            (dest / "scripts" / "changelog.py").write_text("stale", encoding="utf-8")
            (dest / "scripts" / "config.py").write_text("# custom config\n", encoding="utf-8")
            (dest / "scripts" / "version.py").write_text("# custom version\n", encoding="utf-8")
            (dest / "README.md").write_text("stale readme", encoding="utf-8")
            (dest / "LICENSE").write_text("stale license", encoding="utf-8")
            update = subprocess.run(
                ["sh", str(INSTALL_SH), "--yes"],
                cwd=project,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
                check=False,
            )
            self.assertEqual(update.returncode, 0, update.stderr)
            self.assertIn("fixed files only", update.stdout)
            self.assertEqual(
                read_text(dest / "scripts" / "changelog.py"),
                read_text(SKILL_DIR / "scripts" / "changelog.py"),
            )
            self.assertEqual(
                read_text(dest / "scripts" / "cl-default.py"),
                read_text(SKILL_DIR / "scripts" / "cl-default.py"),
            )
            self.assertFalse((dest / "scripts" / "cl-kac.py").exists())
            self.assertEqual(read_text(dest / "scripts" / "config.py"), "# custom config\n")
            self.assertEqual(read_text(dest / "scripts" / "version.py"), "# custom version\n")
            self.assertEqual(read_text(dest / "README.md"), read_text(ROOT / "README.md"))
            self.assertEqual(read_text(dest / "LICENSE"), read_text(ROOT / "LICENSE"))
            self.assertIn("TEMPLATE NOTICE", read_text(dest / "SKILL.md"))

    def test_install_sh_update_keeps_notice_deleted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            first = subprocess.run(
                ["sh", str(INSTALL_SH), "--yes"],
                cwd=project,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
                check=False,
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            dest = project / ".agents" / "skills" / "changelog-entry"
            skill_path = dest / "SKILL.md"
            installed = read_text(skill_path)
            start = installed.index("<!-- TEMPLATE NOTICE")
            end = installed.index("-->", start) + len("-->")
            stripped = installed[:start] + installed[end:]
            stripped = re.sub(
                r"<!-- TEMPLATE USERS.*?-->",
                "Application teams that embed the CLI and care about release stability.",
                stripped,
            )
            write_text(skill_path, stripped)
            (dest / "scripts" / "config.py").write_text("# custom config\n", encoding="utf-8")

            update = subprocess.run(
                ["sh", str(INSTALL_SH), "--yes"],
                cwd=project,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
                check=False,
            )
            self.assertEqual(update.returncode, 0, update.stderr)
            updated = read_text(skill_path)
            self.assertNotIn("TEMPLATE NOTICE", updated)
            self.assertNotIn("TEMPLATE USERS", updated)
            self.assertIn(
                "Application teams that embed the CLI and care about release stability.",
                updated,
            )
            self.assertTrue(updated.startswith("---\n"))
            self.assertIn("# Writing a Changelog Entry", updated)
            self.assertEqual(read_text(dest / "scripts" / "config.py"), "# custom config\n")

    def test_install_sh_update_keeps_chosen_kac_backend(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            first = subprocess.run(
                ["sh", str(INSTALL_SH), "--yes"],
                cwd=project,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
                check=False,
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            dest = project / ".agents" / "skills" / "changelog-entry"
            (dest / "scripts" / "cl-default.py").unlink()
            (dest / "scripts" / "cl-kac.py").write_text("stale", encoding="utf-8")

            update = subprocess.run(
                ["sh", str(INSTALL_SH), "--yes"],
                cwd=project,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
                check=False,
            )
            self.assertEqual(update.returncode, 0, update.stderr)
            self.assertFalse((dest / "scripts" / "cl-default.py").exists())
            self.assertEqual(
                read_text(dest / "scripts" / "cl-kac.py"),
                read_text(SKILL_DIR / "scripts" / "cl-kac.py"),
            )

    def test_install_sh_refuses_without_yes_when_installed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            first = subprocess.run(
                ["sh", str(INSTALL_SH), "--yes"],
                cwd=project,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
                check=False,
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            dest = project / ".agents" / "skills" / "changelog-entry"
            marker = dest / "MARKER"
            marker.write_text("x", encoding="utf-8")

            second = subprocess.run(
                ["sh", str(INSTALL_SH)],
                cwd=project,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=20,
                start_new_session=True,
                check=False,
            )
            self.assertEqual(second.returncode, 1)
            self.assertIn("already installed", second.stderr)
            self.assertTrue(marker.exists())

    def test_install_sh_has_no_system_option(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                ["sh", str(INSTALL_SH), "--system"],
                cwd=Path(tmp),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=20,
                check=False,
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown argument", result.stderr)

    @unittest.skipUnless(POWERSHELL, "PowerShell is not installed")
    def test_install_ps1_installs_into_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            command = [POWERSHELL, "-NoProfile"]
            if Path(POWERSHELL).name.lower().startswith("powershell"):
                command += ["-ExecutionPolicy", "Bypass"]
            command += ["-File", str(INSTALL_PS1), "-Yes"]
            result = subprocess.run(
                command,
                cwd=project,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=120,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            dest = project / ".agents" / "skills" / "changelog-entry"
            self.assertTrue((dest / "SKILL.md").is_file())
            self.assertTrue((dest / "scripts" / "changelog.py").is_file())
            self.assertTrue((dest / "scripts" / "cl-default.py").is_file())
            self.assertTrue((dest / "scripts" / "cl-kac.py").is_file())
            self.assertTrue((dest / "scripts" / "config.py").is_file())
            self.assertTrue((dest / "LICENSE").is_file())
            self.assertTrue((dest / "README.md").is_file())
            self.assertTrue((dest / "scripts" / ".gitignore").is_file())
            self.assertFalse((dest / "tests").exists())

            skill_path = dest / "SKILL.md"
            installed = read_text(skill_path)
            start = installed.index("<!-- TEMPLATE NOTICE")
            end = installed.index("-->", start) + len("-->")
            stripped = installed[:start] + installed[end:]
            stripped = re.sub(
                r"<!-- TEMPLATE USERS.*?-->",
                "Desktop editors who write plugins and care about breaking changes.",
                stripped,
            )
            write_text(skill_path, stripped)
            (dest / "scripts" / "config.py").write_text("# custom config\n", encoding="utf-8")
            (dest / "README.md").write_text("stale readme", encoding="utf-8")
            (dest / "scripts" / "cl-kac.py").unlink()
            (dest / "scripts" / "cl-default.py").write_text("stale", encoding="utf-8")
            update = subprocess.run(
                command,
                cwd=project,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=120,
                check=False,
            )
            self.assertEqual(update.returncode, 0, update.stderr)
            self.assertEqual(read_text(dest / "scripts" / "config.py"), "# custom config\n")
            self.assertEqual(read_text(dest / "README.md"), read_text(ROOT / "README.md"))
            self.assertFalse((dest / "scripts" / "cl-kac.py").exists())
            self.assertEqual(
                read_text(dest / "scripts" / "cl-default.py"),
                read_text(SKILL_DIR / "scripts" / "cl-default.py"),
            )
            updated = read_text(skill_path)
            self.assertNotIn("TEMPLATE NOTICE", updated)
            self.assertNotIn("TEMPLATE USERS", updated)
            self.assertIn(
                "Desktop editors who write plugins and care about breaking changes.",
                updated,
            )


class ContentTests(unittest.TestCase):
    def test_no_external_project_references(self) -> None:
        banned = ["min" + "gling", "roro" + "lala", "ro" + "la"]
        for path in ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
                continue
            if path.suffix in (".pyc",):
                continue
            try:
                text = read_text(path).lower()
            except UnicodeDecodeError:
                continue
            for word in banned:
                self.assertNotIn(word, text, f"{path} mentions an external project")

    def test_template_notice_and_defaults(self) -> None:
        skill = read_text(SKILL_DIR / "SKILL.md")
        self.assertIn("<!-- TEMPLATE NOTICE", skill)
        for needle in (
            "UNINTEGRATED",
            "scripts/config.py",
            "scripts/cl-default.py",
            "scripts/cl-kac.py",
            "CHANGELOG-DETAILS.md",
            "CHANGELOG.md",
            "Keep a Changelog",
            "# Users",
            "TEMPLATE USERS",
            "__CHANGELOG_DRAFT.md",
            "__CHANGELOG_BACKUP.md",
            "__CHANGELOG_REWRITE.md",
            "__CHANGELOG_DETAILS_BACKUP.md",
            "__CHANGELOG_DETAILS_REWRITE.md",
        ):
            self.assertIn(needle, skill)
        self.assertLess(skill.index("# Users"), skill.index("<!-- TEMPLATE NOTICE"))
        self.assertLess(skill.index("# Users"), skill.index("# Writing a Changelog Entry"))
        lowered = skill.lower()
        self.assertIn("stop and ask the user", lowered)
        self.assertIn("do not investigate", lowered)
        self.assertIn("confirm", lowered)
        self.assertIn("suggest", lowered)
        self.assertIn("delete the other backend", lowered)
        self.assertIn("user group", lowered)
        self.assertIn("writing for the users", lowered)
        self.assertIn("recommend", lowered)
        self.assertIn("industry-standard", lowered)
        self.assertIn("entry details", lowered)

        config = read_text(SKILL_DIR / "scripts" / "config.py")
        self.assertIn("UNINTEGRATED", config)
        self.assertIn('DETAILS = "CHANGELOG-DETAILS.md"', config)

        version = read_text(SKILL_DIR / "scripts" / "version.py")
        self.assertIn("UNINTEGRATED", version)
        self.assertIn('"0.1.0"', version)
        self.assertIn("tempfile.gettempdir()", version)

        self.assertTrue((SKILL_DIR / "scripts" / "cl-default.py").is_file())
        self.assertTrue((SKILL_DIR / "scripts" / "cl-kac.py").is_file())
        self.assertFalse((SKILL_DIR / "scripts" / "document.py").exists())

    def test_no_system_install_paths(self) -> None:
        self.assertNotIn("--system", read_text(INSTALL_SH))
        self.assertNotIn("-System", read_text(INSTALL_PS1))
        self.assertNotIn("CHANGELOG_SKILL_TARGET", read_text(INSTALL_PS1))
        self.assertNotIn("~/.agents", read_text(SKILL_DIR / "SKILL.md"))

    def test_workflow_gates_deploy_on_tests(self) -> None:
        workflow = read_text(ROOT / ".github" / "workflows" / "pages.yml")
        self.assertIn("unittest", workflow)
        self.assertIn("windows-latest", workflow)
        self.assertIn("needs: test", workflow)
        self.assertIn("deploy:", workflow)

    def test_page_has_hero_and_horizontal_pager(self) -> None:
        page = read_text(ROOT / "index.html")
        self.assertIn('id="pager-track"', page)
        self.assertIn('id="pager-viewport"', page)
        self.assertIn('id="slide-install"', page)
        self.assertIn('id="slide-agent"', page)
        self.assertIn('id="lang-zh"', page)
        self.assertIn('id="lang-en"', page)
        self.assertIn('id="mode-tabs"', page)
        self.assertIn('id="diff-rain"', page)
        self.assertIn("Click to copy", page)
        self.assertIn(
            'href="https://github.com/catilgrass/changelog-skill"', page
        )
        self.assertIn("Install the SKILL from https://github.com/catilgrass/changelog-skill", page)
        self.assertIn("随后加载它并向我确定版本来源、文件路径、目标用户群体、风格等信息，并完成部署", page)
        self.assertIn("目标用户群体", page)
        self.assertIn("让 AI Agent 自动维护 CHANGELOG.md", page)
        self.assertNotIn("scripts/changelog.py get-version", page)


if __name__ == "__main__":
    unittest.main()
