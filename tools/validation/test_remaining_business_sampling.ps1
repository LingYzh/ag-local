$ErrorActionPreference = 'Stop'
$taskRoot = 'D:\ag-local'
$taskSourcePath = Join-Path $taskRoot 'tools\lab\start-official-sdk-sample.ps1'
$taskBeforePath = Join-Path $taskRoot 'qa\h08-remaining-sampling-20261031\tooling\source-before\start-official-sdk-sample.ps1'
$taskWrapperPath = Join-Path $taskRoot 'tools\lab\start-official-remaining-sample.ps1'
$taskChecks = 0
function Assert-TaskTest([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
    $script:taskChecks++
}
function Assert-TaskThrows([scriptblock]$Action, [string]$Message) {
    $taskThrown = $false
    try { & $Action } catch { $taskThrown = $true }
    Assert-TaskTest $taskThrown $Message
}
function Import-TaskSamplingHelpers([string]$Path, [bool]$Remaining) {
    $taskText = [IO.File]::ReadAllText($Path)
    $taskTokens = $null; $taskErrors = $null
    $taskAst = [Management.Automation.Language.Parser]::ParseInput($taskText, [ref]$taskTokens, [ref]$taskErrors)
    if (@($taskErrors).Count -ne 0) { throw 'Sampler parse failed.' }
    $taskNames = @('Get-TaskHallNavigationPlan','Get-TaskBattleSamplingPlan','Get-TaskGeneralBusinessSamplingPlan','Get-TaskGapCompletionSamplingPlan','Get-TaskSamplingPlan','New-TaskNavigationMarker','ConvertTo-TaskNavigationTimelineJson','ConvertTo-TaskNavigationResponseStatus')
    if ($Remaining) { $taskNames += 'Get-TaskRemainingBusinessSamplingPlan' }
    foreach ($taskName in $taskNames) {
        $taskFunction = $taskAst.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $taskName }, $true)
        if ($null -eq $taskFunction) { throw ('Missing helper: ' + $taskName) }
        $taskCode = $taskFunction.Extent.Text -replace ('^function ' + [regex]::Escape($taskName)), ('function global:' + $taskName)
        . ([scriptblock]::Create($taskCode))
    }
}
$taskLegacyPurposes = @('hall-navigation','role-detail-completion','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin')
Import-TaskSamplingHelpers $taskBeforePath $false
$taskLegacyPlans = @{}
foreach ($taskPurpose in $taskLegacyPurposes) { $taskLegacyPlans[$taskPurpose] = ConvertTo-Json -InputObject @(Get-TaskSamplingPlan -Purpose $taskPurpose) -Depth 5 -Compress }
Import-TaskSamplingHelpers $taskSourcePath $true
foreach ($taskPurpose in $taskLegacyPurposes) {
    Assert-TaskTest ((ConvertTo-Json -InputObject @(Get-TaskSamplingPlan -Purpose $taskPurpose) -Depth 5 -Compress) -ceq $taskLegacyPlans[$taskPurpose]) ('Legacy plan changed: ' + $taskPurpose)
}
$taskBeforeText = [IO.File]::ReadAllText($taskBeforePath)
$taskAfterText = [IO.File]::ReadAllText($taskSourcePath)
$taskTokens = $null; $taskErrors = $null
$taskBeforeAst = [Management.Automation.Language.Parser]::ParseInput($taskBeforeText, [ref]$taskTokens, [ref]$taskErrors)
$taskAfterAst = [Management.Automation.Language.Parser]::ParseInput($taskAfterText, [ref]$taskTokens, [ref]$taskErrors)
$taskBeforeRewards = $taskBeforeAst.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Get-TaskRewardsSamplingPlan' }, $true)
$taskAfterRewards = $taskAfterAst.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Get-TaskRewardsSamplingPlan' }, $true)
Assert-TaskTest ($null -ne $taskBeforeRewards -and $null -ne $taskAfterRewards -and $taskBeforeRewards.Extent.Text -ceq $taskAfterRewards.Extent.Text) 'Legacy task-rewards plan changed.'
$taskExpected = @('login-hall','home-room-statistics','home-layout-before','home-layout-save','home-layout-restored','home-template-inspect','canteen-before','canteen-actions','idol-minigame-inspect','hero-package-eligibility','entitlement-eligibility','state-after','hall-idle-exit')
$taskMain = @(Get-TaskSamplingPlan -Purpose 'remaining-business')
$taskCold = @(Get-TaskSamplingPlan -Purpose 'remaining-business-relogin')
Assert-TaskTest ((($taskMain | ForEach-Object { $_.stepcode }) -join ',') -ceq ($taskExpected -join ',')) 'Main plan order changed.'
Assert-TaskTest ((($taskCold | ForEach-Object { $_.stepcode }) -join ',') -ceq 'login-hall,changed-pages-readonly,hall-idle-exit') 'Relogin plan order changed.'
Assert-TaskTest ($taskMain[1].instruction -match 'fresh read-only screenshots' -and $taskMain[2].instruction -match 'complete existing layout') 'Fresh room evidence required.'
Assert-TaskTest ($taskMain[3].instruction -match 'zero cost and reversible' -and $taskMain[4].instruction -match 'exact original') 'Layout edit and restore boundary required.'
Assert-TaskTest ($taskMain[5].instruction -match 'Do not create, delete, upload, or share') 'Template must remain inspect-only.'
Assert-TaskTest ($taskMain[7].instruction -match 'clearly free' -and $taskMain[7].instruction -match 'commission rewards and the accrued operating income separately' -and $taskMain[7].instruction -match 'root decision') 'Canteen cost boundary required.'
Assert-TaskTest ($taskMain[8].instruction -match 'free local rhythm non-combat' -and $taskMain[8].instruction -match 'PvP') 'Minigame boundary required.'
Assert-TaskTest ($taskMain[9].instruction -match 'Do not consume' -and $taskMain[10].instruction -match 'do not buy') 'Package and entitlement boundary required.'
Assert-TaskTest ($taskCold[1].instruction -match 'actually changed' -and $taskCold[1].instruction -match 'Do not repeat') 'Relogin must be read-only and limited to changes.'
Assert-TaskTest ($taskMain[12].instruction -match 'Wait 5 seconds' -and $taskMain[12].instruction -match 'older Wireshark') 'Capture stop boundary required.'
$taskOne = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc '2026-10-31T00:00:00Z' -EndUtc '2026-10-31T00:00:01Z' -Status 'done' -Purpose 'remaining-business'
$taskTwo = New-TaskNavigationMarker -StepCode 'home-room-statistics' -StartUtc '2026-10-31T00:00:02Z' -EndUtc '2026-10-31T00:00:03Z' -Status 'skipped' -Purpose 'remaining-business'
$taskRows = ConvertFrom-Json -InputObject (ConvertTo-TaskNavigationTimelineJson -Markers @($taskOne,$taskTwo) -Purpose 'remaining-business')
Assert-TaskTest ($taskRows.Count -eq 2 -and $taskRows[1].status -ceq 'skipped') 'Skipped marker must remain skipped.'
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($taskTwo) -Purpose 'remaining-business' } 'Out-of-order marker accepted.'
$taskWrongPurpose = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc '2026-10-31T00:00:00Z' -EndUtc '2026-10-31T00:00:01Z' -Status 'done' -Purpose 'remaining-business-relogin'
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($taskWrongPurpose) -Purpose 'remaining-business' } 'Wrong-purpose marker accepted.'
Assert-TaskThrows { New-TaskNavigationMarker -StepCode 'home-template-inspect' -StartUtc '2026-10-31T00:00:00Z' -EndUtc '2026-10-31T00:00:01Z' -Status 'done' -Purpose 'remaining-business-relogin' } 'Wrong-purpose step accepted.'
$taskOverlap = New-TaskNavigationMarker -StepCode 'home-room-statistics' -StartUtc '2026-10-30T23:59:59Z' -EndUtc '2026-10-31T00:00:02Z' -Status 'done' -Purpose 'remaining-business'
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($taskOne,$taskOverlap) -Purpose 'remaining-business' } 'Overlapping timestamps accepted.'
$taskTampered = [pscustomobject][ordered]@{ stepcode='login-hall'; start_utc='2026-10-31T00:00:00Z'; end_utc='2026-10-31T00:00:01Z'; status='done'; purpose='remaining-business'; extra=1 }
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($taskTampered) -Purpose 'remaining-business' } 'Extra marker fields accepted.'
$taskSource = [IO.File]::ReadAllText($taskSourcePath)
$taskWrapper = [IO.File]::ReadAllText($taskWrapperPath)
Assert-TaskTest (-not ([IO.File]::ReadAllBytes($taskSourcePath) | Where-Object { $_ -gt 127 })) 'Sampler must be ASCII.'
Assert-TaskTest (-not ([IO.File]::ReadAllBytes($taskWrapperPath) | Where-Object { $_ -gt 127 })) 'Wrapper must be ASCII.'
Assert-TaskTest ($taskWrapper -match '\$CaptureDurationSeconds = 3600' -and $taskWrapper -match 'Get-NetRoute' -and $taskWrapper -match 'Get-NetAdapter') 'Wrapper default route or duration changed.'
$taskTokens = $null; $taskErrors = $null
$taskGuardAst = [Management.Automation.Language.Parser]::ParseInput($taskSource, [ref]$taskTokens, [ref]$taskErrors)
$taskMissingInterfaceNodes = @($taskGuardAst.FindAll({ param($node) $node -is [Management.Automation.Language.IfStatementAst] }, $true) | Where-Object { $_.Clauses[0].Item1.Extent.Text.Trim().Contains('$taskRemainingBusinessRequested') -and $_.Clauses[0].Item1.Extent.Text.Trim().Contains('$taskCanteenSamplingRequested') -and $_.Clauses[0].Item1.Extent.Text.Trim().Contains("-eq 'Capture'") -and $_.Clauses[0].Item1.Extent.Text.Trim().Contains('$PrepareOnly') -and $_.Clauses[0].Item1.Extent.Text.Trim().Contains('$taskCaptureInterfaces.Count -eq 0') })
Assert-TaskTest ($taskMissingInterfaceNodes.Count -eq 1) 'Remaining/canteen capture must have one missing-interface guard.'
function Invoke-TaskMissingInterfaceGuard([scriptblock]$Guard, [bool]$Remaining, [bool]$Canteen, [string]$Mode, [bool]$PrepareOnly, [string[]]$CaptureInterfaces) {
    $taskRemainingBusinessRequested = $Remaining
    $taskCanteenSamplingRequested = $Canteen
    $taskCaptureInterfaces = @($CaptureInterfaces)
    . $Guard
}
$taskMissingInterfaceGuard = [scriptblock]::Create($taskMissingInterfaceNodes[0].Extent.Text)
Assert-TaskThrows { Invoke-TaskMissingInterfaceGuard -Guard $taskMissingInterfaceGuard -Remaining $true -Canteen $false -Mode 'Capture' -PrepareOnly $false -CaptureInterfaces ([string[]]@()) } 'Remaining business Capture without interfaces must fail before client start.'
Assert-TaskTest ((Invoke-TaskMissingInterfaceGuard -Guard $taskMissingInterfaceGuard -Remaining $true -Canteen $false -Mode 'Preview' -PrepareOnly $false -CaptureInterfaces ([string[]]@())) -eq $null) 'Remaining business Preview must not require capture interfaces.'
Assert-TaskTest ((Invoke-TaskMissingInterfaceGuard -Guard $taskMissingInterfaceGuard -Remaining $true -Canteen $false -Mode 'Capture' -PrepareOnly $true -CaptureInterfaces ([string[]]@())) -eq $null) 'Remaining business PrepareOnly must not require capture interfaces.'
Assert-TaskTest ((Invoke-TaskMissingInterfaceGuard -Guard $taskMissingInterfaceGuard -Remaining $true -Canteen $false -Mode 'Capture' -PrepareOnly $false -CaptureInterfaces @('fixture-npf')) -eq $null) 'Remaining business Capture with one interface must pass the missing-interface guard.'
Assert-TaskThrows { Invoke-TaskMissingInterfaceGuard -Guard $taskMissingInterfaceGuard -Remaining $false -Canteen $true -Mode 'Capture' -PrepareOnly $false -CaptureInterfaces ([string[]]@()) } 'Canteen Capture without interfaces must fail before client start.'
$taskFail = $taskSource.IndexOf("capture_verification = 'failed-before-client-start'", [StringComparison]::Ordinal)
$taskClient = $taskSource.IndexOf('$taskStart = New-Object Diagnostics.ProcessStartInfo', [StringComparison]::Ordinal)
Assert-TaskTest ($taskFail -ge 0 -and $taskClient -gt $taskFail -and $taskSource.Substring($taskFail,$taskClient-$taskFail).Contains('The client was not started')) 'Header failure must precede and block client start.'
$taskTokens = $null; $taskErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseInput($taskSource, [ref]$taskTokens, [ref]$taskErrors)
$taskFailureClauses = @($taskAst.FindAll({ param($node) $node -is [Management.Automation.Language.IfStatementAst] }, $true) | ForEach-Object { $_.Clauses } | Where-Object { $_.Item1.Extent.Text.Trim() -ceq '-not $taskCaptureVerified -or $taskCaptureProcess.HasExited' })
Assert-TaskTest ($taskFailureClauses.Count -eq 1) 'Capture verification failure branch must be unique.'
$taskCaptureVerified = $false
$taskCaptureProcess = [pscustomobject]@{ HasExited=$false }
$taskCaptureProcess | Add-Member -MemberType ScriptMethod -Name Dispose -Value { }
$taskRecord = @{}
$taskRun = 'synthetic-run'
$taskRecordPath = [IO.Path]::GetTempFileName()
$taskFakeClientStarted = $false
try {
    $taskFailureBody = $taskFailureClauses[0].Item2.Extent.Text
    try { . ([scriptblock]::Create($taskFailureBody.Substring(1, $taskFailureBody.Length - 2))); $taskFakeClientStarted = $true } catch { }
    $taskFailedRecord = [IO.File]::ReadAllText($taskRecordPath) | ConvertFrom-Json
    Assert-TaskTest (-not $taskFakeClientStarted -and -not $taskFailedRecord.capture_header_verified -and $taskFailedRecord.capture_verification -ceq 'failed-before-client-start') 'Bad header must persist failure and block client start.'
} finally { Remove-Item -LiteralPath $taskRecordPath -Force }
Write-Output ('Passed ' + $taskChecks + ' remaining-business pure checks; no client or capture was started.')
