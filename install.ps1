[CmdletBinding()]
param(
    [string[]]$Tools = @(),
    [string]$TargetRoot = "",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($TargetRoot)) {
    $TargetRoot = Join-Path $env:USERPROFILE ".gemini\config"
}

$RepoRoot = $PSScriptRoot
$PluginsSrc = Join-Path $RepoRoot "plugins"
$SkillsSrc = Join-Path $RepoRoot "skills"

$Catalog = @{}

if (Test-Path $PluginsSrc) {
    Get-ChildItem -Path $PluginsSrc -Directory | ForEach-Object {
        if (Test-Path (Join-Path $_.FullName "plugin.json")) {
            $Catalog[$_.Name] = [PSCustomObject]@{
                Name   = $_.Name
                Kind   = "plugins"
                Source = $_.FullName
            }
        }
    }
}

if (Test-Path $SkillsSrc) {
    Get-ChildItem -Path $SkillsSrc -Directory | ForEach-Object {
        if (Test-Path (Join-Path $_.FullName "SKILL.md")) {
            $Catalog[$_.Name] = [PSCustomObject]@{
                Name   = $_.Name
                Kind   = "skills"
                Source = $_.FullName
            }
        }
    }
}

if ($Catalog.Count -eq 0) {
    Write-Error "No plugins or skills found under $RepoRoot."
    exit 1
}

$Requested = New-Object System.Collections.Generic.List[string]
foreach ($entry in $Tools) {
    if ([string]::IsNullOrWhiteSpace($entry)) { continue }
    foreach ($part in ($entry -split ",")) {
        $trimmed = $part.Trim()
        if ($trimmed -and -not $Requested.Contains($trimmed)) {
            $Requested.Add($trimmed)
        }
    }
}

$Selected = New-Object System.Collections.Generic.List[object]
if ($Requested.Count -eq 0) {
    foreach ($key in ($Catalog.Keys | Sort-Object)) {
        $Selected.Add($Catalog[$key])
    }
} else {
    $Unknown = New-Object System.Collections.Generic.List[string]
    foreach ($name in $Requested) {
        if ($Catalog.ContainsKey($name)) {
            $Selected.Add($Catalog[$name])
        } else {
            $Unknown.Add($name)
        }
    }
    if ($Unknown.Count -gt 0) {
        $Available = ($Catalog.Keys | Sort-Object) -join ", "
        Write-Error "Unknown tool(s): $($Unknown -join ', '). Available: $Available"
        exit 1
    }
}

function Should-SkipFile {
    param([string]$RelPath, [string]$FileName)
    if ($RelPath -match '(^|[\\/])(__pycache__|\.venv|archive|wechat-reader|\.git)([\\/]|$)') { return $true }
    if ($FileName -match '\.(pyc|pyo)$') { return $true }
    if ($FileName -in @(".DS_Store", "Thumbs.db")) { return $true }
    return $false
}

$InstalledPlugins = New-Object System.Collections.Generic.List[string]
$InstalledSkills = New-Object System.Collections.Generic.List[string]

foreach ($item in $Selected) {
    $DestDir = Join-Path (Join-Path $TargetRoot $item.Kind) $item.Name
    Write-Output "[$($item.Kind)] $($item.Name) -> $DestDir"

    if (-not $DryRun) {
        if (-not (Test-Path $DestDir)) {
            New-Item -ItemType Directory -Path $DestDir -Force | Out-Null
        }
    }

    $SourcePrefix = $item.Source.TrimEnd('\', '/') + [System.IO.Path]::DirectorySeparatorChar
    Get-ChildItem -Path $item.Source -Recurse -File -Force | ForEach-Object {
        $Full = $_.FullName
        $Rel = $Full.Substring($SourcePrefix.Length)
        if (Should-SkipFile -RelPath $Rel -FileName $_.Name) {
            return
        }

        $DestFile = Join-Path $DestDir $Rel
        if (($Rel -eq "local.json") -and (Test-Path $DestFile)) {
            Write-Output "  [keep] $Rel (preserved existing local.json)"
            return
        }

        if ($DryRun) {
            Write-Output "  [dry-run] $Rel"
            return
        }

        $DestParent = Split-Path -Path $DestFile -Parent
        if (-not (Test-Path $DestParent)) {
            New-Item -ItemType Directory -Path $DestParent -Force | Out-Null
        }
        Copy-Item -LiteralPath $Full -Destination $DestFile -Force
    }

    if ($item.Kind -eq "plugins") {
        $InstalledPlugins.Add($item.Name)
    } else {
        $InstalledSkills.Add($item.Name)
    }
}

Write-Output ""
if ($DryRun) {
    Write-Output "Dry-run complete (no files modified)."
} else {
    Write-Output "Sync complete to: $TargetRoot"
}
if ($InstalledPlugins.Count -gt 0) {
    Write-Output "  Plugins: $($InstalledPlugins -join ', ')"
}
if ($InstalledSkills.Count -gt 0) {
    Write-Output "  Skills:  $($InstalledSkills -join ', ')"
}
