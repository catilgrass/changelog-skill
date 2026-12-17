#!/bin/sh
set -eu

REPO_URL="https://github.com/catilgrass/changelog-skill.git"
TARBALL_URL="https://github.com/catilgrass/changelog-skill/archive/refs/heads/main.tar.gz"
SKILL_NAME="changelog-entry"

assume_yes=0
source_dir=""
tmp=""
users_tmp=""

cleanup() {
    if [ -n "$tmp" ] && [ -d "$tmp" ]; then
        rm -rf "$tmp"
    fi
    if [ -n "$users_tmp" ] && [ -f "$users_tmp" ]; then
        rm -f "$users_tmp"
    fi
}

usage() {
    cat <<'EOF'
Install the changelog-entry agent skill into this project.

USAGE:
    install.sh [--yes]

OPTIONS:
    --yes, -y    Update an existing installation without asking
    -h, --help   Show this help
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --yes|-y) assume_yes=1 ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "install.sh: unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
    shift
done

destination="$PWD/.agents/skills/$SKILL_NAME"

if [ -n "${0:-}" ] && [ -f "$0" ]; then
    script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
    if [ -f "$script_dir/skill/SKILL.md" ]; then
        source_dir="$script_dir/skill"
    fi
fi

if [ -z "$source_dir" ]; then
    trap cleanup EXIT INT TERM
    tmp=$(mktemp -d 2>/dev/null || mktemp -d -t changelog-skill)

    if command -v git >/dev/null 2>&1; then
        if git clone --depth 1 "$REPO_URL" "$tmp/repo" >/dev/null 2>&1; then
            if [ -f "$tmp/repo/skill/SKILL.md" ]; then
                source_dir="$tmp/repo/skill"
            fi
        fi
    fi

    if [ -z "$source_dir" ]; then
        archive="$tmp/repo.tar.gz"
        fetched=0

        if command -v curl >/dev/null 2>&1; then
            if curl -fsSL "$TARBALL_URL" -o "$archive"; then
                fetched=1
            fi
        fi

        if [ "$fetched" -eq 0 ] && command -v wget >/dev/null 2>&1; then
            if wget -qO "$archive" "$TARBALL_URL"; then
                fetched=1
            fi
        fi

        if [ "$fetched" -eq 0 ]; then
            echo "install.sh: could not fetch https://github.com/catilgrass/changelog-skill (tried git, curl, wget)" >&2
            exit 1
        fi

        mkdir -p "$tmp/unpack"
        if ! tar -xzf "$archive" -C "$tmp/unpack" >/dev/null 2>&1; then
            echo "install.sh: could not extract the downloaded archive" >&2
            exit 1
        fi

        for candidate in "$tmp"/unpack/*/skill; do
            if [ -f "$candidate/SKILL.md" ]; then
                source_dir="$candidate"
                break
            fi
        done

        if [ -z "$source_dir" ]; then
            echo "install.sh: the downloaded archive has no skill/SKILL.md" >&2
            exit 1
        fi
    fi
fi

updating=0
old_notice=1
if [ -e "$destination" ]; then
    updating=1
    if [ -f "$destination/SKILL.md" ] && grep -q 'TEMPLATE NOTICE' "$destination/SKILL.md" 2>/dev/null; then
        old_notice=1
    else
        old_notice=0
    fi
fi

trap cleanup EXIT INT TERM

if [ "$updating" -eq 1 ] && [ -f "$destination/SKILL.md" ]; then
    users_tmp=$(mktemp 2>/dev/null || mktemp -t changelog-skill-users)
    awk '
        /^# Users[ ]*$/ { capture = 1 }
        capture {
            if (seen && ($0 ~ /^# / || $0 ~ /^<!-- TEMPLATE NOTICE/)) { exit }
            if ($0 ~ /^# Users[ ]*$/) { seen = 1 }
            print
        }
    ' "$destination/SKILL.md" > "$users_tmp"
fi

if [ "$updating" -eq 1 ] && [ "$assume_yes" -eq 0 ]; then
    answer=""
    if [ -r /dev/tty ]; then
        { printf 'changelog-entry is already installed at %s. Update fixed files (editable files kept)? [y/N] ' "$destination" > /dev/tty; } 2>/dev/null || true
        { IFS= read -r answer < /dev/tty; } 2>/dev/null || answer=""
    fi
    case "$answer" in
        y|Y|yes|YES|Yes) ;;
        *)
            echo "changelog-entry is already installed at $destination. Re-run with --yes to update." >&2
            exit 1
            ;;
    esac
fi

source_backends=""
for candidate in "$source_dir/scripts"/cl-*.py; do
    [ -f "$candidate" ] || continue
    source_backends="$source_backends $(basename -- "$candidate")"
done
kept_backend=""
if [ "$updating" -eq 1 ]; then
    for name in $source_backends; do
        if [ -f "$destination/scripts/$name" ]; then
            if [ -n "$kept_backend" ]; then
                kept_backend=""
                break
            fi
            kept_backend="$name"
        fi
    done
fi

mkdir -p "$destination"
(
    cd "$source_dir"
    find . -type f
) | while IFS= read -r relative; do
    relative=${relative#./}
    case "$relative" in
        */__pycache__/*|__pycache__/*|*.pyc) continue ;;
    esac
    case "$relative" in
        scripts/config.py|scripts/version.py)
            if [ "$updating" -eq 1 ] && [ -e "$destination/$relative" ]; then
                continue
            fi
            ;;
        scripts/cl-*.py)
            if [ "$updating" -eq 1 ] && [ -n "$kept_backend" ] && [ "$relative" != "scripts/$kept_backend" ]; then
                continue
            fi
            ;;
    esac
    target="$destination/$relative"
    mkdir -p "$(dirname -- "$target")"
    cp "$source_dir/$relative" "$target"
done

source_root=$(dirname -- "$source_dir")
for extra in LICENSE README.md; do
    if [ -f "$source_root/$extra" ]; then
        cp "$source_root/$extra" "$destination/$extra"
    fi
done

if [ "$updating" -eq 1 ] && [ -n "$users_tmp" ] && [ -s "$users_tmp" ] && [ -f "$destination/SKILL.md" ]; then
    awk -v users_file="$users_tmp" '
        BEGIN {
            count = 0
            while ((getline line < users_file) > 0) {
                users[++count] = line
            }
            close(users_file)
            replacing = 0
        }
        /^# Users[ ]*$/ {
            for (i = 1; i <= count; i++) print users[i]
            replacing = 1
            next
        }
        replacing {
            if ($0 ~ /^# / || $0 ~ /^<!-- TEMPLATE NOTICE/) {
                replacing = 0
                print
                next
            }
            next
        }
        { print }
    ' "$destination/SKILL.md" > "$destination/SKILL.md.merge"
    mv "$destination/SKILL.md.merge" "$destination/SKILL.md"
fi

strip_notice() {
    awk '
        /^<!-- TEMPLATE NOTICE/ { skipping = 1; next }
        skipping {
            if ($0 == "-->") { skipping = 0 }
            next
        }
        { print }
    ' "$1"
}

if [ "$updating" -eq 1 ] && [ "$old_notice" -eq 0 ] && [ -f "$destination/SKILL.md" ]; then
    strip_notice "$destination/SKILL.md" > "$destination/SKILL.md.tmp"
    mv "$destination/SKILL.md.tmp" "$destination/SKILL.md"
fi

chmod +x "$destination/scripts/changelog.py" 2>/dev/null || true

if [ "$updating" -eq 1 ]; then
    echo "Updated changelog-entry at $destination (fixed files only; editable files kept)"
else
    echo "Installed changelog-entry to $destination"
fi
echo "Next: keep one scripts/cl-*.py backend (delete the other), edit $destination/scripts/version.py and $destination/scripts/config.py as the user confirms,"
echo "then delete the TEMPLATE NOTICE comment block in $destination/SKILL.md."
