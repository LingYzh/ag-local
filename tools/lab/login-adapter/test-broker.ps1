param(
    [Parameter(Mandatory = $true)][string]$BrokerPath
)
$ErrorActionPreference = 'Stop'
$lines = @(& $BrokerPath)
$exitCode = $LASTEXITCODE
if ($exitCode -ne 2 -or $lines.Count -ne 1) { throw 'Expected one failure line and exit 2.' }
$response = $lines[0] | ConvertFrom-Json
if ($response.event -cne 'failure' -or $response.code -cne 'request-path-required' -or
    $response.processCreated -ne $false -or $response.isolationReady -ne $false) {
    throw 'Unexpected broker response.'
}
Write-Output 'PASS: missing request rejected before process creation. Injection and real-game tests are separate.'
