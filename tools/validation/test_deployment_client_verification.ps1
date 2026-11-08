# ASCII synthetic validation only. Never read a real user SDK cache or certificate store.
$ErrorActionPreference = 'Stop'
$modulePath = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\lab\deployment-client-verification.ps1'))
$sourceText = [IO.File]::ReadAllText($modulePath)
if ($sourceText -match '[^\x00-\x7F]') { throw 'Deployment verifier source must remain ASCII.' }
$parseTokens = $null
$parseErrors = $null
[void][Management.Automation.Language.Parser]::ParseFile($modulePath, [ref]$parseTokens, [ref]$parseErrors)
if (@($parseErrors).Count -ne 0) { throw 'Deployment verifier parse errors.' }

function Test-TaskExactFields {
    param([object]$Value, [string[]]$Expected)
    if ($null -eq $Value -or $Value -isnot [Management.Automation.PSCustomObject]) { return $false }
    $names = @($Value.PSObject.Properties | ForEach-Object { [string]$_.Name })
    if ($names.Count -ne $Expected.Count) { return $false }
    foreach ($name in $Expected) { if (-not ($names -ccontains $name)) { return $false } }
    return $true
}
function Test-TaskIntegerValue {
    param([object]$Value)
    if ($null -eq $Value -or $Value -is [bool]) { return $false }
    return ($Value -is [byte] -or $Value -is [sbyte] -or $Value -is [int16] -or
        $Value -is [uint16] -or $Value -is [int32] -or $Value -is [uint32] -or
        $Value -is [int64] -or $Value -is [uint64])
}
function Assert-TaskPlainPath {
    param([string]$Path, [switch]$AllowMissingLeaf)
    if ([string]::IsNullOrWhiteSpace($Path)) { throw 'Synthetic empty path.' }
    $fullPath = [IO.Path]::GetFullPath($Path)
    if (-not (Test-Path -LiteralPath $fullPath)) {
        if (-not $AllowMissingLeaf) { throw 'Synthetic path missing.' }
        $parent = [IO.Path]::GetDirectoryName($fullPath)
        if (-not (Test-Path -LiteralPath $parent -PathType Container)) { throw 'Synthetic parent missing.' }
        $fullPath = $parent
    }
    $cursor = $fullPath
    while (-not [string]::IsNullOrWhiteSpace($cursor)) {
        if (Test-Path -LiteralPath $cursor) {
            $item = Get-Item -LiteralPath $cursor -Force
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Synthetic reparse path.' }
            if ($item -is [IO.FileInfo]) { $cursor = $item.DirectoryName }
            elseif ($null -ne $item.Parent) { $cursor = $item.Parent.FullName }
            else { $cursor = $null }
        } else { $cursor = [IO.Path]::GetDirectoryName($cursor) }
    }
}
function Read-TaskBoundedBytes {
    param([string]$Path, [long]$MaximumBytes)
    Assert-TaskPlainPath $Path
    $stream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        $length = [long]$stream.Length
        if ($length -lt 1 -or $length -gt $MaximumBytes) { throw 'Synthetic read size invalid.' }
        $bytes = New-Object byte[] ([int]$length)
        $offset = 0
        while ($offset -lt $bytes.Length) {
            $count = $stream.Read($bytes, $offset, $bytes.Length - $offset)
            if ($count -le 0) { throw 'Synthetic read truncated.' }
            $offset += $count
        }
        if ($stream.Length -ne $length -or $stream.Position -ne $length -or $stream.ReadByte() -ne -1) {
            throw 'Synthetic file changed during read.'
        }
        Assert-TaskPlainPath $Path
        return ,$bytes
    } finally { $stream.Dispose() }
}
function Get-TaskBytesSha256 {
    param([byte[]]$Bytes)
    $algorithm = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($algorithm.ComputeHash($Bytes)).Replace('-', '').ToLowerInvariant()) }
    finally { $algorithm.Dispose() }
}
function ConvertFrom-TaskUtf8Bytes {
    param([byte[]]$Bytes, [switch]$AllowBom)
    $offset = 0
    if ($Bytes.Length -ge 3 -and $Bytes[0] -eq 239 -and $Bytes[1] -eq 187 -and $Bytes[2] -eq 191) {
        if (-not $AllowBom) { throw 'Synthetic BOM refused.' }
        $offset = 3
    }
    $encoding = New-Object System.Text.UTF8Encoding($false, $true)
    return $encoding.GetString($Bytes, $offset, $Bytes.Length - $offset)
}
function ConvertFrom-TaskJsonStrict {
    param([string]$Text, [string]$RawBytesSha256)
    return (ConvertFrom-Json -InputObject $Text -ErrorAction Stop)
}
function ConvertFrom-TaskJsonBytesStrict {
    param([byte[]]$Bytes, [switch]$AllowBom)
    $text = ConvertFrom-TaskUtf8Bytes $Bytes -AllowBom:$AllowBom
    return (ConvertFrom-TaskJsonStrict $text (Get-TaskBytesSha256 $Bytes))
}
function Get-TaskJsonFile {
    param([string]$Path, [long]$MaximumBytes, [switch]$AllowBom)
    $bytes = Read-TaskBoundedBytes $Path $MaximumBytes
    return (ConvertFrom-TaskJsonBytesStrict $bytes -AllowBom:$AllowBom)
}
function Write-TaskJsonCreateNew {
    param([string]$Path, [object]$Value)
    Assert-TaskPlainPath $Path -AllowMissingLeaf
    $text = ConvertTo-Json -InputObject $Value -Depth 12
    $encoding = New-Object System.Text.UTF8Encoding($false, $true)
    $bytes = $encoding.GetBytes($text + [Environment]::NewLine)
    $stream = [IO.File]::Open($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try { $stream.Write($bytes, 0, $bytes.Length); $stream.Flush($true) }
    finally { $stream.Dispose() }
}
function Test-TaskSha256 {
    param([object]$Value)
    return ($Value -is [string] -and $Value -cmatch '\A[0-9a-f]{64}\z')
}
function Assert-TaskSeedObject {
    param([object]$Value)
    if (-not (Test-TaskExactFields $Value @('format_version','seed_id','created_unix_ms','sdk_user_id','sdk_token','phone','password'))) {
        throw 'Synthetic seed fields invalid.'
    }
    if ($Value.format_version -ne 1 -or $Value.seed_id -cnotmatch '\A[0-9a-f-]{36}\z' -or
        $Value.sdk_token -isnot [string] -or $Value.phone -isnot [string] -or $Value.password -isnot [string] -or
        -not (Test-TaskIntegerValue $Value.created_unix_ms)) { throw 'Synthetic seed contract invalid.' }
    return $Value
}
function Assert-TaskSdkCacheOwnership {
    param([object]$Receipt, [object]$Owner, [object]$Profile, [object]$Plan)
    $fields = @('format_version','created_new_file','actual_sid_private','seed_sha256','seed_id',
        'cache_content_sha256','tool_sha256','profile_path_private','cache_semantics','sdk_acceptance_confirmed')
    if (-not (Test-TaskExactFields $Receipt $fields) -or
        -not (Test-TaskIntegerValue $Receipt.format_version) -or $Receipt.format_version -ne 1 -or
        $Receipt.created_new_file -isnot [bool] -or -not $Receipt.created_new_file -or
        $Receipt.actual_sid_private -isnot [string] -or $Receipt.actual_sid_private -cne $Owner.sid -or
        $Receipt.seed_sha256 -isnot [string] -or $Receipt.seed_sha256 -cne $Plan.local_sdk_cache_seed_sha256 -or
        $Receipt.seed_id -isnot [string] -or $Receipt.seed_id -cne $Plan.local_seed_id -or
        -not (Test-TaskSha256 $Receipt.cache_content_sha256) -or
        $Receipt.tool_sha256 -isnot [string] -or $Receipt.tool_sha256 -cne $Plan.cache_initializer_sha256 -or
        $Receipt.profile_path_private -isnot [string] -or $Receipt.profile_path_private -cne $Profile.profile -or
        $Receipt.cache_semantics -isnot [string] -or $Receipt.cache_semantics -cne 'trial-hypothesis-not-SDK-accepted' -or
        $Receipt.sdk_acceptance_confirmed -isnot [bool] -or $Receipt.sdk_acceptance_confirmed) {
        throw 'Synthetic SDK ownership binding invalid.'
    }
}
function Assert-TaskCacheVerificationRecord {
    param([object]$Record)
    if (-not (Test-TaskExactFields $Record @('format_version','run_id','mode','cache_verified','sdk_acceptance_confirmed','client_started')) -or
        $Record.format_version -ne 1 -or $Record.run_id -notmatch '\A[0-9a-f-]{36}\z' -or
        $Record.mode -cne 'Verify' -or $Record.cache_verified -isnot [bool] -or -not $Record.cache_verified -or
        $Record.sdk_acceptance_confirmed -isnot [bool] -or $Record.sdk_acceptance_confirmed -or
        $Record.client_started -isnot [bool] -or $Record.client_started) { throw 'Synthetic verification record invalid.' }
}
function Assert-TaskRejected {
    param([scriptblock]$Action, [string]$Name)
    $rejected = $false
    try { & $Action | Out-Null } catch { $rejected = $true }
    if (-not $rejected) { throw ('Expected rejection: ' + $Name) }
}
function Write-TestJson {
    param([string]$Path, [object]$Value)
    $text = ConvertTo-Json -InputObject $Value -Depth 12 -Compress
    $encoding = New-Object System.Text.UTF8Encoding($false, $true)
    [IO.File]::WriteAllText($Path, $text, $encoding)
}
function Copy-TaskJsonValue {
    param([object]$Value)
    return (ConvertFrom-Json -InputObject (ConvertTo-Json -InputObject $Value -Depth 16 -Compress) -ErrorAction Stop)
}

. $modulePath
$caseCount = 0
$sid = 'S-1-5-21-101-202-303-1001'
$owner = [pscustomobject]@{sid=$sid}
$expectedThumbprint = 'A' * 40
$certificateBytes = [byte[]]@(1, 3, 5, 7, 9, 11)
$certificateHash = Get-TaskBytesSha256 $certificateBytes
$ownership = [pscustomobject][ordered]@{
    format_version=1; user_name='AGLocalLab'; sid=$sid; store_location='CurrentUser'; store_name='Root'
    certificate_sha256=$certificateHash; thumbprint=$expectedThumbprint
    certificate_path='Z:\former-install\server-cert.cer'; dns_name='synthetic.invalid'
    applied=$true; created_utc='2026-11-01T00:00:00.0000000Z'
    certificate_preexisted=$false; private_key_imported=$false
}
Assert-AGDeploymentOwnerSid $owner $sid
Assert-AGDeploymentCertificateOwnership $ownership $owner $sid $expectedThumbprint $certificateHash
if (Test-Path -LiteralPath $ownership.certificate_path) { throw 'Historical certificate path fixture unexpectedly exists.' }
$caseCount++
Assert-TaskRejected { Assert-AGDeploymentOwnerSid $owner 'S-1-5-21-101-202-303-1002' } 'owner-sid-mismatch'
$caseCount++
$badOwnership = Copy-TaskJsonValue $ownership
$badOwnership | Add-Member -NotePropertyName removed_utc -NotePropertyValue '2026-11-02T00:00:00Z'
Assert-TaskRejected { Assert-AGDeploymentCertificateOwnership $badOwnership $owner $sid $expectedThumbprint $certificateHash } 'removed-certificate-ownership'
$caseCount++
$badOwnership = Copy-TaskJsonValue $ownership
$badOwnership.private_key_imported = $true
Assert-TaskRejected { Assert-AGDeploymentCertificateOwnership $badOwnership $owner $sid $expectedThumbprint $certificateHash } 'private-key-imported'
$caseCount++

$mockCertificate = [pscustomobject]@{Thumbprint=$expectedThumbprint;HasPrivateKey=$false;RawData=$certificateBytes}
Assert-AGDeploymentCertificateStoreSnapshot @($mockCertificate) $expectedThumbprint $certificateHash
$caseCount++
Assert-TaskRejected { Assert-AGDeploymentCertificateStoreSnapshot @() $expectedThumbprint $certificateHash } 'root-certificate-missing'
$caseCount++
Assert-TaskRejected { Assert-AGDeploymentCertificateStoreSnapshot @($mockCertificate, $mockCertificate) $expectedThumbprint $certificateHash } 'root-certificate-duplicate'
$caseCount++
$badCertificate = [pscustomobject]@{Thumbprint=$expectedThumbprint;HasPrivateKey=$true;RawData=$certificateBytes}
Assert-TaskRejected { Assert-AGDeploymentCertificateStoreSnapshot @($badCertificate) $expectedThumbprint $certificateHash } 'root-private-key-present'
$caseCount++
$badCertificate = [pscustomobject]@{Thumbprint=$expectedThumbprint;HasPrivateKey=$false;RawData=[byte[]]@(1,2,3)}
Assert-TaskRejected { Assert-AGDeploymentCertificateStoreSnapshot @($badCertificate) $expectedThumbprint $certificateHash } 'root-der-hash-mismatch'
$caseCount++

$syntheticToken = 'fixture-sdk-token-never-output'
$syntheticPhone = '5550102040'
$syntheticPassword = 'fixture-password-never-output'
$seed = [pscustomobject][ordered]@{
    format_version=1; seed_id='31d9cb65-c5d6-4d58-972b-2e40c267fb45'
    created_unix_ms=[long]1700000000123; sdk_user_id=[long]123456789012345678
    sdk_token=$syntheticToken; phone=$syntheticPhone; password=$syntheticPassword
}
$null = Assert-TaskSeedObject $seed
$account = [ordered]@{areaCode=86;phone=$seed.phone;password=$seed.password;lastLoginTime=$seed.created_unix_ms;token=$seed.sdk_token;isTimeout=$false}
$accountText = ConvertTo-Json -InputObject @($account) -Depth 6 -Compress
if (-not $accountText.TrimStart().StartsWith('[', [StringComparison]::Ordinal)) { throw 'Synthetic nested account array was not serialized.' }
$cacheText = ConvertTo-Json -InputObject ([ordered]@{YS_SDK_TOKEN_KEY=$seed.sdk_token;YS_SDK_ACCOUNT=$accountText}) -Depth 6 -Compress
if (-not (Assert-AGDeploymentCachePayload $cacheText $seed)) { throw 'Valid synthetic cache rejected.' }
$caseCount++
$badAccount = [ordered]@{areaCode=86;phone=$seed.phone;password=$seed.password;lastLoginTime=$seed.created_unix_ms;token=$seed.sdk_token;isTimeout=$true}
$badCacheText = ConvertTo-Json -InputObject ([ordered]@{YS_SDK_TOKEN_KEY=$seed.sdk_token;YS_SDK_ACCOUNT=(ConvertTo-Json -InputObject @($badAccount) -Depth 6 -Compress)}) -Depth 6 -Compress
Assert-TaskRejected { Assert-AGDeploymentCachePayload $badCacheText $seed } 'cache-timeout-true'
$caseCount++
$badCacheText = ConvertTo-Json -InputObject ([ordered]@{YS_SDK_TOKEN_KEY=$seed.sdk_token;YS_SDK_ACCOUNT=$accountText;extra='synthetic'}) -Depth 6 -Compress
Assert-TaskRejected { Assert-AGDeploymentCachePayload $badCacheText $seed } 'cache-extra-root-field'
$caseCount++

$fixtureRoot = Join-Path ([IO.Path]::GetTempPath()) ('ag-deployment-client-verification-' + [Guid]::NewGuid().ToString('D'))
$resolvedFixtureRoot = [IO.Path]::GetFullPath($fixtureRoot)
$tempPrefix = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\'
if (-not $resolvedFixtureRoot.StartsWith($tempPrefix, [StringComparison]::OrdinalIgnoreCase)) { throw 'Synthetic fixture root escaped TEMP.' }
New-Item -Path $fixtureRoot -ItemType Directory | Out-Null
try {
    $seedPath = Join-Path $fixtureRoot 'seed.json'
    $ownershipPath = Join-Path $fixtureRoot 'SDK-cache-ownership.json'
    $sdkDirectory = Join-Path $fixtureRoot 'sdk'
    $outputParent = Join-Path $fixtureRoot 'output'
    $observationRun = Join-Path $fixtureRoot 'observation'
    New-Item -Path $sdkDirectory -ItemType Directory | Out-Null
    New-Item -Path $outputParent -ItemType Directory | Out-Null
    New-Item -Path $observationRun -ItemType Directory | Out-Null
    Write-TestJson $seedPath $seed
    $seedBytesBefore = [IO.File]::ReadAllBytes($seedPath)
    $seedHash = Get-TaskBytesSha256 $seedBytesBefore
    $plan = [pscustomobject]@{local_sdk_cache_seed_sha256=$seedHash;local_seed_id=$seed.seed_id;cache_initializer_sha256=('b' * 64)}
    $profile = [pscustomobject]@{profile=$fixtureRoot}
    $currentSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $currentOwner = [pscustomobject]@{sid=[string]$currentSid}
    $cachePath = Join-Path $sdkDirectory 'ys_prefs.json'
    Write-TestJson $cachePath ([ordered]@{YS_SDK_TOKEN_KEY=$seed.sdk_token;YS_SDK_ACCOUNT=$accountText})
    $cacheBytesBefore = [IO.File]::ReadAllBytes($cachePath)
    $cacheHash = Get-TaskBytesSha256 $cacheBytesBefore
    $receipt = [pscustomobject][ordered]@{
        format_version=1;created_new_file=$true;actual_sid_private=$currentSid
        seed_sha256=$seedHash;seed_id=$seed.seed_id;cache_content_sha256=$cacheHash
        tool_sha256=$plan.cache_initializer_sha256;profile_path_private=$profile.profile
        cache_semantics='trial-hypothesis-not-SDK-accepted';sdk_acceptance_confirmed=$false
    }
    Write-TestJson $ownershipPath $receipt
    $ownershipBytesBefore = [IO.File]::ReadAllBytes($ownershipPath)
    $runId = Invoke-AGDeploymentSdkCacheVerify -Plan $plan -Owner $currentOwner -Profile $profile -ObservationRun $observationRun -OutputParent $outputParent -SeedPath $seedPath -OwnershipPath $ownershipPath -SdkDirectory $sdkDirectory
    if ($runId -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z') { throw 'Synthetic SDK verification run ID is invalid.' }
    $runDirectory = Join-Path $outputParent ('sdk-cache-' + $runId)
    $resultPath = Join-Path $runDirectory 'result.json'
    $recordPath = Join-Path $observationRun 'cache-verification.json'
    if (-not (Test-Path -LiteralPath $resultPath -PathType Leaf) -or -not (Test-Path -LiteralPath $recordPath -PathType Leaf) -or (Test-Path -LiteralPath (Join-Path $runDirectory 'temp'))) {
        throw 'Synthetic SDK verification output layout is invalid.'
    }
    $result = Get-TaskJsonFile $resultPath 8192
    $record = Get-TaskJsonFile $recordPath 8192
    if (-not (Test-TaskExactFields $result @('format_version','mode','cache_semantics','cache_created','cache_verified','cache_removed','ownership_receipt_created','removal_receipt_created','sdk_acceptance_confirmed','client_started')) -or
        -not $result.cache_verified -or $result.cache_created -or $result.cache_removed -or
        $result.ownership_receipt_created -or $result.removal_receipt_created -or $result.sdk_acceptance_confirmed -or $result.client_started) {
        throw 'Synthetic SDK result did not retain the read-only result contract.'
    }
    Assert-TaskCacheVerificationRecord $record
    $resultText = [IO.File]::ReadAllText($resultPath)
    $recordText = [IO.File]::ReadAllText($recordPath)
    if ($resultText.Contains($syntheticToken) -or $recordText.Contains($syntheticToken) -or
        $resultText.Contains($syntheticPassword) -or $recordText.Contains($syntheticPassword)) {
        throw 'Synthetic secret value leaked into a verification record.'
    }
    if ((Get-TaskBytesSha256 ([IO.File]::ReadAllBytes($seedPath))) -cne $seedHash -or
        (Get-TaskBytesSha256 ([IO.File]::ReadAllBytes($ownershipPath))) -cne (Get-TaskBytesSha256 $ownershipBytesBefore) -or
        (Get-TaskBytesSha256 ([IO.File]::ReadAllBytes($cachePath))) -cne $cacheHash) {
        throw 'Synthetic read-only verification changed one of its input files.'
    }
    if (@(Get-ChildItem -LiteralPath $outputParent -Force).Count -ne 1) { throw 'Synthetic verifier wrote outside its single run directory.' }
    $caseCount++
} finally {
    $resolvedFixtureRoot = [IO.Path]::GetFullPath($fixtureRoot)
    if (-not $resolvedFixtureRoot.StartsWith($tempPrefix, [StringComparison]::OrdinalIgnoreCase) -or
        [IO.Path]::GetFileName($resolvedFixtureRoot) -notmatch '\Aag-deployment-client-verification-[0-9a-f-]{36}\z') {
        throw 'Synthetic fixture cleanup escaped TEMP.'
    }
    Remove-Item -LiteralPath $resolvedFixtureRoot -Recurse -Force
}
Write-Output ('Deployment client verification synthetic checks passed: ' + $caseCount)
