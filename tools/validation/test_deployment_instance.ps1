# ASCII source for Windows PowerShell 5.1. All data and paths are synthetic.
$ErrorActionPreference = 'Stop'
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
. (Join-Path $repoRoot 'tools\lab\deployment-instance.ps1')
$tempParent = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$testRoot = Join-Path $tempParent ('ag-deployment-test-' + [guid]::NewGuid().ToString('N'))
$unicodeName = 'space ' + [char]0x6D4B + [char]0x8BD5
$dataDirectory = Join-Path $testRoot $unicodeName
$path = Join-Path $testRoot 'deployment.json'
$junction = Join-Path $testRoot 'reparse-link'
$count = 0

function Write-TestJson {
    param([string]$Text)
    [IO.File]::WriteAllText($path, $Text, (New-Object Text.UTF8Encoding($false)))
    return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
}
function Assert-Rejected {
    param([string]$Name, [string]$Text, [string]$OverrideHash)
    $hash = Write-TestJson $Text
    if ($OverrideHash) { $hash = $OverrideHash }
    $rejected = $false
    try { $null = Read-AGDeploymentInstance -Path $path -Sha256 $hash } catch { $rejected = $true }
    if (-not $rejected) { throw ('Expected rejection: ' + $Name) }
    $script:count++
}
function Copy-Fixture {
    $copy = [ordered]@{}
    foreach ($key in $fixture.Keys) { $copy[$key] = $fixture[$key] }
    return $copy
}
function Copy-CurrentUserFixture {
    $copy = [ordered]@{}
    foreach ($key in $currentUserFixture.Keys) { $copy[$key] = $currentUserFixture[$key] }
    return $copy
}
try {
    $null = New-Item -ItemType Directory -Path $dataDirectory
    $file = Join-Path $dataDirectory 'input.json'
    [IO.File]::WriteAllText($file, '{}', (New-Object Text.UTF8Encoding($false)))
    $fixture = [ordered]@{
        format_version = 1
        installation_id = '123e4567-e89b-42d3-a456-426614174000'
        strategy = 'legacy-account'
        application_root = $repoRoot
        data_root = $dataDirectory
        control_root = $dataDirectory
        client_root = $dataDirectory
        client_logs_root = $dataDirectory
        reference_root = $dataDirectory
        lab_root = $dataDirectory
        runtime_root = $dataDirectory
        account_name = 'AGLocalLab'
        account_profile = $dataDirectory
        account_ownership_path = $file
        network_guard_path = $file
        base_certificate_directory = $dataDirectory
        open_certificate_directory = $dataDirectory
        prior_summary_path = $file
        prior_run_directory = $dataDirectory
    }
    $json = ConvertTo-Json -InputObject $fixture -Depth 5 -Compress
    $hash = Write-TestJson $json
    $loaded = Read-AGDeploymentInstance -Path $path -Sha256 $hash
    if ($loaded.data_root -cne $dataDirectory -or $loaded.account_name -cne 'AGLocalLab') { throw 'Valid fixture mismatch.' }
    $count++
    Assert-Rejected 'hash mismatch' $json ('0' * 64)
    $bad = Copy-Fixture; $bad.Remove('data_root'); Assert-Rejected 'missing field' (ConvertTo-Json -InputObject $bad -Compress) ''
    $bad = Copy-Fixture; $bad.extra = 'bad'; Assert-Rejected 'extra field' (ConvertTo-Json -InputObject $bad -Compress) ''
    $bad = Copy-Fixture; $bad.format_version = '1'; Assert-Rejected 'wrong type' (ConvertTo-Json -InputObject $bad -Compress) ''
    $bad = Copy-Fixture; $bad.strategy = 'current-user-profile'; Assert-Rejected 'unverified strategy' (ConvertTo-Json -InputObject $bad -Compress) ''
    $bad = Copy-Fixture; $bad.account_name = 'other'; Assert-Rejected 'wrong account' (ConvertTo-Json -InputObject $bad -Compress) ''
    $bad = Copy-Fixture; $bad.data_root = Join-Path $testRoot 'missing'; Assert-Rejected 'missing directory' (ConvertTo-Json -InputObject $bad -Compress) ''
    $bad = Copy-Fixture; $bad.data_root = $file; Assert-Rejected 'directory type' (ConvertTo-Json -InputObject $bad -Compress) ''
    $bad = Copy-Fixture; $bad.data_root = $dataDirectory + '\..\' + $unicodeName; Assert-Rejected 'parent traversal' (ConvertTo-Json -InputObject $bad -Compress) ''
    $bad = Copy-Fixture; $bad.data_root = '\\server\share'; Assert-Rejected 'UNC path' (ConvertTo-Json -InputObject $bad -Compress) ''
    Assert-Rejected 'duplicate key' ($json.Substring(0, $json.Length - 1) + ',"strategy":"legacy-account"}') ''
    Assert-Rejected 'escaped key' $json.Replace('"strategy":', '"strat\u0065gy":') ''
    Assert-Rejected 'nested object' ($json.Substring(0, $json.Length - 1) + ',"nested":{}}') ''
    Assert-Rejected 'oversized input' (' ' * 32769) ''
    $null = New-Item -ItemType Junction -Path $junction -Target $dataDirectory
    $bad = Copy-Fixture; $bad.data_root = $junction; Assert-Rejected 'junction' (ConvertTo-Json -InputObject $bad -Compress) ''

    $installationId = '123e4567-e89b-42d3-a456-426614174000'
    $stateDirectory = Join-Path (Join-Path $dataDirectory 'client-state') $installationId
    $null = New-Item -ItemType Directory -Path $stateDirectory -Force
    $currentUserFixture = [ordered]@{
        format_version = 2
        installation_id = $installationId
        strategy = 'current-user-lightweight'
        application_root = $repoRoot
        data_root = $dataDirectory
        control_root = $dataDirectory
        client_root = $dataDirectory
        client_logs_root = $dataDirectory
        reference_root = $dataDirectory
        runtime_root = $dataDirectory
        network_guard_path = $file
        base_certificate_directory = $dataDirectory
        open_certificate_directory = $dataDirectory
        prior_summary_path = $file
        prior_run_directory = $dataDirectory
        state_root = $stateDirectory
        registry_key = ('Software\AGLocal\Instances\' + $installationId + '\PlayerPrefs')
        adapter_manifest_path = (Join-Path $repoRoot 'tools\lab\deployment-instance.ps1')
        current_user_sid = 'S-1-5-21-1-2-3-1001'
    }
    if ($fixture.Count -ne 19 -or $currentUserFixture.Count -ne 19) { throw 'Deployment fixture field count mismatch.' }
    $currentJson = ConvertTo-Json -InputObject $currentUserFixture -Depth 5 -Compress
    $currentHash = Write-TestJson $currentJson
    $currentLoaded = Read-AGDeploymentInstance -Path $path -Sha256 $currentHash
    if ($currentLoaded.format_version -ne 2 -or $currentLoaded.strategy -cne 'current-user-lightweight' -or
        $currentLoaded.state_root -cne $stateDirectory -or $currentLoaded.current_user_sid -cne $currentUserFixture.current_user_sid) {
        throw 'Current-user fixture mismatch.'
    }
    $count++
    $bad = Copy-CurrentUserFixture; $bad.registry_key = 'Software\AGLocal\Instances\wrong\PlayerPrefs'
    Assert-Rejected 'current-user registry key' (ConvertTo-Json -InputObject $bad -Compress) ''
    $bad = Copy-CurrentUserFixture; $bad.current_user_sid = 'S-1-not-a-sid'
    Assert-Rejected 'current-user SID' (ConvertTo-Json -InputObject $bad -Compress) ''
    $bad = Copy-CurrentUserFixture; $bad.strategy = 'future-strategy'
    Assert-Rejected 'unknown current-user strategy' (ConvertTo-Json -InputObject $bad -Compress) ''
    $bad = Copy-CurrentUserFixture; $bad.format_version = 3
    Assert-Rejected 'unknown deployment version' (ConvertTo-Json -InputObject $bad -Compress) ''
    $bad = Copy-CurrentUserFixture; $bad.state_root = Join-Path $dataDirectory 'client-state\other-instance'
    $null = New-Item -ItemType Directory -Path $bad.state_root -Force
    Assert-Rejected 'state root instance binding' (ConvertTo-Json -InputObject $bad -Compress) ''
    $bad = Copy-CurrentUserFixture; $bad.adapter_manifest_path = $file
    Assert-Rejected 'adapter manifest outside application root' (ConvertTo-Json -InputObject $bad -Compress) ''
    $bad = Copy-Fixture; $bad.strategy = 'current-user-profile'
    Assert-Rejected 'legacy current-user-profile remains unsupported' (ConvertTo-Json -InputObject $bad -Compress) ''
    Write-Output ("PASS: $count synthetic deployment loader cases; PowerShell $($PSVersionTable.PSVersion)")
} finally {
    if ([IO.Directory]::Exists($junction)) { [IO.Directory]::Delete($junction) }
    $resolved = [IO.Path]::GetFullPath($testRoot)
    if (-not $resolved.StartsWith($tempParent, [StringComparison]::OrdinalIgnoreCase) -or
        -not ([IO.Path]::GetFileName($resolved) -match '^ag-deployment-test-[0-9a-f]{32}$')) {
        throw 'Refusing to remove an unexpected test directory.'
    }
    if ([IO.Directory]::Exists($resolved)) { Remove-Item -LiteralPath $resolved -Recurse -Force }
}
