$ErrorActionPreference = 'Stop'
$scriptPath = 'D:\ag-local\tools\lab\start-official-sdk-sample.ps1'
$source = [IO.File]::ReadAllText($scriptPath)
$sourceBytes = [IO.File]::ReadAllBytes($scriptPath)
foreach ($byte in $sourceBytes) { if ($byte -gt 127) { throw 'Sampler source must remain ASCII.' } }
$tokens = $null
$parseErrors = $null
$ast = [Management.Automation.Language.Parser]::ParseInput($source, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -ne 0) { throw ('Sampler parse errors: ' + (($parseErrors | ForEach-Object { $_.Message }) -join '; ')) }

$functionNames = @('Resolve-TaskClientVariant','Test-TaskInputsUnchanged','Get-TaskHallNavigationPlan','Get-TaskBattleSamplingPlan','Get-TaskGeneralBusinessSamplingPlan','Get-TaskGapCompletionSamplingPlan','ConvertFrom-TaskDumpcapDeviceOutput','Resolve-TaskCaptureInterfaces','Quote-TaskWindowsArgument','Get-TaskSamplingPlan','Get-TaskRewardsSamplingPlan','ConvertTo-TaskNavigationResponseStatus','New-TaskNavigationMarker','ConvertTo-TaskNavigationTimelineJson','New-TaskRewardsMarker','ConvertTo-TaskRewardsTimelineJson')
foreach ($name in $functionNames) {
    $functionAst = $ast.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name }, $true)
    if ($null -eq $functionAst) { throw ('Missing pure helper: ' + $name) }
    . ([scriptblock]::Create($functionAst.Extent.Text))
}

$assertions = 0
function Assert-TaskTest([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
    $script:assertions++
}
function Assert-TaskThrows([scriptblock]$Action, [string]$Message) {
    $thrown = $false
    try { & $Action } catch { $thrown = $true }
    Assert-TaskTest $thrown $Message
}

$gapPlan = @(Get-TaskGapCompletionSamplingPlan -Purpose 'gap-completion')
$gapCodes = @('login-hall','home-readonly','draw-probability','big-month-card-daily','oath-task-claim','formation-current-team','state-after','hall-idle-exit')
$gapReloginPlan = @(Get-TaskGapCompletionSamplingPlan -Purpose 'gap-completion-relogin')
Assert-TaskTest ($gapPlan.Count -eq 8) 'Gap-completion plan must contain eight steps.'
Assert-TaskTest ((@($gapPlan | ForEach-Object { $_.stepcode }) -join ',') -eq ($gapCodes -join ',')) 'Gap-completion step order changed.'
Assert-TaskTest ((@($gapPlan | ForEach-Object { $_.PSObject.Properties.Name -join ',' } | Select-Object -Unique) -join '') -eq 'stepcode,instruction') 'Gap-completion plan has unexpected fields.'
Assert-TaskTest (($gapPlan[1].instruction -match 'client-labeled.*read-only.*Do not edit.*do not unlock') -and ($gapPlan[2].instruction -match 'every currently visible pool.*probability or UP page.*Do not draw') -and ($gapPlan[3].instruction -match 'active.*today is visibly claimable.*Claim exactly one.*Do not buy') -and ($gapPlan[4].instruction -match 'already-sworn.*already complete.*Claim exactly one.*Do not swear.*farm, fight') -and ($gapPlan[5].instruction -match 'already-unlocked Black Zone difficulty.*existing team preset.*two-team entry.*single-team entry.*enter once as single-team.*Record.*one or two teams.*Omega 30 evidence.*Do not reset.*draw, buy.*normal pause menu.*do not attack.*Enter s') -and ($gapPlan[6].instruction -match 'only pages changed in this run.*existing formation preset.*single-team or two-team entry.*Read-only verify any character Collection/Favorite flag restored') -and ($gapReloginPlan[1].instruction -match 'selected existing preset.*single-team or two-team entry.*verify any character Collection/Favorite flag restored')) 'Gap-completion instructions must preserve existing-account gates, distinguish single/dual-team evidence, and verify restored flags read-only.'
$gapReloginCodes = @('login-hall','changed-pages-readonly','hall-idle-exit')
Assert-TaskTest ($gapReloginPlan.Count -eq 3 -and ((@($gapReloginPlan | ForEach-Object { $_.stepcode }) -join ',') -eq ($gapReloginCodes -join ','))) 'Gap-completion relogin plan must be limited to login, changed pages, and exit.'
Assert-TaskTest (($gapReloginPlan[1].instruction -match 'only pages where the main gap-completion run recorded a successful change.*Do not claim again.*Do not.*enter a stage') -and ($gapReloginPlan[2].instruction -match 'close the client normally')) 'Relogin must verify prior changes without repeating actions.'
Assert-TaskTest ((@(Get-TaskSamplingPlan -Purpose 'gap-completion' | ForEach-Object { $_.stepcode }) -join ',') -eq ($gapCodes -join ',')) 'Main plan dispatcher must return the gap-completion plan.'
Assert-TaskThrows { Get-TaskSamplingPlan -Purpose 'gap-completion0' } 'Unknown gap-completion purpose must be rejected.'
$gapStart = '2026-10-31T01:00:00.0000000Z'
$gapEnd = '2026-10-31T01:00:30.0000000Z'
$gapMarker1 = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $gapStart -EndUtc $gapEnd -Status 'done' -Purpose 'gap-completion'
$gapMarker2 = New-TaskNavigationMarker -StepCode 'home-readonly' -StartUtc '2026-10-31T01:01:00.0000000Z' -EndUtc '2026-10-31T01:01:15.0000000Z' -Status 'skipped' -Purpose 'gap-completion'
$gapTimeline = ConvertTo-TaskNavigationTimelineJson -Markers @($gapMarker1,$gapMarker2) -Purpose 'gap-completion'
$gapRows = ConvertFrom-Json -InputObject $gapTimeline
Assert-TaskTest ($gapRows.Count -eq 2 -and $gapRows[0].purpose -eq 'gap-completion' -and $gapRows[1].status -eq 'skipped') 'Gap-completion timeline must keep purpose, order, and skipped status.'
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($gapMarker1,$gapMarker2) -Purpose 'gap-completion-relogin' } 'Gap-completion markers must not enter the relogin timeline.'
$gapAbort = New-TaskNavigationMarker -StepCode 'draw-probability' -StartUtc '2026-10-31T01:02:00.0000000Z' -EndUtc $null -Status 'aborted' -Purpose 'gap-completion'
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($gapMarker1,$gapMarker2,$gapAbort,(New-TaskNavigationMarker -StepCode 'big-month-card-daily' -StartUtc '2026-10-31T01:03:00.0000000Z' -EndUtc '2026-10-31T01:03:30.0000000Z' -Status 'done' -Purpose 'gap-completion')) -Purpose 'gap-completion' } 'Gap-completion timeline must reject steps after abort.'
$npfOne = '\Device\NPF_{11111111-2222-3333-4444-555555555555}'
$npfTwo = '\Device\NPF_{AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE}'
$dumpcapFixture = @("1. $npfOne (Wi-Fi)","2. $npfTwo (VPN adapter)")
$parsedNpfDevices = @(ConvertFrom-TaskDumpcapDeviceOutput -Lines $dumpcapFixture)
$resolvedNpfDevices = @(Resolve-TaskCaptureInterfaces -Requested @($npfOne,$npfTwo) -DumpcapOutput $dumpcapFixture)
Assert-TaskTest ($parsedNpfDevices.Count -eq 2 -and $parsedNpfDevices[0] -is [string] -and $resolvedNpfDevices.Count -eq 2 -and $resolvedNpfDevices[1] -ceq $npfTwo) 'Capture device parsing and resolution must return a flat two-string array.'
Assert-TaskThrows { Resolve-TaskCaptureInterfaces -Requested @($npfOne,$npfOne) -DumpcapOutput $dumpcapFixture } 'Duplicate capture interfaces must be rejected.'
Assert-TaskThrows { Resolve-TaskCaptureInterfaces -Requested @('\Device\NPF_{00000000-0000-0000-0000-000000000000}') -DumpcapOutput $dumpcapFixture } 'Unknown capture interface must be rejected.'
Assert-TaskThrows { Resolve-TaskCaptureInterfaces -Requested @() -DumpcapOutput $dumpcapFixture } 'Empty capture interface list must be rejected.'
Assert-TaskThrows { Resolve-TaskCaptureInterfaces -Requested @($npfOne,$npfTwo,$npfOne,$npfTwo,$npfOne) -DumpcapOutput $dumpcapFixture } 'More than four capture interfaces must be rejected.'
Assert-TaskTest ((Quote-TaskWindowsArgument -Argument 'E:\Program Files\Wireshark\Wireshark.exe') -ceq '"E:\Program Files\Wireshark\Wireshark.exe"') 'Wireshark path quoting must preserve spaces for ProcessStartInfo.'

$plan = @(Get-TaskHallNavigationPlan)
$codes = @('login-hall','hero-overview','hero-archive','voice-story-lists','appearance-settings','hall-readonly','hall-idle-exit')
Assert-TaskTest ($plan.Count -eq 7) 'Plan must contain seven steps.'
Assert-TaskTest ((@($plan | ForEach-Object { $_.stepcode }) -join ',') -eq ($codes -join ',')) 'Plan step order changed.'
Assert-TaskTest ((@($plan | ForEach-Object { $_.PSObject.Properties.Name -join ',' } | Select-Object -Unique) -join '') -eq 'stepcode,instruction') 'Plan has unexpected fields.'
$rolePlan = @(Get-TaskHallNavigationPlan -Purpose 'role-detail-completion')
$roleCodes = @('login-hall','role-information','heart-rate','ordinary-gift','ordinary-story','super-heart-story','trust-gift-upgrade','voice-relations','hall-idle-exit')
Assert-TaskTest ($rolePlan.Count -eq 9) 'Role detail completion plan must contain nine steps.'
Assert-TaskTest ((@($rolePlan | ForEach-Object { $_.stepcode }) -join ',') -eq ($roleCodes -join ',')) 'Role detail completion step order changed.'
Assert-TaskTest ((@($rolePlan | ForEach-Object { $_.PSObject.Properties.Name -join ',' } | Select-Object -Unique) -join '') -eq 'stepcode,instruction') 'Role detail completion plan has unexpected fields.'
Assert-TaskTest (($rolePlan[3].instruction -match 'already-owned low-value.*consumes an item.*do not buy') -and ($rolePlan[4].instruction -match 'one-time reward') -and ($rolePlan[5].instruction -match 'no battle.*one-time reward') -and ($rolePlan[6].instruction -match 'one already-owned.*at most one.*Do not buy')) 'Role plan must disclose gift consumption, optional gates, and one-time story rewards.'
$taskRewardsPlan = @(Get-TaskRewardsSamplingPlan)
$taskRewardsCodes = @('login-hall','task-before','daily-single','daily-batch','daily-active-box','passport-daily','hall-reopen-task','hall-idle-exit')
Assert-TaskTest ($taskRewardsPlan.Count -eq 8) 'Task-rewards plan must contain eight steps.'
Assert-TaskTest ((@($taskRewardsPlan | ForEach-Object { $_.stepcode }) -join ',') -eq ($taskRewardsCodes -join ',')) 'Task-rewards step order changed.'
Assert-TaskTest ((@($taskRewardsPlan | ForEach-Object { $_.PSObject.Properties.Name -join ',' } | Select-Object -Unique) -join '') -eq 'stepcode,instruction') 'Task-rewards plan has unexpected fields.'
Assert-TaskTest (($taskRewardsPlan[1].instruction -match 'Do not claim.*one-click') -and ($taskRewardsPlan[2].instruction -match 'exactly one.*login task') -and ($taskRewardsPlan[3].instruction -match 'one-click claim once') -and ($taskRewardsPlan[4].instruction -match 'naturally available.*Do not farm') -and ($taskRewardsPlan[5].instruction -match 'already active.*Do not buy')) 'Task-rewards plan must gate claims on natural availability and prohibit purchase or farming.'
$stationPlan = @(Get-TaskHallNavigationPlan -Purpose 'station-business')
$stationCodes = @('login-hall','station-before','station-finish','station-weekly','station-unlock','station-skill','station-dispatch','task-after','station-reopen')
Assert-TaskTest ($stationPlan.Count -eq 9) 'Station-business plan must contain nine steps.'
Assert-TaskTest ((@($stationPlan | ForEach-Object { $_.stepcode }) -join ',') -eq ($stationCodes -join ',')) 'Station-business step order changed.'
Assert-TaskTest ((@($stationPlan | ForEach-Object { $_.PSObject.Properties.Name -join ',' } | Select-Object -Unique) -join '') -eq 'stepcode,instruction') 'Station-business plan has unexpected fields.'
Assert-TaskTest (($stationPlan[2].instruction -match 'finished.*once.*one-click claim') -and ($stationPlan[3].instruction -match 'weekly.*naturally available') -and ($stationPlan[4].instruction -match 'at most one cat.*spends official-account Observatory tokens.*Do not buy or farm') -and ($stationPlan[5].instruction -match 'one skill once.*spends official-account Observatory tokens') -and ($stationPlan[6].instruction -match 'shortest legal duration.*Do not speed up, change time, or buy') -and ($stationPlan[7].instruction -match 'naturally completed.*without farming')) 'Station plan must gate optional rewards and token spend, and prohibit farming or acceleration.'
Assert-TaskTest ((ConvertTo-TaskNavigationResponseStatus 'q') -eq 'aborted') 'Station sampling q response must abort the current sample.'
$stationEquipmentPlan = @(Get-TaskHallNavigationPlan -Purpose 'station-equipment')
$stationEquipmentCodes = @('login-hall','tasks-before','station-before','station-single-finish','station-batch-finish','station-weekly','station-unlock','station-skill','station-dispatch','station-reopen','servant-before','servant-equip-restore','servant-lock-restore','equip-before','equip-equip-restore','equip-lock-restore','equip-exp','equip-break','equip-one-key','tasks-after','task-single','task-batch','state-reopen-exit')
Assert-TaskTest ($stationEquipmentPlan.Count -eq 23) 'Station-equipment plan must contain twenty-three steps.'
Assert-TaskTest ((@($stationEquipmentPlan | ForEach-Object { $_.stepcode }) -join ',') -eq ($stationEquipmentCodes -join ',')) 'Station-equipment step order changed.'
Assert-TaskTest ((@($stationEquipmentPlan | ForEach-Object { $_.PSObject.Properties.Name -join ',' } | Select-Object -Unique) -join '') -eq 'stepcode,instruction') 'Station-equipment plan has unexpected fields.'
Assert-TaskTest (($stationEquipmentPlan | ForEach-Object { $_.instruction } | Where-Object { $_ -match '[^\x00-\x7F]' }).Count -eq 0) 'Station-equipment instructions must remain ASCII.'
Assert-TaskTest (($stationEquipmentPlan[3].instruction -match 'exactly one naturally completed.*Do not use one-click.*Otherwise enter s') -and ($stationEquipmentPlan[4].instruction -match 'other queues.*one-click claim once.*Otherwise enter s.*Do not force-finish or wait') -and ($stationEquipmentPlan[6].instruction -match 'one eligible cat.*ordinary Observatory tokens already owned.*Do not buy or farm') -and ($stationEquipmentPlan[8].instruction -match 'shortest legal.*Do not use speedups, change time, buy anything, or wait') -and ($stationEquipmentPlan[11].instruction -match 'owned compatible companion.*equip exactly one.*restore.*Do not invoke, synthesize, refine, or sacrifice') -and ($stationEquipmentPlan[15].instruction -match 'Toggle the lock.*restore.*Do not decompose') -and ($stationEquipmentPlan[16].instruction -match 'one lowest-tier ordinary engraving EXP item.*Do not auto-select.*equipment as fodder.*rare materials') -and ($stationEquipmentPlan[17].instruction -match 'naturally eligible.*ordinary materials already owned.*Do not farm or rebuild') -and ($stationEquipmentPlan[18].instruction -match 'exactly one additional level.*ordinary EXP materials already owned.*skip if equipment fodder or rare materials cannot be excluded') -and ($stationEquipmentPlan[20].instruction -match 'exactly one naturally completed task.*Do not take extra actions') -and ($stationEquipmentPlan[21].instruction -match 'naturally claimable tasks remain.*one-click claim once') -and ($stationEquipmentPlan[22].instruction -match 'return to the main hall.*wait 30 seconds.*close the client normally')) 'Station-equipment instructions must preserve skip gates and ordinary-material-only constraints.'
Assert-TaskThrows { Get-TaskHallNavigationPlan -Purpose 'station-equipment0' } 'Unknown station-equipment purpose must be rejected.'
$progressionPlan = @(Get-TaskHallNavigationPlan -Purpose 'progression-rewards')
$progressionCodes = @('login-hall','task-before','hero-exp','hero-skill','hero-break','weapon-exp','weapon-break','passport-tasks','passport-free-reward','mail-attachments','task-after','state-reopen-exit')
Assert-TaskTest ($progressionPlan.Count -eq 12) 'Progression-rewards plan must contain twelve steps.'
Assert-TaskTest ((@($progressionPlan | ForEach-Object { $_.stepcode }) -join ',') -eq ($progressionCodes -join ',')) 'Progression-rewards step order changed.'
Assert-TaskTest ((@($progressionPlan | ForEach-Object { $_.PSObject.Properties.Name -join ',' } | Select-Object -Unique) -join '') -eq 'stepcode,instruction') 'Progression-rewards plan has unexpected fields.'
Assert-TaskTest (($progressionPlan[1].instruction -match 'Do not claim') -and ($progressionPlan[2].instruction -match 'not already max level.*exactly one lowest-tier ordinary character EXP item.*Do not use auto-select, one-click, or rare/high-tier items.*Enter s if maxed') -and ($progressionPlan[3].instruction -match 'one skill by one level.*ordinary materials.*Do not use one-click.*Enter s if maxed') -and ($progressionPlan[4].instruction -match 'naturally meets.*already sufficient.*Do not farm or build up.*perform transcendence, raise stars with fragments, or draw') -and ($progressionPlan[5].instruction -match 'not already max level.*exactly one lowest-tier ordinary weapon EXP item.*Do not use a Key Companion.*mindscape transcendence.*sacrifice another key') -and ($progressionPlan[6].instruction -match 'key is not maxed.*naturally meets.*already sufficient.*Do not farm, transcend, or sacrifice') -and ($progressionPlan[7].instruction -match 'completed naturally.*Do not buy a contract') -and ($progressionPlan[8].instruction -match 'already-unlocked free.*Do not claim a premium tier') -and ($progressionPlan[9].instruction -match 'single message once.*Do not delete or send mail.*special hero, skin, or equipment packages') -and ($progressionPlan[10].instruction -match 'completed naturally.*do not farm progress') -and ($progressionPlan[11].instruction -match 'wait idle for 30 seconds.*Do not log in again or restart')) 'Progression-rewards instructions must constrain actions to one naturally available, ordinary-item operation and disclose skips.'
Assert-TaskThrows { Get-TaskHallNavigationPlan -Purpose 'progression-rewards0' } 'Unknown purpose must be rejected by the plan helper.'
Assert-TaskTest ((ConvertTo-TaskNavigationResponseStatus 's') -eq 'skipped' -and (ConvertTo-TaskNavigationResponseStatus 'q') -eq 'aborted') 'Progression-rewards skip and abort responses must remain explicit.'
$refundPlan = @(Get-TaskHallNavigationPlan -Purpose 'exp-refund-edge')
$refundCodes = @('login-hall','hero-state-check','hero-exp-edge','hero-reopen','exit')
Assert-TaskTest ($refundPlan.Count -eq 5) 'EXP refund-edge plan must contain five steps.'
Assert-TaskTest ((@($refundPlan | ForEach-Object { $_.stepcode }) -join ',') -eq ($refundCodes -join ',')) 'EXP refund-edge step order changed.'
Assert-TaskTest ((@($refundPlan | ForEach-Object { $_.PSObject.Properties.Name -join ',' } | Select-Object -Unique) -join '') -eq 'stepcode,instruction') 'EXP refund-edge plan has unexpected fields.'
Assert-TaskTest (($refundPlan[1].instruction -match 'ID 1012.*level 20.*current EXP 0.*breakthrough 1.*cap level 30.*not been verified by a captured 14009.*enter s.*finish.*report.*screenshot.*do not guess or spend') -and ($refundPlan[2].instruction -match 'exactly 1 ordinary character EXP item 40104.*then 1 item 40103.*then 4 items 40102.*19,000 EXP total.*exceed the level-30 cap by 500' -and $refundPlan[2].instruction -match 'Do not auto-select') -and ($refundPlan[3].instruction -match 'Reopen Whiteze once.*returned/refunded materials.*Do not claim or spend anything else') -and ($refundPlan[4].instruction -match 'close the client normally.*refund result is unknown.*do not retry')) 'EXP refund-edge instructions must enforce the exact precondition, manual item quantities, and no-retry boundary.'
$refundLogin = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc '2026-10-17T01:00:00.0000000Z' -EndUtc '2026-10-17T01:00:30.0000000Z' -Status 'done' -Purpose 'exp-refund-edge'
$refundCheck = New-TaskNavigationMarker -StepCode 'hero-state-check' -StartUtc '2026-10-17T01:01:00.0000000Z' -EndUtc '2026-10-17T01:02:00.0000000Z' -Status 'done' -Purpose 'exp-refund-edge'
$refundSkipped = New-TaskNavigationMarker -StepCode 'hero-exp-edge' -StartUtc '2026-10-17T01:03:00.0000000Z' -EndUtc '2026-10-17T01:03:10.0000000Z' -Status 'skipped' -Purpose 'exp-refund-edge'
$refundTimeline = ConvertTo-TaskNavigationTimelineJson -Markers @($refundLogin,$refundCheck,$refundSkipped) -Purpose 'exp-refund-edge'
$refundRows = ConvertFrom-Json -InputObject $refundTimeline
Assert-TaskTest ($refundRows.Count -eq 3 -and $refundRows[0].purpose -eq 'exp-refund-edge' -and $refundRows[2].status -eq 'skipped') 'EXP refund-edge timeline must preserve its purpose and skipped upgrade.'
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @((New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc '2026-10-17T01:00:00.0000000Z' -EndUtc '2026-10-17T01:00:30.0000000Z' -Status 'done' -Purpose 'progression-rewards')) -Purpose 'exp-refund-edge' } 'Progression marker must not enter the EXP refund-edge timeline.'
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($refundLogin) -Purpose 'progression-rewards' } 'EXP refund-edge marker must not enter another purpose timeline.'

$battlePlanCases = @(
    [pscustomobject]@{ purpose='loadout-battle'; skip_step='story-hard'; codes=@('login-hall','tasks-before','astrolabe-restore','mimir-chip-restore','mimir-plan-cycle','equip-plan-cycle','team-restore','story-normal','story-hard','resource-battle','equip-battle','enchant-battle','hero-trial','damage-test','battle-exit','tasks-after','state-restore-exit') }
    [pscustomobject]@{ purpose='battle-challenges'; skip_step='equip-seizure'; codes=@('login-hall','challenge-before','boss-challenge','boss-advanced','black-zone','equip-seizure','battle-abyss','core-verification','core-challenge','recurrence','solo-event','challenge-rewards','tasks-after','hall-idle-exit') }
    [pscustomobject]@{ purpose='battle-exploration'; skip_step='new-warchess'; codes=@('login-hall','exploration-before','polyhedron-run','causality-map','new-warchess','rogue-team','exploration-after','tasks-after','hall-idle-exit') }
    [pscustomobject]@{ purpose='seizure-score'; skip_step='seizure-complete-b'; codes=@('login-hall','seizure-before','seizure-complete-a','seizure-complete-b','seizure-partial-exit','seizure-after','hall-idle-exit') }
)
foreach ($battleCase in $battlePlanCases) {
    $battlePlan = @(Get-TaskSamplingPlan -Purpose $battleCase.purpose)
    Assert-TaskTest ($battlePlan.Count -eq $battleCase.codes.Count) ($battleCase.purpose + ' must contain the expected number of steps.')
    Assert-TaskTest ((@($battlePlan | ForEach-Object { $_.stepcode }) -join ',') -eq ($battleCase.codes -join ',')) ($battleCase.purpose + ' step order changed.')
    Assert-TaskTest ((@($battlePlan | ForEach-Object { $_.PSObject.Properties.Name -join ',' } | Select-Object -Unique) -join '') -eq 'stepcode,instruction') ($battleCase.purpose + ' plan has unexpected fields.')
    Assert-TaskTest (@($battlePlan | ForEach-Object { $_.instruction } | Where-Object { $_ -match '[^\x00-\x7F]' }).Count -eq 0) ($battleCase.purpose + ' instructions must remain ASCII.')
    $battleMarkers = @()
    for ($battleIndex = 0; $battleIndex -lt $battlePlan.Count; $battleIndex++) {
        $battleStart = [DateTimeOffset]::Parse('2026-10-21T01:00:00.0000000Z').AddMinutes($battleIndex * 2).ToString('o')
        $battleEnd = [DateTimeOffset]::Parse($battleStart).AddSeconds(30).ToString('o')
        $battleStatus = if ($battlePlan[$battleIndex].stepcode -eq $battleCase.skip_step) { 'skipped' } else { 'done' }
        $battleMarkers += New-TaskNavigationMarker -StepCode $battlePlan[$battleIndex].stepcode -StartUtc $battleStart -EndUtc $battleEnd -Status $battleStatus -Purpose $battleCase.purpose
    }
    $battleCase | Add-Member -NotePropertyName plan -NotePropertyValue $battlePlan
    $battleCase | Add-Member -NotePropertyName markers -NotePropertyValue $battleMarkers
    $battleTimelineJson = ConvertTo-TaskNavigationTimelineJson -Markers $battleMarkers -Purpose $battleCase.purpose
    $battleCase | Add-Member -NotePropertyName timeline -NotePropertyValue $battleTimelineJson
    $battleRows = ConvertFrom-Json -InputObject $battleTimelineJson
    $battleSkipIndex = [Array]::IndexOf([string[]]$battleCase.codes, [string]$battleCase.skip_step)
    Assert-TaskTest ($battleRows.Count -eq $battlePlan.Count -and $battleRows[0].purpose -eq $battleCase.purpose -and $battleRows[$battleSkipIndex].status -eq 'skipped') ($battleCase.purpose + ' timeline must preserve purpose, step order, and skipped status.')
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($battleMarkers[0],$battleMarkers[2]) -Purpose $battleCase.purpose } ($battleCase.purpose + ' out-of-order markers must be rejected.')
    $battleAbort = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc '2026-10-21T02:00:00.0000000Z' -EndUtc $null -Status 'aborted' -Purpose $battleCase.purpose
    Assert-TaskTest ((ConvertFrom-Json (ConvertTo-TaskNavigationTimelineJson -Markers @($battleAbort) -Purpose $battleCase.purpose))[0].status -eq 'aborted') ($battleCase.purpose + ' abort marker must serialize.')
    $battleNext = New-TaskNavigationMarker -StepCode $battleCase.codes[1] -StartUtc '2026-10-21T02:00:30.0000000Z' -EndUtc '2026-10-21T02:01:00.0000000Z' -Status 'done' -Purpose $battleCase.purpose
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($battleAbort,$battleNext) -Purpose $battleCase.purpose } ($battleCase.purpose + ' steps after q/abort must be rejected.')
    Assert-TaskThrows { New-TaskNavigationMarker -StepCode 'unknown-step' -StartUtc '2026-10-21T01:00:00.0000000Z' -EndUtc '2026-10-21T01:00:30.0000000Z' -Status 'done' -Purpose $battleCase.purpose } ($battleCase.purpose + ' must reject an unknown marker.')
}
Assert-TaskThrows { Get-TaskSamplingPlan -Purpose 'loadout-battle0' } 'Unknown battle purpose must be rejected by the routing helper.'
Assert-TaskThrows { Get-TaskSamplingPlan -Purpose 'seizure-score0' } 'Unknown seizure-score purpose must be rejected by the routing helper.'
Assert-TaskThrows { Get-TaskBattleSamplingPlan -Purpose 'unknown-purpose' } 'Unknown battle purpose must be rejected by the battle plan helper.'
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($battlePlanCases[0].markers[0]) -Purpose 'battle-challenges' } 'Battle markers must not cross purpose timelines.'

$generalBusinessPlan = @(Get-TaskSamplingPlan -Purpose 'general-business')
$generalBusinessCodes = @('login-hall','shop-a-before','shop-a-buy','shop-a-after','shop-b-before','shop-b-buy','shop-b-after','shop-refresh','achievement-before','achievement-single','achievement-batch','story-reading','fixed-package','choice-package','gacha-readonly','mimir-skill-67002','mimir-unlock-67010','solo-mode-a','solo-mode-b','solo-mode-menu-exit','state-after','hall-idle-exit')
Assert-TaskTest ($generalBusinessPlan.Count -eq $generalBusinessCodes.Count) 'General-business plan must contain every approved sampling segment.'
Assert-TaskTest ((@($generalBusinessPlan | ForEach-Object { $_.stepcode }) -join ',') -eq ($generalBusinessCodes -join ',')) 'General-business segment order changed.'
Assert-TaskTest ((@($generalBusinessPlan | ForEach-Object { $_.PSObject.Properties.Name -join ',' } | Select-Object -Unique) -join '') -eq 'stepcode,instruction') 'General-business plan has unexpected fields.'
Assert-TaskTest ((@(Get-TaskGeneralBusinessSamplingPlan | ForEach-Object { $_.stepcode }) -join ',') -eq ($generalBusinessCodes -join ',')) 'General-business dispatcher must return the complete plan.'
Assert-TaskTest (@($generalBusinessPlan | ForEach-Object { $_.instruction } | Where-Object { $_ -match '[^\x00-\x7F]' }).Count -eq 0) 'General-business sampler instructions must remain ASCII.'
Assert-TaskTest (($generalBusinessPlan[1].instruction -match 'different from the already covered Observatory shop') -and ($generalBusinessPlan[4].instruction -match 'different from shop A and the Observatory shop') -and ($generalBusinessPlan[2].instruction -match 'ordinary currency already owned.*buy one item exactly once.*Do not buy rare materials, paid currency') -and ($generalBusinessPlan[7].instruction -match 'free refresh or one low-cost refresh.*ordinary currency already owned.*Never spend paid currency or rare items')) 'General-business shop sampling must cover two distinct general families and gate purchase/refresh costs.'
Assert-TaskTest (($generalBusinessPlan[8].instruction -match '53001 state and natural progress') -and ($generalBusinessPlan[9].instruction -match 'claim exactly one.*53004 to 53005') -and ($generalBusinessPlan[10].instruction -match 'batch claim.*once.*Do not claim unrelated')) 'General-business achievement sampling must use natural progress and separate single/batch claims.'
Assert-TaskTest (($generalBusinessPlan[11].instruction -match 'achievement page only.*already-unlocked achievement story.*53006 to 53007.*Do not open character archives, story communications') -and ($generalBusinessPlan[11].instruction -notmatch 'read one already unlocked story or lore entry') -and ($generalBusinessPlan[12].instruction -match 'already in your inventory.*exactly one.*Do not buy') -and ($generalBusinessPlan[13].instruction -match 'choice package is already in your inventory.*contents are clearly shown.*Do not buy or guess')) 'General-business story reading must stay on the achievement story 53006 to 53007 and exclude archives/communications; packages must use already-owned, known content.'
Assert-TaskTest (($generalBusinessPlan[14].instruction -match 'pool list.*detail page, pity state, and draw history.*Do not set UP, draw') -and ($generalBusinessPlan[15].instruction -match '67002.*ordinary resources already owned.*once.*Do not dispatch, claim dispatch rewards') -and ($generalBusinessPlan[16].instruction -match '67010.*ordinary resources already owned.*once.*Do not dispatch, claim dispatch rewards')) 'General-business gacha must be read-only and Mimir actions must remain optional, bounded, and separate from dispatch.'
Assert-TaskTest (($generalBusinessPlan[17].instruction -match 'low-difficulty single-player branch in Dream Reconstruction or Black Zone Purification.*not been successfully sampled.*complete one run normally') -and ($generalBusinessPlan[17].instruction -match 'enter s if neither entry matches the visible UI.*branch or conditions are unclear') -and ($generalBusinessPlan[18].instruction -match 'second different low-difficulty single-player branch in Dream Reconstruction or Black Zone Purification.*not been successfully sampled.*complete one run normally') -and ($generalBusinessPlan[18].instruction -match 'enter s if unavailable.*visible entry does not match.*branch or conditions are unclear') -and ($generalBusinessPlan[17].instruction -notmatch 'local coverage notes') -and ($generalBusinessPlan[18].instruction -notmatch 'local coverage notes') -and ($generalBusinessPlan[19].instruction -match 'clearly safe, separate normal menu-exit path.*Otherwise enter s')) 'General-business modes must name the two safe candidate modes, bound sampling to low-difficulty uncovered branches, skip mismatched/unclear entries, and allow an optional safe menu exit.'
Assert-TaskTest (($generalBusinessPlan[20].instruction -match 'achievement and its achievement-story page.*record changed balances, inventory, quotas, progress, and ownership') -and ($generalBusinessPlan[21].instruction -match 'close the client normally.*stop Wireshark manually')) 'General-business plan must review the scoped achievement story state and end with normal exit.'
Assert-TaskThrows { Get-TaskSamplingPlan -Purpose 'general-business0' } 'Unknown general-business purpose must be rejected.'
Assert-TaskThrows { Get-TaskBattleSamplingPlan -Purpose 'general-business' } 'General-business must not enter the battle-only plan route.'
Assert-TaskTest ((ConvertTo-TaskNavigationResponseStatus '') -eq 'done' -and (ConvertTo-TaskNavigationResponseStatus 's') -eq 'skipped' -and (ConvertTo-TaskNavigationResponseStatus 'q') -eq 'aborted') 'General-business Enter, skip, and abort responses must preserve shared meanings.'
$generalStart = '2026-10-25T01:00:00.0000000Z'
$generalEnd = '2026-10-25T01:00:30.0000000Z'
$generalLogin = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $generalStart -EndUtc $generalEnd -Status 'done' -Purpose 'general-business'
$generalShopBefore = New-TaskNavigationMarker -StepCode 'shop-a-before' -StartUtc '2026-10-25T01:01:00.0000000Z' -EndUtc '2026-10-25T01:01:15.0000000Z' -Status 'skipped' -Purpose 'general-business'
$generalShopBuyAbort = New-TaskNavigationMarker -StepCode 'shop-a-buy' -StartUtc '2026-10-25T01:02:00.0000000Z' -EndUtc $null -Status 'aborted' -Purpose 'general-business'
$generalTimeline = ConvertTo-TaskNavigationTimelineJson -Markers @($generalLogin,$generalShopBefore) -Purpose 'general-business'
$generalRows = ConvertFrom-Json -InputObject $generalTimeline
Assert-TaskTest ($generalRows.Count -eq 2 -and $generalRows[0].purpose -eq 'general-business' -and $generalRows[0].status -eq 'done' -and $generalRows[1].status -eq 'skipped') 'General-business timeline must preserve purpose, order, and skipped segments.'
$generalAbortRows = ConvertFrom-Json -InputObject (ConvertTo-TaskNavigationTimelineJson -Markers @($generalLogin,$generalShopBefore,$generalShopBuyAbort) -Purpose 'general-business')
Assert-TaskTest ($generalAbortRows.Count -eq 3 -and $generalAbortRows[2].status -eq 'aborted' -and $null -eq $generalAbortRows[2].end_utc) 'General-business q must persist an incomplete aborted marker.'
$generalAfterAbort = New-TaskNavigationMarker -StepCode 'shop-a-after' -StartUtc '2026-10-25T01:03:00.0000000Z' -EndUtc '2026-10-25T01:03:30.0000000Z' -Status 'done' -Purpose 'general-business'
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($generalLogin,$generalShopBefore,$generalShopBuyAbort,$generalAfterAbort) -Purpose 'general-business' } 'General-business steps after q/abort must be rejected.'
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($generalLogin) -Purpose 'mainline-first-clear' } 'General-business markers must not cross into a mainline timeline even when the step code is shared.'
$legacyGeneralLogin = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $generalStart -EndUtc $generalEnd -Status 'done' -Purpose 'mainline-first-clear'
Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($legacyGeneralLogin) -Purpose 'general-business' } 'Mainline markers must not cross into the general-business timeline even when the step code is shared.'
Assert-TaskThrows { New-TaskNavigationMarker -StepCode 'mainline-new' -StartUtc $generalStart -EndUtc $generalEnd -Status 'done' -Purpose 'general-business' } 'General-business marker creation must reject steps owned by another purpose.'

$topLevelPurposeParameter = @($ast.ParamBlock.Parameters | Where-Object { $_.Name.VariablePath.UserPath -eq 'Purpose' }) | Select-Object -First 1
$topLevelPurposeValidateSet = @($topLevelPurposeParameter.Attributes | Where-Object { $_.TypeName.Name -eq 'ValidateSet' }) | Select-Object -First 1
$approvedTopLevelPurposes = @('startup','password-captcha','own-account-hall','hall-navigation','role-detail-completion','task-rewards','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin','canteen-producers','canteen-producers-relogin')
$topLevelPurposeValues = @($topLevelPurposeValidateSet.PositionalArguments | ForEach-Object { $_.Value })
Assert-TaskTest ($null -ne $topLevelPurposeValidateSet -and (($topLevelPurposeValues -join ',') -ceq ($approvedTopLevelPurposes -join ',')) -and $source.Contains('general_business_sampling_requested=($Purpose -eq ''general-business'')')) 'Top-level Purpose ValidateSet must equal the complete approved set and retain the general-business Preview/record flag.'
$topLevelPurposeHarness = 'function Test-TopLevelPurposeValidateSet { param(' + $topLevelPurposeValidateSet.Extent.Text + ' [string]$Purpose) }'
. ([scriptblock]::Create($topLevelPurposeHarness))
foreach ($approvedPurpose in $approvedTopLevelPurposes) { Test-TopLevelPurposeValidateSet -Purpose $approvedPurpose }
Assert-TaskThrows { Test-TopLevelPurposeValidateSet -Purpose 'not-an-approved-purpose' } 'Unknown top-level purpose must still be rejected by ValidateSet.'
$automaticPurposeSet = @('gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin','canteen-producers','canteen-producers-relogin')
$automaticAssignmentNames = @('taskGapCompletionPurposes','taskGapCompletionRequested','taskRemainingBusinessRequested','taskCanteenSamplingPurposes','taskCanteenSamplingRequested','taskAutomaticCaptureRequested')
$automaticAssignmentText = @()
foreach ($assignmentName in $automaticAssignmentNames) {
    $assignmentNodes = @($ast.FindAll({ param($node) $node -is [Management.Automation.Language.AssignmentStatementAst] -and $node.Left -is [Management.Automation.Language.VariableExpressionAst] -and $node.Left.VariablePath.UserPath -eq $assignmentName }, $true))
    if ($assignmentNodes.Count -ne 1) { throw ('Expected exactly one automatic-capture assignment for ' + $assignmentName) }
    $automaticAssignmentText += $assignmentNodes[0].Extent.Text
}
$automaticCaptureEvaluator = [scriptblock]::Create('param([string]$Purpose)' + "`r`n" + ($automaticAssignmentText -join "`r`n") + "`r`n`$taskAutomaticCaptureRequested")
foreach ($purpose in $approvedTopLevelPurposes) {
    $actualAutomaticCapture = [bool](& $automaticCaptureEvaluator -Purpose $purpose)
    Assert-TaskTest ($actualAutomaticCapture -eq ($purpose -in $automaticPurposeSet)) ('Automatic-capture purpose mismatch: ' + $purpose)
}
$captureParameterGuardNodes = @($ast.FindAll({ param($node) $node -is [Management.Automation.Language.IfStatementAst] }, $true))
$captureInterfaceGuardNode = @($captureParameterGuardNodes | Where-Object { $_.Clauses[0].Item1.Extent.Text.Trim() -ceq "`$PSBoundParameters.ContainsKey('CaptureInterface') -and -not `$taskAutomaticCaptureRequested" }) | Select-Object -First 1
$captureDurationGuardNode = @($captureParameterGuardNodes | Where-Object { $_.Clauses[0].Item1.Extent.Text.Trim() -ceq "`$PSBoundParameters.ContainsKey('CaptureDurationSeconds') -and -not `$taskAutomaticCaptureRequested" }) | Select-Object -First 1
Assert-TaskTest ($null -ne $captureInterfaceGuardNode -and $null -ne $captureDurationGuardNode) 'Both explicit automatic-capture parameter guards must remain present.'
function Invoke-TaskCaptureParameterGuard([scriptblock]$Guard, [bool]$Automatic, [bool]$BindCaptureInterface, [bool]$BindCaptureDuration) {
    $taskAutomaticCaptureRequested = $Automatic
    $taskBoundParameters = @{}
    if ($BindCaptureInterface) { $taskBoundParameters['CaptureInterface'] = $true }
    if ($BindCaptureDuration) { $taskBoundParameters['CaptureDurationSeconds'] = $true }
    $taskGuardText = $Guard.ToString().Replace('$PSBoundParameters','$taskBoundParameters')
    . ([scriptblock]::Create($taskGuardText))
}
$captureInterfaceGuard = [scriptblock]::Create($captureInterfaceGuardNode.Extent.Text)
$captureDurationGuard = [scriptblock]::Create($captureDurationGuardNode.Extent.Text)
foreach ($purpose in $approvedTopLevelPurposes) {
    $automatic = [bool](& $automaticCaptureEvaluator -Purpose $purpose)
    if ($automatic) {
        Invoke-TaskCaptureParameterGuard -Guard $captureInterfaceGuard -Automatic $true -BindCaptureInterface $true -BindCaptureDuration $false
        Assert-TaskTest $true ('CaptureInterface must be allowed for ' + $purpose)
        Invoke-TaskCaptureParameterGuard -Guard $captureDurationGuard -Automatic $true -BindCaptureInterface $false -BindCaptureDuration $true
        Assert-TaskTest $true ('CaptureDurationSeconds must be allowed for ' + $purpose)
    } else {
        Assert-TaskThrows { Invoke-TaskCaptureParameterGuard -Guard $captureInterfaceGuard -Automatic $false -BindCaptureInterface $true -BindCaptureDuration $false } ('CaptureInterface must remain unavailable for ' + $purpose)
        Assert-TaskThrows { Invoke-TaskCaptureParameterGuard -Guard $captureDurationGuard -Automatic $false -BindCaptureInterface $false -BindCaptureDuration $true } ('CaptureDurationSeconds must remain unavailable for ' + $purpose)
        Invoke-TaskCaptureParameterGuard -Guard $captureInterfaceGuard -Automatic $false -BindCaptureInterface $false -BindCaptureDuration $false
        Invoke-TaskCaptureParameterGuard -Guard $captureDurationGuard -Automatic $false -BindCaptureInterface $false -BindCaptureDuration $false
    }
}
Assert-TaskTest ($source.Contains("'general-business-plan.json'") -and $source.Contains("'general-business-timeline.json'") -and $source.Contains("'general-business.pcapng'") -and $source.Contains('general_business_plan_sha256')) 'General-business plan, timeline, capture, and plan hash must have dedicated artifact metadata.'
Assert-TaskTest ($source.Contains('$taskGeneralBusinessTimelinePath = Join-Path $taskRun $taskGeneralBusinessTimelineName') -and $source.Contains("ConvertTo-TaskNavigationTimelineJson -Markers @() -Purpose `$Purpose") -and $source.IndexOf('$taskGeneralBusinessTimelinePath = Join-Path', [StringComparison]::Ordinal) -lt $source.IndexOf('[Diagnostics.Process]::Start($taskStart)', [StringComparison]::Ordinal)) 'PrepareOnly must pre-create the empty purpose-bound general-business timeline before client start.'
Assert-TaskTest ($source.Contains('$taskRecord.inputs_unchanged = [bool]$taskInputsUnchanged') -and $source.Contains('$taskRecord.post_sample_check_scope = ''script-return''')) 'General-business capture must retain the shared post-sample input hash check.'
$gapArtifacts = @('gap-completion-plan.json','gap-completion-timeline.json','gap-completion.pcapng','gap-completion-relogin-plan.json','gap-completion-relogin-timeline.json','gap-completion-relogin.pcapng')
foreach ($artifact in $gapArtifacts) { Assert-TaskTest ($source.Contains($artifact)) ('Gap-completion artifact is missing: ' + $artifact) }
Assert-TaskTest ($source.Contains('gap_completion_sampling_requested=($Purpose -eq ''gap-completion'')') -and $source.Contains('gap_completion_relogin_sampling_requested=($Purpose -eq ''gap-completion-relogin'')') -and $source.Contains('$taskRecord.gap_completion_plan_sha256') -and $source.Contains('$taskRecord.capture_interfaces = @($taskCaptureInterfacesValidated)')) 'Gap-completion Preview and capture metadata must bind purpose, plan, and validated interfaces.'
Assert-TaskTest ($source.Contains("if (`$PSBoundParameters.ContainsKey('CaptureInterface')) { `$taskCaptureInterfaces = @(`$CaptureInterface) } else { `$taskCaptureInterfaces = @() }")) 'An explicitly bound CaptureInterface must be passed into the shared validator.'
$missingInterfaceGuardClause = @($captureParameterGuardNodes | ForEach-Object { $_.Clauses[0] } | Where-Object { $_.Item1.Extent.Text.Trim().Contains('$taskRemainingBusinessRequested') -and $_.Item1.Extent.Text.Trim().Contains('$taskCanteenSamplingRequested') -and $_.Item1.Extent.Text.Trim().Contains("-eq 'Capture'") -and $_.Item1.Extent.Text.Trim().Contains('$PrepareOnly') -and $_.Item1.Extent.Text.Trim().Contains('$taskCaptureInterfaces.Count -eq 0') }) | Select-Object -First 1
Assert-TaskTest ($null -ne $missingInterfaceGuardClause) 'Remaining/canteen capture must have a concrete missing-interface guard.'
function Invoke-TaskMissingInterfaceGuard([scriptblock]$Guard, [bool]$Remaining, [bool]$Canteen, [string]$Mode, [bool]$PrepareOnly, [string[]]$CaptureInterfaces) {
    $taskRemainingBusinessRequested = $Remaining
    $taskCanteenSamplingRequested = $Canteen
    $taskCaptureInterfaces = @($CaptureInterfaces)
    . $Guard
}
$missingInterfaceGuard = [scriptblock]::Create(('if (' + $missingInterfaceGuardClause.Item1.Extent.Text + ') ' + $missingInterfaceGuardClause.Item2.Extent.Text))
Assert-TaskThrows { Invoke-TaskMissingInterfaceGuard -Guard $missingInterfaceGuard -Remaining $true -Canteen $false -Mode 'Capture' -PrepareOnly $false -CaptureInterfaces ([string[]]@()) } 'Remaining business Capture without interfaces must fail before client start.'
Assert-TaskTest ((Invoke-TaskMissingInterfaceGuard -Guard $missingInterfaceGuard -Remaining $true -Canteen $false -Mode 'Preview' -PrepareOnly $false -CaptureInterfaces ([string[]]@())) -eq $null) 'Remaining business Preview must not require capture interfaces.'
Assert-TaskTest ((Invoke-TaskMissingInterfaceGuard -Guard $missingInterfaceGuard -Remaining $true -Canteen $false -Mode 'Capture' -PrepareOnly $true -CaptureInterfaces ([string[]]@())) -eq $null) 'Remaining business PrepareOnly must not require capture interfaces.'
Assert-TaskTest ((Invoke-TaskMissingInterfaceGuard -Guard $missingInterfaceGuard -Remaining $true -Canteen $false -Mode 'Capture' -PrepareOnly $false -CaptureInterfaces @('fixture-npf')) -eq $null) 'Remaining business Capture with one validated interface must pass the missing-interface guard.'
Assert-TaskThrows { Invoke-TaskMissingInterfaceGuard -Guard $missingInterfaceGuard -Remaining $false -Canteen $true -Mode 'Capture' -PrepareOnly $false -CaptureInterfaces ([string[]]@()) } 'Canteen Capture without interfaces must fail before client start.'
$wrapperPath = 'D:\ag-local\tools\lab\start-official-gap-sample.ps1'
$wrapperSource = [IO.File]::ReadAllText($wrapperPath)
$captureStartAt = $source.IndexOf('[Diagnostics.Process]::Start($taskCaptureStart)', [StringComparison]::Ordinal)
$capturePrepareGateAt = $source.IndexOf('if ($PrepareOnly)', [StringComparison]::Ordinal)
$captureClientStartAt = $source.IndexOf('[Diagnostics.Process]::Start($taskStart)', [StringComparison]::Ordinal)
Assert-TaskTest ($captureStartAt -gt $capturePrepareGateAt -and $captureClientStartAt -gt $captureStartAt -and $source.Contains("'pcapng-section-header-and-new-process-alive'") -and $source.Contains('The client was not started. Run: ')) 'Optional Wireshark capture must start after PrepareOnly and be verified before the client.'
    Assert-TaskTest (
        $source.Contains("`$taskCaptureArgumentVector += @('-k','-w',`$taskCaptureFile,'-a',('duration:' + `$taskCaptureDuration))") -and
        $source.Contains("@('-i',`$taskCaptureInterface)") -and
        $source.Contains('[ValidateRange(60,7200)][int]$CaptureDurationSeconds = 1800') -and
        $wrapperSource.Contains('[ValidateRange(60,7200)][int]$CaptureDurationSeconds = 1800') -and
        $wrapperSource.Contains('CaptureDurationSeconds = $CaptureDurationSeconds') -and
        $source.Contains("if (`$PSBoundParameters.ContainsKey('CaptureDurationSeconds') -and -not `$taskAutomaticCaptureRequested)") -and
        $source.Contains('$taskRecord.capture_duration_seconds = $taskCaptureDuration') -and
        $source.Contains('capture_duration_seconds=$taskCaptureDurationForMetadata') -and
        $source.Contains("if (`$taskCanteenSamplingRequested -and -not `$PSBoundParameters.ContainsKey('CaptureDurationSeconds')) { `$taskCaptureDuration = 3600 }") -and
        -not $source.Contains("'-f'")
    ) 'Wireshark must keep duration autostop, the 1800-second gap default, the 60..7200 range, automatic-purpose metadata, the canteen 3600-second fallback, and no capture filter.'
$wrapperBytes = [IO.File]::ReadAllBytes($wrapperPath)
foreach ($byte in $wrapperBytes) { if ($byte -gt 127) { throw 'Gap wrapper source must remain ASCII.' } }
$wrapperTokens = $null
$wrapperErrors = $null
$wrapperAst = [Management.Automation.Language.Parser]::ParseInput($wrapperSource,[ref]$wrapperTokens,[ref]$wrapperErrors)
Assert-TaskTest ($wrapperErrors.Count -eq 0 -and $wrapperSource.Contains("[ValidateSet('Main','Relogin')][string]`$Phase = 'Main'") -and $wrapperSource.Contains("[ValidateSet('Preview','Capture')][string]`$Mode = 'Capture'") -and $wrapperSource.Contains('& $taskSamplerPath @taskSamplerArguments') -and -not $wrapperSource.Contains('-Label')) 'Gap wrapper must expose real Phase/Mode options and directly invoke the existing sampler.'
Assert-TaskTest ($wrapperSource.Contains("Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0'") -and $wrapperSource.Contains("Get-NetAdapter -IncludeHidden") -and $wrapperSource.Contains('InterfaceGuid') -and $wrapperSource.Contains('At most four capture interfaces') -and $source.Contains('DumpcapPath') -and $source.Contains('dumpcap -D') -and $source.Contains('Resolve-TaskCaptureInterfaces')) 'Gap wrapper must pass all active IPv4 route adapter GUIDs to the sampler for exact dumpcap mapping.'
$loadoutInstructions = @($battlePlanCases[0].plan | ForEach-Object { $_.instruction })
Assert-TaskTest (($loadoutInstructions[2] -match 'already-owned and unlocked.*restore.*Do not unlock.*spend currency') -and ($loadoutInstructions[3] -match 'not the Mimir Observatory dispatch page.*already-unlocked.*restore.*Do not unlock') -and ($loadoutInstructions[4] -match 'empty slot.*save it.*rename it AGSample.*apply it.*restore.*delete only.*Never overwrite') -and ($loadoutInstructions[5] -match 'empty slot.*save it.*rename it AGSample.*apply it.*restore.*delete only.*Do not enhance or decompose') -and ($loadoutInstructions[6] -match 'already-owned and unlocked.*restore.*Do not enter a battle')) 'Loadout instructions must limit reversible configuration to owned or unlocked choices and protect existing plans.'
Assert-TaskTest (($loadoutInstructions[1] -match 'daily, weekly, and battle pass task progress') -and ($loadoutInstructions[7] -match 'previously cleared.*exactly one battle at multiplier x1.*Do not sweep, repeat.*large resource package') -and ($loadoutInstructions[8] -match 'Enter s if hard mode is unavailable') -and ($loadoutInstructions[9] -match 'exactly one battle at multiplier x1.*Do not sweep, repeat') -and ($loadoutInstructions[10] -match 'exactly one battle at multiplier x1.*Do not sweep, repeat') -and ($loadoutInstructions[11] -match 'exactly one battle at multiplier x1.*Do not sweep, repeat') -and ($loadoutInstructions[12] -match 'free character trial entry.*one trial battle once.*Do not draw.*buy a ticket') -and ($loadoutInstructions[13] -match 'currently available free entry.*enter once.*results screen.*Do not.*repeat the test') -and ($loadoutInstructions[14] -match 'may consume stamina.*Do not deliberately lose, disconnect, or force-close') -and ($loadoutInstructions[15] -match 'daily, weekly, and battle pass task changes.*at most one task already completed naturally.*prioritizing a completed daily or weekly') -and ($loadoutInstructions[16] -match 'Restore every changed.*recorded original value.*wait 30 seconds.*close the client normally')) 'Loadout battle instructions must include battle pass progress, bound battles, disclose possible stamina use, and restore settings.'
$challengeInstructions = @($battlePlanCases[1].plan | ForEach-Object { $_.instruction })
Assert-TaskTest (($challengeInstructions[1] -match 'Do not reset.*purchase attempts.*continue its current state.*multiplayer.*guild cooperation') -and ($challengeInstructions[2..8] | Where-Object { $_ -notmatch 'lowest available difficulty' }).Count -eq 0 -and ($challengeInstructions[10] -match 'lowest available difficulty')) 'Challenge instructions must preserve ongoing progress and use one lowest-difficulty attempt.'
Assert-TaskTest (($challengeInstructions[1] -match 'daily, weekly, and battle pass task progress') -and ($challengeInstructions[3] -match 'Advanced or Distorted Dream.*independent entry.*does not switch, clear, or reset this week''s progress.*using one normally available attempt.*Do not purchase attempts or access, reset or clear weekly progress, or switch weekly progress.*Enter s if unavailable, unclear, no normal attempt is available') -and ($challengeInstructions[3] -notmatch 'Do not spend an extra attempt') -and ($challengeInstructions[5] -match 'Equipment Seizure \(Media Extraction\).*mode name is unclear') -and ($challengeInstructions[7] -match 'Iteration Verification \(Core Verification\)') -and ($challengeInstructions[8] -match 'challenge variant.*continue any existing progress.*Do not reset') -and ($challengeInstructions[9] -match 'only one node or stage.*Do not reset.*full cycle') -and ($challengeInstructions[10] -match 'single-player event.*without purchasing a ticket') -and ($challengeInstructions[11] -match 'at most one challenge reward.*naturally available.*Do not reset') -and ($challengeInstructions[12] -match 'daily, weekly, and battle pass task changes.*at most one task already completed naturally.*completed daily or weekly') -and ($challengeInstructions[13] -match 'Restore any temporary formation or settings changed for this group.*main hall.*wait idle for 30 seconds.*close the client normally')) 'Challenge instructions must gate unclear modes, allow normal attempts, avoid resets and purchases, include battle pass tasks, and restore temporary settings.'
$explorationInstructions = @($battlePlanCases[2].plan | ForEach-Object { $_.instruction })
Assert-TaskTest (($explorationInstructions[1] -match 'daily, weekly, and battle pass task progress.*Continue any existing run without resetting it; if no run is active, you may start a currently available unlocked mode') -and ($explorationInstructions[2] -match 'continue an active run or start a new run if none is active.*one combat node.*one naturally presented event or choice.*normal save and leave.*If that node naturally ends the run, allow normal settlement.*do not force a full run or grind to reach its end.*Do not abandon an existing run') -and ($explorationInstructions[3] -match 'continue an active map without resetting it, or start a new map if none is active.*one combat node.*normal save and leave') -and ($explorationInstructions[4] -match 'currently open, independent chessboard map event.*Chinese guide.*same map already observed for Causality Map.*Continue an active run without resetting it, or start the available mode if no run is active.*one node.*save and leave normally.*Enter s if unclear.*Do not search for an old event') -and ($explorationInstructions[5] -match 'Rogue Team is an internal English name; see the Chinese guide for the visible mode name.*currently available unlocked mode.*continue an active run without resetting it, or start it if no run is active.*one node.*save and leave normally.*Enter s if the visible mode is unclear') -and ($explorationInstructions[7] -match 'daily, weekly, and battle pass task changes.*at most one task already completed naturally.*prioritizing a completed daily or weekly') -and ($explorationInstructions[8] -match 'Restore any temporary formation or settings changed for this group.*main hall.*wait idle for 30 seconds.*close the client normally')) 'Exploration instructions must permit safe new runs, preserve active progress, bound nodes, skip unclear modes, include battle pass tasks, and restore temporary settings.'
$seizureInstructions = @($battlePlanCases[3].plan | ForEach-Object { $_.instruction })
Assert-TaskTest (($seizureInstructions[0] -match 'existing account.*target server.*main hall.*wait 30 seconds') -and ($seizureInstructions[1] -match 'Equipment Seizure \(Media Extraction\).*stage, affixes, multiplier, daily high score, and weekly total.*same team.*Do not claim rewards') -and ($seizureInstructions[2] -match 'recorded stage, affixes, multiplier, and team when possible.*one normal run through settlement.*HUD shows cumulative points.*cumulative score at the end of several waves.*final score.*ending condition.*waves or kills.*elapsed time.*results screenshot.*No need to screenshot every wave.*Do not buy stamina or revives.*rare items.*or revive') -and ($seizureInstructions[3] -match 'repeat one normal settlement with the same settings.*HUD shows cumulative points.*cumulative score at the end of several waves.*same final score.*ending condition.*waves or kills.*elapsed time.*results screenshot.*No need to screenshot every wave.*Otherwise enter s') -and ($seizureInstructions[4] -match 'only once.*few full waves.*normal in-game menu.*before exit.*after exit.*Enter s.*do not deliberately use revives') -and ($seizureInstructions[5] -match 'daily high score and weekly total.*Do not claim rewards') -and ($seizureInstructions[6] -match 'main hall normally.*wait 30 seconds.*close the client normally')) 'Seizure-score plan must capture comparable score inputs/results, keep optional repeats skippable, avoid purchases/revives, and finish at the hall.'
$seizureArtifactPurpose = 'seizure-score'
$seizureArtifactNames = @(
    ($seizureArtifactPurpose + '-plan.json')
    ($seizureArtifactPurpose + '-timeline.json')
    ($seizureArtifactPurpose + '.pcapng')
)
Assert-TaskTest (($seizureArtifactNames -join ',') -eq 'seizure-score-plan.json,seizure-score-timeline.json,seizure-score.pcapng') 'Seizure-score plan, timeline, and capture names must be purpose-specific.'
Assert-TaskTest ($source.Contains('Every configuration change, battle, or reward may change your official account.') -and $source.Contains('Press Enter only marks the current step; it does not mean every protocol was captured.') -and $source.Contains('q saves an aborted marker.')) 'Battle capture instructions must disclose account changes, Enter semantics, and q persistence.'

$inputNames = @('AetherGazer.exe','GameAssembly.dll','UnityPlayer.dll','AetherGazer_Data\il2cpp_data\Metadata\global-metadata.dat','AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys','AetherGazer_Data\StreamingAssets\Windows\AssetHash_Info.bytes','AetherGazer_Data\StreamingAssets\Windows\assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes')
$fixedInputValues = @('99a8b1f556afbe881025ba8c771ad6b2680984130232639c137f428918673524',$null,'5e539ba2b9ec9832b7a1ab4c25933a1471af698fef15b5aadf7cdffd906d0129',$null,'d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019','35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda','35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda')
$baselineInputs = [ordered]@{}
$hotfixInputs = [ordered]@{}
for ($index = 0; $index -lt $inputNames.Count; $index++) { $baselineInputs[$inputNames[$index]] = $fixedInputValues[$index]; $hotfixInputs[$inputNames[$index]] = $fixedInputValues[$index] }
$baselineInputs['GameAssembly.dll'] = '03000ddd89ead039434ec71058d03434d9b69f79e654f91633ad4eaf7e6446e7'
$baselineInputs['AetherGazer_Data\il2cpp_data\Metadata\global-metadata.dat'] = '66167ebe4a1d57df7f4ed1241c51bfe63c128eb8b5bac9a70c6d06c0d92c5c5d'
$hotfixInputs['GameAssembly.dll'] = 'e5ddc9c8e7a2de662935ad4f7ed2541edf2bff326b443fd4d99bc4871c3c7fa1'
$hotfixInputs['AetherGazer_Data\il2cpp_data\Metadata\global-metadata.dat'] = '55f2c153bdd968d80265b76f6dfc4df55b4602579f0c8862d21545148bb51187'
Assert-TaskTest ((Resolve-TaskClientVariant -ObservedHashes $baselineInputs) -eq 'baseline-307-321') 'The complete baseline tuple must resolve to its explicit variant.'
Assert-TaskTest ((Resolve-TaskClientVariant -ObservedHashes $hotfixInputs) -eq 'native-hotfix-20261020-307-321') 'The complete native hotfix tuple must resolve to its explicit variant.'
$mixedInputs = [ordered]@{}; foreach ($inputName in $inputNames) { $mixedInputs[$inputName] = $baselineInputs[$inputName] }; $mixedInputs['GameAssembly.dll'] = $hotfixInputs['GameAssembly.dll']
Assert-TaskThrows { Resolve-TaskClientVariant -ObservedHashes $mixedInputs } 'A mixed native DLL/metadata tuple must fail closed.'
$mixedInputs = [ordered]@{}; foreach ($inputName in $inputNames) { $mixedInputs[$inputName] = $baselineInputs[$inputName] }; $mixedInputs['AetherGazer_Data\il2cpp_data\Metadata\global-metadata.dat'] = $hotfixInputs['AetherGazer_Data\il2cpp_data\Metadata\global-metadata.dat']
Assert-TaskThrows { Resolve-TaskClientVariant -ObservedHashes $mixedInputs } 'The inverse mixed native DLL/metadata tuple must fail closed.'
$unknownInputs = [ordered]@{}; foreach ($inputName in $inputNames) { $unknownInputs[$inputName] = $baselineInputs[$inputName] }; $unknownInputs['GameAssembly.dll'] = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'
Assert-TaskThrows { Resolve-TaskClientVariant -ObservedHashes $unknownInputs } 'An unknown native hash must fail closed.'
$missingInput = [ordered]@{}; foreach ($inputName in $inputNames) { if ($inputName -ne 'UnityPlayer.dll') { $missingInput[$inputName] = $baselineInputs[$inputName] } }
Assert-TaskThrows { Resolve-TaskClientVariant -ObservedHashes $missingInput } 'An incomplete input map must fail closed.'
$extraInput = [ordered]@{}; foreach ($inputName in $inputNames) { $extraInput[$inputName] = $baselineInputs[$inputName] }; $extraInput['extra.bin'] = 'b'
Assert-TaskThrows { Resolve-TaskClientVariant -ObservedHashes $extraInput } 'An input map with extra files must fail closed.'
$indexChanged = [ordered]@{}; foreach ($inputName in $inputNames) { $indexChanged[$inputName] = $baselineInputs[$inputName] }; $indexChanged[$inputNames[6]] = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'
Assert-TaskThrows { Resolve-TaskClientVariant -ObservedHashes $indexChanged } 'A changed resource index must fail closed.'
$indexChanged = [ordered]@{}; foreach ($inputName in $inputNames) { $indexChanged[$inputName] = $baselineInputs[$inputName] }; $indexChanged[$inputNames[5]] = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'
Assert-TaskThrows { Resolve-TaskClientVariant -ObservedHashes $indexChanged } 'A changed AssetHash_Info index must fail closed.'
Assert-TaskTest (Test-TaskInputsUnchanged -Expected $baselineInputs -Observed $baselineInputs) 'A complete identical post-sample snapshot must remain usable for the launch variant.'
$driftInputs = [ordered]@{}; foreach ($inputName in $inputNames) { $driftInputs[$inputName] = $baselineInputs[$inputName] }; $driftInputs['GameAssembly.dll'] = $hotfixInputs['GameAssembly.dll']
Assert-TaskTest (-not (Test-TaskInputsUnchanged -Expected $baselineInputs -Observed $driftInputs)) 'A changed post-sample input must invalidate the sample for the launch variant.'
Assert-TaskTest (-not (Test-TaskInputsUnchanged -Expected $baselineInputs -Observed $missingInput)) 'An incomplete post-sample snapshot must not be treated as unchanged.'

$root = Join-Path ([IO.Path]::GetTempPath()) ('hall-navigation-test-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $root | Out-Null
try {
    foreach ($battleCase in $battlePlanCases) {
        $battleRun = Join-Path $root $battleCase.purpose
        New-Item -ItemType Directory -Path $battleRun | Out-Null
        $battlePlanName = $battleCase.purpose + '-plan.json'
        $battleTimelineName = $battleCase.purpose + '-timeline.json'
        $battleCaptureName = $battleCase.purpose + '.pcapng'
        Assert-TaskTest (($battlePlanName -ne $battleTimelineName) -and ($battlePlanName -ne $battleCaptureName) -and ($battleTimelineName -ne $battleCaptureName)) ($battleCase.purpose + ' plan, timeline, and capture names must be distinct.')
        $battlePlanPath = Join-Path $battleRun $battlePlanName
        $battleTimelinePath = Join-Path $battleRun $battleTimelineName
        $battleCaptureRecordPath = Join-Path $battleRun 'capture.json'
        [IO.File]::WriteAllText($battlePlanPath, (ConvertTo-Json -InputObject $battleCase.plan -Depth 4), (New-Object Text.UTF8Encoding($false)))
        [IO.File]::WriteAllText($battleTimelinePath, (ConvertTo-TaskNavigationTimelineJson -Markers $battleCase.markers -Purpose $battleCase.purpose), (New-Object Text.UTF8Encoding($false)))
        $battlePlanHash = (Get-FileHash -LiteralPath $battlePlanPath -Algorithm SHA256).Hash.ToLowerInvariant()
        $battleSourceHash = (Get-FileHash -LiteralPath $scriptPath -Algorithm SHA256).Hash.ToLowerInvariant()
        $battleCaptureRecord = [ordered]@{ purpose=$battleCase.purpose; source_sha256=$battleSourceHash; battle_plan_name=$battlePlanName; battle_timeline_name=$battleTimelineName; battle_capture_name=$battleCaptureName; battle_sampling_plan_sha256=$battlePlanHash }
        [IO.File]::WriteAllText($battleCaptureRecordPath, (ConvertTo-Json -InputObject $battleCaptureRecord -Depth 4), (New-Object Text.UTF8Encoding($false)))
        $battleCaptureRoundTrip = ConvertFrom-Json -InputObject ([IO.File]::ReadAllText($battleCaptureRecordPath))
        Assert-TaskTest ((Test-Path -LiteralPath $battlePlanPath) -and (Test-Path -LiteralPath $battleTimelinePath) -and (Test-Path -LiteralPath $battleCaptureRecordPath) -and $battleCaptureRoundTrip.purpose -eq $battleCase.purpose -and $battleCaptureRoundTrip.source_sha256 -eq $battleSourceHash -and $battleCaptureRoundTrip.battle_sampling_plan_sha256 -eq $battlePlanHash -and $battleCaptureRoundTrip.battle_plan_name -eq $battlePlanName -and $battleCaptureRoundTrip.battle_timeline_name -eq $battleTimelineName -and $battleCaptureRoundTrip.battle_capture_name -eq $battleCaptureName) ($battleCase.purpose + ' artifacts must be independently named and capture metadata must bind source and plan hashes.')
        Assert-TaskTest (([IO.File]::ReadAllText($battlePlanPath).Contains($battleCase.codes[-1])) -and ([IO.File]::ReadAllText($battleTimelinePath).Contains($battleCase.purpose))) ($battleCase.purpose + ' plan and timeline must keep purpose-specific content.')
    }
    $planPath = Join-Path $root 'navigation-plan.json'
    $timelinePath = Join-Path $root 'navigation-timeline.json'
    [IO.File]::WriteAllText($planPath, (ConvertTo-Json -InputObject $plan -Depth 4), (New-Object Text.UTF8Encoding($false)))
    Assert-TaskTest ((ConvertTo-TaskNavigationTimelineJson -Markers @()) -eq '[]') 'An empty timeline must serialize as an empty array.'
    $readPlanJson = [IO.File]::ReadAllText($planPath)
    Assert-TaskTest ($readPlanJson.TrimStart().StartsWith('[') -and ([regex]::Matches($readPlanJson, '"stepcode"').Count -eq 7) -and [regex]::IsMatch($readPlanJson, '"stepcode"\s*:\s*"login-hall"') -and [regex]::IsMatch($readPlanJson, '"stepcode"\s*:\s*"hall-idle-exit"')) 'Fixed plan did not round-trip.'

    $start1 = '2026-10-17T01:00:00.0000000Z'
    $end1 = '2026-10-17T01:00:30.0000000Z'
    $start2 = '2026-10-17T01:01:00.0000000Z'
    $end2 = '2026-10-17T01:02:00.0000000Z'
    $done = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $end1 -Status 'done'
    $skip = New-TaskNavigationMarker -StepCode 'hero-overview' -StartUtc $start2 -EndUtc $end2 -Status 'skipped'
    $normalTimeline = ConvertTo-TaskNavigationTimelineJson -Markers @($done,$skip)
    [IO.File]::WriteAllText($timelinePath, $normalTimeline, (New-Object Text.UTF8Encoding($false)))
    $readTimelineJson = [IO.File]::ReadAllText($timelinePath)
    Assert-TaskTest (([regex]::Matches($readTimelineJson, '"stepcode"').Count -eq 2) -and [regex]::IsMatch($readTimelineJson, '"status"\s*:\s*"done"') -and [regex]::IsMatch($readTimelineJson, '"status"\s*:\s*"skipped"')) 'Done/skip timeline did not round-trip.'
    Assert-TaskTest (([regex]::Matches($readTimelineJson, '"[a-z_]+"\s*:').Count -eq 10)) 'Timeline persisted unexpected fields.'

    $roleLogin = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $end1 -Status 'done' -Purpose 'role-detail-completion'
    $roleInfo = New-TaskNavigationMarker -StepCode 'role-information' -StartUtc $start2 -EndUtc $end2 -Status 'done' -Purpose 'role-detail-completion'
    $roleHeartRate = New-TaskNavigationMarker -StepCode 'heart-rate' -StartUtc '2026-10-17T01:03:00.0000000Z' -EndUtc '2026-10-17T01:03:30.0000000Z' -Status 'skipped' -Purpose 'role-detail-completion'
    $roleTimeline = ConvertTo-TaskNavigationTimelineJson -Markers @($roleLogin,$roleInfo,$roleHeartRate) -Purpose 'role-detail-completion'
    Assert-TaskTest (([regex]::Matches($roleTimeline, '"stepcode"').Count -eq 3) -and [regex]::IsMatch($roleTimeline, '"stepcode"\s*:\s*"role-information"') -and [regex]::IsMatch($roleTimeline, '"status"\s*:\s*"skipped"')) 'Role plan timeline did not serialize against its selected plan.'
    Assert-TaskTest ((ConvertTo-Json -InputObject $rolePlan -Depth 4).Contains('trust-gift-upgrade') -and ((@($rolePlan | ForEach-Object { $_.stepcode }) -join ',') -ne (@($plan | ForEach-Object { $_.stepcode }) -join ','))) 'Serialized role plan and marker plan must use the role-specific step list.'
    Assert-TaskThrows { New-TaskNavigationMarker -StepCode 'role-information' -StartUtc $start1 -EndUtc $end1 -Status 'done' -Purpose 'hall-navigation' } 'Role-only marker must be rejected by the hall-navigation plan.'
    Assert-TaskThrows { New-TaskNavigationMarker -StepCode 'hero-overview' -StartUtc $start1 -EndUtc $end1 -Status 'done' -Purpose 'role-detail-completion' } 'Hall-only marker must be rejected by the role plan.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($roleInfo) } 'Role marker must be rejected when serialized with the default hall-navigation plan.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($skip) -Purpose 'role-detail-completion' } 'Hall marker must be rejected when serialized with the role plan.'

    $stationLogin = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $end1 -Status 'done' -Purpose 'station-business'
    $stationBefore = New-TaskNavigationMarker -StepCode 'station-before' -StartUtc $start2 -EndUtc $end2 -Status 'done' -Purpose 'station-business'
    $stationSkipped = New-TaskNavigationMarker -StepCode 'station-finish' -StartUtc '2026-10-17T01:03:00.0000000Z' -EndUtc '2026-10-17T01:03:10.0000000Z' -Status 'skipped' -Purpose 'station-business'
    $stationTimeline = ConvertTo-TaskNavigationTimelineJson -Markers @($stationLogin,$stationBefore,$stationSkipped) -Purpose 'station-business'
    $stationRows = ConvertFrom-Json -InputObject $stationTimeline
    Assert-TaskTest ($stationRows.Count -eq 3 -and $stationRows[0].purpose -eq 'station-business' -and $stationRows[2].status -eq 'skipped') 'Station timeline must preserve purpose and skipped status.'
    Assert-TaskTest ((@($stationRows[0].PSObject.Properties.Name) -join ',') -eq 'stepcode,start_utc,end_utc,status,purpose') 'Station marker fields changed.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($stationLogin,$stationBefore) } 'Station markers must be rejected under the default navigation purpose.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($stationLogin,$stationBefore) -Purpose 'role-detail-completion' } 'Station markers must be rejected under the role plan.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @((New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $end1 -Status 'done' -Purpose 'hall-navigation')) -Purpose 'station-business' } 'Mixed-purpose markers must be rejected.'
    $stationAbort = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $null -Status 'aborted' -Purpose 'station-business'
    Assert-TaskTest ((ConvertFrom-Json (ConvertTo-TaskNavigationTimelineJson -Markers @($stationAbort) -Purpose 'station-business'))[0].status -eq 'aborted') 'Station abort marker must serialize.'
    Assert-TaskThrows { New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc '2026-10-17T01:00:00+08:00' -EndUtc $end1 -Status 'done' -Purpose 'station-business' } 'Station markers must require UTC timestamps.'
    $stationPlanPath = Join-Path $root 'station-business-plan.json'
    $stationTimelinePath = Join-Path $root 'station-business-timeline.json'
    [IO.File]::WriteAllText($stationPlanPath, (ConvertTo-Json -InputObject $stationPlan -Depth 4), (New-Object Text.UTF8Encoding($false)))
    [IO.File]::WriteAllText($stationTimelinePath, $stationTimeline, (New-Object Text.UTF8Encoding($false)))
    Assert-TaskTest ((Test-Path -LiteralPath $stationPlanPath) -and (Test-Path -LiteralPath $stationTimelinePath) -and ([IO.File]::ReadAllText($stationPlanPath).Contains('station-before')) -and ([IO.File]::ReadAllText($stationTimelinePath).Contains('station-business'))) 'Synthetic station artifacts must keep independent names and purpose metadata.'

    $stationEquipmentMarkers = @()
    $stationEquipmentStart = [DateTimeOffset]::Parse('2026-10-17T02:00:00.0000000Z')
    for ($stationEquipmentIndex = 0; $stationEquipmentIndex -lt $stationEquipmentPlan.Count; $stationEquipmentIndex++) {
        $markerStart = $stationEquipmentStart.AddMinutes($stationEquipmentIndex * 2).ToString('o')
        $markerEnd = $stationEquipmentStart.AddMinutes($stationEquipmentIndex * 2 + 1).ToString('o')
        $markerStatus = if ($stationEquipmentIndex -in @(3,6,11,16,17,18,20,21)) { 'skipped' } else { 'done' }
        $stationEquipmentMarkers += New-TaskNavigationMarker -StepCode $stationEquipmentPlan[$stationEquipmentIndex].stepcode -StartUtc $markerStart -EndUtc $markerEnd -Status $markerStatus -Purpose 'station-equipment'
    }
    $stationEquipmentTimeline = ConvertTo-TaskNavigationTimelineJson -Markers $stationEquipmentMarkers -Purpose 'station-equipment'
    $stationEquipmentRows = ConvertFrom-Json -InputObject $stationEquipmentTimeline
    Assert-TaskTest (@($stationEquipmentRows.stepcode).Count -eq 23 -and $stationEquipmentRows.purpose[0] -eq 'station-equipment' -and $stationEquipmentRows.stepcode[22] -eq 'state-reopen-exit' -and $stationEquipmentRows.status[3] -eq 'skipped') 'Station-equipment timeline must preserve all ordered steps, purpose, and skip status.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($stationEquipmentMarkers[0],$stationEquipmentMarkers[2]) -Purpose 'station-equipment' } 'Station-equipment out-of-order markers must be rejected.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($stationEquipmentMarkers[0],$stationEquipmentMarkers[0]) -Purpose 'station-equipment' } 'Station-equipment duplicate markers must be rejected.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @((New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $end1 -Status 'done' -Purpose 'station-business')) -Purpose 'station-equipment' } 'Station-business marker must not enter station-equipment timeline.'
    Assert-TaskThrows { New-TaskNavigationMarker -StepCode 'unknown-step' -StartUtc $start1 -EndUtc $end1 -Status 'done' -Purpose 'station-equipment' } 'Unknown station-equipment steps must be rejected.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($stationEquipmentMarkers) -Purpose 'station-business' } 'Station-equipment markers must not enter station-business timeline.'
    $stationEquipmentAbort = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $null -Status 'aborted' -Purpose 'station-equipment'
    Assert-TaskTest ((ConvertFrom-Json (ConvertTo-TaskNavigationTimelineJson -Markers @($stationEquipmentAbort) -Purpose 'station-equipment'))[0].status -eq 'aborted') 'Station-equipment abort marker must serialize.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($stationEquipmentAbort,$stationEquipmentMarkers[1]) -Purpose 'station-equipment' } 'Station-equipment steps after abort must be rejected.'
    $stationEquipmentPlanPath = Join-Path $root 'station-equipment-plan.json'
    $stationEquipmentTimelinePath = Join-Path $root 'station-equipment-timeline.json'
    [IO.File]::WriteAllText($stationEquipmentPlanPath, (ConvertTo-Json -InputObject $stationEquipmentPlan -Depth 4), (New-Object Text.UTF8Encoding($false)))
    [IO.File]::WriteAllText($stationEquipmentTimelinePath, $stationEquipmentTimeline, (New-Object Text.UTF8Encoding($false)))
    Assert-TaskTest ((Test-Path -LiteralPath $stationEquipmentPlanPath) -and (Test-Path -LiteralPath $stationEquipmentTimelinePath) -and ([IO.File]::ReadAllText($stationEquipmentPlanPath).Contains('servant-equip-restore')) -and ([IO.File]::ReadAllText($stationEquipmentTimelinePath).Contains('station-equipment'))) 'Synthetic station-equipment artifacts must use dedicated names and purpose metadata.'

    $progressionLogin = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $end1 -Status 'done' -Purpose 'progression-rewards'
    $progressionBefore = New-TaskNavigationMarker -StepCode 'task-before' -StartUtc $start2 -EndUtc $end2 -Status 'done' -Purpose 'progression-rewards'
    $progressionSkipped = New-TaskNavigationMarker -StepCode 'hero-exp' -StartUtc '2026-10-17T01:03:00.0000000Z' -EndUtc '2026-10-17T01:03:10.0000000Z' -Status 'skipped' -Purpose 'progression-rewards'
    $progressionTimeline = ConvertTo-TaskNavigationTimelineJson -Markers @($progressionLogin,$progressionBefore,$progressionSkipped) -Purpose 'progression-rewards'
    $progressionRows = ConvertFrom-Json -InputObject $progressionTimeline
    Assert-TaskTest ($progressionRows.Count -eq 3 -and $progressionRows[0].purpose -eq 'progression-rewards' -and $progressionRows[2].status -eq 'skipped') 'Progression-rewards timeline must preserve purpose and skipped status.'
    Assert-TaskTest ((@($progressionRows[0].PSObject.Properties.Name) -join ',') -eq 'stepcode,start_utc,end_utc,status,purpose') 'Progression-rewards marker schema changed.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($progressionLogin,$progressionBefore) } 'Progression-rewards markers must be rejected under the default navigation purpose.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($progressionLogin,$progressionBefore) -Purpose 'station-business' } 'Progression-rewards markers must be rejected under the station plan.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @((New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $end1 -Status 'done' -Purpose 'station-business')) -Purpose 'progression-rewards' } 'Cross-purpose markers must be rejected.'
    $progressionAbort = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $null -Status 'aborted' -Purpose 'progression-rewards'
    Assert-TaskTest ((ConvertFrom-Json (ConvertTo-TaskNavigationTimelineJson -Markers @($progressionAbort) -Purpose 'progression-rewards'))[0].status -eq 'aborted') 'Progression-rewards abort marker must serialize.'
    Assert-TaskThrows { New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc '2026-10-17T01:00:00+08:00' -EndUtc $end1 -Status 'done' -Purpose 'progression-rewards' } 'Progression-rewards markers must require UTC timestamps.'
    $progressionPlanPath = Join-Path $root 'progression-rewards-plan.json'
    $progressionTimelinePath = Join-Path $root 'progression-rewards-timeline.json'
    [IO.File]::WriteAllText($progressionPlanPath, (ConvertTo-Json -InputObject $progressionPlan -Depth 4), (New-Object Text.UTF8Encoding($false)))
    [IO.File]::WriteAllText($progressionTimelinePath, $progressionTimeline, (New-Object Text.UTF8Encoding($false)))
    Assert-TaskTest ((Test-Path -LiteralPath $progressionPlanPath) -and (Test-Path -LiteralPath $progressionTimelinePath) -and ([IO.File]::ReadAllText($progressionPlanPath).Contains('passport-free-reward')) -and ([IO.File]::ReadAllText($progressionTimelinePath).Contains('progression-rewards'))) 'Progression-rewards artifacts must keep independent names and purpose metadata.'

    $taskLogin = New-TaskRewardsMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $end1 -Status 'done'
    $taskBefore = New-TaskRewardsMarker -StepCode 'task-before' -StartUtc $start2 -EndUtc $end2 -Status 'done'
    $taskSkippedClaim = New-TaskRewardsMarker -StepCode 'daily-single' -StartUtc '2026-10-17T01:03:00.0000000Z' -EndUtc '2026-10-17T01:03:10.0000000Z' -Status 'skipped'
    $taskTimeline = ConvertTo-TaskRewardsTimelineJson -Markers @($taskLogin,$taskBefore,$taskSkippedClaim)
    $taskTimelineRows = ConvertFrom-Json -InputObject $taskTimeline
    Assert-TaskTest ($taskTimelineRows.Count -eq 3 -and $taskTimelineRows[0].status -eq 'done' -and $taskTimelineRows[2].status -eq 'skipped') 'Task skip must persist as skipped and never be counted as a completed claim.'
    Assert-TaskThrows { ConvertTo-TaskRewardsTimelineJson -Markers @($done) } 'Navigation marker must not enter the task-rewards timeline.'
    Assert-TaskThrows { New-TaskRewardsMarker -StepCode 'hero-overview' -StartUtc $start1 -EndUtc $end1 -Status 'done' } 'Navigation-only step must be rejected by the task-rewards plan.'
    Assert-TaskThrows { ConvertTo-TaskRewardsTimelineJson -Markers @($taskSkippedClaim) } 'Out-of-order task-rewards marker must be rejected.'
    Assert-TaskThrows { ConvertTo-TaskRewardsTimelineJson -Markers @($taskLogin,(New-TaskRewardsMarker -StepCode 'task-before' -StartUtc $start2 -EndUtc $end2 -Status 'aborted'),$taskSkippedClaim) } 'Task-rewards steps after abort must be rejected.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($taskLogin) } 'Task-rewards marker must not enter a navigation timeline.'

    $responseCases = @(@('', 'done'),@('s','skipped'),@('q','aborted'))
    foreach ($case in $responseCases) { Assert-TaskTest ((ConvertTo-TaskNavigationResponseStatus $case[0]) -eq $case[1]) ('Wrong response result for ' + $case[1]) }
    Assert-TaskThrows { ConvertTo-TaskNavigationResponseStatus 'arbitrary private text' } 'Arbitrary response text must be rejected.'
    Assert-TaskTest (-not $normalTimeline.Contains('arbitrary private text')) 'Response text leaked into timeline.'

    $abort = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $end1 -Status 'aborted'
    $abortTimeline = ConvertTo-TaskNavigationTimelineJson -Markers @($abort)
    Assert-TaskTest ((ConvertFrom-Json $abortTimeline)[0].status -eq 'aborted') 'Abort status did not persist.'
    $incomplete = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $null -Status 'aborted'
    Assert-TaskTest ($null -eq $incomplete.end_utc) 'Incomplete abort marker must retain a null end timestamp.'
    Assert-TaskThrows { New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $null -Status 'done' } 'Non-abort marker must have an end timestamp.'
    Assert-TaskThrows { New-TaskNavigationMarker -StepCode 'bogus' -StartUtc $start1 -EndUtc $end1 -Status 'done' } 'Unknown step code must be rejected.'
    Assert-TaskThrows { New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc '2026-10-17T01:00:00+08:00' -EndUtc $end1 -Status 'done' } 'Non-UTC timestamp must be rejected.'
    Assert-TaskThrows { New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $end1 -EndUtc $start1 -Status 'done' } 'Reversed timestamps must be rejected.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($skip) } 'Out-of-order step must be rejected.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($done,(New-TaskNavigationMarker -StepCode 'hero-overview' -StartUtc '2026-10-17T00:59:00Z' -EndUtc '2026-10-17T01:00:01Z' -Status 'done')) } 'Out-of-order time must be rejected.'
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($abort,$skip) } 'Steps after abort must be rejected.'
    $extra = [pscustomobject][ordered]@{ stepcode='hero-overview'; start_utc=$start2; end_utc=$end2; status='done'; user_text='should not be here' }
    Assert-TaskThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($done,$extra) } 'Unexpected timeline fields must be rejected.'

    $ifNodes = @($ast.FindAll({ param($node) $node -is [Management.Automation.Language.IfStatementAst] }, $true))
    $previewClauses = @($ifNodes | ForEach-Object { $_.Clauses } | Where-Object { $_.Item1.Extent.Text.Trim() -eq "`$Mode -eq 'Preview'" })
    $prepareClauses = @($ifNodes | ForEach-Object { $_.Clauses } | Where-Object { $_.Item1.Extent.Text.Trim() -eq '$PrepareOnly' })
    $hallNavigationClauses = @($ifNodes | ForEach-Object { $_.Clauses } | Where-Object { $_.Item1.Extent.Text.Trim() -eq "`$Purpose -eq 'hall-navigation'" })
    $roleNavigationClauses = @($ifNodes | ForEach-Object { $_.Clauses } | Where-Object { $_.Item1.Extent.Text.Trim() -eq "`$Purpose -eq 'role-detail-completion'" })
    $sharedNavigationClauses = @($ifNodes | ForEach-Object { $_.Clauses } | Where-Object { $_.Item1.Extent.Text.Trim() -eq "`$Purpose -in @('hall-navigation','role-detail-completion','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin','canteen-producers','canteen-producers-relogin')" })
    $taskRewardsClauses = @($ifNodes | ForEach-Object { $_.Clauses } | Where-Object { $_.Item1.Extent.Text.Trim() -eq "`$Purpose -eq 'task-rewards'" })
    Assert-TaskTest ($previewClauses.Count -eq 1 -and $prepareClauses.Count -eq 1 -and $hallNavigationClauses.Count -ge 1 -and $roleNavigationClauses.Count -ge 1 -and $sharedNavigationClauses.Count -ge 2 -and $taskRewardsClauses.Count -ge 3) 'Expected Preview, PrepareOnly, navigation, and task-rewards AST branches.'
    $previewBody = $previewClauses[0].Item2.Extent.Text
    $prepareBody = $prepareClauses[0].Item2.Extent.Text
    Assert-TaskTest ($previewBody.Contains('exit 0') -and $previewBody -notmatch 'Read-Host|Process\]::Start|New-Item|Set-Acl') 'Preview AST body must exit without interaction, client start, or ACL changes.'
    Assert-TaskTest ($prepareBody.Contains('exit 0') -and $prepareBody -notmatch 'Read-Host|Process\]::Start') 'PrepareOnly AST body must exit before interaction and client start.'
    $readHostNodes = @($ast.FindAll({ param($node) $node -is [Management.Automation.Language.CommandAst] -and $node.GetCommandName() -eq 'Read-Host' }, $true))
    $readHostInNavigation = $false
    foreach ($clause in $sharedNavigationClauses) {
        if ($clause.Item2.Extent.StartOffset -le $readHostNodes[0].Extent.StartOffset -and $clause.Item2.Extent.EndOffset -ge $readHostNodes[0].Extent.EndOffset) { $readHostInNavigation = $true }
    }
    $readHostInTaskRewards = $false
    foreach ($clause in $taskRewardsClauses) {
        if ($clause.Item2.Extent.StartOffset -le $readHostNodes[1].Extent.StartOffset -and $clause.Item2.Extent.EndOffset -ge $readHostNodes[1].Extent.EndOffset) { $readHostInTaskRewards = $true }
    }
    Assert-TaskTest ($readHostNodes.Count -eq 2 -and $readHostInNavigation -and $readHostInTaskRewards) 'Read-Host must exist only inside the navigation or task-rewards interaction bodies.'
    $planClause = @($sharedNavigationClauses | Where-Object { $_.Item2.Extent.Text.Contains('$taskNavigationPlanPath = Join-Path') })
    Assert-TaskTest ($planClause.Count -eq 1) 'Navigation plan creation must be guarded by a navigation-purpose branch.'
    $previewStart = $source.IndexOf("if (`$Mode -eq 'Preview')", [StringComparison]::Ordinal)
    $prepareStart = $source.IndexOf('if ($PrepareOnly)', [StringComparison]::Ordinal)
    $clientStart = $source.IndexOf('[Diagnostics.Process]::Start($taskStart)', [StringComparison]::Ordinal)
    $readHostAt = $source.IndexOf('Read-Host', [StringComparison]::Ordinal)
    $navBranch = $source.IndexOf("elseif (`$Purpose -in @('hall-navigation','role-detail-completion','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin','canteen-producers','canteen-producers-relogin'))", [StringComparison]::Ordinal)
    Assert-TaskTest ($previewStart -ge 0 -and $prepareStart -gt $previewStart -and $clientStart -gt $prepareStart -and $readHostAt -gt $clientStart -and $navBranch -gt $clientStart) 'Preview/PrepareOnly/client-start interaction gates are misplaced.'
    Assert-TaskTest (($source | Select-String -Pattern '\bRead-Host\b' -AllMatches).Matches.Count -eq 2) 'Read-Host must appear only in navigation and task-rewards interactions.'
    Assert-TaskTest ($source.Contains('nav_requested=($Purpose -eq ''hall-navigation'')') -and $source.Contains('role_detail_completion_requested=($Purpose -eq ''role-detail-completion'')') -and $source.Contains('station_business_sampling_requested=($Purpose -eq ''station-business'')') -and $source.Contains('station_equipment_sampling_requested=($Purpose -eq ''station-equipment'')') -and $source.Contains('progression_rewards_sampling_requested=($Purpose -eq ''progression-rewards'')') -and $source.Contains('exp_refund_edge_sampling_requested=($Purpose -eq ''exp-refund-edge'')') -and $source.Contains('battle_sampling_requested=$taskBattleSamplingRequested') -and $source.Contains('loadout_battle_sampling_requested=($Purpose -eq ''loadout-battle'')') -and $source.Contains('battle_challenges_sampling_requested=($Purpose -eq ''battle-challenges'')') -and $source.Contains('battle_exploration_sampling_requested=($Purpose -eq ''battle-exploration'')') -and $source.Contains('seizure_score_sampling_requested=($Purpose -eq ''seizure-score'')') -and $source.Contains('mainline_first_clear_sampling_requested=($Purpose -eq ''mainline-first-clear'')') -and $source.Contains('general_business_sampling_requested=($Purpose -eq ''general-business'')') -and $source.Contains('gap_completion_sampling_requested=($Purpose -eq ''gap-completion'')') -and $source.Contains('gap_completion_relogin_sampling_requested=($Purpose -eq ''gap-completion-relogin'')') -and $source.Contains('manual_password_login_allowed=$taskManualLoginAllowed') -and $source.Contains('hall_observation_requested=($Purpose -in @(''own-account-hall'',''hall-navigation'',''role-detail-completion'',''task-rewards'',''station-business'',''station-equipment'',''progression-rewards'',''exp-refund-edge'',''loadout-battle'',''battle-challenges'',''battle-exploration'',''seizure-score'',''mainline-first-clear'',''general-business'',''gap-completion'',''gap-completion-relogin'',''remaining-business'',''remaining-business-relogin''))') -and $source.Contains('if ($taskCanteenSamplingRequested) {') -and $source.Contains('canteen_producers_sampling_requested = ($Purpose -eq ''canteen-producers'')') -and $source.Contains('canteen_producers_relogin_sampling_requested = ($Purpose -eq ''canteen-producers-relogin'')') -and $source.Contains('interactive=$false')) 'Preview and capture records must distinguish purposes and remain non-interactive.'
    Assert-TaskTest ($source.Contains("`$taskObservedTuple = [ordered]@{ app=307; resource=321; version='5.3.1' }") -and $source.Contains('variant=$taskVariant') -and $source.Contains('observed_tuple=$taskObservedTuple') -and $source.Contains("observed_tuple_kind='pinned-index-declared-identity'") -and $source.Contains("scope='official-sampling-only'") -and $source.Contains('business_compatibility_admitted=$false') -and $source.Contains('source_inputs=$taskHashes') -and -not $source.Contains('observed_tuple=$taskHashes')) 'Preview and capture metadata must separate pinned declared identity from the hash map and compatibility admission.'
    Assert-TaskTest ($source.Contains('inputs_unchanged=$null') -and $source.Contains('post_sample_inputs=$null') -and $source.Contains('post_sample_check_utc=$null') -and $source.Contains('post_sample_check_scope=$null') -and $source.Contains('$taskRecord.inputs_unchanged = [bool]$taskInputsUnchanged') -and $source.Contains('$taskRecord.post_sample_inputs = $taskPostInputSnapshot.hashes') -and $source.Contains('$taskRecord.post_sample_check_scope = ''script-return''')) 'Capture record must persist the bounded script-return input drift check.'
    Assert-TaskTest ($source.Contains('packet_capture_automatic=$false') -and $source.Contains('automatic_termination=$false')) 'Sampler must remain manual-capture and non-terminating.'
    Assert-TaskTest ($source.Contains('$taskNavigationPlanPath = Join-Path $taskRun $taskNavigationPlanName') -and $planClause.Count -eq 1 -and $planClause[0].Item1.Extent.StartOffset -lt $clientStart) 'Navigation and general-business plans must be written before client start.'
    Assert-TaskTest ($source.Contains("if (`$PrepareOnly)") -and $source.IndexOf('exit 0', $prepareStart) -lt $clientStart) 'PrepareOnly must exit before client start.'
    Assert-TaskTest ((($topLevelPurposeValues -join ',') -ceq ($approvedTopLevelPurposes -join ','))) 'Purpose validation must admit the complete approved sampling set.'
    Assert-TaskTest (-not $source.Contains('station-business0')) 'Purpose validation must not alias the mistyped station-business0 value.'
    Assert-TaskTest ($source.Contains("'AetherGazer_Data\StreamingAssets\Windows\AssetHash_Info.bytes'='35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda'") -and $source.Contains("'AetherGazer_Data\StreamingAssets\Windows\assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes'='35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda'")) 'Both resource index files must be pinned in the full input tuple.'
    $snapshotFunctionAst = $ast.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Get-TaskClientInputSnapshot' }, $true)
    Assert-TaskTest ($null -ne $snapshotFunctionAst -and $snapshotFunctionAst.Extent.Text.Contains('Assert-TaskPlainPath') -and $snapshotFunctionAst.Extent.Text.Contains('536870912')) 'Runtime snapshot must retain reparse-path and bounded-read checks.'
    Assert-TaskTest ($source.Contains("'role-detail-completion.pcapng'")) 'Role-detail purpose must use its own capture filename.'
    Assert-TaskTest ($source.Contains("'task-rewards.pcapng'") -and $source.Contains('task_rewards_sampling_requested=($Purpose -eq ''task-rewards'')')) 'Task-rewards purpose must have its own capture name and record flag.'
    Assert-TaskTest ($source.Contains("'exp-refund-edge-plan.json'") -and $source.Contains("'exp-refund-edge-timeline.json'") -and $source.Contains("'exp-refund-edge.pcapng'") -and $source.Contains('exp_refund_edge_sampling_requested=($Purpose -eq ''exp-refund-edge'')')) 'EXP refund-edge purpose must use its own artifacts and record flag.'
    Assert-TaskTest ($source.Contains('$taskRewardsPlanPath = Join-Path $taskRun ''task-rewards-plan.json''') -and $source.IndexOf("if (`$Purpose -eq 'task-rewards')", [StringComparison]::Ordinal) -lt $clientStart) 'Task-rewards plan must be written before client start.'
    Assert-TaskTest ($source.Contains("'station-business-plan.json'") -and $source.Contains("'station-business-timeline.json'") -and $source.Contains("'station-business.pcapng'")) 'Station-business artifacts must use independent names.'
    Assert-TaskTest ($planClause.Count -eq 1 -and $planClause[0].Item1.Extent.Text.Trim() -ceq "`$Purpose -in @('hall-navigation','role-detail-completion','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin','canteen-producers','canteen-producers-relogin')" -and $source.IndexOf("if (`$Purpose -eq 'station-business')", [StringComparison]::Ordinal) -lt $clientStart) 'All navigation, battle, general-business, gap, remaining-business, and canteen purposes must use the guarded plan preparation path.'
    Assert-TaskTest ((($topLevelPurposeValues -join ',') -ceq ($approvedTopLevelPurposes -join ',')) -and -not $source.Contains('progression-rewards0') -and -not $source.Contains('exp-refund-edge0') -and -not $source.Contains('station-equipment0') -and -not $source.Contains('loadout-battle0') -and -not $source.Contains('battle-challenges0') -and -not $source.Contains('battle-exploration0') -and -not $source.Contains('seizure-score0') -and -not $source.Contains('mainline-first-clear0') -and -not $source.Contains('general-business0') -and -not $source.Contains('gap-completion0') -and -not $source.Contains('gap-completion-relogin0') -and -not $source.Contains('remaining-business0') -and -not $source.Contains('remaining-business-relogin0') -and -not $source.Contains('canteen-producers0') -and -not $source.Contains('canteen-producers-relogin0')) 'Purpose validation must admit only exact registered names and reject misspelled aliases.'
    Assert-TaskTest ($source.Contains("'progression-rewards-plan.json'") -and $source.Contains("'progression-rewards-timeline.json'") -and $source.Contains("'progression-rewards.pcapng'") -and $source.Contains("progression_rewards_timeline = 'progression-rewards-timeline.json'")) 'Progression-rewards outputs and capture metadata must use independent names.'
    Assert-TaskTest ($source.Contains("'station-equipment-plan.json'") -and $source.Contains("'station-equipment-timeline.json'") -and $source.Contains("'station-equipment.pcapng'") -and $source.Contains("station_equipment_timeline = 'station-equipment-timeline.json'") -and $source.Contains('station_equipment_plan_sha256')) 'Station-equipment outputs and metadata must use dedicated names and bind the plan.'
    Assert-TaskTest ($source.Contains('progression_rewards_plan_sha256') -and $source.Contains('Any upgrade or reward claim takes effect on your official account.')) 'Progression-rewards capture must disclose official-account changes and bind its plan.'
    Assert-TaskTest ($source.Contains("`$taskBattlePlanName = if (`$taskBattleSamplingRequested) { `$Purpose + '-plan.json' }") -and $source.Contains("`$taskBattleTimelineName = if (`$taskBattleSamplingRequested) { `$Purpose + '-timeline.json' }") -and $source.Contains("`$taskBattleCaptureName = if (`$taskBattleSamplingRequested) { `$Purpose + '.pcapng' }") -and $source.Contains('battle_plan_name=$taskBattlePlanName') -and $source.Contains('battle_timeline_name=$taskBattleTimelineName') -and $source.Contains('battle_capture_name=$taskBattleCaptureName')) 'Battle purposes must have dedicated generated plan, timeline, and capture names in preview and records.'
    Assert-TaskTest ($source.Contains('source_sha256=(Get-FileHash -LiteralPath $PSCommandPath -Algorithm SHA256).Hash.ToLowerInvariant()') -and $source.Contains('$taskRecord.battle_sampling_plan_sha256 = (Get-FileHash -LiteralPath $taskNavigationPlanPath -Algorithm SHA256).Hash.ToLowerInvariant()')) 'Battle capture metadata must bind the sampler source and selected plan hashes.'
} finally {
    Remove-Item -LiteralPath $root -Recurse -Force
}
Write-Output ('PASS: ' + $assertions + ' assertions')
