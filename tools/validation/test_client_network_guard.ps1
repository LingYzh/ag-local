# No firewall mutations. Load only the three pure/checking function definitions.
$ErrorActionPreference = 'Stop'
$taskSource = Join-Path $PSScriptRoot '..\lab\client-network-guard.ps1'
$taskTokens = $null
$taskErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseFile($taskSource, [ref]$taskTokens, [ref]$taskErrors)
if (@($taskErrors).Count -ne 0) { throw 'Script parse errors.' }
$taskNames = @('ConvertTo-TaskAddressSet', 'Assert-TaskOwnership', 'Assert-TaskRule')
foreach ($taskName in $taskNames) {
    $taskFunctions = @($taskAst.FindAll({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $taskName }, $true))
    if ($taskFunctions.Count -ne 1) { throw 'Test function missing or duplicated.' }
    . ([scriptblock]::Create($taskFunctions[0].Extent.Text))
}
function Get-NetFirewallApplicationFilter { process { [pscustomobject]@{Program=$script:fixtureProgram} } }
function Get-NetFirewallAddressFilter { process { [pscustomobject]@{LocalAddress='Any'; RemoteAddress=$script:fixtureAddresses} } }
function Get-NetFirewallPortFilter { process { [pscustomobject]@{Protocol='Any'; LocalPort='Any'; RemotePort=$script:fixturePort} } }
function Assert-Rejected {
    param([scriptblock]$Action)
    $rejected = $false
    try { & $Action } catch { $rejected = $true }
    if (-not $rejected) { throw 'Expected rejection.' }
    $script:caseCount++
}
$caseCount = 0
$ranges = @('0.0.0.0-126.255.255.255', '128.0.0.0-255.255.255.255', '::/128', '::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff')
$program = @{Name='game'; Rule='test-game'; Path='D:\test\game.exe'; SHA=('a' * 64)}
$rule = [pscustomobject]@{Name='test-game'; Group='test-group'; Enabled='True'; Action='Block'; Direction='Outbound'; Profile='Any'}
$fixtureProgram = $program.Path
$fixturePort = 'Any'
$fixtureAddresses = @('::', $ranges[3], $ranges[1], $ranges[0])
Assert-TaskRule $rule $program 'test-group' $ranges
$caseCount++
$fixtureAddresses = $ranges
Assert-TaskRule $rule $program 'test-group' $ranges
$caseCount++
$fixtureAddresses = @($ranges[0], $ranges[1], '::/0', $ranges[3])
Assert-Rejected { Assert-TaskRule $rule $program 'test-group' $ranges }
$fixtureAddresses = @($ranges + '::1')
Assert-Rejected { Assert-TaskRule $rule $program 'test-group' $ranges }
$fixtureAddresses = @($ranges[0], $ranges[1], $ranges[2])
Assert-Rejected { Assert-TaskRule $rule $program 'test-group' $ranges }
$fixtureAddresses = $ranges
$fixtureProgram = 'D:\other\game.exe'
Assert-Rejected { Assert-TaskRule $rule $program 'test-group' $ranges }
$fixtureProgram = $program.Path
$fixturePort = '443'
Assert-Rejected { Assert-TaskRule $rule $program 'test-group' $ranges }
$fixturePort = 'Any'
$rule.Profile = 'Private'
Assert-Rejected { Assert-TaskRule $rule $program 'test-group' $ranges }
$rule.Profile = 'Any'
$owned = [pscustomobject]@{format_version=1; group='test-group'; action='Block'; direction='Outbound'; profiles='Any'; protocol='Any'; loopback_excluded=$true; hosts_changes=$false; certificate_changes=$false; client_started=$false; programs=@($program); remote_addresses=$ranges; created_utc='2026-10-11T00:00:00Z'; applied=$false}
Assert-TaskOwnership $owned @($program) 'test-group' $ranges
$caseCount++
$owned.applied = $true
Assert-TaskOwnership $owned @($program) 'test-group' $ranges
$caseCount++
$owned.remote_addresses = @($ranges + '::1')
Assert-Rejected { Assert-TaskOwnership $owned @($program) 'test-group' $ranges }
$owned.remote_addresses = $ranges
$owned.programs = @($program, $program)
Assert-Rejected { Assert-TaskOwnership $owned @($program) 'test-group' $ranges }
$owned.programs = @($program)
$owned | Add-Member -NotePropertyName removed_utc -NotePropertyValue '2026-10-11T00:01:00Z'
Assert-Rejected { Assert-TaskOwnership $owned @($program) 'test-group' $ranges }
Write-Output ("Passed {0} rule/ownership cases; no firewall writes." -f $caseCount)
