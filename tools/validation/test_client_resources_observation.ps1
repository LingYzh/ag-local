# ASCII. Exercise phase admission and current loopback identity without credentials.
$ErrorActionPreference = 'Stop'
$taskSource = Join-Path $PSScriptRoot '..\lab\start-client-resources-observation.ps1'
$taskTokens = $null
$taskErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseFile($taskSource, [ref]$taskTokens, [ref]$taskErrors)
if (@($taskErrors).Count -ne 0) { throw 'Startup source parse errors.' }
foreach ($taskName in @('Assert-TaskRoutePlan','Get-TaskRouteHealth','Get-TaskProtectedInputs','Assert-TaskResourcesStaticBindings')) {
    $taskFunctions = @($taskAst.FindAll({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $taskName }, $true))
    if ($taskFunctions.Count -ne 1) { throw 'Missing resource-stage function.' }
    . ([scriptblock]::Create($taskFunctions[0].Extent.Text))
}
$taskPlan = Get-Content -LiteralPath 'D:\ag-local-lab\data\5.3.1-307-321\sdk-resources-probe.json' -Raw | ConvertFrom-Json
Assert-TaskRoutePlan $taskPlan
$taskCases = 1
Assert-TaskResourcesStaticBindings $taskPlan
$taskCases++
# Valid digest syntax is not sufficient for the actual prior inputs and trust tools.
foreach ($taskField in @('prior_summary_sha256','trust_ownership_sha256','trust_tool_sha256','open_trust_ownership_sha256','open_trust_tool_sha256')) {
    $taskBad = $taskPlan | ConvertTo-Json -Depth 8 | ConvertFrom-Json
    $taskBad.$taskField = '0' * 64
    Assert-TaskRoutePlan $taskBad
    $taskRejected = $false
    try { Assert-TaskResourcesStaticBindings $taskBad } catch { $taskRejected = $true }
    if (-not $taskRejected) { throw 'Changed static input accepted before credentials.' }
    $taskCases++
}
$taskParentPreflight = @($taskAst.FindAll({ param($node) $node -is [Management.Automation.Language.CommandAst] -and $node.GetCommandName() -eq 'Assert-TaskResourcesStaticBindings' }, $true))
$taskCredentialPrompt = @($taskAst.FindAll({ param($node) $node -is [Management.Automation.Language.CommandAst] -and $node.GetCommandName() -eq 'Get-Credential' }, $true))
if ($taskParentPreflight.Count -ne 1 -or $taskCredentialPrompt.Count -ne 1 -or $taskParentPreflight[0].Extent.StartOffset -ge $taskCredentialPrompt[0].Extent.StartOffset) { throw 'Static admission must precede credentials.' }
$taskCases++
foreach ($taskCase in @('wrong-mode','wrong-resource','wrong-prior','wrong-address','boolean-port','boolean-format','boolean-app','string-resource','extra-tuple-field','missing-key','extra-key','invalid-instance','manifest_sha256','prior_summary_sha256','trust_ownership_sha256','trust_tool_sha256','open_trust_ownership_sha256','open_trust_tool_sha256','certificate_thumbprint','certificate_der_sha256','base_response_sha256','open_certificate_thumbprint','open_certificate_der_sha256','update_response_sha256','resource_index_sha256')) {
    $taskBad = $taskPlan | ConvertTo-Json -Depth 8 | ConvertFrom-Json
    switch ($taskCase) {
        'wrong-mode' { $taskBad.probe_mode = 'tls-base' }
        'wrong-resource' { $taskBad.tuple.resource = 229 }
        'wrong-prior' { $taskBad.prior_run_id = 'efac80bc-f8a8-41e8-934d-9c4fa29b5a40' }
        'wrong-address' { $taskBad.address = '192.168.1.1' }
        'boolean-port' { $taskBad.port = $true }
        'boolean-format' { $taskBad.format_version = $true }
        'boolean-app' { $taskBad.tuple.app = $true }
        'string-resource' { $taskBad.tuple.resource = '321' }
        'extra-tuple-field' { $taskBad.tuple | Add-Member -NotePropertyName token -NotePropertyValue 'synthetic' }
        'missing-key' { $taskBad.PSObject.Properties.Remove('open_trust_tool_sha256') }
        'extra-key' { $taskBad | Add-Member -NotePropertyName token -NotePropertyValue 'synthetic' }
        'invalid-instance' { $taskBad.instance_id = 'bad' }
        default { $taskBad.$taskCase = 'bad' }
    }
    $taskRejected = $false
    try { Assert-TaskRoutePlan $taskBad } catch { $taskRejected = $true }
    if (-not $taskRejected) { throw ('Unsafe resource-stage plan accepted: ' + $taskCase) }
    $taskCases++
}
# A future live instance is valid syntax, but must be rejected against this service.
$taskOther = $taskPlan | ConvertTo-Json -Depth 8 | ConvertFrom-Json
$taskOther.instance_id = [Guid]::NewGuid().ToString()
Assert-TaskRoutePlan $taskOther
$taskCases++
Get-TaskRouteHealth $taskPlan | Out-Null
$taskCases++
foreach ($taskCase in @('instance','manifest')) {
    $taskBad = $taskPlan | ConvertTo-Json -Depth 8 | ConvertFrom-Json
    if ($taskCase -eq 'instance') { $taskBad.instance_id = [Guid]::NewGuid().ToString() }
    else { $taskBad.manifest_sha256 = '0' * 64 }
    $taskRejected = $false
    try { Get-TaskRouteHealth $taskBad | Out-Null } catch { $taskRejected = $true }
    if (-not $taskRejected) { throw 'Unowned active service accepted.' }
    $taskCases++
}
Write-Output ('Passed ' + $taskCases + ' resource-stage plan/active health cases; no credentials, trust changes or client launch.')
