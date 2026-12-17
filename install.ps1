$ErrorActionPreference = "Stop"

$SkillName = "changelog-entry"
$RepoUrl = "https://github.com/catilgrass/changelog-skill.git"
$ZipUrl = "https://github.com/catilgrass/changelog-skill/archive/refs/heads/main.zip"

function Show-Usage {
    @"
Install the changelog-entry agent skill into this project.

USAGE:
    install.ps1 [-Yes]

OPTIONS:
    -Yes    Update an existing installation without asking
    -Help   Show this help
"@
}

$assumeYes = $false
$showHelp = $false

foreach ($argument in $args) {
    switch -Regex ($argument) {
        '^(-Yes|--yes|-y)$' { $assumeYes = $true }
        '^(-Help|--help|-h)$' { $showHelp = $true }
        default {
            Write-Error "install.ps1: unknown argument: $argument"
            exit 2
        }
    }
}

if ($showHelp) {
    Show-Usage
    exit 0
}

$destination = Join-Path (Get-Location).Path ".agents\skills\$SkillName"

$sourceDir = $null
if ($PSScriptRoot) {
    $localSkill = Join-Path $PSScriptRoot "skill"
    if (Test-Path (Join-Path $localSkill "SKILL.md")) {
        $sourceDir = $localSkill
    }
}

$tempDir = $null
try {
    if (-not $sourceDir) {
        $tempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("changelog-skill-" + [System.Guid]::NewGuid().ToString("N"))
        New-Item -ItemType Directory -Path $tempDir -Force | Out-Null

        if (Get-Command git -ErrorAction SilentlyContinue) {
            try {
                git clone --depth 1 $RepoUrl (Join-Path $tempDir "repo") 2>$null | Out-Null
                if ($LASTEXITCODE -eq 0) {
                    $candidate = Join-Path $tempDir "repo\skill"
                    if (Test-Path (Join-Path $candidate "SKILL.md")) {
                        $sourceDir = $candidate
                    }
                }
            } catch {
            }
        }

        if (-not $sourceDir) {
            $archive = Join-Path $tempDir "repo.zip"
            Invoke-WebRequest -UseBasicParsing -Uri $ZipUrl -OutFile $archive
            $unpack = Join-Path $tempDir "unpack"
            Expand-Archive -Path $archive -DestinationPath $unpack -Force
            $top = Get-ChildItem -Path $unpack -Directory | Select-Object -First 1
            if ($top) {
                $candidate = Join-Path $top.FullName "skill"
                if (Test-Path (Join-Path $candidate "SKILL.md")) {
                    $sourceDir = $candidate
                }
            }
        }

        if (-not $sourceDir) {
            Write-Error "could not fetch https://github.com/catilgrass/changelog-skill (tried git, Invoke-WebRequest)"
            exit 1
        }
    }

    $updating = Test-Path $destination
    $oldNotice = $true
    $oldUsers = $null
    if ($updating) {
        $installedSkill = Join-Path $destination "SKILL.md"
        if (Test-Path $installedSkill) {
            $installedText = [System.IO.File]::ReadAllText($installedSkill)
            $oldNotice = $installedText -match 'TEMPLATE NOTICE'
            $usersMatch = [System.Text.RegularExpressions.Regex]::Match($installedText, '(?ms)^# Users[ \t]*\r?\n.*?(?=^# |^<!-- TEMPLATE NOTICE|\z)')
            if ($usersMatch.Success) {
                $oldUsers = $usersMatch.Value.TrimEnd()
            }
        } else {
            $oldNotice = $false
        }
    }

    if ($updating -and -not $assumeYes) {
        $answer = Read-Host "changelog-entry is already installed at $destination. Update fixed files (editable files kept)? [y/N]"
        if ($answer -notmatch '^[yY]') {
            Write-Host "changelog-entry is already installed at $destination. Re-run with -Yes to update."
            exit 1
        }
    }

    if (-not (Test-Path $destination)) {
        New-Item -ItemType Directory -Path $destination -Force | Out-Null
    }

    $sourceRoot = (Resolve-Path $sourceDir).Path.TrimEnd('\', '/')
    $sourceScripts = Join-Path $sourceRoot 'scripts'
    $sourceBackends = @(Get-ChildItem -Path $sourceScripts -Filter 'cl-*.py' -File -ErrorAction SilentlyContinue | ForEach-Object { $_.Name })
    $keptBackend = $null
    if ($updating) {
        $present = @($sourceBackends | Where-Object {
            Test-Path (Join-Path (Join-Path $destination 'scripts') $_)
        })
        if ($present.Count -eq 1) {
            $keptBackend = $present[0]
        }
    }
    $sourceFiles = Get-ChildItem -Path $sourceRoot -Recurse -File -Force | Where-Object {
        $_.FullName -notmatch '[\\/]__pycache__[\\/]' -and $_.Extension -ne '.pyc'
    }
    foreach ($file in $sourceFiles) {
        $relative = $file.FullName.Substring($sourceRoot.Length).TrimStart('\', '/')
        $normalized = $relative -replace '\\', '/'
        if ($updating -and ($normalized -eq 'scripts/config.py' -or $normalized -eq 'scripts/version.py')) {
            $existing = Join-Path $destination $relative
            if (Test-Path $existing) {
                continue
            }
        }
        if ($updating -and $keptBackend -and $normalized -match '^scripts/cl-.*\.py$' -and $normalized -ne "scripts/$keptBackend") {
            continue
        }
        $target = Join-Path $destination $relative
        $parent = Split-Path -Parent $target
        if (-not (Test-Path $parent)) {
            New-Item -ItemType Directory -Path $parent -Force | Out-Null
        }
        Copy-Item -Path $file.FullName -Destination $target -Force
    }

    $sourceRootDir = Split-Path -Parent $sourceRoot
    foreach ($extra in @("LICENSE", "README.md")) {
        $extraPath = Join-Path $sourceRootDir $extra
        if (Test-Path $extraPath) {
            Copy-Item -Path $extraPath -Destination (Join-Path $destination $extra) -Force
        }
    }

    if ($updating -and $oldUsers -and (Test-Path (Join-Path $destination "SKILL.md"))) {
        $skillPath = Join-Path $destination "SKILL.md"
        $skillText = [System.IO.File]::ReadAllText($skillPath)
        $newUsersMatch = [System.Text.RegularExpressions.Regex]::Match($skillText, '(?ms)^# Users[ \t]*\r?\n.*?(?=^# |^<!-- TEMPLATE NOTICE|\z)')
        if ($newUsersMatch.Success) {
            $skillText = $skillText.Substring(0, $newUsersMatch.Index) + $oldUsers + "`n`n" + $skillText.Substring($newUsersMatch.Index + $newUsersMatch.Length)
            $utf8 = [System.Text.UTF8Encoding]::new($false)
            [System.IO.File]::WriteAllText($skillPath, $skillText, $utf8)
        }
    }

    if ($updating -and -not $oldNotice) {
        $installedSkill = Join-Path $destination "SKILL.md"
        if (Test-Path $installedSkill) {
            $content = [System.IO.File]::ReadAllText($installedSkill)
            $content = [System.Text.RegularExpressions.Regex]::Replace($content, '(?s)<!-- TEMPLATE NOTICE.*?-->\r?\n?', '')
            $utf8 = [System.Text.UTF8Encoding]::new($false)
            [System.IO.File]::WriteAllText($installedSkill, $content, $utf8)
        }
    }

    if ($updating) {
        Write-Host "Updated changelog-entry at $destination (fixed files only; editable files kept)"
    } else {
        Write-Host "Installed changelog-entry to $destination"
    }
    Write-Host "Next: keep one scripts/cl-*.py backend (delete the other), edit $destination\scripts\version.py and $destination\scripts\config.py as the user confirms,"
    Write-Host "then delete the TEMPLATE NOTICE comment block in $destination\SKILL.md."
} finally {
    if ($tempDir -and (Test-Path $tempDir)) {
        Remove-Item -Path $tempDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
