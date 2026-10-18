# ASCII. Exercise certificate identity, certificate constraints and ownership only.
$ErrorActionPreference = 'Stop'
$taskSource = 'D:\ag-local\tools\lab\client-captcha-certificate-trust.ps1'
$taskTokens = $null
$taskErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseFile($taskSource, [ref]$taskTokens, [ref]$taskErrors)
if (@($taskErrors).Count -ne 0) { throw 'Trust script parse errors.' }
$taskText = [IO.File]::ReadAllText($taskSource)
if ($taskText -match '[^\x00-\x7F]') { throw 'Trust script source must remain ASCII.' }
$taskOriginalProfilePaths = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.StringConstantExpressionAst] -and $node.Value -match 'C:\\Users\\AnnaC'
}, $true))
if ($taskOriginalProfilePaths.Count -ne 0) { throw 'Trust script must not target the original profile.' }
$taskStoreConstructors = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and
    $node.GetCommandName() -eq 'New-Object' -and
    $node.Extent.Text -match 'X509Store'
}, $true))
if ($taskStoreConstructors.Count -ne 1 -or
    $taskStoreConstructors[0].Extent.Text -notmatch "X509Store\s+-ArgumentList\s+@\('Root',\s*\[Security\.Cryptography\.X509Certificates\.StoreLocation\]::CurrentUser\)") {
    throw 'Trust store constructor must target CurrentUser Root.'
}
$taskMachineCertificatePaths = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.StringConstantExpressionAst] -and
    $node.Value -match 'Cert:\\LocalMachine\\'
}, $true))
if ($taskMachineCertificatePaths.Count -ne 0) { throw 'Machine certificate-store path found.' }
foreach ($taskName in @('taskLabRoot','taskCertificatePath','taskThumbprint','taskCertificateSHA','taskDomain','taskSubject')) {
    $taskNodes = @($taskAst.FindAll({ param($node)
        $node -is [Management.Automation.Language.AssignmentStatementAst] -and
        $node.Left -is [Management.Automation.Language.VariableExpressionAst] -and
        $node.Left.VariablePath.UserPath -eq $taskName
    }, $true))
    if ($taskNodes.Count -ne 1) { throw 'Pinned identity assignment missing or duplicated.' }
    . ([scriptblock]::Create($taskNodes[0].Extent.Text))
}
foreach ($taskName in @('Get-TaskCertificateSHA','Assert-TaskCertificateConstraints','Assert-TaskCertificate','Assert-TaskTrustOwnership')) {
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
        if (-not $taskRejected) { throw ('Changed certificate identity accepted: ' + $taskCase) }
        $caseCount++
    }
    $taskOwned = [ordered]@{format_version=1;user_name='AGLocalLab';sid='synthetic-test-sid';
        store_location='CurrentUser';store_name='Root';certificate_sha256=$taskCertificateSHA;
        thumbprint=$taskThumbprint;certificate_path=$taskCertificatePath;dns_name=$taskDomain;
        applied=$false;created_utc='2026-10-14T11:51:00Z';certificate_preexisted=$false;private_key_imported=$false}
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
        if (-not $taskRejected) { throw ('Unowned certificate trust accepted: ' + $taskCase) }
        $caseCount++
    }
    function Add-TaskTestExtension {
        param($Extensions, [string]$Oid, [byte[]]$RawData, [bool]$Critical)
        $taskOidObject = New-Object Security.Cryptography.Oid -ArgumentList $Oid
        $taskExtension = New-Object Security.Cryptography.X509Certificates.X509Extension -ArgumentList @($taskOidObject, $RawData, $Critical)
        [void]$Extensions.Add($taskExtension)
    }
    function New-TaskTestExtensions {
        param([string]$SanCase='valid', [string]$BasicCase='valid', [string]$EkuCase='valid')
        $taskExtensions = New-Object Security.Cryptography.X509Certificates.X509ExtensionCollection
        if ($SanCase -ne 'missing') {
            $taskDnsBytes = [Text.Encoding]::ASCII.GetBytes($taskDomain)
            $taskSanBytes = [byte[]](@(0x30, ($taskDnsBytes.Length + 2), 0x82, $taskDnsBytes.Length) + $taskDnsBytes)
            if ($SanCase -eq 'alternate') {
                $taskOtherBytes = [Text.Encoding]::ASCII.GetBytes('unapproved.example')
                $taskSanBytes = [byte[]](@(0x30, ($taskOtherBytes.Length + 2), 0x82, $taskOtherBytes.Length) + $taskOtherBytes)
            } elseif ($SanCase -eq 'duplicate') {
                $taskOtherName = [Text.Encoding]::ASCII.GetBytes('unapproved.example')
                $taskSanContents = [byte[]](@(0x82, $taskDnsBytes.Length) + $taskDnsBytes + @(0x82, $taskOtherName.Length) + $taskOtherName)
                $taskSanBytes = [byte[]](@(0x30, $taskSanContents.Length) + $taskSanContents)
            }
            Add-TaskTestExtension $taskExtensions '2.5.29.17' $taskSanBytes $false
            if ($SanCase -eq 'duplicate') { Add-TaskTestExtension $taskExtensions '2.5.29.17' $taskSanBytes $false }
        }
        if ($BasicCase -ne 'missing') {
            if ($BasicCase -eq 'ca') { $taskBasicBytes = [byte[]]@(0x30,0x03,0x01,0x01,0xFF) }
            else { $taskBasicBytes = [byte[]]@(0x30,0x00) }
            $taskBasicCritical = ($BasicCase -ne 'noncritical')
            Add-TaskTestExtension $taskExtensions '2.5.29.19' $taskBasicBytes $taskBasicCritical
        }
        if ($EkuCase -ne 'missing') {
            switch ($EkuCase) {
                'client' { $taskEkuBytes = [byte[]]@(0x30,0x0A,0x06,0x08,0x2B,0x06,0x01,0x05,0x05,0x07,0x03,0x02) }
                'multiple' { $taskEkuBytes = [byte[]]@(0x30,0x14,0x06,0x08,0x2B,0x06,0x01,0x05,0x05,0x07,0x03,0x01,0x06,0x08,0x2B,0x06,0x01,0x05,0x05,0x07,0x03,0x02) }
                default { $taskEkuBytes = [byte[]]@(0x30,0x0A,0x06,0x08,0x2B,0x06,0x01,0x05,0x05,0x07,0x03,0x01) }
            }
            Add-TaskTestExtension $taskExtensions '2.5.29.37' $taskEkuBytes $false
            if ($EkuCase -eq 'duplicate') { Add-TaskTestExtension $taskExtensions '2.5.29.37' $taskEkuBytes $false }
        }
        return ,$taskExtensions
    }
    Assert-TaskCertificateConstraints (New-TaskTestExtensions) $taskDomain
    $caseCount++
    $taskConstraintCases = @(
        @{name='missing SAN';san='missing';basic='valid';eku='valid'},
        @{name='alternate DNS SAN';san='alternate';basic='valid';eku='valid'},
        @{name='secondary DNS SAN';san='duplicate';basic='valid';eku='valid'},
        @{name='missing basic constraints';san='valid';basic='missing';eku='valid'},
        @{name='noncritical basic constraints';san='valid';basic='noncritical';eku='valid'},
        @{name='CA certificate';san='valid';basic='ca';eku='valid'},
        @{name='missing EKU';san='valid';basic='valid';eku='missing'},
        @{name='client-only EKU';san='valid';basic='valid';eku='client'},
        @{name='server plus client EKU';san='valid';basic='valid';eku='multiple'},
        @{name='duplicate EKU';san='valid';basic='valid';eku='duplicate'}
    )
    foreach ($taskCase in $taskConstraintCases) {
        $taskRejected = $false
        try {
            Assert-TaskCertificateConstraints (New-TaskTestExtensions $taskCase.san $taskCase.basic $taskCase.eku) $taskDomain
        } catch { $taskRejected = $true }
        if (-not $taskRejected) { throw ('Invalid certificate constraints accepted: ' + $taskCase.name) }
        $caseCount++
    }
} finally { $taskPublic.Dispose() }
Write-Output ("Passed {0} certificate identity, ownership and constraint cases; no certificate store, credential or client access." -f $caseCount)