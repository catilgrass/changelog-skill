"""Editable file-name and path configuration for the changelog skill.

The installer's update mode preserves this file while overwriting fixed files.
Confirm the names with the user, change any that differ for this project, and
delete the UNINTEGRATED comment block when done. With the Keep a Changelog
backend only CHANGELOG, DRAFT, BACKUP and REWRITE are used; the details names
stay unused.
"""

from __future__ import annotations

# UNINTEGRATED: defaults chosen for the project. Adjust any name and delete this
# comment block after the user confirms them.
DETAILS = "CHANGELOG-DETAILS.md"
CHANGELOG = "CHANGELOG.md"
DRAFT = "__CHANGELOG_DRAFT.md"
BACKUP = "__CHANGELOG_BACKUP.md"
REWRITE = "__CHANGELOG_REWRITE.md"
DETAILS_BACKUP = "__CHANGELOG_DETAILS_BACKUP.md"
DETAILS_REWRITE = "__CHANGELOG_DETAILS_REWRITE.md"
