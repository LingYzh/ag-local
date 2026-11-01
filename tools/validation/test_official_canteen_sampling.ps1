$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$taskSourcePath = Join-Path $taskRoot 'tools\lab\start-official-sdk-sample.ps1'
$taskWrapperPath = Join-Path $taskRoot 'tools\lab\start-official-canteen-sample.ps1'
$taskBeforePath = Join-Path $taskRoot 'qa\h08-canteen-sampling-20261101\prepare\start-official-sdk-sample.before.ps1'
$taskChecks = 0
$taskTokens = $null
$taskErrors = $null

function Assert-TaskTest([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
    $script:taskChecks++
}

function Assert-TaskThrows([scriptblock]$Action, [string]$Message) {
    $taskThrown = $false
    try { & $Action } catch { $taskThrown = $true }
    Assert-TaskTest $taskThrown $Message
}

function Import-TaskSamplingHelpers([string]$Path) {
    $taskText = [IO.File]::ReadAllText($Path)
    $taskTokens = $null
    $taskErrors = $null
    $taskAst = [Management.Automation.Language.Parser]::ParseInput($taskText, [ref]$taskTokens, [ref]$taskErrors)
    if (@($taskErrors).Count -ne 0) { throw ('Sampler parse failed: ' + $Path) }
    $taskNames = @('Get-TaskHallNavigationPlan','Get-TaskBattleSamplingPlan','Get-TaskGeneralBusinessSamplingPlan','Get-TaskGapCompletionSamplingPlan','Get-TaskSamplingPlan','Get-TaskRewardsSamplingPlan','Get-TaskRemainingBusinessSamplingPlan','Get-TaskCanteenSamplingPlan','New-TaskNavigationMarker','ConvertTo-TaskNavigationTimelineJson','ConvertTo-TaskNavigationResponseStatus')
    foreach ($taskName in $taskNames) {
        $taskFunction = $taskAst.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $taskName }, $true)
        if ($null -eq $taskFunction) {
            if ($taskName -eq 'Get-TaskCanteenSamplingPlan') { continue }
            throw ('Missing helper: ' + $taskName)
        }
        $taskCode = $taskFunction.Extent.Text -replace ('^function ' + [regex]::Escape($taskName)), ('function global:' + $taskName)
        . ([scriptblock]::Create($taskCode))
    }
}

function Assert-TaskPurposeValidateSet([Management.Automation.Language.Ast]$Ast, [string]$FunctionName) {
    if ($FunctionName -eq '<script>') {
        $taskFunction = $Ast
        $taskParameters = $taskAstParamBlock = $Ast.ParamBlock.Parameters
    } else {
        $taskFunction = $Ast.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $FunctionName }, $true)
        if ($null -eq $taskFunction) { throw ('Missing purpose function: ' + $FunctionName) }
        $taskParameters = $taskFunction.Parameters
    }
    $taskPurposeParameter = @($taskParameters | Where-Object { $_.Name.VariablePath.UserPath -eq 'Purpose' }) | Select-Object -First 1
    if ($null -eq $taskPurposeParameter) { throw ('Purpose parameter missing: ' + $FunctionName) }
    $taskAttributes = @($taskPurposeParameter.Attributes | Where-Object { $_.TypeName.Name -eq 'ValidateSet' })
    $taskValues = @($taskAttributes | ForEach-Object { $_.PositionalArguments } | ForEach-Object { $_.Value })
    Assert-TaskTest ($taskValues -contains 'canteen-producers' -and $taskValues -contains 'canteen-producers-relogin') ('Purpose ValidateSet missing canteen values: ' + $FunctionName)
}

$taskLegacyPurposes = @('hall-navigation','role-detail-completion','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin')
Import-TaskSamplingHelpers $taskBeforePath
$taskLegacyPlans = @{}
foreach ($taskPurpose in $taskLegacyPurposes) { $taskLegacyPlans[$taskPurpose] = ConvertTo-Json -InputObject @(Get-TaskSamplingPlan -Purpose $taskPurpose) -Depth 5 -Compress }
$taskBeforeAst = [Management.Automation.Language.Parser]::ParseInput([IO.File]::ReadAllText($taskBeforePath), [ref]$taskTokens, [ref]$taskErrors)
$taskBeforeRewards = $taskBeforeAst.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Get-TaskRewardsSamplingPlan' }, $true)

Import-TaskSamplingHelpers $taskSourcePath
$taskSourceText = [IO.File]::ReadAllText($taskSourcePath)
$taskWrapperText = [IO.File]::ReadAllText($taskWrapperPath)
$taskAst = [Management.Automation.Language.Parser]::ParseInput($taskSourceText, [ref]$taskTokens, [ref]$taskErrors)
$taskWrapperAst = [Management.Automation.Language.Parser]::ParseInput($taskWrapperText, [ref]$taskTokens, [ref]$taskErrors)
Assert-TaskTest (@($taskErrors).Count -eq 0) 'Sampler or wrapper parse failed.'

foreach ($taskPurpose in $taskLegacyPurposes) {
    Assert-TaskTest ((ConvertTo-Json -InputObject @(Get-TaskSamplingPlan -Purpose $taskPurpose) -Depth 5 -Compress) -ceq $taskLegacyPlans[$taskPurpose]) ('Legacy plan changed: ' + $taskPurpose)
}
$taskAfterRewards = $taskAst.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Get-TaskRewardsSamplingPlan' }, $true)
Assert-TaskTest ($null -ne $taskBeforeRewards -and $null -ne $taskAfterRewards -and $taskBeforeRewards.Extent.Text -ceq $taskAfterRewards.Extent.Text) 'Legacy task-rewards plan changed.'

Assert-TaskPurposeValidateSet $taskAst '<script>'
foreach ($taskFunctionName in @('Get-TaskCanteenSamplingPlan','Get-TaskSamplingPlan','New-TaskNavigationMarker','ConvertTo-TaskNavigationTimelineJson')) { Assert-TaskPurposeValidateSet $taskAst $taskFunctionName }
$taskMain = @(Get-TaskSamplingPlan -Purpose 'canteen-producers')
$taskRelogin = @(Get-TaskSamplingPlan -Purpose 'canteen-producers-relogin')
$taskExpectedMain = 'login-hall,canteen-initial-state,mature-commission-claim,mature-commission-income-eligibility,initial-income-anchor-claim,commission-dispatch-prestate,commission-dispatch,commission-cancel,fixed-business-before,fixed-business-observation-1200s,fixed-business-after,final-operating-income-claim,canteen-final-state,hall-idle-exit'
Assert-TaskTest ($taskMain.Count -eq 14 -and (($taskMain | ForEach-Object { $_.stepcode }) -join ',') -ceq $taskExpectedMain) 'Canteen main plan must contain fourteen steps in the approved order.'
Assert-TaskTest ((($taskRelogin | ForEach-Object { $_.stepcode }) -join ',') -ceq 'login-hall,canteen-state-readonly,hall-idle-exit') 'Canteen relogin plan must remain read-only.'
Assert-TaskTest ($taskMain[1].instruction -match '58001' -and $taskMain[1].instruction -match '58003' -and $taskMain[1].instruction -match 'before opening the commission-task page') 'Initial 58001/58003 state must precede commission page entry.'
Assert-TaskTest ($taskMain[2].instruction -match 'open the commission-task page once' -and $taskMain[2].instruction -match 'automatically collects' -and $taskMain[2].instruction -match 'Do not tap a claim button') 'Mature commission automatic claim must have its own marker.'
Assert-TaskTest ($taskMain[4].instruction -match 'separate zero-anchor transaction' -and $taskMain[4].instruction -match 'Do not claim commissions') 'Initial income claim must be an independent marker.'
Assert-TaskTest ($taskMain[8].instruction -match 'single active dish' -and $taskMain[8].instruction -match 'Keep menu, shifts, and furniture fixed') 'Fixed business pre-state must preserve configuration.'
Assert-TaskTest ($taskMain[9].instruction -match 'at least 1800 seconds' -and $taskMain[9].instruction -match '1740 seconds per serving' -and $taskMain[9].instruction -match 'automatic business cycle' -and $taskMain[9].instruction -match 'root and Terra' -and $taskMain[10].instruction -match 'naturally observed automatic sales' -and @($taskMain | Where-Object { $_.instruction -match 'manual order' }).Count -eq 0) 'Observation must cover the complete effective automatic business cycle without adding manual-order sampling.'
Assert-TaskTest ($taskMain[11].instruction -match 'At the end' -and $taskMain[11].instruction -match 'separate transaction') 'Final operating income claim must be a separate end marker.'
Assert-TaskTest ($taskMain[13].instruction -match 'normally' -and $taskMain[13].instruction -match '5 more seconds') 'Capture stop must follow normal client exit by 5 seconds.'
Assert-TaskTest ($taskRelogin[1].instruction -match 'read only' -and $taskRelogin[1].instruction -match 'automatically accrued operating income' -and $taskRelogin[1].instruction -match 'observed automatic sales' -and @($taskRelogin | Where-Object { $_.instruction -match 'manual order' }).Count -eq 0 -and $taskRelogin[1].instruction -match 'Do not claim, dispatch, cancel' -and $taskRelogin[1].instruction -match 'use coupons' -and $taskRelogin[1].instruction -match 'stage or battle' -and $taskRelogin[1].instruction -match 'draw') 'Canteen relogin must read automatic business state only and retain its write prohibitions.'
$taskCanteenPlanAst = $taskAst.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Get-TaskCanteenSamplingPlan' }, $true)
Assert-TaskTest ($null -ne $taskCanteenPlanAst -and $taskCanteenPlanAst.Extent.Text -notmatch 'single-manual-order|manual order') 'Canteen main and relogin plans must not retain manual-order sampling or prohibition text.'

$taskOne = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc '2026-11-01T00:00:00Z' -EndUtc '2026-11-01T00:00:01Z' -Status 'done' -Purpose 'canteen-producers'
$taskTwo = New-TaskNavigationMarker -StepCode 'canteen-initial-state' -StartUtc '2026-11-01T00:00:02Z' -EndUtc '2026-11-01T00:00:03Z' -Status 'skipped' -Purpose 'canteen-producers'
$taskRows = ConvertFrom-Json -InputObject (ConvertTo-TaskNavigationTimelineJson -Markers @($taskOne,$taskTwo) -Purpose 'canteen-producers')
Assert-TaskTest ($taskRows.Count -eq 2 -and $taskRows[1].status -ceq 'skipped') 'Skipped canteen marker must remain skipped.'
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($taskTwo) -Purpose 'canteen-producers' } 'Out-of-order canteen marker accepted.'
$taskWrongPurpose = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc '2026-11-01T00:00:00Z' -EndUtc '2026-11-01T00:00:01Z' -Status 'done' -Purpose 'canteen-producers-relogin'
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($taskWrongPurpose) -Purpose 'canteen-producers' } 'Wrong-purpose canteen marker accepted.'
Assert-TaskThrows { New-TaskNavigationMarker -StepCode 'commission-dispatch' -StartUtc '2026-11-01T00:00:00Z' -EndUtc '2026-11-01T00:00:01Z' -Status 'done' -Purpose 'canteen-producers-relogin' } 'Write step accepted in canteen relogin plan.'
$taskTampered = [pscustomobject][ordered]@{ stepcode='login-hall'; start_utc='2026-11-01T00:00:00Z'; end_utc='2026-11-01T00:00:01Z'; status='done'; purpose='canteen-producers'; extra=1 }
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($taskTampered) -Purpose 'canteen-producers' } 'Extra canteen marker fields accepted.'

Assert-TaskTest (@([IO.File]::ReadAllBytes($taskSourcePath) | Where-Object { $_ -gt 127 }).Count -eq 0) 'Sampler must remain ASCII for Windows PowerShell 5.1.'
Assert-TaskTest (@([IO.File]::ReadAllBytes($taskWrapperPath) | Where-Object { $_ -gt 127 }).Count -eq 0) 'Wrapper must remain ASCII for Windows PowerShell 5.1.'
Assert-TaskTest ($taskWrapperText -match '\$CaptureDurationSeconds = 3600' -and $taskWrapperText -match 'Get-NetRoute' -and $taskWrapperText -match 'Get-NetAdapter' -and $taskWrapperText -match 'At most four capture interfaces' -and $taskWrapperText -match 'More than four Up default-route adapters') 'Wrapper defaults or route limit changed.'
Assert-TaskTest ($taskWrapperText -match '-EP Bypass' -and $taskWrapperText -match 'start-official-sdk-sample\.ps1') 'Wrapper command example or sampler target is missing.'
Assert-TaskTest ($taskSourceText.Contains('$taskCaptureDuration = 3600') -and $taskSourceText.Contains('capture_duration_seconds = $taskCaptureDuration')) 'Canteen duration default or metadata is missing.'
Assert-TaskTest ($taskSourceText.Contains("if (`$taskRemainingBusinessRequested -or `$taskCanteenSamplingRequested) { `$taskCaptureArgumentVector += @('-o','capture.real_time_update:FALSE') }") -and $taskSourceText.Contains("`$taskCaptureArgumentVector += @('-k','-w',`$taskCaptureFile,'-a',('duration:' + `$taskCaptureDuration))")) 'Canteen live refresh or duration capture arguments are missing.'
$taskManualLoginLine = @($taskSourceText -split "`r?`n" | Where-Object { $_.Contains('$taskManualLoginAllowed =') }) | Select-Object -First 1
$taskAutomaticCaptureLine = @($taskSourceText -split "`r?`n" | Where-Object { $_.Contains('$taskAutomaticCaptureRequested =') }) | Select-Object -First 1
Assert-TaskTest ($taskManualLoginLine.Contains("'canteen-producers'") -and $taskManualLoginLine.Contains("'canteen-producers-relogin'")) 'Canteen purposes must allow manual official login.'
Assert-TaskTest ($taskAutomaticCaptureLine.Contains('$taskCanteenSamplingRequested')) 'Canteen purposes must use the automatic capture path.'
Assert-TaskTest ($taskSourceText.Contains('$taskPreview.canteen_producers_sampling_requested') -and $taskSourceText.Contains('$taskRecord.canteen_producers_sampling_requested')) 'Canteen preview or capture record flags are missing.'
foreach ($taskField in @('canteen_producers_plan_name','canteen_producers_plan_sha256','canteen_producers_timeline_name','canteen_producers_capture_name')) {
    Assert-TaskTest ($taskSourceText.Contains($taskField)) ('Canteen metadata field missing: ' + $taskField)
}
$taskHeaderFailureIndex = $taskSourceText.IndexOf("capture_verification = 'failed-before-client-start'", [StringComparison]::Ordinal)
$taskClientStartIndex = $taskSourceText.IndexOf('$taskStart = New-Object Diagnostics.ProcessStartInfo', [StringComparison]::Ordinal)
Assert-TaskTest ($taskHeaderFailureIndex -ge 0 -and $taskClientStartIndex -gt $taskHeaderFailureIndex) 'Capture header verification must precede client start.'
Assert-TaskTest (-not $taskSourceText.Contains('Stop-Process') -and -not $taskSourceText.Contains('taskkill')) 'Sampler must not terminate client or capture by process name.'

Write-Output ('Passed ' + $taskChecks + ' canteen sampler checks; no client or capture was started.')
