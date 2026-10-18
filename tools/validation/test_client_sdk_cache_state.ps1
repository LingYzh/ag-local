$ErrorActionPreference = 'Stop'
$taskTestLabRoot = 'D:\ag-local'
$taskToolPath = Join-Path $taskTestLabRoot 'tools\lab\inspect-client-sdk-cache-state.ps1'
$taskFrozenPath = Join-Path $taskTestLabRoot 'tools\lab\initialize-client-sdk-cache.ps1'
$taskFrozenSHA256 = 'b4235180eb50ace9ee9c359a9cacb5119b1978cff29cef2936c24b230e8d111e'
$script:taskTestCount = 0

function Assert-TestTrue {
    param([bool]$Condition, [string]$Name)
    $script:taskTestCount++
    if (-not $Condition) { throw ('FAIL: ' + $Name) }
}

function Assert-TestEqual {
    param([object]$Actual, [object]$Expected, [string]$Name)
    $script:taskTestCount++
    if ($null -eq $Actual -and $null -eq $Expected) { return }
    if ($null -eq $Actual -or $null -eq $Expected -or [string]$Actual -cne [string]$Expected) {
        throw ('FAIL: ' + $Name)
    }
}

function Get-TestParsedAst {
    param([string]$Path)
    $taskTokens = $null
    $taskErrors = $null
    $taskAst = [System.Management.Automation.Language.Parser]::ParseFile($Path, [ref]$taskTokens, [ref]$taskErrors)
    if ($taskErrors.Count -gt 0) { throw ('Parse failed for ' + [IO.Path]::GetFileName($Path)) }
    return $taskAst
}

function Get-TestSHA256 {
    param([byte[]]$Bytes)
    $taskAlgorithm = [Security.Cryptography.SHA256]::Create()
    try {
        $taskDigest = $taskAlgorithm.ComputeHash($Bytes)
        return ([BitConverter]::ToString($taskDigest).Replace('-', '').ToLowerInvariant())
    } finally {
        $taskAlgorithm.Dispose()
    }
}

function Get-TestFunctionNodes {
    param([System.Management.Automation.Language.ScriptBlockAst]$Ast)
    return @($Ast.EndBlock.Statements | Where-Object { $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] })
}

function New-TestFunctionImportBlock {
    param([System.Management.Automation.Language.ScriptBlockAst]$Ast, [string[]]$Names)
    $taskNodes = Get-TestFunctionNodes $Ast
    $taskParts = New-Object 'System.Collections.Generic.List[string]'
    foreach ($taskName in $Names) {
        $taskMatches = @($taskNodes | Where-Object { $_.Name -ceq $taskName })
        if ($taskMatches.Count -ne 1) { throw ('Required pure function was not found: ' + $taskName) }
        $taskParts.Add($taskMatches[0].Extent.Text)
    }
    return [ScriptBlock]::Create([string]::Join("`r`n", $taskParts.ToArray()))
}

function New-TestUtf8Bytes {
    param([string]$Text, [bool]$Bom = $false)
    $taskEncoding = New-Object Text.UTF8Encoding($Bom, $true)
    $taskBytes = $taskEncoding.GetBytes($Text)
    if ($Bom) { $taskBytes = [byte[]]($taskEncoding.GetPreamble() + $taskBytes) }
    return ,$taskBytes
}

function New-TestCacheText {
    param([object]$Root)
    return (ConvertTo-Json -InputObject $Root -Compress -Depth 20)
}

function New-TestAccountText {
    param([object[]]$Rows)
    return (ConvertTo-Json -InputObject ([object[]]$Rows) -Compress -Depth 20)
}

function Get-TestSummary {
    param([string]$Text, [object]$Seed, [string]$OriginalHash = '')
    $taskBytes = New-TestUtf8Bytes $Text
    return Get-CacheStateBytesSummary 'read' $true ([long]$taskBytes.Length) $taskBytes $Seed $OriginalHash
}

function Get-TestField {
    param([object]$Object, [string]$Name)
    return $Object[$Name]
}

function Assert-TestNoValuesExported {
    param([object]$Summary, [string[]]$ForbiddenValues, [string]$Name)
    $taskJson = ConvertTo-Json -InputObject $Summary -Compress -Depth 20
    foreach ($taskValue in $ForbiddenValues) {
        if ($taskValue.Length -gt 0 -and $taskJson.Contains($taskValue)) { throw ('FAIL: ' + $Name) }
    }
    $script:taskTestCount++
}

$taskToolBytes = [IO.File]::ReadAllBytes($taskToolPath)
$taskToolIsAscii = $true
foreach ($taskByte in $taskToolBytes) { if ($taskByte -gt 127) { $taskToolIsAscii = $false; break } }
Assert-TestTrue $taskToolIsAscii 'tool source is ASCII'
$taskToolAst = Get-TestParsedAst $taskToolPath
$taskFrozenBytes = [IO.File]::ReadAllBytes($taskFrozenPath)
$taskFrozenHash = Get-TestSHA256 $taskFrozenBytes
if ($taskFrozenHash -cne $taskFrozenSHA256) { throw 'Frozen initializer hash mismatch.' }
$taskFrozenAst = Get-TestParsedAst $taskFrozenPath

$taskFunctions = Get-TestFunctionNodes $taskFrozenAst
$taskDefinitionNames = @($taskFunctions | ForEach-Object { $_.Name })
Assert-TestEqual $taskFunctions.Count 29 'frozen helper definition count'
$taskAllowedFrozen = @('Get-TaskBytesSha256','ConvertFrom-TaskUtf8Bytes','Test-TaskJsonHasDuplicateKeys','ConvertFrom-TaskJsonStrict',
    'Test-TaskIntegerValue','Test-TaskExactObjectFields')
. (New-TestFunctionImportBlock $taskFrozenAst $taskAllowedFrozen)

$taskPureNames = @(
    'Get-CacheStateJsonType','Get-CacheStateObjectFields','Get-CacheStateShapeMetrics',
    'Get-CacheStateFieldSummary','Get-CacheStateTokenSummary','Get-CacheStateUnknownTypeCounts',
    'Get-CacheStateRowSummary','Get-CacheStateAccountSummary','Get-CacheStateSummaryFromText',
    'Get-CacheStateBytesSummary','Test-CacheStateKnownType','Test-CacheStateSummaryReport'
)
. (New-TestFunctionImportBlock $taskToolAst $taskPureNames)
$script:taskCacheStateFrozenSHA256 = $taskFrozenSHA256

$taskSeed = [pscustomobject]@{
    sdk_token = 'seed-token-synthetic-001'
    phone = '15550000001'
    password = 'synthetic-password-01'
}
$taskRow = [ordered]@{
    areaCode = 86
    phone = $taskSeed.phone
    password = $taskSeed.password
    lastLoginTime = 1700000000000
    token = $taskSeed.sdk_token
    isTimeout = $false
}
$taskAccountText = New-TestAccountText ([object[]]@($taskRow))
$taskNormalRoot = [ordered]@{
    YS_SDK_TOKEN_KEY = $taskSeed.sdk_token
    YS_SDK_ACCOUNT = $taskAccountText
}
$taskNormalText = New-TestCacheText $taskNormalRoot
$taskNormalBytes = New-TestUtf8Bytes $taskNormalText
$taskNormalHash = Get-TaskBytesSha256 $taskNormalBytes
$taskSummary = Get-CacheStateBytesSummary 'read' $true ([long]$taskNormalBytes.Length) $taskNormalBytes $taskSeed $taskNormalHash
Assert-TestEqual $taskSummary.classification 'parseable_sdk_prefs' 'unchanged SDK cache classification'
Assert-TestEqual $taskSummary.hash_matches_original_owned_receipt $true 'unchanged cache receipt hash match'
Assert-TestEqual $taskSummary.token.matches_seed $true 'unchanged token seed match'
Assert-TestEqual $taskSummary.account.array_count 1 'unchanged account row count'
Assert-TestEqual $taskSummary.account.rows[0].phone_matches_seed $true 'unchanged account phone match'
Assert-TestNoValuesExported $taskSummary @($taskSeed.sdk_token,$taskSeed.phone,$taskSeed.password) 'credential values are not exported'

$taskClearRoot = [ordered]@{ YS_SDK_TOKEN_KEY = ''; YS_SDK_ACCOUNT = '[]' }
$taskClearSummary = Get-TestSummary (New-TestCacheText $taskClearRoot) $taskSeed
Assert-TestEqual $taskClearSummary.classification 'parseable_sdk_prefs' 'ClearData empty state remains parseable'
Assert-TestEqual $taskClearSummary.token.is_empty $true 'ClearData token empty flag'
Assert-TestEqual $taskClearSummary.token.foreign_nonempty $false 'ClearData token is not foreign'
Assert-TestEqual $taskClearSummary.account.array_count 0 'ClearData empty account array'

$taskExtendedRow = [ordered]@{
    areaCode = 86
    phone = $taskSeed.phone
    password = $taskSeed.password
    lastLoginTime = 1700000000000
    token = $taskSeed.sdk_token
    isTimeout = $false
    sdkAddedLabel = 'synthetic-unknown-value'
    sdkAddedCount = 4
}
$taskExtendedRoot = [ordered]@{
    YS_SDK_TOKEN_KEY = $taskSeed.sdk_token
    YS_SDK_ACCOUNT = (New-TestAccountText ([object[]]@($taskExtendedRow)))
    sdkRootAddedName = 'synthetic-root-value'
}
$taskExtendedSummary = Get-TestSummary (New-TestCacheText $taskExtendedRoot) $taskSeed
Assert-TestEqual $taskExtendedSummary.classification 'parseable_sdk_prefs' 'SDK-added fields stay parseable'
Assert-TestEqual $taskExtendedSummary.unknown_root_key_count 1 'unknown root keys are counted only'
Assert-TestEqual $taskExtendedSummary.account.rows[0].unknown_field_count 2 'SDK-added row fields counted'
Assert-TestEqual $taskExtendedSummary.account.rows[0].unknown_field_type_counts.string 1 'unknown string type count'
Assert-TestEqual $taskExtendedSummary.account.rows[0].unknown_field_type_counts.number 1 'unknown number type count'
Assert-TestNoValuesExported $taskExtendedSummary @('sdkRootAddedName','sdkAddedLabel','sdkAddedCount','synthetic-root-value','synthetic-unknown-value') 'unknown names and values are not exported'

$taskForeignRow = [ordered]@{
    areaCode = 86
    phone = '15550000099'
    password = 'foreign-password-value'
    lastLoginTime = 1700000000000
    token = 'foreign-account-token-value'
    isTimeout = $false
}
$taskForeignRoot = [ordered]@{
    YS_SDK_TOKEN_KEY = 'foreign-root-token-value'
    YS_SDK_ACCOUNT = (New-TestAccountText ([object[]]@($taskForeignRow)))
}
$taskForeignSummary = Get-TestSummary (New-TestCacheText $taskForeignRoot) $taskSeed
Assert-TestEqual $taskForeignSummary.token.matches_seed $false 'foreign token seed match flag'
Assert-TestEqual $taskForeignSummary.token.foreign_nonempty $true 'foreign nonempty token flag'
Assert-TestEqual $taskForeignSummary.account.rows[0].phone_matches_seed $false 'foreign phone seed match flag'
Assert-TestEqual $taskForeignSummary.account.rows[0].password_matches_seed $false 'foreign password seed match flag'
Assert-TestEqual $taskForeignSummary.account.rows[0].token_matches_seed $false 'foreign account token seed match flag'
Assert-TestNoValuesExported $taskForeignSummary @('foreign-root-token-value','15550000099','foreign-password-value','foreign-account-token-value') 'foreign values are not exported'

$taskWrongTypeRoot = [ordered]@{ YS_SDK_TOKEN_KEY = 7; YS_SDK_ACCOUNT = '[]' }
$taskWrongTypeSummary = Get-TestSummary (New-TestCacheText $taskWrongTypeRoot) $taskSeed
Assert-TestEqual $taskWrongTypeSummary.classification 'wrong_types' 'wrong root value types'
Assert-TestEqual $taskWrongTypeSummary.token.type 'number' 'wrong token type summary'

$taskInvalidUtf8 = [byte[]]@(195,40)
$taskInvalidUtf8Summary = Get-CacheStateBytesSummary 'read' $true ([long]$taskInvalidUtf8.Length) $taskInvalidUtf8 $taskSeed ''
Assert-TestEqual $taskInvalidUtf8Summary.classification 'invalid_utf8' 'malformed UTF-8 classification'

$taskDuplicateText = '{"YS_SDK_TOKEN_KEY":"one","YS_SDK_TOKEN_KEY":"two","YS_SDK_ACCOUNT":"[]"}'
$taskDuplicateSummary = Get-TestSummary $taskDuplicateText $taskSeed
Assert-TestEqual $taskDuplicateSummary.classification 'invalid_json_or_duplicate_keys' 'duplicate root key rejection'

$taskMalformedAccountRoot = [ordered]@{ YS_SDK_TOKEN_KEY = $taskSeed.sdk_token; YS_SDK_ACCOUNT = '[{"account":]' }
$taskMalformedAccountSummary = Get-TestSummary (New-TestCacheText $taskMalformedAccountRoot) $taskSeed
Assert-TestEqual $taskMalformedAccountSummary.classification 'invalid_account_json' 'malformed embedded account JSON'

$taskManyRows = New-Object 'System.Collections.Generic.List[object]'
for ($taskIndex = 0; $taskIndex -lt 65; $taskIndex++) { $taskManyRows.Add([ordered]@{ areaCode = 86 }) }
$taskOverRowsRoot = [ordered]@{ YS_SDK_TOKEN_KEY = $taskSeed.sdk_token; YS_SDK_ACCOUNT = (New-TestAccountText $taskManyRows.ToArray()) }
$taskOverRowsSummary = Get-TestSummary (New-TestCacheText $taskOverRowsRoot) $taskSeed
Assert-TestEqual $taskOverRowsSummary.classification 'account_overbound' 'account row bound'
Assert-TestEqual $taskOverRowsSummary.account.row_count_capped $true 'row count is capped'

$taskDeepAccount = '[{"areaCode":86,"deep":{"a":{"b":{"c":{"d":{"e":{"f":1}}}}}}}]'
$taskDeepRoot = [ordered]@{ YS_SDK_TOKEN_KEY = $taskSeed.sdk_token; YS_SDK_ACCOUNT = $taskDeepAccount }
$taskDeepSummary = Get-TestSummary (New-TestCacheText $taskDeepRoot) $taskSeed
Assert-TestEqual $taskDeepSummary.classification 'account_overbound' 'account depth bound'
Assert-TestEqual $taskDeepSummary.account.classification 'overbound_shape' 'account depth enum'

$taskManyNodes = [ordered]@{ areaCode = 86; sdkArray = [object[]](1..260) }
$taskManyNodesRoot = [ordered]@{ YS_SDK_TOKEN_KEY = $taskSeed.sdk_token; YS_SDK_ACCOUNT = (New-TestAccountText ([object[]]@($taskManyNodes))) }
$taskManyNodesSummary = Get-TestSummary (New-TestCacheText $taskManyNodesRoot) $taskSeed
Assert-TestEqual $taskManyNodesSummary.classification 'account_overbound' 'account node bound'
Assert-TestEqual $taskManyNodesSummary.account.classification 'overbound_shape' 'account node enum'

$taskMalformedRootSummary = Get-TestSummary '{"YS_SDK_TOKEN_KEY":' $taskSeed
Assert-TestEqual $taskMalformedRootSummary.classification 'invalid_json_or_duplicate_keys' 'malformed root JSON'

$taskMissingSummary = Get-CacheStateBytesSummary 'missing' $false 0 $null $taskSeed ''
Assert-TestEqual $taskMissingSummary.classification 'missing' 'missing cache pure bytes classification'
Assert-TestEqual $taskMissingSummary.present $false 'missing cache presence flag'

$taskEmptyBytes = New-Object byte[] 0
$taskEmptySummary = Get-CacheStateBytesSummary 'read' $true 0 $taskEmptyBytes $taskSeed ''
Assert-TestEqual $taskEmptySummary.classification 'empty' 'empty cache classification'

$taskOversizedSummary = Get-CacheStateBytesSummary 'oversized' $true 65537 $null $taskSeed ''
Assert-TestEqual $taskOversizedSummary.classification 'oversized' 'cache byte bound'

$taskWrongAccountRoot = [ordered]@{ YS_SDK_TOKEN_KEY = $taskSeed.sdk_token; YS_SDK_ACCOUNT = 1 }
$taskWrongAccountSummary = Get-TestSummary (New-TestCacheText $taskWrongAccountRoot) $taskSeed
Assert-TestEqual $taskWrongAccountSummary.classification 'wrong_types' 'wrong account preference type'
Assert-TestEqual $taskWrongAccountSummary.account.classification 'wrong_type' 'wrong account type enum'

$taskNonObjectAccountRoot = [ordered]@{ YS_SDK_TOKEN_KEY = $taskSeed.sdk_token; YS_SDK_ACCOUNT = '[1,false,"x"]' }
$taskNonObjectAccountSummary = Get-TestSummary (New-TestCacheText $taskNonObjectAccountRoot) $taskSeed
Assert-TestEqual $taskNonObjectAccountSummary.classification 'invalid_account_rows' 'non-object account rows'
Assert-TestEqual $taskNonObjectAccountSummary.account.nonobject_row_count 3 'non-object row count'

$taskBomBytes = New-TestUtf8Bytes $taskNormalText $true
$taskBomSummary = Get-CacheStateBytesSummary 'read' $true ([long]$taskBomBytes.Length) $taskBomBytes $taskSeed ''
Assert-TestEqual $taskBomSummary.utf8_bom $true 'SDK cache UTF-8 BOM flag'
Assert-TestEqual $taskBomSummary.classification 'parseable_sdk_prefs' 'SDK cache BOM accepted'

$task64Rows = New-Object 'System.Collections.Generic.List[object]'
for ($taskIndex = 0; $taskIndex -lt 64; $taskIndex++) {
    $task64Rows.Add([ordered]@{ areaCode = 86 })
}
$task64Root = [ordered]@{
    YS_SDK_TOKEN_KEY = $taskSeed.sdk_token
    YS_SDK_ACCOUNT = (New-TestAccountText $task64Rows.ToArray())
}
$task64Text = New-TestCacheText $task64Root
$task64Bytes = New-TestUtf8Bytes $task64Text
$task64Hash = Get-TaskBytesSha256 $task64Bytes
$task64Cache = Get-CacheStateBytesSummary 'read' $true ([long]$task64Bytes.Length) $task64Bytes $taskSeed $task64Hash
$task64SeedSHA = 'b' * 64
$task64ToolSHA = 'c' * 64
$task64ReceiptSHA = 'd' * 64
$task64State = [ordered]@{
    format_version = 1
    mode = 'Inspect'
    cache_semantics = 'observed-private-state-only'
    sdk_acceptance_confirmed = $false
    actual_identity_verified = $true
    clone_closed_before = $true
    clone_closed_after = $true
    seed_source_pinned = $true
    seed_sha256 = $task64SeedSHA
    seed_id = '00000000-0000-4000-8000-000000000064'
    initializer_sha256 = $taskFrozenSHA256
    wrapper_sha256 = $task64ToolSHA
    ownership_receipt_sha256 = $task64ReceiptSHA
    cache = $task64Cache
}
$task64ReportText = ConvertTo-Json -InputObject $task64State -Compress -Depth 20
$task64ReportByteCount = (New-TestUtf8Bytes $task64ReportText).Length
Assert-TestTrue ($task64ReportByteCount -le 262144) '64-row state report fits parent read bound'
Assert-TestEqual $task64Cache.account.array_count 64 '64-row summary count'
Assert-TestEqual $task64Cache.account.rows.Count 64 '64-row summary rows'
Assert-TestTrue (Test-CacheStateSummaryReport $task64State $task64SeedSHA $task64State.seed_id $task64ToolSHA $task64ReceiptSHA) '64-row report passes safe report validator'
$taskInvalid64State = ConvertFrom-Json -InputObject $task64ReportText
$taskInvalid64State.cache.account.rows[0].fields.areaCode.string_length_capped = 130
Assert-TestEqual (Test-CacheStateSummaryReport $taskInvalid64State $task64SeedSHA $task64State.seed_id $task64ToolSHA $task64ReceiptSHA) $false 'report validator rejects overbound field length'

$taskToolFunctionNames = @((Get-TestFunctionNodes $taskToolAst) | ForEach-Object { $_.Name })
$taskFrozenFunctionNames = @((Get-TestFunctionNodes $taskFrozenAst) | ForEach-Object { $_.Name })
$taskAllFunctionNames = @($taskToolFunctionNames + $taskFrozenFunctionNames)
$taskCommandAsts = @($taskToolAst.FindAll({ param($Node) $Node -is [System.Management.Automation.Language.CommandAst] }, $true))
foreach ($taskCommandAst in $taskCommandAsts) {
    $taskCommandName = $taskCommandAst.GetCommandName()
    if ($taskCommandName -match '^(Get|Test|Assert|Read|Write|Set|Remove|Convert|New|Import|Invoke)-((CacheState)|(Task))[A-Za-z0-9-]+$') {
        Assert-TestTrue ($taskAllFunctionNames -ccontains $taskCommandName) ('defined helper ' + $taskCommandName)
    }
}
$taskForbiddenCommands = @('Remove-Item','Set-Item','Set-ItemProperty','New-ItemProperty','Remove-ItemProperty',
    'Set-Content','Add-Content','Clear-Content','Copy-Item','Move-Item','Start-Process','Stop-Process',
    'Start-Service','Stop-Service','Restart-Service','Invoke-Expression')
foreach ($taskCommandAst in $taskCommandAsts) {
    if ($taskForbiddenCommands -ccontains $taskCommandAst.GetCommandName()) {
        throw ('Forbidden mutating or dynamic command in inspector: ' + $taskCommandAst.GetCommandName())
    }
}
$taskNewItemCalls = @($taskCommandAsts | Where-Object { $_.GetCommandName() -ceq 'New-Item' })
Assert-TestEqual $taskNewItemCalls.Count 2 'run and temp directory creation count'
foreach ($taskNewItemCall in $taskNewItemCalls) {
    $taskContainingFunction = $taskToolAst.FindAll({
        param($Node)
        $Node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
            $Node.Extent.StartOffset -le $taskNewItemCall.Extent.StartOffset -and
            $Node.Extent.EndOffset -ge $taskNewItemCall.Extent.EndOffset
    }, $true) | Select-Object -First 1
    Assert-TestEqual $taskContainingFunction.Name 'Invoke-CacheStateParent' 'directory creation stays in parent run path'
}
$taskWriteCalls = @($taskCommandAsts | Where-Object { $_.GetCommandName() -ceq 'Write-TaskJsonCreateNew' })
Assert-TestEqual $taskWriteCalls.Count 2 'only state and helper status report writers are called directly'
foreach ($taskWriteCall in $taskWriteCalls) {
    if ($taskWriteCall.Extent.Text -match '\$taskExpectedCachePath|\$taskOwnershipPath') {
        throw 'Report writer must never target SDK cache or ownership paths.'
    }
}
$taskSourceText = (New-Object Text.ASCIIEncoding).GetString($taskToolBytes)
Assert-TestTrue ($taskSourceText -notmatch '(?im)\b(Mode\s+-eq\s+''Apply''|Mode\s+-eq\s+''Remove''|Remove-Item\s+-LiteralPath\s+\$taskExpectedCachePath|Write-TaskJsonCreateNew\s+\$taskExpectedCachePath)') 'no restore or prefs write path'

Write-Output ('PASS: ' + $script:taskTestCount + ' SDK cache state assertions')
