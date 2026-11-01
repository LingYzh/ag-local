$ErrorActionPreference = 'Stop'
$scriptPath = 'D:\ag-local\tools\lab\start-official-sdk-sample.ps1'
$source = [IO.File]::ReadAllText($scriptPath)
$sourceBytes = [IO.File]::ReadAllBytes($scriptPath)
foreach ($byte in $sourceBytes) { if ($byte -gt 127) { throw 'Sampler source must remain ASCII.' } }
$tokens = $null
$parseErrors = $null
$ast = [Management.Automation.Language.Parser]::ParseInput($source, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -ne 0) { throw ('Sampler parse errors: ' + (($parseErrors | ForEach-Object { $_.Message }) -join '; ')) }

foreach ($name in @('Get-TaskHallNavigationPlan','Get-TaskBattleSamplingPlan','Get-TaskSamplingPlan','ConvertTo-TaskNavigationResponseStatus','New-TaskNavigationMarker','ConvertTo-TaskNavigationTimelineJson')) {
    $functionAst = $ast.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name }, $true)
    if ($null -eq $functionAst) { throw ('Missing pure helper: ' + $name) }
    . ([scriptblock]::Create($functionAst.Extent.Text))
}

$assertions = 0
function Assert-MainlineTest([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
    $script:assertions++
}
function Assert-MainlineThrows([scriptblock]$Action, [string]$Message) {
    $thrown = $false
    try { & $Action } catch { $thrown = $true }
    Assert-MainlineTest $thrown $Message
}

$expectedCodes = @('login-hall','chapter-before','stage-1030003','stage-1030004','stage-1030005','stage-1030006','stage-1030007','chapter-rewards','final-stage-repeat','mainline-new','mainline-repeat','mainline-story','resource-currency-manual','resource-currency-sweep-one','resource-currency-sweep-batch','resource-material-manual','resource-material-sweep-one','resource-material-sweep-batch','equip-target-before','equip-manual','equip-sweep-one','equip-sweep-batch','equip-target-after','resource-progress-rewards','state-after','hall-idle-exit')
$plan = @(Get-TaskSamplingPlan -Purpose 'mainline-first-clear')
Assert-MainlineTest ($plan.Count -eq 26) 'Mainline plan must contain twenty-six steps.'
Assert-MainlineTest ((@($plan | ForEach-Object { $_.stepcode }) -join ',') -eq ($expectedCodes -join ',')) 'Mainline plan step order changed.'
Assert-MainlineTest ((@($plan | ForEach-Object { $_.PSObject.Properties.Name -join ',' } | Select-Object -Unique) -join '') -eq 'stepcode,instruction') 'Mainline plan has unexpected fields.'
Assert-MainlineTest ((@(Get-TaskBattleSamplingPlan -Purpose 'mainline-first-clear' | ForEach-Object { $_.stepcode }) -join ',') -eq ($expectedCodes -join ',')) 'Battle plan dispatcher must return the mainline plan.'
Assert-MainlineTest ($plan[1].instruction -match 'Source World.*not the older prologue.*current stage progress.*total stars.*6/15/21.*1039.*1148.*Do not claim') 'Chapter-before must identify the newer prologue and record stage progress, stars, chest eligibility, and role ownership.'
for ($index = 2; $index -le 6; $index++) {
    Assert-MainlineTest (($plan[$index].instruction -match 'once in normal single-player story mode, in order') -and ($plan[$index].instruction -match 'first clear or replay') -and ($plan[$index].instruction -match 'stamina is short.*normal in-game options at your discretion.*record what you used') -and ($plan[$index].instruction -match 'do not automate replenishment or ask for payment.*do not revive.*After settlement, return to the stage menu, then press Enter')) ('Core stage must record first/replay, allow discretionary stamina replenishment, and settle before advancing: ' + $plan[$index].stepcode)
}
Assert-MainlineTest (($plan[7].instruction -match '6/15/21-star chests.*Claim every eligible chest once') -and ($plan[7].instruction -match 'missing objective once.*do not repeatedly clear stages or grind for stars') -and ($plan[7].instruction -match 'After any clear, settle and return to the chapter menu, then press Enter')) 'Chapter rewards must allow one natural missing objective, claim each eligible chest once, and avoid grinding.'
Assert-MainlineTest (($plan[8].instruction -match 'Repeat stage 1030007 exactly once after its core clear') -and ($plan[8].instruction -match 'do not skip solely because of stamina cost') -and ($plan[8].instruction -match 'If the stage is unavailable.*enter s') -and ($plan[8].instruction -match 'After settlement, return to the stage menu, then press Enter') -and ($plan[8].instruction -notmatch 'optional|up to 10')) 'Final-stage repeat must happen once when available, without a stamina-cost cap.'
Assert-MainlineTest (($plan[9].instruction -match 'one naturally unlocked, uncleared normal single-player story combat stage.*stage ID.*exactly once') -and ($plan[9].instruction -match 'if none is available, enter s') -and ($plan[9].instruction -match 'After settlement, return to the stage menu, then press Enter')) 'Mainline-new must clear one naturally unlocked uncleared story stage or skip when none is available.'
Assert-MainlineTest (($plan[10].instruction -match 'Repeat the mainline-new stage exactly once') -and ($plan[10].instruction -match 'If mainline-new was skipped.*one known-cleared normal single-player story stage.*repeat it once') -and ($plan[10].instruction -match 'After settlement, return to the stage menu, then press Enter')) 'Mainline-repeat must repeat the new stage or use a known-cleared stage after a skip.'
Assert-MainlineTest (($plan[11].instruction -match 'one non-combat main-story node.*ID or title.*first view or a replay') -and ($plan[11].instruction -match 'do not combine it with a combat stage or another story node')) 'Mainline-story must capture one isolated non-combat node and record first view or replay.'
Assert-MainlineTest (($plan[12].instruction -match 'one unlocked gold resource stage.*starting gold.*Manually clear it once') -and ($plan[12].instruction -match 'same stage for both following sweep steps') -and ($plan[12].instruction -match 'After settlement, return to the stage menu, then press Enter')) 'Currency manual must select one stage and establish the stage and balance for later sweeps.'
Assert-MainlineTest (($plan[13].instruction -match 'normal Sweep once on the same gold stage') -and ($plan[13].instruction -match 'actual count.*gold change')) 'Currency single sweep must reuse the same stage and record its result.'
Assert-MainlineTest (($plan[14].instruction -match 'same gold stage.*batch Sweep for 3 runs or the smallest available UI batch greater than 1') -and ($plan[14].instruction -match 'actual count.*if no batch greater than 1 is available, enter s')) 'Currency batch sweep must use three runs or the smallest available batch above one.'
Assert-MainlineTest (($plan[15].instruction -match 'one unlocked Factor or resource-material stage with a variable material drop') -and ($plan[15].instruction -match 'target material.*starting amount.*Manually clear it once') -and ($plan[15].instruction -match 'same stage for both following sweep steps')) 'Material manual must select one variable-drop stage and establish the target material.'
Assert-MainlineTest (($plan[16].instruction -match 'normal Sweep once on the same resource-material stage') -and ($plan[16].instruction -match 'material drop.*amount change')) 'Material single sweep must reuse the selected stage and record its result.'
Assert-MainlineTest (($plan[17].instruction -match 'same resource-material stage.*batch Sweep for 3 runs or the smallest available UI batch greater than 1') -and ($plan[17].instruction -match 'actual count.*if no batch greater than 1 is available, enter s')) 'Material batch sweep must use three runs or the smallest available batch above one.'
Assert-MainlineTest (($plan[18].instruction -match 'direct Sigil dungeon through Battlefield Sweep \(Zhanchang Qingsao\)') -and ($plan[18].instruction -match 'selected target Sigil set.*next three steps')) 'Equipment sampling must use the direct Sigil dungeon and record its initial target.'
Assert-MainlineTest (($plan[19].instruction -match 'manually clear one run with the recorded target set') -and ($plan[19].instruction -match 'After settlement, return to the dungeon menu, then press Enter')) 'Equipment manual must use the initial target and settle before advancing.'
Assert-MainlineTest ($plan[20].instruction -match 'normal Sweep once in the same direct Sigil dungeon with the same target set') 'Equipment single sweep must reuse the same dungeon and target.'
Assert-MainlineTest (($plan[21].instruction -match 'same direct Sigil dungeon and target set.*batch Sweep for 3 runs or the smallest available UI batch greater than 1') -and ($plan[21].instruction -match 'actual count.*if no batch greater than 1 is available, enter s')) 'Equipment batch sweep must use three runs or the smallest available batch above one.'
Assert-MainlineTest (($plan[22].instruction -match 'change to one different target Sigil set once.*restore and verify the original set') -and ($plan[22].instruction -match 'Do not run another battle or Sweep')) 'Equipment target-after must change once, restore the original, and perform no battle.'
Assert-MainlineTest (($plan[23].instruction -match 'daily and weekly battle-task progress') -and ($plan[23].instruction -match 'only tasks newly claimable.*separately one at a time') -and ($plan[23].instruction -match 'Do not claim Battle Pass or event tasks')) 'Progress rewards must limit claims to newly available daily or weekly battle tasks.'
Assert-MainlineTest (($plan[24].instruction -match 'final ownership.*1039.*1148.*chapter progress and chest status') -and ($plan[24].instruction -match 'daily and weekly battle-task progress.*stamina.*gold.*target-material amount.*selected Sigil set') -and ($plan[24].instruction -match 'Take no extra actions')) 'State-after must check roles, chapter, tasks, resources, and equipment target.'
Assert-MainlineTest (($plan[25].instruction -match 'main hall.*30 seconds.*close the client normally.*stop Wireshark manually.*save the capture')) 'Exit step must request normal shutdown and manual capture save.'
Assert-MainlineThrows { Get-TaskSamplingPlan -Purpose 'mainline-first-clear0' } 'Unknown purpose must be rejected.'

Assert-MainlineTest ((ConvertTo-TaskNavigationResponseStatus 's') -eq 'skipped' -and (ConvertTo-TaskNavigationResponseStatus 'q') -eq 'aborted') 'Skip and abort responses must retain their existing meanings.'
$start1 = '2026-10-23T01:00:00.0000000Z'
$end1 = '2026-10-23T01:00:30.0000000Z'
$start2 = '2026-10-23T01:01:00.0000000Z'
$end2 = '2026-10-23T01:01:15.0000000Z'
$marker1 = New-TaskNavigationMarker -StepCode 'login-hall' -StartUtc $start1 -EndUtc $end1 -Status 'done' -Purpose 'mainline-first-clear'
$marker2 = New-TaskNavigationMarker -StepCode 'chapter-before' -StartUtc $start2 -EndUtc $end2 -Status 'done' -Purpose 'mainline-first-clear'
$marker3 = New-TaskNavigationMarker -StepCode 'stage-1030003' -StartUtc '2026-10-23T01:02:00.0000000Z' -EndUtc '2026-10-23T01:02:05.0000000Z' -Status 'skipped' -Purpose 'mainline-first-clear'
$timeline = ConvertTo-TaskNavigationTimelineJson -Markers @($marker1,$marker2,$marker3) -Purpose 'mainline-first-clear'
$timelineRows = ConvertFrom-Json -InputObject $timeline
Assert-MainlineTest ($timelineRows.Count -eq 3 -and $timelineRows[0].purpose -eq 'mainline-first-clear' -and $timelineRows[2].status -eq 'skipped') 'Mainline timeline must preserve purpose, order, and skipped stages.'
Assert-MainlineThrows { New-TaskNavigationMarker -StepCode 'unknown' -StartUtc $start1 -EndUtc $end1 -Status 'done' -Purpose 'mainline-first-clear' } 'Unknown mainline step must be rejected.'
Assert-MainlineThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($marker2) -Purpose 'mainline-first-clear' } 'Out-of-order mainline step must be rejected.'
Assert-MainlineThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($marker1,(New-TaskNavigationMarker -StepCode 'chapter-before' -StartUtc '2026-10-23T00:59:00.0000000Z' -EndUtc '2026-10-23T01:00:01.0000000Z' -Status 'done' -Purpose 'mainline-first-clear')) -Purpose 'mainline-first-clear' } 'Out-of-order mainline timestamp must be rejected.'
Assert-MainlineThrows { ConvertTo-TaskNavigationTimelineJson -Markers @($marker1,(New-TaskNavigationMarker -StepCode 'chapter-before' -StartUtc $start2 -EndUtc $end2 -Status 'done' -Purpose 'seizure-score')) -Purpose 'mainline-first-clear' } 'Other-purpose marker must be rejected.'

Assert-MainlineTest ($source.Contains("[ValidateSet('startup','password-captcha','own-account-hall','hall-navigation','role-detail-completion','task-rewards','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin')]")) 'Top-level purpose validation must admit the exact registered purposes.'
Assert-MainlineTest ($source.Contains("`$taskBattleSamplingPurposes = @('loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear')")) 'Mainline purpose must use the existing battle sampling artifact path.'
Assert-MainlineTest ($source.Contains("mainline_first_clear_sampling_requested=(`$Purpose -eq 'mainline-first-clear')")) 'Preview and capture metadata must mark mainline sampling.'
Assert-MainlineTest ($source.Contains("mainline_first_clear_plan_sha256 = (Get-FileHash -LiteralPath `$taskNavigationPlanPath -Algorithm SHA256).Hash.ToLowerInvariant()")) 'Capture record must bind the mainline plan hash.'
Assert-MainlineTest ($source.Contains("`$Purpose + '.pcapng'")) 'Mainline capture must use its dedicated purpose-derived PCAP name.'
Assert-MainlineTest ($source.Contains('packet_capture_automatic=$false') -and $source.Contains('automatic_termination=$false')) 'Capture must remain manual and non-terminating.'
Assert-MainlineTest ($source.Contains('This sample covers only the listed mainline, gold, material, Sigil, and daily/weekly battle-task actions; do not mass farm.')) 'Mainline console guidance must define the expanded capture scope and prohibit mass farming.'
Assert-MainlineTest ($source.Contains('You may replenish stamina through normal in-game options at your discretion and must record what you used. Replenishment is not automated and no payment is requested.')) 'Mainline console guidance must permit discretionary replenishment without automating or soliciting payment.'
$previewClause = @($ast.FindAll({ param($node) $node -is [Management.Automation.Language.IfStatementAst] }, $true) | ForEach-Object { $_.Clauses } | Where-Object { $_.Item1.Extent.Text.Trim() -eq "`$Mode -eq 'Preview'" })
$prepareClause = @($ast.FindAll({ param($node) $node -is [Management.Automation.Language.IfStatementAst] }, $true) | ForEach-Object { $_.Clauses } | Where-Object { $_.Item1.Extent.Text.Trim() -eq '$PrepareOnly' })
$clientStart = $source.IndexOf('[Diagnostics.Process]::Start($taskStart)', [StringComparison]::Ordinal)
Assert-MainlineTest ($previewClause.Count -eq 1 -and $previewClause[0].Item2.Extent.Text.Contains('exit 0') -and $previewClause[0].Item2.Extent.Text -notmatch 'Read-Host|Process\]::Start|New-Item|Set-Acl') 'Preview must remain read-only and non-interactive.'
Assert-MainlineTest ($prepareClause.Count -eq 1 -and $prepareClause[0].Item2.Extent.Text.Contains('exit 0') -and $prepareClause[0].Item2.Extent.Text -notmatch 'Read-Host|Process\]::Start' -and $clientStart -gt $source.IndexOf('if ($PrepareOnly)', [StringComparison]::Ordinal)) 'PrepareOnly must retain its existing pre-client exit.'

Write-Output ('PASS: ' + $assertions + ' assertions')
