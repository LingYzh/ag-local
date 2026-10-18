param(
    [ValidateSet('AuthenticationLogin','Preview')][string]$Mode = 'AuthenticationLogin',
    [switch]$Child,
    [string]$RunId
)

# ASCII source for Windows PowerShell 5.1 and PowerShell 7+.
$ErrorActionPreference = 'Stop'
$taskShell = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
$taskScript = 'D:\ag-local\tools\lab\start-client-authentication-login.ps1'
$taskRoot = 'D:\ag-local-lab'
$taskRepo = 'D:\ag-local'
$taskDataRoot = Join-Path $taskRoot 'data\5.3.1-307-321'
$taskOutputParent = Join-Path $taskRoot 'logs\5.3.1-307-321'
$taskPlanPath = Join-Path $taskDataRoot 'sdk-authentication-login.json'
$taskManifestPath = Join-Path $taskDataRoot 'sdk-authentication-login-phase-manifest.json'
$taskConfigPath = Join-Path $taskDataRoot 'sdk-authentication-login-config.json'
$taskSdkResponsePath = Join-Path $taskDataRoot 'sdk-token-response.json'
$taskConfigSourceRoot = 'D:\ag-local\qa\h05\local-token-login-20261014-a'
$taskMixIdentityMasterPath = Join-Path $taskConfigSourceRoot 'local-mix-identity-v2.json'
$taskSessionConfigMasterPath = Join-Path $taskConfigSourceRoot 'local-authentication-session.json'
$taskVoicePackageListMasterPath = Join-Path $taskConfigSourceRoot 'voice-manifest-source-20261016-b\voice_package_list_307_321.bytes'
$taskVoiceHashJaMasterPath = Join-Path $taskConfigSourceRoot 'voice-index-source-20261016-a\voice_hash_ja_30700321.bytes'
$taskVoiceHashZhMasterPath = Join-Path $taskConfigSourceRoot 'voice-index-source-20261016-a\voice_hash_zh_30700321.bytes'
$taskSeedPath = Join-Path $taskDataRoot 'local-sdk-cache-seed.json'
$taskMixIdentityPath = Join-Path $taskDataRoot 'local-mix-identity-v2.json'
$taskSessionConfigPath = Join-Path $taskDataRoot 'local-authentication-session.json'
$taskVoicePackageListPath = Join-Path $taskDataRoot 'voice_package_list_307_321.bytes'
$taskVoiceHashJaPath = Join-Path $taskDataRoot 'voice_hash_ja_30700321.bytes'
$taskVoiceHashZhPath = Join-Path $taskDataRoot 'voice_hash_zh_30700321.bytes'
$taskSchemaPath = Join-Path $taskRepo 'v5_server\artifacts\app307-resource321-static\schema.json'
$taskCacheOwnershipPath = Join-Path $taskDataRoot 'SDK-cache-ownership.json'
$taskInitializer = Join-Path $taskRepo 'tools\lab\initialize-client-sdk-cache.ps1'
$taskNetworkTool = Join-Path $taskRepo 'tools\lab\client-network-guard.ps1'
$taskBaseTrustTool = Join-Path $taskRepo 'tools\lab\client-certificate-trust.ps1'
$taskOpenTrustTool = Join-Path $taskRepo 'tools\lab\client-startup-certificate-trust.ps1'
$taskPlanMode = 'tls-local-authentication'
$taskSessionMode = 'tls-local-authentication'
$taskMixConfigMode = 'tls-mix-login'
$taskSchemaSHA256 = '917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0'
$taskGatewayChannelId = 9
$taskGatewayAppId = 'bd2fc85f8ecd35fd13deec46560bb36a'
$taskGatewayPlatformType = 3
$taskExpectedProfile = 'C:\Users\AGLocalLab'
$taskExpectedLocal = Join-Path $taskExpectedProfile 'AppData\Local'
$taskExpectedLocalLow = Join-Path $taskExpectedProfile 'AppData\LocalLow'
$taskExpectedSdkDirectory = Join-Path $taskExpectedLocalLow 'yongshi\AetherGazer'
$taskExpectedClient = Join-Path $taskRoot 'clients\5.3.1-307-321\AetherGazer.exe'
$taskMaximumPlanBytes = 32768
$taskMaximumManifestBytes = 16777216
$taskMaximumConfigBytes = 4096
$taskMaximumSeedBytes = 8192
$taskMaximumResponseBytes = 16384
$taskMaximumMixIdentityBytes = 8192
$taskMaximumVoicePackageListBytes = 107
$taskMaximumVoiceHashJaBytes = 52342
$taskMaximumVoiceHashZhBytes = 317410
$taskMaximumSchemaBytes = 33554432
$taskMaximumJsonBytes = 4194304
$taskPlanFields = @(
    'format_version','tuple','address','port','instance_id','manifest_sha256','prior_run_id','prior_summary_sha256',
    'probe_mode','certificate_thumbprint','certificate_der_sha256','trust_ownership_sha256','base_response_sha256','trust_tool_sha256',
    'open_certificate_thumbprint','open_certificate_der_sha256','open_trust_ownership_sha256','open_trust_tool_sha256',
    'update_response_sha256','resource_index_sha256','local_sdk_cache_seed_sha256','local_seed_id','cache_initializer_sha256',
    'sdk_token_response_sha256','local_mix_identity_sha256','local_session_config_sha256','schema_sha256',
    'voice_package_list_sha256','voice_hash_ja_sha256','voice_hash_zh_sha256','gateway_port','game_port'
)
$taskManifestRootFields = @(
    'format_version','phase','disabled_phases','listeners','handlers','required_roles','artifacts','entry',
    'modules','runtime','environment','cwd','bootstrap'
)
$taskArtifactRoles = @(
    'sdk_probe_config','base_tls_certificate_pem','base_tls_private_key_pem','open_tls_certificate_pem',
    'open_tls_private_key_pem','sdk_base_response','sdk_update_response','sdk_resource_index','local_sdk_cache_seed',
    'sdk_token_response','local_mix_identity','schema','local_session_config',
    'voice_package_list','voice_hash_ja','voice_hash_zh'
)
$taskHandlers = @(
    'CONNECT prod-api-activity.ys4fun.com:443',
    'CONNECT open.ys4fun.com:443',
    'GET /__ag_local_probe/status',
    'GET https://prod-api-activity.ys4fun.com/skzy-activity/gateway/get?action=base&version=307',
    'GET https://open.ys4fun.com/mix-sdk-api/pass/game/updateversion/getLatest',
    'GET /pc/resources/assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes',
    'POST https://open.ys4fun.com/sdk-api/pass/user/loginByToken',
    'OBSERVE GET https://open.ys4fun.com/mix-sdk-api/pass/user/login',
    'POST https://open.ys4fun.com/mix-sdk-api/pass/user/login',
    'POST https://open.ys4fun.com/sdk-api/pass/syscfg/getIndulgeLimitCfgInfo',
    'GET https://prod-api-activity.ys4fun.com/skzy-activity/gateway/get?action=server&version=307&mixId=<local>',
    'GET /pc/resources/voice_package_list_307_321.bytes',
    'GET /pc/resources/voice_hash_ja_30700321.bytes',
    'GET /pc/resources/voice_hash_zh_30700321.bytes'
)

function Test-TaskExactFields {
    param([object]$Value, [string[]]$Expected)
    if ($null -eq $Value -or $Value -isnot [Management.Automation.PSCustomObject]) { return $false }
    $taskNames = @($Value.PSObject.Properties | ForEach-Object { [string]$_.Name })
    if ($taskNames.Count -ne $Expected.Count) { return $false }
    foreach ($taskExpectedName in $Expected) {
        if (-not ($taskNames -ccontains $taskExpectedName)) { return $false }
    }
    return $true
}

function Test-TaskExactStringSet {
    param([object]$Actual, [string[]]$Expected)
    if ($Actual -isnot [array] -or $Actual.Count -ne $Expected.Count) { return $false }
    foreach ($taskExpectedItem in $Expected) {
        if (-not ($Actual -ccontains $taskExpectedItem)) { return $false }
    }
    foreach ($taskActualItem in $Actual) {
        if ($taskActualItem -isnot [string] -or -not ($Expected -ccontains $taskActualItem)) { return $false }
    }
    return $true
}

function Test-TaskIntegerValue {
    param([object]$Value)
    if ($null -eq $Value -or $Value -is [bool]) { return $false }
    return ($Value -is [byte] -or $Value -is [sbyte] -or $Value -is [int16] -or
        $Value -is [uint16] -or $Value -is [int32] -or $Value -is [uint32] -or
        $Value -is [int64] -or $Value -is [uint64])
}

function Test-TaskSha256 {
    param([object]$Value)
    return ($Value -is [string] -and $Value -cmatch '\A[0-9a-f]{64}\z')
}

function Assert-TaskRoutePlan {
    param([object]$Plan)
    if (-not (Test-TaskExactFields $Plan $taskPlanFields) -or
        -not (Test-TaskIntegerValue $Plan.format_version) -or $Plan.format_version -ne 1 -or
        -not (Test-TaskExactFields $Plan.tuple @('app','resource','version')) -or
        -not (Test-TaskIntegerValue $Plan.tuple.app) -or $Plan.tuple.app -ne 307 -or
        -not (Test-TaskIntegerValue $Plan.tuple.resource) -or $Plan.tuple.resource -ne 321 -or
        $Plan.tuple.version -isnot [string] -or $Plan.tuple.version -cne '5.3.1' -or
        $Plan.address -isnot [string] -or $Plan.address -cne '127.0.0.1' -or
        -not (Test-TaskIntegerValue $Plan.port) -or $Plan.port -ne 18183 -or
        $Plan.instance_id -isnot [string] -or $Plan.instance_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
        $Plan.prior_run_id -isnot [string] -or $Plan.prior_run_id -cne '4a1f56a5-39c5-4ce6-abb0-e6a3482d6e28' -or
        $Plan.probe_mode -isnot [string] -or $Plan.probe_mode -cne $taskPlanMode -or
        -not (Test-TaskIntegerValue $Plan.gateway_port) -or $Plan.gateway_port -ne 18184 -or
        -not (Test-TaskIntegerValue $Plan.game_port) -or $Plan.game_port -ne 18185 -or
        $Plan.gateway_port -eq $Plan.port -or $Plan.game_port -eq $Plan.port -or $Plan.gateway_port -eq $Plan.game_port) {
        throw 'Invalid SDK authentication-login plan.'
    }
    foreach ($taskHashName in @(
        'manifest_sha256','prior_summary_sha256','certificate_der_sha256','trust_ownership_sha256','base_response_sha256',
        'trust_tool_sha256','open_certificate_der_sha256','open_trust_ownership_sha256','open_trust_tool_sha256',
        'update_response_sha256','resource_index_sha256','local_sdk_cache_seed_sha256','cache_initializer_sha256',
        'sdk_token_response_sha256','local_mix_identity_sha256','local_session_config_sha256','schema_sha256',
        'voice_package_list_sha256','voice_hash_ja_sha256','voice_hash_zh_sha256'
    )) {
        if (-not (Test-TaskSha256 $Plan.$taskHashName)) { throw 'Invalid SDK authentication-login artifact hash.' }
    }
    if ($Plan.local_seed_id -isnot [string] -or
        $Plan.local_seed_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\z' -or
        $Plan.certificate_thumbprint -isnot [string] -or $Plan.certificate_thumbprint -cne 'B3D4A7023FDF454E7261EE4420EF96CB69597D9C' -or
        $Plan.certificate_der_sha256 -cne '963f076f38e90d52d01f4970b5af4f6f048a0ac76d1303463976ca171735aa78' -or
        $Plan.base_response_sha256 -cne '5b196d306d21eea522611864434960fdf1f954008b09260fe748bfd1ebd5130b' -or
        $Plan.open_certificate_thumbprint -isnot [string] -or $Plan.open_certificate_thumbprint -cne 'ECF960484B1E2AC14EA7F9E246C3CCB0BC0A87F6' -or
        $Plan.open_certificate_der_sha256 -cne '05d8e56f851b47070f0b6c14f30e78b2843c66f5b9c24951353f8744d6aecdea' -or
        $Plan.update_response_sha256 -cne '39854c9575744de564785f4602ebb447b47934b97a7e621fabd0c27c80b45516' -or
        $Plan.resource_index_sha256 -cne '35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda' -or
        $Plan.voice_package_list_sha256 -cne '91e9b8bac5aaf8ea1de1cd287b2abee261c8023d5e4acf05539f997bc64fabc9' -or
        $Plan.voice_hash_ja_sha256 -cne '6546a6c6e405e22c9e5d068c30b2fe9d4bc543a060108a0900ab55086d4132ee' -or
        $Plan.voice_hash_zh_sha256 -cne 'c3785aa94114cbe0b8394fff74ed241136de84ce1bea869a72d62ee4958c3550' -or
        $Plan.cache_initializer_sha256 -cne 'b4235180eb50ace9ee9c359a9cacb5119b1978cff29cef2936c24b230e8d111e' -or
        $Plan.schema_sha256 -cne $taskSchemaSHA256) {
        throw 'SDK authentication-login plan does not match the reviewed token probe boundary.'
    }
}

function Assert-TaskMixHealthIdentity {
    param([object]$Plan, [object]$Health)
    Assert-TaskRoutePlan $Plan
    $taskHealthFields = @(
        'instance','manifest_sha256','mode','sdk_passed','hall_passed','business_passed','business_acceptance',
        'local_sdk_cache_seed_sha256','local_seed_id','sdk_token_response_sha256','local_mix_identity_sha256',
        'local_session_config_sha256','schema_sha256','voice_package_list_sha256','voice_hash_ja_sha256','voice_hash_zh_sha256'
    )
    if (-not (Test-TaskExactFields $Health $taskHealthFields) -or
        $Health.instance -isnot [string] -or $Health.instance -cne $Plan.instance_id -or
        $Health.manifest_sha256 -isnot [string] -or $Health.manifest_sha256 -cne $Plan.manifest_sha256 -or
        $Health.mode -isnot [string] -or $Health.mode -cne $taskPlanMode -or
        $Health.sdk_passed -isnot [bool] -or $Health.sdk_passed -or
        $Health.hall_passed -isnot [bool] -or $Health.hall_passed -or
        $Health.business_passed -isnot [bool] -or $Health.business_passed -or
        $Health.business_acceptance -isnot [bool] -or $Health.business_acceptance -or
        $Health.local_sdk_cache_seed_sha256 -isnot [string] -or $Health.local_sdk_cache_seed_sha256 -cne $Plan.local_sdk_cache_seed_sha256 -or
        $Health.local_seed_id -isnot [string] -or $Health.local_seed_id -cne $Plan.local_seed_id -or
        $Health.sdk_token_response_sha256 -isnot [string] -or $Health.sdk_token_response_sha256 -cne $Plan.sdk_token_response_sha256 -or
        $Health.local_mix_identity_sha256 -isnot [string] -or $Health.local_mix_identity_sha256 -cne $Plan.local_mix_identity_sha256 -or
        $Health.local_session_config_sha256 -isnot [string] -or $Health.local_session_config_sha256 -cne $Plan.local_session_config_sha256 -or
        $Health.voice_package_list_sha256 -isnot [string] -or $Health.voice_package_list_sha256 -cne $Plan.voice_package_list_sha256 -or
        $Health.voice_hash_ja_sha256 -isnot [string] -or $Health.voice_hash_ja_sha256 -cne $Plan.voice_hash_ja_sha256 -or
        $Health.voice_hash_zh_sha256 -isnot [string] -or $Health.voice_hash_zh_sha256 -cne $Plan.voice_hash_zh_sha256 -or
        $Health.schema_sha256 -isnot [string] -or $Health.schema_sha256 -cne $Plan.schema_sha256) {
        throw 'SDK authentication-login service health identity mismatch.'
    }
}

function Get-TaskMixSourceDirectory {
    param([string]$Path)
    $taskPattern = '\A' + [regex]::Escape($taskConfigSourceRoot) + '\\(authentication-login-[a-z0-9-]{1,64})\\sdk-probe-config\.json\z'
    $taskMatch = [regex]::Match($Path, $taskPattern, [Text.RegularExpressions.RegexOptions]::CultureInvariant)
    if (-not $taskMatch.Success) { throw 'SDK authentication-login manifest config source path is outside the approved private root.' }
    return (Join-Path $taskConfigSourceRoot $taskMatch.Groups[1].Value)
}

function Assert-TaskMixManifest {
    param([object]$Plan, [object]$Manifest)
    if (-not (Test-TaskExactFields $Manifest $taskManifestRootFields) -or
        -not (Test-TaskIntegerValue $Manifest.format_version) -or $Manifest.format_version -ne 1 -or
        $Manifest.phase -isnot [string] -or $Manifest.phase -cne 'authentication' -or
        $Manifest.entry -isnot [string] -or $Manifest.entry -cne 'v5_server.business.h06_local_authentication' -or
        $Manifest.cwd -isnot [string] -or -not [IO.Path]::IsPathRooted($Manifest.cwd) -or
        -not $Manifest.cwd.StartsWith($taskConfigSourceRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'SDK authentication-login manifest identity mismatch.'
    }
    if (-not (Test-TaskExactStringSet $Manifest.disabled_phases @('initialization','hall'))) {
        throw 'SDK authentication-login manifest must keep initialization and hall disabled.'
    }
    if (-not (Test-TaskExactStringSet $Manifest.required_roles $taskArtifactRoles) -or
        -not (Test-TaskExactFields $Manifest.artifacts $taskArtifactRoles)) {
        throw 'SDK authentication-login manifest artifact role set mismatch.'
    }
    if ($Manifest.listeners -isnot [array] -or $Manifest.listeners.Count -ne 3) {
        throw 'SDK authentication-login manifest listener set mismatch.'
    }
    $taskListenerContracts = @(
        @{capability='sdk';port=$Plan.port},
        @{capability='gateway';port=$Plan.gateway_port},
        @{capability='authentication';port=$Plan.game_port}
    )
    for ($taskIndex = 0; $taskIndex -lt $taskListenerContracts.Count; $taskIndex++) {
        $taskListener = $Manifest.listeners[$taskIndex]
        $taskExpectedListener = $taskListenerContracts[$taskIndex]
        if (-not (Test-TaskExactFields $taskListener @('capability','address','port')) -or
            $taskListener.capability -isnot [string] -or $taskListener.capability -cne $taskExpectedListener.capability -or
            $taskListener.address -isnot [string] -or $taskListener.address -cne '127.0.0.1' -or
            -not (Test-TaskIntegerValue $taskListener.port) -or $taskListener.port -ne $taskExpectedListener.port) {
            throw 'SDK authentication-login manifest listener binding mismatch.'
        }
    }
    if (-not (Test-TaskExactFields $Manifest.handlers @('sdk','gateway','authentication')) -or
        $Manifest.handlers.sdk -isnot [array] -or $Manifest.handlers.sdk.Count -ne $taskHandlers.Count -or
        $Manifest.handlers.gateway -isnot [array] -or $Manifest.handlers.gateway.Count -ne 1 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.gateway[0]) -or $Manifest.handlers.gateway[0] -ne 10038 -or
        $Manifest.handlers.authentication -isnot [array] -or $Manifest.handlers.authentication.Count -ne 2 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[0]) -or $Manifest.handlers.authentication[0] -ne 10042 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[1]) -or $Manifest.handlers.authentication[1] -ne 10200) {
        throw 'SDK authentication-login manifest handler set mismatch.'
    }
    for ($taskIndex = 0; $taskIndex -lt $taskHandlers.Count; $taskIndex++) {
        if ($Manifest.handlers.sdk[$taskIndex] -isnot [string] -or $Manifest.handlers.sdk[$taskIndex] -cne $taskHandlers[$taskIndex]) {
            throw 'SDK authentication-login manifest handler order or route mismatch.'
        }
    }
    $taskModuleNames = @(
        'v5_server','v5_server.business','v5_server.business.h06_session','v5_server.network',
        'v5_server.network.codec','v5_server.network.framing','v5_server.business.h05_tls_base_probe',
        'v5_server.business.h05_tls_resources_probe','v5_server.business.local_sdk_cache_seed',
        'v5_server.business.h05_tls_token_probe','v5_server.business.h05_tls_token_login',
        'v5_server.business.h05_tls_mix_login','v5_server.business.local_mix_identity',
        'v5_server.business.h06_local_login','v5_server.business.h06_local_voice_login',
        'v5_server.business.h06_local_authentication'
    )
    $taskModulePaths = @(
        (Join-Path $taskRepo 'v5_server\__init__.py'),
        (Join-Path $taskRepo 'v5_server\business\__init__.py'),
        (Join-Path $taskRepo 'v5_server\business\h06_session.py'),
        (Join-Path $taskRepo 'v5_server\network\__init__.py'),
        (Join-Path $taskRepo 'v5_server\network\codec.py'),
        (Join-Path $taskRepo 'v5_server\network\framing.py'),
        (Join-Path $taskRepo 'v5_server\business\h05_tls_base_probe.py'),
        (Join-Path $taskRepo 'v5_server\business\h05_tls_resources_probe.py'),
        (Join-Path $taskRepo 'v5_server\business\local_sdk_cache_seed.py'),
        (Join-Path $taskRepo 'v5_server\business\h05_tls_token_probe.py'),
        (Join-Path $taskRepo 'v5_server\business\h05_tls_token_login.py'),
        (Join-Path $taskRepo 'v5_server\business\h05_tls_mix_login.py'),
        (Join-Path $taskRepo 'v5_server\business\local_mix_identity.py'),
        (Join-Path $taskRepo 'v5_server\business\h06_local_login.py'),
        (Join-Path $taskRepo 'v5_server\business\h06_local_voice_login.py'),
        (Join-Path $taskRepo 'v5_server\business\h06_local_authentication.py')
    )
    if ($Manifest.modules -isnot [Management.Automation.PSCustomObject] -or
        -not (Test-TaskExactFields $Manifest.modules $taskModuleNames) -or
        $Manifest.runtime -isnot [Management.Automation.PSCustomObject] -or
        $Manifest.environment -isnot [Management.Automation.PSCustomObject] -or
        $Manifest.bootstrap -isnot [Management.Automation.PSCustomObject]) {
        throw 'SDK authentication-login module or runtime manifest entry is invalid.'
    }
    if (-not (Test-TaskExactFields $Manifest.runtime @('executable','base_prefix','search_paths','files','lock')) -or
        -not (Test-TaskExactFields $Manifest.runtime.executable @('path','sha256')) -or
        $Manifest.runtime.executable.path -isnot [string] -or -not [IO.Path]::IsPathRooted($Manifest.runtime.executable.path) -or
        -not (Test-TaskSha256 $Manifest.runtime.executable.sha256) -or
        $Manifest.runtime.base_prefix -isnot [string] -or -not [IO.Path]::IsPathRooted($Manifest.runtime.base_prefix) -or
        $Manifest.runtime.search_paths -isnot [array] -or $Manifest.runtime.files -isnot [array] -or
        $Manifest.runtime.files.Count -eq 0 -or
        -not (Test-TaskExactFields $Manifest.runtime.lock @('path','sha256')) -or
        $Manifest.runtime.lock.path -cne (Join-Path $Manifest.cwd 'binding\runtime-lock.json') -or
        -not (Test-TaskSha256 $Manifest.runtime.lock.sha256) -or
        -not (Test-TaskExactFields $Manifest.bootstrap @('path','sha256')) -or
        $Manifest.bootstrap.path -cne (Join-Path $taskRepo 'v5_server\bootstrap\phase_runtime.py') -or
        -not (Test-TaskSha256 $Manifest.bootstrap.sha256)) {
        throw 'SDK authentication-login runtime or bootstrap declaration is invalid.'
    }
    $taskExpectedEnvironmentKeys = @('TEMP','TMP')
    foreach ($taskOptionalEnvironmentKey in @('SYSTEMROOT','WINDIR')) {
        if ($Manifest.environment.PSObject.Properties.Name -ccontains $taskOptionalEnvironmentKey) {
            $taskExpectedEnvironmentKeys += $taskOptionalEnvironmentKey
        }
    }
    $taskEnvironmentNames = @($Manifest.environment.PSObject.Properties | ForEach-Object { [string]$_.Name })
    if ($taskEnvironmentNames.Count -ne $taskExpectedEnvironmentKeys.Count -or
        -not (Test-TaskExactStringSet $taskEnvironmentNames $taskExpectedEnvironmentKeys) -or
        $Manifest.environment.TEMP -isnot [string] -or $Manifest.environment.TEMP -cne $Manifest.environment.TMP -or
        $Manifest.environment.TEMP -cne (Join-Path $Manifest.cwd 'binding\temp')) {
        throw 'SDK authentication-login environment declaration is invalid.'
    }
    foreach ($taskRuntimeFile in $Manifest.runtime.files) {
        if (-not (Test-TaskExactFields $taskRuntimeFile @('path','sha256')) -or
            $taskRuntimeFile.path -isnot [string] -or -not [IO.Path]::IsPathRooted($taskRuntimeFile.path) -or
            -not (Test-TaskSha256 $taskRuntimeFile.sha256)) {
            throw 'SDK authentication-login runtime file declaration is invalid.'
        }
    }
    for ($taskIndex = 0; $taskIndex -lt $taskModuleNames.Count; $taskIndex++) {
        $taskModuleName = $taskModuleNames[$taskIndex]
        $taskModule = $Manifest.modules.PSObject.Properties[$taskModuleName].Value
        if (-not (Test-TaskExactFields $taskModule @('path','sha256')) -or
            $taskModule.path -isnot [string] -or $taskModule.path -cne $taskModulePaths[$taskIndex] -or
            -not (Test-TaskSha256 $taskModule.sha256)) {
            throw 'SDK authentication-login module declaration is invalid.'
        }
    }
    foreach ($taskRole in $taskArtifactRoles) {
        $taskArtifact = $Manifest.artifacts.PSObject.Properties[$taskRole].Value
        if (-not (Test-TaskExactFields $taskArtifact @('path','sha256')) -or
            $taskArtifact.path -isnot [string] -or -not (Test-TaskSha256 $taskArtifact.sha256)) {
            throw 'SDK authentication-login manifest artifact row is invalid.'
        }
    }
    $taskConfigArtifact = $Manifest.artifacts.sdk_probe_config
    $taskConfigDirectory = Get-TaskMixSourceDirectory $taskConfigArtifact.path
    if ($Manifest.artifacts.sdk_token_response.path -cne (Join-Path $taskConfigSourceRoot 'token-response-policy-v2.json') -or
        $Manifest.artifacts.sdk_token_response.sha256 -cne $Plan.sdk_token_response_sha256 -or
        $Manifest.artifacts.sdk_base_response.sha256 -cne $Plan.base_response_sha256 -or
        $Manifest.artifacts.sdk_update_response.sha256 -cne $Plan.update_response_sha256 -or
        $Manifest.artifacts.sdk_resource_index.sha256 -cne $Plan.resource_index_sha256 -or
        $Manifest.artifacts.local_sdk_cache_seed.path -cne $taskSeedPath -or
        $Manifest.artifacts.local_sdk_cache_seed.sha256 -cne $Plan.local_sdk_cache_seed_sha256 -or
        $Manifest.artifacts.local_mix_identity.path -cne $taskMixIdentityMasterPath -or
        $Manifest.artifacts.local_mix_identity.sha256 -cne $Plan.local_mix_identity_sha256 -or
        $Manifest.artifacts.local_session_config.path -cne $taskSessionConfigMasterPath -or
        $Manifest.artifacts.local_session_config.sha256 -cne $Plan.local_session_config_sha256 -or
        $Manifest.artifacts.voice_package_list.path -cne $taskVoicePackageListMasterPath -or
        $Manifest.artifacts.voice_package_list.sha256 -cne $Plan.voice_package_list_sha256 -or
        $Manifest.artifacts.voice_hash_ja.path -cne $taskVoiceHashJaMasterPath -or
        $Manifest.artifacts.voice_hash_ja.sha256 -cne $Plan.voice_hash_ja_sha256 -or
        $Manifest.artifacts.voice_hash_zh.path -cne $taskVoiceHashZhMasterPath -or
        $Manifest.artifacts.voice_hash_zh.sha256 -cne $Plan.voice_hash_zh_sha256 -or
        $Manifest.artifacts.schema.path -cne $taskSchemaPath -or
        $Manifest.artifacts.schema.sha256 -cne $Plan.schema_sha256 -or
        $Plan.schema_sha256 -cne $taskSchemaSHA256 -or
        $Manifest.cwd -cne $taskConfigDirectory) {
        throw 'SDK authentication-login manifest response, resource, seed or identity binding mismatch.'
    }
}

function Assert-TaskAuthenticationLoginConfig {
    param([object]$Plan, [object]$Manifest, [object]$Config)
    $taskConfigFields = @(
        'format_version','tuple','mode','base_certificate_der_sha256','open_certificate_der_sha256',
        'base_response_sha256','update_response_sha256','resource_index_sha256','local_sdk_cache_seed_sha256',
        'sdk_token_response_sha256','local_mix_identity_sha256'
    )
    if (-not (Test-TaskExactFields $Config $taskConfigFields) -or
        -not (Test-TaskIntegerValue $Config.format_version) -or $Config.format_version -ne 1 -or
        -not (Test-TaskExactFields $Config.tuple @('app','resource','version')) -or
        -not (Test-TaskIntegerValue $Config.tuple.app) -or $Config.tuple.app -ne 307 -or
        -not (Test-TaskIntegerValue $Config.tuple.resource) -or $Config.tuple.resource -ne 321 -or
        $Config.tuple.version -isnot [string] -or $Config.tuple.version -cne '5.3.1' -or
        $Config.mode -isnot [string] -or $Config.mode -cne $taskMixConfigMode) {
        throw 'SDK authentication-login config shape or tuple mismatch.'
    }
    foreach ($taskHashName in @(
        'base_response_sha256','update_response_sha256','resource_index_sha256',
        'local_sdk_cache_seed_sha256','sdk_token_response_sha256','local_mix_identity_sha256'
    )) {
        if (-not (Test-TaskSha256 $Config.$taskHashName) -or $Config.$taskHashName -cne $Plan.$taskHashName) {
            throw 'SDK authentication-login config artifact binding mismatch.'
        }
    }
    if (-not (Test-TaskSha256 $Config.base_certificate_der_sha256) -or
        -not (Test-TaskSha256 $Config.open_certificate_der_sha256) -or
        $Config.base_certificate_der_sha256 -cne $Plan.certificate_der_sha256 -or
        $Config.open_certificate_der_sha256 -cne $Plan.open_certificate_der_sha256 -or
        $Config.base_response_sha256 -cne $Plan.base_response_sha256 -or
        $Config.update_response_sha256 -cne $Plan.update_response_sha256 -or
        $Config.resource_index_sha256 -cne $Plan.resource_index_sha256 -or
        $Config.local_sdk_cache_seed_sha256 -cne $Plan.local_sdk_cache_seed_sha256 -or
        $Config.local_mix_identity_sha256 -cne $Plan.local_mix_identity_sha256 -or
        $Manifest.artifacts.sdk_probe_config.sha256 -isnot [string]) {
        throw 'SDK authentication-login config does not bind the plan and manifest.'
    }
}

function Assert-TaskAuthenticationSessionConfig {
    param([object]$Plan, [object]$Config, [object]$MixIdentity)
    $taskSessionFields = @('format_version','tuple','mode','local_mix_identity_sha256','identity')
    $taskIdentityFields = @(
        'account','gateway_password','channel_id','app_id','platform_type','server_id',
        'game_ip','game_port','user_id','register_timestamp','uid_sign'
    )
    if (-not (Test-TaskExactFields $Config $taskSessionFields) -or
        -not (Test-TaskIntegerValue $Config.format_version) -or $Config.format_version -ne 1 -or
        -not (Test-TaskExactFields $Config.tuple @('app','resource','version')) -or
        -not (Test-TaskIntegerValue $Config.tuple.app) -or $Config.tuple.app -ne 307 -or
        -not (Test-TaskIntegerValue $Config.tuple.resource) -or $Config.tuple.resource -ne 321 -or
        $Config.tuple.version -isnot [string] -or $Config.tuple.version -cne '5.3.1' -or
        $Config.mode -isnot [string] -or $Config.mode -cne $taskSessionMode -or
        $Config.local_mix_identity_sha256 -isnot [string] -or
        $Config.local_mix_identity_sha256 -cne $Plan.local_mix_identity_sha256 -or
        -not (Test-TaskExactFields $Config.identity $taskIdentityFields)) {
        throw 'Local gateway session config shape or binding mismatch.'
    }
    $taskIdentity = $Config.identity
    $taskUInt32Fields = @('channel_id','platform_type','server_id','register_timestamp')
    foreach ($taskFieldName in $taskUInt32Fields) {
        $taskFieldValue = $taskIdentity.PSObject.Properties[$taskFieldName].Value
        $taskMinimumValue = 0
        if ($taskFieldName -ceq 'register_timestamp') { $taskMinimumValue = 1 }
        if (-not (Test-TaskIntegerValue $taskFieldValue) -or $taskFieldValue -lt $taskMinimumValue -or $taskFieldValue -gt 4294967295) {
            throw 'Local authentication session contains an invalid 32-bit identity field.'
        }
    }
    if ($taskIdentity.account -isnot [string] -or
        $taskIdentity.account -cne ([long]$MixIdentity.mix_user_id).ToString([Globalization.CultureInfo]::InvariantCulture) -or
        $taskIdentity.gateway_password -isnot [string] -or $taskIdentity.gateway_password -cne $MixIdentity.mix_token -or
        $taskIdentity.channel_id -ne $taskGatewayChannelId -or
        $taskIdentity.app_id -isnot [string] -or $taskIdentity.app_id -cne $taskGatewayAppId -or
        $taskIdentity.platform_type -ne $taskGatewayPlatformType -or
        $taskIdentity.game_ip -isnot [string] -or $taskIdentity.game_ip -cne '127.0.0.1' -or
        -not (Test-TaskIntegerValue $taskIdentity.game_port) -or $taskIdentity.game_port -ne $Plan.game_port -or
        -not (Test-TaskIntegerValue $taskIdentity.user_id) -or $taskIdentity.user_id -lt 1000000000 -or
        $taskIdentity.user_id -gt 9999999999 -or
        $taskIdentity.uid_sign -isnot [string] -or $taskIdentity.uid_sign -cnotmatch '\A[0-9a-f]{32}\z') {
        throw 'Local authentication session identity does not match the local Mix identity or loopback endpoint.'
    }
    return $true
}

function Assert-TaskSeedObject {
    param([object]$Value)
    if (-not (Test-TaskExactFields $Value @(
        'format_version','tuple','origin','seed_id','created_unix_ms','sdk_user_id','sdk_token','phone','password'
    )) -or -not (Test-TaskExactFields $Value.tuple @('app','resource','version'))) {
        throw 'Local SDK seed fields are invalid.'
    }
    if (-not (Test-TaskIntegerValue $Value.format_version) -or $Value.format_version -ne 1 -or
        -not (Test-TaskIntegerValue $Value.tuple.app) -or $Value.tuple.app -ne 307 -or
        -not (Test-TaskIntegerValue $Value.tuple.resource) -or $Value.tuple.resource -ne 321 -or
        $Value.tuple.version -isnot [string] -or $Value.tuple.version -cne '5.3.1' -or
        $Value.origin -isnot [string] -or $Value.origin -cne 'generated-local-sdk-cache' -or
        $Value.seed_id -isnot [string] -or
        $Value.seed_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\z' -or
        -not (Test-TaskIntegerValue $Value.created_unix_ms) -or
        $Value.created_unix_ms -lt 1000000000000 -or $Value.created_unix_ms -gt 4102444800000 -or
        -not (Test-TaskIntegerValue $Value.sdk_user_id) -or
        $Value.sdk_user_id -lt 100000000000000000 -or $Value.sdk_user_id -ge 900000000000000000 -or
        $Value.sdk_token -isnot [string] -or $Value.sdk_token.Length -ne 51 -or
        $Value.sdk_token -cnotmatch ('\A[0-9a-f]{32}\.' + ([long]$Value.sdk_user_id).ToString([Globalization.CultureInfo]::InvariantCulture) + '\z') -or
        $Value.phone -isnot [string] -or $Value.phone -cne '13800000000' -or
        $Value.password -isnot [string] -or $Value.password -cne 'AGLab001') {
        throw 'Local SDK seed values do not match the generated cache contract.'
    }
    return [pscustomobject][ordered]@{
        format_version = [int]$Value.format_version
        tuple = [pscustomobject][ordered]@{
            app = [int]$Value.tuple.app
            resource = [int]$Value.tuple.resource
            version = [string]$Value.tuple.version
        }
        origin = [string]$Value.origin
        seed_id = [string]$Value.seed_id
        created_unix_ms = [long]$Value.created_unix_ms
        sdk_user_id = [long]$Value.sdk_user_id
        sdk_token = [string]$Value.sdk_token
        phone = [string]$Value.phone
        password = [string]$Value.password
    }
}

function Get-TaskObjectField {
    param([object]$Value, [string]$Name)
    if ($Value -is [System.Collections.IDictionary]) {
        foreach ($taskKey in $Value.Keys) {
            if ([string]$taskKey -ceq $Name) { return $Value[$taskKey] }
        }
    } elseif ($Value -is [Management.Automation.PSCustomObject]) {
        foreach ($taskProperty in $Value.PSObject.Properties) {
            if ($taskProperty.Name -ceq $Name) { return $taskProperty.Value }
        }
    }
    throw 'Required JSON field is missing.'
}

function Assert-TaskMixIdentityObject {
    param([object]$Value, [string]$ExpectedSeedId, [string]$ExpectedSeedSHA256)
    $taskExpectedIdentityFields = @(
        'format_version','tuple','origin','identity_id','created_unix_ms','sdk_seed_id',
        'sdk_seed_sha256','mix_user_id','mix_token'
    )
    if (-not (Test-TaskExactFields $Value $taskExpectedIdentityFields)) {
        throw 'Local Mix identity fields are invalid.'
    }
    $taskTuple = Get-TaskObjectField $Value 'tuple'
    if (-not (Test-TaskExactFields $taskTuple @('app','resource','version'))) {
        throw 'Local Mix identity tuple fields are invalid.'
    }
    $taskFormatVersion = Get-TaskObjectField $Value 'format_version'
    $taskApp = Get-TaskObjectField $taskTuple 'app'
    $taskResource = Get-TaskObjectField $taskTuple 'resource'
    $taskVersion = Get-TaskObjectField $taskTuple 'version'
    $taskOrigin = Get-TaskObjectField $Value 'origin'
    $taskIdentityId = Get-TaskObjectField $Value 'identity_id'
    $taskCreated = Get-TaskObjectField $Value 'created_unix_ms'
    $taskSeedId = Get-TaskObjectField $Value 'sdk_seed_id'
    $taskSeedSHA256 = Get-TaskObjectField $Value 'sdk_seed_sha256'
    $taskMixUserId = Get-TaskObjectField $Value 'mix_user_id'
    $taskMixToken = Get-TaskObjectField $Value 'mix_token'
    if (-not (Test-TaskIntegerValue $taskFormatVersion) -or $taskFormatVersion -ne 2 -or
        -not (Test-TaskIntegerValue $taskApp) -or $taskApp -ne 307 -or
        -not (Test-TaskIntegerValue $taskResource) -or $taskResource -ne 321 -or
        $taskVersion -isnot [string] -or $taskVersion -cne '5.3.1' -or
        $taskOrigin -isnot [string] -or $taskOrigin -cne 'generated-local-mix-identity' -or
        $taskIdentityId -isnot [string] -or
        $taskIdentityId -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\z' -or
        -not (Test-TaskIntegerValue $taskCreated) -or
        $taskCreated -lt 1000000000000 -or $taskCreated -gt 9999999999999 -or
        $taskSeedId -isnot [string] -or
        $taskSeedId -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\z' -or
        $taskSeedId -cne $ExpectedSeedId -or
        $taskSeedSHA256 -isnot [string] -or $taskSeedSHA256 -cnotmatch '\A[0-9a-f]{64}\z' -or
        $taskSeedSHA256 -cne $ExpectedSeedSHA256 -or
        -not (Test-TaskIntegerValue $taskMixUserId) -or
        $taskMixUserId -lt 2147483648 -or $taskMixUserId -gt 9999999999 -or
        $taskMixToken -isnot [string] -or
        $taskMixToken -cnotmatch '\A[0-9a-f]{32}\.[0-9]{10}\z' -or
        $taskMixToken.Substring(33) -cne ([long]$taskMixUserId).ToString([Globalization.CultureInfo]::InvariantCulture)) {
        throw 'Local Mix identity does not match the synthetic SDK seed binding.'
    }
    return $true
}

function Assert-TaskMixIdentityBinding {
    param(
        [object]$Plan,
        [object]$ManifestArtifact,
        [object]$Seed,
        [object]$Identity,
        [string]$CopySHA256
    )
    if (-not (Test-TaskSha256 $Plan.local_mix_identity_sha256) -or
        -not (Test-TaskExactFields $ManifestArtifact @('path','sha256')) -or
        $ManifestArtifact.path -isnot [string] -or $ManifestArtifact.path -cne $taskMixIdentityMasterPath -or
        $ManifestArtifact.sha256 -isnot [string] -or $ManifestArtifact.sha256 -cne $Plan.local_mix_identity_sha256 -or
        $CopySHA256 -cne $Plan.local_mix_identity_sha256) {
        throw 'Local Mix identity manifest and lab copy do not share one binding.'
    }
    $null = Assert-TaskMixIdentityObject $Identity $Seed.seed_id $Plan.local_sdk_cache_seed_sha256
    return $true
}

function Assert-TaskMixPrivateMaster {
    param([object]$Plan)
    if (-not (Test-TaskSha256 $Plan.local_mix_identity_sha256) -or
        (Get-TaskBoundFileHash $taskMixIdentityMasterPath $taskMaximumMixIdentityBytes) -cne $Plan.local_mix_identity_sha256) {
        throw 'Private local Mix identity master does not match the plan.'
    }
    if (-not (Test-TaskSha256 $Plan.local_session_config_sha256) -or
        (Get-TaskBoundFileHash $taskSessionConfigMasterPath $taskMaximumMixIdentityBytes) -cne $Plan.local_session_config_sha256) {
        throw 'Private local authentication session master does not match the plan.'
    }
    if ((Get-TaskBoundFileHash $taskVoicePackageListMasterPath $taskMaximumVoicePackageListBytes) -cne $Plan.voice_package_list_sha256 -or
        (Get-TaskBoundFileHash $taskVoiceHashJaMasterPath $taskMaximumVoiceHashJaBytes) -cne $Plan.voice_hash_ja_sha256 -or
        (Get-TaskBoundFileHash $taskVoiceHashZhMasterPath $taskMaximumVoiceHashZhBytes) -cne $Plan.voice_hash_zh_sha256) {
        throw 'Private voice resource masters do not match the plan.'
    }
    # Parent preflight first validates all Lab copies; matching these master
    # hashes to the same plan hashes proves the private sources
    # contain those already-validated bytes without exposing them to the child.
}

function Assert-TaskVoiceResourceCopies {
    param([object]$Plan)
    Assert-TaskRoutePlan $Plan
    $taskVoicePackageListBytes = Read-TaskBoundedBytes $taskVoicePackageListPath $taskMaximumVoicePackageListBytes
    if ($taskVoicePackageListBytes.Length -ne 107 -or
        (Get-TaskBytesSha256 $taskVoicePackageListBytes) -cne $Plan.voice_package_list_sha256) {
        throw 'Local voice package list copy does not match its fixed binding.'
    }
    $taskVoiceHashJaBytes = Read-TaskBoundedBytes $taskVoiceHashJaPath $taskMaximumVoiceHashJaBytes
    if ($taskVoiceHashJaBytes.Length -ne 52342 -or
        (Get-TaskBytesSha256 $taskVoiceHashJaBytes) -cne $Plan.voice_hash_ja_sha256) {
        throw 'Local Japanese voice hash copy does not match its fixed binding.'
    }
    $taskVoiceHashZhBytes = Read-TaskBoundedBytes $taskVoiceHashZhPath $taskMaximumVoiceHashZhBytes
    if ($taskVoiceHashZhBytes.Length -ne 317410 -or
        (Get-TaskBytesSha256 $taskVoiceHashZhBytes) -cne $Plan.voice_hash_zh_sha256) {
        throw 'Local Chinese voice hash copy does not match its fixed binding.'
    }
    return $true
}

function Assert-TaskPlainPath {
    param([string]$Path, [switch]$AllowMissingLeaf)
    if ([string]::IsNullOrWhiteSpace($Path)) { throw 'Empty path refused.' }
    $taskFullPath = [IO.Path]::GetFullPath($Path)
    if (-not (Test-Path -LiteralPath $taskFullPath)) {
        if (-not $AllowMissingLeaf) { throw 'Required path is missing.' }
        $taskParentPath = [IO.Path]::GetDirectoryName($taskFullPath)
        if ([string]::IsNullOrWhiteSpace($taskParentPath) -or -not (Test-Path -LiteralPath $taskParentPath -PathType Container)) {
            throw 'Missing path parent is unavailable.'
        }
        $taskFullPath = $taskParentPath
    }
    $taskCursor = $taskFullPath
    while (-not [string]::IsNullOrWhiteSpace($taskCursor)) {
        if (Test-Path -LiteralPath $taskCursor) {
            $taskItem = Get-Item -LiteralPath $taskCursor -Force -ErrorAction Stop
            if (($taskItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Reparse path refused.' }
            if ($taskItem -is [IO.FileInfo]) { $taskCursor = $taskItem.DirectoryName }
            elseif ($null -ne $taskItem.Parent) { $taskCursor = $taskItem.Parent.FullName }
            else { $taskCursor = $null }
        } else {
            $taskCursor = [IO.Path]::GetDirectoryName($taskCursor)
        }
    }
}

function Read-TaskBoundedBytes {
    param([string]$Path, [long]$MaximumBytes)
    if ($MaximumBytes -lt 1) { throw 'Bounded read limit is invalid.' }
    Assert-TaskPlainPath $Path
    $taskStream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        $taskLength = [long]$taskStream.Length
        if ($taskLength -lt 1 -or $taskLength -gt $MaximumBytes) { throw 'Bounded file read exceeded its contract.' }
        $taskBytes = New-Object byte[] ([int]$taskLength)
        $taskOffset = 0
        while ($taskOffset -lt $taskBytes.Length) {
            $taskRead = $taskStream.Read($taskBytes, $taskOffset, $taskBytes.Length - $taskOffset)
            if ($taskRead -le 0) { throw 'File was truncated during bounded read.' }
            $taskOffset += $taskRead
        }
        if ($taskStream.Position -ne $taskLength -or $taskStream.Length -ne $taskLength -or $taskStream.ReadByte() -ne -1) {
            throw 'File changed during bounded read.'
        }
        Assert-TaskPlainPath $Path
        return ,$taskBytes
    } finally { $taskStream.Dispose() }
}

function ConvertFrom-TaskUtf8Bytes {
    param([byte[]]$Bytes, [switch]$AllowBom)
    if ($Bytes.Length -ge 3 -and $Bytes[0] -eq 239 -and $Bytes[1] -eq 187 -and $Bytes[2] -eq 191) {
        if (-not $AllowBom) { throw 'UTF-8 BOM refused.' }
        return (New-Object Text.UTF8Encoding($false, $true)).GetString($Bytes, 3, $Bytes.Length - 3)
    }
    return (New-Object Text.UTF8Encoding($false, $true)).GetString($Bytes)
}

function Test-TaskJsonHasDuplicateKeys {
    param([string]$Text)
    $taskObjects = New-Object 'System.Collections.Generic.Stack[object]'
    $taskInsideString = $false
    $taskEscaped = $false
    $taskStringStart = -1
    for ($taskIndex = 0; $taskIndex -lt $Text.Length; $taskIndex++) {
        $taskCharacter = $Text[$taskIndex]
        if ($taskInsideString) {
            if ($taskEscaped) { $taskEscaped = $false; continue }
            if ($taskCharacter -eq [char]92) { $taskEscaped = $true; continue }
            if ($taskCharacter -eq [char]34) {
                $taskInsideString = $false
                $taskNext = $taskIndex + 1
                while ($taskNext -lt $Text.Length -and [char]::IsWhiteSpace($Text[$taskNext])) { $taskNext++ }
                if ($taskNext -lt $Text.Length -and $Text[$taskNext] -eq [char]58) {
                    if ($taskObjects.Count -eq 0) { return $true }
                    $taskToken = $Text.Substring($taskStringStart, $taskIndex - $taskStringStart + 1)
                    if ($taskToken.IndexOf([char]92) -ge 0) { return $true }
                    $taskKey = $taskToken.Substring(1, $taskToken.Length - 2)
                    $taskKeySet = $taskObjects.Peek()
                    if ($taskKeySet.ContainsKey($taskKey)) { return $true }
                    $taskKeySet.Add($taskKey, $true)
                }
                continue
            }
            continue
        }
        if ($taskCharacter -eq [char]34) {
            $taskInsideString = $true
            $taskStringStart = $taskIndex
        } elseif ($taskCharacter -eq [char]123) {
            $taskObjects.Push((New-Object 'System.Collections.Generic.Dictionary[string,bool]' ([StringComparer]::Ordinal)))
        } elseif ($taskCharacter -eq [char]125) {
            if ($taskObjects.Count -eq 0) { return $true }
            $null = $taskObjects.Pop()
        }
    }
    return ($taskInsideString -or $taskObjects.Count -ne 0)
}

function ConvertFrom-TaskJsonStrict {
    param([string]$Text)
    if (Test-TaskJsonHasDuplicateKeys $Text) { throw 'Duplicate or malformed JSON keys refused.' }
    return ConvertFrom-Json -InputObject $Text -ErrorAction Stop
}

function Get-TaskJsonFile {
    param([string]$Path, [long]$MaximumBytes, [switch]$AllowBom)
    $taskBytes = Read-TaskBoundedBytes $Path $MaximumBytes
    $taskText = ConvertFrom-TaskUtf8Bytes $taskBytes -AllowBom:$AllowBom
    return ConvertFrom-TaskJsonStrict $taskText
}

function Get-TaskBytesSha256 {
    param([byte[]]$Bytes)
    $taskAlgorithm = [Security.Cryptography.SHA256]::Create()
    try {
        return ([BitConverter]::ToString($taskAlgorithm.ComputeHash($Bytes)).Replace('-', '').ToLowerInvariant())
    } finally { $taskAlgorithm.Dispose() }
}

function Get-TaskBoundFileHash {
    param([string]$Path, [long]$MaximumBytes = 4294967296)
    Assert-TaskPlainPath $Path
    $taskStream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    $taskAlgorithm = [Security.Cryptography.SHA256]::Create()
    try {
        $taskLength = [long]$taskStream.Length
        if ($taskLength -lt 1 -or $taskLength -gt $MaximumBytes) { throw 'File hash size exceeds its bound.' }
        $taskDigest = $taskAlgorithm.ComputeHash($taskStream)
        if ($taskStream.Length -ne $taskLength -or $taskStream.Position -ne $taskLength) { throw 'File changed during hash.' }
        Assert-TaskPlainPath $Path
        return ([BitConverter]::ToString($taskDigest).Replace('-', '').ToLowerInvariant())
    } finally {
        $taskAlgorithm.Dispose()
        $taskStream.Dispose()
    }
}

function Write-TaskJsonCreateNew {
    param([string]$Path, [object]$Value)
    Assert-TaskPlainPath $Path -AllowMissingLeaf
    $taskText = ConvertTo-Json -InputObject $Value -Depth 12
    $taskEncoding = New-Object Text.UTF8Encoding($false, $true)
    $taskBytes = $taskEncoding.GetBytes($taskText + [Environment]::NewLine)
    $taskStream = [IO.File]::Open($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try {
        $taskStream.Write($taskBytes, 0, $taskBytes.Length)
        $taskStream.Flush($true)
    } finally { $taskStream.Dispose() }
}

function Get-TaskRouteHealth {
    param([object]$Plan)
    Assert-TaskRoutePlan $Plan
    $taskRequest = [Net.HttpWebRequest]::Create(('http://127.0.0.1:' + $Plan.port + '/__ag_local_probe/status'))
    $taskRequest.Proxy = $null
    $taskRequest.Timeout = 5000
    $taskRequest.ReadWriteTimeout = 5000
    $taskRequest.AllowAutoRedirect = $false
    $taskRequest.Headers.Add('X-AGLocal-Instance', $Plan.instance_id)
    $taskResponse = $taskRequest.GetResponse()
    try {
        if ([int]$taskResponse.StatusCode -ne 200) { throw 'Authentication login service health status is invalid.' }
        $taskStream = $taskResponse.GetResponseStream()
        $taskBuffer = New-Object byte[] 4097
        $taskOffset = 0
        while ($taskOffset -lt $taskBuffer.Length) {
            $taskRead = $taskStream.Read($taskBuffer, $taskOffset, $taskBuffer.Length - $taskOffset)
            if ($taskRead -eq 0) { break }
            $taskOffset += $taskRead
        }
        if ($taskOffset -gt 4096) { throw 'Authentication login health response exceeds its bound.' }
        $taskBytes = New-Object byte[] $taskOffset
        [Array]::Copy($taskBuffer, $taskBytes, $taskOffset)
        $taskHealth = ConvertFrom-TaskJsonStrict (ConvertFrom-TaskUtf8Bytes $taskBytes)
    } finally { $taskResponse.Dispose() }
    Assert-TaskMixHealthIdentity $Plan $taskHealth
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

function Assert-TaskGatewayListeners {
    param([object]$Plan)
    Assert-TaskRoutePlan $Plan
    foreach ($taskListenerPort in @($Plan.port,$Plan.gateway_port,$Plan.game_port)) {
        if (-not (Test-TaskLoopbackListener ([int]$taskListenerPort))) {
            throw 'A required loopback authentication-login listener is unavailable.'
        }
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

function Get-TaskOwner {
    $taskOwnerPath = Join-Path $taskRoot 'isolation-user-AGLocalLab.json'
    $taskOwner = Get-TaskJsonFile $taskOwnerPath 16384 -AllowBom
    if ($taskOwner.user_name -isnot [string] -or $taskOwner.user_name -cne 'AGLocalLab' -or
        $taskOwner.provisioned -isnot [bool] -or -not $taskOwner.provisioned -or
        $taskOwner.account_enabled -isnot [bool] -or -not $taskOwner.account_enabled -or
        $taskOwner.sid -isnot [string] -or $taskOwner.sid -cnotmatch '\AS-1-5-21-(\d+-){3}\d+\z') {
        throw 'Provisioned isolated lab owner contract failed.'
    }
    return $taskOwner
}

function Assert-TaskPriorProfileMatch {
    param([object]$Plan, [object]$Profile)
    $taskPriorRun = Join-Path $taskOutputParent $Plan.prior_run_id
    $taskPriorPath = Join-Path $taskPriorRun 'profile-probe.json'
    $taskPrior = Get-TaskJsonFile $taskPriorPath 16384 -AllowBom
    if ($taskPrior.sid -cne $Profile.sid -or $taskPrior.profile -cne $Profile.profile -or
        $taskPrior.local_low -cne $Profile.local_low) {
        throw 'Actual lab profile differs from the prior observation record.'
    }
}

function Assert-TaskMixStaticBindings {
    param([object]$Plan)
    Assert-TaskRoutePlan $Plan
    if ((Get-TaskBoundFileHash $taskManifestPath $taskMaximumManifestBytes) -cne $Plan.manifest_sha256) {
        throw 'SDK authentication-login manifest copy changed.'
    }
    $taskManifest = Get-TaskJsonFile $taskManifestPath $taskMaximumManifestBytes
    Assert-TaskMixManifest $Plan $taskManifest
    $null = Assert-TaskVoiceResourceCopies $Plan

    $taskConfigBytes = Read-TaskBoundedBytes $taskConfigPath $taskMaximumConfigBytes
    $taskConfigHash = Get-TaskBytesSha256 $taskConfigBytes
    if ($taskConfigHash -cne $taskManifest.artifacts.sdk_probe_config.sha256) { throw 'SDK authentication-login config copy changed.' }
    $taskConfig = ConvertFrom-TaskJsonStrict (ConvertFrom-TaskUtf8Bytes $taskConfigBytes)
    Assert-TaskAuthenticationLoginConfig $Plan $taskManifest $taskConfig

    $taskSeedBytes = Read-TaskBoundedBytes $taskSeedPath $taskMaximumSeedBytes
    if ((Get-TaskBytesSha256 $taskSeedBytes) -cne $Plan.local_sdk_cache_seed_sha256) { throw 'Local SDK seed changed.' }
    $taskSeed = Assert-TaskSeedObject (ConvertFrom-TaskJsonStrict (ConvertFrom-TaskUtf8Bytes $taskSeedBytes))
    if ($taskSeed.seed_id -cne $Plan.local_seed_id) { throw 'Local SDK seed identifier changed.' }

    $taskMixIdentityBytes = Read-TaskBoundedBytes $taskMixIdentityPath $taskMaximumMixIdentityBytes
    $taskMixIdentityCopyHash = Get-TaskBytesSha256 $taskMixIdentityBytes
    try {
        $taskMixIdentity = ConvertFrom-TaskJsonStrict (ConvertFrom-TaskUtf8Bytes $taskMixIdentityBytes)
    } catch {
        throw 'Local Mix identity document is invalid.'
    }
    $null = Assert-TaskMixIdentityBinding $Plan $taskManifest.artifacts.local_mix_identity $taskSeed $taskMixIdentity $taskMixIdentityCopyHash

    $taskSessionBytes = Read-TaskBoundedBytes $taskSessionConfigPath $taskMaximumMixIdentityBytes
    if ((Get-TaskBytesSha256 $taskSessionBytes) -cne $Plan.local_session_config_sha256 -or
        (Get-TaskBoundFileHash $taskSchemaPath $taskMaximumSchemaBytes) -cne $Plan.schema_sha256 -or
        $Plan.schema_sha256 -cne $taskSchemaSHA256) {
        throw 'Local gateway session config or protobuf schema changed.'
    }
    try {
        $taskSessionConfig = ConvertFrom-TaskJsonStrict (ConvertFrom-TaskUtf8Bytes $taskSessionBytes)
    } catch {
        throw 'Local gateway session config document is invalid.'
    }
    $null = Assert-TaskAuthenticationSessionConfig $Plan $taskSessionConfig $taskMixIdentity

    $taskResponseBytes = Read-TaskBoundedBytes $taskSdkResponsePath $taskMaximumResponseBytes
    $taskResponseHash = Get-TaskBytesSha256 $taskResponseBytes
    if ($taskResponseHash -cne $Plan.sdk_token_response_sha256 -or
        $taskResponseHash -cne $taskManifest.artifacts.sdk_token_response.sha256) {
        throw 'Local SDK token response copy changed.'
    }
    if ((Get-TaskBoundFileHash $taskInitializer 1048576) -cne $Plan.cache_initializer_sha256 -or
        $Plan.cache_initializer_sha256 -cne 'b4235180eb50ace9ee9c359a9cacb5119b1978cff29cef2936c24b230e8d111e') {
        throw 'Pinned SDK cache initializer changed.'
    }

    $taskSummaryPath = Join-Path $taskRepo 'docs\refactor\validation\h04-h06\client-observation-04.json'
    if ((Get-TaskBoundFileHash $taskSummaryPath $taskMaximumJsonBytes) -cne $Plan.prior_summary_sha256) {
        throw 'Prior SDK observation summary changed.'
    }
    $taskSummary = Get-TaskJsonFile $taskSummaryPath $taskMaximumJsonBytes -AllowBom
    if ($taskSummary.run_id -cne $Plan.prior_run_id -or
        $taskSummary.status -cne 'sdk_initialization_completed_resource_index_download_blocked' -or
        $taskSummary.acceptance.sdk_passed -isnot [bool] -or $taskSummary.acceptance.sdk_passed -or
        $taskSummary.acceptance.base_configuration_accepted -isnot [bool] -or -not $taskSummary.acceptance.base_configuration_accepted -or
        $taskSummary.acceptance.sdk_initialization_completed -isnot [bool] -or -not $taskSummary.acceptance.sdk_initialization_completed -or
        $taskSummary.ownership.tested_profile_matches_prior_verification -isnot [bool] -or
        -not $taskSummary.ownership.tested_profile_matches_prior_verification -or
        $taskSummary.probe_binding.base_response_sha256 -cne $Plan.base_response_sha256) {
        throw 'Prior anonymous SDK initialization boundary is not verified.'
    }
    $taskPriorRun = Join-Path $taskOutputParent $Plan.prior_run_id
    $taskRequiredRecords = @('profile-probe.json','helper-status.json','client-observation.json')
    $taskRecords = @($taskSummary.input_records | Where-Object { $_.name -cin $taskRequiredRecords })
    if ($taskRecords.Count -ne 3 -or -not (Test-TaskExactStringSet @($taskRecords.name) $taskRequiredRecords)) {
        throw 'Exact prior profile and observation records are required.'
    }
    foreach ($taskRecord in $taskRecords) {
        if (-not (Test-TaskSha256 $taskRecord.sha256) -or
            (Get-TaskBoundFileHash (Join-Path $taskPriorRun $taskRecord.name) $taskMaximumJsonBytes) -cne $taskRecord.sha256) {
            throw 'Prior profile or observation record changed.'
        }
    }

    $taskBindings = @(
        @{Path='D:\ag-local-lab\data\5.3.1-307-321\tls-base-20261012-b\server-cert.cer';Hash=$Plan.certificate_der_sha256},
        @{Path='D:\ag-local-lab\data\5.3.1-307-321\tls-base-20261012-b\trust-ownership.json';Hash=$Plan.trust_ownership_sha256},
        @{Path=$taskBaseTrustTool;Hash=$Plan.trust_tool_sha256},
        @{Path='D:\ag-local-lab\data\5.3.1-307-321\tls-startup-20261012-c\server-cert.cer';Hash=$Plan.open_certificate_der_sha256},
        @{Path='D:\ag-local-lab\data\5.3.1-307-321\tls-startup-20261012-c\trust-ownership.json';Hash=$Plan.open_trust_ownership_sha256},
        @{Path=$taskOpenTrustTool;Hash=$Plan.open_trust_tool_sha256}
    )
    foreach ($taskBinding in $taskBindings) {
        if ((Get-TaskBoundFileHash $taskBinding.Path 1048576) -cne $taskBinding.Hash) { throw 'TLS trust or certificate binding changed.' }
    }
    foreach ($taskProtectedInput in (Get-TaskProtectedInputs)) {
        foreach ($taskInputRoot in @('D:\AetherGazerStarter\AetherGazer',(Join-Path $taskRoot 'clients\5.3.1-307-321'))) {
            $taskInputPath = Join-Path $taskInputRoot $taskProtectedInput.Path
            if ((Get-TaskBoundFileHash $taskInputPath 2147483648) -cne $taskProtectedInput.SHA) {
                throw 'Protected original or clone game input changed.'
            }
        }
    }
    $taskOwner = Get-TaskOwner
    return $taskOwner
}

function Get-TaskActualProfile {
    param([object]$Owner, [string]$RunTemporaryPath)
    $taskIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($null -eq $taskIdentity.User -or $taskIdentity.User.Value -cne $Owner.sid -or
        -not [string]::Equals($taskIdentity.Name.Split('\')[-1], 'AGLocalLab', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Wrong actual isolated lab process identity.'
    }
    $taskProfileKey = 'Registry::HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\' + $Owner.sid
    $taskProfile = [Environment]::ExpandEnvironmentVariables((Get-ItemProperty -LiteralPath $taskProfileKey -Name ProfileImagePath -ErrorAction Stop).ProfileImagePath)
    if ($taskProfile -cne $taskExpectedProfile -or $taskProfile -ceq 'C:\Users\AnnaC') { throw 'Unexpected isolated profile mapping.' }
    if (-not ('AGLocalAuthenticationLoginKnownFolder' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class AGLocalAuthenticationLoginKnownFolder {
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
        if ([AGLocalAuthenticationLoginKnownFolder]::SHGetKnownFolderPath([ref]$taskLocalId, 0, [IntPtr]::Zero, [ref]$taskLocalPointer) -ne 0 -or
            [AGLocalAuthenticationLoginKnownFolder]::SHGetKnownFolderPath([ref]$taskLowId, 0, [IntPtr]::Zero, [ref]$taskLowPointer) -ne 0) {
            throw 'Actual Local or LocalLow folder resolution failed.'
        }
        $taskLocal = [Runtime.InteropServices.Marshal]::PtrToStringUni($taskLocalPointer)
        $taskLocalLow = [Runtime.InteropServices.Marshal]::PtrToStringUni($taskLowPointer)
    } finally {
        if ($taskLocalPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::FreeCoTaskMem($taskLocalPointer) }
        if ($taskLowPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::FreeCoTaskMem($taskLowPointer) }
    }
    if ($taskLocal -cne $taskExpectedLocal -or $taskLocalLow -cne $taskExpectedLocalLow) {
        throw 'Actual Local or LocalLow folder mismatch.'
    }
    if ($env:USERPROFILE -cne $taskExpectedProfile -or
        $env:APPDATA -cne (Join-Path $taskExpectedProfile 'AppData\Roaming') -or
        $env:LOCALAPPDATA -cne $taskExpectedLocal -or
        $env:HOMEDRIVE -cne 'C:' -or $env:HOMEPATH -cne '\Users\AGLocalLab' -or
        $env:TEMP -cne $RunTemporaryPath -or $env:TMP -cne $RunTemporaryPath) {
        throw 'Actual lab process environment contract failed.'
    }
    Assert-TaskPlainPath $taskProfile
    Assert-TaskPlainPath $taskLocal
    Assert-TaskPlainPath $taskLocalLow
    Assert-TaskPlainPath $taskExpectedSdkDirectory
    $taskHiveLoaded = Test-Path -LiteralPath ('Registry::HKEY_USERS\' + $Owner.sid)
    if (-not $taskHiveLoaded) { throw 'Actual isolated lab user hive is not loaded.' }
    return [pscustomobject]@{
        sid = $taskIdentity.User.Value
        profile = $taskProfile
        local = $taskLocal
        local_low = $taskLocalLow
        hive_loaded = $taskHiveLoaded
        game_hkcu_exists = [bool](Test-Path -LiteralPath 'Registry::HKEY_CURRENT_USER\Software\yongshi\AetherGazer')
        game_profile_exists = [bool](Test-Path -LiteralPath $taskExpectedSdkDirectory)
    }
}

function Assert-TaskCloneClosed {
    $taskProcesses = @(Get-CimInstance -ClassName Win32_Process -Filter "Name = 'AetherGazer.exe'" -ErrorAction Stop)
    foreach ($taskProcessRow in $taskProcesses) {
        if ($taskProcessRow.ExecutablePath -isnot [string] -or [string]::IsNullOrWhiteSpace($taskProcessRow.ExecutablePath)) {
            throw 'AetherGazer process path is unknown; close it normally before continuing.'
        }
        try { $taskExecutablePath = [IO.Path]::GetFullPath($taskProcessRow.ExecutablePath) }
        catch { throw 'AetherGazer process path could not be verified.' }
        if ([string]::Equals($taskExecutablePath, $taskExpectedClient, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'The exact isolated clone is running; close it normally before continuing.'
        }
    }
}

function Assert-TaskNetworkGuard {
    $taskGuardPath = Join-Path $taskRoot 'network-guard.json'
    $taskGuard = Get-TaskJsonFile $taskGuardPath 65536 -AllowBom
    if ($taskGuard.applied -isnot [bool] -or -not $taskGuard.applied -or
        $taskGuard.group -isnot [string] -or $taskGuard.group -cne 'AG-Local-531-Isolated-Client' -or
        $null -ne $taskGuard.removed_utc -or @($taskGuard.programs).Count -ne 3) {
        throw 'Applied loopback-only client network guard required.'
    }
    foreach ($taskProgram in $taskGuard.programs) {
        Assert-TaskPlainPath $taskProgram.Path
        if (-not (Test-TaskSha256 $taskProgram.SHA) -or
            (Get-TaskBoundFileHash $taskProgram.Path 2147483648) -cne $taskProgram.SHA) { throw 'Network guard executable binding changed.' }
        $taskRule = @(Get-NetFirewallRule -Name $taskProgram.Rule -PolicyStore ActiveStore -ErrorAction Stop)
        if ($taskRule.Count -ne 1) { throw 'Owned client firewall rule is missing.' }
        $taskApplication = $taskRule[0] | Get-NetFirewallApplicationFilter
        if ([string]$taskRule[0].Enabled -cne 'True' -or [string]$taskRule[0].Action -cne 'Block' -or
            [string]$taskRule[0].Direction -cne 'Outbound' -or $taskRule[0].Group -cne $taskGuard.group -or
            $taskApplication.Program -cne $taskProgram.Path) { throw 'Owned client firewall rule drifted.' }
    }
    Assert-TaskPlainPath $taskNetworkTool
    & $taskShell -NoProfile -NonInteractive -EP Bypass -File $taskNetworkTool -Mode Verify 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Full read-only network guard verification failed.' }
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
    param([Diagnostics.Process]$Process, [int]$TimeoutMilliseconds = 60000)
    if (-not $Process.WaitForExit($TimeoutMilliseconds)) { throw 'Credential helper timed out; do not retry or infer client state.' }
    $taskExitCode = $Process.ExitCode
    if ($taskExitCode -isnot [int]) { throw 'Credential helper exit code is unavailable.' }
    return $taskExitCode
}

function Set-TaskHelperEnvironment {
    param([Diagnostics.ProcessStartInfo]$StartInfo, [string]$ProfilePath, [string]$TemporaryPath)
    foreach ($taskEnvironmentKey in @($StartInfo.EnvironmentVariables.Keys)) {
        if ([string]::Equals([string]$taskEnvironmentKey, 'PSModulePath', [StringComparison]::OrdinalIgnoreCase)) {
            [void]$StartInfo.EnvironmentVariables.Remove([string]$taskEnvironmentKey)
        }
    }
    $taskDrive = [IO.Path]::GetPathRoot($ProfilePath).TrimEnd('\')
    $StartInfo.EnvironmentVariables['USERPROFILE'] = $ProfilePath
    $StartInfo.EnvironmentVariables['APPDATA'] = Join-Path $ProfilePath 'AppData\Roaming'
    $StartInfo.EnvironmentVariables['LOCALAPPDATA'] = Join-Path $ProfilePath 'AppData\Local'
    $StartInfo.EnvironmentVariables['HOMEDRIVE'] = $taskDrive
    $StartInfo.EnvironmentVariables['HOMEPATH'] = $ProfilePath.Substring($taskDrive.Length)
    $StartInfo.EnvironmentVariables['TEMP'] = $TemporaryPath
    $StartInfo.EnvironmentVariables['TMP'] = $TemporaryPath
}

function Assert-TaskSdkCacheOwnership {
    param([object]$Receipt, [object]$Owner, [object]$Profile, [object]$Plan)
    $taskReceiptFields = @('format_version','created_new_file','actual_sid_private','seed_sha256','seed_id',
        'cache_content_sha256','tool_sha256','profile_path_private','cache_semantics','sdk_acceptance_confirmed')
    if (-not (Test-TaskExactFields $Receipt $taskReceiptFields) -or
        -not (Test-TaskIntegerValue $Receipt.format_version) -or $Receipt.format_version -ne 1 -or
        $Receipt.created_new_file -isnot [bool] -or -not $Receipt.created_new_file -or
        $Receipt.actual_sid_private -isnot [string] -or $Receipt.actual_sid_private -cne $Owner.sid -or
        $Receipt.seed_sha256 -isnot [string] -or $Receipt.seed_sha256 -cne $Plan.local_sdk_cache_seed_sha256 -or
        $Receipt.seed_id -isnot [string] -or $Receipt.seed_id -cne $Plan.local_seed_id -or
        -not (Test-TaskSha256 $Receipt.cache_content_sha256) -or
        $Receipt.tool_sha256 -isnot [string] -or $Receipt.tool_sha256 -cne $Plan.cache_initializer_sha256 -or
        $Receipt.profile_path_private -isnot [string] -or $Receipt.profile_path_private -cne $Profile.profile -or
        $Receipt.cache_semantics -isnot [string] -or $Receipt.cache_semantics -cne 'trial-hypothesis-not-SDK-accepted' -or
        $Receipt.sdk_acceptance_confirmed -isnot [bool] -or $Receipt.sdk_acceptance_confirmed) {
        throw 'SDK cache Verify ownership receipt does not bind this profile and local seed.'
    }
}

function Invoke-TaskCertificateVerify {
    param([string]$TrustTool, [string]$ExpectedThumbprint, [string]$ExpectedCertificateHash, [object]$Owner)
    $taskCertRunId = [Guid]::NewGuid().ToString('D').ToLowerInvariant()
    $taskCertRun = Join-Path $taskOutputParent ('cert-' + $taskCertRunId)
    Assert-TaskPlainPath $taskCertRun -AllowMissingLeaf
    New-Item -Path $taskCertRun -ItemType Directory | Out-Null
    Assert-TaskPlainPath $taskCertRun
    & $taskShell -NoProfile -NonInteractive -EP Bypass -File $TrustTool -Mode Verify -Child -RunId $taskCertRunId 2>&1 | Out-Null
    $taskTrustExitCode = $LASTEXITCODE
    $taskResultPath = Join-Path $taskCertRun 'trust-result.json'
    if ($taskTrustExitCode -ne 0 -or (Test-Path -LiteralPath (Join-Path $taskCertRun 'failure.json')) -or
        -not (Test-Path -LiteralPath $taskResultPath -PathType Leaf)) {
        throw 'Actual lab certificate store verification failed.'
    }
    # Existing trust tools use PS5.1 Set-Content -Encoding UTF8 (with BOM).
    $taskTrustResult = Get-TaskJsonFile $taskResultPath 16384 -AllowBom
    if (-not (Test-TaskExactFields $taskTrustResult @('format_version','mode','sid','thumbprint','certificate_sha256','store','verified','client_started')) -or
        -not (Test-TaskIntegerValue $taskTrustResult.format_version) -or $taskTrustResult.format_version -ne 1 -or
        $taskTrustResult.mode -cne 'Verify' -or $taskTrustResult.sid -cne $Owner.sid -or
        $taskTrustResult.thumbprint -cne $ExpectedThumbprint -or $taskTrustResult.certificate_sha256 -cne $ExpectedCertificateHash -or
        $taskTrustResult.store -cne 'CurrentUser/Root' -or $taskTrustResult.verified -isnot [bool] -or -not $taskTrustResult.verified -or
        $taskTrustResult.client_started -isnot [bool] -or $taskTrustResult.client_started) {
        throw 'Certificate verification receipt did not bind the lab token and pinned certificate.'
    }
    return $taskCertRunId
}

function Assert-TaskCacheVerificationRecord {
    param([object]$Record)
    if (-not (Test-TaskExactFields $Record @('format_version','run_id','mode','cache_verified','sdk_acceptance_confirmed','client_started')) -or
        -not (Test-TaskIntegerValue $Record.format_version) -or $Record.format_version -ne 1 -or
        $Record.run_id -isnot [string] -or $Record.run_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
        $Record.mode -cne 'Verify' -or $Record.cache_verified -isnot [bool] -or -not $Record.cache_verified -or
        $Record.sdk_acceptance_confirmed -isnot [bool] -or $Record.sdk_acceptance_confirmed -or
        $Record.client_started -isnot [bool] -or $Record.client_started) {
        throw 'SDK cache verification record is invalid.'
    }
}

function Invoke-TaskSdkCacheVerify {
    param([object]$Plan, [object]$Owner, [object]$Profile, [string]$ObservationRun)
    if ((Get-TaskBoundFileHash $taskInitializer 1048576) -cne $Plan.cache_initializer_sha256 -or
        (Get-TaskBoundFileHash $taskSeedPath $taskMaximumSeedBytes) -cne $Plan.local_sdk_cache_seed_sha256) {
        throw 'SDK initializer or local seed changed before Verify.'
    }
    $taskVerifyRunId = [Guid]::NewGuid().ToString('D').ToLowerInvariant()
    $taskVerifyRun = Join-Path $taskOutputParent ('sdk-cache-' + $taskVerifyRunId)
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
    if ($taskVerifyExitCode -ne 0 -or (Test-Path -LiteralPath $taskFailurePath) -or
        -not (Test-Path -LiteralPath $taskResultPath -PathType Leaf) -or
        -not (Test-Path -LiteralPath $taskCacheOwnershipPath -PathType Leaf)) {
        throw 'SDK cache Verify did not return its success and ownership receipts.'
    }
    $taskResult = Get-TaskJsonFile $taskResultPath 8192
    $taskResultFields = @('format_version','mode','cache_semantics','cache_created','cache_verified','cache_removed',
        'ownership_receipt_created','removal_receipt_created','sdk_acceptance_confirmed','client_started')
    if (-not (Test-TaskExactFields $taskResult $taskResultFields) -or
        -not (Test-TaskIntegerValue $taskResult.format_version) -or $taskResult.format_version -ne 1 -or
        $taskResult.mode -cne 'Verify' -or $taskResult.cache_semantics -cne 'trial-hypothesis-not-SDK-accepted' -or
        $taskResult.cache_created -isnot [bool] -or $taskResult.cache_created -or
        $taskResult.cache_verified -isnot [bool] -or -not $taskResult.cache_verified -or
        $taskResult.cache_removed -isnot [bool] -or $taskResult.cache_removed -or
        $taskResult.ownership_receipt_created -isnot [bool] -or $taskResult.ownership_receipt_created -or
        $taskResult.removal_receipt_created -isnot [bool] -or $taskResult.removal_receipt_created -or
        $taskResult.sdk_acceptance_confirmed -isnot [bool] -or $taskResult.sdk_acceptance_confirmed -or
        $taskResult.client_started -isnot [bool] -or $taskResult.client_started) {
        throw 'SDK cache Verify success result is invalid.'
    }
    $taskReceipt = Get-TaskJsonFile $taskCacheOwnershipPath 16384
    Assert-TaskSdkCacheOwnership $taskReceipt $Owner $Profile $Plan
    $taskVerificationRecord = [ordered]@{
        format_version = 1
        run_id = $taskVerifyRunId
        mode = 'Verify'
        cache_verified = $true
        sdk_acceptance_confirmed = $false
        client_started = $false
    }
    Assert-TaskCacheVerificationRecord ([pscustomobject]$taskVerificationRecord)
    Write-TaskJsonCreateNew (Join-Path $ObservationRun 'cache-verification.json') $taskVerificationRecord
    return $taskVerifyRunId
}

function Assert-TaskAuthenticationClientReceipt {
    param([object]$Plan, [string]$ExpectedRunId, [object]$Record)
    $taskClientFields = @(
        'format_version','run_id','mode','client_started','client_start_utc','probe_mode','probe_instance',
        'probe_manifest_sha256','local_sdk_cache_seed_sha256','local_seed_id','sdk_token_response_sha256','local_mix_identity_sha256',
        'local_session_config_sha256','schema_sha256',
        'cache_verify_run_id','base_certificate_verify_run_id','open_certificate_verify_run_id',
        'critical_original_and_clone_inputs_verified','critical_client_inputs','network_guard_verified','proxy_mode',
        'proxy_endpoint','observed_request','expected_http_status','sdk_passed','hall_passed','business_passed',
        'business_acceptance','gateway_login_acceptance'
    )
    if (-not (Test-TaskExactFields $Record $taskClientFields) -or
        -not (Test-TaskIntegerValue $Record.format_version) -or $Record.format_version -ne 1 -or
        $Record.run_id -cne $ExpectedRunId -or $Record.mode -cne 'AuthenticationLogin' -or
        $Record.client_started -isnot [bool] -or -not $Record.client_started -or
        $Record.client_start_utc -isnot [string] -or
        $Record.probe_mode -cne $taskPlanMode -or $Record.probe_instance -cne $Plan.instance_id -or
        $Record.probe_manifest_sha256 -cne $Plan.manifest_sha256 -or
        $Record.local_sdk_cache_seed_sha256 -cne $Plan.local_sdk_cache_seed_sha256 -or $Record.local_seed_id -cne $Plan.local_seed_id -or
        $Record.sdk_token_response_sha256 -cne $Plan.sdk_token_response_sha256 -or
        $Record.local_mix_identity_sha256 -cne $Plan.local_mix_identity_sha256 -or
        $Record.local_session_config_sha256 -cne $Plan.local_session_config_sha256 -or
        $Record.schema_sha256 -cne $Plan.schema_sha256 -or
        $Record.cache_verify_run_id -isnot [string] -or $Record.cache_verify_run_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
        $Record.base_certificate_verify_run_id -isnot [string] -or $Record.base_certificate_verify_run_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
        $Record.open_certificate_verify_run_id -isnot [string] -or $Record.open_certificate_verify_run_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
        $Record.critical_original_and_clone_inputs_verified -isnot [bool] -or -not $Record.critical_original_and_clone_inputs_verified -or
        @($Record.critical_client_inputs).Count -ne 5 -or
        $Record.network_guard_verified -isnot [bool] -or -not $Record.network_guard_verified -or
        $Record.proxy_mode -cne 'loopback-process-environment-only' -or
        $Record.proxy_endpoint -cne ('http://127.0.0.1:' + $Plan.port) -or
        $Record.observed_request -cne 'EXPECTED GET https://prod-api-activity.ys4fun.com/skzy-activity/gateway/get?action=server&version=307&mixId=<local>; route only, not observed' -or
        -not (Test-TaskIntegerValue $Record.expected_http_status) -or $Record.expected_http_status -ne 200 -or
        $Record.sdk_passed -isnot [bool] -or $Record.sdk_passed -or
        $Record.hall_passed -isnot [bool] -or $Record.hall_passed -or
        $Record.business_passed -isnot [bool] -or $Record.business_passed -or
        $Record.business_acceptance -isnot [bool] -or $Record.business_acceptance -or
        $Record.gateway_login_acceptance -isnot [bool] -or $Record.gateway_login_acceptance) {
        throw 'Authentication login client receipt is invalid or claims acceptance.'
    }
    foreach ($taskExpectedInput in (Get-TaskProtectedInputs)) {
        $taskMatches = @($Record.critical_client_inputs | Where-Object { $_.Path -ceq $taskExpectedInput.Path -and $_.SHA -ceq $taskExpectedInput.SHA })
        if ($taskMatches.Count -ne 1) { throw 'Authentication login record is missing a protected client input.' }
    }
    foreach ($taskInputRow in $Record.critical_client_inputs) {
        if (-not (Test-TaskExactFields $taskInputRow @('Path','SHA')) -or
            $taskInputRow.Path -isnot [string] -or -not (Test-TaskSha256 $taskInputRow.SHA)) {
            throw 'Authentication login record contains an invalid protected input row.'
        }
    }
}

function Get-TaskFailureMetadata {
    param([Management.Automation.ErrorRecord]$Record)
    return [ordered]@{
        error_category = $Record.CategoryInfo.Category.ToString()
        exception_hresult = [int]$Record.Exception.HResult
        script_line = [int]$Record.InvocationInfo.ScriptLineNumber
    }
}

function Write-TaskSafeFailure {
    param([string]$Path, [string]$Stage, [Management.Automation.ErrorRecord]$Record)
    try {
        if (-not (Test-Path -LiteralPath $Path)) {
            Write-TaskJsonCreateNew $Path ([ordered]@{
                format_version = 1
                code = 'AUTHENTICATION_LOGIN_FAILED'
                stage = $Stage
                metadata = Get-TaskFailureMetadata $Record
            })
        }
    } catch { }
}

if ($Child) {
    if ($Mode -ne 'AuthenticationLogin' -or $RunId -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z') {
        throw 'Child mode requires a parent-managed authentication-login run.'
    }
} elseif ($RunId) {
    throw 'Run identifier is parent-managed.'
}

if (-not $Child) {
    Assert-TaskPlainPath $taskRoot
    Assert-TaskPlainPath $taskDataRoot
    Assert-TaskPlainPath $taskOutputParent
    $taskPlan = Get-TaskJsonFile $taskPlanPath $taskMaximumPlanBytes
    Assert-TaskRoutePlan $taskPlan
    $taskOwner = Assert-TaskMixStaticBindings $taskPlan
    Assert-TaskMixPrivateMaster $taskPlan
}

if (-not $Child -and $Mode -eq 'Preview') {
    $taskHealthVerified = $false
    $taskListenersAvailable = (Test-TaskLoopbackListener $taskPlan.port) -and
        (Test-TaskLoopbackListener $taskPlan.gateway_port) -and
        (Test-TaskLoopbackListener $taskPlan.game_port)
    if ($taskListenersAvailable) {
        $null = Get-TaskRouteHealth $taskPlan
        $taskHealthVerified = $true
    }
    [ordered]@{
        format_version = 1
        mode = 'Preview'
        plan_valid = $true
        static_bindings_verified = $true
        listeners_available = [bool]$taskListenersAvailable
        service_health_verified = $taskHealthVerified
        credentials_requested = $false
        helper_started = $false
        client_started = $false
        gateway_login_acceptance = $false
    } | ConvertTo-Json -Compress
    exit 0
}

if (-not $Child) {
    if ($Mode -ne 'AuthenticationLogin') { throw 'Unsupported parent mode.' }
    Assert-TaskGatewayListeners $taskPlan
    $null = Get-TaskRouteHealth $taskPlan
    Assert-TaskNetworkGuard
    $taskAccountName = [Environment]::MachineName + '\AGLocalLab'
    $taskCredential = $null
    $taskHelper = $null
    $taskRun = $null
    $taskStage = 'credential'
    try {
        $taskCredential = Get-Credential -UserName $taskAccountName -Message 'Enter only the isolated AGLocalLab Windows password; do not enter SDK credentials.'
        if ($null -eq $taskCredential -or $taskCredential.UserName -cne $taskAccountName) { throw 'Exact isolated lab credential required.' }
        $RunId = [Guid]::NewGuid().ToString('D').ToLowerInvariant()
        $taskRun = Join-Path $taskOutputParent ('authentication-login-' + $RunId)
        Assert-TaskPlainPath $taskRun -AllowMissingLeaf
        New-Item -Path $taskRun -ItemType Directory | Out-Null
        Assert-TaskPlainPath $taskRun
        $taskRunTemp = Join-Path $taskRun 'temp'
        Assert-TaskPlainPath $taskRunTemp -AllowMissingLeaf
        New-Item -Path $taskRunTemp -ItemType Directory | Out-Null
        Assert-TaskPlainPath $taskRunTemp
        Write-Output ('Run directory: ' + $taskRun)

        $taskStage = 'helper_start'
        $taskStartInfo = New-Object Diagnostics.ProcessStartInfo
        $taskStartInfo.FileName = $taskShell
        $taskStartInfo.Arguments = '-NoProfile -NonInteractive -EP Bypass -File "' + $taskScript + '" -Mode AuthenticationLogin -Child -RunId ' + $RunId
        $taskStartInfo.UseShellExecute = $false
        $taskStartInfo.LoadUserProfile = $true
        $taskStartInfo.CreateNoWindow = $true
        $taskStartInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
        $taskStartInfo.WorkingDirectory = $taskRoot
        Set-TaskHelperEnvironment $taskStartInfo $taskExpectedProfile $taskRunTemp
        $taskStartInfo.Domain = [Environment]::MachineName
        $taskStartInfo.UserName = 'AGLocalLab'
        $taskStartInfo.Password = $taskCredential.Password
        $taskHelper = Start-TaskOwnedProcess $taskStartInfo
        $taskCredential.Password.Dispose()
        $taskStage = 'helper_wait'
        $taskExitCode = Wait-TaskHelperProcess $taskHelper 60000
        Write-TaskJsonCreateNew (Join-Path $taskRun 'helper-status.json') ([ordered]@{
            format_version = 1
            mode = 'AuthenticationLogin'
            helper_exit_code = $taskExitCode
        })
        $taskFailurePath = Join-Path $taskRun 'failure.json'
        $taskProfileRecordPath = Join-Path $taskRun 'profile-probe.json'
        $taskCacheRecordPath = Join-Path $taskRun 'cache-verification.json'
        $taskClientRecordPath = Join-Path $taskRun 'client-observation.json'
        if ($taskExitCode -ne 0 -or (Test-Path -LiteralPath $taskFailurePath) -or
            -not (Test-Path -LiteralPath $taskProfileRecordPath -PathType Leaf) -or
            -not (Test-Path -LiteralPath $taskCacheRecordPath -PathType Leaf) -or
            -not (Test-Path -LiteralPath $taskClientRecordPath -PathType Leaf)) {
            throw 'Authentication login helper did not complete; inspect safe run metadata.'
        }
        $taskCacheRecord = Get-TaskJsonFile $taskCacheRecordPath 16384
        Assert-TaskCacheVerificationRecord $taskCacheRecord
        $taskClientRecord = Get-TaskJsonFile $taskClientRecordPath 32768
        Assert-TaskAuthenticationClientReceipt $taskPlan $RunId $taskClientRecord
    } catch {
        if ($null -ne $taskRun) { Write-TaskSafeFailure (Join-Path $taskRun 'parent-failure.json') $taskStage $_ }
        throw 'Authentication login launcher failed; inspect safe run metadata.'
    } finally {
        if ($null -ne $taskHelper) { $taskHelper.Dispose() }
        if ($null -ne $taskCredential) { $taskCredential.Password.Dispose() }
    }
    exit 0
}

$taskRun = Join-Path $taskOutputParent ('authentication-login-' + $RunId)
$taskRunTemp = Join-Path $taskRun 'temp'
$taskFailurePath = Join-Path $taskRun 'failure.json'
$taskStage = 'child_preflight'
try {
    Assert-TaskPlainPath $taskRoot
    Assert-TaskPlainPath $taskDataRoot
    Assert-TaskPlainPath $taskOutputParent
    Assert-TaskPlainPath $taskRun
    Assert-TaskPlainPath $taskRunTemp
    foreach ($taskRecordName in @('profile-probe.json','helper-status.json','cache-verification.json','client-observation.json','failure.json')) {
        if (Test-Path -LiteralPath (Join-Path $taskRun $taskRecordName)) { throw 'New parent-managed run directory required.' }
    }
    if ($env:USERPROFILE -cne $taskExpectedProfile -or
        $env:APPDATA -cne (Join-Path $taskExpectedProfile 'AppData\Roaming') -or
        $env:LOCALAPPDATA -cne $taskExpectedLocal -or $env:HOMEDRIVE -cne 'C:' -or
        $env:HOMEPATH -cne '\Users\AGLocalLab' -or $env:TEMP -cne $taskRunTemp -or $env:TMP -cne $taskRunTemp) {
        throw 'Credential helper environment contract failed.'
    }
    $taskStage = 'plan_load'
    $taskPlan = Get-TaskJsonFile $taskPlanPath $taskMaximumPlanBytes
    Assert-TaskRoutePlan $taskPlan
    $taskStage = 'static_bindings'
    $taskOwner = Assert-TaskMixStaticBindings $taskPlan
    $taskStage = 'actual_profile'
    $taskProfile = Get-TaskActualProfile $taskOwner $taskRunTemp
    Assert-TaskPriorProfileMatch $taskPlan $taskProfile
    $taskStage = 'clone_precheck'
    Assert-TaskCloneClosed
    $taskStage = 'route_health'
    Assert-TaskGatewayListeners $taskPlan
    $null = Get-TaskRouteHealth $taskPlan
    $taskStage = 'network_guard'
    Assert-TaskNetworkGuard
    $taskStage = 'base_certificate_verify'
    $taskBaseTrustRunId = Invoke-TaskCertificateVerify $taskBaseTrustTool $taskPlan.certificate_thumbprint $taskPlan.certificate_der_sha256 $taskOwner
    $taskStage = 'open_certificate_verify'
    $taskOpenTrustRunId = Invoke-TaskCertificateVerify $taskOpenTrustTool $taskPlan.open_certificate_thumbprint $taskPlan.open_certificate_der_sha256 $taskOwner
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

    $taskStage = 'sdk_cache_verify'
    Assert-TaskCloneClosed
    $taskCacheVerifyRunId = Invoke-TaskSdkCacheVerify $taskPlan $taskOwner $taskProfile $taskRun
    $taskStage = 'pre_client_health'
    $taskOwner = Assert-TaskMixStaticBindings $taskPlan
    $taskProfile = Get-TaskActualProfile $taskOwner $taskRunTemp
    Assert-TaskPriorProfileMatch $taskPlan $taskProfile
    Assert-TaskCloneClosed
    Assert-TaskGatewayListeners $taskPlan
    $null = Get-TaskRouteHealth $taskPlan
    Assert-TaskNetworkGuard

    $taskClientDirectory = [IO.Path]::GetDirectoryName($taskExpectedClient)
    Assert-TaskPlainPath $taskExpectedClient
    if ((Get-TaskBoundFileHash $taskExpectedClient 2147483648) -cne '99a8b1f556afbe881025ba8c771ad6b2680984130232639c137f428918673524') {
        throw 'Isolated client executable changed.'
    }
    Assert-TaskCloneClosed
    $taskPlayerLog = Join-Path $taskRun 'Player.log'
    Assert-TaskPlainPath $taskPlayerLog -AllowMissingLeaf
    $taskGameInfo = New-Object Diagnostics.ProcessStartInfo
    $taskGameInfo.FileName = $taskExpectedClient
    $taskGameInfo.Arguments = '-logFile "' + $taskPlayerLog + '"'
    $taskGameInfo.UseShellExecute = $false
    $taskGameInfo.CreateNoWindow = $false
    $taskGameInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Normal
    $taskGameInfo.WorkingDirectory = $taskClientDirectory
    foreach ($taskEnvironmentKey in @($taskGameInfo.EnvironmentVariables.Keys)) {
        if ([string]::Equals([string]$taskEnvironmentKey, 'PSModulePath', [StringComparison]::OrdinalIgnoreCase)) {
            [void]$taskGameInfo.EnvironmentVariables.Remove([string]$taskEnvironmentKey)
        }
    }
    $taskProxy = 'http://127.0.0.1:' + $taskPlan.port
    $taskGameInfo.EnvironmentVariables['http_proxy'] = $taskProxy
    $taskGameInfo.EnvironmentVariables['https_proxy'] = $taskProxy
    $taskGameInfo.EnvironmentVariables['all_proxy'] = $taskProxy
    $taskGameInfo.EnvironmentVariables['no_proxy'] = ''
    $taskStage = 'client_start'
    $taskGameProcess = Start-TaskOwnedProcess $taskGameInfo
    $taskClientRecord = [ordered]@{
        format_version = 1
        run_id = $RunId
        mode = 'AuthenticationLogin'
        client_started = $true
        client_start_utc = [DateTime]::UtcNow.ToString('o')
        probe_mode = $taskPlanMode
        probe_instance = $taskPlan.instance_id
        probe_manifest_sha256 = $taskPlan.manifest_sha256
        local_sdk_cache_seed_sha256 = $taskPlan.local_sdk_cache_seed_sha256
        local_seed_id = $taskPlan.local_seed_id
        sdk_token_response_sha256 = $taskPlan.sdk_token_response_sha256
        local_mix_identity_sha256 = $taskPlan.local_mix_identity_sha256
        local_session_config_sha256 = $taskPlan.local_session_config_sha256
        schema_sha256 = $taskPlan.schema_sha256
        cache_verify_run_id = $taskCacheVerifyRunId
        base_certificate_verify_run_id = $taskBaseTrustRunId
        open_certificate_verify_run_id = $taskOpenTrustRunId
        critical_original_and_clone_inputs_verified = $true
        critical_client_inputs = @(Get-TaskProtectedInputs | ForEach-Object { [pscustomobject]@{Path=$_.Path;SHA=$_.SHA} })
        network_guard_verified = $true
        proxy_mode = 'loopback-process-environment-only'
        proxy_endpoint = $taskProxy
        observed_request = 'EXPECTED GET https://prod-api-activity.ys4fun.com/skzy-activity/gateway/get?action=server&version=307&mixId=<local>; route only, not observed'
        expected_http_status = 200
        sdk_passed = $false
        hall_passed = $false
        business_passed = $false
        business_acceptance = $false
        gateway_login_acceptance = $false
    }
    $taskClientRecordObject = [pscustomobject]$taskClientRecord
    Assert-TaskAuthenticationClientReceipt $taskPlan $RunId $taskClientRecordObject
    Write-TaskJsonCreateNew (Join-Path $taskRun 'client-observation.json') $taskClientRecord
    $taskGameProcess.Dispose()
    exit 0
} catch {
    Write-TaskSafeFailure $taskFailurePath $taskStage $_
    exit 1
}
