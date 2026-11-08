[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateSet('Preview','Create','Verify')][string]$Mode,
    [Parameter(Mandatory=$true)][string]$DeviceDirectory,
    [Parameter(Mandatory=$true)][string]$ExpectedSid,
    [string]$CertificateDirectory
)
$ErrorActionPreference='Stop'
function Reject([string]$Code) { throw [InvalidOperationException]::new($Code) }
function WriteJsonAscii([object]$Value,[int]$Depth) {
    $json=$Value | ConvertTo-Json -Depth $Depth -Compress
    return [regex]::Replace($json,'[^\x00-\x7F]',{ param($match) '\u{0:x4}' -f [int][char]$match.Value })
}
function PlainDirectory([string]$Value) {
    if ($Value -cnotmatch '^[A-Za-z]:[\\/]' -or ![IO.Path]::IsPathRooted($Value) -or $Value.StartsWith('\\') -or @($Value -split '[\\/]' | Where-Object { $_ -eq '..' }).Count) { Reject 'path-invalid' }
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
function CheckAcl([string]$Path,[string]$Sid) {
    $acl=Get-Acl -LiteralPath $Path
    $rules=$acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])
    $allowed=@($Sid,'S-1-5-18'); $present=@{}
    foreach($rule in $rules) {
        $id=$rule.IdentityReference.Value
        if ($id -cnotin $allowed) { Reject 'acl-not-private' }
        if ($rule.AccessControlType -ne [Security.AccessControl.AccessControlType]::Allow) { Reject 'acl-not-private' }
        if (($rule.FileSystemRights -band [Security.AccessControl.FileSystemRights]::FullControl) -eq [Security.AccessControl.FileSystemRights]::FullControl) { $present[$id]=$true }
    }
    if (!$present[$Sid] -or !$present['S-1-5-18']) { Reject 'acl-not-private' }
    $owner=([Security.Principal.NTAccount]$acl.Owner).Translate([Security.Principal.SecurityIdentifier]).Value
    if ($owner -cnotin $allowed) { Reject 'acl-owner' }
}
function CheckFile([string]$Path,[string]$Sid) {
    $item=Get-Item -LiteralPath $Path -Force
    if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { Reject 'file-invalid' }
    CheckAcl $Path $Sid
}
function Hash([string]$Path) { return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant() }
function ValidateChild([string]$Value,[string]$Root) {
    if (!$Value) { Reject 'certificate-directory-required' }
    $full=PlainDirectory $Value
    if (![StringComparer]::OrdinalIgnoreCase.Equals([IO.Path]::GetDirectoryName($full),$Root) -or
        [IO.Path]::GetFileName($full) -cnotmatch '^certificates-[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$') { Reject 'certificate-directory-invalid' }
    return $full
}
function CheckCerts([string]$Path,[string]$Sid) {
    CheckAcl $Path $Sid
    $names=@('base-cert.der','base-cert.pem','base-key.pem','open-cert.der','open-cert.pem','open-key.pem','manifest.json')
    $actual=@(Get-ChildItem -LiteralPath $Path -Force | ForEach-Object { $_.Name })
    if ($actual.Count -ne $names.Count -or @($actual | Where-Object { $_ -cnotin $names }).Count) { Reject 'files-invalid' }
    foreach($name in $names) { CheckFile (Join-Path $Path $name) $Sid }
    $manifest=Get-Content -LiteralPath (Join-Path $Path 'manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($manifest.format_version -ne 1 -or $manifest.sid -cne $Sid -or @($manifest.certificates).Count -ne 2) { Reject 'manifest-invalid' }
    $definitions=@(@('base','prod-api-activity.ys4fun.com'),@('open','open.ys4fun.com'))
    foreach($definition in $definitions) {
        $prefix=$definition[0]; $hostName=$definition[1]
        $rows=@($manifest.certificates | Where-Object { $_.name -ceq $prefix })
        if ($rows.Count -ne 1 -or $rows[0].dns -cne $hostName) { Reject 'manifest-invalid' }
        $row=$rows[0]
        foreach($ext in @('cert.der','cert.pem','key.pem')) {
            $name=$prefix+'-'+$ext
            if ((Hash (Join-Path $Path $name)) -cne $row.files.$name) { Reject 'file-digest-mismatch' }
        }
        $details=[AGDeviceCertificates]::Verify($Path,$prefix,$hostName)
        if ($details[0] -cne $row.thumbprint -or $details[1] -cne $row.not_before_utc -or $details[2] -cne $row.not_after_utc -or
            (Hash (Join-Path $Path ($prefix+'-cert.der'))) -cne $row.public_der_sha256) { Reject 'certificate-invalid' }
    }
    return $manifest
}
try {
    $current=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    if ($ExpectedSid -cne $current) { Reject 'sid-mismatch' }
    $root=PlainDirectory $DeviceDirectory
    CheckAcl $root $current
    if ($Mode -eq 'Preview') {
        if ($CertificateDirectory) {
            $dir=ValidateChild $CertificateDirectory $root
            Add-Type -Path (Join-Path $PSScriptRoot 'device-certificates.cs')
            $null=CheckCerts $dir $current
        }
        WriteJsonAscii -Value ([ordered]@{mode='Preview';device_directory=$root;sid=$current;hosts=@('prod-api-activity.ys4fun.com','open.ys4fun.com');valid=$true}) -Depth 5
        exit 0
    }
    Add-Type -Path (Join-Path $PSScriptRoot 'device-certificates.cs')
    if ($Mode -eq 'Create') {
        if ($CertificateDirectory) { Reject 'certificate-directory-not-allowed' }
        $dir=Join-Path $root ('certificates-'+[guid]::NewGuid().ToString())
        if ([IO.Directory]::Exists($dir) -or [IO.File]::Exists($dir)) { Reject 'destination-exists' }
        $sec=New-Object Security.AccessControl.DirectorySecurity
        $sec.SetAccessRuleProtection($true,$false)
        foreach($id in @($current,'S-1-5-18')) {
            $principal=New-Object Security.Principal.SecurityIdentifier($id)
            $rule=New-Object Security.AccessControl.FileSystemAccessRule($principal,'FullControl','ContainerInherit, ObjectInherit','None','Allow')
            $sec.AddAccessRule($rule)
        }
        $null=[IO.Directory]::CreateDirectory($dir,$sec)
        CheckAcl $dir $current
        [AGDeviceCertificates]::Create($dir,'base','prod-api-activity.ys4fun.com')
        [AGDeviceCertificates]::Create($dir,'open','open.ys4fun.com')
        $rows=foreach($definition in @(@('base','prod-api-activity.ys4fun.com'),@('open','open.ys4fun.com'))) {
            $prefix=$definition[0]; $details=[AGDeviceCertificates]::Verify($dir,$prefix,$definition[1]); $files=[ordered]@{}
            foreach($ext in @('cert.der','cert.pem','key.pem')) { $name=$prefix+'-'+$ext; $files[$name]=Hash (Join-Path $dir $name) }
            [ordered]@{name=$prefix;dns=$definition[1];thumbprint=$details[0];not_before_utc=$details[1];not_after_utc=$details[2];public_der_sha256=$files[($prefix+'-cert.der')];files=$files}
        }
        $manifest=[ordered]@{format_version=1;sid=$current;certificates=@($rows)}
        $bytes=[Text.UTF8Encoding]::new($false).GetBytes(($manifest | ConvertTo-Json -Depth 7))
        $file=[IO.File]::Open((Join-Path $dir 'manifest.json'),[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
        try { $file.Write($bytes,0,$bytes.Length);$file.Flush($true) } finally { $file.Dispose() }
        $checked=CheckCerts $dir $current
    } else {
        $dir=ValidateChild $CertificateDirectory $root
        $checked=CheckCerts $dir $current
    }
    $artifacts=[ordered]@{}
    foreach($name in @('base-cert.der','base-cert.pem','base-key.pem','open-cert.der','open-cert.pem','open-key.pem')) { $artifacts[$name]=Join-Path $dir $name }
    WriteJsonAscii -Value ([ordered]@{mode=$Mode;valid=$true;certificate_directory=$dir;manifest_path=(Join-Path $dir 'manifest.json');manifest_sha256=(Hash (Join-Path $dir 'manifest.json'));artifacts=$artifacts;certificates=$checked.certificates}) -Depth 8
} catch {
    $code=$_.Exception.Message
    if ($code -cnotmatch '^[a-z][a-z0-9-]{0,63}$') { $code='device-certificate-failed' }
    [Console]::Error.WriteLine('{"error":"'+$code+'"}')
    exit 1
}
