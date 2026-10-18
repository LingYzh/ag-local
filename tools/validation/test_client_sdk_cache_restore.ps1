$ErrorActionPreference = 'Stop'
$taskTestLabRoot = 'D:\ag-local'
$taskRestoreToolPath = Join-Path $taskTestLabRoot 'tools\lab\restore-client-sdk-cache.ps1'
$taskInspectorPath = Join-Path $taskTestLabRoot 'tools\lab\inspect-client-sdk-cache-state.ps1'
$taskFrozenPath = Join-Path $taskTestLabRoot 'tools\lab\initialize-client-sdk-cache.ps1'
$taskFrozenSHA256 = 'b4235180eb50ace9ee9c359a9cacb5119b1978cff29cef2936c24b230e8d111e'
$taskInspectorSHA256 = '28b5ab5058b992b86c41854870590d9ea564f15d49ac43b0b3112ea9008bff84'
$taskStateSHA256 = '4d6a482038a695e8046b68d50bbbc2b8bc131c468d2aeed3ecf7d866128d0a51'
$taskHelperSHA256 = '22c9be8a2794cf0d057c51b12e3b21c5caa388cb7bdd717ce493930e63c09b66'
$taskReceiptSHA256 = 'f86f76b83be70ece658d991dbf99c565d2d4a9521724cf8223791bdb2c1ecc7a'
$taskObservedCacheSHA256 = '4ebc2ada22db16e02298a75d2c03bd47fb7f6b79978b94b0adb46dc85bed5f67'
$taskObservedCacheBytes = 232
$taskMaximumCacheBytes = 8192
$script:taskTestCount = 0
$script:taskRestoreEvidenceStateSHA256 = $taskStateSHA256
$script:taskRestoreEvidenceHelperSHA256 = $taskHelperSHA256
$script:taskRestoreEvidenceReceiptSHA256 = $taskReceiptSHA256
$script:taskRestoreFrozenSHA256 = $taskFrozenSHA256
$script:taskRestoreInspectorSHA256 = $taskInspectorSHA256
$script:taskRestoreObservedCacheSHA256 = $taskObservedCacheSHA256
$script:taskRestoreObservedCacheBytes = $taskObservedCacheBytes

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

function Assert-TestThrows {
    param([scriptblock]$Action, [string]$Name)
    $script:taskTestCount++
    try {
        $null = & $Action
    } catch {
        return
    }
    throw ('FAIL: ' + $Name)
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
    param([string]$Text)
    $taskEncoding = New-Object Text.UTF8Encoding($false, $true)
    return ,$taskEncoding.GetBytes($Text)
}

function New-TestAccount {
    param([object]$Seed, [System.Collections.IDictionary]$Overrides)
    $taskAccount = [ordered]@{
        areaCode = 86
        phone = $Seed.phone
        password = $Seed.password
        lastLoginTime = [long]$Seed.created_unix_ms
        token = $Seed.sdk_token
        isTimeout = $false
    }
    if ($null -ne $Overrides) {
        foreach ($taskKey in $Overrides.Keys) { $taskAccount[$taskKey] = $Overrides[$taskKey] }
    }
    return $taskAccount
}

function New-TestLogoutBytes {
    param([object]$Seed, [object]$TopToken, [System.Collections.IDictionary]$Account, [switch]$AddRootField, [switch]$DropAccount)
    $taskAccountText = ConvertTo-Json -InputObject ([object[]]@($Account)) -Compress -Depth 4
    $taskRoot = [ordered]@{ YS_SDK_TOKEN_KEY = $TopToken }
    if (-not $DropAccount) { $taskRoot.YS_SDK_ACCOUNT = $taskAccountText }
    if ($AddRootField) { $taskRoot.synthetic_unknown = 'synthetic-unknown-root' }
    return ,(New-TestUtf8Bytes (ConvertTo-Json -InputObject $taskRoot -Compress -Depth 4))
}

function New-TestEvidenceState {
    $taskTokenSummary = [ordered]@{
        present = $true
        type = 'string'
        string_length_capped = 0
        string_length_was_capped = $false
        is_empty = $true
        matches_seed = $false
        foreign_nonempty = $false
    }
    $taskFieldSummaries = [ordered]@{}
    $taskFieldDefinitions = @(
        @('areaCode','number',$null,$null,$null),
        @('phone','string',11,$false,$true),
        @('password','string',8,$false,$true),
        @('lastLoginTime','number',$null,$null,$null),
        @('token','string',51,$false,$true),
        @('isTimeout','boolean',$null,$null,$null)
    )
    foreach ($taskDefinition in $taskFieldDefinitions) {
        $taskMatchesSeed = $null
        $taskIsEmpty = $null
        if ($taskDefinition[1] -ceq 'string') {
            $taskMatchesSeed = [bool]$taskDefinition[4]
            $taskIsEmpty = $false
        }
        $taskFieldSummaries[$taskDefinition[0]] = [ordered]@{
            present = $true
            type = $taskDefinition[1]
            string_length_capped = $taskDefinition[2]
            string_length_was_capped = $(if ($taskDefinition[1] -ceq 'string') { $false } else { $false })
            is_empty = $taskIsEmpty
            matches_seed = $taskMatchesSeed
        }
    }
    $taskUnknownCounts = [ordered]@{ string = 0; boolean = 0; number = 0; null = 0; array = 0; object = 0; other = 0 }
    $taskRow = [ordered]@{
        row_is_object = $true
        recognized_field_count = 6
        unknown_field_count = 0
        unknown_field_type_counts = $taskUnknownCounts
        fields = $taskFieldSummaries
        phone_matches_seed = $true
        password_matches_seed = $true
        token_matches_seed = $true
        phone_empty = $false
        password_empty = $false
        token_empty = $false
    }
    $taskCache = [ordered]@{
        present = $true
        bytes = 232
        sha256 = '4ebc2ada22db16e02298a75d2c03bd47fb7f6b79978b94b0adb46dc85bed5f67'
        hash_matches_original_owned_receipt = $false
        utf8_bom = $false
        classification = 'parseable_sdk_prefs'
        root_key_count = 2
        unknown_root_key_count = 0
        token = $taskTokenSummary
        account = [ordered]@{
            classification = 'parseable_account_array'
            present = $true
            type = 'string'
            array_count = 1
            row_count_capped = $false
            nonobject_row_count = 0
            rows = @($taskRow)
        }
    }
    return [ordered]@{
        format_version = 1
        mode = 'Inspect'
        cache_semantics = 'observed-private-state-only'
        sdk_acceptance_confirmed = $false
        actual_identity_verified = $true
        clone_closed_before = $true
        clone_closed_after = $true
        seed_source_pinned = $true
        seed_sha256 = 'cdb21a6e8d27f1de4849db5b7667a953329855106410a3c06674e93d03ac614d'
        seed_id = '2ae8ca00-628e-4eee-b2d7-81dc17fb33e8'
        initializer_sha256 = 'b4235180eb50ace9ee9c359a9cacb5119b1978cff29cef2936c24b230e8d111e'
        wrapper_sha256 = '28b5ab5058b992b86c41854870590d9ea564f15d49ac43b0b3112ea9008bff84'
        ownership_receipt_sha256 = 'f86f76b83be70ece658d991dbf99c565d2d4a9521724cf8223791bdb2c1ecc7a'
        cache = $taskCache
    }
}

function New-TestValidRestoreResult {
    param([string]$SeedSHA256, [string]$RestoredSHA256, [long]$RestoredBytes)
    return [ordered]@{
        format_version = 1
        mode = 'Restore'
        source_inspection_sha256 = $taskStateSHA256
        source_helper_status_sha256 = $taskHelperSHA256
        ownership_receipt_sha256 = $taskReceiptSHA256
        seed_sha256 = $SeedSHA256
        current_cache_sha256_before = $taskObservedCacheSHA256
        current_cache_bytes_before = $taskObservedCacheBytes
        backup_sha256 = $taskObservedCacheSHA256
        restored_cache_sha256 = $RestoredSHA256
        restored_cache_bytes = $RestoredBytes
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
}

$taskToolBytes = [IO.File]::ReadAllBytes($taskRestoreToolPath)
$taskToolIsAscii = $true
foreach ($taskByte in $taskToolBytes) { if ($taskByte -gt 127) { $taskToolIsAscii = $false; break } }
Assert-TestTrue $taskToolIsAscii 'restore tool source is ASCII'
$taskToolAst = Get-TestParsedAst $taskRestoreToolPath
$taskFrozenAst = Get-TestParsedAst $taskFrozenPath
$taskInspectorAst = Get-TestParsedAst $taskInspectorPath
$taskFrozenHash = Get-TestSHA256 ([IO.File]::ReadAllBytes($taskFrozenPath))
$taskInspectorHash = Get-TestSHA256 ([IO.File]::ReadAllBytes($taskInspectorPath))
Assert-TestEqual $taskFrozenHash $taskFrozenSHA256 'frozen initializer source pin'
Assert-TestEqual $taskInspectorHash $taskInspectorSHA256 'inspector source pin'
$taskFrozenFunctions = Get-TestFunctionNodes $taskFrozenAst
Assert-TestEqual $taskFrozenFunctions.Count 29 'frozen helper definition count'
$taskFrozenPureNames = @('Assert-TaskPlainPath','Test-TaskIntegerValue','Test-TaskExactObjectFields','Get-TaskObjectField',
    'Test-TaskJsonHasDuplicateKeys','ConvertFrom-TaskJsonStrict','Assert-TaskCachePayload','Get-TaskBytesSha256',
    'Read-TaskBoundedBytes','ConvertFrom-TaskUtf8Bytes','New-TaskCacheBytes')
. (New-TestFunctionImportBlock $taskFrozenAst $taskFrozenPureNames)
$taskRestorePureNames = @('Test-RestoreEvidenceMetadata','Assert-RestoreLogoutVariant','Write-RestoreBytesCreateNew',
    'Assert-RestoreSiblingArtifactsAbsent','Invoke-RestoreAtomicReplace','Test-RestoreResult')
. (New-TestFunctionImportBlock $taskToolAst $taskRestorePureNames)

$taskSeed = [pscustomobject]@{
    seed_id = '00000000-0000-4000-8000-000000000001'
    sdk_token = 'synthetic-seed-token-001'
    phone = '15550000001'
    password = 'synthetic-pass-01'
    created_unix_ms = [long]1700000000000
}
$taskGoodAccount = New-TestAccount $taskSeed $null
$taskLogoutBytes = New-TestLogoutBytes $taskSeed '' $taskGoodAccount
$taskLogoutSHA = Get-TaskBytesSha256 $taskLogoutBytes
$taskLogoutSummary = Assert-RestoreLogoutVariant $taskLogoutBytes $taskSeed $taskLogoutSHA ([long]$taskLogoutBytes.Length)
Assert-TestEqual $taskLogoutSummary.cache_sha256 $taskLogoutSHA 'known logout variant whole-file hash'
Assert-TestEqual $taskLogoutSummary.byte_count $taskLogoutBytes.Length 'known logout variant byte count'
Assert-TestEqual $taskLogoutSummary.normalized_payload_valid $true 'known logout variant matches frozen payload contract'

$taskExtraRootBytes = New-TestLogoutBytes $taskSeed '' $taskGoodAccount -AddRootField
Assert-TestThrows { Assert-RestoreLogoutVariant $taskExtraRootBytes $taskSeed (Get-TaskBytesSha256 $taskExtraRootBytes) ([long]$taskExtraRootBytes.Length) } 'extra root key rejected'
$taskForeignBytes = New-TestLogoutBytes $taskSeed 'synthetic-foreign-token' $taskGoodAccount
Assert-TestThrows { Assert-RestoreLogoutVariant $taskForeignBytes $taskSeed (Get-TaskBytesSha256 $taskForeignBytes) ([long]$taskForeignBytes.Length) } 'foreign top token rejected'
$taskForeignPhoneAccount = New-TestAccount $taskSeed ([ordered]@{ phone = '15550000099' })
$taskForeignPhoneBytes = New-TestLogoutBytes $taskSeed '' $taskForeignPhoneAccount
Assert-TestThrows { Assert-RestoreLogoutVariant $taskForeignPhoneBytes $taskSeed (Get-TaskBytesSha256 $taskForeignPhoneBytes) ([long]$taskForeignPhoneBytes.Length) } 'foreign account phone rejected'
$taskForeignPasswordAccount = New-TestAccount $taskSeed ([ordered]@{ password = 'synthetic-foreign-pass' })
$taskForeignPasswordBytes = New-TestLogoutBytes $taskSeed '' $taskForeignPasswordAccount
Assert-TestThrows { Assert-RestoreLogoutVariant $taskForeignPasswordBytes $taskSeed (Get-TaskBytesSha256 $taskForeignPasswordBytes) ([long]$taskForeignPasswordBytes.Length) } 'foreign account password rejected'
$taskForeignAccountToken = New-TestAccount $taskSeed ([ordered]@{ token = 'synthetic-foreign-account-token' })
$taskForeignAccountTokenBytes = New-TestLogoutBytes $taskSeed '' $taskForeignAccountToken
Assert-TestThrows { Assert-RestoreLogoutVariant $taskForeignAccountTokenBytes $taskSeed (Get-TaskBytesSha256 $taskForeignAccountTokenBytes) ([long]$taskForeignAccountTokenBytes.Length) } 'foreign account token rejected'
$taskMissingBytes = New-TestLogoutBytes $taskSeed '' $taskGoodAccount -DropAccount
Assert-TestThrows { Assert-RestoreLogoutVariant $taskMissingBytes $taskSeed (Get-TaskBytesSha256 $taskMissingBytes) ([long]$taskMissingBytes.Length) } 'missing root key rejected'
$taskBadLastAccount = New-TestAccount $taskSeed ([ordered]@{ lastLoginTime = ([long]$taskSeed.created_unix_ms + 1) })
$taskBadLastBytes = New-TestLogoutBytes $taskSeed '' $taskBadLastAccount
Assert-TestThrows { Assert-RestoreLogoutVariant $taskBadLastBytes $taskSeed (Get-TaskBytesSha256 $taskBadLastBytes) ([long]$taskBadLastBytes.Length) } 'different last login rejected'
$taskBadAreaAccount = New-TestAccount $taskSeed ([ordered]@{ areaCode = $true })
$taskBadAreaBytes = New-TestLogoutBytes $taskSeed '' $taskBadAreaAccount
Assert-TestThrows { Assert-RestoreLogoutVariant $taskBadAreaBytes $taskSeed (Get-TaskBytesSHA256 $taskBadAreaBytes) ([long]$taskBadAreaBytes.Length) } 'boolean area code rejected'
$taskBadLastTypeAccount = New-TestAccount $taskSeed ([ordered]@{ lastLoginTime = $true })
$taskBadLastTypeBytes = New-TestLogoutBytes $taskSeed '' $taskBadLastTypeAccount
Assert-TestThrows { Assert-RestoreLogoutVariant $taskBadLastTypeBytes $taskSeed (Get-TaskBytesSHA256 $taskBadLastTypeBytes) ([long]$taskBadLastTypeBytes.Length) } 'boolean login time rejected'
$taskBadTimeoutAccount = New-TestAccount $taskSeed ([ordered]@{ isTimeout = 0 })
$taskBadTimeoutBytes = New-TestLogoutBytes $taskSeed '' $taskBadTimeoutAccount
Assert-TestThrows { Assert-RestoreLogoutVariant $taskBadTimeoutBytes $taskSeed (Get-TaskBytesSHA256 $taskBadTimeoutBytes) ([long]$taskBadTimeoutBytes.Length) } 'numeric timeout rejected'
$taskMissingFieldAccount = New-TestAccount $taskSeed $null
$taskMissingFieldAccount.Remove('password')
$taskMissingFieldBytes = New-TestLogoutBytes $taskSeed '' $taskMissingFieldAccount
Assert-TestThrows { Assert-RestoreLogoutVariant $taskMissingFieldBytes $taskSeed (Get-TaskBytesSHA256 $taskMissingFieldBytes) ([long]$taskMissingFieldBytes.Length) } 'missing account field rejected'
Assert-TestThrows { Assert-RestoreLogoutVariant $taskLogoutBytes $taskSeed ('f' * 64) ([long]$taskLogoutBytes.Length) } 'current cache hash mismatch rejected'
$taskDuplicateBytes = New-TestUtf8Bytes '{"YS_SDK_TOKEN_KEY":"","YS_SDK_TOKEN_KEY":"","YS_SDK_ACCOUNT":"[]"}'
Assert-TestThrows { Assert-RestoreLogoutVariant $taskDuplicateBytes $taskSeed (Get-TaskBytesSHA256 $taskDuplicateBytes) ([long]$taskDuplicateBytes.Length) } 'duplicate root key rejected'

$taskEvidenceState = New-TestEvidenceState
$taskHelperStatus = [ordered]@{ format_version = 1; mode = 'Inspect'; helper_exit_code = 0 }
Assert-TestTrue (Test-RestoreEvidenceMetadata $taskEvidenceState $taskStateSHA256 $taskHelperStatus $taskHelperSHA256 $taskReceiptSHA256) 'pinned inspection report and helper status accepted'
$taskParsedEvidence = ConvertFrom-TaskJsonStrict (ConvertTo-Json -InputObject $taskEvidenceState -Depth 10)
$taskParsedHelper = ConvertFrom-TaskJsonStrict (ConvertTo-Json -InputObject $taskHelperStatus -Depth 4)
Assert-TestTrue (Test-RestoreEvidenceMetadata $taskParsedEvidence $taskStateSHA256 $taskParsedHelper $taskHelperSHA256 $taskReceiptSHA256) 'serialized inspection report and helper accepted through production JSON reader'
$taskChildDefinition = @((Get-TestFunctionNodes $taskToolAst) | Where-Object { $_.Name -ceq 'Invoke-RestoreChild' })[0]
$taskChildEvidenceCalls = @($taskChildDefinition.FindAll({
    param($Node)
    $Node -is [Management.Automation.Language.CommandAst] -and $Node.GetCommandName() -ceq 'Test-RestoreEvidenceMetadata'
}, $true))
Assert-TestEqual $taskChildEvidenceCalls.Count 1 'child has one evidence verification call'
$taskState = $taskParsedEvidence
$taskStateSHA = $taskStateSHA256
$taskHelperStatus = $taskParsedHelper
$taskHelperSHA = $taskHelperSHA256
Assert-TestTrue (& ([ScriptBlock]::Create($taskChildEvidenceCalls[0].Extent.Text))) 'production child call site passes the pinned ownership hash'
$taskParsedEvidence.cache.account.rows[0].fields.phone.matches_seed = $false
Assert-TestEqual (Test-RestoreEvidenceMetadata $taskParsedEvidence $taskStateSHA256 $taskParsedHelper $taskHelperSHA256 $taskReceiptSHA256) $false 'serialized foreign account metadata rejected'
$taskBadEvidenceState = New-TestEvidenceState
$taskBadEvidenceState.cache.root_key_count = 3
Assert-TestEqual (Test-RestoreEvidenceMetadata $taskBadEvidenceState $taskStateSHA256 $taskHelperStatus $taskHelperSHA256 $taskReceiptSHA256) $false 'unexpected inspected root count rejected'
$taskBadHelper = [ordered]@{ format_version = 1; mode = 'Inspect'; helper_exit_code = 1 }
Assert-TestEqual (Test-RestoreEvidenceMetadata $taskEvidenceState $taskStateSHA256 $taskBadHelper $taskHelperSHA256 $taskReceiptSHA256) $false 'nonzero inspection helper rejected'
Assert-TestEqual (Test-RestoreEvidenceMetadata $taskEvidenceState ('f' * 64) $taskHelperStatus $taskHelperSHA256 $taskReceiptSHA256) $false 'inspection report hash mismatch rejected'
Assert-TestEqual (Test-RestoreEvidenceMetadata $taskEvidenceState $taskStateSHA256 $taskHelperStatus $taskHelperSHA256 ('f' * 64)) $false 'ownership receipt hash mismatch rejected'

$taskDeclaredVariables = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
foreach ($taskAssignment in $taskToolAst.FindAll({ param($Node) $Node -is [Management.Automation.Language.AssignmentStatementAst] }, $true)) {
    if ($taskAssignment.Left -is [Management.Automation.Language.VariableExpressionAst]) {
        $null = $taskDeclaredVariables.Add(($taskAssignment.Left.VariablePath.UserPath -replace '^(script|local|global):',''))
    }
}
foreach ($taskParameter in $taskToolAst.FindAll({ param($Node) $Node -is [Management.Automation.Language.ParameterAst] }, $true)) {
    $null = $taskDeclaredVariables.Add(($taskParameter.Name.VariablePath.UserPath -replace '^(script|local|global):',''))
}
$taskRestoreVariableNames = @($taskToolAst.FindAll({ param($Node) $Node -is [Management.Automation.Language.VariableExpressionAst] }, $true) |
    ForEach-Object { $_.VariablePath.UserPath -replace '^(script|local|global):','' } |
    Where-Object { $_ -match '^taskRestore' } | Sort-Object -Unique)
foreach ($taskVariableName in $taskRestoreVariableNames) {
    Assert-TestTrue ($taskDeclaredVariables.Contains($taskVariableName)) ('restore variable has a source declaration: ' + $taskVariableName)
}

$taskSyntheticOwnedBytes = New-TaskCacheBytes $taskSeed
$taskSyntheticOwnedSHA = Get-TaskBytesSha256 $taskSyntheticOwnedBytes
$taskSyntheticSeedSHA = 'e' * 64
$taskSyntheticResult = New-TestValidRestoreResult $taskSyntheticSeedSHA $taskSyntheticOwnedSHA ([long]$taskSyntheticOwnedBytes.Length)
Assert-TestTrue (Test-RestoreResult $taskSyntheticResult $taskSyntheticSeedSHA $taskSyntheticOwnedSHA ([long]$taskSyntheticOwnedBytes.Length)) 'safe restore result accepted'
$taskBadResult = New-TestValidRestoreResult $taskSyntheticSeedSHA $taskSyntheticOwnedSHA ([long]$taskSyntheticOwnedBytes.Length)
$taskBadResult.sdk_acceptance_confirmed = $true
Assert-TestEqual (Test-RestoreResult $taskBadResult $taskSyntheticSeedSHA $taskSyntheticOwnedSHA ([long]$taskSyntheticOwnedBytes.Length)) $false 'SDK acceptance claim rejected'
$taskBadResult = New-TestValidRestoreResult $taskSyntheticSeedSHA $taskSyntheticOwnedSHA ([long]$taskSyntheticOwnedBytes.Length)
$taskBadResult.restored_cache_bytes = '232'
Assert-TestEqual (Test-RestoreResult $taskBadResult $taskSyntheticSeedSHA $taskSyntheticOwnedSHA ([long]$taskSyntheticOwnedBytes.Length)) $false 'unsafe restore result type rejected'
$taskBadResult = New-TestValidRestoreResult $taskSeed.seed_id $taskSyntheticOwnedSHA ([long]$taskSyntheticOwnedBytes.Length)
Assert-TestEqual (Test-RestoreResult $taskBadResult $taskSeed.seed_id $taskSyntheticOwnedSHA ([long]$taskSyntheticOwnedBytes.Length)) $false 'malformed seed hash rejected'
$taskSafeLogoutJson = ConvertTo-Json -InputObject $taskLogoutSummary -Compress -Depth 5
foreach ($taskPrivateValue in @($taskSeed.sdk_token,$taskSeed.phone,$taskSeed.password)) {
    Assert-TestTrue (-not $taskSafeLogoutJson.Contains($taskPrivateValue)) 'logout summary exports no cache values'
}
$taskSafeResultJson = ConvertTo-Json -InputObject $taskSyntheticResult -Compress -Depth 5
foreach ($taskPrivateValue in @($taskSeed.sdk_token,$taskSeed.phone,$taskSeed.password)) {
    Assert-TestTrue (-not $taskSafeResultJson.Contains($taskPrivateValue)) 'restore result exports no cache values'
}

$taskToolFunctionNames = @((Get-TestFunctionNodes $taskToolAst) | ForEach-Object { $_.Name })
$taskFrozenFunctionNames = @((Get-TestFunctionNodes $taskFrozenAst) | ForEach-Object { $_.Name })
$taskInspectorFunctionNames = @((Get-TestFunctionNodes $taskInspectorAst) | ForEach-Object { $_.Name })
$taskAllFunctionNames = @($taskToolFunctionNames + $taskFrozenFunctionNames + $taskInspectorFunctionNames)
$taskCommandAsts = @($taskToolAst.FindAll({ param($Node) $Node -is [System.Management.Automation.Language.CommandAst] }, $true))
foreach ($taskCommandAst in $taskCommandAsts) {
    $taskCommandName = $taskCommandAst.GetCommandName()
    if ($taskCommandName -match '^(Get|Test|Assert|Read|Write|Set|Remove|Convert|New|Import|Invoke)-((Restore)|(Task)|(CacheState))[A-Za-z0-9-]+$') {
        Assert-TestTrue ($taskAllFunctionNames -ccontains $taskCommandName) ('defined helper ' + $taskCommandName)
    }
}
$taskForbiddenCommands = @('Remove-Item','Set-Item','Set-ItemProperty','New-ItemProperty','Remove-ItemProperty',
    'Set-Content','Add-Content','Clear-Content','Copy-Item','Move-Item','Start-Process','Stop-Process',
    'Start-Service','Stop-Service','Restart-Service','Invoke-Expression')
foreach ($taskCommandAst in $taskCommandAsts) {
    if ($taskForbiddenCommands -ccontains $taskCommandAst.GetCommandName()) {
        throw ('Forbidden mutating or dynamic command in restore tool: ' + $taskCommandAst.GetCommandName())
    }
}
$taskNewItemCalls = @($taskCommandAsts | Where-Object { $_.GetCommandName() -ceq 'New-Item' })
Assert-TestEqual $taskNewItemCalls.Count 2 'run and temporary directory creation count'
$taskSourceText = (New-Object Text.ASCIIEncoding).GetString($taskToolBytes)
Assert-TestTrue ($taskSourceText -notmatch '(?i)Registry::HKEY_CURRENT_USER|Set-ItemProperty|Remove-ItemProperty|New-ItemProperty|File\]::Delete|Directory\]::Delete') 'no registry or broad cleanup path'
Assert-TestTrue ($taskSourceText -match '\[IO\.File\]::Replace\(') 'atomic file replacement is explicit'
Assert-TestTrue ($taskSourceText -match 'FileMode\]::CreateNew') 'new artifacts use CreateNew'
Assert-TestTrue ($taskSourceText -match '\.WindowStyle\s*=\s*\[Diagnostics\.ProcessWindowStyle\]::Hidden') 'credentialed child is hidden'
Assert-TestTrue ($taskSourceText -match '\.CreateNoWindow\s*=\s*\$true') 'credentialed child creates no window'
$taskTopParameters = @($taskToolAst.ParamBlock.Parameters | ForEach-Object { $_.Name.VariablePath.UserPath })
Assert-TestEqual (($taskTopParameters -join ',')) 'Mode,Child,RunId,SeedSHA,ToolSHA' 'tool accepts only fixed mode and parent identifiers'

$taskFixtureParent = Join-Path $taskTestLabRoot 'tools\validation'
Assert-TaskPlainPath $taskFixtureParent
$taskFixtureId = [Guid]::NewGuid().ToString('D').ToLowerInvariant()
$taskFixturePath = Join-Path $taskFixtureParent ('.sdk-cache-restore-test-' + $taskFixtureId)
$taskFixtureFull = [IO.Path]::GetFullPath($taskFixturePath)
$taskFixturePrefix = [IO.Path]::GetFullPath($taskFixtureParent).TrimEnd('\') + '\'
if (-not $taskFixtureFull.StartsWith($taskFixturePrefix, [StringComparison]::OrdinalIgnoreCase)) { throw 'Synthetic fixture escaped the workspace.' }
try {
    New-Item -Path $taskFixtureFull -ItemType Directory | Out-Null
    Assert-TaskPlainPath $taskFixtureFull
    $taskFixtureTarget = Join-Path $taskFixtureFull 'cache.json'
    $taskFixtureStage = Join-Path $taskFixtureFull 'stage.tmp'
    $taskFixtureRollback = Join-Path $taskFixtureFull 'rollback.bak'
    $taskFixtureBackupCopy = Join-Path $taskFixtureFull 'backup.bin'
    $taskCollisionStage = Join-Path $taskFixtureFull 'collision-stage.tmp'
    $taskCollisionRollback = Join-Path $taskFixtureFull 'collision-rollback.bak'
    $taskRollbackCollisionStage = Join-Path $taskFixtureFull 'rollback-collision-stage.tmp'
    Assert-TestEqual (Assert-RestoreSiblingArtifactsAbsent $taskCollisionStage $taskCollisionRollback) $true 'absent sibling artifacts accepted'
    Write-RestoreBytesCreateNew $taskCollisionStage $taskLogoutBytes
    Assert-TestThrows { Assert-RestoreSiblingArtifactsAbsent $taskCollisionStage $taskCollisionRollback } 'existing stage sibling rejected'
    Write-RestoreBytesCreateNew $taskCollisionRollback $taskLogoutBytes
    Assert-TestThrows { Assert-RestoreSiblingArtifactsAbsent $taskRollbackCollisionStage $taskCollisionRollback } 'existing rollback sibling rejected'
    Write-RestoreBytesCreateNew $taskFixtureTarget $taskLogoutBytes
    Write-RestoreBytesCreateNew $taskFixtureStage $taskSyntheticOwnedBytes
    Write-RestoreBytesCreateNew $taskFixtureBackupCopy $taskLogoutBytes
    $taskAtomicSummary = Invoke-RestoreAtomicReplace $taskFixtureTarget $taskFixtureStage $taskFixtureRollback `
        $taskLogoutSHA $taskSyntheticOwnedSHA $taskMaximumCacheBytes
    Assert-TestEqual $taskAtomicSummary.restored_sha256 $taskSyntheticOwnedSHA 'synthetic atomic target hash'
    Assert-TestEqual $taskAtomicSummary.rollback_sha256 $taskLogoutSHA 'synthetic rollback hash'
    Assert-TestEqual $taskAtomicSummary.stage_consumed $true 'synthetic stage consumed'
    Assert-TestEqual $taskAtomicSummary.rollback_preserved $true 'synthetic rollback preserved'
    Assert-TestEqual (Get-TaskBytesSha256 (Read-TaskBoundedBytes $taskFixtureTarget $taskMaximumCacheBytes)) $taskSyntheticOwnedSHA 'synthetic target contains restored bytes'
    Assert-TestEqual (Get-TaskBytesSha256 (Read-TaskBoundedBytes $taskFixtureRollback $taskMaximumCacheBytes)) $taskLogoutSHA 'synthetic rollback contains old bytes'
    Assert-TestEqual (Get-TaskBytesSha256 (Read-TaskBoundedBytes $taskFixtureBackupCopy $taskMaximumCacheBytes)) $taskLogoutSHA 'synthetic run backup preserves old bytes'
    Assert-TestTrue (-not (Test-Path -LiteralPath $taskFixtureStage)) 'synthetic stage path consumed'

    $taskMismatchTarget = Join-Path $taskFixtureFull 'mismatch-cache.json'
    $taskMismatchStage = Join-Path $taskFixtureFull 'mismatch-stage.tmp'
    $taskMismatchRollback = Join-Path $taskFixtureFull 'mismatch-rollback.bak'
    Write-RestoreBytesCreateNew $taskMismatchTarget $taskLogoutBytes
    Write-RestoreBytesCreateNew $taskMismatchStage $taskSyntheticOwnedBytes
    Assert-TestThrows { Invoke-RestoreAtomicReplace $taskMismatchTarget $taskMismatchStage $taskMismatchRollback ('f' * 64) $taskSyntheticOwnedSHA $taskMaximumCacheBytes } 'old-cache precondition mismatch refuses replacement'
    Assert-TestEqual (Get-TaskBytesSha256 (Read-TaskBoundedBytes $taskMismatchTarget $taskMaximumCacheBytes)) $taskLogoutSHA 'mismatch leaves target unchanged'
    Assert-TestTrue (Test-Path -LiteralPath $taskMismatchStage -PathType Leaf) 'mismatch leaves owned stage for inspection'
    Assert-TestTrue (-not (Test-Path -LiteralPath $taskMismatchRollback)) 'mismatch creates no rollback artifact'
} finally {
    if (Test-Path -LiteralPath $taskFixtureFull -PathType Container) {
        $taskDeleteTarget = [IO.Path]::GetFullPath($taskFixtureFull)
        if ($taskDeleteTarget -ceq $taskFixtureFull -and $taskDeleteTarget.StartsWith($taskFixturePrefix, [StringComparison]::OrdinalIgnoreCase)) {
            Remove-Item -LiteralPath $taskDeleteTarget -Recurse -Force
        } else {
            throw 'Synthetic fixture cleanup path failed its workspace boundary check.'
        }
    }
}
Assert-TestTrue (-not (Test-Path -LiteralPath $taskFixtureFull)) 'synthetic fixture cleaned up'

Write-Output ('PASS: ' + $script:taskTestCount + ' SDK cache restore assertions')
