---
name: changelog-entry
description: Record a change to the project's shipped content in the project's changelog with the bundled `scripts/changelog.py`, and decide whether the current version already covers it. The remaining `scripts/cl-*.py` backend picks the style, either `cl-default.py` with `CHANGELOG-DETAILS.md` and a generated `CHANGELOG.md`, or `cl-kac.py` with one `CHANGELOG.md` in Keep a Changelog format. Use after finishing a change to shipped code, or when the user asks for a changelog entry, a release note, or how to fill `__CHANGELOG_DRAFT.md`. Do not use for tooling, docs-only, comment-only, formatting-only or test-only changes.
---

# Users

<!-- TEMPLATE USERS: replace this line with who uses this project and what they care about in the changelog. Keep the heading; updates keep this section. -->

<!-- TEMPLATE NOTICE: delete this comment block after setup.
Setup flow for the agent:

1. Install this skill first into `.agents/skills/changelog-entry`, then read the
   editable files below. Do not investigate the project's version source or
   directory layout before installing.
2. Stop and ask the user directly instead of searching the project on your own.
   Ask four questions, offering a suggestion for each:
   - Who the changelog is written for: the project's user group and what they
     care about in a changelog. Write the answer at the top of `SKILL.md` in the
     `# Users` section, replacing the template comment.
   - Which changelog style to use: the default style (`scripts/cl-default.py`)
     or the Keep a Changelog style (`scripts/cl-kac.py`). Suggest the default
     style unless the project already speaks Keep a Changelog. After the answer,
     confirm which backend the user chose, keep that `cl-*.py` file in
     `scripts/` and delete the other backend files so exactly one remains.
   - Where the project version lives and how it should be read and written.
     Suggest a simple choice that fits what the user describes, for example a
     `VERSION` file at the repository root or a manifest file the user names.
   - What names to use for the changelog files. Suggest the defaults: for the
     default style `CHANGELOG-DETAILS.md` (details at the repository root) and
     `CHANGELOG.md` (generated summary); for the Keep a Changelog style
     `CHANGELOG.md` (the changelog at the repository root); and in both styles
     `__CHANGELOG_DRAFT.md` (draft), `__CHANGELOG_BACKUP.md` and
     `__CHANGELOG_REWRITE.md` (summary or changelog backup and rewrite), and
     `__CHANGELOG_DETAILS_BACKUP.md` and `__CHANGELOG_DETAILS_REWRITE.md`
     (details backup and rewrite, default style only). Propose paths that fit
     the layout the user describes, for example `dev/CHANGELOG-DETAILS.md` or
     `docs/CHANGELOG-DETAILS.md`.
3. Apply the answers only in the editable files, the `# Users` section and the
   backend choice:
   - In `SKILL.md`, replace the TEMPLATE USERS comment in `# Users` with the
     user group the user named and what they care about. Leave the rest of
     `SKILL.md` unchanged.
   - Delete the `scripts/cl-*.py` backend the user did not choose, so exactly
     one backend remains.
   - `scripts/version.py`: wire `get_version` and `set_version` to the version
     source the user named, list the files `set_version` rewrites in
     `VERSION_FILES`, and delete its `UNINTEGRATED` comment blocks.
   - `scripts/config.py`: set the file names the user chose and delete its
     `UNINTEGRATED` comment block. With the Keep a Changelog style the details
     names stay in the file unused.
   Do not edit the other fixed files (`scripts/changelog.py`, the installed
   `scripts/cl-*.py`, `scripts/draft.py`, `scripts/conflict.py`,
   `scripts/errors.py`, `scripts/util.py`); updates overwrite fixed files and
   keep the editable ones and the `# Users` section.
4. After the answers are applied, delete this comment block. A later update
   keeps this notice deleted and keeps the `# Users` section.
-->

# Writing a Changelog Entry

This skill supports two changelog styles, each in its own backend module
beside `scripts/changelog.py`. Exactly one backend is installed: the remaining
`scripts/cl-*.py` file states which style is in use. `cl-default.py` keeps a
details file as the source and generates a summary from it; `cl-kac.py` keeps
one changelog file in Keep a Changelog format. The names in this guide are the
defaults; the paths the editor uses come from `scripts/config.py`.

Run the bundled editor from the repository root as
`python3 <skill>/scripts/changelog.py <COMMAND>`, where `<skill>` is the
directory holding this `SKILL.md`, normally `.agents/skills/changelog-entry`.

## Writing for the users

Read the `# Users` section at the top of this file before writing or revising an
entry. It names who reads this changelog and what they care about. Write and
revise every entry for that audience: say what they receive in their terms,
keep the consequences they act on, omit internal details they do not care about,
and choose the category, scope and wording by what matters to them. Revising an
entry means bringing it in line with the same audience; when the user changes
the audience, update `# Users` and revise existing entries to match. If `# Users`
still holds the template comment, stop and ask the user who the changelog is for
before writing an entry.

Commands:

- `get-version` prints the project version; exit 10 when it is absent.
- `write-reset` creates or resets `__CHANGELOG_DRAFT.md`.
- `write` merges the draft into the current `(Unreleased)` section in the
  default style, or into `## [Unreleased]` in Keep a Changelog style, regenerates
  the generated file when the style has one, and consumes the draft.
- `render-summary` regenerates the summary in the default style after a hand
  edit of a title, a scope or the breaking flag; in Keep a Changelog style it
  re-renders the changelog itself from its entries, ordering categories and
  folding duplicate sections.
- `archive` dates and seals the newest `(Unreleased)` section in the default
  style; in Keep a Changelog style it dates the `[Unreleased]` section as the
  project version.
- `set-version <VERSION>` moves the project version through `scripts/version.py`.
- `solve-conflict` repairs merge or rebase conflict markers in the source file,
  keeps both sides, and re-typesets entries and the generated file.
- `--allow-dirty` goes on where a command rewrites a file that already has
  changes.

## When an entry is required

A change that touches what the project ships, meaning its behavior, command line, file formats,
protocol, storage, performance or compatibility, is recorded in the changelog. That is the shipped
source tree, the directories a user of the project receives.

A tooling change (`dev/`, build scripts, CI, harnesses), a documentation change, a comment-only or
formatting-only change, or a test-only change does not need an entry: nothing a user receives
changed. A test that accompanies a content change does not get an entry of its own; the content
change does.

`refactor` is a category in the default style, so an internal reshuffle of in-scope code is
recorded there even when a user would not notice it. In Keep a Changelog style use the closest
Keep a Changelog category, usually `changed`, and say what was reshaped. If a change sits on the
boundary, ask the user rather than guessing.

## Default style: details and generated summary

The active backend is `scripts/cl-default.py`. A project keeps its changelog in two files.
`CHANGELOG-DETAILS.md` at the repository root is the one a person or agent writes: every version,
category and entry with its body. `CHANGELOG.md` at the repository root is generated from it in
the same run that changes the details, with the same title, versions and categories, each entry a
list item linked to its paragraph in the details. The summary is never written by hand.

### The version boundary: introduced here, or earlier

A version is one delivery, and what changes inside something this version introduced is part of
that introduction. A user of the version cannot tell "the feature" from "the feature and the two
fixes it took": the entry already says what the version ships, and a second entry would only
repeat it. What changes inside something an earlier version introduced is a change a user
receives, and is recorded even when it is small.

Decide which side the changed unit stands on before writing anything:

1. Run `python3 <skill>/scripts/changelog.py get-version` to state the current project version.
2. Find that version's `# <version> (Unreleased)` section in the details. With none, nothing was
   introduced by this version: write a draft.
3. Compare the entries there with the scope the change would carry (see below). An entry covers
   the unit when its scope is a prefix of the change's scope, so one entry for
   `["modules", "storage"]` covers `["modules", "storage", "config"]`.

| the `(Unreleased)` section                                    | what to do                       |
| ------------------------------------------------------------- | -------------------------------- |
| an entry introduced the unit in this version                  | amend that entry; write no draft |
| the unit appears only under dated versions, or nowhere at all | write a draft                    |

Amending is a hand edit of that entry's body in `CHANGELOG-DETAILS.md`: no `write-reset`, no
draft, no `write`. Leave the numbering and the order to the tool, which rewrites both on the next
`write` or `archive`; extend the body to say what the version now ships. The summary names each
entry and links to it, so a body-only amendment leaves `CHANGELOG.md` as it is. A hand edit that
changes a title, a scope or the breaking flag is different: run `render-summary` after it so the
summary and its links match the details.

Inside the current version, the category earns no separate entry either: a `bugfix`, an
`optimized` or a `refactor` of what this version introduced is still that introduction. Such a
change cannot be `breaking`: the version has not reached a caller and cannot break one; `breaking`
marks an incompatibility with a version that shipped.

The other direction is an entry: a change to a unit some earlier version introduced is recorded
even when it is a one-line `bugfix` or `optimized`, because that earlier entry already shipped and
cannot be corrected. A change that touches both a unit this version introduced and a unit it did
not is two changes: amend the entry for the first and write a draft for the second.

If the change adds something the introduction entry does not claim, a new capability rather than
a corrected or quicker one, it may deserve an entry of its own; ask the user rather than guessing.

### Scope: the directory, broadest first

The `scope` is the path to the changed unit, primary scope first. It follows the directory tree,
not a free-form tag or a file extension.

| change                            | scope                              |
| --------------------------------- | ---------------------------------- |
| `app/cli/sync`, a command         | `["app", "cli", "sync"]`           |
| `app/desktop/Theme`, the theme    | `["app", "desktop", "Theme"]`      |
| `modules/storage`, a file or area | `["modules", "storage", "config"]` |
| `utils/colors`, colour handling   | `["utils", "colors", "format"]`    |
| root `src/ownership.rs`           | `["src", "ownership"]`             |
| `packages/picker/arg`             | `["packages", "picker", "arg"]`    |

The first element is the top-level directory or layer (`app`, `modules`, `utils`, `src`,
`packages`). The second is the program, package or module as it is named, not the directory
spelling where the two differ. The rest are the areas within it, in directory order. A plugin
under `app/plugins` may go one level deeper: `["app", "plugins", "terminal"]`.

One entry carries one hierarchy. A change that spans several areas takes their deepest common
scope, with the rest said in the body; do not put two unrelated paths in one `scope` list. If the
common scope would be so broad that it says nothing (`["app"]`), split the change into several
entries.

The order matters: within a category, `write` and `archive` put breaking entries first, then sort
by this hierarchy level by level, then by summary. Choosing the scope is choosing where the entry
will be read.

### Writing the entry

`write` and `archive` replace `CHANGELOG-DETAILS.md` and `CHANGELOG.md` whole, so neither of
those two may have changes of its own unless `--allow-dirty` is given. A change to any other path
does not block the run. The normal order is:

1. Commit the content change.
2. Run `python3 <skill>/scripts/changelog.py write-reset` to create or reset `__CHANGELOG_DRAFT.md`.
3. Fill the draft.
4. Run `python3 <skill>/scripts/changelog.py write` to merge it into the current version's
   `(Unreleased)` section and regenerate `CHANGELOG.md` from it.
5. Review both files and commit them.

A content change elsewhere in the tree does not have to be committed first. If the details or the
summary has a change of its own, the run needs `--allow-dirty`; ask before using it. If either file
is new and still untracked, commit it first: an untracked changelog file is a change of its own. The
draft, backup and rewrite files are not among the paths a command rewrites, so they never block a
run.

`write` consumes the draft. For a second entry, run `write-reset` again: one draft is one entry,
not one commit.

#### The draft for the default style

```markdown
---
summary: Fix the blocking read in sync
category: bugfix
scope: ["app", "cli", "sync"]
breaking: false
---

The `sync` command no longer blocks when the server answers before the reader is ready. The
stream is drained on a worker instead of the caller's thread.
```

- `summary` is one line, no trailing period, no markdown link; it becomes the entry's title after
  the scope.
- `category` is `bugfix`, `optimized`, `feature`, or `refactor`.
- `scope` is the hierarchy above. It may be a list or one string; the list is preferred because it
  states the levels.
- `breaking` marks an incompatible change. It is the only signal: the category says what kind of
  change it is, not whether a caller breaks.
- The body says what changed and why. For a breaking change it also says what a caller or a
  repository has to do; that is the part readers search for.

The details are written in English, like the rest of the tree's documentation.

#### Categories for the default style

| category    | what it says                                  |
| ----------- | --------------------------------------------- |
| `bugfix`    | something was wrong and is now right          |
| `optimized` | it works better: faster, smaller, less memory |
| `feature`   | something new is available                    |
| `refactor`  | the shape changed; what it is did not         |

`breaking` is not a category. Choose the category that says what kind of change it is, and set
`breaking: true` separately when the change is incompatible with what callers had.

A change that does several of these is several entries.

## Keep a Changelog style: one changelog file

The active backend is `scripts/cl-kac.py`. The project keeps one `CHANGELOG.md` at the repository
root in [Keep a Changelog](https://keepachangelog.com/en/1.0.0/) format: a title and intro, an
`## [Unreleased]` section, dated `## [version] - YYYY-MM-DD` sections, the six Keep a Changelog
categories in the fixed order below, and one `- ` bullet per change.

```markdown
# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

### Added

- Add an export flag.

### Fixed

- Fix the blocking read in sync.

## [1.0.0] - 2026-12-18

### Added

- First release notes.
```

The file is the source and the result at once; there is no separate summary. `write` adds a
bullet under the matching category of `## [Unreleased]`, creating the section and its heading
when needed. `archive` replaces `## [Unreleased]` with `## [<version>] - YYYY-MM-DD`, taking the
version from `scripts/version.py`. `render-summary` re-renders the whole file, putting categories
in order and folding duplicate sections and bullets.

### Categories for Keep a Changelog style

| category     | heading    | what it says                         |
| ------------ | ---------- | ------------------------------------ |
| `added`      | Added      | something new is available           |
| `changed`    | Changed    | existing behavior changed            |
| `deprecated` | Deprecated | a feature is discouraged or removed  |
| `removed`    | Removed    | a feature was removed                |
| `fixed`      | Fixed      | something was wrong and is right now |
| `security`   | Security   | a vulnerability was addressed        |

`breaking` is not a field in this style. Say what breaks in the bullet text, under `changed` or
`removed` when that fits. The draft has no `scope` and no `breaking`; both are refused as unknown
fields.

### The version boundary: unreleased, or released

The `## [Unreleased]` section is this delivery. What it introduced belongs to this version: a
follow-up change to the same unit amends that bullet by hand (no `write-reset`, no draft) instead
of adding a second bullet. Anything under a dated `## [version] - YYYY-MM-DD` heading has shipped,
so a change to it gets a new bullet even when it is small.

There are no scopes, so match the area by what the existing bullet says. If the same bullet
clearly names the changed area, amend it; if the change only touches something introduced in a
dated version or nothing in the changelog yet, write a draft. If a change adds capability the
existing bullet does not claim, ask the user rather than guessing.

### Writing the entry in Keep a Changelog style

`write`, `archive`, `render-summary` and `solve-conflict` replace `CHANGELOG.md` whole, so it may
not have changes of its own unless `--allow-dirty` is given and confirmed. The normal order is:

1. Commit the content change.
2. Run `python3 <skill>/scripts/changelog.py write-reset` to create or reset `__CHANGELOG_DRAFT.md`.
3. Fill the draft.
4. Run `python3 <skill>/scripts/changelog.py write` to add the bullet under `## [Unreleased]`.
5. Review `CHANGELOG.md` and commit it.

`write` consumes the draft. For a second entry, run `write-reset` again. If `CHANGELOG.md` is new
and still untracked, commit it before the first `write`.

#### The draft for Keep a Changelog style

```markdown
---
summary: Fix the blocking read in sync
category: fixed
---

The `sync` command no longer blocks when the server answers before the reader is ready.
```

- `summary` is one line, no trailing period, no markdown link; it becomes the bullet text.
- `category` is `added`, `changed`, `deprecated`, `removed`, `fixed`, or `security`.
- The body is optional. `write` places it under the bullet as an indented paragraph saying what
  changed and why. For a breaking change it also says what a caller or a repository has to do.

A change that does several of these is several entries.

## Releasing

A tag is published with the version's own section of `CHANGELOG.md` as the release body, its
links made absolute at the tagged commit. Archive the version with `archive` and commit the
changelog files before tagging: the release is refused when the section is missing or still
marked unreleased. If the source was edited by hand after the archive, run `render-summary` and
commit `CHANGELOG.md` too.

In the default style the archive dates the newest `(Unreleased)` section; in Keep a Changelog
style it reads the project version and writes `## [<version>] - YYYY-MM-DD` where
`## [Unreleased]` stood. In Keep a Changelog style a version that is already dated is refused as
archived.

When a merge or rebase leaves conflict markers in the source file (`CHANGELOG-DETAILS.md` in the
default style, `CHANGELOG.md` in Keep a Changelog style), run `solve-conflict` instead of
resolving by hand: it keeps both sides, folds duplicate sections and entries, renumbers entries
in the default style, and regenerates the summary when the style has one.

## What not to do

- Do not run `archive` for an ordinary change. It dates and seals the newest unreleased section,
  usually just before a release, and a sealed version cannot be written to again.
- Do not run `set-version` to record a change. It moves the project version; it is a release step.
- In the default style, do not hand-edit `CHANGELOG.md`: it is generated from the details; run
  `render-summary` to refresh it. Do not hand-edit the order or the numbers in
  `CHANGELOG-DETAILS.md` either; `write` and `archive` reorder entries and renumber them from 1.
- In Keep a Changelog style, do not duplicate a category heading inside one version or reorder
  categories by hand; run `render-summary` to put them in Keep a Changelog order and fold
  repeated sections. Amend the `## [Unreleased]` bullets directly only when a change belongs to
  something this version already introduced.
- Do not put a tooling or docs-only change in the changelog. If the user explicitly asks for one,
  confirm that the change really is in scope first; the rule is the shipped content, not the
  tooling that builds it.
