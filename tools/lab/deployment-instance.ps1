# ASCII, Windows PowerShell 5.1 compatible. Data only; never executes configuration.
function Read-AGDeploymentInstance {
    param([string]$Path, [string]$Sha256)
    if ($Sha256 -cnotmatch '\A[0-9a-f]{64}\z') { throw 'Deployment SHA-256 is required.' }
    function Assert-AGDeploymentPath {
        param([object]$Value, [bool]$Directory)
        if ($Value -isnot [string] -or $Value -notmatch '^[A-Za-z]:[\\/]' -or
            $Value -match '(^|[\\/])\.\.?([\\/]|$)' -or $Value.IndexOf([char]0) -ge 0 -or
            $Value.Substring(2).Contains(':')) { throw 'Deployment path must be canonical and local.' }
        $full = [IO.Path]::GetFullPath($Value)
        if (-not [string]::Equals($full.TrimEnd('\'), $Value.TrimEnd('\'), [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Deployment path is not canonical.'
        }
        $item = Get-Item -LiteralPath $full -Force -ErrorAction Stop
        if ([bool]$item.PSIsContainer -ne $Directory) { throw 'Deployment path has the wrong type.' }
        while ($null -ne $item) {
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Deployment reparse path refused.' }
            if ($item -is [IO.FileInfo]) { $item = $item.Directory } else { $item = $item.Parent }
        }
    }
    function Test-AGDeploymentPathWithin {
        param([string]$Child, [string]$Parent, [bool]$Strict)
        $childPath = [IO.Path]::GetFullPath($Child).TrimEnd('\')
        $parentPath = [IO.Path]::GetFullPath($Parent).TrimEnd('\')
        if ([string]::Equals($childPath, $parentPath, [StringComparison]::OrdinalIgnoreCase)) { return (-not $Strict) }
        return $childPath.StartsWith(($parentPath + '\'), [StringComparison]::OrdinalIgnoreCase)
    }
    Assert-AGDeploymentPath $Path $false
    $stream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        if ($stream.Length -gt 32768) { throw 'Deployment configuration exceeds 32 KiB.' }
        $bytes = New-Object byte[] ([int]$stream.Length)
        $offset = 0
        while ($offset -lt $bytes.Length) {
            $count = $stream.Read($bytes, $offset, $bytes.Length - $offset)
            if ($count -le 0) { throw 'Deployment configuration changed during read.' }
            $offset += $count
        }
    } finally { $stream.Dispose() }
    $algorithm = [Security.Cryptography.SHA256]::Create()
    try { $actual = [BitConverter]::ToString($algorithm.ComputeHash($bytes)).Replace('-', '').ToLowerInvariant() }
    finally { $algorithm.Dispose() }
    if ($actual -cne $Sha256) { throw 'Deployment configuration hash mismatch.' }
    $text = (New-Object Text.UTF8Encoding($false, $true)).GetString($bytes)
    # This schema is a flat object. Reject nested objects and escaped/duplicate keys
    # before ConvertFrom-Json, which otherwise overwrites duplicate keys in PS 5.1.
    $keys = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::Ordinal)
    $inside = $false; $escaped = $false; $start = 0; $depth = 0
    for ($i = 0; $i -lt $text.Length; $i++) {
        $c = $text[$i]
        if ($inside) {
            if ($escaped) { $escaped = $false; continue }
            if ($c -eq [char]92) { $escaped = $true; continue }
            if ($c -eq [char]34) {
                $inside = $false
                $next = $i + 1
                while ($next -lt $text.Length -and [char]::IsWhiteSpace($text[$next])) { $next++ }
                if ($next -lt $text.Length -and $text[$next] -eq ':') {
                    $key = $text.Substring($start, $i - $start)
                    if ($key.Contains('\') -or -not $keys.Add($key)) { throw 'Duplicate or escaped deployment key.' }
                }
            }
        } elseif ($c -eq [char]34) { $inside = $true; $start = $i + 1 }
        elseif ($c -eq '{') { $depth++; if ($depth -ne 1) { throw 'Nested deployment object refused.' } }
        elseif ($c -eq '}') { $depth--; if ($depth -lt 0) { throw 'Invalid deployment object.' } }
        elseif ($c -eq '[' -or $c -eq ']') { throw 'Deployment arrays refused.' }
    }
    if ($inside -or $depth -ne 0) { throw 'Invalid deployment JSON.' }
    $value = ConvertFrom-Json -InputObject $text -ErrorAction Stop
    $commonDirectories = @('application_root','data_root','control_root','client_root','client_logs_root',
        'reference_root','runtime_root','base_certificate_directory','open_certificate_directory','prior_run_directory')
    $commonFiles = @('network_guard_path','prior_summary_path')
    if ($value -isnot [Management.Automation.PSCustomObject] -or
        ($value.format_version -isnot [int] -and $value.format_version -isnot [long]) -or
        $value.installation_id -isnot [string] -or
        $value.installation_id -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\z' -or
        $value.strategy -isnot [string]) {
        throw 'Deployment strategy or identity is invalid.'
    }
    if ($value.format_version -eq 1 -and $value.strategy -ceq 'legacy-account') {
        $directories = $commonDirectories + @('lab_root','account_profile')
        $files = $commonFiles + @('account_ownership_path')
        $expected = @('format_version','installation_id','strategy','account_name') + $directories + $files
        if ($value.account_name -cne 'AGLocalLab') { throw 'Legacy deployment identity is unsupported.' }
    } elseif ($value.format_version -eq 2 -and $value.strategy -ceq 'current-user-lightweight') {
        $directories = $commonDirectories + @('state_root')
        $files = $commonFiles + @('adapter_manifest_path')
        $expected = @('format_version','installation_id','strategy','registry_key','current_user_sid') + $directories + $files
        $expectedRegistryKey = 'Software\AGLocal\Instances\' + $value.installation_id + '\PlayerPrefs'
        if ($value.registry_key -isnot [string] -or
            -not [string]::Equals($value.registry_key, $expectedRegistryKey, [StringComparison]::Ordinal)) {
            throw 'Current-user registry key is invalid.'
        }
        if ($value.current_user_sid -isnot [string] -or $value.current_user_sid.Length -gt 183 -or
            $value.current_user_sid -cnotmatch '\AS-1-(?:0|[1-9][0-9]*)(?:-(?:0|[1-9][0-9]*)){1,15}\z') {
            throw 'Current-user SID is invalid.'
        }
        try { $parsedSid = [Security.Principal.SecurityIdentifier]::new($value.current_user_sid) }
        catch { throw 'Current-user SID is invalid.' }
        if (-not [string]::Equals($parsedSid.Value, $value.current_user_sid, [StringComparison]::Ordinal)) {
            throw 'Current-user SID is not canonical.'
        }
    } else {
        throw 'Deployment strategy or version is unsupported.'
    }
    if ($keys.Count -ne $expected.Count) { throw 'Invalid deployment fields.' }
    foreach ($name in $expected) { if (-not $keys.Contains($name)) { throw 'Missing deployment field.' } }
    foreach ($name in $directories) { Assert-AGDeploymentPath $value.$name $true }
    foreach ($name in $files) { Assert-AGDeploymentPath $value.$name $false }
    $appRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
    if (-not [string]::Equals($value.application_root, $appRoot, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Deployment application root does not match this launcher.'
    }
    if ($value.format_version -eq 2) {
        $expectedStateRoot = [IO.Path]::GetFullPath((Join-Path (Join-Path $value.data_root 'client-state') $value.installation_id))
        if (-not [string]::Equals($value.state_root, $expectedStateRoot, [StringComparison]::OrdinalIgnoreCase) -or
            -not (Test-AGDeploymentPathWithin $value.adapter_manifest_path $value.application_root $true)) {
            throw 'Current-user deployment paths are outside their owning roots.'
        }
    }
    return $value
}

function Get-AGDeploymentArguments {
    param([string]$Path, [string]$Sha256)
    if ([string]::IsNullOrEmpty($Path)) { return }
    # For ProcessStartInfo.Arguments only. A canonical Windows filename cannot contain a quote.
    if ($Path.Contains('"') -or $Sha256 -cnotmatch '\A[0-9a-f]{64}\z') { throw 'Invalid deployment arguments.' }
    return (' -DeploymentPath "' + $Path + '" -DeploymentSha256 ' + $Sha256)
}
