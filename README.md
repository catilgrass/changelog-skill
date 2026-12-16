# changelog-skill

An agent skill that keeps `CHANGELOG-DETAILS.md` and generates `CHANGELOG.md` from it, with the editor written in Python.

Web page: https://catilgrass.github.io/changelog-skill/

## Install

Installs into `.agents/skills/changelog-entry` in the current directory.

Linux and macOS:

```sh
curl -fsSL https://catilgrass.github.io/changelog-skill/install.sh | sh
```

Windows PowerShell:

```powershell
iwr -useb https://catilgrass.github.io/changelog-skill/install.ps1 | iex
```

`wget -qO-` works in place of `curl -fsSL`. The installer asks before overwriting an existing install; pass `--yes` (or `-Yes`) to skip the prompt.

## Install with an agent

Copy this sentence to your agent:

```text
Install the changelog-entry skill from https://github.com/catilgrass/changelog-skill into this project, wire scripts/version.py to this project's version source, confirm the changelog file names with me, and delete the template notice in SKILL.md.
```

## Usage

The skill is installed as `changelog-entry`. Before formal use, wire `get_version` and `set_version` in `scripts/version.py` to the project's version source, then delete the template comment block in `SKILL.md`.

It keeps two files:

- `CHANGELOG-DETAILS.md`: written by hand or by the agent through the script.
- `CHANGELOG.md`: generated from the details, never edited by hand.

```sh
python3 .agents/skills/changelog-entry/scripts/changelog.py --help

python3 .agents/skills/changelog-entry/scripts/changelog.py get-version
python3 .agents/skills/changelog-entry/scripts/changelog.py write-reset
python3 .agents/skills/changelog-entry/scripts/changelog.py write
python3 .agents/skills/changelog-entry/scripts/changelog.py render-summary
python3 .agents/skills/changelog-entry/scripts/changelog.py archive
python3 .agents/skills/changelog-entry/scripts/changelog.py solve-conflict
python3 .agents/skills/changelog-entry/scripts/changelog.py set-version <VERSION>
```

`--allow-dirty` lets a command rewrite changelog files that already have changes.

## Test

```sh
python3 -m unittest discover -s tests -v
```

## License

MIT
