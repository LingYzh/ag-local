[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$RunRoot,
    [string]$DetoursZip
)
$ErrorActionPreference = 'Stop'
$commit = 'e4bfd6b03e50de46b47abfbd1e46b384f0c5f833'
$expectedHash = 'FEF0B17C5C3C9356FB8BA7366A3B196149DAADD131FB6A92ABEDA1CB4D3B9B85'
$url = 'https://github.com/microsoft/Detours/archive/e4bfd6b03e50de46b47abfbd1e46b384f0c5f833.zip'
if (![System.IO.Path]::IsPathRooted($RunRoot) -or !(Test-Path -LiteralPath $RunRoot -PathType Container)) { throw 'RunRoot must be an existing absolute directory.' }
$root = (Resolve-Path -LiteralPath $RunRoot).Path
if ($root -match '[^\x20-\x7e]' -or $root.Contains('"')) { throw 'RunRoot must use an ASCII path without quotes for this Detours sample.' }
$qa = Join-Path $root ('adapter-probe-' + [guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $qa | Out-Null
$zip = Join-Path $qa 'detours.zip'
if ($DetoursZip) {
    if (!(Test-Path -LiteralPath $DetoursZip -PathType Leaf)) { throw 'DetoursZip does not exist.' }
    Copy-Item -LiteralPath $DetoursZip -Destination $zip
} else { Invoke-WebRequest -Uri $url -OutFile $zip }
if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $expectedHash) { throw "Detours archive hash mismatch; retained at $zip" }
Expand-Archive -LiteralPath $zip -DestinationPath $qa
$detours = Join-Path $qa ('Detours-' + $commit)
$vcvars = 'C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat'
if (!(Test-Path -LiteralPath $vcvars -PathType Leaf)) { throw 'Expected Visual Studio 2022 vcvars64.bat is missing.' }
$bat = Join-Path $qa 'build.bat'
$lines = @(
    '@echo off',
    ('call "' + $vcvars + '" >nul'),
    'if errorlevel 1 exit /b 1',
    'set DETOURS_TARGET_PROCESSOR=X64',
    ('cd /d "' + (Join-Path $detours 'src') + '"'),
    'nmake',
    'if errorlevel 1 exit /b 1',
    ('cd /d "' + $qa + '"'),
    ('cl /nologo /EHsc /LD /I"' + $detours + '\include" "' + (Join-Path $PSScriptRoot 'adapter.cpp') + '" /link /out:adapter.dll "' + $detours + '\lib.X64\detours.lib" advapi32.lib shell32.lib ole32.lib uuid.lib'),
    'if errorlevel 1 exit /b 1',
    ('cl /nologo /EHsc "' + (Join-Path $PSScriptRoot 'probe.cpp') + '" /link /out:probe.exe advapi32.lib shell32.lib ole32.lib uuid.lib'),
    'if errorlevel 1 exit /b 1',
    ('cl /nologo /EHsc /I"' + $detours + '\include" "' + (Join-Path $PSScriptRoot 'launcher.cpp') + '" /link /out:launcher.exe "' + $detours + '\lib.X64\detours.lib" advapi32.lib ole32.lib'),
    'exit /b %errorlevel%'
)
[System.IO.File]::WriteAllLines($bat, $lines, [System.Text.Encoding]::ASCII)
& $bat
if ($LASTEXITCODE -ne 0) { throw "Build failed; artifacts retained at $qa" }
$folder = Join-Path $qa 'LocalLow'
New-Item -ItemType Directory -Path $folder | Out-Null
& (Join-Path $qa 'launcher.exe') $folder
if ($LASTEXITCODE -ne 0) { throw "Synthetic probe failed; artifacts retained at $qa" }
$key = [System.IO.File]::ReadAllText((Join-Path $folder 'registry.txt'))
if ($key -notmatch '^Software\\CodexSyntheticLoginAdapter\\[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$') { throw 'Unexpected synthetic registry path.' }
$reg = 'HKCU:\' + $key
$source = Get-ItemProperty -LiteralPath (Join-Path $reg 'source')
$private = Get-ItemProperty -LiteralPath (Join-Path $reg 'private')
if ($source.UserPwd -ne 'source-sentinel' -or $source.UserID -ne 'source-id-sentinel' -or $source.allowHDR -ne 42 -or $null -ne $private.UserPwd -or $null -ne $private.UserID) { throw 'Synthetic registry postcondition failed.' }
if (!(Test-Path -LiteralPath (Join-Path $folder 'entry-ok')) -or (Get-ChildItem -LiteralPath $folder -Filter 'entry-invalid-*').Count -ne 0) { throw 'Entry marker postcondition failed.' }
$hashes = @{}
foreach ($name in @('adapter.dll','probe.exe','launcher.exe','detours.zip')) { $hashes[$name] = (Get-FileHash -LiteralPath (Join-Path $qa $name) -Algorithm SHA256).Hash }
foreach ($name in @('adapter.cpp','probe.cpp','launcher.cpp','run.ps1','README.md')) { $hashes[$name] = (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot $name) -Algorithm SHA256).Hash }
$result = [ordered]@{
    overall = 'synthetic mechanism pass; not game-ready'
    identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    detoursCommit = $commit; detoursSource = $url; detoursLicense = 'MIT; see extracted LICENSE.md'
    hashes = $hashes; syntheticRegistry = $reg
    sourceValues = @{ UserPwd = $source.UserPwd; UserID = $source.UserID; allowHDR = $source.allowHDR }
    privateValuesAfterDelete = @{ UserPwd = $private.UserPwd; UserID = $private.UserID }
    processStatuses = @{ success = [System.IO.File]::ReadAllText((Join-Path $folder 'process-ok.txt')); guid = [System.IO.File]::ReadAllText((Join-Path $folder 'process-guid.txt')); relative = [System.IO.File]::ReadAllText((Join-Path $folder 'process-relative.txt')); truncated = [System.IO.File]::ReadAllText((Join-Path $folder 'process-truncated.txt')) }
    entryMarkers = @{ success = (Test-Path -LiteralPath (Join-Path $folder 'entry-ok')); invalidCount = @(Get-ChildItem -LiteralPath $folder -Filter 'entry-invalid-*').Count }
    beforeEntryReady = $true; launcherExit = 0
    checks = @('LocalLow redirect and non-target folder', 'A/W set/query/delete and size/error', 'source sentinels and shared value', 'invalid GUID, relative directory and truncated configuration rejected before entry')
    limitations = @('synthetic only; exported handle cooperation required', 'unknown handles and values forwarded', 'no child propagation', 'no registry enumeration or full key deletion virtualization', 'no direct file path interception', 'unsupported LocalLow flags or token rejected', 'no game or SDK validation', 'no executable hash binding; fixed colocated probe name only')
}
$result | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $qa 'result.json') -Encoding Ascii
Write-Output "Synthetic results: $qa"
