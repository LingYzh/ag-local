# ASCII. Only benign PowerShell exit fixtures, no credentials or game launch.
$ErrorActionPreference = 'Stop'
$taskSource = Join-Path $PSScriptRoot '..\lab\start-client-observation.ps1'
$taskTokens = $null
$taskErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseFile($taskSource, [ref]$taskTokens, [ref]$taskErrors)
if (@($taskErrors).Count -ne 0) { throw 'Script parse errors.' }
foreach ($taskName in @('Start-TaskHelperProcess', 'Wait-TaskHelperProcess', 'Assert-TaskRoutePlan')) {
    $taskFunctions = @($taskAst.FindAll({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $taskName }, $true))
    if ($taskFunctions.Count -ne 1) { throw 'Test function missing or duplicated.' }
    . ([scriptblock]::Create($taskFunctions[0].Extent.Text))
}
$caseCount = 0
foreach ($taskExpected in @(0, 7)) {
    $taskInfo = New-Object Diagnostics.ProcessStartInfo
    $taskInfo.FileName = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
    $taskInfo.Arguments = '-NoProfile -NonInteractive -Command "exit ' + $taskExpected + '"'
    $taskInfo.UseShellExecute = $false
    $taskInfo.CreateNoWindow = $true
    $taskProcess = Start-TaskHelperProcess $taskInfo
    try {
        $taskActual = Wait-TaskHelperProcess $taskProcess
        if ($null -eq $taskActual -or $taskActual -ne $taskExpected) { throw 'Exit code not preserved.' }
        $caseCount++
    } finally { $taskProcess.Dispose() }
}
# A missing code or timeout must never turn into success.
foreach ($taskCase in @('null-code', 'timeout')) {
    $taskFake = [pscustomobject]@{ExitCode=$null; finished=($taskCase -ne 'timeout')}
    $taskFake | Add-Member -MemberType ScriptMethod -Name WaitForExit -Value { param($timeout) return $this.finished }
    $taskRejected = $false
    try { Wait-TaskHelperProcess $taskFake | Out-Null } catch { $taskRejected = $true }
    if (-not $taskRejected) { throw 'Unsafe helper result accepted.' }
    $caseCount++
}
$taskPlan = '{"format_version":1,"tuple":{"app":307,"resource":321,"version":"5.3.1"},"address":"127.0.0.1","port":18183,"instance_id":"12345678-1234-1234-1234-123456789abc","manifest_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","prior_run_id":"d851516e-6db7-408d-b1bd-05e7dbc2419b","prior_summary_sha256":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}' | ConvertFrom-Json
Assert-TaskRoutePlan $taskPlan
$caseCount++
foreach ($taskCase in @('nonloopback', 'wrong-tuple', 'wrong-prior', 'extra-field', 'invalid-port')) {
    $taskBad = $taskPlan | ConvertTo-Json | ConvertFrom-Json
    switch ($taskCase) {
        'nonloopback' { $taskBad.address = '192.168.1.1' }
        'wrong-tuple' { $taskBad.tuple.resource = 229 }
        'wrong-prior' { $taskBad.prior_run_id = 'unknown' }
        'extra-field' { $taskBad | Add-Member -NotePropertyName official_token -NotePropertyValue 'test' }
        'invalid-port' { $taskBad.port = $true }
    }
    $taskRejected = $false
    try { Assert-TaskRoutePlan $taskBad } catch { $taskRejected = $true }
    if (-not $taskRejected) { throw 'Unsafe route plan accepted.' }
    $caseCount++
}
$taskBase = $taskPlan | ConvertTo-Json | ConvertFrom-Json
$taskBase.prior_run_id = 'efac80bc-f8a8-41e8-934d-9c4fa29b5a40'
$taskBase | Add-Member -NotePropertyName probe_mode -NotePropertyValue 'tls-base'
$taskBase | Add-Member -NotePropertyName certificate_thumbprint -NotePropertyValue 'B3D4A7023FDF454E7261EE4420EF96CB69597D9C'
$taskBase | Add-Member -NotePropertyName certificate_der_sha256 -NotePropertyValue '963f076f38e90d52d01f4970b5af4f6f048a0ac76d1303463976ca171735aa78'
$taskBase | Add-Member -NotePropertyName base_response_sha256 -NotePropertyValue '5b196d306d21eea522611864434960fdf1f954008b09260fe748bfd1ebd5130b'
$taskBase | Add-Member -NotePropertyName trust_ownership_sha256 -NotePropertyValue ('c' * 64)
$taskBase | Add-Member -NotePropertyName trust_tool_sha256 -NotePropertyValue ('d' * 64)
Assert-TaskRoutePlan $taskBase 'tls-base'
$caseCount++
foreach ($taskCase in @('certificate_thumbprint','certificate_der_sha256','base_response_sha256','trust_ownership_sha256','trust_tool_sha256','wrong-prior','wrong-mode','phase-confusion')) {
    $taskBad = $taskBase | ConvertTo-Json | ConvertFrom-Json
    switch ($taskCase) {
        'wrong-prior' { $taskBad.prior_run_id = $taskPlan.prior_run_id }
        'wrong-mode' { $taskBad.probe_mode = 'connect-observation' }
        'phase-confusion' { }
        default { $taskBad.$taskCase = 'unbound-test-value' }
    }
    $taskRejected = $false
    try {
        if ($taskCase -eq 'phase-confusion') { Assert-TaskRoutePlan $taskBad }
        else { Assert-TaskRoutePlan $taskBad 'tls-base' }
    } catch { $taskRejected = $true }
    if (-not $taskRejected) { throw 'Unbound TLS route plan accepted.' }
    $caseCount++
}
Write-Output ("Passed {0} helper/route plan cases; no credentials, profile changes, or game launch." -f $caseCount)
