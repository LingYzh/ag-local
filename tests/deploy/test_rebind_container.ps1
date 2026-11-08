param([Parameter(Mandatory=$true)][string]$Helper)
$ErrorActionPreference = 'Stop'
$tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
$fixtureName = 'ag-rebind-acl-' + [guid]::NewGuid()
$root = Join-Path $tempRoot $fixtureName
$null = New-Item -ItemType Directory -Path $root
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
function MakeReadOnly([string]$Path) {
    $null = New-Item -ItemType Directory -Path $Path
    $acl = New-Object Security.AccessControl.DirectorySecurity
    $acl.SetOwner((New-Object Security.Principal.SecurityIdentifier($sid)))
    $acl.SetAccessRuleProtection($true,$false)
    foreach ($row in @(@($sid,'ReadAndExecute'),@('S-1-5-18','FullControl'))) {
        $principal = New-Object Security.Principal.SecurityIdentifier($row[0])
        $acl.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule($principal,$row[1],'ContainerInherit, ObjectInherit','None','Allow')))
    }
    [IO.Directory]::SetAccessControl($Path,$acl)
}
function Sddl([string]$Path) {
    return (Get-Acl -LiteralPath $Path).GetSecurityDescriptorSddlForm([Security.AccessControl.AccessControlSections]'Owner, Group, Access')
}
function RunHelper([string]$Script,[string]$Path,[string]$Expected) {
    $previous = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $result = & $ps -NoProfile -EP Bypass -File $Script -NativeDirectory $Path -ExpectedSid $Expected 2>&1
        return $LASTEXITCODE
    } finally { $ErrorActionPreference = $previous }
}
try {
    $native = Join-Path $root 'native'
    MakeReadOnly $native
    $before = Sddl $native
    if ((RunHelper $Helper $native $sid) -ne 0) { throw 'create failed' }
    if ((Sddl $native) -cne $before) { throw 'parent ACL changed' }
    if ((RunHelper $Helper $native $sid) -ne 0) { throw 'reuse failed' }
    if ((RunHelper $Helper $native 'S-1-5-18') -eq 0) { throw 'wrong SID accepted' }
    $container = Join-Path $native 'client-bindings'
    $badAcl = [IO.Directory]::GetAccessControl($container,[Security.AccessControl.AccessControlSections]'Owner, Group, Access')
    $everyone = New-Object Security.Principal.SecurityIdentifier('S-1-1-0')
    $badAcl.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule($everyone,'ReadAndExecute','Allow')))
    [IO.Directory]::SetAccessControl($container,$badAcl)
    if ((RunHelper $Helper $native $sid) -eq 0) { throw 'unexpected ACL accepted' }
    $failureNative = Join-Path $root 'failure-native'
    MakeReadOnly $failureNative
    $beforeFailure = Sddl $failureNative
    $source = [IO.File]::ReadAllText($Helper)
    $needle = '$null = [IO.Directory]::CreateDirectory($container,$security)'
    $last = $source.LastIndexOf($needle,[StringComparison]::Ordinal)
    if ($last -lt 0) { throw 'injection point missing' }
    $source = $source.Remove($last,$needle.Length).Insert($last,"throw 'injected-failure'")
    $failureHelper = Join-Path $root 'failure-helper.ps1'
    [IO.File]::WriteAllText($failureHelper,$source,[Text.Encoding]::ASCII)
    if ((RunHelper $failureHelper $failureNative $sid) -eq 0) { throw 'injected failure accepted' }
    if ((Sddl $failureNative) -cne $beforeFailure) { throw 'failure did not restore ACL' }
    $linkNative = Join-Path $root 'link-native'
    $target = Join-Path $root 'link-target'
    $null = New-Item -ItemType Directory -Path $linkNative
    $null = New-Item -ItemType Directory -Path $target
    $link = Join-Path $linkNative 'client-bindings'
    $null = New-Item -ItemType Junction -Path $link -Target $target
    try {
        if ((RunHelper $Helper $linkNative $sid) -eq 0) { throw 'reparse container accepted' }
    } finally { Remove-Item -LiteralPath $link -Force }
    Write-Output 'rebind container ACL tests passed'
} finally {
    # Fixture parent is owned by this user; restore its inherited ACL so it can
    # be removed without touching any installation or persistent user data.
    foreach ($item in @(Get-ChildItem -LiteralPath $root -Directory -Force)) {
        $acl = New-Object Security.AccessControl.DirectorySecurity
        $principal = New-Object Security.Principal.SecurityIdentifier($sid)
        $acl.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule($principal,'FullControl','ContainerInherit, ObjectInherit','None','Allow')))
        [IO.Directory]::SetAccessControl($item.FullName,$acl)
    }
    $resolvedRoot = [IO.Path]::GetFullPath((Resolve-Path -LiteralPath $root).ProviderPath).TrimEnd('\')
    $rootItem = Get-Item -LiteralPath $resolvedRoot -Force
    if (![StringComparer]::OrdinalIgnoreCase.Equals([IO.Path]::GetDirectoryName($resolvedRoot),$tempRoot) -or
        [IO.Path]::GetFileName($resolvedRoot) -cne $fixtureName -or
        ($rootItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'fixture-cleanup-path-invalid' }
    Remove-Item -LiteralPath $resolvedRoot -Recurse -Force
}
