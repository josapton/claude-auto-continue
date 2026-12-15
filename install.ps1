[CmdletBinding()]
param(
    [switch] $Autostart
)

$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$scriptPath = Join-Path $projectRoot 'AutoContinue.ps1'
if (-not (Test-Path -LiteralPath $scriptPath -PathType Leaf)) {
    throw "AutoContinue.ps1 was not found in '$projectRoot'."
}

Write-Host "Claude Auto Continue is ready at '$scriptPath'."
if ($Autostart) {
    $taskName = 'ClaudeAutoContinue'
    $action = New-ScheduledTaskAction `
        -Execute 'powershell.exe' `
        -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$scriptPath`""
    $trigger = New-ScheduledTaskTrigger -AtLogOn
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask `
        -TaskName $taskName `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Description 'Watch Claude Desktop and deliver queued follow-ups.' `
        -Force | Out-Null
    Write-Host "Autostart task '$taskName' registered. It requires an interactive desktop session."
}
