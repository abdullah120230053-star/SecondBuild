[CmdletBinding()]
param(
    [ValidateSet('Both', 'Codex', 'Claude')]
    [string]$Client = 'Both',
    [string]$Project,
    [switch]$Update
)

$ErrorActionPreference = 'Stop'
if ($Project) {
    $root = (Resolve-Path -LiteralPath $Project).Path
} else {
    $root = [Environment]::GetFolderPath('UserProfile')
}
$targets = @()
if ($Client -in @('Both', 'Codex')) {
    $targets += Join-Path $root '.agents\skills\secondbuild'
}
if ($Client -in @('Both', 'Claude')) {
    $targets += Join-Path $root '.claude\skills\secondbuild'
}
$template = Join-Path $PSScriptRoot 'skills\secondbuild\SKILL.md'
$body = [IO.File]::ReadAllText($template).TrimEnd()
$entry = Join-Path $PSScriptRoot 'secondbuild.py'
$footer = 'Local CLI on this machine: {0}python "{1}"{0}' -f [char]96, $entry
$content = $body + [Environment]::NewLine + [Environment]::NewLine +
    $footer + [Environment]::NewLine

foreach ($target in $targets) {
    $file = Join-Path $target 'SKILL.md'
    if (-not (Test-Path -LiteralPath $target)) { continue }
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
        throw "A different skill already exists at $target."
    }
    $existing = [IO.File]::ReadAllText($file)
    if ($existing -cne $content -and
        (-not $Update -or -not $existing.TrimEnd().EndsWith($footer, [StringComparison]::Ordinal))) {
        throw "A different skill already exists at $target. Use -Update for this installation."
    }
}
foreach ($target in $targets) {
    [void][IO.Directory]::CreateDirectory($target)
    $file = Join-Path $target 'SKILL.md'
    if (-not (Test-Path -LiteralPath $file) -or [IO.File]::ReadAllText($file) -cne $content) {
        [IO.File]::WriteAllText($file, $content)
    }
    $file
}
