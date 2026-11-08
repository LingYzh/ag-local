param(
    [Parameter(Mandatory = $true)]
    [string]$RunRoot
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$qaRoot = Join-Path $repoRoot 'qa\h08-deployment-20261107'
$runRootFull = [System.IO.Path]::GetFullPath($RunRoot).TrimEnd('\')
$allowedPrefix = ([System.IO.Path]::GetFullPath((Join-Path $qaRoot 'profile-probe-')))

if (-not $runRootFull.StartsWith($allowedPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw 'RunRoot is outside the allowed profile-probe QA directory.'
}
if (-not (Test-Path -LiteralPath $runRootFull -PathType Container)) {
    throw 'RunRoot must be a new, pre-created QA directory.'
}

$sourcePath = Join-Path $PSScriptRoot 'profile_probe_full.cpp'
$exePath = Join-Path $runRootFull 'profile_probe.exe'
$objectPath = Join-Path $runRootFull 'profile_probe.obj'
$batchPath = Join-Path $runRootFull 'build_profile_probe.cmd'
$vcvarsPath = 'C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat'
$cmdPath = Join-Path $env:WINDIR 'System32\cmd.exe'

foreach ($requiredPath in @($sourcePath, $vcvarsPath, $cmdPath)) {
    if (-not (Test-Path -LiteralPath $requiredPath -PathType Leaf)) {
        throw "Required build input is missing: $requiredPath"
    }
}
if ((Test-Path -LiteralPath $exePath) -or (Test-Path -LiteralPath $objectPath) -or (Test-Path -LiteralPath $batchPath)) {
    throw 'A build output already exists in this run directory; refusing to overwrite it.'
}

$batchLines = @(
    '@echo off'
    ('call "{0}" >nul' -f $vcvarsPath)
    'if errorlevel 1 exit /b %errorlevel%'
    ('cl.exe /nologo /std:c++17 /EHsc /W4 /MT /DUNICODE /D_UNICODE /Fe:"{0}" /Fo:"{1}" "{2}"' -f $exePath, $objectPath, $sourcePath)
    'exit /b %errorlevel%'
)
Set-Content -LiteralPath $batchPath -Value $batchLines -Encoding ASCII

& $cmdPath /d /c $batchPath
$buildExitCode = $LASTEXITCODE
if ($buildExitCode -ne 0) {
    throw "MSVC build failed with exit code $buildExitCode. Build artifacts are retained at $runRootFull."
}
if (-not (Test-Path -LiteralPath $exePath -PathType Leaf)) {
    throw 'MSVC returned success but did not create profile_probe.exe.'
}

Get-Item -LiteralPath $exePath | Select-Object FullName, Length
