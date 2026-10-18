param(
    [ValidateSet('ResourcesObserve')][string]$Mode = 'ResourcesObserve',
    [switch]$Child,
    [string]$RunId
)

# ASCII source. User enters only the new lab credential in the parent console.
$ErrorActionPreference = 'Stop'
$taskShell = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
$taskScript = 'D:\ag-local\tools\lab\start-client-resources-observation.ps1'
$taskRoot = 'D:\ag-local-lab'
function Assert-TaskRoutePlan {
    param($Plan, [ValidateSet('tls-resources')][string]$ExpectedMode = 'tls-resources')
    $expected = @('format_version','tuple','address','port','instance_id','manifest_sha256','prior_run_id','prior_summary_sha256',
        'probe_mode','certificate_thumbprint','certificate_der_sha256','trust_ownership_sha256','base_response_sha256','trust_tool_sha256',
        'open_certificate_thumbprint','open_certificate_der_sha256','open_trust_ownership_sha256','open_trust_tool_sha256',
        'update_response_sha256','resource_index_sha256')
    if (@(Compare-Object ($expected | Sort-Object) (@($Plan.PSObject.Properties.Name) | Sort-Object)).Count -ne 0 -or
        ($Plan.format_version -isnot [int] -and $Plan.format_version -isnot [long]) -or $Plan.format_version -ne 1 -or $Plan.address -ne '127.0.0.1' -or
        $Plan.probe_mode -ne $ExpectedMode -or
        ($Plan.port -isnot [int] -and $Plan.port -isnot [long]) -or $Plan.port -lt 1024 -or $Plan.port -gt 65535 -or
        $Plan.instance_id -notmatch '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' -or
        $Plan.prior_run_id -ne '4a1f56a5-39c5-4ce6-abb0-e6a3482d6e28' -or
        @(Compare-Object (@('app','resource','version') | Sort-Object) (@($Plan.tuple.PSObject.Properties.Name) | Sort-Object)).Count -ne 0 -or
        ($Plan.tuple.app -isnot [int] -and $Plan.tuple.app -isnot [long]) -or ($Plan.tuple.resource -isnot [int] -and $Plan.tuple.resource -isnot [long]) -or $Plan.tuple.version -isnot [string] -or
        $Plan.tuple.app -ne 307 -or $Plan.tuple.resource -ne 321 -or $Plan.tuple.version -ne '5.3.1') { throw 'Invalid startup phase plan.' }
    foreach ($name in @('manifest_sha256','prior_summary_sha256','trust_ownership_sha256','trust_tool_sha256',
        'open_trust_ownership_sha256','open_trust_tool_sha256')) {
        if ($Plan.$name -isnot [string] -or $Plan.$name -cnotmatch '^[0-9a-f]{64}$') { throw 'Invalid startup binding hash.' }
    }
    $pins = @{
        certificate_thumbprint='B3D4A7023FDF454E7261EE4420EF96CB69597D9C';
        certificate_der_sha256='963f076f38e90d52d01f4970b5af4f6f048a0ac76d1303463976ca171735aa78';
        base_response_sha256='5b196d306d21eea522611864434960fdf1f954008b09260fe748bfd1ebd5130b';
        open_certificate_thumbprint='ECF960484B1E2AC14EA7F9E246C3CCB0BC0A87F6';
        open_certificate_der_sha256='05d8e56f851b47070f0b6c14f30e78b2843c66f5b9c24951353f8744d6aecdea';
        update_response_sha256='39854c9575744de564785f4602ebb447b47934b97a7e621fabd0c27c80b45516';
        resource_index_sha256='35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda'
    }
    foreach ($name in $pins.Keys) { if ($Plan.$name -isnot [string] -or $Plan.$name -cne $pins[$name]) { throw 'Startup artifact identity mismatch.' } }
}
function Get-TaskRouteHealth {
    param($Plan, [ValidateSet('tls-resources')][string]$ExpectedMode = 'tls-resources')
    Assert-TaskRoutePlan $Plan $ExpectedMode
    # Explicitly bypass inherited system/user proxies for this loopback check.
    $request = [Net.HttpWebRequest]::Create(('http://127.0.0.1:' + $Plan.port + '/__ag_local_probe/status'))
    $request.Proxy = $null
    $request.Timeout = 5000
    $request.ReadWriteTimeout = 5000
    $request.AllowAutoRedirect = $false
    $request.Headers.Add('X-AGLocal-Instance', $Plan.instance_id)
    $response = $request.GetResponse()
    try {
        $stream = $response.GetResponseStream()
        $buffer = New-Object byte[] 4097
        $offset = 0
        while ($offset -lt $buffer.Length) {
            $count = $stream.Read($buffer, $offset, $buffer.Length - $offset)
            if ($count -eq 0) { break }
            $offset += $count
        }
        if ($offset -gt 4096) { throw 'Health response exceeds limit.' }
        $health = [Text.Encoding]::UTF8.GetString($buffer, 0, $offset) | ConvertFrom-Json
    } finally { $response.Dispose() }
    if ($health.instance -ne $Plan.instance_id -or $health.manifest_sha256 -ne $Plan.manifest_sha256 -or
        $health.mode -ne $ExpectedMode -or $health.sdk_passed -isnot [bool] -or $health.sdk_passed -ne $false -or $health.hall_passed -isnot [bool] -or $health.hall_passed -ne $false -or $health.business_passed -isnot [bool] -or $health.business_passed -ne $false -or $health.business_acceptance -isnot [bool] -or $health.business_acceptance -ne $false) {
        throw 'SDK probe service identity mismatch.'
    }
    return $health
}
function Get-TaskProtectedInputs {
    return @(
        @{Path='AetherGazer_Data\StreamingAssets\Windows\assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes';SHA='35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda'},
        @{Path='GameAssembly.dll';SHA='03000ddd89ead039434ec71058d03434d9b69f79e654f91633ad4eaf7e6446e7'},
        @{Path='UnityPlayer.dll';SHA='5e539ba2b9ec9832b7a1ab4c25933a1471af698fef15b5aadf7cdffd906d0129'},
        @{Path='AetherGazer_Data\il2cpp_data\Metadata\global-metadata.dat';SHA='66167ebe4a1d57df7f4ed1241c51bfe63c128eb8b5bac9a70c6d06c0d92c5c5d'},
        @{Path='AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys';SHA='d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019'}
    )
}
function Assert-TaskResourcesStaticBindings {
    param($Plan)
    Assert-TaskRoutePlan $Plan
    $summaryPath = 'D:\ag-local\docs\refactor\validation\h04-h06\client-observation-04.json'
    if ((Get-FileHash -LiteralPath $summaryPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Plan.prior_summary_sha256) { throw 'Prior observation summary changed.' }
    $summary = Get-Content -LiteralPath $summaryPath -Raw | ConvertFrom-Json
    if ($summary.run_id -ne $Plan.prior_run_id -or
        $summary.status -ne 'sdk_initialization_completed_resource_index_download_blocked' -or
        $summary.acceptance.sdk_passed -ne $false -or $summary.acceptance.base_configuration_accepted -ne $true -or
        $summary.acceptance.sdk_initialization_completed -ne $true -or $summary.ownership.tested_profile_matches_prior_verification -ne $true -or
        $summary.probe_binding.base_response_sha256 -ne $Plan.base_response_sha256) { throw 'Owned prior resource boundary required.' }
    $priorRoot = Join-Path 'D:\ag-local-lab\logs\5.3.1-307-321' $Plan.prior_run_id
    $records = @($summary.input_records | Where-Object { $_.name -in @('profile-probe.json','helper-status.json','client-observation.json') })
    if ($records.Count -ne 3 -or
        @(Compare-Object (@('profile-probe.json','helper-status.json','client-observation.json') | Sort-Object) (@($records.name) | Sort-Object)).Count -ne 0) { throw 'Exact prior records required.' }
    foreach ($record in $records) {
        if ((Get-FileHash -LiteralPath (Join-Path $priorRoot $record.name) -Algorithm SHA256).Hash.ToLowerInvariant() -ne $record.sha256) { throw 'Prior record changed.' }
    }
    $bindings = @(
        @{Path='D:\ag-local-lab\data\5.3.1-307-321\tls-base-20261012-b\trust-ownership.json';Hash=$Plan.trust_ownership_sha256},
        @{Path='D:\ag-local\tools\lab\client-certificate-trust.ps1';Hash=$Plan.trust_tool_sha256},
        @{Path='D:\ag-local-lab\data\5.3.1-307-321\tls-startup-20261012-c\trust-ownership.json';Hash=$Plan.open_trust_ownership_sha256},
        @{Path='D:\ag-local\tools\lab\client-startup-certificate-trust.ps1';Hash=$Plan.open_trust_tool_sha256}
    )
    foreach ($binding in $bindings) {
        if ((Get-FileHash -LiteralPath $binding.Path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $binding.Hash) { throw 'Trust or verification tool changed.' }
    }
    foreach ($inputRow in (Get-TaskProtectedInputs)) {
        foreach ($inputRoot in @('D:\AetherGazerStarter\AetherGazer','D:\ag-local-lab\clients\5.3.1-307-321')) {
            if ((Get-FileHash -LiteralPath (Join-Path $inputRoot $inputRow.Path) -Algorithm SHA256).Hash.ToLowerInvariant() -ne $inputRow.SHA) { throw 'Protected client input changed.' }
        }
    }
}
function Start-TaskHelperProcess {
    param([Diagnostics.ProcessStartInfo]$StartInfo)
    if ($StartInfo.UseShellExecute) { throw 'Direct helper process creation required.' }
    # Own the handle returned by process creation. Start-Process -Credential in
    # Windows PowerShell 5.1 can return a Process wrapper with a null ExitCode.
    $process = New-Object Diagnostics.Process
    $process.StartInfo = $StartInfo
    try {
        if (-not $process.Start()) { throw 'Helper process creation failed.' }
        return $process
    } catch {
        $process.Dispose()
        throw
    }
}
function Wait-TaskHelperProcess {
    param($Process, [int]$TimeoutMilliseconds = 30000)
    if (-not $Process.WaitForExit($TimeoutMilliseconds)) { throw 'Profile helper did not finish; do not start another client.' }
    $code = $Process.ExitCode
    if ($null -eq $code -or $code -isnot [int]) { throw 'Helper exit code unavailable; success cannot be inferred.' }
    return $code
}
$taskOwner = Get-Content -LiteralPath (Join-Path $taskRoot 'isolation-user-AGLocalLab.json') -Raw | ConvertFrom-Json
if (-not $taskOwner.provisioned -or -not $taskOwner.account_enabled -or $taskOwner.user_name -ne 'AGLocalLab') { throw 'Provisioned ownership record required.' }
$taskProbeMode = 'connect-observation'
$taskRoutePath = Join-Path $taskRoot 'data\5.3.1-307-321\sdk-route-probe.json'
if ($Mode -eq 'ResourcesObserve') {
    $taskProbeMode = 'tls-resources'
    $taskRoutePath = Join-Path $taskRoot 'data\5.3.1-307-321\sdk-resources-probe.json'
}
if (-not $Child) {
    if ($Mode -in @('RouteObserve','ResourcesObserve')) {
        $taskRoute = Get-Content -LiteralPath $taskRoutePath -Raw | ConvertFrom-Json
        Get-TaskRouteHealth $taskRoute $taskProbeMode | Out-Null
        Assert-TaskResourcesStaticBindings $taskRoute
    }
    $RunId = [Guid]::NewGuid().ToString()
    $taskRun = Join-Path $taskRoot ('logs\5.3.1-307-321\' + $RunId)
    New-Item -Path $taskRun -ItemType Directory | Out-Null
    $taskName = [Environment]::MachineName + '\AGLocalLab'
    $taskCredential = Get-Credential -UserName $taskName -Message 'Enter only the NEW isolated lab account password'
    if ($null -eq $taskCredential -or $taskCredential.UserName -ne $taskName) { throw 'Exact lab credential required.' }
    $taskStartInfo = New-Object Diagnostics.ProcessStartInfo
    $taskStartInfo.FileName = $taskShell
    $taskStartInfo.Arguments = '-NoProfile -NonInteractive -EP Bypass -File "' + $taskScript + '" -Mode ' + $Mode + ' -Child -RunId ' + $RunId
    $taskStartInfo.UseShellExecute = $false
    $taskStartInfo.LoadUserProfile = $true
    $taskStartInfo.WorkingDirectory = $taskRoot
    $taskStartInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
    $taskStartInfo.Domain = [Environment]::MachineName
    $taskStartInfo.UserName = 'AGLocalLab'
    $taskStartInfo.Password = $taskCredential.Password
    $taskChild = $null
    try {
        $taskChild = Start-TaskHelperProcess $taskStartInfo
        $taskCredential.Password.Dispose()
        $taskExitCode = Wait-TaskHelperProcess $taskChild
        @{format_version=1; run_id=$RunId; mode=$Mode; helper_exit_code=$taskExitCode; created_utc=[DateTime]::UtcNow.ToString('o')} |
            ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskRun 'helper-status.json') -Encoding UTF8
        if ($taskExitCode -ne 0) { throw ('Profile helper failed (exit ' + $taskExitCode + '); inspect only this run directory: ' + $taskRun) }
        if ((Test-Path -LiteralPath (Join-Path $taskRun 'failure.json')) -or
            -not (Test-Path -LiteralPath (Join-Path $taskRun 'profile-probe.json'))) { throw 'Helper result missing or conflicting.' }
        if ($Mode -ne 'Probe' -and -not (Test-Path -LiteralPath (Join-Path $taskRun 'client-observation.json'))) { throw 'Client observation result missing.' }
    } catch {
        @{code='PROFILE_HELPER_PARENT_FAILED'; message=$_.Exception.Message} | ConvertTo-Json |
            Set-Content -LiteralPath (Join-Path $taskRun 'parent-failure.json') -Encoding UTF8
        throw
    } finally {
        $taskCredential.Password.Dispose()
        if ($null -ne $taskChild) { $taskChild.Dispose() }
    }
    Write-Output ('Run directory: ' + $taskRun)
    exit 0
}
if ($RunId -notmatch '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$') { throw 'Invalid run id.' }
$taskRun = Join-Path $taskRoot ('logs\5.3.1-307-321\' + $RunId)
$taskProbe = Join-Path $taskRun 'profile-probe.json'
if (-not (Test-Path -LiteralPath $taskRun -PathType Container) -or (Test-Path -LiteralPath $taskProbe)) { throw 'New explicit run directory required.' }
try {
    $taskIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($taskIdentity.User.Value -ne $taskOwner.sid) { throw 'Wrong actual process SID.' }
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class AGLocalKnownFolder {
    [DllImport("shell32.dll", CharSet=CharSet.Unicode)]
    public static extern int SHGetKnownFolderPath(ref Guid id, uint flags, IntPtr token, out IntPtr path);
}
'@
    $taskFolderId = [Guid]'A520A1A4-1780-4FF6-BD18-167343C5AF16'
    $taskPointer = [IntPtr]::Zero
    $taskResult = [AGLocalKnownFolder]::SHGetKnownFolderPath([ref]$taskFolderId, 0, [IntPtr]::Zero, [ref]$taskPointer)
    if ($taskResult -ne 0) { throw 'Known Folder resolution failed.' }
    try { $taskLow = [Runtime.InteropServices.Marshal]::PtrToStringUni($taskPointer) }
    finally { [Runtime.InteropServices.Marshal]::FreeCoTaskMem($taskPointer) }
    $taskProfileKey = 'Registry::HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\' + $taskOwner.sid
    $taskProfile = [Environment]::ExpandEnvironmentVariables((Get-ItemProperty -LiteralPath $taskProfileKey -Name ProfileImagePath).ProfileImagePath)
    if ($taskProfile -eq 'C:\Users\AnnaC' -or $taskLow -ne (Join-Path $taskProfile 'AppData\LocalLow')) { throw 'Unexpected actual profile mapping.' }
    $taskRegistryState = Test-Path -LiteralPath 'Registry::HKEY_CURRENT_USER\Software\yongshi\AetherGazer'
    $taskGameState = Test-Path -LiteralPath (Join-Path $taskLow 'yongshi\AetherGazer')
    if ($Mode -in @('RouteObserve','ResourcesObserve')) {
        $taskRoute = Get-Content -LiteralPath $taskRoutePath -Raw | ConvertFrom-Json
        Assert-TaskRoutePlan $taskRoute $taskProbeMode
        $taskPriorSummaryPath = 'D:\ag-local\docs\refactor\validation\h04-h06\client-observation-01.json'
        if ($Mode -eq 'ResourcesObserve') { $taskPriorSummaryPath = 'D:\ag-local\docs\refactor\validation\h04-h06\client-observation-04.json' }
        if ((Get-FileHash -LiteralPath $taskPriorSummaryPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $taskRoute.prior_summary_sha256) { throw 'Prior observation summary changed.' }
        $taskPriorSummary = Get-Content -LiteralPath $taskPriorSummaryPath -Raw | ConvertFrom-Json
        if ($taskPriorSummary.run_id -ne $taskRoute.prior_run_id -or $taskPriorSummary.acceptance.sdk_passed -ne $false) { throw 'Only the owned anonymous startup profile can be reused.' }
        if ($Mode -eq 'ResourcesObserve') {
            if ($taskPriorSummary.status -ne 'sdk_initialization_completed_resource_index_download_blocked' -or $taskPriorSummary.acceptance.base_configuration_accepted -ne $true -or $taskPriorSummary.acceptance.sdk_initialization_completed -ne $true -or
                $taskPriorSummary.ownership.tested_profile_matches_prior_verification -ne $true -or
                $taskPriorSummary.probe_binding.base_response_sha256 -ne $taskRoute.base_response_sha256) { throw 'Prior anonymous proxy observation required.' }
        } elseif ($taskPriorSummary.status -ne 'startup_blocked_at_gateway_info' -or
            $taskPriorSummary.ownership.initial_game_hkcu_exists -ne $false -or
            $taskPriorSummary.ownership.initial_game_profile_exists -ne $false) { throw 'Initial anonymous observation required.' }
        $taskPriorRoot = Join-Path $taskRoot ('logs\5.3.1-307-321\' + $taskRoute.prior_run_id)
        $taskPriorInputs = @($taskPriorSummary.input_records | Where-Object { $_.name -in @('profile-probe.json','helper-status.json','client-observation.json') })
        if ($taskPriorInputs.Count -ne 3 -or
            @(Compare-Object (@('profile-probe.json','helper-status.json','client-observation.json') | Sort-Object) (@($taskPriorInputs.name) | Sort-Object)).Count -ne 0) { throw 'Exact prior input records required.' }
        foreach ($taskInput in $taskPriorInputs) {
            if ($taskInput.name -notin @('profile-probe.json','helper-status.json','client-observation.json')) { throw 'Unexpected prior record.' }
            if ((Get-FileHash -LiteralPath (Join-Path $taskPriorRoot $taskInput.name) -Algorithm SHA256).Hash.ToLowerInvariant() -ne $taskInput.sha256) { throw 'Prior record changed.' }
        }
        $taskPriorProbe = Get-Content -LiteralPath (Join-Path $taskPriorRoot 'profile-probe.json') -Raw | ConvertFrom-Json
        if ($taskPriorProbe.sid -ne $taskIdentity.User.Value -or $taskPriorProbe.profile -ne $taskProfile -or $taskPriorProbe.local_low -ne $taskLow) { throw 'Prior profile ownership mismatch.' }
        # This mode preserves the state from the recorded no-account startup.
        # It never imports registry values or files from the official profile.
        Get-TaskRouteHealth $taskRoute $taskProbeMode | Out-Null
        if ($Mode -eq 'ResourcesObserve') {
            $taskTrustPath = 'D:\ag-local-lab\data\5.3.1-307-321\tls-base-20261012-b\trust-ownership.json'
            $taskTrustTool = 'D:\ag-local\tools\lab\client-certificate-trust.ps1'
            if ((Get-FileHash -LiteralPath $taskTrustPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $taskRoute.trust_ownership_sha256 -or
                (Get-FileHash -LiteralPath $taskTrustTool -Algorithm SHA256).Hash.ToLowerInvariant() -ne $taskRoute.trust_tool_sha256) { throw 'Certificate trust binding changed.' }
            # Verify the actual store under this lab token, with no credential UI.
            $taskCertRunId = [Guid]::NewGuid().ToString()
            New-Item -Path (Join-Path $taskRoot ('logs\5.3.1-307-321\cert-' + $taskCertRunId)) -ItemType Directory | Out-Null
            & $taskShell -NoProfile -NonInteractive -EP Bypass -File $taskTrustTool -Mode Verify -Child -RunId $taskCertRunId
            if ($LASTEXITCODE -ne 0) { throw 'Actual lab certificate verification failed.' }
            $taskOpenTrustPath = 'D:\ag-local-lab\data\5.3.1-307-321\tls-startup-20261012-c\trust-ownership.json'
            $taskOpenTrustTool = 'D:\ag-local\tools\lab\client-startup-certificate-trust.ps1'
            if ((Get-FileHash -LiteralPath $taskOpenTrustPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $taskRoute.open_trust_ownership_sha256 -or
                (Get-FileHash -LiteralPath $taskOpenTrustTool -Algorithm SHA256).Hash.ToLowerInvariant() -ne $taskRoute.open_trust_tool_sha256) { throw 'Open host trust binding changed.' }
            $taskOpenCertRunId = [Guid]::NewGuid().ToString()
            New-Item -Path (Join-Path $taskRoot ('logs\5.3.1-307-321\cert-' + $taskOpenCertRunId)) -ItemType Directory | Out-Null
            & $taskShell -NoProfile -NonInteractive -EP Bypass -File $taskOpenTrustTool -Mode Verify -Child -RunId $taskOpenCertRunId
            if ($LASTEXITCODE -ne 0) { throw 'Actual lab open certificate verification failed.' }

        }
    } elseif ($taskRegistryState -or $taskGameState) { throw 'Existing game state requires review before another first observation.' }
    $taskRecord = [ordered]@{format_version=1; run_id=$RunId; sid=$taskOwner.sid; profile=$taskProfile; local_low=$taskLow; game_hkcu_exists=$taskRegistryState; game_profile_exists=$taskGameState; client_started=$false; created_utc=[DateTime]::UtcNow.ToString('o')}
    $taskRecord | ConvertTo-Json | Set-Content -LiteralPath $taskProbe -Encoding UTF8
    if ($Mode -eq 'Probe') { exit 0 }
    # Resolve profile-dependent environment paths under the verified token.
    # Do not inherit the original user's TEMP / app-data paths into the game.
    $env:USERPROFILE = $taskProfile
    $env:APPDATA = Join-Path $taskProfile 'AppData\Roaming'
    $env:LOCALAPPDATA = Join-Path $taskProfile 'AppData\Local'
    $env:HOMEDRIVE = [IO.Path]::GetPathRoot($taskProfile).TrimEnd('\')
    $env:HOMEPATH = $taskProfile.Substring($env:HOMEDRIVE.Length)
    $taskTemp = Join-Path $taskRun 'temp'
    New-Item -Path $taskTemp -ItemType Directory | Out-Null
    $env:TEMP = $taskTemp
    $env:TMP = $taskTemp
    $taskRecord['environment_profile_paths_normalized'] = $true
    $taskInputs = @(Get-TaskProtectedInputs)
    foreach ($taskInput in $taskInputs) {
        foreach ($taskInputRoot in @('D:\AetherGazerStarter\AetherGazer', 'D:\ag-local-lab\clients\5.3.1-307-321')) {
            if ((Get-FileHash -LiteralPath (Join-Path $taskInputRoot $taskInput.Path) -Algorithm SHA256).Hash.ToLowerInvariant() -ne $taskInput.SHA) { throw 'Protected client input changed.' }
        }
    }
    $taskRecord['critical_original_and_clone_inputs_verified'] = $true
    $taskRecord['critical_client_inputs'] = $taskInputs
    $taskNetwork = Get-Content -LiteralPath (Join-Path $taskRoot 'network-guard.json') -Raw | ConvertFrom-Json
    if (-not $taskNetwork.applied -or $taskNetwork.group -ne 'AG-Local-531-Isolated-Client' -or $taskNetwork.removed_utc) { throw 'Applied network guard required.' }
    foreach ($taskProgram in $taskNetwork.programs) {
        if ((Get-FileHash -LiteralPath $taskProgram.Path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $taskProgram.SHA) { throw 'Executable changed.' }
        $taskRule = Get-NetFirewallRule -Name $taskProgram.Rule -PolicyStore ActiveStore
        $taskApplication = $taskRule | Get-NetFirewallApplicationFilter
        if ([string]$taskRule.Enabled -ne 'True' -or [string]$taskRule.Action -ne 'Block' -or $taskRule.Group -ne $taskNetwork.group -or $taskApplication.Program -ne $taskProgram.Path) { throw 'Network guard drift.' }
    }
    # Reuse the full read-only rule validation (including normalized addresses).
    & $taskShell -NoProfile -NonInteractive -EP Bypass -File 'D:\ag-local\tools\lab\client-network-guard.ps1' -Mode Verify | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Full network guard verification failed.' }
    $taskClient = Join-Path $taskRoot 'clients\5.3.1-307-321\AetherGazer.exe'
    $taskClientDirectory = Split-Path -Parent $taskClient
    $taskPlayerLog = Join-Path $taskRun 'Player.log'
    if ($Mode -in @('RouteObserve','ResourcesObserve')) {
        Get-TaskRouteHealth $taskRoute $taskProbeMode | Out-Null
        $taskGameInfo = New-Object Diagnostics.ProcessStartInfo
        $taskGameInfo.FileName = $taskClient
        $taskGameInfo.Arguments = '-logFile "' + $taskPlayerLog + '"'
        $taskGameInfo.UseShellExecute = $false
        $taskGameInfo.WorkingDirectory = $taskClientDirectory
        $taskGameInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Normal
        $taskProxy = 'http://127.0.0.1:' + $taskRoute.port
        $taskGameInfo.EnvironmentVariables['http_proxy'] = $taskProxy
        $taskGameInfo.EnvironmentVariables['https_proxy'] = $taskProxy
        $taskGameInfo.EnvironmentVariables['all_proxy'] = $taskProxy
        $taskGameInfo.EnvironmentVariables['no_proxy'] = ''
        $taskProcess = Start-TaskHelperProcess $taskGameInfo
        $taskRecord['route_mode'] = 'process-environment-proxy-probe'
        $taskRecord['proxy_url'] = $taskProxy
        $taskRecord['probe_instance'] = $taskRoute.instance_id
        $taskRecord['probe_manifest_sha256'] = $taskRoute.manifest_sha256
        if ($Mode -eq 'ResourcesObserve') {
            $taskRecord['probe_mode'] = 'tls-resources'
            $taskRecord['certificate_verify_run_id'] = $taskCertRunId
            $taskRecord['certificate_der_sha256'] = $taskRoute.certificate_der_sha256
            $taskRecord['base_response_sha256'] = $taskRoute.base_response_sha256
            $taskRecord['open_certificate_verify_run_id'] = $taskOpenCertRunId
            $taskRecord['open_certificate_der_sha256'] = $taskRoute.open_certificate_der_sha256
            $taskRecord['update_response_sha256'] = $taskRoute.update_response_sha256
            $taskRecord['resource_index_sha256'] = $taskRoute.resource_index_sha256
            $taskRecord['sdk_passed'] = $false
            $taskRecord['hall_passed'] = $false

        }
    } else {
        $taskProcess = Start-Process -FilePath $taskClient -ArgumentList @('-logFile', $taskPlayerLog) `
            -WorkingDirectory $taskClientDirectory -WindowStyle Normal -PassThru
    }
    $taskRecord['client_started'] = $true
    $taskRecord['client_path'] = $taskClient
    $taskRecord['client_pid_observation_only'] = $taskProcess.Id
    $taskRecord['client_start_utc'] = $taskProcess.StartTime.ToUniversalTime().ToString('o')
    $taskRecord | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskRun 'client-observation.json') -Encoding UTF8
    $taskProcess.Dispose()
} catch {
    @{code='PROFILE_OR_OBSERVATION_FAILED'; message=$_.Exception.Message} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskRun 'failure.json') -Encoding UTF8
    exit 1
}
