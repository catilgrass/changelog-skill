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
    -Yes    Overwrite an existing installation without asking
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

    if (Test-Path $destination) {
        if (-not $assumeYes) {
            $answer = Read-Host "changelog-entry is already installed at $destination. Overwrite? [y/N]"
            if ($answer -notmatch '^[yY]') {
                Write-Host "changelog-entry is already installed at $destination. Re-run with -Yes to overwrite."
                exit 1
            }
        }
        Remove-Item -Path $destination -Recurse -Force
    }

    New-Item -ItemType Directory -Path $destination -Force | Out-Null
    Copy-Item -Path (Join-Path $sourceDir "*") -Destination $destination -Recurse -Force

    Write-Host "Installed changelog-entry to $destination"
    Write-Host "Next: wire $destination\scripts\version.py (get_version, set_version),"
    Write-Host "then delete the TEMPLATE NOTICE comment block in $destination\SKILL.md."
} finally {
    if ($tempDir -and (Test-Path $tempDir)) {
        Remove-Item -Path $tempDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
