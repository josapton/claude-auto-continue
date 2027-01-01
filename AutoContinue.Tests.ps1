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
}
