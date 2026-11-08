[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$RunRoot,[Parameter(Mandatory=$true)][string]$PythonExe)
$ErrorActionPreference = 'Stop'
if (![IO.Path]::IsPathRooted($RunRoot) -or !(Test-Path -LiteralPath $RunRoot -PathType Container)) { throw 'RunRoot must be an existing absolute directory.' }
$id = [guid]::NewGuid().ToString()
$qa = Join-Path (Resolve-Path -LiteralPath $RunRoot).Path $id
if ($qa -match '[^\x20-\x7e]' -or $qa.Contains('"')) { throw 'Build path must be ASCII and contain no quotes.' }
New-Item -ItemType Directory -Path $qa | Out-Null
$vcvars = 'C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat'
if (!(Test-Path -LiteralPath $vcvars -PathType Leaf)) { throw 'VS2022 x64 tools missing.' }
& $PythonExe -B -I -X utf8 (Join-Path $PSScriptRoot 'generate-policy.py') --check
if ($LASTEXITCODE -ne 0) { throw 'Policy is stale.' }
$lines = @('@echo off', ('call "' + $vcvars + '" >nul'), 'if errorlevel 1 exit /b 1', ('cd /d "' + $qa + '"'), ('cl /nologo /std:c++17 /EHsc "' + (Join-Path $PSScriptRoot 'registry_view.cpp') + '" "' + (Join-Path $PSScriptRoot 'registry-test.cpp') + '" /link /out:registry-test.exe advapi32.lib'), 'if errorlevel 1 exit /b 1', ('registry-test.exe ' + $id), 'exit /b %errorlevel%')
$bat = Join-Path $qa 'build-registry-test.bat'
[IO.File]::WriteAllLines($bat, $lines, [Text.Encoding]::ASCII)
& $bat
if ($LASTEXITCODE -ne 0) { throw "Registry test failed; retained at $qa" }
$hashes = @{}
foreach ($name in @('registry_view.h','registry_view.cpp','registry-test.cpp','registry-test.ps1','policy.generated.h')) { $hashes[$name] = (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot $name) -Algorithm SHA256).Hash }
$hashes['registry-test.exe'] = (Get-FileHash -LiteralPath (Join-Path $qa 'registry-test.exe') -Algorithm SHA256).Hash
$result = [ordered]@{
    result = 'synthetic registry view passed; real DLL and game checks are separate'
    syntheticRegistry = ('HKCU\Software\AGLocalAdapterTests\' + $id)
    hashes = $hashes
    checks = @('independent and relative handles', 'private identity and unknown values', 'shared preference operations', 'A/W buffer and enumeration', 'merged query-info count', 'source identities and child unchanged by private cleanup', 'readonly access', 'relative get and tree cleanup', 'concurrent queries', 'close/reopen and NtClose notification')
    limitations = @('host TLS bypass and NtClose notification required', 'WOW64 32-bit view, MAXIMUM_ALLOWED, registry link/backup options, and RRF_ZEROONFAILURE explicitly rejected', 'no DLL integration or native game test', 'same-path same-access handle reuse after unreported NtClose cannot be distinguished')
}
$result | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $qa 'result.json') -Encoding Ascii
Write-Output "Synthetic registry test: $qa; HKCU\Software\AGLocalAdapterTests\$id"
