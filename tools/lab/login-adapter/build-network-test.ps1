[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$RunRoot,[Parameter(Mandatory=$true)][string]$DetoursRoot,[Parameter(Mandatory=$true)][string]$PythonExe)
$ErrorActionPreference='Stop'
if (!(Test-Path -LiteralPath $RunRoot -PathType Container) -or !(Test-Path -LiteralPath (Join-Path $DetoursRoot 'lib.X64\detours.lib') -PathType Leaf)) { throw 'Missing test or Detours directory.' }
$qa=Join-Path (Resolve-Path -LiteralPath $RunRoot).Path ([guid]::NewGuid().ToString())
if ($qa -match '[^\x20-\x7e]' -or $DetoursRoot -match '[^\x20-\x7e]' -or $qa.Contains('"') -or $DetoursRoot.Contains('"')) { throw 'ASCII paths required.' }
New-Item -ItemType Directory -Path $qa | Out-Null
$vc='C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat'
$bat=Join-Path $qa 'build.bat'
$lines=@('@echo off',('call "'+$vc+'" >nul'),'if errorlevel 1 exit /b 1',('cd /d "'+$qa+'"'),
 ('cl /nologo /std:c++17 /EHsc /LD /I"'+$DetoursRoot+'\include" "'+(Join-Path $PSScriptRoot 'network-test-dll.cpp')+'" "'+(Join-Path $PSScriptRoot 'network_guard.cpp')+'" /link /out:network-test.dll /export:DetourFinishHelperProcess,@1 "'+$DetoursRoot+'\lib.X64\detours.lib" ws2_32.lib'),
 'if errorlevel 1 exit /b 1',
 ('cl /nologo /std:c++17 /EHsc /I"'+$DetoursRoot+'\include" "'+(Join-Path $PSScriptRoot 'network-probe.cpp')+'" /link /out:network-probe.exe "'+$DetoursRoot+'\lib.X64\detours.lib" ws2_32.lib'),
 'exit /b %errorlevel%')
[IO.File]::WriteAllLines($bat,$lines,[Text.Encoding]::ASCII)
& $bat
if ($LASTEXITCODE -ne 0) { throw "Build failed; retained at $qa" }
& $PythonExe -B -I (Join-Path $PSScriptRoot 'network-test.py') $qa
if ($LASTEXITCODE -ne 0) { throw "Network fixture failed; retained at $qa" }
Write-Output "Network test: $qa"
