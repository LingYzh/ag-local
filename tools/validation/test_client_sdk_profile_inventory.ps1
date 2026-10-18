# ASCII. Extract only pure inventory validators; never inspect a real profile.
$ErrorActionPreference = 'Stop'
$taskSource = 'D:\ag-local\tools\lab\inspect-client-sdk-profile.ps1'
$taskTokens = $null
$taskErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseFile($taskSource, [ref]$taskTokens, [ref]$taskErrors)
if (@($taskErrors).Count -ne 0) { throw 'SDK profile inventory parse errors.' }
$taskText = [IO.File]::ReadAllText($taskSource)
if ($taskText -match '[^\x00-\x7F]') { throw 'SDK profile inventory source must remain ASCII.' }

function Get-TaskFunctionAst {
    param([string]$Name)
    $taskFunctions = @($taskAst.FindAll({ param($node)
        $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq $Name
    }, $true))
    if ($taskFunctions.Count -ne 1) { throw ('Expected one function: ' + $Name) }
    return $taskFunctions[0]
}

foreach ($taskName in @('Test-TaskIdentityName','Assert-TaskIdentityProfile','Get-TaskAllowedFieldName',
    'Get-TaskShapeType','Get-TaskJsonShape','Get-TaskValueShape','Test-TaskRunId',
    'Test-TaskPayloadSizeWithinBound','Get-TaskRegistryPayloadPolicy','New-TaskRegistryValueSummary',
    'Get-TaskRegistryStringValue','Get-TaskRegistryValueBytes','Remove-TaskInheritedPsModulePath',
    'Set-TaskHelperEnvironment','Get-TaskFailureMetadata')) {
    . ([scriptblock]::Create((Get-TaskFunctionAst $taskName).Extent.Text))
}
$taskMaxValueBytes = 65536

function Assert-TaskThrows {
    param([scriptblock]$Action, [string]$Message)
    $taskThrown = $false
    try { & $Action } catch { $taskThrown = $true }
    if (-not $taskThrown) { throw $Message }
}

function Assert-TaskNoSecret {
    param([object]$Value, [string[]]$Secrets, [string[]]$ForbiddenNames)
    $taskSerialized = $Value | ConvertTo-Json -Depth 32
    foreach ($taskSecret in $Secrets) {
        if ($taskSerialized.Contains($taskSecret)) { throw 'A synthetic secret appeared in a value-shape summary.' }
    }
    foreach ($taskName in $ForbiddenNames) {
        if ($taskSerialized.Contains($taskName)) { throw 'An unknown property name appeared in a value-shape summary.' }
    }
}

$taskCaseCount = 0
$taskOwnerSid = 'S-1-5-21-2453897890-1691409869-3227006723-1010'
$taskExpectedName = 'LABHOST\AGLocalLab'
$taskGoodIdentity = @{
    ActualSid = $taskOwnerSid; ActualName = $taskExpectedName; OwnerSid = $taskOwnerSid; ExpectedName = $taskExpectedName;
    ProfilePath = 'C:\Users\AGLocalLab'; ExpectedProfile = 'C:\Users\AGLocalLab';
    LocalPath = 'C:\Users\AGLocalLab\AppData\Local'; LocalLowPath = 'C:\Users\AGLocalLab\AppData\LocalLow';
    HiveLoaded = $true; PathsArePlain = $true
}
Assert-TaskIdentityProfile @taskGoodIdentity
$taskCaseCount++

$taskEnvironmentProbe = New-Object Diagnostics.ProcessStartInfo
$taskEnvironmentProbe.EnvironmentVariables['pSmOdUlEpAtH'] = 'SYNTHETIC_MODULE_PATH_SENTINEL'
Remove-TaskInheritedPsModulePath $taskEnvironmentProbe
foreach ($taskEnvironmentKey in @($taskEnvironmentProbe.EnvironmentVariables.Keys)) {
    if ([string]::Equals([string]$taskEnvironmentKey, 'PSModulePath', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Inherited PSModulePath was not removed from the fixed PowerShell 5.1 child.'
    }
}
$taskCaseCount++

$taskEnvironmentBefore = New-Object Diagnostics.ProcessStartInfo
foreach ($taskEnvName in @('USERPROFILE','APPDATA','LOCALAPPDATA','TEMP','TMP','HOMEDRIVE','HOMEPATH')) {
    $taskEnvironmentBefore.EnvironmentVariables[$taskEnvName] = 'SYNTHETIC_CALLER_PROFILE_SENTINEL'
}
$taskEnvironmentBefore.EnvironmentVariables['PSModulePath'] = 'SYNTHETIC_CALLER_MODULES'
Set-TaskHelperEnvironment $taskEnvironmentBefore 'C:\Users\AGLocalLab' 'D:\ag-local-lab\logs\synthetic\temp'
$taskExpectedEnvironment = @{
    USERPROFILE='C:\Users\AGLocalLab'; APPDATA='C:\Users\AGLocalLab\AppData\Roaming';
    LOCALAPPDATA='C:\Users\AGLocalLab\AppData\Local'; HOMEDRIVE='C:'; HOMEPATH='\Users\AGLocalLab';
    TEMP='D:\ag-local-lab\logs\synthetic\temp'; TMP='D:\ag-local-lab\logs\synthetic\temp'
}
foreach ($taskEnvName in $taskExpectedEnvironment.Keys) {
    if ($taskEnvironmentBefore.EnvironmentVariables[$taskEnvName] -cne $taskExpectedEnvironment[$taskEnvName]) {
        throw 'Caller profile or temporary directory survived helper environment setup.'
    }
}
if ($taskEnvironmentBefore.EnvironmentVariables.ContainsKey('PSModulePath')) { throw 'Caller module path survived helper environment setup.' }
$taskCaseCount++

$taskSecretException = New-Object InvalidOperationException('SYNTHETIC_CREDENTIAL_SENTINEL')
$taskSecretRecord = [Management.Automation.ErrorRecord]::new($taskSecretException, 'SYNTHETIC_TOKEN_SENTINEL',
    [Management.Automation.ErrorCategory]::InvalidOperation, 'SYNTHETIC_ACCOUNT_SENTINEL')
$taskFailureSummary = Get-TaskFailureMetadata $taskSecretRecord
Assert-TaskNoSecret $taskFailureSummary @('SYNTHETIC_CREDENTIAL_SENTINEL','SYNTHETIC_TOKEN_SENTINEL','SYNTHETIC_ACCOUNT_SENTINEL') @()
if ($taskFailureSummary.error_category -cne 'InvalidOperation' -or
    $taskFailureSummary.exception_hresult -isnot [int] -or $taskFailureSummary.script_line -isnot [int]) {
    throw 'Safe failure diagnostics did not retain only category and numeric metadata.'
}
$taskCaseCount++

if (-not (Test-TaskPayloadSizeWithinBound 65536 65536) -or
    (Test-TaskPayloadSizeWithinBound 65537 65536) -or
    (Test-TaskPayloadSizeWithinBound -1 65536)) { throw 'Bounded payload size decision failed.' }
$taskCaseCount++

$taskRegistryPolicy = Get-TaskRegistryPayloadPolicy 'Binary' 65536
$taskOversizeRegistryPolicy = Get-TaskRegistryPayloadPolicy 'Binary' 65537
$taskScalarRegistryPolicy = Get-TaskRegistryPayloadPolicy 'DWord' 4
if (-not $taskRegistryPolicy.read_payload -or $taskOversizeRegistryPolicy.read_payload -or
    -not $taskOversizeRegistryPolicy.oversized -or $taskScalarRegistryPolicy.read_payload -or
    -not $taskScalarRegistryPolicy.metadata_only) { throw 'Registry payload read policy exceeded the type/size boundary.' }
$taskCaseCount++
foreach ($taskMutation in @(
    @{ActualSid='S-1-5-21-1-2-3-1001'},
    @{ProfilePath='C:\Users\AnnaC'},
    @{LocalLowPath='C:\Users\AGLocalLab\AppData\Local'},
    @{HiveLoaded=$false},
    @{PathsArePlain=$false},
    @{ActualName='LABHOST\OtherUser'}
)) {
    $taskBadIdentity = @{} + $taskGoodIdentity
    foreach ($taskKey in $taskMutation.Keys) { $taskBadIdentity[$taskKey] = $taskMutation[$taskKey] }
    Assert-TaskThrows { Assert-TaskIdentityProfile @taskBadIdentity } 'An invalid identity/profile/reparse contract was accepted.'
    $taskCaseCount++
}

if (-not (Test-TaskRunId 'a1b2c3d4-1234-abcd-5678-0123456789ab') -or
    (Test-TaskRunId '..\a1b2c3d4-1234-abcd-5678-0123456789ab') -or
    (Test-TaskRunId 'A1B2C3D4-1234-abcd-5678-0123456789ab')) { throw 'Run identifier contract failed.' }
$taskCaseCount++

$taskRegistryName = 'PlayerPrefsKey_71C3A8F0D9'
$taskRegistryScalar = Get-TaskValueShape 'SDK_TOKEN_SENTINEL_9F2A' 'String'
$taskRegistrySummary = New-TaskRegistryValueSummary $taskRegistryName 'String' 44 $taskRegistryScalar
Assert-TaskNoSecret $taskRegistrySummary @('SDK_TOKEN_SENTINEL_9F2A') @()
if ($taskRegistrySummary.value_name_private -cne $taskRegistryName -or
    $taskRegistrySummary.data_type -cne 'String' -or $taskRegistrySummary.byte_length -ne 44 -or
    $taskRegistrySummary.value_shape.format -cne 'opaque') { throw 'Unknown registry value name/type/length was not safely retained.' }
$taskCaseCount++

$taskRegistryJsonBytes = [Text.Encoding]::Unicode.GetBytes('{"password":"SDK_PASSWORD_SENTINEL_11BC"}' + [char]0)
$taskRegistryJsonText = Get-TaskRegistryStringValue $taskRegistryJsonBytes
$taskRegistryJsonSummary = Get-TaskValueShape $taskRegistryJsonText 'String'
Assert-TaskNoSecret $taskRegistryJsonSummary @('SDK_PASSWORD_SENTINEL_11BC') @()
if ($taskRegistryJsonSummary.format -ne 'json' -or $taskRegistryJsonSummary.shape.recognized_fields[0].key -cne 'password') {
    throw 'Bounded registry UTF-16 JSON did not produce an allowlisted shape.'
}
Assert-TaskThrows { Get-TaskRegistryStringValue ([byte[]](0x41)) } 'Odd-length registry UTF-16 was accepted.'
$taskCaseCount++

$taskSentinels = @('SDK_TOKEN_SENTINEL_9F2A','SDK_PASSWORD_SENTINEL_11BC','SDK_PHONE_SENTINEL_83D0')
$taskJsonText = '{"token":"SDK_TOKEN_SENTINEL_9F2A","outerUnknown":{"password":"SDK_PASSWORD_SENTINEL_11BC","phone":"SDK_PHONE_SENTINEL_83D0","mystery":{"id":42}},"accountNumber":"NEVER-REPORT-THIS-NAME"}'
$taskJsonShape = Get-TaskValueShape $taskJsonText 'String'
Assert-TaskNoSecret $taskJsonShape $taskSentinels @('outerUnknown','accountNumber','mystery')
if ($taskJsonShape.format -ne 'json' -or $taskJsonShape.shape.recognized_fields.Count -ne 1 -or
    $taskJsonShape.shape.recognized_fields[0].key -ne 'token' -or
    $taskJsonShape.shape.nested_shapes[0].recognized_fields.Count -ne 2) { throw 'Nested allowlisted JSON shape was not summarized.' }
$taskCaseCount++

$taskArrayText = '{"token":["SDK_TOKEN_SENTINEL_9F2A","SDK_PASSWORD_SENTINEL_11BC","SDK_PHONE_SENTINEL_83D0","four","fifth","sixth"]}'
$taskArrayShape = Get-TaskValueShape $taskArrayText 'String'
Assert-TaskNoSecret $taskArrayShape $taskSentinels @()
$taskArrayNode = $taskArrayShape.shape.recognized_fields[0].shape
if ($taskArrayNode.items_examined -ne 4 -or -not $taskArrayNode.items_truncated -or $taskArrayNode.item_shapes.Count -ne 4) {
    throw 'Array inspection exceeded or ignored the four-item bound.'
}
$taskCaseCount++

$taskMalformed = Get-TaskValueShape '{"token":' 'String'
if ($taskMalformed.format -ne 'opaque') { throw 'Malformed JSON was not treated as opaque.' }
Assert-TaskNoSecret $taskMalformed @() @()
$taskCaseCount++

$taskDuplicate = Get-TaskValueShape '{"token":"SDK_TOKEN_SENTINEL_9F2A","token":"SDK_PASSWORD_SENTINEL_11BC"}' 'String'
Assert-TaskNoSecret $taskDuplicate $taskSentinels @()
$taskCaseCount++

$taskInvalidBinary = Get-TaskValueShape ([byte[]](0xFF,0xFE,0x00,0x99)) 'Binary'
if ($taskInvalidBinary.format -ne 'opaque' -or $taskInvalidBinary.utf8_valid -ne $false) { throw 'Invalid UTF-8 binary was not treated as opaque.' }
Assert-TaskNoSecret $taskInvalidBinary @() @()
$taskCaseCount++

$taskBinaryJson = [Text.Encoding]::UTF8.GetBytes('{"uid":"SDK_TOKEN_SENTINEL_9F2A"}')
$taskBinaryShape = Get-TaskValueShape $taskBinaryJson 'Binary'
Assert-TaskNoSecret $taskBinaryShape @('SDK_TOKEN_SENTINEL_9F2A') @()
if ($taskBinaryShape.format -ne 'json' -or $taskBinaryShape.shape.recognized_fields[0].key -ne 'uid') {
    throw 'UTF-8 JSON binary was not safely summarized.'
}
$taskCaseCount++

$taskOversizeSentinel = 'OVERSIZE_SENTINEL_48AF'
$taskOversizeString = ($taskOversizeSentinel * 5000)
$taskOversizeStringShape = Get-TaskValueShape $taskOversizeString 'String'
if ($taskOversizeStringShape.format -ne 'opaque' -or -not $taskOversizeStringShape.oversize) { throw 'Oversize string was parsed.' }
Assert-TaskNoSecret $taskOversizeStringShape @($taskOversizeSentinel) @()
$taskCaseCount++

$taskOversizeBinary = New-Object byte[] 65537
$taskOversizeBinaryShape = Get-TaskValueShape $taskOversizeBinary 'Binary'
if ($taskOversizeBinaryShape.format -ne 'opaque' -or -not $taskOversizeBinaryShape.oversize) { throw 'Oversize binary was parsed.' }
$taskCaseCount++

$taskDepthText = '{"unknown1":{"unknown2":{"unknown3":{"unknown4":{"unknown5":{"token":"SDK_TOKEN_SENTINEL_9F2A"}}}}}}'
$taskDepthShape = Get-TaskValueShape $taskDepthText 'String'
Assert-TaskNoSecret $taskDepthShape @('SDK_TOKEN_SENTINEL_9F2A') @('unknown1','unknown2','unknown3','unknown4','unknown5')
$taskDepthSerialized = $taskDepthShape | ConvertTo-Json -Depth 32
if (-not $taskDepthSerialized.Contains('depth_truncated')) {
    throw 'Nested JSON depth bound was not recorded.'
}
$taskCaseCount++

$taskBuilder = New-Object Text.StringBuilder
[void]$taskBuilder.Append('{')
for ($taskIndex = 0; $taskIndex -lt 70; $taskIndex++) {
    if ($taskIndex -gt 0) { [void]$taskBuilder.Append(',') }
    [void]$taskBuilder.Append(('"unknown{0}":{0}' -f $taskIndex))
}
[void]$taskBuilder.Append('}')
$taskKeyLimitShape = Get-TaskValueShape $taskBuilder.ToString() 'String'
Assert-TaskNoSecret $taskKeyLimitShape @() @('unknown0','unknown63','unknown69')
if (-not $taskKeyLimitShape.shape.properties_truncated -or $taskKeyLimitShape.shape.unknown_property_count -gt 64) {
    throw 'JSON object-key bound was not enforced.'
}
$taskCaseCount++

$taskCommands = @($taskAst.FindAll({ param($node) $node -is [Management.Automation.Language.CommandAst] }, $true))
$taskForbiddenCommands = @('Start-Process','Stop-Process','taskkill.exe','Import-Certificate','Set-Acl','Set-ItemProperty',
    'New-ItemProperty','Remove-ItemProperty','Remove-Item','New-NetFirewallRule','Set-NetFirewallRule')
foreach ($taskCommand in $taskCommands) {
    if ($taskCommand.GetCommandName() -in $taskForbiddenCommands) { throw ('Forbidden mutating command: ' + $taskCommand.GetCommandName()) }
}
if (@($taskCommands | Where-Object { $_.GetCommandName() -ceq 'Get-Credential' }).Count -ne 1 -or
    @($taskCommands | Where-Object { $_.GetCommandName() -ceq 'Get-CimInstance' }).Count -ne 1 -or
    $taskText -notmatch 'WaitForExit\(60000\)' -or $taskText -match '\.Kill\s*\(' -or
    -not $taskText.Contains('Set-TaskHelperEnvironment $taskStartInfo $taskExpectedProfile $taskHelperTemp') -or
    $taskText.IndexOf('Set-TaskHelperEnvironment $taskStartInfo') -gt $taskText.IndexOf('$taskProcess.Start()') -or
    $taskText -match 'FromBase64String|ProtectedData|Unprotect\s*\(') {
    throw 'Parent credential/process lifecycle or no-decryption contract changed.'
}
$taskCaseCount++

$taskReadAllOffset = $taskText.IndexOf('[IO.File]::ReadAllBytes')
if ($taskReadAllOffset -ge 0 -or $taskText -notmatch '\[IO\.File\]::Open\(' -or
    $taskText -notmatch '\$taskStream\.Length' -or $taskText -notmatch '\$taskStream\.Read\(' -or
    $taskText -notmatch 'Assert-TaskPlainPath \$Path' -or $taskText -match 'Get-ChildItem[^\r\n]*-Recurse') {
    throw 'File content read is not handle-bounded or reparse-checked.'
}
$taskCaseCount++

$taskRegistryReadFunction = (Get-TaskFunctionAst 'Get-TaskRegistryValueBytes').Extent.Text
if ($taskRegistryReadFunction.IndexOf('RegQueryValueExW') -lt 0 -or
    $taskRegistryReadFunction.IndexOf('Get-TaskRegistryPayloadPolicy') -lt 0 -or
    $taskRegistryReadFunction.IndexOf('Get-TaskRegistryPayloadPolicy') -gt $taskRegistryReadFunction.IndexOf('New-Object byte[]') -or
    $taskText -notmatch 'RegQueryValueExW\(SafeRegistryHandle key' -or
    $taskText -notmatch 'using Microsoft\.Win32\.SafeHandles;' -or
    $taskText -match '\.GetValue\(' -or
    $taskText -notmatch 'value_name_private = \$PrivateName' -or
    $taskText -notmatch 'Get-TaskRegistryNode \$taskOtherKey \(\[string\]\$taskOtherName\) 0 \$taskBudget' -or
    -not $taskText.Contains('Get-TaskRegistryPayloadPolicy $DataType ([long]$taskByteLength) $taskMaxValueBytes') -or
    $taskText -notmatch 'value_shape = \$ValueShape') {
    throw 'Registry metadata discovery is not private, read-bounded, or shared-budgeted.'
}
$taskCaseCount++

$taskKnownFolderAssignment = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.AssignmentStatementAst] -and
    $node.Left -is [Management.Automation.Language.VariableExpressionAst] -and
    $node.Left.VariablePath.UserPath -ceq 'taskKnownFolderSource'
}, $true))
if ($taskKnownFolderAssignment.Count -ne 1) {
    throw 'Native registry interop source was not a single fixed string literal.'
}
$taskInteropLiterals = @($taskKnownFolderAssignment[0].Right.FindAll({ param($node)
    $node -is [Management.Automation.Language.StringConstantExpressionAst]
}, $true))
if ($taskInteropLiterals.Count -ne 1) { throw 'Native registry interop source was not a single fixed string literal.' }
Add-Type -TypeDefinition $taskInteropLiterals[0].Value | Out-Null
$taskNativeRegistryKey = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey('SOFTWARE\Microsoft\Windows NT\CurrentVersion', $false)
if ($null -eq $taskNativeRegistryKey) { throw 'Read-only native registry smoke key could not be opened.' }
try {
    $taskNativeValueKind = $taskNativeRegistryKey.GetValueKind('ProductName').ToString()
    $taskNativeValueBytes = Get-TaskRegistryValueBytes $taskNativeRegistryKey 'ProductName' $taskNativeValueKind
    if (-not $taskNativeValueBytes.Read -or $taskNativeValueBytes.Status -cne 'complete' -or
        $taskNativeValueBytes.ByteLength -ne $taskNativeValueBytes.Bytes.Length -or
        -not (Test-TaskPayloadSizeWithinBound $taskNativeValueBytes.ByteLength $taskMaxValueBytes)) {
        throw 'Read-only native registry interop smoke failed its bounded metadata checks.'
    }
} finally {
    $taskNativeRegistryKey.Dispose()
}
Write-Output ('Native registry interop smoke: success=true; type=' + $taskNativeValueKind + '; size_within_bound=true; content_emitted=false.')
$taskCaseCount++

$taskRegistryMutationNames = @('SetValue','DeleteValue','DeleteSubKey','DeleteSubKeyTree','CreateSubKey','Flush')
$taskMemberCalls = @($taskAst.FindAll({ param($node) $node -is [Management.Automation.Language.InvokeMemberExpressionAst] }, $true))
foreach ($taskMemberCall in $taskMemberCalls) {
    if ($taskMemberCall.Member.Value -in $taskRegistryMutationNames) { throw ('Registry mutation method found: ' + $taskMemberCall.Member.Value) }
}
$taskCaseCount++

Write-Output ('Passed ' + $taskCaseCount + ' SDK profile inventory privacy, bounds, identity and read-only contract cases; no credentials, profile reads or client launch.')
