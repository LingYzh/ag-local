# ASCII synthetic validation only. Never run the launcher or inspect the real lab/profile.
$ErrorActionPreference = 'Stop'
$taskSource = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\lab\start-client-token-login.ps1'))
$taskTokens = $null
$taskErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseFile($taskSource, [ref]$taskTokens, [ref]$taskErrors)
if (@($taskErrors).Count -ne 0) { throw 'Token-login launcher parse errors.' }
$taskText = [IO.File]::ReadAllText($taskSource)
if ($taskText -match '[^\x00-\x7F]') { throw 'Token-login launcher source must remain ASCII.' }

$taskPlanMode = 'tls-token-login'
$taskConfigSourceRoot = 'D:\ag-local\qa\h05\local-token-login-20261014-a'
$taskRepo = 'D:\ag-local'
$taskSeedPath = 'D:\ag-local-lab\data\5.3.1-307-321\local-sdk-cache-seed.json'
$taskPlanFields = @(
    'format_version','tuple','address','port','instance_id','manifest_sha256','prior_run_id','prior_summary_sha256',
    'probe_mode','certificate_thumbprint','certificate_der_sha256','trust_ownership_sha256','base_response_sha256','trust_tool_sha256',
    'open_certificate_thumbprint','open_certificate_der_sha256','open_trust_ownership_sha256','open_trust_tool_sha256',
    'update_response_sha256','resource_index_sha256','local_sdk_cache_seed_sha256','local_seed_id','cache_initializer_sha256',
    'sdk_token_response_sha256'
)
$taskManifestRootFields = @(
    'format_version','phase','disabled_phases','listeners','handlers','required_roles','artifacts','entry',
    'modules','runtime','environment','cwd','bootstrap'
)
$taskArtifactRoles = @(
    'sdk_probe_config','base_tls_certificate_pem','base_tls_private_key_pem','open_tls_certificate_pem',
    'open_tls_private_key_pem','sdk_base_response','sdk_update_response','sdk_resource_index','local_sdk_cache_seed',
    'sdk_token_response'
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
    'OBSERVE POST https://open.ys4fun.com/mix-sdk-api/pass/user/login'
    'POST https://open.ys4fun.com/sdk-api/pass/syscfg/getIndulgeLimitCfgInfo'
)

foreach ($taskName in @(
    'Test-TaskExactFields','Test-TaskExactStringSet','Test-TaskIntegerValue','Test-TaskSha256',
    'Assert-TaskRoutePlan','Assert-TaskTokenHealthIdentity','Get-TaskTokenSourceDirectory',
    'Assert-TaskTokenManifest','Assert-TaskTokenLoginConfig','Assert-TaskSeedObject','Get-TaskProtectedInputs',
    'Assert-TaskCacheVerificationRecord','Assert-TaskTokenClientReceipt','Assert-TaskPriorProfileMatch',
    'ConvertFrom-TaskUtf8Bytes','Test-TaskJsonHasDuplicateKeys','ConvertFrom-TaskJsonStrict'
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
    if (-not $taskRejected) { throw ('Unsafe synthetic token-login case accepted: ' + $CaseName) }
}

$taskCaseCount = 0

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
        probe_mode = 'tls-token-login'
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
        cache_initializer_sha256 = ('2' * 64)
        sdk_token_response_sha256 = ('3' * 64)
    }
    return Copy-TaskJsonValue $taskValue
}

$taskPlan = New-TaskSyntheticPlan
if (@($taskPlan.PSObject.Properties.Name).Count -ne 24) { throw 'Synthetic token-login plan must contain exactly 24 root keys.' }
Assert-TaskRoutePlan $taskPlan
$taskCaseCount++
foreach ($taskCase in @(
    'wrong-mode','wrong-app','wrong-resource','wrong-version','extra-tuple','wrong-address','wrong-port','boolean-port',
    'wrong-prior','wrong-case-instance','missing-key','extra-key','wrong-cased-key','bad-hash','bad-thumbprint',
    'bad-pinned-base-response','bad-seed-id','bad-token-response-hash'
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
    }
    Assert-TaskRejected { Assert-TaskRoutePlan $taskBad } ('plan-' + $taskCase)
    $taskCaseCount++
}

$taskHealth = [pscustomobject][ordered]@{
    instance = $taskPlan.instance_id
    manifest_sha256 = $taskPlan.manifest_sha256
    mode = 'tls-token-login'
    sdk_passed = $false
    hall_passed = $false
    business_passed = $false
    business_acceptance = $false
    local_sdk_cache_seed_sha256 = $taskPlan.local_sdk_cache_seed_sha256
    local_seed_id = $taskPlan.local_seed_id
    sdk_token_response_sha256 = $taskPlan.sdk_token_response_sha256
}
Assert-TaskTokenHealthIdentity $taskPlan $taskHealth
$taskCaseCount++
foreach ($taskCase in @('wrong-instance','wrong-manifest','wrong-mode','sdk-true','hall-true','business-true','acceptance-true',
    'wrong-seed-hash','wrong-seed-id','wrong-response-hash','extra-key','missing-key','wrong-cased-key')) {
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
        'extra-key' { $taskBadHealth | Add-Member -NotePropertyName extra -NotePropertyValue 'synthetic' }
        'missing-key' { $taskBadHealth.PSObject.Properties.Remove('sdk_token_response_sha256') }
        'wrong-cased-key' {
            $taskBadHealth.PSObject.Properties.Remove('instance')
            $taskBadHealth | Add-Member -NotePropertyName Instance -NotePropertyValue $taskHealth.instance
        }
    }
    Assert-TaskRejected { Assert-TaskTokenHealthIdentity $taskPlan $taskBadHealth } ('health-' + $taskCase)
    $taskCaseCount++
}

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

function New-TaskSyntheticManifest {
    $taskArtifacts = [ordered]@{}
    foreach ($taskRole in $taskArtifactRoles) {
        $taskPath = 'D:\ag-local-lab\data\5.3.1-307-321\synthetic-' + $taskRole
        $taskHash = '9' * 64
        if ($taskRole -eq 'sdk_probe_config') {
            $taskPath = Join-Path (Join-Path $taskConfigSourceRoot 'token-login-fixture') 'sdk-probe-config.json'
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
        $taskArtifacts[$taskRole] = [ordered]@{path=$taskPath;sha256=$taskHash}
    }
    return Copy-TaskJsonValue ([ordered]@{
        format_version = 1
        phase = 'sdk'
        disabled_phases = @('gateway','authentication','initialization','hall')
        listeners = @([ordered]@{capability='sdk';address='127.0.0.1';port=18183})
        handlers = [ordered]@{sdk=$taskHandlers}
        required_roles = $taskArtifactRoles
        artifacts = $taskArtifacts
        entry = 'v5_server.business.h05_tls_token_login'
        modules = [ordered]@{'v5_server.business.h05_tls_token_login'=[ordered]@{
            path=(Join-Path $taskRepo 'v5_server\business\h05_tls_token_login.py');sha256=('8' * 64)
        }}
        runtime = [ordered]@{executable=[ordered]@{path='D:\synthetic\python.exe';sha256=('7' * 64)};base_prefix='D:\synthetic'}
        environment = [ordered]@{SYSTEMROOT='C:\Windows'}
        cwd = Join-Path $taskConfigSourceRoot 'token-login-fixture'
        bootstrap = [ordered]@{path=(Join-Path $taskRepo 'v5_server\bootstrap\phase_runtime.py');sha256=('5' * 64)}
    })
}

$taskConfigSourcePath = Join-Path (Join-Path $taskConfigSourceRoot 'token-login-fixture') 'sdk-probe-config.json'
$taskConfigSourceDirectory = Get-TaskTokenSourceDirectory $taskConfigSourcePath
if ($taskConfigSourceDirectory -cne (Join-Path $taskConfigSourceRoot 'token-login-fixture')) { throw 'Valid synthetic source directory changed.' }
$taskCaseCount++
foreach ($taskPathCase in @(
    'outside-root','wrong-folder','wrong-file','traversal','extra-component'
)) {
    $taskBadPath = $taskConfigSourcePath
    switch ($taskPathCase) {
        'outside-root' { $taskBadPath = 'D:\unexpected\token-login-fixture\sdk-probe-config.json' }
        'wrong-folder' { $taskBadPath = Join-Path (Join-Path $taskConfigSourceRoot 'token_bad_name') 'sdk-probe-config.json' }
        'wrong-file' { $taskBadPath = Join-Path (Join-Path $taskConfigSourceRoot 'token-login-fixture') 'other.json' }
        'traversal' { $taskBadPath = Join-Path (Join-Path $taskConfigSourceRoot 'token-login-..') 'sdk-probe-config.json' }
        'extra-component' { $taskBadPath = Join-Path (Join-Path (Join-Path $taskConfigSourceRoot 'token-login-fixture') 'child') 'sdk-probe-config.json' }
    }
    Assert-TaskRejected { Get-TaskTokenSourceDirectory $taskBadPath } ('source-path-' + $taskPathCase)
    $taskCaseCount++
}

$taskManifest = New-TaskSyntheticManifest
Assert-TaskTokenManifest $taskPlan $taskManifest
$taskCaseCount++
foreach ($taskCase in @('wrong-phase','wrong-entry','future-enabled','wrong-listener-address','wrong-listener-port',
    'extra-listener','changed-handler','wrong-final-handler','wrong-policy-handler','extra-handler','missing-role','extra-role',
    'config-path','response-path','old-response-path','response-hash','seed-path','seed-hash','module-path','module-hash','extra-root','extra-artifact-key')) {
    $taskBadManifest = Copy-TaskJsonValue $taskManifest
    switch ($taskCase) {
        'wrong-phase' { $taskBadManifest.phase = 'gateway' }
        'wrong-entry' { $taskBadManifest.entry = 'v5_server.business.h05_tls_resources_probe' }
        'future-enabled' { $taskBadManifest.disabled_phases = @('gateway','authentication','initialization') }
        'wrong-listener-address' { $taskBadManifest.listeners[0].address = '0.0.0.0' }
        'wrong-listener-port' { $taskBadManifest.listeners[0].port = 18184 }
        'extra-listener' { $taskBadManifest.listeners += [pscustomobject]@{capability='gateway';address='127.0.0.1';port=18184} }
        'changed-handler' { $taskBadManifest.handlers.sdk[6] = 'GET https://open.ys4fun.com/sdk-api/pass/user/loginByToken' }
        'wrong-final-handler' { $taskBadManifest.handlers.sdk[8] = 'POST https://open.ys4fun.com/mix-sdk-api/pass/user/login' }
        'wrong-policy-handler' { $taskBadManifest.handlers.sdk[9] = 'GET https://open.ys4fun.com/sdk-api/pass/syscfg/getIndulgeLimitCfgInfo' }
        'extra-handler' { $taskBadManifest.handlers.sdk += 'GET https://example.invalid/' }
        'missing-role' { $taskBadManifest.required_roles = @($taskBadManifest.required_roles | Select-Object -Skip 1) }
        'extra-role' { $taskBadManifest.required_roles += 'unexpected' }
        'config-path' { $taskBadManifest.artifacts.sdk_probe_config.path = 'D:\unexpected\sdk-probe-config.json' }
        'response-path' { $taskBadManifest.artifacts.sdk_token_response.path = 'D:\unexpected\token-response.json' }
        'old-response-path' { $taskBadManifest.artifacts.sdk_token_response.path = Join-Path $taskConfigSourceRoot 'token-response.json' }
        'response-hash' { $taskBadManifest.artifacts.sdk_token_response.sha256 = '0' * 64 }
        'seed-path' { $taskBadManifest.artifacts.local_sdk_cache_seed.path = 'D:\unexpected\local-sdk-cache-seed.json' }
        'seed-hash' { $taskBadManifest.artifacts.local_sdk_cache_seed.sha256 = '0' * 64 }
        'module-path' { $taskBadManifest.modules.'v5_server.business.h05_tls_token_login'.path = 'D:\unexpected\module.py' }
        'module-hash' { $taskBadManifest.modules.'v5_server.business.h05_tls_token_login'.sha256 = 'BAD' }
        'extra-root' { $taskBadManifest | Add-Member -NotePropertyName extra -NotePropertyValue 'synthetic' }
        'extra-artifact-key' { $taskBadManifest.artifacts.sdk_probe_config | Add-Member -NotePropertyName source -NotePropertyValue 'synthetic' }
    }
    Assert-TaskRejected { Assert-TaskTokenManifest $taskPlan $taskBadManifest } ('manifest-' + $taskCase)
    $taskCaseCount++
}

$taskConfig = [pscustomobject][ordered]@{
    format_version = 1
    tuple = [pscustomobject][ordered]@{app=307;resource=321;version='5.3.1'}
    mode = 'tls-token-login'
    base_certificate_der_sha256 = $taskPlan.certificate_der_sha256
    open_certificate_der_sha256 = $taskPlan.open_certificate_der_sha256
    base_response_sha256 = $taskPlan.base_response_sha256
    update_response_sha256 = $taskPlan.update_response_sha256
    resource_index_sha256 = $taskPlan.resource_index_sha256
    local_sdk_cache_seed_sha256 = $taskPlan.local_sdk_cache_seed_sha256
    sdk_token_response_sha256 = $taskPlan.sdk_token_response_sha256
}
Assert-TaskTokenLoginConfig $taskPlan $taskManifest $taskConfig
$taskCaseCount++
foreach ($taskCase in @('extra-key','missing-key','wrong-mode','wrong-tuple','wrong-seed-hash','wrong-response-hash','wrong-base-cert','wrong-case-key')) {
    $taskBadConfig = Copy-TaskJsonValue $taskConfig
    switch ($taskCase) {
        'extra-key' { $taskBadConfig | Add-Member -NotePropertyName extra -NotePropertyValue 'synthetic' }
        'missing-key' { $taskBadConfig.PSObject.Properties.Remove('sdk_token_response_sha256') }
        'wrong-mode' { $taskBadConfig.mode = 'tls-token-probe' }
        'wrong-tuple' { $taskBadConfig.tuple.app = 308 }
        'wrong-seed-hash' { $taskBadConfig.local_sdk_cache_seed_sha256 = '0' * 64 }
        'wrong-response-hash' { $taskBadConfig.sdk_token_response_sha256 = '0' * 64 }
        'wrong-base-cert' { $taskBadConfig.base_certificate_der_sha256 = '0' * 64 }
        'wrong-case-key' {
            $taskBadConfig.PSObject.Properties.Remove('mode')
            $taskBadConfig | Add-Member -NotePropertyName Mode -NotePropertyValue 'tls-token-login'
        }
    }
    Assert-TaskRejected { Assert-TaskTokenLoginConfig $taskPlan $taskManifest $taskBadConfig } ('config-' + $taskCase)
    $taskCaseCount++
}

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
    mode = 'TokenLogin'
    client_started = $true
    client_start_utc = '2026-10-14T00:00:00.0000000Z'
    probe_mode = 'tls-token-login'
    probe_instance = $taskPlan.instance_id
    probe_manifest_sha256 = $taskPlan.manifest_sha256
    local_sdk_cache_seed_sha256 = $taskPlan.local_sdk_cache_seed_sha256
    local_seed_id = $taskPlan.local_seed_id
    sdk_token_response_sha256 = $taskPlan.sdk_token_response_sha256
    cache_verify_run_id = '65b01ab7-0411-4e30-bda7-23bedddfd6a4'
    base_certificate_verify_run_id = '77b642de-ae49-4713-a3df-7a8fe1b109ee'
    open_certificate_verify_run_id = '216d42ef-e1a2-4cbf-a1a2-26ac6612df00'
    critical_original_and_clone_inputs_verified = $true
    critical_client_inputs = $taskProtectedRows
    network_guard_verified = $true
    proxy_mode = 'loopback-process-environment-only'
    proxy_endpoint = 'http://127.0.0.1:18183'
    observed_request = 'EXPECTED POST https://open.ys4fun.com/sdk-api/pass/user/loginByToken; route only, not observed'
    expected_http_status = 200
    sdk_passed = $false
    hall_passed = $false
    business_passed = $false
    business_acceptance = $false
    token_login_acceptance = $false
}
Assert-TaskTokenClientReceipt $taskPlan $taskObservationRunId $taskClientRecord
$taskCaseCount++
foreach ($taskCase in @('accepted-token','wrong-status','wrong-proxy','wrong-seed','wrong-response-hash',
    'network-guard-off','missing-input','changed-input','extra-key','wrong-route')) {
    $taskBadRecord = Copy-TaskJsonValue $taskClientRecord
    switch ($taskCase) {
        'accepted-token' { $taskBadRecord.token_login_acceptance = $true }
        'wrong-status' { $taskBadRecord.expected_http_status = 400 }
        'wrong-proxy' { $taskBadRecord.proxy_endpoint = 'http://example.invalid:18183' }
        'wrong-seed' { $taskBadRecord.local_sdk_cache_seed_sha256 = '0' * 64 }
        'wrong-response-hash' { $taskBadRecord.sdk_token_response_sha256 = '0' * 64 }
        'network-guard-off' { $taskBadRecord.network_guard_verified = $false }
        'missing-input' { $taskBadRecord.critical_client_inputs = @($taskBadRecord.critical_client_inputs | Select-Object -Skip 1) }
        'changed-input' { $taskBadRecord.critical_client_inputs[0].SHA = '0' * 64 }
        'extra-key' { $taskBadRecord | Add-Member -NotePropertyName extra -NotePropertyValue 'synthetic' }
        'wrong-route' { $taskBadRecord.observed_request = 'POST https://open.ys4fun.com/sdk-api/pass/user/loginByToken' }
    }
    Assert-TaskRejected { Assert-TaskTokenClientReceipt $taskPlan $taskObservationRunId $taskBadRecord } ('client-record-' + $taskCase)
    $taskCaseCount++
}

$taskUtf8 = New-Object Text.UTF8Encoding($false, $true)
$taskValidJsonText = '{"outer":{"value":1},"items":[1,2]}'
$taskValidJsonBytes = $taskUtf8.GetBytes($taskValidJsonText)
$taskJson = ConvertFrom-TaskJsonStrict (ConvertFrom-TaskUtf8Bytes $taskValidJsonBytes)
if ($taskJson.outer.value -ne 1 -or @($taskJson.items).Count -ne 2) { throw 'Strict JSON synthetic fixture failed.' }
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
if ($taskCredentialCommands.Count -ne 1) { throw 'Only the TokenLogin parent may request the isolated Windows password.' }
$taskPreviewOffset = $taskText.IndexOf("if (-not `$Child -and `$Mode -eq 'Preview')", [StringComparison]::Ordinal)
$taskCredentialOffset = $taskCredentialCommands[0].Extent.StartOffset
if ($taskPreviewOffset -lt 0 -or $taskPreviewOffset -ge $taskCredentialOffset -or
    $taskText.Substring($taskPreviewOffset, $taskCredentialOffset - $taskPreviewOffset) -notmatch 'exit 0') {
    throw 'Preview must exit before any credential prompt.'
}
$taskCaseCount++

$taskRequiredStatic = @(
    "[ValidateSet('TokenLogin','Preview')][string]`$Mode = 'TokenLogin'",
    "`$taskPlanMode = 'tls-token-login'",
    "`$taskPlanPath = Join-Path `$taskDataRoot 'sdk-token-login.json'",
    "`$taskManifestPath = Join-Path `$taskDataRoot 'sdk-token-login-phase-manifest.json'",
    "`$taskConfigPath = Join-Path `$taskDataRoot 'sdk-token-login-config.json'",
    "`$taskSdkResponsePath = Join-Path `$taskDataRoot 'sdk-token-response.json'",
    "`$taskConfigSourceRoot = 'D:\ag-local\qa\h05\local-token-login-20261014-a'",
    "`$taskGameInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Normal",
    "`$taskStartInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden",
    "`$taskGameInfo.EnvironmentVariables['http_proxy'] = `$taskProxy",
    "`$taskGameInfo.EnvironmentVariables['https_proxy'] = `$taskProxy",
    "`$taskGameInfo.EnvironmentVariables['all_proxy'] = `$taskProxy",
    "`$taskGameInfo.EnvironmentVariables['no_proxy'] = ''",
    '-Mode Verify -Child -RunId $taskVerifyRunId -SeedSHA $Plan.local_sdk_cache_seed_sha256',
    "observed_request = 'EXPECTED POST https://open.ys4fun.com/sdk-api/pass/user/loginByToken; route only, not observed'",
    'expected_http_status = 200',
    'token_login_acceptance = $false',
    'sdk_acceptance_confirmed = $false',
    'Assert-TaskPlainPath',
    '[IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)',
    'ReparsePoint',
    'HOMEDRIVE','HOMEPATH','PSModulePath'
)
foreach ($taskRequiredText in $taskRequiredStatic) {
    if (-not $taskText.Contains($taskRequiredText)) { throw ('Launcher source contract missing: ' + $taskRequiredText) }
}
if ($taskText -match '(?i)app.?id|ys_prefs\.json|\-Mode Apply|Split-Path\s+-LiteralPath') {
    throw 'Launcher contains a forbidden app-ID/cache path or ambiguous path-splitting reference.'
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
if ($taskText -match 'Write-Output[^\r\n]*(sdk_token|sdk_user_id|local_seed_id|local_sdk_cache_seed_sha256|cache_content_sha256|phone|password|sid)') {
    throw 'Launcher stdout must not expose SDK credentials, account fields, identity, or cache metadata.'
}
$taskCaseCount++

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

Write-Output ('Passed ' + $taskCaseCount + ' synthetic token-login schema, AST and temporary-file cases; no lab, profile, registry, credentials, private QA inputs, SDK cache, service, or client was accessed.')
