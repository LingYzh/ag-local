[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateSet('Preview','InitializationLogin','InitializeCurrentUser')][string]$Mode,
    [Parameter(Mandatory=$true)][string]$DeploymentPath,
    [Parameter(Mandatory=$true)][string]$DeploymentSha256,
    [switch]$Desktop,
    [string]$OperationId,
    [string]$ExpectedInstanceId,
    [string]$ExpectedManifestSha256,
    [string]$ExpectedProfileSha256,
    [string]$OwnerWindowHandle
)
$ErrorActionPreference = 'Stop'
$taskDelegated = $false
function Get-FileSha([string]$Path) {
    $taskStream = [IO.File]::Open($Path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    $taskHash = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($taskHash.ComputeHash($taskStream))).Replace('-','').ToLowerInvariant() }
    finally { $taskHash.Dispose(); $taskStream.Dispose() }
}
function Read-Json([string]$Path) {
    return [IO.File]::ReadAllText($Path,[Text.Encoding]::UTF8) | ConvertFrom-Json
}
function Plain-Path([string]$Path,[bool]$Directory) {
    if (![IO.Path]::IsPathRooted($Path) -or $Path.StartsWith('\\') -or $Path.Contains('"')) { throw 'path-invalid' }
    $taskFull=[IO.Path]::GetFullPath($Path)
    if (![string]::Equals($taskFull,$Path,[StringComparison]::OrdinalIgnoreCase)) { throw 'path-not-canonical' }
    $taskItem=Get-Item -LiteralPath $taskFull -Force
    if ($Directory -and $taskItem -isnot [IO.DirectoryInfo]) { throw 'path-kind' }
    if (!$Directory -and $taskItem -isnot [IO.FileInfo]) { throw 'path-kind' }
    while ($null -ne $taskItem) {
        if (($taskItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'path-reparse' }
        if ($taskItem -is [IO.FileInfo]) { $taskItem=$taskItem.Directory } else { $taskItem=$taskItem.Parent }
    }
    return $taskFull
}
try {
    if ($DeploymentSha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'deployment-hash' }
    $taskDeployment=Plain-Path $DeploymentPath $false
    if ((Get-FileSha $taskDeployment) -cne $DeploymentSha256) { throw 'deployment-pin' }
    $taskLayout=Read-Json $taskDeployment
    if ($taskLayout.format_version -ne 2 -or $taskLayout.strategy -cne 'current-user-lightweight') { throw 'deployment-strategy' }
    $taskApp=Plain-Path $taskLayout.application_root $true
    $taskControl=Plain-Path $taskLayout.control_root $true
    $taskProfilePath=Plain-Path (Join-Path $taskControl 'profile.json') $false
    $taskProfileSha=Get-FileSha $taskProfilePath
    if ($ExpectedProfileSha256 -and $taskProfileSha -cne $ExpectedProfileSha256) { throw 'profile-pin' }
    $taskProfile=Read-Json $taskProfilePath
    if (($taskProfile.format_version -ne 3 -and $taskProfile.format_version -ne 4) -or
        ($taskProfile.format_version -eq 4 -and $taskProfile.store_kind -cne 'sqlite-events-v1') -or
        $taskProfile.deployment_instance.path -cne $taskDeployment -or
        $taskProfile.deployment_instance.sha256 -cne $DeploymentSha256) { throw 'profile-binding' }
    $taskPython=Plain-Path $taskProfile.python.path $false
    $taskRuntime=Plain-Path $taskLayout.runtime_root $true
    if (!$taskPython.StartsWith($taskRuntime.TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase) -or
        (Get-FileSha $taskPython) -cne $taskProfile.python.sha256) { throw 'python-pin' }
    foreach ($taskRelative in @('tools/lab/current_user_client.py','tools/lab/current_user_runtime.py')) {
        $taskPath=Plain-Path (Join-Path $taskApp $taskRelative.Replace('/','\')) $false
        $taskExpected=$taskProfile.launch_files.PSObject.Properties[$taskRelative].Value
        if ($taskExpected -cnotmatch '^[0-9a-f]{64}$' -or (Get-FileSha $taskPath) -cne $taskExpected) { throw 'client-source-pin' }
    }
    $taskMode=if($Mode -eq 'Preview'){'preview'}elseif($Mode -eq 'InitializeCurrentUser'){'initialize'}else{'launch'}
    $taskArgs=@('-B','-I','-X','utf8',(Join-Path $taskApp 'tools\lab\current_user_client.py'),
                '--deployment',$taskDeployment,'--deployment-sha',$DeploymentSha256,'--mode',$taskMode)
    if ($Desktop) {
        if ($taskMode -ne 'launch' -or $OperationId -cnotmatch '^[0-9a-f-]{36}$' -or
            $ExpectedInstanceId -cnotmatch '^[0-9a-f-]{36}$' -or $ExpectedManifestSha256 -cnotmatch '^[0-9a-f]{64}$' -or
            $ExpectedProfileSha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'desktop-arguments' }
        $taskArgs+=@('--desktop','--operation-id',$OperationId)
    }
    if ($ExpectedInstanceId) { $taskArgs+=@('--expected-instance',$ExpectedInstanceId) }
    if ($ExpectedManifestSha256) { $taskArgs+=@('--expected-manifest',$ExpectedManifestSha256) }
    if ($ExpectedProfileSha256) { $taskArgs+=@('--expected-profile-sha',$ExpectedProfileSha256) }
    $taskDelegated=$true
    & $taskPython @taskArgs 2>$null
    exit $LASTEXITCODE
} catch {
    if (!$taskDelegated) {
        if ($Desktop -and $OperationId -cmatch '^[0-9a-f-]{36}$' -and $ExpectedInstanceId -cmatch '^[0-9a-f-]{36}$' -and $ExpectedManifestSha256 -cmatch '^[0-9a-f]{64}$') {
            Write-Output ('{"kind":"failure","version":1,"operationId":"'+$OperationId+'","instanceId":"'+$ExpectedInstanceId+'","manifestSha256":"'+$ExpectedManifestSha256+'","code":"CLIENT_LAUNCH_FAILED","mayHaveStarted":false}')
        } elseif (!$Desktop) { Write-Output '{"error":"launcher-preflight","client_started":false}' }
    }
    exit 1
}
