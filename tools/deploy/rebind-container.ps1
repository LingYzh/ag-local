[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$NativeDirectory,
    [Parameter(Mandatory=$true)][string]$ExpectedSid
)
$ErrorActionPreference = 'Stop'
function Reject([string]$Code) { throw [InvalidOperationException]::new($Code) }
function PlainDirectory([string]$Value) {
    if ($Value -cnotmatch '^[A-Za-z]:\\' -or $Value.Contains('"') -or
        @($Value -split '[\\/]' | Where-Object { $_ -eq '..' -or $_ -eq '.' }).Count) { Reject 'path-invalid' }
    $full = [IO.Path]::GetFullPath($Value).TrimEnd('\')
    if (![StringComparer]::OrdinalIgnoreCase.Equals($full, $Value)) { Reject 'path-not-canonical' }
    $item = Get-Item -LiteralPath $full -Force
    if (!$item.PSIsContainer) { Reject 'path-invalid' }
    while ($null -ne $item) {
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { Reject 'path-reparse' }
        $item = $item.Parent
    }
    return $full
}
function OwnerSid([Security.AccessControl.DirectorySecurity]$Acl) {
    return $Acl.GetOwner([Security.Principal.SecurityIdentifier]).Value
}
function PrivateDirectory([string]$Path,[string]$Sid) {
    $null = PlainDirectory $Path
    $acl = [IO.Directory]::GetAccessControl($Path,[Security.AccessControl.AccessControlSections]'Owner, Group, Access')
    if ((OwnerSid $acl) -cne $Sid -or !$acl.AreAccessRulesProtected) { Reject 'container-acl-invalid' }
    $rules = @($acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]))
    if ($rules.Count -ne 2) { Reject 'container-acl-invalid' }
    $seen = @{}
    foreach ($rule in $rules) {
        $id = $rule.IdentityReference.Value
        if ($id -cnotin @($Sid,'S-1-5-18') -or $seen.ContainsKey($id) -or $rule.IsInherited -or
            $rule.AccessControlType -ne 'Allow' -or $rule.FileSystemRights -ne 'FullControl' -or
            $rule.InheritanceFlags -ne 'ContainerInherit, ObjectInherit' -or $rule.PropagationFlags -ne 'None') {
            Reject 'container-acl-invalid'
        }
        $seen[$id] = $true
    }
    if (!$seen[$Sid] -or !$seen['S-1-5-18']) { Reject 'container-acl-invalid' }
}
try {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    if ($sid -cne $ExpectedSid) { Reject 'sid-mismatch' }
    $native = PlainDirectory $NativeDirectory
    $parentAcl = [IO.Directory]::GetAccessControl($native,[Security.AccessControl.AccessControlSections]'Owner, Group, Access')
    if ((OwnerSid $parentAcl) -cne $sid) { Reject 'parent-owner-mismatch' }
    $container = Join-Path $native 'client-bindings'
    if (!(Test-Path -LiteralPath $container)) {
        $security = New-Object Security.AccessControl.DirectorySecurity
        $security.SetOwner((New-Object Security.Principal.SecurityIdentifier($sid)))
        $security.SetAccessRuleProtection($true,$false)
        foreach ($id in @($sid,'S-1-5-18')) {
            $principal = New-Object Security.Principal.SecurityIdentifier($id)
            $security.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule($principal,'FullControl','ContainerInherit, ObjectInherit','None','Allow')))
        }
        $sections = [Security.AccessControl.AccessControlSections]'Owner, Group, Access'
        $original = $parentAcl.GetSecurityDescriptorSddlForm($sections)
        $originalAccess = $parentAcl.GetSecurityDescriptorSddlForm([Security.AccessControl.AccessControlSections]::Access)
        $changed = $false
        try {
            try {
                $null = [IO.Directory]::CreateDirectory($container,$security)
            } catch [UnauthorizedAccessException] {
                # The temporary ACE applies to this directory only; it cannot
                # be inherited by the new directory or any existing child.
                $principal = New-Object Security.Principal.SecurityIdentifier($sid)
                $rule = New-Object Security.AccessControl.FileSystemAccessRule($principal,'CreateDirectories','None','None','Allow')
                $parentAcl.AddAccessRule($rule)
                $changed = $true
                [IO.Directory]::SetAccessControl($native,$parentAcl)
                $null = PlainDirectory $native
                if (Test-Path -LiteralPath $container) { Reject 'container-occupied' }
                $null = [IO.Directory]::CreateDirectory($container,$security)
            }
        } finally {
            if ($changed) {
                $restore = [IO.Directory]::GetAccessControl($native,$sections)
                $restore.SetSecurityDescriptorSddlForm($originalAccess,[Security.AccessControl.AccessControlSections]::Access)
                [IO.Directory]::SetAccessControl($native,$restore)
                $after = [IO.Directory]::GetAccessControl($native,$sections)
                if ($after.GetSecurityDescriptorSddlForm($sections) -cne $original -or
                    (OwnerSid $after) -cne $sid) { Reject 'parent-acl-restore-failed' }
            }
        }
    }
    PrivateDirectory $container $sid
    # Windows PowerShell 5.1 may encode redirected output in the ANSI code page.
    # Keep the protocol ASCII so UTF-8 callers round-trip every UTF-16 character.
    $json = [ordered]@{valid=$true;container=$container} | ConvertTo-Json -Compress
    [regex]::Replace($json,'[^\x00-\x7F]',{ param($match) '\u{0:x4}' -f [int][char]$match.Value })
} catch {
    [Console]::Error.WriteLine('rebind-container-failed: ' + $_.Exception.Message)
    exit 1
}
