[CmdletBinding()]
param(
    [ValidateSet('Preview','Restore')][string]$Mode = 'Preview',
    [switch]$Child,
    [string]$RunId,
    [string]$SeedSHA,
    [string]$ToolSHA
)

$ErrorActionPreference = 'Stop'
$taskRestoreSelf = 'D:\ag-local\tools\lab\restore-client-sdk-cache.ps1'
$taskRestoreInspectorPath = 'D:\ag-local\tools\lab\inspect-client-sdk-cache-state.ps1'
$taskRestoreInspectorSHA256 = '28b5ab5058b992b86c41854870590d9ea564f15d49ac43b0b3112ea9008bff84'
$taskRestoreFrozenPath = 'D:\ag-local\tools\lab\initialize-client-sdk-cache.ps1'
$taskRestoreFrozenSHA256 = 'b4235180eb50ace9ee9c359a9cacb5119b1978cff29cef2936c24b230e8d111e'
$taskRestoreEvidenceRunId = '22b2c3b6-2450-4607-a938-34a416d1c143'
$taskRestoreEvidenceStateSHA256 = '4d6a482038a695e8046b68d50bbbc2b8bc131c468d2aeed3ecf7d866128d0a51'
$taskRestoreEvidenceHelperSHA256 = '22c9be8a2794cf0d057c51b12e3b21c5caa388cb7bdd717ce493930e63c09b66'
$taskRestoreEvidenceReceiptSHA256 = 'f86f76b83be70ece658d991dbf99c565d2d4a9521724cf8223791bdb2c1ecc7a'
$taskRestoreObservedCacheSHA256 = '4ebc2ada22db16e02298a75d2c03bd47fb7f6b79978b94b0adb46dc85bed5f67'
$taskRestoreObservedCacheBytes = 232
$taskRestoreMaximumReportBytes = 262144
$script:taskRestoreRun = $null
$script:taskRestoreStage = 'source_contract'

function Get-RestoreBytesSHA256 {
    param([byte[]]$Bytes)
    $taskAlgorithm = [Security.Cryptography.SHA256]::Create()
    try {
        $taskDigest = $taskAlgorithm.ComputeHash($Bytes)
        return ([BitConverter]::ToString($taskDigest).Replace('-', '').ToLowerInvariant())
    } finally {
        $taskAlgorithm.Dispose()
    }
}

function Assert-RestorePlainSourcePath {
    param([string]$Path)
    $taskFullPath = [IO.Path]::GetFullPath($Path)
    if (-not [string]::Equals($taskFullPath, $Path, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Source path is not canonical.'
    }
    $taskItem = Get-Item -LiteralPath $taskFullPath -Force -ErrorAction Stop
    while ($null -ne $taskItem) {
        if (($taskItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw 'Source reparse path refused.'
        }
        if ($taskItem -is [IO.FileInfo]) { $taskItem = $taskItem.Directory }
        else { $taskItem = $taskItem.Parent }
    }
}

function Read-RestoreSourceBytes {
    param([string]$Path, [long]$MaximumBytes)
    Assert-RestorePlainSourcePath $Path
    $taskStream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        $taskLength = [long]$taskStream.Length
        if ($taskLength -lt 1 -or $taskLength -gt $MaximumBytes) { throw 'Source exceeds the bounded read contract.' }
        $taskBytes = New-Object byte[] ([int]$taskLength)
        $taskOffset = 0
        while ($taskOffset -lt $taskBytes.Length) {
            $taskRead = $taskStream.Read($taskBytes, $taskOffset, $taskBytes.Length - $taskOffset)
            if ($taskRead -le 0) { throw 'Source was truncated during bounded read.' }
            $taskOffset += $taskRead
        }
        if ($taskStream.Position -ne $taskLength -or $taskStream.Length -ne $taskLength -or $taskStream.ReadByte() -ne -1) {
            throw 'Source changed during bounded read.'
        }
        Assert-RestorePlainSourcePath $Path
        return ,$taskBytes
    } finally {
        $taskStream.Dispose()
    }
}

function Import-RestoreInspectorDefinitions {
    param([string]$Path, [string]$ExpectedSHA256)
    $taskSourceBytes = Read-RestoreSourceBytes $Path 1048576
    if ((Get-RestoreBytesSHA256 $taskSourceBytes) -cne $ExpectedSHA256) {
        throw 'Pinned SDK cache inspector source hash mismatch.'
    }
    foreach ($taskByte in $taskSourceBytes) {
        if ($taskByte -gt 127) { throw 'Pinned SDK cache inspector source is not ASCII.' }
    }
    $taskSourceText = (New-Object Text.ASCIIEncoding).GetString($taskSourceBytes)
    $taskTokens = $null
    $taskErrors = $null
    $taskAst = [System.Management.Automation.Language.Parser]::ParseInput($taskSourceText, [ref]$taskTokens, [ref]$taskErrors)
    if ($taskErrors.Count -ne 0 -or $null -eq $taskAst.EndBlock) { throw 'Pinned SDK cache inspector AST parse failed.' }
    $taskRequiredNames = @('Get-CacheStateSHA256','Assert-CacheStatePlainPath','Read-CacheStateSourceBytes','Import-CacheStateFrozenDefinitions')
    $taskDirectFunctions = @($taskAst.EndBlock.Statements | Where-Object { $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] })
    $taskParts = New-Object 'System.Collections.Generic.List[string]'
    foreach ($taskName in $taskRequiredNames) {
        $taskMatches = @($taskDirectFunctions | Where-Object { $_.Name -ceq $taskName })
        if ($taskMatches.Count -ne 1) { throw 'Pinned SDK cache inspector helper set is invalid.' }
        $taskParts.Add($taskMatches[0].Extent.Text)
    }
    return [ScriptBlock]::Create([string]::Join("`r`n", $taskParts.ToArray()))
}

function Test-RestoreEvidenceMetadata {
    param(
        [object]$State,
        [string]$StateSHA256,
        [object]$HelperStatus,
        [string]$HelperSHA256,
        [string]$OwnershipSHA256
    )
    if ($StateSHA256 -cne $taskRestoreEvidenceStateSHA256 -or
        $HelperSHA256 -cne $taskRestoreEvidenceHelperSHA256 -or
        $OwnershipSHA256 -cne $taskRestoreEvidenceReceiptSHA256) { return $false }
    $taskTopFields = @('format_version','mode','cache_semantics','sdk_acceptance_confirmed','actual_identity_verified',
        'clone_closed_before','clone_closed_after','seed_source_pinned','seed_sha256','seed_id','initializer_sha256',
        'wrapper_sha256','ownership_receipt_sha256','cache')
    if (-not (Test-TaskExactObjectFields $State $taskTopFields) -or
        -not (Test-TaskIntegerValue $State.format_version) -or $State.format_version -ne 1 -or
        $State.mode -cne 'Inspect' -or $State.cache_semantics -cne 'observed-private-state-only' -or
        $State.sdk_acceptance_confirmed -isnot [bool] -or $State.sdk_acceptance_confirmed -or
        $State.actual_identity_verified -isnot [bool] -or -not $State.actual_identity_verified -or
        $State.clone_closed_before -isnot [bool] -or -not $State.clone_closed_before -or
        $State.clone_closed_after -isnot [bool] -or -not $State.clone_closed_after -or
        $State.seed_source_pinned -isnot [bool] -or -not $State.seed_source_pinned -or
        $State.seed_sha256 -cne 'cdb21a6e8d27f1de4849db5b7667a953329855106410a3c06674e93d03ac614d' -or
        $State.seed_id -cne '2ae8ca00-628e-4eee-b2d7-81dc17fb33e8' -or
        $State.initializer_sha256 -cne $taskRestoreFrozenSHA256 -or
        $State.wrapper_sha256 -cne $taskRestoreInspectorSHA256 -or
        $State.ownership_receipt_sha256 -cne $taskRestoreEvidenceReceiptSHA256) { return $false }
    if (-not (Test-TaskExactObjectFields $HelperStatus @('format_version','mode','helper_exit_code')) -or
        -not (Test-TaskIntegerValue $HelperStatus.format_version) -or $HelperStatus.format_version -ne 1 -or
        $HelperStatus.mode -cne 'Inspect' -or -not (Test-TaskIntegerValue $HelperStatus.helper_exit_code) -or
        $HelperStatus.helper_exit_code -ne 0) { return $false }

    $taskCacheFields = @('present','bytes','sha256','hash_matches_original_owned_receipt','utf8_bom','classification',
        'root_key_count','unknown_root_key_count','token','account')
    if (-not (Test-TaskExactObjectFields $State.cache $taskCacheFields) -or
        $State.cache.present -isnot [bool] -or -not $State.cache.present -or
        -not (Test-TaskIntegerValue $State.cache.bytes) -or [long]$State.cache.bytes -ne $taskRestoreObservedCacheBytes -or
        $State.cache.sha256 -cne $taskRestoreObservedCacheSHA256 -or
        $State.cache.hash_matches_original_owned_receipt -isnot [bool] -or $State.cache.hash_matches_original_owned_receipt -or
        $State.cache.utf8_bom -isnot [bool] -or $State.cache.utf8_bom -or
        $State.cache.classification -cne 'parseable_sdk_prefs' -or
        $State.cache.root_key_count -ne 2 -or $State.cache.unknown_root_key_count -ne 0) { return $false }
    if (-not (Test-TaskExactObjectFields $State.cache.token @('present','type','string_length_capped','string_length_was_capped','is_empty','matches_seed','foreign_nonempty')) -or
        $State.cache.token.present -isnot [bool] -or -not $State.cache.token.present -or
        $State.cache.token.type -cne 'string' -or $State.cache.token.string_length_capped -ne 0 -or
        $State.cache.token.string_length_was_capped -isnot [bool] -or $State.cache.token.string_length_was_capped -or
        $State.cache.token.is_empty -isnot [bool] -or -not $State.cache.token.is_empty -or
        $State.cache.token.matches_seed -isnot [bool] -or $State.cache.token.matches_seed -or
        $State.cache.token.foreign_nonempty -isnot [bool] -or $State.cache.token.foreign_nonempty) { return $false }
    if (-not (Test-TaskExactObjectFields $State.cache.account @('classification','present','type','array_count','row_count_capped','nonobject_row_count','rows')) -or
        $State.cache.account.classification -cne 'parseable_account_array' -or
        $State.cache.account.present -isnot [bool] -or -not $State.cache.account.present -or
        $State.cache.account.type -cne 'string' -or $State.cache.account.array_count -ne 1 -or
        $State.cache.account.row_count_capped -isnot [bool] -or $State.cache.account.row_count_capped -or
        $State.cache.account.nonobject_row_count -ne 0) { return $false }
    $taskRows = @($State.cache.account.rows)
    if ($taskRows.Count -ne 1) { return $false }
    $taskRow = $taskRows[0]
    if (-not (Test-TaskExactObjectFields $taskRow @('row_is_object','recognized_field_count','unknown_field_count','unknown_field_type_counts','fields',
        'phone_matches_seed','password_matches_seed','token_matches_seed','phone_empty','password_empty','token_empty')) -or
        $taskRow.row_is_object -isnot [bool] -or -not $taskRow.row_is_object -or
        $taskRow.recognized_field_count -ne 6 -or $taskRow.unknown_field_count -ne 0 -or
        $taskRow.phone_matches_seed -isnot [bool] -or -not $taskRow.phone_matches_seed -or
        $taskRow.password_matches_seed -isnot [bool] -or -not $taskRow.password_matches_seed -or
        $taskRow.token_matches_seed -isnot [bool] -or -not $taskRow.token_matches_seed -or
        $taskRow.phone_empty -isnot [bool] -or $taskRow.phone_empty -or
        $taskRow.password_empty -isnot [bool] -or $taskRow.password_empty -or
        $taskRow.token_empty -isnot [bool] -or $taskRow.token_empty) { return $false }
    if (-not (Test-TaskExactObjectFields $taskRow.fields @('areaCode','phone','password','lastLoginTime','token','isTimeout'))) { return $false }
    $taskFieldTypes = [ordered]@{ areaCode = 'number'; phone = 'string'; password = 'string'; lastLoginTime = 'number'; token = 'string'; isTimeout = 'boolean' }
    $taskFieldLengths = [ordered]@{ phone = 11; password = 8; token = 51 }
    foreach ($taskFieldName in $taskFieldTypes.Keys) {
        $taskField = Get-TaskObjectField $taskRow.fields $taskFieldName
        if (-not (Test-TaskExactObjectFields $taskField @('present','type','string_length_capped','string_length_was_capped','is_empty','matches_seed')) -or
            $taskField.present -isnot [bool] -or -not $taskField.present -or $taskField.type -cne $taskFieldTypes[$taskFieldName] -or
            $taskField.string_length_was_capped -isnot [bool] -or $taskField.string_length_was_capped) { return $false }
        if ($taskFieldTypes[$taskFieldName] -ceq 'string') {
            if ($taskField.string_length_capped -ne $taskFieldLengths[$taskFieldName] -or
                $taskField.is_empty -isnot [bool] -or $taskField.is_empty -or
                $taskField.matches_seed -isnot [bool] -or -not $taskField.matches_seed) { return $false }
        } elseif ($null -ne $taskField.string_length_capped -or $null -ne $taskField.is_empty -or $null -ne $taskField.matches_seed) {
            return $false
        }
    }
    if (-not (Test-TaskExactObjectFields $taskRow.unknown_field_type_counts @('string','boolean','number','null','array','object','other'))) { return $false }
    foreach ($taskTypeName in @('string','boolean','number','null','array','object','other')) {
        if ($taskRow.unknown_field_type_counts.$taskTypeName -ne 0) { return $false }
    }
    return $true
}

function Assert-RestoreLogoutVariant {
    param([byte[]]$Bytes, [object]$Seed, [string]$ExpectedSHA256, [long]$ExpectedBytes)
    if ($null -eq $Bytes -or $Bytes.Length -ne $ExpectedBytes -or $Bytes.Length -gt $taskMaximumCacheBytes) {
        throw 'Current cache does not match the pinned logout variant size.'
    }
    $taskSHA256 = Get-TaskBytesSha256 $Bytes
    if ($taskSHA256 -cne $ExpectedSHA256) { throw 'Current cache is not the exact pinned logout variant.' }
    if ($Bytes.Length -ge 3 -and $Bytes[0] -eq 239 -and $Bytes[1] -eq 187 -and $Bytes[2] -eq 191) {
        throw 'Pinned logout variant must not contain a UTF-8 BOM.'
    }
    $taskText = ConvertFrom-TaskUtf8Bytes $Bytes
    if (Test-TaskJsonHasDuplicateKeys $taskText) { throw 'Pinned logout cache contains duplicate keys.' }
    $taskRoot = ConvertFrom-TaskJsonStrict $taskText
    if (-not (Test-TaskExactObjectFields $taskRoot @('YS_SDK_TOKEN_KEY','YS_SDK_ACCOUNT'))) {
        throw 'Pinned logout cache root fields do not match the inspected state.'
    }
    $taskToken = Get-TaskObjectField $taskRoot 'YS_SDK_TOKEN_KEY'
    $taskAccountText = Get-TaskObjectField $taskRoot 'YS_SDK_ACCOUNT'
    if ($taskToken -isnot [string] -or $taskToken.Length -ne 0 -or $taskAccountText -isnot [string] -or
        (Test-TaskJsonHasDuplicateKeys $taskAccountText)) {
        throw 'Pinned logout cache token or account text is invalid.'
    }
    $taskNormalizedRoot = [ordered]@{
        YS_SDK_TOKEN_KEY = $Seed.sdk_token
        YS_SDK_ACCOUNT = $taskAccountText
    }
    $taskNormalizedText = ConvertTo-Json -InputObject $taskNormalizedRoot -Compress -Depth 4
    $null = Assert-TaskCachePayload $taskNormalizedText $Seed
    return [pscustomobject]@{
        cache_sha256 = $taskSHA256
        byte_count = [long]$Bytes.Length
        normalized_payload_valid = $true
    }
}

function Write-RestoreBytesCreateNew {
    param([string]$Path, [byte[]]$Bytes)
    if ($null -eq $Bytes) { throw 'Restore artifact bytes are missing.' }
    Assert-TaskPlainPath ([IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($Path)))
    $taskStream = [IO.File]::Open($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try {
        $taskStream.Write($Bytes, 0, $Bytes.Length)
        $taskStream.Flush($true)
    } finally {
        $taskStream.Dispose()
    }
}

function Assert-RestoreSiblingArtifactsAbsent {
    param([string]$StagePath, [string]$RollbackPath)
    if ((Test-Path -LiteralPath $StagePath) -or (Test-Path -LiteralPath $RollbackPath)) {
        throw 'Unique cache sibling artifact path already exists.'
    }
    return $true
}

function Invoke-RestoreAtomicReplace {
    param(
        [string]$TargetPath,
        [string]$StagePath,
        [string]$RollbackPath,
        [string]$ExpectedCurrentSHA256,
        [string]$ExpectedRestoredSHA256,
        [long]$MaximumBytes = 8192
    )
    $taskTargetFull = [IO.Path]::GetFullPath($TargetPath)
    $taskStageFull = [IO.Path]::GetFullPath($StagePath)
    $taskRollbackFull = [IO.Path]::GetFullPath($RollbackPath)
    $taskTargetDirectory = [IO.Path]::GetDirectoryName($taskTargetFull)
    if (-not [string]::Equals([IO.Path]::GetDirectoryName($taskStageFull), $taskTargetDirectory, [StringComparison]::OrdinalIgnoreCase) -or
        -not [string]::Equals([IO.Path]::GetDirectoryName($taskRollbackFull), $taskTargetDirectory, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Atomic replacement artifacts must be siblings of the fixed cache.'
    }
    Assert-TaskPlainPath $taskTargetDirectory
    Assert-TaskPlainPath $taskTargetFull
    Assert-TaskPlainPath $taskStageFull
    if (Test-Path -LiteralPath $taskRollbackFull) { throw 'Unique rollback artifact path already exists.' }
    $taskStageBytes = Read-TaskBoundedBytes $taskStageFull $MaximumBytes
    if ((Get-TaskBytesSha256 $taskStageBytes) -cne $ExpectedRestoredSHA256) { throw 'Staged restore payload hash mismatch.' }
    $taskTargetBytes = Read-TaskBoundedBytes $taskTargetFull $MaximumBytes
    if ((Get-TaskBytesSha256 $taskTargetBytes) -cne $ExpectedCurrentSHA256) { throw 'Current cache changed immediately before atomic replacement.' }
    Assert-TaskPlainPath $taskTargetFull
    Assert-TaskPlainPath $taskStageFull
    if (Test-Path -LiteralPath $taskRollbackFull) { throw 'Unique rollback artifact path already exists.' }
    [IO.File]::Replace($taskStageFull, $taskTargetFull, $taskRollbackFull)
    if (Test-Path -LiteralPath $taskStageFull) { throw 'Atomic replacement did not consume its owned staging file.' }
    $taskRestoredBytes = Read-TaskBoundedBytes $taskTargetFull $MaximumBytes
    $taskRollbackBytes = Read-TaskBoundedBytes $taskRollbackFull $MaximumBytes
    $taskRestoredSHA = Get-TaskBytesSha256 $taskRestoredBytes
    $taskRollbackSHA = Get-TaskBytesSha256 $taskRollbackBytes
    if ($taskRestoredSHA -cne $ExpectedRestoredSHA256 -or $taskRollbackSHA -cne $ExpectedCurrentSHA256) {
        throw 'Atomic replacement or rollback copy failed its whole-file hash check.'
    }
    return [pscustomobject]@{
        restored_sha256 = $taskRestoredSHA
        rollback_sha256 = $taskRollbackSHA
        stage_consumed = $true
        rollback_preserved = $true
    }
}

function Test-RestoreResult {
    param([object]$Result, [string]$ExpectedSeedSHA256, [string]$ExpectedRestoredSHA256, [long]$ExpectedRestoredBytes)
    $taskFields = @('format_version','mode','source_inspection_sha256','source_helper_status_sha256','ownership_receipt_sha256',
        'seed_sha256','current_cache_sha256_before','current_cache_bytes_before','backup_sha256','restored_cache_sha256',
        'restored_cache_bytes','logout_variant_verified','restore_completed','backup_copy_verified','atomic_replace_verified','rollback_backup_preserved','stage_consumed',
        'ownership_unchanged','clone_closed_before','clone_closed_after','post_restore_owned_cache_verified','sdk_acceptance_confirmed')
    if ($ExpectedSeedSHA256 -cnotmatch '\A[0-9a-f]{64}\z' -or $ExpectedRestoredSHA256 -cnotmatch '\A[0-9a-f]{64}\z' -or
        -not (Test-TaskExactObjectFields $Result $taskFields) -or
        -not (Test-TaskIntegerValue $Result.format_version) -or $Result.format_version -ne 1 -or $Result.mode -cne 'Restore' -or
        $Result.source_inspection_sha256 -cne $taskRestoreEvidenceStateSHA256 -or
        $Result.source_helper_status_sha256 -cne $taskRestoreEvidenceHelperSHA256 -or
        $Result.ownership_receipt_sha256 -cne $taskRestoreEvidenceReceiptSHA256 -or
        $Result.seed_sha256 -cne $ExpectedSeedSHA256 -or
        $Result.current_cache_sha256_before -cne $taskRestoreObservedCacheSHA256 -or
        $Result.backup_sha256 -cne $taskRestoreObservedCacheSHA256 -or
        -not (Test-TaskIntegerValue $Result.current_cache_bytes_before) -or [long]$Result.current_cache_bytes_before -ne $taskRestoreObservedCacheBytes -or
        $Result.restored_cache_sha256 -cne $ExpectedRestoredSHA256 -or
        -not (Test-TaskIntegerValue $Result.restored_cache_bytes) -or [long]$Result.restored_cache_bytes -ne $ExpectedRestoredBytes) { return $false }
    foreach ($taskTrueField in @('logout_variant_verified','restore_completed','backup_copy_verified','atomic_replace_verified','rollback_backup_preserved','stage_consumed',
        'ownership_unchanged','clone_closed_before','clone_closed_after','post_restore_owned_cache_verified')) {
        if ($Result.$taskTrueField -isnot [bool] -or -not $Result.$taskTrueField) { return $false }
    }
    if ($Result.sdk_acceptance_confirmed -isnot [bool] -or $Result.sdk_acceptance_confirmed) { return $false }
    return $true
}

function Test-RestoreRunDirectory {
    param([string]$CandidateRunId, [string]$RunPath)
    if ($CandidateRunId -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z') { return $false }
    $taskExpectedRun = Join-Path $taskOutputParent ('sdk-cache-restore-' + $CandidateRunId)
    return [string]::Equals([IO.Path]::GetFullPath($RunPath), [IO.Path]::GetFullPath($taskExpectedRun), [StringComparison]::OrdinalIgnoreCase)
}

function Assert-RestoreParentRunIsEmpty {
    param([string]$CandidateRunId, [string]$RunPath, [string]$TemporaryPath)
    if (-not (Test-RestoreRunDirectory $CandidateRunId $RunPath)) { throw 'Restore run path is not parent-managed.' }
    Assert-TaskPlainPath $RunPath
    Assert-TaskPlainPath $TemporaryPath
    if (-not [string]::Equals([IO.Path]::GetFullPath($TemporaryPath), [IO.Path]::GetFullPath((Join-Path $RunPath 'temp')), [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Restore temporary path is not parent-managed.'
    }
    $taskRunItems = @(Get-ChildItem -LiteralPath $RunPath -Force -ErrorAction Stop)
    if ($taskRunItems.Count -ne 1 -or $taskRunItems[0].Name -cne 'temp' -or $taskRunItems[0] -isnot [IO.DirectoryInfo]) {
        throw 'Restore run directory must contain only its temporary directory.'
    }
    if (@(Get-ChildItem -LiteralPath $TemporaryPath -Force -ErrorAction Stop).Count -ne 0) {
        throw 'Restore temporary directory must be empty.'
    }
}

function Invoke-RestoreChild {
    param([string]$ChildRunId, [string]$ChildSeedSHA, [string]$ChildToolSHA)
    $script:taskRestoreStage = 'child_preconditions'
    $script:taskRestoreRun = Join-Path $taskOutputParent ('sdk-cache-restore-' + $ChildRunId)
    $taskTemporary = Join-Path $script:taskRestoreRun 'temp'
    try {
        if ($ChildRunId -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
            $ChildSeedSHA -cne 'cdb21a6e8d27f1de4849db5b7667a953329855106410a3c06674e93d03ac614d' -or
            $ChildToolSHA -cnotmatch '\A[0-9a-f]{64}\z') { throw 'Restore child identifiers are invalid.' }
        if (-not (Test-RestoreRunDirectory $ChildRunId $script:taskRestoreRun)) { throw 'Restore child run path is invalid.' }
        Assert-RestoreParentRunIsEmpty $ChildRunId $script:taskRestoreRun $taskTemporary
        foreach ($taskName in @('result.json','failure.json','parent-failure.json','helper-status.json')) {
            if (Test-Path -LiteralPath (Join-Path $script:taskRestoreRun $taskName)) { throw 'Restore child output path already exists.' }
        }
        $script:taskRestoreStage = 'wrapper_hash'
        $taskWrapperBytes = Read-CacheStateSourceBytes $taskRestoreSelf 1048576
        $taskWrapperSHA = Get-CacheStateSHA256 $taskWrapperBytes
        if ($taskWrapperSHA -cne $ChildToolSHA) { throw 'Restore wrapper changed after parent snapshot.' }

        $script:taskRestoreStage = 'evidence_binding'
        Assert-TaskPlainPath $taskOutputParent
        $taskEvidenceRun = Join-Path $taskOutputParent ('sdk-cache-state-' + $taskRestoreEvidenceRunId)
        $taskEvidenceStatePath = Join-Path $taskEvidenceRun 'state.json'
        $taskEvidenceHelperPath = Join-Path $taskEvidenceRun 'helper-status.json'
        $taskStateBytes = Read-TaskBoundedBytes $taskEvidenceStatePath $taskRestoreMaximumReportBytes
        $taskStateSHA = Get-TaskBytesSha256 $taskStateBytes
        $taskStateText = ConvertFrom-TaskUtf8Bytes $taskStateBytes
        $taskState = ConvertFrom-TaskJsonStrict $taskStateText
        $taskHelperBytes = Read-TaskBoundedBytes $taskEvidenceHelperPath 8192
        $taskHelperSHA = Get-TaskBytesSha256 $taskHelperBytes
        $taskHelperStatus = ConvertFrom-TaskJsonStrict (ConvertFrom-TaskUtf8Bytes $taskHelperBytes)
        if (-not (Test-RestoreEvidenceMetadata $taskState $taskStateSHA $taskHelperStatus $taskHelperSHA $taskRestoreEvidenceReceiptSHA256)) {
            throw 'Pinned SDK cache inspection evidence does not match the approved restore case.'
        }

        $script:taskRestoreStage = 'lab_identity'
        Assert-TaskPlainPath $taskLabRoot
        Assert-TaskPlainPath $taskDataRoot
        Assert-TaskPlainPath $taskSeedPath
        Assert-TaskPlainPath $taskOwnershipPath
        $taskOwner = Get-TaskOwner
        Assert-TaskCloneClosed
        $taskSeed = Read-TaskSeed $ChildSeedSHA
        if ($taskSeed.origin -cne 'generated-local-sdk-cache' -or $taskSeed.app -ne 307 -or
            $taskSeed.resource -ne 321 -or $taskSeed.version -cne '5.3.1' -or
            $taskSeed.seed_id -cne $taskState.seed_id) { throw 'Pinned local seed provenance failed.' }
        $taskProfileState = Get-TaskActualProfileState $taskOwner.sid $taskTemporary
        $script:taskRestoreStage = 'ownership_snapshot'
        $taskReceiptBytes = Read-TaskBoundedBytes $taskOwnershipPath 8192
        $taskReceiptSHA = Get-TaskBytesSha256 $taskReceiptBytes
        if ($taskReceiptSHA -cne $taskRestoreEvidenceReceiptSHA256) { throw 'SDK cache ownership receipt changed since inspection.' }
        $taskReceipt = Get-TaskOwnershipReceipt $taskSeed $ChildSeedSHA $taskProfileState $taskRestoreFrozenSHA256
        $taskReceiptBytesAfter = Read-TaskBoundedBytes $taskOwnershipPath 8192
        if ((Get-TaskBytesSha256 $taskReceiptBytesAfter) -cne $taskReceiptSHA) { throw 'Ownership receipt changed during restore preflight.' }
        $taskRestoredBytes = New-TaskCacheBytes $taskSeed
        $taskRestoredSHA = Get-TaskBytesSha256 $taskRestoredBytes
        if ($taskRestoredSHA -cne $taskReceipt.cache_content_sha256) { throw 'Seed-generated payload does not match the original owned cache.' }
        $taskRestoredText = ConvertFrom-TaskUtf8Bytes $taskRestoredBytes
        $null = Assert-TaskCachePayload $taskRestoredText $taskSeed

        $script:taskRestoreStage = 'cache_preflight'
        Assert-TaskCloneClosed
        $taskCurrentBytes = Read-TaskBoundedBytes $taskExpectedCachePath $taskMaximumCacheBytes
        $taskLogoutSummary = Assert-RestoreLogoutVariant $taskCurrentBytes $taskSeed $taskRestoreObservedCacheSHA256 $taskRestoreObservedCacheBytes
        $taskBackupPath = Join-Path $script:taskRestoreRun 'backup.bin'
        Write-RestoreBytesCreateNew $taskBackupPath $taskCurrentBytes
        Assert-TaskPlainPath $taskBackupPath
        $taskBackupBytes = Read-TaskBoundedBytes $taskBackupPath $taskMaximumCacheBytes
        $taskBackupSHA = Get-TaskBytesSha256 $taskBackupBytes
        if ($taskBackupSHA -cne $taskLogoutSummary.cache_sha256 -or $taskBackupBytes.Length -ne $taskRestoreObservedCacheBytes) {
            throw 'Run backup copy failed its whole-file verification.'
        }

        $script:taskRestoreStage = 'atomic_replace'
        $taskRestoreNonce = [Guid]::NewGuid().ToString('D').ToLowerInvariant()
        $taskStagePath = Join-Path $taskExpectedSdkDirectory ('.ys_prefs.restore-stage-' + $ChildRunId + '-' + $taskRestoreNonce + '.tmp')
        $taskRollbackPath = Join-Path $taskExpectedSdkDirectory ('.ys_prefs.restore-rollback-' + $ChildRunId + '-' + $taskRestoreNonce + '.bak')
        $null = Assert-RestoreSiblingArtifactsAbsent $taskStagePath $taskRollbackPath
        Write-RestoreBytesCreateNew $taskStagePath $taskRestoredBytes
        $taskStageBytes = Read-TaskBoundedBytes $taskStagePath $taskMaximumCacheBytes
        if ((Get-TaskBytesSha256 $taskStageBytes) -cne $taskRestoredSHA) { throw 'Staged restore payload failed verification.' }

        Assert-TaskCloneClosed
        $taskReceiptBytesBeforeReplace = Read-TaskBoundedBytes $taskOwnershipPath 8192
        if ((Get-TaskBytesSha256 $taskReceiptBytesBeforeReplace) -cne $taskReceiptSHA) { throw 'Ownership receipt changed immediately before replacement.' }
        $taskCurrentBytesBeforeReplace = Read-TaskBoundedBytes $taskExpectedCachePath $taskMaximumCacheBytes
        if ((Get-TaskBytesSha256 $taskCurrentBytesBeforeReplace) -cne $taskRestoreObservedCacheSHA256) {
            throw 'Cache changed immediately before replacement.'
        }
        $taskAtomicResult = Invoke-RestoreAtomicReplace $taskExpectedCachePath $taskStagePath $taskRollbackPath `
            $taskRestoreObservedCacheSHA256 $taskRestoredSHA $taskMaximumCacheBytes
        $taskReceiptBytesAfterReplace = Read-TaskBoundedBytes $taskOwnershipPath 8192
        if ((Get-TaskBytesSha256 $taskReceiptBytesAfterReplace) -cne $taskReceiptSHA) { throw 'Ownership receipt changed during replacement.' }
        Assert-TaskCloneClosed
        $taskPostRestoreSHA = Assert-TaskOwnedCacheUnchanged $taskSeed $taskReceipt
        if ($taskPostRestoreSHA -cne $taskRestoredSHA -or -not $taskAtomicResult.rollback_preserved -or
            $taskAtomicResult.rollback_sha256 -cne $taskRestoreObservedCacheSHA256 -or -not $taskAtomicResult.stage_consumed) {
            throw 'Restored cache failed its frozen ownership or rollback verification.'
        }
        $script:taskRestoreStage = 'result_write'
        $taskResult = [ordered]@{
            format_version = 1
            mode = 'Restore'
            source_inspection_sha256 = $taskStateSHA
            source_helper_status_sha256 = $taskHelperSHA
            ownership_receipt_sha256 = $taskReceiptSHA
            seed_sha256 = $ChildSeedSHA
            current_cache_sha256_before = $taskLogoutSummary.cache_sha256
            current_cache_bytes_before = $taskLogoutSummary.byte_count
            backup_sha256 = $taskBackupSHA
            restored_cache_sha256 = $taskPostRestoreSHA
            restored_cache_bytes = [long]$taskRestoredBytes.Length
            logout_variant_verified = $true
            restore_completed = $true
            backup_copy_verified = $true
            atomic_replace_verified = $true
            rollback_backup_preserved = $true
            stage_consumed = $true
            ownership_unchanged = $true
            clone_closed_before = $true
            clone_closed_after = $true
            post_restore_owned_cache_verified = $true
            sdk_acceptance_confirmed = $false
        }
        if (-not (Test-RestoreResult $taskResult $ChildSeedSHA $taskRestoredSHA ([long]$taskRestoredBytes.Length))) {
            throw 'Restore result failed its safe report contract.'
        }
        Write-TaskJsonCreateNew (Join-Path $script:taskRestoreRun 'result.json') $taskResult
    } catch {
        Write-TaskFailure $script:taskRestoreRun 'failure.json' 'SDK_CACHE_RESTORE_CHILD_FAILED' $script:taskRestoreStage $_
        throw
    }
}

function Invoke-RestoreParent {
    $script:taskRestoreStage = 'parent_preconditions'
    Assert-TaskPlainPath $taskLabRoot
    Assert-TaskPlainPath $taskDataRoot
    Assert-TaskPlainPath $taskOutputParent
    Assert-TaskPlainPath $taskSeedPath
    Assert-TaskPlainPath $taskOwnershipPath
    $taskOwner = Get-TaskOwner
    Assert-TaskCloneClosed
    $script:taskRestoreStage = 'seed_snapshot'
    $taskSeedBytes = Read-TaskBoundedBytes $taskSeedPath $taskMaximumSeedBytes
    $taskSeedSHA = Get-TaskBytesSha256 $taskSeedBytes
    $taskSeed = Read-TaskSeed $taskSeedSHA
    if ($taskSeedSHA -cne 'cdb21a6e8d27f1de4849db5b7667a953329855106410a3c06674e93d03ac614d' -or
        $taskSeed.origin -cne 'generated-local-sdk-cache' -or $taskSeed.app -ne 307 -or
        $taskSeed.resource -ne 321 -or $taskSeed.version -cne '5.3.1' -or
        $taskSeed.seed_id -cne '2ae8ca00-628e-4eee-b2d7-81dc17fb33e8') { throw 'Pinned local seed provenance failed.' }

    $script:taskRestoreStage = 'evidence_binding'
    $taskEvidenceRun = Join-Path $taskOutputParent ('sdk-cache-state-' + $taskRestoreEvidenceRunId)
    $taskEvidenceStatePath = Join-Path $taskEvidenceRun 'state.json'
    $taskEvidenceHelperPath = Join-Path $taskEvidenceRun 'helper-status.json'
    $taskStateBytes = Read-TaskBoundedBytes $taskEvidenceStatePath $taskRestoreMaximumReportBytes
    $taskStateSHA = Get-TaskBytesSha256 $taskStateBytes
    $taskState = ConvertFrom-TaskJsonStrict (ConvertFrom-TaskUtf8Bytes $taskStateBytes)
    $taskHelperBytes = Read-TaskBoundedBytes $taskEvidenceHelperPath 8192
    $taskHelperSHA = Get-TaskBytesSha256 $taskHelperBytes
    $taskHelperStatus = ConvertFrom-TaskJsonStrict (ConvertFrom-TaskUtf8Bytes $taskHelperBytes)
    $taskReceiptBytes = Read-TaskBoundedBytes $taskOwnershipPath 8192
    $taskReceiptSHA = Get-TaskBytesSha256 $taskReceiptBytes
    if (-not (Test-RestoreEvidenceMetadata $taskState $taskStateSHA $taskHelperStatus $taskHelperSHA $taskReceiptSHA)) {
        throw 'Pinned inspection, helper, or ownership evidence does not match the approved restore case.'
    }
    Assert-TaskCloneClosed

    $script:taskRestoreStage = 'run_create'
    $taskRunId = [Guid]::NewGuid().ToString('D').ToLowerInvariant()
    $script:taskRestoreRun = Join-Path $taskOutputParent ('sdk-cache-restore-' + $taskRunId)
    if (Test-Path -LiteralPath $script:taskRestoreRun) { throw 'A unique restore run directory is required.' }
    New-Item -Path $script:taskRestoreRun -ItemType Directory | Out-Null
    Assert-TaskPlainPath $script:taskRestoreRun
    $taskTemporary = Join-Path $script:taskRestoreRun 'temp'
    New-Item -Path $taskTemporary -ItemType Directory | Out-Null
    Assert-TaskPlainPath $taskTemporary
    Assert-RestoreParentRunIsEmpty $taskRunId $script:taskRestoreRun $taskTemporary
    Write-Output ('Run directory: ' + $script:taskRestoreRun)

    $taskWrapperSHA = Get-CacheStateSHA256 (Read-CacheStateSourceBytes $taskRestoreSelf 1048576)
    $taskCredential = $null
    $taskProcess = $null
    try {
        $script:taskRestoreStage = 'credential'
        $taskAccountName = [Environment]::MachineName + '\AGLocalLab'
        $taskCredential = Get-Credential -UserName $taskAccountName -Message 'Enter only the isolated AGLocalLab account password'
        if ($null -eq $taskCredential -or $taskCredential.UserName -cne $taskAccountName) {
            throw 'Lab credential prompt was cancelled or the account did not match.'
        }
        Assert-TaskCloneClosed
        $script:taskRestoreStage = 'helper_start'
        $taskStartInfo = New-Object Diagnostics.ProcessStartInfo
        $taskStartInfo.FileName = $taskShell
        $taskStartInfo.Arguments = '-NoProfile -NonInteractive -EP Bypass -File "' + $taskRestoreSelf + '" -Mode Restore -Child -RunId ' + $taskRunId + ' -SeedSHA ' + $taskSeedSHA + ' -ToolSHA ' + $taskWrapperSHA
        $taskStartInfo.UseShellExecute = $false
        $taskStartInfo.LoadUserProfile = $true
        $taskStartInfo.WorkingDirectory = $taskLabRoot
        $taskStartInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
        $taskStartInfo.CreateNoWindow = $true
        $taskStartInfo.RedirectStandardOutput = $true
        $taskStartInfo.RedirectStandardError = $true
        Set-TaskHelperEnvironment $taskStartInfo $taskExpectedProfile $taskTemporary
        $taskStartInfo.Domain = [Environment]::MachineName
        $taskStartInfo.UserName = 'AGLocalLab'
        $taskStartInfo.Password = $taskCredential.Password
        $taskProcess = New-Object Diagnostics.Process
        $taskProcess.StartInfo = $taskStartInfo
        if (-not $taskProcess.Start()) { throw 'Credentialed cache restore helper did not start.' }
        $taskCredential.Password.Dispose()
        $script:taskRestoreStage = 'helper_wait'
        $taskStdoutTask = $taskProcess.StandardOutput.ReadToEndAsync()
        $taskStderrTask = $taskProcess.StandardError.ReadToEndAsync()
        if (-not $taskProcess.WaitForExit(60000)) { throw 'Cache restore helper timed out; do not retry while it may still be active.' }
        $taskProcess.WaitForExit()
        $null = $taskStdoutTask.Result
        $null = $taskStderrTask.Result
        $taskExitCode = [int]$taskProcess.ExitCode
        Write-TaskJsonCreateNew (Join-Path $script:taskRestoreRun 'helper-status.json') ([ordered]@{
            format_version = 1
            mode = 'Restore'
            helper_exit_code = $taskExitCode
        })
        if ($taskExitCode -ne 0 -or (Test-Path -LiteralPath (Join-Path $script:taskRestoreRun 'failure.json')) -or
            -not (Test-Path -LiteralPath (Join-Path $script:taskRestoreRun 'result.json') -PathType Leaf)) {
            throw 'Cache restore helper did not complete; inspect safe run metadata.'
        }
        $script:taskRestoreStage = 'result_verify'
        Assert-TaskPlainPath $script:taskRestoreRun
        $taskResultBytes = Read-TaskBoundedBytes (Join-Path $script:taskRestoreRun 'result.json') 16384
        $taskResult = ConvertFrom-TaskJsonStrict (ConvertFrom-TaskUtf8Bytes $taskResultBytes)
        $taskOwnedBytes = New-TaskCacheBytes $taskSeed
        $taskOwnedSHA = Get-TaskBytesSha256 $taskOwnedBytes
        if (-not (Test-RestoreResult $taskResult $taskSeedSHA $taskOwnedSHA ([long]$taskOwnedBytes.Length))) {
            throw 'Cache restore result failed the parent safe receipt contract.'
        }
        $taskBackupBytes = Read-TaskBoundedBytes (Join-Path $script:taskRestoreRun 'backup.bin') $taskMaximumCacheBytes
        if ((Get-TaskBytesSha256 $taskBackupBytes) -cne $taskRestoreObservedCacheSHA256 -or
            $taskBackupBytes.Length -ne $taskRestoreObservedCacheBytes) { throw 'Run backup artifact failed the parent hash check.' }
        $taskReceiptBytesAfter = Read-TaskBoundedBytes $taskOwnershipPath 8192
        if ((Get-TaskBytesSha256 $taskReceiptBytesAfter) -cne $taskReceiptSHA) { throw 'Ownership receipt changed during restore.' }
        Assert-TaskCloneClosed
        $taskStateBytesAfter = Read-TaskBoundedBytes $taskEvidenceStatePath $taskRestoreMaximumReportBytes
        $taskHelperBytesAfter = Read-TaskBoundedBytes $taskEvidenceHelperPath 8192
        if ((Get-TaskBytesSha256 $taskStateBytesAfter) -cne $taskRestoreEvidenceStateSHA256 -or
            (Get-TaskBytesSha256 $taskHelperBytesAfter) -cne $taskRestoreEvidenceHelperSHA256) {
            throw 'Pinned inspection evidence changed during restore.'
        }
    } catch {
        if ($null -ne $script:taskRestoreRun -and (Test-Path -LiteralPath $script:taskRestoreRun -PathType Container)) {
            Write-TaskFailure $script:taskRestoreRun 'parent-failure.json' 'SDK_CACHE_RESTORE_PARENT_FAILED' $script:taskRestoreStage $_
        }
        throw 'Cache restore failed; inspect safe run metadata.'
    } finally {
        if ($null -ne $taskProcess) { $taskProcess.Dispose() }
        if ($null -ne $taskCredential) { $taskCredential.Password.Dispose() }
    }
}

try {
    $taskInspectorImport = Import-RestoreInspectorDefinitions $taskRestoreInspectorPath $taskRestoreInspectorSHA256
    . $taskInspectorImport
    $taskFrozenImport = Import-CacheStateFrozenDefinitions $taskRestoreFrozenPath $taskRestoreFrozenSHA256
    . $taskFrozenImport
    if ($taskScript -cne $taskRestoreFrozenPath -or $taskExpectedCachePath -cne 'C:\Users\AGLocalLab\AppData\LocalLow\yongshi\AetherGazer\ys_prefs.json') {
        throw 'Frozen initializer assignments do not match the audited fixed paths.'
    }
    if ($Mode -eq 'Preview') {
        if ($Child -or $RunId -or $SeedSHA -or $ToolSHA) { throw 'Preview mode accepts no parent-managed values.' }
        [ordered]@{
            format_version = 1
            mode = 'Preview'
            inspector_sha256 = $taskRestoreInspectorSHA256
            frozen_initializer_sha256 = $taskRestoreFrozenSHA256
            frozen_helper_ast_valid = $true
            inspection_evidence_read = $false
            lab_owner_read = $false
            seed_read = $false
            profile_cache_read = $false
            registry_read = $false
            registry_written = $false
            cache_written = $false
            client_started = $false
            sdk_acceptance_confirmed = $false
        } | ConvertTo-Json -Compress
        exit 0
    }
    if ($Child) {
        if ($RunId -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
            $SeedSHA -cnotmatch '\A[0-9a-f]{64}\z' -or $ToolSHA -cnotmatch '\A[0-9a-f]{64}\z') {
            throw 'Restore child requires parent-managed identifiers.'
        }
        Invoke-RestoreChild $RunId $SeedSHA $ToolSHA
        exit 0
    }
    if ($RunId -or $SeedSHA -or $ToolSHA) { throw 'Run, seed, and tool identifiers are parent-managed.' }
    Invoke-RestoreParent
} catch {
    if ($null -ne $script:taskRestoreRun -and (Test-Path -LiteralPath $script:taskRestoreRun -PathType Container)) {
        if ($Child) {
            Write-TaskFailure $script:taskRestoreRun 'failure.json' 'SDK_CACHE_RESTORE_CHILD_FAILED' $script:taskRestoreStage $_
        } else {
            Write-TaskFailure $script:taskRestoreRun 'parent-failure.json' 'SDK_CACHE_RESTORE_PARENT_FAILED' $script:taskRestoreStage $_
        }
    }
    $taskSafeFailure = [ordered]@{
        code = 'SDK_CACHE_RESTORE_FAILED'
        stage = $script:taskRestoreStage
        metadata = [ordered]@{
            script_line = [int]$_.InvocationInfo.ScriptLineNumber
            error_category = $_.CategoryInfo.Category.ToString()
            exception_hresult = [int]$_.Exception.HResult
        }
    }
    [Console]::Error.WriteLine((ConvertTo-Json -InputObject $taskSafeFailure -Compress -Depth 4))
    exit 1
}
