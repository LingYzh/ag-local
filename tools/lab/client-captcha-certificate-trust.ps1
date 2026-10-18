param(
    [ValidateSet('Preview','Apply','Verify','Remove')][string]$Mode = 'Preview',
    [switch]$Child,
    [string]$RunId
)

# ASCII. Never imports into the caller's or LocalMachine certificate store.
$ErrorActionPreference = 'Stop'
$taskShell = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
$taskScript = 'D:\ag-local\tools\lab\client-captcha-certificate-trust.ps1'
$taskLabRoot = 'D:\ag-local-lab'
$taskCertificatePath = 'D:\ag-local-lab\data\5.3.1-307-321\tls-captcha-20261014-a\server-cert.cer'
$taskThumbprint = 'CC0E6B763480A74BC79F3D416EDA361E267BC1F3'
$taskCertificateSHA = '77f2254742c4be082dcb74c8498b83eb06b832131a2a7e423160284cadf12c29'
$taskDomain = 'webstatic.ys4fun.com'
$taskSubject = 'CN=AGLocalLab captcha bridge 20261014-a'
$taskOwnershipPath = Join-Path $taskLabRoot 'data\5.3.1-307-321\tls-captcha-20261014-a\trust-ownership.json'

function Assert-TaskPlainPath {
    param([string]$Path)
    $item = Get-Item -LiteralPath $Path -Force
    while ($null -ne $item) {
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Reparse path refused.' }
        if ($item -is [IO.FileInfo]) { $item = $item.Directory }
        else { $item = $item.Parent }
    }
}
function Get-TaskCertificateSHA {
    param([Security.Cryptography.X509Certificates.X509Certificate2]$Certificate)
    $hash = [Security.Cryptography.SHA256]::Create()
    try { return (($hash.ComputeHash($Certificate.RawData) | ForEach-Object { $_.ToString('x2') }) -join '') }
    finally { $hash.Dispose() }
}
function Assert-TaskCertificateConstraints {
    param([Security.Cryptography.X509Certificates.X509ExtensionCollection]$Extensions, [string]$DNSName)
    # Require exactly one DNS SAN. No wildcard, secondary host or IP name.
    $san = @($Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.17' })
    $dnsBytes = [Text.Encoding]::ASCII.GetBytes($DNSName)
    $expectedSan = [byte[]](@(0x30, ($dnsBytes.Length + 2), 0x82, $dnsBytes.Length) + $dnsBytes)
    if ($san.Count -ne 1 -or [Convert]::ToBase64String($san[0].RawData) -ne [Convert]::ToBase64String($expectedSan)) { throw 'Certificate SAN mismatch.' }
    $constraints = @($Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.19' })
    if ($constraints.Count -ne 1 -or -not $constraints[0].Critical) { throw 'Critical leaf constraints required.' }
    $basic = New-Object Security.Cryptography.X509Certificates.X509BasicConstraintsExtension
    $basic.CopyFrom($constraints[0])
    if ($basic.CertificateAuthority) { throw 'A CA certificate is not supported.' }
    $eku = @($Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.37' })
    if ($eku.Count -ne 1) { throw 'Server-only EKU required.' }
    $usage = New-Object Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension
    $usage.CopyFrom($eku[0])
    if ($usage.EnhancedKeyUsages.Count -ne 1 -or $usage.EnhancedKeyUsages[0].Value -ne '1.3.6.1.5.5.7.3.1') { throw 'Server-only EKU required.' }
}
function Assert-TaskCertificate {
    param([Security.Cryptography.X509Certificates.X509Certificate2]$Certificate)
    if ($Certificate.HasPrivateKey -or $Certificate.Thumbprint -ne $taskThumbprint -or
        (Get-TaskCertificateSHA $Certificate) -ne $taskCertificateSHA -or
        $Certificate.Subject -ne $taskSubject -or $Certificate.Issuer -ne $taskSubject -or
        $Certificate.NotBefore.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ') -ne '2026-10-14T11:50:40Z' -or
        $Certificate.NotAfter.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ') -ne '2026-11-13T11:50:40Z') {
        throw 'Certificate identity mismatch.'
    }
    $publicKey = [Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPublicKey($Certificate)
    if ($null -eq $publicKey) { throw 'RSA public key required.' }
    try { if ($publicKey.KeySize -ne 3072) { throw 'RSA-3072 public key required.' } }
    finally { $publicKey.Dispose() }
    Assert-TaskCertificateConstraints $Certificate.Extensions $taskDomain
}
function Assert-TaskTrustOwnership {
    param($Owned, [string]$ExpectedSID)
    $created = $Owned.created_utc
    # PowerShell 7 may parse ISO JSON dates as DateTime; 5.1 keeps strings.
    if ($created -is [DateTime]) { $created = $created.ToUniversalTime().ToString('o') }
    if ($Owned.format_version -ne 1 -or $Owned.user_name -ne 'AGLocalLab' -or $Owned.sid -ne $ExpectedSID -or
        $Owned.store_location -ne 'CurrentUser' -or $Owned.store_name -ne 'Root' -or
        $Owned.certificate_sha256 -ne $taskCertificateSHA -or $Owned.thumbprint -ne $taskThumbprint -or
        $Owned.certificate_path -ne $taskCertificatePath -or $Owned.dns_name -ne $taskDomain -or
        $Owned.applied -isnot [bool] -or $created -notmatch '^\d{4}-\d{2}-\d{2}T' -or
        $Owned.certificate_preexisted -isnot [bool] -or $Owned.private_key_imported -isnot [bool] -or
        $Owned.certificate_preexisted -ne $false -or $Owned.private_key_imported -ne $false) {
        throw 'Certificate trust ownership mismatch.'
    }
}
function Get-TaskStoreMatches {
    param($Store)
    @($Store.Certificates | Where-Object { $_.Thumbprint -eq $taskThumbprint })
}

$taskOwner = Get-Content -LiteralPath (Join-Path $taskLabRoot 'isolation-user-AGLocalLab.json') -Raw | ConvertFrom-Json
if ($taskOwner.user_name -ne 'AGLocalLab' -or -not $taskOwner.provisioned -or -not $taskOwner.account_enabled) { throw 'Provisioned lab account required.' }
Assert-TaskPlainPath $taskCertificatePath
Assert-TaskPlainPath (Join-Path $taskLabRoot 'isolation-user-AGLocalLab.json')
$taskPublicBytes = [IO.File]::ReadAllBytes($taskCertificatePath)
$taskCertificate = New-Object Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList (,$taskPublicBytes)
Assert-TaskCertificate $taskCertificate
if ($Mode -ne 'Remove' -and ([DateTime]::UtcNow -lt $taskCertificate.NotBefore.ToUniversalTime() -or [DateTime]::UtcNow -ge $taskCertificate.NotAfter.ToUniversalTime())) { throw 'Certificate is not currently valid.' }
if ($Mode -eq 'Preview') {
    [ordered]@{mode='Preview';user_name='AGLocalLab';store='Cert:\CurrentUser\Root';dns_name=$taskDomain;
        thumbprint=$taskThumbprint;certificate_sha256=$taskCertificateSHA;
        valid_until_utc=$taskCertificate.NotAfter.ToUniversalTime().ToString('o');certificate_authority=$false;
        private_key_imported=$false;original_user_store_changed=$false;machine_store_changed=$false;
        hosts_changed=$false;firewall_changed=$false;client_started=$false;applied=$false} | ConvertTo-Json
    $taskCertificate.Dispose()
    exit 0
}

if (-not $Child) {
    $RunId = [Guid]::NewGuid().ToString()
    $taskRun = Join-Path $taskLabRoot ('logs\5.3.1-307-321\cert-' + $RunId)
    New-Item -Path $taskRun -ItemType Directory | Out-Null
    Assert-TaskPlainPath $taskRun
    $taskName = [Environment]::MachineName + '\AGLocalLab'
    $taskCredential = Get-Credential -UserName $taskName -Message 'Enter only the NEW isolated lab account password'
    if ($null -eq $taskCredential -or $taskCredential.UserName -ne $taskName) { throw 'Exact lab credential required.' }
    $taskInfo = New-Object Diagnostics.ProcessStartInfo
    $taskInfo.FileName = $taskShell
    $taskInfo.Arguments = '-NoProfile -NonInteractive -EP Bypass -File "' + $taskScript + '" -Mode ' + $Mode + ' -Child -RunId ' + $RunId
    $taskInfo.UseShellExecute = $false
    $taskInfo.LoadUserProfile = $true
    $taskInfo.WorkingDirectory = $taskLabRoot
    $taskInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
    $taskInfo.Domain = [Environment]::MachineName
    $taskInfo.UserName = 'AGLocalLab'
    $taskInfo.Password = $taskCredential.Password
    $taskProcess = New-Object Diagnostics.Process
    $taskProcess.StartInfo = $taskInfo
    try {
        if (-not $taskProcess.Start()) { throw 'Trust helper creation failed.' }
        $taskCredential.Password.Dispose()
        if (-not $taskProcess.WaitForExit(60000)) { throw 'Trust helper timeout; inspect this run before retrying.' }
        $taskExit = $taskProcess.ExitCode
        if ($null -eq $taskExit -or $taskExit -isnot [int]) { throw 'Trust helper exit state unavailable.' }
        @{format_version=1;mode=$Mode;run_id=$RunId;helper_exit_code=$taskExit} | ConvertTo-Json |
            Set-Content -LiteralPath (Join-Path $taskRun 'helper-status.json') -Encoding UTF8
        if ($taskExit -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $taskRun 'trust-result.json')) -or
            (Test-Path -LiteralPath (Join-Path $taskRun 'failure.json'))) { throw ('Trust helper failed; inspect: ' + $taskRun) }
        Write-Output ('Run directory: ' + $taskRun)
    } finally {
        $taskProcess.Dispose()
        $taskCredential.Password.Dispose()
        $taskCertificate.Dispose()
    }
    exit 0
}

if ($RunId -notmatch '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$') { throw 'Invalid run id.' }
$taskRun = Join-Path $taskLabRoot ('logs\5.3.1-307-321\cert-' + $RunId)
if (-not (Test-Path -LiteralPath $taskRun -PathType Container) -or
    (Test-Path -LiteralPath (Join-Path $taskRun 'trust-result.json'))) { throw 'New explicit run required.' }
$taskStore = $null
try {
    Assert-TaskPlainPath $taskRun
    $taskIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($taskIdentity.User.Value -ne $taskOwner.sid -or $taskIdentity.Name -ne ([Environment]::MachineName + '\AGLocalLab')) { throw 'Wrong actual lab token.' }
    $taskProfileKey = 'Registry::HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\' + $taskOwner.sid
    $taskProfile = [Environment]::ExpandEnvironmentVariables((Get-ItemProperty -LiteralPath $taskProfileKey -Name ProfileImagePath).ProfileImagePath)
    if ($taskProfile -ne 'C:\Users\AGLocalLab') { throw 'Unexpected lab profile mapping.' }
    $taskLoadedHive = 'Registry::HKEY_USERS\' + $taskOwner.sid
    if (-not (Test-Path -LiteralPath $taskLoadedHive)) { throw 'Lab profile hive must be loaded.' }
    $taskOwned = $null
    if (Test-Path -LiteralPath $taskOwnershipPath) {
        Assert-TaskPlainPath $taskOwnershipPath
        $taskOwned = Get-Content -LiteralPath $taskOwnershipPath -Raw | ConvertFrom-Json
        Assert-TaskTrustOwnership $taskOwned $taskIdentity.User.Value
    }
    if ($Mode -ne 'Apply' -and $null -eq $taskOwned) { throw 'Existing exact ownership record required.' }
    $taskStore = New-Object Security.Cryptography.X509Certificates.X509Store -ArgumentList @('Root',[Security.Cryptography.X509Certificates.StoreLocation]::CurrentUser)
    $taskFlags = [Security.Cryptography.X509Certificates.OpenFlags]::ReadOnly
    if ($Mode -ne 'Verify') { $taskFlags = [Security.Cryptography.X509Certificates.OpenFlags]::ReadWrite }
    $taskStore.Open($taskFlags)
    $taskMatches = @(Get-TaskStoreMatches $taskStore)
    if ($taskMatches.Count -gt 1) { throw 'Duplicate certificate matches refused.' }
    foreach ($taskMatch in $taskMatches) { Assert-TaskCertificate $taskMatch }
    if ($Mode -eq 'Apply') {
        if ($null -ne $taskOwned -and $taskOwned.removed_utc) { throw 'A revoked identity cannot be reapplied.' }
        if ($null -eq $taskOwned) {
            if ($taskMatches.Count -ne 0) { throw 'Unowned preexisting certificate refused.' }
            $taskOwned = [ordered]@{format_version=1;user_name='AGLocalLab';sid=$taskIdentity.User.Value;
                store_location='CurrentUser';store_name='Root';certificate_sha256=$taskCertificateSHA;
                thumbprint=$taskThumbprint;certificate_path=$taskCertificatePath;dns_name=$taskDomain;
                applied=$false;created_utc=[DateTime]::UtcNow.ToString('o');certificate_preexisted=$false;private_key_imported=$false}
            $taskOwned | ConvertTo-Json | Set-Content -LiteralPath $taskOwnershipPath -Encoding UTF8
        }
        if ($taskOwned.applied -and $taskMatches.Count -ne 1) { throw 'Applied certificate disappeared; repair refused.' }
        if ($taskMatches.Count -eq 0) { $taskStore.Add($taskCertificate) }
        $taskMatches = @(Get-TaskStoreMatches $taskStore)
        if ($taskMatches.Count -ne 1) { throw 'Certificate import verification failed.' }
        Assert-TaskCertificate $taskMatches[0]
        $taskOwned.applied = $true
        $taskOwned | ConvertTo-Json | Set-Content -LiteralPath $taskOwnershipPath -Encoding UTF8
    } elseif ($Mode -eq 'Verify') {
        if ($taskOwned.removed_utc -or -not $taskOwned.applied -or $taskMatches.Count -ne 1) { throw 'Applied owned certificate missing or revoked.' }
    } else {
        # Only remove the exact pinned public leaf in this actual user's store.
        if ($taskMatches.Count -eq 1) { $taskStore.Remove($taskMatches[0]) }
        if (@(Get-TaskStoreMatches $taskStore).Count -ne 0) { throw 'Certificate removal verification failed.' }
        $taskOwned.applied = $false
        $taskOwned | Add-Member -MemberType NoteProperty -Name removed_utc -Value ([DateTime]::UtcNow.ToString('o')) -Force
        $taskOwned | ConvertTo-Json | Set-Content -LiteralPath $taskOwnershipPath -Encoding UTF8
    }
    @{format_version=1;mode=$Mode;sid=$taskIdentity.User.Value;thumbprint=$taskThumbprint;
        certificate_sha256=$taskCertificateSHA;store='CurrentUser/Root';verified=$true;client_started=$false} | ConvertTo-Json |
        Set-Content -LiteralPath (Join-Path $taskRun 'trust-result.json') -Encoding UTF8
} catch {
    @{code='LAB_CERTIFICATE_TRUST_FAILED';message=$_.Exception.Message} | ConvertTo-Json |
        Set-Content -LiteralPath (Join-Path $taskRun 'failure.json') -Encoding UTF8
    exit 1
} finally {
    if ($null -ne $taskStore) { $taskStore.Dispose() }
    $taskCertificate.Dispose()
}
