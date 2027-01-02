[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [ValidateRange(1, 3600)]
    [int] $CheckIntervalSeconds = 30,

    [switch] $Once,

    [switch] $Inspect,

    [switch] $RequireQueueConfirmation,

    [switch] $QueueStatus,

    [string] $LogFile,

    [switch] $Notify,

    [switch] $RecoverQueue,

    [string] $QueueFile = (Join-Path $PSScriptRoot 'queue\pending.json')
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

function Write-ProjectLog {
    param([string] $Message)

    if ([string]::IsNullOrWhiteSpace($LogFile)) {
        return
    }
    $directory = Split-Path -Parent $LogFile
    if ($directory -and -not (Test-Path -LiteralPath $directory)) {
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
    }
    Add-Content -LiteralPath $LogFile -Value ("{0} {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message)
}

function Send-ProjectNotification {
    param([string] $Message)

    if (-not $Notify) {
        return
    }
    try {
        Add-Type -AssemblyName System.Windows.Forms
        $notifyIcon = New-Object System.Windows.Forms.NotifyIcon
        $notifyIcon.Icon = [System.Drawing.SystemIcons]::Information
        $notifyIcon.Visible = $true
        $notifyIcon.ShowBalloonTip(5000, 'Claude Auto Continue', $Message, 'Info')
        Start-Sleep -Milliseconds 500
        $notifyIcon.Dispose()
    }
    catch {
        Write-Verbose "Desktop notification unavailable: $($_.Exception.Message)"
    }
}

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

    $claudeWindows = @()
    foreach ($window in $windows) {
        try {
            $process = Get-Process -Id $window.Current.ProcessId -ErrorAction Stop
            if ($process.ProcessName -match '^Claude(?:-)?$') {
                $claudeWindows += $window
            }
        }
        catch {
            Write-Verbose "Could not inspect a Claude window: $($_.Exception.Message)"
        }
    }

    if ($claudeWindows.Count -le 1) {
        return $claudeWindows
    }

    $focusedWindows = @($claudeWindows | Where-Object { $_.Current.HasKeyboardFocus })
    if ($focusedWindows.Count -eq 1) {
        return $focusedWindows
    }

    Write-Verbose "Multiple Claude Desktop windows are open and no single focused window was identified."
    return @()
}

function Test-UsageLimitText {
    param([string] $Text)

    $value = $Text.ToLowerInvariant()
    return (
        ($value.Contains('paused') -and $value.Contains('usage')) -or
        $value.Contains('out of free messages') -or
        $value.Contains('you are out of messages') -or
        $value.Contains('you have reached') -or
        ($value.Contains('paused') -and $value.Contains('free usage')) -or
        $value.Contains('penggunaan gratis') -or
        $value.Contains('pesan gratis')
    )
}

function Test-ActiveUsageLimitText {
    param([string] $Text)

    $value = ([string] $Text).ToLowerInvariant()
    return (
        ($value.Contains('returns at') -and $value.Contains('paused')) -or
        ($value.Contains('free usage') -and $value.Contains('returns')) -or
        ($value.Contains('free usage') -and $value.Contains('until')) -or
        ($value.Contains('out of free messages') -and $value.Contains('until')) -or
        ($value.Contains('usage limit') -and $value.Contains('resets'))
    )
}

function Test-ResumeUsageText {
    param([string] $Text)

    $value = ([string] $Text).ToLowerInvariant()
    return (
        ($value.Contains('free usage') -and $value.Contains('ran out')) -or
        ($value.Contains('continue') -and $value.Contains('pick up where')) -or
        ($value.Contains('paused') -and $value.Contains('pick up'))
    )
}

function Test-TryAgainText {
    param([string] $Text)

    return ([string] $Text).Trim().ToLowerInvariant() -in @(
        'try again',
        'coba lagi'
    )
}

function Get-TryAgainElements {
    param([System.Windows.Automation.AutomationElement] $Window)

    $matchingButtons = @(
        foreach ($element in @(Get-ClaudeUiElements -Window $Window)) {
            try {
                $current = $element.Current
                if ($current.IsEnabled -and (Test-TryAgainText -Text $current.Name)) {
                    $element
                }
            }
            catch {
                Write-Verbose "Could not inspect a Try again control: $($_.Exception.Message)"
            }
        }
    )
    return $matchingButtons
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
            if ((Test-UsageLimitText -Text $element.Current.Name) -or
                (Test-ResumeUsageText -Text $element.Current.Name)) {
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

function Get-ClaudeUiElements {
    param([System.Windows.Automation.AutomationElement] $Window)

    $pending = New-Object 'System.Collections.Generic.Stack[System.Windows.Automation.AutomationElement]'
    $pending.Push($Window)
    $visited = 0

    while ($pending.Count -gt 0 -and $visited -lt 10000) {
        $element = $pending.Pop()
        $visited++
        $element

        try {
            $child = $script:Walker.GetFirstChild($element)
            while ($null -ne $child) {
                $pending.Push($child)
                $child = $script:Walker.GetNextSibling($child)
            }
        }
        catch {
            Write-Verbose "Could not enumerate a Claude UI element: $($_.Exception.Message)"
        }
    }
}

function Show-ClaudeUiInspection {
    param([System.Windows.Automation.AutomationElement] $Window)

    $visited = 0
    $displayed = 0
    $safeNames = @(
        'Continue',
        'Try again',
        'Send',
        'Send message',
        'Files',
        'Add files, connectors, and more',
        'Add files',
        'Attach files',
        'Upload file',
        'Upload files',
        'Write a message...',
        'Write a message',
        'File name:',
        'Open',
        'Cancel'
    )

    foreach ($element in @(Get-ClaudeUiElements -Window $Window)) {
        if ($displayed -ge 600) {
            break
        }
        $visited++
        try {
            $current = $element.Current
            $controlType = $current.ControlType.ProgrammaticName -replace '^ControlType\.', ''
            $name = $current.Name

            if ($controlType -notin @('Window', 'Button', 'Edit', 'Document', 'MenuItem', 'ComboBox')) {
                continue
            }
            if ($controlType -in @('Button', 'MenuItem', 'ComboBox') -and $safeNames -notcontains $name) {
                continue
            }
            if ($controlType -eq 'Document' -and $current.AutomationId -ne 'RootWebArea') {
                continue
            }
            if ($controlType -eq 'Window') {
                $safeName = '[Claude window]'
            }
            elseif ($safeNames -contains $name) {
                $safeName = $name
            }
            elseif ([string]::IsNullOrWhiteSpace($name)) {
                $safeName = '[no name]'
            }
            else {
                $safeName = '[name omitted]'
            }

            $patterns = New-Object 'System.Collections.Generic.List[string]'
            $patternChecks = @(
                @{ Name = 'Value'; Pattern = [System.Windows.Automation.ValuePattern]::Pattern },
                @{ Name = 'Invoke'; Pattern = [System.Windows.Automation.InvokePattern]::Pattern },
                @{ Name = 'Text'; Pattern = [System.Windows.Automation.TextPattern]::Pattern },
                @{ Name = 'SelectionItem'; Pattern = [System.Windows.Automation.SelectionItemPattern]::Pattern }
            )
            foreach ($patternCheck in $patternChecks) {
                $patternObject = $null
                if ($element.TryGetCurrentPattern($patternCheck.Pattern, [ref]$patternObject)) {
                    $patterns.Add($patternCheck.Name)
                }
            }

            $patternText = if ($patterns.Count -gt 0) { $patterns -join ',' } else { '-' }
            Write-Host ("{0}{1} | type={2} | name={3} | enabled={4} | class={5} | id={6} | patterns={7}" -f
                '',
                $visited,
                $controlType,
                $safeName,
                $current.IsEnabled,
                $current.ClassName,
                $current.AutomationId,
                $patternText
            )
            $displayed++
        }
        catch {
            Write-Verbose "Could not inspect a Claude UI element: $($_.Exception.Message)"
        }
    }

    if ($visited -ge 10000 -or $displayed -ge 600) {
        Write-Host 'Inspection output truncated for safety.'
    }
}

function Get-QueuedInput {
    param([string] $Path)

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        return $null
    }

    try {
        $queue = Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json
    }
    catch {
        throw "Could not read the queue file '$Path' as JSON: $($_.Exception.Message)"
    }

    if ($null -eq $queue -or $null -eq $queue.PSObject) {
        throw "The queue file '$Path' must contain a JSON object."
    }

    $itemsProperty = $queue.PSObject.Properties['items']
    $item = $queue
    $itemIndex = 0
    if ($null -ne $itemsProperty -and $null -ne $itemsProperty.Value) {
        if ($queue.version -ne 1) {
            throw "Only queue schema version 1 is supported."
        }
        $seenIds = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::Ordinal)
        foreach ($candidate in @($itemsProperty.Value)) {
            $idProperty = $candidate.PSObject.Properties['id']
            if ($null -ne $idProperty -and -not [string]::IsNullOrWhiteSpace([string] $idProperty.Value)) {
                if (-not $seenIds.Add([string] $idProperty.Value)) {
                    throw "Queue item IDs must be unique."
                }
            }
        }
        $pendingItems = @(
            for ($index = 0; $index -lt $itemsProperty.Value.Count; $index++) {
                $candidate = $itemsProperty.Value[$index]
                $stateProperty = $candidate.PSObject.Properties['state']
                $candidateState = if ($null -ne $stateProperty) { [string] $stateProperty.Value } else { 'pending' }
                if ($candidateState -eq 'pending') {
                    [pscustomobject]@{ Index = $index; Item = $candidate }
                }
            }
        )
        if ($pendingItems.Count -eq 0) {
            $unresolvedItems = @(
                for ($index = 0; $index -lt $itemsProperty.Value.Count; $index++) {
                    $candidate = $itemsProperty.Value[$index]
                    $stateProperty = $candidate.PSObject.Properties['state']
                    $candidateState = if ($null -ne $stateProperty) { [string] $stateProperty.Value } else { 'pending' }
                    if ($candidateState -in @('sending', 'failed')) {
                        [pscustomobject]@{ Index = $index; Item = $candidate }
                    }
                }
            )
            if ($unresolvedItems.Count -eq 0) {
                return $null
            }
            $itemIndex = $unresolvedItems[0].Index
            $item = $unresolvedItems[0].Item
        }
        else {
            $itemIndex = $pendingItems[0].Index
            $item = $pendingItems[0].Item
        }
    }

    $messageProperty = $item.PSObject.Properties['message']
    $message = if ($null -ne $messageProperty -and $null -ne $messageProperty.Value) {
        [string] $messageProperty.Value
    }
    else {
        ''
    }
    $attachments = @()
    $attachmentsProperty = $item.PSObject.Properties['attachments']
    if ($null -ne $attachmentsProperty -and $null -ne $attachmentsProperty.Value) {
        $attachments = @($attachmentsProperty.Value | ForEach-Object { [string] $_ })
    }
    if ([string]::IsNullOrWhiteSpace($message) -and $attachments.Count -eq 0) {
        throw "The queue file '$Path' must contain a non-empty message or at least one attachment."
    }

    $resolvedAttachments = New-Object 'System.Collections.Generic.List[string]'
    foreach ($attachment in $attachments) {
        if ([string]::IsNullOrWhiteSpace($attachment)) {
            throw "The queue file '$Path' contains an empty attachment path."
        }
        try {
            $resolved = Resolve-Path -LiteralPath $attachment -ErrorAction Stop
        }
        catch {
            throw "Queued attachment does not exist: '$attachment'."
        }
        if (-not (Test-Path -LiteralPath $resolved.Path -PathType Leaf)) {
            throw "Queued attachment is not a file: '$attachment'."
        }
        $resolvedAttachments.Add($resolved.Path)
    }

    $attachmentFingerprintParts = foreach ($attachmentPath in $resolvedAttachments) {
        $file = Get-Item -LiteralPath $attachmentPath
        '{0}|{1}|{2}' -f $attachmentPath, $file.Length, $file.LastWriteTimeUtc.Ticks
    }
    $fingerprintInput = $message + "`n" + ($attachmentFingerprintParts -join "`n")
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($fingerprintInput)
        $fingerprint = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-', '')
    }
    finally {
        $sha.Dispose()
    }

    return [pscustomobject]@{
        Path = (Resolve-Path -LiteralPath $Path).Path
        Queue = $queue
        Item = $item
        ItemIndex = $itemIndex
        ItemId = if ($null -ne $item.PSObject.Properties['id']) { [string] $item.id } else { $null }
        State = if ($null -ne $item.PSObject.Properties['state']) { [string] $item.state } else { 'pending' }
        Message = $message
        Attachments = @($resolvedAttachments.ToArray())
        Fingerprint = $fingerprint
    }
}

function Set-QueueItemState {
    param(
        [pscustomobject] $Queue,
        [string] $State,
        [string] $ErrorMessage
    )

    $queuePath = $Queue.Path
    $onDiskQueue = Get-QueuedInput -Path $queuePath
    if ($null -eq $onDiskQueue -or $onDiskQueue.Fingerprint -ne $Queue.Fingerprint) {
        throw 'Queue manifest changed before its delivery state could be persisted.'
    }
    $queueObject = $Queue.Queue
    $item = $Queue.Item
    if ($null -eq $item.PSObject.Properties['state']) {
        $item.PSObject.Properties.Add((New-Object 'PSNoteProperty' 'state', $State))
    }
    else {
        $item.state = $State
    }
    if ($State -eq 'sending') {
        if ($null -eq $item.PSObject.Properties['attempt_id']) {
            $item.PSObject.Properties.Add((New-Object 'PSNoteProperty' 'attempt_id', ([guid]::NewGuid().ToString('N'))))
        }
        else {
            $item.attempt_id = [guid]::NewGuid().ToString('N')
        }
        if ($null -eq $item.PSObject.Properties['error']) {
            $item.PSObject.Properties.Add((New-Object 'PSNoteProperty' 'error', $null))
        }
        else {
            $item.error = $null
        }
    }
    elseif ($State -eq 'failed') {
        if ($null -eq $item.PSObject.Properties['error']) {
            $item.PSObject.Properties.Add((New-Object 'PSNoteProperty' 'error', $ErrorMessage))
        }
        else {
            $item.error = $ErrorMessage
        }
    }
    else {
        if ($null -eq $item.PSObject.Properties['error']) {
            $item.PSObject.Properties.Add((New-Object 'PSNoteProperty' 'error', $null))
        }
        else {
            $item.error = $null
        }
    }

    $payload = if ($null -ne $queueObject.PSObject.Properties['items']) {
        $queueObject
    }
    else {
        $item
    }
    $payload | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $queuePath -Encoding UTF8
}

function Reset-QueueItemStates {
    param([string] $Path)

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        Write-Host 'Queue: no pending.json'
        return
    }

    try {
        $queue = Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json
    }
    catch {
        throw "Could not read the queue file '$Path' as JSON: $($_.Exception.Message)"
    }

    $itemsProperty = $queue.PSObject.Properties['items']
    $recovered = 0
    if ($null -ne $itemsProperty -and $null -ne $itemsProperty.Value) {
        if ($queue.version -ne 1) {
            throw "Only queue schema version 1 is supported."
        }
        foreach ($item in @($queue.items)) {
            $stateProperty = $item.PSObject.Properties['state']
            $state = if ($null -ne $stateProperty) { [string] $stateProperty.Value } else { 'pending' }
            if ($state -in @('sending', 'failed')) {
                if ($null -eq $stateProperty) {
                    $item.PSObject.Properties.Add((New-Object 'PSNoteProperty' 'state', 'pending'))
                }
                else {
                    $item.state = 'pending'
                }
                if ($null -eq $item.PSObject.Properties['error']) {
                    $item.PSObject.Properties.Add((New-Object 'PSNoteProperty' 'error', $null))
                }
                else {
                    $item.error = $null
                }
                $recovered++
            }
        }
        $queue | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $Path -Encoding UTF8
    }
    else {
        $stateProperty = $queue.PSObject.Properties['state']
        $state = if ($null -ne $stateProperty) { [string] $stateProperty.Value } else { 'pending' }
        if ($state -in @('sending', 'failed')) {
            if ($null -eq $stateProperty) {
                $queue.PSObject.Properties.Add((New-Object 'PSNoteProperty' 'state', 'pending'))
            }
            else {
                $queue.state = 'pending'
            }
            if ($null -eq $queue.PSObject.Properties['error']) {
                $queue.PSObject.Properties.Add((New-Object 'PSNoteProperty' 'error', $null))
            }
            else {
                $queue.error = $null
            }
            $recovered++
            $queue | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $Path -Encoding UTF8
        }
    }

    Write-Host "Queue recovery: $recovered item(s) moved to pending."
}

function Get-QueueStatus {
    param([string] $Path)

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        Write-Host 'Queue: no pending.json'
        return
    }
    $queue = Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json
    $items = if ($null -ne $queue.PSObject.Properties['items']) {
        @($queue.items)
    }
    else {
        @($queue)
    }
    foreach ($state in @('pending', 'sending', 'sent', 'failed')) {
        $count = @($items | Where-Object {
            $stateProperty = $_.PSObject.Properties['state']
            $itemState = if ($null -ne $stateProperty) { [string] $stateProperty.Value } else { 'pending' }
            $itemState -eq $state
        }).Count
        Write-Host ("{0}: {1}" -f $state, $count)
    }
}

function Find-ClaudeElement {
    param(
        [System.Windows.Automation.AutomationElement] $Window,
        [System.Windows.Automation.ControlType] $ControlType,
        [string[]] $Names,
        [string] $AutomationId,
        [string] $ClassName
    )

    $matchingElements = @(
        foreach ($element in @(Get-ClaudeUiElements -Window $Window)) {
            try {
                $current = $element.Current
                if ($current.ControlType -ne $ControlType) {
                    continue
                }
                if ($current.IsOffscreen) {
                    continue
                }
                if ($Names.Count -gt 0 -and $current.Name -notin $Names) {
                    continue
                }
                if (-not [string]::IsNullOrEmpty($AutomationId) -and $current.AutomationId -ne $AutomationId) {
                    continue
                }
                if (-not [string]::IsNullOrEmpty($ClassName) -and $current.ClassName -notlike $ClassName) {
                    continue
                }
                $element
            }
            catch {
                Write-Verbose "Could not check a Claude UI element: $($_.Exception.Message)"
            }
        }
    )
    return $matchingElements
}

function Get-AccessiblePattern {
    param(
        [System.Windows.Automation.AutomationElement] $Element,
        [System.Windows.Automation.AutomationPattern] $Pattern
    )

    $patternObject = $null
    if (-not $Element.TryGetCurrentPattern($Pattern, [ref]$patternObject)) {
        return $null
    }
    return $patternObject
}

function Invoke-ClaudeControl {
    param([System.Windows.Automation.AutomationElement] $Element)

    if (-not $Element.Current.IsEnabled) {
        throw "The requested Claude control '$($Element.Current.Name)' is disabled."
    }

    $invokePattern = Get-AccessiblePattern -Element $Element -Pattern ([System.Windows.Automation.InvokePattern]::Pattern)
    if ($null -ne $invokePattern) {
        $invokePattern.Invoke()
        return
    }

    $controlName = [string] $Element.Current.Name
    $isRetryControl = Test-TryAgainText -Text $controlName
    if ($Element.Current.ControlType -notin @(
        [System.Windows.Automation.ControlType]::Button,
        [System.Windows.Automation.ControlType]::MenuItem
    ) -and -not $isRetryControl) {
        throw "Claude control '$($Element.Current.Name)' has no supported activation pattern."
    }

    try {
        Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop
        $Element.SetFocus()
        Start-Sleep -Milliseconds 100
        $targetRuntimeId = $Element.GetRuntimeId() -join ','
        $focused = [System.Windows.Automation.AutomationElement]::FocusedElement
        $focusMatchesTarget = $false
        for ($level = 0; $level -lt 6 -and $null -ne $focused; $level++) {
            if (($focused.GetRuntimeId() -join ',') -eq $targetRuntimeId) {
                $focusMatchesTarget = $true
                break
            }
            $focused = $script:Walker.GetParent($focused)
        }
        if (-not $focusMatchesTarget) {
            throw 'The target control did not receive keyboard focus.'
        }
        [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
    }
    catch {
        throw "Could not activate Claude control by keyboard: $($_.Exception.Message)"
    }
}

function Get-ClaudeComposer {
    param([System.Windows.Automation.AutomationElement] $Window)

    $composers = @(
        foreach ($element in @(Get-ClaudeUiElements -Window $Window)) {
            try {
                $current = $element.Current
                if ($current.ControlType -eq [System.Windows.Automation.ControlType]::Edit -and
                    $current.AutomationId -eq 'box' -and
                    $current.ClassName -like '*ProseMirror*' -and
                    $current.IsEnabled -and
                    -not $current.IsOffscreen) {
                    $element
                }
            }
            catch {
                Write-Verbose "Could not check a Claude composer: $($_.Exception.Message)"
            }
        }
    )
    if ($composers.Count -ne 1) {
        throw "Expected one active Claude message composer, found $($composers.Count). No queued message was sent."
    }
    return $composers[0]
}

function Set-ClaudeComposerText {
    param(
        [System.Windows.Automation.AutomationElement] $Composer,
        [string] $Message
    )

    $valuePattern = Get-AccessiblePattern -Element $Composer -Pattern ([System.Windows.Automation.ValuePattern]::Pattern)
    if ($null -eq $valuePattern) {
        throw 'Claude message composer does not expose a writable Value pattern. No queued message was sent.'
    }
    if (-not [string]::IsNullOrWhiteSpace($valuePattern.Current.Value)) {
        throw 'Claude composer already contains a draft. It was left unchanged; queued content was not sent.'
    }
    $valuePattern.SetValue($Message)
}

function Add-QueuedFile {
    param(
        [System.Windows.Automation.AutomationElement] $Window,
        [string] $FilePath
    )

    $addButtons = @(Find-ClaudeElement -Window $Window `
        -ControlType ([System.Windows.Automation.ControlType]::Button) `
        -Names @('Add files, connectors, and more'))
    if ($addButtons.Count -ne 1 -or -not $addButtons[0].Current.IsEnabled) {
        throw "Could not uniquely find the enabled Claude attachment button. No queued message was sent."
    }
    Invoke-ClaudeControl -Element $addButtons[0]
    Start-Sleep -Milliseconds 500

    $menuOptions = @(
        Find-ClaudeElement -Window $Window `
            -ControlType ([System.Windows.Automation.ControlType]::MenuItem) `
            -Names @('Add files', 'Upload file', 'Upload files', 'Attach files')
        Find-ClaudeElement -Window $Window `
            -ControlType ([System.Windows.Automation.ControlType]::Button) `
            -Names @('Add files', 'Upload file', 'Upload files', 'Attach files')
    )
    if ($menuOptions.Count -eq 0) {
        $menuOptions = @(
            foreach ($element in @(Get-ClaudeUiElements -Window $Window)) {
                try {
                    $current = $element.Current
                    if ($current.ControlType -in @(
                        [System.Windows.Automation.ControlType]::MenuItem,
                        [System.Windows.Automation.ControlType]::Button
                    ) -and
                        $current.Name -ne 'Add files, connectors, and more' -and
                        $current.Name -match '(?i)(add|upload|attach|choose).{0,30}(file|document)|(file|document).{0,30}(upload|attach)' -and
                        -not $current.IsOffscreen) {
                        $element
                    }
                }
                catch {
                    Write-Verbose "Could not inspect a Claude attachment menu item: $($_.Exception.Message)"
                }
            }
        )
    }
    if ($menuOptions.Count -ne 1) {
        throw "Could not uniquely identify Claude's add-file menu item (found $($menuOptions.Count)). No queued message was sent."
    }
    Invoke-ClaudeControl -Element $menuOptions[0]

    $fileDialog = $null
    $fileNameField = $null
    $openButton = $null
    $deadline = (Get-Date).AddSeconds(10)
    while ((Get-Date) -lt $deadline) {
        $topWindows = [System.Windows.Automation.AutomationElement]::RootElement.FindAll(
            [System.Windows.Automation.TreeScope]::Children,
            [System.Windows.Automation.Condition]::TrueCondition
        )
        foreach ($topWindow in $topWindows) {
            try {
                if ($topWindow.Current.ClassName -ne '#32770' -or
                    $topWindow.Current.Name -notmatch '^(Open|Choose files)$') {
                    continue
                }
                $fileDialog = $topWindow
                $edits = @(Find-ClaudeElement -Window $fileDialog `
                    -ControlType ([System.Windows.Automation.ControlType]::Edit) `
                    -Names @('File name:', 'File name'))
                $opens = @(Find-ClaudeElement -Window $fileDialog `
                    -ControlType ([System.Windows.Automation.ControlType]::Button) `
                    -Names @('Open'))
                if ($edits.Count -eq 1 -and $opens.Count -eq 1) {
                    $fileNameField = $edits[0]
                    $openButton = $opens[0]
                    break
                }
            }
            catch {
                Write-Verbose "Could not inspect a file picker: $($_.Exception.Message)"
            }
        }
        if ($null -ne $fileNameField -and $null -ne $openButton) {
            break
        }
        Start-Sleep -Milliseconds 250
    }
    if ($null -eq $fileNameField -or $null -eq $openButton) {
        throw 'Could not identify the Windows file picker controls. No queued message was sent.'
    }

    $fileNameValue = Get-AccessiblePattern -Element $fileNameField -Pattern ([System.Windows.Automation.ValuePattern]::Pattern)
    if ($null -eq $fileNameValue) {
        throw 'Windows file picker does not expose the expected accessible controls. No queued message was sent.'
    }
    $fileNameValue.SetValue('"' + $FilePath + '"')
    $fileDialogRuntimeId = $fileDialog.GetRuntimeId() -join ','
    Invoke-ClaudeControl -Element $openButton

    $closeDeadline = (Get-Date).AddSeconds(10)
    $dialogStillOpen = $true
    while ((Get-Date) -lt $closeDeadline) {
        $dialogStillOpen = $false
        $topWindows = [System.Windows.Automation.AutomationElement]::RootElement.FindAll(
            [System.Windows.Automation.TreeScope]::Children,
            [System.Windows.Automation.Condition]::TrueCondition
        )
        foreach ($topWindow in $topWindows) {
            try {
                if (($topWindow.GetRuntimeId() -join ',') -eq $fileDialogRuntimeId) {
                    $dialogStillOpen = $true
                    break
                }
            }
            catch {
                Write-Verbose "Could not recheck a top-level window: $($_.Exception.Message)"
            }
        }
        if (-not $dialogStillOpen) {
            break
        }
        Start-Sleep -Milliseconds 250
    }
    if ($dialogStillOpen) {
        throw 'The Windows file picker did not close after selecting the attachment. No queued message was sent.'
    }
}

function Send-QueuedInput {
    param(
        [System.Windows.Automation.AutomationElement] $Window,
        [pscustomobject] $Queue
    )

    $composer = Get-ClaudeComposer -Window $Window
    $composerValue = Get-AccessiblePattern -Element $composer -Pattern ([System.Windows.Automation.ValuePattern]::Pattern)
    if ($null -eq $composerValue) {
        throw 'Claude message composer does not expose a readable Value pattern. No queued message was sent.'
    }
    if (-not [string]::IsNullOrWhiteSpace($composerValue.Current.Value)) {
        throw 'Claude composer already contains a draft. It was left unchanged; queued content was not sent.'
    }

    foreach ($file in $Queue.Attachments) {
        Add-QueuedFile -Window $Window -FilePath $file
    }

    if (-not [string]::IsNullOrWhiteSpace($Queue.Message)) {
        Set-ClaudeComposerText -Composer $composer -Message $Queue.Message
    }

    $sendButtons = @(Find-ClaudeElement -Window $Window `
        -ControlType ([System.Windows.Automation.ControlType]::Button) `
        -Names @('Send message', 'Send'))
    if ($sendButtons.Count -ne 1 -or -not $sendButtons[0].Current.IsEnabled) {
        throw "Could not uniquely find an enabled Claude send button. Queued content remains in the composer; no send was attempted."
    }
    Invoke-ClaudeControl -Element $sendButtons[0]
}

function Save-QueueArchive {
    param([pscustomobject] $Queue)

    $onDiskQueue = Get-QueuedInput -Path $Queue.Path
    if ($null -eq $onDiskQueue -or $onDiskQueue.Fingerprint -ne $Queue.Fingerprint) {
        throw 'The queued message was sent, but the queue manifest changed and was left in place.'
    }
    $Queue = $onDiskQueue
    $queueDirectory = Split-Path -Parent $Queue.Path
    $sentDirectory = Join-Path $queueDirectory 'sent'
    if (-not (Test-Path -LiteralPath $sentDirectory -PathType Container)) {
        New-Item -ItemType Directory -Path $sentDirectory -Force | Out-Null
    }
    $archiveName = '{0}-{1}.json' -f (
        if ($Queue.ItemId) { $Queue.ItemId } else { 'pending' }
    ), (Get-Date -Format 'yyyyMMdd-HHmmssfff')
    $archivePath = Join-Path $sentDirectory $archiveName
    $queueObject = $Queue.Queue
    if ($null -ne $queueObject.PSObject.Properties['items']) {
        if ($null -eq $Queue.Item.PSObject.Properties['state']) {
            $Queue.Item.PSObject.Properties.Add((New-Object 'PSNoteProperty' 'state', 'sent'))
        }
        else {
            $Queue.Item.state = 'sent'
        }
        if ($null -eq $Queue.Item.PSObject.Properties['error']) {
            $Queue.Item.PSObject.Properties.Add((New-Object 'PSNoteProperty' 'error', $null))
        }
        else {
            $Queue.Item.error = $null
        }
        $archivePayload = [pscustomobject]@{
            version = 1
            item = $Queue.Item
        }
        $archivePayload | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $archivePath -Encoding UTF8
        $remaining = @(
            for ($index = 0; $index -lt $queueObject.items.Count; $index++) {
                if ($index -ne $Queue.ItemIndex) {
                    $queueObject.items[$index]
                }
            }
        )
        if ($remaining.Count -gt 0) {
            $queueObject.items = $remaining
            $queueObject | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $Queue.Path -Encoding UTF8
        }
        else {
            Remove-Item -LiteralPath $Queue.Path -Force
        }
    }
    else {
        Move-Item -LiteralPath $Queue.Path -Destination $archivePath -ErrorAction Stop
    }
    Write-Host "Queued input archived to '$archivePath'."
}

function Confirm-QueuedInput {
    param(
        [pscustomobject] $Queue,
        [switch] $RequireConfirmation
    )

    Write-Host ''
    Write-Host 'A queued follow-up will be sent as a new Claude message (the Continue button will not be clicked):'
    if (-not [string]::IsNullOrWhiteSpace($Queue.Message)) {
        Write-Host '--- Queued message ---'
        Write-Host $Queue.Message
        Write-Host '----------------------'
    }
    foreach ($file in $Queue.Attachments) {
        Write-Host "Attachment: $file"
    }
    if (-not $RequireConfirmation) {
        Write-Host 'Queue approved automatically; sending without a terminal prompt.'
        return $true
    }
    $confirmation = Read-Host "Type SEND to confirm; anything else leaves the queue untouched"
    return $confirmation -ceq 'SEND'
}

function Find-ContinueButtonForStatus {
    param(
        [System.Windows.Automation.AutomationElement] $StatusElement,
        [switch] $AllowVariants
    )

    $ancestor = $StatusElement
    for ($level = 0; $level -lt 8 -and $null -ne $ancestor; $level++) {
        try {
            $buttons = $ancestor.FindAll(
                [System.Windows.Automation.TreeScope]::Descendants,
                $script:ButtonCondition
            )
            $matchingButtons = @(
                foreach ($button in $buttons) {
                    $name = [string] $button.Current.Name
                    $automationId = [string] $button.Current.AutomationId
                    $normalizedAutomationId = $automationId.Trim().ToLowerInvariant()
                    $stableNameMatch = (
                        $normalizedAutomationId -eq 'continue' -or
                        $normalizedAutomationId -like 'continue-*' -or
                        $normalizedAutomationId -like 'continue_*'
                    )
                    $normalizedName = $name.Trim().ToLowerInvariant()
                    $variantMatch = $false
                    if ($AllowVariants) {
                        $variantMatch = (
                            $normalizedName -eq 'continue' -or
                            $normalizedName -like 'continue *' -or
                            $normalizedName -in @('resume', 'continue then')
                        )
                    }
                    $exactContinueMatch = $normalizedName -eq 'continue'
                    $allowedAutomationMatch = $AllowVariants -and $stableNameMatch
                    if ($exactContinueMatch -or $allowedAutomationMatch -or $variantMatch) {
                        if (-not (Test-TryAgainText -Text $name)) {
                            $button
                        }
                    }
                }
            )

            if ($matchingButtons.Count -gt 0) {
                if ($matchingButtons.Count -eq 1 -and $matchingButtons[0].Current.IsEnabled) {
                    return $matchingButtons[0]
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
    [CmdletBinding(SupportsShouldProcess = $true)]
    param(
        [bool] $AllowClick = $true,
        [string] $QueuePath,
        [string] $DeclinedQueueFingerprint,
        [switch] $RequireQueueConfirmation
    )

    $windows = @(Get-ClaudeWindows)
    if ($windows.Count -eq 0) {
        Write-Host 'Claude window not found. Open Claude Desktop and try again.'
        return [pscustomobject]@{
            WindowFound = $false
            NoticePresent = $false
            Clicked = $false
            QueueSent = $false
            QueueDeclined = $false
            QueueFingerprint = $null
        }
    }

    $noticePresent = $false
    foreach ($window in $windows) {
        foreach ($status in @(Get-StatusElements -Window $window)) {
            $noticePresent = $true
            $statusText = [string] $status.Current.Name
            if (Test-ActiveUsageLimitText -Text $statusText) {
                Write-Host "Active usage-limit pause detected; no Continue or queue action until the limit resets. Checked at $(Get-Date -Format 'HH:mm:ss')."
                continue
            }
            if (-not (Test-ResumeUsageText -Text $statusText)) {
                continue
            }
            if (-not $AllowClick) {
                continue
            }

            $queue = Get-QueuedInput -Path $QueuePath
            $button = Find-ContinueButtonForStatus `
                -StatusElement $status `
                -AllowVariants ($null -ne $queue)
            if ($null -ne $button) {
                if ($null -ne $queue) {
                    if ($queue.State -in @('sending', 'failed')) {
                        Write-Host "Queued follow-up is '$($queue.State)' and will not be sent again until recovered."
                        return [pscustomobject]@{
                            WindowFound = $true
                            NoticePresent = $true
                            Clicked = $false
                            QueueSent = $false
                            QueueDeclined = $false
                            QueueFingerprint = $null
                        }
                    }
                    if ($queue.Fingerprint -eq $DeclinedQueueFingerprint) {
                        Write-Host 'Queued follow-up was not confirmed. Waiting without clicking Continue.'
                        return [pscustomobject]@{
                            WindowFound = $true
                            NoticePresent = $true
                            Clicked = $false
                            QueueSent = $false
                            QueueDeclined = $false
                            QueueFingerprint = $queue.Fingerprint
                        }
                    }

                    if (-not (Confirm-QueuedInput -Queue $queue -RequireConfirmation:$RequireQueueConfirmation)) {
                        return [pscustomobject]@{
                            WindowFound = $true
                            NoticePresent = $true
                            Clicked = $false
                            QueueSent = $false
                            QueueDeclined = $true
                            QueueFingerprint = $queue.Fingerprint
                        }
                    }

                    $latestQueue = Get-QueuedInput -Path $QueuePath
                    if ($null -eq $latestQueue -or $latestQueue.Fingerprint -ne $queue.Fingerprint) {
                        Write-Host 'Queued follow-up changed after confirmation; it will not be sent.'
                        return [pscustomobject]@{
                            WindowFound = $true
                            NoticePresent = $true
                            Clicked = $false
                            QueueSent = $false
                            QueueDeclined = $true
                            QueueFingerprint = $null
                        }
                    }

                    if ($PSCmdlet.ShouldProcess('Claude Desktop', 'Send the confirmed queued message and attachments as a new message')) {
                        Set-QueueItemState -Queue $latestQueue -State 'sending'
                        try {
                            Send-QueuedInput -Window $window -Queue $latestQueue
                            Save-QueueArchive -Queue $latestQueue
                        }
                        catch {
                            Set-QueueItemState -Queue $latestQueue -State 'failed' -ErrorMessage $_.Exception.Message
                            Write-ProjectLog -Message "QUEUE_FAILED $($_.Exception.Message)"
                            Send-ProjectNotification -Message 'Queued follow-up failed'
                            throw
                        }
                        Write-Host "Queued follow-up sent to Claude at $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss'). Continue was not clicked."
                        Write-ProjectLog -Message 'QUEUE_SENT'
                        Send-ProjectNotification -Message 'Queued follow-up sent'
                        return [pscustomobject]@{
                            WindowFound = $true
                            NoticePresent = $true
                            Clicked = $false
                            QueueSent = $true
                            QueueDeclined = $false
                            QueueFingerprint = $queue.Fingerprint
                        }
                    }

                    return [pscustomobject]@{
                        WindowFound = $true
                        NoticePresent = $true
                        Clicked = $false
                        QueueSent = $false
                        QueueDeclined = $true
                        QueueFingerprint = $queue.Fingerprint
                    }
                }

                $windowName = $window.Current.Name
                if ($PSCmdlet.ShouldProcess($windowName, 'Click the enabled Continue button beside the usage-limit notice')) {
                    Invoke-ClaudeControl -Element $button
                    Write-Host "Continue clicked in Claude at $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')."
                    return [pscustomobject]@{
                        WindowFound = $true
                        NoticePresent = $true
                        Clicked = $true
                        QueueSent = $false
                        QueueDeclined = $false
                        QueueFingerprint = $null
                    }
                }
            }
        }
    }

    if (-not $noticePresent -and $AllowClick) {
        foreach ($window in $windows) {
            $retryElements = @(Get-TryAgainElements -Window $window)
            if ($retryElements.Count -ne 1) {
                continue
            }

            $retryElement = $retryElements[0]
            $queue = Get-QueuedInput -Path $QueuePath
            if ($null -ne $queue) {
                if ($queue.State -in @('sending', 'failed')) {
                    Write-Host "Queued follow-up is '$($queue.State)' and will not be sent again until recovered."
                    return [pscustomobject]@{
                        WindowFound = $true
                        NoticePresent = $false
                        Clicked = $false
                        QueueSent = $false
                        QueueDeclined = $false
                        QueueFingerprint = $null
                    }
                }
                if ($queue.Fingerprint -eq $DeclinedQueueFingerprint) {
                    Write-Host 'Queued follow-up was not confirmed. Waiting without clicking Try again.'
                    return [pscustomobject]@{
                        WindowFound = $true
                        NoticePresent = $false
                        Clicked = $false
                        QueueSent = $false
                        QueueDeclined = $false
                        QueueFingerprint = $queue.Fingerprint
                    }
                }
                if (-not (Confirm-QueuedInput -Queue $queue -RequireConfirmation:$RequireQueueConfirmation)) {
                    return [pscustomobject]@{
                        WindowFound = $true
                        NoticePresent = $false
                        Clicked = $false
                        QueueSent = $false
                        QueueDeclined = $true
                        QueueFingerprint = $queue.Fingerprint
                    }
                }

                $latestQueue = Get-QueuedInput -Path $QueuePath
                if ($null -eq $latestQueue -or $latestQueue.Fingerprint -ne $queue.Fingerprint) {
                    Write-Host 'Queued follow-up changed after confirmation; it will not be sent.'
                    return [pscustomobject]@{
                        WindowFound = $true
                        NoticePresent = $false
                        Clicked = $false
                        QueueSent = $false
                        QueueDeclined = $true
                        QueueFingerprint = $null
                    }
                }

                if ($PSCmdlet.ShouldProcess('Claude Desktop', 'Send the confirmed queued message after usage-limit retry readiness')) {
                    Set-QueueItemState -Queue $latestQueue -State 'sending'
                    try {
                        Send-QueuedInput -Window $window -Queue $latestQueue
                        Save-QueueArchive -Queue $latestQueue
                    }
                    catch {
                        Set-QueueItemState -Queue $latestQueue -State 'failed' -ErrorMessage $_.Exception.Message
                        Write-ProjectLog -Message "QUEUE_FAILED $($_.Exception.Message)"
                        Send-ProjectNotification -Message 'Queued follow-up failed'
                        throw
                    }
                    Write-Host "Queued follow-up sent after retry readiness at $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')."
                    Write-ProjectLog -Message 'QUEUE_SENT'
                    Send-ProjectNotification -Message 'Queued follow-up sent'
                    return [pscustomobject]@{
                        WindowFound = $true
                        NoticePresent = $false
                        Clicked = $false
                        QueueSent = $true
                        QueueDeclined = $false
                        QueueFingerprint = $queue.Fingerprint
                    }
                }
            }
            elseif ($PSCmdlet.ShouldProcess($window.Current.Name, 'Activate the enabled Try again control after usage becomes available')) {
                Invoke-ClaudeControl -Element $retryElement
                Write-Host "Try again activated in Claude at $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')."
                return [pscustomobject]@{
                    WindowFound = $true
                    NoticePresent = $false
                    Clicked = $true
                    QueueSent = $false
                    QueueDeclined = $false
                    QueueFingerprint = $null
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
        QueueSent = $false
        QueueDeclined = $false
        QueueFingerprint = $null
    }
}

if ($RecoverQueue) {
    Write-Warning 'Recovery is manual. Only continue if delivery is known not to have occurred.'
    Reset-QueueItemStates -Path $QueueFile
    exit 0
}

if ($QueueStatus) {
    Get-QueueStatus -Path $QueueFile
    exit 0
}

if ($Inspect) {
    $windows = @(Get-ClaudeWindows)
    if ($windows.Count -eq 0) {
        Write-Host 'Claude window not found. Open Claude Desktop and try again.'
        exit 1
    }

    Write-Host 'Inspect mode only reads UI control metadata. It will not click or type.'
    foreach ($window in $windows) {
        Show-ClaudeUiInspection -Window $window
    }
    exit 0
}

if ($Once) {
    Invoke-AutoContinueCheck `
        -QueuePath $QueueFile `
        -RequireQueueConfirmation:$RequireQueueConfirmation | Out-Null
    exit 0
}

Write-Host "Watching Claude for an enabled Continue button every $CheckIntervalSeconds seconds. Press Ctrl+C to stop."
$waitingForNoticeToClear = $false
$declinedQueueFingerprint = $null
while ($true) {
    $result = Invoke-AutoContinueCheck `
        -AllowClick (-not $waitingForNoticeToClear) `
        -QueuePath $QueueFile `
        -DeclinedQueueFingerprint $declinedQueueFingerprint `
        -RequireQueueConfirmation:$RequireQueueConfirmation
    if ($result.QueueDeclined) {
        $declinedQueueFingerprint = $result.QueueFingerprint
        Write-Host 'Queue left untouched. Change the queue file to request confirmation again.'
    }

    if ($result.Clicked -or $result.QueueSent) {
        $waitingForNoticeToClear = $true
        $declinedQueueFingerprint = $null
        Write-Host 'Monitoring continues; additional actions are disabled until the usage-limit notice clears.'
    }
    if ($result.WindowFound -and -not $result.NoticePresent) {
        if ($waitingForNoticeToClear) {
            Write-Host 'The usage-limit notice cleared. Monitoring is armed for a future pause.'
        }
        $waitingForNoticeToClear = $false
        $declinedQueueFingerprint = $null
    }

    Start-Sleep -Seconds $CheckIntervalSeconds
}
