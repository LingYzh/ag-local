$ErrorActionPreference = 'Stop'

$stage = 'preflight'
$runRoot = $null
$reportPath = $null

function Write-RunnerFailure {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path,
        [Parameter(Mandatory = $true)]
        [string]$FailureStage,
        [Parameter(Mandatory = $true)]
        [string]$Message
    )

    if (Test-Path -LiteralPath $Path) {
        return
    }
    $body = [ordered]@{
        schema = 1
        status = 'runner-failed'
        stage = $FailureStage
        message = $Message
        isolationVerdict = 'not-tested'
        profileRetained = $true
    }
    $json = $body | ConvertTo-Json -Depth 4
    [System.IO.File]::WriteAllText($Path, $json, [System.Text.Encoding]::UTF8)
}

try {
    $repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
    $qaRoot = Join-Path $repoRoot 'qa\h08-deployment-20261107'
    $allowedPrefix = [System.IO.Path]::GetFullPath((Join-Path $qaRoot 'profile-probe-'))
    $currentSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    if ([string]::IsNullOrWhiteSpace($currentSid)) {
        throw 'Current Windows SID could not be read.'
    }

    $runGuid = [guid]::NewGuid()
    $runId = $runGuid.ToString('D')
    $profileName = 'AGLocalProfileProbe-' + $runGuid.ToString('N')
    $runRoot = Join-Path $qaRoot ('profile-probe-' + $runId)
    $runRootFull = [System.IO.Path]::GetFullPath($runRoot).TrimEnd('\')
    if (-not $runRootFull.StartsWith($allowedPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw 'Generated run directory is outside the allowed QA prefix.'
    }
    if (Test-Path -LiteralPath $runRootFull) {
        throw 'Generated run directory already exists; refusing to reuse it.'
    }

    New-Item -ItemType Directory -Path $runRootFull | Out-Null
    $reportPath = Join-Path $runRootFull 'profile-probe-result.json'
    $preflightPath = Join-Path $runRootFull 'profile-probe-preflight.json'
    $preflight = [ordered]@{
        schema = 1
        runId = $runId
        profileName = $profileName
        runRoot = $runRootFull
        brokerUserSid = $currentSid
        status = 'prepared'
        scope = 'Synthetic AppContainer file, registry, Known Folder and child-process probe; no client paths or official state opened'
        cppSourceSha256 = (Get-FileHash -LiteralPath (Join-Path $repoRoot 'tools\lab\profile-probe\profile_probe_full.cpp') -Algorithm SHA256).Hash
        buildScriptSha256 = (Get-FileHash -LiteralPath (Join-Path $repoRoot 'tools\lab\profile-probe\build.ps1') -Algorithm SHA256).Hash
        startedUtc = [DateTime]::UtcNow.ToString('o')
    }
    [System.IO.File]::WriteAllText($preflightPath, ($preflight | ConvertTo-Json -Depth 4), [System.Text.Encoding]::UTF8)

    $stage = 'compile'
    $buildScript = Join-Path $repoRoot 'tools\lab\profile-probe\build.ps1'
    & $buildScript -RunRoot $runRootFull
    $buildExitCode = $LASTEXITCODE
    if ($null -ne $buildExitCode -and $buildExitCode -ne 0) {
        throw "Build script returned exit code $buildExitCode."
    }

    $stage = 'broker'
    $probeExe = Join-Path $runRootFull 'profile_probe.exe'
    if (-not (Test-Path -LiteralPath $probeExe -PathType Leaf)) {
        throw 'Built profile_probe.exe is missing.'
    }
    & $probeExe broker $runRootFull $runId $profileName
    $brokerExitCode = $LASTEXITCODE

    if (-not (Test-Path -LiteralPath $reportPath -PathType Leaf)) {
        throw "Broker did not write its result report (exit code $brokerExitCode)."
    }
    $reportText = [System.IO.File]::ReadAllText($reportPath, [System.Text.Encoding]::UTF8)
    $report = $reportText | ConvertFrom-Json
    $summary = [pscustomobject]@{
        runId = $report.runId
        profileName = $report.profileName
        profileCreated = $report.profileCreated
        brokerUserSid = $report.brokerUserSid
        appContainerSid = $report.appContainerSid
        appContainerDataRoot = $report.appContainerDataRoot
        probeProcessCreated = $report.processCreated
        officialAccessDenied = $report.officialAccessDenied
        privateFilesPass = $report.privateFilesPass
        privateRegistryPass = $report.privateRegistryPass
        parentExitedBeforeChildDone = $report.parentExitedBeforeChildDone
        syntheticContainmentPass = $report.syntheticContainmentPass
        ordinaryHkcuWriteReadPass = $report.ordinaryHkcuWriteReadPass
        ordinaryHkcuWritesVisibleOutside = $report.ordinaryHkcuWritesVisibleOutside
        ordinaryHkcuIsolated = $report.ordinaryHkcuIsolated
        profileIsolationPass = $report.profileIsolationPass
        isolationVerdict = $report.isolationVerdict
        resultPath = $reportPath
    }
    $summary | Format-List
    if ($brokerExitCode -ne 0 -or -not $report.profileIsolationPass) {
        throw "Synthetic AppContainer isolation probe did not pass (broker exit code $brokerExitCode)."
    }
    Write-Output 'Synthetic AppContainer boundary checks passed. This does not establish game compatibility.'
} catch {
    if ($runRoot -and $reportPath -and (Test-Path -LiteralPath $runRoot -PathType Container)) {
        Write-RunnerFailure -Path $reportPath -FailureStage $stage -Message $_.Exception.Message
    }
    throw
}
