param(
    [ValidateSet('CaptchaObserve')][string]$Mode = 'CaptchaObserve',
    [switch]$Child,
    [string]$RunId
)

# ASCII source. User enters only the new lab credential in the parent console.
$ErrorActionPreference = 'Stop'
$taskShell = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
$taskScript = 'D:\ag-local\tools\lab\start-client-captcha-observation.ps1'
$taskRoot = 'D:\ag-local-lab'
$taskPlanPath = 'D:\ag-local-lab\data\5.3.1-307-321\sdk-captcha-probe.json'
function Assert-TaskRoutePlan {
    param($Plan)
    $expected = @('format_version','tuple','address','port','instance_id','manifest_sha256','prior_run_id','prior_summary_sha256',
        'probe_mode','certificate_thumbprint','certificate_der_sha256','trust_ownership_sha256','base_response_sha256','trust_tool_sha256',
        'open_certificate_thumbprint','open_certificate_der_sha256','open_trust_ownership_sha256','open_trust_tool_sha256',
        'update_response_sha256','resource_index_sha256','web_certificate_thumbprint','web_certificate_der_sha256',
        'web_trust_ownership_sha256','web_trust_tool_sha256','captcha_response_sha256','captcha_page_sha256')
    if (@(Compare-Object -CaseSensitive ($expected | Sort-Object) (@($Plan.PSObject.Properties.Name) | Sort-Object)).Count -ne 0 -or
        ($Plan.format_version -isnot [int] -and $Plan.format_version -isnot [long]) -or $Plan.format_version -ne 1 -or
        $Plan.address -cne '127.0.0.1' -or $Plan.probe_mode -cne 'tls-captcha-bridge' -or
        ($Plan.port -isnot [int] -and $Plan.port -isnot [long]) -or $Plan.port -lt 1024 -or $Plan.port -gt 65535 -or
        $Plan.instance_id -cnotmatch '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' -or
        $Plan.prior_run_id -cne '4a1f56a5-39c5-4ce6-abb0-e6a3482d6e28' -or
        @(Compare-Object -CaseSensitive (@('app','resource','version') | Sort-Object) (@($Plan.tuple.PSObject.Properties.Name) | Sort-Object)).Count -ne 0 -or
        ($Plan.tuple.app -isnot [int] -and $Plan.tuple.app -isnot [long]) -or
        ($Plan.tuple.resource -isnot [int] -and $Plan.tuple.resource -isnot [long]) -or
        $Plan.tuple.version -isnot [string] -or
        $Plan.tuple.app -ne 307 -or $Plan.tuple.resource -ne 321 -or $Plan.tuple.version -cne '5.3.1') {
        throw 'Invalid captcha-stage plan.'
    }
    foreach ($name in @('manifest_sha256','prior_summary_sha256','trust_ownership_sha256','trust_tool_sha256',
        'open_trust_ownership_sha256','open_trust_tool_sha256','web_trust_ownership_sha256','web_trust_tool_sha256',
        'captcha_response_sha256')) {
        if ($Plan.$name -isnot [string] -or $Plan.$name -cnotmatch '^[0-9a-f]{64}$') { throw 'Invalid captcha-stage binding hash.' }
    }
    $pins = @{
        certificate_thumbprint='B3D4A7023FDF454E7261EE4420EF96CB69597D9C';
        certificate_der_sha256='963f076f38e90d52d01f4970b5af4f6f048a0ac76d1303463976ca171735aa78';
        base_response_sha256='5b196d306d21eea522611864434960fdf1f954008b09260fe748bfd1ebd5130b';
        open_certificate_thumbprint='ECF960484B1E2AC14EA7F9E246C3CCB0BC0A87F6';
        open_certificate_der_sha256='05d8e56f851b47070f0b6c14f30e78b2843c66f5b9c24951353f8744d6aecdea';
        update_response_sha256='39854c9575744de564785f4602ebb447b47934b97a7e621fabd0c27c80b45516';
        resource_index_sha256='35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda';
        web_certificate_thumbprint='CC0E6B763480A74BC79F3D416EDA361E267BC1F3';
        web_certificate_der_sha256='77f2254742c4be082dcb74c8498b83eb06b832131a2a7e423160284cadf12c29';
        captcha_page_sha256='65ea16833570cec2e6a9b687ef078804aa496447ad3e5dca6354cc8f5fc1d0fa'
    }
    foreach ($name in $pins.Keys) {
        if ($Plan.$name -isnot [string] -or $Plan.$name -cne $pins[$name]) { throw 'Captcha-stage artifact identity mismatch.' }
    }
}
function Assert-TaskCaptchaHealthIdentity {
    param($Plan, $Health)

    Assert-TaskRoutePlan $Plan
    $healthFields = @(
        'instance','manifest_sha256','mode','sdk_passed','hall_passed','business_passed',
        'business_acceptance','web_certificate_thumbprint','web_certificate_der_sha256',
        'captcha_response_sha256','captcha_page_sha256'
    )
    if (@(Compare-Object -CaseSensitive ($healthFields | Sort-Object) (@($Health.PSObject.Properties.Name) | Sort-Object)).Count -ne 0 -or
        $Health.instance -isnot [string] -or $Health.instance -cne $Plan.instance_id -or
        $Health.manifest_sha256 -isnot [string] -or $Health.manifest_sha256 -cne $Plan.manifest_sha256 -or
        $Health.mode -isnot [string] -or $Health.mode -cne 'tls-captcha-bridge' -or
        $Health.sdk_passed -isnot [bool] -or $Health.sdk_passed -ne $false -or
        $Health.hall_passed -isnot [bool] -or $Health.hall_passed -ne $false -or
        $Health.business_passed -isnot [bool] -or $Health.business_passed -ne $false -or
        $Health.business_acceptance -isnot [bool] -or $Health.business_acceptance -ne $false -or
        $Health.web_certificate_thumbprint -isnot [string] -or $Health.web_certificate_thumbprint -cne $Plan.web_certificate_thumbprint -or
        $Health.web_certificate_der_sha256 -isnot [string] -or $Health.web_certificate_der_sha256 -cne $Plan.web_certificate_der_sha256 -or
        $Health.captcha_response_sha256 -isnot [string] -or $Health.captcha_response_sha256 -cne $Plan.captcha_response_sha256 -or
        $Health.captcha_page_sha256 -isnot [string] -or $Health.captcha_page_sha256 -cne $Plan.captcha_page_sha256) {
        throw 'Captcha probe service identity mismatch.'
    }
}

function Get-TaskRouteHealth {
    param($Plan)

    Assert-TaskRoutePlan $Plan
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
    } finally {
        $response.Dispose()
    }
    Assert-TaskCaptchaHealthIdentity $Plan $health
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
function Assert-TaskPlainPath {
    param([string]$Path)
    $item = Get-Item -LiteralPath $Path -Force
    while ($null -ne $item) {
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Reparse path refused.' }
        if ($item -is [IO.FileInfo]) { $item = $item.Directory }
        else { $item = $item.Parent }
    }
}
function Assert-TaskCaptchaStaticBindings {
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
        @(Compare-Object (@('profile-probe.json','helper-status.json','client-observation.json') | Sort-Object) (@($records.name) | Sort-Object)).Count -ne 0) {
        throw 'Exact prior records required.'
    }
    foreach ($record in $records) {
        Assert-TaskPlainPath (Join-Path $priorRoot $record.name)
        if ((Get-FileHash -LiteralPath (Join-Path $priorRoot $record.name) -Algorithm SHA256).Hash.ToLowerInvariant() -ne $record.sha256) {
            throw 'Prior record changed.'
        }
    }
    $bindings = @(
        @{Path='D:\ag-local-lab\data\5.3.1-307-321\tls-base-20261012-b\trust-ownership.json';Hash=$Plan.trust_ownership_sha256},
        @{Path='D:\ag-local\tools\lab\client-certificate-trust.ps1';Hash=$Plan.trust_tool_sha256},
        @{Path='D:\ag-local-lab\data\5.3.1-307-321\tls-startup-20261012-c\trust-ownership.json';Hash=$Plan.open_trust_ownership_sha256},
        @{Path='D:\ag-local\tools\lab\client-startup-certificate-trust.ps1';Hash=$Plan.open_trust_tool_sha256},
        @{Path='D:\ag-local-lab\data\5.3.1-307-321\tls-captcha-20261014-a\trust-ownership.json';Hash=$Plan.web_trust_ownership_sha256},
        @{Path='D:\ag-local\tools\lab\client-captcha-certificate-trust.ps1';Hash=$Plan.web_trust_tool_sha256}
    )
    foreach ($binding in $bindings) {
        Assert-TaskPlainPath $binding.Path
        if ((Get-FileHash -LiteralPath $binding.Path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $binding.Hash) {
            throw 'Trust ownership or verification tool changed.'
        }
    }
    $taskWebCertificatePath = 'D:\ag-local-lab\data\5.3.1-307-321\tls-captcha-20261014-a\server-cert.cer'
    Assert-TaskPlainPath $taskWebCertificatePath
    if ((Get-FileHash -LiteralPath $taskWebCertificatePath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Plan.web_certificate_der_sha256) {
        throw 'Web certificate bytes changed.'
    }
    $taskPagePath = 'D:\ag-local\v5_server\business\assets\local-captcha.html'
    Assert-TaskPlainPath $taskPagePath
    if ((Get-FileHash -LiteralPath $taskPagePath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Plan.captcha_page_sha256) {
        throw 'Local captcha page changed.'
    }
    foreach ($inputRow in (Get-TaskProtectedInputs)) {
        foreach ($inputRoot in @('D:\AetherGazerStarter\AetherGazer','D:\ag-local-lab\clients\5.3.1-307-321')) {
            if ((Get-FileHash -LiteralPath (Join-Path $inputRoot $inputRow.Path) -Algorithm SHA256).Hash.ToLowerInvariant() -ne $inputRow.SHA) {
                throw 'Protected client input changed.'
            }
        }
    }
}
function Assert-TaskNetworkGuard {
    $taskNetwork = Get-Content -LiteralPath (Join-Path $taskRoot 'network-guard.json') -Raw | ConvertFrom-Json
    if (-not $taskNetwork.applied -or $taskNetwork.group -ne 'AG-Local-531-Isolated-Client' -or $taskNetwork.removed_utc) {
        throw 'Applied network guard required.'
    }
    foreach ($taskProgram in $taskNetwork.programs) {
        if ((Get-FileHash -LiteralPath $taskProgram.Path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $taskProgram.SHA) { throw 'Executable changed.' }
        $taskRule = Get-NetFirewallRule -Name $taskProgram.Rule -PolicyStore ActiveStore
        $taskApplication = $taskRule | Get-NetFirewallApplicationFilter
        if ([string]$taskRule.Enabled -ne 'True' -or [string]$taskRule.Action -ne 'Block' -or
            $taskRule.Group -ne $taskNetwork.group -or $taskApplication.Program -ne $taskProgram.Path) { throw 'Network guard drift.' }
    }
    & $taskShell -NoProfile -NonInteractive -EP Bypass -File 'D:\ag-local\tools\lab\client-network-guard.ps1' -Mode Verify | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Full network guard verification failed.' }
}
function Assert-TaskWebTrustPreview {
    $taskTool = 'D:\ag-local\tools\lab\client-captcha-certificate-trust.ps1'
    $taskPreview = & $taskShell -NoProfile -NonInteractive -EP Bypass -File $taskTool -Mode Preview
    if ($LASTEXITCODE -ne 0) { throw 'Web certificate preview failed.' }
    $taskPreviewText = $taskPreview -join [Environment]::NewLine
    $taskPreviewRecord = $taskPreviewText | ConvertFrom-Json
    if ($taskPreviewRecord.mode -ne 'Preview' -or $taskPreviewRecord.user_name -ne 'AGLocalLab' -or
        $taskPreviewRecord.store -ne 'Cert:\CurrentUser\Root' -or $taskPreviewRecord.dns_name -ne 'webstatic.ys4fun.com' -or
        $taskPreviewRecord.thumbprint -cne 'CC0E6B763480A74BC79F3D416EDA361E267BC1F3' -or
        $taskPreviewRecord.certificate_sha256 -cne '77f2254742c4be082dcb74c8498b83eb06b832131a2a7e423160284cadf12c29' -or
        $taskPreviewRecord.certificate_authority -isnot [bool] -or $taskPreviewRecord.certificate_authority -ne $false -or
        $taskPreviewRecord.private_key_imported -isnot [bool] -or $taskPreviewRecord.private_key_imported -ne $false -or
        $taskPreviewRecord.original_user_store_changed -isnot [bool] -or $taskPreviewRecord.original_user_store_changed -ne $false -or
        $taskPreviewRecord.machine_store_changed -isnot [bool] -or $taskPreviewRecord.machine_store_changed -ne $false -or
        $taskPreviewRecord.hosts_changed -isnot [bool] -or $taskPreviewRecord.hosts_changed -ne $false -or
        $taskPreviewRecord.firewall_changed -isnot [bool] -or $taskPreviewRecord.firewall_changed -ne $false -or
        $taskPreviewRecord.client_started -isnot [bool] -or $taskPreviewRecord.client_started -ne $false -or
        $taskPreviewRecord.applied -isnot [bool] -or $taskPreviewRecord.applied -ne $false) { throw 'Unexpected web certificate preview.' }
}
function Invoke-TaskCertificateVerify {
    param([string]$TrustTool)
    $taskCertRunId = [Guid]::NewGuid().ToString()
    $taskCertRun = Join-Path $taskRoot ('logs\5.3.1-307-321\cert-' + $taskCertRunId)
    New-Item -Path $taskCertRun -ItemType Directory | Out-Null
    Assert-TaskPlainPath $taskCertRun
    & $taskShell -NoProfile -NonInteractive -EP Bypass -File $TrustTool -Mode Verify -Child -RunId $taskCertRunId
    if ($LASTEXITCODE -ne 0) { throw 'Actual lab certificate verification failed.' }
    return $taskCertRunId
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
$taskOwnerPath = Join-Path $taskRoot 'isolation-user-AGLocalLab.json'
Assert-TaskPlainPath $taskOwnerPath
$taskOwner = Get-Content -LiteralPath $taskOwnerPath -Raw | ConvertFrom-Json
if ($taskOwner.user_name -cne 'AGLocalLab' -or
    $taskOwner.provisioned -isnot [bool] -or -not $taskOwner.provisioned -or
    $taskOwner.account_enabled -isnot [bool] -or -not $taskOwner.account_enabled -or
    $taskOwner.sid -isnot [string] -or $taskOwner.sid -cnotmatch '^S-1-5-21-(\d+-){3}\d+$') {
    throw 'Provisioned lab account required.'
}

if (-not $Child) {
    Assert-TaskPlainPath $taskPlanPath
    $taskRoute = Get-Content -LiteralPath $taskPlanPath -Raw | ConvertFrom-Json
    Assert-TaskRoutePlan $taskRoute
    Get-TaskRouteHealth $taskRoute | Out-Null
    Assert-TaskCaptchaStaticBindings $taskRoute
    Assert-TaskNetworkGuard
    Assert-TaskWebTrustPreview

    $RunId = [Guid]::NewGuid().ToString()
    $taskRun = Join-Path $taskRoot ('logs\5.3.1-307-321\' + $RunId)
    New-Item -Path $taskRun -ItemType Directory | Out-Null
    Assert-TaskPlainPath $taskRun
    $taskName = [Environment]::MachineName + '\AGLocalLab'
    $taskCredential = Get-Credential -UserName $taskName -Message 'Enter only the NEW isolated lab account password'
    if ($null -eq $taskCredential -or $taskCredential.UserName -cne $taskName) { throw 'Exact lab credential required.' }
    $taskStartInfo = New-Object Diagnostics.ProcessStartInfo
    $taskStartInfo.FileName = $taskShell
    $taskStartInfo.Arguments = '-NoProfile -NonInteractive -EP Bypass -File "' + $taskScript + '" -Mode CaptchaObserve -Child -RunId ' + $RunId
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
        $taskExitCode = Wait-TaskHelperProcess $taskChild 120000
        @{format_version=1;run_id=$RunId;mode=$Mode;helper_exit_code=$taskExitCode;created_utc=[DateTime]::UtcNow.ToString('o')} |
            ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskRun 'helper-status.json') -Encoding UTF8
        if ($taskExitCode -ne 0 -or
            (Test-Path -LiteralPath (Join-Path $taskRun 'failure.json')) -or
            -not (Test-Path -LiteralPath (Join-Path $taskRun 'profile-probe.json')) -or
            -not (Test-Path -LiteralPath (Join-Path $taskRun 'client-observation.json'))) {
            throw ('Profile helper did not produce a complete observation; inspect: ' + $taskRun)
        }
    } catch {
        @{code='PROFILE_HELPER_PARENT_FAILED';message=$_.Exception.Message} | ConvertTo-Json |
            Set-Content -LiteralPath (Join-Path $taskRun 'parent-failure.json') -Encoding UTF8
        throw
    } finally {
        $taskCredential.Password.Dispose()
        if ($null -ne $taskChild) { $taskChild.Dispose() }
    }
    Write-Output ('Run directory: ' + $taskRun)
    Write-Output 'The client is open for observation. Close it normally when finished.'
    exit 0
}

if ($RunId -cnotmatch '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$') { throw 'Invalid run id.' }
$taskRun = Join-Path $taskRoot ('logs\5.3.1-307-321\' + $RunId)
$taskProbePath = Join-Path $taskRun 'profile-probe.json'
if (-not (Test-Path -LiteralPath $taskRun -PathType Container) -or (Test-Path -LiteralPath $taskProbePath)) { throw 'New explicit run directory required.' }

try {
    Assert-TaskPlainPath $taskRun
    $taskIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($taskIdentity.User.Value -cne $taskOwner.sid -or
        $taskIdentity.Name -cne ([Environment]::MachineName + '\AGLocalLab')) { throw 'Wrong actual lab token.' }

    $knownFolderSource = 'using System; using System.Runtime.InteropServices; public static class AGLocalKnownFolder { [DllImport("shell32.dll", CharSet=CharSet.Unicode)] public static extern int SHGetKnownFolderPath(ref Guid id, uint flags, IntPtr token, out IntPtr path); }'
    Add-Type -TypeDefinition $knownFolderSource
    $taskFolderId = [Guid]'A520A1A4-1780-4FF6-BD18-167343C5AF16'
    $taskPointer = [IntPtr]::Zero
    $taskResult = [AGLocalKnownFolder]::SHGetKnownFolderPath([ref]$taskFolderId, 0, [IntPtr]::Zero, [ref]$taskPointer)
    if ($taskResult -ne 0) { throw 'Known Folder resolution failed.' }
    try { $taskLow = [Runtime.InteropServices.Marshal]::PtrToStringUni($taskPointer) }
    finally { [Runtime.InteropServices.Marshal]::FreeCoTaskMem($taskPointer) }

    $taskProfileKey = 'Registry::HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\' + $taskOwner.sid
    $taskProfile = [Environment]::ExpandEnvironmentVariables((Get-ItemProperty -LiteralPath $taskProfileKey -Name ProfileImagePath).ProfileImagePath)
    $taskLoadedHive = 'Registry::HKEY_USERS\' + $taskOwner.sid
    if ($taskProfile -cne 'C:\Users\AGLocalLab' -or
        $taskLow -cne (Join-Path $taskProfile 'AppData\LocalLow') -or
        -not (Test-Path -LiteralPath $taskLoadedHive)) { throw 'Unexpected actual profile mapping or unloaded profile hive.' }

    $taskRegistryState = Test-Path -LiteralPath 'Registry::HKEY_CURRENT_USER\Software\yongshi\AetherGazer'
    $taskGameState = Test-Path -LiteralPath (Join-Path $taskLow 'yongshi\AetherGazer')
    $taskRoute = Get-Content -LiteralPath $taskPlanPath -Raw | ConvertFrom-Json
    Assert-TaskRoutePlan $taskRoute
    Assert-TaskCaptchaStaticBindings $taskRoute

    $taskPriorSummaryPath = 'D:\ag-local\docs\refactor\validation\h04-h06\client-observation-04.json'
    $taskPriorSummary = Get-Content -LiteralPath $taskPriorSummaryPath -Raw | ConvertFrom-Json
    if ($taskPriorSummary.run_id -cne $taskRoute.prior_run_id -or
        $taskPriorSummary.status -cne 'sdk_initialization_completed_resource_index_download_blocked' -or
        $taskPriorSummary.acceptance.sdk_passed -ne $false -or
        $taskPriorSummary.acceptance.base_configuration_accepted -ne $true -or
        $taskPriorSummary.acceptance.sdk_initialization_completed -ne $true -or
        $taskPriorSummary.ownership.tested_profile_matches_prior_verification -ne $true) { throw 'Exact verified anonymous resources profile required.' }

    $taskPriorRoot = Join-Path $taskRoot ('logs\5.3.1-307-321\' + $taskRoute.prior_run_id)
    $taskPriorProbePath = Join-Path $taskPriorRoot 'profile-probe.json'
    Assert-TaskPlainPath $taskPriorProbePath
    $taskPriorProbe = Get-Content -LiteralPath $taskPriorProbePath -Raw | ConvertFrom-Json
    if ($taskPriorProbe.sid -cne $taskIdentity.User.Value -or
        $taskPriorProbe.profile -cne $taskProfile -or $taskPriorProbe.local_low -cne $taskLow -or
        $taskPriorProbe.game_hkcu_exists -isnot [bool] -or $taskPriorProbe.game_profile_exists -isnot [bool] -or
        $taskPriorProbe.game_hkcu_exists -ne $taskRegistryState -or $taskPriorProbe.game_profile_exists -ne $taskGameState) {
        throw 'Prior verified profile ownership or state mismatch.'
    }

    Get-TaskRouteHealth $taskRoute | Out-Null
    Assert-TaskNetworkGuard
    $taskBaseCertRunId = Invoke-TaskCertificateVerify 'D:\ag-local\tools\lab\client-certificate-trust.ps1'
    $taskOpenCertRunId = Invoke-TaskCertificateVerify 'D:\ag-local\tools\lab\client-startup-certificate-trust.ps1'
    $taskWebCertRunId = Invoke-TaskCertificateVerify 'D:\ag-local\tools\lab\client-captcha-certificate-trust.ps1'
    Get-TaskRouteHealth $taskRoute | Out-Null
    Assert-TaskCaptchaStaticBindings $taskRoute
    Assert-TaskNetworkGuard

    $taskRecord = [ordered]@{
        format_version=1;run_id=$RunId;sid=$taskIdentity.User.Value;profile=$taskProfile;local_low=$taskLow
        game_hkcu_exists=$taskRegistryState;game_profile_exists=$taskGameState;client_started=$false;mode='tls-captcha-bridge'
        sdk_passed=$false;hall_passed=$false;business_passed=$false;business_acceptance=$false;captcha_stage_passed=$false
        stage_claims=@{sdk_passed=$false;hall_passed=$false;business_passed=$false;business_acceptance=$false;captcha_stage_passed=$false}
        certificate_verify_run_ids=@{base=$taskBaseCertRunId;open=$taskOpenCertRunId;web=$taskWebCertRunId}
        certificate_der_sha256=$taskRoute.certificate_der_sha256;base_response_sha256=$taskRoute.base_response_sha256
        open_certificate_der_sha256=$taskRoute.open_certificate_der_sha256;update_response_sha256=$taskRoute.update_response_sha256
        resource_index_sha256=$taskRoute.resource_index_sha256;web_certificate_thumbprint=$taskRoute.web_certificate_thumbprint
        web_certificate_der_sha256=$taskRoute.web_certificate_der_sha256;web_trust_ownership_sha256=$taskRoute.web_trust_ownership_sha256
        web_trust_tool_sha256=$taskRoute.web_trust_tool_sha256;captcha_response_sha256=$taskRoute.captcha_response_sha256
        captcha_page_sha256=$taskRoute.captcha_page_sha256;probe_instance=$taskRoute.instance_id
        probe_manifest_sha256=$taskRoute.manifest_sha256;created_utc=[DateTime]::UtcNow.ToString('o')
    }
    $taskRecord | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $taskProbePath -Encoding UTF8

    $env:USERPROFILE = $taskProfile
    $env:APPDATA = Join-Path $taskProfile 'AppData\Roaming'
    $env:LOCALAPPDATA = Join-Path $taskProfile 'AppData\Local'
    $env:HOMEDRIVE = [IO.Path]::GetPathRoot($taskProfile).TrimEnd('\')
    $env:HOMEPATH = $taskProfile.Substring($env:HOMEDRIVE.Length)
    $taskTemp = Join-Path $taskRun 'temp'
    New-Item -Path $taskTemp -ItemType Directory | Out-Null
    $env:TEMP = $taskTemp
    $env:TMP = $taskTemp

    $taskInputs = @(Get-TaskProtectedInputs)
    foreach ($taskInput in $taskInputs) {
        foreach ($taskInputRoot in @('D:\AetherGazerStarter\AetherGazer','D:\ag-local-lab\clients\5.3.1-307-321')) {
            $taskInputPath = Join-Path $taskInputRoot $taskInput.Path
            Assert-TaskPlainPath $taskInputPath
            if ((Get-FileHash -LiteralPath $taskInputPath -Algorithm SHA256).Hash.ToLowerInvariant() -cne $taskInput.SHA) {
                throw 'Protected client input changed.'
            }
        }
    }
    Assert-TaskNetworkGuard
    Get-TaskRouteHealth $taskRoute | Out-Null

    $taskClient = Join-Path $taskRoot 'clients\5.3.1-307-321\AetherGazer.exe'
    Assert-TaskPlainPath $taskClient
    $taskClientDirectory = Split-Path -Parent $taskClient
    $taskPlayerLog = Join-Path $taskRun 'Player.log'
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
    $taskRecord['client_started'] = $true
    $taskRecord['client_path'] = $taskClient
    $taskRecord['client_pid_observation_only'] = $taskProcess.Id
    $taskRecord['client_start_utc'] = $taskProcess.StartTime.ToUniversalTime().ToString('o')
    $taskRecord['environment_profile_paths_normalized'] = $true
    $taskRecord['critical_original_and_clone_inputs_verified'] = $true
    $taskRecord['critical_client_inputs'] = $taskInputs
    $taskRecord['route_mode'] = 'process-environment-proxy-probe'
    $taskRecord['proxy_url'] = $taskProxy
    $taskRecord | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $taskRun 'client-observation.json') -Encoding UTF8
    $taskProcess.Dispose()
} catch {
    @{code='PROFILE_OR_OBSERVATION_FAILED';message=$_.Exception.Message} | ConvertTo-Json |
        Set-Content -LiteralPath (Join-Path $taskRun 'failure.json') -Encoding UTF8
    exit 1
}
