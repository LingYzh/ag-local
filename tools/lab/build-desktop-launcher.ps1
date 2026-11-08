[CmdletBinding()]
param([switch]$PrepareOnly)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
# npm may inherit PowerShell 7's PSModulePath. Resolve the 5.1 built-ins explicitly.
Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1') -ErrorAction Stop
Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Management\Microsoft.PowerShell.Management.psd1') -ErrorAction Stop

function Get-LauncherSha256 {
    param([Parameter(Mandatory = $true)][string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Assert-LauncherNoReparsePoint {
    param([Parameter(Mandatory = $true)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return }
    $item = Get-Item -LiteralPath $Path -Force
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw ('Refusing to use a reparse point: ' + $Path)
    }
}

function Read-LauncherMetadata {
    param([Parameter(Mandatory = $true)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $null }
    Assert-LauncherNoReparsePoint $Path
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.Length -gt 65536) { throw 'Launcher metadata is too large.' }
    $jsonText = [IO.File]::ReadAllText($Path, (New-Object Text.UTF8Encoding($false, $true)))
    try { return ($jsonText | ConvertFrom-Json -ErrorAction Stop) }
    catch { throw 'Launcher metadata is invalid JSON.' }
}

function Test-LauncherOwnershipHash {
    param([string]$Path, [string]$Hash)
    try {
        $metadata = Read-LauncherMetadata $Path
        return ($null -ne $metadata -and
            [string]$metadata.productName -ceq 'Masurca Regulus' -and
            [string]$metadata.executableSha256 -ceq $Hash)
    } catch { return $false }
}

$repositoryRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$sourcePath = Join-Path $repositoryRoot 'tools\launcher\DesktopLauncher.cs'
$manifestPath = Join-Path $repositoryRoot 'tools\launcher\DesktopLauncher.exe.manifest'
$iconPath = Join-Path $repositoryRoot 'desktop\src\renderer\public\app-icon.ico'
$launcherPath = Join-Path $repositoryRoot 'MasurcaRegulus.exe'
$outputRoot = Join-Path $repositoryRoot 'desktop\out'
$ownershipPath = Join-Path $outputRoot 'latest-launcher.json'
$compilerPath = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'

foreach ($requiredPath in @($sourcePath, $manifestPath, $iconPath, $compilerPath)) {
    if (-not (Test-Path -LiteralPath $requiredPath -PathType Leaf)) {
        throw ('Required launcher build input is missing: ' + $requiredPath)
    }
    Assert-LauncherNoReparsePoint $requiredPath
}
if (-not (Test-Path -LiteralPath $outputRoot -PathType Container)) {
    throw ('Desktop package output directory is missing: ' + $outputRoot)
}
Assert-LauncherNoReparsePoint $launcherPath
Assert-LauncherNoReparsePoint $ownershipPath

if (Test-Path -LiteralPath $launcherPath -PathType Leaf) {
    $ownership = Read-LauncherMetadata $ownershipPath
    if ($null -eq $ownership -or
        [string]$ownership.productName -cne 'Masurca Regulus' -or
        [string]$ownership.executableSha256 -notmatch '^[a-fA-F0-9]{64}$') {
        throw 'The existing root launcher has no valid latest-launcher.json ownership record; it was left untouched.'
    }
    $existingHash = Get-LauncherSha256 $launcherPath
    if ($existingHash -cne ([string]$ownership.executableSha256).ToLowerInvariant()) {
        throw 'The existing root launcher hash does not match latest-launcher.json; it was left untouched.'
    }
}
elseif (Test-Path -LiteralPath $launcherPath) {
    throw 'The root launcher path exists but is not a regular file.'
}

$compilerVersion = (Get-Item -LiteralPath $compilerPath).VersionInfo.FileVersion
$sourceHash = Get-LauncherSha256 $sourcePath
$manifestHash = Get-LauncherSha256 $manifestPath
$iconHash = Get-LauncherSha256 $iconPath
$compilerHash = Get-LauncherSha256 $compilerPath
$stagingRoot = $outputRoot
$buildStamp = [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmss-fff') + '-' + [Guid]::NewGuid().ToString('N')
$buildDirectory = Join-Path $stagingRoot ('launcher-build-' + $buildStamp)
New-Item -ItemType Directory -Path $buildDirectory -ErrorAction Stop | Out-Null
$candidatePath = Join-Path $buildDirectory 'MasurcaRegulus.exe'
$compilerArguments = @(
    '/nologo',
    '/target:winexe',
    '/platform:x64',
    '/optimize+',
    '/debug-',
    ('/out:' + $candidatePath),
    ('/win32manifest:' + $manifestPath),
    ('/win32icon:' + $iconPath),
    '/reference:System.Windows.Forms.dll',
    $sourcePath
)
& $compilerPath @compilerArguments
if ($LASTEXITCODE -ne 0) {
    throw ('Desktop launcher compilation failed with exit code ' + $LASTEXITCODE + '.')
}
if (-not (Test-Path -LiteralPath $candidatePath -PathType Leaf)) {
    throw 'The C# compiler returned success without producing a launcher executable.'
}
$candidateHash = Get-LauncherSha256 $candidatePath
$record = [ordered]@{
    schemaVersion = 1
    productName = 'Masurca Regulus'
    source = 'tools/launcher/DesktopLauncher.cs'
    sourceSha256 = $sourceHash
    manifest = 'tools/launcher/DesktopLauncher.exe.manifest'
    manifestSha256 = $manifestHash
    icon = 'desktop/src/renderer/public/app-icon.ico'
    iconSha256 = $iconHash
    compiler = $compilerPath
    compilerVersion = $compilerVersion
    compilerSha256 = $compilerHash
    executable = 'MasurcaRegulus.exe'
    executableSha256 = $candidateHash
    builtAtUtc = [DateTime]::UtcNow.ToString('o')
}
$recordText = ($record | ConvertTo-Json -Depth 5) + "`r`n"
$candidateRecordPath = Join-Path $buildDirectory 'candidate.json'
[IO.File]::WriteAllText($candidateRecordPath, $recordText, (New-Object Text.UTF8Encoding($false)))

if ($PrepareOnly) {
    [pscustomobject]@{
        prepared = $true
        executable = $candidatePath
        executableSha256 = $candidateHash
        metadata = $candidateRecordPath
        published = $false
    } | ConvertTo-Json -Compress
    exit 0
}

$publishedHash = $candidateHash
$record.executable = 'MasurcaRegulus.exe'
$record.executableSha256 = $publishedHash
$publishedRecordText = ($record | ConvertTo-Json -Depth 5) + "`r`n"
$pendingOwnershipPath = Join-Path $buildDirectory 'latest-launcher.json'
[IO.File]::WriteAllText($pendingOwnershipPath, $publishedRecordText, (New-Object Text.UTF8Encoding($false)))

$hadLauncher = Test-Path -LiteralPath $launcherPath -PathType Leaf
$hadOwnership = Test-Path -LiteralPath $ownershipPath -PathType Leaf
$backupExecutable = Join-Path $buildDirectory 'MasurcaRegulus.previous.exe'
$failedExecutable = Join-Path $buildDirectory 'MasurcaRegulus.failed-publish.exe'
$backupOwnership = Join-Path $buildDirectory 'latest-launcher.previous.json'
$failedOwnership = Join-Path $buildDirectory 'latest-launcher.failed-publish.json'
$recoveryPath = Join-Path $buildDirectory 'publish-recovery.json'
$launcherPublished = $false
$ownershipPublished = $false

try {
    if ($hadLauncher) {
        Assert-LauncherNoReparsePoint $launcherPath
        if ((Get-LauncherSha256 $launcherPath) -cne $existingHash) {
            throw 'The existing launcher changed during compilation; publication was cancelled.'
        }
        [IO.File]::Replace($candidatePath, $launcherPath, $backupExecutable)
    }
    else {
        [IO.File]::Move($candidatePath, $launcherPath)
    }
    $launcherPublished = $true

    if ($hadOwnership) {
        [IO.File]::Replace($pendingOwnershipPath, $ownershipPath, $backupOwnership)
    }
    else {
        [IO.File]::Move($pendingOwnershipPath, $ownershipPath)
    }
    $ownershipPublished = $true
}
catch {
    $publishFailure = $_.Exception.Message
    $rollbackErrors = New-Object Collections.Generic.List[string]

    if ($launcherPublished -or (Test-LauncherOwnershipHash $ownershipPath $publishedHash)) {
        try {
            if (-not (Test-Path -LiteralPath $launcherPath -PathType Leaf) -or (Get-LauncherSha256 $launcherPath) -cne $publishedHash) {
                throw 'The root launcher changed during publication; automatic rollback was withheld.'
            }
            if ($hadLauncher) {
                if (-not (Test-Path -LiteralPath $backupExecutable -PathType Leaf)) { throw 'The previous launcher backup is missing.' }
                if ((Get-LauncherSha256 $backupExecutable) -cne $existingHash) { throw 'The previous launcher backup hash changed.' }
                [IO.File]::Replace($backupExecutable, $launcherPath, $failedExecutable)
            }
            else {
                [IO.File]::Move($launcherPath, $failedExecutable)
            }
        } catch { $rollbackErrors.Add(('Executable rollback failed: ' + $_.Exception.Message)) }
    }

    if (Test-LauncherOwnershipHash $ownershipPath $publishedHash) {
        try {
            if ($hadOwnership) {
                if (-not (Test-Path -LiteralPath $backupOwnership -PathType Leaf)) { throw 'The previous launcher metadata backup is missing.' }
                [IO.File]::Replace($backupOwnership, $ownershipPath, $failedOwnership)
            }
            else {
                [IO.File]::Move($ownershipPath, $failedOwnership)
            }
        } catch { $rollbackErrors.Add(('Ownership metadata rollback failed: ' + $_.Exception.Message)) }
    }

    if ($rollbackErrors.Count -gt 0) {
        $recovery = [ordered]@{
            status = 'rollback-incomplete'
            launcher = $launcherPath
            ownershipMetadata = $ownershipPath
            candidateSha256 = $publishedHash
            previousLauncherSha256 = if ($hadLauncher) { $existingHash } else { $null }
            backupExecutable = if (Test-Path -LiteralPath $backupExecutable -PathType Leaf) { $backupExecutable } else { $null }
            backupOwnership = if (Test-Path -LiteralPath $backupOwnership -PathType Leaf) { $backupOwnership } else { $null }
            publishError = $publishFailure
            rollbackErrors = @($rollbackErrors.ToArray())
        }
        [IO.File]::WriteAllText($recoveryPath, (($recovery | ConvertTo-Json -Depth 5) + "`r`n"), (New-Object Text.UTF8Encoding($false)))
        throw ('Launcher publication failed and automatic rollback was incomplete. Recovery details and backups are in ' + $recoveryPath + '. ' + $publishFailure)
    }

    throw ('Launcher publication failed; the previous consistent state was restored. ' + $publishFailure)
}

[pscustomobject]@{
    prepared = $true
    executable = $launcherPath
    executableSha256 = $publishedHash
    metadata = $ownershipPath
    published = $true
} | ConvertTo-Json -Compress
