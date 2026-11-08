param(
    [Parameter(Mandatory=$true)][string]$OutputDir,
    [Parameter(Mandatory=$true)][string]$DetoursRoot,
    [Parameter(Mandatory=$true)][string]$AdapterDll,
    [Parameter(Mandatory=$true)][string]$SyntheticProbe,
    [string]$LabAdmissionFile,
    [string]$NetworkAdmissionFile
)
$ErrorActionPreference = 'Stop'
foreach ($path in @($OutputDir,$DetoursRoot,$AdapterDll,$SyntheticProbe,$PSScriptRoot)) {
    if ($path -notmatch '^[A-Za-z]:\\[A-Za-z0-9_ .:\\-]+$') { throw 'Experimental build paths require plain ASCII paths.' }
}
if (Test-Path -LiteralPath $OutputDir) { throw 'OutputDir must be new.' }
foreach ($path in @($AdapterDll,$SyntheticProbe,(Join-Path $DetoursRoot 'lib.X64\detours.lib'))) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw 'Build input missing.' }
}
New-Item -ItemType Directory -Path $OutputDir | Out-Null
Copy-Item -LiteralPath $AdapterDll -Destination (Join-Path $OutputDir 'adapter.dll')
Copy-Item -LiteralPath $SyntheticProbe -Destination (Join-Path $OutputDir 'test-probe.exe')
$inertWeb=Join-Path (Split-Path -Parent $AdapterDll) 'inert-web.dll'
if(Test-Path -LiteralPath $inertWeb -PathType Leaf){Copy-Item -LiteralPath $inertWeb -Destination (Join-Path $OutputDir 'web-probe.dll')}
function Get-HashBytes([string]$Path) {
    $hex = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
    $values = for ($i=0; $i -lt 64; $i+=2) { '0x' + $hex.Substring($i,2) }
    return ($values -join ',')
}
$pins = @(
    '#pragma once'
    ('static const BYTE kAdapterSha[32] = {' + (Get-HashBytes (Join-Path $OutputDir 'adapter.dll')) + '};')
    ('static const BYTE kTestProbeSha[32] = {' + (Get-HashBytes (Join-Path $OutputDir 'test-probe.exe')) + '};')
)
$networkSha=$null
if ($NetworkAdmissionFile) {
    $network=Get-Content -LiteralPath $NetworkAdmissionFile -Raw -Encoding UTF8 | ConvertFrom-Json
    $adapterHash=(Get-FileHash -LiteralPath (Join-Path $OutputDir 'adapter.dll') -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($network.format_version -ne 1 -or $network.adapterSha256 -cne $adapterHash) { throw 'Network admission targets another adapter.' }
    foreach($flag in @('processNetworkGuardPassed','loopbackPassed','nonLoopbackBlocked','postExitNetworkUnchanged')) {
        if($network.$flag -isnot [bool] -or $network.$flag -ne $true){throw 'Network admission checks are incomplete.'}
    }
    if(@($network.inputs).Count -lt 4 -or @($network.inputs).Count -gt 64){throw 'Network admission input count is invalid.'}
    foreach($item in $network.inputs){
        if($item.sha256 -cnotmatch '^[0-9a-f]{64}$' -or ![IO.Path]::IsPathRooted($item.path) -or
           (Get-FileHash -LiteralPath $item.path -Algorithm SHA256).Hash.ToLowerInvariant() -cne $item.sha256){throw 'Network admission input changed.'}
    }
    Copy-Item -LiteralPath $NetworkAdmissionFile -Destination (Join-Path $OutputDir 'network-admission.json')
    $networkSha=(Get-FileHash -LiteralPath (Join-Path $OutputDir 'network-admission.json') -Algorithm SHA256).Hash.ToLowerInvariant()
}
$admissionSha=$null
if ($LabAdmissionFile) {
    $admission=Get-Content -LiteralPath $LabAdmissionFile -Raw -Encoding UTF8 | ConvertFrom-Json
    $adapterHash=(Get-FileHash -LiteralPath (Join-Path $OutputDir 'adapter.dll') -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($admission.format_version -ne 1 -or $admission.adapterSha256 -cne $adapterHash -or
        -not $admission.labWarmPassed -or -not $admission.labColdPassed -or -not $admission.labCleanupPassed -or
        -not $admission.sourceSdkUnchanged -or -not $admission.sourcePrivatePrefsUnchanged -or -not $admission.ownedExitVerified) {
        throw 'Real Lab admission evidence is incomplete or targets another adapter.'
    }
    foreach ($item in $admission.inputs) {
        if ((Get-FileHash -LiteralPath $item.path -Algorithm SHA256).Hash.ToLowerInvariant() -cne $item.sha256) { throw 'Lab admission input changed.' }
    }
    if (@($admission.inputs).Count -lt 4) { throw 'Lab admission needs source, cold and cleanup evidence.' }
    Copy-Item -LiteralPath $LabAdmissionFile -Destination (Join-Path $OutputDir 'lab-admission.json')
    $admissionSha=(Get-FileHash -LiteralPath (Join-Path $OutputDir 'lab-admission.json') -Algorithm SHA256).Hash.ToLowerInvariant()
}
$pins += ('static const bool kCurrentUserGameEnabled = ' + $(if($admissionSha){'true'}else{'false'}) + ';')
[IO.File]::WriteAllLines((Join-Path $OutputDir 'build-pins.h'),$pins,[Text.Encoding]::ASCII)
$vcvars = 'C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat'
$batch = Join-Path $OutputDir 'build.bat'
$lines = @(
    '@echo off'
    ('call "' + $vcvars + '" >nul')
    'if errorlevel 1 exit /b 1'
    ('cd /d "' + $OutputDir + '"')
    ('cl /nologo /EHsc /std:c++17 /W4 /I"' + $OutputDir + '" /I"' + $DetoursRoot + '\include" "' + (Join-Path $PSScriptRoot 'broker.cpp') + '" /Fe:broker.exe /Fo:broker.obj /link "' + $DetoursRoot + '\lib.X64\detours.lib" bcrypt.lib advapi32.lib')
    'exit /b %errorlevel%'
)
[IO.File]::WriteAllLines($batch,$lines,[Text.Encoding]::ASCII)
& $batch
if ($LASTEXITCODE -ne 0) { throw 'Broker build failed; outputs retained.' }
$files = @{}
foreach ($name in @('broker.exe','adapter.dll','test-probe.exe','build-pins.h')) {
    $files[$name] = (Get-FileHash -LiteralPath (Join-Path $OutputDir $name) -Algorithm SHA256).Hash.ToLowerInvariant()
}
if ($admissionSha) { $files['lab-admission.json']=$admissionSha }
if ($networkSha) { $files['network-admission.json']=$networkSha }
if(Test-Path -LiteralPath (Join-Path $OutputDir 'web-probe.dll')){$files['web-probe.dll']=(Get-FileHash -LiteralPath (Join-Path $OutputDir 'web-probe.dll') -Algorithm SHA256).Hash.ToLowerInvariant()}
$sources = @{}
foreach ($name in @('broker.cpp','broker-request.h','adapter.h','build-broker.ps1','network_guard.cpp','network_guard.h')) {
    $sources[$name] = (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot $name) -Algorithm SHA256).Hash.ToLowerInvariant()
}
[ordered]@{format_version=1;files=$files;sources=$sources;currentUserGameAdmitted=[bool]$admissionSha;labAdmissionSha256=$admissionSha;
    processNetworkGuardPolicy=$(if($networkSha){'process-loopback-v1'}else{$null});networkAdmissionSha256=$networkSha} | ConvertTo-Json -Depth 5 |
    Set-Content -LiteralPath (Join-Path $OutputDir 'build-result.json') -Encoding UTF8
Write-Output ('Broker build: ' + $OutputDir)
