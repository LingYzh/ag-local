param(
    [ValidateSet('TokenObserve','Preview')][string]$Mode = 'TokenObserve',
    [switch]$Child,
    [string]$RunId
)

# ASCII source. This launcher observes one local token-login request and never
# treats a matching local token as SDK acceptance.
$ErrorActionPreference = 'Stop'
$taskShell = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
$taskScript = 'D:\ag-local\tools\lab\start-client-token-observation.ps1'
$taskRoot = 'D:\ag-local-lab'
$taskRepo = 'D:\ag-local'
$taskPlanPath = 'D:\ag-local-lab\data\5.3.1-307-321\sdk-token-probe.json'
$taskManifestPath = 'D:\ag-local-lab\data\5.3.1-307-321\sdk-token-phase-manifest.json'
$taskConfigPath = 'D:\ag-local-lab\data\5.3.1-307-321\sdk-token-probe-config.json'
$taskConfigSourceRoot = 'D:\ag-local\qa\h05\local-token-20261014-a'
$taskSeedPath = 'D:\ag-local-lab\data\5.3.1-307-321\local-sdk-cache-seed.json'
$taskInitializer = 'D:\ag-local\tools\lab\initialize-client-sdk-cache.ps1'
$taskPlanMode = 'tls-token-probe'
$taskPlanFields = @(
    'format_version','tuple','address','port','instance_id','manifest_sha256','prior_run_id','prior_summary_sha256',
    'probe_mode','certificate_thumbprint','certificate_der_sha256','trust_ownership_sha256','base_response_sha256','trust_tool_sha256',
    'open_certificate_thumbprint','open_certificate_der_sha256','open_trust_ownership_sha256','open_trust_tool_sha256',
    'update_response_sha256','resource_index_sha256','local_sdk_cache_seed_sha256','local_seed_id','cache_initializer_sha256'
)
$taskManifestRootFields = @(
    'format_version','phase','disabled_phases','listeners','handlers','required_roles','artifacts','entry',
    'modules','runtime','environment','cwd','bootstrap'
)
$taskArtifactRoles = @(
    'sdk_probe_config','base_tls_certificate_pem','base_tls_private_key_pem','open_tls_certificate_pem',
    'open_tls_private_key_pem','sdk_base_response','sdk_update_response','sdk_resource_index','local_sdk_cache_seed'
)
$taskHandlers = @(
    'CONNECT prod-api-activity.ys4fun.com:443',
    'CONNECT open.ys4fun.com:443',
    'GET /__ag_local_probe/status',
    'GET https://prod-api-activity.ys4fun.com/skzy-activity/gateway/get?action=base&version=307',
    'GET https://open.ys4fun.com/mix-sdk-api/pass/game/updateversion/getLatest',
    'GET /pc/resources/assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes',
    'OBSERVE GET https://open.ys4fun.com/sdk-api/pass/user/loginByToken',
    'OBSERVE POST https://open.ys4fun.com/sdk-api/pass/user/loginByToken'
)

function Test-TaskExactFields {
    param($Value, [string[]]$Expected)
    if ($null -eq $Value -or $Value -isnot [Management.Automation.PSCustomObject]) { return $false }
    $taskNames = @($Value.PSObject.Properties | ForEach-Object { [string]$_.Name })
    if ($taskNames.Count -ne $Expected.Count) { return $false }
    return (@(Compare-Object -CaseSensitive ($Expected | Sort-Object) ($taskNames | Sort-Object)).Count -eq 0)
}

function Assert-TaskRoutePlan {
    param($Plan)
    if (-not (Test-TaskExactFields $Plan $taskPlanFields) -or
        ($Plan.format_version -isnot [int] -and $Plan.format_version -isnot [long]) -or $Plan.format_version -ne 1 -or
        $Plan.address -isnot [string] -or $Plan.address -cne '127.0.0.1' -or
        $Plan.probe_mode -isnot [string] -or $Plan.probe_mode -cne $taskPlanMode -or
        ($Plan.port -isnot [int] -and $Plan.port -isnot [long]) -or $Plan.port -lt 1024 -or $Plan.port -gt 65535 -or
        $Plan.instance_id -isnot [string] -or $Plan.instance_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
        $Plan.prior_run_id -isnot [string] -or $Plan.prior_run_id -cne '4a1f56a5-39c5-4ce6-abb0-e6a3482d6e28' -or
        -not (Test-TaskExactFields $Plan.tuple @('app','resource','version')) -or
        ($Plan.tuple.app -isnot [int] -and $Plan.tuple.app -isnot [long]) -or
        ($Plan.tuple.resource -isnot [int] -and $Plan.tuple.resource -isnot [long]) -or
        $Plan.tuple.version -isnot [string] -or $Plan.tuple.app -ne 307 -or
        $Plan.tuple.resource -ne 321 -or $Plan.tuple.version -cne '5.3.1') {
        throw 'Invalid SDK token observation plan.'
    }
    foreach ($name in @(
        'manifest_sha256','prior_summary_sha256','certificate_der_sha256','trust_ownership_sha256','base_response_sha256',
        'trust_tool_sha256','open_certificate_der_sha256','open_trust_ownership_sha256','open_trust_tool_sha256',
        'update_response_sha256','resource_index_sha256','local_sdk_cache_seed_sha256','cache_initializer_sha256'
    )) {
        if ($Plan.$name -isnot [string] -or $Plan.$name -cnotmatch '\A[0-9a-f]{64}\z') { throw 'Invalid SDK token observation hash.' }
    }
    if ($Plan.local_seed_id -isnot [string] -or
        $Plan.local_seed_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\z') {
        throw 'Invalid local SDK seed identifier.'
    }
    $taskPins = @{
        certificate_thumbprint='B3D4A7023FDF454E7261EE4420EF96CB69597D9C'
        certificate_der_sha256='963f076f38e90d52d01f4970b5af4f6f048a0ac76d1303463976ca171735aa78'
        base_response_sha256='5b196d306d21eea522611864434960fdf1f954008b09260fe748bfd1ebd5130b'
        open_certificate_thumbprint='ECF960484B1E2AC14EA7F9E246C3CCB0BC0A87F6'
        open_certificate_der_sha256='05d8e56f851b47070f0b6c14f30e78b2843c66f5b9c24951353f8744d6aecdea'
        update_response_sha256='39854c9575744de564785f4602ebb447b47934b97a7e621fabd0c27c80b45516'
        resource_index_sha256='35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda'
    }
    foreach ($name in $taskPins.Keys) {
        if ($Plan.$name -isnot [string] -or $Plan.$name -cne $taskPins[$name]) { throw 'SDK token artifact identity mismatch.' }
    }
}

function Assert-TaskTokenHealthIdentity {
    param($Plan, $Health)
    Assert-TaskRoutePlan $Plan
    $taskHealthFields = @(
        'instance','manifest_sha256','mode','sdk_passed','hall_passed','business_passed','business_acceptance',
        'local_sdk_cache_seed_sha256','local_seed_id'
    )
    if (-not (Test-TaskExactFields $Health $taskHealthFields) -or
        $Health.instance -isnot [string] -or $Health.instance -cne $Plan.instance_id -or
        $Health.manifest_sha256 -isnot [string] -or $Health.manifest_sha256 -cne $Plan.manifest_sha256 -or
        $Health.mode -isnot [string] -or $Health.mode -cne $taskPlanMode -or
        $Health.sdk_passed -isnot [bool] -or $Health.sdk_passed -ne $false -or
        $Health.hall_passed -isnot [bool] -or $Health.hall_passed -ne $false -or
        $Health.business_passed -isnot [bool] -or $Health.business_passed -ne $false -or
        $Health.business_acceptance -isnot [bool] -or $Health.business_acceptance -ne $false -or
        $Health.local_sdk_cache_seed_sha256 -isnot [string] -or $Health.local_sdk_cache_seed_sha256 -cne $Plan.local_sdk_cache_seed_sha256 -or
        $Health.local_seed_id -isnot [string] -or $Health.local_seed_id -cne $Plan.local_seed_id) {
        throw 'SDK token service health identity mismatch.'
    }
}

function Test-TaskTokenConfigSourcePath {
    param([string]$Path)
    $taskConfigSourcePattern = '\A' + [regex]::Escape($taskConfigSourceRoot) + '\\token-[a-z0-9-]{1,64}\\sdk-probe-config\.json\z'
    return ($Path -cmatch $taskConfigSourcePattern)
}

function Assert-TaskTokenManifest {
    param($Plan, $Manifest)
    if (-not (Test-TaskExactFields $Manifest $taskManifestRootFields) -or
        ($Manifest.format_version -isnot [int] -and $Manifest.format_version -isnot [long]) -or $Manifest.format_version -ne 1 -or
        $Manifest.phase -isnot [string] -or $Manifest.phase -cne 'sdk' -or
        $Manifest.entry -isnot [string] -or $Manifest.entry -cne 'v5_server.business.h05_tls_token_probe') {
        throw 'SDK token manifest identity mismatch.'
    }
    $taskDisabled = @('gateway','authentication','initialization','hall')
    if ($Manifest.disabled_phases -isnot [array] -or $Manifest.disabled_phases.Count -ne $taskDisabled.Count -or
        @(Compare-Object -CaseSensitive $taskDisabled @($Manifest.disabled_phases)).Count -ne 0) {
        throw 'SDK token manifest must keep future phases disabled.'
    }
    if ($Manifest.required_roles -isnot [array] -or $Manifest.required_roles.Count -ne $taskArtifactRoles.Count -or
        @(Compare-Object -CaseSensitive ($taskArtifactRoles | Sort-Object) (@($Manifest.required_roles) | Sort-Object)).Count -ne 0 -or
        -not (Test-TaskExactFields $Manifest.artifacts $taskArtifactRoles)) {
        throw 'SDK token manifest artifact roles mismatch.'
    }
    if ($Manifest.listeners -isnot [array] -or $Manifest.listeners.Count -ne 1 -or
        -not (Test-TaskExactFields $Manifest.listeners[0] @('capability','address','port')) -or
        $Manifest.listeners[0].capability -isnot [string] -or $Manifest.listeners[0].capability -cne 'sdk' -or
        $Manifest.listeners[0].address -isnot [string] -or $Manifest.listeners[0].address -cne '127.0.0.1' -or
        ($Manifest.listeners[0].port -isnot [int] -and $Manifest.listeners[0].port -isnot [long]) -or
        $Manifest.listeners[0].port -ne $Plan.port) {
        throw 'SDK token manifest listener mismatch.'
    }
    if (-not (Test-TaskExactFields $Manifest.handlers @('sdk')) -or
        $Manifest.handlers.sdk -isnot [array] -or $Manifest.handlers.sdk.Count -ne $taskHandlers.Count -or
        @(Compare-Object -CaseSensitive $taskHandlers @($Manifest.handlers.sdk)).Count -ne 0) {
        throw 'SDK token manifest handler set mismatch.'
    }
    if ($Manifest.modules -isnot [Management.Automation.PSCustomObject] -or
        $null -eq $Manifest.modules.PSObject.Properties['v5_server.business.h05_tls_token_probe']) {
        throw 'SDK token entry is absent from the manifest module map.'
    }
    $taskConfigArtifact = $Manifest.artifacts.sdk_probe_config
    if ($taskConfigArtifact -isnot [Management.Automation.PSCustomObject] -or
        $taskConfigArtifact.path -isnot [string] -or -not (Test-TaskTokenConfigSourcePath $taskConfigArtifact.path) -or
        $taskConfigArtifact.sha256 -isnot [string] -or $taskConfigArtifact.sha256 -cnotmatch '\A[0-9a-f]{64}\z') {
        throw 'SDK token manifest config source binding mismatch.'
    }
    $taskSeedArtifact = $Manifest.artifacts.local_sdk_cache_seed
    if ($taskSeedArtifact -isnot [Management.Automation.PSCustomObject] -or
        $taskSeedArtifact.path -isnot [string] -or $taskSeedArtifact.path -cne $taskSeedPath -or
        $taskSeedArtifact.sha256 -isnot [string] -or $taskSeedArtifact.sha256 -cne $Plan.local_sdk_cache_seed_sha256) {
        throw 'SDK token manifest seed artifact mismatch.'
    }
}

function Assert-TaskTokenProbeConfig {
    param($Plan, $Manifest, $Config)
    $taskConfigFields = @(
        'format_version','tuple','mode','base_certificate_der_sha256','open_certificate_der_sha256',
        'base_response_sha256','update_response_sha256','resource_index_sha256','local_sdk_cache_seed_sha256'
    )
    if (-not (Test-TaskExactFields $Config $taskConfigFields) -or
        ($Config.format_version -isnot [int] -and $Config.format_version -isnot [long]) -or $Config.format_version -ne 1 -or
        -not (Test-TaskExactFields $Config.tuple @('app','resource','version')) -or
        ($Config.tuple.app -isnot [int] -and $Config.tuple.app -isnot [long]) -or
        ($Config.tuple.resource -isnot [int] -and $Config.tuple.resource -isnot [long]) -or
        $Config.tuple.version -isnot [string] -or $Config.tuple.app -ne 307 -or
        $Config.tuple.resource -ne 321 -or $Config.tuple.version -cne '5.3.1' -or
        $Config.mode -isnot [string] -or $Config.mode -cne $taskPlanMode -or
        $Config.base_certificate_der_sha256 -isnot [string] -or
        $Config.open_certificate_der_sha256 -isnot [string] -or
        $Config.base_response_sha256 -isnot [string] -or
        $Config.update_response_sha256 -isnot [string] -or
        $Config.resource_index_sha256 -isnot [string] -or
        $Config.local_sdk_cache_seed_sha256 -isnot [string] -or
        $Config.base_certificate_der_sha256 -cne $Plan.certificate_der_sha256 -or
        $Config.open_certificate_der_sha256 -cne $Plan.open_certificate_der_sha256 -or
        $Config.base_response_sha256 -cne $Plan.base_response_sha256 -or
        $Config.update_response_sha256 -cne $Plan.update_response_sha256 -or
        $Config.resource_index_sha256 -cne $Plan.resource_index_sha256 -or
        $Config.local_sdk_cache_seed_sha256 -cne $Plan.local_sdk_cache_seed_sha256) {
        throw 'SDK token runtime config identity mismatch.'
    }
}

function Assert-TaskPlainPath {
    param([string]$Path, [switch]$AllowMissingLeaf)
    if ([string]::IsNullOrWhiteSpace($Path)) { throw 'Empty path refused.' }
    $taskFullPath = [IO.Path]::GetFullPath($Path)
    $taskCursor = $taskFullPath
    if ($AllowMissingLeaf -and -not (Test-Path -LiteralPath $taskCursor)) {
        $taskParent = [IO.Directory]::GetParent($taskCursor)
        if ($null -eq $taskParent) { throw 'Path root is invalid.' }
        $taskCursor = $taskParent.FullName
    }
    while ($null -ne $taskCursor) {
        if (Test-Path -LiteralPath $taskCursor) {
            $taskItem = Get-Item -LiteralPath $taskCursor -Force
            if (($taskItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Reparse path refused.' }
            if ($taskItem -is [IO.FileInfo]) { $taskCursor = $taskItem.DirectoryName }
            else { $taskCursor = $taskItem.Parent.FullName }
        } else {
            $taskParent = [IO.Directory]::GetParent($taskCursor)
            if ($null -eq $taskParent) { $taskCursor = $null }
            else { $taskCursor = $taskParent.FullName }
        }
    }
}

function Get-TaskJsonFile {
    param([string]$Path, [long]$MaximumBytes = 0)
    Assert-TaskPlainPath $Path
    if ($MaximumBytes -gt 0 -and (Get-Item -LiteralPath $Path -Force).Length -gt $MaximumBytes) { throw 'Bounded JSON file exceeds its limit.' }
    return (Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json)
}

function Get-TaskBoundFileHash {
    param([string]$Path)
    Assert-TaskPlainPath $Path
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-TaskRouteHealth {
    param($Plan)
    Assert-TaskRoutePlan $Plan
    $taskRequest = [Net.HttpWebRequest]::Create(('http://127.0.0.1:' + $Plan.port + '/__ag_local_probe/status'))
    $taskRequest.Proxy = $null
    $taskRequest.Timeout = 5000
    $taskRequest.ReadWriteTimeout = 5000
    $taskRequest.AllowAutoRedirect = $false
    $taskRequest.Headers.Add('X-AGLocal-Instance', $Plan.instance_id)
    $taskResponse = $taskRequest.GetResponse()
    try {
        $taskStream = $taskResponse.GetResponseStream()
        $taskBuffer = New-Object byte[] 4097
        $taskOffset = 0
        while ($taskOffset -lt $taskBuffer.Length) {
            $taskCount = $taskStream.Read($taskBuffer, $taskOffset, $taskBuffer.Length - $taskOffset)
            if ($taskCount -eq 0) { break }
            $taskOffset += $taskCount
        }
        if ($taskOffset -gt 4096) { throw 'Health response exceeds limit.' }
        $taskHealth = [Text.Encoding]::UTF8.GetString($taskBuffer, 0, $taskOffset) | ConvertFrom-Json
    } finally { $taskResponse.Dispose() }
    Assert-TaskTokenHealthIdentity $Plan $taskHealth
    return $taskHealth
}

function Test-TaskLoopbackListener {
    param([int]$Port)
    $taskClient = New-Object Net.Sockets.TcpClient
    $taskAsync = $null
    try {
        $taskAsync = $taskClient.BeginConnect('127.0.0.1', $Port, $null, $null)
        if (-not $taskAsync.AsyncWaitHandle.WaitOne(750)) { return $false }
        $taskClient.EndConnect($taskAsync)
        return $true
    } catch { return $false }
    finally {
        if ($null -ne $taskAsync) { $taskAsync.AsyncWaitHandle.Close() }
        $taskClient.Dispose()
    }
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

function Assert-TaskTokenStaticBindings {
    param($Plan)
    Assert-TaskRoutePlan $Plan
    $taskManifestHash = Get-TaskBoundFileHash $taskManifestPath
    if ($taskManifestHash -cne $Plan.manifest_sha256) { throw 'SDK token phase manifest changed.' }
    $taskManifest = Get-TaskJsonFile $taskManifestPath 16777216
    Assert-TaskTokenManifest $Plan $taskManifest
    $taskConfigHash = Get-TaskBoundFileHash $taskConfigPath
    if ($taskConfigHash -cne $taskManifest.artifacts.sdk_probe_config.sha256) { throw 'SDK token config artifact changed.' }
    $taskConfig = Get-TaskJsonFile $taskConfigPath 4096
    Assert-TaskTokenProbeConfig $Plan $taskManifest $taskConfig
    if ((Get-Item -LiteralPath $taskSeedPath -Force).Length -gt 8192 -or
        (Get-TaskBoundFileHash $taskSeedPath) -cne $Plan.local_sdk_cache_seed_sha256) { throw 'Local SDK seed snapshot changed.' }
    if ((Get-TaskBoundFileHash $taskInitializer) -cne $Plan.cache_initializer_sha256) { throw 'SDK cache initializer changed.' }

    $taskSummaryPath = 'D:\ag-local\docs\refactor\validation\h04-h06\client-observation-04.json'
    if ((Get-TaskBoundFileHash $taskSummaryPath) -cne $Plan.prior_summary_sha256) { throw 'Prior resource observation changed.' }
    $taskSummary = Get-TaskJsonFile $taskSummaryPath
    if ($taskSummary.run_id -cne $Plan.prior_run_id -or
        $taskSummary.status -cne 'sdk_initialization_completed_resource_index_download_blocked' -or
        $taskSummary.acceptance.sdk_passed -isnot [bool] -or $taskSummary.acceptance.sdk_passed -ne $false -or
        $taskSummary.acceptance.base_configuration_accepted -isnot [bool] -or $taskSummary.acceptance.base_configuration_accepted -ne $true -or
        $taskSummary.acceptance.sdk_initialization_completed -isnot [bool] -or $taskSummary.acceptance.sdk_initialization_completed -ne $true -or
        $taskSummary.ownership.tested_profile_matches_prior_verification -isnot [bool] -or $taskSummary.ownership.tested_profile_matches_prior_verification -ne $true -or
        $taskSummary.probe_binding.base_response_sha256 -cne $Plan.base_response_sha256) {
        throw 'The recorded anonymous resource boundary is required.'
    }
    $taskPriorRoot = Join-Path $taskRoot ('logs\5.3.1-307-321\' + $Plan.prior_run_id)
    $taskRequiredRecords = @('profile-probe.json','helper-status.json','client-observation.json')
    $taskRecords = @($taskSummary.input_records | Where-Object { $_.name -cin $taskRequiredRecords })
    if ($taskRecords.Count -ne 3 -or
        @(Compare-Object -CaseSensitive ($taskRequiredRecords | Sort-Object) (@($taskRecords.name) | Sort-Object)).Count -ne 0) {
        throw 'Exact prior profile and observation records are required.'
    }
    foreach ($taskRecord in $taskRecords) {
        if ($taskRecord.sha256 -isnot [string] -or $taskRecord.sha256 -cnotmatch '\A[0-9a-f]{64}\z' -or
            (Get-TaskBoundFileHash (Join-Path $taskPriorRoot $taskRecord.name)) -cne $taskRecord.sha256) {
            throw 'Prior profile or observation record changed.'
        }
    }
    $taskBindings = @(
        @{Path='D:\ag-local-lab\data\5.3.1-307-321\tls-base-20261012-b\server-cert.cer';Hash=$Plan.certificate_der_sha256},
        @{Path='D:\ag-local-lab\data\5.3.1-307-321\tls-base-20261012-b\trust-ownership.json';Hash=$Plan.trust_ownership_sha256},
        @{Path='D:\ag-local\tools\lab\client-certificate-trust.ps1';Hash=$Plan.trust_tool_sha256},
        @{Path='D:\ag-local-lab\data\5.3.1-307-321\tls-startup-20261012-c\server-cert.cer';Hash=$Plan.open_certificate_der_sha256},
        @{Path='D:\ag-local-lab\data\5.3.1-307-321\tls-startup-20261012-c\trust-ownership.json';Hash=$Plan.open_trust_ownership_sha256},
        @{Path='D:\ag-local\tools\lab\client-startup-certificate-trust.ps1';Hash=$Plan.open_trust_tool_sha256}
    )
    foreach ($taskBinding in $taskBindings) {
        if ((Get-TaskBoundFileHash $taskBinding.Path) -cne $taskBinding.Hash) { throw 'TLS trust or certificate binding changed.' }
    }
    foreach ($taskInput in (Get-TaskProtectedInputs)) {
        foreach ($taskInputRoot in @('D:\AetherGazerStarter\AetherGazer','D:\ag-local-lab\clients\5.3.1-307-321')) {
            if ((Get-TaskBoundFileHash (Join-Path $taskInputRoot $taskInput.Path)) -cne $taskInput.SHA) {
                throw 'Protected original or clone input changed.'
            }
        }
    }
    $taskOwnerPath = Join-Path $taskRoot 'isolation-user-AGLocalLab.json'
    $taskOwner = Get-TaskJsonFile $taskOwnerPath
    if ($taskOwner.provisioned -isnot [bool] -or -not $taskOwner.provisioned -or
        $taskOwner.account_enabled -isnot [bool] -or -not $taskOwner.account_enabled -or
        $taskOwner.user_name -isnot [string] -or $taskOwner.user_name -cne 'AGLocalLab' -or
        $taskOwner.sid -isnot [string] -or $taskOwner.sid -cnotmatch '\AS-1-5-21-(\d+-){3}\d+\z') {
        throw 'Provisioned isolated lab ownership record required.'
    }
    return $taskOwner
}

function Assert-TaskNetworkGuard {
    $taskGuardPath = Join-Path $taskRoot 'network-guard.json'
    $taskGuard = Get-TaskJsonFile $taskGuardPath
    if ($taskGuard.applied -isnot [bool] -or -not $taskGuard.applied -or
        $taskGuard.group -isnot [string] -or $taskGuard.group -cne 'AG-Local-531-Isolated-Client' -or
        $null -ne $taskGuard.removed_utc -or @($taskGuard.programs).Count -ne 3) {
        throw 'Applied loopback-only client network guard required.'
    }
    foreach ($taskProgram in $taskGuard.programs) {
        Assert-TaskPlainPath $taskProgram.Path
        if ($taskProgram.SHA -isnot [string] -or $taskProgram.SHA -cnotmatch '\A[0-9a-f]{64}\z' -or
            (Get-TaskBoundFileHash $taskProgram.Path) -cne $taskProgram.SHA) { throw 'Network guard executable binding changed.' }
        $taskRule = @(Get-NetFirewallRule -Name $taskProgram.Rule -PolicyStore ActiveStore -ErrorAction Stop)
        if ($taskRule.Count -ne 1) { throw 'Owned client firewall rule is missing.' }
        $taskApplication = $taskRule[0] | Get-NetFirewallApplicationFilter
        if ([string]$taskRule[0].Enabled -cne 'True' -or [string]$taskRule[0].Action -cne 'Block' -or
            [string]$taskRule[0].Direction -cne 'Outbound' -or $taskRule[0].Group -cne $taskGuard.group -or
            $taskApplication.Program -cne $taskProgram.Path) { throw 'Owned client firewall rule drifted.' }
    }
    $taskNetworkTool = 'D:\ag-local\tools\lab\client-network-guard.ps1'
    Assert-TaskPlainPath $taskNetworkTool
    & $taskShell -NoProfile -NonInteractive -EP Bypass -File $taskNetworkTool -Mode Verify 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Full read-only network guard verification failed.' }
}

function Assert-TaskCloneClosed {
    $taskCloneExe = 'D:\ag-local-lab\clients\5.3.1-307-321\AetherGazer.exe'
    $taskProcesses = @(Get-CimInstance -ClassName Win32_Process -Filter "Name = 'AetherGazer.exe'" -ErrorAction Stop)
    foreach ($taskProcessRow in $taskProcesses) {
        if ($taskProcessRow.ExecutablePath -isnot [string] -or [string]::IsNullOrWhiteSpace($taskProcessRow.ExecutablePath)) {
            throw 'AetherGazer process path is unknown; close it normally before continuing.'
        }
        try { $taskExecutablePath = [IO.Path]::GetFullPath($taskProcessRow.ExecutablePath) }
        catch { throw 'AetherGazer process path could not be verified.' }
        if ([string]::Equals($taskExecutablePath, $taskCloneExe, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'The exact isolated clone is running; close it normally before continuing.'
        }
    }
}

function Start-TaskOwnedProcess {
    param([Diagnostics.ProcessStartInfo]$StartInfo)
    if ($StartInfo.UseShellExecute) { throw 'Direct process creation required.' }
    $taskProcess = New-Object Diagnostics.Process
    $taskProcess.StartInfo = $StartInfo
    try {
        if (-not $taskProcess.Start()) { throw 'Process start failed.' }
        return $taskProcess
    } catch {
        $taskProcess.Dispose()
        throw
    }
}

function Wait-TaskHelperProcess {
    param($Process, [int]$TimeoutMilliseconds = 60000)
    if (-not $Process.WaitForExit($TimeoutMilliseconds)) { throw 'Credential helper timed out; do not retry or infer client state.' }
    $taskExitCode = $Process.ExitCode
    if ($null -eq $taskExitCode -or $taskExitCode -isnot [int]) { throw 'Credential helper exit code is unavailable.' }
    return $taskExitCode
}

function Set-TaskHelperEnvironment {
    param([Diagnostics.ProcessStartInfo]$StartInfo, [string]$ProfilePath, [string]$TemporaryPath)
    $StartInfo.EnvironmentVariables.Remove('PSModulePath') | Out-Null
    $taskDrive = [IO.Path]::GetPathRoot($ProfilePath).TrimEnd('\')
    $StartInfo.EnvironmentVariables['USERPROFILE'] = $ProfilePath
    $StartInfo.EnvironmentVariables['APPDATA'] = Join-Path $ProfilePath 'AppData\Roaming'
    $StartInfo.EnvironmentVariables['LOCALAPPDATA'] = Join-Path $ProfilePath 'AppData\Local'
    $StartInfo.EnvironmentVariables['HOMEDRIVE'] = $taskDrive
    $StartInfo.EnvironmentVariables['HOMEPATH'] = $ProfilePath.Substring($taskDrive.Length)
    $StartInfo.EnvironmentVariables['TEMP'] = $TemporaryPath
    $StartInfo.EnvironmentVariables['TMP'] = $TemporaryPath
}

function Write-TaskJsonCreateNew {
    param([string]$Path, $Value)
    Assert-TaskPlainPath $Path -AllowMissingLeaf
    $taskJson = ConvertTo-Json -InputObject $Value -Depth 8
    $taskBytes = (New-Object Text.UTF8Encoding($false)).GetBytes($taskJson + [Environment]::NewLine)
    $taskStream = [IO.File]::Open($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try {
        $taskStream.Write($taskBytes, 0, $taskBytes.Length)
        $taskStream.Flush($true)
    } finally { $taskStream.Dispose() }
}

function Get-TaskActualProfile {
    param($Owner)
    $taskIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($taskIdentity.User.Value -cne $Owner.sid -or
        -not [string]::Equals(($taskIdentity.Name.Split('\')[-1]), 'AGLocalLab', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Wrong actual isolated lab process identity.'
    }
    $taskProfileKey = 'Registry::HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\' + $Owner.sid
    $taskProfile = [Environment]::ExpandEnvironmentVariables((Get-ItemProperty -LiteralPath $taskProfileKey -Name ProfileImagePath -ErrorAction Stop).ProfileImagePath)
    if ($taskProfile -cne 'C:\Users\AGLocalLab' -or $taskProfile -ceq 'C:\Users\AnnaC') { throw 'Unexpected isolated profile mapping.' }
    if (-not ('AGLocalTokenKnownFolder' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class AGLocalTokenKnownFolder {
    [DllImport("shell32.dll", CharSet=CharSet.Unicode)]
    public static extern int SHGetKnownFolderPath(ref Guid id, uint flags, IntPtr token, out IntPtr path);
}
'@ | Out-Null
    }
    $taskLocalId = [Guid]'F1B32785-6FBA-4FCF-9D55-7B8E7F157091'
    $taskLowId = [Guid]'A520A1A4-1780-4FF6-BD18-167343C5AF16'
    $taskLocalPointer = [IntPtr]::Zero
    $taskLowPointer = [IntPtr]::Zero
    try {
        if ([AGLocalTokenKnownFolder]::SHGetKnownFolderPath([ref]$taskLocalId, 0, [IntPtr]::Zero, [ref]$taskLocalPointer) -ne 0 -or
            [AGLocalTokenKnownFolder]::SHGetKnownFolderPath([ref]$taskLowId, 0, [IntPtr]::Zero, [ref]$taskLowPointer) -ne 0) {
            throw 'Actual Local or LocalLow folder resolution failed.'
        }
        $taskLocal = [Runtime.InteropServices.Marshal]::PtrToStringUni($taskLocalPointer)
        $taskLocalLow = [Runtime.InteropServices.Marshal]::PtrToStringUni($taskLowPointer)
    } finally {
        if ($taskLocalPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::FreeCoTaskMem($taskLocalPointer) }
        if ($taskLowPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::FreeCoTaskMem($taskLowPointer) }
    }
    $taskExpectedLocal = Join-Path $taskProfile 'AppData\Local'
    $taskExpectedLow = Join-Path $taskProfile 'AppData\LocalLow'
    if ($taskLocal -cne $taskExpectedLocal -or $taskLocalLow -cne $taskExpectedLow) { throw 'Actual Local or LocalLow path mismatch.' }
    Assert-TaskPlainPath $taskProfile
    Assert-TaskPlainPath $taskLocal
    Assert-TaskPlainPath $taskLocalLow
    $taskHiveLoaded = Test-Path -LiteralPath ('Registry::HKEY_USERS\' + $Owner.sid)
    if (-not $taskHiveLoaded) { throw 'Actual lab user registry hive is not loaded.' }
    return [pscustomobject]@{
        sid = $taskIdentity.User.Value
        profile = $taskProfile
        local = $taskLocal
        local_low = $taskLocalLow
        hive_loaded = $taskHiveLoaded
        game_hkcu_exists = [bool](Test-Path -LiteralPath 'Registry::HKEY_CURRENT_USER\Software\yongshi\AetherGazer')
        game_profile_exists = [bool](Test-Path -LiteralPath (Join-Path $taskLocalLow 'yongshi\AetherGazer'))
    }
}

function Assert-TaskPriorProfileMatch {
    param($Plan, $Profile)
    $taskPriorPath = Join-Path (Join-Path $taskRoot ('logs\5.3.1-307-321\' + $Plan.prior_run_id)) 'profile-probe.json'
    $taskPriorProbe = Get-TaskJsonFile $taskPriorPath
    if ($taskPriorProbe.sid -cne $Profile.sid -or $taskPriorProbe.profile -cne $Profile.profile -or
        $taskPriorProbe.local_low -cne $Profile.local_low) { throw 'Actual profile differs from prior verified lab profile.' }
}

function Invoke-TaskCertificateVerify {
    param([string]$TrustTool, [string]$ExpectedThumbprint, [string]$ExpectedCertificateHash, $Owner)
    $taskCertRunId = [Guid]::NewGuid().ToString('D').ToLowerInvariant()
    $taskCertRun = Join-Path $taskRoot ('logs\5.3.1-307-321\cert-' + $taskCertRunId)
    Assert-TaskPlainPath $taskCertRun -AllowMissingLeaf
    New-Item -Path $taskCertRun -ItemType Directory | Out-Null
    Assert-TaskPlainPath $taskCertRun
    & $taskShell -NoProfile -NonInteractive -EP Bypass -File $TrustTool -Mode Verify -Child -RunId $taskCertRunId 2>&1 | Out-Null
    $taskTrustExitCode = $LASTEXITCODE
    $taskTrustResultPath = Join-Path $taskCertRun 'trust-result.json'
    if ($taskTrustExitCode -ne 0 -or (Test-Path -LiteralPath (Join-Path $taskCertRun 'failure.json')) -or
        -not (Test-Path -LiteralPath $taskTrustResultPath -PathType Leaf)) {
        throw 'Actual lab certificate store verification failed.'
    }
    $taskTrustResult = Get-TaskJsonFile $taskTrustResultPath
    if (-not (Test-TaskExactFields $taskTrustResult @('format_version','mode','sid','thumbprint','certificate_sha256','store','verified','client_started')) -or
        ($taskTrustResult.format_version -isnot [int] -and $taskTrustResult.format_version -isnot [long]) -or $taskTrustResult.format_version -ne 1 -or
        $taskTrustResult.mode -cne 'Verify' -or $taskTrustResult.sid -cne $Owner.sid -or
        $taskTrustResult.thumbprint -cne $ExpectedThumbprint -or $taskTrustResult.certificate_sha256 -cne $ExpectedCertificateHash -or
        $taskTrustResult.store -cne 'CurrentUser/Root' -or $taskTrustResult.verified -isnot [bool] -or -not $taskTrustResult.verified -or
        $taskTrustResult.client_started -isnot [bool] -or $taskTrustResult.client_started) {
        throw 'Certificate verification receipt did not bind the lab token and pinned certificate.'
    }
    return $taskCertRunId
}

function Invoke-TaskSdkCacheVerify {
    param($Plan, [string]$ObservationRun)
    if ((Get-TaskBoundFileHash $taskInitializer) -cne $Plan.cache_initializer_sha256 -or
        (Get-TaskBoundFileHash $taskSeedPath) -cne $Plan.local_sdk_cache_seed_sha256) {
        throw 'SDK initializer or seed changed before Verify.'
    }
    $taskVerifyRunId = [Guid]::NewGuid().ToString('D').ToLowerInvariant()
    $taskVerifyRun = Join-Path $taskRoot ('logs\5.3.1-307-321\sdk-cache-' + $taskVerifyRunId)
    $taskVerifyTemp = Join-Path $taskVerifyRun 'temp'
    Assert-TaskPlainPath $taskVerifyRun -AllowMissingLeaf
    New-Item -Path $taskVerifyRun -ItemType Directory | Out-Null
    Assert-TaskPlainPath $taskVerifyRun
    Assert-TaskPlainPath $taskVerifyTemp -AllowMissingLeaf
    New-Item -Path $taskVerifyTemp -ItemType Directory | Out-Null
    Assert-TaskPlainPath $taskVerifyTemp
    $taskPreviousTemp = $env:TEMP
    $taskPreviousTmp = $env:TMP
    try {
        $env:TEMP = $taskVerifyTemp
        $env:TMP = $taskVerifyTemp
        & $taskShell -NoProfile -NonInteractive -EP Bypass -File $taskInitializer -Mode Verify -Child -RunId $taskVerifyRunId -SeedSHA $Plan.local_sdk_cache_seed_sha256 2>&1 | Out-Null
        $taskVerifyExitCode = $LASTEXITCODE
    } finally {
        $env:TEMP = $taskPreviousTemp
        $env:TMP = $taskPreviousTmp
    }
    $taskResultPath = Join-Path $taskVerifyRun 'result.json'
    $taskFailurePath = Join-Path $taskVerifyRun 'failure.json'
    $taskReceiptPath = 'D:\ag-local-lab\data\5.3.1-307-321\SDK-cache-ownership.json'
    if ($taskVerifyExitCode -ne 0 -or (Test-Path -LiteralPath $taskFailurePath) -or
        -not (Test-Path -LiteralPath $taskResultPath -PathType Leaf) -or
        -not (Test-Path -LiteralPath $taskReceiptPath -PathType Leaf)) {
        throw 'SDK cache Verify did not return a success receipt.'
    }
    Assert-TaskPlainPath $taskResultPath
    Assert-TaskPlainPath $taskReceiptPath
    $taskResult = Get-Content -LiteralPath $taskResultPath -Raw | ConvertFrom-Json
    $taskResultFields = @('format_version','mode','cache_semantics','cache_created','cache_verified','cache_removed',
        'ownership_receipt_created','removal_receipt_created','sdk_acceptance_confirmed','client_started')
    if (-not (Test-TaskExactFields $taskResult $taskResultFields) -or
        ($taskResult.format_version -isnot [int] -and $taskResult.format_version -isnot [long]) -or $taskResult.format_version -ne 1 -or
        $taskResult.mode -cne 'Verify' -or $taskResult.cache_semantics -cne 'trial-hypothesis-not-SDK-accepted' -or
        $taskResult.cache_created -isnot [bool] -or $taskResult.cache_created -or
        $taskResult.cache_verified -isnot [bool] -or -not $taskResult.cache_verified -or
        $taskResult.cache_removed -isnot [bool] -or $taskResult.cache_removed -or
        $taskResult.ownership_receipt_created -isnot [bool] -or $taskResult.ownership_receipt_created -or
        $taskResult.removal_receipt_created -isnot [bool] -or $taskResult.removal_receipt_created -or
        $taskResult.sdk_acceptance_confirmed -isnot [bool] -or $taskResult.sdk_acceptance_confirmed -or
        $taskResult.client_started -isnot [bool] -or $taskResult.client_started) {
        throw 'SDK cache Verify success receipt is invalid.'
    }
    $taskReceipt = [ordered]@{
        format_version = 1
        run_id = $taskVerifyRunId
        mode = 'Verify'
        cache_verified = $true
        sdk_acceptance_confirmed = $false
        client_started = $false
    }
    Write-TaskJsonCreateNew (Join-Path $ObservationRun 'cache-verification.json') $taskReceipt
    return $taskVerifyRunId
}

function Write-TaskSafeFailure {
    param([string]$Path, [string]$Stage)
    try {
        Write-TaskJsonCreateNew $Path ([ordered]@{format_version=1;code='TOKEN_OBSERVATION_FAILED';stage=$Stage})
    } catch { }
}

function Assert-TaskCacheVerificationRecord {
    param($Record)
    if (-not (Test-TaskExactFields $Record @('format_version','run_id','mode','cache_verified','sdk_acceptance_confirmed','client_started')) -or
        ($Record.format_version -isnot [int] -and $Record.format_version -isnot [long]) -or $Record.format_version -ne 1 -or
        $Record.run_id -isnot [string] -or $Record.run_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
        $Record.mode -cne 'Verify' -or $Record.cache_verified -isnot [bool] -or -not $Record.cache_verified -or
        $Record.sdk_acceptance_confirmed -isnot [bool] -or $Record.sdk_acceptance_confirmed -or
        $Record.client_started -isnot [bool] -or $Record.client_started) {
        throw 'SDK cache verification record is invalid.'
    }
}

function Assert-TaskTokenClientReceipt {
    param($Plan, [string]$ExpectedRunId, $Record)
    $taskClientFields = @(
        'format_version','run_id','mode','client_started','client_start_utc','probe_mode','probe_instance',
        'probe_manifest_sha256','local_sdk_cache_seed_sha256','local_seed_id','cache_verify_run_id',
        'base_certificate_verify_run_id','open_certificate_verify_run_id','critical_original_and_clone_inputs_verified',
        'critical_client_inputs','network_guard_verified','proxy_mode','proxy_endpoint','observed_request','expected_http_status',
        'sdk_passed','hall_passed','business_passed','business_acceptance','token_login_acceptance'
    )
    if (-not (Test-TaskExactFields $Record $taskClientFields) -or
        ($Record.format_version -isnot [int] -and $Record.format_version -isnot [long]) -or $Record.format_version -ne 1 -or
        $Record.run_id -cne $ExpectedRunId -or $Record.mode -cne 'TokenObserve' -or
        $Record.client_started -isnot [bool] -or -not $Record.client_started -or
        $Record.client_start_utc -isnot [string] -or
        $Record.probe_mode -cne $taskPlanMode -or $Record.probe_instance -cne $Plan.instance_id -or
        $Record.probe_manifest_sha256 -cne $Plan.manifest_sha256 -or
        $Record.local_sdk_cache_seed_sha256 -cne $Plan.local_sdk_cache_seed_sha256 -or $Record.local_seed_id -cne $Plan.local_seed_id -or
        $Record.cache_verify_run_id -isnot [string] -or $Record.cache_verify_run_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
        $Record.base_certificate_verify_run_id -isnot [string] -or $Record.base_certificate_verify_run_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
        $Record.open_certificate_verify_run_id -isnot [string] -or $Record.open_certificate_verify_run_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
        $Record.critical_original_and_clone_inputs_verified -isnot [bool] -or -not $Record.critical_original_and_clone_inputs_verified -or
        @($Record.critical_client_inputs).Count -ne 5 -or
        $Record.network_guard_verified -isnot [bool] -or -not $Record.network_guard_verified -or
        $Record.proxy_mode -cne 'loopback-process-environment-only' -or
        $Record.proxy_endpoint -cne ('http://127.0.0.1:' + $Plan.port) -or
        $Record.observed_request -cne 'GET-or-POST /sdk-api/pass/user/loginByToken; refusal-only' -or
        ($Record.expected_http_status -isnot [int] -and $Record.expected_http_status -isnot [long]) -or $Record.expected_http_status -ne 400 -or
        $Record.sdk_passed -isnot [bool] -or $Record.sdk_passed -or
        $Record.hall_passed -isnot [bool] -or $Record.hall_passed -or
        $Record.business_passed -isnot [bool] -or $Record.business_passed -or
        $Record.business_acceptance -isnot [bool] -or $Record.business_acceptance -or
        $Record.token_login_acceptance -isnot [bool] -or $Record.token_login_acceptance) {
        throw 'Token observation record is invalid or claims acceptance.'
    }
    foreach ($taskExpectedInput in (Get-TaskProtectedInputs)) {
        $taskMatches = @($Record.critical_client_inputs | Where-Object { $_.Path -ceq $taskExpectedInput.Path -and $_.SHA -ceq $taskExpectedInput.SHA })
        if ($taskMatches.Count -ne 1) { throw 'Token observation record is missing a protected input binding.' }
    }
    foreach ($taskInputRow in $Record.critical_client_inputs) {
        if (-not (Test-TaskExactFields $taskInputRow @('Path','SHA')) -or
            $taskInputRow.Path -isnot [string] -or $taskInputRow.SHA -isnot [string]) {
            throw 'Token observation record contains an invalid protected input row.'
        }
    }
}

if ($Child -and ($Mode -ne 'TokenObserve' -or $RunId -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z')) {
    throw 'Child mode requires a parent-managed token observation run.'
}
if (-not $Child -and $RunId) { throw 'Run identifier is parent-managed.' }

Assert-TaskPlainPath $taskRoot
Assert-TaskPlainPath 'D:\ag-local-lab\data\5.3.1-307-321'
Assert-TaskPlainPath 'D:\ag-local-lab\logs\5.3.1-307-321'
$taskPlan = Get-TaskJsonFile $taskPlanPath
Assert-TaskRoutePlan $taskPlan
$taskOwner = Assert-TaskTokenStaticBindings $taskPlan

if (-not $Child -and $Mode -eq 'Preview') {
    $taskHealthVerified = $false
    if (Test-TaskLoopbackListener $taskPlan.port) {
        Get-TaskRouteHealth $taskPlan | Out-Null
        $taskHealthVerified = $true
    }
    [ordered]@{
        format_version = 1
        mode = 'Preview'
        plan_valid = $true
        static_bindings_verified = $true
        service_health_verified = $taskHealthVerified
        profile_cache_read = $false
        credentials_requested = $false
        helper_started = $false
        client_started = $false
        sdk_acceptance_confirmed = $false
    } | ConvertTo-Json -Compress
    exit 0
}

if (-not $Child) {
    if ($Mode -ne 'TokenObserve') { throw 'Unsupported parent mode.' }
    Get-TaskRouteHealth $taskPlan | Out-Null
    Assert-TaskNetworkGuard
    $taskAccountName = [Environment]::MachineName + '\AGLocalLab'
    $taskCredential = $null
    $taskHelper = $null
    $taskRun = $null
    $taskStage = 'credential'
    try {
        $taskCredential = Get-Credential -UserName $taskAccountName -Message 'Enter only the isolated AGLocalLab account password; do not enter SDK credentials.'
        if ($null -eq $taskCredential -or $taskCredential.UserName -cne $taskAccountName) { throw 'Exact isolated lab credential required.' }
        $RunId = [Guid]::NewGuid().ToString('D').ToLowerInvariant()
        $taskRun = Join-Path $taskRoot ('logs\5.3.1-307-321\' + $RunId)
        Assert-TaskPlainPath $taskRun -AllowMissingLeaf
        New-Item -Path $taskRun -ItemType Directory | Out-Null
        Assert-TaskPlainPath $taskRun
        $taskRunTemp = Join-Path $taskRun 'temp'
        Assert-TaskPlainPath $taskRunTemp -AllowMissingLeaf
        New-Item -Path $taskRunTemp -ItemType Directory | Out-Null
        Assert-TaskPlainPath $taskRunTemp

        $taskStage = 'helper_start'
        $taskStartInfo = New-Object Diagnostics.ProcessStartInfo
        $taskStartInfo.FileName = $taskShell
        $taskStartInfo.Arguments = '-NoProfile -NonInteractive -EP Bypass -File "' + $taskScript + '" -Mode TokenObserve -Child -RunId ' + $RunId
        $taskStartInfo.UseShellExecute = $false
        $taskStartInfo.LoadUserProfile = $true
        $taskStartInfo.WorkingDirectory = $taskRoot
        $taskStartInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
        Set-TaskHelperEnvironment $taskStartInfo 'C:\Users\AGLocalLab' $taskRunTemp
        $taskStartInfo.Domain = [Environment]::MachineName
        $taskStartInfo.UserName = 'AGLocalLab'
        $taskStartInfo.Password = $taskCredential.Password
        $taskHelper = Start-TaskOwnedProcess $taskStartInfo
        $taskCredential.Password.Dispose()
        $taskStage = 'helper_wait'
        $taskExitCode = Wait-TaskHelperProcess $taskHelper
        Write-TaskJsonCreateNew (Join-Path $taskRun 'helper-status.json') ([ordered]@{
            format_version = 1
            mode = 'TokenObserve'
            helper_exit_code = $taskExitCode
        })
        $taskFailurePath = Join-Path $taskRun 'failure.json'
        if ($taskExitCode -ne 0 -or (Test-Path -LiteralPath $taskFailurePath) -or
            -not (Test-Path -LiteralPath (Join-Path $taskRun 'profile-probe.json') -PathType Leaf) -or
            -not (Test-Path -LiteralPath (Join-Path $taskRun 'cache-verification.json') -PathType Leaf) -or
            -not (Test-Path -LiteralPath (Join-Path $taskRun 'client-observation.json') -PathType Leaf)) {
            throw 'Token observation helper did not complete successfully; inspect safe run metadata.'
        }
        Assert-TaskPlainPath (Join-Path $taskRun 'profile-probe.json')
        Assert-TaskPlainPath (Join-Path $taskRun 'cache-verification.json')
        Assert-TaskPlainPath (Join-Path $taskRun 'client-observation.json')
        Assert-TaskCacheVerificationRecord (Get-TaskJsonFile (Join-Path $taskRun 'cache-verification.json'))
        Assert-TaskTokenClientReceipt $taskPlan $RunId (Get-TaskJsonFile (Join-Path $taskRun 'client-observation.json'))
    } catch {
        if ($null -ne $taskRun) { Write-TaskSafeFailure (Join-Path $taskRun 'parent-failure.json') $taskStage }
        throw 'Token observation failed; inspect safe run metadata. No client state was inferred.'
    } finally {
        if ($null -ne $taskHelper) { $taskHelper.Dispose() }
        if ($null -ne $taskCredential) { $taskCredential.Password.Dispose() }
    }
    Write-Output ('Run directory: ' + $taskRun)
    exit 0
}

$taskRun = Join-Path $taskRoot ('logs\5.3.1-307-321\' + $RunId)
$taskRunTemp = Join-Path $taskRun 'temp'
$taskFailurePath = Join-Path $taskRun 'failure.json'
$taskStage = 'child_preflight'
try {
    Assert-TaskPlainPath $taskRun
    Assert-TaskPlainPath $taskRunTemp
    foreach ($taskName in @('profile-probe.json','cache-verification.json','client-observation.json','failure.json')) {
        if (Test-Path -LiteralPath (Join-Path $taskRun $taskName)) { throw 'New parent-managed run directory required.' }
    }
    if ($env:USERPROFILE -cne 'C:\Users\AGLocalLab' -or
        $env:APPDATA -cne 'C:\Users\AGLocalLab\AppData\Roaming' -or
        $env:LOCALAPPDATA -cne 'C:\Users\AGLocalLab\AppData\Local' -or
        $env:HOMEDRIVE -cne 'C:' -or $env:HOMEPATH -cne '\Users\AGLocalLab' -or
        $env:TEMP -cne $taskRunTemp -or $env:TMP -cne $taskRunTemp) {
        throw 'Credential helper environment contract failed.'
    }
    $taskStage = 'static_bindings'
    $taskOwner = Assert-TaskTokenStaticBindings $taskPlan
    $taskStage = 'actual_profile'
    $taskProfile = Get-TaskActualProfile $taskOwner
    Assert-TaskPriorProfileMatch $taskPlan $taskProfile
    $taskStage = 'clone_precheck'
    Assert-TaskCloneClosed
    $taskStage = 'route_health'
    Get-TaskRouteHealth $taskPlan | Out-Null
    $taskStage = 'network_guard'
    Assert-TaskNetworkGuard
    $taskStage = 'base_certificate_verify'
    $taskBaseTrustTool = 'D:\ag-local\tools\lab\client-certificate-trust.ps1'
    $taskBaseCertRunId = Invoke-TaskCertificateVerify $taskBaseTrustTool $taskPlan.certificate_thumbprint $taskPlan.certificate_der_sha256 $taskOwner
    $taskStage = 'open_certificate_verify'
    $taskOpenTrustTool = 'D:\ag-local\tools\lab\client-startup-certificate-trust.ps1'
    $taskOpenCertRunId = Invoke-TaskCertificateVerify $taskOpenTrustTool $taskPlan.open_certificate_thumbprint $taskPlan.open_certificate_der_sha256 $taskOwner
    $taskProfileRecord = [ordered]@{
        format_version = 1
        run_id = $RunId
        sid = $taskProfile.sid
        profile = $taskProfile.profile
        local = $taskProfile.local
        local_low = $taskProfile.local_low
        user_hive_loaded = $taskProfile.hive_loaded
        game_hkcu_exists = $taskProfile.game_hkcu_exists
        game_profile_exists = $taskProfile.game_profile_exists
        prior_profile_matched = $true
        created_utc = [DateTime]::UtcNow.ToString('o')
    }
    Write-TaskJsonCreateNew (Join-Path $taskRun 'profile-probe.json') $taskProfileRecord

    $taskStage = 'cache_verify'
    Assert-TaskCloneClosed
    $taskVerifyRunId = Invoke-TaskSdkCacheVerify $taskPlan $taskRun
    $taskStage = 'pre_client_health'
    $taskOwner = Assert-TaskTokenStaticBindings $taskPlan
    $taskProfile = Get-TaskActualProfile $taskOwner
    Assert-TaskPriorProfileMatch $taskPlan $taskProfile
    Assert-TaskCloneClosed
    Get-TaskRouteHealth $taskPlan | Out-Null
    Assert-TaskNetworkGuard

    $taskClient = 'D:\ag-local-lab\clients\5.3.1-307-321\AetherGazer.exe'
    $taskClientDirectory = Split-Path -Parent $taskClient
    Assert-TaskPlainPath $taskClient
    if ((Get-TaskBoundFileHash $taskClient) -cne '99a8b1f556afbe881025ba8c771ad6b2680984130232639c137f428918673524') {
        throw 'Isolated client executable changed.'
    }
    Assert-TaskCloneClosed
    Assert-TaskPlainPath (Join-Path $taskRun 'Player.log') -AllowMissingLeaf
    $taskGameInfo = New-Object Diagnostics.ProcessStartInfo
    $taskGameInfo.FileName = $taskClient
    $taskGameInfo.Arguments = '-logFile "' + (Join-Path $taskRun 'Player.log') + '"'
    $taskGameInfo.UseShellExecute = $false
    $taskGameInfo.WorkingDirectory = $taskClientDirectory
    $taskGameInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Normal
    $taskGameInfo.EnvironmentVariables.Remove('PSModulePath') | Out-Null
    $taskProxy = 'http://127.0.0.1:' + $taskPlan.port
    $taskGameInfo.EnvironmentVariables['http_proxy'] = $taskProxy
    $taskGameInfo.EnvironmentVariables['https_proxy'] = $taskProxy
    $taskGameInfo.EnvironmentVariables['all_proxy'] = $taskProxy
    $taskGameInfo.EnvironmentVariables['no_proxy'] = ''
    $taskStage = 'client_start'
    $taskGameProcess = Start-TaskOwnedProcess $taskGameInfo
    $taskStartedUtc = [DateTime]::UtcNow.ToString('o')
    $taskClientRecord = [ordered]@{
        format_version = 1
        run_id = $RunId
        mode = 'TokenObserve'
        client_started = $true
        client_start_utc = $taskStartedUtc
        probe_mode = $taskPlanMode
        probe_instance = $taskPlan.instance_id
        probe_manifest_sha256 = $taskPlan.manifest_sha256
        local_sdk_cache_seed_sha256 = $taskPlan.local_sdk_cache_seed_sha256
        local_seed_id = $taskPlan.local_seed_id
        cache_verify_run_id = $taskVerifyRunId
        base_certificate_verify_run_id = $taskBaseCertRunId
        open_certificate_verify_run_id = $taskOpenCertRunId
        critical_original_and_clone_inputs_verified = $true
        critical_client_inputs = @(Get-TaskProtectedInputs)
        network_guard_verified = $true
        proxy_mode = 'loopback-process-environment-only'
        proxy_endpoint = $taskProxy
        observed_request = 'GET-or-POST /sdk-api/pass/user/loginByToken; refusal-only'
        expected_http_status = 400
        sdk_passed = $false
        hall_passed = $false
        business_passed = $false
        business_acceptance = $false
        token_login_acceptance = $false
    }
    Write-TaskJsonCreateNew (Join-Path $taskRun 'client-observation.json') $taskClientRecord
    $taskGameProcess.Dispose()
    exit 0
} catch {
    Write-TaskSafeFailure $taskFailurePath $taskStage
    exit 1
}
