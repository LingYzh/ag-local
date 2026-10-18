param(
    [string]$UserName = 'AGLocalLab',
    [string]$LabRoot = 'D:\ag-local-lab',
    [switch]$Apply
)

# ASCII source for Windows PowerShell 5.1. No passwords are stored in reports.
$ErrorActionPreference = 'Stop'
if ($UserName -notmatch '^AGLocalLab(?:[0-9]{1,2})?$') { throw 'Unsupported lab user name.' }
$taskRoot = [IO.Path]::GetFullPath($LabRoot).TrimEnd('\')
if ($taskRoot -ne 'D:\ag-local-lab') { throw 'Only the reviewed lab root is supported.' }
$taskClient = Join-Path $taskRoot 'clients\5.3.1-307-321'
$taskFolders = @($taskClient, (Join-Path $taskRoot 'data'), (Join-Path $taskRoot 'logs'), (Join-Path $taskRoot 'saves'))
foreach ($taskFolder in $taskFolders) {
    if (-not (Test-Path -LiteralPath $taskFolder -PathType Container)) { throw 'Verified lab directory is missing.' }
    $taskCheck = Get-Item -LiteralPath $taskFolder -Force
    while ($null -ne $taskCheck) {
        if (($taskCheck.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Reparse path refused.' }
        $taskCheck = $taskCheck.Parent
    }
}
$taskReportPath = Join-Path $taskRoot ('isolation-user-' + $UserName + '.json')
if (Test-Path -LiteralPath $taskReportPath) { throw 'Existing ownership report refused.' }
$taskExisting = Get-LocalUser -Name $UserName -ErrorAction SilentlyContinue
if ($null -ne $taskExisting) { throw 'Existing Windows account refused.' }
$taskPlan = [ordered]@{
    format_version = 1
    user_name = $UserName
    account_type = 'local-standard-user'
    account_expiry_days = 30
    user_state = 'Separate HKCU and LocalLow; original profile is not migrated.'
    filesystem_permissions = 'Adds Modify on four lab subdirectories; inherited permissions elsewhere remain.'
    filesystem_confinement = $false
    directories = $taskFolders
    network_changes = 'None. Network admission is a separate reviewed step before client launch.'
    client_started = $false
    apply_requested = [bool]$Apply
}
if (-not $Apply) { $taskPlan | ConvertTo-Json -Depth 5; exit 0 }
$taskPrincipal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $taskPrincipal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Run Apply in an elevated Windows PowerShell console.'
}
$taskPassword = Read-Host 'Set a NEW password for the isolated lab account (not your normal password)' -AsSecureString
try {
    $taskUser = New-LocalUser -Name $UserName -Password $taskPassword -Disabled `
        -Description 'AG-Local isolated client experiment' `
        -AccountExpires (Get-Date).AddDays(30)
} finally {
    $taskPassword.Dispose()
}
$taskPlan['sid'] = $taskUser.SID.Value
$taskPlan['account_enabled'] = $false
$taskPlan['created_utc'] = [DateTime]::UtcNow.ToString('o')
$taskPlan | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $taskReportPath -Encoding UTF8
try {
    $taskUsersGroup = Get-LocalGroup -SID 'S-1-5-32-545'
    Add-LocalGroupMember -Group $taskUsersGroup -Member $taskUser
    foreach ($taskFolder in $taskFolders) {
        $taskAcl = Get-Acl -LiteralPath $taskFolder
        $taskRule = New-Object Security.AccessControl.FileSystemAccessRule(
            $taskUser.SID,
            [Security.AccessControl.FileSystemRights]::Modify,
            ([Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [Security.AccessControl.InheritanceFlags]::ObjectInherit),
            [Security.AccessControl.PropagationFlags]::None,
            [Security.AccessControl.AccessControlType]::Allow
        )
        $taskAcl.AddAccessRule($taskRule)
        Set-Acl -LiteralPath $taskFolder -AclObject $taskAcl
    }
    $taskAdmins = Get-LocalGroupMember -SID 'S-1-5-32-544'
    if (@($taskAdmins | Where-Object { $_.SID.Value -eq $taskUser.SID.Value }).Count -ne 0) {
        throw 'Lab account must not be an administrator.'
    }
    Enable-LocalUser -SID $taskUser.SID
    $taskPlan['account_enabled'] = $true
    $taskPlan['provisioned'] = $true
    $taskPlan | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $taskReportPath -Encoding UTF8
} catch {
    $taskPlan['provisioned'] = $false
    $taskPlan['failure'] = 'Provisioning incomplete; account remains disabled. Review ownership report before cleanup.'
    Disable-LocalUser -SID $taskUser.SID
    $taskPlan | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $taskReportPath -Encoding UTF8
    throw
}
Write-Output 'Isolated standard user prepared. No client has been started.'
