$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$qaRoot = Join-Path $repo 'qa\h08-exe-launcher-20261107'
$testRoot = Join-Path $qaRoot ('builder-' + [Guid]::NewGuid().ToString('N'))
foreach ($part in @('tools\lab', 'tools\launcher', 'desktop\out', 'desktop\src\renderer\public')) {
    New-Item -ItemType Directory -Path (Join-Path $testRoot $part) -Force | Out-Null
}
foreach ($file in @('tools\lab\build-desktop-launcher.ps1', 'tools\launcher\DesktopLauncher.cs', 'tools\launcher\DesktopLauncher.exe.manifest', 'desktop\src\renderer\public\app-icon.ico')) {
    Copy-Item -LiteralPath (Join-Path $repo $file) -Destination (Join-Path $testRoot $file)
}
$builder = Join-Path $testRoot 'tools\lab\build-desktop-launcher.ps1'
$exe = Join-Path $testRoot 'MasurcaRegulus.exe'
$metadata = Join-Path $testRoot 'desktop\out\latest-launcher.json'
$ps = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
function Invoke-TestBuild {
    & $ps -NoProfile -EP Bypass -File $builder
    if ($LASTEXITCODE -ne 0) { throw 'Synthetic builder invocation failed.' }
}
Invoke-TestBuild
$firstHash = (Get-FileHash -LiteralPath $exe).Hash
Invoke-TestBuild
$record = Get-Content -LiteralPath $metadata -Raw | ConvertFrom-Json
if ((Get-FileHash -LiteralPath $exe).Hash.ToLowerInvariant() -cne $record.executableSha256) { throw 'Published ownership mismatch.' }
if ((Get-FileHash -LiteralPath (Join-Path $testRoot 'desktop\src\renderer\public\app-icon.ico')).Hash.ToLowerInvariant() -cne $record.iconSha256) { throw 'Published icon pin mismatch.' }
$oldMetadata = [IO.File]::ReadAllBytes($metadata)
$oldExeHash = (Get-FileHash -LiteralPath $exe).Hash
# Keep metadata readable but deny replacement, forcing failure AFTER EXE publication.
$lock = [IO.File]::Open($metadata, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
try {
    $ErrorActionPreference = 'Continue'
    & $ps -NoProfile -EP Bypass -File $builder *> (Join-Path $testRoot 'expected-failure.txt')
    $ErrorActionPreference = 'Stop'
    if ($LASTEXITCODE -eq 0) { throw 'Locked metadata should reject publication.' }
} finally { $ErrorActionPreference = 'Stop'; $lock.Dispose() }
if ((Get-FileHash -LiteralPath $exe).Hash -cne $oldExeHash) { throw 'EXE rollback failed.' }
if ([Convert]::ToBase64String([IO.File]::ReadAllBytes($metadata)) -cne [Convert]::ToBase64String($oldMetadata)) { throw 'Metadata changed after failure.' }
if (@(Get-ChildItem -LiteralPath (Join-Path $testRoot 'desktop\out') -Recurse -Filter 'MasurcaRegulus.failed-publish.exe').Count -ne 1) { throw 'Expected retained failed candidate missing.' }
Invoke-TestBuild
$report = @{ passed=$true; initialPublish=$true; ownedReplacement=$true; metadataFailureRollback=$true; buildAfterRollback=$true; fixtureRoot=$testRoot }
$report | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $testRoot 'builder-test.json') -Encoding ASCII
$report | ConvertTo-Json -Compress
