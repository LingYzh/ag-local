$ErrorActionPreference = 'Stop'
$scriptPath = 'D:\ag-local\tools\lab\start-official-sdk-sample.ps1'
$source = [IO.File]::ReadAllText($scriptPath)
$sourceBytes = [IO.File]::ReadAllBytes($scriptPath)
foreach ($byte in $sourceBytes) { if ($byte -gt 127) { throw 'Sampler source must remain ASCII.' } }
$tokens = $null
$parseErrors = $null
$ast = [Management.Automation.Language.Parser]::ParseInput($source, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -ne 0) { throw ('Sampler parse errors: ' + (($parseErrors | ForEach-Object { $_.Message }) -join '; ')) }

$functionNames = @('Get-TaskHallNavigationPlan','ConvertTo-TaskNavigationResponseStatus','New-TaskNavigationMarker','ConvertTo-TaskNavigationTimelineJson')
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

$root = Join-Path ([IO.Path]::GetTempPath()) ('hall-navigation-test-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $root | Out-Null
try {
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
    Assert-TaskTest (([regex]::Matches($readTimelineJson, '"[a-z_]+"\s*:').Count -eq 8)) 'Timeline persisted unexpected fields.'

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
    $sharedNavigationClauses = @($ifNodes | ForEach-Object { $_.Clauses } | Where-Object { $_.Item1.Extent.Text.Trim() -eq "`$Purpose -in @('hall-navigation','role-detail-completion')" })
    Assert-TaskTest ($previewClauses.Count -eq 1 -and $prepareClauses.Count -eq 1 -and $hallNavigationClauses.Count -ge 1 -and $roleNavigationClauses.Count -ge 1 -and $sharedNavigationClauses.Count -ge 3) 'Expected Preview, PrepareOnly, both plan, and shared navigation AST branches.'
    $previewBody = $previewClauses[0].Item2.Extent.Text
    $prepareBody = $prepareClauses[0].Item2.Extent.Text
    Assert-TaskTest ($previewBody.Contains('exit 0') -and $previewBody -notmatch 'Read-Host|Process\]::Start|New-Item|Set-Acl') 'Preview AST body must exit without interaction, client start, or ACL changes.'
    Assert-TaskTest ($prepareBody.Contains('exit 0') -and $prepareBody -notmatch 'Read-Host|Process\]::Start') 'PrepareOnly AST body must exit before interaction and client start.'
    $readHostNodes = @($ast.FindAll({ param($node) $node -is [Management.Automation.Language.CommandAst] -and $node.GetCommandName() -eq 'Read-Host' }, $true))
    $readHostInNavigation = $false
    foreach ($clause in $sharedNavigationClauses) {
        if ($clause.Item2.Extent.StartOffset -le $readHostNodes[0].Extent.StartOffset -and $clause.Item2.Extent.EndOffset -ge $readHostNodes[0].Extent.EndOffset) { $readHostInNavigation = $true }
    }
    Assert-TaskTest ($readHostNodes.Count -eq 1 -and $readHostInNavigation) 'Read-Host must exist once and only inside a navigation-purpose interaction body.'
    $planClause = @($sharedNavigationClauses | Where-Object { $_.Item2.Extent.Text.Contains('$taskNavigationPlanPath = Join-Path') })
    Assert-TaskTest ($planClause.Count -eq 1) 'Navigation plan creation must be guarded by a navigation-purpose branch.'
    $previewStart = $source.IndexOf("if (`$Mode -eq 'Preview')", [StringComparison]::Ordinal)
    $prepareStart = $source.IndexOf('if ($PrepareOnly)', [StringComparison]::Ordinal)
    $clientStart = $source.IndexOf('[Diagnostics.Process]::Start($taskStart)', [StringComparison]::Ordinal)
    $readHostAt = $source.IndexOf('Read-Host', [StringComparison]::Ordinal)
    $navBranch = $source.IndexOf("elseif (`$Purpose -in @('hall-navigation','role-detail-completion'))", [StringComparison]::Ordinal)
    Assert-TaskTest ($previewStart -ge 0 -and $prepareStart -gt $previewStart -and $clientStart -gt $prepareStart -and $readHostAt -gt $clientStart -and $navBranch -gt $clientStart) 'Preview/PrepareOnly/client-start interaction gates are misplaced.'
    Assert-TaskTest (($source | Select-String -Pattern '\bRead-Host\b' -AllMatches).Matches.Count -eq 1) 'Read-Host must appear once, only in navigation interaction.'
    Assert-TaskTest ($source.Contains('nav_requested=($Purpose -eq ''hall-navigation'')') -and $source.Contains('role_detail_completion_requested=($Purpose -eq ''role-detail-completion'')') -and $source.Contains('interactive=$false')) 'Preview and capture records must distinguish both purposes and remain non-interactive.'
    Assert-TaskTest ($source.Contains('packet_capture_automatic=$false') -and $source.Contains('automatic_termination=$false')) 'Sampler must remain manual-capture and non-terminating.'
    Assert-TaskTest ($source.Contains('$taskNavigationPlanPath = Join-Path $taskRun ''navigation-plan.json''') -and $source.IndexOf("if (`$Purpose -eq 'hall-navigation')", [StringComparison]::Ordinal) -lt $clientStart) 'Navigation plan must be written before client start.'
    Assert-TaskTest ($source.Contains("if (`$PrepareOnly)") -and $source.IndexOf('exit 0', $prepareStart) -lt $clientStart) 'PrepareOnly must exit before client start.'
    Assert-TaskTest ($source.Contains("[ValidateSet('startup','password-captcha','own-account-hall','hall-navigation','role-detail-completion')]")) 'Purpose validation must admit the new manual-login sampling purpose.'
    Assert-TaskTest ($source.Contains("'role-detail-completion.pcapng'")) 'Role-detail purpose must use its own capture filename.'
} finally {
    Remove-Item -LiteralPath $root -Recurse -Force
}
Write-Output ('PASS: ' + $assertions + ' assertions')
