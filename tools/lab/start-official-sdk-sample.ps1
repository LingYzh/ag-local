param(
    [ValidateSet('Preview','Capture')][string]$Mode = 'Preview',
    [ValidateSet('startup','password-captcha','own-account-hall','hall-navigation','role-detail-completion')][string]$Purpose = 'startup',
    [switch]$PrepareOnly
)

# ASCII source for Windows PowerShell 5.1. Capture is a user-operated official run.
$ErrorActionPreference = 'Stop'
$taskManualLoginAllowed = $Purpose -in @('password-captcha','own-account-hall','hall-navigation','role-detail-completion')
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
if ((Get-FileHash -LiteralPath $taskExecutable -Algorithm SHA256).Hash.ToLowerInvariant() -ne '99a8b1f556afbe881025ba8c771ad6b2680984130232639c137f428918673524') { throw 'Original executable hash mismatch.' }
$taskExisting = @(Get-CimInstance Win32_Process -Filter "Name='AetherGazer.exe'" | Where-Object { $_.ExecutablePath -eq $taskExecutable })
if ($taskExisting.Count -ne 0) { throw 'Original client is already running; close it normally before sampling.' }
$taskHashes = @{}
$taskExpected = @{
    'AetherGazer.exe'='99a8b1f556afbe881025ba8c771ad6b2680984130232639c137f428918673524'
    'GameAssembly.dll'='03000ddd89ead039434ec71058d03434d9b69f79e654f91633ad4eaf7e6446e7'
    'UnityPlayer.dll'='5e539ba2b9ec9832b7a1ab4c25933a1471af698fef15b5aadf7cdffd906d0129'
    'AetherGazer_Data\il2cpp_data\Metadata\global-metadata.dat'='66167ebe4a1d57df7f4ed1241c51bfe63c128eb8b5bac9a70c6d06c0d92c5c5d'
    'AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys'='d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019'
}
function Get-TaskHallNavigationPlan([ValidateSet('hall-navigation','role-detail-completion')][string]$Purpose = 'hall-navigation') {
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
function ConvertTo-TaskNavigationResponseStatus([string]$Response) {
    if ([string]::IsNullOrWhiteSpace($Response)) { return 'done' }
    if ($Response -ceq 's') { return 'skipped' }
    if ($Response -ceq 'q') { return 'aborted' }
    throw 'Enter, s, or q required.'
}
function New-TaskNavigationMarker([string]$StepCode, [string]$StartUtc, [AllowNull()][object]$EndUtc, [ValidateSet('done','skipped','aborted')][string]$Status, [ValidateSet('hall-navigation','role-detail-completion')][string]$Purpose = 'hall-navigation') {
    $validCodes = @((Get-TaskHallNavigationPlan -Purpose $Purpose | ForEach-Object { $_.stepcode }))
    if ($StepCode -notin $validCodes) { throw 'Unknown navigation step.' }
    $startValue = [DateTimeOffset]::MinValue
    if (-not [DateTimeOffset]::TryParse($StartUtc, [ref]$startValue) -or $startValue.Offset -ne [TimeSpan]::Zero) { throw 'Invalid UTC start time.' }
    if ($null -ne $EndUtc) {
        $endValue = [DateTimeOffset]::MinValue
        if (-not [DateTimeOffset]::TryParse([string]$EndUtc, [ref]$endValue) -or $endValue.Offset -ne [TimeSpan]::Zero -or $endValue -lt $startValue) { throw 'Invalid UTC end time.' }
    } elseif ($Status -ne 'aborted') { throw 'Only an incomplete aborted marker may omit end time.' }
    [pscustomobject][ordered]@{ stepcode=$StepCode; start_utc=$StartUtc; end_utc=$(if ($null -eq $EndUtc) { $null } else { [string]$EndUtc }); status=$Status }
}
function ConvertTo-TaskNavigationTimelineJson([object[]]$Markers, [ValidateSet('hall-navigation','role-detail-completion')][string]$Purpose = 'hall-navigation') {
    $plan = @(Get-TaskHallNavigationPlan -Purpose $Purpose | ForEach-Object { $_.stepcode })
    if ($Markers.Count -gt $plan.Count) { throw 'Too many navigation markers.' }
    if ($Markers.Count -eq 0) { return '[]' }
    $expectedIndex = 0
    $wasAborted = $false
    $previousEnd = [DateTimeOffset]::MinValue
    foreach ($marker in $Markers) {
        if ($wasAborted -or $marker.stepcode -ne $plan[$expectedIndex]) { throw 'Navigation marker order mismatch.' }
        $validated = New-TaskNavigationMarker -StepCode $marker.stepcode -StartUtc $marker.start_utc -EndUtc $marker.end_utc -Status $marker.status -Purpose $Purpose
        if (($marker.PSObject.Properties.Name -join ',') -ne 'stepcode,start_utc,end_utc,status') { throw 'Navigation marker fields mismatch.' }
        $markerStart = [DateTimeOffset]::Parse($validated.start_utc)
        if ($markerStart -lt $previousEnd) { throw 'Navigation timestamps are out of order.' }
        if ($null -ne $validated.end_utc) { $previousEnd = [DateTimeOffset]::Parse($validated.end_utc) }
        if ($validated.status -eq 'aborted') { $wasAborted = $true }
        $expectedIndex++
    }
    ConvertTo-Json -InputObject @($Markers) -Depth 4
}
foreach ($taskRelative in @('AetherGazer.exe','GameAssembly.dll','UnityPlayer.dll','AetherGazer_Data\il2cpp_data\Metadata\global-metadata.dat','AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys')) {
    $taskPath = Join-Path (Split-Path -Parent $taskExecutable) $taskRelative
    Assert-TaskPlainPath $taskPath
    $taskHashes[$taskRelative] = (Get-FileHash -LiteralPath $taskPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($taskHashes[$taskRelative] -ne $taskExpected[$taskRelative]) { throw 'Current client critical input mismatch.' }
}
if ($Mode -eq 'Preview') {
    [pscustomobject]@{ mode='Preview'; purpose=$Purpose; nav_requested=($Purpose -eq 'hall-navigation'); role_detail_completion_requested=($Purpose -eq 'role-detail-completion'); manual_password_login_allowed=$taskManualLoginAllowed; hall_observation_requested=($Purpose -in @('own-account-hall','hall-navigation','role-detail-completion')); packet_capture_automatic=$false; client_started=$false; interactive=$false; executable=$taskExecutable; arguments='-logFile <new private run>/Player.log'; normal_official_profile=$true; network_or_trust_changes=$false; automatic_termination=$false } | ConvertTo-Json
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
if ($Purpose -in @('hall-navigation','role-detail-completion')) {
    $taskNavigationPlanPath = Join-Path $taskRun 'navigation-plan.json'
    $taskSelectedPlan = @(Get-TaskHallNavigationPlan -Purpose $Purpose)
    [IO.File]::WriteAllText($taskNavigationPlanPath, (ConvertTo-Json -InputObject $taskSelectedPlan -Depth 4), (New-Object Text.UTF8Encoding($false)))
}
$taskRecord = @{ format_version=1; mode='official_sdk_sample'; purpose=$Purpose; nav_requested=($Purpose -eq 'hall-navigation'); role_detail_completion_requested=($Purpose -eq 'role-detail-completion'); manual_password_login_allowed=$taskManualLoginAllowed; hall_observation_requested=($Purpose -in @('own-account-hall','hall-navigation','role-detail-completion')); packet_capture_automatic=$false; account_data_imported=$false; created_utc=[DateTime]::UtcNow.ToString('o'); source_sha256=(Get-FileHash -LiteralPath $PSCommandPath -Algorithm SHA256).Hash.ToLowerInvariant(); source_inputs=$taskHashes; normal_official_profile=$true; raw_log_private=$true; laboratory_acceptance=$false; automatic_termination=$false; network_or_trust_changes=$false; client_started=$false }
if ($Purpose -in @('hall-navigation','role-detail-completion')) { $taskRecord.navigation_plan_sha256 = (Get-FileHash -LiteralPath $taskNavigationPlanPath -Algorithm SHA256).Hash.ToLowerInvariant() }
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
} elseif ($Purpose -in @('hall-navigation','role-detail-completion')) {
    $taskTimelinePath = Join-Path $taskRun 'navigation-timeline.json'
    $taskMarkers = @()
    [IO.File]::WriteAllText($taskTimelinePath, (ConvertTo-TaskNavigationTimelineJson -Markers $taskMarkers -Purpose $Purpose), (New-Object Text.UTF8Encoding($false)))
    Write-Output 'Wireshark should already be capturing on the active network interface, with no capture filter.'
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
    $taskCaptureName = if ($Purpose -eq 'role-detail-completion') { 'role-detail-completion.pcapng' } else { 'hall-navigation.pcapng' }
    Write-Output ('Stop Wireshark manually and save the capture as ' + $taskCaptureName + ' in the Run directory. Close the client normally; this sampler will not terminate it.')
    Write-Output ('Return Run directory: ' + $taskRun)
    Write-Output ('Capture path: ' + (Join-Path $taskRun $taskCaptureName))
} elseif ($Purpose -eq 'password-captcha') {
    Write-Output 'Use the normal client account menu to sign out or switch account, then PASSWORD login once with your normal account. Do not use the lab test inputs here.'
    Write-Output 'Complete the normal captcha if displayed. Stop at the title/login screen after login and close normally; if the hall appears automatically, close without game actions.'
    Write-Output 'Keep raw Player.log and any optional capture in this private run directory. Return only the Run directory and observed result.'
} else {
    Write-Output 'Wait for initialization to complete; close the client normally at the login/title screen. Do not enter an account or perform game actions.'
}
Write-Output 'Existing official profile may automatically restore its normal account. No account state is copied into the lab.'
