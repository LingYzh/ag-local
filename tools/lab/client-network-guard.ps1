param([ValidateSet('Preview', 'Verify', 'Apply', 'Remove')][string]$Mode = 'Preview',
    [string]$DeploymentPath, [string]$DeploymentSha256)

# ASCII source; run elevated only for Apply/Remove. Never starts a client.
$ErrorActionPreference = 'Stop'
$taskRoot = 'D:\ag-local-lab\clients\5.3.1-307-321'
$taskReport = 'D:\ag-local-lab\network-guard.json'
if ($DeploymentPath -or $DeploymentSha256) {
    if ($Mode -ne 'Verify') { throw 'Deployment mode currently permits read-only network verification only.' }
    . (Join-Path $PSScriptRoot 'deployment-instance.ps1')
    $taskDeployment = Read-AGDeploymentInstance $DeploymentPath $DeploymentSha256
    $taskRoot = $taskDeployment.client_root
    $taskReport = $taskDeployment.network_guard_path
}
$taskGroup = 'AG-Local-531-Isolated-Client'
$taskRanges = @('0.0.0.0-126.255.255.255', '128.0.0.0-255.255.255.255', '::/128', '::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff')
$taskPrograms = @(
    @{Name='game'; Path=(Join-Path $taskRoot 'AetherGazer.exe'); SHA='99a8b1f556afbe881025ba8c771ad6b2680984130232639c137f428918673524'},
    @{Name='browser'; Path=(Join-Path $taskRoot 'AetherGazer_Data\Plugins\ZFGameBrowser.exe'); SHA='b8756fa3ec2195108df17ef8074c2deceb06e114ad1b0580445e98f74ba26ee8'},
    @{Name='crash'; Path=(Join-Path $taskRoot 'UnityCrashHandler64.exe'); SHA='7e51119d137787c6748f89f3fffff3dcd9d38ac9634378567c190a79807de8c1'}
)
function ConvertTo-TaskAddressSet {
    param([string[]]$Addresses)
    # NetSecurity stores the single IPv6 address ::/128 as :: on Windows.
    # Accept only this exact equivalence; never discard or broaden a range.
    @($Addresses | ForEach-Object {
        if ($_ -eq '::/128') { '::' } else { $_ }
    } | Sort-Object)
}
function Assert-TaskOwnership {
    param($Owned, $Programs, [string]$Group, [string[]]$Ranges)
    if ($Owned.format_version -ne 1 -or $Owned.group -ne $Group -or
        $Owned.action -ne 'Block' -or $Owned.direction -ne 'Outbound' -or
        $Owned.profiles -ne 'Any' -or $Owned.protocol -ne 'Any' -or
        $Owned.loopback_excluded -ne $true -or $Owned.hosts_changes -ne $false -or
        $Owned.certificate_changes -ne $false -or $Owned.client_started -ne $false -or
        @($Owned.programs).Count -ne @($Programs).Count -or
        @($Owned.remote_addresses).Count -ne $Ranges.Count -or
        @(Compare-Object ($Ranges | Sort-Object) (@($Owned.remote_addresses) | Sort-Object)).Count -ne 0 -or
        $null -eq $Owned.created_utc -or $Owned.applied -isnot [bool] -or
        $null -ne $Owned.removed_utc) { throw 'Ownership plan mismatch.' }
    foreach ($program in $Programs) {
        $recorded = @($Owned.programs | Where-Object {
            $_.Rule -eq $program.Rule -and $_.Path -eq $program.Path -and
            $_.SHA -eq $program.SHA -and $_.Name -eq $program.Name
        })
        if ($recorded.Count -ne 1) { throw 'Ownership program mismatch.' }
    }
}
function Assert-TaskRule {
    param($Rule, $Program, [string]$Group, [string[]]$Ranges)
    if (@($Rule).Count -ne 1) { throw 'Expected exactly one rule.' }
    $app = $Rule | Get-NetFirewallApplicationFilter
    $address = $Rule | Get-NetFirewallAddressFilter
    $port = $Rule | Get-NetFirewallPortFilter
    $expected = @(ConvertTo-TaskAddressSet $Ranges)
    $actual = @(ConvertTo-TaskAddressSet @($address.RemoteAddress))
    $difference = @(Compare-Object $expected $actual)
    if ($Rule.Name -ne $Program.Rule -or $Rule.Group -ne $Group -or
        [string]$Rule.Enabled -ne 'True' -or [string]$Rule.Action -ne 'Block' -or
        [string]$Rule.Direction -ne 'Outbound' -or [string]$Rule.Profile -ne 'Any' -or
        $app.Program -ne $Program.Path -or $expected.Count -ne $actual.Count -or
        $difference.Count -ne 0 -or @($address.LocalAddress).Count -ne 1 -or
        [string]$address.LocalAddress -ne 'Any' -or [string]$port.Protocol -ne 'Any' -or
        [string]$port.LocalPort -ne 'Any' -or [string]$port.RemotePort -ne 'Any') {
        throw ('Rule verification failed: ' + $Program.Rule)
    }
}
foreach ($taskProgram in $taskPrograms) {
    $taskItem = Get-Item -LiteralPath $taskProgram.Path -Force
    $taskParent = $taskItem
    while ($null -ne $taskParent) {
        if (($taskParent.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Reparse path refused.' }
        $taskParent = $taskParent.Parent
    }
    if ((Get-FileHash -LiteralPath $taskProgram.Path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $taskProgram.SHA) { throw 'Executable hash mismatch.' }
    $taskProgram.Rule = 'AGLocal531-' + $taskProgram.Name + '-nonloopback'
}
$taskPlan = [ordered]@{
    format_version=1; group=$taskGroup; programs=$taskPrograms; remote_addresses=$taskRanges
    action='Block'; direction='Outbound'; profiles='Any'; protocol='Any'
    loopback_excluded=$true; hosts_changes=$false; certificate_changes=$false
    client_started=$false; effective_traffic_tested=$false
}
if ($Mode -eq 'Preview') { $taskPlan | ConvertTo-Json -Depth 6; exit 0 }
$taskPrincipal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if ($Mode -ne 'Verify' -and -not $taskPrincipal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Use an elevated Windows PowerShell console.' }
if ($Mode -eq 'Remove') {
    if (-not (Test-Path -LiteralPath $taskReport)) { throw 'Ownership report missing.' }
    $taskOwned = Get-Content -LiteralPath $taskReport -Raw | ConvertFrom-Json
    if ($taskOwned.group -ne $taskGroup) { throw 'Ownership mismatch.' }
    foreach ($taskProgram in $taskPrograms) {
        $taskRecorded = @($taskOwned.programs | Where-Object { $_.Rule -eq $taskProgram.Rule -and $_.Path -eq $taskProgram.Path -and $_.SHA -eq $taskProgram.SHA })
        if ($taskRecorded.Count -ne 1) { throw 'Ownership program mismatch.' }
        $taskRule = Get-NetFirewallRule -Name $taskProgram.Rule -PolicyStore PersistentStore -ErrorAction SilentlyContinue
        if ($null -ne $taskRule) {
            $taskApp = $taskRule | Get-NetFirewallApplicationFilter
            if ($taskRule.Group -ne $taskGroup -or $taskApp.Program -ne $taskProgram.Path -or [string]$taskRule.Action -ne 'Block' -or [string]$taskRule.Direction -ne 'Outbound') { throw 'Rule changed; manual review required.' }
            $taskRule | Remove-NetFirewallRule
        }
    }
    $taskOwned | Add-Member -NotePropertyName removed_utc -NotePropertyValue ([DateTime]::UtcNow.ToString('o')) -Force
    $taskOwned | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $taskReport -Encoding UTF8
    exit 0
}
if ((Get-Service MpsSvc).Status -ne 'Running') { throw 'Firewall service is not running.' }
foreach ($taskProfile in (Get-NetFirewallProfile -PolicyStore ActiveStore)) {
    if ([string]$taskProfile.Enabled -ne 'True' -or [string]$taskProfile.AllowLocalFirewallRules -eq 'False') { throw 'Firewall profile cannot enforce local rules.' }
}
$taskHasReport = Test-Path -LiteralPath $taskReport
if ($taskHasReport) {
    $taskOwned = Get-Content -LiteralPath $taskReport -Raw | ConvertFrom-Json
    Assert-TaskOwnership $taskOwned $taskPrograms $taskGroup $taskRanges
} elseif ($Mode -eq 'Verify') { throw 'Ownership report missing.' }
# Check all existing owned rules before creating anything. Never adopt an unowned rule.
foreach ($taskProgram in $taskPrograms) {
    $taskExisting = Get-NetFirewallRule -Name $taskProgram.Rule -PolicyStore PersistentStore -ErrorAction SilentlyContinue
    if ($null -ne $taskExisting) {
        if (-not $taskHasReport) { throw 'Existing unowned rule refused.' }
        Assert-TaskRule $taskExisting $taskProgram $taskGroup $taskRanges
        $taskActive = Get-NetFirewallRule -Name $taskProgram.Rule -PolicyStore ActiveStore
        Assert-TaskRule $taskActive $taskProgram $taskGroup $taskRanges
    } elseif ($Mode -eq 'Verify' -or ($taskHasReport -and $taskOwned.applied)) {
        throw ('Owned rule missing: ' + $taskProgram.Rule)
    }
}
if ($Mode -eq 'Verify') { Write-Output 'All three owned rules verified; no changes made.'; exit 0 }
if ($taskHasReport) {
    # Resume a partially applied, exactly matching plan without removing its blocks.
    $taskPlan = $taskOwned
} else {
    # Persist ownership before mutations. On failure, retain any blocks and report.
    $taskPlan['created_utc'] = [DateTime]::UtcNow.ToString('o')
    $taskPlan['applied'] = $false
    $taskPlan | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $taskReport -Encoding UTF8
}
foreach ($taskProgram in $taskPrograms) {
    if ($null -eq (Get-NetFirewallRule -Name $taskProgram.Rule -PolicyStore PersistentStore -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -Name $taskProgram.Rule -DisplayName $taskProgram.Rule -Group $taskGroup `
            -PolicyStore PersistentStore -Direction Outbound -Action Block -Enabled True -Profile Any `
            -Protocol Any -Program $taskProgram.Path -RemoteAddress $taskRanges | Out-Null
    }
    $taskActive = Get-NetFirewallRule -Name $taskProgram.Rule -PolicyStore ActiveStore
    Assert-TaskRule $taskActive $taskProgram $taskGroup $taskRanges
}
if ($taskHasReport) { $taskPlan.applied = $true } else { $taskPlan['applied'] = $true }
$taskPlan | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $taskReport -Encoding UTF8
Write-Output 'Client executable blocks prepared; effective traffic still requires controlled verification.'
