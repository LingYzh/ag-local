# ASCII source for Windows PowerShell 5.1 and PowerShell 7+.
# These functions are read-only verifiers for per-install deployment inputs.

function Get-AGDeploymentCurrentSid {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($null -eq $identity -or $null -eq $identity.User -or [string]::IsNullOrWhiteSpace($identity.User.Value)) {
        throw 'Current Windows identity is unavailable.'
    }
    return [string]$identity.User.Value
}

function Assert-AGDeploymentOwnerSid {
    param([object]$Owner, [string]$CurrentSid)
    if ($null -eq $Owner -or $Owner.sid -isnot [string] -or [string]::IsNullOrWhiteSpace($CurrentSid) -or $Owner.sid -cne $CurrentSid) {
        throw 'Deployment owner does not match the current Windows SID.'
    }
}

function Assert-AGDeploymentAbsolutePath {
    param([string]$Path)
    if ([string]::IsNullOrWhiteSpace($Path) -or -not [IO.Path]::IsPathRooted($Path) -or [IO.Path]::GetFullPath($Path) -cne $Path) {
        throw 'Deployment verification path is not canonical.'
    }
    foreach ($part in ($Path -split '[\\/]')) {
        if ($part -eq '..') { throw 'Deployment verification path contains parent traversal.' }
    }
    Assert-TaskPlainPath $Path
}

function Assert-AGDeploymentCertificateOwnership {
    param([object]$Ownership, [object]$Owner, [string]$CurrentSid, [string]$ExpectedThumbprint, [string]$ExpectedCertificateHash)

    $fields = @('format_version', 'user_name', 'sid', 'store_location', 'store_name',
        'certificate_sha256', 'thumbprint', 'certificate_path', 'dns_name', 'applied',
        'created_utc', 'certificate_preexisted', 'private_key_imported')
    if (-not (Test-TaskExactFields $Ownership $fields) -or
        -not (Test-TaskIntegerValue $Ownership.format_version) -or $Ownership.format_version -ne 1 -or
        $Ownership.user_name -isnot [string] -or $Ownership.user_name -cne 'AGLocalLab' -or
        $Ownership.sid -isnot [string] -or $Ownership.sid -cne $Owner.sid -or $Ownership.sid -cne $CurrentSid -or
        $Ownership.store_location -isnot [string] -or $Ownership.store_location -cne 'CurrentUser' -or
        $Ownership.store_name -isnot [string] -or $Ownership.store_name -cne 'Root' -or
        $ExpectedThumbprint -cnotmatch '\A[0-9A-Fa-f]{40}\z' -or
        $ExpectedCertificateHash -cnotmatch '\A[0-9a-f]{64}\z' -or
        $Ownership.thumbprint -isnot [string] -or $Ownership.thumbprint -cne $ExpectedThumbprint -or
        $Ownership.certificate_sha256 -isnot [string] -or $Ownership.certificate_sha256 -cne $ExpectedCertificateHash -or
        $Ownership.certificate_path -isnot [string] -or [string]::IsNullOrWhiteSpace($Ownership.certificate_path) -or
        $Ownership.dns_name -isnot [string] -or [string]::IsNullOrWhiteSpace($Ownership.dns_name) -or
        $Ownership.applied -isnot [bool] -or -not $Ownership.applied -or
        $Ownership.certificate_preexisted -isnot [bool] -or $Ownership.certificate_preexisted -or
        $Ownership.private_key_imported -isnot [bool] -or $Ownership.private_key_imported) {
        throw 'Deployment certificate ownership record is invalid.'
    }
    $created = $Ownership.created_utc
    if ($created -is [DateTime]) { $created = $created.ToUniversalTime().ToString('o') }
    if ($created -isnot [string] -or $created -cnotmatch '\A\d{4}-\d{2}-\d{2}T') {
        throw 'Deployment certificate ownership timestamp is invalid.'
    }
}

function Assert-AGDeploymentCertificateStoreSnapshot {
    param([object[]]$CertificateMatches, [string]$ExpectedThumbprint, [string]$ExpectedCertificateHash)
    if ($CertificateMatches.Count -ne 1) {
        throw 'CurrentUser Root must contain exactly one matching deployment certificate.'
    }
    $certificate = $CertificateMatches[0]
    if ($null -eq $certificate -or $certificate.Thumbprint -isnot [string] -or
        $certificate.Thumbprint -cne $ExpectedThumbprint -or $certificate.HasPrivateKey -isnot [bool] -or
        $certificate.HasPrivateKey -or $certificate.RawData -isnot [byte[]] -or
        (Get-TaskBytesSha256 $certificate.RawData) -cne $ExpectedCertificateHash) {
        throw 'CurrentUser Root certificate does not match the deployment DER binding.'
    }
}

function Assert-AGDeploymentCachePayload {
    param([string]$Text, [object]$Seed)
    try { $root = ConvertFrom-TaskJsonStrict $Text } catch { throw 'SDK cache JSON is invalid.' }
    if (-not (Test-TaskExactFields $root @('YS_SDK_TOKEN_KEY', 'YS_SDK_ACCOUNT'))) {
        throw 'SDK cache root fields are invalid.'
    }
    $token = $root.YS_SDK_TOKEN_KEY
    $accountText = $root.YS_SDK_ACCOUNT
    if ($token -isnot [string] -or $token -cne $Seed.sdk_token -or $accountText -isnot [string] -or
        -not $accountText.TrimStart().StartsWith('[', [StringComparison]::Ordinal)) {
        throw 'SDK cache token contract is invalid.'
    }
    try { $accounts = ConvertFrom-TaskJsonStrict $accountText } catch { throw 'SDK account cache JSON is invalid.' }
    if ($null -eq $accounts) { $accounts = @() }
    elseif ($accounts -isnot [System.Array]) { $accounts = @($accounts) }
    if ($accounts.Count -ne 1) { throw 'SDK account cache must contain exactly one account.' }
    $account = $accounts[0]
    if (-not (Test-TaskExactFields $account @('areaCode', 'phone', 'password', 'lastLoginTime', 'token', 'isTimeout')) -or
        -not (Test-TaskIntegerValue $account.areaCode) -or [long]$account.areaCode -ne 86 -or
        $account.phone -isnot [string] -or $account.phone -cne $Seed.phone -or
        $account.password -isnot [string] -or $account.password -cne $Seed.password -or
        -not (Test-TaskIntegerValue $account.lastLoginTime) -or [long]$account.lastLoginTime -ne [long]$Seed.created_unix_ms -or
        $account.token -isnot [string] -or $account.token -cne $Seed.sdk_token -or
        $account.isTimeout -isnot [bool] -or $account.isTimeout) {
        throw 'SDK account cache does not match the local seed contract.'
    }
    return $true
}

function New-AGDeploymentRunDirectory {
    param([string]$OutputParent, [string]$Prefix)
    Assert-AGDeploymentAbsolutePath $OutputParent
    if (-not (Test-Path -LiteralPath $OutputParent -PathType Container)) { throw 'Deployment output parent is unavailable.' }
    for ($attempt = 0; $attempt -lt 3; $attempt++) {
        $runId = [Guid]::NewGuid().ToString('D').ToLowerInvariant()
        $runDirectory = Join-Path $OutputParent ($Prefix + $runId)
        Assert-TaskPlainPath $runDirectory -AllowMissingLeaf
        if (Test-Path -LiteralPath $runDirectory) { continue }
        New-Item -Path $runDirectory -ItemType Directory -ErrorAction Stop | Out-Null
        Assert-TaskPlainPath $runDirectory
        return $runId
    }
    throw 'Could not allocate a unique deployment verification directory.'
}

function Invoke-AGDeploymentCertificateVerify {
    param([string]$Directory, [string]$ExpectedThumbprint, [string]$ExpectedCertificateHash, [object]$Owner, [string]$OutputParent)

    $currentSid = Get-AGDeploymentCurrentSid
    Assert-AGDeploymentOwnerSid $Owner $currentSid
    Assert-AGDeploymentAbsolutePath $Directory
    if (-not (Test-Path -LiteralPath $Directory -PathType Container)) { throw 'Deployment certificate directory is unavailable.' }
    if ($ExpectedThumbprint -cnotmatch '\A[0-9A-Fa-f]{40}\z' -or $ExpectedCertificateHash -cnotmatch '\A[0-9a-f]{64}\z') {
        throw 'Deployment certificate binding is invalid.'
    }

    $certificatePath = Join-Path $Directory 'server-cert.cer'
    $ownershipPath = Join-Path $Directory 'trust-ownership.json'
    $certificateBytes = Read-TaskBoundedBytes $certificatePath 1048576
    if ((Get-TaskBytesSha256 $certificateBytes) -cne $ExpectedCertificateHash) { throw 'Deployment certificate DER hash mismatch.' }
    $ownership = Get-TaskJsonFile $ownershipPath 16384 -AllowBom
    Assert-AGDeploymentCertificateOwnership $ownership $Owner $currentSid $ExpectedThumbprint $ExpectedCertificateHash

    $certificate = $null
    $store = $null
    try {
        try {
            $certificate = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList (,$certificateBytes)
        } catch {
            throw 'Deployment certificate DER is invalid.'
        }
        if ($certificate.HasPrivateKey -or $certificate.Thumbprint -cne $ExpectedThumbprint -or
            (Get-TaskBytesSha256 $certificate.RawData) -cne $ExpectedCertificateHash) {
            throw 'Deployment certificate identity does not match its DER binding.'
        }
        $now = [DateTime]::UtcNow
        if ($now -lt $certificate.NotBefore.ToUniversalTime() -or $now -ge $certificate.NotAfter.ToUniversalTime()) {
            throw 'Deployment certificate is not currently valid.'
        }
        $store = New-Object System.Security.Cryptography.X509Certificates.X509Store -ArgumentList @(
            'Root', [System.Security.Cryptography.X509Certificates.StoreLocation]::CurrentUser
        )
        $store.Open([System.Security.Cryptography.X509Certificates.OpenFlags]::ReadOnly)
        $certificateMatches = @($store.Certificates | Where-Object { $_.Thumbprint -ceq $ExpectedThumbprint })
        Assert-AGDeploymentCertificateStoreSnapshot $certificateMatches $ExpectedThumbprint $ExpectedCertificateHash
    } finally {
        if ($null -ne $store) { $store.Dispose() }
        if ($null -ne $certificate) { $certificate.Dispose() }
    }

    $runId = New-AGDeploymentRunDirectory $OutputParent 'cert-'
    $runDirectory = Join-Path $OutputParent ('cert-' + $runId)
    $result = [ordered]@{
        format_version = 1
        mode = 'Verify'
        sid = $currentSid
        thumbprint = $ExpectedThumbprint
        certificate_sha256 = $ExpectedCertificateHash
        store = 'CurrentUser/Root'
        verified = $true
        client_started = $false
    }
    Write-TaskJsonCreateNew (Join-Path $runDirectory 'trust-result.json') $result
    return $runId
}

function Invoke-AGDeploymentSdkCacheVerify {
    param([object]$Plan, [object]$Owner, [object]$Profile, [string]$ObservationRun, [string]$OutputParent,
        [string]$SeedPath, [string]$OwnershipPath, [string]$SdkDirectory)

    $currentSid = Get-AGDeploymentCurrentSid
    Assert-AGDeploymentOwnerSid $Owner $currentSid
    foreach ($path in @($ObservationRun, $OutputParent, $SeedPath, $OwnershipPath, $SdkDirectory)) {
        Assert-AGDeploymentAbsolutePath $path
    }
    if (-not (Test-Path -LiteralPath $ObservationRun -PathType Container) -or
        -not (Test-Path -LiteralPath $OutputParent -PathType Container) -or
        -not (Test-Path -LiteralPath $SdkDirectory -PathType Container)) {
        throw 'Deployment SDK verification directory is unavailable.'
    }
    if ($null -eq $Plan -or $Plan.local_sdk_cache_seed_sha256 -isnot [string] -or
        $Plan.local_sdk_cache_seed_sha256 -cnotmatch '\A[0-9a-f]{64}\z' -or
        $Plan.local_seed_id -isnot [string] -or $Plan.cache_initializer_sha256 -isnot [string] -or
        $Plan.cache_initializer_sha256 -cnotmatch '\A[0-9a-f]{64}\z') {
        throw 'Deployment SDK verification plan is invalid.'
    }

    $seedBytes = Read-TaskBoundedBytes $SeedPath 8192
    $seedHash = Get-TaskBytesSha256 $seedBytes
    if ($seedHash -cne $Plan.local_sdk_cache_seed_sha256) { throw 'Deployment SDK seed hash mismatch.' }
    $seedDocument = ConvertFrom-TaskJsonBytesStrict $seedBytes
    $seed = Assert-TaskSeedObject $seedDocument
    if ($null -eq $seed -or $seed.seed_id -isnot [string] -or $seed.seed_id -cne $Plan.local_seed_id) {
        throw 'Deployment SDK seed identity mismatch.'
    }

    $ownershipBytes = Read-TaskBoundedBytes $OwnershipPath 16384
    $ownershipHash = Get-TaskBytesSha256 $ownershipBytes
    $ownershipText = ConvertFrom-TaskUtf8Bytes $ownershipBytes -AllowBom
    $ownership = ConvertFrom-TaskJsonStrict $ownershipText $ownershipHash
    Assert-TaskSdkCacheOwnership $ownership $Owner $Profile $Plan

    $cachePath = Join-Path $SdkDirectory 'ys_prefs.json'
    $cacheBytes = Read-TaskBoundedBytes $cachePath 8192
    $cacheHash = Get-TaskBytesSha256 $cacheBytes
    if ($ownership.cache_content_sha256 -isnot [string] -or $cacheHash -cne $ownership.cache_content_sha256) {
        throw 'Deployment SDK cache hash mismatch.'
    }
    $cacheText = ConvertFrom-TaskUtf8Bytes $cacheBytes
    $null = Assert-AGDeploymentCachePayload $cacheText $seed

    $seedBytesAfter = Read-TaskBoundedBytes $SeedPath 8192
    $ownershipBytesAfter = Read-TaskBoundedBytes $OwnershipPath 16384
    $cacheBytesAfter = Read-TaskBoundedBytes $cachePath 8192
    if ((Get-TaskBytesSha256 $seedBytesAfter) -cne $seedHash -or
        (Get-TaskBytesSha256 $ownershipBytesAfter) -cne $ownershipHash -or
        (Get-TaskBytesSha256 $cacheBytesAfter) -cne $cacheHash) {
        throw 'Deployment SDK verification inputs changed during verification.'
    }

    $runId = New-AGDeploymentRunDirectory $OutputParent 'sdk-cache-'
    $runDirectory = Join-Path $OutputParent ('sdk-cache-' + $runId)
    $result = [ordered]@{
        format_version = 1
        mode = 'Verify'
        cache_semantics = 'trial-hypothesis-not-SDK-accepted'
        cache_created = $false
        cache_verified = $true
        cache_removed = $false
        ownership_receipt_created = $false
        removal_receipt_created = $false
        sdk_acceptance_confirmed = $false
        client_started = $false
    }
    Write-TaskJsonCreateNew (Join-Path $runDirectory 'result.json') $result

    $verificationRecord = [ordered]@{
        format_version = 1
        run_id = $runId
        mode = 'Verify'
        cache_verified = $true
        sdk_acceptance_confirmed = $false
        client_started = $false
    }
    Assert-TaskCacheVerificationRecord ([pscustomobject]$verificationRecord)
    Write-TaskJsonCreateNew (Join-Path $ObservationRun 'cache-verification.json') $verificationRecord
    return $runId
}
