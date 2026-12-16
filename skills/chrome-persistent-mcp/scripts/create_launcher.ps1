[CmdletBinding()]
param(
    [string]$Name = "Chrome (AI)",
    [int]$Port = 9222,
    [string]$ProfileDir = "",
    [string]$ChromePath = "",
    [string]$OutputDir = "",
    [switch]$DryRun,
    [switch]$Json
)

$ErrorActionPreference = "Stop"

function Write-Result {
    param(
        [hashtable]$Payload,
        [string[]]$Lines,
        [bool]$AsJson
    )
    if ($AsJson) {
        $Payload | ConvertTo-Json -Depth 4
    } else {
        $Lines -join [Environment]::NewLine
    }
}

if ($Port -lt 1 -or $Port -gt 65535) {
    $msg = "Invalid port: $Port. Expected 1..65535."
    Write-Result -Payload @{ ok = $false; error = $msg } -Lines @("Error: $msg") -AsJson ([bool]$Json)
    exit 1
}

$CleanName = $Name.Trim()
if ($CleanName.ToLower().EndsWith(".lnk")) {
    $CleanName = $CleanName.Substring(0, $CleanName.Length - 4).Trim()
}
if ([string]::IsNullOrWhiteSpace($CleanName) -or $CleanName -in @(".", "..") -or $CleanName -match '[\\/:*?"<>|\x00-\x1f]') {
    $msg = "Invalid shortcut name: '$Name'."
    Write-Result -Payload @{ ok = $false; error = $msg } -Lines @("Error: $msg") -AsJson ([bool]$Json)
    exit 1
}

if ([string]::IsNullOrWhiteSpace($ProfileDir)) {
    $ProfileDir = Join-Path $env:USERPROFILE ".chrome-mcp-profile"
}
$ExpandedProfile = [Environment]::ExpandEnvironmentVariables($ProfileDir.Trim())
if ($ExpandedProfile.StartsWith("~")) {
    $Rest = $ExpandedProfile.Substring(1).TrimStart('\', '/')
    $ExpandedProfile = if ($Rest) { Join-Path $env:USERPROFILE $Rest } else { $env:USERPROFILE }
}
$ResolvedProfile = [System.IO.Path]::GetFullPath($ExpandedProfile)
if ($ResolvedProfile.Length -gt 3) {
    $ResolvedProfile = $ResolvedProfile.TrimEnd('\', '/')
}

if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    $OutputDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
}
$ExpandedOutput = [Environment]::ExpandEnvironmentVariables($OutputDir.Trim())
if ($ExpandedOutput.StartsWith("~")) {
    $Rest = $ExpandedOutput.Substring(1).TrimStart('\', '/')
    $ExpandedOutput = if ($Rest) { Join-Path $env:USERPROFILE $Rest } else { $env:USERPROFILE }
}
$ResolvedOutput = [System.IO.Path]::GetFullPath($ExpandedOutput)

$ResolvedChrome = ""
if (-not [string]::IsNullOrWhiteSpace($ChromePath)) {
    $ExpandedChrome = [Environment]::ExpandEnvironmentVariables($ChromePath.Trim())
    $ResolvedChrome = [System.IO.Path]::GetFullPath($ExpandedChrome)
} else {
    $Candidates = New-Object System.Collections.Generic.List[string]
    foreach ($base in @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LocalAppData)) {
        if (-not [string]::IsNullOrWhiteSpace($base)) {
            $Candidates.Add((Join-Path $base "Google\Chrome\Application\chrome.exe"))
        }
    }
    $Cmd = Get-Command chrome.exe -ErrorAction SilentlyContinue
    if ($Cmd) {
        $Candidates.Add($Cmd.Source)
    }
    foreach ($candidate in $Candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            $ResolvedChrome = $candidate
            break
        }
    }
}

if ([string]::IsNullOrWhiteSpace($ResolvedChrome)) {
    $msg = "Google Chrome executable not found. Pass -ChromePath explicitly."
    Write-Result -Payload @{ ok = $false; error = $msg } -Lines @("Error: $msg") -AsJson ([bool]$Json)
    exit 1
}

$ChromeExists = Test-Path -LiteralPath $ResolvedChrome -PathType Leaf
if (-not $ChromeExists -and -not $DryRun) {
    $msg = "Chrome executable not found at: $ResolvedChrome"
    Write-Result -Payload @{ ok = $false; error = $msg } -Lines @("Error: $msg") -AsJson ([bool]$Json)
    exit 1
}

$ShortcutPath = Join-Path $ResolvedOutput ($CleanName + ".lnk")
$AlreadyExists = Test-Path -LiteralPath $ShortcutPath
$LaunchArgs = "--remote-debugging-port=$Port --user-data-dir=""$ResolvedProfile"""
$WorkingDir = Split-Path -Path $ResolvedChrome -Parent
$TaskbarNote = "To pin to Windows taskbar, right-click the Start Menu shortcut ('$CleanName') and choose Pin to taskbar. Do NOT pin a running Chrome taskbar icon directly (Windows strips launch arguments)."

if (-not $DryRun) {
    if (-not (Test-Path -LiteralPath $ResolvedProfile)) {
        New-Item -ItemType Directory -Path $ResolvedProfile -Force | Out-Null
    }
    if (-not (Test-Path -LiteralPath $ResolvedOutput)) {
        New-Item -ItemType Directory -Path $ResolvedOutput -Force | Out-Null
    }

    $WshShell = $null
    $Shortcut = $null
    try {
        $WshShell = New-Object -ComObject WScript.Shell
        $Shortcut = $WshShell.CreateShortcut($ShortcutPath)
        $Shortcut.TargetPath = $ResolvedChrome
        $Shortcut.Arguments = $LaunchArgs
        $Shortcut.WorkingDirectory = $WorkingDir
        $Shortcut.IconLocation = "$ResolvedChrome,0"
        $Shortcut.Description = "Launch Chrome with persistent profile and CDP debugging on port $Port"
        $Shortcut.Save()
    } finally {
        if ($null -ne $Shortcut) {
            [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($Shortcut)
        }
        if ($null -ne $WshShell) {
            [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($WshShell)
        }
    }
}

$Action = if ($DryRun) {
    "dry-run"
} elseif ($AlreadyExists) {
    "updated"
} else {
    "created"
}

$Payload = @{
    ok            = $true
    dry_run       = [bool]$DryRun
    action        = $Action
    name          = $CleanName
    format        = "lnk"
    launcher_path = $ShortcutPath
    chrome_path   = $ResolvedChrome
    chrome_exists = $ChromeExists
    profile_dir   = $ResolvedProfile
    port          = $Port
    arguments     = $LaunchArgs
    taskbar_note  = $TaskbarNote
}

$Lines = @(
    "[$Action] $ShortcutPath",
    "Target:      $ResolvedChrome",
    "Arguments:   $LaunchArgs",
    "Profile dir: $ResolvedProfile",
    "Note:        $TaskbarNote"
)

Write-Result -Payload $Payload -Lines $Lines -AsJson ([bool]$Json)
exit 0
