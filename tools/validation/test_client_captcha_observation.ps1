# ASCII. Exercise only extracted validators and source-contract AST; never run the launcher.
$ErrorActionPreference = 'Stop'
$taskSource = 'D:\ag-local\tools\lab\start-client-captcha-observation.ps1'
$taskTokens = $null
$taskErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseFile($taskSource, [ref]$taskTokens, [ref]$taskErrors)
if (@($taskErrors).Count -ne 0) { throw 'Captcha launcher parse errors.' }
$taskText = [IO.File]::ReadAllText($taskSource)
if ($taskText -match '[^\x00-\x7F]') { throw 'Captcha launcher source must remain ASCII.' }

foreach ($taskName in @('Assert-TaskRoutePlan','Assert-TaskCaptchaHealthIdentity')) {
    $taskFunctions = @($taskAst.FindAll({ param($node)
        $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $taskName
    }, $true))
    if ($taskFunctions.Count -ne 1) { throw ('Missing validator function: ' + $taskName) }
    . ([scriptblock]::Create($taskFunctions[0].Extent.Text))
}
function Copy-TaskJsonValue {
    param($Value)
    return ($Value | ConvertTo-Json -Depth 8 | ConvertFrom-Json)
}
function Find-TaskTopLevelCommands {
    param([string]$Name)
    $found = @($taskAst.FindAll({ param($node)
        if ($node -isnot [Management.Automation.Language.CommandAst] -or $node.GetCommandName() -cne $Name) { return $false }
        $parent = $node.Parent
        while ($null -ne $parent) {
            if ($parent -is [Management.Automation.Language.FunctionDefinitionAst]) { return $false }
            $parent = $parent.Parent
        }
        return $true
    }, $true))
    return $found
}

$taskPlanMap = [ordered]@{
    format_version = 1
    tuple = [ordered]@{app=307;resource=321;version='5.3.1'}
    address = '127.0.0.1'
    port = 18183
    instance_id = '5e5a4f78-3dcb-422a-9bb7-5214983d0994'
    manifest_sha256 = ('a' * 64)
    prior_run_id = '4a1f56a5-39c5-4ce6-abb0-e6a3482d6e28'
    prior_summary_sha256 = ('b' * 64)
    probe_mode = 'tls-captcha-bridge'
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
    web_certificate_thumbprint = 'CC0E6B763480A74BC79F3D416EDA361E267BC1F3'
    web_certificate_der_sha256 = '77f2254742c4be082dcb74c8498b83eb06b832131a2a7e423160284cadf12c29'
    web_trust_ownership_sha256 = ('1' * 64)
    web_trust_tool_sha256 = ('2' * 64)
    captcha_response_sha256 = ('3' * 64)
    captcha_page_sha256 = '65ea16833570cec2e6a9b687ef078804aa496447ad3e5dca6354cc8f5fc1d0fa'
}
$taskPlan = Copy-TaskJsonValue $taskPlanMap
if (@($taskPlan.PSObject.Properties.Name).Count -ne 26) { throw 'Synthetic plan must contain exactly 26 keys.' }
Assert-TaskRoutePlan $taskPlan
$caseCount = 1

$taskPlanCases = @(
    'wrong-mode','wrong-resource','wrong-prior','wrong-address','boolean-port','low-port','high-port',
    'boolean-format','boolean-app','string-resource','wrong-version','extra-tuple-field','missing-key',
    'extra-key','invalid-instance','uppercase-instance','wrong-cased-key','manifest_sha256',
    'prior_summary_sha256','trust_ownership_sha256','trust_tool_sha256','open_trust_ownership_sha256',
    'open_trust_tool_sha256','web_trust_ownership_sha256','web_trust_tool_sha256','captcha_response_sha256',
    'certificate_thumbprint','certificate_der_sha256','base_response_sha256','open_certificate_thumbprint',
    'open_certificate_der_sha256','update_response_sha256','resource_index_sha256','web_certificate_thumbprint',
    'web_certificate_der_sha256','captcha_page_sha256'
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
        'missing-key' { $taskBad.PSObject.Properties.Remove('web_trust_tool_sha256') }
        'extra-key' { $taskBad | Add-Member -NotePropertyName token -NotePropertyValue 'synthetic' }
        'invalid-instance' { $taskBad.instance_id = 'bad' }
        'uppercase-instance' { $taskBad.instance_id = '5E5A4F78-3Dcb-422a-9bb7-5214983d0994' }
        'wrong-cased-key' {
            $taskBad.PSObject.Properties.Remove('instance_id')
            $taskBad | Add-Member -NotePropertyName Instance_Id -NotePropertyValue $taskPlan.instance_id
        }
        { $_ -in @('manifest_sha256','prior_summary_sha256','trust_ownership_sha256','trust_tool_sha256',
            'open_trust_ownership_sha256','open_trust_tool_sha256','web_trust_ownership_sha256',
            'web_trust_tool_sha256','captcha_response_sha256') } { $taskBad.$taskCase = 'A' * 64 }
        'certificate_thumbprint' { $taskBad.certificate_thumbprint = '0' * 40 }
        'certificate_der_sha256' { $taskBad.certificate_der_sha256 = '0' * 64 }
        'base_response_sha256' { $taskBad.base_response_sha256 = '0' * 64 }
        'open_certificate_thumbprint' { $taskBad.open_certificate_thumbprint = '0' * 40 }
        'open_certificate_der_sha256' { $taskBad.open_certificate_der_sha256 = '0' * 64 }
        'update_response_sha256' { $taskBad.update_response_sha256 = '0' * 64 }
        'resource_index_sha256' { $taskBad.resource_index_sha256 = '0' * 64 }
        'web_certificate_thumbprint' { $taskBad.web_certificate_thumbprint = '0' * 40 }
        'web_certificate_der_sha256' { $taskBad.web_certificate_der_sha256 = '0' * 64 }
        'captcha_page_sha256' { $taskBad.captcha_page_sha256 = '0' * 64 }
    }
    $rejected = $false
    try { Assert-TaskRoutePlan $taskBad } catch { $rejected = $true }
    if (-not $rejected) { throw ('Unsafe synthetic captcha plan accepted: ' + $taskCase) }
    $caseCount++
}
$taskOtherInstance = Copy-TaskJsonValue $taskPlan
$taskOtherInstance.instance_id = 'aab29225-1a0e-4917-af1a-6c1f20738b0c'
Assert-TaskRoutePlan $taskOtherInstance
$caseCount++

$taskHealth = [pscustomobject][ordered]@{
    instance = $taskPlan.instance_id
    manifest_sha256 = $taskPlan.manifest_sha256
    mode = 'tls-captcha-bridge'
    sdk_passed = $false
    hall_passed = $false
    business_passed = $false
    business_acceptance = $false
    web_certificate_thumbprint = $taskPlan.web_certificate_thumbprint
    web_certificate_der_sha256 = $taskPlan.web_certificate_der_sha256
    captcha_response_sha256 = $taskPlan.captcha_response_sha256
    captcha_page_sha256 = $taskPlan.captcha_page_sha256
}
Assert-TaskCaptchaHealthIdentity $taskPlan $taskHealth
$caseCount++
$taskHealthCases = @(
    'instance','manifest_sha256','mode','sdk_passed','hall_passed','business_passed',
    'business_acceptance','web_certificate_thumbprint','web_certificate_der_sha256',
    'captcha_response_sha256','captcha_page_sha256','extra-key','missing-key','wrong-cased-key'
)
foreach ($taskCase in $taskHealthCases) {
    $taskBadHealth = Copy-TaskJsonValue $taskHealth
    switch ($taskCase) {
        'instance' { $taskBadHealth.instance = 'aab29225-1a0e-4917-af1a-6c1f20738b0c' }
        'manifest_sha256' { $taskBadHealth.manifest_sha256 = '0' * 64 }
        'mode' { $taskBadHealth.mode = 'TLS-CAPTCHA-BRIDGE' }
        'sdk_passed' { $taskBadHealth.sdk_passed = $true }
        'hall_passed' { $taskBadHealth.hall_passed = 'false' }
        'business_passed' { $taskBadHealth.business_passed = $true }
        'business_acceptance' { $taskBadHealth.business_acceptance = $true }
        'web_certificate_thumbprint' { $taskBadHealth.web_certificate_thumbprint = '0' * 40 }
        'web_certificate_der_sha256' { $taskBadHealth.web_certificate_der_sha256 = '0' * 64 }
        'captcha_response_sha256' { $taskBadHealth.captcha_response_sha256 = '0' * 64 }
        'captcha_page_sha256' { $taskBadHealth.captcha_page_sha256 = '0' * 64 }
        'extra-key' { $taskBadHealth | Add-Member -NotePropertyName private_output_path -NotePropertyValue 'synthetic' }
        'missing-key' { $taskBadHealth.PSObject.Properties.Remove('captcha_page_sha256') }
        'wrong-cased-key' {
            $taskBadHealth.PSObject.Properties.Remove('instance')
            $taskBadHealth | Add-Member -NotePropertyName Instance -NotePropertyValue $taskHealth.instance
        }
    }
    $rejected = $false
    try { Assert-TaskCaptchaHealthIdentity $taskPlan $taskBadHealth } catch { $rejected = $true }
    if (-not $rejected) { throw ('Unsafe synthetic health identity accepted: ' + $taskCase) }
    $caseCount++
}

$taskHealthFunction = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Get-TaskRouteHealth'
}, $true))
if ($taskHealthFunction.Count -ne 1) { throw 'Health endpoint function missing or duplicated.' }
$taskHealthText = $taskHealthFunction[0].Extent.Text
foreach ($requiredText in @(
    'http://127.0.0.1:','/__ag_local_probe/status','$request.Proxy = $null',
    '$request.AllowAutoRedirect = $false','X-AGLocal-Instance','New-Object byte[] 4097',
    '$offset -gt 4096','Assert-TaskCaptchaHealthIdentity $Plan $health'
)) {
    if (-not $taskHealthText.Contains($requiredText)) { throw ('Health endpoint safety check missing: ' + $requiredText) }
}
$caseCount++

$taskPlanPathAssignments = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.AssignmentStatementAst] -and
    $node.Left -is [Management.Automation.Language.VariableExpressionAst] -and
    $node.Left.VariablePath.UserPath -eq 'taskPlanPath'
}, $true))
if ($taskPlanPathAssignments.Count -ne 1 -or
    $taskPlanPathAssignments[0].Right.Expression.Value -cne 'D:\ag-local-lab\data\5.3.1-307-321\sdk-captcha-probe.json') {
    throw 'Fixed captcha-stage plan path mismatch.'
}
$caseCount++

$taskCredentials = @(Find-TaskTopLevelCommands 'Get-Credential')
if ($taskCredentials.Count -ne 1) { throw 'The parent must own exactly one credential prompt.' }
$taskCredentialOffset = $taskCredentials[0].Extent.StartOffset
foreach ($requiredCommand in @('Get-TaskRouteHealth','Assert-TaskCaptchaStaticBindings','Assert-TaskNetworkGuard','Assert-TaskWebTrustPreview')) {
    $taskCalls = @(Find-TaskTopLevelCommands $requiredCommand)
    if ($taskCalls.Count -eq 0 -or $taskCalls[0].Extent.StartOffset -ge $taskCredentialOffset) {
        throw ('Parent preflight must precede credentials: ' + $requiredCommand)
    }
}
$caseCount++

$taskClientLaunches = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and
    $node.GetCommandName() -ceq 'Start-TaskHelperProcess' -and
    $node.Extent.Text -match '\$taskGameInfo'
}, $true))
$taskCertificateVerifies = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and
    $node.GetCommandName() -ceq 'Invoke-TaskCertificateVerify'
}, $true))
if ($taskClientLaunches.Count -ne 1 -or $taskCertificateVerifies.Count -ne 3) {
    throw 'Client launch or three-certificate verification contract changed.'
}
foreach ($verifyCall in $taskCertificateVerifies) {
    if ($verifyCall.Extent.StartOffset -ge $taskClientLaunches[0].Extent.StartOffset) {
        throw 'All three certificate verifications must precede client launch.'
    }
}
$taskCommands = @($taskAst.FindAll({ param($node) $node -is [Management.Automation.Language.CommandAst] }, $true))
if (@($taskCommands | Where-Object { $_.GetCommandName() -in @('Start-Process','Stop-Process','taskkill.exe','Import-Certificate','Remove-Item') }).Count -ne 0) {
    throw 'Launcher must not use a shell launch, process termination, or certificate/file cleanup command.'
}
if ($taskText.Contains('D:\AetherGazerStarter\AetherGazer\AetherGazer.exe')) {
    throw 'Launcher must never launch the original client.'
}
foreach ($claim in @('$taskRecord[', 'sdk_passed=$false', 'hall_passed=$false', 'business_passed=$false',
    'business_acceptance=$false', 'captcha_stage_passed=$false', "'tls-captcha-bridge'",
    "EnvironmentVariables['http_proxy']", "EnvironmentVariables['https_proxy']", "EnvironmentVariables['all_proxy']",
    "EnvironmentVariables['no_proxy'] = ''")) {
    if (-not $taskText.Contains($claim)) { throw ('Launcher observation contract missing: ' + $claim) }
}
$caseCount++

Write-Output ('Passed ' + $caseCount + ' synthetic captcha-stage plan, health and launcher AST cases; no service, credentials, trust changes or client launch.')
