[CmdletBinding()]
param(
    [ValidateSet('Preview','Inspect')][string]$Mode = 'Preview',
    [switch]$Child,
    [string]$RunId,
    [string]$SeedSHA,
    [string]$ToolSHA
)

$ErrorActionPreference = 'Stop'
$taskCacheStateSelf = 'D:\ag-local\tools\lab\inspect-client-sdk-cache-state.ps1'
$taskCacheStateFrozenPath = 'D:\ag-local\tools\lab\initialize-client-sdk-cache.ps1'
$taskCacheStateFrozenSHA256 = 'b4235180eb50ace9ee9c359a9cacb5119b1978cff29cef2936c24b230e8d111e'
$taskCacheStateMaximumBytes = 65536
$taskCacheStateRun = $null
$taskCacheStateStage = 'source_contract'

function Get-CacheStateSHA256 {
    param([byte[]]$Bytes)
    $taskAlgorithm = [Security.Cryptography.SHA256]::Create()
    try {
        $taskDigest = $taskAlgorithm.ComputeHash($Bytes)
        return ([BitConverter]::ToString($taskDigest).Replace('-', '').ToLowerInvariant())
    } finally {
        $taskAlgorithm.Dispose()
    }
}

function Assert-CacheStatePlainPath {
    param([string]$Path, [switch]$AllowMissingLeaf)
    $taskFullPath = [IO.Path]::GetFullPath($Path)
    if (-not [string]::Equals($taskFullPath, $Path, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Path is not canonical.'
    }
    if (-not (Test-Path -LiteralPath $taskFullPath)) {
        if (-not $AllowMissingLeaf) { throw 'Required path is missing.' }
        $taskParentPath = [IO.Path]::GetDirectoryName($taskFullPath)
        if (-not (Test-Path -LiteralPath $taskParentPath -PathType Container)) { throw 'Required parent path is missing.' }
        $taskItem = Get-Item -LiteralPath $taskParentPath -Force -ErrorAction Stop
    } else {
        $taskItem = Get-Item -LiteralPath $taskFullPath -Force -ErrorAction Stop
    }
    while ($null -ne $taskItem) {
        if (($taskItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw 'Reparse path refused.'
        }
        if ($taskItem -is [IO.FileInfo]) { $taskItem = $taskItem.Directory }
        else { $taskItem = $taskItem.Parent }
    }
}

function Read-CacheStateSourceBytes {
    param([string]$Path, [long]$MaximumBytes)
    Assert-CacheStatePlainPath $Path
    $taskStream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        $taskLength = [long]$taskStream.Length
        if ($taskLength -lt 1 -or $taskLength -gt $MaximumBytes) { throw 'Source exceeds the bounded read contract.' }
        $taskBytes = New-Object byte[] ([int]$taskLength)
        $taskOffset = 0
        while ($taskOffset -lt $taskBytes.Length) {
            $taskRead = $taskStream.Read($taskBytes, $taskOffset, $taskBytes.Length - $taskOffset)
            if ($taskRead -le 0) { throw 'Source was truncated during read.' }
            $taskOffset += $taskRead
        }
        if ($taskStream.Position -ne $taskLength -or $taskStream.Length -ne $taskLength -or $taskStream.ReadByte() -ne -1) {
            throw 'Source changed during bounded read.'
        }
        Assert-CacheStatePlainPath $Path
        return ,$taskBytes
    } finally {
        $taskStream.Dispose()
    }
}

function Import-CacheStateFrozenDefinitions {
    param([string]$Path, [string]$ExpectedSHA256)
    $taskSourceBytes = Read-CacheStateSourceBytes $Path 1048576
    if ((Get-CacheStateSHA256 $taskSourceBytes) -cne $ExpectedSHA256) {
        throw 'Frozen initializer hash does not match the pinned source.'
    }
    foreach ($taskByte in $taskSourceBytes) {
        if ($taskByte -gt 127) { throw 'Frozen initializer is not ASCII.' }
    }
    $taskAscii = New-Object Text.ASCIIEncoding
    $taskSourceText = $taskAscii.GetString($taskSourceBytes)
    $taskTokens = $null
    $taskErrors = $null
    $taskAst = [System.Management.Automation.Language.Parser]::ParseInput($taskSourceText, [ref]$taskTokens, [ref]$taskErrors)
    if ($taskErrors.Count -ne 0 -or $null -eq $taskAst.EndBlock) { throw 'Frozen initializer parse contract failed.' }

    $taskAssignments = New-Object 'System.Collections.Generic.List[object]'
    $taskFunctions = New-Object 'System.Collections.Generic.List[object]'
    $taskSeenFunction = $false
    foreach ($taskStatement in $taskAst.EndBlock.Statements) {
        if ($taskStatement -is [System.Management.Automation.Language.FunctionDefinitionAst]) {
            $taskSeenFunction = $true
            $taskFunctions.Add($taskStatement)
        } elseif (-not $taskSeenFunction) {
            if ($taskStatement -isnot [System.Management.Automation.Language.AssignmentStatementAst]) {
                throw 'Frozen initializer contains a pre-function action.'
            }
            $taskAssignments.Add($taskStatement)
        }
    }
    if ($taskAssignments.Count -ne 17 -or $taskFunctions.Count -ne 29) {
        throw 'Frozen initializer AST shape does not match the audited definition set.'
    }
    $taskRequiredFunctions = @(
        'Assert-TaskPlainPath','Test-TaskRunId','Test-TaskIdentityName','Test-TaskPathRole',
        'Assert-TaskIdentityProfile','Test-TaskIntegerValue','Test-TaskExactObjectFields',
        'Get-TaskObjectField','Assert-TaskSeedObject','Test-TaskJsonHasDuplicateKeys',
        'ConvertFrom-TaskJsonStrict','Assert-TaskCachePayload','Remove-TaskInheritedPsModulePath',
        'Set-TaskHelperEnvironment','Test-TaskRunEnvironment','Get-TaskFailureMetadata',
        'Get-TaskBytesSha256','Read-TaskBoundedBytes','ConvertFrom-TaskUtf8Bytes','Read-TaskSeed',
        'New-TaskCacheBytes','Write-TaskJsonCreateNew','Write-TaskFailure','Assert-TaskCloneClosed',
        'Get-TaskOwner','Get-TaskActualProfileState','Get-TaskToolHash','Get-TaskOwnershipReceipt',
        'Assert-TaskOwnedCacheUnchanged'
    )
    $taskActualFunctions = @($taskFunctions | ForEach-Object { $_.Name })
    foreach ($taskRequiredFunction in $taskRequiredFunctions) {
        if (-not ($taskActualFunctions -ccontains $taskRequiredFunction)) {
            throw 'Frozen initializer is missing an audited helper definition.'
        }
    }
    foreach ($taskFunction in $taskFunctions) {
        if (@($taskActualFunctions | Where-Object { $_ -ceq $taskFunction.Name }).Count -ne 1) {
            throw 'Frozen initializer contains duplicate helper definitions.'
        }
    }
    $taskImportParts = New-Object 'System.Collections.Generic.List[string]'
    foreach ($taskAssignment in $taskAssignments) { $taskImportParts.Add($taskAssignment.Extent.Text) }
    foreach ($taskFunction in $taskFunctions) { $taskImportParts.Add($taskFunction.Extent.Text) }
    $taskImportText = [string]::Join("`r`n", $taskImportParts.ToArray())
    return [ScriptBlock]::Create($taskImportText)
}

function Get-CacheStateJsonType {
    param([object]$Value)
    if ($null -eq $Value) { return 'null' }
    if ($Value -is [string]) { return 'string' }
    if ($Value -is [bool]) { return 'boolean' }
    if ($Value -is [byte] -or $Value -is [sbyte] -or $Value -is [int16] -or $Value -is [uint16] -or
        $Value -is [int32] -or $Value -is [uint32] -or $Value -is [int64] -or $Value -is [uint64] -or
        $Value -is [single] -or $Value -is [double] -or $Value -is [decimal]) { return 'number' }
    if ($Value -is [System.Array] -or ($Value -is [System.Collections.IList] -and $Value -isnot [string])) { return 'array' }
    if ($Value -is [System.Collections.IDictionary] -or $Value -is [Management.Automation.PSCustomObject]) { return 'object' }
    return 'other'
}

function Get-CacheStateObjectFields {
    param([object]$Value)
    $taskFields = New-Object 'System.Collections.Generic.List[object]'
    if ($Value -is [System.Collections.IDictionary]) {
        foreach ($taskKey in $Value.Keys) {
            $taskFields.Add([pscustomobject]@{ name = [string]$taskKey; value = $Value[$taskKey] })
        }
    } elseif ($Value -is [Management.Automation.PSCustomObject]) {
        foreach ($taskProperty in $Value.PSObject.Properties) {
            $taskFields.Add([pscustomobject]@{ name = [string]$taskProperty.Name; value = $taskProperty.Value })
        }
    }
    return $taskFields.ToArray()
}

function Get-CacheStateShapeMetrics {
    param([object]$Value, [int]$MaximumDepth = 6, [int]$MaximumNodes = 256)
    $taskStack = New-Object 'System.Collections.Generic.Stack[object]'
    $taskStack.Push([pscustomobject]@{ value = $Value; depth = 0 })
    $taskNodeCount = 0
    $taskDepthExceeded = $false
    $taskNodesExceeded = $false
    while ($taskStack.Count -gt 0) {
        $taskFrame = $taskStack.Pop()
        $taskNodeCount++
        if ($taskNodeCount -gt $MaximumNodes) { $taskNodesExceeded = $true; break }
        if ([int]$taskFrame.depth -gt $MaximumDepth) { $taskDepthExceeded = $true; break }
        $taskFrameValue = $taskFrame.value
        if ($null -eq $taskFrameValue) { continue }
        if ($taskFrameValue -is [System.Array] -or ($taskFrameValue -is [System.Collections.IList] -and $taskFrameValue -isnot [string])) {
            foreach ($taskElement in $taskFrameValue) {
                $taskStack.Push([pscustomobject]@{ value = $taskElement; depth = ([int]$taskFrame.depth + 1) })
            }
        } elseif ($taskFrameValue -is [System.Collections.IDictionary] -or $taskFrameValue -is [Management.Automation.PSCustomObject]) {
            foreach ($taskField in (Get-CacheStateObjectFields $taskFrameValue)) {
                $taskStack.Push([pscustomobject]@{ value = $taskField.value; depth = ([int]$taskFrame.depth + 1) })
            }
        }
    }
    return [pscustomobject]@{
        node_count = $taskNodeCount
        depth_exceeded = $taskDepthExceeded
        nodes_exceeded = $taskNodesExceeded
    }
}

function Get-CacheStateFieldSummary {
    param([bool]$Present, [object]$Value, [string]$SeedValue, [bool]$CompareSeed)
    if (-not $Present) {
        return [ordered]@{
            present = $false
            type = 'missing'
            string_length_capped = $null
            string_length_was_capped = $false
            is_empty = $null
            matches_seed = $(if ($CompareSeed) { $false } else { $null })
        }
    }
    $taskType = Get-CacheStateJsonType $Value
    $taskLength = $null
    $taskLengthCapped = $false
    $taskEmpty = $null
    $taskMatches = $null
    if ($Value -is [string]) {
        $taskLengthCapped = ($Value.Length -gt 129)
        $taskLength = [Math]::Min($Value.Length, 129)
        $taskEmpty = ($Value.Length -eq 0)
        if ($CompareSeed) { $taskMatches = [string]::Equals($Value, $SeedValue, [StringComparison]::Ordinal) }
    } elseif ($CompareSeed) {
        $taskMatches = $false
    }
    return [ordered]@{
        present = $true
        type = $taskType
        string_length_capped = $taskLength
        string_length_was_capped = $taskLengthCapped
        is_empty = $taskEmpty
        matches_seed = $taskMatches
    }
}

function Get-CacheStateTokenSummary {
    param([bool]$Present, [object]$Value, [object]$Seed)
    $taskFieldSummary = Get-CacheStateFieldSummary $Present $Value ([string]$Seed.sdk_token) $true
    $taskForeignNonempty = $false
    if ($Present -and $Value -is [string] -and $Value.Length -gt 0 -and
        -not [string]::Equals($Value, [string]$Seed.sdk_token, [StringComparison]::Ordinal)) {
        $taskForeignNonempty = $true
    }
    return [ordered]@{
        present = $taskFieldSummary.present
        type = $taskFieldSummary.type
        string_length_capped = $taskFieldSummary.string_length_capped
        string_length_was_capped = $taskFieldSummary.string_length_was_capped
        is_empty = $taskFieldSummary.is_empty
        matches_seed = $taskFieldSummary.matches_seed
        foreign_nonempty = $taskForeignNonempty
    }
}

function Get-CacheStateUnknownTypeCounts {
    param([object[]]$Fields, [string[]]$RecognizedNames)
    $taskCounts = [ordered]@{ string = 0; boolean = 0; number = 0; null = 0; array = 0; object = 0; other = 0 }
    $taskUnknownCount = 0
    foreach ($taskField in $Fields) {
        if ($RecognizedNames -ccontains [string]$taskField.name) { continue }
        $taskUnknownCount++
        $taskType = Get-CacheStateJsonType $taskField.value
        if ($taskCounts.Contains($taskType)) { $taskCounts[$taskType]++ }
        else { $taskCounts.other++ }
    }
    return [pscustomobject]@{ count = $taskUnknownCount; type_counts = $taskCounts }
}

function Get-CacheStateRowSummary {
    param([object]$Row, [object]$Seed)
    $taskRecognized = @('areaCode','phone','password','lastLoginTime','token','isTimeout')
    $taskFields = @(Get-CacheStateObjectFields $Row)
    $taskIsObject = (Get-CacheStateJsonType $Row) -eq 'object'
    $taskFieldMap = New-Object 'System.Collections.Generic.Dictionary[string,object]' ([StringComparer]::Ordinal)
    foreach ($taskField in $taskFields) { $taskFieldMap.Add([string]$taskField.name, $taskField.value) }
    $taskFieldSummaries = [ordered]@{}
    foreach ($taskName in $taskRecognized) {
        $taskPresent = $taskIsObject -and @($taskFields | Where-Object { $_.name -ceq $taskName }).Count -gt 0
        $taskFieldValue = $null
        if ($taskPresent) { $taskFieldValue = $taskFieldMap[$taskName] }
        $taskCompare = $taskName -ceq 'phone' -or $taskName -ceq 'password' -or $taskName -ceq 'token'
        $taskSeedValue = $null
        if ($taskName -ceq 'phone') { $taskSeedValue = [string]$Seed.phone }
        elseif ($taskName -ceq 'password') { $taskSeedValue = [string]$Seed.password }
        elseif ($taskName -ceq 'token') { $taskSeedValue = [string]$Seed.sdk_token }
        $taskFieldSummaries[$taskName] = Get-CacheStateFieldSummary $taskPresent $taskFieldValue $taskSeedValue $taskCompare
    }
    $taskUnknown = Get-CacheStateUnknownTypeCounts $taskFields $taskRecognized
    return [ordered]@{
        row_is_object = $taskIsObject
        recognized_field_count = @($taskFields | Where-Object { $taskRecognized -ccontains [string]$_.name }).Count
        unknown_field_count = [int]$taskUnknown.count
        unknown_field_type_counts = $taskUnknown.type_counts
        fields = $taskFieldSummaries
        phone_matches_seed = $taskFieldSummaries.phone.matches_seed
        password_matches_seed = $taskFieldSummaries.password.matches_seed
        token_matches_seed = $taskFieldSummaries.token.matches_seed
        phone_empty = $taskFieldSummaries.phone.is_empty
        password_empty = $taskFieldSummaries.password.is_empty
        token_empty = $taskFieldSummaries.token.is_empty
    }
}

function Get-CacheStateAccountSummary {
    param([bool]$Present, [object]$Value, [object]$Seed)
    $taskSummary = [ordered]@{
        classification = 'missing'
        present = [bool]$Present
        type = 'missing'
        array_count = $null
        row_count_capped = $false
        nonobject_row_count = 0
        rows = @()
    }
    if (-not $Present) { return $taskSummary }
    $taskType = Get-CacheStateJsonType $Value
    $taskSummary.type = $taskType
    if ($Value -isnot [string]) {
        $taskSummary.classification = 'wrong_type'
        return $taskSummary
    }
    $taskAccountText = [string]$Value
    if (-not $taskAccountText.TrimStart().StartsWith('[', [StringComparison]::Ordinal)) {
        $taskSummary.classification = 'not_array_text'
        return $taskSummary
    }
    if (Test-TaskJsonHasDuplicateKeys $taskAccountText) {
        $taskSummary.classification = 'invalid_json_or_duplicate_keys'
        return $taskSummary
    }
    try {
        $taskAccountRowsValue = ConvertFrom-TaskJsonStrict $taskAccountText
    } catch {
        $taskSummary.classification = 'invalid_json_or_duplicate_keys'
        return $taskSummary
    }
    if ($null -eq $taskAccountRowsValue) { $taskAccountRows = @() }
    elseif ($taskAccountRowsValue -is [System.Array]) { $taskAccountRows = $taskAccountRowsValue }
    else { $taskAccountRows = @($taskAccountRowsValue) }
    if ($taskAccountRows.Count -gt 64) {
        $taskSummary.classification = 'overbound_rows'
        $taskSummary.array_count = 64
        $taskSummary.row_count_capped = $true
        return $taskSummary
    }
    $taskMetrics = Get-CacheStateShapeMetrics $taskAccountRows 6 256
    if ($taskMetrics.depth_exceeded -or $taskMetrics.nodes_exceeded) {
        $taskSummary.classification = 'overbound_shape'
        $taskSummary.array_count = $taskAccountRows.Count
        return $taskSummary
    }
    $taskRowSummaries = New-Object 'System.Collections.Generic.List[object]'
    $taskNonobjectRows = 0
    foreach ($taskRow in $taskAccountRows) {
        $taskRowSummary = Get-CacheStateRowSummary $taskRow $Seed
        if (-not $taskRowSummary.row_is_object) { $taskNonobjectRows++ }
        $taskRowSummaries.Add($taskRowSummary)
    }
    $taskSummary.array_count = $taskAccountRows.Count
    $taskSummary.nonobject_row_count = $taskNonobjectRows
    $taskSummary.rows = $taskRowSummaries.ToArray()
    if ($taskNonobjectRows -gt 0) { $taskSummary.classification = 'rows_not_objects' }
    else { $taskSummary.classification = 'parseable_account_array' }
    return $taskSummary
}

function Get-CacheStateSummaryFromText {
    param([string]$Text, [object]$Seed)
    $taskSummary = [ordered]@{
        classification = 'invalid_json_or_duplicate_keys'
        root_key_count = $null
        unknown_root_key_count = $null
        token = Get-CacheStateTokenSummary $false $null $Seed
        account = Get-CacheStateAccountSummary $false $null $Seed
    }
    if (Test-TaskJsonHasDuplicateKeys $Text) { return $taskSummary }
    try {
        $taskRoot = ConvertFrom-TaskJsonStrict $Text
    } catch {
        return $taskSummary
    }
    if ((Get-CacheStateJsonType $taskRoot) -ne 'object') {
        $taskSummary.classification = 'root_not_object'
        return $taskSummary
    }
    $taskFields = @(Get-CacheStateObjectFields $taskRoot)
    $taskTokenField = $taskFields | Where-Object { $_.name -ceq 'YS_SDK_TOKEN_KEY' } | Select-Object -First 1
    $taskAccountField = $taskFields | Where-Object { $_.name -ceq 'YS_SDK_ACCOUNT' } | Select-Object -First 1
    $taskTokenPresent = $null -ne $taskTokenField
    $taskAccountPresent = $null -ne $taskAccountField
    $taskRecognizedCount = [int]$taskTokenPresent + [int]$taskAccountPresent
    $taskSummary.root_key_count = $taskFields.Count
    $taskSummary.unknown_root_key_count = [Math]::Max(0, $taskFields.Count - $taskRecognizedCount)
    $taskTokenValue = $null
    $taskAccountValue = $null
    if ($taskTokenPresent) { $taskTokenValue = $taskTokenField.value }
    if ($taskAccountPresent) { $taskAccountValue = $taskAccountField.value }
    $taskSummary.token = Get-CacheStateTokenSummary $taskTokenPresent $taskTokenValue $Seed
    $taskSummary.account = Get-CacheStateAccountSummary $taskAccountPresent $taskAccountValue $Seed

    if (-not $taskTokenPresent -or -not $taskAccountPresent) {
        $taskSummary.classification = 'sdk_prefs_incomplete'
    } elseif ($taskTokenValue -isnot [string] -or $taskAccountValue -isnot [string]) {
        $taskSummary.classification = 'wrong_types'
    } else {
        switch ([string]$taskSummary.account.classification) {
            'parseable_account_array' { $taskSummary.classification = 'parseable_sdk_prefs' }
            'wrong_type' { $taskSummary.classification = 'wrong_types' }
            'not_array_text' { $taskSummary.classification = 'account_not_array' }
            'invalid_json_or_duplicate_keys' { $taskSummary.classification = 'invalid_account_json' }
            'overbound_rows' { $taskSummary.classification = 'account_overbound' }
            'overbound_shape' { $taskSummary.classification = 'account_overbound' }
            'rows_not_objects' { $taskSummary.classification = 'invalid_account_rows' }
            default { $taskSummary.classification = 'invalid_account' }
        }
    }
    return $taskSummary
}

function Get-CacheStateBytesSummary {
    param(
        [string]$ReadStatus,
        [bool]$CachePresent,
        [long]$ByteCount,
        [byte[]]$Bytes,
        [object]$Seed,
        [string]$OriginalCacheSHA256
    )
    $taskCache = [ordered]@{
        present = [bool]$CachePresent
        bytes = $ByteCount
        sha256 = $null
        hash_matches_original_owned_receipt = $null
        utf8_bom = $false
        classification = 'unreadable'
        root_key_count = $null
        unknown_root_key_count = $null
        token = Get-CacheStateTokenSummary $false $null $Seed
        account = Get-CacheStateAccountSummary $false $null $Seed
    }
    if ($ReadStatus -eq 'missing') {
        $taskCache.classification = 'missing'
        $taskCache.present = $false
        $taskCache.bytes = 0
        return $taskCache
    }
    if ($ReadStatus -eq 'not_regular_file') {
        $taskCache.classification = 'not_regular_file'
        return $taskCache
    }
    if ($ReadStatus -eq 'oversized') {
        $taskCache.classification = 'oversized'
        return $taskCache
    }
    if ($ReadStatus -eq 'unreadable') {
        $taskCache.classification = 'unreadable'
        return $taskCache
    }
    if ($null -eq $Bytes) {
        $taskCache.classification = 'unreadable'
        return $taskCache
    }
    $taskCache.sha256 = Get-TaskBytesSha256 $Bytes
    if ($OriginalCacheSHA256 -cmatch '\A[0-9a-f]{64}\z') {
        $taskCache.hash_matches_original_owned_receipt = [string]::Equals($taskCache.sha256, $OriginalCacheSHA256, [StringComparison]::Ordinal)
    }
    if ($Bytes.Length -eq 0) {
        $taskCache.classification = 'empty'
        return $taskCache
    }
    $taskCache.utf8_bom = ($Bytes.Length -ge 3 -and $Bytes[0] -eq 239 -and $Bytes[1] -eq 187 -and $Bytes[2] -eq 191)
    try {
        $taskText = ConvertFrom-TaskUtf8Bytes $Bytes -AllowBom
    } catch {
        $taskCache.classification = 'invalid_utf8'
        return $taskCache
    }
    $taskTextSummary = Get-CacheStateSummaryFromText $taskText $Seed
    $taskCache.classification = $taskTextSummary.classification
    $taskCache.root_key_count = $taskTextSummary.root_key_count
    $taskCache.unknown_root_key_count = $taskTextSummary.unknown_root_key_count
    $taskCache.token = $taskTextSummary.token
    $taskCache.account = $taskTextSummary.account
    return $taskCache
}

function Read-CacheStateCacheBytes {
    param([string]$Path, [long]$MaximumBytes)
    Assert-TaskPlainPath $Path -AllowMissingLeaf
    if (-not (Test-Path -LiteralPath $Path)) {
        return [pscustomobject]@{ status = 'missing'; present = $false; byte_count = 0L; bytes = $null }
    }
    $taskItem = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
    if ($taskItem -isnot [IO.FileInfo]) {
        return [pscustomobject]@{ status = 'not_regular_file'; present = $true; byte_count = $null; bytes = $null }
    }
    $taskLength = [long]$taskItem.Length
    if ($taskLength -gt $MaximumBytes) {
        $taskStream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
        try {
            if ([long]$taskStream.Length -ne $taskLength) { throw 'Cache changed during size check.' }
        } finally {
            $taskStream.Dispose()
        }
        Assert-TaskPlainPath $Path
        return [pscustomobject]@{ status = 'oversized'; present = $true; byte_count = $taskLength; bytes = $null }
    }
    if ($taskLength -eq 0) {
        $taskStream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
        try {
            if ([long]$taskStream.Length -ne 0 -or $taskStream.ReadByte() -ne -1) { throw 'Cache changed during empty-file check.' }
        } finally {
            $taskStream.Dispose()
        }
        Assert-TaskPlainPath $Path
        return [pscustomobject]@{ status = 'read'; present = $true; byte_count = 0L; bytes = (New-Object byte[] 0) }
    }
    try {
        $taskBytes = Read-TaskBoundedBytes $Path $MaximumBytes
        return [pscustomobject]@{ status = 'read'; present = $true; byte_count = [long]$taskBytes.Length; bytes = $taskBytes }
    } catch {
        Assert-TaskPlainPath $Path -AllowMissingLeaf
        if (-not (Test-Path -LiteralPath $Path)) {
            return [pscustomobject]@{ status = 'missing'; present = $false; byte_count = 0L; bytes = $null }
        }
        return [pscustomobject]@{ status = 'unreadable'; present = $true; byte_count = $taskLength; bytes = $null }
    }
}

function Test-CacheStateRunDirectory {
    param([string]$RunId, [string]$RunPath)
    if (-not (Test-TaskRunId $RunId)) { return $false }
    $taskExpectedRun = Join-Path $taskOutputParent ('sdk-cache-state-' + $RunId)
    if (-not [string]::Equals([IO.Path]::GetFullPath($RunPath), [IO.Path]::GetFullPath($taskExpectedRun), [StringComparison]::OrdinalIgnoreCase)) { return $false }
    return $true
}

function Assert-CacheStateParentRunIsEmpty {
    param([string]$RunId, [string]$RunPath, [string]$TemporaryPath)
    if (-not (Test-CacheStateRunDirectory $RunId $RunPath)) { throw 'Run path is not parent-managed.' }
    Assert-TaskPlainPath $RunPath
    Assert-TaskPlainPath $TemporaryPath
    if (-not [string]::Equals([IO.Path]::GetFullPath($TemporaryPath), [IO.Path]::GetFullPath((Join-Path $RunPath 'temp')), [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Temporary path is not parent-managed.'
    }
    $taskRunItems = @(Get-ChildItem -LiteralPath $RunPath -Force -ErrorAction Stop)
    if ($taskRunItems.Count -ne 1 -or $taskRunItems[0].Name -cne 'temp' -or $taskRunItems[0] -isnot [IO.DirectoryInfo]) {
        throw 'Parent run directory must contain only its temporary directory.'
    }
    if (@(Get-ChildItem -LiteralPath $TemporaryPath -Force -ErrorAction Stop).Count -ne 0) {
        throw 'Parent temporary directory must be empty.'
    }
}

function Test-CacheStateKnownType {
    param([object]$Value)
    return @('missing','string','boolean','number','null','array','object','other') -ccontains [string]$Value
}

function Test-CacheStateSummaryReport {
    param([object]$State, [string]$ExpectedSeedSHA, [string]$ExpectedSeedId, [string]$ExpectedToolSHA, [string]$ExpectedReceiptSHA)
    $taskTopFields = @('format_version','mode','cache_semantics','sdk_acceptance_confirmed','actual_identity_verified',
        'clone_closed_before','clone_closed_after','seed_source_pinned','seed_sha256','seed_id','initializer_sha256',
        'wrapper_sha256','ownership_receipt_sha256','cache')
    if (-not (Test-TaskExactObjectFields $State $taskTopFields)) { return $false }
    if (-not (Test-TaskIntegerValue $State.format_version) -or $State.format_version -ne 1 -or $State.mode -cne 'Inspect' -or
        $State.cache_semantics -cne 'observed-private-state-only' -or $State.sdk_acceptance_confirmed -isnot [bool] -or $State.sdk_acceptance_confirmed -or
        $State.actual_identity_verified -isnot [bool] -or -not $State.actual_identity_verified -or
        $State.clone_closed_before -isnot [bool] -or -not $State.clone_closed_before -or
        $State.clone_closed_after -isnot [bool] -or -not $State.clone_closed_after -or
        $State.seed_source_pinned -isnot [bool] -or -not $State.seed_source_pinned -or
        $State.seed_sha256 -cne $ExpectedSeedSHA -or $State.seed_id -cne $ExpectedSeedId -or
        $State.initializer_sha256 -cne $taskCacheStateFrozenSHA256 -or $State.wrapper_sha256 -cne $ExpectedToolSHA -or
        $State.ownership_receipt_sha256 -cne $ExpectedReceiptSHA) { return $false }
    $taskCacheFields = @('present','bytes','sha256','hash_matches_original_owned_receipt','utf8_bom','classification',
        'root_key_count','unknown_root_key_count','token','account')
    if (-not (Test-TaskExactObjectFields $State.cache $taskCacheFields)) { return $false }
    $taskCacheClasses = @('missing','not_regular_file','oversized','unreadable','empty','invalid_utf8',
        'invalid_json_or_duplicate_keys','root_not_object','sdk_prefs_incomplete','wrong_types','account_not_array',
        'invalid_account_json','account_overbound','invalid_account_rows','invalid_account','parseable_sdk_prefs')
    if (-not ($taskCacheClasses -ccontains [string]$State.cache.classification)) { return $false }
    if ($State.cache.present -isnot [bool] -or $State.cache.utf8_bom -isnot [bool]) { return $false }
    if ($null -ne $State.cache.bytes -and (-not (Test-TaskIntegerValue $State.cache.bytes) -or [long]$State.cache.bytes -lt 0)) { return $false }
    if ($null -ne $State.cache.bytes -and $State.cache.classification -cne 'oversized' -and [long]$State.cache.bytes -gt 65536) { return $false }
    if ($State.cache.classification -ceq 'oversized' -and $null -ne $State.cache.bytes -and [long]$State.cache.bytes -le 65536) { return $false }
    if ($null -ne $State.cache.sha256 -and $State.cache.sha256 -cnotmatch '\A[0-9a-f]{64}\z') { return $false }
    if ($null -ne $State.cache.hash_matches_original_owned_receipt -and $State.cache.hash_matches_original_owned_receipt -isnot [bool]) { return $false }
    foreach ($taskCountName in @('root_key_count','unknown_root_key_count')) {
        $taskCountValue = $State.cache.$taskCountName
        if ($null -ne $taskCountValue -and (-not (Test-TaskIntegerValue $taskCountValue) -or [long]$taskCountValue -lt 0)) { return $false }
    }
    $taskTokenFields = @('present','type','string_length_capped','string_length_was_capped','is_empty','matches_seed','foreign_nonempty')
    if (-not (Test-TaskExactObjectFields $State.cache.token $taskTokenFields)) { return $false }
    if ($State.cache.token.present -isnot [bool] -or -not (Test-CacheStateKnownType $State.cache.token.type) -or
        $State.cache.token.string_length_was_capped -isnot [bool] -or $State.cache.token.foreign_nonempty -isnot [bool]) { return $false }
    if ($null -ne $State.cache.token.string_length_capped -and (-not (Test-TaskIntegerValue $State.cache.token.string_length_capped) -or [long]$State.cache.token.string_length_capped -lt 0 -or [long]$State.cache.token.string_length_capped -gt 129)) { return $false }
    foreach ($taskNullableBooleanName in @('is_empty','matches_seed')) {
        if ($null -ne $State.cache.token.$taskNullableBooleanName -and $State.cache.token.$taskNullableBooleanName -isnot [bool]) { return $false }
    }
    $taskAccountFields = @('classification','present','type','array_count','row_count_capped','nonobject_row_count','rows')
    if (-not (Test-TaskExactObjectFields $State.cache.account $taskAccountFields)) { return $false }
    $taskAccountClasses = @('missing','wrong_type','not_array_text','invalid_json_or_duplicate_keys','overbound_rows','overbound_shape','rows_not_objects','parseable_account_array')
    if (-not ($taskAccountClasses -ccontains [string]$State.cache.account.classification) -or
        $State.cache.account.present -isnot [bool] -or -not (Test-CacheStateKnownType $State.cache.account.type) -or
        $State.cache.account.row_count_capped -isnot [bool]) { return $false }
    foreach ($taskAccountCountName in @('array_count','nonobject_row_count')) {
        $taskAccountCountValue = $State.cache.account.$taskAccountCountName
        if ($null -ne $taskAccountCountValue -and (-not (Test-TaskIntegerValue $taskAccountCountValue) -or [long]$taskAccountCountValue -lt 0 -or [long]$taskAccountCountValue -gt 64)) { return $false }
    }
    if ($State.cache.account.classification -ceq 'overbound_rows' -and
        ($State.cache.account.array_count -ne 64 -or -not $State.cache.account.row_count_capped)) { return $false }
    if ($State.cache.account.rows -isnot [System.Array] -and $null -ne $State.cache.account.rows) { return $false }
    $taskRows = @($State.cache.account.rows)
    if ($taskRows.Count -gt 64) { return $false }
    if ($State.cache.account.classification -cin @('parseable_account_array','rows_not_objects') -and
        ($null -eq $State.cache.account.array_count -or $taskRows.Count -ne [int]$State.cache.account.array_count)) { return $false }
    $taskRowFields = @('row_is_object','recognized_field_count','unknown_field_count','unknown_field_type_counts','fields',
        'phone_matches_seed','password_matches_seed','token_matches_seed','phone_empty','password_empty','token_empty')
    $taskKnownFields = @('areaCode','phone','password','lastLoginTime','token','isTimeout')
    $taskExpectedTypeCounts = @('string','boolean','number','null','array','object','other')
    foreach ($taskRow in $taskRows) {
        if (-not (Test-TaskExactObjectFields $taskRow $taskRowFields)) { return $false }
        if ($taskRow.row_is_object -isnot [bool]) { return $false }
        foreach ($taskRowCountName in @('recognized_field_count','unknown_field_count')) {
            if (-not (Test-TaskIntegerValue $taskRow.$taskRowCountName) -or [long]$taskRow.$taskRowCountName -lt 0) { return $false }
        }
        if ([long]$taskRow.recognized_field_count -gt 6 -or [long]$taskRow.unknown_field_count -gt 256) { return $false }
        if (-not (Test-TaskExactObjectFields $taskRow.fields $taskKnownFields) -or
            -not (Test-TaskExactObjectFields $taskRow.unknown_field_type_counts $taskExpectedTypeCounts)) { return $false }
        foreach ($taskTypeCountName in $taskExpectedTypeCounts) {
            if (-not (Test-TaskIntegerValue $taskRow.unknown_field_type_counts.$taskTypeCountName) -or [long]$taskRow.unknown_field_type_counts.$taskTypeCountName -lt 0) { return $false }
        }
        $taskUnknownTypeTotal = 0
        foreach ($taskTypeCountName in $taskExpectedTypeCounts) { $taskUnknownTypeTotal += [int]$taskRow.unknown_field_type_counts.$taskTypeCountName }
        if ($taskUnknownTypeTotal -ne [int]$taskRow.unknown_field_count) { return $false }
        $taskActualRecognizedCount = 0
        foreach ($taskKnownField in $taskKnownFields) {
            $taskFieldSummary = $taskRow.fields.$taskKnownField
            if (-not (Test-TaskExactObjectFields $taskFieldSummary @('present','type','string_length_capped','string_length_was_capped','is_empty','matches_seed')) -or
                $taskFieldSummary.present -isnot [bool] -or -not (Test-CacheStateKnownType $taskFieldSummary.type) -or
                $taskFieldSummary.string_length_was_capped -isnot [bool]) { return $false }
            if ($taskFieldSummary.present) { $taskActualRecognizedCount++ }
            if ($null -ne $taskFieldSummary.string_length_capped -and (-not (Test-TaskIntegerValue $taskFieldSummary.string_length_capped) -or [long]$taskFieldSummary.string_length_capped -lt 0 -or [long]$taskFieldSummary.string_length_capped -gt 129)) { return $false }
            if ($taskFieldSummary.type -ceq 'string') {
                if ($null -eq $taskFieldSummary.string_length_capped -or $taskFieldSummary.is_empty -isnot [bool]) { return $false }
            } elseif ($null -ne $taskFieldSummary.string_length_capped -or $null -ne $taskFieldSummary.is_empty -or $taskFieldSummary.string_length_was_capped) { return $false }
            foreach ($taskFieldBooleanName in @('is_empty','matches_seed')) {
                if ($null -ne $taskFieldSummary.$taskFieldBooleanName -and $taskFieldSummary.$taskFieldBooleanName -isnot [bool]) { return $false }
            }
        }
        if ([long]$taskRow.recognized_field_count -ne $taskActualRecognizedCount) { return $false }
        if (-not $taskRow.row_is_object -and ($taskActualRecognizedCount -ne 0 -or [long]$taskRow.unknown_field_count -ne 0)) { return $false }
        foreach ($taskMatchName in @('phone_matches_seed','password_matches_seed','token_matches_seed','phone_empty','password_empty','token_empty')) {
            if ($null -ne $taskRow.$taskMatchName -and $taskRow.$taskMatchName -isnot [bool]) { return $false }
        }
    }
    return $true
}

function Invoke-CacheStateChild {
    param([string]$ChildRunId, [string]$ChildSeedSHA, [string]$ChildToolSHA)
    $script:taskCacheStateStage = 'child_preconditions'
    $script:taskCacheStateRun = Join-Path $taskOutputParent ('sdk-cache-state-' + $ChildRunId)
    $taskCacheStateTemporary = Join-Path $script:taskCacheStateRun 'temp'
    try {
    if (-not (Test-TaskRunId $ChildRunId) -or $ChildSeedSHA -cnotmatch '\A[0-9a-f]{64}\z' -or
        $ChildToolSHA -cnotmatch '\A[0-9a-f]{64}\z') { throw 'Child requires parent-managed identifiers.' }
    if (-not (Test-CacheStateRunDirectory $ChildRunId $script:taskCacheStateRun)) { throw 'Child run path is invalid.' }
    Assert-CacheStateParentRunIsEmpty $ChildRunId $script:taskCacheStateRun $taskCacheStateTemporary
    foreach ($taskName in @('state.json','failure.json','parent-failure.json','helper-status.json')) {
        if (Test-Path -LiteralPath (Join-Path $script:taskCacheStateRun $taskName)) { throw 'Child output path already exists.' }
    }
    $script:taskCacheStateStage = 'wrapper_hash'
    $taskWrapperBytes = Read-CacheStateSourceBytes $taskCacheStateSelf 1048576
    $taskWrapperSHA = Get-CacheStateSHA256 $taskWrapperBytes
    if ($taskWrapperSHA -cne $ChildToolSHA) { throw 'Inspector source changed after parent snapshot.' }
    $script:taskCacheStateStage = 'lab_paths'
    Assert-TaskPlainPath $taskLabRoot
    Assert-TaskPlainPath $taskDataRoot
    Assert-TaskPlainPath $taskOutputParent
    Assert-TaskPlainPath $taskSeedPath
    $taskOwner = Get-TaskOwner
    $script:taskCacheStateStage = 'seed_snapshot'
    $taskSeed = Read-TaskSeed $ChildSeedSHA
    $script:taskCacheStateStage = 'profile_identity'
    $taskProfileState = Get-TaskActualProfileState $taskOwner.sid $taskCacheStateTemporary
    $script:taskCacheStateStage = 'process_precheck'
    Assert-TaskCloneClosed
    $script:taskCacheStateStage = 'ownership_receipt'
    $taskReceiptBytes = Read-TaskBoundedBytes $taskOwnershipPath 8192
    $taskReceiptSHA = Get-TaskBytesSha256 $taskReceiptBytes
    $taskReceipt = Get-TaskOwnershipReceipt $taskSeed $ChildSeedSHA $taskProfileState $taskCacheStateFrozenSHA256
    $taskReceiptBytesAfter = Read-TaskBoundedBytes $taskOwnershipPath 8192
    if ((Get-TaskBytesSha256 $taskReceiptBytesAfter) -cne $taskReceiptSHA) { throw 'Ownership receipt changed during inspection.' }
    $script:taskCacheStateStage = 'cache_read'
    $taskCacheRead = Read-CacheStateCacheBytes $taskExpectedCachePath $taskCacheStateMaximumBytes
    $taskCacheSummary = Get-CacheStateBytesSummary $taskCacheRead.status $taskCacheRead.present $taskCacheRead.byte_count $taskCacheRead.bytes $taskSeed $taskReceipt.cache_content_sha256
    $script:taskCacheStateStage = 'process_postcheck'
    Assert-TaskCloneClosed
    $taskReceiptBytesAfter = Read-TaskBoundedBytes $taskOwnershipPath 8192
    if ((Get-TaskBytesSha256 $taskReceiptBytesAfter) -cne $taskReceiptSHA) { throw 'Ownership receipt changed during inspection.' }
    $script:taskCacheStateStage = 'state_write'
    $taskState = [ordered]@{
        format_version = 1
        mode = 'Inspect'
        cache_semantics = 'observed-private-state-only'
        sdk_acceptance_confirmed = $false
        actual_identity_verified = $true
        clone_closed_before = $true
        clone_closed_after = $true
        seed_source_pinned = ($taskSeed.origin -ceq 'generated-local-sdk-cache' -and $taskSeed.app -eq 307 -and
            $taskSeed.resource -eq 321 -and $taskSeed.version -ceq '5.3.1')
        seed_sha256 = $ChildSeedSHA
        seed_id = $taskSeed.seed_id
        initializer_sha256 = $taskCacheStateFrozenSHA256
        wrapper_sha256 = $taskWrapperSHA
        ownership_receipt_sha256 = $taskReceiptSHA
        cache = $taskCacheSummary
    }
    if (-not $taskState.seed_source_pinned) { throw 'Seed provenance contract failed.' }
    Write-TaskJsonCreateNew (Join-Path $script:taskCacheStateRun 'state.json') $taskState
    } catch {
        Write-TaskFailure $script:taskCacheStateRun 'failure.json' 'SDK_CACHE_STATE_CHILD_FAILED' $script:taskCacheStateStage $_
        throw
    }
}

function Invoke-CacheStateParent {
    $script:taskCacheStateStage = 'parent_preconditions'
    Assert-TaskPlainPath $taskLabRoot
    Assert-TaskPlainPath $taskDataRoot
    Assert-TaskPlainPath $taskOutputParent
    Assert-TaskPlainPath $taskSeedPath
    $taskOwner = Get-TaskOwner
    Assert-TaskCloneClosed
    $script:taskCacheStateStage = 'seed_snapshot'
    $taskSeedBytes = Read-TaskBoundedBytes $taskSeedPath $taskMaximumSeedBytes
    $taskSeedSHA = Get-TaskBytesSha256 $taskSeedBytes
    $taskSeed = Read-TaskSeed $taskSeedSHA
    if ($taskSeed.origin -cne 'generated-local-sdk-cache' -or $taskSeed.app -ne 307 -or
        $taskSeed.resource -ne 321 -or $taskSeed.version -cne '5.3.1') { throw 'Pinned local seed provenance failed.' }
    $script:taskCacheStateStage = 'run_create'
    $taskRunId = [Guid]::NewGuid().ToString('D').ToLowerInvariant()
    $script:taskCacheStateRun = Join-Path $taskOutputParent ('sdk-cache-state-' + $taskRunId)
    if (Test-Path -LiteralPath $script:taskCacheStateRun) { throw 'A unique parent run directory is required.' }
    New-Item -Path $script:taskCacheStateRun -ItemType Directory | Out-Null
    Assert-TaskPlainPath $script:taskCacheStateRun
    $taskCacheStateTemporary = Join-Path $script:taskCacheStateRun 'temp'
    New-Item -Path $taskCacheStateTemporary -ItemType Directory | Out-Null
    Assert-TaskPlainPath $taskCacheStateTemporary
    Assert-CacheStateParentRunIsEmpty $taskRunId $script:taskCacheStateRun $taskCacheStateTemporary
    Write-Output ('Run directory: ' + $script:taskCacheStateRun)
    $taskWrapperSHA = Get-CacheStateSHA256 (Read-CacheStateSourceBytes $taskCacheStateSelf 1048576)
    $script:taskCacheStateStage = 'credential'
    $taskCredential = $null
    $taskProcess = $null
    try {
        $taskAccountName = [Environment]::MachineName + '\AGLocalLab'
        $taskCredential = Get-Credential -UserName $taskAccountName -Message 'Enter only the isolated AGLocalLab account password'
        if ($null -eq $taskCredential -or $taskCredential.UserName -cne $taskAccountName) {
            throw 'Lab credential prompt was cancelled or the account did not match.'
        }
        Assert-TaskCloneClosed
        $script:taskCacheStateStage = 'helper_start'
        $taskStartInfo = New-Object Diagnostics.ProcessStartInfo
        $taskStartInfo.FileName = $taskShell
        $taskStartInfo.Arguments = '-NoProfile -NonInteractive -EP Bypass -File "' + $taskCacheStateSelf + '" -Mode Inspect -Child -RunId ' + $taskRunId + ' -SeedSHA ' + $taskSeedSHA + ' -ToolSHA ' + $taskWrapperSHA
        $taskStartInfo.UseShellExecute = $false
        $taskStartInfo.LoadUserProfile = $true
        $taskStartInfo.WorkingDirectory = $taskLabRoot
        $taskStartInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
        $taskStartInfo.CreateNoWindow = $true
        Set-TaskHelperEnvironment $taskStartInfo $taskExpectedProfile $taskCacheStateTemporary
        $taskStartInfo.Domain = [Environment]::MachineName
        $taskStartInfo.UserName = 'AGLocalLab'
        $taskStartInfo.Password = $taskCredential.Password
        $taskProcess = New-Object Diagnostics.Process
        $taskProcess.StartInfo = $taskStartInfo
        if (-not $taskProcess.Start()) { throw 'Credentialed cache inspector did not start.' }
        $taskCredential.Password.Dispose()
        $script:taskCacheStateStage = 'helper_wait'
        if (-not $taskProcess.WaitForExit(60000)) { throw 'Cache inspector timed out; do not retry while it may still be active.' }
        $taskExitCode = [int]$taskProcess.ExitCode
        Write-TaskJsonCreateNew (Join-Path $script:taskCacheStateRun 'helper-status.json') ([ordered]@{
            format_version = 1
            mode = 'Inspect'
            helper_exit_code = $taskExitCode
        })
        if ($taskExitCode -ne 0 -or (Test-Path -LiteralPath (Join-Path $script:taskCacheStateRun 'failure.json')) -or
            -not (Test-Path -LiteralPath (Join-Path $script:taskCacheStateRun 'state.json') -PathType Leaf)) {
            throw 'Cache inspector did not complete; inspect safe run metadata.'
        }
        $script:taskCacheStateStage = 'report_verify'
        $taskStatePath = Join-Path $script:taskCacheStateRun 'state.json'
        Assert-TaskPlainPath $taskStatePath
        $taskStateBytes = Read-TaskBoundedBytes $taskStatePath 262144
        $taskStateText = ConvertFrom-TaskUtf8Bytes $taskStateBytes
        $taskState = ConvertFrom-TaskJsonStrict $taskStateText
        $taskReceiptBytes = Read-TaskBoundedBytes $taskOwnershipPath 8192
        $taskCurrentReceiptSHA = Get-TaskBytesSha256 $taskReceiptBytes
        $taskCurrentReceipt = ConvertFrom-TaskJsonStrict (ConvertFrom-TaskUtf8Bytes $taskReceiptBytes)
        if (-not (Test-TaskExactObjectFields $taskCurrentReceipt @('format_version','created_new_file','actual_sid_private','seed_sha256','seed_id','cache_content_sha256','tool_sha256','profile_path_private','cache_semantics','sdk_acceptance_confirmed')) -or
            $taskCurrentReceipt.cache_content_sha256 -isnot [string] -or $taskCurrentReceipt.cache_content_sha256 -cnotmatch '\A[0-9a-f]{64}\z') {
            throw 'Ownership receipt summary contract failed.'
        }
        $taskExpectedCacheHashMatch = $null
        if ($null -ne $taskState.cache.sha256) {
            $taskExpectedCacheHashMatch = [string]::Equals([string]$taskState.cache.sha256, [string]$taskCurrentReceipt.cache_content_sha256, [StringComparison]::Ordinal)
        }
        if ($taskState.cache.hash_matches_original_owned_receipt -ne $taskExpectedCacheHashMatch) {
            throw 'Cache hash comparison does not match the ownership receipt.'
        }
        if (-not (Test-CacheStateSummaryReport $taskState $taskSeedSHA $taskSeed.seed_id $taskWrapperSHA $taskCurrentReceiptSHA)) {
            throw 'Cache inspector report failed the safe receipt contract.'
        }
        exit 0
    } catch {
        if ($null -ne $script:taskCacheStateRun -and (Test-Path -LiteralPath $script:taskCacheStateRun -PathType Container)) {
            Write-TaskFailure $script:taskCacheStateRun 'parent-failure.json' 'SDK_CACHE_STATE_PARENT_FAILED' $script:taskCacheStateStage $_
        }
        throw 'Cache inspection failed; inspect only safe run metadata.'
    } finally {
        if ($null -ne $taskProcess) { $taskProcess.Dispose() }
        if ($null -ne $taskCredential) { $taskCredential.Password.Dispose() }
    }
}

try {
    $taskFrozenImportBlock = Import-CacheStateFrozenDefinitions $taskCacheStateFrozenPath $taskCacheStateFrozenSHA256
    . $taskFrozenImportBlock
    if ($taskScript -cne $taskCacheStateFrozenPath -or $taskExpectedCachePath -cne 'C:\Users\AGLocalLab\AppData\LocalLow\yongshi\AetherGazer\ys_prefs.json') {
        throw 'Frozen initializer assignments do not match the audited paths.'
    }
    if ($Mode -eq 'Preview') {
        if ($Child -or $RunId -or $SeedSHA -or $ToolSHA) { throw 'Preview mode accepts no parent-managed values.' }
        [ordered]@{
            format_version = 1
            mode = 'Preview'
            frozen_initializer_sha256 = $taskCacheStateFrozenSHA256
            frozen_helper_ast_valid = $true
            lab_owner_read = $false
            seed_read = $false
            profile_cache_read = $false
            registry_read = $false
            registry_written = $false
            client_started = $false
            sdk_acceptance_confirmed = $false
        } | ConvertTo-Json -Compress
        exit 0
    }
    if ($Child) {
        if ($RunId -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
            $SeedSHA -cnotmatch '\A[0-9a-f]{64}\z' -or $ToolSHA -cnotmatch '\A[0-9a-f]{64}\z') {
            throw 'Child mode requires parent-managed run, seed, and tool identifiers.'
        }
        Invoke-CacheStateChild $RunId $SeedSHA $ToolSHA
        exit 0
    }
    if ($RunId -or $SeedSHA -or $ToolSHA) { throw 'Run, seed, and tool identifiers are parent-managed.' }
    Invoke-CacheStateParent
} catch {
    if ($null -ne $taskCacheStateRun -and (Test-Path -LiteralPath $taskCacheStateRun -PathType Container)) {
        if ($Child) {
            Write-TaskFailure $taskCacheStateRun 'failure.json' 'SDK_CACHE_STATE_CHILD_FAILED' $taskCacheStateStage $_
        } else {
            Write-TaskFailure $taskCacheStateRun 'parent-failure.json' 'SDK_CACHE_STATE_PARENT_FAILED' $taskCacheStateStage $_
        }
    }
    [Console]::Error.WriteLine('Cache state inspector failed its source or run contract.')
    exit 1
}
