[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [ValidateRange(1, 3600)]
    [int] $CheckIntervalSeconds = 30,

    [switch] $Once
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

$script:Walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
$script:ButtonCondition = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Button
)

function Get-ClaudeWindows {
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $windows = $root.FindAll(
        [System.Windows.Automation.TreeScope]::Children,
        [System.Windows.Automation.Condition]::TrueCondition
    )

    foreach ($window in $windows) {
        try {
            $process = Get-Process -Id $window.Current.ProcessId -ErrorAction Stop
            if ($process.ProcessName -match '^Claude(?:-)?$') {
                $window
            }
        }
        catch {
            Write-Verbose "Could not inspect a Claude window: $($_.Exception.Message)"
        }
    }
}

function Test-UsageLimitText {
    param([string] $Text)

    $value = $Text.ToLowerInvariant()
    return (
        ($value.Contains('paused') -and $value.Contains('usage')) -or
        $value.Contains('out of free messages') -or
        $value.Contains('penggunaan gratis') -or
        $value.Contains('pesan gratis')
    )
}

function Get-StatusElements {
    param([System.Windows.Automation.AutomationElement] $Window)

    $pending = New-Object 'System.Collections.Generic.Stack[System.Windows.Automation.AutomationElement]'
    $pending.Push($Window)
    $visited = 0

    while ($pending.Count -gt 0 -and $visited -lt 10000) {
        $element = $pending.Pop()
        $visited++

        try {
            if (Test-UsageLimitText -Text $element.Current.Name) {
                $element
            }

            $child = $script:Walker.GetFirstChild($element)
            while ($null -ne $child) {
                $pending.Push($child)
                $child = $script:Walker.GetNextSibling($child)
            }
        }
        catch {
            Write-Verbose "A Claude UI element changed during inspection: $($_.Exception.Message)"
        }
    }
}

function Find-ContinueButtonForStatus {
    param([System.Windows.Automation.AutomationElement] $StatusElement)

    $ancestor = $StatusElement
    for ($level = 0; $level -lt 8 -and $null -ne $ancestor; $level++) {
        try {
            $buttons = $ancestor.FindAll(
                [System.Windows.Automation.TreeScope]::Descendants,
                $script:ButtonCondition
            )
            $matches = @(
                foreach ($button in $buttons) {
                    if ($button.Current.Name -eq 'Continue') {
                        $button
                    }
                }
            )

            if ($matches.Count -gt 0) {
                if ($matches.Count -eq 1 -and $matches[0].Current.IsEnabled) {
                    return $matches[0]
                }

                return $null
            }

            $ancestor = $script:Walker.GetParent($ancestor)
        }
        catch {
            Write-Verbose "Could not inspect the Continue button: $($_.Exception.Message)"
            return $null
        }
    }

    return $null
}

function Invoke-AutoContinueCheck {
    param([bool] $AllowClick = $true)

    $windows = @(Get-ClaudeWindows)
    if ($windows.Count -eq 0) {
        Write-Host 'Claude window not found. Open Claude Desktop and try again.'
        return [pscustomobject]@{
            WindowFound = $false
            NoticePresent = $false
            Clicked = $false
        }
    }

    $noticePresent = $false
    foreach ($window in $windows) {
        foreach ($status in @(Get-StatusElements -Window $window)) {
            $noticePresent = $true
            if (-not $AllowClick) {
                continue
            }

            $button = Find-ContinueButtonForStatus -StatusElement $status
            if ($null -ne $button) {
                $windowName = $window.Current.Name
                if ($PSCmdlet.ShouldProcess($windowName, 'Click the enabled Continue button beside the usage-limit notice')) {
                    $pattern = $button.GetCurrentPattern(
                        [System.Windows.Automation.InvokePattern]::Pattern
                    )
                    $pattern.Invoke()
                    Write-Host "Continue clicked in Claude at $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')."
                    return [pscustomobject]@{
                        WindowFound = $true
                        NoticePresent = $true
                        Clicked = $true
                    }
                }
            }
        }
    }

    if ($noticePresent -and -not $AllowClick) {
        Write-Host 'The current usage-limit notice was already continued; waiting for it to clear before re-arming.'
    }
    elseif ($noticePresent) {
        Write-Host "Usage-limit notice found, but no single enabled Continue button was matched. Checked at $(Get-Date -Format 'HH:mm:ss')."
    }
    else {
        Write-Host "No usage-limit notice found. Checked at $(Get-Date -Format 'HH:mm:ss')."
    }

    return [pscustomobject]@{
        WindowFound = $true
        NoticePresent = $noticePresent
        Clicked = $false
    }
}

if ($Once) {
    Invoke-AutoContinueCheck | Out-Null
    exit 0
}

Write-Host "Watching Claude for an enabled Continue button every $CheckIntervalSeconds seconds. Press Ctrl+C to stop."
$waitingForNoticeToClear = $false
while ($true) {
    $result = Invoke-AutoContinueCheck -AllowClick (-not $waitingForNoticeToClear)
    if ($result.Clicked) {
        $waitingForNoticeToClear = $true
        Write-Host 'Monitoring continues; duplicate clicks are disabled until the usage-limit notice clears.'
    }
    elseif ($waitingForNoticeToClear -and $result.WindowFound -and -not $result.NoticePresent) {
        $waitingForNoticeToClear = $false
        Write-Host 'The usage-limit notice cleared. Monitoring is armed for a future pause.'
    }

    Start-Sleep -Seconds $CheckIntervalSeconds
}
