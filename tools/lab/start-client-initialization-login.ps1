param(
    [ValidateSet('InitializationLogin','Preview','InitializeCurrentUser')][string]$Mode = 'InitializationLogin',
    [switch]$Child,
    [string]$RunId,
    [switch]$Desktop,
    [string]$OperationId,
    [string]$ExpectedInstanceId,
    [string]$ExpectedManifestSha256,
    [string]$ExpectedProfileSha256,
    [string]$OwnerWindowHandle,
    [string]$DeploymentPath,
    [string]$DeploymentSha256
)

# ASCII source for Windows PowerShell 5.1 and PowerShell 7+.
$ErrorActionPreference = 'Stop'
$taskDeployment = $null
if ($DeploymentPath -or $DeploymentSha256) {
    . (Join-Path $PSScriptRoot 'deployment-instance.ps1')
    $taskDeployment = Read-AGDeploymentInstance $DeploymentPath $DeploymentSha256
    if ($taskDeployment.strategy -ceq 'current-user-lightweight') {
        if ($Child -or $RunId) { throw 'Current-user strategy does not accept legacy child/account parameters.' }
        $taskCurrentArguments = @{
            Mode=$Mode; DeploymentPath=$DeploymentPath; DeploymentSha256=$DeploymentSha256;
            Desktop=$Desktop; OperationId=$OperationId; ExpectedInstanceId=$ExpectedInstanceId;
            ExpectedManifestSha256=$ExpectedManifestSha256; ExpectedProfileSha256=$ExpectedProfileSha256;
            OwnerWindowHandle=$OwnerWindowHandle
        }
        & (Join-Path $PSScriptRoot 'start-current-user-client.ps1') @taskCurrentArguments
        exit $LASTEXITCODE
    }
    . (Join-Path $PSScriptRoot 'deployment-client-verification.ps1')
}
if ($Mode -ceq 'InitializeCurrentUser') { throw 'Current-user initialization requires its deployment strategy.' }
$taskShell = Join-Path ([Environment]::GetFolderPath('Windows')) 'System32\WindowsPowerShell\v1.0\powershell.exe'
$taskScript = $PSCommandPath
$taskRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$taskRoot = if ($taskDeployment) { $taskDeployment.lab_root } else { 'D:\ag-local-lab' }
$taskDataRoot = if ($taskDeployment) { $taskDeployment.data_root } else { Join-Path $taskRoot 'data\5.3.1-307-321' }
$taskOutputParent = if ($taskDeployment) { $taskDeployment.client_logs_root } else { Join-Path $taskRoot 'logs\5.3.1-307-321' }
$taskPlanPath = Join-Path $taskDataRoot 'sdk-initialization-login.json'
$taskManifestPath = Join-Path $taskDataRoot 'sdk-initialization-login-phase-manifest.json'
$taskConfigPath = Join-Path $taskDataRoot 'sdk-initialization-login-config.json'
$taskSdkResponsePath = Join-Path $taskDataRoot 'sdk-token-response.json'
$taskConfigSourceRoot = if ($taskDeployment) { $taskDeployment.reference_root } else { Join-Path $taskRepo 'qa\h05\local-token-login-20261014-a' }
$taskControlRoot = if ($taskDeployment) { $taskDeployment.control_root } else { $taskConfigSourceRoot }
$taskOwnerPath = if ($taskDeployment) { $taskDeployment.account_ownership_path } else { Join-Path $taskRoot 'isolation-user-AGLocalLab.json' }
$taskGuardPath = if ($taskDeployment) { $taskDeployment.network_guard_path } else { Join-Path $taskRoot 'network-guard.json' }
$taskBaseCertificateDirectory = if ($taskDeployment) { $taskDeployment.base_certificate_directory } else { Join-Path $taskDataRoot 'tls-base-20261012-b' }
$taskOpenCertificateDirectory = if ($taskDeployment) { $taskDeployment.open_certificate_directory } else { Join-Path $taskDataRoot 'tls-startup-20261012-c' }
$taskPriorSummaryPath = if ($taskDeployment) { $taskDeployment.prior_summary_path } else { Join-Path $taskRepo 'docs\refactor\validation\h04-h06\client-observation-04.json' }
$taskContentConfigMasterPath = Join-Path $taskConfigSourceRoot 'h07-content-config-v5.json'
$taskSeedMasterPath = Join-Path $taskConfigSourceRoot 'local-hall-seed-v5.json'
$taskLoginPlanMasterPath = Join-Path $taskConfigSourceRoot 'h07-login-plan-v5.json'
$taskSettingsStoreConfigMasterPath = Join-Path $taskConfigSourceRoot 'h07-settings-store-config-v7.json'
$taskNavigationCatalogMasterPath = Join-Path $taskConfigSourceRoot 'h07-navigation-catalog-v5-backhome-20261031.json'
$taskProgressionCatalogMasterPath = Join-Path $taskConfigSourceRoot 'h07-progression-catalog-v1.json'
$taskMixIdentityMasterPath = Join-Path $taskConfigSourceRoot 'local-mix-identity-v2.json'
$taskSessionConfigMasterPath = Join-Path $taskConfigSourceRoot 'local-initialization-session.json'
$taskVoicePackageListMasterPath = Join-Path $taskConfigSourceRoot 'voice-manifest-source-20261016-b\voice_package_list_307_321.bytes'
$taskVoiceHashJaMasterPath = Join-Path $taskConfigSourceRoot 'voice-index-source-20261016-a\voice_hash_ja_30700321.bytes'
$taskVoiceHashZhMasterPath = Join-Path $taskConfigSourceRoot 'voice-index-source-20261016-a\voice_hash_zh_30700321.bytes'
$taskSeedPath = Join-Path $taskDataRoot 'local-sdk-cache-seed.json'
$taskContentConfigPath = Join-Path $taskDataRoot 'h07-content-config-v5.json'
$taskInitializationSeedPath = Join-Path $taskDataRoot 'local-hall-seed-v5.json'
$taskLoginPlanPath = Join-Path $taskDataRoot 'h07-login-plan-v5.json'
$taskSettingsStoreConfigPath = Join-Path $taskDataRoot 'h07-settings-store-config-v7.json'
$taskNavigationCatalogPath = Join-Path $taskDataRoot 'h07-navigation-catalog-v4-supplies-20261022.json'
$taskProgressionCatalogPath = Join-Path $taskDataRoot 'h07-progression-catalog-v1.json'
$taskMixIdentityPath = Join-Path $taskDataRoot 'local-mix-identity-v2.json'
$taskSessionConfigPath = Join-Path $taskDataRoot 'local-initialization-session.json'
$taskVoicePackageListPath = Join-Path $taskDataRoot 'voice_package_list_307_321.bytes'
$taskVoiceHashJaPath = Join-Path $taskDataRoot 'voice_hash_ja_30700321.bytes'
$taskVoiceHashZhPath = Join-Path $taskDataRoot 'voice_hash_zh_30700321.bytes'
$taskSchemaPath = Join-Path $taskRepo 'v5_server\artifacts\app307-resource321-static\schema.json'
$taskCacheOwnershipPath = Join-Path $taskDataRoot 'SDK-cache-ownership.json'
$taskInitializer = Join-Path $taskRepo 'tools\lab\initialize-client-sdk-cache.ps1'
$taskNetworkTool = Join-Path $taskRepo 'tools\lab\client-network-guard.ps1'
$taskBaseTrustTool = Join-Path $taskRepo 'tools\lab\client-certificate-trust.ps1'
$taskOpenTrustTool = Join-Path $taskRepo 'tools\lab\client-startup-certificate-trust.ps1'
$taskPlanMode = 'tls-local-initialization'
$taskSessionMode = 'tls-local-initialization'
$taskMixConfigMode = 'tls-mix-login'
$taskSchemaSHA256 = '917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0'
$taskDailySignAssetSHA256 = '1e4ad411d26298dc3fc7820093caae7634e42a2eecfa552df47d93cc11140225'
$taskSevenDayActivityAssetSHA256 = '1a19292437045a29390548201bd811f3ad8a0444ea09cd9fe61fbb4b4df0b313'
$taskRewardCaptureSHA256 = 'b7c9aef770d30634352d2fd40ef7f139377b90fdbeca36c48da1ce6cee8ef3da'
$taskGatewayChannelId = 9
$taskGatewayAppId = 'bd2fc85f8ecd35fd13deec46560bb36a'
$taskGatewayPlatformType = 3
$taskExpectedProfile = if ($taskDeployment) { $taskDeployment.account_profile } else { 'C:\Users\AGLocalLab' }
$taskExpectedHomeDrive = [IO.Path]::GetPathRoot($taskExpectedProfile).TrimEnd('\')
$taskExpectedHomePath = $taskExpectedProfile.Substring($taskExpectedHomeDrive.Length)
$taskExpectedLocal = Join-Path $taskExpectedProfile 'AppData\Local'
$taskExpectedLocalLow = Join-Path $taskExpectedProfile 'AppData\LocalLow'
$taskExpectedSdkDirectory = Join-Path $taskExpectedLocalLow 'yongshi\AetherGazer'
$taskClientRoot = if ($taskDeployment) { $taskDeployment.client_root } else { Join-Path $taskRoot 'clients\5.3.1-307-321' }
$taskExpectedClient = Join-Path $taskClientRoot 'AetherGazer.exe'
$taskMaximumPlanBytes = 32768
$taskMaximumManifestBytes = 16777216
$taskMaximumConfigBytes = 4096
$taskMaximumSeedBytes = 8192
$taskMaximumInitializationJsonBytes = 4194304
$taskMaximumSettingsStoreConfigBytes = 4096
$taskMaximumNavigationCatalogBytes = 262144
$taskMaximumProgressionCatalogBytes = 262144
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
    'voice_package_list_sha256','voice_hash_ja_sha256','voice_hash_zh_sha256','gateway_port','game_port',
    'content_config_sha256','seed_sha256','login_plan_sha256','settings_store_config_sha256','navigation_catalog_sha256','progression_catalog_sha256'
)
$taskManifestRootFields = @(
    'format_version','phase','disabled_phases','listeners','handlers','required_roles','artifacts','entry',
    'modules','runtime','environment','cwd','bootstrap','enabled_phases'
)
$taskArtifactRoles = @(
    'sdk_probe_config','base_tls_certificate_pem','base_tls_private_key_pem','open_tls_certificate_pem',
    'open_tls_private_key_pem','sdk_base_response','sdk_update_response','sdk_resource_index','local_sdk_cache_seed',
    'sdk_token_response','local_mix_identity','schema','local_session_config',
    'voice_package_list','voice_hash_ja','voice_hash_zh','content_config','seed','login_plan','settings_store_config','navigation_catalog','progression_catalog'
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
    'GET /pc/resources/voice_hash_zh_30700321.bytes',
    'GET https://open.ys4fun.com/sdk-api/pass/gamecfg/getInfo',
    'GET https://open.ys4fun.com/sdk-api/pass/game/notice/getCurrent',
    'GET https://open.ys4fun.com/mix-sdk-api/pass/game/channelext/getAgeTip',
    'GET https://open.ys4fun.com/mix-sdk-api/pass/game/notice/getCurrent',
    'POST https://open.ys4fun.com/sdk-api/pass/gamecfg/getInfo',
    'POST https://open.ys4fun.com/sdk-api/pass/game/notice/getCurrent',
    'GET https://open.ys4fun.com/mix-sdk-api/pass/game/agreementupdate/getLatest',
    'GET https://open.ys4fun.com/mix-sdk-api/pass/oss/getStsUploadToken',
    'PUT https://open.ys4fun.com/aglocal-media/v1/*',
    'GET https://open.ys4fun.com/aglocal-media/v1/*'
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

function Test-TaskExactStringSequence {
    param([object]$Actual, [string[]]$Expected)
    if ($Actual -isnot [array] -or $Actual.Count -ne $Expected.Count) { return $false }
    for ($taskIndex = 0; $taskIndex -lt $Expected.Count; $taskIndex++) {
        if ($Actual[$taskIndex] -isnot [string] -or $Actual[$taskIndex] -cne $Expected[$taskIndex]) { return $false }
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
        throw 'Invalid SDK initialization-login plan.'
    }
    foreach ($taskHashName in @(
        'manifest_sha256','prior_summary_sha256','certificate_der_sha256','trust_ownership_sha256','base_response_sha256',
        'trust_tool_sha256','open_certificate_der_sha256','open_trust_ownership_sha256','open_trust_tool_sha256',
        'update_response_sha256','resource_index_sha256','local_sdk_cache_seed_sha256','cache_initializer_sha256',
        'sdk_token_response_sha256','local_mix_identity_sha256','local_session_config_sha256','schema_sha256',
        'voice_package_list_sha256','voice_hash_ja_sha256','voice_hash_zh_sha256',
        'content_config_sha256','seed_sha256','login_plan_sha256','settings_store_config_sha256','navigation_catalog_sha256','progression_catalog_sha256'
    )) {
        if (-not (Test-TaskSha256 $Plan.$taskHashName)) { throw 'Invalid SDK initialization-login artifact hash.' }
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
        throw 'SDK initialization-login plan does not match the reviewed token probe boundary.'
    }
}

function Assert-TaskMixHealthIdentity {
    param([object]$Plan, [object]$Health)
    Assert-TaskRoutePlan $Plan
    $taskHealthFields = @(
        'instance','manifest_sha256','mode','sdk_passed','hall_passed','business_passed','business_acceptance',
        'local_sdk_cache_seed_sha256','local_seed_id','sdk_token_response_sha256','local_mix_identity_sha256',
        'local_session_config_sha256','schema_sha256','voice_package_list_sha256','voice_hash_ja_sha256','voice_hash_zh_sha256',
        'content_config_sha256','seed_sha256','login_plan_sha256','settings_store_config_sha256','navigation_catalog_sha256','progression_catalog_sha256'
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
        $Health.content_config_sha256 -isnot [string] -or $Health.content_config_sha256 -cne $Plan.content_config_sha256 -or
        $Health.seed_sha256 -isnot [string] -or $Health.seed_sha256 -cne $Plan.seed_sha256 -or
        $Health.login_plan_sha256 -isnot [string] -or $Health.login_plan_sha256 -cne $Plan.login_plan_sha256 -or
        $Health.settings_store_config_sha256 -isnot [string] -or $Health.settings_store_config_sha256 -cne $Plan.settings_store_config_sha256 -or
        $Health.navigation_catalog_sha256 -isnot [string] -or $Health.navigation_catalog_sha256 -cne $Plan.navigation_catalog_sha256 -or
        $Health.progression_catalog_sha256 -isnot [string] -or $Health.progression_catalog_sha256 -cne $Plan.progression_catalog_sha256 -or
        $Health.schema_sha256 -isnot [string] -or $Health.schema_sha256 -cne $Plan.schema_sha256) {
        throw 'SDK initialization-login service health identity mismatch.'
    }
}

function Get-TaskMixSourceDirectory {
    param([string]$Path)
    $taskPattern = '\A' + [regex]::Escape($taskControlRoot) + '\\(initialization-login-[a-z0-9-]{1,64})\\sdk-probe-config\.json\z'
    $taskMatch = [regex]::Match($Path, $taskPattern, [Text.RegularExpressions.RegexOptions]::CultureInvariant)
    if (-not $taskMatch.Success) { throw 'SDK initialization-login manifest config source path is outside the approved private root.' }
    return (Join-Path $taskControlRoot $taskMatch.Groups[1].Value)
}

function Assert-TaskMixManifest {
    param([object]$Plan, [object]$Manifest)
    if (-not (Test-TaskExactFields $Manifest $taskManifestRootFields) -or
        -not (Test-TaskIntegerValue $Manifest.format_version) -or $Manifest.format_version -ne 3 -or
        $Manifest.phase -isnot [string] -or $Manifest.phase -cne 'initialization' -or
        -not (Test-TaskExactStringSequence $Manifest.enabled_phases @('sdk','gateway','authentication','initialization')) -or
        $Manifest.entry -isnot [string] -or $Manifest.entry -cne 'v5_server.business.h07_local_initialization' -or
        $Manifest.cwd -isnot [string] -or -not [IO.Path]::IsPathRooted($Manifest.cwd) -or
        -not $Manifest.cwd.StartsWith($taskControlRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'SDK initialization-login manifest identity mismatch.'
    }
    if (-not (Test-TaskExactStringSet $Manifest.disabled_phases @('hall'))) {
        throw 'SDK initialization-login manifest must keep hall disabled.'
    }
    if (-not (Test-TaskExactStringSequence $Manifest.required_roles $taskArtifactRoles) -or
        -not (Test-TaskExactFields $Manifest.artifacts $taskArtifactRoles)) {
        throw 'SDK initialization-login manifest artifact role set mismatch.'
    }
    if ($Manifest.listeners -isnot [array] -or $Manifest.listeners.Count -ne 4) {
        throw 'SDK initialization-login manifest listener set mismatch.'
    }
    $taskListenerContracts = @(
        @{capability='sdk';port=$Plan.port},
        @{capability='gateway';port=$Plan.gateway_port},
        @{capability='authentication';port=$Plan.game_port},
        @{capability='battle_udp';port=$null}
    )
    $taskListenerPorts = @()
    for ($taskIndex = 0; $taskIndex -lt $taskListenerContracts.Count; $taskIndex++) {
        $taskListener = $Manifest.listeners[$taskIndex]
        $taskExpectedListener = $taskListenerContracts[$taskIndex]
        if (-not (Test-TaskExactFields $taskListener @('capability','address','port')) -or
            $taskListener.capability -isnot [string] -or $taskListener.capability -cne $taskExpectedListener.capability -or
            $taskListener.address -isnot [string] -or $taskListener.address -cne '127.0.0.1' -or
            -not (Test-TaskIntegerValue $taskListener.port) -or $taskListener.port -lt 1 -or $taskListener.port -gt 65535 -or
            ($taskIndex -lt 3 -and $taskListener.port -ne $taskExpectedListener.port) -or
            ($taskListenerPorts -contains [int]$taskListener.port)) {
            throw 'SDK initialization-login manifest listener binding mismatch.'
        }
        $taskListenerPorts += [int]$taskListener.port
    }
    if (-not (Test-TaskExactFields $Manifest.handlers @('sdk','gateway','authentication','battle_udp')) -or
        $Manifest.handlers.sdk -isnot [array] -or $Manifest.handlers.sdk.Count -ne $taskHandlers.Count -or
        $Manifest.handlers.gateway -isnot [array] -or $Manifest.handlers.gateway.Count -ne 2 -or
        $Manifest.handlers.battle_udp -isnot [array] -or $Manifest.handlers.battle_udp.Count -ne 4 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.battle_udp[0]) -or $Manifest.handlers.battle_udp[0] -ne 100 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.battle_udp[1]) -or $Manifest.handlers.battle_udp[1] -ne 123 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.battle_udp[2]) -or $Manifest.handlers.battle_udp[2] -ne 130 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.battle_udp[3]) -or $Manifest.handlers.battle_udp[3] -ne 132 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.gateway[0]) -or $Manifest.handlers.gateway[0] -ne 10038 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.gateway[1]) -or $Manifest.handlers.gateway[1] -ne 10050 -or
          $Manifest.handlers.authentication -isnot [array] -or $Manifest.handlers.authentication.Count -notin @(205,417,418,423,424) -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[0]) -or $Manifest.handlers.authentication[0] -ne 10042 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[1]) -or $Manifest.handlers.authentication[1] -ne 10200 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[2]) -or $Manifest.handlers.authentication[2] -ne 10050 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[3]) -or $Manifest.handlers.authentication[3] -ne 32108 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[4]) -or $Manifest.handlers.authentication[4] -ne 12026 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[5]) -or $Manifest.handlers.authentication[5] -ne 14034 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[6]) -or $Manifest.handlers.authentication[6] -ne 32132 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[7]) -or $Manifest.handlers.authentication[7] -ne 19036 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[8]) -or $Manifest.handlers.authentication[8] -ne 27012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[9]) -or $Manifest.handlers.authentication[9] -ne 38014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[10]) -or $Manifest.handlers.authentication[10] -ne 38016 -or
         -not (Test-TaskIntegerValue $Manifest.handlers.authentication[11]) -or $Manifest.handlers.authentication[11] -ne 32054 -or
         -not (Test-TaskIntegerValue $Manifest.handlers.authentication[12]) -or $Manifest.handlers.authentication[12] -ne 14042 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[13]) -or $Manifest.handlers.authentication[13] -ne 14102 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[14]) -or $Manifest.handlers.authentication[14] -ne 32044 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[15]) -or $Manifest.handlers.authentication[15] -ne 14046 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[16]) -or $Manifest.handlers.authentication[16] -ne 32016 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[17]) -or $Manifest.handlers.authentication[17] -ne 30002 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[18]) -or $Manifest.handlers.authentication[18] -ne 30008 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[19]) -or $Manifest.handlers.authentication[19] -ne 30020 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[20]) -or $Manifest.handlers.authentication[20] -ne 30014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[21]) -or $Manifest.handlers.authentication[21] -ne 30022 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[22]) -or $Manifest.handlers.authentication[22] -ne 14106 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[23]) -or $Manifest.handlers.authentication[23] -ne 14108 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[24]) -or $Manifest.handlers.authentication[24] -ne 12002 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[25]) -or $Manifest.handlers.authentication[25] -ne 14104 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[26]) -or $Manifest.handlers.authentication[26] -ne 73020 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[27]) -or $Manifest.handlers.authentication[27] -ne 73016 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[28]) -or $Manifest.handlers.authentication[28] -ne 11010 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[29]) -or $Manifest.handlers.authentication[29] -ne 34024 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[30]) -or $Manifest.handlers.authentication[30] -ne 73012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[31]) -or $Manifest.handlers.authentication[31] -ne 73014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[32]) -or $Manifest.handlers.authentication[32] -ne 14100 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[33]) -or $Manifest.handlers.authentication[33] -ne 52004 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[34]) -or $Manifest.handlers.authentication[34] -ne 52014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[35]) -or $Manifest.handlers.authentication[35] -ne 71106 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[36]) -or $Manifest.handlers.authentication[36] -ne 71108 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[37]) -or $Manifest.handlers.authentication[37] -ne 71114 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[38]) -or $Manifest.handlers.authentication[38] -ne 28010 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[39]) -or $Manifest.handlers.authentication[39] -ne 28014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[40]) -or $Manifest.handlers.authentication[40] -ne 28016 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[41]) -or $Manifest.handlers.authentication[41] -ne 12046 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[42]) -or $Manifest.handlers.authentication[42] -ne 15016 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[43]) -or $Manifest.handlers.authentication[43] -ne 17012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[44]) -or $Manifest.handlers.authentication[44] -ne 67012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[45]) -or $Manifest.handlers.authentication[45] -ne 20012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[46]) -or $Manifest.handlers.authentication[46] -ne 30004 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[47]) -or $Manifest.handlers.authentication[47] -ne 14036 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[48]) -or $Manifest.handlers.authentication[48] -ne 46018 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[49]) -or $Manifest.handlers.authentication[49] -ne 14030 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[50]) -or $Manifest.handlers.authentication[50] -ne 14044 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[51]) -or $Manifest.handlers.authentication[51] -ne 34030 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[52]) -or $Manifest.handlers.authentication[52] -ne 34032 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[53]) -or $Manifest.handlers.authentication[53] -ne 34036 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[54]) -or $Manifest.handlers.authentication[54] -ne 12112 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[55]) -or $Manifest.handlers.authentication[55] -ne 14014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[56]) -or $Manifest.handlers.authentication[56] -ne 46016 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[57]) -or $Manifest.handlers.authentication[57] -ne 34034 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[58]) -or $Manifest.handlers.authentication[58] -ne 14120 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[59]) -or $Manifest.handlers.authentication[59] -ne 13012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[60]) -or $Manifest.handlers.authentication[60] -ne 13014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[61]) -or $Manifest.handlers.authentication[61] -ne 13016 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[62]) -or $Manifest.handlers.authentication[62] -ne 13022 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[63]) -or $Manifest.handlers.authentication[63] -ne 13058 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[64]) -or $Manifest.handlers.authentication[64] -ne 46012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[65]) -or $Manifest.handlers.authentication[65] -ne 46014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[66]) -or $Manifest.handlers.authentication[66] -ne 46020 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[67]) -or $Manifest.handlers.authentication[67] -ne 46034 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[68]) -or $Manifest.handlers.authentication[68] -ne 67002 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[69]) -or $Manifest.handlers.authentication[69] -ne 67004 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[70]) -or $Manifest.handlers.authentication[70] -ne 67006 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[71]) -or $Manifest.handlers.authentication[71] -ne 67008 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[72]) -or $Manifest.handlers.authentication[72] -ne 67010 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[73]) -or $Manifest.handlers.authentication[73] -ne 13028 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[74]) -or $Manifest.handlers.authentication[74] -ne 13030 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[75]) -or $Manifest.handlers.authentication[75] -ne 13032 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[76]) -or $Manifest.handlers.authentication[76] -ne 13034 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[77]) -or $Manifest.handlers.authentication[77] -ne 13044 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[78]) -or $Manifest.handlers.authentication[78] -ne 13046 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[79]) -or $Manifest.handlers.authentication[79] -ne 13052 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[80]) -or $Manifest.handlers.authentication[80] -ne 13060 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[81]) -or $Manifest.handlers.authentication[81] -ne 50002 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[82]) -or $Manifest.handlers.authentication[82] -ne 50018 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[83]) -or $Manifest.handlers.authentication[83] -ne 14026 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[84]) -or $Manifest.handlers.authentication[84] -ne 14028 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[85]) -or $Manifest.handlers.authentication[85] -ne 14038 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[86]) -or $Manifest.handlers.authentication[86] -ne 14040 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[87]) -or $Manifest.handlers.authentication[87] -ne 50008 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[88]) -or $Manifest.handlers.authentication[88] -ne 50010 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[89]) -or $Manifest.handlers.authentication[89] -ne 50012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[90]) -or $Manifest.handlers.authentication[90] -ne 13026 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[91]) -or $Manifest.handlers.authentication[91] -ne 13036 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[92]) -or $Manifest.handlers.authentication[92] -ne 13038 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[93]) -or $Manifest.handlers.authentication[93] -ne 13040 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[94]) -or $Manifest.handlers.authentication[94] -ne 63002 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[95]) -or $Manifest.handlers.authentication[95] -ne 63010 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[96]) -or $Manifest.handlers.authentication[96] -ne 43002 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[97]) -or $Manifest.handlers.authentication[97] -ne 43004 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[98]) -or $Manifest.handlers.authentication[98] -ne 35014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[99]) -or $Manifest.handlers.authentication[99] -ne 54030 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[100]) -or $Manifest.handlers.authentication[100] -ne 54032 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[101]) -or $Manifest.handlers.authentication[101] -ne 54300 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[102]) -or $Manifest.handlers.authentication[102] -ne 54034 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[103]) -or $Manifest.handlers.authentication[103] -ne 17018 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[104]) -or $Manifest.handlers.authentication[104] -ne 24014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[105]) -or $Manifest.handlers.authentication[105] -ne 13054 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[106]) -or $Manifest.handlers.authentication[106] -ne 54038 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[107]) -or $Manifest.handlers.authentication[107] -ne 15024 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[108]) -or $Manifest.handlers.authentication[108] -ne 19030 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[109]) -or $Manifest.handlers.authentication[109] -ne 32042 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[110]) -or $Manifest.handlers.authentication[110] -ne 56002 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[111]) -or $Manifest.handlers.authentication[111] -ne 44016 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[112]) -or $Manifest.handlers.authentication[112] -ne 44024 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[113]) -or $Manifest.handlers.authentication[113] -ne 42004 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[114]) -or $Manifest.handlers.authentication[114] -ne 42002 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[115]) -or $Manifest.handlers.authentication[115] -ne 69002 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[116]) -or $Manifest.handlers.authentication[116] -ne 32012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[117]) -or $Manifest.handlers.authentication[117] -ne 32014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[118]) -or $Manifest.handlers.authentication[118] -ne 32032 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[119]) -or $Manifest.handlers.authentication[119] -ne 32034 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[120]) -or $Manifest.handlers.authentication[120] -ne 32114 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[121]) -or $Manifest.handlers.authentication[121] -ne 32116 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[122]) -or $Manifest.handlers.authentication[122] -ne 32120 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[123]) -or $Manifest.handlers.authentication[123] -ne 32038 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[124]) -or $Manifest.handlers.authentication[124] -ne 32056 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[125]) -or $Manifest.handlers.authentication[125] -ne 19034 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[126]) -or $Manifest.handlers.authentication[126] -ne 91002 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[127]) -or $Manifest.handlers.authentication[127] -ne 91006 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[128]) -or $Manifest.handlers.authentication[128] -ne 91014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[129]) -or $Manifest.handlers.authentication[129] -ne 91016 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[130]) -or $Manifest.handlers.authentication[130] -ne 16012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[131]) -or $Manifest.handlers.authentication[131] -ne 16018 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[132]) -or $Manifest.handlers.authentication[132] -ne 53004 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[133]) -or $Manifest.handlers.authentication[133] -ne 53006 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[134]) -or $Manifest.handlers.authentication[134] -ne 45202 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[135]) -or $Manifest.handlers.authentication[135] -ne 45104 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[136]) -or $Manifest.handlers.authentication[136] -ne 45102 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[137]) -or $Manifest.handlers.authentication[137] -ne 45112 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[138]) -or $Manifest.handlers.authentication[138] -ne 20014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[139]) -or $Manifest.handlers.authentication[139] -ne 20016 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[140]) -or $Manifest.handlers.authentication[140] -ne 45204 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[141]) -or $Manifest.handlers.authentication[141] -ne 45106 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[142]) -or $Manifest.handlers.authentication[142] -ne 44028 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[143]) -or $Manifest.handlers.authentication[143] -ne 44030 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[144]) -or $Manifest.handlers.authentication[144] -ne 18034 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[145]) -or $Manifest.handlers.authentication[145] -ne 16016 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[146]) -or $Manifest.handlers.authentication[146] -ne 16020 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[147]) -or $Manifest.handlers.authentication[147] -ne 14012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[148]) -or $Manifest.handlers.authentication[148] -ne 30006 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[149]) -or $Manifest.handlers.authentication[149] -ne 50014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[150]) -or $Manifest.handlers.authentication[150] -ne 13018 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[151]) -or $Manifest.handlers.authentication[151] -ne 14032 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[152]) -or $Manifest.handlers.authentication[152] -ne 73010 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[153]) -or $Manifest.handlers.authentication[153] -ne 14118 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[154]) -or $Manifest.handlers.authentication[154] -ne 46032 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[155]) -or $Manifest.handlers.authentication[155] -ne 14116 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[156]) -or $Manifest.handlers.authentication[156] -ne 46030 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[157]) -or $Manifest.handlers.authentication[157] -ne 20020 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[158]) -or $Manifest.handlers.authentication[158] -ne 15012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[159]) -or $Manifest.handlers.authentication[159] -ne 14112 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[160]) -or $Manifest.handlers.authentication[160] -ne 14114 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[161]) -or $Manifest.handlers.authentication[161] -ne 15022 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[162]) -or $Manifest.handlers.authentication[162] -ne 58218 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[163]) -or $Manifest.handlers.authentication[163] -ne 52022 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[164]) -or $Manifest.handlers.authentication[164] -ne 58126 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[165]) -or $Manifest.handlers.authentication[165] -ne 58200 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[166]) -or $Manifest.handlers.authentication[166] -ne 88312 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[167]) -or $Manifest.handlers.authentication[167] -ne 30018 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[168]) -or $Manifest.handlers.authentication[168] -ne 17028 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[169]) -or $Manifest.handlers.authentication[169] -ne 17030 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[170]) -or $Manifest.handlers.authentication[170] -ne 34116 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[171]) -or $Manifest.handlers.authentication[171] -ne 13024 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[172]) -or $Manifest.handlers.authentication[172] -ne 34012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[173]) -or $Manifest.handlers.authentication[173] -ne 34118 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[174]) -or $Manifest.handlers.authentication[174] -ne 71116 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[175]) -or $Manifest.handlers.authentication[175] -ne 44014 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[176]) -or $Manifest.handlers.authentication[176] -ne 44032 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[177]) -or $Manifest.handlers.authentication[177] -ne 15020 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[178]) -or $Manifest.handlers.authentication[178] -ne 73022 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[179]) -or $Manifest.handlers.authentication[179] -ne 52016 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[180]) -or $Manifest.handlers.authentication[180] -ne 52018 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[181]) -or $Manifest.handlers.authentication[181] -ne 73018 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[182]) -or $Manifest.handlers.authentication[182] -ne 59004 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[183]) -or $Manifest.handlers.authentication[183] -ne 60054 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[184]) -or $Manifest.handlers.authentication[184] -ne 68156 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[185]) -or $Manifest.handlers.authentication[185] -ne 14510 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[186]) -or $Manifest.handlers.authentication[186] -ne 58002 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[187]) -or $Manifest.handlers.authentication[187] -ne 58058 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[188]) -or $Manifest.handlers.authentication[188] -ne 63000 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[189]) -or $Manifest.handlers.authentication[189] -ne 58054 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[190]) -or $Manifest.handlers.authentication[190] -ne 12024 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[191]) -or $Manifest.handlers.authentication[191] -ne 58010 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[192]) -or $Manifest.handlers.authentication[192] -ne 58180 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[193]) -or $Manifest.handlers.authentication[193] -ne 58216 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[194]) -or $Manifest.handlers.authentication[194] -ne 58018 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[195]) -or $Manifest.handlers.authentication[195] -ne 58164 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[196]) -or $Manifest.handlers.authentication[196] -ne 58186 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[197]) -or $Manifest.handlers.authentication[197] -ne 58102 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[198]) -or $Manifest.handlers.authentication[198] -ne 12012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[199]) -or $Manifest.handlers.authentication[199] -ne 58104 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[200]) -or $Manifest.handlers.authentication[200] -ne 58114 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[201]) -or $Manifest.handlers.authentication[201] -ne 58106 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[202]) -or $Manifest.handlers.authentication[202] -ne 58100 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[203]) -or $Manifest.handlers.authentication[203] -ne 58012 -or
        -not (Test-TaskIntegerValue $Manifest.handlers.authentication[204]) -or $Manifest.handlers.authentication[204] -ne 58138) {
        throw 'SDK initialization-login manifest handler set mismatch.'
    }
    if ($Manifest.handlers.authentication.Count -in @(417,418,423,424)) {
        $taskExpectedCoreBusinessHandlers = @(
            16010, 14016, 50006, 50016, 14512, 14514, 14516, 58130, 58132, 58134, 58136, 58166, 44026, 24030,
            24032, 24034, 24036, 24038, 24062, 24064, 24066, 24068, 14110, 14122, 34110, 34114, 11081, 61048, 61050,
            45108, 45110, 45004, 45006, 44010, 44012, 59002, 59006, 49002, 49004, 49006, 49008, 49016, 49024,
            18010, 18012, 18014, 18016, 18018, 18020, 18022, 18024, 18026, 18028, 18030, 18032, 66000, 66002,
            66004, 66034, 66036, 66038, 12120, 89402, 89404, 88030, 88100, 88306, 88300, 88316, 88008, 88200,
            88202, 88218, 88004, 88024, 88102, 88222, 88224, 24052, 24054, 59012, 59014, 89422, 89424, 89426,
            75006, 75010, 75012, 89018, 89030, 89434, 89804, 89016, 89022, 89028, 89034, 89432, 89436, 89802,
            89806, 89014, 89026, 89036, 89038, 89438, 88212, 23012, 12030, 89702, 89704, 89706, 89708, 89002,
            89004, 89006, 89008, 84332, 84334, 89102, 89104, 89108, 89116, 89118, 89120, 89122, 89126, 89128,
            89130, 89138, 89142, 89144, 89146, 89148, 85000, 85010, 85012, 85014, 85016, 85018, 85020, 85022,
            85024, 85026, 85028, 85036, 85038, 58198, 32058, 32068, 32070, 32122, 32124, 32126, 32128, 32130,
            79602, 28820, 28822, 28830, 28832, 28834, 32134, 13042, 89602, 89604, 89606, 89608, 89610, 89612,
            89616, 89618, 89620, 89622, 89624, 89626, 89628, 32040, 32060, 32064, 32112, 32206, 32208, 83003,
            83005, 83007, 83009, 83011, 83013, 83018, 83022, 83024, 83040, 83126, 59016, 59018, 59020, 59022,
            59024, 58040, 58142, 58144, 58146, 58174, 58024, 62012, 62016, 62020, 76152, 76154, 58154, 58192,
            68152, 68186
        )
        if ($Manifest.handlers.authentication.Count -in @(417,423)) {
            $taskExpectedCoreBusinessHandlers = @($taskExpectedCoreBusinessHandlers | Where-Object { $_ -ne 34114 })
        }
        if ($Manifest.handlers.authentication.Count -in @(423,424)) {
            $taskExpectedCoreBusinessHandlers += @(64078, 64084, 58116, 58108, 58120, 63006)
        }
        if ($Manifest.handlers.authentication.Count -ne 205 + $taskExpectedCoreBusinessHandlers.Count) {
            throw 'SDK initialization-login manifest core handler count mismatch.'
        }
        for ($taskAuthIndex = 0; $taskAuthIndex -lt $taskExpectedCoreBusinessHandlers.Count; $taskAuthIndex++) {
            $taskManifestIndex = 205 + $taskAuthIndex
            if (-not (Test-TaskIntegerValue $Manifest.handlers.authentication[$taskManifestIndex]) -or
                $Manifest.handlers.authentication[$taskManifestIndex] -ne $taskExpectedCoreBusinessHandlers[$taskAuthIndex]) {
                throw 'SDK initialization-login manifest core handler order mismatch.'
            }
        }
    }
    for ($taskIndex = 0; $taskIndex -lt $taskHandlers.Count; $taskIndex++) {
        if ($Manifest.handlers.sdk[$taskIndex] -isnot [string] -or $Manifest.handlers.sdk[$taskIndex] -cne $taskHandlers[$taskIndex]) {
            throw 'SDK initialization-login manifest handler order or route mismatch.'
        }
    }
    $taskModuleNames = @(
        'v5_server',
        'v5_server.business',
        'v5_server.business.h06_session',
        'v5_server.network',
        'v5_server.network.codec',
        'v5_server.network.framing',
        'v5_server.business.h05_tls_base_probe',
        'v5_server.business.h05_tls_resources_probe',
        'v5_server.business.local_sdk_cache_seed',
        'v5_server.business.h05_tls_token_probe',
        'v5_server.business.h05_tls_token_login',
        'v5_server.business.local_mix_identity',
        'v5_server.business.h05_tls_mix_login',
        'v5_server.business.h06_local_login',
        'v5_server.business.h06_local_voice_login',
        'v5_server.business.h06_local_authentication',
        'v5_server.business.h07_initialization',
        'v5_server.business.h07_progression',
        'v5_server.business.h07_account_snapshot',
        'v5_server.business.h07_local_initialization',
        'v5_server.business.h07_daily_sign_rewards',
        'v5_server.business.h07_continuous_rewards',
        'v5_server.business.h07_settings_store',
        'v5_server.business.h07_navigation',
        'v5_server.business.h07_archive_texts',
        'v5_server.business.h07_trust_gifts',
        'v5_server.business.h07_role_transactions',
        'v5_server.business.h07_favor_gifts',
        'v5_server.business.h07_role_stories',
        'v5_server.business.h07_role_collections',
        'v5_server.business.h07_role_archive_rules',
        'v5_server.business.h07_task_rewards',
        'v5_server.business.h07_local_resources',
        'v5_server.business.h07_station_shop',
        'v5_server.business.h07_character_growth',
        'v5_server.business.h07_character_growth_rules',
        'v5_server.business.h07_passport',
        'v5_server.business.h07_mail_attachments',
        'v5_server.business.h07_client_guides',
        'v5_server.business.h07_equipment',
        'v5_server.business.h07_equipment_rules',
        'v5_server.business.h07_servants',
        'v5_server.business.h07_servants_rules',
        'v5_server.business.h07_gear_rpc',
        'v5_server.business.h07_station',
        'v5_server.business.h07_station_rules',
        'v5_server.business.h07_equipment_enchant',
        'v5_server.business.h07_equipment_enchant_rules',
        'v5_server.business.h07_chips',
        'v5_server.business.h07_chips_rules',
        'v5_server.business.h07_astrolabe',
        'v5_server.business.h07_astrolabe_rules',
        'v5_server.business.h07_mimir_plans',
        'v5_server.business.h07_equipment_plans',
        'v5_server.business.h07_formations',
        'v5_server.business.h07_formations_rules',
        'v5_server.business.h07_battle_target',
        'v5_server.business.h08_seizure_rewards',
        'v5_server.business.h08_seizure_rules',
        'v5_server.network.battle_wire',
        'v5_server.network.battle_report',
        'v5_server.network.battle_channel',
        'v5_server.network.battle_endpoint',
        'v5_server.business.h08_battle_session',
        'v5_server.business.h08_battle_player',
        'v5_server.business.h08_seizure_battle',
        'v5_server.business.h08_story_rules',
        'v5_server.business.h08_story_replay',
        'v5_server.business.h08_prologue_rules',
        'v5_server.business.h08_expired_materials',
        'v5_server.business.h08_chapter_rewards',
        'v5_server.business.h08_battle_preferences',
        'v5_server.business.h08_resource_battles',
        'v5_server.business.h08_resource_battle_rules',
        'v5_server.business.h08_resource_battle_rpc',
        'v5_server.business.h08_captured_queries',
        'v5_server.business.h08_captured_selections',
        'v5_server.business.h08_equip_battle_rules',
        'v5_server.business.h08_equip_battles',
        'v5_server.business.h08_joint_rotation',
        'v5_server.business.h08_profile',
        'v5_server.business.h08_gm',
        'v5_server.business.h08_story_chat',
        'v5_server.business.h08_hall_interaction',
        'v5_server.business.h08_mail_catalog',
        'v5_server.business.h08_item_use',
        'v5_server.business.h08_draw_queries',
        'v5_server.business.h08_achievement_rules',
        'v5_server.business.h08_achievement',
        'v5_server.business.h08_weekly_mode_rules',
        'v5_server.business.h08_weekly_modes',
        'v5_server.business.h08_daily_shop_rules',
        'v5_server.business.h08_daily_shop',
        'v5_server.business.h08_configured_shop_rules',
        'v5_server.business.h08_configured_shop',
        'v5_server.business.h08_item_grant_rules',
        'v5_server.business.h08_item_grants',
        'v5_server.business.h08_polyhedron_redpoint',
        'v5_server.business.h07_hero_star_rules',
        'v5_server.business.h08_hero_trial',
        'v5_server.business.h07_hero_fragment_exchange',
        'v5_server.business.h07_trust_exchange',
        'v5_server.business.h07_weapon_modules',
        'v5_server.business.h07_servant_exchange',
        'v5_server.business.h08_shop_read_marks',
        'v5_server.business.h08_transition',
        'v5_server.business.h08_transition_rules',
        'v5_server.business.h08_dorm_preferences',
        'v5_server.business.h08_item_exchange',
        'v5_server.business.h08_race_collect',
        'v5_server.business.h08_race_collect_rules',
        'v5_server.business.h08_dance_sequences',
        'v5_server.business.h08_rogue_collection',
        'v5_server.business.h08_letter_read_marks',
        'v5_server.business.h08_accumulate_sign',
        'v5_server.business.h08_month_card_tip',
        'v5_server.business.h08_equipment_decompose',
        'v5_server.business.h08_equipment_decompose_rules',
        'v5_server.business.h08_recharge_rewards',
        'v5_server.business.h08_recharge_rewards_rules',
        'v5_server.business.h08_weekly_read_marks',
        'v5_server.business.h08_diamond_exchange',
        'v5_server.business.h08_relation_story_rewards',
        'v5_server.business.h08_relation_story_reward_rules',
        'v5_server.business.h08_loading_preferences',
        'v5_server.business.h08_combo_skill_upgrade',
        'v5_server.business.h08_combo_skill_upgrade_rules',
        'v5_server.business.h08_newbie_level_rewards',
        'v5_server.business.h08_newbie_level_reward_rules',
        'v5_server.business.h08_activity_point_rewards',
        'v5_server.business.h08_activity_point_reward_rules',
        'v5_server.business.h08_skin_story_rewards',
        'v5_server.business.h08_skin_story_reward_rules',
        'v5_server.business.h08_oath_story_reads',
        'v5_server.business.h08_oath_story_read_rules',
        'v5_server.business.h08_backhome_details',
        'v5_server.business.h08_draw_details_rules',
        'v5_server.business.h08_hero_choice_rules',
        'v5_server.business.h08_hero_choice',
        'v5_server.business.h08_unclaimed_tips',
        'v5_server.business.h08_dorm_layout',
        'v5_server.business.h08_sdk_images',
        'v5_server.business.h08_idol_pve',
        'v5_server.business.h08_idol_score',
        'v5_server.business.h08_canteen_claim',
        'v5_server.business.h08_canteen_claim_rules',
        'v5_server.business.h08_canteen_dispatch_rules',
        'v5_server.business.h08_normal_guides',
        'v5_server.business.h08_normal_guides_rules',
        'v5_server.business.h08_canteen_business',
        'v5_server.business.h08_canteen_business_rules',
        'v5_server.business.h09_history',
        'v5_server.business.h09_sqlite_schema',
        'v5_server.business.h09_sqlite_store',
        'v5_server.business.h09_state_schema',
        'v5_server.business.h09_state_codec',
        'v5_server.business.h09_state_parts',
        'v5_server.business.h09_runtime_state',
        'v5_server.business.h09_settings_store',
        'v5_server.business.h09_receipts',
        'v5_server.business.h09_confirmed_effects',
        'v5_server.business.h09_actual_login',
        'v5_server.business.h09_draw_rules',
        'v5_server.business.h08_chapter19_map',
        'v5_server.business.h08_chapter19_rules',
        'v5_server.business.h08_chapter_v2_map',
        'v5_server.business.h08_chapter_v2_map_rules',
        'v5_server.business.h09_hero_appearance',
        'v5_server.business.h09_hero_appearance_rules',
        'v5_server.business.h09_resident_music',
        'v5_server.business.h09_resident_music_rules',
        'v5_server.business.h09_dream_advance_rules',
        'v5_server.business.h09_dream_normal_data',
        'v5_server.business.h09_dream_normal_rules',
        'v5_server.business.h09_mythic_normal_rules',
        'v5_server.business.h09_newbie_sign',
        'v5_server.business.h09_warchess',
        'v5_server.business.h09_warchess_rules',
        'v5_server.business.h09_warchess_hex_rules',
        'v5_server.business.h09_warchess_data_rules',
        'v5_server.business.h09_warchess_data_maps_a',
        'v5_server.business.h09_warchess_data_maps_b',
        'v5_server.business.h09_warchess_adapter',
        'v5_server.business.h09_warchess_battle',
        'v5_server.business.h09_backhome_skill_rules',
        'v5_server.business.h09_backhome_skills',
        'v5_server.business.h09_canteen_human',
        'v5_server.business.h09_canteen_staff',
        'v5_server.business.h09_polyhedron',
        'v5_server.business.h09_polyhedron_rules',
        'v5_server.business.h09_polyhedron_data_contract',
        'v5_server.business.h09_polyhedron_data_cfg',
        'v5_server.business.h09_polyhedron_data_catalog',
        'v5_server.business.h09_polyhedron_data_trials',
        'v5_server.business.h09_polyhedron_projector',
        'v5_server.business.h09_polyhedron_adapter',
        'v5_server.business.h09_polyhedron_receipts',
        'v5_server.business.h09_polyhedron_battle',
        'v5_server.business.h09_polyhedron_task_rules',
        'v5_server.business.h09_pinball',
        'v5_server.business.h09_ash',
        'v5_server.business.h09_newbie_task_data',
        'v5_server.business.h09_newbie_lifecycle',
        'v5_server.business.h09_ash_data',
        'v5_server.business.h09_ash_projector',
        'v5_server.business.h09_ash_adapter',
        'v5_server.business.h09_ash_battle',
        'v5_server.business.h09_ash_receipts',
        'v5_server.business.h09_ash_shared_progress',
        'v5_server.business.h09_skuld',
        'v5_server.business.h09_skuld_data',
        'v5_server.business.h09_skuld_projector',
        'v5_server.business.h09_skuld_adapter',
        'v5_server.business.h09_skuld_battle',
        'v5_server.business.h09_skuld_receipts',
        'v5_server.business.h09_skuld_shared_progress',
        'v5_server.business.h09_osiris',
        'v5_server.business.h09_osiris_data',
        'v5_server.business.h09_osiris_seed',
        'v5_server.business.h09_osiris_projector',
        'v5_server.business.h09_osiris_adapter',
        'v5_server.business.h09_osiris_battle',
        'v5_server.business.h09_osiris_receipts',
        'v5_server.business.h09_osiris_shared_progress',
        'v5_server.business.h09_newbie_v3',
        'v5_server.business.h09_newbie_v3_data',
        'v5_server.business.h09_newbie_v3_grants',
        'v5_server.business.h09_newbie_v3_tasks',
        'v5_server.business.h09_newbie_v3_facts',
        'v5_server.business.h09_newbie_v3_events',
        'v5_server.business.h09_newbie_v3_projector',
        'v5_server.business.h09_newbie_v3_adapter',
        'v5_server.business.h09_newbie_v3_receipts',
        'v5_server.business.h09_newbie_v3_completion',
        'v5_server.business.h09_hodur_data',
        'v5_server.business.h09_hodur',
        'v5_server.business.h09_hodur_projector',
        'v5_server.business.h09_hodur_tasks',
        'v5_server.business.h09_hodur_adapter',
        'v5_server.business.h09_hodur_battle',
        'v5_server.business.h09_hodur_receipts',
        'v5_server.business.h09_tower_data',
        'v5_server.business.h09_tower',
        'v5_server.business.h09_tower_grants',
        'v5_server.business.h09_tower_projector',
        'v5_server.business.h09_tower_tasks',
        'v5_server.business.h09_tower_adapter',
        'v5_server.business.h09_tower_battle',
        'v5_server.business.h09_tower_receipts',
        'v5_server.business.h09_teaching_data',
        'v5_server.business.h09_teaching_player',
        'v5_server.business.h09_teaching_progress',
        'v5_server.business.h09_teaching_owner',
        'v5_server.business.h09_teaching_tasks',
        'v5_server.business.h09_teaching_adapter',
        'v5_server.business.h09_teaching_battle',
        'v5_server.business.h09_teaching_receipts',
        'v5_server.business.h09_birthday_rules',
        'v5_server.business.h09_profile_expiry',
        'v5_server.business.h09_core_verification_data',
        'v5_server.business.h09_core_verification_grants',
        'v5_server.business.h09_core_normal',
        'v5_server.business.h09_core_normal_projector',
        'v5_server.business.h09_core_normal_receipts',
        'v5_server.business.h09_core_normal_adapter',
        'v5_server.business.h09_core_normal_battle',
        'v5_server.business.h09_core_verification_conditions',
        'v5_server.business.h09_core_challenge_scope',
        'v5_server.business.h09_core_challenge',
        'v5_server.business.h09_core_challenge_projector',
        'v5_server.business.h09_core_challenge_adapter',
        'v5_server.business.h09_core_challenge_battle',
        'v5_server.business.h09_pinball_rules',
        'v5_server.business.h09_pinball_projector',
        'v5_server.business.h09_pinball_adapter',
        'v5_server.business.h09_pinball_receipts',
        'v5_server.business.h09_pinball_task_rules',
        'v5_server.business.h09_dorm_skill_effects',
        'v5_server.business.h09_pinball_battle_rules',
        'v5_server.business.h09_pinball_battle',
        'v5_server.business.h09_chapter_empty_team',
        'v5_server.business.h09_canteen_human_receipts',
        'v5_server.business.h09_rogueteam_activity_rules',
        'v5_server.business.h09_rogueteam_intents',
        'v5_server.business.h09_rogueteam_outside',
        'v5_server.business.h09_rogueteam_point_rules',
        'v5_server.business.h09_rogueteam_progression',
        'v5_server.business.h09_rogueteam_progression_data',
        'v5_server.business.h09_rogueteam_projector',
        'v5_server.business.h09_rogueteam_random',
        'v5_server.business.h09_rogueteam_receipts',
        'v5_server.business.h09_rogueteam_adapter',
        'v5_server.business.h09_rogueteam_rules',
        'v5_server.business.h09_rogueteam_data',
        'v5_server.business.h09_rogueteam_event_data',
        'v5_server.business.h09_rogueteam',
        'v5_server.business.h09_rogueteam_events',
        'v5_server.business.h09_rogueteam_pool301',
        'v5_server.business.h09_rogueteam_heroes',
        'v5_server.business.h09_rogueteam_trial_rules',
        'v5_server.business.h09_rogueteam_controls',
        'v5_server.business.h09_rogueteam_preparation',
        'v5_server.business.h09_rogueteam_tactics',
        'v5_server.business.h09_rogueteam_tactic_bag',
        'v5_server.business.h09_rogueteam_task_data',
        'v5_server.business.h09_rogueteam_task_rules',
        'v5_server.business.h09_rogueteam_active',
        'v5_server.business.h09_rogueteam_run_state',
        'v5_server.business.h09_rogueteam_run_actions',
        'v5_server.business.h09_rogueteam_shared_progress',
        'v5_server.business.h09_rogueteam_run_facts',
        'v5_server.business.h09_rogueteam_presentation',
        'v5_server.business.h09_rogueteam_battle_actions',
        'v5_server.business.h09_rogueteam_window_actions',
        'v5_server.business.h09_rogueteam_player',
        'v5_server.business.h09_rogueteam_battle',
        'v5_server.business.h09_rogueteam_room_actions',
        'v5_server.business.h09_birthday_mail',
        'v5_server.business.h09_vehicle_ball',
        'v5_server.business.h09_vehicle_ball_adapter',
        'v5_server.business.h09_vehicle_ball_data',
        'v5_server.business.h09_vehicle_ball_projector',
        'v5_server.business.h09_vehicle_ball_receipts',
        'v5_server.business.h09_vehicle_ball_rules',
        'v5_server.business.h09_vehicle_ball_task_rules',
        'v5_server.business.h09_summer_pub',
        'v5_server.business.h09_summer_pub_adapter',
        'v5_server.business.h09_summer_pub_battle',
        'v5_server.business.h09_summer_pub_data',
        'v5_server.business.h09_summer_pub_projector',
        'v5_server.business.h09_summer_pub_receipts',
        'v5_server.business.h09_summer_pub_tasks',
        'v5_server.business.h09_summer_pub_teams',
        'v5_server.business.h08_ordinary_chapters',
        'v5_server.business.h08_chapter_eleven_rules',
        'v5_server.business.h09_kadas_adapter',
        'v5_server.business.h09_kadas_data',
        'v5_server.business.h09_kadas_projector',
        'v5_server.business.h09_kadas_race',
        'v5_server.business.h09_kadas_task_rules',
        'v5_server.business.h09_autochess_adapter',
        'v5_server.business.h09_autochess_battle',
        'v5_server.business.h09_autochess_combat',
        'v5_server.business.h09_autochess_combat_data',
        'v5_server.business.h09_autochess_enemy',
        'v5_server.business.h09_autochess_enemy_data',
        'v5_server.business.h09_autochess_positions',
        'v5_server.business.h09_autochess_preparation',
        'v5_server.business.h09_autochess_progress',
        'v5_server.business.h09_autochess_progress_data',
        'v5_server.business.h09_autochess_projector',
        'v5_server.business.h09_autochess_props',
        'v5_server.business.h09_autochess_receipts',
        'v5_server.business.h09_autochess_round',
        'v5_server.business.h09_autochess_session',
        'v5_server.business.h09_autochess_shop',
        'v5_server.business.h09_autochess_shop_data',
        'v5_server.business.h09_summer_board_activity',
        'v5_server.business.h09_summer_board_adapter',
        'v5_server.business.h09_summer_board_battle',
        'v5_server.business.h09_summer_board_board',
        'v5_server.business.h09_summer_board_chance',
        'v5_server.business.h09_summer_board_data',
        'v5_server.business.h09_summer_board_games',
        'v5_server.business.h09_summer_board_movement',
        'v5_server.business.h09_summer_board_nested',
        'v5_server.business.h09_summer_board_npc',
        'v5_server.business.h09_summer_board_points',
        'v5_server.business.h09_summer_board_progress',
        'v5_server.business.h09_summer_board_projector',
        'v5_server.business.h09_summer_board_props',
        'v5_server.business.h09_summer_board_session',
        'v5_server.business.h09_summer_board_support',
        'v5_server.business.h09_quanzhou',
        'v5_server.business.h09_quanzhou_contract_data',
        'v5_server.business.h09_quanzhou_adapter',
        'v5_server.business.h09_quanzhou_battle',
        'v5_server.business.h09_quanzhou_data',
        'v5_server.business.h09_quanzhou_projector',
        'v5_server.business.h09_quanzhou_receipts',
        'v5_server.business.h08_return_rewards',
        'v5_server.business.h08_return_rewards_rules',
        'v5_server.business.h09_pt_scroll',
        'v5_server.business.h09_pt_scroll_battle',
        'v5_server.business.h09_pt_scroll_data',
        'v5_server.business.h09_pt_scroll_rules',
        'v5_server.business.h08_idol_rank',
        'v5_server.business.h08_idol_weekly',
        'v5_server.business.h09_rhythm_game',
        'v5_server.business.h09_limited_draw',
        'v5_server.business.h09_limited_draw_data',
        'v5_server.business.h09_sphero_adapter',
        'v5_server.business.h09_sphero_battle',
        'v5_server.business.h09_sphero_data',
        'v5_server.business.h09_sphero_leisure_data',
        'v5_server.business.h09_sphero_projector',
        'v5_server.business.h09_sphero_receipts',
        'v5_server.business.h09_profile_expiry_notices',
        'v5_server.business.h09_rogue_card_adapter',
        'v5_server.business.h09_rogue_card_data',
        'v5_server.business.h09_rogue_card_projector',
        'v5_server.business.h09_rogue_card_receipts',
        'v5_server.business.h09_rogue_card_rules',
        'v5_server.business.h09_rogue_card_task_rules',
        'v5_server.business.h09_quanzhou_trial_data',
        'v5_server.business.h09_cultivate_data',
        'v5_server.business.h09_cultivate_hero',
        'v5_server.business.h09_cultivate_adapter',
        'v5_server.business.h09_canteen_manual_receipts',
        'v5_server.business.h09_draw_regression_tasks'
        'v5_server.business.h09_local_orders'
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
        (Join-Path $taskRepo 'v5_server\business\local_mix_identity.py'),
        (Join-Path $taskRepo 'v5_server\business\h05_tls_mix_login.py'),
        (Join-Path $taskRepo 'v5_server\business\h06_local_login.py'),
        (Join-Path $taskRepo 'v5_server\business\h06_local_voice_login.py'),
        (Join-Path $taskRepo 'v5_server\business\h06_local_authentication.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_initialization.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_progression.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_account_snapshot.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_local_initialization.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_daily_sign_rewards.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_continuous_rewards.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_settings_store.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_navigation.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_archive_texts.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_trust_gifts.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_role_transactions.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_favor_gifts.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_role_stories.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_role_collections.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_role_archive_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_task_rewards.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_local_resources.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_station_shop.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_character_growth.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_character_growth_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_passport.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_mail_attachments.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_client_guides.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_equipment.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_equipment_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_servants.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_servants_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_gear_rpc.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_station.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_station_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_equipment_enchant.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_equipment_enchant_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_chips.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_chips_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_astrolabe.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_astrolabe_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_mimir_plans.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_equipment_plans.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_formations.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_formations_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_battle_target.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_seizure_rewards.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_seizure_rules.py'),
        (Join-Path $taskRepo 'v5_server\network\battle_wire.py'),
        (Join-Path $taskRepo 'v5_server\network\battle_report.py'),
        (Join-Path $taskRepo 'v5_server\network\battle_channel.py'),
        (Join-Path $taskRepo 'v5_server\network\battle_endpoint.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_battle_session.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_battle_player.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_seizure_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_story_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_story_replay.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_prologue_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_expired_materials.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_chapter_rewards.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_battle_preferences.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_resource_battles.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_resource_battle_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_resource_battle_rpc.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_captured_queries.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_captured_selections.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_equip_battle_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_equip_battles.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_joint_rotation.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_profile.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_gm.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_story_chat.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_hall_interaction.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_mail_catalog.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_item_use.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_draw_queries.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_achievement_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_achievement.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_weekly_mode_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_weekly_modes.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_daily_shop_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_daily_shop.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_configured_shop_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_configured_shop.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_item_grant_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_item_grants.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_polyhedron_redpoint.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_hero_star_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_hero_trial.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_hero_fragment_exchange.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_trust_exchange.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_weapon_modules.py'),
        (Join-Path $taskRepo 'v5_server\business\h07_servant_exchange.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_shop_read_marks.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_transition.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_transition_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_dorm_preferences.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_item_exchange.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_race_collect.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_race_collect_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_dance_sequences.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_rogue_collection.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_letter_read_marks.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_accumulate_sign.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_month_card_tip.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_equipment_decompose.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_equipment_decompose_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_recharge_rewards.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_recharge_rewards_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_weekly_read_marks.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_diamond_exchange.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_relation_story_rewards.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_relation_story_reward_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_loading_preferences.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_combo_skill_upgrade.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_combo_skill_upgrade_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_newbie_level_rewards.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_newbie_level_reward_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_activity_point_rewards.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_activity_point_reward_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_skin_story_rewards.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_skin_story_reward_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_oath_story_reads.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_oath_story_read_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_backhome_details.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_draw_details_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_hero_choice_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_hero_choice.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_unclaimed_tips.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_dorm_layout.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_sdk_images.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_idol_pve.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_idol_score.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_canteen_claim.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_canteen_claim_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_canteen_dispatch_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_normal_guides.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_normal_guides_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_canteen_business.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_canteen_business_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_history.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_sqlite_schema.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_sqlite_store.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_state_schema.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_state_codec.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_state_parts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_runtime_state.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_settings_store.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_confirmed_effects.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_actual_login.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_draw_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_chapter19_map.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_chapter19_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_chapter_v2_map.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_chapter_v2_map_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_hero_appearance.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_hero_appearance_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_resident_music.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_resident_music_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_dream_advance_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_dream_normal_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_dream_normal_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_mythic_normal_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_newbie_sign.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_warchess.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_warchess_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_warchess_hex_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_warchess_data_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_warchess_data_maps_a.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_warchess_data_maps_b.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_warchess_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_warchess_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_backhome_skill_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_backhome_skills.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_canteen_human.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_canteen_staff.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_polyhedron.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_polyhedron_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_polyhedron_data_contract.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_polyhedron_data_cfg.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_polyhedron_data_catalog.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_polyhedron_data_trials.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_polyhedron_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_polyhedron_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_polyhedron_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_polyhedron_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_polyhedron_task_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_pinball.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_ash.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_newbie_task_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_newbie_lifecycle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_ash_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_ash_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_ash_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_ash_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_ash_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_ash_shared_progress.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_skuld.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_skuld_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_skuld_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_skuld_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_skuld_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_skuld_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_skuld_shared_progress.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_osiris.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_osiris_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_osiris_seed.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_osiris_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_osiris_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_osiris_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_osiris_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_osiris_shared_progress.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_newbie_v3.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_newbie_v3_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_newbie_v3_grants.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_newbie_v3_tasks.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_newbie_v3_facts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_newbie_v3_events.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_newbie_v3_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_newbie_v3_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_newbie_v3_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_newbie_v3_completion.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_hodur_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_hodur.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_hodur_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_hodur_tasks.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_hodur_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_hodur_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_hodur_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_tower_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_tower.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_tower_grants.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_tower_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_tower_tasks.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_tower_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_tower_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_tower_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_teaching_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_teaching_player.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_teaching_progress.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_teaching_owner.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_teaching_tasks.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_teaching_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_teaching_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_teaching_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_birthday_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_profile_expiry.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_core_verification_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_core_verification_grants.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_core_normal.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_core_normal_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_core_normal_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_core_normal_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_core_normal_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_core_verification_conditions.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_core_challenge_scope.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_core_challenge.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_core_challenge_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_core_challenge_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_core_challenge_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_pinball_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_pinball_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_pinball_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_pinball_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_pinball_task_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_dorm_skill_effects.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_pinball_battle_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_pinball_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_chapter_empty_team.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_canteen_human_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_activity_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_intents.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_outside.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_point_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_progression.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_progression_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_random.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_event_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_events.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_pool301.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_heroes.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_trial_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_controls.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_preparation.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_tactics.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_tactic_bag.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_task_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_task_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_active.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_run_state.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_run_actions.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_shared_progress.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_run_facts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_presentation.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_battle_actions.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_window_actions.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_player.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogueteam_room_actions.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_birthday_mail.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_vehicle_ball.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_vehicle_ball_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_vehicle_ball_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_vehicle_ball_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_vehicle_ball_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_vehicle_ball_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_vehicle_ball_task_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_pub.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_pub_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_pub_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_pub_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_pub_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_pub_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_pub_tasks.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_pub_teams.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_ordinary_chapters.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_chapter_eleven_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_kadas_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_kadas_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_kadas_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_kadas_race.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_kadas_task_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_combat.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_combat_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_enemy.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_enemy_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_positions.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_preparation.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_progress.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_progress_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_props.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_round.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_session.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_shop.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_autochess_shop_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_activity.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_board.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_chance.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_games.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_movement.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_nested.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_npc.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_points.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_progress.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_props.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_session.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_summer_board_support.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_quanzhou.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_quanzhou_contract_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_quanzhou_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_quanzhou_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_quanzhou_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_quanzhou_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_quanzhou_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_return_rewards.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_return_rewards_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_pt_scroll.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_pt_scroll_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_pt_scroll_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_pt_scroll_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_idol_rank.py'),
        (Join-Path $taskRepo 'v5_server\business\h08_idol_weekly.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rhythm_game.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_limited_draw.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_limited_draw_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_sphero_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_sphero_battle.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_sphero_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_sphero_leisure_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_sphero_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_sphero_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_profile_expiry_notices.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogue_card_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogue_card_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogue_card_projector.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogue_card_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogue_card_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_rogue_card_task_rules.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_quanzhou_trial_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_cultivate_data.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_cultivate_hero.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_cultivate_adapter.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_canteen_manual_receipts.py'),
        (Join-Path $taskRepo 'v5_server\business\h09_draw_regression_tasks.py')
        (Join-Path $taskRepo 'v5_server\business\h09_local_orders.py')
    )
    if ($Manifest.modules -isnot [Management.Automation.PSCustomObject]) {
        throw 'SDK initialization-login module or runtime manifest entry is invalid.'
    }
    $taskModuleCount = @($Manifest.modules.PSObject.Properties).Count
    if ($taskModuleCount -notin @(151,161,162,316,317,318,325,333,334,339,356,372,404,405,409,410,411)) {
        throw 'SDK initialization-login module or runtime manifest entry is invalid.'
    }
    if ($taskModuleCount -eq 410) {
        $taskModuleNames = $taskModuleNames[0..409]
        $taskModulePaths = $taskModulePaths[0..409]
    }
    if ($taskModuleCount -le 409) {
        $taskModuleNames = $taskModuleNames[0..408]
        $taskModulePaths = $taskModulePaths[0..408]
    }
    if ($taskModuleCount -eq 372 -or $taskModuleCount -in @(404,405)) {
        $filteredNames = @()
        $filteredPaths = @()
        $newBusinessModules = @(
            'v5_server.business.h09_cultivate_data',
            'v5_server.business.h09_cultivate_hero',
            'v5_server.business.h09_cultivate_adapter',
            'v5_server.business.h09_canteen_manual_receipts'
        )
        for ($taskIndex = 0; $taskIndex -lt $taskModuleNames.Count; $taskIndex++) {
            $taskModuleName = $taskModuleNames[$taskIndex]
            if (($taskModuleCount -eq 372 -and ($taskIndex -ge 373 -or $taskModuleName -ceq 'v5_server.business.h08_ordinary_chapters')) -or
                ($taskModuleCount -in @(404,405) -and $newBusinessModules -ccontains $taskModuleName) -or
                ($taskModuleCount -eq 404 -and $taskModuleName -ceq 'v5_server.business.h08_ordinary_chapters')) {
                continue
            }
            $filteredNames += $taskModuleName
            $filteredPaths += $taskModulePaths[$taskIndex]
        }
        $taskModuleNames = $filteredNames
        $taskModulePaths = $filteredPaths
    } elseif ($taskModuleCount -in @(316,317,318,325,333,334,339,356)) {
        $filteredNames = @()
        $filteredPaths = @()
        for ($taskIndex = 0; $taskIndex -lt $taskModuleNames.Count; $taskIndex++) {
            $taskModuleName = $taskModuleNames[$taskIndex]
            if ($taskIndex -ge 356 -or ($taskModuleCount -le 339 -and $taskIndex -ge 339) -or ($taskModuleCount -le 334 -and $taskIndex -ge 334) -or ($taskModuleCount -le 333 -and $taskIndex -ge 333) -or ($taskModuleCount -le 325 -and $taskIndex -ge 325) -or ($taskModuleCount -le 318 -and $taskIndex -ge 318) -or
                ($taskModuleCount -lt 318 -and $taskModuleName -ceq 'v5_server.business.h09_birthday_mail') -or
                ($taskModuleCount -eq 316 -and $taskModuleName -ceq 'v5_server.business.h09_birthday_rules')) {
                continue
            }
            $filteredNames += $taskModuleName
            $filteredPaths += $taskModulePaths[$taskIndex]
        }
        $taskModuleNames = $filteredNames
        $taskModulePaths = $filteredPaths
    } elseif ($taskModuleCount -lt 318) {
        $taskModuleNames = @($taskModuleNames[0..($taskModuleCount - 1)])
        $taskModulePaths = @($taskModulePaths[0..($taskModuleCount - 1)])
    }
    if ($taskModuleNames.Count -ne $taskModuleCount -or $taskModulePaths.Count -ne $taskModuleCount -or
        -not (Test-TaskExactFields $Manifest.modules $taskModuleNames) -or
        $Manifest.runtime -isnot [Management.Automation.PSCustomObject] -or
        $Manifest.environment -isnot [Management.Automation.PSCustomObject] -or
        $Manifest.bootstrap -isnot [Management.Automation.PSCustomObject]) {
        throw 'SDK initialization-login module or runtime manifest entry is invalid.'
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
        throw 'SDK initialization-login runtime or bootstrap declaration is invalid.'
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
        throw 'SDK initialization-login environment declaration is invalid.'
    }
    foreach ($taskRuntimeFile in $Manifest.runtime.files) {
        if (-not (Test-TaskExactFields $taskRuntimeFile @('path','sha256')) -or
            $taskRuntimeFile.path -isnot [string] -or -not [IO.Path]::IsPathRooted($taskRuntimeFile.path) -or
            -not (Test-TaskSha256 $taskRuntimeFile.sha256)) {
            throw 'SDK initialization-login runtime file declaration is invalid.'
        }
    }
    for ($taskIndex = 0; $taskIndex -lt $taskModuleNames.Count; $taskIndex++) {
        $taskModuleName = $taskModuleNames[$taskIndex]
        $taskModule = $Manifest.modules.PSObject.Properties[$taskModuleName].Value
        if (-not (Test-TaskExactFields $taskModule @('path','sha256')) -or
            $taskModule.path -isnot [string] -or $taskModule.path -cne $taskModulePaths[$taskIndex] -or
            -not (Test-TaskSha256 $taskModule.sha256)) {
            throw 'SDK initialization-login module declaration is invalid.'
        }
    }
    foreach ($taskRole in $taskArtifactRoles) {
        $taskArtifact = $Manifest.artifacts.PSObject.Properties[$taskRole].Value
        if (-not (Test-TaskExactFields $taskArtifact @('path','sha256')) -or
            $taskArtifact.path -isnot [string] -or -not (Test-TaskSha256 $taskArtifact.sha256)) {
            throw 'SDK initialization-login manifest artifact row is invalid.'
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
        $Manifest.artifacts.content_config.path -cne $taskContentConfigMasterPath -or
        $Manifest.artifacts.content_config.sha256 -cne $Plan.content_config_sha256 -or
        $Manifest.artifacts.seed.path -cne $taskSeedMasterPath -or
        $Manifest.artifacts.seed.sha256 -cne $Plan.seed_sha256 -or
        $Manifest.artifacts.login_plan.path -cne $taskLoginPlanMasterPath -or
        $Manifest.artifacts.login_plan.sha256 -cne $Plan.login_plan_sha256 -or
        $Manifest.artifacts.settings_store_config.path -cne $taskSettingsStoreConfigMasterPath -or
        $Manifest.artifacts.settings_store_config.sha256 -cne $Plan.settings_store_config_sha256 -or
        $Manifest.artifacts.navigation_catalog.path -cne $taskNavigationCatalogMasterPath -or
        $Manifest.artifacts.navigation_catalog.sha256 -cne $Plan.navigation_catalog_sha256 -or
        $Manifest.artifacts.progression_catalog.path -cne $taskProgressionCatalogMasterPath -or
        $Manifest.artifacts.progression_catalog.sha256 -cne $Plan.progression_catalog_sha256 -or
        $Manifest.artifacts.schema.path -cne $taskSchemaPath -or
        $Manifest.artifacts.schema.sha256 -cne $Plan.schema_sha256 -or
        $Plan.schema_sha256 -cne $taskSchemaSHA256 -or
        $Manifest.cwd -cne $taskConfigDirectory) {
        throw 'SDK initialization-login manifest response, resource, seed or identity binding mismatch.'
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
        throw 'SDK initialization-login config shape or tuple mismatch.'
    }
    foreach ($taskHashName in @(
        'base_response_sha256','update_response_sha256','resource_index_sha256',
        'local_sdk_cache_seed_sha256','sdk_token_response_sha256','local_mix_identity_sha256'
    )) {
        if (-not (Test-TaskSha256 $Config.$taskHashName) -or $Config.$taskHashName -cne $Plan.$taskHashName) {
            throw 'SDK initialization-login config artifact binding mismatch.'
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
        throw 'SDK initialization-login config does not bind the plan and manifest.'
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

function Assert-TaskInitializationJsonObject {
    param([object]$Value)
    if ($Value -isnot [Management.Automation.PSCustomObject] -or
        @($Value.PSObject.Properties).Count -eq 0 -or
        -not (Test-TaskIntegerValue $Value.format_version) -or $Value.format_version -ne 5 -or
        -not (Test-TaskExactFields $Value.tuple @('app','resource','version')) -or
        -not (Test-TaskIntegerValue $Value.tuple.app) -or $Value.tuple.app -ne 307 -or
        -not (Test-TaskIntegerValue $Value.tuple.resource) -or $Value.tuple.resource -ne 321 -or
        $Value.tuple.version -isnot [string] -or $Value.tuple.version -cne '5.3.1') {
        throw 'Initialization artifact must be a nonempty format-version 5 object with the exact 5.3.1 tuple.'
    }
    return $true
}

function Assert-TaskInitializationJsonCopies {
    param([object]$Plan)
    $taskCopies = @(
        @{Path=$taskContentConfigPath;SHA=$Plan.content_config_sha256},
        @{Path=$taskInitializationSeedPath;SHA=$Plan.seed_sha256},
        @{Path=$taskLoginPlanPath;SHA=$Plan.login_plan_sha256}
    )
    foreach ($taskCopy in $taskCopies) {
        $taskBytes = Read-TaskBoundedBytes $taskCopy.Path $taskMaximumInitializationJsonBytes
        if ((Get-TaskBytesSha256 $taskBytes) -cne $taskCopy.SHA) {
            throw 'Initialization artifact copy does not match the plan hash.'
        }
        try {
            $taskValue = ConvertFrom-TaskJsonBytesStrict $taskBytes
        } catch {
            throw 'Initialization artifact copy is not valid strict JSON.'
        }
        $null = Assert-TaskInitializationJsonObject $taskValue
    }
    return $true
}

function Assert-TaskNavigationCatalogCopy {
    param([object]$Plan)
    $taskBytes = Read-TaskBoundedBytes $taskNavigationCatalogPath $taskMaximumNavigationCatalogBytes
    if ((Get-TaskBytesSha256 $taskBytes) -cne $Plan.navigation_catalog_sha256) {
        throw 'Navigation catalog copy does not match the plan hash.'
    }
    return $true
}

function Assert-TaskProgressionCatalogCopy {
    param([object]$Plan)
    $taskBytes = Read-TaskBoundedBytes $taskProgressionCatalogPath $taskMaximumProgressionCatalogBytes
    if ((Get-TaskBytesSha256 $taskBytes) -cne $Plan.progression_catalog_sha256) {
        throw 'Progression catalog copy does not match the plan hash.'
    }
    return $true
}

function Assert-TaskSettingsStoreConfig {
    param([object]$Plan, [switch]$InspectStoreDirectory)
    if (-not (Test-TaskSha256 $Plan.settings_store_config_sha256)) {
        throw 'Settings-store config plan hash is invalid.'
    }
    # Assert-TaskMixPrivateMaster verifies the private source in the parent only.
    # Shared preflight reads just the hash-bound copy available to the lab user.
    $taskBytes = Read-TaskBoundedBytes $taskSettingsStoreConfigPath $taskMaximumSettingsStoreConfigBytes
    if ((Get-TaskBytesSha256 $taskBytes) -cne $Plan.settings_store_config_sha256) {
        throw 'Lab settings-store config copy does not match the plan.'
    }
    try { $taskConfig = ConvertFrom-TaskJsonBytesStrict $taskBytes }
    catch { throw ('Settings-store config is not strict JSON: ' + $_.Exception.Message) }
    $taskSettingsConfigFields = @(
        'format_version','path','binding','archive_text_policy','navigation_catalog_sha256','progression_catalog_sha256',
        'daily_sign_asset_sha256','seven_day_activity_asset_sha256','reward_capture_sha256','role_gift_rules_sha256'
    )
    if (-not (Test-TaskExactFields $taskConfig $taskSettingsConfigFields) -or
        -not (Test-TaskIntegerValue $taskConfig.format_version) -or $taskConfig.format_version -ne 7 -or
        $taskConfig.path -isnot [string] -or -not [IO.Path]::IsPathRooted($taskConfig.path) -or
        ([regex]::Split($taskConfig.path,'[\\/]') -contains '..') -or
        -not (Test-TaskExactFields $taskConfig.binding @('session_config_sha256','seed_sha256','content_config_sha256')) -or
        $taskConfig.binding.session_config_sha256 -cne $Plan.local_session_config_sha256 -or
        $taskConfig.binding.seed_sha256 -cne $Plan.seed_sha256 -or
        $taskConfig.binding.content_config_sha256 -cne $Plan.content_config_sha256) {
        throw 'Settings-store config shape, path, or source binding mismatch.'
    }
    if (-not (Test-TaskSha256 $taskConfig.navigation_catalog_sha256) -or
        $taskConfig.navigation_catalog_sha256 -cne $Plan.navigation_catalog_sha256) {
        throw 'Settings-store config navigation catalog binding mismatch.'
    }
    if (-not (Test-TaskSha256 $taskConfig.progression_catalog_sha256) -or
        $taskConfig.progression_catalog_sha256 -cne $Plan.progression_catalog_sha256) {
        throw 'Settings-store config progression catalog binding mismatch.'
    }
    if (-not (Test-TaskSha256 $taskConfig.daily_sign_asset_sha256) -or
        $taskConfig.daily_sign_asset_sha256 -cne $taskDailySignAssetSHA256) {
        throw 'Settings-store config daily-sign asset binding mismatch.'
    }
    if (-not (Test-TaskSha256 $taskConfig.seven_day_activity_asset_sha256) -or
        $taskConfig.seven_day_activity_asset_sha256 -cne $taskSevenDayActivityAssetSHA256) {
        throw 'Settings-store config seven-day activity binding mismatch.'
    }
    if (-not (Test-TaskSha256 $taskConfig.reward_capture_sha256) -or
        $taskConfig.reward_capture_sha256 -cne $taskRewardCaptureSHA256) {
        throw 'Settings-store config reward capture binding mismatch.'
    }
    if (-not (Test-TaskSha256 $taskConfig.role_gift_rules_sha256)) {
        throw 'Settings-store config role-gift rules digest shape is invalid.'
    }
    if ($taskConfig.format_version -eq 7) {
        $taskPolicy = $taskConfig.archive_text_policy
        if (-not (Test-TaskExactFields $taskPolicy @('format_version','capture_sha256','decoded_sha256','seed_sha256','archives')) -or
            -not (Test-TaskIntegerValue $taskPolicy.format_version) -or $taskPolicy.format_version -ne 1 -or
            -not (Test-TaskSha256 $taskPolicy.capture_sha256) -or
            -not (Test-TaskSha256 $taskPolicy.decoded_sha256) -or
            -not (Test-TaskSha256 $taskPolicy.seed_sha256) -or
            $taskPolicy.seed_sha256 -cne $Plan.seed_sha256 -or
            $taskPolicy.archives -isnot [pscustomobject] -or
            @($taskPolicy.archives.PSObject.Properties).Count -lt 1 -or
            @($taskPolicy.archives.PSObject.Properties).Count -gt 4096) {
            throw 'Archive text policy shape or source binding mismatch.'
        }
        foreach ($taskArchiveProperty in $taskPolicy.archives.PSObject.Properties) {
            if ($taskArchiveProperty.Name -cnotmatch '\A[1-9][0-9]{0,9}\z' -or
                [long]$taskArchiveProperty.Name -gt 4294967295 -or
                $taskArchiveProperty.Value -isnot [array] -or
                $taskArchiveProperty.Value.Count -lt 1 -or
                $taskArchiveProperty.Value.Count -gt 5) {
                throw 'Archive text policy archive or slot list is invalid.'
            }
            $taskPreviousSlot = 0
            foreach ($taskSlot in $taskArchiveProperty.Value) {
                if (-not (Test-TaskIntegerValue $taskSlot) -or $taskSlot -lt 1 -or $taskSlot -gt 5 -or $taskSlot -le $taskPreviousSlot) {
                    throw 'Archive text policy slots must be sorted, unique values from one through five.'
                }
                $taskPreviousSlot = $taskSlot
            }
        }
    }
    $taskStorePath = [IO.Path]::GetFullPath($taskConfig.path)
    $taskStoreParent = [IO.Path]::GetDirectoryName($taskStorePath)
    if ($taskStorePath -cne $taskConfig.path -or [IO.Path]::GetFileName($taskStorePath).Length -eq 0 -or
        [string]::IsNullOrWhiteSpace($taskStoreParent) -or
        [IO.Path]::GetFullPath($taskStoreParent) -cne $taskStoreParent) {
        throw 'Settings-store path must have a canonical parent.'
    }
    # Only the service-side parent inspects its private save directory.
    # The isolated client verifies the bound config and live health instead.
    if ($InspectStoreDirectory) {
        if (-not [IO.Directory]::Exists($taskStoreParent)) {
            throw 'Settings-store parent is unavailable to the service account.'
        }
        Assert-TaskPlainPath $taskStoreParent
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
    if (-not (Test-TaskSha256 $Plan.content_config_sha256) -or
        (Get-TaskBoundFileHash $taskContentConfigMasterPath $taskMaximumInitializationJsonBytes) -cne $Plan.content_config_sha256 -or
        -not (Test-TaskSha256 $Plan.seed_sha256) -or
        (Get-TaskBoundFileHash $taskSeedMasterPath $taskMaximumInitializationJsonBytes) -cne $Plan.seed_sha256 -or
        -not (Test-TaskSha256 $Plan.login_plan_sha256) -or
        (Get-TaskBoundFileHash $taskLoginPlanMasterPath $taskMaximumInitializationJsonBytes) -cne $Plan.login_plan_sha256) {
        throw 'Private initialization artifact masters do not match the plan.'
    }
    if (-not (Test-TaskSha256 $Plan.settings_store_config_sha256) -or
        (Get-TaskBoundFileHash $taskSettingsStoreConfigMasterPath $taskMaximumSettingsStoreConfigBytes) -cne $Plan.settings_store_config_sha256) {
        throw 'Private settings-store config master does not match the plan.'
    }
    if (-not (Test-TaskSha256 $Plan.navigation_catalog_sha256) -or
        (Get-TaskBoundFileHash $taskNavigationCatalogMasterPath $taskMaximumNavigationCatalogBytes) -cne $Plan.navigation_catalog_sha256) {
        throw 'Private navigation catalog master does not match the plan.'
    }
    if (-not (Test-TaskSha256 $Plan.progression_catalog_sha256) -or
        (Get-TaskBoundFileHash $taskProgressionCatalogMasterPath $taskMaximumProgressionCatalogBytes) -cne $Plan.progression_catalog_sha256) {
        throw 'Private progression catalog master does not match the plan.'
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
    param([string]$Text, [string]$RawBytesSha256)
    # Cache only duplicate-key validation, keyed by the hash of freshly read bytes.
    # ConvertFrom-Json still creates a new object for every call; retain at most 64 digests.
    $taskDigestCacheable = $RawBytesSha256 -cmatch '\A[0-9a-f]{64}\z'
    if ($taskDigestCacheable -and $null -eq $script:taskStrictJsonValidatedHashes) {
        $script:taskStrictJsonValidatedHashes = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::Ordinal)
    }
    $taskDigestValidated = $taskDigestCacheable -and $script:taskStrictJsonValidatedHashes.Contains($RawBytesSha256)
    if (-not $taskDigestValidated -and (Test-TaskJsonHasDuplicateKeys $Text)) {
        throw 'Duplicate or malformed JSON keys refused.'
    }
    $taskValue = ConvertFrom-Json -InputObject $Text -ErrorAction Stop
    if ($taskDigestCacheable -and -not $taskDigestValidated -and $script:taskStrictJsonValidatedHashes.Count -lt 64) {
        $null = $script:taskStrictJsonValidatedHashes.Add($RawBytesSha256)
    }
    return $taskValue
}

function ConvertFrom-TaskJsonBytesStrict {
    param([byte[]]$Bytes, [switch]$AllowBom)
    $taskDigest = Get-TaskBytesSha256 $Bytes
    $taskText = ConvertFrom-TaskUtf8Bytes $Bytes -AllowBom:$AllowBom
    return ConvertFrom-TaskJsonStrict $taskText $taskDigest
}

function Get-TaskJsonFile {
    param([string]$Path, [long]$MaximumBytes, [switch]$AllowBom)
    $taskBytes = Read-TaskBoundedBytes $Path $MaximumBytes
    return ConvertFrom-TaskJsonBytesStrict $taskBytes -AllowBom:$AllowBom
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

function Write-TaskAtomicJsonCreateNew {
    param([string]$Path, [object]$Value)
    Assert-TaskPlainPath $Path -AllowMissingLeaf
    $taskText = ConvertTo-Json -InputObject $Value -Depth 12
    $taskEncoding = New-Object Text.UTF8Encoding($false, $true)
    $taskBytes = $taskEncoding.GetBytes($taskText + [Environment]::NewLine)
    $taskTemporaryPath = $Path + '.tmp-' + [Guid]::NewGuid().ToString('N')
    Assert-TaskPlainPath $taskTemporaryPath -AllowMissingLeaf
    $taskStream = [IO.File]::Open($taskTemporaryPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try {
        $taskStream.Write($taskBytes, 0, $taskBytes.Length)
        $taskStream.Flush($true)
    } finally { $taskStream.Dispose() }
    try {
        Assert-TaskPlainPath $Path -AllowMissingLeaf
        [IO.File]::Move($taskTemporaryPath, $Path)
        Assert-TaskPlainPath $Path
    } catch {
        if (Test-Path -LiteralPath $taskTemporaryPath -PathType Leaf) { [IO.File]::Delete($taskTemporaryPath) }
        throw
    }
}

function Initialize-TaskDesktopCredentialApi {
    if ('AGLocalDesktopCredentialApi' -as [type]) { return }
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Security;

public static class AGLocalDesktopCredentialApi {
    private const int ErrorCancelled = 1223;
    private const int ErrorInsufficientBuffer = 122;
    private const int ErrorNotFound = 1168;
    private const uint CredUiWinGeneric = 1;
    private const uint CredTypeGeneric = 1;
    private const uint CredPersistLocalMachine = 2;
    private const uint Logon32LogonInteractive = 2;
    private const uint Logon32ProviderDefault = 0;

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct CREDUI_INFO {
        public int cbSize;
        public IntPtr hwndParent;
        [MarshalAs(UnmanagedType.LPWStr)] public string pszMessageText;
        [MarshalAs(UnmanagedType.LPWStr)] public string pszCaptionText;
        public IntPtr hbmBanner;
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct CREDENTIAL {
        public uint Flags;
        public uint Type;
        [MarshalAs(UnmanagedType.LPWStr)] public string TargetName;
        [MarshalAs(UnmanagedType.LPWStr)] public string Comment;
        public long LastWritten;
        public uint CredentialBlobSize;
        public IntPtr CredentialBlob;
        public uint Persist;
        public uint AttributeCount;
        public IntPtr Attributes;
        [MarshalAs(UnmanagedType.LPWStr)] public string TargetAlias;
        [MarshalAs(UnmanagedType.LPWStr)] public string UserName;
    }

    public sealed class CredentialResult {
        public string UserName { get; private set; }
        public string Domain { get; private set; }
        public SecureString Password { get; private set; }
        public bool WasReadFromCredentialManager { get; private set; }

        internal CredentialResult(string userName, string domain, SecureString password, bool wasReadFromCredentialManager) {
            UserName = userName;
            Domain = domain;
            Password = password;
            WasReadFromCredentialManager = wasReadFromCredentialManager;
        }
    }

    public sealed class PackUnpackValidationResult {
        public string UserName { get; internal set; }
        public string Domain { get; internal set; }
        public bool PasswordMatches { get; internal set; }
    }

    [DllImport("credui.dll", CharSet = CharSet.Unicode, EntryPoint = "CredUIPromptForWindowsCredentialsW", SetLastError = false)]
    private static extern int CredUIPromptForWindowsCredentialsW(
        ref CREDUI_INFO pUiInfo, uint dwAuthError, ref uint pulAuthPackage,
        IntPtr pvInAuthBuffer, uint ulInAuthBufferSize,
        out IntPtr ppvOutAuthBuffer, out uint pulOutAuthBufferSize,
        [MarshalAs(UnmanagedType.Bool)] ref bool pfSave, uint dwFlags);

    [DllImport("credui.dll", CharSet = CharSet.Unicode, EntryPoint = "CredPackAuthenticationBufferW", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CredPackAuthenticationBufferW(
        uint dwFlags, string pszUserName, string pszPassword,
        IntPtr pPackedCredentials, ref uint pcbPackedCredentials);

    [DllImport("credui.dll", CharSet = CharSet.Unicode, EntryPoint = "CredUnPackAuthenticationBufferW", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CredUnPackAuthenticationBufferW(
        uint dwFlags, IntPtr pAuthBuffer, uint cbAuthBuffer,
        IntPtr pszUserName, ref uint pcchMaxUserName,
        IntPtr pszDomainName, ref uint pcchMaxDomainName,
        IntPtr pszPassword, ref uint pcchMaxPassword);

    [DllImport("ole32.dll", EntryPoint = "CoTaskMemFree", SetLastError = false)]
    private static extern void CoTaskMemFree(IntPtr pv);

    [DllImport("user32.dll", EntryPoint = "IsWindow", SetLastError = false)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool IsWindow(IntPtr windowHandle);

    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, EntryPoint = "CredReadW", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CredReadW(string targetName, uint type, uint flags, out IntPtr credential);

    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, EntryPoint = "CredWriteW", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CredWriteW(ref CREDENTIAL credential, uint flags);

    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, EntryPoint = "CredDeleteW", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CredDeleteW(string targetName, uint type, uint flags);

    [DllImport("advapi32.dll", EntryPoint = "CredFree", SetLastError = false)]
    private static extern void CredFree(IntPtr buffer);

    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, EntryPoint = "LogonUserW", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool LogonUserW(
        string userName, string domainName, IntPtr password,
        uint logonType, uint logonProvider, out IntPtr token);

    [DllImport("kernel32.dll", EntryPoint = "CloseHandle", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CloseHandle(IntPtr handle);

    private static void ZeroBuffer(IntPtr buffer, uint byteCount) {
        if (buffer == IntPtr.Zero || byteCount == 0) return;
        int length = checked((int)byteCount);
        byte[] zeroBytes = new byte[length];
        Marshal.Copy(zeroBytes, 0, buffer, length);
    }

    private static void ClearAndFreeHGlobal(ref IntPtr buffer, uint byteCount) {
        if (buffer == IntPtr.Zero) return;
        ZeroBuffer(buffer, byteCount);
        Marshal.FreeHGlobal(buffer);
        buffer = IntPtr.Zero;
    }

    private static string ReadText(IntPtr buffer, uint capacity) {
        if (buffer == IntPtr.Zero || capacity == 0) return String.Empty;
        int maximum = checked((int)capacity);
        int length = 0;
        while (length < maximum && Marshal.ReadInt16(buffer, checked(length * 2)) != 0) length++;
        return Marshal.PtrToStringUni(buffer, length);
    }

    private static SecureString ReadSecureText(IntPtr buffer, uint capacity) {
        SecureString result = new SecureString();
        try {
            int maximum = checked((int)capacity);
            for (int index = 0; index < maximum; index++) {
                char value = (char)Marshal.ReadInt16(buffer, checked(index * 2));
                if (value == '\0') break;
                result.AppendChar(value);
                value = '\0';
            }
            result.MakeReadOnly();
            return result;
        } catch {
            result.Dispose();
            throw;
        }
    }

    private static string GetStoredTargetName() {
        return "MasurcaRegulus/LocalClient/v1/" + Environment.MachineName + "/AGLocalLab";
    }

    private static string GetStoredUserName() {
        return Environment.MachineName + "\\AGLocalLab";
    }

    private static bool IsStoredCredentialShapeValid(
        uint type, string targetName, string userName, uint persist,
        uint flags, uint attributeCount, IntPtr attributes,
        string targetAlias, uint blobSize, IntPtr blob) {
        return type == CredTypeGeneric &&
            String.Equals(targetName, GetStoredTargetName(), StringComparison.Ordinal) &&
            String.Equals(userName, GetStoredUserName(), StringComparison.Ordinal) &&
            persist == CredPersistLocalMachine && flags == 0 &&
            attributeCount == 0 && attributes == IntPtr.Zero &&
            String.IsNullOrEmpty(targetAlias) &&
            blob != IntPtr.Zero && blobSize > 0 && blobSize <= 2560 && (blobSize & 1) == 0;
    }

    private static bool HasEmbeddedNull(IntPtr buffer, int characterCount) {
        if (buffer == IntPtr.Zero || characterCount < 0) return true;
        for (int index = 0; index < characterCount; index++) {
            if (Marshal.ReadInt16(buffer, checked(index * 2)) == 0) return true;
        }
        return false;
    }

    public static CredentialResult ReadStored() {
        IntPtr credentialBuffer = IntPtr.Zero;
        CREDENTIAL credential = new CREDENTIAL();
        bool credentialRead = false;
        try {
            if (!CredReadW(GetStoredTargetName(), CredTypeGeneric, 0, out credentialBuffer)) {
                int error = Marshal.GetLastWin32Error();
                if (error == ErrorNotFound) return null;
                throw new InvalidOperationException("Windows Credential Manager read failed.");
            }
            if (credentialBuffer == IntPtr.Zero)
                throw new InvalidOperationException("Windows Credential Manager returned an invalid record.");
            credential = (CREDENTIAL)Marshal.PtrToStructure(credentialBuffer, typeof(CREDENTIAL));
            credentialRead = true;
            if (!IsStoredCredentialShapeValid(
                credential.Type, credential.TargetName, credential.UserName, credential.Persist,
                credential.Flags, credential.AttributeCount, credential.Attributes,
                credential.TargetAlias, credential.CredentialBlobSize, credential.CredentialBlob) ||
                HasEmbeddedNull(credential.CredentialBlob, checked((int)(credential.CredentialBlobSize / 2)))) {
                throw new InvalidOperationException("Windows Credential Manager record failed validation.");
            }
            SecureString password = ReadSecureText(credential.CredentialBlob, credential.CredentialBlobSize / 2);
            try {
                return new CredentialResult("AGLocalLab", Environment.MachineName, password, true);
            } catch {
                password.Dispose();
                throw;
            }
        } finally {
            if (credentialBuffer != IntPtr.Zero) {
                if (credentialRead && credential.CredentialBlob != IntPtr.Zero && credential.CredentialBlobSize > 0) {
                    uint clearLength = Math.Min(credential.CredentialBlobSize, 2560u);
                    ZeroBuffer(credential.CredentialBlob, clearLength);
                }
                CredFree(credentialBuffer);
                credentialBuffer = IntPtr.Zero;
            }
        }
    }

    public static void ValidateAndStore(CredentialResult credential) {
        if (credential == null || credential.Password == null ||
            !String.Equals(credential.UserName, "AGLocalLab", StringComparison.Ordinal) ||
            !String.Equals(credential.Domain, Environment.MachineName, StringComparison.OrdinalIgnoreCase) ||
            credential.Password.Length < 1 || credential.Password.Length > 1280) {
            throw new UnauthorizedAccessException("Only complete local AGLocalLab credentials can be stored.");
        }

        IntPtr passwordBuffer = IntPtr.Zero;
        IntPtr token = IntPtr.Zero;
        bool tokenOpened = false;
        try {
            passwordBuffer = Marshal.SecureStringToGlobalAllocUnicode(credential.Password);
            if (HasEmbeddedNull(passwordBuffer, credential.Password.Length))
                throw new UnauthorizedAccessException("Local AGLocalLab credentials failed validation.");
            if (!LogonUserW("AGLocalLab", Environment.MachineName, passwordBuffer,
                Logon32LogonInteractive, Logon32ProviderDefault, out token)) {
                throw new UnauthorizedAccessException("Local AGLocalLab credentials failed validation.");
            }
            tokenOpened = true;
            if (!CloseHandle(token)) {
                throw new InvalidOperationException("Local AGLocalLab credential validation could not be completed.");
            }
            token = IntPtr.Zero;
            tokenOpened = false;

            CREDENTIAL stored = new CREDENTIAL();
            stored.Flags = 0;
            stored.Type = CredTypeGeneric;
            stored.TargetName = GetStoredTargetName();
            stored.Comment = null;
            stored.LastWritten = 0;
            stored.CredentialBlobSize = checked((uint)credential.Password.Length * 2u);
            stored.CredentialBlob = passwordBuffer;
            stored.Persist = CredPersistLocalMachine;
            stored.AttributeCount = 0;
            stored.Attributes = IntPtr.Zero;
            stored.TargetAlias = null;
            stored.UserName = GetStoredUserName();
            if (stored.CredentialBlobSize == 0 || stored.CredentialBlobSize > 2560 ||
                !CredWriteW(ref stored, 0)) {
                throw new InvalidOperationException("Windows Credential Manager write failed.");
            }
        } finally {
            if (tokenOpened && token != IntPtr.Zero) CloseHandle(token);
            if (passwordBuffer != IntPtr.Zero) {
                Marshal.ZeroFreeGlobalAllocUnicode(passwordBuffer);
                passwordBuffer = IntPtr.Zero;
            }
        }
    }

    public static void DeleteStored() {
        if (!CredDeleteW(GetStoredTargetName(), CredTypeGeneric, 0)) {
            int error = Marshal.GetLastWin32Error();
            if (error != ErrorNotFound)
                throw new InvalidOperationException("Windows Credential Manager delete failed.");
        }
    }

    public static bool TryNormalizeLocalAccount(
        string userName, string domainName,
        out string canonicalUserName, out string canonicalDomainName) {
        canonicalUserName = null;
        canonicalDomainName = null;
        if (userName == null) return false;

        string machineName = Environment.MachineName;
        string suppliedDomain = domainName ?? String.Empty;
        bool localDomain = String.Equals(suppliedDomain, String.Empty, StringComparison.Ordinal) ||
            String.Equals(suppliedDomain, ".", StringComparison.Ordinal) ||
            String.Equals(suppliedDomain, machineName, StringComparison.OrdinalIgnoreCase);
        if (String.Equals(userName, "AGLocalLab", StringComparison.OrdinalIgnoreCase) && localDomain) {
            canonicalUserName = "AGLocalLab";
            canonicalDomainName = machineName;
            return true;
        }

        string localQualifiedName = machineName + "\\AGLocalLab";
        bool emptyOrDotDomain = String.Equals(suppliedDomain, String.Empty, StringComparison.Ordinal) ||
            String.Equals(suppliedDomain, ".", StringComparison.Ordinal);
        if (String.Equals(userName, localQualifiedName, StringComparison.OrdinalIgnoreCase) && emptyOrDotDomain) {
            canonicalUserName = "AGLocalLab";
            canonicalDomainName = machineName;
            return true;
        }
        return false;
    }

    private static bool PasswordMatchesBuffer(IntPtr passwordBuffer, uint passwordCapacity, string expectedPassword) {
        if (passwordBuffer == IntPtr.Zero || expectedPassword == null) return false;
        int maximum = checked((int)passwordCapacity);
        int length = 0;
        while (length < maximum && Marshal.ReadInt16(passwordBuffer, checked(length * 2)) != 0) length++;
        if (length != expectedPassword.Length) return false;
        for (int index = 0; index < length; index++) {
            if ((char)Marshal.ReadInt16(passwordBuffer, checked(index * 2)) != expectedPassword[index]) return false;
        }
        return true;
    }

    public static PackUnpackValidationResult ValidateGenericPackUnpack(string userName, string password) {
        if (userName == null || password == null) throw new ArgumentNullException();
        IntPtr packedBuffer = IntPtr.Zero;
        uint packedSize = 0;
        IntPtr userBuffer = IntPtr.Zero;
        uint userAllocatedBytes = 0;
        IntPtr domainBuffer = IntPtr.Zero;
        uint domainAllocatedBytes = 0;
        IntPtr passwordBuffer = IntPtr.Zero;
        uint passwordAllocatedBytes = 0;
        try {
            bool packed = CredPackAuthenticationBufferW(0, userName, password, IntPtr.Zero, ref packedSize);
            int packError = Marshal.GetLastWin32Error();
            if (packed || packError != ErrorInsufficientBuffer || packedSize == 0 || packedSize > 1048576)
                throw new InvalidOperationException("Credential pack roundtrip setup failed.");
            packedBuffer = Marshal.AllocHGlobal(checked((int)packedSize));
            uint packedCapacity = packedSize;
            if (!CredPackAuthenticationBufferW(0, userName, password, packedBuffer, ref packedCapacity) ||
                packedCapacity == 0 || packedCapacity > packedSize)
                throw new InvalidOperationException("Credential pack roundtrip setup failed.");
            packedSize = packedCapacity;

            uint userChars = 0;
            uint domainChars = 0;
            uint passwordChars = 0;
            bool unpacked = CredUnPackAuthenticationBufferW(
                0, packedBuffer, packedSize, IntPtr.Zero, ref userChars,
                IntPtr.Zero, ref domainChars, IntPtr.Zero, ref passwordChars);
            int unpackError = Marshal.GetLastWin32Error();
            if (unpacked || unpackError != ErrorInsufficientBuffer || userChars == 0 || passwordChars == 0 ||
                userChars > 32768 || domainChars > 32768 || passwordChars > 32768)
                throw new InvalidOperationException("Credential unpack roundtrip sizing failed.");

            uint userCapacity = userChars;
            uint domainCapacity = Math.Max(domainChars, 1u);
            uint passwordCapacity = passwordChars;
            userBuffer = Marshal.AllocHGlobal(checked((int)userCapacity * 2));
            userAllocatedBytes = checked(userCapacity * 2);
            domainBuffer = Marshal.AllocHGlobal(checked((int)domainCapacity * 2));
            domainAllocatedBytes = checked(domainCapacity * 2);
            passwordBuffer = Marshal.AllocHGlobal(checked((int)passwordCapacity * 2));
            passwordAllocatedBytes = checked(passwordCapacity * 2);
            ZeroBuffer(userBuffer, userAllocatedBytes);
            ZeroBuffer(domainBuffer, domainAllocatedBytes);
            ZeroBuffer(passwordBuffer, passwordAllocatedBytes);
            if (!CredUnPackAuthenticationBufferW(
                0, packedBuffer, packedSize, userBuffer, ref userCapacity,
                domainBuffer, ref domainCapacity, passwordBuffer, ref passwordCapacity))
                throw new InvalidOperationException("Credential unpack roundtrip failed.");

            return new PackUnpackValidationResult {
                UserName = ReadText(userBuffer, userCapacity),
                Domain = ReadText(domainBuffer, domainCapacity),
                PasswordMatches = PasswordMatchesBuffer(passwordBuffer, passwordCapacity, password)
            };
        } finally {
            ClearAndFreeHGlobal(ref userBuffer, userAllocatedBytes);
            ClearAndFreeHGlobal(ref domainBuffer, domainAllocatedBytes);
            ClearAndFreeHGlobal(ref passwordBuffer, passwordAllocatedBytes);
            ClearAndFreeHGlobal(ref packedBuffer, packedSize);
        }
    }

    public static CredentialResult Prompt(IntPtr ownerWindowHandle) {
        if (ownerWindowHandle == IntPtr.Zero || !IsWindow(ownerWindowHandle))
            throw new ArgumentException("A live owner window is required.", "ownerWindowHandle");
        string target = Environment.MachineName + "\\AGLocalLab";
        IntPtr inputBuffer = IntPtr.Zero;
        uint inputSize = 0;
        IntPtr outputBuffer = IntPtr.Zero;
        uint outputSize = 0;
        IntPtr userBuffer = IntPtr.Zero;
        uint userSize = 0;
        uint userAllocatedSize = 0;
        IntPtr domainBuffer = IntPtr.Zero;
        uint domainSize = 0;
        uint domainAllocatedSize = 0;
        IntPtr passwordBuffer = IntPtr.Zero;
        uint passwordSize = 0;
        uint passwordAllocatedSize = 0;

        try {
            uint requestedInputSize = 0;
            bool packed = CredPackAuthenticationBufferW(0, target, String.Empty, IntPtr.Zero, ref requestedInputSize);
            int packError = Marshal.GetLastWin32Error();
            if (!packed && packError == ErrorInsufficientBuffer && requestedInputSize > 0 && requestedInputSize <= 65536) {
                inputBuffer = Marshal.AllocHGlobal(checked((int)requestedInputSize));
                inputSize = requestedInputSize;
                uint actualInputSize = requestedInputSize;
                if (CredPackAuthenticationBufferW(0, target, String.Empty, inputBuffer, ref actualInputSize)) {
                    inputSize = actualInputSize;
                } else {
                    ClearAndFreeHGlobal(ref inputBuffer, inputSize);
                    inputSize = 0;
                }
            }

            CREDUI_INFO info = new CREDUI_INFO();
            info.cbSize = Marshal.SizeOf(typeof(CREDUI_INFO));
            info.hwndParent = ownerWindowHandle;
            info.pszMessageText = "Enter the isolated AGLocalLab Windows password. It will be saved in Windows Credential Manager after verification.";
            info.pszCaptionText = "Masurca Regulus";
            uint authPackage = 0;
            bool save = false;
            int result = CredUIPromptForWindowsCredentialsW(
                ref info, 0, ref authPackage, inputBuffer, inputSize,
                out outputBuffer, out outputSize, ref save, CredUiWinGeneric);
            if (result == ErrorCancelled) return null;
            if (result != 0 || outputBuffer == IntPtr.Zero || outputSize == 0 || outputSize > 1048576 || save)
                throw new InvalidOperationException("Native credentials dialog did not return an accepted response.");

            bool unpacked = CredUnPackAuthenticationBufferW(
                0, outputBuffer, outputSize, IntPtr.Zero, ref userSize,
                IntPtr.Zero, ref domainSize, IntPtr.Zero, ref passwordSize);
            int unpackError = Marshal.GetLastWin32Error();
            if (unpacked || unpackError != ErrorInsufficientBuffer || userSize == 0 || passwordSize == 0 ||
                userSize > 32768 || domainSize > 32768 || passwordSize > 32768)
                throw new InvalidOperationException("Native credentials response could not be unpacked.");

            uint userCapacity = userSize;
            uint domainCapacity = Math.Max(domainSize, 1u);
            uint passwordCapacity = passwordSize;
            userBuffer = Marshal.AllocHGlobal(checked((int)userCapacity * 2));
            userAllocatedSize = checked(userCapacity * 2);
            domainBuffer = Marshal.AllocHGlobal(checked((int)domainCapacity * 2));
            domainAllocatedSize = checked(domainCapacity * 2);
            passwordBuffer = Marshal.AllocHGlobal(checked((int)passwordCapacity * 2));
            passwordAllocatedSize = checked(passwordCapacity * 2);
            ZeroBuffer(userBuffer, userAllocatedSize);
            ZeroBuffer(domainBuffer, domainAllocatedSize);
            ZeroBuffer(passwordBuffer, passwordAllocatedSize);
            if (!CredUnPackAuthenticationBufferW(
                0, outputBuffer, outputSize, userBuffer, ref userCapacity,
                domainBuffer, ref domainCapacity, passwordBuffer, ref passwordCapacity))
                throw new InvalidOperationException("Native credentials response could not be unpacked.");

            string userName;
            string domain;
            if (!TryNormalizeLocalAccount(
                ReadText(userBuffer, userCapacity), ReadText(domainBuffer, domainCapacity),
                out userName, out domain))
                throw new UnauthorizedAccessException("Only the local AGLocalLab account is accepted.");

            SecureString password = ReadSecureText(passwordBuffer, passwordCapacity);
            try {
                return new CredentialResult(userName, domain, password, false);
            } catch {
                password.Dispose();
                throw;
            }
        } finally {
            ClearAndFreeHGlobal(ref userBuffer, userAllocatedSize);
            ClearAndFreeHGlobal(ref domainBuffer, domainAllocatedSize);
            ClearAndFreeHGlobal(ref passwordBuffer, passwordAllocatedSize);
            ClearAndFreeHGlobal(ref inputBuffer, inputSize);
            if (outputBuffer != IntPtr.Zero) {
                ZeroBuffer(outputBuffer, outputSize);
                CoTaskMemFree(outputBuffer);
                outputBuffer = IntPtr.Zero;
            }
        }
    }
}
'@ -ErrorAction Stop | Out-Null
}

function Assert-TaskDesktopCredentialIdentity {
    param([object]$Credential)
    if ($null -eq $Credential -or $Credential.UserName -isnot [string] -or $Credential.UserName -cne 'AGLocalLab' -or
        $Credential.Domain -isnot [string] -or $Credential.Domain -ine [Environment]::MachineName -or
        $null -eq $Credential.Password -or $Credential.Password -isnot [Security.SecureString] -or
        $Credential.Password.Length -lt 1 -or $Credential.Password.Length -gt 1280) {
        throw 'Rejected native client credentials.'
    }
}

function Resolve-TaskDesktopCredential {
    param([scriptblock]$ReadStored, [scriptblock]$PromptCredential, [scriptblock]$ValidateAndStore)
    $taskCredential = $null
    $taskCredentialHandedOff = $false
    try {
        $taskCredential = & $ReadStored
        if ($null -eq $taskCredential) {
            $taskCredential = & $PromptCredential
            if ($null -eq $taskCredential) { return $null }
            Assert-TaskDesktopCredentialIdentity $taskCredential
            $null = & $ValidateAndStore $taskCredential
        } else {
            Assert-TaskDesktopCredentialIdentity $taskCredential
        }
        $taskCredentialHandedOff = $true
        return $taskCredential
    } finally {
        if (-not $taskCredentialHandedOff -and $null -ne $taskCredential -and
            $taskCredential.Password -is [Security.SecureString]) {
            $taskCredential.Password.Dispose()
        }
    }
}

function Get-TaskDesktopCredential {
    param([long]$OwnerWindowHandle)
    Initialize-TaskDesktopCredentialApi
    return Resolve-TaskDesktopCredential -ReadStored { [AGLocalDesktopCredentialApi]::ReadStored() } `
        -PromptCredential { [AGLocalDesktopCredentialApi]::Prompt([IntPtr]$OwnerWindowHandle) } `
        -ValidateAndStore { param($TaskCredential) [AGLocalDesktopCredentialApi]::ValidateAndStore($TaskCredential) }
}

function Write-TaskDesktopProtocol {
    param(
        [string]$Kind,
        [string]$OperationId,
        [string]$InstanceId,
        [string]$ManifestSha256,
        [string]$Stage,
        [string]$RunId,
        [string]$StartedAt,
        [string]$ExitedAt,
        [int]$ExitCode,
        [string]$FailureCode,
        [bool]$MayHaveStarted
    )
    $taskEvent = [ordered]@{
        kind = $Kind
        version = 1
        operationId = $OperationId
        instanceId = $InstanceId
        manifestSha256 = $ManifestSha256
    }
    switch ($Kind) {
        'progress' { $taskEvent.stage = $Stage }
        'started' { $taskEvent.runId = $RunId; $taskEvent.startedAt = $StartedAt }
        'closed' { $taskEvent.runId = $RunId; $taskEvent.startedAt = $StartedAt; $taskEvent.exitedAt = $ExitedAt; $taskEvent.exitCode = $ExitCode }
        'failure' { $taskEvent.code = $FailureCode; $taskEvent.mayHaveStarted = $MayHaveStarted }
        'cancelled' { }
        default { throw 'Unsupported desktop protocol event.' }
    }
    Write-Output (ConvertTo-Json -InputObject $taskEvent -Compress -Depth 5)
}

function Test-TaskIsoUtc {
    param([object]$Value)
    if ($Value -isnot [string] -or $Value -cnotmatch '\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{7}Z\z') { return $false }
    $taskParsed = [DateTime]::MinValue
    return [DateTime]::TryParseExact($Value, 'o', [Globalization.CultureInfo]::InvariantCulture,
        [Globalization.DateTimeStyles]::RoundtripKind, [ref]$taskParsed) -and $taskParsed.Kind -eq [DateTimeKind]::Utc
}

function ConvertTo-TaskDesktopReceiptDateStrings {
    param([object]$Record)
    if ($null -eq $Record -or $Record -isnot [Management.Automation.PSCustomObject]) { return $Record }
    foreach ($taskProperty in $Record.PSObject.Properties) {
        if ($taskProperty.Value -is [DateTime]) {
            $taskProperty.Value = $taskProperty.Value.ToString('o', [Globalization.CultureInfo]::InvariantCulture)
        }
    }
    return $Record
}

function Write-TaskDesktopChildReceipt {
    param([string]$Path, [string]$OperationId, [string]$RunId, [string]$InstanceId, [string]$ManifestSha256, [string]$StartedAt, [string]$ExitedAt, [Nullable[int]]$ExitCode, [Nullable[bool]]$MayHaveStarted, [string]$FailureCode)
    if ($Path.EndsWith('desktop-client-started.json', [StringComparison]::Ordinal)) {
        Write-TaskAtomicJsonCreateNew $Path ([ordered]@{ operationId=$OperationId; runId=$RunId; instanceId=$InstanceId; manifestSha256=$ManifestSha256; startedAt=$StartedAt })
        return
    }
    if ($Path.EndsWith('desktop-client-exited.json', [StringComparison]::Ordinal)) {
        Write-TaskAtomicJsonCreateNew $Path ([ordered]@{ operationId=$OperationId; runId=$RunId; instanceId=$InstanceId; manifestSha256=$ManifestSha256; startedAt=$StartedAt; exitedAt=$ExitedAt; exitCode=[int]$ExitCode })
        return
    }
    Write-TaskAtomicJsonCreateNew $Path ([ordered]@{ operationId=$OperationId; runId=$RunId; instanceId=$InstanceId; manifestSha256=$ManifestSha256; code=$FailureCode; mayHaveStarted=[bool]$MayHaveStarted })
}

function Assert-TaskDesktopBinding {
    param([object]$Plan, [string]$ExpectedInstanceId, [string]$ExpectedManifestSha256)
    Assert-TaskRoutePlan $Plan
    if ($Plan.instance_id -cne $ExpectedInstanceId -or $Plan.manifest_sha256 -cne $ExpectedManifestSha256) {
        throw 'Desktop client launch binding changed.'
    }
    $taskHealth = Get-TaskRouteHealth $Plan
    if ($taskHealth.instance -cne $ExpectedInstanceId -or $taskHealth.manifest_sha256 -cne $ExpectedManifestSha256) {
        throw 'Desktop client launch health binding changed.'
    }
    return $taskHealth
}

function Assert-TaskDesktopStartedReceipt {
    param([object]$Record, [string]$OperationId, [string]$RunId, [string]$InstanceId, [string]$ManifestSha256)
    if (-not (Test-TaskExactFields $Record @('operationId','runId','instanceId','manifestSha256','startedAt')) -or
        $Record.operationId -cne $OperationId -or $Record.runId -cne $RunId -or
        $Record.instanceId -cne $InstanceId -or $Record.manifestSha256 -cne $ManifestSha256 -or
        -not (Test-TaskIsoUtc $Record.startedAt)) {
        throw 'Desktop client start receipt is invalid.'
    }
}

function Assert-TaskDesktopExitedReceipt {
    param([object]$Record, [string]$OperationId, [string]$RunId, [string]$InstanceId, [string]$ManifestSha256, [string]$StartedAt)
    $taskExitCodeValid = Test-TaskIntegerValue $Record.exitCode
    if (-not (Test-TaskExactFields $Record @('operationId','runId','instanceId','manifestSha256','startedAt','exitedAt','exitCode')) -or
        $Record.operationId -cne $OperationId -or $Record.runId -cne $RunId -or
        $Record.instanceId -cne $InstanceId -or $Record.manifestSha256 -cne $ManifestSha256 -or
        $Record.startedAt -cne $StartedAt -or -not (Test-TaskIsoUtc $Record.startedAt) -or
        -not (Test-TaskIsoUtc $Record.exitedAt) -or -not $taskExitCodeValid -or $Record.exitCode -lt [int]::MinValue -or $Record.exitCode -gt [int]::MaxValue) {
        throw 'Desktop client exit receipt is invalid.'
    }
    $taskStarted = [DateTime]::ParseExact($Record.startedAt, 'o', [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::RoundtripKind)
    $taskExited = [DateTime]::ParseExact($Record.exitedAt, 'o', [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::RoundtripKind)
    if ($taskExited -lt $taskStarted) { throw 'Desktop client exit receipt has an invalid time order.' }
}

function Assert-TaskDesktopFailureReceipt {
    param([object]$Record, [string]$OperationId, [string]$RunId, [string]$InstanceId, [string]$ManifestSha256)
    if (-not (Test-TaskExactFields $Record @('operationId','runId','instanceId','manifestSha256','code','mayHaveStarted')) -or
        $Record.operationId -cne $OperationId -or $Record.runId -cne $RunId -or
        $Record.instanceId -cne $InstanceId -or $Record.manifestSha256 -cne $ManifestSha256 -or
        $Record.code -cnotin @('CLIENT_LAUNCH_FAILED','CLIENT_MONITOR_FAILED') -or
        $Record.mayHaveStarted -isnot [bool]) {
        throw 'Desktop client failure receipt is invalid.'
    }
}

function Assert-TaskProfileProbeReceipt {
    param([object]$Record, [string]$RunId, [object]$Owner)
    if (-not (Test-TaskExactFields $Record @('format_version','run_id','sid','profile','local','local_low','user_hive_loaded','game_hkcu_exists','game_profile_exists','prior_profile_matched','created_utc')) -or
        -not (Test-TaskIntegerValue $Record.format_version) -or $Record.format_version -ne 1 -or
        $Record.run_id -cne $RunId -or $Record.sid -cne $Owner.sid -or
        $Record.profile -cne $taskExpectedProfile -or $Record.local -cne $taskExpectedLocal -or
        $Record.local_low -cne $taskExpectedLocalLow -or
        $Record.user_hive_loaded -isnot [bool] -or -not $Record.user_hive_loaded -or
        $Record.game_hkcu_exists -isnot [bool] -or $Record.game_profile_exists -isnot [bool] -or
        $Record.prior_profile_matched -isnot [bool] -or -not $Record.prior_profile_matched -or
        -not (Test-TaskIsoUtc $Record.created_utc)) {
        throw 'Desktop profile receipt is invalid.'
    }
}

function Wait-TaskDesktopReceipt {
    param([string]$Path, [int]$TimeoutMilliseconds = 60000)
    $taskTimer = [Diagnostics.Stopwatch]::StartNew()
    do {
        if (Test-Path -LiteralPath $Path -PathType Leaf) {
            try { return ConvertTo-TaskDesktopReceiptDateStrings (Get-TaskJsonFile $Path 32768) }
            catch {
                if ($taskTimer.ElapsedMilliseconds -ge $TimeoutMilliseconds) { throw 'Desktop receipt could not be read safely.' }
            }
        }
        if ($taskTimer.ElapsedMilliseconds -ge $TimeoutMilliseconds) { break }
        Start-Sleep -Milliseconds 100
    } while ($taskTimer.ElapsedMilliseconds -lt $TimeoutMilliseconds)
    throw 'Desktop receipt did not arrive before the startup deadline.'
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
        $taskHealth = ConvertFrom-TaskJsonBytesStrict $taskBytes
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
    $taskPriorRun = if ($taskDeployment) { $taskDeployment.prior_run_directory } else { Join-Path $taskOutputParent $Plan.prior_run_id }
    $taskPriorPath = Join-Path $taskPriorRun 'profile-probe.json'
    $taskPrior = Get-TaskJsonFile $taskPriorPath 16384 -AllowBom
    if ($taskPrior.sid -cne $Profile.sid -or $taskPrior.profile -cne $Profile.profile -or
        $taskPrior.local_low -cne $Profile.local_low) {
        throw 'Actual lab profile differs from the prior observation record.'
    }
}

function Assert-TaskMixStaticBindings {
    param([object]$Plan, [switch]$InspectStoreDirectory, [bool]$VerifyClientFiles = $true)
    Assert-TaskRoutePlan $Plan
    if ((Get-TaskBoundFileHash $taskManifestPath $taskMaximumManifestBytes) -cne $Plan.manifest_sha256) {
        throw 'SDK authentication-login manifest copy changed.'
    }
    $taskManifest = Get-TaskJsonFile $taskManifestPath $taskMaximumManifestBytes
    Assert-TaskMixManifest $Plan $taskManifest
    $null = Assert-TaskInitializationJsonCopies $Plan
    $null = Assert-TaskNavigationCatalogCopy $Plan
    $null = Assert-TaskProgressionCatalogCopy $Plan
    $null = Assert-TaskSettingsStoreConfig $Plan -InspectStoreDirectory:$InspectStoreDirectory
    $null = Assert-TaskVoiceResourceCopies $Plan

    $taskConfigBytes = Read-TaskBoundedBytes $taskConfigPath $taskMaximumConfigBytes
    $taskConfigHash = Get-TaskBytesSha256 $taskConfigBytes
    if ($taskConfigHash -cne $taskManifest.artifacts.sdk_probe_config.sha256) { throw 'SDK authentication-login config copy changed.' }
    $taskConfig = ConvertFrom-TaskJsonBytesStrict $taskConfigBytes
    Assert-TaskAuthenticationLoginConfig $Plan $taskManifest $taskConfig

    $taskSeedBytes = Read-TaskBoundedBytes $taskSeedPath $taskMaximumSeedBytes
    if ((Get-TaskBytesSha256 $taskSeedBytes) -cne $Plan.local_sdk_cache_seed_sha256) { throw 'Local SDK seed changed.' }
    $taskSeed = Assert-TaskSeedObject (ConvertFrom-TaskJsonBytesStrict $taskSeedBytes)
    if ($taskSeed.seed_id -cne $Plan.local_seed_id) { throw 'Local SDK seed identifier changed.' }

    $taskMixIdentityBytes = Read-TaskBoundedBytes $taskMixIdentityPath $taskMaximumMixIdentityBytes
    $taskMixIdentityCopyHash = Get-TaskBytesSha256 $taskMixIdentityBytes
    try {
        $taskMixIdentity = ConvertFrom-TaskJsonBytesStrict $taskMixIdentityBytes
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
        $taskSessionConfig = ConvertFrom-TaskJsonBytesStrict $taskSessionBytes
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

    $taskSummaryPath = $taskPriorSummaryPath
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
    $taskPriorRun = if ($taskDeployment) { $taskDeployment.prior_run_directory } else { Join-Path $taskOutputParent $Plan.prior_run_id }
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
        @{Path=(Join-Path $taskBaseCertificateDirectory 'server-cert.cer');Hash=$Plan.certificate_der_sha256},
        @{Path=(Join-Path $taskBaseCertificateDirectory 'trust-ownership.json');Hash=$Plan.trust_ownership_sha256},
        @{Path=$taskBaseTrustTool;Hash=$Plan.trust_tool_sha256},
        @{Path=(Join-Path $taskOpenCertificateDirectory 'server-cert.cer');Hash=$Plan.open_certificate_der_sha256},
        @{Path=(Join-Path $taskOpenCertificateDirectory 'trust-ownership.json');Hash=$Plan.open_trust_ownership_sha256},
        @{Path=$taskOpenTrustTool;Hash=$Plan.open_trust_tool_sha256}
    )
    foreach ($taskBinding in $taskBindings) {
        if ((Get-TaskBoundFileHash $taskBinding.Path 1048576) -cne $taskBinding.Hash) { throw 'TLS trust or certificate binding changed.' }
    }
    if ($VerifyClientFiles) {
        $taskCloneInputRoot = $taskClientRoot
        foreach ($taskProtectedInput in (Get-TaskProtectedInputs)) {
            $taskInputPath = Join-Path $taskCloneInputRoot $taskProtectedInput.Path
            if ((Get-TaskBoundFileHash $taskInputPath 2147483648) -cne $taskProtectedInput.SHA) {
                throw 'Protected isolated clone game input changed.'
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
    if ($taskProfile -cne $taskExpectedProfile) { throw 'Unexpected isolated profile mapping.' }
    if (-not ('AGLocalInitializationLoginKnownFolder' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class AGLocalInitializationLoginKnownFolder {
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
        if ([AGLocalInitializationLoginKnownFolder]::SHGetKnownFolderPath([ref]$taskLocalId, 0, [IntPtr]::Zero, [ref]$taskLocalPointer) -ne 0 -or
            [AGLocalInitializationLoginKnownFolder]::SHGetKnownFolderPath([ref]$taskLowId, 0, [IntPtr]::Zero, [ref]$taskLowPointer) -ne 0) {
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
        $env:HOMEDRIVE -cne $taskExpectedHomeDrive -or $env:HOMEPATH -cne $taskExpectedHomePath -or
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
    $taskNetworkArguments = @('-NoProfile','-NonInteractive','-EP','Bypass','-File',$taskNetworkTool,'-Mode','Verify')
    if ($taskDeployment) { $taskNetworkArguments += @('-DeploymentPath',$DeploymentPath,'-DeploymentSha256',$DeploymentSha256) }
    & $taskShell @taskNetworkArguments 2>&1 | Out-Null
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

function Wait-TaskDesktopHelperHandle {
    param([object]$Process)
    if ($null -eq $Process) { return }
    while ($true) {
        try {
            # The parameterless overload also waits for redirected async streams.
            # A descendant may retain those handles after this helper has exited.
            # Only the owned process handle is the lifecycle signal here; child
            # receipts, rather than stdout content, carry the validated result.
            if ($Process.WaitForExit(250)) { return }
        } catch {
            try {
                if ($Process.HasExited) { return }
            } catch { }
            Start-Sleep -Milliseconds 100
        }
    }
}

function Complete-TaskDesktopHelperLifecycle {
    param([object]$Process)
    if ($null -eq $Process) { return }
    Wait-TaskDesktopHelperHandle -Process $Process
    try { $Process.CancelOutputRead() } catch { }
    try { $Process.CancelErrorRead() } catch { }
    $Process.Dispose()
}

function Get-TaskDesktopProcessStartFailureCode {
    param([object]$Exception)
    if ($Exception -is [Exception]) {
        $taskBaseException = $Exception.GetBaseException()
        if ($taskBaseException -is [ComponentModel.Win32Exception] -and $taskBaseException.NativeErrorCode -eq 1326) {
            return 'CLIENT_CREDENTIALS_INVALID'
        }
    }
    return 'CLIENT_LAUNCH_FAILED'
}

function Get-TaskDesktopCredentialStartFailureCode {
    param([object]$Exception, [object]$Credential, [scriptblock]$DeleteStored)
    $taskFailureCode = Get-TaskDesktopProcessStartFailureCode -Exception $Exception
    if ($taskFailureCode -ceq 'CLIENT_CREDENTIALS_INVALID' -and $null -ne $Credential -and
        $Credential.WasReadFromCredentialManager -eq $true -and $null -ne $DeleteStored) {
        try { $null = & $DeleteStored } catch { }
    }
    return $taskFailureCode
}

function Invoke-TaskDesktopParent {
    param(
        [string]$OperationId,
        [string]$ExpectedInstanceId,
        [string]$ExpectedManifestSha256,
        [long]$OwnerWindowHandle,
        [switch]$CheckingAlreadyReported,
        [ref]$ExitCode
    )
    $taskRun = $null
    $taskRunTemp = $null
    $taskHelper = $null
    $taskCredentialResult = $null
    $taskPlan = $null
    $taskDesktopPhase = 'checking'
    $taskDesktopFailureCode = 'CLIENT_LAUNCH_FAILED'
    $taskDesktopMayHaveStarted = $false
    $taskDesktopStartedAt = $null
    $taskDesktopRunId = $null
    $taskDesktopFailureReceiptPath = $null
    $taskDesktopStageWatch = [Diagnostics.Stopwatch]::StartNew()
    $taskDesktopStartupDurations = [ordered]@{}

    try {
        if (-not $CheckingAlreadyReported) {
            Write-TaskDesktopProtocol -Kind 'progress' -OperationId $OperationId -InstanceId $ExpectedInstanceId -ManifestSha256 $ExpectedManifestSha256 -Stage 'checking'
        }
        Assert-TaskPlainPath $taskRoot
        Assert-TaskPlainPath $taskDataRoot
        Assert-TaskPlainPath $taskOutputParent
        $taskPlan = Get-TaskJsonFile $taskPlanPath $taskMaximumPlanBytes
        Assert-TaskRoutePlan $taskPlan
        Assert-TaskGatewayListeners $taskPlan
        $taskDesktopFailureCode = 'CLIENT_BINDING_CHANGED'
        $null = Assert-TaskDesktopBinding $taskPlan $ExpectedInstanceId $ExpectedManifestSha256

        $taskDesktopPhase = 'credentials'
        $taskDesktopStartupDurations['parent_checking_ms'] = $taskDesktopStageWatch.ElapsedMilliseconds
        $taskDesktopStageWatch.Restart()
        $taskDesktopFailureCode = 'CLIENT_CREDENTIALS_INVALID'
        Write-TaskDesktopProtocol -Kind 'progress' -OperationId $OperationId -InstanceId $ExpectedInstanceId -ManifestSha256 $ExpectedManifestSha256 -Stage 'credentials'
        $taskCredentialResult = Get-TaskDesktopCredential $OwnerWindowHandle
        $taskDesktopStartupDurations['credentials_wait_ms'] = $taskDesktopStageWatch.ElapsedMilliseconds
        if ($null -eq $taskCredentialResult) {
            Write-TaskDesktopProtocol -Kind 'cancelled' -OperationId $OperationId -InstanceId $ExpectedInstanceId -ManifestSha256 $ExpectedManifestSha256
            $ExitCode.Value = 0
            return
        }
        if ($taskCredentialResult.UserName -isnot [string] -or $taskCredentialResult.UserName -cne 'AGLocalLab' -or
            $taskCredentialResult.Domain -isnot [string] -or $taskCredentialResult.Domain -ine [Environment]::MachineName -or
            $null -eq $taskCredentialResult.Password -or $taskCredentialResult.Password.Length -lt 1) {
            $taskDesktopFailureCode = 'CLIENT_CREDENTIALS_INVALID'
            throw 'Rejected native client credentials.'
        }

        $taskDesktopPhase = 'launching'
        $taskDesktopStageWatch.Restart()
        $taskDesktopFailureCode = 'CLIENT_LAUNCH_FAILED'
        Write-TaskDesktopProtocol -Kind 'progress' -OperationId $OperationId -InstanceId $ExpectedInstanceId -ManifestSha256 $ExpectedManifestSha256 -Stage 'launching'
        $taskDesktopRunId = [Guid]::NewGuid().ToString('D').ToLowerInvariant()
        $taskRun = Join-Path $taskOutputParent ('initialization-login-' + $taskDesktopRunId)
        Assert-TaskPlainPath $taskRun -AllowMissingLeaf
        New-Item -Path $taskRun -ItemType Directory | Out-Null
        Assert-TaskPlainPath $taskRun
        $taskRunTemp = Join-Path $taskRun 'temp'
        Assert-TaskPlainPath $taskRunTemp -AllowMissingLeaf
        New-Item -Path $taskRunTemp -ItemType Directory | Out-Null
        Assert-TaskPlainPath $taskRunTemp
        $taskDesktopFailureReceiptPath = Join-Path $taskRun 'desktop-client-failure.json'

        $taskDesktopFailureCode = 'CLIENT_BINDING_CHANGED'
        $taskPlan = Get-TaskJsonFile $taskPlanPath $taskMaximumPlanBytes
        Assert-TaskRoutePlan $taskPlan
        Assert-TaskGatewayListeners $taskPlan
        $null = Assert-TaskDesktopBinding $taskPlan $ExpectedInstanceId $ExpectedManifestSha256

        $taskDesktopFailureCode = 'CLIENT_LAUNCH_FAILED'
        $taskStartInfo = New-Object Diagnostics.ProcessStartInfo
        $taskStartInfo.FileName = $taskShell
        $taskStartInfo.Arguments = '-NoProfile -NonInteractive -EP Bypass -File "' + $taskScript + '" -Mode InitializationLogin -Child -RunId ' + $taskDesktopRunId +
            ' -Desktop -OperationId ' + $OperationId + ' -ExpectedInstanceId ' + $ExpectedInstanceId + ' -ExpectedManifestSha256 ' + $ExpectedManifestSha256
        if ($taskDeployment) { $taskStartInfo.Arguments += Get-AGDeploymentArguments $DeploymentPath $DeploymentSha256 }
        $taskStartInfo.UseShellExecute = $false
        $taskStartInfo.LoadUserProfile = $true
        $taskStartInfo.CreateNoWindow = $true
        $taskStartInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
        $taskStartInfo.WorkingDirectory = $taskRoot
        $taskStartInfo.RedirectStandardOutput = $true
        $taskStartInfo.RedirectStandardError = $true
        Set-TaskHelperEnvironment $taskStartInfo $taskExpectedProfile $taskRunTemp
        $taskStartInfo.Domain = [Environment]::MachineName
        $taskStartInfo.UserName = 'AGLocalLab'
        $taskStartInfo.Password = $taskCredentialResult.Password
        try {
            $taskHelper = Start-TaskOwnedProcess $taskStartInfo
        } catch {
            $taskDesktopFailureCode = Get-TaskDesktopCredentialStartFailureCode -Exception $_.Exception `
                -Credential $taskCredentialResult -DeleteStored { [AGLocalDesktopCredentialApi]::DeleteStored() }
            throw
        }
        $taskDesktopMayHaveStarted = $true
        $taskCredentialResult.Password.Dispose()
        $taskCredentialResult = $null
        $taskHelper.BeginOutputReadLine()
        $taskHelper.BeginErrorReadLine()

        $taskDesktopPhase = 'startup_monitor'
        $taskDesktopFailureCode = 'CLIENT_MONITOR_FAILED'
        $taskStartedPath = Join-Path $taskRun 'desktop-client-started.json'
        $taskDeadline = [Diagnostics.Stopwatch]::StartNew()
        $taskStartedReceipt = $null
        while ($taskDeadline.ElapsedMilliseconds -lt 60000) {
            if (Test-Path -LiteralPath $taskDesktopFailureReceiptPath -PathType Leaf) {
                $taskChildFailure = Wait-TaskDesktopReceipt $taskDesktopFailureReceiptPath 2000
                Assert-TaskDesktopFailureReceipt $taskChildFailure $OperationId $taskDesktopRunId $ExpectedInstanceId $ExpectedManifestSha256
                $taskDesktopFailureCode = [string]$taskChildFailure.code
                $taskDesktopMayHaveStarted = [bool]$taskChildFailure.mayHaveStarted
                throw 'Desktop child reported a safe startup failure.'
            }
            if (Test-Path -LiteralPath $taskStartedPath -PathType Leaf) {
                $taskStartedReceipt = Wait-TaskDesktopReceipt $taskStartedPath 3000
                break
            }
            if ($taskHelper.WaitForExit(100)) { break }
        }
        if ($null -eq $taskStartedReceipt) {
            if (-not $taskHelper.HasExited) {
                $taskDesktopFailureCode = 'CLIENT_MONITOR_FAILED'
                throw 'Desktop client startup receipt timed out while the helper remained active.'
            }
            if (Test-Path -LiteralPath $taskDesktopFailureReceiptPath -PathType Leaf) {
                $taskChildFailure = Wait-TaskDesktopReceipt $taskDesktopFailureReceiptPath 2000
                Assert-TaskDesktopFailureReceipt $taskChildFailure $OperationId $taskDesktopRunId $ExpectedInstanceId $ExpectedManifestSha256
                $taskDesktopFailureCode = [string]$taskChildFailure.code
                $taskDesktopMayHaveStarted = [bool]$taskChildFailure.mayHaveStarted
            }
            throw 'Desktop helper exited before a validated start receipt arrived.'
        }

        Assert-TaskDesktopStartedReceipt $taskStartedReceipt $OperationId $taskDesktopRunId $ExpectedInstanceId $ExpectedManifestSha256
        $taskDesktopStartedAt = [string]$taskStartedReceipt.startedAt
        $taskDesktopMayHaveStarted = $true
        $taskDesktopPhase = 'startup_validation'
        $taskDesktopFailureCode = 'CLIENT_LAUNCH_FAILED'
        $taskProfileRecordPath = Join-Path $taskRun 'profile-probe.json'
        $taskCacheRecordPath = Join-Path $taskRun 'cache-verification.json'
        $taskClientRecordPath = Join-Path $taskRun 'client-observation.json'
        $taskProfileRecord = Wait-TaskDesktopReceipt $taskProfileRecordPath
        Assert-TaskProfileProbeReceipt $taskProfileRecord $taskDesktopRunId $taskOwner
        $taskCacheRecord = Wait-TaskDesktopReceipt $taskCacheRecordPath
        Assert-TaskCacheVerificationRecord $taskCacheRecord
        $taskClientRecord = Wait-TaskDesktopReceipt $taskClientRecordPath
        Assert-TaskAuthenticationClientReceipt $taskPlan $taskDesktopRunId $taskClientRecord
        Write-TaskDesktopProtocol -Kind 'started' -OperationId $OperationId -InstanceId $ExpectedInstanceId -ManifestSha256 $ExpectedManifestSha256 -RunId $taskDesktopRunId -StartedAt $taskDesktopStartedAt
        $taskDesktopStartupDurations['launching_ms'] = $taskDesktopStageWatch.ElapsedMilliseconds
        # Diagnostic timings are optional; never alter the lifecycle decision.
        try {
            Write-TaskJsonCreateNew (Join-Path $taskRun 'desktop-startup-timings.json') ([ordered]@{
                format_version = 1
                durations_ms = $taskDesktopStartupDurations
                credentials_wait_includes_user_input = $true
                global_static_preflight_included = $false
            })
        } catch { }

        $taskDesktopPhase = 'monitor'
        $taskDesktopFailureCode = 'CLIENT_MONITOR_FAILED'
        Wait-TaskDesktopHelperHandle -Process $taskHelper
        $taskHelperExitCode = $taskHelper.ExitCode
        if ($taskHelperExitCode -isnot [int]) { throw 'Desktop helper exit state is unavailable.' }
        Write-TaskJsonCreateNew (Join-Path $taskRun 'helper-status.json') ([ordered]@{
            format_version = 1
            mode = 'InitializationLogin'
            helper_exit_code = $taskHelperExitCode
        })
        if ($taskHelperExitCode -ne 0) { throw 'Desktop helper did not finish its bound monitor lifecycle.' }

        $taskExitedPath = Join-Path $taskRun 'desktop-client-exited.json'
        $taskExitedReceipt = Wait-TaskDesktopReceipt $taskExitedPath 10000
        Assert-TaskDesktopExitedReceipt $taskExitedReceipt $OperationId $taskDesktopRunId $ExpectedInstanceId $ExpectedManifestSha256 $taskDesktopStartedAt
        Write-TaskDesktopProtocol -Kind 'closed' -OperationId $OperationId -InstanceId $ExpectedInstanceId -ManifestSha256 $ExpectedManifestSha256 -RunId $taskDesktopRunId -StartedAt $taskDesktopStartedAt -ExitedAt $taskExitedReceipt.exitedAt -ExitCode ([int]$taskExitedReceipt.exitCode)
        $ExitCode.Value = 0
    } catch {
        if ($taskDesktopPhase -eq 'credentials' -and $taskDesktopFailureCode -eq 'CLIENT_LAUNCH_FAILED') {
            $taskDesktopFailureCode = 'CLIENT_CREDENTIALS_INVALID'
        }
        if ($taskDesktopMayHaveStarted -and $taskDesktopFailureCode -eq 'CLIENT_LAUNCH_FAILED') {
            $taskDesktopFailureCode = 'CLIENT_MONITOR_FAILED'
        }
        if ($taskRun -and $taskDesktopFailureReceiptPath -and (Test-Path -LiteralPath $taskDesktopFailureReceiptPath -PathType Leaf)) {
            try {
                $taskChildFailure = Wait-TaskDesktopReceipt $taskDesktopFailureReceiptPath 1000
                Assert-TaskDesktopFailureReceipt $taskChildFailure $OperationId $taskDesktopRunId $ExpectedInstanceId $ExpectedManifestSha256
                $taskDesktopFailureCode = [string]$taskChildFailure.code
                $taskDesktopMayHaveStarted = [bool]$taskChildFailure.mayHaveStarted
            } catch { }
        }
        Write-TaskDesktopProtocol -Kind 'failure' -OperationId $OperationId -InstanceId $ExpectedInstanceId -ManifestSha256 $ExpectedManifestSha256 -FailureCode $taskDesktopFailureCode -MayHaveStarted $taskDesktopMayHaveStarted
        $ExitCode.Value = 1
    } finally {
        if ($null -ne $taskHelper) { Complete-TaskDesktopHelperLifecycle -Process $taskHelper }
        if ($null -ne $taskCredentialResult -and $null -ne $taskCredentialResult.Password) { $taskCredentialResult.Password.Dispose() }
    }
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
    if ($taskDeployment) {
        $taskCertificateDirectory = if ($TrustTool -ceq $taskBaseTrustTool) { $taskBaseCertificateDirectory } else { $taskOpenCertificateDirectory }
        return Invoke-AGDeploymentCertificateVerify $taskCertificateDirectory $ExpectedThumbprint $ExpectedCertificateHash $Owner $taskOutputParent
    }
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
    if ($taskDeployment) {
        return Invoke-AGDeploymentSdkCacheVerify $Plan $Owner $Profile $ObservationRun $taskOutputParent $taskSeedPath $taskCacheOwnershipPath $taskExpectedSdkDirectory
    }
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
        'local_session_config_sha256','schema_sha256','content_config_sha256','seed_sha256','login_plan_sha256',
        'cache_verify_run_id','base_certificate_verify_run_id','open_certificate_verify_run_id',
        'critical_clone_inputs_verified','critical_client_inputs','network_guard_verified','proxy_mode',
        'proxy_endpoint','observed_request','expected_http_status','sdk_passed','hall_passed','business_passed',
        'business_acceptance','gateway_login_acceptance'
    )
    if (-not (Test-TaskExactFields $Record $taskClientFields) -or
        -not (Test-TaskIntegerValue $Record.format_version) -or $Record.format_version -ne 1 -or
        $Record.run_id -cne $ExpectedRunId -or $Record.mode -cne 'InitializationLogin' -or
        $Record.client_started -isnot [bool] -or -not $Record.client_started -or
        $Record.client_start_utc -isnot [string] -or
        $Record.probe_mode -cne $taskPlanMode -or $Record.probe_instance -cne $Plan.instance_id -or
        $Record.probe_manifest_sha256 -cne $Plan.manifest_sha256 -or
        $Record.local_sdk_cache_seed_sha256 -cne $Plan.local_sdk_cache_seed_sha256 -or $Record.local_seed_id -cne $Plan.local_seed_id -or
        $Record.sdk_token_response_sha256 -cne $Plan.sdk_token_response_sha256 -or
        $Record.local_mix_identity_sha256 -cne $Plan.local_mix_identity_sha256 -or
        $Record.local_session_config_sha256 -cne $Plan.local_session_config_sha256 -or
        $Record.schema_sha256 -cne $Plan.schema_sha256 -or
        $Record.content_config_sha256 -cne $Plan.content_config_sha256 -or
        $Record.seed_sha256 -cne $Plan.seed_sha256 -or
        $Record.login_plan_sha256 -cne $Plan.login_plan_sha256 -or
        $Record.cache_verify_run_id -isnot [string] -or $Record.cache_verify_run_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
        $Record.base_certificate_verify_run_id -isnot [string] -or $Record.base_certificate_verify_run_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
        $Record.open_certificate_verify_run_id -isnot [string] -or $Record.open_certificate_verify_run_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
        $Record.critical_clone_inputs_verified -isnot [bool] -or -not $Record.critical_clone_inputs_verified -or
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
        throw 'Initialization login client receipt is invalid or claims acceptance.'
    }
    foreach ($taskExpectedInput in (Get-TaskProtectedInputs)) {
        $taskMatches = @($Record.critical_client_inputs | Where-Object { $_.Path -ceq $taskExpectedInput.Path -and $_.SHA -ceq $taskExpectedInput.SHA })
        if ($taskMatches.Count -ne 1) { throw 'Initialization login record is missing a protected client input.' }
    }
    foreach ($taskInputRow in $Record.critical_client_inputs) {
        if (-not (Test-TaskExactFields $taskInputRow @('Path','SHA')) -or
            $taskInputRow.Path -isnot [string] -or -not (Test-TaskSha256 $taskInputRow.SHA)) {
            throw 'Initialization login record contains an invalid protected input row.'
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
                code = 'INITIALIZATION_LOGIN_FAILED'
                stage = $Stage
                metadata = Get-TaskFailureMetadata $Record
            })
        }
    } catch { }
}

if ($Desktop) {
    $taskDesktopArgumentsValid = $Mode -ceq 'InitializationLogin' -and
        $OperationId -cmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\z' -and
        $ExpectedInstanceId -cmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\z' -and
        $ExpectedManifestSha256 -cmatch '\A[0-9a-f]{64}\z'
    $taskDesktopOwnerWindowHandleValue = [long]0
    if (-not [string]::IsNullOrEmpty($OwnerWindowHandle)) {
        $taskDesktopOwnerWindowHandleValid = $OwnerWindowHandle -cmatch '\A[1-9][0-9]{0,18}\z' -and
            [long]::TryParse($OwnerWindowHandle, [Globalization.NumberStyles]::None, [Globalization.CultureInfo]::InvariantCulture, [ref]$taskDesktopOwnerWindowHandleValue)
        if ([IntPtr]::Size -eq 4 -and $taskDesktopOwnerWindowHandleValue -gt [int]::MaxValue) { $taskDesktopOwnerWindowHandleValid = $false }
        if (-not $taskDesktopOwnerWindowHandleValid) { $taskDesktopArgumentsValid = $false }
    }
    if ($Child) {
        if ($RunId -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\z' -or
            -not [string]::IsNullOrEmpty($OwnerWindowHandle)) { $taskDesktopArgumentsValid = $false }
    } else {
        if (-not [string]::IsNullOrEmpty($RunId) -or [string]::IsNullOrEmpty($OwnerWindowHandle)) {
            $taskDesktopArgumentsValid = $false
        }
    }
    if (-not $taskDesktopArgumentsValid) { exit 1 }
} else {
    if ($Child) {
        if ($Mode -ne 'InitializationLogin' -or $RunId -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z') {
            throw 'Child mode requires a parent-managed initialization-login run.'
        }
    } elseif ($RunId) {
        throw 'Run identifier is parent-managed.'
    }
}

if (-not $Child) {
    if ($Desktop) {
        Write-TaskDesktopProtocol -Kind 'progress' -OperationId $OperationId -InstanceId $ExpectedInstanceId -ManifestSha256 $ExpectedManifestSha256 -Stage 'checking'
    }
    try {
        Assert-TaskPlainPath $taskRoot
        Assert-TaskPlainPath $taskDataRoot
        Assert-TaskPlainPath $taskOutputParent
        $taskPlan = Get-TaskJsonFile $taskPlanPath $taskMaximumPlanBytes
        Assert-TaskRoutePlan $taskPlan
        $taskOwner = Assert-TaskMixStaticBindings $taskPlan -InspectStoreDirectory -VerifyClientFiles:($Mode -eq 'Preview')
        Assert-TaskMixPrivateMaster $taskPlan
    } catch {
        if ($Desktop) {
            Write-TaskDesktopProtocol -Kind 'failure' -OperationId $OperationId -InstanceId $ExpectedInstanceId -ManifestSha256 $ExpectedManifestSha256 -FailureCode 'CLIENT_LAUNCH_FAILED' -MayHaveStarted $false
            exit 1
        }
        throw
    }
}

if ($Desktop -and -not $Child) {
    $taskDesktopExitCode = 1
    Invoke-TaskDesktopParent -OperationId $OperationId -ExpectedInstanceId $ExpectedInstanceId -ExpectedManifestSha256 $ExpectedManifestSha256 -OwnerWindowHandle $taskDesktopOwnerWindowHandleValue -CheckingAlreadyReported -ExitCode ([ref]$taskDesktopExitCode)
    exit $taskDesktopExitCode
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
    if ($Mode -ne 'InitializationLogin') { throw 'Unsupported parent mode.' }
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
        $taskRun = Join-Path $taskOutputParent ('initialization-login-' + $RunId)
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
        $taskStartInfo.Arguments = '-NoProfile -NonInteractive -EP Bypass -File "' + $taskScript + '" -Mode InitializationLogin -Child -RunId ' + $RunId
        if ($taskDeployment) { $taskStartInfo.Arguments += Get-AGDeploymentArguments $DeploymentPath $DeploymentSha256 }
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
            mode = 'InitializationLogin'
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
            throw 'Initialization login helper did not complete; inspect safe run metadata.'
        }
        $taskCacheRecord = Get-TaskJsonFile $taskCacheRecordPath 16384
        Assert-TaskCacheVerificationRecord $taskCacheRecord
        $taskClientRecord = Get-TaskJsonFile $taskClientRecordPath 32768
        Assert-TaskAuthenticationClientReceipt $taskPlan $RunId $taskClientRecord
    } catch {
        if ($null -ne $taskRun) { Write-TaskSafeFailure (Join-Path $taskRun 'parent-failure.json') $taskStage $_ }
        throw 'Initialization login launcher failed; inspect safe run metadata.'
    } finally {
        if ($null -ne $taskHelper) { $taskHelper.Dispose() }
        if ($null -ne $taskCredential) { $taskCredential.Password.Dispose() }
    }
    exit 0
}

$taskRun = Join-Path $taskOutputParent ('initialization-login-' + $RunId)
$taskRunTemp = Join-Path $taskRun 'temp'
$taskFailurePath = Join-Path $taskRun 'failure.json'
$taskStage = 'child_preflight'
$taskDesktopGameProcess = $null
$taskDesktopGameStarted = $false
$taskDesktopStartedAt = $null
if ($Desktop) {
    $taskDesktopChildStartupWatch = [Diagnostics.Stopwatch]::StartNew()
    $taskDesktopChildStageWatch = [Diagnostics.Stopwatch]::StartNew()
    $taskDesktopChildStartupDurations = [ordered]@{}
}
try {
    Assert-TaskPlainPath $taskRoot
    Assert-TaskPlainPath $taskDataRoot
    Assert-TaskPlainPath $taskOutputParent
    Assert-TaskPlainPath $taskRun
    Assert-TaskPlainPath $taskRunTemp
    $taskChildRecordNames = @('profile-probe.json','helper-status.json','cache-verification.json','client-observation.json','failure.json')
    if ($Desktop) { $taskChildRecordNames += @('desktop-client-started.json','desktop-client-exited.json','desktop-client-failure.json','desktop-child-startup-timings.json') }
    foreach ($taskRecordName in $taskChildRecordNames) {
        if (Test-Path -LiteralPath (Join-Path $taskRun $taskRecordName)) { throw 'New parent-managed run directory required.' }
    }
    if ($env:USERPROFILE -cne $taskExpectedProfile -or
        $env:APPDATA -cne (Join-Path $taskExpectedProfile 'AppData\Roaming') -or
        $env:LOCALAPPDATA -cne $taskExpectedLocal -or $env:HOMEDRIVE -cne $taskExpectedHomeDrive -or
        $env:HOMEPATH -cne $taskExpectedHomePath -or $env:TEMP -cne $taskRunTemp -or $env:TMP -cne $taskRunTemp) {
        throw 'Credential helper environment contract failed.'
    }
    $taskStage = 'plan_load'
    $taskPlan = Get-TaskJsonFile $taskPlanPath $taskMaximumPlanBytes
    Assert-TaskRoutePlan $taskPlan
    $taskStage = 'static_bindings'
    # No game code is loaded by the read-only profile/certificate/cache probes.
    # Hash the large protected client inputs once, in pre_client_health below.
    $taskOwner = Assert-TaskMixStaticBindings $taskPlan -VerifyClientFiles:$false
    if ($Desktop) {
        $taskDesktopChildStartupDurations['initial_static_bindings_ms'] = $taskDesktopChildStageWatch.ElapsedMilliseconds
        $taskDesktopChildStageWatch.Restart()
    }
    $taskStage = 'actual_profile'
    $taskProfile = Get-TaskActualProfile $taskOwner $taskRunTemp
    Assert-TaskPriorProfileMatch $taskPlan $taskProfile
    $taskStage = 'clone_precheck'
    Assert-TaskCloneClosed
    $taskStage = 'route_health'
    Assert-TaskGatewayListeners $taskPlan
    $null = Get-TaskRouteHealth $taskPlan
    if ($Desktop) {
        $taskDesktopChildStartupDurations['profile_route_health_ms'] = $taskDesktopChildStageWatch.ElapsedMilliseconds
        $taskDesktopChildStageWatch.Restart()
    }
    $taskStage = 'base_certificate_verify'
    $taskBaseTrustRunId = Invoke-TaskCertificateVerify $taskBaseTrustTool $taskPlan.certificate_thumbprint $taskPlan.certificate_der_sha256 $taskOwner
    if ($Desktop) {
        $taskDesktopChildStartupDurations['base_certificate_verify_ms'] = $taskDesktopChildStageWatch.ElapsedMilliseconds
        $taskDesktopChildStageWatch.Restart()
    }
    $taskStage = 'open_certificate_verify'
    $taskOpenTrustRunId = Invoke-TaskCertificateVerify $taskOpenTrustTool $taskPlan.open_certificate_thumbprint $taskPlan.open_certificate_der_sha256 $taskOwner
    if ($Desktop) {
        $taskDesktopChildStartupDurations['open_certificate_verify_ms'] = $taskDesktopChildStageWatch.ElapsedMilliseconds
        $taskDesktopChildStageWatch.Restart()
    }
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
    if ($Desktop) { $taskDesktopChildStageWatch.Restart() }
    Assert-TaskCloneClosed
    $taskCacheVerifyRunId = Invoke-TaskSdkCacheVerify $taskPlan $taskOwner $taskProfile $taskRun
    if ($Desktop) {
        $taskDesktopChildStartupDurations['sdk_cache_verify_ms'] = $taskDesktopChildStageWatch.ElapsedMilliseconds
        $taskDesktopChildStageWatch.Restart()
    }
    $taskStage = 'pre_client_health'
    $taskOwner = Assert-TaskMixStaticBindings $taskPlan
    $taskProfile = Get-TaskActualProfile $taskOwner $taskRunTemp
    Assert-TaskPriorProfileMatch $taskPlan $taskProfile
    Assert-TaskCloneClosed
    Assert-TaskGatewayListeners $taskPlan
    $null = Get-TaskRouteHealth $taskPlan
    if ($Desktop) {
        $taskDesktopChildStartupDurations['final_static_profile_route_ms'] = $taskDesktopChildStageWatch.ElapsedMilliseconds
        $taskDesktopChildStageWatch.Restart()
    }
    Assert-TaskNetworkGuard
    if ($Desktop) {
        $taskDesktopChildStartupDurations['network_guard_ms'] = $taskDesktopChildStageWatch.ElapsedMilliseconds
        $taskDesktopChildStageWatch.Restart()
    }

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
    if ($Desktop) {
        $taskStage = 'desktop_binding_recheck'
        # The full guard was verified in pre_client_health immediately above.
        # No external helper or credential prompt runs between that check and
        # process creation; do not repeat the expensive NetSecurity subprocess.
        $taskPlan = Get-TaskJsonFile $taskPlanPath $taskMaximumPlanBytes
        Assert-TaskRoutePlan $taskPlan
        Assert-TaskCloneClosed
        Assert-TaskGatewayListeners $taskPlan
        $null = Assert-TaskDesktopBinding $taskPlan $ExpectedInstanceId $ExpectedManifestSha256
    }
    $taskStage = 'client_start'
    if ($Desktop) {
        $taskDesktopChildStartupDurations['final_bindings_and_process_setup_ms'] = $taskDesktopChildStageWatch.ElapsedMilliseconds
        $taskDesktopChildStartupDurations['child_until_process_call_ms'] = $taskDesktopChildStartupWatch.ElapsedMilliseconds
        $taskDesktopChildStageWatch.Restart()
    }
    $taskGameProcess = Start-TaskOwnedProcess $taskGameInfo
    if ($Desktop) {
        $taskDesktopChildStartupDurations['game_process_create_ms'] = $taskDesktopChildStageWatch.ElapsedMilliseconds
        $taskDesktopChildStartupDurations['child_until_process_start_ms'] = $taskDesktopChildStartupWatch.ElapsedMilliseconds
        $taskDesktopGameProcess = $taskGameProcess
        $taskDesktopGameStarted = $true
        $taskDesktopStartedAt = $taskGameProcess.StartTime.ToUniversalTime().ToString('o', [Globalization.CultureInfo]::InvariantCulture)
        try {
            Write-TaskJsonCreateNew (Join-Path $taskRun 'desktop-child-startup-timings.json') ([ordered]@{
                format_version = 1
                durations_ms = $taskDesktopChildStartupDurations
            })
        } catch { }
    }
    $taskClientStartedAt = [DateTime]::UtcNow.ToString('o')
    if ($Desktop) { $taskClientStartedAt = $taskDesktopStartedAt }
    $taskClientRecord = [ordered]@{
        format_version = 1
        run_id = $RunId
        mode = 'InitializationLogin'
        client_started = $true
        client_start_utc = $taskClientStartedAt
        probe_mode = $taskPlanMode
        probe_instance = $taskPlan.instance_id
        probe_manifest_sha256 = $taskPlan.manifest_sha256
        local_sdk_cache_seed_sha256 = $taskPlan.local_sdk_cache_seed_sha256
        local_seed_id = $taskPlan.local_seed_id
        sdk_token_response_sha256 = $taskPlan.sdk_token_response_sha256
        local_mix_identity_sha256 = $taskPlan.local_mix_identity_sha256
        local_session_config_sha256 = $taskPlan.local_session_config_sha256
        schema_sha256 = $taskPlan.schema_sha256
        content_config_sha256 = $taskPlan.content_config_sha256
        seed_sha256 = $taskPlan.seed_sha256
        login_plan_sha256 = $taskPlan.login_plan_sha256
        cache_verify_run_id = $taskCacheVerifyRunId
        base_certificate_verify_run_id = $taskBaseTrustRunId
        open_certificate_verify_run_id = $taskOpenTrustRunId
        critical_clone_inputs_verified = $true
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
    if ($Desktop) {
        Write-TaskDesktopChildReceipt (Join-Path $taskRun 'desktop-client-started.json') $OperationId $RunId $taskPlan.instance_id $taskPlan.manifest_sha256 $taskDesktopStartedAt $null $null $null $null
        $taskStage = 'desktop_game_wait'
        $taskDesktopGameProcess.WaitForExit()
        $taskDesktopGameExitCode = [int]$taskDesktopGameProcess.ExitCode
        $taskDesktopExitedAt = [DateTime]::UtcNow.ToString('o', [Globalization.CultureInfo]::InvariantCulture)
        Write-TaskDesktopChildReceipt (Join-Path $taskRun 'desktop-client-exited.json') $OperationId $RunId $taskPlan.instance_id $taskPlan.manifest_sha256 $taskDesktopStartedAt $taskDesktopExitedAt $taskDesktopGameExitCode $null $null
        $taskDesktopGameProcess.Dispose()
        $taskDesktopGameProcess = $null
        $taskGameProcess = $null
        exit 0
    }
    $taskGameProcess.Dispose()
    exit 0
} catch {
    if ($Desktop) {
        $taskDesktopChildFailureCode = 'CLIENT_LAUNCH_FAILED'
        if ($taskDesktopGameStarted) {
            $taskDesktopChildFailureCode = 'CLIENT_MONITOR_FAILED'
            if ($null -ne $taskDesktopGameProcess) {
                try {
                    $taskDesktopGameProcess.WaitForExit()
                    $taskDesktopGameExitCode = [int]$taskDesktopGameProcess.ExitCode
                    if ($taskDesktopStartedAt -and -not (Test-Path -LiteralPath (Join-Path $taskRun 'desktop-client-exited.json'))) {
                        $taskDesktopExitedAt = [DateTime]::UtcNow.ToString('o', [Globalization.CultureInfo]::InvariantCulture)
                        try { Write-TaskDesktopChildReceipt (Join-Path $taskRun 'desktop-client-exited.json') $OperationId $RunId $ExpectedInstanceId $ExpectedManifestSha256 $taskDesktopStartedAt $taskDesktopExitedAt $taskDesktopGameExitCode $null $null } catch { }
                    }
                } catch { }
            }
        }
        try {
            Write-TaskDesktopChildReceipt (Join-Path $taskRun 'desktop-client-failure.json') $OperationId $RunId $ExpectedInstanceId $ExpectedManifestSha256 $taskDesktopStartedAt $null $null ([bool]$taskDesktopGameStarted) $taskDesktopChildFailureCode
        } catch { }
    }
    Write-TaskSafeFailure $taskFailurePath $taskStage $_
    if ($Desktop) {
        if ($null -ne $taskDesktopGameProcess) { $taskDesktopGameProcess.Dispose() }
        exit 1
    }
    exit 1
}
