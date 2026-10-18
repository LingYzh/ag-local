[CmdletBinding()]
param([ValidateSet('Start', 'Preview')][string]$Mode = 'Start')
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
try {
    $repository = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
    $outputRoot = [System.IO.Path]::GetFullPath((Join-Path $repository 'desktop\out'))
    $metadataPath = Join-Path $outputRoot 'latest-package.json'
    $metadata = Get-Content -LiteralPath $metadataPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $packageDirectory = [System.IO.Path]::GetFullPath([string]$metadata.directory)
    $executable = [System.IO.Path]::GetFullPath([string]$metadata.executable)
    if ($metadata.productName -ne 'Masurca Regulus' -or
        -not $packageDirectory.StartsWith($outputRoot + '\', [System.StringComparison]::OrdinalIgnoreCase) -or
        $executable -ne (Join-Path $packageDirectory 'MasurcaRegulus.exe')) {
        throw 'Desktop package metadata is invalid.'
    }
    $bindings = @(
        @{ Path = $executable; Hash = [string]$metadata.executableSha256 },
        @{ Path = (Join-Path $packageDirectory 'resources\app.asar'); Hash = [string]$metadata.asarSha256 },
        @{ Path = (Join-Path $packageDirectory 'resources\local-runtime.json'); Hash = [string]$metadata.localRuntimeSha256 }
    )
    foreach ($binding in $bindings) {
        if ($binding.Hash -notmatch '^[a-f0-9]{64}$' -or
            (Get-FileHash -LiteralPath $binding.Path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $binding.Hash) {
            throw 'Desktop package binding does not match. Build a new package before starting.'
        }
    }
    if ($Mode -eq 'Preview') {
        [ordered]@{ product = 'Masurca Regulus'; package_verified = $true; desktop_started = $false; service_started = $false } | ConvertTo-Json -Compress
        exit 0
    }
    Start-Process -FilePath $executable -WorkingDirectory $packageDirectory -WindowStyle Normal | Out-Null
    exit 0
} catch {
    [Console]::Error.WriteLine('Desktop launcher failed: ' + $_.Exception.Message)
    exit 1
}
