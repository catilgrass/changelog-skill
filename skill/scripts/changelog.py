#!/usr/bin/env python3
"""Changelog editor for the changelog-entry agent skill.

It owns `CHANGELOG-DETAILS.md`, generates `CHANGELOG.md` from it, and moves
the project version through the `get_version` and `set_version` functions in
`version.py` beside this script.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import cmp_to_key
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import version as version_hook  # noqa: E402

DETAILS = "CHANGELOG-DETAILS.md"
CHANGELOG = "CHANGELOG.md"
DRAFT = "__CHANGELOG_DRAFT.md"
BACKUP = "__CHANGELOG_BACKUP.md"
REWRITE = "__CHANGELOG_REWRITE.md"
DETAILS_BACKUP = "__CHANGELOG_DETAILS_BACKUP.md"
DETAILS_REWRITE = "__CHANGELOG_DETAILS_REWRITE.md"

EC_NOTHING_NAMED = 1
EC_UNKNOWN_COMMAND = 2
EC_NO_VERSION = 10

CATEGORIES = ("bugfix", "optimized", "feature", "refactor")
CATEGORY_HEADINGS = {
    "bugfix": "Bugfix",
    "optimized": "Optimized",
    "feature": "Feature",
    "refactor": "Refactor",
}

DRAFT_TEMPLATE = (
    "---\n"
    "# What changed, in one line.\n"
    'summary: ""\n'
    "# bugfix | optimized | feature | refactor\n"
    "category: bugfix\n"
    '# The scopes this touches, primary first: ["app", "cli", "sync"].\n'
    "scope: []\n"
    "# Whether this is an incompatible change.\n"
    "breaking: false\n"
    "---\n"
    "\n"
)

HELP = """Record what changed, and seal a version when it is released.
USAGE: changelog.py <COMMAND> [ARGS...]

COMMANDS:
   set-version <VERSION>  Set the project version through scripts/version.py
   get-version            Print the project version; exit 10 when it is absent
   write-reset            Reset the draft at __CHANGELOG_DRAFT.md
   write                  Merge the draft into CHANGELOG-DETAILS.md and regenerate CHANGELOG.md
   render-summary         Regenerate CHANGELOG.md from CHANGELOG-DETAILS.md
   solve-conflict         Repair merge or rebase conflict markers in the changelog and re-typeset it
   archive                Date the newest Unreleased section, seal it and regenerate CHANGELOG.md

GLOBAL FLAGS:
   --allow-dirty          Go on where a file a command rewrites has changes
   -h, --help             Show this help
"""


class ChangelogError(Exception):
    """A failure a command reports; the message is printed to stderr."""


class NotRepositoryError(ChangelogError):
    """The working directory is not inside a git repository."""


def rust_lines(text: str) -> list[str]:
    """Split text the way Rust's `str::lines` does."""
    if not text:
        return []
    parts = text.split("\n")
    if text.endswith("\n"):
        parts.pop()
    lines: list[str] = []
    for index, part in enumerate(parts):
        unterminated_last = index == len(parts) - 1 and not text.endswith("\n")
        if not unterminated_last and part.endswith("\r"):
            part = part[:-1]
        lines.append(part)
    return lines


def read_file(path: Path, *, missing_ok: bool) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except FileNotFoundError as error:
        if missing_ok:
            return ""
        raise ChangelogError(f"reading a file: {path}: {error}") from error
    except (OSError, UnicodeDecodeError) as error:
        raise ChangelogError(f"reading a file: {path}: {error}") from error


def write_file(path: Path, text: str) -> None:
    try:
        path.write_bytes(text.encode("utf-8"))
    except OSError as error:
        raise ChangelogError(f"writing {path}: {error}") from error


def run_git(args: list[str]) -> subprocess.CompletedProcess[bytes]:
    raw = os.environ.get("GIT") or "git"
    words = shlex.split(raw)
    program = words[0] if words else "git"
    command = [program, *words[1:], *args]
    try:
        return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    except OSError as error:
        raise ChangelogError(f"{program} could not be started: {error}") from error


@dataclass(frozen=True)
class Workspace:
    root: Path

    @classmethod
    def discover(cls) -> "Workspace":
        result = run_git(["-C", str(Path.cwd()), "rev-parse", "--show-toplevel"])
        if result.returncode != 0:
            raise NotRepositoryError("not inside a git repository")
        root = result.stdout.decode("utf-8", "replace").strip()
        if not root:
            raise NotRepositoryError("not inside a git repository")
        return cls(Path(root))

    def path(self, relative: str) -> Path:
        return self.root / relative


def porcelain(root: Path) -> str:
    result = run_git(["-C", str(root), "status", "--porcelain"])
    if result.returncode != 0:
        raise ChangelogError(f"git failed with exit code {result.returncode}")
    return result.stdout.decode("utf-8", "replace")


def named_paths(line: str) -> list[str]:
    if len(line) < 3:
        return []
    rest = line[3:].strip()
    return [part.strip().strip('"') for part in rest.split(" -> ")]


def changed_lines(porcelain_text: str, paths: list[str]) -> list[str]:
    return [
        line
        for line in rust_lines(porcelain_text)
        if any(path in paths for path in named_paths(line))
    ]


def ensure_unmodified(workspace: Workspace, allow_dirty: bool, rewritten: list[str]) -> None:
    if allow_dirty:
        return
    changed = changed_lines(porcelain(workspace.root), rewritten)
    if changed:
        detail = "\n".join(changed)
        raise ChangelogError(
            "a file this run rewrites has changes in it:\n"
            f"{detail}\n"
            "commit or stash them, or pass --allow-dirty"
        )


def replace_atomically(
    target: Path,
    backup: Path,
    rewrite: Path,
    original: str,
    rewritten: str,
) -> None:
    if original == rewritten:
        return
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise ChangelogError(f"creating the directory for {target}: {error}") from error
    try:
        backup.write_bytes(original.encode("utf-8"))
    except OSError as error:
        raise ChangelogError(f"writing the backup: {backup}: {error}") from error
    try:
        rewrite.write_bytes(rewritten.encode("utf-8"))
    except OSError as error:
        raise ChangelogError(f"writing the rewrite: {rewrite}: {error}") from error
    try:
        rewrite.replace(target)
    except OSError as error:
        raise ChangelogError(f"replacing the file: {rewrite} -> {target}: {error}") from error


def write_changelog(workspace: Workspace, original: str, details: str) -> None:
    summary_text = Document.parse(details).render_summary(DETAILS)
    changelog = workspace.path(CHANGELOG)
    summary_original = read_file(changelog, missing_ok=True)

    replace_atomically(
        workspace.path(DETAILS),
        workspace.path(DETAILS_BACKUP),
        workspace.path(DETAILS_REWRITE),
        original,
        details,
    )

    try:
        replace_atomically(
            changelog,
            workspace.path(BACKUP),
            workspace.path(REWRITE),
            summary_original,
            summary_text,
        )
    except ChangelogError as error:
        try:
            write_file(workspace.path(DETAILS), original)
        except ChangelogError as restore:
            print(
                f"the summary could not be written ({error}) and the details could not "
                f"be put back: {restore}",
                file=sys.stderr,
            )
        raise


@dataclass(frozen=True)
class Category:
    key: str

    @classmethod
    def from_heading(cls, text: str) -> "Category | None":
        lowered = text.strip().lower()
        for key in CATEGORIES:
            if key == lowered:
                return cls(key)
        return None

    @classmethod
    def from_draft(cls, text: str) -> "Category":
        category = cls.from_heading(text)
        if category is None:
            raise ChangelogError(
                f"`{text.strip()}` is not a category: use bugfix, optimized, feature, or refactor"
            )
        return category

    @property
    def heading(self) -> str:
        return CATEGORY_HEADINGS[self.key]

    @property
    def order(self) -> int:
        return CATEGORIES.index(self.key)


def slug(text: str) -> str:
    out: list[str] = []
    for character in text:
        if character.isalnum() or character in " -_":
            out.append(character.lower())
    return "".join(out).replace(" ", "-")


def compare_scopes(left: list[str], right: list[str]) -> int:
    for left_word, right_word in zip(left, right):
        left_lower = left_word.lower()
        right_lower = right_word.lower()
        if left_lower != right_lower:
            return -1 if left_lower < right_lower else 1
        if left_word != right_word:
            return -1 if left_word < right_word else 1
    if len(left) != len(right):
        return -1 if len(left) < len(right) else 1
    return 0


def paragraphs(body: list[str]) -> list[str]:
    result: list[str] = []
    current: list[str] = []
    for line in body:
        if not line.strip():
            if current:
                result.append("\n".join(current))
                current = []
        else:
            current.append(line)
    if current:
        result.append("\n".join(current))
    return result


BREAKING_MARKERS = (
    "**\\[BREAKING!\\]**",
    "**[BREAKING!]**",
    "\\[BREAKING!\\]",
    "[BREAKING!]",
)


def strip_breaking(rest: str) -> tuple[bool, str]:
    for marker in BREAKING_MARKERS:
        if rest.startswith(marker):
            return True, rest[len(marker) :].lstrip()
    return False, rest


def parse_scopes(rest: str) -> tuple[list[str], str]:
    scopes: list[str] = []
    while True:
        trimmed = rest.lstrip()
        if not trimmed.startswith("[`"):
            break
        after_open = trimmed[2:]
        end = after_open.find("`]")
        if end < 0:
            break
        scope = after_open[:end]
        if not scope or any(character in "[]`" or character.isspace() for character in scope):
            break
        scopes.append(scope)
        rest = after_open[end + 2 :]
    return scopes, rest


@dataclass
class Entry:
    breaking: bool = False
    scopes: list[str] = field(default_factory=list)
    summary: str = ""
    body: list[str] = field(default_factory=list)
    heading_level: int = 0
    number: int = 0

    @classmethod
    def from_heading(cls, text: str, heading_level: int) -> "Entry | None":
        digits = 0
        while digits < len(text) and text[digits].isascii() and text[digits].isdigit():
            digits += 1
        if digits == 0:
            return None
        number = int(text[:digits])
        rest = text[digits:]
        if not rest.startswith("."):
            return None
        rest = rest[1:]
        if rest:
            if not rest.startswith(" "):
                return None
            rest = rest[1:]
        rest = rest.lstrip()
        breaking, rest = strip_breaking(rest)
        scopes, rest = parse_scopes(rest)
        return cls(
            breaking=breaking,
            scopes=scopes,
            summary=rest.strip(),
            body=[],
            heading_level=heading_level,
            number=number,
        )

    def title(self) -> str:
        parts: list[str] = []
        if self.breaking:
            parts.append("**\\[BREAKING!\\]**")
        for scope in self.scopes:
            parts.append(f"[`{scope}`]")
        if self.summary:
            parts.append(self.summary)
        return " ".join(parts)

    def anchor(self) -> str:
        return slug(f"{self.number}. {self.title()}")

    def render(self, number: int) -> str:
        title = f"{'#' * self.heading_level} {number}."
        rest = self.title()
        if rest:
            title += f" {rest}"
        body = "\n".join(self.body).strip()
        if not body:
            return title
        return f"{title}\n\n{body}"

    def same_identity(self, other: "Entry") -> bool:
        return (
            self.breaking == other.breaking
            and self.scopes == other.scopes
            and self.summary == other.summary
        )

    def merge_body(self, other: "Entry") -> None:
        ours = paragraphs(self.body)
        theirs = paragraphs(other.body)
        if ours == theirs:
            return
        for paragraph in theirs:
            if paragraph not in ours:
                ours.append(paragraph)
        self.body = rust_lines("\n\n".join(ours))


def compare_entries(left: Entry, right: Entry) -> int:
    if left.breaking != right.breaking:
        return -1 if left.breaking else 1
    order = compare_scopes(left.scopes, right.scopes)
    if order:
        return order
    left_lower = left.summary.lower()
    right_lower = right.summary.lower()
    if left_lower != right_lower:
        return -1 if left_lower < right_lower else 1
    if left.summary != right.summary:
        return -1 if left.summary < right.summary else 1
    return 0


ENTRY_KEY = cmp_to_key(compare_entries)


@dataclass
class Slugs:
    seen: dict[str, int] = field(default_factory=dict)

    def take(self, base: str) -> str:
        count = self.seen.get(base, 0)
        anchor = base if count == 0 else f"{base}-{count}"
        self.seen[base] = count + 1
        return anchor


def heading(line: str) -> tuple[int, str] | None:
    trimmed = line.strip()
    level = 0
    while level < len(trimmed) and trimmed[level] == "#":
        level += 1
    if level == 0:
        return None
    rest = trimmed[level:]
    if not rest.startswith(" "):
        return None
    text = rest[1:].strip()
    if not text:
        return None
    return level, text


def is_iso_date(text: str) -> bool:
    if not text.isascii() or len(text) != 10:
        return False
    if text[4] != "-" or text[7] != "-":
        return False
    if not (text[:4].isdigit() and text[5:7].isdigit() and text[8:].isdigit()):
        return False
    month = int(text[5:7])
    day = int(text[8:])
    return 1 <= month <= 12 and 1 <= day <= 31


def version_heading(line: str) -> tuple[int, str, str] | None:
    parsed = heading(line)
    if parsed is None:
        return None
    level, text = parsed
    close = text.rfind(")")
    if close < 0 or close + 1 != len(text):
        return None
    open_index = text.rfind("(", 0, close)
    if open_index < 0:
        return None
    version = text[:open_index].strip()
    if not version:
        return None
    status = text[open_index + 1 : close]
    if status.lower() == "unreleased":
        return level, version, "Unreleased"
    if is_iso_date(status):
        return level, version, status
    return None


@dataclass
class Version:
    level: int
    version: str
    status: str
    body: list[str] = field(default_factory=list)

    def heading(self) -> str:
        return f"{'#' * self.level} {self.version} ({self.status})"


@dataclass
class CategorySection:
    category: Category
    level: int
    intro: list[str] = field(default_factory=list)
    entries: list[Entry] = field(default_factory=list)
    outro: list[str] = field(default_factory=list)

    def add_entry(self, entry: Entry) -> None:
        entry_level = self.entries[0].heading_level if self.entries else self.level + 1
        entry.heading_level = entry_level
        self.entries.append(entry)
        self.sort_entries()

    def merge_entries(self) -> None:
        merged: list[Entry] = []
        for entry in self.entries:
            existing = next((item for item in merged if item.same_identity(entry)), None)
            if existing is not None:
                existing.merge_body(entry)
                if entry.heading_level < existing.heading_level:
                    existing.heading_level = entry.heading_level
            else:
                merged.append(entry)
        self.entries = merged

    def sort_entries(self) -> None:
        self.entries.sort(key=ENTRY_KEY)

    def render(self) -> str:
        blocks = [f"{'#' * self.level} {self.category.heading}"]
        intro = "\n".join(self.intro)
        if intro.strip():
            blocks.append(intro.strip())
        for index, entry in enumerate(self.entries):
            blocks.append(entry.render(index + 1))
        outro = "\n".join(self.outro)
        if outro.strip():
            blocks.append(outro.strip())
        return "\n\n".join(blocks)

    def render_summary(self, path: str, slugs: Slugs) -> str:
        blocks = [f"{'#' * self.level} {self.category.heading}"]
        intro = "\n".join(self.intro)
        if intro.strip():
            blocks.append(intro.strip())
        if self.entries:
            lines = []
            for entry in self.entries:
                anchor = slugs.take(entry.anchor())
                lines.append(f"{entry.number}. {entry.title()}. [See details]({path}#{anchor})")
            blocks.append("\n".join(lines))
        outro = "\n".join(self.outro)
        if outro.strip():
            blocks.append(outro.strip())
        return "\n\n".join(blocks)


def parse_category(segment: list[str], category: Category, level: int) -> CategorySection:
    levels: list[int] = []
    for line in segment:
        parsed = heading(line)
        if parsed is None:
            continue
        heading_level, text = parsed
        if heading_level > level and Entry.from_heading(text, heading_level) is not None:
            levels.append(heading_level)
    entry_level = min(levels) if levels else level + 1

    section = CategorySection(category=category, level=level)
    current: Entry | None = None
    stopped = False

    for line in segment[1:]:
        if not stopped:
            parsed = heading(line)
            if parsed is not None:
                heading_level, text = parsed
                if heading_level == entry_level:
                    entry = Entry.from_heading(text, heading_level)
                    if entry is not None:
                        if current is not None:
                            section.entries.append(current)
                        current = entry
                        continue
                    stopped = True
                elif heading_level <= level:
                    stopped = True
        if stopped:
            if current is not None:
                section.entries.append(current)
                current = None
            section.outro.append(line)
        elif current is not None:
            current.body.append(line)
        else:
            section.intro.append(line)

    if current is not None:
        section.entries.append(current)
    return section


@dataclass
class VersionBody:
    version_level: int
    intro: list[str] = field(default_factory=list)
    categories: list[CategorySection] = field(default_factory=list)
    outro: list[str] = field(default_factory=list)

    @classmethod
    def parse(cls, lines: list[str], version_level: int) -> "VersionBody":
        body = cls(version_level=version_level)
        index = 0

        while index < len(lines):
            parsed = heading(lines[index])
            if parsed is not None:
                level, text = parsed
                if level > version_level and Category.from_heading(text) is not None:
                    break
            body.intro.append(lines[index])
            index += 1

        if index == len(lines):
            return body

        first = heading(lines[index])
        category_level = first[0] if first is not None else version_level + 1

        while index < len(lines):
            parsed = heading(lines[index])
            if parsed is None:
                body.outro.append(lines[index])
                index += 1
                continue
            level, text = parsed
            category = Category.from_heading(text)
            if category is None:
                body.outro.append(lines[index])
                index += 1
                continue
            if level != category_level:
                body.outro.append(lines[index])
                index += 1
                continue

            start = index
            index += 1
            while index < len(lines):
                next_parsed = heading(lines[index])
                if next_parsed is not None:
                    next_level, next_text = next_parsed
                    if next_level == category_level and Category.from_heading(next_text) is not None:
                        break
                index += 1

            body.categories.append(parse_category(lines[start:index], category, level))

        return body

    def add_entry(self, category: Category, entry: Entry) -> None:
        index = next(
            (i for i, section in enumerate(self.categories) if section.category == category),
            None,
        )
        if index is None:
            level = self.categories[0].level if self.categories else self.version_level + 1
            self.categories.append(CategorySection(category=category, level=level))
            index = len(self.categories) - 1
        self.categories[index].add_entry(entry)
        self.categories.sort(key=lambda section: section.category.order)

    def merge_categories(self) -> None:
        categories: list[CategorySection] = []
        for section in self.categories:
            existing = next(
                (item for item in categories if item.category == section.category),
                None,
            )
            if existing is not None:
                existing.intro.extend(section.intro)
                existing.outro.extend(section.outro)
                existing.entries.extend(section.entries)
            else:
                categories.append(section)
        for section in categories:
            section.merge_entries()
        self.categories = categories

    def sort(self) -> None:
        self.categories.sort(key=lambda section: section.category.order)
        for section in self.categories:
            section.sort_entries()

    def render(self) -> str:
        blocks: list[str] = []
        intro = "\n".join(self.intro)
        if intro.strip():
            blocks.append(intro.strip())
        categories = sorted(self.categories, key=lambda section: section.category.order)
        for section in categories:
            section_intro = "\n".join(section.intro)
            section_outro = "\n".join(section.outro)
            if not section.entries and not section_intro.strip() and not section_outro.strip():
                continue
            blocks.append(section.render())
        outro = "\n".join(self.outro)
        if outro.strip():
            blocks.append(outro.strip())
        return "\n\n".join(blocks)

    def render_summary(self, path: str, slugs: Slugs) -> str:
        blocks: list[str] = []
        intro = "\n".join(self.intro)
        if intro.strip():
            blocks.append(intro.strip())
        categories = sorted(self.categories, key=lambda section: section.category.order)
        for section in categories:
            section_intro = "\n".join(section.intro)
            section_outro = "\n".join(section.outro)
            if not section.entries and not section_intro.strip() and not section_outro.strip():
                continue
            blocks.append(section.render_summary(path, slugs))
        outro = "\n".join(self.outro)
        if outro.strip():
            blocks.append(outro.strip())
        return "\n\n".join(blocks)


@dataclass
class Document:
    before: list[str] = field(default_factory=list)
    versions: list[Version] = field(default_factory=list)

    @classmethod
    def parse(cls, text: str) -> "Document":
        before: list[str] = []
        versions: list[Version] = []
        for raw in rust_lines(text):
            line = raw.rstrip()
            parsed = version_heading(line)
            if parsed is not None and (not versions or parsed[0] <= versions[-1].level):
                level, version, status = parsed
                versions.append(Version(level=level, version=version, status=status))
                continue
            if versions:
                versions[-1].body.append(line)
            else:
                before.append(line)
        return cls(before=before, versions=versions)

    def render(self) -> str:
        blocks: list[str] = []
        before = "\n".join(self.before)
        if before.strip():
            blocks.append(before.strip())
        for version in self.versions:
            block = version.heading()
            body = "\n".join(version.body).strip()
            if body:
                block += f"\n\n{body}"
            blocks.append(block)
        if not blocks:
            return ""
        return "\n\n".join(blocks) + "\n"

    def render_summary(self, path: str) -> str:
        blocks: list[str] = []
        before = "\n".join(self.before)
        if before.strip():
            blocks.append(before.strip())
        slugs = Slugs()
        for version in self.versions:
            block = version.heading()
            body = VersionBody.parse(version.body, version.level).render_summary(path, slugs)
            if body.strip():
                block += f"\n\n{body.strip()}"
            blocks.append(block)
        if not blocks:
            return ""
        return "\n\n".join(blocks) + "\n"

    def add_entry(self, version: str, category: Category, entry: Entry) -> None:
        index = self.ensure_unreleased(version)
        level = self.versions[index].level
        body = VersionBody.parse(self.versions[index].body, level)
        body.add_entry(category, entry)
        body.sort()
        self.versions[index].body = rust_lines(body.render())

    def ensure_unreleased(self, version: str) -> int:
        for index, current in enumerate(self.versions):
            if current.version == version:
                if current.status == "Unreleased":
                    return index
                raise ChangelogError(
                    f"`{version}` is already archived and cannot be written to; "
                    "set the next version with `set-version <VERSION>`"
                )
        for current in self.versions:
            if current.status == "Unreleased":
                raise ChangelogError(
                    f"`{DETAILS}` still has `{current.version}` unreleased, but the workspace "
                    f"is at `{version}`; run `archive` to seal it, then write again"
                )
        level = self.versions[0].level if self.versions else 1
        self.versions.insert(0, Version(level=level, version=version, status="Unreleased"))
        return 0

    def normalize(self) -> None:
        versions: list[Version] = []
        for version in self.versions:
            existing = next(
                (
                    current
                    for current in versions
                    if current.version == version.version and current.status == version.status
                ),
                None,
            )
            if existing is not None:
                existing.body.extend(version.body)
            else:
                versions.append(version)
        for version in versions:
            body = VersionBody.parse(version.body, version.level)
            body.merge_categories()
            body.sort()
            version.body = rust_lines(body.render())
        self.versions = versions

    def archive_newest(self, date: str) -> str:
        index = next(
            (i for i, version in enumerate(self.versions) if version.status == "Unreleased"),
            None,
        )
        if index is None:
            raise ChangelogError(f"`{DETAILS}` has no `(Unreleased)` section to archive")
        version = self.versions[index].version
        level = self.versions[index].level
        body = VersionBody.parse(self.versions[index].body, level)
        body.sort()
        self.versions[index].body = rust_lines(body.render())
        self.versions[index].status = date
        return version


def validate_scope(scope: str) -> None:
    if not scope or any(character in "[]`" or character.isspace() for character in scope):
        raise ChangelogError(
            f"`{scope}` is not a scope: a scope is one word without brackets, backticks or spaces"
        )


def draft_error(path: Path, detail: str) -> ChangelogError:
    return ChangelogError(f"{path}: {detail}")


def find_closing_quote(text: str, quote: str) -> int | None:
    index = 1
    while index < len(text):
        character = text[index]
        if quote == '"' and character == "\\":
            index += 2
            continue
        if character == quote:
            if quote == "'" and index + 1 < len(text) and text[index + 1] == "'":
                index += 2
                continue
            return index
        index += 1
    return None


def unescape_double_quoted(raw: str) -> str:
    escapes = {
        "n": "\n",
        "t": "\t",
        "r": "\r",
        '"': '"',
        "\\": "\\",
        "/": "/",
        "0": "\0",
    }
    out: list[str] = []
    index = 0
    while index < len(raw):
        character = raw[index]
        if character == "\\" and index + 1 < len(raw):
            out.append(escapes.get(raw[index + 1], raw[index + 1]))
            index += 2
        else:
            out.append(character)
            index += 1
    return "".join(out)


def strip_inline_comment(text: str) -> str:
    index = 0
    while index < len(text):
        if text[index] == "#" and (index == 0 or text[index - 1].isspace()):
            return text[:index].rstrip()
        index += 1
    return text.rstrip()


def parse_yaml_scalar(text: str) -> str:
    text = text.strip()
    if not text:
        return ""
    quote = text[0]
    if quote in ('"', "'"):
        end = find_closing_quote(text, quote)
        if end is None:
            raise ValueError("unterminated quoted scalar")
        raw = text[1:end]
        if quote == '"':
            return unescape_double_quoted(raw)
        return raw.replace("''", "'")
    return strip_inline_comment(text)


def parse_string_parts(parts: list[str]) -> str:
    if not parts:
        return ""
    first = parts[0].strip()
    rest = [part.strip() for part in parts[1:] if part.strip()]
    pieces = [first, *rest]
    return " ".join(parse_yaml_scalar(piece) for piece in pieces if piece != "").strip()


def split_flow_list(inner: str) -> list[str]:
    items: list[str] = []
    current: list[str] = []
    quote: str | None = None
    index = 0
    while index < len(inner):
        character = inner[index]
        if quote is not None:
            current.append(character)
            if quote == '"' and character == "\\" and index + 1 < len(inner):
                current.append(inner[index + 1])
                index += 2
                continue
            if character == quote:
                if quote == "'" and index + 1 < len(inner) and inner[index + 1] == "'":
                    current.append(inner[index + 1])
                    index += 2
                    continue
                quote = None
            index += 1
            continue
        if character in ('"', "'"):
            quote = character
            current.append(character)
        elif character == ",":
            items.append("".join(current).strip())
            current = []
        else:
            current.append(character)
        index += 1
    tail = "".join(current).strip()
    if tail:
        items.append(tail)
    return items


def parse_scope_parts(parts: list[str]) -> list[str]:
    if not parts:
        return []
    first = parts[0].strip()
    rest = [part.strip() for part in parts[1:] if part.strip()]
    if first == "" and rest and all(part.startswith("-") for part in rest):
        return [parse_yaml_scalar(part[1:].strip()) for part in rest]
    if first.startswith("["):
        joined = " ".join([first, *rest]).strip()
        if not joined.endswith("]"):
            raise ValueError("scope list has no closing bracket")
        inner = joined[1:-1].strip()
        if not inner:
            return []
        return [parse_yaml_scalar(item) for item in split_flow_list(inner)]
    combined = parse_string_parts(parts)
    if combined.strip().lower() in ("", "null", "~"):
        return []
    return [combined]


def read_draft(path: Path) -> tuple[Category, Entry]:
    try:
        text = path.read_bytes().decode("utf-8")
    except FileNotFoundError as error:
        raise ChangelogError(f"reading the draft: {path}: {error}") from error
    except (OSError, UnicodeDecodeError) as error:
        raise ChangelogError(f"reading the draft: {path}: {error}") from error
    if text.startswith("\ufeff"):
        text = text[1:]

    lines = rust_lines(text)
    if not lines or lines[0].strip() != "---":
        raise draft_error(path, "the draft must start with a `---` front matter line")

    front_lines: list[str] = []
    body_lines: list[str] = []
    in_front = True
    for line in lines[1:]:
        if in_front:
            if line.strip() == "---":
                in_front = False
                continue
            front_lines.append(line)
        else:
            body_lines.append(line)
    if in_front:
        raise draft_error(path, "the draft's front matter is not closed by a `---` line")

    entries: list[tuple[str, list[str]]] = []
    current: int | None = None
    for original in front_lines:
        line = original.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if line[:1].isspace() and current is not None:
            entries[current][1].append(stripped)
            continue
        if ":" not in stripped:
            raise draft_error(path, f"could not parse YAML near `{stripped}`")
        key, value = stripped.split(":", 1)
        key = key.strip()
        if not key or any(character.isspace() for character in key):
            raise draft_error(path, f"could not parse YAML near `{stripped}`")
        entries.append((key, [value.strip()]))
        current = len(entries) - 1

    known = {"summary", "category", "scope", "breaking"}
    values: dict[str, list[str]] = {}
    for key, parts in entries:
        if key not in known:
            raise draft_error(path, f"unknown field `{key}`")
        if key in values:
            raise draft_error(path, f"duplicate field `{key}`")
        values[key] = parts

    try:
        summary_raw = parse_string_parts(values.get("summary", []))
        category_raw = parse_string_parts(values.get("category", []))
        breaking_raw = parse_string_parts(values.get("breaking", []))
        scopes_raw = parse_scope_parts(values.get("scope", []))
    except ValueError as error:
        raise draft_error(path, str(error)) from error

    summary = " ".join(summary_raw.split())
    if not summary:
        raise draft_error(path, "`summary` is empty; write what changed in one line")

    if not category_raw.strip():
        raise draft_error(path, "`category` is missing")
    category = Category.from_draft(category_raw)

    scopes = [scope.strip() for scope in scopes_raw]
    for scope in scopes:
        validate_scope(scope)

    breaking_text = breaking_raw.strip().lower()
    if breaking_text == "":
        breaking = False
    elif breaking_text == "true":
        breaking = True
    elif breaking_text == "false":
        breaking = False
    else:
        raise draft_error(path, f"`breaking` is not a boolean: `{breaking_raw.strip()}`")

    body_trimmed = "\n".join(body_lines).strip()
    body = [line.rstrip() for line in rust_lines(body_trimmed)]

    return category, Entry(
        breaking=breaking,
        scopes=scopes,
        summary=summary,
        body=body,
        heading_level=0,
        number=0,
    )


@dataclass
class Resolved:
    text: str
    conflicts: int


def is_marker(line: str, prefix: str) -> bool:
    if not line.startswith(prefix):
        return False
    rest = line[len(prefix) :]
    return rest == "" or rest.startswith(" ")


def is_separator(line: str) -> bool:
    return line.rstrip() == "======="


def resolve_conflicts(text: str) -> Resolved:
    output: list[str] = []
    ours: list[str] = []
    theirs: list[str] = []
    state = "text"
    conflicts = 0

    for index, original in enumerate(rust_lines(text)):
        number = index + 1
        line = original[:-1] if original.endswith("\r") else original

        if state == "text":
            if is_marker(line, "<<<<<<<"):
                state = "ours"
                ours = []
                theirs = []
                conflicts += 1
            elif is_separator(line) or is_marker(line, "|||||||") or is_marker(line, ">>>>>>>"):
                raise ChangelogError(f"unexpected conflict marker on line {number}")
            else:
                output.append(line)
        elif state == "ours":
            if is_marker(line, "|||||||"):
                state = "base"
            elif is_separator(line):
                state = "theirs"
            elif is_marker(line, "<<<<<<<") or is_marker(line, ">>>>>>>"):
                raise ChangelogError(f"malformed conflict around line {number}")
            else:
                ours.append(line)
        elif state == "base":
            if is_separator(line):
                state = "theirs"
            elif is_marker(line, "<<<<<<<") or is_marker(line, "|||||||") or is_marker(line, ">>>>>>>"):
                raise ChangelogError(f"malformed conflict around line {number}")
        else:
            if is_marker(line, ">>>>>>>"):
                output.extend(ours)
                output.extend(theirs)
                state = "text"
            elif is_marker(line, "<<<<<<<") or is_marker(line, "|||||||") or is_separator(line):
                raise ChangelogError(f"malformed conflict around line {number}")
            else:
                theirs.append(line)

    if state != "text":
        raise ChangelogError("unterminated merge conflict")

    trailing_newline = text.endswith("\n")
    resolved = "\n".join(output)
    if trailing_newline:
        resolved += "\n"
    return Resolved(text=resolved, conflicts=conflicts)


def validate_version(value: str) -> None:
    def refuse(reason: str) -> None:
        raise ChangelogError(f"`{value}` is not a version: {reason}")

    if not value:
        refuse("it is empty")

    if any(character.isspace() or character in "\"'\\" for character in value):
        refuse("it has whitespace, a quote or a backslash")

    core = value
    suffix: str | None = None
    for index, character in enumerate(value):
        if character in "-+":
            core = value[:index]
            suffix = value[index + 1 :]
            break

    parts = core.split(".")
    if len(parts) != 3:
        refuse("it is not MAJOR.MINOR.PATCH")

    for part in parts:
        if not part or not all("0" <= character <= "9" for character in part):
            refuse("a component is not a number")
        if len(part) > 1 and part.startswith("0"):
            refuse("a component has a leading zero")

    if suffix is not None:
        if not suffix:
            refuse("it has a separator but no suffix")
        if not all(
            character.isascii() and (character.isalnum() or character in ".-+")
            for character in suffix
        ):
            refuse("its suffix has a character a version cannot carry")


def current_version(workspace: Workspace) -> str | None:
    try:
        value = version_hook.get_version(workspace.root)
    except ChangelogError:
        raise
    except Exception as error:  # noqa: BLE001
        raise ChangelogError(f"reading the project version: {error}") from error
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def reject_args(command: str, words: list[str]) -> None:
    if words:
        raise ChangelogError(f"{command} does not take {' '.join(words)}; see `changelog.py --help`")


def command_get_version() -> int:
    try:
        workspace = Workspace.discover()
    except NotRepositoryError:
        return EC_NO_VERSION
    value = current_version(workspace)
    if value is None:
        return EC_NO_VERSION
    print(value)
    return 0


def command_set_version(workspace: Workspace, args: list[str], allow_dirty: bool) -> int:
    if len(args) > 1:
        raise ChangelogError(
            f"set-version does not take {' '.join(args[1:])}; see `changelog.py --help`"
        )
    if not args:
        raise ChangelogError("set-version needs a version: `changelog.py set-version <VERSION>`")
    value = args[0]
    validate_version(value)
    version_files = list(getattr(version_hook, "VERSION_FILES", ()))
    ensure_unmodified(workspace, allow_dirty, version_files)
    try:
        version_hook.set_version(workspace.root, value)
    except ChangelogError:
        raise
    except Exception as error:  # noqa: BLE001
        raise ChangelogError(f"setting the project version: {error}") from error
    print(f"version = {value}", file=sys.stderr)
    return 0


def command_write_reset(workspace: Workspace) -> int:
    draft = workspace.path(DRAFT)
    write_file(draft, DRAFT_TEMPLATE)
    print(f"reset {draft}", file=sys.stderr)
    return 0


def command_write(workspace: Workspace, allow_dirty: bool) -> int:
    draft_path = workspace.path(DRAFT)
    if not draft_path.is_file():
        print(f"no draft at {draft_path}; nothing to write", file=sys.stderr)
        return 0

    category, entry = read_draft(draft_path)
    summary = entry.summary
    version = current_version(workspace)
    if version is None:
        raise ChangelogError(
            f"{workspace.path(DETAILS)}: the project states no version; "
            "wire scripts/version.py or set one first"
        )

    ensure_unmodified(workspace, allow_dirty, [DETAILS, CHANGELOG])

    original = read_file(workspace.path(DETAILS), missing_ok=True)
    document = Document.parse(original)
    document.add_entry(version, category, entry)
    write_changelog(workspace, original, document.render())

    try:
        draft_path.unlink()
    except OSError as error:
        raise ChangelogError(
            f"removing the draft the changelog was written from: {draft_path}: {error}"
        ) from error

    print(f"wrote `{summary}` into {version} (Unreleased)", file=sys.stderr)
    return 0


def command_render_summary(workspace: Workspace) -> int:
    details_path = workspace.path(DETAILS)
    if not details_path.is_file():
        raise ChangelogError(
            f"{details_path}: the changelog details are missing; "
            "restore the file before rendering the summary"
        )
    details = read_file(details_path, missing_ok=False)
    summary_text = Document.parse(details).render_summary(DETAILS)
    changelog_path = workspace.path(CHANGELOG)
    original = read_file(changelog_path, missing_ok=True)
    changed = original != summary_text
    replace_atomically(
        changelog_path,
        workspace.path(BACKUP),
        workspace.path(REWRITE),
        original,
        summary_text,
    )
    if changed:
        print(f"rendered {changelog_path} from {DETAILS}", file=sys.stderr)
    else:
        print(f"{changelog_path} is already up to date", file=sys.stderr)
    return 0


def command_archive(workspace: Workspace, allow_dirty: bool) -> int:
    ensure_unmodified(workspace, allow_dirty, [DETAILS, CHANGELOG])
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    original = read_file(workspace.path(DETAILS), missing_ok=True)
    document = Document.parse(original)
    version = document.archive_newest(date)
    write_changelog(workspace, original, document.render())
    print(f"archived {version} ({date})", file=sys.stderr)
    return 0


def command_solve_conflict(workspace: Workspace) -> int:
    details_path = workspace.path(DETAILS)
    if not details_path.is_file():
        raise ChangelogError(
            f"{details_path}: the changelog details are missing; "
            "restore the file before rendering the summary"
        )
    original = read_file(details_path, missing_ok=False)
    try:
        resolved = resolve_conflicts(original)
    except ChangelogError as error:
        raise ChangelogError(f"{details_path}: unresolved merge conflict: {error}") from error

    document = Document.parse(resolved.text)
    document.normalize()
    details = document.render()
    summary_text = Document.parse(details).render_summary(DETAILS)
    summary_original = read_file(workspace.path(CHANGELOG), missing_ok=True)

    write_changelog(workspace, original, details)

    if resolved.conflicts > 0:
        plural = "" if resolved.conflicts == 1 else "s"
        print(
            f"resolved {resolved.conflicts} conflict{plural} in {DETAILS}",
            file=sys.stderr,
        )
    elif original != details:
        print(f"reformatted {DETAILS}", file=sys.stderr)

    if summary_original != summary_text:
        print(f"rendered {CHANGELOG} from {DETAILS}", file=sys.stderr)

    if resolved.conflicts == 0 and original == details and summary_original == summary_text:
        print(f"nothing to solve in {DETAILS}", file=sys.stderr)

    return 0


def main(argv: list[str]) -> int:
    allow_dirty = False
    words: list[str] = []
    for word in argv:
        if word == "--allow-dirty":
            allow_dirty = True
        else:
            words.append(word)

    if not words:
        print(HELP.rstrip("\n"))
        return EC_NOTHING_NAMED

    command = words[0]
    rest = words[1:]

    if command in ("-h", "--help", "help"):
        print(HELP.rstrip("\n"))
        return 0

    known = {
        "set-version",
        "get-version",
        "write-reset",
        "write",
        "render-summary",
        "solve-conflict",
        "archive",
    }
    if command not in known:
        print(f"no such command: {' '.join(words)}")
        return EC_UNKNOWN_COMMAND

    try:
        if command == "get-version":
            reject_args(command, rest)
            return command_get_version()
        if command == "set-version":
            return command_set_version(Workspace.discover(), rest, allow_dirty)
        if command == "write-reset":
            reject_args(command, rest)
            return command_write_reset(Workspace.discover())
        if command == "write":
            reject_args(command, rest)
            return command_write(Workspace.discover(), allow_dirty)
        if command == "render-summary":
            reject_args(command, rest)
            return command_render_summary(Workspace.discover())
        if command == "solve-conflict":
            reject_args(command, rest)
            return command_solve_conflict(Workspace.discover())
        reject_args(command, rest)
        return command_archive(Workspace.discover(), allow_dirty)
    except ChangelogError as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
