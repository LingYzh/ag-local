[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateSet('Prepare','Inspect','TrustPreview','TrustInstall')][string]$Mode,
    [Parameter(Mandatory=$true)][string]$ParentDirectory,
    [Parameter(Mandatory=$true)][string]$ExpectedSid,
    [string]$CertificateDirectory
)
$ErrorActionPreference='Stop'
function Reject([string]$Code) { throw [InvalidOperationException]::new($Code) }
function WriteJsonAscii([object]$Value,[int]$Depth) {
    $json=$Value | ConvertTo-Json -Depth $Depth -Compress
    return [regex]::Replace($json,'[^\x00-\x7F]',{ param($match) '\u{0:x4}' -f [int][char]$match.Value })
}
function Plain([string]$Value) {
    if ($Value -cnotmatch '^[A-Za-z]:[\\/]' -or ![IO.Path]::IsPathRooted($Value) -or $Value.StartsWith('\') -or $Value.Contains('"') -or
        @($Value -split '[\\/]' | Where-Object { $_ -eq '..' }).Count) { Reject 'path-invalid' }
    $full=[IO.Path]::GetFullPath($Value)
    $pathRoot=[IO.Path]::GetPathRoot($full)
    if (![StringComparer]::OrdinalIgnoreCase.Equals($full,$pathRoot)) { $full=$full.TrimEnd([char[]]@('\','/')) }
    $item=Get-Item -LiteralPath $full -Force
    if (!$item.PSIsContainer) { Reject 'path-invalid' }
    $part=$item
    while ($null -ne $part) {
        if (($part.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { Reject 'path-reparse' }
        $part=$part.Parent
    }
    return $full
}
function PrivateAcl([string]$Path,[string]$Sid) {
    $acl=Get-Acl -LiteralPath $Path
    $rules=$acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])
    $allowed=@($Sid,'S-1-5-18'); $present=@{}
    foreach($rule in $rules) {
        $id=$rule.IdentityReference.Value
        if ($id -cnotin $allowed -or $rule.AccessControlType -ne [Security.AccessControl.AccessControlType]::Allow) { Reject 'acl-not-private' }
        if (($rule.FileSystemRights -band [Security.AccessControl.FileSystemRights]::FullControl) -eq [Security.AccessControl.FileSystemRights]::FullControl) { $present[$id]=$true }
    }
    if (!$present[$Sid] -or !$present['S-1-5-18']) { Reject 'acl-not-private' }
    $owner=([Security.Principal.NTAccount]$acl.Owner).Translate([Security.Principal.SecurityIdentifier]).Value
    if ($owner -cnotin $allowed) { Reject 'acl-owner' }
}
function WriteNew([string]$Path,[object]$Value) {
    $raw=[Text.UTF8Encoding]::new($false).GetBytes(($Value | ConvertTo-Json -Depth 8))
    $file=[IO.File]::Open($Path,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try { $file.Write($raw,0,$raw.Length);$file.Flush($true) } finally { $file.Dispose() }
}
function ReadMarker([string]$Root,[string]$Sid) {
    $markerPath=Join-Path $Root 'library.json'
    $markerItem=Get-Item -LiteralPath $markerPath -Force
    if ($markerItem.PSIsContainer -or ($markerItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $markerItem.Length -gt 4096) { Reject 'library-marker-invalid' }
    PrivateAcl $markerPath $Sid
    $value=Get-Content -LiteralPath $markerPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($value.format_version -ne 1 -or $value.sid -cne $Sid -or $value.library_id -cnotmatch '^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$' -or
        @($value.PSObject.Properties).Count -ne 4) { Reject 'library-marker-invalid' }
    return $value
}
try {
    $sid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    if ($sid -cne $ExpectedSid) { Reject 'sid-mismatch' }
    $parent=Plain $ParentDirectory
    $root=Join-Path $parent 'MasurcaRegulus'
    $official=[IO.Path]::GetFullPath((Join-Path ([Environment]::GetFolderPath('UserProfile')) 'AppData\LocalLow\yongshi\AetherGazer')).TrimEnd('\')
    foreach($pair in @(@($root,$official),@($official,$root))) {
        if ([StringComparer]::OrdinalIgnoreCase.Equals($pair[0],$pair[1]) -or
            $pair[0].StartsWith($pair[1]+'\',[StringComparison]::OrdinalIgnoreCase)) { Reject 'official-state-overlap' }
    }
    if (!(Test-Path -LiteralPath $root)) {
        if ($Mode -ne 'Prepare') { Reject 'library-not-created' }
        $sec=New-Object Security.AccessControl.DirectorySecurity
        $sec.SetAccessRuleProtection($true,$false)
        foreach($id in @($sid,'S-1-5-18')) {
            $principal=New-Object Security.Principal.SecurityIdentifier($id)
            $rule=New-Object Security.AccessControl.FileSystemAccessRule($principal,'FullControl','ContainerInherit, ObjectInherit','None','Allow')
            $sec.AddAccessRule($rule)
        }
        $staging=Join-Path $parent ('.MasurcaRegulus-setup-'+[guid]::NewGuid().ToString())
        if (Test-Path -LiteralPath $staging) { Reject 'staging-exists' }
        $null=[IO.Directory]::CreateDirectory($staging,$sec)
        $null=Plain $staging
        PrivateAcl $staging $sid
        $stageMarker=Join-Path $staging 'library.json'
        $stageValue=[ordered]@{format_version=1;sid=$sid;library_id=[guid]::NewGuid().ToString();created_utc=[DateTime]::UtcNow.ToString('o')}
        WriteNew $stageMarker $stageValue
        $checked=ReadMarker $staging $sid
        if ($checked.library_id -cne $stageValue.library_id -or $checked.created_utc -cne $stageValue.created_utc) { Reject 'library-marker-invalid' }
        # Recheck both direct-child paths and all ancestry immediately before
        # the same-volume, no-overwrite move. Preserve abandoned staging on error.
        $verifiedParent=Plain $parent
        $verifiedStage=Plain $staging
        $expectedRoot=[IO.Path]::GetFullPath((Join-Path $verifiedParent 'MasurcaRegulus'))
        if (![StringComparer]::OrdinalIgnoreCase.Equals($verifiedParent,$parent) -or
            ![StringComparer]::OrdinalIgnoreCase.Equals([IO.Path]::GetDirectoryName($verifiedStage),$verifiedParent) -or
            ![StringComparer]::OrdinalIgnoreCase.Equals([IO.Path]::GetDirectoryName($expectedRoot),$verifiedParent) -or
            ![StringComparer]::OrdinalIgnoreCase.Equals($expectedRoot,$root) -or
            [IO.Path]::GetFileName($verifiedStage) -cnotmatch '^\.MasurcaRegulus-setup-[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$' -or
            (Test-Path -LiteralPath $expectedRoot) -or [IO.File]::Exists($expectedRoot) -or [IO.Directory]::Exists($expectedRoot)) { Reject 'staging-validation-failed' }
        PrivateAcl $verifiedStage $sid
        $stageFiles=@(Get-ChildItem -LiteralPath $verifiedStage -Force)
        if ($stageFiles.Count -ne 1 -or $stageFiles[0].Name -cne 'library.json') { Reject 'staging-validation-failed' }
        $checked=ReadMarker $verifiedStage $sid
        if ($checked.library_id -cne $stageValue.library_id -or $checked.created_utc -cne $stageValue.created_utc) { Reject 'library-marker-invalid' }
        [IO.Directory]::Move($verifiedStage,$expectedRoot)
    }
    $null=Plain $root
    PrivateAcl $root $sid
    $value=ReadMarker $root $sid
    $trust=@()
    if ($Mode -in @('TrustPreview','TrustInstall')) {
        if (!$CertificateDirectory) { Reject 'certificate-directory-required' }
        $certOutput=& (Join-Path $PSScriptRoot 'device-certificates.ps1') -Mode Verify -DeviceDirectory $root -ExpectedSid $sid -CertificateDirectory $CertificateDirectory
        $certs=$certOutput | ConvertFrom-Json
        if ($certs.valid -ne $true) { Reject 'certificate-verification-failed' }
        $store=New-Object Security.Cryptography.X509Certificates.X509Store('Root','CurrentUser')
        $flag=if($Mode -eq 'TrustInstall'){[Security.Cryptography.X509Certificates.OpenFlags]::ReadWrite}else{[Security.Cryptography.X509Certificates.OpenFlags]::ReadOnly}
        $store.Open($flag)
        try {
            foreach($row in $certs.certificates) {
                $der=Join-Path $certs.certificate_directory ($row.name+'-cert.der')
                $cert=New-Object Security.Cryptography.X509Certificates.X509Certificate2($der)
                try {
                    if ($cert.HasPrivateKey -or $cert.Thumbprint -cne $row.thumbprint) { Reject 'public-certificate-invalid' }
                    $found=@($store.Certificates | Where-Object { $_.Thumbprint -ceq $cert.Thumbprint })
                    $present=$found.Count -eq 1
                    if ($found.Count -gt 1) { Reject 'duplicate-trust-entry' }
                    if ($present -and [Convert]::ToBase64String($found[0].RawData) -cne [Convert]::ToBase64String($cert.RawData)) { Reject 'trust-entry-mismatch' }
                    if (!$present -and $Mode -eq 'TrustInstall') {
                        $store.Add($cert)
                        $found=@($store.Certificates | Where-Object { $_.Thumbprint -ceq $cert.Thumbprint })
                        if ($found.Count -ne 1) { Reject 'trust-not-installed' }
                        $present=$true
                    }
                    $trust+=@([ordered]@{host=$row.dns;thumbprint=$row.thumbprint;public_der_sha256=$row.public_der_sha256;installed=$present})
                } finally { $cert.Dispose() }
            }
        } finally { $store.Close() }
    }
    WriteJsonAscii -Value ([ordered]@{mode=$Mode;library_root=$root;library_id=$value.library_id;sid=$sid;trust=@($trust);valid=$true}) -Depth 6
} catch {
    $code=$_.Exception.Message
    if ($code -cnotmatch '^[a-z][a-z0-9-]{0,63}$') { $code='device-library-failed' }
    [Console]::Error.WriteLine('{"error":"'+$code+'"}')
    exit 1
}
