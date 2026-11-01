param(
    [ValidateSet('Main','Relogin')][string]$Phase = 'Main',
    [ValidateSet('Preview','Capture')][string]$Mode = 'Capture',
    [switch]$PrepareOnly,
    [string[]]$CaptureInterface,
    [ValidateRange(60,7200)][int]$CaptureDurationSeconds = 3600
)

# Example: & 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-official-canteen-sample.ps1' -Phase Main -Mode Capture
$ErrorActionPreference = 'Stop'
$taskPurpose = if ($Phase -eq 'Main') { 'canteen-producers' } else { 'canteen-producers-relogin' }
$taskSamplerPath = Join-Path $PSScriptRoot 'start-official-sdk-sample.ps1'

if (-not (Test-Path -LiteralPath $taskSamplerPath -PathType Leaf)) { throw 'Official sampler was not found.' }

if ($PSBoundParameters.ContainsKey('CaptureInterface')) {
    $taskRequestedInterfaces = @($CaptureInterface)
    if ($taskRequestedInterfaces.Count -lt 1) { throw 'CaptureInterface requires one or more NPF device names.' }
    if ($taskRequestedInterfaces.Count -gt 4) { throw 'At most four capture interfaces are supported.' }
    if (@($taskRequestedInterfaces | Select-Object -Unique).Count -ne $taskRequestedInterfaces.Count) { throw 'Duplicate capture interfaces are not allowed.' }
} else {
    $taskDefaultRoutes = @(Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -PolicyStore ActiveStore -ErrorAction Stop | Sort-Object RouteMetric,InterfaceIndex)
    if ($taskDefaultRoutes.Count -eq 0) { throw 'No active IPv4 default route was found.' }
    $taskUpAdapters = @(Get-NetAdapter -IncludeHidden -ErrorAction Stop | Where-Object { $_.Status -eq 'Up' })
    $taskCandidateGuids = @()
    foreach ($taskRoute in $taskDefaultRoutes) {
        $taskRouteAdapters = @($taskUpAdapters | Where-Object { [int]$_.InterfaceIndex -eq [int]$taskRoute.InterfaceIndex })
        if ($taskRouteAdapters.Count -eq 0) { continue }
        if ($taskRouteAdapters.Count -ne 1) { throw ('IPv4 default route maps to multiple active adapters: ' + $taskRoute.InterfaceIndex) }
        $taskAdapter = $taskRouteAdapters[0]
        if ([string]::IsNullOrWhiteSpace([string]$taskAdapter.InterfaceGuid)) { throw ('Active default-route adapter has no GUID: ' + $taskAdapter.Name) }
        try { $taskAdapterGuid = ([Guid]$taskAdapter.InterfaceGuid).ToString('B').ToUpperInvariant() }
        catch { throw ('Active default-route adapter has an invalid GUID: ' + $taskAdapter.Name) }
        if ($taskAdapterGuid -cnotin $taskCandidateGuids) { $taskCandidateGuids += $taskAdapterGuid }
    }
    if ($taskCandidateGuids.Count -eq 0) { throw 'No Up adapter with an active IPv4 default route was found.' }
    if ($taskCandidateGuids.Count -gt 4) { throw 'More than four Up default-route adapters are present. Select up to four explicitly with -CaptureInterface.' }
    $taskRequestedInterfaces = @($taskCandidateGuids | ForEach-Object { '\Device\NPF_' + $_ })
}

$taskSamplerArguments = @{
    Mode = $Mode
    Purpose = $taskPurpose
    CaptureInterface = [string[]]@($taskRequestedInterfaces)
    CaptureDurationSeconds = $CaptureDurationSeconds
}
if ($PrepareOnly) { $taskSamplerArguments.PrepareOnly = $true }
& $taskSamplerPath @taskSamplerArguments
