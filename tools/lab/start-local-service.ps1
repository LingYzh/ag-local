[CmdletBinding()]
param(
    [ValidateSet('Start', 'Check')]
    [string]$Mode = 'Start',
    [string]$ProfilePath = 'D:\ag-local\qa\h05\local-token-login-20261014-a\manual-service-profile-v1.json'
)

$ErrorActionPreference = 'Stop'

function Stop-WithMessage {
    param([string]$Message, [int]$Code = 2)
    [Console]::Error.WriteLine($Message)
    exit $Code
}

function Test-NoParentSegment {
    param([string]$Path)
    foreach ($part in ($Path -split '[\\/]')) {
        if ($part -eq '..') { return $false }
    }
    return $true
}

function Test-NoReparsePath {
    param([string]$Path)
    $fullPath = [System.IO.Path]::GetFullPath($Path)
    $root = [System.IO.Path]::GetPathRoot($fullPath)
    if ([string]::IsNullOrEmpty($root)) { return $false }
    $current = $root
    $relative = $fullPath.Substring($root.Length)
    foreach ($part in ($relative -split '[\\/]')) {
        if ([string]::IsNullOrEmpty($part)) { continue }
        $current = [System.IO.Path]::Combine($current, $part)
        if (Test-Path -LiteralPath $current) {
            $item = Get-Item -LiteralPath $current -Force
            if (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) { return $false }
        }
    }
    return $true
}

if ([string]::IsNullOrWhiteSpace($ProfilePath) -or -not [System.IO.Path]::IsPathRooted($ProfilePath)) {
    Stop-WithMessage 'Profile path must be an absolute path.'
}
if (-not (Test-NoParentSegment -Path $ProfilePath)) {
    Stop-WithMessage 'Profile path must not contain parent directory segments.'
}

try {
    $resolvedProfile = [System.IO.Path]::GetFullPath($ProfilePath)
} catch {
    Stop-WithMessage 'Profile path is invalid.'
}
if (-not (Test-NoReparsePath -Path $resolvedProfile)) {
    Stop-WithMessage 'Profile path must not contain reparse points.'
}
if (-not (Test-Path -LiteralPath $resolvedProfile -PathType Leaf)) {
    Stop-WithMessage 'The local service profile is not prepared. Please contact the agent to prepare the startup package.'
}

$profileInfo = Get-Item -LiteralPath $resolvedProfile -Force
if ($profileInfo.Length -gt 131072) {
    Stop-WithMessage 'Profile exceeds the 128 KiB size limit.'
}

try {
    $profileBytes = [System.IO.File]::ReadAllBytes($resolvedProfile)
    $utf8 = New-Object System.Text.UTF8Encoding($false, $true)
    $offset = 0
    if ($profileBytes.Length -ge 3 -and $profileBytes[0] -eq 239 -and $profileBytes[1] -eq 187 -and $profileBytes[2] -eq 191) {
        $offset = 3
    }
    $profileText = $utf8.GetString($profileBytes, $offset, $profileBytes.Length - $offset)
    $profileData = ConvertFrom-Json -InputObject $profileText
} catch {
    Stop-WithMessage 'Profile must be valid UTF-8 JSON.'
}

$fixedPython = 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe'
$serviceScript = 'D:\ag-local\tools\lab\run_local_service.py'
if (-not (Test-NoReparsePath -Path $fixedPython) -or -not (Test-Path -LiteralPath $fixedPython -PathType Leaf)) {
    Stop-WithMessage 'The fixed Python interpreter is unavailable or uses a reparse path.'
}
if (-not (Test-NoReparsePath -Path $serviceScript) -or -not (Test-Path -LiteralPath $serviceScript -PathType Leaf)) {
    Stop-WithMessage 'The local service launcher is not prepared. Please contact the agent to prepare the startup package.'
}

try {
    $profilePythonPath = [string]$profileData.python.path
    $profilePythonHash = [string]$profileData.python.sha256
} catch {
    Stop-WithMessage 'Profile is missing the Python interpreter binding.'
}
if (-not [string]::Equals($profilePythonPath, $fixedPython, [System.StringComparison]::OrdinalIgnoreCase)) {
    Stop-WithMessage 'Profile Python path does not match the fixed interpreter.'
}
if ($profilePythonHash -cnotmatch '^[0-9a-f]{64}$') {
    Stop-WithMessage 'Profile Python SHA-256 must be 64 lowercase hexadecimal characters.'
}
try {
    $actualPythonHash = (Get-FileHash -LiteralPath $fixedPython -Algorithm SHA256).Hash.ToLowerInvariant()
} catch {
    Stop-WithMessage 'Could not verify the fixed Python interpreter.'
}
if ($actualPythonHash -cne $profilePythonHash) {
    Stop-WithMessage 'Fixed Python interpreter SHA-256 does not match the profile.'
}

$arguments = @('-I', '-B', $serviceScript, '--profile', $resolvedProfile)
if ($Mode -eq 'Check') { $arguments += '--check' }
& $fixedPython @arguments
$launcherExitCode = $LASTEXITCODE
exit $launcherExitCode