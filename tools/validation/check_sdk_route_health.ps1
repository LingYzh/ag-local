param(
    [string]$PlanPath = 'D:\ag-local-lab\data\5.3.1-307-321\sdk-route-probe.json',
    [ValidateSet('connect-observation','tls-base')][string]$ExpectedMode = 'connect-observation'
)

# ASCII. Read-only loopback integration; no credential or client interaction.
$ErrorActionPreference = 'Stop'
$taskSource = Join-Path $PSScriptRoot '..\lab\start-client-observation.ps1'
$taskTokens = $null
$taskErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseFile($taskSource, [ref]$taskTokens, [ref]$taskErrors)
if (@($taskErrors).Count -ne 0) { throw 'Script parse errors.' }
foreach ($taskName in @('Assert-TaskRoutePlan', 'Get-TaskRouteHealth')) {
    $taskFunctions = @($taskAst.FindAll({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $taskName }, $true))
    if ($taskFunctions.Count -ne 1) { throw 'Test function missing or duplicated.' }
    . ([scriptblock]::Create($taskFunctions[0].Extent.Text))
}
$taskPlan = Get-Content -LiteralPath $PlanPath -Raw | ConvertFrom-Json
Get-TaskRouteHealth $taskPlan $ExpectedMode | Out-Null
foreach ($taskCase in @('wrong-manifest', 'wrong-instance')) {
    $taskBad = $taskPlan | ConvertTo-Json | ConvertFrom-Json
    if ($taskCase -eq 'wrong-manifest') { $taskBad.manifest_sha256 = ('0' * 64) }
    else { $taskBad.instance_id = '00000000-0000-0000-0000-000000000000' }
    $taskRejected = $false
    try { Get-TaskRouteHealth $taskBad $ExpectedMode | Out-Null } catch { $taskRejected = $true }
    if (-not $taskRejected) { throw 'Mismatched service identity accepted.' }
}
Write-Output 'Passed 3 live SDK health identity cases; no credentials or game launch.'
