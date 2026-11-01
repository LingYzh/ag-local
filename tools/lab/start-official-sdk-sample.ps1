param(
    [ValidateSet('Preview','Capture')][string]$Mode = 'Preview',
    [ValidateSet('startup','password-captcha','own-account-hall','hall-navigation','role-detail-completion','task-rewards','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin','canteen-producers','canteen-producers-relogin')][string]$Purpose = 'startup',
    [string[]]$CaptureInterface,
    [ValidateRange(60,7200)][int]$CaptureDurationSeconds = 1800,
    [switch]$PrepareOnly
)

# ASCII source for Windows PowerShell 5.1. Capture is a user-operated official run.
$ErrorActionPreference = 'Stop'
$taskGapCompletionPurposes = @('gap-completion','gap-completion-relogin')
$taskGapCompletionRequested = $Purpose -in $taskGapCompletionPurposes
$taskRemainingBusinessRequested = $Purpose -in @('remaining-business','remaining-business-relogin')
$taskCanteenSamplingPurposes = @('canteen-producers','canteen-producers-relogin')
$taskCanteenSamplingRequested = $Purpose -in $taskCanteenSamplingPurposes
$taskAutomaticCaptureRequested = $taskGapCompletionRequested -or $taskRemainingBusinessRequested -or $taskCanteenSamplingRequested
$taskCaptureDuration = $CaptureDurationSeconds
if ($taskCanteenSamplingRequested -and -not $PSBoundParameters.ContainsKey('CaptureDurationSeconds')) { $taskCaptureDuration = 3600 }
$taskCaptureDurationForMetadata = if ($taskAutomaticCaptureRequested) { $taskCaptureDuration } else { $null }
if ($PSBoundParameters.ContainsKey('CaptureInterface') -and -not $taskAutomaticCaptureRequested) { throw 'CaptureInterface is available only for automatic sampling purposes.' }
if ($PSBoundParameters.ContainsKey('CaptureDurationSeconds') -and -not $taskAutomaticCaptureRequested) { throw 'CaptureDurationSeconds is available only for automatic sampling purposes.' }
if ($PSBoundParameters.ContainsKey('CaptureInterface')) { $taskCaptureInterfaces = @($CaptureInterface) } else { $taskCaptureInterfaces = @() }
if ($PSBoundParameters.ContainsKey('CaptureInterface') -and $taskCaptureInterfaces.Count -eq 0) { throw 'CaptureInterface requires one or more NPF device names.' }
if ($taskCaptureInterfaces.Count -gt 4) { throw 'At most four capture interfaces are supported.' }
if (@($taskCaptureInterfaces | Select-Object -Unique).Count -ne $taskCaptureInterfaces.Count) { throw 'Duplicate capture interfaces are not allowed.' }
if (($taskRemainingBusinessRequested -or $taskCanteenSamplingRequested) -and $Mode -eq 'Capture' -and -not $PrepareOnly -and $taskCaptureInterfaces.Count -eq 0) { throw 'This sampling purpose requires explicitly selected NPF interfaces for capture.' }
$taskRemainingPlanName = if ($taskRemainingBusinessRequested) { $Purpose + '-plan.json' } else { $null }
$taskRemainingTimelineName = if ($taskRemainingBusinessRequested) { $Purpose + '-timeline.json' } else { $null }
$taskRemainingCaptureName = if ($taskRemainingBusinessRequested) { $Purpose + '.pcapng' } else { $null }
$taskCanteenPlanName = if ($taskCanteenSamplingRequested) { $Purpose + '-plan.json' } else { $null }
$taskCanteenTimelineName = if ($taskCanteenSamplingRequested) { $Purpose + '-timeline.json' } else { $null }
$taskCanteenCaptureName = if ($taskCanteenSamplingRequested) { $Purpose + '.pcapng' } else { $null }
$taskGapCompletionPlanName = if ($Purpose -eq 'gap-completion') { 'gap-completion-plan.json' } elseif ($Purpose -eq 'gap-completion-relogin') { 'gap-completion-relogin-plan.json' } else { $null }
$taskGapCompletionTimelineName = if ($Purpose -eq 'gap-completion') { 'gap-completion-timeline.json' } elseif ($Purpose -eq 'gap-completion-relogin') { 'gap-completion-relogin-timeline.json' } else { $null }
$taskGapCompletionCaptureName = if ($Purpose -eq 'gap-completion') { 'gap-completion.pcapng' } elseif ($Purpose -eq 'gap-completion-relogin') { 'gap-completion-relogin.pcapng' } else { $null }
$taskAutomaticCaptureName = if ($taskRemainingBusinessRequested) { $taskRemainingCaptureName } elseif ($taskCanteenSamplingRequested) { $taskCanteenCaptureName } else { $taskGapCompletionCaptureName }
$taskBattleSamplingPurposes = @('loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear')
$taskGeneralBusinessPlanName = if ($Purpose -eq 'general-business') { 'general-business-plan.json' } else { $null }
$taskGeneralBusinessTimelineName = if ($Purpose -eq 'general-business') { 'general-business-timeline.json' } else { $null }
$taskGeneralBusinessCaptureName = if ($Purpose -eq 'general-business') { 'general-business.pcapng' } else { $null }
$taskManualLoginAllowed = $Purpose -in @('password-captcha','own-account-hall','hall-navigation','role-detail-completion','task-rewards','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin','canteen-producers','canteen-producers-relogin')
$taskBattleSamplingRequested = $Purpose -in $taskBattleSamplingPurposes
$taskBattlePlanName = if ($taskBattleSamplingRequested) { $Purpose + '-plan.json' } else { $null }
$taskBattleTimelineName = if ($taskBattleSamplingRequested) { $Purpose + '-timeline.json' } else { $null }
$taskBattleCaptureName = if ($taskBattleSamplingRequested) { $Purpose + '.pcapng' } else { $null }
$taskExecutable = 'D:\AetherGazerStarter\AetherGazer\AetherGazer.exe'
$taskIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
if ($taskIdentity.Name -ne ([Environment]::MachineName + '\AnnaC')) { throw 'Run from the normal AnnaC session only.' }
$taskProfile = [Environment]::GetFolderPath('UserProfile')
$taskLocal = [Environment]::GetFolderPath('LocalApplicationData')
if ($taskProfile -ne 'C:\Users\AnnaC' -or $taskLocal -ne 'C:\Users\AnnaC\AppData\Local') { throw 'Normal user profile mismatch.' }
foreach ($taskName in @('http_proxy','https_proxy','all_proxy','HTTP_PROXY','HTTPS_PROXY','ALL_PROXY')) {
    if (-not [string]::IsNullOrEmpty([Environment]::GetEnvironmentVariable($taskName, 'Process'))) { throw 'Proxy environment present; sampling refused.' }
}
function Assert-TaskPlainPath([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force
    while ($null -ne $item) {
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Reparse path refused.' }
        if ($item -is [IO.FileInfo]) { $item = $item.Directory } else { $item = $item.Parent }
    }
}
Assert-TaskPlainPath $taskExecutable
Assert-TaskPlainPath $taskLocal
$taskExisting = @(Get-CimInstance Win32_Process -Filter "Name='AetherGazer.exe'" | Where-Object { $_.ExecutablePath -eq $taskExecutable })
if ($taskExisting.Count -ne 0) { throw 'Original client is already running; close it normally before sampling.' }
function Resolve-TaskClientVariant([System.Collections.IDictionary]$ObservedHashes) {
    $requiredPaths = @(
        'AetherGazer.exe'
        'GameAssembly.dll'
        'UnityPlayer.dll'
        'AetherGazer_Data\il2cpp_data\Metadata\global-metadata.dat'
        'AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys'
        'AetherGazer_Data\StreamingAssets\Windows\AssetHash_Info.bytes'
        'AetherGazer_Data\StreamingAssets\Windows\assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes'
    )
    if ($null -eq $ObservedHashes -or $ObservedHashes.Count -ne $requiredPaths.Count) { throw 'Client input set is incomplete or has unexpected entries.' }
    foreach ($requiredPath in $requiredPaths) { if (-not $ObservedHashes.Contains($requiredPath)) { throw 'Client input set is incomplete.' } }
    foreach ($observedPath in $ObservedHashes.Keys) { if ($observedPath -cnotin $requiredPaths) { throw 'Client input set has unexpected entries.' } }
    $fixedHashes = @{
        'AetherGazer.exe'='99a8b1f556afbe881025ba8c771ad6b2680984130232639c137f428918673524'
        'UnityPlayer.dll'='5e539ba2b9ec9832b7a1ab4c25933a1471af698fef15b5aadf7cdffd906d0129'
        'AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys'='d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019'
        'AetherGazer_Data\StreamingAssets\Windows\AssetHash_Info.bytes'='35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda'
        'AetherGazer_Data\StreamingAssets\Windows\assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes'='35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda'
    }
    foreach ($fixedPath in $fixedHashes.Keys) { if ($ObservedHashes[$fixedPath] -cne $fixedHashes[$fixedPath]) { throw 'Fixed client input hash mismatch.' } }
    $nativeVariants = @(
        [pscustomobject]@{ variant='baseline-307-321'; assembly='03000ddd89ead039434ec71058d03434d9b69f79e654f91633ad4eaf7e6446e7'; metadata='66167ebe4a1d57df7f4ed1241c51bfe63c128eb8b5bac9a70c6d06c0d92c5c5d' }
        [pscustomobject]@{ variant='native-hotfix-20261020-307-321'; assembly='e5ddc9c8e7a2de662935ad4f7ed2541edf2bff326b443fd4d99bc4871c3c7fa1'; metadata='55f2c153bdd968d80265b76f6dfc4df55b4602579f0c8862d21545148bb51187' }
    )
    foreach ($nativeVariant in $nativeVariants) {
        if ($ObservedHashes['GameAssembly.dll'] -ceq $nativeVariant.assembly -and $ObservedHashes['AetherGazer_Data\il2cpp_data\Metadata\global-metadata.dat'] -ceq $nativeVariant.metadata) { return $nativeVariant.variant }
    }
    throw 'Unknown or mixed native client input combination.'
}
function Test-TaskInputsUnchanged([System.Collections.IDictionary]$Expected, [System.Collections.IDictionary]$Observed) {
    if ($null -eq $Expected -or $null -eq $Observed -or $Expected.Count -ne 7 -or $Observed.Count -ne $Expected.Count) { return $false }
    foreach ($path in $Expected.Keys) {
        if (-not $Observed.Contains($path) -or [string]$Observed[$path] -cne [string]$Expected[$path]) { return $false }
    }
    foreach ($path in $Observed.Keys) { if ($path -cnotin @($Expected.Keys)) { return $false } }
    return $true
}
function Get-TaskClientInputSnapshot([string]$ClientRoot, [string[]]$RelativePaths) {
    $hashes = [ordered]@{}
    $errors = [ordered]@{}
    foreach ($relativePath in $RelativePaths) {
        $hashes[$relativePath] = $null
        try {
            $fullPath = Join-Path $ClientRoot $relativePath
            Assert-TaskPlainPath $fullPath
            $file = Get-Item -LiteralPath $fullPath -Force
            if ($file.Length -gt 536870912) { throw 'Client input exceeds the 512 MiB read limit.' }
            $hashes[$relativePath] = (Get-FileHash -LiteralPath $fullPath -Algorithm SHA256).Hash.ToLowerInvariant()
        } catch { $errors[$relativePath] = $_.Exception.Message }
    }
    [pscustomobject]@{ hashes=$hashes; errors=$errors; complete=($errors.Count -eq 0) }
}
$taskClientRoot = Split-Path -Parent $taskExecutable
$taskInputPaths = @(
    'AetherGazer.exe'
    'GameAssembly.dll'
    'UnityPlayer.dll'
    'AetherGazer_Data\il2cpp_data\Metadata\global-metadata.dat'
    'AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys'
    'AetherGazer_Data\StreamingAssets\Windows\AssetHash_Info.bytes'
    'AetherGazer_Data\StreamingAssets\Windows\assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes'
)
$taskInputSnapshot = Get-TaskClientInputSnapshot -ClientRoot $taskClientRoot -RelativePaths $taskInputPaths
if (-not $taskInputSnapshot.complete) { throw 'Client input hash snapshot failed.' }
$taskHashes = $taskInputSnapshot.hashes
$taskVariant = Resolve-TaskClientVariant -ObservedHashes $taskHashes
$taskObservedTuple = [ordered]@{ app=307; resource=321; version='5.3.1' }
if ($taskHashes['AetherGazer.exe'] -cne '99a8b1f556afbe881025ba8c771ad6b2680984130232639c137f428918673524') { throw 'Original executable hash mismatch.' }
function Get-TaskHallNavigationPlan([ValidateSet('hall-navigation','role-detail-completion','station-business','station-equipment','progression-rewards','exp-refund-edge')][string]$Purpose = 'hall-navigation') {
    if ($Purpose -eq 'hall-navigation') {
        return @(
            [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to your intended account normally, enter the target server, and wait in the fully visible main hall for 30 seconds.' }
            [pscustomobject][ordered]@{ stepcode='hero-overview'; instruction='Open the owned character roster and view the details/model for two or three owned characters.' }
            [pscustomobject][ordered]@{ stepcode='hero-archive'; instruction='View affection and information, plus unlocked heart-link archives with a red dot. Do not claim explicit rewards.' }
            [pscustomobject][ordered]@{ stepcode='voice-story-lists'; instruction='View unlocked voice and story lists. You may play a voice sample; do not start a stage or story battle.' }
            [pscustomobject][ordered]@{ stepcode='appearance-settings'; instruction='Change one owned skin, background, and BGM once, then restore each original selection.' }
            [pscustomobject][ordered]@{ stepcode='hall-readonly'; instruction='View mail, task, and settings lists only. Do not claim, send, buy, enhance, or gift.' }
            [pscustomobject][ordered]@{ stepcode='hall-idle-exit'; instruction='Return to the main hall, wait idle for 60 seconds, then close the client normally.' }
        )
    }
    if ($Purpose -eq 'station-business') {
        return @(
            [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to your intended account normally, enter the target server, and wait in the fully visible main hall for 30 seconds.' }
            [pscustomobject][ordered]@{ stepcode='station-before'; instruction='Open Mimir Observatory and inspect the existing queue, cats and skills, and weekly progress. Do not claim anything yet.' }
            [pscustomobject][ordered]@{ stepcode='station-finish'; instruction='If a queue has naturally finished, claim its reward once; use one-click claim at most once. Otherwise enter s. Record whether you used one-click in your own notes.' }
            [pscustomobject][ordered]@{ stepcode='station-weekly'; instruction='Claim one weekly milestone reward only if it is naturally available. Otherwise enter s.' }
            [pscustomobject][ordered]@{ stepcode='station-unlock'; instruction='Only if willing and the unlock conditions and Observatory tokens are already sufficient, you may unlock at most one cat. This spends official-account Observatory tokens. Do not buy or farm; enter s if unavailable or unwanted.' }
            [pscustomobject][ordered]@{ stepcode='station-skill'; instruction='Only if willing and an upgrade is already available, you may upgrade one skill once. This spends official-account Observatory tokens. Do not buy or farm; enter s if unavailable or unwanted.' }
            [pscustomobject][ordered]@{ stepcode='station-dispatch'; instruction='If a queue is empty and a cat is idle, you may dispatch one to a naturally available region, choosing the shortest legal duration. Do not speed up, change time, or buy anything. You do not need to wait for its return; enter s if unavailable or unwanted.' }
            [pscustomobject][ordered]@{ stepcode='task-after'; instruction='Inspect daily and weekly task progress and tasks already completed naturally. You may claim one naturally completed task without farming progress; otherwise enter s.' }
            [pscustomobject][ordered]@{ stepcode='station-reopen'; instruction='Reopen the Observatory, inspect the updated state, return to the main hall, and close the game normally.' }
        )
    }
    if ($Purpose -eq 'station-equipment') {
        return @(
            [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to your intended account normally, enter the target server, and wait in the fully visible main hall for 30 seconds.' }
            [pscustomobject][ordered]@{ stepcode='tasks-before'; instruction='Inspect daily, weekly, and battle pass status only. Do not claim anything yet.' }
            [pscustomobject][ordered]@{ stepcode='station-before'; instruction='Open Mimir Observatory and inspect completed queues, cats and skills, weekly progress, and currencies. Do not claim anything yet.' }
            [pscustomobject][ordered]@{ stepcode='station-single-finish'; instruction='Manually claim exactly one naturally completed queue, if available. Do not use one-click claim here. Otherwise enter s.' }
            [pscustomobject][ordered]@{ stepcode='station-batch-finish'; instruction='If other queues are already completed, use one-click claim once. Otherwise enter s. Do not force-finish or wait for a queue.' }
            [pscustomobject][ordered]@{ stepcode='station-weekly'; instruction='Claim one naturally available weekly reward, if available. Otherwise enter s.' }
            [pscustomobject][ordered]@{ stepcode='station-unlock'; instruction='Optionally unlock one eligible cat using only ordinary Observatory tokens already owned. Enter s if all cats are owned, unavailable, or unwanted. Do not buy or farm.' }
            [pscustomobject][ordered]@{ stepcode='station-skill'; instruction='Optionally upgrade one naturally available cat skill using only tokens already owned. Enter s if maxed, unavailable, or unwanted. Do not buy or farm.' }
            [pscustomobject][ordered]@{ stepcode='station-dispatch'; instruction='Optionally dispatch one idle cat to an empty queue in the shortest legal area and duration. Do not use speedups, change time, buy anything, or wait for completion. Enter s if unavailable or unwanted.' }
            [pscustomobject][ordered]@{ stepcode='station-reopen'; instruction='Reopen the Observatory, inspect its updated state and currencies, then leave the page.' }
            [pscustomobject][ordered]@{ stepcode='servant-before'; instruction='Choose one owned hero and inspect its Key Companion and owned idle companions. Browse only.' }
            [pscustomobject][ordered]@{ stepcode='servant-equip-restore'; instruction='If an owned compatible companion is unequipped, equip exactly one and then restore the original companion. Enter s if none is available. Do not invoke, synthesize, refine, or sacrifice.' }
            [pscustomobject][ordered]@{ stepcode='servant-lock-restore'; instruction='Toggle the lock on one idle companion and restore its original lock state. Do not sacrifice or refine it.' }
            [pscustomobject][ordered]@{ stepcode='equip-before'; instruction='Inspect the chosen owned hero equipment slots and one existing non-maxed engraving, including its details and materials.' }
            [pscustomobject][ordered]@{ stepcode='equip-equip-restore'; instruction='If an owned compatible engraving is unequipped, equip exactly one and then restore the original slot. Do not use quick dress, unload all, feed, or decompose. Enter s if none is available.' }
            [pscustomobject][ordered]@{ stepcode='equip-lock-restore'; instruction='Toggle the lock on one engraving and restore its original lock state. Do not decompose it.' }
            [pscustomobject][ordered]@{ stepcode='equip-exp'; instruction='Optionally use exactly one lowest-tier ordinary engraving EXP item already owned on an existing non-maxed engraving. Do not auto-select, use equipment as fodder, or use rare materials. Enter s if unavailable or unwanted.' }
            [pscustomobject][ordered]@{ stepcode='equip-break'; instruction='Optionally perform one break only if naturally eligible and all costs can be paid with ordinary materials already owned. Do not farm or rebuild the target. Otherwise enter s.' }
            [pscustomobject][ordered]@{ stepcode='equip-one-key'; instruction='Optionally target exactly one additional level using only ordinary EXP materials already owned. Inspect the preview and skip if equipment fodder or rare materials cannot be excluded. Do not buy or farm.' }
            [pscustomobject][ordered]@{ stepcode='tasks-after'; instruction='Inspect updated daily, weekly, and battle pass status without claiming anything.' }
            [pscustomobject][ordered]@{ stepcode='task-single'; instruction='Optionally claim exactly one naturally completed task, preferably an ordinary daily task. Enter s if none is available. Do not take extra actions to create progress.' }
            [pscustomobject][ordered]@{ stepcode='task-batch'; instruction='If naturally claimable tasks remain on that page, use its one-click claim once. Enter s if none remain.' }
            [pscustomobject][ordered]@{ stepcode='state-reopen-exit'; instruction='Reopen the Observatory and changed hero and equipment pages, inspect the state, return to the main hall, wait 30 seconds, close the client normally, then press Enter.' }
        )
    }
    if ($Purpose -eq 'progression-rewards') {
        return @(
            [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to your intended account normally, enter the target server, and wait in the fully visible main hall for 30 seconds.' }
            [pscustomobject][ordered]@{ stepcode='task-before'; instruction='Inspect daily and weekly task progress only. Do not claim rewards yet.' }
            [pscustomobject][ordered]@{ stepcode='hero-exp'; instruction='For one owned character that is not already max level, if willing, use exactly one lowest-tier ordinary character EXP item already in inventory. Do not use auto-select, one-click, or rare/high-tier items. Enter s if maxed, unavailable, or unwanted.' }
            [pscustomobject][ordered]@{ stepcode='hero-skill'; instruction='For that character, raise one skill by one level only with ordinary materials already owned, if the skill is not maxed. Do not use one-click. Enter s if maxed, unavailable, or unwanted.' }
            [pscustomobject][ordered]@{ stepcode='hero-break'; instruction='Only if that character naturally meets the break threshold and ordinary materials are already sufficient, perform one break. Do not farm or build up to meet this condition, perform transcendence, raise stars with fragments, or draw. Otherwise enter s.' }
            [pscustomobject][ordered]@{ stepcode='weapon-exp'; instruction='For that character key that is not already max level, if willing, use exactly one lowest-tier ordinary weapon EXP item already owned. Do not use a Key Companion or other rare key item, perform mindscape transcendence, use auto-select, or sacrifice another key. Enter s if maxed, unavailable, or unwanted.' }
            [pscustomobject][ordered]@{ stepcode='weapon-break'; instruction='Only if the key is not maxed, naturally meets its break threshold, and ordinary materials are already sufficient, perform one break. Do not farm, transcend, or sacrifice a key. Otherwise enter s.' }
            [pscustomobject][ordered]@{ stepcode='passport-tasks'; instruction='Inspect the battle pass status first. You may claim one task already completed naturally for contract experience. Do not buy a contract, buy levels, or complete tasks for this sample; otherwise enter s.' }
            [pscustomobject][ordered]@{ stepcode='passport-free-reward'; instruction='Claim at most one already-unlocked free battle pass reward tier. Do not claim a premium tier, buy levels, or purchase anything; otherwise enter s.' }
            [pscustomobject][ordered]@{ stepcode='mail-attachments'; instruction='If one existing message has ordinary currency or materials claimable, claim attachments from that single message once. Do not delete or send mail, or claim special hero, skin, or equipment packages. Otherwise enter s.' }
            [pscustomobject][ordered]@{ stepcode='task-after'; instruction='Inspect daily and weekly task changes. You may claim one task already completed naturally; do not farm progress. Otherwise enter s.' }
            [pscustomobject][ordered]@{ stepcode='state-reopen-exit'; instruction='Reopen the character, key, battle pass, and mail pages to inspect their updated state; return to the main hall, wait idle for 30 seconds, and close the client normally. Do not log in again or restart the game.' }
        )
    }
    if ($Purpose -eq 'exp-refund-edge') {
        return @(
            [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to your intended account normally, enter the target server, and wait in the fully visible main hall for 30 seconds.' }
            [pscustomobject][ordered]@{ stepcode='hero-state-check'; instruction='Open Whiteze (modifier/hero ID 1012) and inspect its level, current EXP bar, breakthrough count, and current EXP cap. The candidate state is level 20, current EXP 0, breakthrough 1, and cap level 30; this state is expected from the prior upgrade ACK/client callback and has not been verified by a captured 14009. Continue only if the live state exactly matches all four values. If a value differs or is uncertain, enter s for the upgrade step, finish the remaining capture steps, and report the observed character, level, EXP bar, and cap with a screenshot; do not guess or spend materials.' }
            [pscustomobject][ordered]@{ stepcode='hero-exp-edge'; instruction='Only after the exact state check passes, manually select exactly 1 ordinary character EXP item 40104, then 1 item 40103, then 4 items 40102 already in inventory (19,000 EXP total), and perform one upgrade. This is expected to exceed the level-30 cap by 500 EXP. Do not auto-select, choose other quantities/items, or perform any other cultivation, break, battle, purchase, or farming. If any item is unavailable or the exact pre-state did not match, enter s.' }
            [pscustomobject][ordered]@{ stepcode='hero-reopen'; instruction='Reopen Whiteze once and inspect the resulting level, EXP bar, cap, and any returned/refunded materials. Do not claim or spend anything else.' }
            [pscustomobject][ordered]@{ stepcode='exit'; instruction='Return to the main hall and close the client normally. The refund result is unknown until this observation; do not retry the upgrade.' }
        )
    }
    @(
        [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to your intended account normally, enter the target server, and wait in the fully visible main hall for 30 seconds.' }
        [pscustomobject][ordered]@{ stepcode='role-information'; instruction='View information and the model for two or three owned characters.' }
        [pscustomobject][ordered]@{ stepcode='heart-rate'; instruction='Use the heart-rate entry once if available. Enter s if the page has no heart-rate entry.' }
        [pscustomobject][ordered]@{ stepcode='ordinary-gift'; instruction='If willing, send one already-owned low-value ordinary affection gift. This consumes an item; do not buy one. Enter s if unavailable or unwilling.' }
        [pscustomobject][ordered]@{ stepcode='ordinary-story'; instruction='Play one unlocked affection story through its end, with no battle. It may grant a one-time reward; do not replay it to create another sample.' }
        [pscustomobject][ordered]@{ stepcode='super-heart-story'; instruction='Play one unlocked super-heart story through its end only if it has no battle. It may grant a one-time reward. Enter s if unavailable or it includes a battle.' }
        [pscustomobject][ordered]@{ stepcode='trust-gift-upgrade'; instruction='If willing, give one already-owned trust gift; if an upgrade is naturally available, do at most one. Do not buy or accumulate items. Enter s if unavailable or the upgrade is not naturally available.' }
        [pscustomobject][ordered]@{ stepcode='voice-relations'; instruction='Play voice samples and view the relationship network. Browse only; do not unlock, claim, or gift.' }
        [pscustomobject][ordered]@{ stepcode='hall-idle-exit'; instruction='Return to the main hall, wait idle for 60 seconds, then close the client normally.' }
    )
}
function Get-TaskBattleSamplingPlan([ValidateSet('loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear')][string]$Purpose) {
    if ($Purpose -eq 'loadout-battle') {
        return @(
            [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to your intended account normally, enter the target server, and wait in the fully visible main hall for 30 seconds.' }
            [pscustomobject][ordered]@{ stepcode='tasks-before'; instruction='Inspect daily, weekly, and battle pass task progress only. Record what is already complete. Do not claim rewards or create progress yet.' }
            [pscustomobject][ordered]@{ stepcode='astrolabe-restore'; instruction='Inspect the current Divine Emblem (Astrolabe) choices and record each original value. If willing, switch only to an already-owned and unlocked choice, then restore the original values. Do not unlock any Divine Emblem or spend currency. Enter s if no safe reversible choice is available.' }
            [pscustomobject][ordered]@{ stepcode='mimir-chip-restore'; instruction='Open the Management Cat chip page, not the Mimir Observatory dispatch page. Record the equipped secondary chips. If willing, equip or remove only an already-unlocked secondary chip, then restore the original slots. Do not unlock, upgrade, or spend currency. Enter s if unavailable or unwanted.' }
            [pscustomobject][ordered]@{ stepcode='mimir-plan-cycle'; instruction='Record the active Management Cat plan and its settings. Use an empty slot only to create a temporary plan, save it, rename it AGSample, and apply it. Restore the original plan and settings, then delete only the temporary plan you created. Never overwrite, rename, or delete an old plan. Enter s if no empty slot exists or safe restoration is uncertain.' }
            [pscustomobject][ordered]@{ stepcode='equip-plan-cycle'; instruction='Record the active engraving plan and settings. Use an empty slot only to create a temporary plan, save it, rename it AGSample, and apply it. Restore the original plan and settings, then delete only the temporary plan you created. Never overwrite or delete an old plan. Do not enhance or decompose engravings. Enter s if no empty slot exists or safe restoration is uncertain.' }
            [pscustomobject][ordered]@{ stepcode='team-restore'; instruction='Record the current formation, leader, and Management Cat. If willing, switch to already-owned and unlocked characters and a Management Cat, then restore the recorded formation, leader, and cat. Do not enter a battle during this step. Enter s if no safe reversible choice is available.' }
            [pscustomobject][ordered]@{ stepcode='story-normal'; instruction='Enter one previously cleared, replayable normal story stage whose resources are already downloaded. Complete exactly one battle at multiplier x1. Do not sweep, repeat, buy, or download a large resource package. Enter s if unavailable, unclear, or stamina is insufficient.' }
            [pscustomobject][ordered]@{ stepcode='story-hard'; instruction='Enter one previously cleared, replayable hard story stage whose resources are already downloaded. Complete exactly one battle at multiplier x1. Do not sweep, repeat, buy, or download a large resource package. Enter s if hard mode is unavailable, unclear, or stamina is insufficient.' }
            [pscustomobject][ordered]@{ stepcode='resource-battle'; instruction='Enter one previously cleared resource stage with resources already downloaded. Complete exactly one battle at multiplier x1. Do not sweep, repeat, buy, or download a large resource package. Enter s if unavailable or stamina is insufficient.' }
            [pscustomobject][ordered]@{ stepcode='equip-battle'; instruction='Enter one previously cleared equipment stage with resources already downloaded. Complete exactly one battle at multiplier x1. Do not sweep, repeat, buy, or download a large resource package. Enter s if unavailable or stamina is insufficient.' }
            [pscustomobject][ordered]@{ stepcode='enchant-battle'; instruction='Enter one previously cleared enchantment stage with resources already downloaded. Complete exactly one battle at multiplier x1. Do not sweep, repeat, buy, or download a large resource package. Enter s if unavailable or stamina is insufficient.' }
            [pscustomobject][ordered]@{ stepcode='hero-trial'; instruction='If a free character trial entry is currently available, complete one trial battle once. Do not draw a character, buy a ticket, or spend rare items. Enter s if the free entry is unavailable or unclear.' }
            [pscustomobject][ordered]@{ stepcode='damage-test'; instruction='If the damage test has a currently available free entry, enter once and return normally to its results screen. Do not spend rare items, buy an entry, or repeat the test. Enter s if unavailable or unclear.' }
            [pscustomobject][ordered]@{ stepcode='battle-exit'; instruction='If willing, enter one free or low-cost replayable single-player battle and use its normal in-game exit menu once. This may consume stamina. Do not deliberately lose, disconnect, or force-close the process. Enter s if it is not safe, free or low-cost, or replayable.' }
            [pscustomobject][ordered]@{ stepcode='tasks-after'; instruction='Inspect daily, weekly, and battle pass task changes. You may claim at most one task already completed naturally, prioritizing a completed daily or weekly task. Do not farm or take extra actions to create progress. Enter s if none is naturally claimable.' }
            [pscustomobject][ordered]@{ stepcode='state-restore-exit'; instruction='Restore every changed formation, leader, Management Cat, Divine Emblem, chip, and plan to its recorded original value. Return to the main hall, wait 30 seconds, and close the client normally.' }
        )
    }
    if ($Purpose -eq 'battle-challenges') {
        return @(
            [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to your intended account normally, enter the target server, and wait in the fully visible main hall for 30 seconds.' }
            [pscustomobject][ordered]@{ stepcode='challenge-before'; instruction='Inspect and record daily, weekly, and battle pass task progress, current challenge progress, available attempts, stamina, and unlocked modes. Do not reset, purchase attempts, or claim rewards yet. For a challenge already in progress, continue its current state only. Skip any mode that requires multiplayer, guild cooperation, a purchase, rare item, or a large download.' }
            [pscustomobject][ordered]@{ stepcode='boss-challenge'; instruction='If the Dream challenge is available, complete one battle at its lowest available difficulty. Continue an existing run without resetting it. Do not spend rare items or buy attempts. Enter s if unavailable, unclear, or attempts or stamina are insufficient.' }
            [pscustomobject][ordered]@{ stepcode='boss-advanced'; instruction='Enter Advanced or Distorted Dream only if it has an independent entry that does not switch, clear, or reset this week''s progress. Complete one battle at the lowest available difficulty using one normally available attempt. Do not purchase attempts or access, reset or clear weekly progress, or switch weekly progress. Enter s if unavailable, unclear, no normal attempt is available, or a purchase, reset, or progress switch would be required.' }
            [pscustomobject][ordered]@{ stepcode='black-zone'; instruction='If Black Zone is available, complete one battle at its lowest available difficulty. Continue an existing run without resetting it. Do not spend rare items or buy attempts. Enter s if unavailable, unclear, or attempts or stamina are insufficient.' }
            [pscustomobject][ordered]@{ stepcode='equip-seizure'; instruction='Enter Equipment Seizure (Media Extraction) only when the interface clearly identifies this mode. Complete one battle at its lowest available difficulty and continue any existing run without resetting it. Do not spend rare items or buy attempts. Enter s if the mode name is unclear, unavailable, or attempts or stamina are insufficient.' }
            [pscustomobject][ordered]@{ stepcode='battle-abyss'; instruction='If Disorder Deep Pit is available, continue its current run and complete one battle at its lowest available difficulty. Do not reset progress, spend rare items, or buy attempts. Enter s if unavailable, unclear, or attempts or stamina are insufficient.' }
            [pscustomobject][ordered]@{ stepcode='core-verification'; instruction='If Iteration Verification (Core Verification) is available, complete one battle at its lowest available difficulty. Continue an existing run without resetting it. Do not spend rare items or buy attempts. Enter s if unavailable, unclear, or attempts or stamina are insufficient.' }
            [pscustomobject][ordered]@{ stepcode='core-challenge'; instruction='If the Iteration Verification challenge variant is currently available, complete one battle at its lowest available difficulty and continue any existing progress. Do not reset progress, spend rare items, or buy attempts. Enter s if unavailable, unclear, or attempts or stamina are insufficient.' }
            [pscustomobject][ordered]@{ stepcode='recurrence'; instruction='If Recurrence is available, continue the current progress and complete only one node or stage. Do not reset the challenge or attempt a full cycle. Do not spend rare items or buy attempts. Enter s if unavailable, unclear, or attempts or stamina are insufficient.' }
            [pscustomobject][ordered]@{ stepcode='solo-event'; instruction='If a currently available single-player event is recognizable and has an entry without purchasing a ticket, complete one battle at its lowest available difficulty. Do not buy a ticket, spend a rare item, or reset an existing run. Enter s if unavailable, unclear, or attempts or stamina are insufficient.' }
            [pscustomobject][ordered]@{ stepcode='challenge-rewards'; instruction='You may claim at most one challenge reward that became naturally available in this round. Do not reset progress, buy attempts, or take extra actions to earn a reward. Enter s if none is naturally claimable.' }
            [pscustomobject][ordered]@{ stepcode='tasks-after'; instruction='Inspect daily, weekly, and battle pass task changes. You may claim at most one task already completed naturally, prioritizing a completed daily or weekly task. Do not farm or take extra actions to create progress. Enter s if none is naturally claimable.' }
            [pscustomobject][ordered]@{ stepcode='hall-idle-exit'; instruction='Restore any temporary formation or settings changed for this group. Return to the main hall, wait idle for 30 seconds, then close the client normally.' }
        )
    }
    if ($Purpose -eq 'seizure-score') {
        return @(
            [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Use the intended existing account, enter the target server, reach the fully visible main hall, and wait 30 seconds.' }
            [pscustomobject][ordered]@{ stepcode='seizure-before'; instruction='Open Equipment Seizure (Media Extraction). Record the stage, affixes, multiplier, daily high score, and weekly total; keep the same team for later runs when possible. Do not claim rewards.' }
            [pscustomobject][ordered]@{ stepcode='seizure-complete-a'; instruction='Using the recorded stage, affixes, multiplier, and team when possible, complete one normal run through settlement. If the HUD shows cumulative points, note the cumulative score at the end of several waves; record the final score, ending condition, visible waves or kills, and elapsed time, then take a results screenshot. No need to screenshot every wave. Do not buy stamina or revives, use rare items, or revive.' }
            [pscustomobject][ordered]@{ stepcode='seizure-complete-b'; instruction='If willing and safe, repeat one normal settlement with the same settings. If the HUD shows cumulative points, note the cumulative score at the end of several waves; record the same final score, ending condition, visible waves or kills, and elapsed time, then take a results screenshot. No need to screenshot every wave. Otherwise enter s. Do not buy stamina or revives, use rare items, or revive.' }
            [pscustomobject][ordered]@{ stepcode='seizure-partial-exit'; instruction='If willing and safe, only once use the same settings, complete a few full waves, then exit through the normal in-game menu. Record visible waves, kills, score, and time before exit and the score after exit. Enter s if unavailable or unsafe; do not deliberately use revives.' }
            [pscustomobject][ordered]@{ stepcode='seizure-after'; instruction='Inspect and compare the daily high score and weekly total with the before values. Do not claim rewards.' }
            [pscustomobject][ordered]@{ stepcode='hall-idle-exit'; instruction='Return to the main hall normally, wait 30 seconds, then close the client normally.' }
        )
    }
    if ($Purpose -eq 'mainline-first-clear') {
        return @(
            [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to your intended account normally, enter the target server, and wait in the fully visible main hall for 30 seconds.' }
            [pscustomobject][ordered]@{ stepcode='chapter-before'; instruction='Open the newer prologue Source World (Yuan Shijie), not the older prologue. Record current stage progress, total stars, 6/15/21-star chest eligibility, and whether Tide Sound (Chao Yin, HeroCfg 1039) and Pursuit Flame (Zhui Yan, HeroCfg 1148) are owned. Do not claim a chest yet.' }
            [pscustomobject][ordered]@{ stepcode='stage-1030003'; instruction='Clear stage 1030003 once in normal single-player story mode, in order. Record first clear or replay and the result. If locked, enter s. If stamina is short, replenish only through normal in-game options at your discretion and record what you used; do not automate replenishment or ask for payment. Do not revive. After settlement, return to the stage menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='stage-1030004'; instruction='Clear stage 1030004 once in normal single-player story mode, in order. Record first clear or replay and the result. If locked, enter s. If stamina is short, replenish only through normal in-game options at your discretion and record what you used; do not automate replenishment or ask for payment. Do not revive. After settlement, return to the stage menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='stage-1030005'; instruction='Clear stage 1030005 once in normal single-player story mode, in order. Record first clear or replay and the result. If locked, enter s. If stamina is short, replenish only through normal in-game options at your discretion and record what you used; do not automate replenishment or ask for payment. Do not revive. After settlement, return to the stage menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='stage-1030006'; instruction='Clear stage 1030006 once in normal single-player story mode, in order. Record first clear or replay and the result. If locked, enter s. If stamina is short, replenish only through normal in-game options at your discretion and record what you used; do not automate replenishment or ask for payment. Do not revive. After settlement, return to the stage menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='stage-1030007'; instruction='Clear stage 1030007 once in normal single-player story mode, in order. Record first clear or replay and the result. If locked, enter s. If stamina is short, replenish only through normal in-game options at your discretion and record what you used; do not automate replenishment or ask for payment. Do not revive. After settlement, return to the stage menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='chapter-rewards'; instruction='Recheck the newer prologue 6/15/21-star chests and record eligibility. Claim every eligible chest once. If a chest is just short of its star goal, you may complete the missing objective once; do not repeatedly clear stages or grind for stars. Record each claim and result. After any clear, settle and return to the chapter menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='final-stage-repeat'; instruction='Repeat stage 1030007 exactly once after its core clear; do not skip solely because of stamina cost. If stamina is short, normal in-game replenishment is your choice; record what you use. If the stage is unavailable or would require a revive, enter s. Record whether either role is reissued or converted for duplicate ownership. After settlement, return to the stage menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='mainline-new'; instruction='Choose one naturally unlocked, uncleared normal single-player story combat stage and record its stage ID. Clear it exactly once; if none is available, enter s. If stamina is short, normal in-game replenishment is your choice; record what you use. Do not revive. After settlement, return to the stage menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='mainline-repeat'; instruction='Repeat the mainline-new stage exactly once. If mainline-new was skipped, choose one known-cleared normal single-player story stage, record its ID, and repeat it once. If no eligible stage is available or a revive would be required, enter s. Record the result and any stamina replenishment. After settlement, return to the stage menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='mainline-story'; instruction='Open one non-combat main-story node and record its ID or title and whether this is the first view or a replay. View only that one node; do not combine it with a combat stage or another story node. Return to the chapter menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='resource-currency-manual'; instruction='Choose one unlocked gold resource stage and record its ID and starting gold. Manually clear it once at multiplier x1 and record the result and gold change. Record any active double-reward bonus and keep the same difficulty for all three steps. Use this same stage for both following sweep steps. If stamina is short, normal in-game replenishment is your choice; record what you use. After settlement, return to the stage menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='resource-currency-sweep-one'; instruction='Use normal Sweep once on the same gold stage selected above. Record the actual count, result, and gold change. After the result, return to the stage menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='resource-currency-sweep-batch'; instruction='On the same gold stage, use a batch Sweep for 3 runs or the smallest available UI batch greater than 1. Record the actual count, result, and gold change; if no batch greater than 1 is available, enter s. After the result, return to the stage menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='resource-material-manual'; instruction='Choose one unlocked Factor or resource-material stage with a variable material drop. Record its ID, the target material, and starting amount. Manually clear it once at multiplier x1, record any active double-reward bonus and keep the same difficulty, record the drop, and use this same stage for both following sweep steps. If stamina is short, normal in-game replenishment is your choice; record what you use. After settlement, return to the stage menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='resource-material-sweep-one'; instruction='Use normal Sweep once on the same resource-material stage selected above. Record the actual count, material drop, and amount change. After the result, return to the stage menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='resource-material-sweep-batch'; instruction='On the same resource-material stage, use a batch Sweep for 3 runs or the smallest available UI batch greater than 1. Record the actual count, material drop, and amount change; if no batch greater than 1 is available, enter s. After the result, return to the stage menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='equip-target-before'; instruction='Open the direct Sigil dungeon through Battlefield Sweep (Zhanchang Qingsao). Record the selected target Sigil set and keep it selected for the next three steps. Do not buy attempts.' }
            [pscustomobject][ordered]@{ stepcode='equip-manual'; instruction='In the direct Sigil dungeon, manually clear one run with the recorded target set at multiplier x1. Keep the same difficulty for the following sweeps and record any active double-reward bonus. Record the stage, result, and rewards. If stamina is short, normal in-game replenishment is your choice; record what you use. Do not revive. After settlement, return to the dungeon menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='equip-sweep-one'; instruction='Use normal Sweep once in the same direct Sigil dungeon with the same target set. Record the actual count, result, and rewards. After the result, return to the dungeon menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='equip-sweep-batch'; instruction='In the same direct Sigil dungeon and target set, use a batch Sweep for 3 runs or the smallest available UI batch greater than 1. Record the actual count, result, and rewards; if no batch greater than 1 is available, enter s. After the result, return to the dungeon menu, then press Enter.' }
            [pscustomobject][ordered]@{ stepcode='equip-target-after'; instruction='Record the selected target set after the runs. Change to one different target Sigil set once, record it, then restore and verify the original set. Do not run another battle or Sweep.' }
            [pscustomobject][ordered]@{ stepcode='resource-progress-rewards'; instruction='Inspect and record daily and weekly battle-task progress. Claim only tasks newly claimable from this sample, separately one at a time; record each task and result before the next claim. Do not claim Battle Pass or event tasks. Do not make unrelated purchases, draws, rare-material spends, or revives.' }
            [pscustomobject][ordered]@{ stepcode='state-after'; instruction='Record final ownership of Tide Sound (HeroCfg 1039) and Pursuit Flame (HeroCfg 1148), chapter progress and chest status, daily and weekly battle-task progress, stamina, gold, target-material amount, and selected Sigil set. Include any stamina replenishment already used. Take no extra actions.' }
            [pscustomobject][ordered]@{ stepcode='hall-idle-exit'; instruction='Return to the main hall, wait idle for 30 seconds, close the client normally, stop Wireshark manually, and save the capture in this run directory.' }
        )
    }
    @(
        [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to your intended account normally, enter the target server, and wait in the fully visible main hall for 30 seconds.' }
        [pscustomobject][ordered]@{ stepcode='exploration-before'; instruction='Inspect and record daily, weekly, and battle pass task progress, current exploration progress, active runs, unlocked modes, available attempts, and stamina. Do not reset, abandon, purchase, or claim rewards yet. Continue any existing run without resetting it; if no run is active, you may start a currently available unlocked mode. Skip modes that require multiplayer, guild cooperation, a purchase, rare items, or a large download.' }
        [pscustomobject][ordered]@{ stepcode='polyhedron-run'; instruction='If Polyhedron is currently available, continue an active run or start a new run if none is active. Complete one combat node and one naturally presented event or choice, then use the normal save and leave option. If that node naturally ends the run, allow normal settlement; do not force a full run or grind to reach its end. Do not abandon an existing run. Enter s if unavailable, unclear, or attempts or stamina are insufficient.' }
        [pscustomobject][ordered]@{ stepcode='causality-map'; instruction='If Causality Map is unlocked and available, continue an active map without resetting it, or start a new map if none is active. Move or interact as available and complete one combat node, then use the normal save and leave option. Do not spend rare items. Enter s if unavailable, unclear, or attempts or stamina are insufficient.' }
        [pscustomobject][ordered]@{ stepcode='new-warchess'; instruction='Enter only the currently open, independent chessboard map event if you recognize it from the Chinese guide and it is not the same map already observed for Causality Map. Continue an active run without resetting it, or start the available mode if no run is active; complete one node, then save and leave normally. Enter s if unclear, unavailable, or it is the same map as Causality Map. Do not search for an old event, guess another mode, reset progress, or spend rare items.' }
        [pscustomobject][ordered]@{ stepcode='rogue-team'; instruction='Rogue Team is an internal English name; see the Chinese guide for the visible mode name. If you recognize the currently available unlocked mode, continue an active run without resetting it, or start it if no run is active; complete one node, then save and leave normally. Do not guess another mode, reset progress, or spend rare items. Enter s if the visible mode is unclear, unavailable, or locked.' }
        [pscustomobject][ordered]@{ stepcode='exploration-after'; instruction='Inspect exploration progress and saved run state. Do not reset or abandon a run, claim a reward that was not naturally earned, or spend items.' }
        [pscustomobject][ordered]@{ stepcode='tasks-after'; instruction='Inspect daily, weekly, and battle pass task changes. You may claim at most one task already completed naturally, prioritizing a completed daily or weekly task. Do not farm or take extra actions to create progress. Enter s if none is naturally claimable.' }
        [pscustomobject][ordered]@{ stepcode='hall-idle-exit'; instruction='Restore any temporary formation or settings changed for this group. Return to the main hall, wait idle for 30 seconds, then close the client normally.' }
    )
}
function Get-TaskGeneralBusinessSamplingPlan {
    @(
        [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to your intended account normally, enter the target server, and wait in the fully visible main hall for 30 seconds.' }
        [pscustomobject][ordered]@{ stepcode='shop-a-before'; instruction='Browse one general shop family that is different from the already covered Observatory shop. Choose shop family A and record its name, one low-cost ordinary-currency item, balance, inventory, and purchase limit. Do not buy yet; enter s if no suitable item exists.' }
        [pscustomobject][ordered]@{ stepcode='shop-a-buy'; instruction='If shop A has a low-cost ordinary item payable only with ordinary currency already owned, buy one item exactly once. Record the item, price, result, balance, inventory, and purchase-limit change. Do not buy rare materials, paid currency, DLC, or bundles; otherwise enter s.' }
        [pscustomobject][ordered]@{ stepcode='shop-a-after'; instruction='Reopen shop A and record the updated balance, inventory, and purchase limit. Take no additional action.' }
        [pscustomobject][ordered]@{ stepcode='shop-b-before'; instruction='Browse a second general shop family different from shop A and the Observatory shop. Record its name, one low-cost ordinary-currency item, balance, inventory, and purchase limit. Do not buy yet; enter s if no suitable item exists.' }
        [pscustomobject][ordered]@{ stepcode='shop-b-buy'; instruction='If shop B has a low-cost ordinary item payable only with ordinary currency already owned, buy one item exactly once. Record the item, price, result, balance, inventory, and purchase-limit change. Do not buy rare materials, paid currency, DLC, or bundles; otherwise enter s.' }
        [pscustomobject][ordered]@{ stepcode='shop-b-after'; instruction='Reopen shop B and record the updated balance, inventory, and purchase limit. Take no additional action.' }
        [pscustomobject][ordered]@{ stepcode='shop-refresh'; instruction='If a free refresh or one low-cost refresh using ordinary currency already owned is clearly available, refresh once at most and record the balance and stock before and after. Never spend paid currency or rare items. Otherwise enter s.' }
        [pscustomobject][ordered]@{ stepcode='achievement-before'; instruction='Open the achievement page, record its current 53001 state and natural progress, and identify rewards already claimable. Do not create progress.' }
        [pscustomobject][ordered]@{ stepcode='achievement-single'; instruction='If one achievement is already complete, claim exactly one through its normal single-claim action and record the 53004 to 53005 result, reward, and inventory change. Otherwise enter s; do not farm progress.' }
        [pscustomobject][ordered]@{ stepcode='achievement-batch'; instruction='If other achievements are already complete and the achievement page offers a batch claim, use it once and record the actual result and rewards. Otherwise enter s; do not claim unrelated event or pass rewards.' }
        [pscustomobject][ordered]@{ stepcode='story-reading'; instruction='On the achievement page only, read one already-unlocked achievement story (53006 to 53007) to its natural end and record the title and result. Do not open character archives, story communications, or other lore pages; do not start a battle or repeat a one-time reward. Otherwise enter s.' }
        [pscustomobject][ordered]@{ stepcode='fixed-package'; instruction='If an ordinary fixed-content package is already in your inventory, use exactly one and record its item count and rewards. Do not buy a package or use rare materials. Otherwise enter s.' }
        [pscustomobject][ordered]@{ stepcode='choice-package'; instruction='If a choice package is already in your inventory and its contents are clearly shown, open exactly one and record all options, the selected option, and rewards. Do not buy or guess; otherwise enter s.' }
        [pscustomobject][ordered]@{ stepcode='gacha-readonly'; instruction='Browse the pool list, one pool detail page, pity state, and draw history. Record visible pool identity and history state. Do not set UP, draw, or spend any ticket, currency, or item.' }
        [pscustomobject][ordered]@{ stepcode='mimir-skill-67002'; instruction='For 67002, only if one Mimir skill upgrade is clearly eligible and all costs are ordinary resources already owned, upgrade one skill once and record its before and after state. Do not dispatch, claim dispatch rewards, buy, or farm. Otherwise enter s.' }
        [pscustomobject][ordered]@{ stepcode='mimir-unlock-67010'; instruction='For 67010, only if one Mimir unlock is clearly eligible and all costs are ordinary resources already owned, unlock one Mimir once and record its before and after state. Do not dispatch, claim dispatch rewards, buy, or farm. Otherwise enter s.' }
        [pscustomobject][ordered]@{ stepcode='solo-mode-a'; instruction='Prefer one low-difficulty single-player branch in Dream Reconstruction or Black Zone Purification that has not been successfully sampled. Record the mode, entry, resource state, and result, then enter and complete one run normally. Do not reset long-term progress or repeat completed resource-stage coverage; enter s if neither entry matches the visible UI, the branch or conditions are unclear, or the cost is not an ordinary resource already owned.' }
        [pscustomobject][ordered]@{ stepcode='solo-mode-b'; instruction='Optionally choose a second different low-difficulty single-player branch in Dream Reconstruction or Black Zone Purification that has not been successfully sampled, then complete one run normally and record entry, resource state, and settlement. Do not reset long-term progress or repeat completed resource-stage coverage; enter s if unavailable, the visible entry does not match, the branch or conditions are unclear, or the cost is not an ordinary resource already owned.' }
        [pscustomobject][ordered]@{ stepcode='solo-mode-menu-exit'; instruction='If a selected mode has a clearly safe, separate normal menu-exit path that will not reset progress or consume another long-term attempt, enter it and exit through the in-game menu once. Otherwise enter s; do not force-close the client.' }
        [pscustomobject][ordered]@{ stepcode='state-after'; instruction='Reopen the shops, achievement and its achievement-story page, inventory, gacha, Mimir, and selected mode pages as applicable. Record changed balances, inventory, quotas, progress, and ownership. Take no extra actions.' }
        [pscustomobject][ordered]@{ stepcode='hall-idle-exit'; instruction='Return to the main hall, wait idle for 30 seconds, close the client normally, stop Wireshark manually, and save the capture under its dedicated name.' }
    )
}
function Get-TaskGapCompletionSamplingPlan([ValidateSet('gap-completion','gap-completion-relogin')][string]$Purpose = 'gap-completion') {
    if ($Purpose -eq 'gap-completion') {
        return @(
            [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to your intended official account normally, enter the target server, and wait in the fully visible main hall. Do not begin account changes before the capture is running.' }
            [pscustomobject][ordered]@{ stepcode='home-readonly'; instruction='Open only the client-labeled home or dorm entry. View the loaded overview and existing rooms in read-only mode for about 3 seconds, take a screenshot showing the page title, and return to the hall. Do not edit rooms, claim items, visit or like other players. Do not unlock this feature; enter s if no accessible entry exists.' }
            [pscustomobject][ordered]@{ stepcode='draw-probability'; instruction='For every currently visible pool, open its detail and probability or UP page, wait about 3 seconds, and capture the pool name and displayed rates. Do not draw, set or change UP, or use paid controls. Enter s for a pool if viewing its rates requires a change.' }
            [pscustomobject][ordered]@{ stepcode='big-month-card-daily'; instruction='Open the monthly card page and inspect the existing big-card validity and today row. If the card is active and today is visibly claimable, claim exactly one daily item; capture the result, reopen the page, and confirm it is claimed. Do not buy a card or claim milestones. Enter s if unowned, expired, already claimed, or unclear.' }
            [pscustomobject][ordered]@{ stepcode='oath-task-claim'; instruction='Open an already-sworn character task page. If a task is already complete and visibly unclaimed, claim exactly one; capture its title, progress, and result, then reopen the page to confirm it is claimed. Do not swear a new character, farm, fight, or open oath stories. Enter s if there is no eligible task.' }
            [pscustomobject][ordered]@{ stepcode='formation-current-team'; instruction='Choose any already-unlocked Black Zone difficulty and an existing team preset, preferring a two-team entry that is immediately available. If no two-team entry is available but a single-team entry is directly available, enter once as single-team instead. Record the chosen difficulty and whether entry used one or two teams; do not present a single-team or unverified entry as Omega 30 evidence. Do not reset existing progress, build characters, draw, buy, or clear anything to gain eligibility. As soon as the stage opens, exit through the normal pause menu before combat; do not attack or seek victory. Enter s if neither entry is directly available.' }
            [pscustomobject][ordered]@{ stepcode='state-after'; instruction='Reopen only pages changed in this run: the big-card daily row, the claimed oath task, and the selected existing formation preset, recording its difficulty and single-team or two-team entry. Read-only verify any character Collection/Favorite flag restored during this step. Return to the hall; do not claim again, retoggle a flag, or enter another stage.' }
            [pscustomobject][ordered]@{ stepcode='hall-idle-exit'; instruction='Return to the main hall, wait idle for about 3 seconds, then close the client normally. Leave Wireshark capturing until the client has exited and 5 more seconds have passed; stop and save it manually.' }
        )
    }
    @(
        [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to the same intended official account normally, enter the target server, and wait in the fully visible main hall.' }
        [pscustomobject][ordered]@{ stepcode='changed-pages-readonly'; instruction='Open only pages where the main gap-completion run recorded a successful change: confirm the big-card daily row or oath task remains claimed, read the selected existing preset and its recorded single-team or two-team entry, and verify any character Collection/Favorite flag restored in the main run. Do not claim again or change presets; do not retoggle a flag; do not enter a stage. If none changed, record that no page needs a relogin check.' }
        [pscustomobject][ordered]@{ stepcode='hall-idle-exit'; instruction='Return to the main hall, wait idle for about 3 seconds, then close the client normally. Leave Wireshark capturing until the client has exited and 5 more seconds have passed; stop and save it manually.' }
    )
}
function Get-TaskCanteenSamplingPlan([ValidateSet('canteen-producers','canteen-producers-relogin')][string]$Purpose = 'canteen-producers') {
    if ($Purpose -eq 'canteen-producers-relogin') {
        return @(
            [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Log in normally to the same intended official account, enter the target server, and wait in the fully visible main hall. Start no other activity.' }
            [pscustomobject][ordered]@{ stepcode='canteen-state-readonly'; instruction='Read only the current 58001 and 58003-backed canteen state. Reopen only pages tied to operations completed in the coordinated main runs, and record commission dispatch/cancel state, the fixed business configuration, any automatically accrued operating income, observed automatic sales, balance, and update/claim timestamps. Do not claim, dispatch, cancel, change menu, shifts, or furniture, use coupons, enter a stage or battle, or draw. If root has separately authorized a specific configuration check, follow only that instruction.' }
            [pscustomobject][ordered]@{ stepcode='hall-idle-exit'; instruction='Return to the main hall and close the client normally. Wait 5 seconds after client exit, then stop and save this run''s new capture if Wireshark is still capturing.' }
        )
    }
    @(
        [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to the intended official account, enter the target server, and wait in the fully visible main hall. Do not begin account changes until the new capture file header is verified.' }
        [pscustomobject][ordered]@{ stepcode='canteen-initial-state'; instruction='At the initial hall, record the first available 58001 and 58003-backed state before opening the commission-task page. Capture the visible canteen state and page-title screenshots. Record commission slots, operating balance, last update and claim timestamps, menu, workers, furniture, item counts, and eligibility. If reading initial state would open the commission-task page, stop and coordinate with root before proceeding.' }
        [pscustomobject][ordered]@{ stepcode='mature-commission-claim'; instruction='After the complete initial 58001/58003 state is recorded, open the commission-task page once. If the client automatically collects naturally mature commissions on page entry, capture the 58018 request/response and reward notification. Do not tap a claim button or reopen the page to retry. Record the visible task state and reward; if no natural collection occurs, report what the page shows.' }
        [pscustomobject][ordered]@{ stepcode='mature-commission-income-eligibility'; instruction='After the first commission-page visit, read-only check whether any commission remains naturally mature and whether operating income is already naturally available. Record the exact visible position, time, balance, and eligibility. Do not claim another commission reward or create eligibility; enter s if no further check is possible.' }
        [pscustomobject][ordered]@{ stepcode='initial-income-anchor-claim'; instruction='Only after the complete initial 58001/58003 state and eligibility are recorded, claim existing accrued operating income once as a separate zero-anchor transaction. Record the before state and result. Do not claim commissions, use coupons, or repeat. Enter s if no income is naturally claimable or the action is unclear.' }
        [pscustomobject][ordered]@{ stepcode='commission-dispatch-prestate'; instruction='Record all existing commission positions and selected heroes'' current fatigue/energy. Choose only a naturally eligible team without a special cost-reduction effect. Record the visible duration and cost before dispatch. Do not claim or wait for a timer. Enter s if the exact eligibility, team, or cost is unclear.' }
        [pscustomobject][ordered]@{ stepcode='commission-dispatch'; instruction='Dispatch exactly one already eligible commission using the recorded team and visible duration, without a special reduction effect. Do not use coupons, buy, or wait for completion. Record the result and any displayed cost; do not infer protocol success from this timeline marker. Enter s if the dispatch is not safe or clearly available.' }
        [pscustomobject][ordered]@{ stepcode='commission-cancel'; instruction='Only in a fresh main run after root has coordinated any required cold read of the dispatched state, inspect the exact dispatched position and cancel it once through the normal UI. Record the response and resulting state. Do not retry or claim a reward. If this is not the root-coordinated cancellation run, enter s.' }
        [pscustomobject][ordered]@{ stepcode='fixed-business-before'; instruction='Read 58003 immediately before the observation window. Use only an already configured single active dish with the current workers and furniture; record its price, stock, raw materials, worker fatigue and skills, balance, and last update/claim times. Keep menu, shifts, and furniture fixed. Do not use coupons or spend resources. If the current setup is not a single-dish configuration or needs a change, skip and report it for root; do not modify the setup.' }
        [pscustomobject][ordered]@{ stepcode='fixed-business-observation-1200s'; instruction='Keep the recorded single-dish, worker, and furniture configuration unchanged for at least 1800 seconds so one complete currently effective dish boundary can pass and its automatic business cycle can run naturally. The current three-worker configuration has a visible -15% reduction from each worker and the UI shows 1740 seconds per serving; 1800 seconds covers that full interval. If the visible effective interval differs, coordinate with root and Terra and observe at least one full interval rounded up to whole seconds. Do not open write controls, change the menu or shifts, claim income, or use any coupon during the window. Coordinate the exact start and end timing with root and Terra. This time marker is not proof that an automatic sale or protocol succeeded.' }
        [pscustomobject][ordered]@{ stepcode='fixed-business-after'; instruction='Immediately after the full 1200-second window, reopen the canteen and read 58003 before claiming income. Record the same fields, naturally observed automatic sales, and the exact observation end time. Do not change the configuration.' }
        [pscustomobject][ordered]@{ stepcode='final-operating-income-claim'; instruction='At the end of the run, first record the current 58003 state, then claim naturally available operating income once as a separate transaction. Record the result and reopen the state. Do not claim commission rewards, repeat the claim, or use coupons; enter s if no income is claimable or the result is unclear.' }
        [pscustomobject][ordered]@{ stepcode='canteen-final-state'; instruction='Read the final 58001 and 58003-backed canteen state and record commission positions, operating balance, update/claim timestamps, configuration, inventory, and worker state. Take no additional action. Keep this observation separate from the transaction markers; they do not prove protocol success.' }
        [pscustomobject][ordered]@{ stepcode='hall-idle-exit'; instruction='Return to the main hall and close the client normally. Leave this run''s Wireshark capture active until the client has exited and 5 more seconds have passed, then stop and save it if it is still capturing. The capture also has a duration-based auto-stop; it leaves the client and Wireshark window open.' }
    )
}
function Get-TaskRemainingBusinessSamplingPlan([ValidateSet('remaining-business','remaining-business-relogin')][string]$Purpose) {
    if ($Purpose -eq 'remaining-business-relogin') {
        return @(
            [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Log in normally to the same official account and wait in the main hall.' }
            [pscustomobject][ordered]@{ stepcode='changed-pages-readonly'; instruction='Only revisit pages actually changed in the main run, read-only: verify the restored room layout, completed free claim, or reversible position selection as applicable. Do not repeat any write or claim. Skip if nothing changed.' }
            [pscustomobject][ordered]@{ stepcode='hall-idle-exit'; instruction='Return to the main hall and exit the client normally. Wait 5 seconds after exit, then manually stop and save only this run''s new Wireshark capture; leave any older Wireshark window untouched.' }
        )
    }
    @(
        [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Log in normally to the intended official account and wait in the main hall; do not change anything until capture is running. Do not fight, draw, change permanent profile records, or farm eligibility during this run.' }
        [pscustomobject][ordered]@{ stepcode='home-room-statistics'; instruction='Open the owned home room and capture fresh read-only screenshots of titles, statistics, and visible state before any edit. Do not visit, like, or change another player.' }
        [pscustomobject][ordered]@{ stepcode='home-layout-before'; instruction='Inspect the complete existing layout and save fresh screenshots sufficient to restore every position and rotation. Skip layout edits if the original cannot be fully and confidently preserved.' }
        [pscustomobject][ordered]@{ stepcode='home-layout-save'; instruction='Only if clearly zero cost and reversible, move or rotate one already owned piece slightly and save. Re-enter and confirm the saved change. Do not buy, sell, destroy, or add furniture; skip if any cost or restoration is uncertain.' }
        [pscustomobject][ordered]@{ stepcode='home-layout-restored'; instruction='If the preceding edit was made, restore the exact original position and rotation, save, re-enter, and compare the complete layout with the before screenshots. Otherwise skip; do not claim restoration without confirmation.' }
        [pscustomobject][ordered]@{ stepcode='home-template-inspect'; instruction='Inspect template slots, types, and visible costs only. Do not create, delete, upload, or share a template. Record unavailable or ambiguous controls; do not infer selectors.' }
        [pscustomobject][ordered]@{ stepcode='canteen-before'; instruction='Open the canteen and capture fresh read-only screenshots of existing state, jobs, eligibility, visible costs, and timers.' }
        [pscustomobject][ordered]@{ stepcode='canteen-actions'; instruction='If visibly available and clearly free, claim the naturally completed commission rewards and the accrued operating income separately; record both outcomes. A clearly zero-cost reversible position selection may be made and restored. For new queues, material use, long timers, or unclear costs, record actual UI costs and duration and wait for root decision; skip the action.' }
        [pscustomobject][ordered]@{ stepcode='idol-minigame-inspect'; instruction='First inspect eligibility, costs, and rules read-only. One free local rhythm non-combat game is allowed if clearly available. Do not pay or enter external social or PvP features; skip if unclear.' }
        [pscustomobject][ordered]@{ stepcode='hero-package-eligibility'; instruction='Inspect only existing item names, inventory, choice options, and owned characters. Do not consume a package or guess any selector.' }
        [pscustomobject][ordered]@{ stepcode='entitlement-eligibility'; instruction='Inspect existing entitlement eligibility. An already completed free daily or task reward may be claimed once if clearly available; do not buy, make a new oath, or create eligibility.' }
        [pscustomobject][ordered]@{ stepcode='state-after'; instruction='Reopen only pages actually changed and verify the restored layout or reversible position and already claimed free rewards. Record exact outcomes; do not repeat a write or claim.' }
        [pscustomobject][ordered]@{ stepcode='hall-idle-exit'; instruction='Return to the main hall and exit the client normally. Wait 5 seconds after exit, then manually stop and save only this run''s new Wireshark capture; leave older Wireshark windows untouched.' }
    )
}
function ConvertFrom-TaskDumpcapDeviceOutput([string[]]$Lines) {
    $devices = @()
    foreach ($line in $Lines) {
        if ($line -match '^\s*\d+\.\s+(?<device>\\Device\\NPF_\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\})(?:\s+.*)?$') {
            $device = $Matches['device']
            if ($device -cin $devices) { throw 'dumpcap listed a duplicate NPF device.' }
            $devices += $device
        }
    }
    return $devices
}
function Resolve-TaskCaptureInterfaces([string[]]$Requested, [string[]]$DumpcapOutput) {
    if ($null -eq $Requested -or $Requested.Count -lt 1 -or $Requested.Count -gt 4) { throw 'One to four NPF capture interfaces are required.' }
    $listed = @(ConvertFrom-TaskDumpcapDeviceOutput -Lines $DumpcapOutput)
    if ($listed.Count -eq 0) { throw 'dumpcap -D returned no usable NPF devices.' }
    $resolved = @()
    foreach ($device in $Requested) {
        if ($device -notmatch '^\\Device\\NPF_\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}$') { throw 'CaptureInterface must be an exact NPF device name returned by dumpcap -D.' }
        $matches = @($listed | Where-Object { $_ -ceq $device })
        if ($matches.Count -ne 1) { throw ('Capture interface was not listed exactly once by dumpcap -D: ' + $device) }
        if ($device -cin $resolved) { throw 'Duplicate capture interfaces are not allowed.' }
        $resolved += $matches[0]
    }
    return $resolved
}
function Quote-TaskWindowsArgument([string]$Argument) {
    if ($Argument -notmatch '[\s"]') { return $Argument }
    $builder = New-Object Text.StringBuilder
    [void]$builder.Append('"')
    $backslashCount = 0
    foreach ($character in $Argument.ToCharArray()) {
        if ($character -eq [char]92) { $backslashCount++; continue }
        if ($character -eq [char]34) {
            [void]$builder.Append(([string][char]92 * (2 * $backslashCount + 1)))
            [void]$builder.Append([char]34)
            $backslashCount = 0
            continue
        }
        if ($backslashCount -gt 0) { [void]$builder.Append(([string][char]92 * $backslashCount)); $backslashCount = 0 }
        [void]$builder.Append($character)
    }
    if ($backslashCount -gt 0) { [void]$builder.Append(([string][char]92 * (2 * $backslashCount))) }
    [void]$builder.Append('"')
    $builder.ToString()
}
function Get-TaskSamplingPlan([ValidateSet('hall-navigation','role-detail-completion','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin','canteen-producers','canteen-producers-relogin')][string]$Purpose = 'hall-navigation') {
    if ($Purpose -in @('loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear')) { return @(Get-TaskBattleSamplingPlan -Purpose $Purpose) }
    if ($Purpose -eq 'general-business') { return @(Get-TaskGeneralBusinessSamplingPlan) }
    if ($Purpose -in @('gap-completion','gap-completion-relogin')) { return @(Get-TaskGapCompletionSamplingPlan -Purpose $Purpose) }
    if ($Purpose -in @('remaining-business','remaining-business-relogin')) { return @(Get-TaskRemainingBusinessSamplingPlan -Purpose $Purpose) }
    if ($Purpose -in @('canteen-producers','canteen-producers-relogin')) { return @(Get-TaskCanteenSamplingPlan -Purpose $Purpose) }
    @(Get-TaskHallNavigationPlan -Purpose $Purpose)
}
function Get-TaskRewardsSamplingPlan {
    @(
        [pscustomobject][ordered]@{ stepcode='login-hall'; instruction='Restore or log in to your intended account normally, enter the target server, and wait in the fully visible main hall for 30 seconds.' }
        [pscustomobject][ordered]@{ stepcode='task-before'; instruction='Open the daily task page and inspect naturally claimable tasks and active-point chests. Do not claim or use one-click yet.' }
        [pscustomobject][ordered]@{ stepcode='daily-single'; instruction='If a daily task is naturally claimable, claim exactly one, prioritizing the login task. Otherwise enter s. Do not create progress or spend items.' }
        [pscustomobject][ordered]@{ stepcode='daily-batch'; instruction='If naturally claimable daily tasks remain, use the daily one-click claim once. Otherwise enter s. Do not create progress or spend items.' }
        [pscustomobject][ordered]@{ stepcode='daily-active-box'; instruction='Claim one naturally available daily active-point chest. If one-click already claimed every available chest, enter s. Do not farm progress.' }
        [pscustomobject][ordered]@{ stepcode='passport-daily'; instruction='Only if a contract is already active and a daily task is naturally complete, you may claim one. Otherwise enter s. Do not buy a contract.' }
        [pscustomobject][ordered]@{ stepcode='hall-reopen-task'; instruction='Return to the main hall, reopen the task page, and inspect the updated state.' }
        [pscustomobject][ordered]@{ stepcode='hall-idle-exit'; instruction='Return to the main hall, wait idle for 30 seconds, then close the client normally.' }
    )
}
function ConvertTo-TaskNavigationResponseStatus([string]$Response) {
    if ([string]::IsNullOrWhiteSpace($Response)) { return 'done' }
    if ($Response -ceq 's') { return 'skipped' }
    if ($Response -ceq 'q') { return 'aborted' }
    throw 'Enter, s, or q required.'
}
function New-TaskRewardsMarker([string]$StepCode, [string]$StartUtc, [AllowNull()][object]$EndUtc, [ValidateSet('done','skipped','aborted')][string]$Status) {
    $validCodes = @((Get-TaskRewardsSamplingPlan | ForEach-Object { $_.stepcode }))
    if ($StepCode -notin $validCodes) { throw 'Unknown task-rewards step.' }
    $startValue = [DateTimeOffset]::MinValue
    if (-not [DateTimeOffset]::TryParse($StartUtc, [ref]$startValue) -or $startValue.Offset -ne [TimeSpan]::Zero) { throw 'Invalid UTC start time.' }
    if ($null -ne $EndUtc) {
        $endValue = [DateTimeOffset]::MinValue
        if (-not [DateTimeOffset]::TryParse([string]$EndUtc, [ref]$endValue) -or $endValue.Offset -ne [TimeSpan]::Zero -or $endValue -lt $startValue) { throw 'Invalid UTC end time.' }
    } elseif ($Status -ne 'aborted') { throw 'Only an incomplete aborted marker may omit end time.' }
    [pscustomobject][ordered]@{ stepcode=$StepCode; start_utc=$StartUtc; end_utc=$(if ($null -eq $EndUtc) { $null } else { [string]$EndUtc }); status=$Status; purpose='task-rewards' }
}
function ConvertTo-TaskRewardsTimelineJson([object[]]$Markers) {
    $plan = @(Get-TaskRewardsSamplingPlan | ForEach-Object { $_.stepcode })
    if ($Markers.Count -gt $plan.Count) { throw 'Too many task-rewards markers.' }
    if ($Markers.Count -eq 0) { return '[]' }
    $expectedIndex = 0
    $wasAborted = $false
    $previousEnd = [DateTimeOffset]::MinValue
    foreach ($marker in $Markers) {
        if ($wasAborted -or $marker.stepcode -ne $plan[$expectedIndex]) { throw 'Task-rewards marker order mismatch.' }
        if (-not $marker.PSObject.Properties['purpose'] -or $marker.purpose -cne 'task-rewards') { throw 'Task-rewards marker purpose mismatch.' }
        $validated = New-TaskRewardsMarker -StepCode $marker.stepcode -StartUtc $marker.start_utc -EndUtc $marker.end_utc -Status $marker.status
        if (($marker.PSObject.Properties.Name -join ',') -ne 'stepcode,start_utc,end_utc,status,purpose') { throw 'Task-rewards marker fields mismatch.' }
        $markerStart = [DateTimeOffset]::Parse($validated.start_utc)
        if ($markerStart -lt $previousEnd) { throw 'Task-rewards timestamps are out of order.' }
        if ($null -ne $validated.end_utc) { $previousEnd = [DateTimeOffset]::Parse($validated.end_utc) }
        if ($validated.status -eq 'aborted') { $wasAborted = $true }
        $expectedIndex++
    }
    ConvertTo-Json -InputObject @($Markers) -Depth 4
}
function New-TaskNavigationMarker([string]$StepCode, [string]$StartUtc, [AllowNull()][object]$EndUtc, [ValidateSet('done','skipped','aborted')][string]$Status, [ValidateSet('hall-navigation','role-detail-completion','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin','canteen-producers','canteen-producers-relogin')][string]$Purpose = 'hall-navigation') {
    $validCodes = @((Get-TaskSamplingPlan -Purpose $Purpose | ForEach-Object { $_.stepcode }))
    if ($StepCode -notin $validCodes) { throw 'Unknown navigation step.' }
    $startValue = [DateTimeOffset]::MinValue
    if (-not [DateTimeOffset]::TryParse($StartUtc, [ref]$startValue) -or $startValue.Offset -ne [TimeSpan]::Zero) { throw 'Invalid UTC start time.' }
    if ($null -ne $EndUtc) {
        $endValue = [DateTimeOffset]::MinValue
        if (-not [DateTimeOffset]::TryParse([string]$EndUtc, [ref]$endValue) -or $endValue.Offset -ne [TimeSpan]::Zero -or $endValue -lt $startValue) { throw 'Invalid UTC end time.' }
    } elseif ($Status -ne 'aborted') { throw 'Only an incomplete aborted marker may omit end time.' }
    [pscustomobject][ordered]@{ stepcode=$StepCode; start_utc=$StartUtc; end_utc=$(if ($null -eq $EndUtc) { $null } else { [string]$EndUtc }); status=$Status; purpose=$Purpose }
}
function ConvertTo-TaskNavigationTimelineJson([object[]]$Markers, [ValidateSet('hall-navigation','role-detail-completion','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin','canteen-producers','canteen-producers-relogin')][string]$Purpose = 'hall-navigation') {
    $plan = @(Get-TaskSamplingPlan -Purpose $Purpose | ForEach-Object { $_.stepcode })
    if ($Markers.Count -gt $plan.Count) { throw 'Too many navigation markers.' }
    if ($Markers.Count -eq 0) { return '[]' }
    $expectedIndex = 0
    $wasAborted = $false
    $previousEnd = [DateTimeOffset]::MinValue
    foreach ($marker in $Markers) {
        if ($wasAborted -or $marker.stepcode -ne $plan[$expectedIndex]) { throw 'Navigation marker order mismatch.' }
        $validated = New-TaskNavigationMarker -StepCode $marker.stepcode -StartUtc $marker.start_utc -EndUtc $marker.end_utc -Status $marker.status -Purpose $Purpose
        if (-not $marker.PSObject.Properties['purpose'] -or $marker.purpose -cne $Purpose) { throw 'Navigation marker purpose mismatch.' }
        if (($marker.PSObject.Properties.Name -join ',') -ne 'stepcode,start_utc,end_utc,status,purpose') { throw 'Navigation marker fields mismatch.' }
        $markerStart = [DateTimeOffset]::Parse($validated.start_utc)
        if ($markerStart -lt $previousEnd) { throw 'Navigation timestamps are out of order.' }
        if ($null -ne $validated.end_utc) { $previousEnd = [DateTimeOffset]::Parse($validated.end_utc) }
        if ($validated.status -eq 'aborted') { $wasAborted = $true }
        $expectedIndex++
    }
    ConvertTo-Json -InputObject @($Markers) -Depth 4
}
$taskCaptureDumpcapPath = 'E:\Program Files\Wireshark\dumpcap.exe'
$taskCaptureGuiPath = 'E:\Program Files\Wireshark\Wireshark.exe'
$taskCaptureInterfacesValidated = @()
if ($taskCaptureInterfaces.Count -gt 0) {
    foreach ($taskCaptureTool in @($taskCaptureDumpcapPath,$taskCaptureGuiPath)) {
        if (-not (Test-Path -LiteralPath $taskCaptureTool -PathType Leaf)) { throw 'Pinned Wireshark or dumpcap executable is unavailable.' }
        Assert-TaskPlainPath $taskCaptureTool
    }
    $taskDumpcapOutput = @(& $taskCaptureDumpcapPath -D)
    $taskDumpcapExitCode = $LASTEXITCODE
    if ($taskDumpcapExitCode -ne 0) { throw ('dumpcap -D failed with exit code ' + $taskDumpcapExitCode + '.') }
    $taskCaptureInterfacesValidated = @(Resolve-TaskCaptureInterfaces -Requested $taskCaptureInterfaces -DumpcapOutput $taskDumpcapOutput)
}
if ($Mode -eq 'Preview') {
    $taskPreview = [ordered]@{ mode='Preview'; purpose=$Purpose; variant=$taskVariant; observed_tuple=$taskObservedTuple; observed_tuple_kind='pinned-index-declared-identity'; scope='official-sampling-only'; business_compatibility_admitted=$false; nav_requested=($Purpose -eq 'hall-navigation'); role_detail_completion_requested=($Purpose -eq 'role-detail-completion'); task_rewards_sampling_requested=($Purpose -eq 'task-rewards'); station_business_sampling_requested=($Purpose -eq 'station-business'); station_equipment_sampling_requested=($Purpose -eq 'station-equipment'); progression_rewards_sampling_requested=($Purpose -eq 'progression-rewards'); exp_refund_edge_sampling_requested=($Purpose -eq 'exp-refund-edge'); battle_sampling_requested=$taskBattleSamplingRequested; loadout_battle_sampling_requested=($Purpose -eq 'loadout-battle'); battle_challenges_sampling_requested=($Purpose -eq 'battle-challenges'); battle_exploration_sampling_requested=($Purpose -eq 'battle-exploration'); seizure_score_sampling_requested=($Purpose -eq 'seizure-score'); mainline_first_clear_sampling_requested=($Purpose -eq 'mainline-first-clear'); general_business_sampling_requested=($Purpose -eq 'general-business'); gap_completion_sampling_requested=($Purpose -eq 'gap-completion'); gap_completion_relogin_sampling_requested=($Purpose -eq 'gap-completion-relogin'); general_business_plan_name=$taskGeneralBusinessPlanName; general_business_timeline_name=$taskGeneralBusinessTimelineName; general_business_capture_name=$taskGeneralBusinessCaptureName; gap_completion_plan_name=$taskGapCompletionPlanName; gap_completion_timeline_name=$taskGapCompletionTimelineName; gap_completion_capture_name=$taskGapCompletionCaptureName; capture_interface_requested=($taskCaptureInterfacesValidated.Count -gt 0); capture_interfaces=@($taskCaptureInterfacesValidated); capture_duration_seconds=$taskCaptureDurationForMetadata; battle_plan_name=$taskBattlePlanName; battle_timeline_name=$taskBattleTimelineName; battle_capture_name=$taskBattleCaptureName; manual_password_login_allowed=$taskManualLoginAllowed; hall_observation_requested=($Purpose -in @('own-account-hall','hall-navigation','role-detail-completion','task-rewards','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin')); packet_capture_automatic=($taskAutomaticCaptureRequested -and $taskCaptureInterfacesValidated.Count -gt 0); wireshark_started=$false; client_started=$false; interactive=$false; executable=$taskExecutable; arguments='-logFile <new private run>/Player.log'; normal_official_profile=$true; network_or_trust_changes=$false; automatic_termination=$false }
    if ($taskRemainingBusinessRequested) {
        $taskPreview.remaining_business_sampling_requested = ($Purpose -eq 'remaining-business')
        $taskPreview.remaining_business_relogin_sampling_requested = ($Purpose -eq 'remaining-business-relogin')
        $taskPreview.remaining_business_plan_name = $taskRemainingPlanName
        $taskPreview.remaining_business_timeline_name = $taskRemainingTimelineName
        $taskPreview.remaining_business_capture_name = $taskRemainingCaptureName
    }
    if ($taskCanteenSamplingRequested) {
        $taskPreview.canteen_producers_sampling_requested = ($Purpose -eq 'canteen-producers')
        $taskPreview.canteen_producers_relogin_sampling_requested = ($Purpose -eq 'canteen-producers-relogin')
        $taskPreview.canteen_producers_plan_name = $taskCanteenPlanName
        $taskPreview.canteen_producers_timeline_name = $taskCanteenTimelineName
        $taskPreview.canteen_producers_capture_name = $taskCanteenCaptureName
    }
    [pscustomobject]$taskPreview | ConvertTo-Json -Depth 5
    exit 0
}
$taskRun = Join-Path $taskLocal ('AGLocal\official-sdk\' + [Guid]::NewGuid().ToString('D'))
if (Test-Path -LiteralPath $taskRun) { throw 'New sample directory required.' }
$taskAncestor = Split-Path -Parent $taskRun
while (-not (Test-Path -LiteralPath $taskAncestor)) { $taskAncestor = Split-Path -Parent $taskAncestor }
Assert-TaskPlainPath $taskAncestor
New-Item -ItemType Directory -Path $taskRun | Out-Null
Assert-TaskPlainPath $taskRun
$taskNavigationPlanPath = $null
$taskAcl = New-Object Security.AccessControl.DirectorySecurity
$taskAcl.SetAccessRuleProtection($true, $false)
$taskAcl.SetOwner($taskIdentity.User)
$taskInheritance = [Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit'
foreach ($taskSID in @($taskIdentity.User.Value,'S-1-5-18','S-1-5-32-544')) {
    $taskPrincipal = New-Object Security.Principal.SecurityIdentifier($taskSID)
    $taskRule = New-Object Security.AccessControl.FileSystemAccessRule($taskPrincipal, 'FullControl', $taskInheritance, 'None', 'Allow')
    $taskAcl.AddAccessRule($taskRule)
}
Set-Acl -LiteralPath $taskRun -AclObject $taskAcl
$taskActualAcl = Get-Acl -LiteralPath $taskRun
if (-not $taskActualAcl.AreAccessRulesProtected -or @($taskActualAcl.Access).Count -ne 3) { throw 'Private directory ACL verification failed.' }
$taskAllowedSIDs = @($taskIdentity.User.Value,'S-1-5-18','S-1-5-32-544')
foreach ($taskRule in $taskActualAcl.Access) {
    if ($taskRule.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -notin $taskAllowedSIDs -or $taskRule.IsInherited -or $taskRule.AccessControlType -ne 'Allow' -or $taskRule.FileSystemRights -ne 'FullControl') { throw 'Private directory access mismatch.' }
}
if ($Purpose -in @('hall-navigation','role-detail-completion','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin','canteen-producers','canteen-producers-relogin')) {
    $taskNavigationPlanName = if ($taskBattleSamplingRequested) { $taskBattlePlanName } elseif ($taskRemainingBusinessRequested) { $taskRemainingPlanName } elseif ($taskCanteenSamplingRequested) { $taskCanteenPlanName } elseif ($taskGapCompletionRequested) { $taskGapCompletionPlanName } elseif ($Purpose -eq 'general-business') { $taskGeneralBusinessPlanName } elseif ($Purpose -eq 'station-business') { 'station-business-plan.json' } elseif ($Purpose -eq 'station-equipment') { 'station-equipment-plan.json' } elseif ($Purpose -eq 'progression-rewards') { 'progression-rewards-plan.json' } elseif ($Purpose -eq 'exp-refund-edge') { 'exp-refund-edge-plan.json' } else { 'navigation-plan.json' }
    $taskNavigationPlanPath = Join-Path $taskRun $taskNavigationPlanName
    $taskSelectedPlan = @(Get-TaskSamplingPlan -Purpose $Purpose)
    [IO.File]::WriteAllText($taskNavigationPlanPath, (ConvertTo-Json -InputObject $taskSelectedPlan -Depth 4), (New-Object Text.UTF8Encoding($false)))
}
$taskRewardsPlanPath = $null
$taskRewardsTimelinePath = $null
$taskRewardsPlan = @()
if ($Purpose -eq 'task-rewards') {
    $taskRewardsPlanPath = Join-Path $taskRun 'task-rewards-plan.json'
    $taskRewardsTimelinePath = Join-Path $taskRun 'task-rewards-timeline.json'
    $taskRewardsPlan = @(Get-TaskRewardsSamplingPlan)
    [IO.File]::WriteAllText($taskRewardsPlanPath, (ConvertTo-Json -InputObject $taskRewardsPlan -Depth 4), (New-Object Text.UTF8Encoding($false)))
}
$taskGeneralBusinessTimelinePath = $null
if ($Purpose -eq 'general-business') {
    $taskGeneralBusinessTimelinePath = Join-Path $taskRun $taskGeneralBusinessTimelineName
    [IO.File]::WriteAllText($taskGeneralBusinessTimelinePath, (ConvertTo-TaskNavigationTimelineJson -Markers @() -Purpose $Purpose), (New-Object Text.UTF8Encoding($false)))
}
if ($taskRemainingBusinessRequested) {
    $taskRemainingTimelinePath = Join-Path $taskRun $taskRemainingTimelineName
    [IO.File]::WriteAllText($taskRemainingTimelinePath, (ConvertTo-TaskNavigationTimelineJson -Markers @() -Purpose $Purpose), (New-Object Text.UTF8Encoding($false)))
}
if ($taskGapCompletionRequested) {
    $taskGapCompletionTimelinePath = Join-Path $taskRun $taskGapCompletionTimelineName
    [IO.File]::WriteAllText($taskGapCompletionTimelinePath, (ConvertTo-TaskNavigationTimelineJson -Markers @() -Purpose $Purpose), (New-Object Text.UTF8Encoding($false)))
}
if ($taskCanteenSamplingRequested) {
    $taskCanteenTimelinePath = Join-Path $taskRun $taskCanteenTimelineName
    [IO.File]::WriteAllText($taskCanteenTimelinePath, (ConvertTo-TaskNavigationTimelineJson -Markers @() -Purpose $Purpose), (New-Object Text.UTF8Encoding($false)))
}
 $taskRecord = @{ format_version=1; mode='official_sdk_sample'; purpose=$Purpose; variant=$taskVariant; observed_tuple=$taskObservedTuple; observed_tuple_kind='pinned-index-declared-identity'; scope='official-sampling-only'; business_compatibility_admitted=$false; inputs_unchanged=$null; post_sample_inputs=$null; post_sample_check_utc=$null; post_sample_check_scope=$null; sample_usable_for_same_variant=$null; nav_requested=($Purpose -eq 'hall-navigation'); role_detail_completion_requested=($Purpose -eq 'role-detail-completion'); task_rewards_sampling_requested=($Purpose -eq 'task-rewards'); station_business_sampling_requested=($Purpose -eq 'station-business'); station_equipment_sampling_requested=($Purpose -eq 'station-equipment'); progression_rewards_sampling_requested=($Purpose -eq 'progression-rewards'); exp_refund_edge_sampling_requested=($Purpose -eq 'exp-refund-edge'); mainline_first_clear_sampling_requested=($Purpose -eq 'mainline-first-clear'); general_business_sampling_requested=($Purpose -eq 'general-business'); manual_password_login_allowed=$taskManualLoginAllowed; hall_observation_requested=($Purpose -in @('own-account-hall','hall-navigation','role-detail-completion','task-rewards','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin')); packet_capture_automatic=$false; account_data_imported=$false; created_utc=[DateTime]::UtcNow.ToString('o'); source_sha256=(Get-FileHash -LiteralPath $PSCommandPath -Algorithm SHA256).Hash.ToLowerInvariant(); source_inputs=$taskHashes; normal_official_profile=$true; raw_log_private=$true; laboratory_acceptance=$false; automatic_termination=$false; network_or_trust_changes=$false; client_started=$false }
if ($taskBattleSamplingRequested) { $taskRecord.battle_sampling_requested=$true; $taskRecord.loadout_battle_sampling_requested=($Purpose -eq 'loadout-battle'); $taskRecord.battle_challenges_sampling_requested=($Purpose -eq 'battle-challenges'); $taskRecord.battle_exploration_sampling_requested=($Purpose -eq 'battle-exploration'); $taskRecord.seizure_score_sampling_requested=($Purpose -eq 'seizure-score'); $taskRecord.battle_plan_name=$taskBattlePlanName; $taskRecord.battle_timeline_name=$taskBattleTimelineName; $taskRecord.battle_capture_name=$taskBattleCaptureName }
if ($Purpose -in @('hall-navigation','role-detail-completion','station-business','station-equipment','exp-refund-edge')) { $taskRecord.navigation_plan_sha256 = (Get-FileHash -LiteralPath $taskNavigationPlanPath -Algorithm SHA256).Hash.ToLowerInvariant() }
if ($Purpose -eq 'progression-rewards') { $taskRecord.progression_rewards_plan_sha256 = (Get-FileHash -LiteralPath $taskNavigationPlanPath -Algorithm SHA256).Hash.ToLowerInvariant(); $taskRecord.progression_rewards_timeline = 'progression-rewards-timeline.json' }
if ($Purpose -eq 'station-equipment') { $taskRecord.station_equipment_plan_sha256 = (Get-FileHash -LiteralPath $taskNavigationPlanPath -Algorithm SHA256).Hash.ToLowerInvariant(); $taskRecord.station_equipment_timeline = 'station-equipment-timeline.json' }
if ($taskBattleSamplingRequested) { $taskRecord.battle_sampling_plan_sha256 = (Get-FileHash -LiteralPath $taskNavigationPlanPath -Algorithm SHA256).Hash.ToLowerInvariant() }
if ($Purpose -eq 'mainline-first-clear') { $taskRecord.mainline_first_clear_plan_sha256 = (Get-FileHash -LiteralPath $taskNavigationPlanPath -Algorithm SHA256).Hash.ToLowerInvariant() }
if ($Purpose -eq 'general-business') { $taskRecord.general_business_plan_name=$taskGeneralBusinessPlanName; $taskRecord.general_business_timeline_name=$taskGeneralBusinessTimelineName; $taskRecord.general_business_capture_name=$taskGeneralBusinessCaptureName; $taskRecord.general_business_plan_sha256=(Get-FileHash -LiteralPath $taskNavigationPlanPath -Algorithm SHA256).Hash.ToLowerInvariant() }
if ($Purpose -eq 'task-rewards') { $taskRecord.task_rewards_plan_sha256 = (Get-FileHash -LiteralPath $taskRewardsPlanPath -Algorithm SHA256).Hash.ToLowerInvariant(); $taskRecord.task_rewards_timeline = 'task-rewards-timeline.json' }
if ($taskGapCompletionRequested) {
    $taskRecord.gap_completion_sampling_requested = ($Purpose -eq 'gap-completion')
    $taskRecord.gap_completion_relogin_sampling_requested = ($Purpose -eq 'gap-completion-relogin')
    $taskRecord.gap_completion_plan_name = $taskGapCompletionPlanName
    $taskRecord.gap_completion_timeline_name = $taskGapCompletionTimelineName
    $taskRecord.gap_completion_capture_name = $taskGapCompletionCaptureName
    $taskRecord.gap_completion_plan_sha256 = (Get-FileHash -LiteralPath $taskNavigationPlanPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $taskRecord.capture_interfaces = @($taskCaptureInterfacesValidated)
    $taskRecord.capture_duration_seconds = $taskCaptureDuration
    $taskRecord.capture_file = Join-Path $taskRun $taskGapCompletionCaptureName
    $taskRecord.packet_capture_automatic = ($taskCaptureInterfacesValidated.Count -gt 0)
    $taskRecord.wireshark_started = $false
    $taskRecord.capture_process_id = $null
    $taskRecord.capture_started_utc = $null
    $taskRecord.capture_header_verified = $false
}
if ($taskCanteenSamplingRequested) {
    $taskRecord.hall_observation_requested = $true
    $taskRecord.canteen_producers_sampling_requested = ($Purpose -eq 'canteen-producers')
    $taskRecord.canteen_producers_relogin_sampling_requested = ($Purpose -eq 'canteen-producers-relogin')
    $taskRecord.canteen_producers_plan_name = $taskCanteenPlanName
    $taskRecord.canteen_producers_timeline_name = $taskCanteenTimelineName
    $taskRecord.canteen_producers_capture_name = $taskCanteenCaptureName
    $taskRecord.canteen_producers_plan_sha256 = (Get-FileHash -LiteralPath $taskNavigationPlanPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $taskRecord.capture_interfaces = @($taskCaptureInterfacesValidated)
    $taskRecord.capture_duration_seconds = $taskCaptureDuration
    $taskRecord.capture_file = Join-Path $taskRun $taskCanteenCaptureName
    $taskRecord.packet_capture_automatic = ($taskCaptureInterfacesValidated.Count -gt 0)
    $taskRecord.wireshark_started = $false
    $taskRecord.capture_process_id = $null
    $taskRecord.capture_started_utc = $null
    $taskRecord.capture_header_verified = $false
}
if ($taskRemainingBusinessRequested) {
    $taskRecord.remaining_business_sampling_requested = ($Purpose -eq 'remaining-business')
    $taskRecord.remaining_business_relogin_sampling_requested = ($Purpose -eq 'remaining-business-relogin')
    $taskRecord.remaining_business_plan_name = $taskRemainingPlanName
    $taskRecord.remaining_business_timeline_name = $taskRemainingTimelineName
    $taskRecord.remaining_business_capture_name = $taskRemainingCaptureName
    $taskRecord.remaining_business_plan_sha256 = (Get-FileHash -LiteralPath $taskNavigationPlanPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $taskRecord.capture_interfaces = @($taskCaptureInterfacesValidated)
    $taskRecord.capture_duration_seconds = $taskCaptureDuration
    $taskRecord.capture_file = Join-Path $taskRun $taskRemainingCaptureName
    $taskRecord.packet_capture_automatic = ($taskCaptureInterfacesValidated.Count -gt 0)
    $taskRecord.wireshark_started = $false
    $taskRecord.capture_process_id = $null
    $taskRecord.capture_started_utc = $null
    $taskRecord.capture_header_verified = $false
}
$taskRecordPath = Join-Path $taskRun 'capture.json'
[IO.File]::WriteAllText($taskRecordPath, ($taskRecord | ConvertTo-Json -Depth 8), (New-Object Text.UTF8Encoding($false)))
$taskSourceCopy = Join-Path $taskRun 'sampler-source.ps1'
Copy-Item -LiteralPath $PSCommandPath -Destination $taskSourceCopy
if ((Get-FileHash -LiteralPath $taskSourceCopy -Algorithm SHA256).Hash.ToLowerInvariant() -ne $taskRecord.source_sha256) { throw 'Sampling source snapshot mismatch.' }
if ($PrepareOnly) {
    Write-Output ('Prepared private directory: ' + $taskRun)
    Write-Output 'Preparation verified. Client was not started.'
    exit 0
}
if ($taskAutomaticCaptureRequested -and $taskCaptureInterfacesValidated.Count -gt 0) {
    $taskCaptureFile = Join-Path $taskRun $taskAutomaticCaptureName
    if (Test-Path -LiteralPath $taskCaptureFile) { throw 'New private capture file required.' }
    Write-Output ('Starting Wireshark on the validated interfaces. Npcap may show a UAC prompt; confirm it manually. The client waits for PCAPNG header verification. Wireshark will stop capture automatically after ' + $taskCaptureDuration + ' seconds.')
    $taskCaptureArgumentVector = @()
    if ($taskRemainingBusinessRequested -or $taskCanteenSamplingRequested) { $taskCaptureArgumentVector += @('-o','capture.real_time_update:FALSE') }
    foreach ($taskCaptureInterface in $taskCaptureInterfacesValidated) { $taskCaptureArgumentVector += @('-i',$taskCaptureInterface) }
    $taskCaptureArgumentVector += @('-k','-w',$taskCaptureFile,'-a',('duration:' + $taskCaptureDuration))
    $taskCaptureStart = New-Object Diagnostics.ProcessStartInfo
    $taskCaptureStart.FileName = $taskCaptureGuiPath
    $taskCaptureStart.WorkingDirectory = Split-Path -Parent $taskCaptureGuiPath
    $taskCaptureStart.UseShellExecute = $false
    $taskCaptureStart.CreateNoWindow = $false
    $taskCaptureStart.WindowStyle = [Diagnostics.ProcessWindowStyle]::Normal
    $taskCaptureStart.Arguments = (($taskCaptureArgumentVector | ForEach-Object { Quote-TaskWindowsArgument -Argument $_ }) -join ' ')
    $taskCaptureProcess = [Diagnostics.Process]::Start($taskCaptureStart)
    if ($null -eq $taskCaptureProcess) { throw 'Wireshark did not return a process handle.' }
    $taskRecord.wireshark_started = $true
    $taskRecord.capture_process_id = $taskCaptureProcess.Id
    $taskRecord.capture_started_utc = [DateTime]::UtcNow.ToString('o')
    $taskRecord.capture_arguments = $taskCaptureArgumentVector
    $taskRecord.capture_verification = 'pending'
    [IO.File]::WriteAllText($taskRecordPath, ($taskRecord | ConvertTo-Json -Depth 10), (New-Object Text.UTF8Encoding($false)))
    $taskCaptureVerified = $false
    $taskCaptureDeadline = [DateTime]::UtcNow.AddSeconds(120)
    while ([DateTime]::UtcNow -lt $taskCaptureDeadline) {
        $taskCaptureProcess.Refresh()
        if ($taskCaptureProcess.HasExited) { break }
        if (Test-Path -LiteralPath $taskCaptureFile -PathType Leaf) {
            $taskCaptureStream = $null
            try {
                $taskCaptureStream = New-Object IO.FileStream($taskCaptureFile,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::ReadWrite)
                $taskCaptureHeader = New-Object byte[] 4
                $taskCaptureBytesRead = $taskCaptureStream.Read($taskCaptureHeader,0,4)
                if ($taskCaptureBytesRead -eq 4 -and [BitConverter]::ToString($taskCaptureHeader) -ceq '0A-0D-0D-0A') { $taskCaptureVerified = $true; break }
            } catch { }
            finally { if ($null -ne $taskCaptureStream) { $taskCaptureStream.Dispose() } }
        }
        Start-Sleep -Milliseconds 200
    }
    $taskCaptureProcess.Refresh()
    if (-not $taskCaptureVerified -or $taskCaptureProcess.HasExited) {
        $taskRecord.capture_header_verified = $false
        $taskRecord.capture_verification = 'failed-before-client-start'
        $taskRecord.capture_verification_utc = [DateTime]::UtcNow.ToString('o')
        [IO.File]::WriteAllText($taskRecordPath, ($taskRecord | ConvertTo-Json -Depth 10), (New-Object Text.UTF8Encoding($false)))
        $taskCaptureProcess.Dispose()
        throw ('Wireshark capture did not produce a PCAPNG section header while its new process remained alive. The client was not started. Run: ' + $taskRun)
    }
    $taskRecord.capture_header_verified = $true
    $taskRecord.capture_verification = 'pcapng-section-header-and-new-process-alive'
    $taskRecord.capture_verification_utc = [DateTime]::UtcNow.ToString('o')
    [IO.File]::WriteAllText($taskRecordPath, ($taskRecord | ConvertTo-Json -Depth 10), (New-Object Text.UTF8Encoding($false)))
    $taskCaptureProcess.Dispose()
}
$taskStart = New-Object Diagnostics.ProcessStartInfo
$taskStart.FileName = $taskExecutable
$taskStart.WorkingDirectory = Split-Path -Parent $taskExecutable
$taskStart.UseShellExecute = $false
$taskStart.Arguments = '-logFile "' + (Join-Path $taskRun 'Player.log') + '"'
$taskProcess = [Diagnostics.Process]::Start($taskStart)
try {
    $taskRecord.client_started = $true
    $taskRecord.observational_pid = $taskProcess.Id
    [IO.File]::WriteAllText($taskRecordPath, ($taskRecord | ConvertTo-Json -Depth 8), (New-Object Text.UTF8Encoding($false)))
} finally { $taskProcess.Dispose() }
Write-Output ('Run directory: ' + $taskRun)
if ($Purpose -eq 'own-account-hall') {
    Write-Output 'Wireshark capture must already be running on the active network interface, with no capture filter.'
    Write-Output 'Use YOUR intended existing account. If a different account is restored, switch through the normal official account menu.'
    Write-Output 'Enter the target server and wait at the fully visible main hall for 30 seconds. Do not start battles or claim rewards.'
    Write-Output 'Close the client normally, stop the capture, and save it as own-account-hall.pcapng in this Run directory.'
    Write-Output 'Return the Run directory and whether the correct account reached the hall. This sample has not been imported.'
} elseif ($Purpose -in @('hall-navigation','role-detail-completion','station-business','station-equipment','progression-rewards','exp-refund-edge','loadout-battle','battle-challenges','battle-exploration','seizure-score','mainline-first-clear','general-business','gap-completion','gap-completion-relogin','remaining-business','remaining-business-relogin','canteen-producers','canteen-producers-relogin')) {
    $taskTimelineName = if ($taskBattleSamplingRequested) { $taskBattleTimelineName } elseif ($taskRemainingBusinessRequested) { $taskRemainingTimelineName } elseif ($taskCanteenSamplingRequested) { $taskCanteenTimelineName } elseif ($taskGapCompletionRequested) { $taskGapCompletionTimelineName } elseif ($Purpose -eq 'general-business') { $taskGeneralBusinessTimelineName } elseif ($Purpose -eq 'station-business') { 'station-business-timeline.json' } elseif ($Purpose -eq 'station-equipment') { 'station-equipment-timeline.json' } elseif ($Purpose -eq 'progression-rewards') { 'progression-rewards-timeline.json' } elseif ($Purpose -eq 'exp-refund-edge') { 'exp-refund-edge-timeline.json' } else { 'navigation-timeline.json' }
    $taskTimelinePath = Join-Path $taskRun $taskTimelineName
    $taskMarkers = @()
    [IO.File]::WriteAllText($taskTimelinePath, (ConvertTo-TaskNavigationTimelineJson -Markers $taskMarkers -Purpose $Purpose), (New-Object Text.UTF8Encoding($false)))
    if ($taskAutomaticCaptureRequested -and $taskCaptureInterfacesValidated.Count -gt 0) {
        Write-Output ('Wireshark is capturing with no capture filter on: ' + ($taskCaptureInterfacesValidated -join ', '))
        Write-Output ('Verified capture file: ' + (Join-Path $taskRun $taskAutomaticCaptureName))
    } else { Write-Output 'Wireshark should already be capturing on the active network interface, with no capture filter.' }
    if ($taskBattleSamplingRequested -and $Purpose -eq 'mainline-first-clear') { Write-Output 'Every battle, sweep, or reward may change your official account. Enter only marks the current step; it does not mean every protocol was captured. Enter s only when a step is unavailable; q stops this sample and saves an aborted marker.'; Write-Output 'This sample covers only the listed mainline, gold, material, Sigil, and daily/weekly battle-task actions; do not mass farm. You may replenish stamina through normal in-game options at your discretion and must record what you used. Replenishment is not automated and no payment is requested. Do not buy attempts or tickets, revive, draw, spend rare materials, enter multiplayer or guild modes, download a large resource package, or make unrelated purchases.' }
    elseif ($taskBattleSamplingRequested) { Write-Output 'Every configuration change, battle, or reward may change your official account. Press Enter only marks the current step; it does not mean every protocol was captured. Enter s to skip any unavailable or unwanted step. If you stop with q, restore temporary settings first when safe; q saves an aborted marker.'; Write-Output 'Do not buy stamina, attempts, tickets, revives, or resources; do not draw, spend rare items, enter multiplayer or guild modes, or download a large resource package. If attempts or stamina are insufficient, enter s.' }
    if ($Purpose -eq 'general-business') { Write-Output 'Each Enter marks one completed step; enter s to skip unavailable or unwanted steps, or q to abort and save the timeline. Actions affect your official account and are not imported into the lab. Use only ordinary resources already owned; do not pay, buy rare materials, draw, or reset long-term progress.' }
    if ($taskCanteenSamplingRequested) { Write-Output 'Each Enter records an operation interval only; it does not prove protocol success. Press s for unavailable steps or steps that root has not coordinated. The relogin plan is read-only. Do not use coupons, enter stages or battles, draw, or perform actions outside this canteen plan.' }
    if ($Purpose -eq 'station-business') { Write-Output 'For station-finish, note in your return message whether the one-click claim was used. The sampler records step status and UTC boundaries only.' }
    if ($Purpose -eq 'station-equipment') { Write-Output 'Optional actions spend only ordinary materials already owned. Do not buy, farm, use rare materials, or perform forbidden equipment or companion actions. Enter s for any unavailable or unwanted action.' }
    if ($Purpose -eq 'progression-rewards') { Write-Output 'Any upgrade or reward claim takes effect on your official account. Optional actions use only one ordinary item already owned; do not buy, draw, or spend rare materials. Enter s for any unavailable or unwanted action.' }
    if ($Purpose -eq 'exp-refund-edge') { Write-Output 'This action spends ordinary EXP items on your official account. The candidate Whiteze ID 1012 baseline is inferred from a prior success ACK/client callback and has not been verified by a captured 14009. Proceed only if the live level 20, current EXP 0, breakthrough 1, cap 30 state matches exactly. If it differs or is uncertain, skip the upgrade, finish the capture, and report the observed state; do not guess or retry.' }
    foreach ($taskStep in $taskSelectedPlan) {
        $taskStepStart = [DateTime]::UtcNow.ToString('o')
        $taskMarkers += New-TaskNavigationMarker -StepCode $taskStep.stepcode -StartUtc $taskStepStart -EndUtc $null -Status 'aborted' -Purpose $Purpose
        [IO.File]::WriteAllText($taskTimelinePath, (ConvertTo-TaskNavigationTimelineJson -Markers $taskMarkers -Purpose $Purpose), (New-Object Text.UTF8Encoding($false)))
        Write-Output ('Started step: ' + $taskStep.stepcode)
        Write-Output $taskStep.instruction
        while ($true) {
            $taskResponse = Read-Host 'Press Enter when done, s to skip, q to stop this sample'
            try { $taskStepStatus = ConvertTo-TaskNavigationResponseStatus -Response $taskResponse; break }
            catch { Write-Output 'Invalid response. Enter, s, or q required.' }
        }
        $taskStepEnd = [DateTime]::UtcNow.ToString('o')
        $taskMarkers[$taskMarkers.Count - 1] = New-TaskNavigationMarker -StepCode $taskStep.stepcode -StartUtc $taskStepStart -EndUtc $taskStepEnd -Status $taskStepStatus -Purpose $Purpose
        [IO.File]::WriteAllText($taskTimelinePath, (ConvertTo-TaskNavigationTimelineJson -Markers $taskMarkers -Purpose $Purpose), (New-Object Text.UTF8Encoding($false)))
        Write-Output ('Ended step: ' + $taskStep.stepcode + ' [' + $taskStepStatus + ']')
        if ($taskStepStatus -eq 'aborted') { break }
    }
    Write-Output ('Run directory: ' + $taskRun)
    $taskCaptureName = if ($taskBattleSamplingRequested) { $taskBattleCaptureName } elseif ($taskRemainingBusinessRequested) { $taskRemainingCaptureName } elseif ($taskCanteenSamplingRequested) { $taskCanteenCaptureName } elseif ($taskGapCompletionRequested) { $taskGapCompletionCaptureName } elseif ($Purpose -eq 'general-business') { $taskGeneralBusinessCaptureName } elseif ($Purpose -eq 'role-detail-completion') { 'role-detail-completion.pcapng' } elseif ($Purpose -eq 'station-business') { 'station-business.pcapng' } elseif ($Purpose -eq 'station-equipment') { 'station-equipment.pcapng' } elseif ($Purpose -eq 'progression-rewards') { 'progression-rewards.pcapng' } elseif ($Purpose -eq 'exp-refund-edge') { 'exp-refund-edge.pcapng' } else { 'hall-navigation.pcapng' }
    if ($taskAutomaticCaptureRequested -and $taskCaptureInterfacesValidated.Count -gt 0) { Write-Output ('Close the client normally, wait 5 seconds, then stop capture manually if it is still running and save ' + $taskCaptureName + '. Wireshark auto-stops capture after ' + $taskCaptureDuration + ' seconds; it leaves the GUI and client process alone.') }
    else { Write-Output ('Stop Wireshark manually and save the capture as ' + $taskCaptureName + ' in the Run directory. Close the client normally; this sampler will not terminate it.') }
    Write-Output ('Return Run directory: ' + $taskRun)
    Write-Output ('Capture path: ' + (Join-Path $taskRun $taskCaptureName))
} elseif ($Purpose -eq 'task-rewards') {
    $taskRewardsMarkers = @()
    [IO.File]::WriteAllText($taskRewardsTimelinePath, (ConvertTo-TaskRewardsTimelineJson -Markers $taskRewardsMarkers), (New-Object Text.UTF8Encoding($false)))
    Write-Output 'Wireshark must already be capturing on the active interface with no capture filter. Save its capture manually as task-rewards.pcapng in this Run directory.'
    Write-Output 'Every claim changes your official account. Do not buy, spend items or stamina, or farm progress. Enter s whenever an optional action is unavailable or unwanted.'
    foreach ($taskStep in $taskRewardsPlan) {
        $taskStepStart = [DateTime]::UtcNow.ToString('o')
        $taskRewardsMarkers += New-TaskRewardsMarker -StepCode $taskStep.stepcode -StartUtc $taskStepStart -EndUtc $null -Status 'aborted'
        [IO.File]::WriteAllText($taskRewardsTimelinePath, (ConvertTo-TaskRewardsTimelineJson -Markers $taskRewardsMarkers), (New-Object Text.UTF8Encoding($false)))
        Write-Output ('Started step: ' + $taskStep.stepcode)
        Write-Output $taskStep.instruction
        while ($true) {
            $taskResponse = Read-Host 'Press Enter when done, s to skip, q to stop this sample'
            try { $taskStepStatus = ConvertTo-TaskNavigationResponseStatus -Response $taskResponse; break }
            catch { Write-Output 'Invalid response. Enter, s, or q required.' }
        }
        $taskStepEnd = [DateTime]::UtcNow.ToString('o')
        $taskRewardsMarkers[$taskRewardsMarkers.Count - 1] = New-TaskRewardsMarker -StepCode $taskStep.stepcode -StartUtc $taskStepStart -EndUtc $taskStepEnd -Status $taskStepStatus
        [IO.File]::WriteAllText($taskRewardsTimelinePath, (ConvertTo-TaskRewardsTimelineJson -Markers $taskRewardsMarkers), (New-Object Text.UTF8Encoding($false)))
        Write-Output ('Ended step: ' + $taskStep.stepcode + ' [' + $taskStepStatus + ']')
        if ($taskStepStatus -eq 'aborted') { break }
    }
    Write-Output ('Run directory: ' + $taskRun)
    Write-Output 'Stop Wireshark manually, save task-rewards.pcapng in this Run directory, and close the client normally. The sampler will not terminate it.'
    Write-Output ('Capture path: ' + (Join-Path $taskRun 'task-rewards.pcapng'))
} elseif ($Purpose -eq 'password-captcha') {
    Write-Output 'Use the normal client account menu to sign out or switch account, then PASSWORD login once with your normal account. Do not use the lab test inputs here.'
    Write-Output 'Complete the normal captcha if displayed. Stop at the title/login screen after login and close normally; if the hall appears automatically, close without game actions.'
    Write-Output 'Keep raw Player.log and any optional capture in this private run directory. Return only the Run directory and observed result.'
} else {
    Write-Output 'Wait for initialization to complete; close the client normally at the login/title screen. Do not enter an account or perform game actions.'
}
$taskPostInputSnapshot = Get-TaskClientInputSnapshot -ClientRoot $taskClientRoot -RelativePaths $taskInputPaths
$taskInputsUnchanged = $taskPostInputSnapshot.complete -and (Test-TaskInputsUnchanged -Expected $taskHashes -Observed $taskPostInputSnapshot.hashes)
$taskRecord.inputs_unchanged = [bool]$taskInputsUnchanged
$taskRecord.post_sample_inputs = $taskPostInputSnapshot.hashes
$taskRecord.post_sample_input_errors = $taskPostInputSnapshot.errors
$taskRecord.post_sample_check_utc = [DateTime]::UtcNow.ToString('o')
$taskRecord.post_sample_check_scope = 'script-return'
$taskRecord.sample_usable_for_same_variant = [bool]$taskInputsUnchanged
[IO.File]::WriteAllText($taskRecordPath, ($taskRecord | ConvertTo-Json -Depth 10), (New-Object Text.UTF8Encoding($false)))
if (-not $taskInputsUnchanged) { Write-Output 'Client inputs changed or could not be re-read during sampling. This sample is not usable for the launch variant.' }
Write-Output 'Existing official profile may automatically restore its normal account. No account state is copied into the lab.'
