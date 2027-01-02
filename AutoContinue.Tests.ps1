Describe 'AutoContinue queue status' {
    BeforeAll {
        $scriptPath = Join-Path $PSScriptRoot 'AutoContinue.ps1'
        $tempDirectory = Join-Path ([System.IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $tempDirectory | Out-Null
        $queuePath = Join-Path $tempDirectory 'pending.json'
    }

    AfterAll {
        Remove-Item -LiteralPath $tempDirectory -Recurse -Force
    }

    It 'reports pending and sending queue states' {
        @{
            version = 1
            items = @(
                @{ id = 'one'; message = 'First'; attachments = @(); state = 'pending' },
                @{ id = 'two'; message = 'Second'; attachments = @(); state = 'sending' }
            )
        } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $queuePath -Encoding UTF8

        $output = & powershell.exe -NoProfile -File $scriptPath `
            -QueueStatus -QueueFile $queuePath
        if ($output -notcontains 'pending: 1' -or $output -notcontains 'sending: 1') {
            throw "Queue status output did not include pending/sending counts: $($output -join ', ')"
        }
    }

    It 'parses without a queue file' {
        Remove-Item -LiteralPath $queuePath -Force -ErrorAction SilentlyContinue
        $output = & powershell.exe -NoProfile -File $scriptPath `
            -QueueStatus -QueueFile $queuePath
        if ($output -notcontains 'Queue: no pending.json') {
            throw "Missing queue status was not reported: $($output -join ', ')"
        }
    }

    It 'reports a legacy queue item as pending' {
        @{
            message = 'Legacy instruction'
            attachments = @()
        } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $queuePath -Encoding UTF8

        $output = & powershell.exe -NoProfile -File $scriptPath `
            -QueueStatus -QueueFile $queuePath
        if ($output -notcontains 'pending: 1') {
            throw "Legacy queue item was not reported as pending: $($output -join ', ')"
        }
    }

    It 'defines project logging and notifications at script scope' {
        $scriptContent = Get-Content -LiteralPath $scriptPath -Raw
        $logPosition = $scriptContent.IndexOf('function Write-ProjectLog')
        $statusPosition = $scriptContent.IndexOf('function Get-QueueStatus')
        $nestedLogPosition = $scriptContent.LastIndexOf('function Write-ProjectLog')
        $notificationPosition = $scriptContent.IndexOf('function Send-ProjectNotification')

        if ($logPosition -lt 0 -or $notificationPosition -lt 0) {
            throw 'Project logging or notification function is missing.'
        }
        if ($logPosition -ge $statusPosition -or $notificationPosition -ge $statusPosition) {
            throw 'Project logging or notification function is nested outside script scope.'
        }
        if ($nestedLogPosition -ne $logPosition) {
            throw 'Write-ProjectLog is defined more than once.'
        }
    }

    It 'loads versioned items without a state property as pending' {
        @{
            version = 1
            items = @(
                @{ id = 'first'; message = 'First'; attachments = @() }
            )
        } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $queuePath -Encoding UTF8

        $output = & powershell.exe -NoProfile -File $scriptPath `
            -QueueStatus -QueueFile $queuePath
        if ($output -notcontains 'pending: 1') {
            throw "Versioned item without state was not reported as pending: $($output -join ', ')"
        }
    }

    It 'recognizes Try again as a separate retry control' {
        $scriptContent = Get-Content -LiteralPath $scriptPath -Raw
        if ($scriptContent -notmatch "'Try again'" -or $scriptContent -notmatch 'Test-TryAgainText') {
            throw 'Try again is not represented as a distinct retry control.'
        }
    }

    It 'uses the shared control activation fallback instead of direct unsupported patterns' {
        $scriptContent = Get-Content -LiteralPath $scriptPath -Raw
        if ($scriptContent -notmatch 'Invoke-ClaudeControl -Element \$button' -or
            $scriptContent -match '\$button\.GetCurrentPattern') {
            throw 'Continue activation bypasses the safe Invoke-ClaudeControl fallback.'
        }
    }

    It 'handles multiple Claude windows safely' {
        $scriptContent = Get-Content -LiteralPath $scriptPath -Raw
        if ($scriptContent -notmatch 'Multiple Claude Desktop windows' -or
            $scriptContent -notmatch 'focusedWindows') {
            throw 'Multiple-window selection is missing or unsafe.'
        }
    }

    It 'uses a stable AutomationId fallback for Continue controls' {
        $scriptContent = Get-Content -LiteralPath $scriptPath -Raw
        if ($scriptContent -notmatch 'AutomationId' -or
            $scriptContent -notmatch 'continue') {
            throw 'Stable Continue control discovery fallback is missing.'
        }
    }

    It 'recognizes Continue with Pro only as a queue resume variant' {
        $scriptContent = Get-Content -LiteralPath $scriptPath -Raw
        if ($scriptContent -notmatch 'Continue with Pro' -and
            $scriptContent -notmatch "normalizedName -like 'continue \*'") {
            throw 'Continue with Pro queue resume variant is missing.'
        }
        if ($scriptContent -notmatch 'AllowVariants') {
            throw 'Paid or labeled Continue variants are not gated by queue presence.'
        }
    }

    It 'checks Try again readiness after the usage-limit notice clears' {
        $scriptContent = Get-Content -LiteralPath $scriptPath -Raw
        if ($scriptContent -notmatch 'Get-TryAgainElements' -or
            $scriptContent -notmatch 'retry readiness') {
            throw 'Try again readiness fallback is missing.'
        }
    }

    It 'blocks active limit notices and allows resume notices' {
        $scriptContent = Get-Content -LiteralPath $scriptPath -Raw
        if ($scriptContent -notmatch 'Test-ActiveUsageLimitText' -or
            $scriptContent -notmatch 'Test-ResumeUsageText') {
            throw 'Active-limit and resume-ready states are not distinguished.'
        }
        if ($scriptContent -notmatch 'Active usage-limit pause detected') {
            throw 'Active limit handling is missing from UI discovery.'
        }
    }

    It 'recovers sending and failed items to pending explicitly' {
        @{
            version = 1
            items = @(
                @{ id = 'sending'; message = 'A'; attachments = @(); state = 'sending' },
                @{ id = 'failed'; message = 'B'; attachments = @(); state = 'failed' },
                @{ id = 'pending'; message = 'C'; attachments = @(); state = 'pending' }
            )
        } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $queuePath -Encoding UTF8

        $output = & powershell.exe -NoProfile -File $scriptPath `
            -RecoverQueue -QueueFile $queuePath
        if ($output -notcontains 'Queue recovery: 2 item(s) moved to pending.') {
            throw "Queue recovery output was unexpected: $($output -join ', ')"
        }
        $restored = Get-Content -LiteralPath $queuePath -Raw | ConvertFrom-Json
        $states = @($restored.items | ForEach-Object { [string] $_.state })
        if ($states -join ',' -ne 'pending,pending,pending') {
            throw "Queue recovery did not restore every unresolved item: $($states -join ',')"
        }
    }
}
