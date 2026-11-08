param([Parameter(Mandatory=$true)][string]$RunRoot,[Parameter(Mandatory=$true)][string]$DetoursRoot,[Parameter(Mandatory=$true)][string]$BuildPinsDirectory)
$ErrorActionPreference='Stop'
$parent=(Resolve-Path -LiteralPath $RunRoot).Path
$qa=Join-Path $parent ('native-path-'+[guid]::NewGuid().ToString())
if ($qa -match '[^\x20-\x7e]' -or $DetoursRoot -match '[^\x20-\x7e]' -or $BuildPinsDirectory -match '[^\x20-\x7e]') { throw 'ASCII test build paths required.' }
New-Item -ItemType Directory -Path $qa | Out-Null
[IO.File]::WriteAllText((Join-Path $qa 'ordinary-file'),'fixture')
$vcvars='C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat'
$source=Join-Path $PSScriptRoot 'path-test.cpp'
$registry=Join-Path $PSScriptRoot 'registry_view.cpp'
$batch=@('@echo off',('call "'+$vcvars+'" >nul'),'if errorlevel 1 exit /b 1',('cd /d "'+$qa+'"'),
 ('cl /nologo /std:c++17 /EHsc /DTEST_ADAPTER_PATHS /I"'+$DetoursRoot+'\include" "'+$source+'" "'+$registry+'" /Fe:adapter-path-test.exe /link "'+$DetoursRoot+'\lib.X64\detours.lib" advapi32.lib shell32.lib ole32.lib uuid.lib'),
 'if errorlevel 1 exit /b 1',('adapter-path-test.exe "'+$qa+'"'),'if errorlevel 1 exit /b 1',
 ('cl /nologo /std:c++17 /EHsc /I"'+$BuildPinsDirectory+'" /I"'+$DetoursRoot+'\include" "'+$source+'" /Fe:broker-path-test.exe /link "'+$DetoursRoot+'\lib.X64\detours.lib" bcrypt.lib advapi32.lib'),
 'if errorlevel 1 exit /b 1',('broker-path-test.exe "'+$qa+'"'),'exit /b %errorlevel%')
$path=Join-Path $qa 'build.bat';[IO.File]::WriteAllLines($path,$batch,[Text.Encoding]::ASCII)
& $path
if($LASTEXITCODE -ne 0){throw ('Native path tests failed: '+$qa)}
[ordered]@{passed=$true;sourceDirectoryCreated=$false;clientLaunched=$false;checks=@('missing source allowed only explicitly','existing ancestor must be directory','noncanonical path refused','state mutex blocks overlap and releases')} | ConvertTo-Json |
 Set-Content -LiteralPath (Join-Path $qa 'result.json') -Encoding UTF8
Write-Output ('Native path test: '+$qa)
