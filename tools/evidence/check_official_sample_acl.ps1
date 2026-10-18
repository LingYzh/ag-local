[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$RunDirectory,
    [Parameter(Mandatory = $true)][string]$Output
)

$ErrorActionPreference = 'Stop'
$taskStage = 'path_validation'

function Test-ReparsePoint([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force
    return [bool]($item.Attributes -band [IO.FileAttributes]::ReparsePoint)
}

function Get-FileSha256([string]$Path) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $stream = [IO.File]::OpenRead($Path)
        try { return ([BitConverter]::ToString($sha.ComputeHash($stream))).Replace('-', '').ToLowerInvariant() }
        finally { $stream.Dispose() }
    }
    finally { $sha.Dispose() }
}

try {
    if (-not [IO.Path]::IsPathRooted($RunDirectory) -or -not [IO.Path]::IsPathRooted($Output)) { throw 'absolute_path_required' }
    $taskStage = 'get_full_paths'
    $taskRun = [IO.Path]::GetFullPath($RunDirectory)
    $taskOut = [IO.Path]::GetFullPath($Output)
    $taskStage = 'run_exists'
    if (-not (Test-Path -LiteralPath $taskRun -PathType Container)) { throw 'run_directory_missing' }
    $taskStage = 'output_parent'
    $taskOutParent = [IO.Path]::GetDirectoryName($taskOut)
    if (-not (Test-Path -LiteralPath $taskOutParent -PathType Container)) { throw 'output_parent_missing' }
    $taskStage = 'output_outside_run'
    $taskRunPrefix = $taskRun.TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
    if ($taskOut.StartsWith($taskRunPrefix, [StringComparison]::OrdinalIgnoreCase)) { throw 'output_inside_private_run' }
    $taskStage = 'output_reparse'
    if ((Test-Path -LiteralPath $taskOut -PathType Leaf) -and (Test-ReparsePoint $taskOut)) { throw 'output_reparse_point' }
    $taskStage = 'run_reparse'
    if (Test-ReparsePoint $taskRun) { throw 'run_directory_reparse_point' }

    $taskStage = 'identity_and_directory_acl'
    $taskCurrent = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($null -eq $taskCurrent.User) { throw 'current_identity_unavailable' }
    $taskCurrentSid = $taskCurrent.User.Value
    $taskSystemSid = ([Security.Principal.SecurityIdentifier]::new([Security.Principal.WellKnownSidType]::LocalSystemSid, $null)).Value
    $taskAdminSid = ([Security.Principal.SecurityIdentifier]::new([Security.Principal.WellKnownSidType]::BuiltinAdministratorsSid, $null)).Value
    $taskAllowed = @($taskCurrentSid, $taskSystemSid, $taskAdminSid)
    $taskExpectedInheritance = [Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [Security.AccessControl.InheritanceFlags]::ObjectInherit

    $taskDirectoryAcl = Get-Acl -LiteralPath $taskRun
    $taskDirectoryRules = @($taskDirectoryAcl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
    $taskDirectoryIds = @()
    $taskDirectoryOwner = $taskDirectoryAcl.GetOwner([Security.Principal.SecurityIdentifier]).Value
    $taskDirectoryOk = $taskDirectoryAcl.AreAccessRulesProtected -and $taskDirectoryOwner -eq $taskCurrentSid -and $taskDirectoryRules.Count -eq 3
    foreach ($taskRule in $taskDirectoryRules) {
        $taskSid = $taskRule.IdentityReference.Value
        $taskDirectoryIds += $taskSid
        if (($taskAllowed -notcontains $taskSid) -or $taskRule.IsInherited -or $taskRule.AccessControlType -ne 'Allow' -or $taskRule.FileSystemRights -ne [Security.AccessControl.FileSystemRights]::FullControl -or $taskRule.InheritanceFlags -ne $taskExpectedInheritance -or $taskRule.PropagationFlags -ne 'None') {
            $taskDirectoryOk = $false
        }
    }
    if (@($taskDirectoryIds | Select-Object -Unique).Count -ne 3) { $taskDirectoryOk = $false }

    $taskStage = 'file_acl'
    $taskFileResults = @()
    foreach ($taskLeaf in @('capture.json', 'Player.log')) {
        $taskPath = Join-Path $taskRun $taskLeaf
        if (-not (Test-Path -LiteralPath $taskPath -PathType Leaf)) { throw 'private_input_missing' }
        $taskReparse = Test-ReparsePoint $taskPath
        $taskAcl = Get-Acl -LiteralPath $taskPath
        $taskRules = @($taskAcl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
        $taskIds = @()
        $taskOk = (-not $taskReparse) -and ($taskRules.Count -eq 3)
        foreach ($taskRule in $taskRules) {
            $taskSid = $taskRule.IdentityReference.Value
            $taskIds += $taskSid
            if (($taskAllowed -notcontains $taskSid) -or -not $taskRule.IsInherited -or $taskRule.AccessControlType -ne 'Allow' -or $taskRule.FileSystemRights -ne [Security.AccessControl.FileSystemRights]::FullControl -or $taskRule.InheritanceFlags -ne 'None' -or $taskRule.PropagationFlags -ne 'None') {
                $taskOk = $false
            }
        }
        if (@($taskIds | Select-Object -Unique).Count -ne 3) { $taskOk = $false }
        $taskFileResults += [pscustomobject]@{ file = $taskLeaf; ok = $taskOk; ace_count = $taskRules.Count; reparse = $taskReparse }
    }

    $taskStage = 'write_sanitized_result'
    $taskCheckerHash = Get-FileSha256 -Path $PSCommandPath
    $taskResult = [pscustomobject]@{
        format_version = 1
        checker_source_sha256 = $taskCheckerHash
        directory_acl_ok = $taskDirectoryOk
        directory_ace_count = $taskDirectoryRules.Count
        directory_reparse = $false
        allowed_principal_classes = @('current_user', 'SYSTEM', 'Administrators')
        files = $taskFileResults
        sid_values_exported = $false
        output_contains_paths = $false
    }
    $taskJson = $taskResult | ConvertTo-Json -Compress -Depth 4
    [IO.File]::WriteAllBytes($taskOut, [Text.Encoding]::UTF8.GetBytes($taskJson + "`n"))
    if (-not $taskDirectoryOk -or @($taskFileResults | Where-Object { -not $_.ok }).Count -gt 0) { throw 'acl_validation_failed' }
    [Console]::Out.WriteLine((@{ status = 'validated'; checker_source_sha256 = $taskCheckerHash; directory_ace_count = $taskDirectoryRules.Count; file_count = $taskFileResults.Count; sid_values_exported = $false } | ConvertTo-Json -Compress))
    exit 0
}
catch {
    [Console]::Error.WriteLine('acl_check_failed:' + $taskStage + ':' + $_.Exception.GetType().Name)
    exit 1
}
