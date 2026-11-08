# ASCII synthetic validation only. Never run the launcher or inspect the real lab/profile.
$ErrorActionPreference = 'Stop'
$taskSource = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\lab\start-client-initialization-login.ps1'))
$taskTokens = $null
$taskErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseFile($taskSource, [ref]$taskTokens, [ref]$taskErrors)
if (@($taskErrors).Count -ne 0) { throw 'Authentication login launcher parse errors.' }
$taskText = [IO.File]::ReadAllText($taskSource)
if ($taskText -match '[^\x00-\x7F]') { throw 'Authentication login launcher source must remain ASCII.' }

$taskPlanMode = 'tls-local-initialization'
$taskSessionMode = 'tls-local-initialization'
$taskMixConfigMode = 'tls-mix-login'
$taskSchemaSHA256 = '917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0'
$taskDailySignAssetSHA256 = '1e4ad411d26298dc3fc7820093caae7634e42a2eecfa552df47d93cc11140225'
$taskSevenDayActivityAssetSHA256 = '1a19292437045a29390548201bd811f3ad8a0444ea09cd9fe61fbb4b4df0b313'
$taskRewardCaptureSHA256 = 'b7c9aef770d30634352d2fd40ef7f139377b90fdbeca36c48da1ce6cee8ef3da'
$taskMaximumSchemaBytes = 33554432
$taskGatewayChannelId = 9
$taskGatewayAppId = 'bd2fc85f8ecd35fd13deec46560bb36a'
$taskGatewayPlatformType = 3
$taskDeployment = $null
$taskRepo = 'D:\ag-local'
$taskConfigSourceRoot = if ($taskDeployment) { $taskDeployment.reference_root } else { Join-Path $taskRepo 'qa\h05\local-token-login-20261014-a' }
$taskControlRoot = if ($taskDeployment) { $taskDeployment.control_root } else { $taskConfigSourceRoot }
$taskMixIdentityMasterPath = Join-Path $taskConfigSourceRoot 'local-mix-identity-v2.json'
$taskContentConfigMasterPath = Join-Path $taskConfigSourceRoot 'h07-content-config-v5.json'
$taskSeedMasterPath = Join-Path $taskConfigSourceRoot 'local-hall-seed-v5.json'
$taskLoginPlanMasterPath = Join-Path $taskConfigSourceRoot 'h07-login-plan-v5.json'
$taskSettingsStoreConfigMasterPath = Join-Path $taskConfigSourceRoot 'h07-settings-store-config-v7.json'
$taskNavigationCatalogMasterPath = Join-Path $taskConfigSourceRoot 'h07-navigation-catalog-v5-backhome-20261031.json'
$taskProgressionCatalogMasterPath = Join-Path $taskConfigSourceRoot 'h07-progression-catalog-v1.json'
$taskSessionConfigMasterPath = Join-Path $taskConfigSourceRoot 'local-initialization-session.json'
$taskVoicePackageListMasterPath = Join-Path $taskConfigSourceRoot 'voice-manifest-source-20261016-b\voice_package_list_307_321.bytes'
$taskVoiceHashJaMasterPath = Join-Path $taskConfigSourceRoot 'voice-index-source-20261016-a\voice_hash_ja_30700321.bytes'
$taskVoiceHashZhMasterPath = Join-Path $taskConfigSourceRoot 'voice-index-source-20261016-a\voice_hash_zh_30700321.bytes'
$taskVoicePackageListSHA256 = '91e9b8bac5aaf8ea1de1cd287b2abee261c8023d5e4acf05539f997bc64fabc9'
$taskVoiceHashJaSHA256 = '6546a6c6e405e22c9e5d068c30b2fe9d4bc543a060108a0900ab55086d4132ee'
$taskVoiceHashZhSHA256 = 'c3785aa94114cbe0b8394fff74ed241136de84ce1bea869a72d62ee4958c3550'
$taskVoicePackageListPath = 'D:\ag-local-lab\data\5.3.1-307-321\voice_package_list_307_321.bytes'
$taskVoiceHashJaPath = 'D:\ag-local-lab\data\5.3.1-307-321\voice_hash_ja_30700321.bytes'
$taskVoiceHashZhPath = 'D:\ag-local-lab\data\5.3.1-307-321\voice_hash_zh_30700321.bytes'
$taskContentConfigPath = 'D:\ag-local-lab\data\5.3.1-307-321\h07-content-config-v5.json'
$taskInitializationSeedPath = 'D:\ag-local-lab\data\5.3.1-307-321\local-hall-seed-v5.json'
$taskLoginPlanPath = 'D:\ag-local-lab\data\5.3.1-307-321\h07-login-plan-v5.json'
$taskSettingsStoreConfigPath = 'D:\ag-local-lab\data\5.3.1-307-321\h07-settings-store-config-v7.json'
$taskNavigationCatalogPath = 'D:\ag-local-lab\data\5.3.1-307-321\h07-navigation-catalog-v4-supplies-20261022.json'
$taskProgressionCatalogPath = 'D:\ag-local-lab\data\5.3.1-307-321\h07-progression-catalog-v1.json'
$taskMaximumVoicePackageListBytes = 107
$taskMaximumVoiceHashJaBytes = 52342
$taskMaximumVoiceHashZhBytes = 317410
$taskMaximumInitializationJsonBytes = 4194304
$taskMaximumSettingsStoreConfigBytes = 4096
$taskMaximumNavigationCatalogBytes = 262144
$taskMaximumProgressionCatalogBytes = 262144
$taskSeedPath = 'D:\ag-local-lab\data\5.3.1-307-321\local-sdk-cache-seed.json'
$taskSchemaPath = Join-Path $taskRepo 'v5_server\artifacts\app307-resource321-static\schema.json'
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

foreach ($taskName in @(
    'Test-TaskExactFields','Test-TaskExactStringSet','Test-TaskExactStringSequence','Test-TaskIntegerValue','Test-TaskSha256',
    'Assert-TaskRoutePlan','Assert-TaskMixHealthIdentity','Get-TaskMixSourceDirectory',
    'Assert-TaskMixManifest','Assert-TaskAuthenticationLoginConfig','Assert-TaskAuthenticationSessionConfig','Assert-TaskInitializationJsonObject','Assert-TaskInitializationJsonCopies','Assert-TaskNavigationCatalogCopy','Assert-TaskProgressionCatalogCopy','Assert-TaskSettingsStoreConfig','Assert-TaskSeedObject','Get-TaskProtectedInputs','Get-TaskOwner',
    'Assert-TaskCacheVerificationRecord','Assert-TaskAuthenticationClientReceipt','Assert-TaskPriorProfileMatch',
    'Get-TaskObjectField','Assert-TaskMixIdentityObject','Assert-TaskMixIdentityBinding','Assert-TaskMixPrivateMaster','Assert-TaskVoiceResourceCopies','Assert-TaskMixStaticBindings','Assert-TaskPlainPath','Read-TaskBoundedBytes',
    'Get-TaskJsonFile','ConvertFrom-TaskUtf8Bytes','Test-TaskJsonHasDuplicateKeys','ConvertFrom-TaskJsonStrict','ConvertFrom-TaskJsonBytesStrict','Get-TaskBytesSha256'
)) {
    $taskFunctions = @($taskAst.FindAll({ param($node)
        $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq $taskName
    }, $true))
    if ($taskFunctions.Count -ne 1) { throw ('Missing launcher validator: ' + $taskName) }
    . ([scriptblock]::Create($taskFunctions[0].Extent.Text))
}

function Copy-TaskJsonValue {
    param([object]$Value)
    return (ConvertFrom-Json -InputObject (ConvertTo-Json -InputObject $Value -Depth 20) -ErrorAction Stop)
}

function Assert-TaskRejected {
    param([scriptblock]$Action, [string]$CaseName)
    $taskRejected = $false
    try { & $Action } catch { $taskRejected = $true }
    if (-not $taskRejected) { throw ('Unsafe synthetic authentication login case accepted: ' + $CaseName) }
}

$taskCaseCount = 0
$taskSchemaFile = Get-Item -LiteralPath $taskSchemaPath -ErrorAction Stop
    if ($taskSchemaFile.Length -ne 26504729 -or $taskSchemaFile.Length -gt $taskMaximumSchemaBytes) {
    throw 'The repository protobuf schema must match its fixed 26,504,729-byte size and fit within the launcher read bound.'
}
$taskSchemaActualHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $taskSchemaPath).Hash.ToLowerInvariant()
if ($taskSchemaActualHash -cne $taskSchemaSHA256) { throw 'The repository protobuf schema hash does not match the fixed contract.' }
$taskCaseCount++

function New-TaskSyntheticPlan {
    $taskValue = [ordered]@{
        format_version = 1
        tuple = [ordered]@{app=307;resource=321;version='5.3.1'}
        address = '127.0.0.1'
        port = 18183
        instance_id = '16611360-ad73-4d96-9ed6-9d9e12c1d84a'
        manifest_sha256 = ('a' * 64)
        prior_run_id = '4a1f56a5-39c5-4ce6-abb0-e6a3482d6e28'
        prior_summary_sha256 = ('b' * 64)
        probe_mode = 'tls-local-initialization'
        certificate_thumbprint = 'B3D4A7023FDF454E7261EE4420EF96CB69597D9C'
        certificate_der_sha256 = '963f076f38e90d52d01f4970b5af4f6f048a0ac76d1303463976ca171735aa78'
        trust_ownership_sha256 = ('c' * 64)
        base_response_sha256 = '5b196d306d21eea522611864434960fdf1f954008b09260fe748bfd1ebd5130b'
        trust_tool_sha256 = ('d' * 64)
        open_certificate_thumbprint = 'ECF960484B1E2AC14EA7F9E246C3CCB0BC0A87F6'
        open_certificate_der_sha256 = '05d8e56f851b47070f0b6c14f30e78b2843c66f5b9c24951353f8744d6aecdea'
        open_trust_ownership_sha256 = ('e' * 64)
        open_trust_tool_sha256 = ('f' * 64)
        update_response_sha256 = '39854c9575744de564785f4602ebb447b47934b97a7e621fabd0c27c80b45516'
        resource_index_sha256 = '35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda'
        local_sdk_cache_seed_sha256 = ('1' * 64)
        local_seed_id = '28a9039f-44a3-4fa6-96e1-e116b20f83c0'
        cache_initializer_sha256 = 'b4235180eb50ace9ee9c359a9cacb5119b1978cff29cef2936c24b230e8d111e'
        sdk_token_response_sha256 = ('3' * 64)
        local_mix_identity_sha256 = ('4' * 64)
        local_session_config_sha256 = ('5' * 64)
        schema_sha256 = $taskSchemaSHA256
        voice_package_list_sha256 = $taskVoicePackageListSHA256
        voice_hash_ja_sha256 = $taskVoiceHashJaSHA256
        voice_hash_zh_sha256 = $taskVoiceHashZhSHA256
        gateway_port = 18184
        game_port = 18185
        content_config_sha256 = ('6' * 64)
        seed_sha256 = ('7' * 64)
        login_plan_sha256 = ('8' * 64)
        settings_store_config_sha256 = ('9' * 64)
        navigation_catalog_sha256 = ('a' * 64)
        progression_catalog_sha256 = ('b' * 64)
    }
    return Copy-TaskJsonValue $taskValue
}

$taskPlan = New-TaskSyntheticPlan
if (@($taskPlan.PSObject.Properties.Name).Count -ne 38) { throw 'Synthetic initialization-login plan must contain exactly 38 root keys.' }
Assert-TaskRoutePlan $taskPlan
$taskCaseCount++
$taskVoicePlanBindings = @(
    @{Name='voice_package_list_sha256';SHA=$taskVoicePackageListSHA256},
    @{Name='voice_hash_ja_sha256';SHA=$taskVoiceHashJaSHA256},
    @{Name='voice_hash_zh_sha256';SHA=$taskVoiceHashZhSHA256}
)
foreach ($taskVoiceBinding in $taskVoicePlanBindings) {
    if ($taskPlan.PSObject.Properties[$taskVoiceBinding.Name].Value -cne $taskVoiceBinding.SHA) {
        throw ('Voice resource plan pin mismatch: ' + $taskVoiceBinding.Name)
    }
    $taskBadVoicePlan = Copy-TaskJsonValue $taskPlan
    $taskBadVoicePlan.PSObject.Properties[$taskVoiceBinding.Name].Value = '0' * 64
    Assert-TaskRejected { Assert-TaskRoutePlan $taskBadVoicePlan } ('plan-' + $taskVoiceBinding.Name)
}
$taskCaseCount++
foreach ($taskCase in @(
    'wrong-mode','wrong-app','wrong-resource','wrong-version','extra-tuple','wrong-address','wrong-port','boolean-port',
    'wrong-prior','wrong-case-instance','missing-key','extra-key','wrong-cased-key','bad-hash','bad-thumbprint',
    'bad-pinned-base-response','bad-seed-id','bad-token-response-hash','bad-mix-identity-hash','bad-initializer-pin',
    'wrong-gateway-port','wrong-game-port','boolean-gateway-port','bad-session-config-hash','bad-schema-hash',
    'bad-content-config-hash','bad-initialization-seed-hash','bad-login-plan-hash','bad-settings-store-config-hash',
    'missing-content-config-hash','missing-initialization-seed-hash','missing-login-plan-hash','missing-settings-store-config-hash',
    'bad-navigation-catalog-hash','missing-navigation-catalog-hash','bad-progression-catalog-hash','missing-progression-catalog-hash'
)) {
    $taskBad = Copy-TaskJsonValue $taskPlan
    switch ($taskCase) {
        'wrong-mode' { $taskBad.probe_mode = 'tls-token-probe' }
        'wrong-app' { $taskBad.tuple.app = 308 }
        'wrong-resource' { $taskBad.tuple.resource = 3210 }
        'wrong-version' { $taskBad.tuple.version = '5.3.2' }
        'extra-tuple' { $taskBad.tuple | Add-Member -NotePropertyName token -NotePropertyValue 'synthetic' }
        'wrong-address' { $taskBad.address = '0.0.0.0' }
        'wrong-port' { $taskBad.port = 18184 }
        'boolean-port' { $taskBad.port = $true }
        'wrong-prior' { $taskBad.prior_run_id = 'efac80bc-f8a8-41e8-934d-9c4fa29b5a40' }
        'wrong-case-instance' { $taskBad.instance_id = '16611360-AD73-4D96-9ED6-9D9E12C1D84A' }
        'missing-key' { $taskBad.PSObject.Properties.Remove('sdk_token_response_sha256') }
        'missing-content-config-hash' { $taskBad.PSObject.Properties.Remove('content_config_sha256') }
        'missing-initialization-seed-hash' { $taskBad.PSObject.Properties.Remove('seed_sha256') }
        'missing-login-plan-hash' { $taskBad.PSObject.Properties.Remove('login_plan_sha256') }
        'missing-settings-store-config-hash' { $taskBad.PSObject.Properties.Remove('settings_store_config_sha256') }
        'bad-navigation-catalog-hash' { $taskBad.navigation_catalog_sha256 = 'BAD' }
        'missing-navigation-catalog-hash' { $taskBad.PSObject.Properties.Remove('navigation_catalog_sha256') }
        'bad-progression-catalog-hash' { $taskBad.progression_catalog_sha256 = 'BAD' }
        'missing-progression-catalog-hash' { $taskBad.PSObject.Properties.Remove('progression_catalog_sha256') }
        'extra-key' { $taskBad | Add-Member -NotePropertyName extra -NotePropertyValue 'synthetic' }
        'wrong-cased-key' {
            $taskBad.PSObject.Properties.Remove('instance_id')
            $taskBad | Add-Member -NotePropertyName Instance_Id -NotePropertyValue $taskPlan.instance_id
        }
        'bad-hash' { $taskBad.manifest_sha256 = 'A' * 64 }
        'bad-thumbprint' { $taskBad.certificate_thumbprint = '0' * 40 }
        'bad-pinned-base-response' { $taskBad.base_response_sha256 = '0' * 64 }
        'bad-seed-id' { $taskBad.local_seed_id = '28a9039f-44a3-1fa6-96e1-e116b20f83c0' }
        'bad-token-response-hash' { $taskBad.sdk_token_response_sha256 = 'BAD' }
        'bad-mix-identity-hash' { $taskBad.local_mix_identity_sha256 = 'BAD' }
        'bad-initializer-pin' { $taskBad.cache_initializer_sha256 = '5' * 64 }
        'wrong-gateway-port' { $taskBad.gateway_port = 18183 }
        'wrong-game-port' { $taskBad.game_port = 10042 }
        'boolean-gateway-port' { $taskBad.gateway_port = $true }
        'bad-session-config-hash' { $taskBad.local_session_config_sha256 = 'BAD' }
        'bad-schema-hash' { $taskBad.schema_sha256 = '0' * 64 }
        'bad-content-config-hash' { $taskBad.content_config_sha256 = 'BAD' }
        'bad-initialization-seed-hash' { $taskBad.seed_sha256 = 'BAD' }
        'bad-login-plan-hash' { $taskBad.login_plan_sha256 = 'BAD' }
        'bad-settings-store-config-hash' { $taskBad.settings_store_config_sha256 = 'BAD' }
    }
    Assert-TaskRejected { Assert-TaskRoutePlan $taskBad } ('plan-' + $taskCase)
    $taskCaseCount++
}

$taskHealth = [pscustomobject][ordered]@{
    instance = $taskPlan.instance_id
    manifest_sha256 = $taskPlan.manifest_sha256
    mode = 'tls-local-initialization'
    sdk_passed = $false
    hall_passed = $false
    business_passed = $false
    business_acceptance = $false
    local_sdk_cache_seed_sha256 = $taskPlan.local_sdk_cache_seed_sha256
    local_seed_id = $taskPlan.local_seed_id
    sdk_token_response_sha256 = $taskPlan.sdk_token_response_sha256
    local_mix_identity_sha256 = $taskPlan.local_mix_identity_sha256
    local_session_config_sha256 = $taskPlan.local_session_config_sha256
    schema_sha256 = $taskPlan.schema_sha256
    voice_package_list_sha256 = $taskPlan.voice_package_list_sha256
    voice_hash_ja_sha256 = $taskPlan.voice_hash_ja_sha256
    voice_hash_zh_sha256 = $taskPlan.voice_hash_zh_sha256
    content_config_sha256 = $taskPlan.content_config_sha256
    seed_sha256 = $taskPlan.seed_sha256
    login_plan_sha256 = $taskPlan.login_plan_sha256
    settings_store_config_sha256 = $taskPlan.settings_store_config_sha256
    navigation_catalog_sha256 = $taskPlan.navigation_catalog_sha256
    progression_catalog_sha256 = $taskPlan.progression_catalog_sha256
}
Assert-TaskMixHealthIdentity $taskPlan $taskHealth
if (@($taskHealth.PSObject.Properties.Name).Count -ne 22) { throw 'Initialization login health must contain exactly 22 identity fields.' }
$taskCaseCount++

$taskGenericInitializationObject = [pscustomobject][ordered]@{
    format_version=5
    tuple=[pscustomobject][ordered]@{app=307;resource=321;version='5.3.1'}
    extra_semantic_payload='accepted without invented launcher semantics'
}
if (-not (Assert-TaskInitializationJsonObject $taskGenericInitializationObject)) {
    throw 'Valid generic initialization JSON object was not accepted.'
}
$taskCaseCount++
foreach ($taskCase in @('empty-object','array-root','previous-v4-format','float-format','boolean-format','wrong-app','wrong-resource','wrong-version','extra-tuple-key','missing-tuple')) {
    $taskBadInitializationObject = Copy-TaskJsonValue $taskGenericInitializationObject
    switch ($taskCase) {
        'empty-object' { $taskBadInitializationObject = [pscustomobject]@{} }
        'array-root' { $taskBadInitializationObject = @($taskGenericInitializationObject) }
        'previous-v4-format' { $taskBadInitializationObject.format_version = 4 }
        'float-format' { $taskBadInitializationObject.format_version = [double]4.0 }
        'boolean-format' { $taskBadInitializationObject.format_version = $true }
        'wrong-app' { $taskBadInitializationObject.tuple.app = 308 }
        'wrong-resource' { $taskBadInitializationObject.tuple.resource = 322 }
        'wrong-version' { $taskBadInitializationObject.tuple.version = '5.3.2' }
        'extra-tuple-key' { $taskBadInitializationObject.tuple | Add-Member -NotePropertyName variant -NotePropertyValue 'synthetic' }
        'missing-tuple' { $taskBadInitializationObject.PSObject.Properties.Remove('tuple') }
    }
    Assert-TaskRejected { Assert-TaskInitializationJsonObject $taskBadInitializationObject } ('initialization-json-' + $taskCase)
    $taskCaseCount++
}

$taskInitializationCopyTestRoot = Join-Path ([IO.Path]::GetTempPath()) ('ag-init-json-test-' + [Guid]::NewGuid().ToString('D'))
New-Item -Path $taskInitializationCopyTestRoot -ItemType Directory | Out-Null
$taskSavedContentConfigPath = $taskContentConfigPath
$taskSavedInitializationSeedPath = $taskInitializationSeedPath
$taskSavedLoginPlanPath = $taskLoginPlanPath
$taskContentConfigPath = Join-Path $taskInitializationCopyTestRoot 'h07-content-config-v5.json'
$taskInitializationSeedPath = Join-Path $taskInitializationCopyTestRoot 'local-hall-seed-v5.json'
$taskLoginPlanPath = Join-Path $taskInitializationCopyTestRoot 'h07-login-plan-v5.json'
$taskInitializationCopyPlan = Copy-TaskJsonValue $taskPlan
$taskInitializationCopyText = '{"format_version":5,"tuple":{"app":307,"resource":321,"version":"5.3.1"},"synthetic":"fixture"}'
try {
    foreach ($taskCopyPath in @($taskContentConfigPath,$taskInitializationSeedPath,$taskLoginPlanPath)) {
        [IO.File]::WriteAllText($taskCopyPath,$taskInitializationCopyText,[Text.Encoding]::ASCII)
    }
    foreach ($taskCopyBinding in @(
        @{Path=$taskContentConfigPath;Field='content_config_sha256'},
        @{Path=$taskInitializationSeedPath;Field='seed_sha256'},
        @{Path=$taskLoginPlanPath;Field='login_plan_sha256'}
    )) {
        $taskCopyBytes = Read-TaskBoundedBytes $taskCopyBinding.Path $taskMaximumInitializationJsonBytes
        $taskInitializationCopyPlan.PSObject.Properties[$taskCopyBinding.Field].Value = Get-TaskBytesSha256 $taskCopyBytes
    }
    if (-not (Assert-TaskInitializationJsonCopies $taskInitializationCopyPlan)) {
        throw 'Bounded synthetic initialization JSON copies were not accepted.'
    }
    $taskCaseCount++

    [IO.File]::WriteAllText($taskInitializationSeedPath,($taskInitializationCopyText + ' '),[Text.Encoding]::ASCII)
    Assert-TaskRejected { Assert-TaskInitializationJsonCopies $taskInitializationCopyPlan } 'initialization-copy-hash-tamper'
    $taskCaseCount++

    $taskInitializationCopyPlan.content_config_sha256 = Get-TaskBytesSha256 ([Text.Encoding]::ASCII.GetBytes('{"format_version":4,"tuple":{"app":307,"resource":321,"version":"5.3.1"}}'))
    [IO.File]::WriteAllText($taskContentConfigPath,'{"format_version":4,"tuple":{"app":307,"resource":321,"version":"5.3.1"}}',[Text.Encoding]::ASCII)
    Assert-TaskRejected { Assert-TaskInitializationJsonCopies $taskInitializationCopyPlan } 'initialization-copy-v4-format'
    $taskCaseCount++

    [IO.File]::WriteAllText($taskInitializationSeedPath,$taskInitializationCopyText,[Text.Encoding]::ASCII)
    [IO.File]::WriteAllText($taskContentConfigPath,($taskInitializationCopyText + (' ' * (4194304 - [Text.Encoding]::ASCII.GetByteCount($taskInitializationCopyText)))),[Text.Encoding]::ASCII)
    $taskInitializationCopyPlan.content_config_sha256 = Get-TaskBytesSha256 (Read-TaskBoundedBytes $taskContentConfigPath $taskMaximumInitializationJsonBytes)
    if (-not (Assert-TaskInitializationJsonCopies $taskInitializationCopyPlan)) {
        throw 'An initialization JSON copy at the exact 4 MiB bound was rejected.'
    }
    $taskCaseCount++

    [IO.File]::WriteAllText($taskContentConfigPath,($taskInitializationCopyText + (' ' * (4194305 - [Text.Encoding]::ASCII.GetByteCount($taskInitializationCopyText)))),[Text.Encoding]::ASCII)
    Assert-TaskRejected { Assert-TaskInitializationJsonCopies $taskInitializationCopyPlan } 'initialization-copy-over-bound'
    $taskCaseCount++
} finally {
    $taskContentConfigPath = $taskSavedContentConfigPath
    $taskInitializationSeedPath = $taskSavedInitializationSeedPath
    $taskLoginPlanPath = $taskSavedLoginPlanPath
    Assert-TaskPlainPath $taskInitializationCopyTestRoot
    $taskResolvedInitializationCopyRoot = [IO.Path]::GetFullPath($taskInitializationCopyTestRoot)
    $taskInitializationTempPrefix = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\'
    if (-not $taskResolvedInitializationCopyRoot.StartsWith($taskInitializationTempPrefix, [StringComparison]::OrdinalIgnoreCase) -or
        [IO.Path]::GetFileName($taskResolvedInitializationCopyRoot) -notmatch '\Aag-init-json-test-[0-9a-f-]{36}\z') {
        throw 'Synthetic initialization JSON cleanup escaped its TEMP boundary.'
    }
    Remove-Item -LiteralPath $taskResolvedInitializationCopyRoot -Recurse -Force
}
foreach ($taskCase in @('wrong-instance','wrong-manifest','wrong-mode','sdk-true','hall-true','business-true','acceptance-true',
    'wrong-seed-hash','wrong-seed-id','wrong-response-hash','wrong-mix-identity-hash','wrong-session-hash','wrong-schema-hash',
    'wrong-content-config-hash','wrong-initialization-seed-hash','wrong-login-plan-hash','wrong-settings-store-config-hash',
    'missing-content-config-hash','missing-initialization-seed-hash','missing-login-plan-hash','missing-settings-store-config-hash',
    'wrong-navigation-catalog-hash','missing-navigation-catalog-hash',
    'wrong-progression-catalog-hash','missing-progression-catalog-hash',
    'extra-key','missing-key','wrong-cased-key')) {
    $taskBadHealth = Copy-TaskJsonValue $taskHealth
    switch ($taskCase) {
        'wrong-instance' { $taskBadHealth.instance = 'aab29225-1a0e-4917-af1a-6c1f20738b0c' }
        'wrong-manifest' { $taskBadHealth.manifest_sha256 = '0' * 64 }
        'wrong-mode' { $taskBadHealth.mode = 'TLS-TOKEN-LOGIN' }
        'sdk-true' { $taskBadHealth.sdk_passed = $true }
        'hall-true' { $taskBadHealth.hall_passed = $true }
        'business-true' { $taskBadHealth.business_passed = $true }
        'acceptance-true' { $taskBadHealth.business_acceptance = $true }
        'wrong-seed-hash' { $taskBadHealth.local_sdk_cache_seed_sha256 = '0' * 64 }
        'wrong-seed-id' { $taskBadHealth.local_seed_id = '28a9039f-44a3-4fa6-96e1-e116b20f83c1' }
        'wrong-response-hash' { $taskBadHealth.sdk_token_response_sha256 = '0' * 64 }
        'wrong-mix-identity-hash' { $taskBadHealth.local_mix_identity_sha256 = '0' * 64 }
        'wrong-session-hash' { $taskBadHealth.local_session_config_sha256 = '0' * 64 }
        'wrong-schema-hash' { $taskBadHealth.schema_sha256 = '0' * 64 }
        'wrong-content-config-hash' { $taskBadHealth.content_config_sha256 = '0' * 64 }
        'wrong-initialization-seed-hash' { $taskBadHealth.seed_sha256 = '0' * 64 }
        'wrong-login-plan-hash' { $taskBadHealth.login_plan_sha256 = '0' * 64 }
        'wrong-settings-store-config-hash' { $taskBadHealth.settings_store_config_sha256 = '0' * 64 }
        'wrong-navigation-catalog-hash' { $taskBadHealth.navigation_catalog_sha256 = '0' * 64 }
        'wrong-progression-catalog-hash' { $taskBadHealth.progression_catalog_sha256 = '0' * 64 }
        'missing-content-config-hash' { $taskBadHealth.PSObject.Properties.Remove('content_config_sha256') }
        'missing-initialization-seed-hash' { $taskBadHealth.PSObject.Properties.Remove('seed_sha256') }
        'missing-login-plan-hash' { $taskBadHealth.PSObject.Properties.Remove('login_plan_sha256') }
        'missing-settings-store-config-hash' { $taskBadHealth.PSObject.Properties.Remove('settings_store_config_sha256') }
        'missing-navigation-catalog-hash' { $taskBadHealth.PSObject.Properties.Remove('navigation_catalog_sha256') }
        'missing-progression-catalog-hash' { $taskBadHealth.PSObject.Properties.Remove('progression_catalog_sha256') }
        'extra-key' { $taskBadHealth | Add-Member -NotePropertyName extra -NotePropertyValue 'synthetic' }
        'missing-key' { $taskBadHealth.PSObject.Properties.Remove('sdk_token_response_sha256') }
        'wrong-cased-key' {
            $taskBadHealth.PSObject.Properties.Remove('instance')
            $taskBadHealth | Add-Member -NotePropertyName Instance -NotePropertyValue $taskHealth.instance
        }
    }
    Assert-TaskRejected { Assert-TaskMixHealthIdentity $taskPlan $taskBadHealth } ('health-' + $taskCase)
    $taskCaseCount++
}
$taskVoiceHealthBindings = @('voice_package_list_sha256','voice_hash_ja_sha256','voice_hash_zh_sha256')
foreach ($taskVoiceHealthField in $taskVoiceHealthBindings) {
    $taskBadVoiceHealth = Copy-TaskJsonValue $taskHealth
    $taskBadVoiceHealth.PSObject.Properties[$taskVoiceHealthField].Value = '0' * 64
    Assert-TaskRejected { Assert-TaskMixHealthIdentity $taskPlan $taskBadVoiceHealth } ('health-' + $taskVoiceHealthField)
}
$taskCaseCount++

$taskSeed = [pscustomobject][ordered]@{
    format_version = 1
    tuple = [pscustomobject][ordered]@{app=307;resource=321;version='5.3.1'}
    origin = 'generated-local-sdk-cache'
    seed_id = 'd793e539-3ec2-4abf-8be0-dbd6fcfedc25'
    created_unix_ms = [long]1760000000000
    sdk_user_id = [long]123456789012345678
    sdk_token = '0123456789abcdef0123456789abcdef.123456789012345678'
    phone = '13800000000'
    password = 'AGLab001'
}
$taskValidatedSeed = Assert-TaskSeedObject $taskSeed
if (@($taskValidatedSeed.PSObject.Properties.Name).Count -ne 9 -or
    @($taskValidatedSeed.tuple.PSObject.Properties.Name).Count -ne 3 -or
    $taskValidatedSeed.sdk_token -cne $taskSeed.sdk_token -or $taskValidatedSeed.sdk_user_id -ne $taskSeed.sdk_user_id) {
    throw 'Seed validator must return only the normalized exact nine-field seed object.'
}
$taskCaseCount++

foreach ($taskBoundary in @('minimum-time','maximum-time','minimum-user','maximum-user')) {
    $taskBoundarySeed = Copy-TaskJsonValue $taskSeed
    if ($taskBoundary -eq 'minimum-time') { $taskBoundarySeed.created_unix_ms = [long]1000000000000 }
    if ($taskBoundary -eq 'maximum-time') { $taskBoundarySeed.created_unix_ms = [long]4102444800000 }
    if ($taskBoundary -eq 'minimum-user') { $taskBoundarySeed.sdk_user_id = [long]100000000000000000 }
    if ($taskBoundary -eq 'maximum-user') { $taskBoundarySeed.sdk_user_id = [long]899999999999999999 }
    if ($taskBoundary -in @('minimum-user','maximum-user')) {
        $taskBoundarySeed.sdk_token = '0123456789abcdef0123456789abcdef.' +
            ([long]$taskBoundarySeed.sdk_user_id).ToString([Globalization.CultureInfo]::InvariantCulture)
    }
    $null = Assert-TaskSeedObject $taskBoundarySeed
    $taskCaseCount++
}

foreach ($taskCase in @('extra-root','missing-root','extra-tuple','wrong-app','wrong-resource','wrong-version',
    'wrong-format','wrong-origin','bad-seed-id','boolean-time','time-too-small','time-too-large',
    'boolean-user','user-too-small','user-too-large','uppercase-token-prefix','token-id-mismatch',
    'token-short','wrong-phone','wrong-password')) {
    $taskBadSeed = Copy-TaskJsonValue $taskSeed
    switch ($taskCase) {
        'extra-root' { $taskBadSeed | Add-Member -NotePropertyName extra -NotePropertyValue 'synthetic' }
        'missing-root' { $taskBadSeed.PSObject.Properties.Remove('password') }
        'extra-tuple' { $taskBadSeed.tuple | Add-Member -NotePropertyName variant -NotePropertyValue 'synthetic' }
        'wrong-app' { $taskBadSeed.tuple.app = 308 }
        'wrong-resource' { $taskBadSeed.tuple.resource = 322 }
        'wrong-version' { $taskBadSeed.tuple.version = '5.3.2' }
        'wrong-format' { $taskBadSeed.format_version = $true }
        'wrong-origin' { $taskBadSeed.origin = 'remote-sdk-cache' }
        'bad-seed-id' { $taskBadSeed.seed_id = 'd793e539-3ec2-1abf-8be0-dbd6fcfedc25' }
        'boolean-time' { $taskBadSeed.created_unix_ms = $true }
        'time-too-small' { $taskBadSeed.created_unix_ms = [long]999999999999 }
        'time-too-large' { $taskBadSeed.created_unix_ms = [long]4102444800001 }
        'boolean-user' { $taskBadSeed.sdk_user_id = $true }
        'user-too-small' { $taskBadSeed.sdk_user_id = [long]99999999999999999 }
        'user-too-large' { $taskBadSeed.sdk_user_id = [long]900000000000000000 }
        'uppercase-token-prefix' { $taskBadSeed.sdk_token = '0123456789ABCDEF0123456789ABCDEF.123456789012345678' }
        'token-id-mismatch' { $taskBadSeed.sdk_token = '0123456789abcdef0123456789abcdef.123456789012345679' }
        'token-short' { $taskBadSeed.sdk_token = '0123456789abcdef0123456789abcdef.12345678901234567' }
        'wrong-phone' { $taskBadSeed.phone = '13800000001' }
        'wrong-password' { $taskBadSeed.password = 'AGLab002' }
    }
    Assert-TaskRejected { Assert-TaskSeedObject $taskBadSeed } ('seed-' + $taskCase)
    $taskCaseCount++
}

if (@($taskPlan.PSObject.Properties.Name | Where-Object { $_ -match '(?i)mix_user_id|mix_token|identity_id' }).Count -ne 0) {
    throw 'The Mix plan must bind only the identity file hash, never Mix identifiers or tokens.'
}
$taskMixSeedId = $taskPlan.local_seed_id
$taskMixSeedHash = $taskPlan.local_sdk_cache_seed_sha256
$taskIdentity = [pscustomobject][ordered]@{
    format_version = 2
    tuple = [pscustomobject][ordered]@{app=307;resource=321;version='5.3.1'}
    origin = 'generated-local-mix-identity'
    identity_id = '9b938d70-c15b-43f5-8a9e-5816d08c48d9'
    created_unix_ms = [long]1760000000000
    sdk_seed_id = $taskMixSeedId
    sdk_seed_sha256 = $taskMixSeedHash
    mix_user_id = [long]2147483648
    mix_token = '0123456789abcdef0123456789abcdef.2147483648'
}
$taskValidatedMixIdentity = Copy-TaskJsonValue $taskIdentity
if (@($taskValidatedMixIdentity.PSObject.Properties.Name).Count -ne 9 -or
    @($taskValidatedMixIdentity.tuple.PSObject.Properties.Name).Count -ne 3 -or
    -not (Assert-TaskMixIdentityObject $taskValidatedMixIdentity $taskMixSeedId $taskMixSeedHash)) {
    throw 'Valid local Mix identity fixture was not accepted.'
}
$taskCaseCount++
if ((Get-TaskObjectField $taskValidatedMixIdentity 'sdk_seed_id') -cne $taskMixSeedId) {
    throw 'Production-compatible JSON object field access failed.'
}
$taskCaseCount++

foreach ($taskBoundary in @('minimum-time','maximum-time','minimum-id','maximum-id')) {
    $taskBoundaryIdentity = Copy-TaskJsonValue $taskIdentity
    if ($taskBoundary -eq 'minimum-time') { $taskBoundaryIdentity.created_unix_ms = [long]1000000000000 }
    if ($taskBoundary -eq 'maximum-time') { $taskBoundaryIdentity.created_unix_ms = [long]9999999999999 }
    if ($taskBoundary -eq 'minimum-id') { $taskBoundaryIdentity.mix_user_id = [long]2147483648 }
    if ($taskBoundary -eq 'maximum-id') { $taskBoundaryIdentity.mix_user_id = [long]9999999999 }
    if ($taskBoundary -in @('minimum-id','maximum-id')) {
        $taskBoundaryIdentity.mix_token = '0123456789abcdef0123456789abcdef.' +
            ([long]$taskBoundaryIdentity.mix_user_id).ToString([Globalization.CultureInfo]::InvariantCulture)
    }
    $null = Assert-TaskMixIdentityObject $taskBoundaryIdentity $taskMixSeedId $taskMixSeedHash
    $taskCaseCount++
}

foreach ($taskCase in @('extra-root','missing-root','extra-tuple','wrong-app','wrong-resource','wrong-version',
    'legacy-format-version','boolean-format','wrong-origin','bad-identity-id','uppercase-identity-id','boolean-time','time-too-small','time-too-large',
    'foreign-seed-id','foreign-seed-hash','bad-seed-hash','boolean-mix-id','string-mix-id','float-mix-id','mix-id-int32-max','mix-id-nine-digit','mix-id-too-large',
    'uppercase-token-prefix','token-id-mismatch','token-short','token-extra-suffix')) {
    $taskBadIdentity = Copy-TaskJsonValue $taskIdentity
    switch ($taskCase) {
        'extra-root' { $taskBadIdentity | Add-Member -NotePropertyName extra -NotePropertyValue 'synthetic' }
        'missing-root' { $taskBadIdentity.PSObject.Properties.Remove('mix_token') }
        'extra-tuple' { $taskBadIdentity.tuple | Add-Member -NotePropertyName variant -NotePropertyValue 'synthetic' }
        'wrong-app' { $taskBadIdentity.tuple.app = 308 }
        'wrong-resource' { $taskBadIdentity.tuple.resource = 322 }
        'wrong-version' { $taskBadIdentity.tuple.version = '5.3.2' }
        'legacy-format-version' { $taskBadIdentity.format_version = 1 }
        'boolean-format' { $taskBadIdentity.format_version = $true }
        'wrong-origin' { $taskBadIdentity.origin = 'remote-mix-identity' }
        'bad-identity-id' { $taskBadIdentity.identity_id = '9b938d70-c15b-13f5-8a9e-5816d08c48d9' }
        'uppercase-identity-id' { $taskBadIdentity.identity_id = '9B938D70-C15B-43F5-8A9E-5816D08C48D9' }
        'boolean-time' { $taskBadIdentity.created_unix_ms = $true }
        'time-too-small' { $taskBadIdentity.created_unix_ms = [long]999999999999 }
        'time-too-large' { $taskBadIdentity.created_unix_ms = [long]10000000000000 }
        'foreign-seed-id' { $taskBadIdentity.sdk_seed_id = '28a9039f-44a3-4fa6-96e1-e116b20f83c1' }
        'foreign-seed-hash' { $taskBadIdentity.sdk_seed_sha256 = '0' * 64 }
        'bad-seed-hash' { $taskBadIdentity.sdk_seed_sha256 = 'G' * 64 }
        'boolean-mix-id' { $taskBadIdentity.mix_user_id = $true }
        'string-mix-id' { $taskBadIdentity.mix_user_id = '2147483648' }
        'float-mix-id' { $taskBadIdentity.mix_user_id = [double]2147483648.5 }
        'mix-id-int32-max' { $taskBadIdentity.mix_user_id = [long]2147483647 }
        'mix-id-nine-digit' { $taskBadIdentity.mix_user_id = [long]999999999 }
        'mix-id-too-large' { $taskBadIdentity.mix_user_id = [long]10000000000 }
        'uppercase-token-prefix' { $taskBadIdentity.mix_token = '0123456789ABCDEF0123456789ABCDEF.2147483648' }
        'token-id-mismatch' { $taskBadIdentity.mix_token = '0123456789abcdef0123456789abcdef.2147483649' }
        'token-short' { $taskBadIdentity.mix_token = '0123456789abcdef0123456789abcdef.147483648' }
        'token-extra-suffix' { $taskBadIdentity.mix_token = '0123456789abcdef0123456789abcdef.21474836480' }
    }
    Assert-TaskRejected { Assert-TaskMixIdentityObject $taskBadIdentity $taskMixSeedId $taskMixSeedHash } ('mix-identity-' + $taskCase)
    $taskCaseCount++
}

$taskIdentityRoot = Join-Path ([IO.Path]::GetTempPath()) ('ag-mix-identity-test-' + [Guid]::NewGuid().ToString('D'))
New-Item -Path $taskIdentityRoot -ItemType Directory | Out-Null
try {
    $taskIdentityPath = Join-Path $taskIdentityRoot 'local-mix-identity-v2.json'
    $taskIdentityText = ConvertTo-Json -InputObject $taskIdentity -Depth 8 -Compress
    [IO.File]::WriteAllBytes($taskIdentityPath, [Text.Encoding]::ASCII.GetBytes($taskIdentityText))
    $taskIdentityFromProductionReader = Get-TaskJsonFile $taskIdentityPath 8192
    $null = Assert-TaskMixIdentityObject $taskIdentityFromProductionReader $taskMixSeedId $taskMixSeedHash
    if ((Get-TaskObjectField $taskIdentityFromProductionReader 'format_version') -ne 2 -or
        (Get-TaskObjectField $taskIdentityFromProductionReader 'mix_user_id') -isnot [long]) {
        throw 'Production JSON reader did not preserve the v2 identity and Int64 ID types.'
    }
    $taskCaseCount++
    foreach ($taskRoundTrip in @('minimum-id','maximum-id')) {
        $taskRoundTripIdentity = Copy-TaskJsonValue $taskIdentity
        if ($taskRoundTrip -eq 'minimum-id') { $taskRoundTripId = [long]2147483648 }
        else { $taskRoundTripId = [long]9999999999 }
        $taskRoundTripIdentity.mix_user_id = $taskRoundTripId
        $taskRoundTripIdentity.mix_token = '0123456789abcdef0123456789abcdef.' +
            $taskRoundTripId.ToString([Globalization.CultureInfo]::InvariantCulture)
        $taskRoundTripPath = Join-Path $taskIdentityRoot ($taskRoundTrip + '.json')
        $taskRoundTripText = ConvertTo-Json -InputObject $taskRoundTripIdentity -Depth 8 -Compress
        [IO.File]::WriteAllBytes($taskRoundTripPath, [Text.Encoding]::ASCII.GetBytes($taskRoundTripText))
        $taskRoundTripRead = Get-TaskJsonFile $taskRoundTripPath 8192
        $taskRoundTripReadId = Get-TaskObjectField $taskRoundTripRead 'mix_user_id'
        if ($taskRoundTripReadId -isnot [long] -or $taskRoundTripReadId -ne $taskRoundTripId) {
            throw ('Production JSON reader did not preserve Int64 identity boundary: ' + $taskRoundTrip)
        }
        $null = Assert-TaskMixIdentityObject $taskRoundTripRead $taskMixSeedId $taskMixSeedHash
        $taskCaseCount++
    }
    foreach ($taskJsonIdCase in @('int32-max','nine-digit','string','float','boolean')) {
        $taskBadJsonIdentity = Copy-TaskJsonValue $taskIdentity
        switch ($taskJsonIdCase) {
            'int32-max' { $taskBadJsonIdentity.mix_user_id = [long]2147483647 }
            'nine-digit' { $taskBadJsonIdentity.mix_user_id = [long]999999999 }
            'string' { $taskBadJsonIdentity.mix_user_id = '2147483648' }
            'float' { $taskBadJsonIdentity.mix_user_id = [double]2147483648.5 }
            'boolean' { $taskBadJsonIdentity.mix_user_id = $true }
        }
        $taskBadJsonText = ConvertTo-Json -InputObject $taskBadJsonIdentity -Depth 8 -Compress
        $taskBadJsonPath = Join-Path $taskIdentityRoot ('bad-' + $taskJsonIdCase + '.json')
        [IO.File]::WriteAllBytes($taskBadJsonPath, [Text.Encoding]::ASCII.GetBytes($taskBadJsonText))
        Assert-TaskRejected {
            $taskBadJsonRead = Get-TaskJsonFile $taskBadJsonPath 8192
            $null = Assert-TaskMixIdentityObject $taskBadJsonRead $taskMixSeedId $taskMixSeedHash
        } ('mix-identity-json-id-' + $taskJsonIdCase)
        $taskCaseCount++
    }
    $taskDuplicatePath = Join-Path $taskIdentityRoot 'duplicate.json'
    $taskDuplicateText = '{"format_version":2,"format_version":2}'
    [IO.File]::WriteAllBytes($taskDuplicatePath, [Text.Encoding]::ASCII.GetBytes($taskDuplicateText))
    Assert-TaskRejected { Get-TaskJsonFile $taskDuplicatePath 8192 } 'mix-identity-production-reader-duplicate'
    $taskCaseCount++
    $taskBomPath = Join-Path $taskIdentityRoot 'bom.json'
    [IO.File]::WriteAllBytes($taskBomPath, [byte[]]@(239,187,191,123,125))
    Assert-TaskRejected { Get-TaskJsonFile $taskBomPath 8192 } 'mix-identity-production-reader-bom'
    $taskCaseCount++
    $taskOversizePath = Join-Path $taskIdentityRoot 'oversize.json'
    [IO.File]::WriteAllBytes($taskOversizePath, (New-Object byte[] 8193))
    Assert-TaskRejected { Get-TaskJsonFile $taskOversizePath 8192 } 'mix-identity-production-reader-size'
    $taskCaseCount++
} finally {
    $taskResolvedIdentityRoot = [IO.Path]::GetFullPath($taskIdentityRoot)
    $taskIdentityTempPrefix = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\'
    if (-not $taskResolvedIdentityRoot.StartsWith($taskIdentityTempPrefix, [StringComparison]::OrdinalIgnoreCase) -or
        [IO.Path]::GetFileName($taskResolvedIdentityRoot) -notmatch '\Aag-mix-identity-test-[0-9a-f-]{36}\z') {
        throw 'Synthetic Mix identity cleanup escaped its TEMP boundary.'
    }
    Remove-Item -LiteralPath $taskResolvedIdentityRoot -Recurse -Force
}

function New-TaskSyntheticManifest {
    $taskArtifacts = [ordered]@{}
    foreach ($taskRole in $taskArtifactRoles) {
        $taskPath = 'D:\ag-local-lab\data\5.3.1-307-321\synthetic-' + $taskRole
        $taskHash = '9' * 64
        if ($taskRole -eq 'sdk_probe_config') {
            $taskPath = Join-Path (Join-Path $taskConfigSourceRoot 'initialization-login-fixture') 'sdk-probe-config.json'
        }
        if ($taskRole -eq 'local_sdk_cache_seed') {
            $taskPath = $taskSeedPath
            $taskHash = $taskPlan.local_sdk_cache_seed_sha256
        }
        if ($taskRole -eq 'sdk_base_response') { $taskHash = $taskPlan.base_response_sha256 }
        if ($taskRole -eq 'sdk_update_response') { $taskHash = $taskPlan.update_response_sha256 }
        if ($taskRole -eq 'sdk_resource_index') { $taskHash = $taskPlan.resource_index_sha256 }
        if ($taskRole -eq 'sdk_token_response') {
            $taskPath = Join-Path $taskConfigSourceRoot 'token-response-policy-v2.json'
            $taskHash = $taskPlan.sdk_token_response_sha256
        }
        if ($taskRole -eq 'local_mix_identity') {
            $taskPath = Join-Path $taskConfigSourceRoot 'local-mix-identity-v2.json'
            $taskHash = $taskPlan.local_mix_identity_sha256
        }
        if ($taskRole -eq 'local_session_config') {
            $taskPath = $taskSessionConfigMasterPath
            $taskHash = $taskPlan.local_session_config_sha256
        }
        if ($taskRole -eq 'voice_package_list') {
            $taskPath = $taskVoicePackageListMasterPath
            $taskHash = $taskPlan.voice_package_list_sha256
        }
        if ($taskRole -eq 'voice_hash_ja') {
            $taskPath = $taskVoiceHashJaMasterPath
            $taskHash = $taskPlan.voice_hash_ja_sha256
        }
        if ($taskRole -eq 'voice_hash_zh') {
            $taskPath = $taskVoiceHashZhMasterPath
            $taskHash = $taskPlan.voice_hash_zh_sha256
        }
        if ($taskRole -eq 'schema') {
            $taskPath = $taskSchemaPath
            $taskHash = $taskPlan.schema_sha256
        }
        if ($taskRole -eq 'content_config') {
            $taskPath = $taskContentConfigMasterPath
            $taskHash = $taskPlan.content_config_sha256
        }
        if ($taskRole -eq 'seed') {
            $taskPath = $taskSeedMasterPath
            $taskHash = $taskPlan.seed_sha256
        }
        if ($taskRole -eq 'login_plan') {
            $taskPath = $taskLoginPlanMasterPath
            $taskHash = $taskPlan.login_plan_sha256
        }
        if ($taskRole -eq 'settings_store_config') {
            $taskPath = $taskSettingsStoreConfigMasterPath
            $taskHash = $taskPlan.settings_store_config_sha256
        }
        if ($taskRole -eq 'navigation_catalog') {
            $taskPath = $taskNavigationCatalogMasterPath
            $taskHash = $taskPlan.navigation_catalog_sha256
        }
        if ($taskRole -eq 'progression_catalog') {
            $taskPath = $taskProgressionCatalogMasterPath
            $taskHash = $taskPlan.progression_catalog_sha256
        }
        $taskArtifacts[$taskRole] = [ordered]@{path=$taskPath;sha256=$taskHash}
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
        'v5_server.business.h08_canteen_business_rules'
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
        (Join-Path $taskRepo 'v5_server\business\h08_canteen_business_rules.py')
    )
    $taskModules = [ordered]@{}
    for ($taskIndex = 0; $taskIndex -lt $taskModuleNames.Count; $taskIndex++) {
        $taskModules[$taskModuleNames[$taskIndex]] = [ordered]@{
            path=$taskModulePaths[$taskIndex]
            sha256=('8' * 64)
        }
    }
    return Copy-TaskJsonValue ([ordered]@{
        format_version = 3
        phase = 'initialization'
        disabled_phases = @('hall')
        enabled_phases = @('sdk','gateway','authentication','initialization')
        listeners = @(
            [ordered]@{capability='sdk';address='127.0.0.1';port=18183},
            [ordered]@{capability='gateway';address='127.0.0.1';port=18184},
            [ordered]@{capability='authentication';address='127.0.0.1';port=18185},
            [ordered]@{capability='battle_udp';address='127.0.0.1';port=18186}
        )
    handlers = [ordered]@{sdk=$taskHandlers;gateway=@(10038,10050);authentication=@(10042,10200,10050,32108,12026,14034,32132,19036,27012,38014,38016,32054,14042,14102,32044,14046,32016,30002,30008,30020,30014,30022,14106,14108,12002,14104,73020,73016,11010,34024,73012,73014,14100,52004,52014,71106,71108,71114,28010,28014,28016,12046,15016,17012,67012,20012,30004,14036,46018,14030,14044,34030,34032,34036,12112,14014,46016,34034,14120,13012,13014,13016,13022,13058,46012,46014,46020,46034,67002,67004,67006,67008,67010,13028,13030,13032,13034,13044,13046,13052,13060,50002,50018,14026,14028,14038,14040,50008,50010,50012,13026,13036,13038,13040,63002,63010,43002,43004,35014,54030,54032,54300,54034,17018,24014,13054,54038,15024,19030,32042,56002,44016,44024,42004,42002,69002,32012,32014,32032,32034,32114,32116,32120,32038,32056,19034,91002,91006,91014,91016,16012,16018,53004,53006,45202,45104,45102,45112,20014,20016,45204,45106,44028,44030,18034,16016,16020,14012,30006,50014,13018,14032,73010,14118,46032,14116,46030,20020,15012,14112,14114,15022,58218,52022,58126,58200,88312,30018,17028,17030,34116,13024,34012,34118,71116,44014,44032,15020,73022,52016,52018,73018,59004,60054,68156,14510,58002,58058,63000,58054,12024,58010,58180,58216,58018,58164,58186,58102,12012,58104,58114,58106,58100,58012,58138);battle_udp=@(100,123,130,132)}
        required_roles = $taskArtifactRoles
        artifacts = $taskArtifacts
        entry = 'v5_server.business.h07_local_initialization'
        modules = $taskModules
        runtime = [ordered]@{
            executable=[ordered]@{path='D:\synthetic\python.exe';sha256=('7' * 64)}
            base_prefix='D:\synthetic\python'
            search_paths=@('D:\synthetic\python\Lib')
            files=@([ordered]@{path='D:\synthetic\python\python.exe';sha256=('6' * 64)})
            lock=[ordered]@{path=(Join-Path (Join-Path $taskConfigSourceRoot 'initialization-login-fixture') 'binding\runtime-lock.json');sha256=('5' * 64)}
        }
        environment = [ordered]@{
            SYSTEMROOT='C:\Windows'
            TEMP=(Join-Path (Join-Path $taskConfigSourceRoot 'initialization-login-fixture') 'binding\temp')
            TMP=(Join-Path (Join-Path $taskConfigSourceRoot 'initialization-login-fixture') 'binding\temp')
        }
        cwd = Join-Path $taskConfigSourceRoot 'initialization-login-fixture'
        bootstrap = [ordered]@{path=(Join-Path $taskRepo 'v5_server\bootstrap\phase_runtime.py');sha256=('5' * 64)}
    })
}

$taskConfigSourcePath = Join-Path (Join-Path $taskConfigSourceRoot 'initialization-login-fixture') 'sdk-probe-config.json'
$taskConfigSourceDirectory = Get-TaskMixSourceDirectory $taskConfigSourcePath
if ($taskConfigSourceDirectory -cne (Join-Path $taskConfigSourceRoot 'initialization-login-fixture')) { throw 'Valid synthetic source directory changed.' }
$taskCaseCount++
foreach ($taskPathCase in @(
    'outside-root','wrong-folder','wrong-file','traversal','extra-component','old-token-stage'
)) {
    $taskBadPath = $taskConfigSourcePath
    switch ($taskPathCase) {
        'outside-root' { $taskBadPath = 'D:\unexpected\initialization-login-fixture\sdk-probe-config.json' }
        'wrong-folder' { $taskBadPath = Join-Path (Join-Path $taskConfigSourceRoot 'mix_bad_name') 'sdk-probe-config.json' }
        'wrong-file' { $taskBadPath = Join-Path (Join-Path $taskConfigSourceRoot 'initialization-login-fixture') 'other.json' }
        'traversal' { $taskBadPath = Join-Path (Join-Path $taskConfigSourceRoot 'initialization-login-..') 'sdk-probe-config.json' }
        'extra-component' { $taskBadPath = Join-Path (Join-Path (Join-Path $taskConfigSourceRoot 'initialization-login-fixture') 'child') 'sdk-probe-config.json' }
        'old-token-stage' { $taskBadPath = Join-Path (Join-Path $taskConfigSourceRoot 'token-login-fixture') 'sdk-probe-config.json' }
    }
    Assert-TaskRejected { Get-TaskMixSourceDirectory $taskBadPath } ('source-path-' + $taskPathCase)
    $taskCaseCount++
}

$taskManifest = New-TaskSyntheticManifest
Assert-TaskMixManifest $taskPlan $taskManifest
foreach ($taskSdkIndex in @(21, 22, 23)) {
    $taskBadSdk = Copy-TaskJsonValue $taskManifest
    $taskBadSdk.handlers.sdk[$taskSdkIndex] = 'INVALID SDK IMAGE ROUTE'
    Assert-TaskRejected { Assert-TaskMixManifest $taskPlan $taskBadSdk } ('sdk-image-route-' + $taskSdkIndex)
    $taskCaseCount++
}
foreach ($taskNewHandlerIndex in @(190, 191, 192, 193, 197, 198, 199, 200, 201, 202)) {
    $taskBadNewHandler = Copy-TaskJsonValue $taskManifest
    $taskBadNewHandler.handlers.authentication[$taskNewHandlerIndex]++
    Assert-TaskRejected { Assert-TaskMixManifest $taskPlan $taskBadNewHandler } ('new-handler-' + $taskNewHandlerIndex)
    $taskCaseCount++
}
$taskUnpublished133 = Copy-TaskJsonValue $taskManifest
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_oath_story_reads')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_oath_story_read_rules')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_backhome_details')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_draw_details_rules')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_hero_choice_rules')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_hero_choice')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_unclaimed_tips')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_dorm_layout')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_sdk_images')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_idol_pve')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_idol_score')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_canteen_claim')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_canteen_claim_rules')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_canteen_dispatch_rules')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_normal_guides')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_normal_guides_rules')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_canteen_business')
$taskUnpublished133.modules.PSObject.Properties.Remove('v5_server.business.h08_canteen_business_rules')
$taskUnpublished133.handlers.authentication = @($taskUnpublished133.handlers.authentication[0..184])
if (@($taskUnpublished133.modules.PSObject.Properties.Name).Count -ne 133 -or
    @($taskUnpublished133.handlers.authentication).Count -ne 185) {
    throw 'The synthetic unpublished 133/185 intermediate shape changed.'
}
Assert-TaskRejected { Assert-TaskMixManifest $taskPlan $taskUnpublished133 } 'unpublished-133-185'
$taskCaseCount++
if (@($taskManifest.required_roles).Count -ne 22 -or
    @($taskManifest.handlers.sdk).Count -ne 24 -or
    @($taskManifest.handlers.authentication).Count -ne 205 -or
    @($taskManifest.handlers.battle_udp).Count -ne 4 -or
    @($taskManifest.modules.PSObject.Properties.Name).Count -ne 151 -or
    $taskManifest.handlers.gateway[0] -ne 10038 -or $taskManifest.handlers.gateway[1] -ne 10050 -or
    $taskManifest.handlers.authentication[0] -ne 10042 -or
    $taskManifest.handlers.authentication[1] -ne 10200 -or
    $taskManifest.handlers.authentication[2] -ne 10050 -or
    $taskManifest.handlers.authentication[3] -ne 32108 -or
    $taskManifest.handlers.authentication[4] -ne 12026 -or
    $taskManifest.handlers.authentication[5] -ne 14034 -or
    $taskManifest.handlers.authentication[6] -ne 32132 -or
    $taskManifest.handlers.authentication[7] -ne 19036 -or
    $taskManifest.handlers.authentication[8] -ne 27012 -or
    $taskManifest.handlers.authentication[9] -ne 38014 -or
    $taskManifest.handlers.authentication[10] -ne 38016 -or
    $taskManifest.handlers.authentication[11] -ne 32054 -or
    $taskManifest.handlers.authentication[12] -ne 14042 -or
    $taskManifest.handlers.authentication[13] -ne 14102 -or
    $taskManifest.handlers.authentication[14] -ne 32044 -or
    $taskManifest.handlers.authentication[15] -ne 14046 -or
    $taskManifest.handlers.authentication[16] -ne 32016 -or
    $taskManifest.handlers.authentication[17] -ne 30002 -or
    $taskManifest.handlers.authentication[18] -ne 30008 -or
    $taskManifest.handlers.authentication[19] -ne 30020 -or
    $taskManifest.handlers.authentication[20] -ne 30014 -or
    $taskManifest.handlers.authentication[21] -ne 30022 -or
    $taskManifest.handlers.authentication[22] -ne 14106 -or
    $taskManifest.handlers.authentication[23] -ne 14108 -or
    $taskManifest.handlers.authentication[24] -ne 12002 -or
    $taskManifest.handlers.authentication[25] -ne 14104 -or
    $taskManifest.handlers.authentication[26] -ne 73020 -or
    $taskManifest.handlers.authentication[27] -ne 73016 -or
    $taskManifest.handlers.authentication[28] -ne 11010 -or
    $taskManifest.handlers.authentication[29] -ne 34024 -or
    $taskManifest.handlers.authentication[30] -ne 73012 -or
    $taskManifest.handlers.authentication[31] -ne 73014 -or
    $taskManifest.handlers.authentication[32] -ne 14100 -or
    $taskManifest.handlers.authentication[33] -ne 52004 -or
    $taskManifest.handlers.authentication[34] -ne 52014 -or
    $taskManifest.handlers.authentication[35] -ne 71106 -or
    $taskManifest.handlers.authentication[36] -ne 71108 -or
    $taskManifest.handlers.authentication[37] -ne 71114 -or
    $taskManifest.handlers.authentication[38] -ne 28010 -or
    $taskManifest.handlers.authentication[39] -ne 28014 -or
    $taskManifest.handlers.authentication[40] -ne 28016 -or
    $taskManifest.handlers.authentication[41] -ne 12046 -or
    $taskManifest.handlers.authentication[42] -ne 15016 -or
    $taskManifest.handlers.authentication[43] -ne 17012 -or
    $taskManifest.handlers.authentication[44] -ne 67012 -or
    $taskManifest.handlers.authentication[45] -ne 20012 -or
    $taskManifest.handlers.authentication[46] -ne 30004 -or
    $taskManifest.handlers.authentication[47] -ne 14036 -or
    $taskManifest.handlers.authentication[48] -ne 46018 -or
    $taskManifest.handlers.authentication[49] -ne 14030 -or
    $taskManifest.handlers.authentication[50] -ne 14044 -or
    $taskManifest.handlers.authentication[51] -ne 34030 -or
    $taskManifest.handlers.authentication[52] -ne 34032 -or
    $taskManifest.handlers.authentication[53] -ne 34036 -or
    $taskManifest.handlers.authentication[54] -ne 12112 -or
    $taskManifest.handlers.authentication[55] -ne 14014 -or
    $taskManifest.handlers.authentication[56] -ne 46016 -or
    $taskManifest.handlers.authentication[57] -ne 34034 -or
    $taskManifest.handlers.authentication[58] -ne 14120 -or
    $taskManifest.handlers.authentication[59] -ne 13012 -or
    $taskManifest.handlers.authentication[60] -ne 13014 -or
    $taskManifest.handlers.authentication[61] -ne 13016 -or
    $taskManifest.handlers.authentication[62] -ne 13022 -or
    $taskManifest.handlers.authentication[63] -ne 13058 -or
    $taskManifest.handlers.authentication[64] -ne 46012 -or
    $taskManifest.handlers.authentication[65] -ne 46014 -or
    $taskManifest.handlers.authentication[66] -ne 46020 -or
    $taskManifest.handlers.authentication[67] -ne 46034 -or
    $taskManifest.handlers.authentication[68] -ne 67002 -or
    $taskManifest.handlers.authentication[69] -ne 67004 -or
    $taskManifest.handlers.authentication[70] -ne 67006 -or
    $taskManifest.handlers.authentication[71] -ne 67008 -or
    $taskManifest.handlers.authentication[72] -ne 67010 -or
    $taskManifest.handlers.authentication[73] -ne 13028 -or
    $taskManifest.handlers.authentication[74] -ne 13030 -or
    $taskManifest.handlers.authentication[75] -ne 13032 -or
    $taskManifest.handlers.authentication[76] -ne 13034 -or
    $taskManifest.handlers.authentication[77] -ne 13044 -or
    $taskManifest.handlers.authentication[78] -ne 13046 -or
    $taskManifest.handlers.authentication[79] -ne 13052 -or
    $taskManifest.handlers.authentication[80] -ne 13060 -or
    $taskManifest.handlers.authentication[81] -ne 50002 -or
    $taskManifest.handlers.authentication[82] -ne 50018 -or
    $taskManifest.handlers.authentication[83] -ne 14026 -or
    $taskManifest.handlers.authentication[84] -ne 14028 -or
    $taskManifest.handlers.authentication[85] -ne 14038 -or
    $taskManifest.handlers.authentication[86] -ne 14040 -or
    $taskManifest.handlers.authentication[87] -ne 50008 -or
    $taskManifest.handlers.authentication[88] -ne 50010 -or
    $taskManifest.handlers.authentication[89] -ne 50012 -or
    $taskManifest.handlers.authentication[90] -ne 13026 -or
    $taskManifest.handlers.authentication[91] -ne 13036 -or
    $taskManifest.handlers.authentication[92] -ne 13038 -or
    $taskManifest.handlers.authentication[93] -ne 13040 -or
    $taskManifest.handlers.authentication[94] -ne 63002 -or
    $taskManifest.handlers.authentication[95] -ne 63010 -or
    $taskManifest.handlers.authentication[96] -ne 43002 -or
    $taskManifest.handlers.authentication[97] -ne 43004 -or
    $taskManifest.handlers.authentication[98] -ne 35014 -or
    $taskManifest.handlers.authentication[99] -ne 54030 -or
    $taskManifest.handlers.authentication[100] -ne 54032 -or
    $taskManifest.handlers.authentication[101] -ne 54300 -or
    $taskManifest.handlers.authentication[102] -ne 54034 -or
    $taskManifest.handlers.authentication[103] -ne 17018 -or
    $taskManifest.handlers.authentication[104] -ne 24014 -or
    $taskManifest.handlers.authentication[105] -ne 13054 -or
    $taskManifest.handlers.authentication[106] -ne 54038 -or
    $taskManifest.handlers.authentication[107] -ne 15024 -or
    $taskManifest.handlers.authentication[108] -ne 19030 -or
    $taskManifest.handlers.authentication[109] -ne 32042 -or
    $taskManifest.handlers.authentication[110] -ne 56002 -or
    $taskManifest.handlers.authentication[111] -ne 44016 -or
    $taskManifest.handlers.authentication[112] -ne 44024 -or
    $taskManifest.handlers.authentication[113] -ne 42004 -or
    $taskManifest.handlers.authentication[114] -ne 42002 -or
    $taskManifest.handlers.authentication[115] -ne 69002 -or
    $taskManifest.handlers.authentication[116] -ne 32012 -or
    $taskManifest.handlers.authentication[117] -ne 32014 -or
    $taskManifest.handlers.authentication[118] -ne 32032 -or
    $taskManifest.handlers.authentication[119] -ne 32034 -or
    $taskManifest.handlers.authentication[120] -ne 32114 -or
    $taskManifest.handlers.authentication[121] -ne 32116 -or
    $taskManifest.handlers.authentication[122] -ne 32120 -or
    $taskManifest.handlers.authentication[123] -ne 32038 -or
    $taskManifest.handlers.authentication[124] -ne 32056 -or
    $taskManifest.handlers.authentication[125] -ne 19034 -or
    $taskManifest.handlers.authentication[126] -ne 91002 -or
    $taskManifest.handlers.authentication[127] -ne 91006 -or
    $taskManifest.handlers.authentication[128] -ne 91014 -or
    $taskManifest.handlers.authentication[129] -ne 91016 -or
    $taskManifest.handlers.authentication[130] -ne 16012 -or
    $taskManifest.handlers.authentication[131] -ne 16018 -or
    $taskManifest.handlers.authentication[132] -ne 53004 -or
    $taskManifest.handlers.authentication[133] -ne 53006 -or
    $taskManifest.handlers.authentication[134] -ne 45202 -or
    $taskManifest.handlers.authentication[135] -ne 45104 -or
    $taskManifest.handlers.authentication[136] -ne 45102 -or
    $taskManifest.handlers.authentication[137] -ne 45112 -or
    $taskManifest.handlers.authentication[138] -ne 20014 -or
    $taskManifest.handlers.authentication[139] -ne 20016 -or
    $taskManifest.handlers.authentication[140] -ne 45204 -or
    $taskManifest.handlers.authentication[141] -ne 45106 -or
    $taskManifest.handlers.authentication[142] -ne 44028 -or
    $taskManifest.handlers.authentication[143] -ne 44030 -or
    $taskManifest.handlers.authentication[144] -ne 18034 -or
    $taskManifest.handlers.authentication[145] -ne 16016 -or
    $taskManifest.handlers.authentication[146] -ne 16020 -or
    $taskManifest.handlers.authentication[147] -ne 14012 -or
    $taskManifest.handlers.authentication[148] -ne 30006 -or
    $taskManifest.handlers.authentication[149] -ne 50014 -or
    $taskManifest.handlers.authentication[150] -ne 13018 -or
    $taskManifest.handlers.authentication[151] -ne 14032 -or
    $taskManifest.handlers.authentication[152] -ne 73010 -or
    $taskManifest.handlers.authentication[153] -ne 14118 -or
    $taskManifest.handlers.authentication[154] -ne 46032 -or
    $taskManifest.handlers.authentication[155] -ne 14116 -or
    $taskManifest.handlers.authentication[156] -ne 46030 -or
    $taskManifest.handlers.authentication[157] -ne 20020 -or
    $taskManifest.handlers.authentication[158] -ne 15012 -or
    $taskManifest.handlers.authentication[159] -ne 14112 -or
    $taskManifest.handlers.authentication[160] -ne 14114 -or
    $taskManifest.handlers.authentication[161] -ne 15022 -or
    $taskManifest.handlers.authentication[162] -ne 58218 -or
    $taskManifest.handlers.authentication[163] -ne 52022 -or
    $taskManifest.handlers.authentication[164] -ne 58126 -or
    $taskManifest.handlers.authentication[165] -ne 58200 -or
    $taskManifest.handlers.authentication[166] -ne 88312 -or
    $taskManifest.handlers.authentication[167] -ne 30018 -or
    $taskManifest.handlers.authentication[168] -ne 17028 -or
    $taskManifest.handlers.authentication[169] -ne 17030 -or
    $taskManifest.handlers.authentication[170] -ne 34116 -or
    $taskManifest.handlers.authentication[171] -ne 13024 -or
    $taskManifest.handlers.authentication[172] -ne 34012 -or
    $taskManifest.handlers.authentication[173] -ne 34118 -or
    $taskManifest.handlers.authentication[174] -ne 71116 -or
    $taskManifest.handlers.authentication[175] -ne 44014 -or
    $taskManifest.handlers.authentication[176] -ne 44032 -or
    $taskManifest.handlers.authentication[177] -ne 15020 -or
    $taskManifest.handlers.authentication[178] -ne 73022 -or
    $taskManifest.handlers.authentication[179] -ne 52016 -or
    $taskManifest.handlers.authentication[180] -ne 52018 -or
    $taskManifest.handlers.authentication[181] -ne 73018 -or
    $taskManifest.handlers.authentication[182] -ne 59004 -or
    $taskManifest.handlers.authentication[183] -ne 60054 -or
    $taskManifest.handlers.authentication[184] -ne 68156 -or
    $taskManifest.handlers.authentication[185] -ne 14510 -or
    $taskManifest.handlers.authentication[186] -ne 58002 -or
    $taskManifest.handlers.authentication[187] -ne 58058 -or
    $taskManifest.handlers.authentication[188] -ne 63000 -or
    $taskManifest.handlers.authentication[189] -ne 58054 -or
    $taskManifest.handlers.authentication[190] -ne 12024 -or
    $taskManifest.handlers.authentication[191] -ne 58010 -or
    $taskManifest.handlers.authentication[192] -ne 58180 -or
    $taskManifest.handlers.authentication[193] -ne 58216 -or
    $taskManifest.handlers.authentication[194] -ne 58018 -or
    $taskManifest.handlers.authentication[195] -ne 58164 -or
    $taskManifest.handlers.authentication[196] -ne 58186 -or
    $taskManifest.handlers.authentication[197] -ne 58102 -or
    $taskManifest.handlers.authentication[198] -ne 12012 -or
    $taskManifest.handlers.authentication[199] -ne 58104 -or
    $taskManifest.handlers.authentication[200] -ne 58114 -or
    $taskManifest.handlers.authentication[201] -ne 58106 -or
    $taskManifest.handlers.authentication[202] -ne 58100 -or
    $taskManifest.handlers.authentication[203] -ne 58012 -or
    $taskManifest.handlers.authentication[204] -ne 58138 -or
    $taskManifest.handlers.battle_udp[0] -ne 100 -or
    $taskManifest.handlers.battle_udp[1] -ne 123 -or
    $taskManifest.handlers.battle_udp[2] -ne 130 -or
    $taskManifest.handlers.battle_udp[3] -ne 132 -or
    @($taskManifest.handlers.authentication | Where-Object { $_ -eq 10043 }).Count -ne 0 -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h06_local_voice_login') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_profile') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_gm') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_story_chat') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_hall_interaction') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_mail_catalog') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_item_use') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_polyhedron_redpoint') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_draw_queries') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_achievement_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_achievement') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_weekly_mode_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_weekly_modes') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_daily_shop_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_daily_shop') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_configured_shop_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_configured_shop') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_item_grant_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_item_grants') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_hero_star_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_hero_trial') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_hero_fragment_exchange') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_trust_exchange') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h06_local_authentication') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_initialization') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_progression') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_account_snapshot') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_local_initialization') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_daily_sign_rewards') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_continuous_rewards') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_settings_store') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_navigation') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_archive_texts') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_trust_gifts') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_role_transactions') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_favor_gifts') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_role_stories') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_role_collections') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_role_archive_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_task_rewards') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_local_resources') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_station_shop') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_character_growth') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_character_growth_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_passport') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_mail_attachments') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_client_guides') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_equipment') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_equipment_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_servants') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_servants_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_gear_rpc') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_chips') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_chips_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_astrolabe') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_astrolabe_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_mimir_plans') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_equipment_plans') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_formations') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_formations_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_battle_target') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_seizure_rewards') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_seizure_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_chapter_rewards') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_battle_preferences') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_resource_battles') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_resource_battle_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_resource_battle_rpc') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_captured_queries') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_captured_selections') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_draw_queries') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_achievement_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_achievement') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_weekly_mode_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_weekly_modes') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_daily_shop_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_daily_shop') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_configured_shop_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_configured_shop') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_item_grant_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_item_grants') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_hero_star_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_hero_trial') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_hero_fragment_exchange') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h07_trust_exchange') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_recharge_rewards') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_recharge_rewards_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_weekly_read_marks') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_diamond_exchange') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_relation_story_rewards') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_relation_story_reward_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_loading_preferences') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_combo_skill_upgrade') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_combo_skill_upgrade_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_newbie_level_rewards') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_newbie_level_reward_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_activity_point_rewards') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_activity_point_reward_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_skin_story_rewards') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_skin_story_reward_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_oath_story_reads') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_oath_story_read_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_idol_pve') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_idol_score') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_canteen_claim') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_canteen_claim_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_canteen_dispatch_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_normal_guides') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_normal_guides_rules') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_canteen_business') -or
    -not ($taskManifest.modules.PSObject.Properties.Name -ccontains 'v5_server.business.h08_canteen_business_rules')) {
    throw 'Initialization login manifest role, module or handler counts changed.'
}
$taskExpansionModuleNames = @(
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
    'v5_server.business.h08_canteen_business_rules'
)
foreach ($taskModuleName in $taskExpansionModuleNames) {
    $taskBadModuleManifest = Copy-TaskJsonValue $taskManifest
    $taskBadModuleManifest.modules.PSObject.Properties.Remove($taskModuleName)
    Assert-TaskRejected { Assert-TaskMixManifest $taskPlan $taskBadModuleManifest } ('module-missing-' + $taskModuleName)
    $taskBadModuleManifest = Copy-TaskJsonValue $taskManifest
    $taskBadModuleManifest.modules.PSObject.Properties[$taskModuleName].Value.path = 'D:\unexpected\wrong-module.py'
    Assert-TaskRejected { Assert-TaskMixManifest $taskPlan $taskBadModuleManifest } ('module-path-' + $taskModuleName)
    $taskBadModuleManifest = Copy-TaskJsonValue $taskManifest
    $taskBadModuleManifest.modules.PSObject.Properties[$taskModuleName].Value.sha256 = 'BAD'
    Assert-TaskRejected { Assert-TaskMixManifest $taskPlan $taskBadModuleManifest } ('module-hash-shape-' + $taskModuleName)
    $taskCaseCount += 3
}
foreach ($taskOfflineHandlerIndex in 157..171) {
    $taskOfflineHandler = $taskManifest.handlers.authentication[$taskOfflineHandlerIndex]
    $taskBadOfflineManifest = Copy-TaskJsonValue $taskManifest
    $taskBadOfflineManifest.handlers.authentication[$taskOfflineHandlerIndex] = $taskOfflineHandler + 1
    Assert-TaskRejected { Assert-TaskMixManifest $taskPlan $taskBadOfflineManifest } ('wrong-offline-handler-' + $taskOfflineHandler)
    $taskBadOfflineManifest = Copy-TaskJsonValue $taskManifest
    $taskBadOfflineManifest.handlers.authentication = @($taskBadOfflineManifest.handlers.authentication | Where-Object { $_ -ne $taskOfflineHandler })
    Assert-TaskRejected { Assert-TaskMixManifest $taskPlan $taskBadOfflineManifest } ('missing-offline-handler-' + $taskOfflineHandler)
    $taskCaseCount += 2
}
$taskCaseCount++
$taskVoiceArtifactBindings = @(
    @{Role='voice_package_list';Path=$taskVoicePackageListMasterPath;Hash=$taskPlan.voice_package_list_sha256},
    @{Role='voice_hash_ja';Path=$taskVoiceHashJaMasterPath;Hash=$taskPlan.voice_hash_ja_sha256},
    @{Role='voice_hash_zh';Path=$taskVoiceHashZhMasterPath;Hash=$taskPlan.voice_hash_zh_sha256}
)
foreach ($taskVoiceArtifactBinding in $taskVoiceArtifactBindings) {
    $taskVoiceArtifact = $taskManifest.artifacts.PSObject.Properties[$taskVoiceArtifactBinding.Role].Value
    if ($taskVoiceArtifact.path -cne $taskVoiceArtifactBinding.Path -or
        $taskVoiceArtifact.sha256 -cne $taskVoiceArtifactBinding.Hash) {
        throw ('Voice manifest role binding mismatch: ' + $taskVoiceArtifactBinding.Role)
    }
    $taskBadVoiceManifest = Copy-TaskJsonValue $taskManifest
    $taskBadVoiceManifest.artifacts.PSObject.Properties[$taskVoiceArtifactBinding.Role].Value.path = 'D:\unexpected\voice-resource.bytes'
    Assert-TaskRejected { Assert-TaskMixManifest $taskPlan $taskBadVoiceManifest } ('manifest-voice-path-' + $taskVoiceArtifactBinding.Role)
    $taskBadVoiceManifest = Copy-TaskJsonValue $taskManifest
    $taskBadVoiceManifest.artifacts.PSObject.Properties[$taskVoiceArtifactBinding.Role].Value.sha256 = '0' * 64
    Assert-TaskRejected { Assert-TaskMixManifest $taskPlan $taskBadVoiceManifest } ('manifest-voice-hash-' + $taskVoiceArtifactBinding.Role)
}
$taskInitializationArtifactBindings = @(
    @{Role='content_config';Path=$taskContentConfigMasterPath;Hash=$taskPlan.content_config_sha256},
    @{Role='seed';Path=$taskSeedMasterPath;Hash=$taskPlan.seed_sha256},
    @{Role='login_plan';Path=$taskLoginPlanMasterPath;Hash=$taskPlan.login_plan_sha256},
    @{Role='settings_store_config';Path=$taskSettingsStoreConfigMasterPath;Hash=$taskPlan.settings_store_config_sha256},
    @{Role='navigation_catalog';Path=$taskNavigationCatalogMasterPath;Hash=$taskPlan.navigation_catalog_sha256},
    @{Role='progression_catalog';Path=$taskProgressionCatalogMasterPath;Hash=$taskPlan.progression_catalog_sha256}
)
foreach ($taskArtifactBinding in $taskInitializationArtifactBindings) {
    $taskArtifact = $taskManifest.artifacts.PSObject.Properties[$taskArtifactBinding.Role].Value
    if ($taskArtifact.path -cne $taskArtifactBinding.Path -or $taskArtifact.sha256 -cne $taskArtifactBinding.Hash) {
        throw ('Initialization manifest role binding mismatch: ' + $taskArtifactBinding.Role)
    }
    foreach ($taskTamper in @('path','hash')) {
        $taskBadManifest = Copy-TaskJsonValue $taskManifest
        $taskBadArtifact = $taskBadManifest.artifacts.PSObject.Properties[$taskArtifactBinding.Role].Value
        if ($taskTamper -eq 'path') { $taskBadArtifact.path = 'D:\unexpected\initialization-artifact.json' }
        else { $taskBadArtifact.sha256 = '0' * 64 }
        Assert-TaskRejected { Assert-TaskMixManifest $taskPlan $taskBadManifest } ('manifest-init-' + $taskArtifactBinding.Role + '-' + $taskTamper)
        $taskCaseCount++
    }
}
$taskBadLegacyInitializationManifest = Copy-TaskJsonValue $taskManifest
$taskBadLegacyInitializationManifest.artifacts.content_config.path = Join-Path $taskConfigSourceRoot 'h07-content-config-v2.json'
Assert-TaskRejected {
    Assert-TaskMixManifest $taskPlan $taskBadLegacyInitializationManifest
} 'manifest-previous-v2-content-config-master-path'
$taskCaseCount++
$taskBadConfigPathManifest = Copy-TaskJsonValue $taskManifest
$taskBadConfigPathManifest.artifacts.sdk_probe_config.path = 'D:\unexpected\sdk-probe-config.json'
Assert-TaskRejected { Assert-TaskMixManifest $taskPlan $taskBadConfigPathManifest } 'manifest-config-path'
$taskBadConfigHashManifest = Copy-TaskJsonValue $taskManifest
$taskBadConfigHashManifest.artifacts.sdk_probe_config.sha256 = 'BAD'
Assert-TaskRejected { Assert-TaskMixManifest $taskPlan $taskBadConfigHashManifest } 'manifest-config-hash'
$taskVoiceStaticFunction = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Assert-TaskVoiceResourceCopies'
}, $true))[0]
$taskVoiceStaticText = $taskVoiceStaticFunction.Body.Extent.Text
foreach ($taskVoicePathName in @('$taskVoicePackageListPath','$taskVoiceHashJaPath','$taskVoiceHashZhPath')) {
    if ($taskVoiceStaticText -notmatch [regex]::Escape('Read-TaskBoundedBytes ' + $taskVoicePathName)) {
        throw ('Voice Lab copy must use its fixed bounded path: ' + $taskVoicePathName)
    }
}
if ($taskVoiceStaticText.Contains('$taskVoicePackageListMasterPath') -or
    $taskVoiceStaticText.Contains('$taskVoiceHashJaMasterPath') -or
    $taskVoiceStaticText.Contains('$taskVoiceHashZhMasterPath')) {
    throw 'Child voice copy verification must not read private QA masters.'
}
$taskStaticBindingsAst = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Assert-TaskMixStaticBindings'
}, $true))[0]
if (-not $taskStaticBindingsAst.Body.Extent.Text.Contains('if ($taskConfigHash -cne $taskManifest.artifacts.sdk_probe_config.sha256)') -or
    -not $taskStaticBindingsAst.Body.Extent.Text.Contains('Read-TaskBoundedBytes $taskConfigPath $taskMaximumConfigBytes')) {
    throw 'Child static preflight must hash the bounded SDK config copy against its exact manifest declaration.'
}
if (-not $taskStaticBindingsAst.Body.Extent.Text.Contains('$taskCloneInputRoot = $taskClientRoot') -or
    $taskStaticBindingsAst.Body.Extent.Text.Contains('D:\AetherGazerStarter\AetherGazer') -or
    -not $taskStaticBindingsAst.Body.Extent.Text.Contains('Protected isolated clone game input changed.')) {
    throw 'Protected client input preflight must depend only on the frozen clone.'
}
$taskCaseCount++
$taskSeedReference = [pscustomobject]@{seed_id=$taskMixSeedId}
$taskIdentityArtifact = $taskManifest.artifacts.local_mix_identity
if (-not (Assert-TaskMixIdentityBinding $taskPlan $taskIdentityArtifact $taskSeedReference $taskValidatedMixIdentity ('4' * 64))) {
    throw 'Valid Mix identity manifest, copy and seed binding was not accepted.'
}
$taskCaseCount++
foreach ($taskCase in @('wrong-copy-hash','wrong-manifest-hash','wrong-master-path','foreign-seed-id')) {
    $taskBadIdentityArtifact = Copy-TaskJsonValue $taskIdentityArtifact
    $taskBadSeedReference = Copy-TaskJsonValue $taskSeedReference
    $taskBadCopyHash = '4' * 64
    switch ($taskCase) {
        'wrong-copy-hash' { $taskBadCopyHash = '6' * 64 }
        'wrong-manifest-hash' { $taskBadIdentityArtifact.sha256 = '0' * 64 }
        'wrong-master-path' { $taskBadIdentityArtifact.path = 'D:\unexpected\local-mix-identity-v2.json' }
        'foreign-seed-id' { $taskBadSeedReference.seed_id = '28a9039f-44a3-4fa6-96e1-e116b20f83c1' }
    }
    Assert-TaskRejected {
        Assert-TaskMixIdentityBinding $taskPlan $taskBadIdentityArtifact $taskBadSeedReference $taskValidatedMixIdentity $taskBadCopyHash
    } ('mix-identity-binding-' + $taskCase)
    $taskCaseCount++
}
foreach ($taskCase in @('wrong-phase','wrong-entry','legacy-v1','sdk-phase','authentication-phase','hall-phase',
    'missing-enabled','extra-enabled','reordered-enabled','wrong-disabled','future-enabled','wrong-listener-address','wrong-listener-port',
    'extra-listener','missing-battle-listener','wrong-battle-capability','wrong-battle-address','wrong-battle-port','duplicate-battle-port',
    'missing-battle-handlers','wrong-battle-handler','extra-battle-handler','changed-handler','wrong-final-handler','wrong-policy-handler','extra-handler','missing-role','extra-role',
    'missing-content-config-role','missing-seed-role','missing-login-plan-role','missing-settings-store-config-role','missing-navigation-catalog-role',
    'missing-progression-catalog-role',
    'missing-content-config-artifact','missing-seed-artifact','missing-login-plan-artifact','missing-settings-store-config-artifact','missing-navigation-catalog-artifact','missing-progression-catalog-artifact',
    'progression-catalog-path','progression-catalog-hash',
    'config-path','response-path','old-response-path','response-hash','seed-path','seed-hash','mix-identity-path','mix-identity-hash',
    'module-path','module-hash','mix-module-path','mix-module-hash','model-module-path','model-module-hash',
    'token-dependency-path','module-extra','module-missing','session-path','session-hash','schema-path','schema-hash',
    'wrong-gateway-port','wrong-authentication-port','wrong-gateway-handler','wrong-authentication-handler',
    'wrong-gateway-heartbeat',
    'wrong-authentication-response-handler','missing-authentication-handler','missing-home-background-handler',
    'wrong-home-background-handler','wrong-authentication-handler-order','extra-authentication-handler','missing-handler-14042','wrong-handler-14042',
    'missing-handler-14102','wrong-handler-14102','missing-handler-32044','wrong-handler-32044',
    'missing-handler-14046','wrong-handler-14046','missing-handler-32016','wrong-handler-32016',
    'missing-initialization-background-handler','wrong-initialization-background-handler',
    'wrong-initialization-handler-order','extra-initialization-handler',
    'missing-handler-14034','wrong-handler-14034','missing-handler-32132','wrong-handler-32132',
    'missing-handler-19036','wrong-handler-19036','missing-handler-27012','wrong-handler-27012',
    'missing-handler-38014','wrong-handler-38014','missing-handler-38016','wrong-handler-38016',
    'missing-handler-32054','wrong-handler-32054',
    'missing-handler-54034','wrong-handler-54034','missing-handler-17018','wrong-handler-17018',
    'missing-handler-24014','wrong-handler-24014','missing-handler-13054','wrong-handler-13054',
    'missing-handler-54038','wrong-handler-54038','missing-handler-15024','wrong-handler-15024',
    'missing-handler-19030','wrong-handler-19030','missing-handler-32042','wrong-handler-32042',
    'missing-handler-56002','wrong-handler-56002',
    'missing-handler-44016','wrong-handler-44016','missing-handler-44024','wrong-handler-44024',
    'missing-handler-42004','wrong-handler-42004','missing-handler-42002','wrong-handler-42002','missing-handler-69002','wrong-handler-69002',
    'missing-handler-32012','wrong-handler-32012','missing-handler-32014','wrong-handler-32014',
    'missing-handler-32032','wrong-handler-32032','missing-handler-32034','wrong-handler-32034',
    'missing-handler-32114','wrong-handler-32114','missing-handler-32116','wrong-handler-32116',
    'missing-handler-32120','wrong-handler-32120',
    'wrong-captured-selection-handler-order',
    'missing-handler-30002','wrong-handler-30002','missing-handler-30008','wrong-handler-30008',
    'missing-handler-30020','wrong-handler-30020','missing-handler-30014','wrong-handler-30014',
    'missing-handler-30022','wrong-handler-30022','missing-handler-14106','wrong-handler-14106',
    'missing-handler-14108','wrong-handler-14108',
    'missing-handler-12002','wrong-handler-12002','missing-handler-14104','wrong-handler-14104',
    'missing-handler-73020','wrong-handler-73020','missing-handler-73016','wrong-handler-73016',
    'missing-handler-11010','wrong-handler-11010','missing-handler-34024','wrong-handler-34024',
    'missing-handler-73012','wrong-handler-73012','missing-handler-73014','wrong-handler-73014',
    'missing-handler-14100','wrong-handler-14100','missing-handler-52004','wrong-handler-52004',
    'missing-handler-52014','wrong-handler-52014','missing-handler-71106','wrong-handler-71106',
    'missing-handler-71108','wrong-handler-71108','missing-handler-71114','wrong-handler-71114',
    'missing-handler-28010','wrong-handler-28010',
    'missing-handler-28014','wrong-handler-28014','missing-handler-28016','wrong-handler-28016',
    'missing-handler-12046','wrong-handler-12046',
    'missing-handler-15016','wrong-handler-15016',
    'missing-handler-17012','wrong-handler-17012',
    'missing-handler-67012','wrong-handler-67012','missing-handler-20012','wrong-handler-20012',
    'missing-handler-30004','wrong-handler-30004','missing-handler-14036','wrong-handler-14036',
    'missing-handler-46018','wrong-handler-46018','missing-handler-14030','wrong-handler-14030',
    'missing-handler-14044','wrong-handler-14044','missing-handler-34030','wrong-handler-34030',
    'missing-handler-34032','wrong-handler-34032','missing-handler-34036','wrong-handler-34036',
    'missing-handler-12112','wrong-handler-12112','missing-handler-14014','wrong-handler-14014',
    'missing-handler-46016','wrong-handler-46016','missing-handler-34034','wrong-handler-34034',
    'missing-handler-14120','wrong-handler-14120','missing-handler-13060','wrong-handler-13060',
    'missing-chip-handler','wrong-chip-handler','missing-chip-install-handler','wrong-chip-install-handler',
    'client-guides-module-path','client-guides-module-hash','client-guides-module-missing',
    'gear-rpc-module-path','gear-rpc-module-hash','gear-rpc-module-missing',
    'chips-module-path','chips-module-hash','chips-module-missing','chips-module-path-missing','chips-module-hash-missing',
    'chips-rules-module-path','chips-rules-module-hash','chips-rules-module-missing','chips-rules-module-path-missing','chips-rules-module-hash-missing',
    'story-rules-module-path','story-rules-module-hash','story-rules-module-missing',
    'story-replay-module-path','story-replay-module-hash','story-replay-module-missing',
    'prologue-rules-module-path','prologue-rules-module-hash','prologue-rules-module-missing',
    'expired-materials-module-path','expired-materials-module-hash','expired-materials-module-missing',
    'chapter-rewards-module-path','chapter-rewards-module-hash','chapter-rewards-module-missing',
    'battle-preferences-module-path','battle-preferences-module-hash','battle-preferences-module-missing',
    'resource-battles-module-path','resource-battles-module-hash','resource-battles-module-missing',
    'resource-battle-rules-module-path','resource-battle-rules-module-hash','resource-battle-rules-module-missing',
    'resource-battle-rpc-module-path','resource-battle-rpc-module-hash','resource-battle-rpc-module-missing',
    'captured-queries-module-path','captured-queries-module-hash','captured-queries-module-missing',
    'captured-selections-module-path','captured-selections-module-hash','captured-selections-module-missing',
    'equip-battle-rules-module-path','equip-battle-rules-module-hash','equip-battle-rules-module-missing',
    'equip-battles-module-path','equip-battles-module-hash','equip-battles-module-missing',
    'joint-rotation-module-path','joint-rotation-module-hash','joint-rotation-module-missing',
    'profile-module-path','profile-module-hash','profile-module-missing',
    'gm-module-path','gm-module-hash','gm-module-missing',
    'story-chat-module-path','story-chat-module-hash','story-chat-module-missing',
    'mail-catalog-module-path','mail-catalog-module-hash','mail-catalog-module-missing',
    'item-use-module-path','item-use-module-hash','item-use-module-missing','item-use-module-path-missing','item-use-module-hash-missing',
    'hall-interaction-module-path','hall-interaction-module-hash','hall-interaction-module-missing',
    'idol-pve-module-path','idol-pve-module-hash','idol-pve-module-missing',
    'idol-score-module-path','idol-score-module-hash','idol-score-module-missing',
    'canteen-claim-module-path','canteen-claim-module-hash','canteen-claim-module-missing',
    'canteen-claim-rules-module-path','canteen-claim-rules-module-hash','canteen-claim-rules-module-missing',
    'missing-handler-32038','wrong-handler-32038',
    'missing-handler-32056','wrong-handler-32056',
    'missing-handler-19034','wrong-handler-19034',
    'missing-handler-91002','wrong-handler-91002',
    'missing-handler-91006','wrong-handler-91006',
    'missing-handler-91014','wrong-handler-91014',
    'missing-handler-91016','wrong-handler-91016',
    'missing-handler-16012','wrong-handler-16012',
    'missing-handler-16018','wrong-handler-16018',
    'missing-handler-53004','wrong-handler-53004',
    'missing-handler-53006','wrong-handler-53006',
    'missing-handler-45202','wrong-handler-45202',
    'missing-handler-45104','wrong-handler-45104',
    'missing-handler-45102','wrong-handler-45102',
    'missing-handler-45112','wrong-handler-45112',
    'missing-handler-20014','wrong-handler-20014',
    'missing-handler-20016','wrong-handler-20016',
    'missing-handler-45204','wrong-handler-45204',
    'missing-handler-45106','wrong-handler-45106',
    'missing-handler-44028','wrong-handler-44028','missing-handler-44030','wrong-handler-44030',
    'missing-handler-18034','wrong-handler-18034',
    'missing-handler-16016','wrong-handler-16016','missing-handler-16020','wrong-handler-16020',
    'missing-handler-14012','wrong-handler-14012','missing-handler-30006','wrong-handler-30006',
    'missing-handler-50014','wrong-handler-50014','missing-handler-13018','wrong-handler-13018',
    'missing-handler-14032','wrong-handler-14032',
    'missing-handler-73010','wrong-handler-73010',
    'missing-handler-14118','wrong-handler-14118',
    'missing-handler-46032','wrong-handler-46032',
    'missing-handler-14116','wrong-handler-14116',
    'missing-handler-46030','wrong-handler-46030',
    'missing-handler-58018','wrong-handler-58018',
    'missing-handler-58164','wrong-handler-58164',
    'missing-handler-58186','wrong-handler-58186',
    'legacy-147-authentication-handlers',
    'legacy-140-authentication-handlers','legacy-142-authentication-handlers',
    'duplicate-business-expansion-handler','wrong-business-expansion-handler-order',
    'authentication-module-path','authentication-module-hash','authentication-module-missing',
    'daily-sign-module-path','daily-sign-module-hash','daily-sign-module-missing',
    'continuous-rewards-module-path','continuous-rewards-module-hash','continuous-rewards-module-missing',
    'settings-store-module-path','settings-store-module-hash','settings-store-module-missing',
    'voice-module-path','voice-module-hash','voice-module-missing',
    'initialization-module-path','initialization-module-hash','initialization-module-missing',
    'account-snapshot-module-path','account-snapshot-module-hash','account-snapshot-module-missing',
    'navigation-module-path','navigation-module-hash','navigation-module-missing',
    'archive-texts-module-missing',
    'trust-gifts-module-path','trust-gifts-module-hash','trust-gifts-module-missing',
    'role-transactions-module-path','role-transactions-module-hash','role-transactions-module-missing',
    'favor-gifts-module-path','favor-gifts-module-hash','favor-gifts-module-missing',
    'role-stories-module-path','role-stories-module-hash','role-stories-module-missing',
    'role-collections-module-path','role-collections-module-hash','role-collections-module-missing',
    'role-archive-rules-module-path','role-archive-rules-module-hash','role-archive-rules-module-missing',
    'task-rewards-module-path','task-rewards-module-hash','task-rewards-module-missing',
    'local-resources-module-path','local-resources-module-hash','local-resources-module-missing',
    'station-shop-module-path','station-shop-module-hash','station-shop-module-missing',
    'station-module-path','station-module-hash','station-module-missing',
    'station-rules-module-path','station-rules-module-hash','station-rules-module-missing',
    'equipment-enchant-module-path','equipment-enchant-module-hash','equipment-enchant-module-missing',
    'equipment-enchant-rules-module-path','equipment-enchant-rules-module-hash','equipment-enchant-rules-module-missing',
    'progression-module-path','progression-module-hash','progression-module-missing',
    'runtime-file-hash','environment-mismatch','bootstrap-path','h06-module-path','extra-root','extra-artifact-key')) {
    $taskBadManifest = Copy-TaskJsonValue $taskManifest
    switch ($taskCase) {
        'wrong-phase' { $taskBadManifest.phase = 'gateway' }
        'wrong-entry' { $taskBadManifest.entry = 'v5_server.business.h05_tls_token_login' }
        'legacy-v1' { $taskBadManifest.format_version = 1 }
        'sdk-phase' { $taskBadManifest.phase = 'sdk' }
        'authentication-phase' { $taskBadManifest.phase = 'authentication' }
        'hall-phase' { $taskBadManifest.phase = 'hall' }
        'missing-enabled' { $taskBadManifest.PSObject.Properties.Remove('enabled_phases') }
        'extra-enabled' { $taskBadManifest.enabled_phases += 'hall' }
        'reordered-enabled' { $taskBadManifest.enabled_phases = @('sdk','authentication','gateway','initialization') }
        'wrong-disabled' { $taskBadManifest.disabled_phases = @('authentication') }
        'future-enabled' { $taskBadManifest.disabled_phases = @('initialization') }
        'wrong-listener-address' { $taskBadManifest.listeners[0].address = '0.0.0.0' }
        'wrong-listener-port' { $taskBadManifest.listeners[0].port = 18000 }
        'extra-listener' { $taskBadManifest.listeners += [pscustomobject]@{capability='gateway';address='127.0.0.1';port=18184} }
        'missing-battle-listener' { $taskBadManifest.listeners = @($taskBadManifest.listeners | Select-Object -First 3) }
        'wrong-battle-capability' { $taskBadManifest.listeners[3].capability = 'authentication' }
        'wrong-battle-address' { $taskBadManifest.listeners[3].address = '0.0.0.0' }
        'wrong-battle-port' { $taskBadManifest.listeners[3].port = 65536 }
        'duplicate-battle-port' { $taskBadManifest.listeners[3].port = $taskBadManifest.listeners[2].port }
        'missing-battle-handlers' { $taskBadManifest.handlers.PSObject.Properties.Remove('battle_udp') }
        'wrong-battle-handler' { $taskBadManifest.handlers.battle_udp[3] = 133 }
        'extra-battle-handler' { $taskBadManifest.handlers.battle_udp += 140 }
        'changed-handler' { $taskBadManifest.handlers.sdk[6] = 'GET https://open.ys4fun.com/sdk-api/pass/user/loginByToken' }
        'wrong-final-handler' { $taskBadManifest.handlers.sdk[10] = 'OBSERVE GET https://prod-api-activity.ys4fun.com/skzy-activity/gateway/get?action=server&version=307' }
        'wrong-policy-handler' { $taskBadManifest.handlers.sdk[9] = 'GET https://open.ys4fun.com/sdk-api/pass/syscfg/getIndulgeLimitCfgInfo' }
        'extra-handler' { $taskBadManifest.handlers.sdk += 'GET https://example.invalid/' }
        'missing-role' { $taskBadManifest.required_roles = @($taskBadManifest.required_roles | Select-Object -Skip 1) }
        'extra-role' { $taskBadManifest.required_roles += 'unexpected' }
        'missing-content-config-role' { $taskBadManifest.required_roles = @($taskBadManifest.required_roles | Where-Object { $_ -cne 'content_config' }) }
        'missing-seed-role' { $taskBadManifest.required_roles = @($taskBadManifest.required_roles | Where-Object { $_ -cne 'seed' }) }
        'missing-login-plan-role' { $taskBadManifest.required_roles = @($taskBadManifest.required_roles | Where-Object { $_ -cne 'login_plan' }) }
        'missing-settings-store-config-role' { $taskBadManifest.required_roles = @($taskBadManifest.required_roles | Where-Object { $_ -cne 'settings_store_config' }) }
        'missing-navigation-catalog-role' { $taskBadManifest.required_roles = @($taskBadManifest.required_roles | Where-Object { $_ -cne 'navigation_catalog' }) }
        'missing-progression-catalog-role' { $taskBadManifest.required_roles = @($taskBadManifest.required_roles | Where-Object { $_ -cne 'progression_catalog' }) }
        'missing-content-config-artifact' { $taskBadManifest.artifacts.PSObject.Properties.Remove('content_config') }
        'missing-seed-artifact' { $taskBadManifest.artifacts.PSObject.Properties.Remove('seed') }
        'missing-login-plan-artifact' { $taskBadManifest.artifacts.PSObject.Properties.Remove('login_plan') }
        'missing-settings-store-config-artifact' { $taskBadManifest.artifacts.PSObject.Properties.Remove('settings_store_config') }
        'missing-navigation-catalog-artifact' { $taskBadManifest.artifacts.PSObject.Properties.Remove('navigation_catalog') }
        'missing-progression-catalog-artifact' { $taskBadManifest.artifacts.PSObject.Properties.Remove('progression_catalog') }
        'progression-catalog-path' { $taskBadManifest.artifacts.progression_catalog.path = 'D:\unexpected\h07-progression-catalog-v1.json' }
        'progression-catalog-hash' { $taskBadManifest.artifacts.progression_catalog.sha256 = '0' * 64 }
        'config-path' { $taskBadManifest.artifacts.sdk_probe_config.path = 'D:\unexpected\sdk-probe-config.json' }
        'response-path' { $taskBadManifest.artifacts.sdk_token_response.path = 'D:\unexpected\token-response.json' }
        'old-response-path' { $taskBadManifest.artifacts.sdk_token_response.path = Join-Path $taskConfigSourceRoot 'token-response.json' }
        'response-hash' { $taskBadManifest.artifacts.sdk_token_response.sha256 = '0' * 64 }
        'seed-path' { $taskBadManifest.artifacts.local_sdk_cache_seed.path = 'D:\unexpected\local-sdk-cache-seed.json' }
        'seed-hash' { $taskBadManifest.artifacts.local_sdk_cache_seed.sha256 = '0' * 64 }
        'mix-identity-path' { $taskBadManifest.artifacts.local_mix_identity.path = 'D:\unexpected\local-mix-identity-v2.json' }
        'mix-identity-hash' { $taskBadManifest.artifacts.local_mix_identity.sha256 = '0' * 64 }
        'session-path' { $taskBadManifest.artifacts.local_session_config.path = 'D:\unexpected\local-initialization-session.json' }
        'session-hash' { $taskBadManifest.artifacts.local_session_config.sha256 = '0' * 64 }
        'schema-path' { $taskBadManifest.artifacts.schema.path = 'D:\unexpected\schema.json' }
        'schema-hash' { $taskBadManifest.artifacts.schema.sha256 = '0' * 64 }
        'wrong-gateway-port' { $taskBadManifest.listeners[1].port = 18183 }
        'wrong-authentication-port' { $taskBadManifest.listeners[2].port = 10042 }
        'wrong-gateway-handler' { $taskBadManifest.handlers.gateway[0] = 10042 }
        'wrong-gateway-heartbeat' { $taskBadManifest.handlers.gateway[1] = 10051 }
        'wrong-authentication-handler' { $taskBadManifest.handlers.authentication[0] = 10043 }
        'wrong-authentication-response-handler' { $taskBadManifest.handlers.authentication[1] = 10042 }
        'missing-authentication-handler' { $taskBadManifest.handlers.authentication = @(10042) }
        'missing-home-background-handler' { $taskBadManifest.handlers.authentication = @(10042,10200,10050) }
        'wrong-home-background-handler' { $taskBadManifest.handlers.authentication[3] = 32109 }
        'wrong-authentication-handler-order' { $taskBadManifest.handlers.authentication = @(10042,10050,10200,32108) }
        'extra-authentication-handler' { $taskBadManifest.handlers.authentication += 12027 }
        'missing-initialization-background-handler' { $taskBadManifest.handlers.authentication = @(10042,10200,10050,32108) }
        'wrong-initialization-background-handler' { $taskBadManifest.handlers.authentication[4] = 12027 }
        'wrong-initialization-handler-order' { $taskBadManifest.handlers.authentication = @(10042,10200,10050,12026,32108,14034,32132,19036,27012,38014,38016,32054) }
        'extra-initialization-handler' { $taskBadManifest.handlers.authentication += 12027 }
        'missing-handler-54034' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 54034 }) }
        'wrong-handler-54034' { $taskBadManifest.handlers.authentication[102] = 54035 }
        'missing-handler-17018' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 17018 }) }
        'wrong-handler-17018' { $taskBadManifest.handlers.authentication[103] = 17019 }
        'missing-handler-24014' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 24014 }) }
        'wrong-handler-24014' { $taskBadManifest.handlers.authentication[104] = 24015 }
        'missing-handler-13054' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 13054 }) }
        'wrong-handler-13054' { $taskBadManifest.handlers.authentication[105] = 13055 }
        'missing-handler-54038' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 54038 }) }
        'wrong-handler-54038' { $taskBadManifest.handlers.authentication[106] = 54039 }
        'missing-handler-15024' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 15024 }) }
        'wrong-handler-15024' { $taskBadManifest.handlers.authentication[107] = 15025 }
        'missing-handler-19030' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 19030 }) }
        'wrong-handler-19030' { $taskBadManifest.handlers.authentication[108] = 19031 }
        'missing-handler-32042' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 32042 }) }
        'wrong-handler-32042' { $taskBadManifest.handlers.authentication[109] = 32043 }
        'missing-handler-56002' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 56002 }) }
        'wrong-handler-56002' { $taskBadManifest.handlers.authentication[110] = 56003 }
        'missing-handler-44016' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 44016 }) }
        'wrong-handler-44016' { $taskBadManifest.handlers.authentication[111] = 44017 }
        'missing-handler-44024' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 44024 }) }
        'wrong-handler-44024' { $taskBadManifest.handlers.authentication[112] = 44025 }
        'missing-handler-42004' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 42004 }) }
        'wrong-handler-42004' { $taskBadManifest.handlers.authentication[113] = 42005 }
        'missing-handler-42002' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 42002 }) }
        'wrong-handler-42002' { $taskBadManifest.handlers.authentication[114] = 42003 }
        'missing-handler-69002' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 69002 }) }
        'wrong-handler-69002' { $taskBadManifest.handlers.authentication[115] = 69003 }
        'missing-handler-32012' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 32012 }) }
        'wrong-handler-32012' { $taskBadManifest.handlers.authentication[116] = 32013 }
        'missing-handler-32014' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 32014 }) }
        'wrong-handler-32014' { $taskBadManifest.handlers.authentication[117] = 32015 }
        'missing-handler-32032' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 32032 }) }
        'wrong-handler-32032' { $taskBadManifest.handlers.authentication[118] = 32033 }
        'missing-handler-32034' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 32034 }) }
        'wrong-handler-32034' { $taskBadManifest.handlers.authentication[119] = 32035 }
        'missing-handler-32114' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 32114 }) }
        'wrong-handler-32114' { $taskBadManifest.handlers.authentication[120] = 32115 }
        'missing-handler-32116' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 32116 }) }
        'wrong-handler-32116' { $taskBadManifest.handlers.authentication[121] = 32117 }
        'missing-handler-32120' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 32120 }) }
        'wrong-handler-32120' { $taskBadManifest.handlers.authentication[122] = 32121 }
        'missing-handler-32038' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 32038 }) }
        'wrong-handler-32038' { $taskBadManifest.handlers.authentication[123] = 32039 }
        'missing-handler-32056' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 32056 }) }
        'wrong-handler-32056' { $taskBadManifest.handlers.authentication[124] = 32057 }
        'missing-handler-19034' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 19034 }) }
        'wrong-handler-19034' { $taskBadManifest.handlers.authentication[125] = 19035 }
        'missing-handler-91002' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 91002 }) }
        'wrong-handler-91002' { $taskBadManifest.handlers.authentication[126] = 91003 }
        'missing-handler-91006' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 91006 }) }
        'wrong-handler-91006' { $taskBadManifest.handlers.authentication[127] = 91007 }
        'missing-handler-91014' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 91014 }) }
        'wrong-handler-91014' { $taskBadManifest.handlers.authentication[128] = 91015 }
        'missing-handler-91016' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 91016 }) }
        'wrong-handler-91016' { $taskBadManifest.handlers.authentication[129] = 91017 }
        'missing-handler-16012' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 16012 }) }
        'wrong-handler-16012' { $taskBadManifest.handlers.authentication[130] = 16013 }
        'missing-handler-16018' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 16018 }) }
        'wrong-handler-16018' { $taskBadManifest.handlers.authentication[131] = 16019 }
        'missing-handler-53004' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 53004 }) }
        'wrong-handler-53004' { $taskBadManifest.handlers.authentication[132] = 53005 }
        'missing-handler-53006' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 53006 }) }
        'wrong-handler-53006' { $taskBadManifest.handlers.authentication[133] = 53007 }
        'missing-handler-45202' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 45202 }) }
        'wrong-handler-45202' { $taskBadManifest.handlers.authentication[134] = 45203 }
        'missing-handler-45104' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 45104 }) }
        'wrong-handler-45104' { $taskBadManifest.handlers.authentication[135] = 45105 }
        'missing-handler-45102' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 45102 }) }
        'wrong-handler-45102' { $taskBadManifest.handlers.authentication[136] = 45103 }
        'missing-handler-45112' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 45112 }) }
        'wrong-handler-45112' { $taskBadManifest.handlers.authentication[137] = 45113 }
        'missing-handler-20014' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 20014 }) }
        'wrong-handler-20014' { $taskBadManifest.handlers.authentication[138] = 20015 }
        'missing-handler-20016' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 20016 }) }
        'wrong-handler-20016' { $taskBadManifest.handlers.authentication[139] = 20017 }
        'missing-handler-45204' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 45204 }) }
        'wrong-handler-45204' { $taskBadManifest.handlers.authentication[140] = 45205 }
        'missing-handler-45106' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 45106 }) }
        'wrong-handler-45106' { $taskBadManifest.handlers.authentication[141] = 45107 }
        'missing-handler-44028' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 44028 }) }
        'wrong-handler-44028' { $taskBadManifest.handlers.authentication[142] = 44029 }
        'missing-handler-44030' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 44030 }) }
        'wrong-handler-44030' { $taskBadManifest.handlers.authentication[143] = 44031 }
        'missing-handler-18034' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 18034 }) }
        'wrong-handler-18034' { $taskBadManifest.handlers.authentication[144] = 18035 }
        'missing-handler-16016' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 16016 }) }
        'wrong-handler-16016' { $taskBadManifest.handlers.authentication[145] = 16017 }
        'missing-handler-16020' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 16020 }) }
        'wrong-handler-16020' { $taskBadManifest.handlers.authentication[146] = 16021 }
        'missing-handler-14012' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14012 }) }
        'wrong-handler-14012' { $taskBadManifest.handlers.authentication[147] = 14013 }
        'missing-handler-30006' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 30006 }) }
        'wrong-handler-30006' { $taskBadManifest.handlers.authentication[148] = 30007 }
        'missing-handler-50014' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 50014 }) }
        'wrong-handler-50014' { $taskBadManifest.handlers.authentication[149] = 50015 }
        'missing-handler-13018' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 13018 }) }
        'wrong-handler-13018' { $taskBadManifest.handlers.authentication[150] = 13019 }
        'missing-handler-14032' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14032 }) }
        'wrong-handler-14032' { $taskBadManifest.handlers.authentication[151] = 14033 }
        'missing-handler-73010' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 73010 }) }
        'wrong-handler-73010' { $taskBadManifest.handlers.authentication[152] = 73011 }
        'missing-handler-14118' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14118 }) }
        'wrong-handler-14118' { $taskBadManifest.handlers.authentication[153] = 14119 }
        'missing-handler-46032' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 46032 }) }
        'wrong-handler-46032' { $taskBadManifest.handlers.authentication[154] = 46033 }
        'missing-handler-14116' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14116 }) }
        'wrong-handler-14116' { $taskBadManifest.handlers.authentication[155] = 14117 }
        'missing-handler-46030' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 46030 }) }
        'wrong-handler-46030' { $taskBadManifest.handlers.authentication[156] = 46031 }
        'missing-handler-58018' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 58018 }) }
        'wrong-handler-58018' { $taskBadManifest.handlers.authentication[194] = 58019 }
        'missing-handler-58164' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 58164 }) }
        'wrong-handler-58164' { $taskBadManifest.handlers.authentication[195] = 58165 }
        'missing-handler-58186' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 58186 }) }
        'wrong-handler-58186' { $taskBadManifest.handlers.authentication[196] = 58187 }
        'legacy-147-authentication-handlers' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication[0..146]) }
        'legacy-140-authentication-handlers' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication[0..139]) }
        'legacy-142-authentication-handlers' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication[0..141]) }
        'duplicate-business-expansion-handler' { $taskBadManifest.handlers.authentication[139] = $taskBadManifest.handlers.authentication[138] }
        'wrong-business-expansion-handler-order' {
            $taskSwap = $taskBadManifest.handlers.authentication[130]
            $taskBadManifest.handlers.authentication[130] = $taskBadManifest.handlers.authentication[131]
            $taskBadManifest.handlers.authentication[131] = $taskSwap
        }
        'wrong-captured-selection-handler-order' {
            $taskSwap = $taskBadManifest.handlers.authentication[111]
            $taskBadManifest.handlers.authentication[111] = $taskBadManifest.handlers.authentication[112]
            $taskBadManifest.handlers.authentication[112] = $taskSwap
        }
        'missing-handler-14034' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14034 }) }
        'wrong-handler-14034' { $taskBadManifest.handlers.authentication[5] = 14035 }
        'missing-handler-32132' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 32132 }) }
        'wrong-handler-32132' { $taskBadManifest.handlers.authentication[6] = 32133 }
        'missing-handler-19036' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 19036 }) }
        'wrong-handler-19036' { $taskBadManifest.handlers.authentication[7] = 19037 }
        'missing-handler-27012' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 27012 }) }
        'wrong-handler-27012' { $taskBadManifest.handlers.authentication[8] = 27013 }
        'missing-handler-38014' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 38014 }) }
        'wrong-handler-38014' { $taskBadManifest.handlers.authentication[9] = 38015 }
        'missing-handler-38016' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 38016 }) }
        'wrong-handler-38016' { $taskBadManifest.handlers.authentication[10] = 38017 }
        'missing-handler-32054' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 32054 }) }
        'wrong-handler-32054' { $taskBadManifest.handlers.authentication[11] = 32055 }
        'missing-handler-14042' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14042 }) }
        'wrong-handler-14042' { $taskBadManifest.handlers.authentication[12] = 14043 }
        'missing-handler-14102' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14102 }) }
        'wrong-handler-14102' { $taskBadManifest.handlers.authentication[13] = 14103 }
        'missing-handler-32044' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 32044 }) }
        'wrong-handler-32044' { $taskBadManifest.handlers.authentication[14] = 32045 }
        'missing-handler-14046' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14046 }) }
        'wrong-handler-14046' { $taskBadManifest.handlers.authentication[15] = 14047 }
        'missing-handler-32016' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 32016 }) }
        'wrong-handler-32016' { $taskBadManifest.handlers.authentication[16] = 32017 }
        'missing-handler-30002' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 30002 }) }
        'wrong-handler-30002' { $taskBadManifest.handlers.authentication[17] = 30003 }
        'missing-handler-30008' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 30008 }) }
        'wrong-handler-30008' { $taskBadManifest.handlers.authentication[18] = 30009 }
        'missing-handler-30020' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 30020 }) }
        'wrong-handler-30020' { $taskBadManifest.handlers.authentication[19] = 30021 }
        'missing-handler-30014' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 30014 }) }
        'wrong-handler-30014' { $taskBadManifest.handlers.authentication[20] = 30015 }
        'missing-handler-30022' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 30022 }) }
        'wrong-handler-30022' { $taskBadManifest.handlers.authentication[21] = 30023 }
        'missing-handler-14106' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14106 }) }
        'wrong-handler-14106' { $taskBadManifest.handlers.authentication[22] = 14107 }
        'missing-handler-14108' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14108 }) }
        'wrong-handler-14108' { $taskBadManifest.handlers.authentication[23] = 14109 }
        'missing-handler-12002' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 12002 }) }
        'wrong-handler-12002' { $taskBadManifest.handlers.authentication[24] = 12003 }
        'missing-handler-14104' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14104 }) }
        'wrong-handler-14104' { $taskBadManifest.handlers.authentication[25] = 14105 }
        'missing-handler-73020' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 73020 }) }
        'wrong-handler-73020' { $taskBadManifest.handlers.authentication[26] = 73021 }
        'missing-handler-73016' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 73016 }) }
        'wrong-handler-73016' { $taskBadManifest.handlers.authentication[27] = 73017 }
        'missing-handler-11010' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 11010 }) }
        'wrong-handler-11010' { $taskBadManifest.handlers.authentication[28] = 11011 }
        'missing-handler-34024' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 34024 }) }
        'wrong-handler-34024' { $taskBadManifest.handlers.authentication[29] = 34025 }
        'missing-handler-73012' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 73012 }) }
        'wrong-handler-73012' { $taskBadManifest.handlers.authentication[30] = 73013 }
        'missing-handler-73014' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 73014 }) }
        'wrong-handler-73014' { $taskBadManifest.handlers.authentication[31] = 73015 }
        'missing-handler-14100' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14100 }) }
        'wrong-handler-14100' { $taskBadManifest.handlers.authentication[32] = 14101 }
        'missing-handler-52004' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 52004 }) }
        'wrong-handler-52004' { $taskBadManifest.handlers.authentication[33] = 52005 }
        'missing-handler-52014' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 52014 }) }
        'wrong-handler-52014' { $taskBadManifest.handlers.authentication[34] = 52015 }
        'missing-handler-71106' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 71106 }) }
        'wrong-handler-71106' { $taskBadManifest.handlers.authentication[35] = 71107 }
        'missing-handler-71108' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 71108 }) }
        'wrong-handler-71108' { $taskBadManifest.handlers.authentication[36] = 71109 }
        'missing-handler-71114' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 71114 }) }
        'wrong-handler-71114' { $taskBadManifest.handlers.authentication[37] = 71115 }
        'missing-handler-28010' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 28010 }) }
        'wrong-handler-28010' { $taskBadManifest.handlers.authentication[38] = 28011 }
        'missing-handler-28014' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 28014 }) }
        'wrong-handler-28014' { $taskBadManifest.handlers.authentication[39] = 28015 }
        'missing-handler-28016' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 28016 }) }
        'wrong-handler-28016' { $taskBadManifest.handlers.authentication[40] = 28017 }
        'missing-handler-12046' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 12046 }) }
        'wrong-handler-12046' { $taskBadManifest.handlers.authentication[41] = 12047 }
        'missing-handler-15016' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 15016 }) }
        'wrong-handler-15016' { $taskBadManifest.handlers.authentication[42] = 15017 }
        'missing-handler-17012' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 17012 }) }
        'wrong-handler-17012' { $taskBadManifest.handlers.authentication[43] = 17013 }
        'missing-handler-67012' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 67012 }) }
        'wrong-handler-67012' { $taskBadManifest.handlers.authentication[44] = 67013 }
        'missing-handler-20012' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 20012 }) }
        'wrong-handler-20012' { $taskBadManifest.handlers.authentication[45] = 20013 }
        'missing-handler-30004' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 30004 }) }
        'wrong-handler-30004' { $taskBadManifest.handlers.authentication[46] = 30005 }
        'missing-handler-14036' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14036 }) }
        'wrong-handler-14036' { $taskBadManifest.handlers.authentication[47] = 14037 }
        'missing-handler-46018' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 46018 }) }
        'wrong-handler-46018' { $taskBadManifest.handlers.authentication[48] = 46019 }
        'missing-handler-14030' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14030 }) }
        'wrong-handler-14030' { $taskBadManifest.handlers.authentication[49] = 14031 }
        'missing-handler-14044' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14044 }) }
        'wrong-handler-14044' { $taskBadManifest.handlers.authentication[50] = 14045 }
        'missing-handler-34030' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 34030 }) }
        'wrong-handler-34030' { $taskBadManifest.handlers.authentication[51] = 34031 }
        'missing-handler-34032' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 34032 }) }
        'wrong-handler-34032' { $taskBadManifest.handlers.authentication[52] = 34033 }
        'missing-handler-34036' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 34036 }) }
        'wrong-handler-34036' { $taskBadManifest.handlers.authentication[53] = 34037 }
        'missing-handler-12112' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 12112 }) }
        'wrong-handler-12112' { $taskBadManifest.handlers.authentication[54] = 12113 }
        'missing-handler-14014' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14014 }) }
        'wrong-handler-14014' { $taskBadManifest.handlers.authentication[55] = 14015 }
        'missing-handler-46016' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 46016 }) }
        'wrong-handler-46016' { $taskBadManifest.handlers.authentication[56] = 46017 }
        'missing-handler-34034' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 34034 }) }
        'wrong-handler-34034' { $taskBadManifest.handlers.authentication[57] = 34035 }
        'missing-handler-14120' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 14120 }) }
        'wrong-handler-14120' { $taskBadManifest.handlers.authentication[58] = 14121 }
        'missing-handler-13060' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 13060 }) }
        'wrong-handler-13060' { $taskBadManifest.handlers.authentication[80] = 13061 }
        'missing-chip-handler' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 50002 }) }
        'wrong-chip-handler' { $taskBadManifest.handlers.authentication[81] = 50003 }
        'missing-chip-install-handler' { $taskBadManifest.handlers.authentication = @($taskBadManifest.handlers.authentication | Where-Object { $_ -ne 50018 }) }
        'wrong-chip-install-handler' { $taskBadManifest.handlers.authentication[82] = 50019 }
        'chips-module-path' { $taskBadManifest.modules.'v5_server.business.h07_chips'.path = 'D:\unexpected\h07_chips.py' }
        'chips-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_chips'.sha256 = 'BAD' }
        'chips-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_chips') }
        'chips-module-path-missing' { $taskBadManifest.modules.'v5_server.business.h07_chips'.PSObject.Properties.Remove('path') }
        'chips-module-hash-missing' { $taskBadManifest.modules.'v5_server.business.h07_chips'.PSObject.Properties.Remove('sha256') }
        'chips-rules-module-path' { $taskBadManifest.modules.'v5_server.business.h07_chips_rules'.path = 'D:\unexpected\h07_chips_rules.py' }
        'chips-rules-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_chips_rules'.sha256 = 'BAD' }
        'chips-rules-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_chips_rules') }
        'chips-rules-module-path-missing' { $taskBadManifest.modules.'v5_server.business.h07_chips_rules'.PSObject.Properties.Remove('path') }
        'chips-rules-module-hash-missing' { $taskBadManifest.modules.'v5_server.business.h07_chips_rules'.PSObject.Properties.Remove('sha256') }
        'story-rules-module-path' { $taskBadManifest.modules.'v5_server.business.h08_story_rules'.path = 'D:\unexpected\h08_story_rules.py' }
        'story-rules-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_story_rules'.sha256 = 'BAD' }
        'story-rules-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_story_rules') }
        'story-replay-module-path' { $taskBadManifest.modules.'v5_server.business.h08_story_replay'.path = 'D:\unexpected\h08_story_replay.py' }
        'story-replay-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_story_replay'.sha256 = 'BAD' }
        'story-replay-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_story_replay') }
        'prologue-rules-module-path' { $taskBadManifest.modules.'v5_server.business.h08_prologue_rules'.path = 'D:\unexpected\h08_prologue_rules.py' }
        'prologue-rules-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_prologue_rules'.sha256 = 'BAD' }
        'prologue-rules-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_prologue_rules') }
        'expired-materials-module-path' { $taskBadManifest.modules.'v5_server.business.h08_expired_materials'.path = 'D:\unexpected\h08_expired_materials.py' }
        'expired-materials-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_expired_materials'.sha256 = 'BAD' }
        'expired-materials-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_expired_materials') }
        'chapter-rewards-module-path' { $taskBadManifest.modules.'v5_server.business.h08_chapter_rewards'.path = 'D:\unexpected\h08_chapter_rewards.py' }
        'chapter-rewards-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_chapter_rewards'.sha256 = 'BAD' }
        'chapter-rewards-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_chapter_rewards') }
        'battle-preferences-module-path' { $taskBadManifest.modules.'v5_server.business.h08_battle_preferences'.path = 'D:\unexpected\h08_battle_preferences.py' }
        'battle-preferences-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_battle_preferences'.sha256 = 'BAD' }
        'battle-preferences-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_battle_preferences') }
        'resource-battles-module-path' { $taskBadManifest.modules.'v5_server.business.h08_resource_battles'.path = 'D:\unexpected\h08_resource_battles.py' }
        'resource-battles-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_resource_battles'.sha256 = 'BAD' }
        'resource-battles-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_resource_battles') }
        'resource-battle-rules-module-path' { $taskBadManifest.modules.'v5_server.business.h08_resource_battle_rules'.path = 'D:\unexpected\h08_resource_battle_rules.py' }
        'resource-battle-rules-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_resource_battle_rules'.sha256 = 'BAD' }
        'resource-battle-rules-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_resource_battle_rules') }
        'resource-battle-rpc-module-path' { $taskBadManifest.modules.'v5_server.business.h08_resource_battle_rpc'.path = 'D:\unexpected\h08_resource_battle_rpc.py' }
        'resource-battle-rpc-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_resource_battle_rpc'.sha256 = 'BAD' }
        'resource-battle-rpc-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_resource_battle_rpc') }
        'captured-queries-module-path' { $taskBadManifest.modules.'v5_server.business.h08_captured_queries'.path = 'D:\unexpected\h08_captured_queries.py' }
        'captured-queries-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_captured_queries'.sha256 = 'BAD' }
        'captured-queries-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_captured_queries') }
        'captured-selections-module-path' { $taskBadManifest.modules.'v5_server.business.h08_captured_selections'.path = 'D:\unexpected\h08_captured_selections.py' }
        'captured-selections-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_captured_selections'.sha256 = 'BAD' }
        'captured-selections-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_captured_selections') }
        'equip-battle-rules-module-path' { $taskBadManifest.modules.'v5_server.business.h08_equip_battle_rules'.path = 'D:\unexpected\h08_equip_battle_rules.py' }
        'equip-battle-rules-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_equip_battle_rules'.sha256 = 'BAD' }
        'equip-battle-rules-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_equip_battle_rules') }
        'equip-battles-module-path' { $taskBadManifest.modules.'v5_server.business.h08_equip_battles'.path = 'D:\unexpected\h08_equip_battles.py' }
        'equip-battles-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_equip_battles'.sha256 = 'BAD' }
        'equip-battles-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_equip_battles') }
        'joint-rotation-module-path' { $taskBadManifest.modules.'v5_server.business.h08_joint_rotation'.path = 'D:\unexpected\h08_joint_rotation.py' }
        'joint-rotation-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_joint_rotation'.sha256 = 'BAD' }
        'joint-rotation-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_joint_rotation') }
        'profile-module-path' { $taskBadManifest.modules.'v5_server.business.h08_profile'.path = 'D:\unexpected\h08_profile.py' }
        'profile-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_profile'.sha256 = 'BAD' }
        'profile-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_profile') }
        'gm-module-path' { $taskBadManifest.modules.'v5_server.business.h08_gm'.path = 'D:\unexpected\h08_gm.py' }
        'gm-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_gm'.sha256 = 'BAD' }
        'gm-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_gm') }
        'story-chat-module-path' { $taskBadManifest.modules.'v5_server.business.h08_story_chat'.path = 'D:\unexpected\h08_story_chat.py' }
        'story-chat-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_story_chat'.sha256 = 'BAD' }
        'story-chat-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_story_chat') }
        'mail-catalog-module-path' { $taskBadManifest.modules.'v5_server.business.h08_mail_catalog'.path = 'D:\unexpected\h08_mail_catalog.py' }
        'mail-catalog-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_mail_catalog'.sha256 = 'BAD' }
        'mail-catalog-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_mail_catalog') }
        'item-use-module-path' { $taskBadManifest.modules.'v5_server.business.h08_item_use'.path = 'D:\unexpected\h08_item_use.py' }
        'item-use-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_item_use'.sha256 = 'BAD' }
        'item-use-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_item_use') }
        'item-use-module-path-missing' { $taskBadManifest.modules.'v5_server.business.h08_item_use'.PSObject.Properties.Remove('path') }
        'item-use-module-hash-missing' { $taskBadManifest.modules.'v5_server.business.h08_item_use'.PSObject.Properties.Remove('sha256') }
        'hall-interaction-module-path' { $taskBadManifest.modules.'v5_server.business.h08_hall_interaction'.path = 'D:\unexpected\h08_hall_interaction.py' }
        'hall-interaction-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_hall_interaction'.sha256 = 'BAD' }
        'hall-interaction-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_hall_interaction') }
        'idol-pve-module-path' { $taskBadManifest.modules.'v5_server.business.h08_idol_pve'.path = 'D:\unexpected\h08_idol_pve.py' }
        'idol-pve-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_idol_pve'.sha256 = 'BAD' }
        'idol-pve-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_idol_pve') }
        'idol-score-module-path' { $taskBadManifest.modules.'v5_server.business.h08_idol_score'.path = 'D:\unexpected\h08_idol_score.py' }
        'idol-score-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_idol_score'.sha256 = 'BAD' }
        'idol-score-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_idol_score') }
        'canteen-claim-module-path' { $taskBadManifest.modules.'v5_server.business.h08_canteen_claim'.path = 'D:\unexpected\h08_canteen_claim.py' }
        'canteen-claim-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_canteen_claim'.sha256 = 'BAD' }
        'canteen-claim-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_canteen_claim') }
        'canteen-claim-rules-module-path' { $taskBadManifest.modules.'v5_server.business.h08_canteen_claim_rules'.path = 'D:\unexpected\h08_canteen_claim_rules.py' }
        'canteen-claim-rules-module-hash' { $taskBadManifest.modules.'v5_server.business.h08_canteen_claim_rules'.sha256 = 'BAD' }
        'canteen-claim-rules-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h08_canteen_claim_rules') }
        'gear-rpc-module-path' { $taskBadManifest.modules.'v5_server.business.h07_gear_rpc'.path = 'D:\unexpected\h07_gear_rpc.py' }
        'gear-rpc-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_gear_rpc'.sha256 = 'BAD' }
        'gear-rpc-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_gear_rpc') }
        'client-guides-module-path' { $taskBadManifest.modules.'v5_server.business.h07_client_guides'.path = 'D:\unexpected\h07_client_guides.py' }
        'client-guides-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_client_guides'.sha256 = 'BAD' }
        'client-guides-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_client_guides') }
        'progression-module-path' { $taskBadManifest.modules.'v5_server.business.h07_progression'.path = 'D:\unexpected\h07_progression.py' }
        'progression-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_progression'.sha256 = 'BAD' }
        'progression-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_progression') }
        'navigation-module-path' { $taskBadManifest.modules.'v5_server.business.h07_navigation'.path = 'D:\unexpected\h07_navigation.py' }
        'navigation-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_navigation'.sha256 = 'BAD' }
        'navigation-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_navigation') }
        'archive-texts-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_archive_texts') }
        'trust-gifts-module-path' { $taskBadManifest.modules.'v5_server.business.h07_trust_gifts'.path = 'D:\unexpected\h07_trust_gifts.py' }
        'trust-gifts-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_trust_gifts'.sha256 = 'BAD' }
        'trust-gifts-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_trust_gifts') }
        'role-transactions-module-path' { $taskBadManifest.modules.'v5_server.business.h07_role_transactions'.path = 'D:\unexpected\h07_role_transactions.py' }
        'role-transactions-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_role_transactions'.sha256 = 'BAD' }
        'role-transactions-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_role_transactions') }
        'favor-gifts-module-path' { $taskBadManifest.modules.'v5_server.business.h07_favor_gifts'.path = 'D:\unexpected\h07_favor_gifts.py' }
        'favor-gifts-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_favor_gifts'.sha256 = 'BAD' }
        'favor-gifts-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_favor_gifts') }
        'role-stories-module-path' { $taskBadManifest.modules.'v5_server.business.h07_role_stories'.path = 'D:\unexpected\h07_role_stories.py' }
        'role-stories-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_role_stories'.sha256 = 'BAD' }
        'role-stories-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_role_stories') }
        'role-collections-module-path' { $taskBadManifest.modules.'v5_server.business.h07_role_collections'.path = 'D:\unexpected\h07_role_collections.py' }
        'role-collections-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_role_collections'.sha256 = 'BAD' }
        'role-collections-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_role_collections') }
        'role-archive-rules-module-path' { $taskBadManifest.modules.'v5_server.business.h07_role_archive_rules'.path = 'D:\unexpected\h07_role_archive_rules.py' }
        'role-archive-rules-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_role_archive_rules'.sha256 = 'BAD' }
        'role-archive-rules-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_role_archive_rules') }
        'task-rewards-module-path' { $taskBadManifest.modules.'v5_server.business.h07_task_rewards'.path = 'D:\unexpected\h07_task_rewards.py' }
        'task-rewards-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_task_rewards'.sha256 = 'BAD' }
        'task-rewards-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_task_rewards') }
        'local-resources-module-path' { $taskBadManifest.modules.'v5_server.business.h07_local_resources'.path = 'D:\unexpected\h07_local_resources.py' }
        'local-resources-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_local_resources'.sha256 = 'BAD' }
        'local-resources-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_local_resources') }
        'station-shop-module-path' { $taskBadManifest.modules.'v5_server.business.h07_station_shop'.path = 'D:\unexpected\h07_station_shop.py' }
        'station-shop-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_station_shop'.sha256 = 'BAD' }
        'station-shop-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_station_shop') }
        'station-module-path' { $taskBadManifest.modules.'v5_server.business.h07_station'.path = 'D:\unexpected\h07_station.py' }
        'station-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_station'.sha256 = 'BAD' }
        'station-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_station') }
        'station-rules-module-path' { $taskBadManifest.modules.'v5_server.business.h07_station_rules'.path = 'D:\unexpected\h07_station_rules.py' }
        'station-rules-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_station_rules'.sha256 = 'BAD' }
        'station-rules-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_station_rules') }
        'equipment-enchant-module-path' { $taskBadManifest.modules.'v5_server.business.h07_equipment_enchant'.path = 'D:\unexpected\h07_equipment_enchant.py' }
        'equipment-enchant-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_equipment_enchant'.sha256 = 'BAD' }
        'equipment-enchant-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_equipment_enchant') }
        'equipment-enchant-rules-module-path' { $taskBadManifest.modules.'v5_server.business.h07_equipment_enchant_rules'.path = 'D:\unexpected\h07_equipment_enchant_rules.py' }
        'equipment-enchant-rules-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_equipment_enchant_rules'.sha256 = 'BAD' }
        'equipment-enchant-rules-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_equipment_enchant_rules') }
        'authentication-module-path' { $taskBadManifest.modules.'v5_server.business.h06_local_authentication'.path = 'D:\unexpected\authentication.py' }
        'authentication-module-hash' { $taskBadManifest.modules.'v5_server.business.h06_local_authentication'.sha256 = 'BAD' }
        'authentication-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h06_local_authentication') }
        'daily-sign-module-path' { $taskBadManifest.modules.'v5_server.business.h07_daily_sign_rewards'.path = 'D:\unexpected\h07_daily_sign_rewards.py' }
        'daily-sign-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_daily_sign_rewards'.sha256 = 'BAD' }
        'daily-sign-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_daily_sign_rewards') }
        'continuous-rewards-module-path' { $taskBadManifest.modules.'v5_server.business.h07_continuous_rewards'.path = 'D:\unexpected\h07_continuous_rewards.py' }
        'continuous-rewards-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_continuous_rewards'.sha256 = 'BAD' }
        'continuous-rewards-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_continuous_rewards') }
        'settings-store-module-path' { $taskBadManifest.modules.'v5_server.business.h07_settings_store'.path = 'D:\unexpected\h07_settings_store.py' }
        'settings-store-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_settings_store'.sha256 = 'BAD' }
        'settings-store-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_settings_store') }
        'voice-module-path' { $taskBadManifest.modules.'v5_server.business.h06_local_voice_login'.path = 'D:\unexpected\voice.py' }
        'voice-module-hash' { $taskBadManifest.modules.'v5_server.business.h06_local_voice_login'.sha256 = 'BAD' }
        'voice-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h06_local_voice_login') }
        'initialization-module-path' { $taskBadManifest.modules.'v5_server.business.h07_local_initialization'.path = 'D:\unexpected\h07_local_initialization.py' }
        'account-snapshot-module-path' { $taskBadManifest.modules.'v5_server.business.h07_account_snapshot'.path = 'D:\unexpected\h07_account_snapshot.py' }
        'account-snapshot-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_account_snapshot'.sha256 = 'BAD' }
        'account-snapshot-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_account_snapshot') }
        'initialization-module-hash' { $taskBadManifest.modules.'v5_server.business.h07_initialization'.sha256 = 'BAD' }
        'initialization-module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h07_initialization') }
        'runtime-file-hash' { $taskBadManifest.runtime.files[0].sha256 = 'BAD' }
        'environment-mismatch' { $taskBadManifest.environment.TEMP = 'D:\unexpected\temp' }
        'bootstrap-path' { $taskBadManifest.bootstrap.path = 'D:\unexpected\phase_runtime.py' }
        'module-path' { $taskBadManifest.modules.'v5_server.business.h05_tls_mix_login'.path = 'D:\unexpected\module.py' }
        'module-hash' { $taskBadManifest.modules.'v5_server.business.h05_tls_mix_login'.sha256 = 'BAD' }
        'mix-module-path' { $taskBadManifest.modules.'v5_server.business.h05_tls_mix_login'.path = 'D:\unexpected\mix.py' }
        'mix-module-hash' { $taskBadManifest.modules.'v5_server.business.h05_tls_mix_login'.sha256 = 'BAD' }
        'model-module-path' { $taskBadManifest.modules.'v5_server.business.local_mix_identity'.path = 'D:\unexpected\identity.py' }
        'model-module-hash' { $taskBadManifest.modules.'v5_server.business.local_mix_identity'.sha256 = 'G' * 64 }
        'token-dependency-path' { $taskBadManifest.modules.'v5_server.business.h05_tls_token_login'.path = 'D:\unexpected\token.py' }
        'module-extra' { $taskBadManifest.modules | Add-Member -NotePropertyName 'v5_server.business.extra' -NotePropertyValue ([pscustomobject]@{path='D:\extra.py';sha256=('8'*64)}) }
        'module-missing' { $taskBadManifest.modules.PSObject.Properties.Remove('v5_server.business.h06_session') }
        'h06-module-path' { $taskBadManifest.modules.'v5_server.business.h06_local_login'.path = 'D:\unexpected\h06_local_login.py' }
        'extra-root' { $taskBadManifest | Add-Member -NotePropertyName extra -NotePropertyValue 'synthetic' }
        'extra-artifact-key' { $taskBadManifest.artifacts.sdk_probe_config | Add-Member -NotePropertyName source -NotePropertyValue 'synthetic' }
    }
    Assert-TaskRejected { Assert-TaskMixManifest $taskPlan $taskBadManifest } ('manifest-' + $taskCase)
    $taskCaseCount++
}

$taskConfig = [pscustomobject][ordered]@{
    format_version = 1
    tuple = [pscustomobject][ordered]@{app=307;resource=321;version='5.3.1'}
    mode = 'tls-mix-login'
    base_certificate_der_sha256 = $taskPlan.certificate_der_sha256
    open_certificate_der_sha256 = $taskPlan.open_certificate_der_sha256
    base_response_sha256 = $taskPlan.base_response_sha256
    update_response_sha256 = $taskPlan.update_response_sha256
    resource_index_sha256 = $taskPlan.resource_index_sha256
    local_sdk_cache_seed_sha256 = $taskPlan.local_sdk_cache_seed_sha256
    sdk_token_response_sha256 = $taskPlan.sdk_token_response_sha256
    local_mix_identity_sha256 = $taskPlan.local_mix_identity_sha256
}
if (@($taskConfig.PSObject.Properties.Name).Count -ne 11 -or
    @($taskConfig.PSObject.Properties.Name | Where-Object { $_ -match '^voice_' }).Count -ne 0) {
    throw 'The SDK config must retain its exact 11-field Mix-login shape.'
}
Assert-TaskAuthenticationLoginConfig $taskPlan $taskManifest $taskConfig
$taskCaseCount++
foreach ($taskCase in @('extra-key','missing-key','wrong-mode','wrong-tuple','wrong-seed-hash','wrong-response-hash','wrong-mix-identity-hash','wrong-base-cert','wrong-case-key')) {
    $taskBadConfig = Copy-TaskJsonValue $taskConfig
    switch ($taskCase) {
        'extra-key' { $taskBadConfig | Add-Member -NotePropertyName extra -NotePropertyValue 'synthetic' }
        'missing-key' { $taskBadConfig.PSObject.Properties.Remove('local_mix_identity_sha256') }
        'wrong-mode' { $taskBadConfig.mode = 'tls-token-probe' }
        'wrong-tuple' { $taskBadConfig.tuple.app = 308 }
        'wrong-seed-hash' { $taskBadConfig.local_sdk_cache_seed_sha256 = '0' * 64 }
        'wrong-response-hash' { $taskBadConfig.sdk_token_response_sha256 = '0' * 64 }
        'wrong-mix-identity-hash' { $taskBadConfig.local_mix_identity_sha256 = '0' * 64 }
        'wrong-base-cert' { $taskBadConfig.base_certificate_der_sha256 = '0' * 64 }
        'wrong-case-key' {
            $taskBadConfig.PSObject.Properties.Remove('mode')
            $taskBadConfig | Add-Member -NotePropertyName Mode -NotePropertyValue 'tls-mix-login'
        }
    }
    Assert-TaskRejected { Assert-TaskAuthenticationLoginConfig $taskPlan $taskManifest $taskBadConfig } ('config-' + $taskCase)
    $taskCaseCount++
}

$taskAuthenticationIdentityFields = @(
    'account','gateway_password','channel_id','app_id','platform_type','server_id',
    'game_ip','game_port','user_id','register_timestamp','uid_sign'
)
$taskSessionIdentity = [pscustomobject][ordered]@{
    account = '2147483648'
    gateway_password = $taskValidatedMixIdentity.mix_token
    channel_id = 9
    app_id = 'bd2fc85f8ecd35fd13deec46560bb36a'
    platform_type = 3
    server_id = 1
    game_ip = '127.0.0.1'
    game_port = 18185
    user_id = [long]2147483648
    register_timestamp = [long]1700000000
    uid_sign = '0123456789abcdef0123456789abcdef'
}
$taskSessionConfig = [pscustomobject][ordered]@{
    format_version = 1
    tuple = [pscustomobject][ordered]@{app=307;resource=321;version='5.3.1'}
    mode = 'tls-local-initialization'
    local_mix_identity_sha256 = $taskPlan.local_mix_identity_sha256
    identity = $taskSessionIdentity
}
if (@($taskSessionConfig.identity.PSObject.Properties.Name).Count -ne 11) {
    throw 'Authentication session identity fixture must contain exactly 11 fields.'
}
$null = Assert-TaskAuthenticationSessionConfig $taskPlan $taskSessionConfig $taskValidatedMixIdentity
$taskCaseCount++
foreach ($taskBoundary in @('minimum-register-timestamp','maximum-register-timestamp')) {
    $taskBoundarySession = Copy-TaskJsonValue $taskSessionConfig
    if ($taskBoundary -eq 'minimum-register-timestamp') { $taskBoundarySession.identity.register_timestamp = [long]1 }
    else { $taskBoundarySession.identity.register_timestamp = [long]4294967295 }
    $null = Assert-TaskAuthenticationSessionConfig $taskPlan $taskBoundarySession $taskValidatedMixIdentity
    $taskCaseCount++
}
foreach ($taskCase in @('extra-root','missing-root','wrong-mode','wrong-tuple','wrong-local-mix-hash','extra-identity',
    'missing-identity','wrong-account','wrong-gateway-password','wrong-channel','wrong-app-id','wrong-platform',
    'wrong-server-type','non-loopback','wrong-port','boolean-user-id','short-user-id','extra-future-auth-field',
    'zero-register-timestamp','too-large-register-timestamp','boolean-register-timestamp','string-register-timestamp',
    'float-register-timestamp','uppercase-uid-sign','short-uid-sign','nonhex-uid-sign','empty-uid-sign','wrong-case-identity-key')) {
    $taskBadSession = Copy-TaskJsonValue $taskSessionConfig
    switch ($taskCase) {
        'extra-root' { $taskBadSession | Add-Member -NotePropertyName extra -NotePropertyValue 'synthetic' }
        'missing-root' { $taskBadSession.PSObject.Properties.Remove('identity') }
        'wrong-mode' { $taskBadSession.mode = 'authentication' }
        'wrong-tuple' { $taskBadSession.tuple.resource = 320 }
        'wrong-local-mix-hash' { $taskBadSession.local_mix_identity_sha256 = '0' * 64 }
        'extra-identity' { $taskBadSession.identity | Add-Member -NotePropertyName extra -NotePropertyValue 'synthetic' }
        'missing-identity' { $taskBadSession.identity.PSObject.Properties.Remove('user_id') }
        'wrong-account' { $taskBadSession.identity.account = '2147483649' }
        'wrong-gateway-password' { $taskBadSession.identity.gateway_password = 'synthetic-token' }
        'wrong-channel' { $taskBadSession.identity.channel_id = 10 }
        'wrong-app-id' { $taskBadSession.identity.app_id = '0' * 32 }
        'wrong-platform' { $taskBadSession.identity.platform_type = 4 }
        'wrong-server-type' { $taskBadSession.identity.server_id = '1' }
        'non-loopback' { $taskBadSession.identity.game_ip = '192.0.2.1' }
        'wrong-port' { $taskBadSession.identity.game_port = 18184 }
        'boolean-user-id' { $taskBadSession.identity.user_id = $true }
        'short-user-id' { $taskBadSession.identity.user_id = [long]123456789 }
        'extra-future-auth-field' { $taskBadSession.identity | Add-Member -NotePropertyName future_auth_field -NotePropertyValue 'synthetic' }
        'zero-register-timestamp' { $taskBadSession.identity.register_timestamp = [long]0 }
        'too-large-register-timestamp' { $taskBadSession.identity.register_timestamp = [long]4294967296 }
        'boolean-register-timestamp' { $taskBadSession.identity.register_timestamp = $true }
        'string-register-timestamp' { $taskBadSession.identity.register_timestamp = '1700000000' }
        'float-register-timestamp' { $taskBadSession.identity.register_timestamp = [double]1700000000.5 }
        'uppercase-uid-sign' { $taskBadSession.identity.uid_sign = '0123456789ABCDEF0123456789ABCDEF' }
        'short-uid-sign' { $taskBadSession.identity.uid_sign = '0123456789abcdef0123456789abcdef0' }
        'nonhex-uid-sign' { $taskBadSession.identity.uid_sign = '0123456789abcdef0123456789abcdefg' }
        'empty-uid-sign' { $taskBadSession.identity.uid_sign = '' }
        'wrong-case-identity-key' {
            $taskBadSession.identity.PSObject.Properties.Remove('account')
            $taskBadSession.identity | Add-Member -NotePropertyName Account -NotePropertyValue '2147483648'
        }
    }
    Assert-TaskRejected { Assert-TaskAuthenticationSessionConfig $taskPlan $taskBadSession $taskValidatedMixIdentity } ('session-' + $taskCase)
    $taskCaseCount++
}
foreach ($taskFieldName in $taskAuthenticationIdentityFields) {
    $taskMissingIdentity = Copy-TaskJsonValue $taskSessionConfig
    $taskMissingIdentity.identity.PSObject.Properties.Remove($taskFieldName)
    Assert-TaskRejected {
        Assert-TaskAuthenticationSessionConfig $taskPlan $taskMissingIdentity $taskValidatedMixIdentity
    } ('session-missing-identity-' + $taskFieldName)
    $taskCaseCount++
}
foreach ($taskFieldName in $taskAuthenticationIdentityFields) {
    $taskWrongTypeIdentity = Copy-TaskJsonValue $taskSessionConfig
    if ($taskFieldName -in @('account','gateway_password','app_id','game_ip','uid_sign')) {
        $taskWrongTypeIdentity.identity.PSObject.Properties[$taskFieldName].Value = [long]1
    } else {
        $taskWrongTypeIdentity.identity.PSObject.Properties[$taskFieldName].Value = '1'
    }
    Assert-TaskRejected {
        Assert-TaskAuthenticationSessionConfig $taskPlan $taskWrongTypeIdentity $taskValidatedMixIdentity
    } ('session-wrong-type-' + $taskFieldName)
    $taskCaseCount++
}
$taskMaximumMixIdentityBytes = 8192
$taskPrivateMasterTest = {
    param([string]$Case)
    $taskMasterTestState = [pscustomobject]@{behavior='valid';badPath=$null}
    function Get-TaskBoundFileHash {
        param([string]$Path,[long]$MaximumBytes)
        if ($Path -cne $taskMixIdentityMasterPath -and $Path -cne $taskSessionConfigMasterPath -and
            $Path -cne $taskContentConfigMasterPath -and $Path -cne $taskSeedMasterPath -and
            $Path -cne $taskLoginPlanMasterPath -and $Path -cne $taskSettingsStoreConfigMasterPath -and $Path -cne $taskNavigationCatalogMasterPath -and
            $Path -cne $taskProgressionCatalogMasterPath -and
            $Path -cne $taskVoicePackageListMasterPath -and $Path -cne $taskVoiceHashJaMasterPath -and
            $Path -cne $taskVoiceHashZhMasterPath) { throw 'Unexpected private master test path.' }
        if (($Path -ceq $taskContentConfigMasterPath -or $Path -ceq $taskSeedMasterPath -or $Path -ceq $taskLoginPlanMasterPath) -and
            $MaximumBytes -ne 4194304) { throw 'Initialization private master hash bound changed.' }
        if ($Path -ceq $taskSettingsStoreConfigMasterPath -and $MaximumBytes -ne 4096) { throw 'Settings-store config hash bound changed.' }
        if ($Path -ceq $taskNavigationCatalogMasterPath -and $MaximumBytes -ne 262144) { throw 'Navigation catalog hash bound changed.' }
        if ($Path -ceq $taskProgressionCatalogMasterPath -and $MaximumBytes -ne 262144) { throw 'Progression catalog hash bound changed.' }
        if ($taskMasterTestState.behavior -eq 'unreadable') { throw [UnauthorizedAccessException]::new('Synthetic private master access denied.') }
        if ($taskMasterTestState.behavior -eq 'mismatch' -or
            ($taskMasterTestState.behavior -eq 'session-mismatch' -and $Path -ceq $taskSessionConfigMasterPath) -or
            ($null -ne $taskMasterTestState.badPath -and $Path -ceq $taskMasterTestState.badPath)) { return ('0' * 64) }
        if ($Path -ceq $taskMixIdentityMasterPath) { return $taskPlan.local_mix_identity_sha256 }
        if ($Path -ceq $taskSessionConfigMasterPath) { return $taskPlan.local_session_config_sha256 }
        if ($Path -ceq $taskContentConfigMasterPath) { return $taskPlan.content_config_sha256 }
        if ($Path -ceq $taskSeedMasterPath) { return $taskPlan.seed_sha256 }
        if ($Path -ceq $taskLoginPlanMasterPath) { return $taskPlan.login_plan_sha256 }
        if ($Path -ceq $taskSettingsStoreConfigMasterPath) { return $taskPlan.settings_store_config_sha256 }
        if ($Path -ceq $taskNavigationCatalogMasterPath) { return $taskPlan.navigation_catalog_sha256 }
        if ($Path -ceq $taskProgressionCatalogMasterPath) { return $taskPlan.progression_catalog_sha256 }
        if ($Path -ceq $taskVoicePackageListMasterPath) { return $taskPlan.voice_package_list_sha256 }
        if ($Path -ceq $taskVoiceHashJaMasterPath) { return $taskPlan.voice_hash_ja_sha256 }
        return $taskPlan.voice_hash_zh_sha256
    }
    if ($Case -eq 'bad-hash') { $taskMasterTestState.behavior='mismatch' }
    if ($Case -eq 'bad-session-hash') { $taskMasterTestState.behavior='session-mismatch' }
    if ($Case -eq 'bad-content-config-hash') { $taskMasterTestState.badPath=$taskContentConfigMasterPath }
    if ($Case -eq 'bad-initialization-seed-hash') { $taskMasterTestState.badPath=$taskSeedMasterPath }
    if ($Case -eq 'bad-login-plan-hash') { $taskMasterTestState.badPath=$taskLoginPlanMasterPath }
    if ($Case -eq 'bad-settings-store-config-hash') { $taskMasterTestState.badPath=$taskSettingsStoreConfigMasterPath }
    if ($Case -eq 'bad-navigation-catalog-hash') { $taskMasterTestState.badPath=$taskNavigationCatalogMasterPath }
    if ($Case -eq 'bad-progression-catalog-hash') { $taskMasterTestState.badPath=$taskProgressionCatalogMasterPath }
    if ($Case -eq 'unreadable') { $taskMasterTestState.behavior='unreadable' }
    if ($Case -eq 'valid') { Assert-TaskMixPrivateMaster $taskPlan; return $true }
    Assert-TaskRejected { Assert-TaskMixPrivateMaster $taskPlan } ('parent-private-master-' + $Case)
    return $true
}
if (-not (& $taskPrivateMasterTest 'valid')) { throw 'Parent private master hash was not accepted.' }
$taskCaseCount++
& $taskPrivateMasterTest 'bad-hash' | Out-Null
$taskCaseCount++
& $taskPrivateMasterTest 'bad-settings-store-config-hash' | Out-Null
$taskCaseCount++
& $taskPrivateMasterTest 'bad-navigation-catalog-hash' | Out-Null
$taskCaseCount++
& $taskPrivateMasterTest 'bad-progression-catalog-hash' | Out-Null
$taskCaseCount++
& $taskPrivateMasterTest 'bad-session-hash' | Out-Null
$taskCaseCount++
foreach ($taskMasterCase in @('bad-content-config-hash','bad-initialization-seed-hash','bad-login-plan-hash')) {
    & $taskPrivateMasterTest $taskMasterCase | Out-Null
    $taskCaseCount++
}
& $taskPrivateMasterTest 'unreadable' | Out-Null
$taskCaseCount++

$taskStaticBindingsTest = {
    param([string]$Case)
    $taskRoot = 'D:\ag-local-lab'
    $taskRepo = 'D:\ag-local'
    $taskDataRoot = Join-Path $taskRoot 'data\5.3.1-307-321'
    $taskOutputParent = 'D:\synthetic\logs'
    $taskOwnerPath = Join-Path $taskRoot 'isolation-user-AGLocalLab.json'
    $taskGuardPath = Join-Path $taskRoot 'network-guard.json'
    $taskBaseCertificateDirectory = Join-Path $taskDataRoot 'tls-base-20261012-b'
    $taskOpenCertificateDirectory = Join-Path $taskDataRoot 'tls-startup-20261012-c'
    $taskPriorSummaryPath = Join-Path $taskRepo 'docs\refactor\validation\h04-h06\client-observation-04.json'
    $taskExpectedProfile = 'C:\Users\AGLocalLab'
    $taskExpectedHomeDrive = 'C:'
    $taskExpectedHomePath = '\Users\AGLocalLab'
    $taskExpectedLocal = Join-Path $taskExpectedProfile 'AppData\Local'
    $taskExpectedLocalLow = Join-Path $taskExpectedProfile 'AppData\LocalLow'
    $taskExpectedSdkDirectory = Join-Path $taskExpectedLocalLow 'yongshi\AetherGazer'
    $taskClientRoot = Join-Path $taskRoot 'clients\5.3.1-307-321'
    $taskExpectedClient = Join-Path $taskClientRoot 'AetherGazer.exe'
    $taskManifestPath = 'D:\synthetic\sdk-initialization-login-phase-manifest.json'
    $taskConfigPath = 'D:\synthetic\sdk-initialization-login-config.json'
    $taskSdkResponsePath = 'D:\synthetic\sdk-token-response.json'
    $taskMixIdentityPath = 'D:\synthetic\local-mix-identity-v2.json'
    $taskSessionConfigPath = 'D:\synthetic\local-initialization-session.json'
    $taskContentConfigPath = 'D:\synthetic\h07-content-config-v5.json'
    $taskInitializationSeedPath = 'D:\synthetic\local-hall-seed-v5.json'
    $taskLoginPlanPath = 'D:\synthetic\h07-login-plan-v5.json'
    $taskSettingsStoreConfigPath = 'D:\synthetic\h07-settings-store-config-v7.json'
    $taskNavigationCatalogPath = 'D:\synthetic\h07-navigation-catalog-v1.json'
    $taskProgressionCatalogPath = 'D:\synthetic\h07-progression-catalog-v1.json'
    $taskVoicePackageListPath = 'D:\synthetic\voice_package_list_307_321.bytes'
    $taskVoiceHashJaPath = 'D:\synthetic\voice_hash_ja_30700321.bytes'
    $taskVoiceHashZhPath = 'D:\synthetic\voice_hash_zh_30700321.bytes'
    $taskInitializer = 'D:\synthetic\initialize-client-sdk-cache.ps1'
    $taskBaseTrustTool = 'D:\synthetic\base-trust.ps1'
    $taskOpenTrustTool = 'D:\synthetic\open-trust.ps1'
    $taskMaximumManifestBytes = 16777216
    $taskMaximumConfigBytes = 4096
    $taskMaximumSeedBytes = 8192
    $taskMaximumResponseBytes = 16384
    $taskMaximumMixIdentityBytes = 8192
    $taskMaximumVoicePackageListBytes = 107
    $taskMaximumVoiceHashJaBytes = 52342
    $taskMaximumVoiceHashZhBytes = 317410
    $taskMaximumInitializationJsonBytes = 4194304
    $taskMaximumSettingsStoreConfigBytes = 4096
    $taskMaximumNavigationCatalogBytes = 262144
    $taskMaximumProgressionCatalogBytes = 262144
    $taskMaximumSchemaBytes = 33554432
    $taskMaximumJsonBytes = 4194304
    $taskSyntheticInputRows = @(Get-TaskProtectedInputs)
    $taskSyntheticPriorRun = Join-Path $taskOutputParent $taskPlan.prior_run_id
    $taskSyntheticSummaryPath = $taskPriorSummaryPath
    $taskSyntheticRecords = @(
        [pscustomobject]@{name='profile-probe.json';sha256=('5' * 64)},
        [pscustomobject]@{name='helper-status.json';sha256=('6' * 64)},
        [pscustomobject]@{name='client-observation.json';sha256=('7' * 64)}
    )
    $taskSyntheticSummary = [pscustomobject]@{
        run_id=$taskPlan.prior_run_id
        status='sdk_initialization_completed_resource_index_download_blocked'
        acceptance=[pscustomobject]@{sdk_passed=$false;base_configuration_accepted=$true;sdk_initialization_completed=$true}
        ownership=[pscustomobject]@{tested_profile_matches_prior_verification=$true}
        probe_binding=[pscustomobject]@{base_response_sha256=$taskPlan.base_response_sha256}
        input_records=$taskSyntheticRecords
    }
    $taskSyntheticOwner = [pscustomobject]@{user_name='AGLocalLab';provisioned=$true;account_enabled=$true;sid='S-1-5-21-111-222-333-1001'}
    $taskSyntheticHashBindings = @(
        [pscustomobject]@{Path=(Join-Path $taskBaseCertificateDirectory 'server-cert.cer');Hash=$taskPlan.certificate_der_sha256},
        [pscustomobject]@{Path=(Join-Path $taskBaseCertificateDirectory 'trust-ownership.json');Hash=$taskPlan.trust_ownership_sha256},
        [pscustomobject]@{Path=$taskBaseTrustTool;Hash=$taskPlan.trust_tool_sha256},
        [pscustomobject]@{Path=(Join-Path $taskOpenCertificateDirectory 'server-cert.cer');Hash=$taskPlan.open_certificate_der_sha256},
        [pscustomobject]@{Path=(Join-Path $taskOpenCertificateDirectory 'trust-ownership.json');Hash=$taskPlan.open_trust_ownership_sha256},
        [pscustomobject]@{Path=$taskOpenTrustTool;Hash=$taskPlan.open_trust_tool_sha256}
    )
    $taskIdentityFixture = $taskValidatedMixIdentity
    $taskSyntheticSeed = Copy-TaskJsonValue $taskSeed
    $taskSyntheticSeed.seed_id = $taskPlan.local_seed_id
    function Get-TaskBoundFileHash {
        param([string]$Path,[long]$MaximumBytes)
        if ($Path -ceq $taskConfigSourceRoot -or $Path.StartsWith($taskConfigSourceRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw [UnauthorizedAccessException]::new('Synthetic private QA source is inaccessible to the child.')
        }
        if ($Path -ceq $taskMixIdentityMasterPath -or $Path -ceq $taskSessionConfigMasterPath -or
            $Path -ceq $taskContentConfigMasterPath -or $Path -ceq $taskSeedMasterPath -or
            $Path -ceq $taskLoginPlanMasterPath -or
            $Path -ceq $taskNavigationCatalogMasterPath -or $Path -ceq $taskProgressionCatalogMasterPath -or
            $Path -ceq $taskVoicePackageListMasterPath -or $Path -ceq $taskVoiceHashJaMasterPath -or
            $Path -ceq $taskVoiceHashZhMasterPath) { throw [UnauthorizedAccessException]::new('Synthetic private QA master is inaccessible to the child.') }
        if ($Path -ceq $taskManifestPath) { return $taskPlan.manifest_sha256 }
        if ($Path -ceq $taskSchemaPath) { return $taskPlan.schema_sha256 }
        if ($Path -ceq $taskInitializer) { return $taskPlan.cache_initializer_sha256 }
        if ($Path -ceq $taskSyntheticSummaryPath) { return $taskPlan.prior_summary_sha256 }
        foreach ($taskRecord in $taskSyntheticRecords) {
            if ($Path -ceq (Join-Path $taskSyntheticPriorRun $taskRecord.name)) { return $taskRecord.sha256 }
        }
        foreach ($taskBinding in $taskSyntheticHashBindings) {
            if ($Path -ceq $taskBinding.Path) { return $taskBinding.Hash }
        }
        foreach ($taskInput in $taskSyntheticInputRows) {
            if ($Path -ceq (Join-Path 'D:\AetherGazerStarter\AetherGazer' $taskInput.Path)) {
                throw 'Synthetic original client is intentionally updated and must not be required.'
            }
            if ($Path -ceq (Join-Path $taskClientRoot $taskInput.Path)) {
                if ($Case -eq 'bad-protected-clone-input' -and $taskInput.Path -ceq $taskSyntheticInputRows[0].Path) { return ('0' * 64) }
                return $taskInput.SHA
            }
        }
        throw ('Unexpected synthetic static hash path: ' + $Path)
    }
    function Read-TaskBoundedBytes {
        param([string]$Path,[long]$MaximumBytes)
        if ($Path -ceq $taskConfigSourceRoot -or $Path.StartsWith($taskConfigSourceRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw [UnauthorizedAccessException]::new('Synthetic private QA source is inaccessible to the child.')
        }
        if ($Path -ceq $taskConfigPath) { return ,([byte[]]@(1)) }
        if ($Path -ceq $taskSeedPath) { return ,([byte[]]@(2)) }
        if ($Path -ceq $taskMixIdentityPath) { return ,([byte[]]@(3)) }
        if ($Path -ceq $taskSdkResponsePath) { return ,([byte[]]@(4)) }
        if ($Path -ceq $taskSessionConfigPath) { return ,([byte[]]@(5)) }
        if ($Path -ceq $taskContentConfigPath) {
            if ($MaximumBytes -ne 4194304) { throw 'Content config copy read bound changed.' }
            return ,([byte[]]@(9))
        }
        if ($Path -ceq $taskInitializationSeedPath) {
            if ($MaximumBytes -ne 4194304) { throw 'Initialization seed copy read bound changed.' }
            return ,([byte[]]@(10))
        }
        if ($Path -ceq $taskLoginPlanPath) {
            if ($MaximumBytes -ne 4194304) { throw 'Login plan copy read bound changed.' }
            return ,([byte[]]@(11))
        }
        if ($Path -ceq $taskSettingsStoreConfigPath) {
            if ($MaximumBytes -ne 4096) { throw 'Settings-store config read bound changed.' }
            $taskStoreConfigValue = [ordered]@{
                format_version = 7
                path = (Join-Path ([IO.Path]::GetTempPath()) 'ag-settings-store-test.json')
                binding = [ordered]@{
                    session_config_sha256 = $taskPlan.local_session_config_sha256
                    seed_sha256 = $taskPlan.seed_sha256
                    content_config_sha256 = $taskPlan.content_config_sha256
                }
                archive_text_policy = [ordered]@{
                    format_version = 1
                    capture_sha256 = ('a' * 64)
                    decoded_sha256 = ('b' * 64)
                    seed_sha256 = $taskPlan.seed_sha256
                    archives = [ordered]@{'1'=@(1)}
                }
                navigation_catalog_sha256 = $taskPlan.navigation_catalog_sha256
                progression_catalog_sha256 = $taskPlan.progression_catalog_sha256
                daily_sign_asset_sha256 = $taskDailySignAssetSHA256
                seven_day_activity_asset_sha256 = $taskSevenDayActivityAssetSHA256
                reward_capture_sha256 = $taskRewardCaptureSHA256
                role_gift_rules_sha256 = 'c' * 64
            }
            return ,([Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -InputObject $taskStoreConfigValue -Compress -Depth 5)))
        }
        if ($Path -ceq $taskNavigationCatalogPath) {
            if ($MaximumBytes -ne 262144) { throw 'Navigation catalog copy read bound changed.' }
            return ,([byte[]]@(12))
        }
        if ($Path -ceq $taskProgressionCatalogPath) {
            if ($MaximumBytes -ne 262144) { throw 'Progression catalog copy read bound changed.' }
            if ($Case -eq 'missing-progression-catalog-copy') { throw [IO.FileNotFoundException]::new('Synthetic progression copy missing.') }
            return ,([byte[]]@(13))
        }
        if ($Path -ceq $taskVoicePackageListPath) {
            if ($MaximumBytes -ne 107) { throw 'Voice package list read bound changed.' }
            $taskBytes = New-Object byte[] 107
            $taskBytes[0] = 6
            return ,$taskBytes
        }
        if ($Path -ceq $taskVoiceHashJaPath) {
            if ($MaximumBytes -ne 52342) { throw 'Japanese voice hash read bound changed.' }
            $taskBytes = New-Object byte[] 52342
            $taskBytes[0] = 7
            return ,$taskBytes
        }
        if ($Path -ceq $taskVoiceHashZhPath) {
            if ($MaximumBytes -ne 317410) { throw 'Chinese voice hash read bound changed.' }
            $taskBytes = New-Object byte[] 317410
            $taskBytes[0] = 8
            return ,$taskBytes
        }
        throw ('Unexpected synthetic static byte path: ' + $Path)
    }
    function Get-TaskBytesSha256 {
        param([byte[]]$Bytes)
        switch ([int]$Bytes[0]) {
            123 { return $taskPlan.settings_store_config_sha256 }
            1 { return $taskManifest.artifacts.sdk_probe_config.sha256 }
            2 { return $taskPlan.local_sdk_cache_seed_sha256 }
            3 { if ($Case -eq 'bad-copy-hash') { return ('0' * 64) }; return $taskPlan.local_mix_identity_sha256 }
            4 { return $taskPlan.sdk_token_response_sha256 }
            5 { if ($Case -eq 'bad-session-copy-hash') { return ('0' * 64) }; return $taskPlan.local_session_config_sha256 }
            6 { return $taskPlan.voice_package_list_sha256 }
            7 { return $taskPlan.voice_hash_ja_sha256 }
            8 { return $taskPlan.voice_hash_zh_sha256 }
            9 { if ($Case -eq 'bad-initialization-copy-hash') { return ('0' * 64) }; return $taskPlan.content_config_sha256 }
            10 { return $taskPlan.seed_sha256 }
            11 { return $taskPlan.login_plan_sha256 }
            12 { if ($Case -eq 'bad-navigation-catalog-copy-hash') { return ('0' * 64) }; return $taskPlan.navigation_catalog_sha256 }
            13 { if ($Case -eq 'bad-progression-catalog-copy-hash') { return ('0' * 64) }; return $taskPlan.progression_catalog_sha256 }
        }
        throw 'Unexpected synthetic static byte marker.'
    }
    function ConvertFrom-TaskUtf8Bytes {
        param([byte[]]$Bytes,[switch]$AllowBom)
        switch ([int]$Bytes[0]) { 1 { return 'config' }; 2 { return 'seed' }; 3 { return 'identity' }; 4 { return 'response' }; 5 { return 'session' }; 9 { return 'init-content-config' }; 10 { return 'init-seed' }; 11 { return 'init-login-plan' }; 123 { return 'settings-store-config' } }
        throw 'Unexpected synthetic static JSON marker.'
    }
    function ConvertFrom-TaskJsonStrict {
        param([string]$Text)
        switch ($Text) {
            'config' { return $taskConfig }
            'settings-store-config' {
                return [pscustomobject][ordered]@{
                    format_version = 7
                    path = (Join-Path ([IO.Path]::GetTempPath()) 'ag-settings-store-test.json')
                    binding = [pscustomobject][ordered]@{
                        session_config_sha256 = $taskPlan.local_session_config_sha256
                        seed_sha256 = $taskPlan.seed_sha256
                        content_config_sha256 = $taskPlan.content_config_sha256
                    }
                    archive_text_policy = [pscustomobject][ordered]@{
                        format_version = 1
                        capture_sha256 = ('a' * 64)
                        decoded_sha256 = ('b' * 64)
                        seed_sha256 = $taskPlan.seed_sha256
                        archives = [pscustomobject][ordered]@{'1'=@(1)}
                    }
                    navigation_catalog_sha256 = $taskPlan.navigation_catalog_sha256
                    progression_catalog_sha256 = $taskPlan.progression_catalog_sha256
                    daily_sign_asset_sha256 = $taskDailySignAssetSHA256
                    seven_day_activity_asset_sha256 = $taskSevenDayActivityAssetSHA256
                    reward_capture_sha256 = $taskRewardCaptureSHA256
                    role_gift_rules_sha256 = 'c' * 64
                }
            }
            'seed' { return $taskSyntheticSeed }
            'identity' {
                if ($Case -eq 'foreign-seed') {
                    $taskBadIdentity = Copy-TaskJsonValue $taskIdentityFixture
                    $taskBadIdentity.sdk_seed_id = '28a9039f-44a3-4fa6-96e1-e116b20f83c1'
                    return $taskBadIdentity
                }
                return $taskIdentityFixture
            }
            'session' {
                if ($Case -eq 'bad-session-semantic') {
                    $taskBadSessionConfig = Copy-TaskJsonValue $taskSessionConfig
                    $taskBadSessionConfig.identity.game_port = 18184
                    return $taskBadSessionConfig
                }
                return $taskSessionConfig
            }
            'init-content-config' {
                if ($Case -eq 'bad-initialization-json') { return [pscustomobject]@{format_version=4;empty=$true} }
                return [pscustomobject]@{format_version=5;tuple=[pscustomobject]@{app=307;resource=321;version='5.3.1'};content='synthetic'}
            }
            'init-seed' { return [pscustomobject]@{format_version=5;tuple=[pscustomobject]@{app=307;resource=321;version='5.3.1'};seed='synthetic'} }
            'init-login-plan' { return [pscustomobject]@{format_version=5;tuple=[pscustomobject]@{app=307;resource=321;version='5.3.1'};plan='synthetic'} }
        }
        throw 'Unexpected synthetic static JSON value.'
    }
    function Test-Path {
        param([string]$LiteralPath,[string]$Path,[ValidateSet('Any','Leaf','Container')][string]$PathType,[switch]$IsValid)
        $taskCandidatePath = if ($PSBoundParameters.ContainsKey('LiteralPath')) { $LiteralPath } else { $Path }
        if ($taskCandidatePath -ceq $taskConfigSourceRoot -or
            $taskCandidatePath.StartsWith($taskConfigSourceRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw [UnauthorizedAccessException]::new('Synthetic private QA source is inaccessible to the child.')
        }
        return Microsoft.PowerShell.Management\Test-Path @PSBoundParameters
    }
    function Get-TaskJsonFile {
        param([string]$Path,[long]$MaximumBytes,[switch]$AllowBom)
        if ($Path -ceq $taskManifestPath) { return $taskManifest }
        if ($Path -ceq $taskSyntheticSummaryPath) { return $taskSyntheticSummary }
        if ($Path -ceq $taskOwnerPath) { return $taskSyntheticOwner }
        throw ('Unexpected synthetic static JSON path: ' + $Path)
    }
    function Get-TaskProtectedInputs { return ,$taskSyntheticInputRows }
    if ($Case -eq 'valid') { return (Assert-TaskMixStaticBindings $taskPlan) }
    Assert-TaskRejected { Assert-TaskMixStaticBindings $taskPlan } ('child-static-' + $Case)
    return $true
}
$taskStaticOwner = & $taskStaticBindingsTest 'valid'
if ($taskStaticOwner.user_name -cne 'AGLocalLab') { throw 'Synthetic child static preflight did not complete with the private master inaccessible.' }
$taskCaseCount++
& $taskStaticBindingsTest 'bad-copy-hash' | Out-Null
$taskCaseCount++
& $taskStaticBindingsTest 'bad-session-copy-hash' | Out-Null
$taskCaseCount++
& $taskStaticBindingsTest 'bad-session-semantic' | Out-Null
$taskCaseCount++
& $taskStaticBindingsTest 'bad-initialization-copy-hash' | Out-Null
$taskCaseCount++
& $taskStaticBindingsTest 'bad-navigation-catalog-copy-hash' | Out-Null
$taskCaseCount++
& $taskStaticBindingsTest 'bad-progression-catalog-copy-hash' | Out-Null
$taskCaseCount++
& $taskStaticBindingsTest 'bad-protected-clone-input' | Out-Null
$taskCaseCount++
& $taskStaticBindingsTest 'missing-progression-catalog-copy' | Out-Null
$taskCaseCount++
& $taskStaticBindingsTest 'bad-initialization-json' | Out-Null
$taskCaseCount++
& $taskStaticBindingsTest 'foreign-seed' | Out-Null
$taskCaseCount++

# Exercise the real settings-store validator across the client/service boundary.
# The synthetic private directory check throws an access-denied exception when
# the service-side inspection hook is requested; the client-side call must skip it.
$taskSettingsStoreBoundaryTest = {
    param([string]$Case, [switch]$InspectStoreDirectory)
    $taskStoreHash = 'a' * 64
    $taskStoreConfigCopyPath = $taskSettingsStoreConfigPath
    $taskStoreParent = [IO.Path]::GetTempPath()
    $taskStorePath = Join-Path $taskStoreParent ('ag-settings-store-boundary-' + [Guid]::NewGuid().ToString('N') + '.json')
    if ($Case -eq 'missing-parent') {
        $taskStoreParent = Join-Path ([IO.Path]::GetTempPath()) ('ag-settings-store-missing-' + [Guid]::NewGuid().ToString('N'))
        $taskStorePath = Join-Path $taskStoreParent 'settings.json'
    }
    if ($Case -eq 'noncanonical-path') { $taskStorePath = Join-Path $taskStoreParent '..\ag-settings-store-noncanonical\settings.json' }
    $taskStorePlan = [pscustomobject]@{
        settings_store_config_sha256 = $taskStoreHash
        navigation_catalog_sha256 = 'a' * 64
        progression_catalog_sha256 = 'b' * 64
        local_session_config_sha256 = '1' * 64
        seed_sha256 = '2' * 64
        content_config_sha256 = '3' * 64
    }
    if ($Case -eq 'wrong-plan-hash') { $taskStorePlan.settings_store_config_sha256 = 'BAD' }
    $script:taskSettingsStoreProbeCount = 0
    function Get-TaskBoundFileHash {
        param([string]$Path,[long]$MaximumBytes)
        if ($Path -ceq $taskConfigSourceRoot -or $Path.StartsWith($taskConfigSourceRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw [UnauthorizedAccessException]::new('Synthetic private QA source is inaccessible to shared validation.')
        }
        throw ('Unexpected shared settings-store hash path: ' + $Path)
    }
    function Read-TaskBoundedBytes {
        param([string]$Path,[long]$MaximumBytes)
        if ($Path -cne $taskStoreConfigCopyPath -or $MaximumBytes -ne 4096) { throw 'Unexpected settings-store config read.' }
        return ,([byte[]]@(123))
    }
    function Get-TaskBytesSha256 {
        param([byte[]]$Bytes)
        if ($Case -eq 'wrong-copy-hash') { return ('0' * 64) }
        return $taskStoreHash
    }
    function ConvertFrom-TaskUtf8Bytes {
        param([byte[]]$Bytes)
        if ([int]$Bytes[0] -ne 123) { throw 'Unexpected settings-store config marker.' }
        return 'settings-store-config-boundary'
    }
    function ConvertFrom-TaskJsonStrict {
        param([string]$Text)
        if ($Text -cne 'settings-store-config-boundary') { throw 'Unexpected settings-store config text.' }
        $taskBinding = [pscustomobject]@{
            session_config_sha256 = '1' * 64
            seed_sha256 = '2' * 64
            content_config_sha256 = '3' * 64
        }
        if ($Case -eq 'wrong-source-binding') { $taskBinding.seed_sha256 = '4' * 64 }
        if ($Case -eq 'legacy-config') {
            return [pscustomobject]@{
                format_version = 1
                path = $taskStorePath
                binding = $taskBinding
            }
        }
        if ($Case -eq 'legacy-v3') {
            return [pscustomobject]@{
                format_version = 3
                path = $taskStorePath
                binding = $taskBinding
                archive_text_policy = [pscustomobject]@{}
                navigation_catalog_sha256 = 'a' * 64
            }
        }
        $taskArchives = [pscustomobject][ordered]@{'123'=@(1,2);'456'=@(1)}
        if ($Case -eq 'bad-archive-key') { $taskArchives = [pscustomobject][ordered]@{'01'=@(1)} }
        if ($Case -eq 'unsorted-slots') { $taskArchives = [pscustomobject][ordered]@{'123'=@(2,1)} }
        if ($Case -eq 'duplicate-slots') { $taskArchives = [pscustomobject][ordered]@{'123'=@(1,1)} }
        if ($Case -eq 'out-of-range-slot') { $taskArchives = [pscustomobject][ordered]@{'123'=@(6)} }
        if ($Case -eq 'empty-archives') { $taskArchives = [pscustomobject][ordered]@{} }
        $taskPolicy = [pscustomobject][ordered]@{
            format_version = 1
            capture_sha256 = 'a' * 64
            decoded_sha256 = 'b' * 64
            seed_sha256 = '2' * 64
            archives = $taskArchives
        }
        if ($Case -eq 'bad-policy-hash') { $taskPolicy.capture_sha256 = 'BAD' }
        if ($Case -eq 'wrong-policy-seed') { $taskPolicy.seed_sha256 = '4' * 64 }
        if ($Case -eq 'extra-policy-key') { $taskPolicy | Add-Member -NotePropertyName extra -NotePropertyValue 'synthetic' }
        if ($Case -eq 'legacy-v4') {
            return [pscustomobject][ordered]@{
                format_version = 4
                path = $taskStorePath
                binding = $taskBinding
                archive_text_policy = $taskPolicy
                navigation_catalog_sha256 = 'a' * 64
                progression_catalog_sha256 = 'b' * 64
            }
        }
        if ($Case -eq 'legacy-v5') {
            return [pscustomobject][ordered]@{
                format_version = 5
                path = $taskStorePath
                binding = $taskBinding
                archive_text_policy = $taskPolicy
                navigation_catalog_sha256 = 'a' * 64
                progression_catalog_sha256 = 'b' * 64
                daily_sign_asset_sha256 = $taskDailySignAssetSHA256
            }
        }
        if ($Case -eq 'legacy-v6') {
            return [pscustomobject][ordered]@{
                format_version = 6
                path = $taskStorePath
                binding = $taskBinding
                archive_text_policy = $taskPolicy
                navigation_catalog_sha256 = 'a' * 64
                progression_catalog_sha256 = 'b' * 64
                daily_sign_asset_sha256 = $taskDailySignAssetSHA256
                seven_day_activity_asset_sha256 = $taskSevenDayActivityAssetSHA256
                reward_capture_sha256 = $taskRewardCaptureSHA256
            }
        }
        if ($Case -notin @('legacy-config','legacy-v3')) {
            $taskConfigV7 = [ordered]@{
                format_version = 7
                path = $taskStorePath
                binding = $taskBinding
                archive_text_policy = $taskPolicy
                navigation_catalog_sha256 = 'a' * 64
                progression_catalog_sha256 = 'b' * 64
                daily_sign_asset_sha256 = $taskDailySignAssetSHA256
                seven_day_activity_asset_sha256 = $taskSevenDayActivityAssetSHA256
                reward_capture_sha256 = $taskRewardCaptureSHA256
                role_gift_rules_sha256 = 'c' * 64
            }
            if ($Case -eq 'wrong-navigation-catalog-binding') { $taskConfigV7.navigation_catalog_sha256 = 'c' * 64 }
            if ($Case -eq 'wrong-progression-catalog-binding') { $taskConfigV7.progression_catalog_sha256 = 'c' * 64 }
            if ($Case -eq 'missing-progression-catalog-binding') { $taskConfigV7.Remove('progression_catalog_sha256') }
            if ($Case -eq 'extra-progression-catalog-config-key') { $taskConfigV7.extra = 'synthetic' }
            if ($Case -eq 'wrong-daily-sign-asset-binding') { $taskConfigV7.daily_sign_asset_sha256 = '0' * 64 }
            if ($Case -eq 'missing-daily-sign-asset-binding') { $taskConfigV7.Remove('daily_sign_asset_sha256') }
            if ($Case -eq 'wrong-seven-day-activity-asset-binding') { $taskConfigV7.seven_day_activity_asset_sha256 = '0' * 64 }
            if ($Case -eq 'missing-seven-day-activity-asset-binding') { $taskConfigV7.Remove('seven_day_activity_asset_sha256') }
            if ($Case -eq 'wrong-reward-capture-binding') { $taskConfigV7.reward_capture_sha256 = '0' * 64 }
            if ($Case -eq 'missing-reward-capture-binding') { $taskConfigV7.Remove('reward_capture_sha256') }
            if ($Case -eq 'missing-role-gift-rules-binding') { $taskConfigV7.Remove('role_gift_rules_sha256') }
            if ($Case -eq 'malformed-role-gift-rules-binding') { $taskConfigV7.role_gift_rules_sha256 = 'not-a-sha256' }
            return [pscustomobject]$taskConfigV7
        }
        return [pscustomobject]@{
            format_version = 2
            path = $taskStorePath
            binding = $taskBinding
            archive_text_policy = $taskPolicy
        }
    }
    function Assert-TaskPlainPath {
        param([string]$Path,[switch]$AllowMissingLeaf)
        $script:taskSettingsStoreProbeCount++
        throw [UnauthorizedAccessException]::new('Synthetic settings-store directory access denied.')
    }
    return (Assert-TaskSettingsStoreConfig $taskStorePlan -InspectStoreDirectory:$InspectStoreDirectory)
}
$taskStoreClientAccepted = & $taskSettingsStoreBoundaryTest 'valid'
if (-not $taskStoreClientAccepted -or $script:taskSettingsStoreProbeCount -ne 0) {
    throw 'Client-side settings-store validation probed the private save directory.'
}
$taskCaseCount++
$taskStorePermissionDenied = $false
try { $null = & $taskSettingsStoreBoundaryTest 'valid' -InspectStoreDirectory } catch [UnauthorizedAccessException] { $taskStorePermissionDenied = $true }
if (-not $taskStorePermissionDenied -or $script:taskSettingsStoreProbeCount -ne 1) {
    throw 'Service-side settings-store validation did not surface the synthetic access-denied probe.'
}
$taskCaseCount++
$taskStoreChildMissingParentAccepted = & $taskSettingsStoreBoundaryTest 'missing-parent'
if (-not $taskStoreChildMissingParentAccepted -or $script:taskSettingsStoreProbeCount -ne 0) {
    throw 'Client-side settings-store validation unexpectedly inspected a missing private directory.'
}
$taskCaseCount++
$taskStoreV7Accepted = & $taskSettingsStoreBoundaryTest 'valid-v7'
if (-not $taskStoreV7Accepted) { throw 'Format-7 settings-store config with matching role-gift digest shape was not accepted.' }
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'legacy-config' } 'settings-store-legacy-format-1'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'legacy-v3' } 'settings-store-legacy-format-3'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'legacy-v4' } 'settings-store-live-rejects-format-4'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'legacy-v5' } 'settings-store-live-rejects-format-5'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'legacy-v6' } 'settings-store-live-rejects-format-6'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'wrong-navigation-catalog-binding' } 'settings-store-navigation-catalog-binding'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'wrong-progression-catalog-binding' } 'settings-store-progression-catalog-binding'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'missing-progression-catalog-binding' } 'settings-store-progression-catalog-binding-missing'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'wrong-daily-sign-asset-binding' } 'settings-store-daily-sign-asset-binding'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'missing-daily-sign-asset-binding' } 'settings-store-daily-sign-asset-binding-missing'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'wrong-seven-day-activity-asset-binding' } 'settings-store-seven-day-activity-asset-binding'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'missing-seven-day-activity-asset-binding' } 'settings-store-seven-day-activity-asset-binding-missing'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'wrong-reward-capture-binding' } 'settings-store-reward-capture-binding'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'missing-reward-capture-binding' } 'settings-store-reward-capture-binding-missing'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'missing-role-gift-rules-binding' } 'settings-store-role-gift-rules-binding-missing'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'malformed-role-gift-rules-binding' } 'settings-store-role-gift-rules-binding-malformed'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'extra-progression-catalog-config-key' } 'settings-store-progression-catalog-extra-key'
$taskCaseCount++
foreach ($taskPolicyCase in @('bad-policy-hash','wrong-policy-seed','bad-archive-key','unsorted-slots','duplicate-slots','out-of-range-slot','empty-archives','extra-policy-key')) {
    Assert-TaskRejected { & $taskSettingsStoreBoundaryTest $taskPolicyCase } ('settings-store-policy-' + $taskPolicyCase)
    $taskCaseCount++
}
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'missing-parent' -InspectStoreDirectory } 'settings-store-parent-missing'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'noncanonical-path' } 'settings-store-noncanonical-path'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'wrong-plan-hash' } 'settings-store-plan-hash'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'wrong-copy-hash' } 'settings-store-copy-hash'
$taskCaseCount++
Assert-TaskRejected { & $taskSettingsStoreBoundaryTest 'wrong-source-binding' } 'settings-store-source-binding'
$taskCaseCount++

$taskCacheRecord = [pscustomobject][ordered]@{
    format_version = 1
    run_id = '65b01ab7-0411-4e30-bda7-23bedddfd6a4'
    mode = 'Verify'
    cache_verified = $true
    sdk_acceptance_confirmed = $false
    client_started = $false
}
Assert-TaskCacheVerificationRecord $taskCacheRecord
$taskCaseCount++
foreach ($taskCase in @('wrong-mode','not-verified','acceptance-true','client-started','extra-key','missing-key')) {
    $taskBadRecord = Copy-TaskJsonValue $taskCacheRecord
    switch ($taskCase) {
        'wrong-mode' { $taskBadRecord.mode = 'Apply' }
        'not-verified' { $taskBadRecord.cache_verified = $false }
        'acceptance-true' { $taskBadRecord.sdk_acceptance_confirmed = $true }
        'client-started' { $taskBadRecord.client_started = $true }
        'extra-key' { $taskBadRecord | Add-Member -NotePropertyName cache_hash -NotePropertyValue ('4' * 64) }
        'missing-key' { $taskBadRecord.PSObject.Properties.Remove('run_id') }
    }
    Assert-TaskRejected { Assert-TaskCacheVerificationRecord $taskBadRecord } ('cache-record-' + $taskCase)
    $taskCaseCount++
}

$taskObservationRunId = 'aab29225-1a0e-4917-af1a-6c1f20738b0c'
$taskProtectedRows = @(Get-TaskProtectedInputs | ForEach-Object { [pscustomobject]@{Path=$_.Path;SHA=$_.SHA} })
$taskClientRecord = [pscustomobject][ordered]@{
    format_version = 1
    run_id = $taskObservationRunId
    mode = 'InitializationLogin'
    client_started = $true
    client_start_utc = '2026-10-14T00:00:00.0000000Z'
    probe_mode = 'tls-local-initialization'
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
    cache_verify_run_id = '65b01ab7-0411-4e30-bda7-23bedddfd6a4'
    base_certificate_verify_run_id = '77b642de-ae49-4713-a3df-7a8fe1b109ee'
    open_certificate_verify_run_id = '216d42ef-e1a2-4cbf-a1a2-26ac6612df00'
    critical_clone_inputs_verified = $true
    critical_client_inputs = $taskProtectedRows
    network_guard_verified = $true
    proxy_mode = 'loopback-process-environment-only'
    proxy_endpoint = 'http://127.0.0.1:18183'
    observed_request = 'EXPECTED GET https://prod-api-activity.ys4fun.com/skzy-activity/gateway/get?action=server&version=307&mixId=<local>; route only, not observed'
    expected_http_status = 200
    sdk_passed = $false
    hall_passed = $false
    business_passed = $false
    business_acceptance = $false
    gateway_login_acceptance = $false
}
Assert-TaskAuthenticationClientReceipt $taskPlan $taskObservationRunId $taskClientRecord
$taskCaseCount++
foreach ($taskCase in @('accepted-initialization-login','wrong-status','wrong-proxy','wrong-seed','wrong-response-hash','wrong-mix-identity-hash',
    'wrong-session-hash','wrong-schema-hash','wrong-content-config-hash','wrong-initialization-seed-hash','wrong-login-plan-hash',
    'missing-content-config-hash','missing-initialization-seed-hash','missing-login-plan-hash',
    'network-guard-off','missing-input','changed-input','extra-key','wrong-route','missing-clone-verification','false-clone-verification','legacy-original-field')) {
    $taskBadRecord = Copy-TaskJsonValue $taskClientRecord
    switch ($taskCase) {
        'accepted-initialization-login' { $taskBadRecord.gateway_login_acceptance = $true }
        'wrong-status' { $taskBadRecord.expected_http_status = 400 }
        'wrong-proxy' { $taskBadRecord.proxy_endpoint = 'http://example.invalid:18183' }
        'wrong-seed' { $taskBadRecord.local_sdk_cache_seed_sha256 = '0' * 64 }
        'wrong-response-hash' { $taskBadRecord.sdk_token_response_sha256 = '0' * 64 }
        'wrong-mix-identity-hash' { $taskBadRecord.local_mix_identity_sha256 = '0' * 64 }
        'wrong-session-hash' { $taskBadRecord.local_session_config_sha256 = '0' * 64 }
        'wrong-schema-hash' { $taskBadRecord.schema_sha256 = '0' * 64 }
        'wrong-content-config-hash' { $taskBadRecord.content_config_sha256 = '0' * 64 }
        'wrong-initialization-seed-hash' { $taskBadRecord.seed_sha256 = '0' * 64 }
        'wrong-login-plan-hash' { $taskBadRecord.login_plan_sha256 = '0' * 64 }
        'missing-content-config-hash' { $taskBadRecord.PSObject.Properties.Remove('content_config_sha256') }
        'missing-initialization-seed-hash' { $taskBadRecord.PSObject.Properties.Remove('seed_sha256') }
        'missing-login-plan-hash' { $taskBadRecord.PSObject.Properties.Remove('login_plan_sha256') }
        'network-guard-off' { $taskBadRecord.network_guard_verified = $false }
        'missing-input' { $taskBadRecord.critical_client_inputs = @($taskBadRecord.critical_client_inputs | Select-Object -Skip 1) }
        'changed-input' { $taskBadRecord.critical_client_inputs[0].SHA = '0' * 64 }
        'missing-clone-verification' { $taskBadRecord.PSObject.Properties.Remove('critical_clone_inputs_verified') }
        'false-clone-verification' { $taskBadRecord.critical_clone_inputs_verified = $false }
        'legacy-original-field' { $taskBadRecord | Add-Member -NotePropertyName critical_original_and_clone_inputs_verified -NotePropertyValue $true }
        'extra-key' { $taskBadRecord | Add-Member -NotePropertyName extra -NotePropertyValue 'synthetic' }
        'wrong-route' { $taskBadRecord.observed_request = 'POST https://open.ys4fun.com/mix-sdk-api/pass/user/login' }
    }
    Assert-TaskRejected { Assert-TaskAuthenticationClientReceipt $taskPlan $taskObservationRunId $taskBadRecord } ('client-record-' + $taskCase)
    $taskCaseCount++
}

$taskUtf8 = New-Object Text.UTF8Encoding($false, $true)
$taskValidJsonText = '{"outer":{"value":1},"items":[1,2]}'
$taskValidJsonBytes = $taskUtf8.GetBytes($taskValidJsonText)
$taskJson = ConvertFrom-TaskJsonStrict (ConvertFrom-TaskUtf8Bytes $taskValidJsonBytes)
if ($taskJson.outer.value -ne 1 -or @($taskJson.items).Count -ne 2) { throw 'Strict JSON synthetic fixture failed.' }
$taskCaseCount++
$taskJsonCacheRoot = Join-Path ([IO.Path]::GetTempPath()) ('ag-strict-json-cache-test-' + [Guid]::NewGuid().ToString('D'))
New-Item -Path $taskJsonCacheRoot -ItemType Directory | Out-Null
try {
    $taskJsonCachePath = Join-Path $taskJsonCacheRoot 'same-length.json'
    $taskSameLengthValid = [Text.Encoding]::ASCII.GetBytes('{"a":1,"b":1}')
    $taskSameLengthDuplicate = [Text.Encoding]::ASCII.GetBytes('{"a":1,"a":1}')
    if ($taskSameLengthValid.Length -ne $taskSameLengthDuplicate.Length) { throw 'Strict JSON cache fixture lengths differ.' }
    [IO.File]::WriteAllBytes($taskJsonCachePath, $taskSameLengthValid)
    $taskJsonCacheFirst = Get-TaskJsonFile $taskJsonCachePath 1024
    $taskJsonCacheFirst.a = 99
    $taskJsonCacheSecond = Get-TaskJsonFile $taskJsonCachePath 1024
    if ([object]::ReferenceEquals($taskJsonCacheFirst, $taskJsonCacheSecond) -or $taskJsonCacheSecond.a -ne 1) {
        throw 'Strict JSON digest cache reused or mutated a parsed object.'
    }
    [IO.File]::WriteAllBytes($taskJsonCachePath, $taskSameLengthDuplicate)
    Assert-TaskRejected { Get-TaskJsonFile $taskJsonCachePath 1024 } 'strict-json-cache-same-path-same-length-duplicate'
} finally {
    $taskResolvedJsonCacheRoot = [IO.Path]::GetFullPath($taskJsonCacheRoot)
    $taskJsonCacheTempPrefix = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\'
    if (-not $taskResolvedJsonCacheRoot.StartsWith($taskJsonCacheTempPrefix, [StringComparison]::OrdinalIgnoreCase) -or
        [IO.Path]::GetFileName($taskResolvedJsonCacheRoot) -notmatch '\Aag-strict-json-cache-test-[0-9a-f-]{36}\z') {
        throw 'Strict JSON cache cleanup escaped its TEMP boundary.'
    }
    Remove-Item -LiteralPath $taskResolvedJsonCacheRoot -Recurse -Force
}
$taskCaseCount++
Assert-TaskRejected { ConvertFrom-TaskJsonStrict '{"outer":{"value":1,"value":2}}' } 'duplicate-nested-key'
$taskCaseCount++
Assert-TaskRejected { ConvertFrom-TaskJsonStrict '{"value":1,"value":2}' } 'duplicate-root-key'
$taskCaseCount++
$taskInvalidUtf8 = [byte[]]@(123,34,97,34,58,255,125)
Assert-TaskRejected { ConvertFrom-TaskUtf8Bytes $taskInvalidUtf8 } 'invalid-utf8'
$taskCaseCount++
$taskBom = [byte[]]@(239,187,191,123,125)
Assert-TaskRejected { ConvertFrom-TaskUtf8Bytes $taskBom } 'unexpected-bom'
$taskCaseCount++

function Find-TaskTopLevelCommands {
    param([string]$Name)
    return @($taskAst.FindAll({ param($node)
        if ($node -isnot [Management.Automation.Language.CommandAst] -or $node.GetCommandName() -cne $Name) { return $false }
        $taskParent = $node.Parent
        while ($null -ne $taskParent) {
            if ($taskParent -is [Management.Automation.Language.FunctionDefinitionAst]) { return $false }
            $taskParent = $taskParent.Parent
        }
        return $true
    }, $true))
}

$taskCredentialCommands = Find-TaskTopLevelCommands 'Get-Credential'
if ($taskCredentialCommands.Count -ne 1) { throw 'Only the InitializationLogin parent may request the isolated Windows password.' }
$taskPreviewOffset = $taskText.IndexOf("if (-not `$Child -and `$Mode -eq 'Preview')", [StringComparison]::Ordinal)
$taskCredentialOffset = $taskCredentialCommands[0].Extent.StartOffset
if ($taskPreviewOffset -lt 0 -or $taskPreviewOffset -ge $taskCredentialOffset -or
    $taskText.Substring($taskPreviewOffset, $taskCredentialOffset - $taskPreviewOffset) -notmatch 'exit 0') {
    throw 'Preview must exit before any credential prompt.'
}
$taskCaseCount++

$taskRequiredStatic = @(
    "[ValidateSet('InitializationLogin','Preview','InitializeCurrentUser')][string]`$Mode = 'InitializationLogin'",
    "`$taskPlanMode = 'tls-local-initialization'",
    "`$taskSessionMode = 'tls-local-initialization'",
    "`$taskMixConfigMode = 'tls-mix-login'",
    "`$taskRepo = [IO.Path]::GetFullPath((Join-Path `$PSScriptRoot '..\..'))",
    "`$taskRoot = if (`$taskDeployment) { `$taskDeployment.lab_root } else { 'D:\ag-local-lab' }",
    "`$taskDataRoot = if (`$taskDeployment) { `$taskDeployment.data_root } else { Join-Path `$taskRoot 'data\5.3.1-307-321' }",
    "`$taskOutputParent = if (`$taskDeployment) { `$taskDeployment.client_logs_root } else { Join-Path `$taskRoot 'logs\5.3.1-307-321' }",
    "`$taskPlanPath = Join-Path `$taskDataRoot 'sdk-initialization-login.json'",
    "`$taskManifestPath = Join-Path `$taskDataRoot 'sdk-initialization-login-phase-manifest.json'",
    "`$taskConfigPath = Join-Path `$taskDataRoot 'sdk-initialization-login-config.json'",
    "`$taskSdkResponsePath = Join-Path `$taskDataRoot 'sdk-token-response.json'",
    "`$taskConfigSourceRoot = if (`$taskDeployment) { `$taskDeployment.reference_root } else { Join-Path `$taskRepo 'qa\h05\local-token-login-20261014-a' }",
    "`$taskControlRoot = if (`$taskDeployment) { `$taskDeployment.control_root } else { `$taskConfigSourceRoot }",
    "`$taskOwnerPath = if (`$taskDeployment) { `$taskDeployment.account_ownership_path } else { Join-Path `$taskRoot 'isolation-user-AGLocalLab.json' }",
    "`$taskGuardPath = if (`$taskDeployment) { `$taskDeployment.network_guard_path } else { Join-Path `$taskRoot 'network-guard.json' }",
    "`$taskBaseCertificateDirectory = if (`$taskDeployment) { `$taskDeployment.base_certificate_directory } else { Join-Path `$taskDataRoot 'tls-base-20261012-b' }",
    "`$taskOpenCertificateDirectory = if (`$taskDeployment) { `$taskDeployment.open_certificate_directory } else { Join-Path `$taskDataRoot 'tls-startup-20261012-c' }",
    "`$taskPriorSummaryPath = if (`$taskDeployment) { `$taskDeployment.prior_summary_path } else { Join-Path `$taskRepo 'docs\refactor\validation\h04-h06\client-observation-04.json' }",
    "`$taskMixIdentityMasterPath = Join-Path `$taskConfigSourceRoot 'local-mix-identity-v2.json'",
    "`$taskContentConfigMasterPath = Join-Path `$taskConfigSourceRoot 'h07-content-config-v5.json'",
    "`$taskSeedMasterPath = Join-Path `$taskConfigSourceRoot 'local-hall-seed-v5.json'",
    "`$taskLoginPlanMasterPath = Join-Path `$taskConfigSourceRoot 'h07-login-plan-v5.json'",
    "`$taskSettingsStoreConfigMasterPath = Join-Path `$taskConfigSourceRoot 'h07-settings-store-config-v7.json'",
    "`$taskProgressionCatalogMasterPath = Join-Path `$taskConfigSourceRoot 'h07-progression-catalog-v1.json'",
    "`$taskSessionConfigMasterPath = Join-Path `$taskConfigSourceRoot 'local-initialization-session.json'",
    "`$taskMixIdentityPath = Join-Path `$taskDataRoot 'local-mix-identity-v2.json'",
    "`$taskContentConfigPath = Join-Path `$taskDataRoot 'h07-content-config-v5.json'",
    "`$taskInitializationSeedPath = Join-Path `$taskDataRoot 'local-hall-seed-v5.json'",
    "`$taskLoginPlanPath = Join-Path `$taskDataRoot 'h07-login-plan-v5.json'",
    "`$taskSettingsStoreConfigPath = Join-Path `$taskDataRoot 'h07-settings-store-config-v7.json'",
    "`$taskProgressionCatalogPath = Join-Path `$taskDataRoot 'h07-progression-catalog-v1.json'",
    "`$taskMaximumProgressionCatalogBytes = 262144",
    "`$taskSessionConfigPath = Join-Path `$taskDataRoot 'local-initialization-session.json'",
    "`$taskExpectedProfile = if (`$taskDeployment) { `$taskDeployment.account_profile } else { 'C:\Users\AGLocalLab' }",
    "`$taskExpectedHomeDrive = [IO.Path]::GetPathRoot(`$taskExpectedProfile).TrimEnd('\')",
    "`$taskExpectedHomePath = `$taskExpectedProfile.Substring(`$taskExpectedHomeDrive.Length)",
    "`$taskClientRoot = if (`$taskDeployment) { `$taskDeployment.client_root } else { Join-Path `$taskRoot 'clients\5.3.1-307-321' }",
    "`$taskExpectedClient = Join-Path `$taskClientRoot 'AetherGazer.exe'",
    "`$taskMaximumInitializationJsonBytes = 4194304",
    "`$taskModuleNames = @(",
    "`$taskModuleNames.Count -ne 151",
    "`$taskModulePaths.Count -ne 151",
    "'v5_server.business.h07_client_guides'",
    "v5_server\business\h07_client_guides.py",
    "'v5_server.business.h07_equipment'",
    "'v5_server.business.h07_equipment_rules'",
    "'v5_server.business.h07_servants'",
    "'v5_server.business.h07_servants_rules'",
    "'v5_server.business.h07_gear_rpc'",
    "'v5_server.business.h07_station'",
    "'v5_server.business.h07_station_rules'",
    "'v5_server.business.h07_equipment_enchant'",
    "'v5_server.business.h07_equipment_enchant_rules'",
    "'v5_server.business.h07_chips'",
    "'v5_server.business.h07_chips_rules'",
    "'v5_server.business.h08_seizure_rewards'",
    "'v5_server.business.h08_seizure_rules'",
    "'v5_server.network.battle_wire'",
    "'v5_server.network.battle_report'",
    "'v5_server.network.battle_channel'",
    "'v5_server.network.battle_endpoint'",
    "'v5_server.business.h08_battle_session'",
    "'v5_server.business.h08_battle_player'",
    "'v5_server.business.h08_seizure_battle'",
    "'v5_server.business.h08_story_rules'",
    "'v5_server.business.h08_story_replay'",
    "'v5_server.business.h08_prologue_rules'",
    "'v5_server.business.h08_expired_materials'",
    "'v5_server.business.h08_chapter_rewards'",
    "'v5_server.business.h08_battle_preferences'",
    "'v5_server.business.h08_resource_battles'",
    "'v5_server.business.h08_resource_battle_rules'",
    "'v5_server.business.h08_resource_battle_rpc'",
    "'v5_server.business.h08_captured_queries'",
    "'v5_server.business.h08_captured_selections'",
    "'v5_server.business.h08_equip_battle_rules'",
    "'v5_server.business.h08_equip_battles'",
    "'v5_server.business.h08_joint_rotation'",
    "'v5_server.business.h08_profile'",
    "'v5_server.business.h08_gm'",
    "'v5_server.business.h08_story_chat'",
    "'v5_server.business.h08_hall_interaction'",
    "'v5_server.business.h08_mail_catalog'",
    "'v5_server.business.h08_item_use'",
    "'v5_server.business.h08_draw_queries'",
    "'v5_server.business.h08_achievement_rules'",
    "'v5_server.business.h08_achievement'",
    "'v5_server.business.h08_weekly_mode_rules'",
    "'v5_server.business.h08_weekly_modes'",
    "'v5_server.business.h08_daily_shop_rules'",
    "'v5_server.business.h08_daily_shop'",
    "'v5_server.business.h08_configured_shop_rules'",
    "'v5_server.business.h08_configured_shop'",
    "'v5_server.business.h08_item_grant_rules'",
    "'v5_server.business.h08_item_grants'",
    "'v5_server.business.h08_polyhedron_redpoint'",
    "'v5_server.business.h07_hero_star_rules'",
    "'v5_server.business.h08_recharge_rewards'",
    "'v5_server.business.h08_recharge_rewards_rules'",
    "'v5_server.business.h08_weekly_read_marks'",
    "'v5_server.business.h08_diamond_exchange'",
    "'v5_server.business.h08_relation_story_rewards'",
    "'v5_server.business.h08_relation_story_reward_rules'",
    "'v5_server.business.h08_loading_preferences'",
    "'v5_server.business.h08_combo_skill_upgrade'",
    "'v5_server.business.h08_combo_skill_upgrade_rules'",
    "'v5_server.business.h08_newbie_level_rewards'",
    "'v5_server.business.h08_newbie_level_reward_rules'",
    "'v5_server.business.h08_activity_point_rewards'",
    "'v5_server.business.h08_activity_point_reward_rules'",
    "'v5_server.business.h08_skin_story_rewards'",
    "'v5_server.business.h08_skin_story_reward_rules'",
    "'v5_server.business.h08_oath_story_reads'",
    "'v5_server.business.h08_oath_story_read_rules'",
    "'v5_server.business.h08_backhome_details'",
    "'v5_server.business.h08_draw_details_rules'",
    "'v5_server.business.h08_hero_choice_rules'",
    "'v5_server.business.h08_hero_choice'",
    "'v5_server.business.h08_unclaimed_tips'",
    "'v5_server.business.h08_dorm_layout'",
    "'v5_server.business.h08_sdk_images'",
    "'v5_server.business.h08_idol_pve'",
    "'v5_server.business.h08_idol_score'",
    "'v5_server.business.h08_canteen_claim'",
    "'v5_server.business.h08_canteen_claim_rules'",
    "'v5_server.business.h08_canteen_dispatch_rules'",
    "'v5_server.business.h08_normal_guides'",
    "'v5_server.business.h08_normal_guides_rules'",
    "'v5_server.business.h08_canteen_business'",
    "'v5_server.business.h08_canteen_business_rules'",
    "'v5_server.business.h08_hero_trial'",
    "'v5_server.business.h07_hero_fragment_exchange'",
    "'v5_server.business.h07_trust_exchange'",
    'v5_server\business\h07_hero_star_rules.py',
    'v5_server\business\h08_hero_trial.py',
    'v5_server\business\h07_hero_fragment_exchange.py',
    'v5_server\business\h07_trust_exchange.py',
    'v5_server\business\h08_recharge_rewards.py',
    'v5_server\business\h08_recharge_rewards_rules.py',
    'v5_server\business\h08_weekly_read_marks.py',
    'v5_server\business\h08_diamond_exchange.py',
    'v5_server\business\h08_relation_story_rewards.py',
    'v5_server\business\h08_relation_story_reward_rules.py',
    'v5_server\business\h08_loading_preferences.py',
    'v5_server\business\h08_combo_skill_upgrade.py',
    'v5_server\business\h08_combo_skill_upgrade_rules.py',
    'v5_server\business\h08_newbie_level_rewards.py',
    'v5_server\business\h08_newbie_level_reward_rules.py',
    'v5_server\business\h08_activity_point_rewards.py',
    'v5_server\business\h08_activity_point_reward_rules.py',
    'v5_server\business\h08_skin_story_rewards.py',
    'v5_server\business\h08_skin_story_reward_rules.py',
    'v5_server\business\h08_oath_story_reads.py',
    'v5_server\business\h08_oath_story_read_rules.py',
    'v5_server\business\h08_backhome_details.py',
    'v5_server\business\h08_draw_details_rules.py',
    'v5_server\business\h08_hero_choice_rules.py',
    'v5_server\business\h08_hero_choice.py',
    'v5_server\business\h08_unclaimed_tips.py',
    'v5_server\business\h08_dorm_layout.py',
    'v5_server\business\h08_sdk_images.py',
    'v5_server\business\h08_idol_pve.py',
    'v5_server\business\h08_idol_score.py',
    'v5_server\business\h08_canteen_claim.py',
    'v5_server\business\h08_canteen_claim_rules.py',
    'v5_server\business\h08_canteen_dispatch_rules.py',
    'v5_server\business\h08_normal_guides.py',
    'v5_server\business\h08_normal_guides_rules.py',
    'v5_server\business\h08_canteen_business.py',
    'v5_server\business\h08_canteen_business_rules.py',
    "v5_server\business\h08_story_rules.py",
    "v5_server\business\h08_story_replay.py",
    "v5_server\business\h08_prologue_rules.py",
    "v5_server\business\h08_expired_materials.py",
    "v5_server\business\h08_chapter_rewards.py",
    "v5_server\business\h08_battle_preferences.py",
    "v5_server\business\h08_resource_battles.py",
    "v5_server\business\h08_resource_battle_rules.py",
    "v5_server\business\h08_resource_battle_rpc.py",
    "v5_server\business\h08_captured_queries.py",
    "v5_server\business\h08_captured_selections.py",
    "v5_server\business\h08_equip_battle_rules.py",
    "v5_server\business\h08_equip_battles.py",
    "v5_server\business\h08_joint_rotation.py",
    "v5_server\business\h08_profile.py",
    "v5_server\business\h08_gm.py",
    "v5_server\business\h08_story_chat.py",
    "v5_server\business\h08_hall_interaction.py",
    "v5_server\business\h08_mail_catalog.py",
    "v5_server\business\h08_item_use.py",
    "v5_server\business\h08_draw_queries.py",
    "v5_server\business\h08_achievement_rules.py",
    "v5_server\business\h08_achievement.py",
    "v5_server\business\h08_weekly_mode_rules.py",
    "v5_server\business\h08_weekly_modes.py",
    "v5_server\business\h08_daily_shop_rules.py",
    "v5_server\business\h08_daily_shop.py",
    "v5_server\business\h08_configured_shop_rules.py",
    "v5_server\business\h08_configured_shop.py",
    "v5_server\business\h08_item_grant_rules.py",
    "v5_server\business\h08_item_grants.py",
    "v5_server\business\h07_equipment.py",
    "v5_server\business\h07_equipment_rules.py",
    "v5_server\business\h07_servants.py",
    "v5_server\business\h07_servants_rules.py",
    "v5_server\business\h07_gear_rpc.py",
    "v5_server\business\h07_station.py",
    "v5_server\business\h07_station_rules.py",
    "v5_server\business\h07_equipment_enchant.py",
    "v5_server\business\h07_equipment_enchant_rules.py",
    "v5_server\business\h07_chips.py",
    "v5_server\business\h07_chips_rules.py",
    "v5_server\business\h08_seizure_rewards.py",
    "v5_server\business\h08_seizure_rules.py",
    "h07-navigation-catalog-v4-supplies-20261022.json",
    "'v5_server.business.h06_local_authentication'",
    "v5_server\business\h06_local_authentication.py",
    "`$taskSchemaPath = Join-Path `$taskRepo 'v5_server\artifacts\app307-resource321-static\schema.json'",
    "`$taskSchemaSHA256 = '917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0'",
    "`$taskDailySignAssetSHA256 = '1e4ad411d26298dc3fc7820093caae7634e42a2eecfa552df47d93cc11140225'",
    "`$taskSevenDayActivityAssetSHA256 = '1a19292437045a29390548201bd811f3ad8a0444ea09cd9fe61fbb4b4df0b313'",
    "`$taskRewardCaptureSHA256 = 'b7c9aef770d30634352d2fd40ef7f139377b90fdbeca36c48da1ce6cee8ef3da'",
    "`$taskMaximumSchemaBytes = 33554432",
    "`$taskGatewayChannelId = 9",
    "`$taskGatewayAppId = 'bd2fc85f8ecd35fd13deec46560bb36a'",
    "`$taskGatewayPlatformType = 3",
    "'register_timestamp'",
    "'uid_sign'",
    "`$taskHandlers = @(",
    "`$Manifest.handlers.authentication.Count -ne 205",
    "`$Manifest.handlers.authentication[113] -ne 42004",
    "`$Manifest.handlers.authentication[114] -ne 42002",
    "`$Manifest.handlers.authentication[115] -ne 69002",
    "`$Manifest.handlers.authentication[116] -ne 32012",
    "`$Manifest.handlers.authentication[117] -ne 32014",
    "`$Manifest.handlers.authentication[118] -ne 32032",
    "`$Manifest.handlers.authentication[119] -ne 32034",
    "`$Manifest.handlers.authentication[120] -ne 32114",
    "`$Manifest.handlers.authentication[121] -ne 32116",
    "`$Manifest.handlers.authentication[122] -ne 32120",
    "`$Manifest.handlers.authentication[123] -ne 32038",
    "`$Manifest.handlers.authentication[124] -ne 32056",
    "`$Manifest.handlers.authentication[125] -ne 19034",
    "`$Manifest.handlers.authentication[126] -ne 91002",
    "`$Manifest.handlers.authentication[127] -ne 91006",
    "`$Manifest.handlers.authentication[128] -ne 91014",
    "`$Manifest.handlers.authentication[129] -ne 91016",
    "`$Manifest.handlers.authentication[130] -ne 16012",
    "`$Manifest.handlers.authentication[131] -ne 16018",
    "`$Manifest.handlers.authentication[132] -ne 53004",
    "`$Manifest.handlers.authentication[133] -ne 53006",
    "`$Manifest.handlers.authentication[134] -ne 45202",
    "`$Manifest.handlers.authentication[135] -ne 45104",
    "`$Manifest.handlers.authentication[136] -ne 45102",
    "`$Manifest.handlers.authentication[137] -ne 45112",
    "`$Manifest.handlers.authentication[138] -ne 20014",
    "`$Manifest.handlers.authentication[139] -ne 20016",
    "`$Manifest.handlers.authentication[140] -ne 45204",
    "`$Manifest.handlers.authentication[141] -ne 45106",
    "`$Manifest.handlers.authentication[142] -ne 44028",
    "`$Manifest.handlers.authentication[143] -ne 44030",
    "`$Manifest.handlers.authentication[144] -ne 18034",
    "`$Manifest.handlers.authentication[145] -ne 16016",
    "`$Manifest.handlers.authentication[146] -ne 16020",
    "`$Manifest.handlers.authentication[147] -ne 14012",
    "`$Manifest.handlers.authentication[148] -ne 30006",
    "`$Manifest.handlers.authentication[149] -ne 50014",
    "`$Manifest.handlers.authentication[150] -ne 13018",
    "`$Manifest.handlers.authentication[151] -ne 14032",
    "`$Manifest.handlers.authentication[152] -ne 73010",
    "`$Manifest.handlers.authentication[153] -ne 14118",
    "`$Manifest.handlers.authentication[154] -ne 46032",
    "`$Manifest.handlers.authentication[155] -ne 14116",
    "`$Manifest.handlers.authentication[156] -ne 46030",
    "`$Manifest.handlers.authentication[172] -ne 34012",
    "`$Manifest.handlers.authentication[173] -ne 34118",
    "`$Manifest.handlers.authentication[174] -ne 71116",
    "`$Manifest.handlers.authentication[175] -ne 44014",
    "`$Manifest.handlers.authentication[176] -ne 44032",
    "`$Manifest.handlers.authentication[177] -ne 15020",
    "`$Manifest.handlers.authentication[178] -ne 73022",
    "`$Manifest.handlers.authentication[179] -ne 52016",
    "`$Manifest.handlers.authentication[180] -ne 52018",
    "`$Manifest.handlers.authentication[181] -ne 73018",
    "`$Manifest.handlers.authentication[182] -ne 59004",
    "`$Manifest.handlers.authentication[183] -ne 60054",
    "`$Manifest.handlers.authentication[184] -ne 68156",
    "`$Manifest.handlers.authentication[185] -ne 14510",
    "`$Manifest.handlers.authentication[186] -ne 58002",
    "`$Manifest.handlers.authentication[187] -ne 58058",
    "`$Manifest.handlers.authentication[188] -ne 63000",
    "`$Manifest.handlers.authentication[189] -ne 58054",
    "`$Manifest.handlers.authentication[190] -ne 12024",
    "`$Manifest.handlers.authentication[191] -ne 58010",
    "`$Manifest.handlers.authentication[192] -ne 58180",
    "`$Manifest.handlers.authentication[193] -ne 58216",
    "`$Manifest.handlers.authentication[194] -ne 58018",
    "`$Manifest.handlers.authentication[195] -ne 58164",
    "`$Manifest.handlers.authentication[196] -ne 58186",
    "`$Manifest.handlers.authentication[197] -ne 58102",
    "`$Manifest.handlers.authentication[198] -ne 12012",
    "`$Manifest.handlers.authentication[199] -ne 58104",
    "`$Manifest.handlers.authentication[200] -ne 58114",
    "`$Manifest.handlers.authentication[201] -ne 58106",
    "`$Manifest.handlers.authentication[202] -ne 58100",
    "`$Manifest.handlers.authentication[203] -ne 58012",
    "`$Manifest.handlers.authentication[204] -ne 58138",
    "`$Manifest.handlers.battle_udp.Count -ne 4",
    "`$Manifest.handlers.authentication[1] -ne 10200",
    "`$Manifest.handlers.authentication[3] -ne 32108",
    "`$Manifest.handlers.authentication[4] -ne 12026",
    "`$Manifest.handlers.authentication[5] -ne 14034",
    "`$Manifest.handlers.authentication[6] -ne 32132",
    "`$Manifest.handlers.authentication[7] -ne 19036",
    "`$Manifest.handlers.authentication[8] -ne 27012",
    "`$Manifest.handlers.authentication[9] -ne 38014",
    "`$Manifest.handlers.authentication[10] -ne 38016",
    "`$Manifest.handlers.authentication[11] -ne 32054",
    "`$Manifest.handlers.authentication[12] -ne 14042",
    "`$Manifest.handlers.authentication[13] -ne 14102",
    "`$Manifest.handlers.authentication[14] -ne 32044",
    "`$Manifest.handlers.authentication[15] -ne 14046",
    "`$Manifest.handlers.authentication[16] -ne 32016",
    "`$Manifest.handlers.authentication[17] -ne 30002",
    "`$Manifest.handlers.authentication[18] -ne 30008",
    "`$Manifest.handlers.authentication[19] -ne 30020",
    "`$Manifest.handlers.authentication[20] -ne 30014",
    "`$Manifest.handlers.authentication[21] -ne 30022",
    "`$Manifest.handlers.authentication[22] -ne 14106",
    "`$Manifest.handlers.authentication[23] -ne 14108",
    "`$Manifest.handlers.authentication[24] -ne 12002",
    "`$Manifest.handlers.authentication[25] -ne 14104",
    "`$Manifest.handlers.authentication[26] -ne 73020",
    "`$Manifest.handlers.authentication[27] -ne 73016",
    "`$Manifest.handlers.authentication[28] -ne 11010",
    "`$Manifest.handlers.authentication[29] -ne 34024",
    "`$Manifest.handlers.authentication[30] -ne 73012",
    "`$Manifest.handlers.authentication[31] -ne 73014",
    "`$Manifest.handlers.authentication[32] -ne 14100",
    "`$Manifest.handlers.authentication[33] -ne 52004",
    "`$Manifest.handlers.authentication[34] -ne 52014",
    "`$Manifest.handlers.authentication[35] -ne 71106",
    "`$Manifest.handlers.authentication[36] -ne 71108",
    "`$Manifest.handlers.authentication[37] -ne 71114",
    "`$Manifest.handlers.authentication[38] -ne 28010",
    "`$Manifest.handlers.authentication[39] -ne 28014",
    "`$Manifest.handlers.authentication[40] -ne 28016",
    "`$Manifest.handlers.authentication[41] -ne 12046",
    "`$Manifest.handlers.authentication[42] -ne 15016",
    "`$Manifest.handlers.authentication[43] -ne 17012",
    "`$Manifest.handlers.authentication[44] -ne 67012",
    "`$Manifest.handlers.authentication[45] -ne 20012",
    "`$Manifest.handlers.authentication[46] -ne 30004",
    "`$Manifest.handlers.authentication[47] -ne 14036",
    "`$Manifest.handlers.authentication[48] -ne 46018",
    "`$Manifest.handlers.authentication[49] -ne 14030",
    "`$Manifest.handlers.authentication[50] -ne 14044",
    "`$Manifest.handlers.authentication[51] -ne 34030",
    "`$Manifest.handlers.authentication[52] -ne 34032",
    "`$Manifest.handlers.authentication[53] -ne 34036",
    "`$Manifest.handlers.authentication[54] -ne 12112",
    "`$Manifest.handlers.authentication[55] -ne 14014",
    "`$Manifest.handlers.authentication[56] -ne 46016",
    "`$Manifest.handlers.authentication[57] -ne 34034",
    "`$Manifest.handlers.authentication[58] -ne 14120",
    "`$Manifest.handlers.authentication[59] -ne 13012",
    "`$Manifest.handlers.authentication[79] -ne 13052",
    "`$Manifest.handlers.authentication[80] -ne 13060",
    "`$Manifest.handlers.authentication[81] -ne 50002",
    "`$Manifest.handlers.authentication[82] -ne 50018",
    "`$Manifest.handlers.authentication[98] -ne 35014",
    "`$Manifest.handlers.authentication[99] -ne 54030",
    "`$Manifest.handlers.authentication[100] -ne 54032",
    "`$Manifest.handlers.authentication[101] -ne 54300",
    "`$Manifest.handlers.authentication[102] -ne 54034",
    "`$Manifest.handlers.authentication[103] -ne 17018",
    "`$Manifest.handlers.authentication[104] -ne 24014",
    "`$Manifest.handlers.authentication[105] -ne 13054",
    "`$Manifest.handlers.authentication[106] -ne 54038",
    "`$Manifest.handlers.authentication[107] -ne 15024",
    "`$Manifest.handlers.authentication[108] -ne 19030",
    "`$Manifest.handlers.authentication[109] -ne 32042",
    "`$Manifest.handlers.authentication[110] -ne 56002",
    "`$Manifest.handlers.authentication[111] -ne 44016",
    "`$Manifest.handlers.authentication[112] -ne 44024",
    "'game_port'",
    "'gateway_port'",
    "'authentication'",
    "'local_session_config_sha256'",
    "'schema_sha256'",
    "('initialization-login-' + `$RunId)",
    "'enabled_phases'",
    "'v5_server.business.h07_initialization'",
    "'v5_server.business.h07_progression'",
    "'v5_server.business.h07_local_initialization'",
    "'v5_server.business.h07_daily_sign_rewards'",
    "'v5_server.business.h07_continuous_rewards'",
    "'v5_server.business.h07_account_snapshot'",
    "'v5_server.business.h07_settings_store'",
    "'v5_server.business.h07_navigation'",
    "'v5_server.business.h07_archive_texts'",
    "'v5_server.business.h07_trust_gifts'",
    "'v5_server.business.h07_role_transactions'",
    "'v5_server.business.h07_favor_gifts'",
    "'v5_server.business.h07_role_stories'",
    "'v5_server.business.h07_role_collections'",
    "'v5_server.business.h07_role_archive_rules'",
    "'v5_server.business.h07_task_rewards'",
    "'v5_server.business.h07_local_resources'",
    "'v5_server.business.h07_station_shop'",
    "'v5_server.business.h07_character_growth'",
    "'v5_server.business.h07_character_growth_rules'",
    "'v5_server.business.h07_passport'",
    "'v5_server.business.h07_mail_attachments'",
    "'v5_server.business.h07_client_guides'",
    "'v5_server.business.h07_equipment'",
    "'v5_server.business.h07_equipment_rules'",
    "'v5_server.business.h07_servants'",
    "'v5_server.business.h07_servants_rules'",
    "'v5_server.business.h07_gear_rpc'",
    "'v5_server.business.h07_chips'",
    "'v5_server.business.h07_chips_rules'",
    "v5_server\business\h07_daily_sign_rewards.py",
    "v5_server\business\h07_continuous_rewards.py",
    "v5_server\business\h07_account_snapshot.py",
    "v5_server\business\h07_settings_store.py",
    "v5_server\business\h07_navigation.py",
    "v5_server\business\h07_archive_texts.py",
    "v5_server\business\h07_trust_gifts.py",
    "v5_server\business\h07_role_transactions.py",
    "v5_server\business\h07_favor_gifts.py",
    "v5_server\business\h07_role_stories.py",
    "v5_server\business\h07_role_collections.py",
    "v5_server\business\h07_role_archive_rules.py",
    "v5_server\business\h07_task_rewards.py",
    "v5_server\business\h07_local_resources.py",
    "v5_server\business\h07_station_shop.py",
    "v5_server\business\h07_character_growth.py",
    "v5_server\business\h07_character_growth_rules.py",
    "v5_server\business\h07_passport.py",
    "v5_server\business\h07_mail_attachments.py",
    "v5_server\business\h07_client_guides.py",
    "v5_server\business\h07_equipment.py",
    "v5_server\business\h07_equipment_rules.py",
    "v5_server\business\h07_servants.py",
    "v5_server\business\h07_servants_rules.py",
    "v5_server\business\h07_gear_rpc.py",
    "v5_server\business\h07_chips.py",
    "v5_server\business\h07_chips_rules.py",
    '$Value.format_version -ne 5',
    'format-version 5 object',
    "'content_config_sha256'",
    "'seed_sha256'",
    "'login_plan_sha256'",
    "'settings_store_config_sha256'",
    "'navigation_catalog_sha256'",
    "'progression_catalog_sha256'",
    "'daily_sign_asset_sha256'",
    "'seven_day_activity_asset_sha256'",
    "'reward_capture_sha256'",
    "'role_gift_rules_sha256'",
    "`$taskConfig.format_version -ne 7",
    "'progression_catalog'",
    "v5_server\business\h07_progression.py",
    "`$taskGameInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Normal",
    "`$taskStartInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden",
    "`$taskStartInfo.CreateNoWindow = `$true",
    "`$taskGameInfo.EnvironmentVariables['http_proxy'] = `$taskProxy",
    "`$taskGameInfo.EnvironmentVariables['https_proxy'] = `$taskProxy",
    "`$taskGameInfo.EnvironmentVariables['all_proxy'] = `$taskProxy",
    "`$taskGameInfo.EnvironmentVariables['no_proxy'] = ''",
    '-Mode Verify -Child -RunId $taskVerifyRunId -SeedSHA $Plan.local_sdk_cache_seed_sha256',
    "observed_request = 'EXPECTED GET https://prod-api-activity.ys4fun.com/skzy-activity/gateway/get?action=server&version=307&mixId=<local>; route only, not observed'",
    'expected_http_status = 200',
    'gateway_login_acceptance = $false',
    'sdk_acceptance_confirmed = $false',
    "`$Plan.cache_initializer_sha256 -cne 'b4235180eb50ace9ee9c359a9cacb5119b1978cff29cef2936c24b230e8d111e'",
    'Assert-TaskPlainPath',
    '[IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)',
    'ReparsePoint',
    'HOMEDRIVE','HOMEPATH','PSModulePath'
)
foreach ($taskRequiredText in $taskRequiredStatic) {
    if (-not $taskText.Contains($taskRequiredText)) { throw ('Launcher source contract missing: ' + $taskRequiredText) }
}
if ($taskText -match '(?i)restore-client-sdk-cache|\-Mode\s+Restore') {
    throw 'InitializationLogin may Verify the SDK cache but must not restore or rewrite it.'
}
if (-not $taskText.Contains('-Mode Verify -Child -RunId $taskVerifyRunId -SeedSHA $Plan.local_sdk_cache_seed_sha256')) {
    throw 'InitializationLogin must call the pinned SDK cache initializer in Verify mode.'
}
if ($taskText -match '(?i)ys_prefs\.json|\-Mode Apply|Split-Path\s+-LiteralPath') {
    throw 'Launcher contains a forbidden client preference/cache mutation path or ambiguous path-splitting reference.'
}
$taskCommands = @($taskAst.FindAll({ param($node) $node -is [Management.Automation.Language.CommandAst] }, $true))
$taskForbiddenCommands = @('Start-Process','Stop-Process','taskkill.exe','Import-Certificate','Remove-Item',
    'New-NetFirewallRule','Remove-NetFirewallRule','Copy-Item','Move-Item','Get-Content','Set-Content','Out-File')
if (@($taskCommands | Where-Object { $_.GetCommandName() -in $taskForbiddenCommands }).Count -ne 0) {
    throw 'Launcher must not shell-launch, terminate processes, mutate certificates/firewall, copy/delete files, or use unbounded content commands.'
}
$taskGameLaunch = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and $node.GetCommandName() -ceq 'Start-TaskOwnedProcess' -and $node.Extent.Text -match '\$taskGameInfo'
}, $true))
$taskCacheVerifyCall = $taskText.IndexOf('-Mode Verify -Child -RunId $taskVerifyRunId -SeedSHA $Plan.local_sdk_cache_seed_sha256', [StringComparison]::Ordinal)
$taskClientCall = $taskText.IndexOf('Start-TaskOwnedProcess $taskGameInfo', [StringComparison]::Ordinal)
if ($taskGameLaunch.Count -ne 1 -or $taskCacheVerifyCall -lt 0 -or $taskClientCall -lt 0 -or $taskCacheVerifyCall -ge $taskClientCall) {
    throw 'SDK cache Verify must precede the one visible, owned client launch.'
}
$taskCaseCount++

$taskOutputCommands = Find-TaskTopLevelCommands 'Write-Output'
if ($taskOutputCommands.Count -ne 1 -or $taskOutputCommands[0].Extent.Text -notmatch 'Run directory:') {
    throw 'Launcher stdout must expose only its run directory.'
}
if ($taskOutputCommands[0].Extent.StartOffset -ge $taskText.IndexOf('Wait-TaskHelperProcess $taskHelper', [StringComparison]::Ordinal)) {
    throw 'Launcher must print the run directory before waiting for its isolated helper.'
}
if ($taskText -match 'Write-Output[^\r\n]*(sdk_token|sdk_user_id|local_seed_id|local_sdk_cache_seed_sha256|cache_content_sha256|mix_user_id|mix_token|identity_id|phone|password|sid)') {
    throw 'Launcher stdout must not expose SDK credentials, account fields, Mix identity values, or cache metadata.'
}
$taskCaseCount++

$taskChildSupportText = @()
foreach ($taskSupportName in @('Assert-TaskPlainPath','Write-TaskJsonCreateNew','Get-TaskFailureMetadata','Write-TaskSafeFailure')) {
    $taskSupportAsts = @($taskAst.FindAll({ param($node)
        $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq $taskSupportName
    }, $true))
    if ($taskSupportAsts.Count -ne 1) { throw ('Missing child receipt support function: ' + $taskSupportName) }
    $taskChildSupportText += $taskSupportAsts[0].Extent.Text
}
$taskChildTryAsts = @($taskAst.FindAll({ param($node)
    if ($node -isnot [Management.Automation.Language.TryStatementAst]) { return $false }
    if ($null -eq $node.Body) { return $false }
    return $node.Extent.Text.Contains('Write-TaskSafeFailure $taskFailurePath $taskStage $_') -and
        $node.Body.Extent.Text.Contains('Get-TaskActualProfile $taskOwner $taskRunTemp')
}, $true))
if ($taskChildTryAsts.Count -ne 1) { throw 'Expected one receipt-writing child preflight try block.' }
$taskChildHarnessHeader = @"
param([string]`$ManagedRun,[string]`$FailureStage)
`$ErrorActionPreference = 'Stop'
`$taskRun = `$ManagedRun
`$taskRunTemp = Join-Path `$taskRun 'temp'
`$taskFailurePath = Join-Path `$taskRun 'failure.json'
`$taskStage = 'child_preflight'
`$RunId = 'c1c781d4-e0c5-4c10-90b3-dbd80f860938'
`$taskRoot = `$ManagedRun
`$taskDataRoot = `$ManagedRun
`$taskOutputParent = [IO.Path]::GetDirectoryName(`$ManagedRun)
`$taskDeployment = `$null
`$taskPlanPath = Join-Path `$taskDataRoot 'sdk-initialization-login.json'
`$taskMaximumPlanBytes = 32768
`$taskExpectedProfile = 'C:\Users\AGLocalLab'
`$taskExpectedLocal = Join-Path `$taskExpectedProfile 'AppData\Local'
`$taskExpectedHomeDrive = [IO.Path]::GetPathRoot(`$taskExpectedProfile).TrimEnd('\')
`$taskExpectedHomePath = `$taskExpectedProfile.Substring(`$taskExpectedHomeDrive.Length)
`$env:USERPROFILE = `$taskExpectedProfile
`$env:APPDATA = Join-Path `$taskExpectedProfile 'AppData\Roaming'
`$env:LOCALAPPDATA = `$taskExpectedLocal
`$env:HOMEDRIVE = 'C:'
`$env:HOMEPATH = '\Users\AGLocalLab'
`$env:TEMP = `$taskRunTemp
`$env:TMP = `$taskRunTemp
function Get-TaskJsonFile {
    param([string]`$Path,[long]`$MaximumBytes,[switch]`$AllowBom)
    if (`$Path -ceq `$taskPlanPath) {
        if (`$FailureStage -ceq 'plan_load') { throw [IO.IOException]::new('Synthetic child plan load failure.') }
        return [pscustomobject]@{synthetic=`$true}
    }
    throw 'Unexpected child receipt fixture read.'
}
function Assert-TaskRoutePlan { param([object]`$Plan) }
function Assert-TaskMixStaticBindings {
    param([object]`$Plan)
    [IO.File]::WriteAllText((Join-Path `$taskRun 'static-preflight-attempted.json'), 'called')
    if (`$FailureStage -ceq 'static_bindings') { throw [IO.IOException]::new('Synthetic child static preflight failure.') }
    throw 'Static bindings were not expected to run for this child failure stage.'
}
function Assert-TaskMixIdentityBinding {
    [IO.File]::WriteAllText((Join-Path `$taskRun 'identity-attempted.json'), 'called')
    throw 'Identity verification must not run after static preflight failure.'
}
function Get-TaskActualProfile {
    [IO.File]::WriteAllText((Join-Path `$taskRun 'profile-attempted.json'), 'called')
    throw 'Profile inspection must not run after static preflight failure.'
}
function Invoke-TaskSdkCacheVerify {
    [IO.File]::WriteAllText((Join-Path `$taskRun 'cache-attempted.json'), 'called')
    throw 'Cache verification must not run after static preflight failure.'
}
function Start-TaskOwnedProcess {
    [IO.File]::WriteAllText((Join-Path `$taskRun 'client-start-attempted.json'), 'called')
    throw 'Client start must not run after static preflight failure.'
}
"@
$taskChildHarnessText = $taskChildHarnessHeader + "`n" + ($taskChildSupportText -join "`n") + "`n" + $taskChildTryAsts[0].Extent.Text + "`n"
$taskChildTestRoot = Join-Path ([IO.Path]::GetTempPath()) ('ag-mix-child-preflight-' + [Guid]::NewGuid().ToString('D'))
$taskChildHarnessPath = Join-Path $taskChildTestRoot 'synthetic-child-preflight.ps1'
New-Item -Path $taskChildTestRoot -ItemType Directory | Out-Null
try {
    [IO.File]::WriteAllText($taskChildHarnessPath, $taskChildHarnessText, [Text.Encoding]::ASCII)
    if ($PSVersionTable.PSEdition -eq 'Core') { $taskChildTestShell = Join-Path $PSHOME 'pwsh.exe' }
    else { $taskChildTestShell = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' }
    foreach ($taskFailureStage in @('plan_load','static_bindings')) {
        $taskChildTestRun = Join-Path $taskChildTestRoot ('initialization-login-' + [Guid]::NewGuid().ToString('D'))
        $taskChildTestTemp = Join-Path $taskChildTestRun 'temp'
        New-Item -Path $taskChildTestRun -ItemType Directory | Out-Null
        New-Item -Path $taskChildTestTemp -ItemType Directory | Out-Null
        & $taskChildTestShell -NoProfile -NonInteractive -EP Bypass -File $taskChildHarnessPath -ManagedRun $taskChildTestRun -FailureStage $taskFailureStage 2>&1 | Out-Null
        $taskChildHarnessExit = $LASTEXITCODE
        if ($taskChildHarnessExit -ne 1) { throw ('Synthetic child ' + $taskFailureStage + ' must exit with its safe failure receipt.') }
        $taskChildFailurePath = Join-Path $taskChildTestRun 'failure.json'
        $taskChildFailure = Get-TaskJsonFile $taskChildFailurePath 8192
        if (-not (Test-TaskExactFields $taskChildFailure @('format_version','code','stage','metadata')) -or
            $taskChildFailure.format_version -ne 1 -or $taskChildFailure.code -cne 'INITIALIZATION_LOGIN_FAILED' -or
            $taskChildFailure.stage -cne $taskFailureStage -or
            -not (Test-TaskExactFields $taskChildFailure.metadata @('error_category','exception_hresult','script_line')) -or
            $taskChildFailure.metadata.error_category -isnot [string] -or
            -not (Test-TaskIntegerValue $taskChildFailure.metadata.exception_hresult) -or
            -not (Test-TaskIntegerValue $taskChildFailure.metadata.script_line)) {
            throw ('Synthetic child ' + $taskFailureStage + ' did not write the exact bounded failure receipt.')
        }
        foreach ($taskForbiddenMarker in @('identity-attempted.json','profile-attempted.json','cache-attempted.json','client-start-attempted.json')) {
            if (Test-Path -LiteralPath (Join-Path $taskChildTestRun $taskForbiddenMarker)) {
                throw ('Child proceeded beyond ' + $taskFailureStage + ': ' + $taskForbiddenMarker)
            }
        }
        $taskStaticMarkerExists = Test-Path -LiteralPath (Join-Path $taskChildTestRun 'static-preflight-attempted.json')
        if (($taskFailureStage -ceq 'plan_load' -and $taskStaticMarkerExists) -or
            ($taskFailureStage -ceq 'static_bindings' -and -not $taskStaticMarkerExists)) {
            throw ('Synthetic child ' + $taskFailureStage + ' marker state is incorrect.')
        }
    }
} finally {
    Assert-TaskPlainPath $taskChildTestRoot
    $taskChildResolvedRoot = [IO.Path]::GetFullPath($taskChildTestRoot)
    $taskChildTempPrefix = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\'
    if (-not $taskChildResolvedRoot.StartsWith($taskChildTempPrefix, [StringComparison]::OrdinalIgnoreCase) -or
        [IO.Path]::GetFileName($taskChildResolvedRoot) -notmatch '\Aag-mix-child-preflight-[0-9a-f-]{36}\z') {
        throw 'Synthetic child receipt cleanup escaped its TEMP boundary.'
    }
    Remove-Item -LiteralPath $taskChildResolvedRoot -Recurse -Force
}
$taskCaseCount += 2
# The approved ancestor record predates prior_profile_matched. Its exact hash
# is checked separately; matching SID/profile/LocalLow must work without a
# fabricated newer flag. Stub only the file reader, never touch a real profile.
$taskOutputParent = 'D:\ag-local-lab\logs\5.3.1-307-321'
$taskPriorFixture = [pscustomobject]@{
    format_version=1;run_id=$taskPlan.prior_run_id;sid='S-1-5-21-111-222-333-1001';
    profile='C:\Users\AGLocalLab';local_low='C:\Users\AGLocalLab\AppData\LocalLow';
    game_hkcu_exists=$true;game_profile_exists=$true;client_started=$false;created_utc='synthetic'
}
function Get-TaskJsonFile {
    param([string]$Path,[long]$MaximumBytes,[switch]$AllowBom)
    if ($Path -cne (Join-Path (Join-Path $taskOutputParent $taskPlan.prior_run_id) 'profile-probe.json')) {
        throw 'Only the synthetic ancestor reader is permitted.'
    }
    return $taskPriorFixture
}
$taskActualProfileFixture=[pscustomobject]@{sid=$taskPriorFixture.sid;profile=$taskPriorFixture.profile;local_low=$taskPriorFixture.local_low}
Assert-TaskPriorProfileMatch $taskPlan $taskActualProfileFixture
$taskCaseCount++
foreach($taskField in @('sid','profile','local_low')) {
    $taskBadProfile=Copy-TaskJsonValue $taskActualProfileFixture
    $taskBadProfile.$taskField='synthetic-mismatch'
    Assert-TaskRejected { Assert-TaskPriorProfileMatch $taskPlan $taskBadProfile } ('ancestor-'+$taskField)
    $taskCaseCount++
}

$taskDefinedFunctions = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst]
}, $true) | ForEach-Object { $_.Name })
$taskCustomCalls = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and
        $node.GetCommandName() -cmatch '\A[A-Za-z][A-Za-z0-9]*-Task[A-Za-z0-9-]*\z'
}, $true) | ForEach-Object { $_.GetCommandName() } | Sort-Object -Unique)
$taskMissingFunctions = @($taskCustomCalls | Where-Object { -not ($taskDefinedFunctions -ccontains $_) })
if ($taskMissingFunctions.Count -ne 0) {
    throw ('Launcher custom command dependency is undefined: ' + ($taskMissingFunctions -join ','))
}
$taskMixIdentityFunction = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Assert-TaskMixIdentityObject'
}, $true))[0]
$taskMixIdentityParameterNames = @($taskMixIdentityFunction.Body.ParamBlock.Parameters | ForEach-Object { $_.Name.VariablePath.UserPath })
if (-not ($taskMixIdentityParameterNames -ccontains 'ExpectedSeedId') -or
    -not ($taskMixIdentityParameterNames -ccontains 'ExpectedSeedSHA256')) {
    throw 'Mix identity validation must receive both expected seed bindings explicitly.'
}
$taskMixIdentityFieldCalls = @($taskMixIdentityFunction.Body.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and $node.GetCommandName() -ceq 'Get-TaskObjectField'
}, $true))
if ($taskMixIdentityFieldCalls.Count -lt 9) { throw 'Mix identity fields must use the compatible JSON object reader.' }
$taskMixBindingFunction = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Assert-TaskMixIdentityBinding'
}, $true))[0]
$taskMixBindingParameters = @($taskMixBindingFunction.Body.ParamBlock.Parameters | ForEach-Object { $_.Name.VariablePath.UserPath })
if ($taskMixBindingParameters -ccontains 'MasterSHA256') { throw 'Child identity binding must never receive or read the private master hash.' }
$taskMixStaticFunction = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Assert-TaskMixStaticBindings'
}, $true))[0]
$taskMixStaticBody = $taskMixStaticFunction.Body.Extent.Text
$taskMixIdentityReadOffset = $taskMixStaticBody.IndexOf('Read-TaskBoundedBytes $taskMixIdentityPath', [StringComparison]::Ordinal)
$taskMixIdentityCallOffset = $taskMixStaticBody.IndexOf('Assert-TaskMixIdentityBinding $Plan $taskManifest.artifacts.local_mix_identity $taskSeed $taskMixIdentity $taskMixIdentityCopyHash', [StringComparison]::Ordinal)
if ($taskMixIdentityReadOffset -lt 0 -or $taskMixIdentityCallOffset -le $taskMixIdentityReadOffset -or
    $taskMixStaticBody.Contains('Get-TaskBoundFileHash $taskMixIdentityMasterPath') -or
    $taskMixStaticBody.Contains('Get-TaskBoundFileHash $taskSessionConfigMasterPath') -or
    $taskMixStaticBody.Contains('Get-TaskBoundFileHash $taskContentConfigMasterPath') -or
    $taskMixStaticBody.Contains('Get-TaskBoundFileHash $taskSeedMasterPath') -or
    $taskMixStaticBody.Contains('Get-TaskBoundFileHash $taskLoginPlanMasterPath') -or
    $taskMixStaticBody.Contains('Get-TaskBoundFileHash $taskNavigationCatalogMasterPath') -or
    $taskMixStaticBody.Contains('Get-TaskBoundFileHash $taskProgressionCatalogMasterPath') -or
    $taskMixStaticBody.Contains('Get-TaskBoundFileHash $taskVoicePackageListMasterPath') -or
    $taskMixStaticBody.Contains('Get-TaskBoundFileHash $taskVoiceHashJaMasterPath') -or
    $taskMixStaticBody.Contains('Get-TaskBoundFileHash $taskVoiceHashZhMasterPath')) {
    throw 'Child static bindings must validate Lab copies and seed without reading any private QA master.'
}
if (-not $taskMixStaticBody.Contains('Assert-TaskInitializationJsonCopies $Plan') -or
    -not $taskMixStaticBody.Contains('Assert-TaskNavigationCatalogCopy $Plan') -or
    -not $taskMixStaticBody.Contains('Assert-TaskProgressionCatalogCopy $Plan')) {
    throw 'Child static bindings must verify initialization JSON and catalog Lab copies before profile access.'
}
$taskInitializationCopiesFunction = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Assert-TaskInitializationJsonCopies'
}, $true))[0]
$taskInitializationCopiesBody = $taskInitializationCopiesFunction.Body.Extent.Text
if (-not $taskInitializationCopiesBody.Contains('Read-TaskBoundedBytes $taskCopy.Path $taskMaximumInitializationJsonBytes') -or
    $taskInitializationCopiesBody.Contains('$taskContentConfigMasterPath') -or
    $taskInitializationCopiesBody.Contains('$taskSeedMasterPath') -or
    $taskInitializationCopiesBody.Contains('$taskLoginPlanMasterPath')) {
    throw 'Child initialization JSON verification must use only bounded Lab copies, never private QA masters.'
}
$taskSessionReadOffset = $taskMixStaticBody.IndexOf('Read-TaskBoundedBytes $taskSessionConfigPath', [StringComparison]::Ordinal)
$taskSessionValidateOffset = $taskMixStaticBody.IndexOf('Assert-TaskAuthenticationSessionConfig $Plan $taskSessionConfig $taskMixIdentity', [StringComparison]::Ordinal)
$taskSchemaHashOffset = $taskMixStaticBody.IndexOf('Get-TaskBoundFileHash $taskSchemaPath $taskMaximumSchemaBytes', [StringComparison]::Ordinal)
if ($taskSessionReadOffset -le $taskMixIdentityCallOffset -or $taskSchemaHashOffset -le $taskSessionReadOffset -or
    $taskSessionValidateOffset -le $taskSchemaHashOffset) {
    throw 'Child static bindings must validate the local session copy and fixed protobuf schema after the Mix identity copy.'
}
$taskPrivateMasterFunction = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Assert-TaskMixPrivateMaster'
}, $true))[0]
if ($null -eq $taskPrivateMasterFunction -or
    -not $taskPrivateMasterFunction.Body.Extent.Text.Contains('Get-TaskBoundFileHash $taskMixIdentityMasterPath $taskMaximumMixIdentityBytes') -or
    -not $taskPrivateMasterFunction.Body.Extent.Text.Contains('Get-TaskBoundFileHash $taskSessionConfigMasterPath $taskMaximumMixIdentityBytes') -or
    -not $taskPrivateMasterFunction.Body.Extent.Text.Contains('Get-TaskBoundFileHash $taskContentConfigMasterPath $taskMaximumInitializationJsonBytes') -or
    -not $taskPrivateMasterFunction.Body.Extent.Text.Contains('Get-TaskBoundFileHash $taskSeedMasterPath $taskMaximumInitializationJsonBytes') -or
    -not $taskPrivateMasterFunction.Body.Extent.Text.Contains('Get-TaskBoundFileHash $taskLoginPlanMasterPath $taskMaximumInitializationJsonBytes') -or
    -not $taskPrivateMasterFunction.Body.Extent.Text.Contains('Get-TaskBoundFileHash $taskSettingsStoreConfigMasterPath $taskMaximumSettingsStoreConfigBytes') -or
    -not $taskPrivateMasterFunction.Body.Extent.Text.Contains('Get-TaskBoundFileHash $taskNavigationCatalogMasterPath $taskMaximumNavigationCatalogBytes') -or
    -not $taskPrivateMasterFunction.Body.Extent.Text.Contains('Get-TaskBoundFileHash $taskProgressionCatalogMasterPath $taskMaximumProgressionCatalogBytes') -or
    -not $taskPrivateMasterFunction.Body.Extent.Text.Contains('Get-TaskBoundFileHash $taskVoicePackageListMasterPath $taskMaximumVoicePackageListBytes') -or
    -not $taskPrivateMasterFunction.Body.Extent.Text.Contains('Get-TaskBoundFileHash $taskVoiceHashJaMasterPath $taskMaximumVoiceHashJaBytes') -or
    -not $taskPrivateMasterFunction.Body.Extent.Text.Contains('Get-TaskBoundFileHash $taskVoiceHashZhMasterPath $taskMaximumVoiceHashZhBytes')) {
    throw 'Parent-only private master verification must hash all fixed QA source paths.'
}
$taskPrivateMasterCall = Find-TaskTopLevelCommands 'Assert-TaskMixPrivateMaster'
$taskCredentialCommands = Find-TaskTopLevelCommands 'Get-Credential'
$taskPreviewOffset = $taskText.IndexOf("if (-not `$Child -and `$Mode -eq 'Preview')", [StringComparison]::Ordinal)
$taskCredentialOffset = $taskCredentialCommands[0].Extent.StartOffset
$taskPrivateMasterOffset = if ($taskPrivateMasterCall.Count -eq 1) { $taskPrivateMasterCall[0].Extent.StartOffset } else { -1 }
$taskPrivateGuard = $null
if ($taskPrivateMasterCall.Count -eq 1) {
    $taskPrivateGuard = $taskPrivateMasterCall[0].Parent
    while ($null -ne $taskPrivateGuard -and $taskPrivateGuard -isnot [Management.Automation.Language.IfStatementAst]) { $taskPrivateGuard = $taskPrivateGuard.Parent }
}
if ($taskPrivateMasterOffset -lt 0 -or $taskPrivateMasterOffset -ge $taskPreviewOffset -or
    $taskPrivateMasterOffset -ge $taskCredentialOffset -or $null -eq $taskPrivateGuard -or
    $taskPrivateGuard.Extent.Text -notmatch '\Aif\s*\(\s*-not\s+\$Child\s*\)') {
    throw 'Parent must verify the private master inside parent-only preflight before Preview or credentials.'
}
$taskChildTryAsts = @($taskAst.FindAll({ param($node)
    if ($node -isnot [Management.Automation.Language.TryStatementAst]) { return $false }
    if ($null -eq $node.Body) { return $false }
    return $node.Extent.Text.Contains('Write-TaskSafeFailure $taskFailurePath $taskStage $_') -and
        $node.Body.Extent.Text.Contains('Get-TaskActualProfile $taskOwner $taskRunTemp')
}, $true))
if ($taskChildTryAsts.Count -ne 1) { throw 'Expected one receipt-writing child preflight try block.' }
$taskChildTryText = $taskChildTryAsts[0].Body.Extent.Text
$taskChildPlanOffset = $taskChildTryText.IndexOf('$taskPlan = Get-TaskJsonFile $taskPlanPath', [StringComparison]::Ordinal)
$taskChildStaticOffset = $taskChildTryText.IndexOf('$taskOwner = Assert-TaskMixStaticBindings $taskPlan', [StringComparison]::Ordinal)
$taskChildProfileOffset = $taskChildTryText.IndexOf('$taskProfile = Get-TaskActualProfile $taskOwner $taskRunTemp', [StringComparison]::Ordinal)
if ($taskChildPlanOffset -lt 0 -or $taskChildStaticOffset -le $taskChildPlanOffset -or $taskChildProfileOffset -le $taskChildStaticOffset) {
    throw 'Child plan and static preflight must run inside the receipt try before actual profile access.'
}
$taskStoreValidatorFunction = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Assert-TaskSettingsStoreConfig'
}, $true))[0]
$taskStoreValidatorParameters = @($taskStoreValidatorFunction.Body.ParamBlock.Parameters | ForEach-Object { $_.Name.VariablePath.UserPath })
$taskStoreValidatorMasterReads = @($taskStoreValidatorFunction.Body.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and $node.GetCommandName() -ceq 'Get-TaskBoundFileHash'
}, $true))
$taskStoreValidatorCopyReads = @($taskStoreValidatorFunction.Body.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and $node.GetCommandName() -ceq 'Read-TaskBoundedBytes'
}, $true))
$taskStaticHashReads = @($taskMixStaticFunction.Body.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and $node.GetCommandName() -ceq 'Get-TaskBoundFileHash'
}, $true))
$taskStaticHashSources = @($taskStaticHashReads | ForEach-Object { $_.CommandElements[1].Extent.Text })
$taskExpectedStaticHashSources = @(
    '$taskManifestPath','$taskSchemaPath','$taskInitializer','$taskSummaryPath',
    '(Join-Path $taskPriorRun $taskRecord.name)','$taskBinding.Path','$taskInputPath'
)
$taskStaticPrivateRootReads = @($taskMixStaticFunction.Body.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and
        $node.GetCommandName() -in @('Get-TaskBoundFileHash','Read-TaskBoundedBytes','Test-Path') -and
        $node.Extent.Text.Contains('$taskConfigSourceRoot')
}, $true))
if (-not ($taskStoreValidatorParameters -ccontains 'InspectStoreDirectory') -or
    -not $taskStoreValidatorFunction.Body.Extent.Text.Contains('if ($InspectStoreDirectory)') -or
    -not $taskStoreValidatorFunction.Body.Extent.Text.Contains('Assert-TaskPlainPath $taskStoreParent') -or
    $taskStoreValidatorCopyReads.Count -ne 1 -or
    $taskStoreValidatorCopyReads[0].Extent.Text -cne 'Read-TaskBoundedBytes $taskSettingsStoreConfigPath $taskMaximumSettingsStoreConfigBytes' -or
    -not (Test-TaskExactStringSequence $taskStaticHashSources $taskExpectedStaticHashSources) -or
    $taskStaticPrivateRootReads.Count -ne 0) {
    throw 'Settings-store directory inspection must be an explicit optional service-side check.'
}
if ($taskStoreValidatorMasterReads.Count -ne 0) {
    throw 'Shared settings-store validation must never read a private QA master; its hash is verified in the parent-only validator.'
}
$taskCaseCount++
$taskMixStaticSettingsCall = $taskMixStaticFunction.Body.Extent.Text
if (-not $taskMixStaticSettingsCall.Contains('Assert-TaskSettingsStoreConfig $Plan -InspectStoreDirectory:$InspectStoreDirectory')) {
    throw 'Static preflight must forward its directory-inspection switch to settings-store validation.'
}
$taskMixStaticCalls = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and $node.GetCommandName() -ceq 'Assert-TaskMixStaticBindings'
}, $true))
$taskParentMixStaticCalls = @($taskMixStaticCalls | Where-Object { $_.Extent.Text.Contains('-InspectStoreDirectory') })
$taskChildMixStaticCalls = @($taskMixStaticCalls | Where-Object { -not $_.Extent.Text.Contains('-InspectStoreDirectory') })
if ($taskMixStaticCalls.Count -ne 3 -or $taskParentMixStaticCalls.Count -ne 1 -or $taskChildMixStaticCalls.Count -ne 2 -or
    $taskChildMixStaticCalls[0].Extent.Text -cne 'Assert-TaskMixStaticBindings $taskPlan -VerifyClientFiles:$false' -or
    $taskChildMixStaticCalls[1].Extent.Text -cne 'Assert-TaskMixStaticBindings $taskPlan') {
    throw 'Parent-only directory inspection and final child clone-input verification must remain separate.'
}
$taskParentStoreGuard = $taskParentMixStaticCalls[0].Parent
while ($null -ne $taskParentStoreGuard -and $taskParentStoreGuard -isnot [Management.Automation.Language.IfStatementAst]) {
    $taskParentStoreGuard = $taskParentStoreGuard.Parent
}
if ($null -eq $taskParentStoreGuard -or $taskParentStoreGuard.Extent.Text -notmatch '\Aif\s*\(\s*-not\s+\$Child\s*\)') {
    throw 'The directory-inspection switch must be inside the parent-only preflight branch.'
}
$taskCaseCount++
foreach ($taskVariableName in @('$taskMixIdentityPath','$taskMixIdentityMasterPath','$taskSessionConfigPath',
    '$taskSessionConfigMasterPath','$taskVoicePackageListPath','$taskVoiceHashJaPath','$taskVoiceHashZhPath',
    '$taskVoicePackageListMasterPath','$taskVoiceHashJaMasterPath','$taskVoiceHashZhMasterPath',
    '$taskMaximumVoicePackageListBytes','$taskMaximumVoiceHashJaBytes','$taskMaximumVoiceHashZhBytes',
    '$taskContentConfigPath','$taskInitializationSeedPath','$taskLoginPlanPath',
    '$taskContentConfigMasterPath','$taskSeedMasterPath','$taskLoginPlanMasterPath','$taskMaximumInitializationJsonBytes',
    '$taskProgressionCatalogPath','$taskProgressionCatalogMasterPath','$taskMaximumProgressionCatalogBytes',
    '$taskSchemaPath','$taskMaximumSchemaBytes','$taskMaximumMixIdentityBytes')) {
    if ($taskText -notmatch ('(?m)^' + [regex]::Escape($taskVariableName) + '\s*=')) {
        throw ('Launcher top-level binding is missing: ' + $taskVariableName)
    }
}
if ($taskText -match '\.(Kill|KillProcess)\s*\(' -or $taskText -match 'GetProcessById') {
    throw 'Launcher must use only its owned process handles and never kill by PID.'
}
$taskCaseCount++

# Exercise the real certificate verification call with a PS5.1-written receipt.
# This uses only new ordinary files under TEMP, with synthetic SID/certificate data.
$taskTrustAst = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Invoke-TaskCertificateVerify'
}, $true))[0]
$taskTrustReads = @($taskTrustAst.Body.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and $node.GetCommandName() -ceq 'Get-TaskJsonFile'
}, $true))
if ($taskTrustReads.Count -ne 1 -or $taskTrustReads[0].Extent.Text -cnotmatch '16384 -AllowBom\z') {
    throw 'Only the legacy certificate receipt reader must explicitly permit BOM.'
}
$taskCaseCount++
$taskTrustCaseCount = & {
    foreach ($taskName in @('Assert-TaskPlainPath','Read-TaskBoundedBytes','Get-TaskJsonFile','Invoke-TaskCertificateVerify')) {
        $taskFunction = @($taskAst.FindAll({ param($node)
            $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq $taskName
        }, $true))[0]
        . ([scriptblock]::Create($taskFunction.Extent.Text))
    }
    $taskOutputParent = Join-Path ([IO.Path]::GetTempPath()) ('ag-token-trust-test-' + [Guid]::NewGuid().ToString('D'))
    $taskShell = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
    $taskFixtureTool = Join-Path $taskOutputParent 'synthetic-trust.ps1'
    $taskCount = 0
    New-Item -Path $taskOutputParent -ItemType Directory | Out-Null
    try {
        $taskFixtureSource = @'
param([string]$Mode,[switch]$Child,[string]$RunId)
$ErrorActionPreference = 'Stop'
$taskReceipt = @{format_version=1;mode='Verify';sid='S-1-5-21-111-222-333-1001';thumbprint=('A'*40);certificate_sha256=('b'*64);store='CurrentUser/Root';verified=$true;client_started=$false}
$taskRun = Join-Path $PSScriptRoot ('cert-' + $RunId)
$taskReceipt | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskRun 'trust-result.json') -Encoding UTF8
'@
        [IO.File]::WriteAllText($taskFixtureTool, $taskFixtureSource, [Text.Encoding]::ASCII)
        $taskOwner = [pscustomobject]@{sid='S-1-5-21-111-222-333-1001'}
        $taskId = Invoke-TaskCertificateVerify $taskFixtureTool ('A'*40) ('b'*64) $taskOwner
        $taskReceiptPath = Join-Path (Join-Path $taskOutputParent ('cert-' + $taskId)) 'trust-result.json'
        $taskReceiptBytes = [IO.File]::ReadAllBytes($taskReceiptPath)
        if ($taskReceiptBytes[0] -ne 239 -or $taskReceiptBytes[1] -ne 187 -or $taskReceiptBytes[2] -ne 191) {
            throw 'The synthetic PS5.1 receipt must contain a UTF-8 BOM.'
        }
        $taskCount++
        Assert-TaskRejected { Get-TaskJsonFile $taskReceiptPath 16384 } 'strict-reader-still-rejects-bom'
        $taskCount++
        Assert-TaskRejected { Get-TaskJsonFile $taskReceiptPath 8 -AllowBom } 'bom-receipt-still-bounded'
        $taskCount++
        Assert-TaskRejected { Invoke-TaskCertificateVerify $taskFixtureTool ('C'*40) ('b'*64) $taskOwner } 'bom-wrong-thumbprint'
        $taskCount++
        Assert-TaskRejected { Invoke-TaskCertificateVerify $taskFixtureTool ('A'*40) ('d'*64) $taskOwner } 'bom-wrong-certificate-hash'
        $taskCount++
        Assert-TaskRejected { Invoke-TaskCertificateVerify $taskFixtureTool ('A'*40) ('b'*64) ([pscustomobject]@{sid='synthetic-other-user'}) } 'bom-wrong-sid'
        $taskCount++
        Assert-TaskRejected { ConvertFrom-TaskUtf8Bytes ([byte[]]@(239,187,191,195,40)) -AllowBom } 'bom-invalid-utf8'
        $taskCount++
    } finally {
        # Exact generated TEMP directory, verified ordinary before recursive cleanup.
        Assert-TaskPlainPath $taskOutputParent
        $taskResolved = [IO.Path]::GetFullPath($taskOutputParent)
        $taskTempPrefix = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\'
        if (-not $taskResolved.StartsWith($taskTempPrefix, [StringComparison]::OrdinalIgnoreCase) -or
            [IO.Path]::GetFileName($taskResolved) -notmatch '\Aag-token-trust-test-[0-9a-f-]{36}\z') {
            throw 'Synthetic cleanup escaped its TEMP boundary.'
        }
        Remove-Item -LiteralPath $taskResolved -Recurse -Force
    }
    return $taskCount
}
$taskCaseCount += $taskTrustCaseCount

Write-Output ('Passed ' + $taskCaseCount + ' synthetic initialization login schema, AST and temporary-file cases; no lab, profile, registry, credentials, private QA inputs, SDK cache, service, or client was accessed.')
