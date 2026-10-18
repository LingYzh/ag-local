# ASCII. Exercise only pure synthetic schema helpers and fixed read-only API smoke.
$ErrorActionPreference = 'Stop'
$taskSource = 'D:\ag-local\tools\evidence\inspect_official_sdk_cache_shape.ps1'
$taskTestSource = 'D:\ag-local\tools\validation\test_official_sdk_cache_shape.ps1'
$taskTokens = $null
$taskErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseFile($taskSource, [ref]$taskTokens, [ref]$taskErrors)
if (@($taskErrors).Count -ne 0) { throw 'Cache shape reader parse errors.' }
$taskText = [IO.File]::ReadAllText($taskSource)
if ($taskText -match '[^\x00-\x7F]') { throw 'Cache shape reader source must remain ASCII.' }
$taskOwnText = [IO.File]::ReadAllText($taskTestSource)
if ($taskOwnText -match '[^\x00-\x7F]') { throw 'Cache shape test source must remain ASCII.' }

function Get-CacheShapeFunctionAst {
    param([string]$Name)
    $taskFunctions = @($taskAst.FindAll({ param($node)
        $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq $Name
    }, $true))
    if ($taskFunctions.Count -ne 1) { throw ('Expected one pure helper: ' + $Name) }
    return $taskFunctions[0]
}

foreach ($taskName in @('Test-CachePayloadSizeWithinBound','Get-CacheRegistryPayloadPolicy',
    'Get-CacheRegistryValueBytes','Get-CacheRegistryStringValue','Get-CacheJsonType',
    'Test-CacheStaticFieldName','Get-CacheSafeRegistryFieldName','Convert-CacheJsonText',
    'Get-CacheJsonShape','Get-CachePayloadShape','Initialize-CacheNativeInterop')) {
    . ([scriptblock]::Create((Get-CacheShapeFunctionAst $taskName).Extent.Text))
}

function Assert-CacheShapeThrows {
    param([scriptblock]$Action, [string]$Message)
    $taskThrown = $false
    try { & $Action } catch { $taskThrown = $true }
    if (-not $taskThrown) { throw $Message }
}

function Assert-CacheShapeNoSecret {
    param([object]$Value, [string[]]$Secrets)
    $taskSerialized = ConvertTo-Json -InputObject $Value -Depth 32 -Compress
    foreach ($taskSecret in $Secrets) {
        if ($taskSerialized.Contains($taskSecret)) { throw 'A synthetic scalar value appeared in the schema summary.' }
    }
}

$taskCaseCount = 0
$taskJsonSecrets = @('SYNTHETIC_CREDENTIAL_SENTINEL_0001','SYNTHETIC_PHONE_SENTINEL_0002',
    'SYNTHETIC_ACCOUNT_SENTINEL_0003','SYNTHETIC_DEVICE_SENTINEL_0004')
$taskOpaqueHashKey = 'user_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'
$taskJsonText = '{"token":"SYNTHETIC_CREDENTIAL_SENTINEL_0001","phone":"SYNTHETIC_PHONE_SENTINEL_0002","name":"SYNTHETIC_ACCOUNT_SENTINEL_0003","device":"SYNTHETIC_DEVICE_SENTINEL_0004","account_12345678":"HIDDEN_DYNAMIC_KEY_SENTINEL","userId":"SYNTHETIC_CREDENTIAL_SENTINEL_0001","' + $taskOpaqueHashKey + '":"HIDDEN_HASH_KEY_SENTINEL"}'
$taskJsonShape = Get-CachePayloadShape ([Text.Encoding]::UTF8.GetBytes($taskJsonText)) 'File'
Assert-CacheShapeNoSecret $taskJsonShape ($taskJsonSecrets + @('HIDDEN_DYNAMIC_KEY_SENTINEL','HIDDEN_HASH_KEY_SENTINEL',$taskOpaqueHashKey))
if ($taskJsonShape.format -ne 'json' -or $taskJsonShape.shape.type -ne 'object' -or
    $taskJsonShape.shape.property_count -ne 7 -or $taskJsonShape.shape.unknown_property_count -ne 2 -or
    $taskJsonShape.shape.properties.Count -ne 5) { throw 'Static JSON keys or dynamic-key omission failed.' }
if ($taskJsonShape.shape.properties[0].key -cne 'token' -or $taskJsonShape.shape.properties[0].shape.type -cne 'string') {
    throw 'JSON key names or scalar types were not preserved as shape only.'
}
$taskCaseCount++

$taskEncodedText = '{"payload":"{\"userId\":\"SYNTHETIC_CREDENTIAL_SENTINEL_0001\",\"inner\":\"[1,true,null]\"}"}'
$taskEncodedShape = Get-CachePayloadShape ([Text.Encoding]::UTF8.GetBytes($taskEncodedText)) 'File'
Assert-CacheShapeNoSecret $taskEncodedShape $taskJsonSecrets
if ($taskEncodedShape.format -ne 'json' -or
    $taskEncodedShape.shape.properties[0].shape.encoded_json_shape.type -ne 'object' -or
    $taskEncodedShape.shape.properties[0].shape.encoded_json_shape.properties[1].shape.encoded_json_shape.type -ne 'array') {
    throw 'Encoded JSON strings were not parsed once per bounded level.'
}
$taskCaseCount++

$taskArrayText = '[' + [char]34 + 'SYNTHETIC_CREDENTIAL_SENTINEL_0001' + [char]34 + ',2,true,null,false]'
$taskArrayShape = Get-CachePayloadShape ([Text.Encoding]::UTF8.GetBytes($taskArrayText)) 'File'
Assert-CacheShapeNoSecret $taskArrayShape $taskJsonSecrets
if ($taskArrayShape.shape.type -ne 'array' -or $taskArrayShape.shape.items_examined -ne 4 -or
    -not $taskArrayShape.shape.items_truncated -or $taskArrayShape.shape.item_shapes.Count -ne 4) {
    throw 'Array item bound failed.'
}
$taskCaseCount++

$taskTypedShape = Get-CachePayloadShape ([Text.Encoding]::UTF8.GetBytes('{"integer":42,"fraction":4.25}')) 'File'
if ($taskTypedShape.format -ne 'json' -or $taskTypedShape.shape.properties[0].shape.type -ne 'integer' -or
    $taskTypedShape.shape.properties[1].shape.type -ne 'number') { throw 'Integer and fractional numeric JSON types were not distinguished.' }
$taskCaseCount++

$taskMalformedShape = Get-CachePayloadShape ([Text.Encoding]::UTF8.GetBytes('{"token":')) 'File'
if ($taskMalformedShape.format -ne 'opaque' -or -not $taskMalformedShape.parse_error_opaque) { throw 'Malformed JSON was not opaque.' }
Assert-CacheShapeNoSecret $taskMalformedShape @('SYNTHETIC_CREDENTIAL_SENTINEL_0001')
$taskCaseCount++

$taskInvalidUtf8Shape = Get-CachePayloadShape ([byte[]](0xFF,0xFE,0x81,0x00)) 'File'
if ($taskInvalidUtf8Shape.format -ne 'opaque' -or $taskInvalidUtf8Shape.text_valid -ne $false) { throw 'Invalid UTF-8 was not opaque.' }
$taskCaseCount++

$taskBinaryJsonText = '{"token":"SYNTHETIC_CREDENTIAL_SENTINEL_0001"}'
$taskBinaryJsonBytes = [Text.Encoding]::UTF8.GetBytes($taskBinaryJsonText + [char]0)
$taskBinaryNulShape = Get-CachePayloadShape $taskBinaryJsonBytes 'Binary'
Assert-CacheShapeNoSecret $taskBinaryNulShape $taskJsonSecrets
if ($taskBinaryNulShape.format -ne 'json' -or $taskBinaryNulShape.text_framing -ne 'utf8_single_final_nul') {
    throw 'One final UTF-8 NUL byte was not accepted as binary JSON framing.'
}
$taskEmbeddedNulBytes = [Text.Encoding]::UTF8.GetBytes('{"token":' + [char]0 + '"SYNTHETIC_CREDENTIAL_SENTINEL_0001"}')
$taskEmbeddedNulShape = Get-CachePayloadShape $taskEmbeddedNulBytes 'Binary'
if ($taskEmbeddedNulShape.format -ne 'opaque' -or $taskEmbeddedNulShape.text_framing -ne 'rejected_nul') {
    throw 'Embedded UTF-8 NUL was not rejected.'
}
$taskCaseCount++

$taskOversizeShape = Get-CachePayloadShape (New-Object byte[] 65537) 'File'
if ($taskOversizeShape.format -ne 'opaque' -or -not $taskOversizeShape.oversize -or
    -not (Test-CachePayloadSizeWithinBound 65536 65536) -or (Test-CachePayloadSizeWithinBound 65537 65536)) {
    throw 'Payload size boundary failed.'
}
$taskCaseCount++

$taskDepthText = '{"a":{"b":{"c":{"d":{"e":{"token":"SYNTHETIC_CREDENTIAL_SENTINEL_0001"}}}}}}'
$taskDepthShape = Get-CachePayloadShape ([Text.Encoding]::UTF8.GetBytes($taskDepthText)) 'File'
Assert-CacheShapeNoSecret $taskDepthShape $taskJsonSecrets
$taskDepthSerialized = ConvertTo-Json -InputObject $taskDepthShape -Depth 32 -Compress
if (-not $taskDepthSerialized.Contains('depth_truncated')) { throw 'JSON depth bound was not recorded.' }
$taskCaseCount++

$taskBuilder = New-Object Text.StringBuilder
[void]$taskBuilder.Append('{')
for ($taskIndex = 0; $taskIndex -lt 70; $taskIndex++) {
    if ($taskIndex -gt 0) { [void]$taskBuilder.Append(',') }
    [void]$taskBuilder.Append(('"field{0}":{0}' -f $taskIndex))
}
[void]$taskBuilder.Append('}')
$taskKeyLimitShape = Get-CachePayloadShape ([Text.Encoding]::UTF8.GetBytes($taskBuilder.ToString())) 'File'
if ($taskKeyLimitShape.shape.properties.Count -ne 64 -or -not $taskKeyLimitShape.shape.properties_truncated -or
    $taskKeyLimitShape.shape.unknown_property_count -ne 6) { throw 'JSON object-key bound failed.' }
$taskCaseCount++

if ((Get-CacheSafeRegistryFieldName 'PlayerPrefsKey_h123456') -cne 'PlayerPrefsKey' -or
    $null -ne (Get-CacheSafeRegistryFieldName 'PlayerPrefsKey_ABCDEF1234567890') -or
    (Get-CacheSafeRegistryFieldName 'token') -cne 'token') { throw 'Registry name masking contract failed.' }
$taskCaseCount++

$taskPolicyRead = Get-CacheRegistryPayloadPolicy 'Binary' 65536 65536
$taskPolicyLarge = Get-CacheRegistryPayloadPolicy 'String' 65537 65536
$taskPolicyScalar = Get-CacheRegistryPayloadPolicy 'DWord' 4 65536
if (-not $taskPolicyRead.read_payload -or $taskPolicyLarge.read_payload -or -not $taskPolicyLarge.oversized -or
    $taskPolicyScalar.read_payload -or -not $taskPolicyScalar.metadata_only) { throw 'Registry type/size policy failed.' }
$taskCaseCount++

$taskReaderCommands = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst]
}, $true))
$taskForbiddenCommands = @('Start-Process','Stop-Process','taskkill.exe','Stop-Service','Start-Service',
    'Import-Certificate','Remove-Certificate','New-NetFirewallRule','Set-NetFirewallRule',
    'Set-ItemProperty','New-ItemProperty','Remove-ItemProperty','Remove-Item')
foreach ($taskCommand in $taskReaderCommands) {
    if ($taskCommand.GetCommandName() -in $taskForbiddenCommands) { throw ('Forbidden side-effect command: ' + $taskCommand.GetCommandName()) }
}
if ($taskText -match 'FromBase64String|ProtectedData|Unprotect\s*\(|Get-ChildItem[^\r\n]*-Recurse|ReadAllBytes|Get-Content') {
    throw 'Forbidden decryption, recursive scan, or unbounded file read source found.'
}
$taskPreviewIf = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.IfStatementAst] -and $node.Extent.Text -match 'if\s*\(\s*\$Mode\s+-eq\s+''Preview'''
}, $true))
if ($taskPreviewIf.Count -ne 1) { throw 'Preview branch was not uniquely identified.' }
$taskPreviewText = $taskPreviewIf[0].Clauses[0].Item2.Extent.Text
if ($taskPreviewText -match 'Add-Type|Get-CimInstance|OpenSubKey|Get-ChildItem|File\]::Open|Set-Acl|New-Item') {
    throw 'Preview branch can access profile/cache data or create output.'
}
$taskRegistryReadAst = Get-CacheShapeFunctionAst 'Get-CacheRegistryValueBytes'
$taskRegistryReadText = $taskRegistryReadAst.Extent.Text
if ($taskRegistryReadText.IndexOf('RegQueryValueExW') -lt 0 -or
    $taskRegistryReadText.IndexOf('Get-CacheRegistryPayloadPolicy') -gt $taskRegistryReadText.IndexOf('New-Object byte[]') -or
    $taskRegistryReadText -match '\.GetValue\(') { throw 'Registry read is not size queried before allocation.' }
$taskFileReadAst = Get-CacheShapeFunctionAst 'Get-CacheTopLevelShape'
$taskFileReadText = $taskFileReadAst.Extent.Text
if ($taskFileReadText -notmatch '\[IO\.File\]::Open\(' -or $taskFileReadText -notmatch '\[IO\.FileShare\]::Read' -or
    $taskFileReadText -notmatch '\$taskFileStream\.Length' -or $taskFileReadText -notmatch 'Assert-CacheNoReparsePath' -or
    $taskFileReadText -notmatch 'ys_mix_prefs\.json' -or $taskFileReadText -notmatch 'ys_pass_prefs\.json' -or
    $taskFileReadText -notmatch "'other-sdk-prefs'") {
    throw 'Candidate file read is not handle bounded, no-write-share, and reparse checked.'
}
$taskRegistryShapeText = (Get-CacheShapeFunctionAst 'Get-CacheRegistryShape').Extent.Text
if ($taskRegistryShapeText -match 'GetSubKeyNames|OpenSubKey\(\$' -or $taskRegistryShapeText -notmatch 'GetValueNames\(' -or
    $taskText -notmatch 'maximum_direct_registry_values = \$taskMaximumDirectRegistryValues' -or
    $taskText -notmatch "GetValueKind\('ProfileImagePath'\)" -or
    $taskText -notmatch '\$taskMaximumDirectRegistryValues = 256') {
    throw 'Registry scope expanded beyond the root key direct values or identity mapping type check changed.'
}
if ($taskText -match 'AetherGazer\.exe.{0,120}\.Kill|\.Kill\s*\(') { throw 'Client termination code found.' }
$taskRegistryMutationNames = @('SetValue','DeleteValue','DeleteSubKey','DeleteSubKeyTree','CreateSubKey')
$taskMemberCalls = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.InvokeMemberExpressionAst]
}, $true))
foreach ($taskMemberCall in $taskMemberCalls) {
    if ($taskMemberCall.Member.Value -in $taskRegistryMutationNames) { throw 'Registry mutation method found.' }
}
$taskCaseCount++

# Native API smoke: read only the public HKLM ProductName payload, never emit its content.
Initialize-CacheNativeInterop
$taskOsKey = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey('SOFTWARE\Microsoft\Windows NT\CurrentVersion', $false)
if ($null -eq $taskOsKey) { throw 'Public OS registry smoke key unavailable.' }
try {
    $taskProductKind = $taskOsKey.GetValueKind('ProductName').ToString()
    $taskProductPayload = Get-CacheRegistryValueBytes $taskOsKey 'ProductName' $taskProductKind 65536
    if (-not $taskProductPayload.Read -or $taskProductPayload.Status -ne 'complete' -or
        -not (Test-CachePayloadSizeWithinBound $taskProductPayload.ByteLength 65536)) {
        throw 'Public OS registry smoke did not pass bounded metadata checks.'
    }
} finally { $taskOsKey.Dispose() }
$taskCaseCount++

$taskSourceHash = (Get-FileHash -LiteralPath $taskSource -Algorithm SHA256).Hash.ToLowerInvariant()
$taskResult = [ordered]@{
    format_version = 1
    test_cases_passed = $taskCaseCount
    synthetic_schema_cases = 12
    ast_read_only_guard_cases = 1
    native_public_os_registry_smoke = $true
    native_value_type = $taskProductKind
    native_value_content_emitted = $false
    tool_source_sha256 = $taskSourceHash
    inspect_mode_invoked = $false
    profile_cache_read = $false
    registry_cache_read = $false
}
$taskQaDirectory = 'D:\ag-local\qa\h05\cache-reference-reader'
if (-not (Test-Path -LiteralPath $taskQaDirectory -PathType Container)) {
    New-Item -ItemType Directory -Path $taskQaDirectory -Force -ErrorAction Stop | Out-Null
}
$taskQaPath = Join-Path $taskQaDirectory ('validation-' + [Guid]::NewGuid().ToString('D') + '.json')
$taskQaJson = ConvertTo-Json -InputObject $taskResult -Depth 16
$taskQaStream = [IO.File]::Open($taskQaPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
try {
    $taskQaWriter = New-Object IO.StreamWriter($taskQaStream, (New-Object Text.UTF8Encoding($false)))
    try { $taskQaWriter.Write($taskQaJson); $taskQaWriter.Flush() }
    finally { $taskQaWriter.Dispose() }
} finally { $taskQaStream.Dispose() }
Write-Output ('Passed ' + $taskCaseCount + ' SDK cache shape synthetic, AST, and public-registry smoke cases; Inspect was not invoked.')
