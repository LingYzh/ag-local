# ASCII. Exercise extracted validators and source-contract AST only; never run the launcher.
$ErrorActionPreference = 'Stop'
$taskSource = 'D:\ag-local\tools\lab\start-client-token-observation.ps1'
$taskTokens = $null
$taskErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseFile($taskSource, [ref]$taskTokens, [ref]$taskErrors)
if (@($taskErrors).Count -ne 0) { throw 'Token observation launcher parse errors.' }
$taskText = [IO.File]::ReadAllText($taskSource)
if ($taskText -match '[^\x00-\x7F]') { throw 'Token observation launcher source must remain ASCII.' }

$taskPlanMode = 'tls-token-probe'
$taskConfigSourceRoot = 'D:\ag-local\qa\h05\local-token-20261014-a'
$taskConfigSourcePath = 'D:\ag-local\qa\h05\local-token-20261014-a\token-live-a\sdk-probe-config.json'
$taskConfigPath = 'D:\ag-local-lab\data\5.3.1-307-321\sdk-token-probe-config.json'
if ($taskConfigSourcePath -ceq $taskConfigPath) { throw 'The immutable manifest source and lab config copy must remain distinct paths.' }
$taskSeedPath = 'D:\ag-local-lab\data\5.3.1-307-321\local-sdk-cache-seed.json'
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

foreach ($taskName in @('Test-TaskExactFields','Assert-TaskRoutePlan','Assert-TaskTokenHealthIdentity',
    'Test-TaskTokenConfigSourcePath','Assert-TaskTokenManifest','Assert-TaskTokenProbeConfig','Get-TaskProtectedInputs',
    'Assert-TaskCacheVerificationRecord','Assert-TaskTokenClientReceipt')) {
    $taskFunctions = @($taskAst.FindAll({ param($node)
        $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $taskName
    }, $true))
    if ($taskFunctions.Count -ne 1) { throw ('Missing validator function: ' + $taskName) }
    . ([scriptblock]::Create($taskFunctions[0].Extent.Text))
}

function Copy-TaskJsonValue {
    param($Value)
    return ($Value | ConvertTo-Json -Depth 12 | ConvertFrom-Json)
}

function Assert-TaskRejected {
    param([scriptblock]$Action, [string]$CaseName)
    $taskRejected = $false
    try { & $Action } catch { $taskRejected = $true }
    if (-not $taskRejected) { throw ('Unsafe synthetic token observation case accepted: ' + $CaseName) }
}

$taskCaseCount = 0

function New-TaskSyntheticPlan {
    $taskPlanValue = [ordered]@{
        format_version = 1
        tuple = [ordered]@{app=307;resource=321;version='5.3.1'}
        address = '127.0.0.1'
        port = 18183
        instance_id = '16611360-ad73-4d96-9ed6-9d9e12c1d84a'
        manifest_sha256 = ('a' * 64)
        prior_run_id = '4a1f56a5-39c5-4ce6-abb0-e6a3482d6e28'
        prior_summary_sha256 = ('b' * 64)
        probe_mode = 'tls-token-probe'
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
    }
    return Copy-TaskJsonValue $taskPlanValue
}

$taskPlan = New-TaskSyntheticPlan
if (@($taskPlan.PSObject.Properties.Name).Count -ne 23) { throw 'Synthetic token plan must contain exactly 23 root keys.' }
Assert-TaskRoutePlan $taskPlan
$taskCaseCount++

$taskPlanCases = @(
    'wrong-mode','wrong-resource','wrong-prior','wrong-address','boolean-port','low-port','high-port','boolean-format',
    'boolean-app','string-resource','wrong-version','extra-tuple-field','missing-key','extra-key','invalid-instance',
    'uppercase-instance','wrong-cased-key','manifest_sha256','prior_summary_sha256','trust_ownership_sha256','trust_tool_sha256',
    'open_trust_ownership_sha256','open_trust_tool_sha256','certificate_thumbprint','certificate_der_sha256',
    'base_response_sha256','open_certificate_thumbprint','open_certificate_der_sha256','update_response_sha256',
    'resource_index_sha256','local_sdk_cache_seed_sha256','cache_initializer_sha256','local_seed_id'
)
foreach ($taskCase in $taskPlanCases) {
    $taskBad = Copy-TaskJsonValue $taskPlan
    switch ($taskCase) {
        'wrong-mode' { $taskBad.probe_mode = 'tls-resources' }
        'wrong-resource' { $taskBad.tuple.resource = 229 }
        'wrong-prior' { $taskBad.prior_run_id = 'efac80bc-f8a8-41e8-934d-9c4fa29b5a40' }
        'wrong-address' { $taskBad.address = '192.168.1.1' }
        'boolean-port' { $taskBad.port = $true }
        'low-port' { $taskBad.port = 1023 }
        'high-port' { $taskBad.port = 65536 }
        'boolean-format' { $taskBad.format_version = $true }
        'boolean-app' { $taskBad.tuple.app = $true }
        'string-resource' { $taskBad.tuple.resource = '321' }
        'wrong-version' { $taskBad.tuple.version = '5.3.2' }
        'extra-tuple-field' { $taskBad.tuple | Add-Member -NotePropertyName token -NotePropertyValue 'synthetic' }
        'missing-key' { $taskBad.PSObject.Properties.Remove('cache_initializer_sha256') }
        'extra-key' { $taskBad | Add-Member -NotePropertyName token -NotePropertyValue 'synthetic' }
        'invalid-instance' { $taskBad.instance_id = 'bad' }
        'uppercase-instance' { $taskBad.instance_id = '16611360-AD73-4D96-9ED6-9D9E12C1D84A' }
        'wrong-cased-key' {
            $taskBad.PSObject.Properties.Remove('instance_id')
            $taskBad | Add-Member -NotePropertyName Instance_Id -NotePropertyValue $taskPlan.instance_id
        }
        { $_ -in @('manifest_sha256','prior_summary_sha256','trust_ownership_sha256','trust_tool_sha256',
            'open_trust_ownership_sha256','open_trust_tool_sha256','local_sdk_cache_seed_sha256','cache_initializer_sha256') } {
            $taskBad.$taskCase = 'A' * 64
        }
        'certificate_thumbprint' { $taskBad.certificate_thumbprint = '0' * 40 }
        'certificate_der_sha256' { $taskBad.certificate_der_sha256 = '0' * 64 }
        'base_response_sha256' { $taskBad.base_response_sha256 = '0' * 64 }
        'open_certificate_thumbprint' { $taskBad.open_certificate_thumbprint = '0' * 40 }
        'open_certificate_der_sha256' { $taskBad.open_certificate_der_sha256 = '0' * 64 }
        'update_response_sha256' { $taskBad.update_response_sha256 = '0' * 64 }
        'resource_index_sha256' { $taskBad.resource_index_sha256 = '0' * 64 }
        'local_seed_id' { $taskBad.local_seed_id = '28a9039f-44a3-1fa6-96e1-e116b20f83c0' }
    }
    Assert-TaskRejected { Assert-TaskRoutePlan $taskBad } $taskCase
    $taskCaseCount++
}
$taskOtherInstance = Copy-TaskJsonValue $taskPlan
$taskOtherInstance.instance_id = 'aab29225-1a0e-4917-af1a-6c1f20738b0c'
Assert-TaskRoutePlan $taskOtherInstance
$taskCaseCount++

$taskHealth = [pscustomobject][ordered]@{
    instance = $taskPlan.instance_id
    manifest_sha256 = $taskPlan.manifest_sha256
    mode = 'tls-token-probe'
    sdk_passed = $false
    hall_passed = $false
    business_passed = $false
    business_acceptance = $false
    local_sdk_cache_seed_sha256 = $taskPlan.local_sdk_cache_seed_sha256
    local_seed_id = $taskPlan.local_seed_id
}
Assert-TaskTokenHealthIdentity $taskPlan $taskHealth
$taskCaseCount++
foreach ($taskCase in @('instance','manifest_sha256','mode','sdk_passed','hall_passed','business_passed',
    'business_acceptance','local_sdk_cache_seed_sha256','local_seed_id','extra-key','missing-key','wrong-cased-key')) {
    $taskBadHealth = Copy-TaskJsonValue $taskHealth
    switch ($taskCase) {
        'instance' { $taskBadHealth.instance = 'aab29225-1a0e-4917-af1a-6c1f20738b0c' }
        'manifest_sha256' { $taskBadHealth.manifest_sha256 = '0' * 64 }
        'mode' { $taskBadHealth.mode = 'TLS-TOKEN-PROBE' }
        'sdk_passed' { $taskBadHealth.sdk_passed = $true }
        'hall_passed' { $taskBadHealth.hall_passed = 'false' }
        'business_passed' { $taskBadHealth.business_passed = $true }
        'business_acceptance' { $taskBadHealth.business_acceptance = $true }
        'local_sdk_cache_seed_sha256' { $taskBadHealth.local_sdk_cache_seed_sha256 = '0' * 64 }
        'local_seed_id' { $taskBadHealth.local_seed_id = '28a9039f-44a3-4fa6-96e1-e116b20f83c1' }
        'extra-key' { $taskBadHealth | Add-Member -NotePropertyName private_output_path -NotePropertyValue 'synthetic' }
        'missing-key' { $taskBadHealth.PSObject.Properties.Remove('local_seed_id') }
        'wrong-cased-key' {
            $taskBadHealth.PSObject.Properties.Remove('instance')
            $taskBadHealth | Add-Member -NotePropertyName Instance -NotePropertyValue $taskHealth.instance
        }
    }
    Assert-TaskRejected { Assert-TaskTokenHealthIdentity $taskPlan $taskBadHealth } ('health-' + $taskCase)
    $taskCaseCount++
}

$taskArtifactMap = [ordered]@{}
foreach ($taskRole in $taskArtifactRoles) {
    $taskArtifactPath = 'D:\ag-local-lab\data\5.3.1-307-321\synthetic-' + $taskRole
    if ($taskRole -eq 'sdk_probe_config') { $taskArtifactPath = $taskConfigSourcePath }
    if ($taskRole -eq 'local_sdk_cache_seed') { $taskArtifactPath = 'D:\ag-local-lab\data\5.3.1-307-321\local-sdk-cache-seed.json' }
    $taskArtifactHash = '9' * 64
    if ($taskRole -eq 'local_sdk_cache_seed') { $taskArtifactHash = $taskPlan.local_sdk_cache_seed_sha256 }
    $taskArtifactMap[$taskRole] = [ordered]@{path=$taskArtifactPath;sha256=$taskArtifactHash}
}
$taskManifestMap = [ordered]@{
    format_version = 1
    phase = 'sdk'
    disabled_phases = @('gateway','authentication','initialization','hall')
    listeners = @([ordered]@{capability='sdk';address='127.0.0.1';port=$taskPlan.port})
    handlers = [ordered]@{sdk=$taskHandlers}
    required_roles = $taskArtifactRoles
    artifacts = $taskArtifactMap
    entry = 'v5_server.business.h05_tls_token_probe'
    modules = [ordered]@{'v5_server.business.h05_tls_token_probe'=[ordered]@{path='D:\ag-local\v5_server\business\h05_tls_token_probe.py';sha256=('8' * 64)}}
    runtime = [ordered]@{executable=[ordered]@{path='D:\synthetic\python.exe';sha256=('7' * 64)};base_prefix='D:\synthetic';search_paths=@();files=@();lock=[ordered]@{path='D:\synthetic\lock.json';sha256=('6' * 64)}}
    environment = [ordered]@{SYSTEMROOT='C:\Windows'}
    cwd = 'D:\ag-local-lab\data\5.3.1-307-321'
    bootstrap = [ordered]@{path='D:\ag-local\v5_server\bootstrap\phase_runtime.py';sha256=('5' * 64)}
}
$taskManifest = Copy-TaskJsonValue $taskManifestMap
Assert-TaskTokenManifest $taskPlan $taskManifest
$taskCaseCount++
$taskManifestVariant = Copy-TaskJsonValue $taskManifest
$taskManifestVariant.artifacts.sdk_probe_config.path = 'D:\ag-local\qa\h05\local-token-20261014-a\token-selftest-b\sdk-probe-config.json'
Assert-TaskTokenManifest $taskPlan $taskManifestVariant
$taskCaseCount++

$taskManifestCases = @('wrong-phase','wrong-entry','future-enabled','wrong-listener-address','wrong-listener-port',
    'extra-listener','missing-handler','changed-handler','extra-handler','missing-role','extra-role','config-path','unsafe-config-source','seed-hash','extra-root')
foreach ($taskCase in $taskManifestCases) {
    $taskBadManifest = Copy-TaskJsonValue $taskManifest
    switch ($taskCase) {
        'wrong-phase' { $taskBadManifest.phase = 'gateway' }
        'wrong-entry' { $taskBadManifest.entry = 'v5_server.business.h05_tls_resources_probe' }
        'future-enabled' { $taskBadManifest.disabled_phases = @('gateway','authentication','initialization') }
        'wrong-listener-address' { $taskBadManifest.listeners[0].address = '0.0.0.0' }
        'wrong-listener-port' { $taskBadManifest.listeners[0].port = 65535 }
        'extra-listener' { $taskBadManifest.listeners += [pscustomobject]@{capability='gateway';address='127.0.0.1';port=18184} }
        'missing-handler' { $taskBadManifest.handlers.sdk = @($taskBadManifest.handlers.sdk | Select-Object -Skip 1) }
        'changed-handler' { $taskBadManifest.handlers.sdk[6] = 'GET https://open.ys4fun.com/sdk-api/pass/user/loginByToken' }
        'extra-handler' { $taskBadManifest.handlers.sdk += 'GET https://example.invalid/' }
        'missing-role' { $taskBadManifest.required_roles = @($taskBadManifest.required_roles | Select-Object -Skip 1) }
        'extra-role' { $taskBadManifest.required_roles += 'login_plan' }
        'config-path' { $taskBadManifest.artifacts.sdk_probe_config.path = 'D:\unexpected\sdk-token-probe-config.json' }
        'unsafe-config-source' { $taskBadManifest.artifacts.sdk_probe_config.path = 'D:\ag-local\qa\h05\local-token-20261014-a\token-../sdk-probe-config.json' }
        'seed-hash' { $taskBadManifest.artifacts.local_sdk_cache_seed.sha256 = '0' * 64 }
        'extra-root' { $taskBadManifest | Add-Member -NotePropertyName login_plan -NotePropertyValue 'synthetic' }
    }
    Assert-TaskRejected { Assert-TaskTokenManifest $taskPlan $taskBadManifest } ('manifest-' + $taskCase)
    $taskCaseCount++
}

$taskConfig = [pscustomobject][ordered]@{
    format_version = 1
    tuple = [pscustomobject][ordered]@{app=307;resource=321;version='5.3.1'}
    mode = 'tls-token-probe'
    base_certificate_der_sha256 = $taskPlan.certificate_der_sha256
    open_certificate_der_sha256 = $taskPlan.open_certificate_der_sha256
    base_response_sha256 = $taskPlan.base_response_sha256
    update_response_sha256 = $taskPlan.update_response_sha256
    resource_index_sha256 = $taskPlan.resource_index_sha256
    local_sdk_cache_seed_sha256 = $taskPlan.local_sdk_cache_seed_sha256
}
Assert-TaskTokenProbeConfig $taskPlan $taskManifest $taskConfig
$taskCaseCount++
foreach ($taskCase in @('extra-key','wrong-mode','wrong-tuple','wrong-seed-hash','wrong-response-hash','wrong-cased-key')) {
    $taskBadConfig = Copy-TaskJsonValue $taskConfig
    switch ($taskCase) {
        'extra-key' { $taskBadConfig | Add-Member -NotePropertyName token -NotePropertyValue 'synthetic' }
        'wrong-mode' { $taskBadConfig.mode = 'tls-resources' }
        'wrong-tuple' { $taskBadConfig.tuple.app = 308 }
        'wrong-seed-hash' { $taskBadConfig.local_sdk_cache_seed_sha256 = '0' * 64 }
        'wrong-response-hash' { $taskBadConfig.update_response_sha256 = '0' * 64 }
        'wrong-cased-key' {
            $taskBadConfig.PSObject.Properties.Remove('mode')
            $taskBadConfig | Add-Member -NotePropertyName Mode -NotePropertyValue 'tls-token-probe'
        }
    }
    Assert-TaskRejected { Assert-TaskTokenProbeConfig $taskPlan $taskManifest $taskBadConfig } ('config-' + $taskCase)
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
    $taskBadCacheRecord = Copy-TaskJsonValue $taskCacheRecord
    switch ($taskCase) {
        'wrong-mode' { $taskBadCacheRecord.mode = 'Apply' }
        'not-verified' { $taskBadCacheRecord.cache_verified = $false }
        'acceptance-true' { $taskBadCacheRecord.sdk_acceptance_confirmed = $true }
        'client-started' { $taskBadCacheRecord.client_started = $true }
        'extra-key' { $taskBadCacheRecord | Add-Member -NotePropertyName cache_content_sha256 -NotePropertyValue ('4' * 64) }
        'missing-key' { $taskBadCacheRecord.PSObject.Properties.Remove('run_id') }
    }
    Assert-TaskRejected { Assert-TaskCacheVerificationRecord $taskBadCacheRecord } ('cache-record-' + $taskCase)
    $taskCaseCount++
}

$taskObservationRunId = 'aab29225-1a0e-4917-af1a-6c1f20738b0c'
$taskClientRecord = [pscustomobject][ordered]@{
    format_version = 1
    run_id = $taskObservationRunId
    mode = 'TokenObserve'
    client_started = $true
    client_start_utc = '2026-10-14T00:00:00.0000000Z'
    probe_mode = 'tls-token-probe'
    probe_instance = $taskPlan.instance_id
    probe_manifest_sha256 = $taskPlan.manifest_sha256
    local_sdk_cache_seed_sha256 = $taskPlan.local_sdk_cache_seed_sha256
    local_seed_id = $taskPlan.local_seed_id
    cache_verify_run_id = '65b01ab7-0411-4e30-bda7-23bedddfd6a4'
    base_certificate_verify_run_id = '77b642de-ae49-4713-a3df-7a8fe1b109ee'
    open_certificate_verify_run_id = '216d42ef-e1a2-4cbf-a1a2-26ac6612df00'
    critical_original_and_clone_inputs_verified = $true
    critical_client_inputs = @(Get-TaskProtectedInputs | ForEach-Object { [pscustomobject]@{Path=$_.Path;SHA=$_.SHA} })
    network_guard_verified = $true
    proxy_mode = 'loopback-process-environment-only'
    proxy_endpoint = 'http://127.0.0.1:18183'
    observed_request = 'GET-or-POST /sdk-api/pass/user/loginByToken; refusal-only'
    expected_http_status = 400
    sdk_passed = $false
    hall_passed = $false
    business_passed = $false
    business_acceptance = $false
    token_login_acceptance = $false
}
Assert-TaskTokenClientReceipt $taskPlan $taskObservationRunId $taskClientRecord
$taskCaseCount++
foreach ($taskCase in @('accepted-token','wrong-status','wrong-proxy','wrong-seed','network-guard-off','missing-input','extra-key')) {
    $taskBadClientRecord = Copy-TaskJsonValue $taskClientRecord
    switch ($taskCase) {
        'accepted-token' { $taskBadClientRecord.token_login_acceptance = $true }
        'wrong-status' { $taskBadClientRecord.expected_http_status = 200 }
        'wrong-proxy' { $taskBadClientRecord.proxy_endpoint = 'http://example.invalid:18183' }
        'wrong-seed' { $taskBadClientRecord.local_sdk_cache_seed_sha256 = '0' * 64 }
        'network-guard-off' { $taskBadClientRecord.network_guard_verified = $false }
        'missing-input' { $taskBadClientRecord.critical_client_inputs = @($taskBadClientRecord.critical_client_inputs | Select-Object -Skip 1) }
        'extra-key' { $taskBadClientRecord | Add-Member -NotePropertyName sdk_token -NotePropertyValue 'synthetic-secret' }
    }
    Assert-TaskRejected { Assert-TaskTokenClientReceipt $taskPlan $taskObservationRunId $taskBadClientRecord } ('client-record-' + $taskCase)
    $taskCaseCount++
}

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
if ($taskCredentialCommands.Count -ne 1) { throw 'Only TokenObserve parent mode may prompt for the lab credential.' }
$taskPreviewOffset = $taskText.IndexOf("if (-not `$Child -and `$Mode -eq 'Preview')", [StringComparison]::Ordinal)
$taskCredentialOffset = $taskCredentialCommands[0].Extent.StartOffset
if ($taskPreviewOffset -lt 0 -or $taskPreviewOffset -ge $taskCredentialOffset -or
    $taskText.Substring($taskPreviewOffset, $taskCredentialOffset - $taskPreviewOffset) -notmatch 'exit 0') {
    throw 'Preview must exit before the credential prompt.'
}
$taskCaseCount++

$taskRequiredStatic = @(
    "`$taskPlanPath = 'D:\ag-local-lab\data\5.3.1-307-321\sdk-token-probe.json'",
    "`$taskManifestPath = 'D:\ag-local-lab\data\5.3.1-307-321\sdk-token-phase-manifest.json'",
    "`$taskConfigPath = 'D:\ag-local-lab\data\5.3.1-307-321\sdk-token-probe-config.json'",
    "`$taskConfigSourceRoot = 'D:\ag-local\qa\h05\local-token-20261014-a'",
    "`$taskPlanMode = 'tls-token-probe'",
    "`$taskStartInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden",
    "`$taskGameInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Normal",
    "`$taskGameInfo.EnvironmentVariables['http_proxy'] = `$taskProxy",
    "`$taskGameInfo.EnvironmentVariables['https_proxy'] = `$taskProxy",
    "`$taskGameInfo.EnvironmentVariables['all_proxy'] = `$taskProxy",
    "`$taskGameInfo.EnvironmentVariables['no_proxy'] = ''",
    '-Mode Verify -Child -RunId $taskVerifyRunId -SeedSHA $Plan.local_sdk_cache_seed_sha256',
    "expected_http_status = 400",
    'token_login_acceptance = $false',
    'sdk_acceptance_confirmed = $false'
)
foreach ($taskRequiredText in $taskRequiredStatic) {
    if (-not $taskText.Contains($taskRequiredText)) { throw ('Launcher safety contract missing: ' + $taskRequiredText) }
}
if ($taskText -match 'ys_prefs\.json|D:\\AetherGazerStarter\\AetherGazer\\AetherGazer\.exe|-Mode Apply|Start-Process|Stop-Process|taskkill\.exe|Remove-Item|Import-Certificate|New-NetFirewallRule|Remove-NetFirewallRule') {
    throw 'Launcher contains a forbidden cache, original-client, mutation, or PID-cleanup reference.'
}
if ($taskText -match '(Get-Content|Get-Item|Get-TaskJsonFile|Get-TaskBoundFileHash)[^\r\n]*sdk_probe_config\.path') {
    throw 'Launcher must bind the manifest source path without reading the private QA source; only the lab copy is read.'
}
$taskCommands = @($taskAst.FindAll({ param($node) $node -is [Management.Automation.Language.CommandAst] }, $true))
if (@($taskCommands | Where-Object { $_.GetCommandName() -in @('Start-Process','Stop-Process','taskkill.exe','Import-Certificate','Remove-Item','New-NetFirewallRule','Remove-NetFirewallRule') }).Count -ne 0) {
    throw 'Launcher must not shell-launch, terminate a process, import a certificate, or mutate firewall state.'
}
$taskGameLaunch = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and $node.GetCommandName() -ceq 'Start-TaskOwnedProcess' -and $node.Extent.Text -match '\$taskGameInfo'
}, $true))
$taskVerifyCall = $taskText.IndexOf('-Mode Verify -Child -RunId $taskVerifyRunId -SeedSHA $Plan.local_sdk_cache_seed_sha256', [StringComparison]::Ordinal)
$taskClientCall = $taskText.IndexOf('Start-TaskOwnedProcess $taskGameInfo', [StringComparison]::Ordinal)
if ($taskGameLaunch.Count -ne 1 -or $taskVerifyCall -lt 0 -or $taskClientCall -lt 0 -or $taskVerifyCall -ge $taskClientCall) {
    throw 'Initializer Verify receipt must precede the single visible client launch.'
}
$taskCaseCount++

$taskOutputCommands = Find-TaskTopLevelCommands 'Write-Output'
if ($taskOutputCommands.Count -ne 1 -or $taskOutputCommands[0].Extent.Text -notmatch 'Run directory:') {
    throw 'Launcher stdout must expose only its safe run directory.'
}
if ($taskText -match 'Write-Output[^\r\n]*(sdk_token|sdk_user_id|local_seed_id|local_sdk_cache_seed_sha256|cache_content_sha256)') {
    throw 'Launcher stdout must not expose SDK identity or cache metadata.'
}
$taskCaseCount++

Write-Output ('Passed ' + $taskCaseCount + ' synthetic token-observation fixture/AST cases; no service, credentials, private QA inputs, cache reads, Apply, or client launch.')
