# ASCII. Public certificate validation only; no certificate store access.
$ErrorActionPreference = 'Stop'
$taskSource = Join-Path $PSScriptRoot '..\lab\client-startup-certificate-trust.ps1'
$taskTokens = $null
$taskErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseFile($taskSource, [ref]$taskTokens, [ref]$taskErrors)
if (@($taskErrors).Count -ne 0) { throw 'Script parse errors.' }
foreach ($taskName in @('taskLabRoot','taskCertificatePath','taskThumbprint','taskCertificateSHA','taskDomain','taskSubject')) {
    $taskNodes = @($taskAst.FindAll({ param($node)
        $node -is [Management.Automation.Language.AssignmentStatementAst] -and
        $node.Left -is [Management.Automation.Language.VariableExpressionAst] -and
        $node.Left.VariablePath.UserPath -eq $taskName
    }, $true))
    if ($taskNodes.Count -ne 1) { throw 'Pinned identity assignment missing or duplicated.' }
    . ([scriptblock]::Create($taskNodes[0].Extent.Text))
}
foreach ($taskName in @('Get-TaskCertificateSHA','Assert-TaskCertificate','Assert-TaskTrustOwnership')) {
    $taskNodes = @($taskAst.FindAll({ param($node)
        $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $taskName
    }, $true))
    if ($taskNodes.Count -ne 1) { throw 'Validation function missing or duplicated.' }
    . ([scriptblock]::Create($taskNodes[0].Extent.Text))
}
$taskPublic = New-Object Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList (,[IO.File]::ReadAllBytes($taskCertificatePath))
$caseCount = 0
try {
    Assert-TaskCertificate $taskPublic
    $caseCount++
    foreach ($taskCase in @('hash','thumbprint','subject','dns')) {
        $taskOriginalSHA = $taskCertificateSHA
        $taskOriginalThumb = $taskThumbprint
        $taskOriginalSubject = $taskSubject
        $taskOriginalDNS = $taskDomain
        switch ($taskCase) {
            'hash' { $taskCertificateSHA = '0' * 64 }
            'thumbprint' { $taskThumbprint = '0' * 40 }
            'subject' { $taskSubject = 'CN=Unexpected' }
            'dns' { $taskDomain = 'unapproved.example' }
        }
        $taskRejected = $false
        try { Assert-TaskCertificate $taskPublic } catch { $taskRejected = $true }
        $taskCertificateSHA = $taskOriginalSHA
        $taskThumbprint = $taskOriginalThumb
        $taskSubject = $taskOriginalSubject
        $taskDomain = $taskOriginalDNS
        if (-not $taskRejected) { throw 'Changed certificate identity accepted.' }
        $caseCount++
    }
    $taskOwned = [ordered]@{format_version=1;user_name='AGLocalLab';sid='synthetic-test-sid';
        store_location='CurrentUser';store_name='Root';certificate_sha256=$taskCertificateSHA;
        thumbprint=$taskThumbprint;certificate_path=$taskCertificatePath;dns_name=$taskDomain;
        applied=$false;created_utc='2026-10-11T17:23:33Z';certificate_preexisted=$false;private_key_imported=$false}
    $taskOwned = $taskOwned | ConvertTo-Json | ConvertFrom-Json
    Assert-TaskTrustOwnership $taskOwned 'synthetic-test-sid'
    $caseCount++
    foreach ($taskCase in @('sid','store_location','store_name','certificate_sha256','thumbprint','certificate_path','dns_name','applied','created_utc','certificate_preexisted','private_key_imported','user_name','preexisted-string','private-key-string')) {
        $taskBad = $taskOwned | ConvertTo-Json | ConvertFrom-Json
        switch ($taskCase) {
            'store_location' { $taskBad.store_location = 'LocalMachine' }
            'store_name' { $taskBad.store_name = 'My' }
            'applied' { $taskBad.applied = 'false' }
            'certificate_preexisted' { $taskBad.certificate_preexisted = $true }
            'private_key_imported' { $taskBad.private_key_imported = $true }
            'preexisted-string' { $taskBad.certificate_preexisted = 'false' }
            'private-key-string' { $taskBad.private_key_imported = 'false' }
            default { $taskBad.$taskCase = 'unowned-test-value' }
        }
        $taskRejected = $false
        try { Assert-TaskTrustOwnership $taskBad 'synthetic-test-sid' } catch { $taskRejected = $true }
        if (-not $taskRejected) { throw 'Unowned certificate trust accepted.' }
        $caseCount++
    }
} finally { $taskPublic.Dispose() }
Write-Output ("Passed {0} certificate identity/ownership cases; no store, credential or client access." -f $caseCount)
