[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$RunRoot,
    [Parameter(Mandatory=$true)][string]$DetoursRoot,
    [Parameter(Mandatory=$true)][string]$PythonExe
)
$ErrorActionPreference = 'Stop'
if (![IO.Path]::IsPathRooted($RunRoot) -or !(Test-Path -LiteralPath $RunRoot -PathType Container)) { throw 'RunRoot must be an existing absolute directory.' }
if (!(Test-Path -LiteralPath (Join-Path $DetoursRoot 'include\detours.h') -PathType Leaf) -or !(Test-Path -LiteralPath (Join-Path $DetoursRoot 'lib.X64\detours.lib') -PathType Leaf)) { throw 'Verified Detours headers and x64 library required.' }
$qa = Join-Path (Resolve-Path -LiteralPath $RunRoot).Path ([guid]::NewGuid().ToString())
if ($qa -match '[^\x20-\x7e]' -or $DetoursRoot -match '[^\x20-\x7e]' -or $qa.Contains('"') -or $DetoursRoot.Contains('"')) { throw 'Build paths must be ASCII and contain no quotes.' }
New-Item -ItemType Directory -Path $qa | Out-Null
& $PythonExe -B -I -X utf8 (Join-Path $PSScriptRoot 'generate-policy.py') --check
if ($LASTEXITCODE -ne 0) { throw 'Policy is stale.' }
$vcvars = 'C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat'
if (!(Test-Path -LiteralPath $vcvars -PathType Leaf)) { throw 'VS2022 x64 tools missing.' }
$bat = Join-Path $qa 'build.bat'
$lines = @(
 '@echo off',
 ('call "' + $vcvars + '" >nul'),
 'if errorlevel 1 exit /b 1',
 ('cd /d "' + $qa + '"'),
 ('cl /nologo /std:c++17 /EHsc /LD /I"' + $DetoursRoot + '\include" "' + (Join-Path $PSScriptRoot 'adapter.cpp') + '" "' + (Join-Path $PSScriptRoot 'registry_view.cpp') + '" "' + (Join-Path $PSScriptRoot 'network_guard.cpp') + '" /link /out:adapter.dll /export:DetourFinishHelperProcess,@1 "' + $DetoursRoot + '\lib.X64\detours.lib" advapi32.lib shell32.lib ole32.lib uuid.lib ws2_32.lib'),
 'if errorlevel 1 exit /b 1',
 ('cl /nologo /EHsc "' + (Join-Path $PSScriptRoot 'synthetic.cpp') + '" /link /out:synthetic.exe advapi32.lib shell32.lib ole32.lib uuid.lib'),
 'if errorlevel 1 exit /b 1',
 ('cl /nologo /std:c++17 /EHsc "' + (Join-Path $PSScriptRoot 'shadow-probe.cpp') + '" /link /out:shadow-probe.exe advapi32.lib shell32.lib ole32.lib uuid.lib'),
 'if errorlevel 1 exit /b 1',
 'synthetic.exe',
 'if errorlevel 1 exit /b 1',
 ('cl /nologo /LD "' + (Join-Path $PSScriptRoot 'inert-web.cpp') + '" /link /out:inert-web.dll'),
 'exit /b %errorlevel%'
)
[IO.File]::WriteAllLines($bat, $lines, [Text.Encoding]::ASCII)
& $bat
if ($LASTEXITCODE -ne 0) { throw "Build or classifier check failed; retained at $qa" }
Write-Output "Build and classifier check: $qa"
