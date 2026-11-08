$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Assert-LauncherTest {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw $Message }
}

function Write-LauncherText {
    param([string]$Path, [string]$Text)
    [IO.File]::WriteAllText($Path, $Text, (New-Object Text.UTF8Encoding($false)))
}

function Get-LauncherTextHash {
    param([string]$Text)
    $bytes = [Text.Encoding]::UTF8.GetBytes($Text)
    $algorithm = [Security.Cryptography.SHA256]::Create()
    try {
        $hash = $algorithm.ComputeHash($bytes)
        return ([BitConverter]::ToString($hash).Replace('-', '').ToLowerInvariant())
    } finally { $algorithm.Dispose() }
}

function Get-LauncherFileHash {
    param([string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Set-FixtureMetadata {
    param([object]$Fixture, [hashtable]$Changes)
    $metadata = [ordered]@{
        productName = 'Masurca Regulus'
        directory = $Fixture.PackageDirectory
        executable = $Fixture.Executable
        executableSha256 = $Fixture.ExecutableHash
        asarSha256 = $Fixture.AsarHash
        localRuntimeSha256 = $Fixture.RuntimeHash
        version = 'fixture'
    }
    foreach ($key in $Changes.Keys) { $metadata[$key] = $Changes[$key] }
    $json = $metadata | ConvertTo-Json -Depth 8 -Compress
    Write-LauncherText $Fixture.MetadataPath $json
}

function New-LauncherFixture {
    param(
        [string]$Name,
        [string]$MissingFile = '',
        [switch]$SkipMetadata,
        [switch]$ProductionLauncher
    )
    $fixtureRoot = Join-Path $script:fixtureBase $Name
    $packageDirectory = Join-Path $fixtureRoot 'desktop\out\portable-fixture\Masurca Regulus-win32-x64'
    $resourcesDirectory = Join-Path $packageDirectory 'resources'
    New-Item -ItemType Directory -Path $resourcesDirectory -Force | Out-Null
    $launcherToCopy = if ($ProductionLauncher) { $script:productionLauncherPath } else { $script:testLauncherPath }
    Copy-Item -LiteralPath $launcherToCopy -Destination (Join-Path $fixtureRoot 'MasurcaRegulus.exe')

    $executable = Join-Path $packageDirectory 'MasurcaRegulus.exe'
    $asarPath = Join-Path $resourcesDirectory 'app.asar'
    $runtimePath = Join-Path $resourcesDirectory 'local-runtime.json'
    if ($MissingFile -cne 'executable') { Copy-Item -LiteralPath $script:syntheticClientPath -Destination $executable }
    if ($MissingFile -cne 'asar') { Write-LauncherText $asarPath 'fixture app archive' }
    if ($MissingFile -cne 'runtime') { Write-LauncherText $runtimePath '{"fixture":true}' }

    $asarText = 'fixture app archive'
    $runtimeText = '{"fixture":true}'
    $fixture = [pscustomobject]@{
        Root = $fixtureRoot
        PackageDirectory = $packageDirectory
        Executable = $executable
        AsarPath = $asarPath
        RuntimePath = $runtimePath
        MarkerPath = Join-Path $packageDirectory 'launcher-marker.txt'
        MetadataPath = Join-Path $fixtureRoot 'desktop\out\latest-package.json'
        ExecutableHash = Get-LauncherFileHash $script:syntheticClientPath
        AsarHash = Get-LauncherTextHash $asarText
        RuntimeHash = Get-LauncherTextHash $runtimeText
    }
    if (-not $SkipMetadata) { Set-FixtureMetadata $fixture @{} }
    return $fixture
}

function Invoke-LauncherFixture {
    param([object]$Fixture, [string]$Arguments, [string]$WorkingDirectory, [switch]$PoisonElectronEnvironment)
    $info = New-Object Diagnostics.ProcessStartInfo
    $info.FileName = Join-Path $Fixture.Root 'MasurcaRegulus.exe'
    $info.Arguments = $Arguments
    $info.WorkingDirectory = $WorkingDirectory
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    if ($PoisonElectronEnvironment) {
        $info.EnvironmentVariables['ELECTRON_RUN_AS_NODE'] = '1'
        $info.EnvironmentVariables['NODE_OPTIONS'] = '--require synthetic-test-hook'
    }
    $process = New-Object Diagnostics.Process
    $process.StartInfo = $info
    try {
        if (-not $process.Start()) { throw 'Test launcher process did not start.' }
        if (-not $process.WaitForExit(15000)) { throw ('Test launcher did not exit: ' + $Fixture.Root) }
        $stdout = $process.StandardOutput.ReadToEnd()
        $stderr = $process.StandardError.ReadToEnd()
        return [pscustomobject]@{ ExitCode = $process.ExitCode; Stdout = $stdout; Stderr = $stderr }
    } finally { $process.Dispose() }
}

function Assert-LauncherRejected {
    param([object]$Fixture, [int]$ExpectedExitCode, [string]$Arguments = '')
    $result = Invoke-LauncherFixture $Fixture $Arguments $script:unrelatedDirectory
    Assert-LauncherTest ($result.ExitCode -eq $ExpectedExitCode) ('Expected rejection code ' + $ExpectedExitCode + ', got ' + $result.ExitCode + ' for ' + $Fixture.Root + '. ' + $result.Stderr)
    Assert-LauncherTest (-not (Test-Path -LiteralPath $Fixture.MarkerPath)) ('Rejected fixture launched its child: ' + $Fixture.Root)
}

$script:repositoryRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$script:launcherSource = Join-Path $script:repositoryRoot 'tools\launcher\DesktopLauncher.cs'
$script:manifestPath = Join-Path $script:repositoryRoot 'tools\launcher\DesktopLauncher.exe.manifest'
$script:compilerPath = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$script:qaRoot = Join-Path $script:repositoryRoot 'qa\h08-exe-launcher-20261107'
$script:runDirectory = Join-Path $script:qaRoot ([Guid]::NewGuid().ToString('N'))
$script:fixtureBase = Join-Path $script:runDirectory (([string][char]0x4E2D) + ([string][char]0x6587) + ' space fixtures')
$script:buildDirectory = Join-Path $script:runDirectory 'test-build'
$script:unrelatedDirectory = Join-Path $script:runDirectory 'unrelated-cwd'
New-Item -ItemType Directory -Path $script:fixtureBase -Force | Out-Null
New-Item -ItemType Directory -Path $script:buildDirectory -Force | Out-Null
New-Item -ItemType Directory -Path $script:unrelatedDirectory -Force | Out-Null

$sourceBytes = [IO.File]::ReadAllBytes($script:launcherSource)
$nonAsciiCount = @($sourceBytes | Where-Object { $_ -gt 127 }).Count
Assert-LauncherTest ($nonAsciiCount -eq 0) 'C# launcher source must remain ASCII.'
$manifestBytes = [IO.File]::ReadAllBytes($script:manifestPath)
Assert-LauncherTest ((@($manifestBytes | Where-Object { $_ -gt 127 }).Count) -eq 0) 'Launcher manifest must remain ASCII.'
$testScriptTokens = $null
$testScriptErrors = $null
$null = [Management.Automation.Language.Parser]::ParseFile($PSCommandPath, [ref]$testScriptTokens, [ref]$testScriptErrors)
Assert-LauncherTest ($testScriptErrors.Count -eq 0) 'Launcher validation script parse failed.'

$script:testLauncherPath = Join-Path $script:buildDirectory 'MasurcaRegulus-test.exe'
$testCompileArgs = @(
    '/nologo',
    '/target:winexe',
    '/platform:x64',
    '/optimize+',
    '/debug-',
    '/define:LAUNCHER_TEST',
    ('/out:' + $script:testLauncherPath),
    ('/win32manifest:' + $script:manifestPath),
    '/reference:System.Windows.Forms.dll',
    $script:launcherSource
)
& $script:compilerPath @testCompileArgs
Assert-LauncherTest ($LASTEXITCODE -eq 0) ('Test launcher compilation failed with exit code ' + $LASTEXITCODE + '.')

$script:productionLauncherPath = Join-Path $script:buildDirectory 'MasurcaRegulus-production.exe'
$productionCompileArgs = @(
    '/nologo',
    '/target:winexe',
    '/platform:x64',
    '/optimize+',
    '/debug-',
    ('/out:' + $script:productionLauncherPath),
    ('/win32manifest:' + $script:manifestPath),
    '/reference:System.Windows.Forms.dll',
    $script:launcherSource
)
& $script:compilerPath @productionCompileArgs
Assert-LauncherTest ($LASTEXITCODE -eq 0) ('Production launcher compilation failed with exit code ' + $LASTEXITCODE + '.')

$syntheticSourcePath = Join-Path $script:buildDirectory 'SyntheticClient.cs'
$syntheticSource = @'
using System;
using System.IO;
using System.Text;

internal static class SyntheticClient
{
    [STAThread]
    public static int Main(string[] args)
    {
        string marker = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "launcher-marker.txt");
        string text = "cwd=" + Environment.CurrentDirectory + "\r\n" +
            "argCount=" + args.Length + "\r\n" +
            "electronRunAsNode=" + (Environment.GetEnvironmentVariable("ELECTRON_RUN_AS_NODE") ?? "<null>") + "\r\n" +
            "nodeOptions=" + (Environment.GetEnvironmentVariable("NODE_OPTIONS") ?? "<null>") + "\r\n";
        File.WriteAllText(marker, text, new UTF8Encoding(false));
        return 0;
    }
}
'@
Write-LauncherText $syntheticSourcePath $syntheticSource
$script:syntheticClientPath = Join-Path $script:buildDirectory 'SyntheticClient.exe'
$syntheticCompileArgs = @(
    '/nologo',
    '/target:winexe',
    '/platform:x64',
    '/optimize+',
    '/debug-',
    ('/out:' + $script:syntheticClientPath),
    $syntheticSourcePath
)
& $script:compilerPath @syntheticCompileArgs
Assert-LauncherTest ($LASTEXITCODE -eq 0) ('Synthetic client compilation failed with exit code ' + $LASTEXITCODE + '.')

$validFixture = New-LauncherFixture 'valid'
$verifyResult = Invoke-LauncherFixture $validFixture '--verify' $script:unrelatedDirectory
Assert-LauncherTest ($verifyResult.ExitCode -eq 0) ('Valid --verify failed: ' + $verifyResult.Stderr)
Assert-LauncherTest ([string]::IsNullOrEmpty($verifyResult.Stdout) -and [string]::IsNullOrEmpty($verifyResult.Stderr)) '--verify must not show a dialog or write output on success.'
Assert-LauncherTest (-not (Test-Path -LiteralPath $validFixture.MarkerPath)) '--verify started the synthetic child.'

$productionValidFixture = New-LauncherFixture 'production-verify-valid' -ProductionLauncher
$productionVerifyResult = Invoke-LauncherFixture $productionValidFixture '--verify' $script:unrelatedDirectory
Assert-LauncherTest ($productionVerifyResult.ExitCode -eq 0) ('Production --verify failed: ' + $productionVerifyResult.Stderr)
Assert-LauncherTest ([string]::IsNullOrEmpty($productionVerifyResult.Stdout) -and [string]::IsNullOrEmpty($productionVerifyResult.Stderr)) 'Production --verify wrote output on success.'
Assert-LauncherTest (-not (Test-Path -LiteralPath $productionValidFixture.MarkerPath)) 'Production --verify started the synthetic child.'

$productionInvalidFixture = New-LauncherFixture 'production-verify-invalid' -ProductionLauncher
Write-LauncherText $productionInvalidFixture.AsarPath 'tampered archive'
$productionInvalidResult = Invoke-LauncherFixture $productionInvalidFixture '--verify' $script:unrelatedDirectory
Assert-LauncherTest ($productionInvalidResult.ExitCode -eq 13) ('Production --verify did not reject a tampered archive: ' + $productionInvalidResult.Stderr)
Assert-LauncherTest ([string]::IsNullOrEmpty($productionInvalidResult.Stdout) -and [string]::IsNullOrEmpty($productionInvalidResult.Stderr)) 'Production --verify wrote output on failure.'
Assert-LauncherTest (-not (Test-Path -LiteralPath $productionInvalidFixture.MarkerPath)) 'Failed production --verify started the synthetic child.'

$validAssembly = [Reflection.Assembly]::LoadFile((Join-Path $validFixture.Root 'MasurcaRegulus.exe'))
$launcherType = $validAssembly.GetType('DesktopLauncher', $true)
$verifyMethod = $launcherType.GetMethod('Verify', [Reflection.BindingFlags]::Static -bor [Reflection.BindingFlags]::NonPublic)
Assert-LauncherTest ($null -ne $verifyMethod) 'Internal Verify(root) API was not found.'
$null = $verifyMethod.Invoke($null, [object[]]@([string]$validFixture.Root))

$launchResult = Invoke-LauncherFixture $validFixture '' $script:unrelatedDirectory -PoisonElectronEnvironment
Assert-LauncherTest ($launchResult.ExitCode -eq 0) ('Valid launch failed: ' + $launchResult.Stderr)
$markerDeadline = [Diagnostics.Stopwatch]::StartNew()
while (-not (Test-Path -LiteralPath $validFixture.MarkerPath) -and $markerDeadline.ElapsedMilliseconds -lt 10000) { Start-Sleep -Milliseconds 50 }
Assert-LauncherTest (Test-Path -LiteralPath $validFixture.MarkerPath) 'The synthetic child did not write its marker.'
$markerText = [IO.File]::ReadAllText($validFixture.MarkerPath, (New-Object Text.UTF8Encoding($false, $true)))
$markerLines = @($markerText -split "`r?`n" | Where-Object { $_ -ne '' })
Assert-LauncherTest ($markerLines -contains ('cwd=' + $validFixture.PackageDirectory)) 'Launcher did not set the child working directory to the verified package.'
Assert-LauncherTest ($markerLines -contains 'argCount=0') 'Launcher forwarded user arguments to the child.'
Assert-LauncherTest ($markerLines -contains 'electronRunAsNode=<null>') 'Launcher did not remove ELECTRON_RUN_AS_NODE from the child environment.'
Assert-LauncherTest ($markerLines -contains 'nodeOptions=<null>') 'Launcher did not remove NODE_OPTIONS from the child environment.'

$unknownArgument = New-LauncherFixture 'unknown-argument'
Assert-LauncherRejected $unknownArgument 2 '--unknown'
$verifyWithExtraArgument = New-LauncherFixture 'verify-extra-argument'
Assert-LauncherRejected $verifyWithExtraArgument 2 '--verify --unknown'

$missingMetadata = New-LauncherFixture 'missing-metadata' -SkipMetadata
Assert-LauncherRejected $missingMetadata 11 '--verify'
$missingExecutable = New-LauncherFixture 'missing-executable' -MissingFile 'executable'
Assert-LauncherRejected $missingExecutable 11 '--verify'
$missingAsar = New-LauncherFixture 'missing-asar' -MissingFile 'asar'
Assert-LauncherRejected $missingAsar 11 '--verify'
$missingRuntime = New-LauncherFixture 'missing-runtime' -MissingFile 'runtime'
Assert-LauncherRejected $missingRuntime 11 '--verify'

foreach ($tamperCase in @(
    [pscustomobject]@{ Name = 'tamper-executable'; Path = 'Executable'; Text = 'tampered executable'; Code = 13 },
    [pscustomobject]@{ Name = 'tamper-asar'; Path = 'AsarPath'; Text = 'tampered archive'; Code = 13 },
    [pscustomobject]@{ Name = 'tamper-runtime'; Path = 'RuntimePath'; Text = 'tampered runtime'; Code = 13 }
)) {
    $fixture = New-LauncherFixture $tamperCase.Name
    Write-LauncherText $fixture.($tamperCase.Path) $tamperCase.Text
    Assert-LauncherRejected $fixture $tamperCase.Code '--verify'
}

$externalDirectory = New-LauncherFixture 'external-directory'
$externalPackage = Join-Path $script:qaRoot 'external-package'
New-Item -ItemType Directory -Path $externalPackage -Force | Out-Null
Set-FixtureMetadata $externalDirectory @{ directory = $externalPackage }
Assert-LauncherRejected $externalDirectory 10 '--verify'

$externalExecutable = New-LauncherFixture 'external-executable'
Set-FixtureMetadata $externalExecutable @{ executable = (Join-Path $script:qaRoot 'outside.exe') }
Assert-LauncherRejected $externalExecutable 10 '--verify'

$relativeDirectory = New-LauncherFixture 'relative-directory'
Set-FixtureMetadata $relativeDirectory @{ directory = 'desktop\out\portable-fixture\Masurca Regulus-win32-x64' }
Assert-LauncherRejected $relativeDirectory 10 '--verify'
$driveRelativeDirectory = New-LauncherFixture 'drive-relative-directory'
$driveRoot = [IO.Path]::GetPathRoot($driveRelativeDirectory.Root)
$driveRelativePath = $driveRoot.Substring(0, 2) + $driveRelativeDirectory.PackageDirectory.Substring(3)
Set-FixtureMetadata $driveRelativeDirectory @{ directory = $driveRelativePath }
Assert-LauncherRejected $driveRelativeDirectory 10 '--verify'
$relativeExecutable = New-LauncherFixture 'relative-executable'
Set-FixtureMetadata $relativeExecutable @{ executable = 'MasurcaRegulus.exe' }
Assert-LauncherRejected $relativeExecutable 10 '--verify'

$malformedMetadata = New-LauncherFixture 'malformed-metadata'
Write-LauncherText $malformedMetadata.MetadataPath '{'
Assert-LauncherRejected $malformedMetadata 10 '--verify'
$nonStringDirectory = New-LauncherFixture 'numeric-directory'
Set-FixtureMetadata $nonStringDirectory @{ directory = 1234567890123456789012345678901234567890 }
Assert-LauncherRejected $nonStringDirectory 10 '--verify'
$numericHash = New-LauncherFixture 'numeric-hash'
$numericHashJson = [IO.File]::ReadAllText($numericHash.MetadataPath)
$quotedHash = '"executableSha256":"' + $numericHash.ExecutableHash + '"'
$numericHashJson = $numericHashJson.Replace($quotedHash, ('"executableSha256":' + ('1' * 64)))
Write-LauncherText $numericHash.MetadataPath $numericHashJson
Assert-LauncherRejected $numericHash 10 '--verify'

$duplicateField = New-LauncherFixture 'duplicate-field'
$duplicateMetadata = '{"productName":"Masurca Regulus","directory":' + (ConvertTo-Json $duplicateField.PackageDirectory -Compress) +
    ',"executable":' + (ConvertTo-Json $duplicateField.Executable -Compress) +
    ',"productName":"Masurca Regulus","executableSha256":"' + $duplicateField.ExecutableHash +
    '","asarSha256":"' + $duplicateField.AsarHash + '","localRuntimeSha256":"' + $duplicateField.RuntimeHash + '"}'
Write-LauncherText $duplicateField.MetadataPath $duplicateMetadata
Assert-LauncherRejected $duplicateField 10 '--verify'

$escapedDuplicateField = New-LauncherFixture 'escaped-duplicate-field'
$escapedDuplicateMetadata = '{"productName":"Masurca Regulus","product\u004eame":"Masurca Regulus","directory":' +
    (ConvertTo-Json $escapedDuplicateField.PackageDirectory -Compress) + ',"executable":' +
    (ConvertTo-Json $escapedDuplicateField.Executable -Compress) + ',"executableSha256":"' + $escapedDuplicateField.ExecutableHash +
    '","asarSha256":"' + $escapedDuplicateField.AsarHash + '","localRuntimeSha256":"' + $escapedDuplicateField.RuntimeHash + '"}'
Write-LauncherText $escapedDuplicateField.MetadataPath $escapedDuplicateMetadata
Assert-LauncherRejected $escapedDuplicateField 10 '--verify'

$deepMetadata = New-LauncherFixture 'deep-metadata'
$deepBase = [IO.File]::ReadAllText($deepMetadata.MetadataPath)
$deepValue = ('[' * 70) + '0' + (']' * 70)
$deepJson = $deepBase.Substring(0, $deepBase.Length - 1) + ',"extra":' + $deepValue + '}'
Write-LauncherText $deepMetadata.MetadataPath $deepJson
Assert-LauncherRejected $deepMetadata 10 '--verify'

$trailingMetadata = New-LauncherFixture 'trailing-metadata'
Write-LauncherText $trailingMetadata.MetadataPath (([IO.File]::ReadAllText($trailingMetadata.MetadataPath)) + ' trailing')
Assert-LauncherRejected $trailingMetadata 10 '--verify'
$largeMetadata = New-LauncherFixture 'large-metadata'
Write-LauncherText $largeMetadata.MetadataPath (' ' * 70000)
Assert-LauncherRejected $largeMetadata 10 '--verify'

Write-Output ('PASS: isolated desktop launcher fixtures at ' + $script:fixtureBase)
