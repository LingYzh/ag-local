param(
    [ValidateSet('Preview','Inspect')][string]$Mode = 'Preview'
)

# ASCII source for Windows PowerShell 5.1 and PowerShell 7.
$ErrorActionPreference = 'Stop'
$taskSourcePath = 'D:\ag-local\tools\evidence\inspect_official_sdk_cache_shape.ps1'
$taskExpectedProfile = 'C:\Users\AnnaC'
$taskExpectedLow = 'C:\Users\AnnaC\AppData\LocalLow'
$taskCacheRelative = 'yongshi\AetherGazer'
$taskOutputParent = 'C:\Users\AnnaC\AppData\Local\AGLocal\sdk-cache-shape'
$taskOriginalClient = 'D:\AetherGazerStarter\AetherGazer\AetherGazer.exe'
$taskCloneClient = 'D:\ag-local-lab\clients\5.3.1-307-321\AetherGazer.exe'
$taskMaximumBytes = 65536
$taskMaximumFiles = 64
$taskMaximumDirectRegistryValues = 256
$taskMaximumRegistryValues = 256

function Test-CachePayloadSizeWithinBound {
    param([long]$ByteLength, [long]$MaximumBytes = 65536)
    return ($ByteLength -ge 0 -and $ByteLength -le $MaximumBytes)
}

function Get-CacheRegistryPayloadPolicy {
    param([string]$DataType, [long]$ByteLength, [long]$MaximumBytes = 65536)
    $taskTypeAllowsRead = $DataType -in @('String','ExpandString','Binary')
    $taskLengthAllowsRead = Test-CachePayloadSizeWithinBound $ByteLength $MaximumBytes
    return [ordered]@{
        read_payload = ($taskTypeAllowsRead -and $taskLengthAllowsRead)
        oversized = (-not $taskLengthAllowsRead)
        metadata_only = (-not $taskTypeAllowsRead)
    }
}

function Get-CacheRegistryValueBytes {
    param(
        [Microsoft.Win32.RegistryKey]$Key,
        [string]$ValueName,
        [string]$DataType,
        [long]$MaximumBytes = 65536
    )
    [uint32]$taskNativeType = 0
    [uint32]$taskByteLength = 0
    $taskHandle = $Key.Handle
    $taskStatus = [AGLocalSdkCacheShapeNative]::RegQueryValueExW($taskHandle, $ValueName, [IntPtr]::Zero,
        [ref]$taskNativeType, [IntPtr]::Zero, [ref]$taskByteLength)
    if ($taskStatus -ne 0 -and $taskStatus -ne 234) { throw 'Registry size query failed.' }
    $taskExpectedTypes = @{ String = 1; ExpandString = 2; Binary = 3; DWord = 4; MultiString = 7; QWord = 11; None = 0 }
    if ($taskExpectedTypes.ContainsKey($DataType) -and $taskNativeType -ne $taskExpectedTypes[$DataType]) {
        throw 'Registry type changed during bounded read.'
    }
    $taskPolicy = Get-CacheRegistryPayloadPolicy $DataType ([long]$taskByteLength) $MaximumBytes
    if (-not $taskPolicy.read_payload) {
        $taskPayloadStatus = 'metadata_only'
        if ($taskPolicy.oversized) { $taskPayloadStatus = 'oversize' }
        return [pscustomobject]@{ Read = $false; Bytes = $null; ByteLength = [long]$taskByteLength; Status = $taskPayloadStatus }
    }
    if ($taskByteLength -eq 0) {
        return [pscustomobject]@{ Read = $true; Bytes = [byte[]]@(); ByteLength = 0L; Status = 'complete' }
    }
    $taskBuffer = New-Object byte[] ([int]$taskByteLength)
    $taskPinnedBuffer = [Runtime.InteropServices.GCHandle]::Alloc($taskBuffer, [Runtime.InteropServices.GCHandleType]::Pinned)
    try {
        [uint32]$taskActualLength = [uint32]$taskBuffer.Length
        [uint32]$taskReadType = 0
        $taskReadStatus = [AGLocalSdkCacheShapeNative]::RegQueryValueExW($taskHandle, $ValueName, [IntPtr]::Zero,
            [ref]$taskReadType, $taskPinnedBuffer.AddrOfPinnedObject(), [ref]$taskActualLength)
        if ($taskReadStatus -ne 0 -or $taskReadType -ne $taskNativeType -or $taskActualLength -ne $taskByteLength) {
            throw 'Registry value changed during bounded read.'
        }
        return [pscustomobject]@{ Read = $true; Bytes = $taskBuffer; ByteLength = [long]$taskActualLength; Status = 'complete' }
    } finally {
        $taskPinnedBuffer.Free()
    }
}

function Get-CacheRegistryStringValue {
    param([byte[]]$Bytes)
    if (($Bytes.Length % 2) -ne 0) { throw 'Registry string byte length is invalid.' }
    $taskDecoder = New-Object Text.UnicodeEncoding($false, $false, $true)
    $taskText = $taskDecoder.GetString($Bytes)
    return $taskText.TrimEnd([char]0)
}

function Get-CacheJsonType {
    param([object]$Value)
    if ($null -eq $Value) { return 'null' }
    if ($Value -is [string]) { return 'string' }
    if ($Value -is [bool]) { return 'boolean' }
    if ($Value -is [System.Collections.IDictionary] -or $Value -is [Management.Automation.PSCustomObject]) { return 'object' }
    if ($Value -is [System.Array] -or $Value -is [System.Collections.IList]) { return 'array' }
    if ($Value -is [byte[]]) { return 'binary' }
    if ($Value -is [byte] -or $Value -is [sbyte] -or $Value -is [int16] -or $Value -is [uint16] -or
        $Value -is [int32] -or $Value -is [uint32] -or $Value -is [int64] -or $Value -is [uint64] -or
        $Value -is [System.Numerics.BigInteger]) { return 'integer' }
    if ($Value -is [float] -or $Value -is [double] -or $Value -is [decimal]) { return 'number' }
    if ($Value -is [ValueType]) { return 'number' }
    return 'other'
}

function Test-CacheStaticFieldName {
    param([string]$Name)
    if ([string]::IsNullOrEmpty($Name) -or $Name.Length -gt 64) { return $false }
    if ($Name -cnotmatch '^[A-Za-z_][A-Za-z0-9_]{0,63}$') { return $false }
    if ($Name -match '(?i)[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}') { return $false }
    if ($Name -match '(?i)[0-9a-f]{32}') { return $false }
    if ($Name -match '[0-9]{4,}') { return $false }
    foreach ($taskSegment in [regex]::Matches($Name, '[A-Za-z0-9]{16,}')) {
        if ($taskSegment.Value -match '[A-Za-z]' -and $taskSegment.Value -match '[0-9]') { return $false }
    }
    return $true
}

function Get-CacheSafeRegistryFieldName {
    param([string]$Name)
    $taskStaticName = [regex]::Replace($Name, '_h[0-9]+$', '', [Text.RegularExpressions.RegexOptions]::IgnoreCase)
    if (Test-CacheStaticFieldName $taskStaticName) { return $taskStaticName }
    return $null
}

function Convert-CacheJsonText {
    param([string]$Text)
    $taskTrimmed = $Text.TrimStart([char[]]@([char]0xFEFF, [char]0x20, [char]0x09, [char]0x0A, [char]0x0D))
    if ($taskTrimmed.Length -eq 0) { throw 'JSON text is empty.' }
    if ($taskTrimmed[0] -eq '[') {
        $taskArray = ConvertFrom-Json -InputObject $taskTrimmed -ErrorAction Stop
        if ($null -eq $taskArray) { $taskArray = [object[]]@() }
        return [pscustomobject]@{ Kind = 'array'; Value = $taskArray }
    }
    $taskValue = ConvertFrom-Json -InputObject $taskTrimmed -ErrorAction Stop
    return [pscustomobject]@{ Kind = 'value'; Value = $taskValue }
}

function Get-CacheJsonShape {
    param(
        [object]$Value,
        [int]$Depth = 0,
        [hashtable]$Budget = $null,
        [int]$EncodedDepth = 0
    )
    if ($null -eq $Budget) { $Budget = @{ nodes = 0 } }
    $Budget.nodes = [int]$Budget.nodes + 1
    $taskType = Get-CacheJsonType $Value
    if ($Budget.nodes -gt 128) {
        return [ordered]@{ type = $taskType; nodes_truncated = $true }
    }
    if ($taskType -eq 'string') {
        $taskString = [string]$Value
        $taskShape = [ordered]@{
            type = 'string'
            string_length = [Math]::Min($taskString.Length, 4096)
            string_length_capped = ($taskString.Length -gt 4096)
        }
        if ($EncodedDepth -lt 4 -and $Depth -lt 4 -and $taskString.Length -le 65536) {
            $taskEncoded = $taskString.TrimStart([char[]]@([char]0xFEFF, [char]0x20, [char]0x09, [char]0x0A, [char]0x0D))
            if ($taskEncoded.Length -gt 0 -and ($taskEncoded[0] -eq '{' -or $taskEncoded[0] -eq '[')) {
                try {
                    $taskParsed = Convert-CacheJsonText $taskEncoded
                    if ($taskParsed.Kind -eq 'array') { $taskEncodedValue = $taskParsed.Value }
                    else { $taskEncodedValue = $taskParsed.Value }
                    $taskShape.encoded_json_shape = Get-CacheJsonShape $taskEncodedValue ($Depth + 1) $Budget ($EncodedDepth + 1)
                } catch {
                    $taskShape.encoded_json_opaque = $true
                }
            }
        }
        return $taskShape
    }
    if ($taskType -notin @('object','array')) { return [ordered]@{ type = $taskType } }
    if ($Depth -ge 4) { return [ordered]@{ type = $taskType; depth_truncated = $true } }
    if ($taskType -eq 'array') {
        $taskArrayCount = [int]$Value.Count
        $taskTake = [Math]::Min($taskArrayCount, 4)
        $taskItems = New-Object System.Collections.ArrayList
        for ($taskIndex = 0; $taskIndex -lt $taskTake; $taskIndex++) {
            [void]$taskItems.Add((Get-CacheJsonShape $Value[$taskIndex] ($Depth + 1) $Budget $EncodedDepth))
        }
        return [ordered]@{
            type = 'array'
            items_examined = $taskTake
            item_limit = 4
            items_truncated = ($taskArrayCount -gt $taskTake)
            item_shapes = @($taskItems.ToArray())
        }
    }

    if ($Value -is [System.Collections.IDictionary]) {
        $taskPropertyRows = New-Object System.Collections.ArrayList
        foreach ($taskEntry in $Value.GetEnumerator()) {
            [void]$taskPropertyRows.Add([pscustomobject]@{ Name = [string]$taskEntry.Key; Value = $taskEntry.Value })
        }
    } else {
        $taskPropertyRows = New-Object System.Collections.ArrayList
        foreach ($taskProperty in $Value.PSObject.Properties) {
            if ($taskProperty.MemberType -in @('NoteProperty','Property')) {
                [void]$taskPropertyRows.Add([pscustomobject]@{ Name = [string]$taskProperty.Name; Value = $taskProperty.Value })
            }
        }
    }
    $taskPropertyCount = $taskPropertyRows.Count
    $taskTake = [Math]::Min($taskPropertyCount, 64)
    $taskFields = New-Object System.Collections.ArrayList
    $taskOmittedNames = 0
    for ($taskIndex = 0; $taskIndex -lt $taskTake; $taskIndex++) {
        $taskProperty = $taskPropertyRows[$taskIndex]
        if (-not (Test-CacheStaticFieldName $taskProperty.Name)) {
            $taskOmittedNames++
            continue
        }
        $taskChildShape = Get-CacheJsonShape $taskProperty.Value ($Depth + 1) $Budget $EncodedDepth
        [void]$taskFields.Add([ordered]@{ key = $taskProperty.Name; shape = $taskChildShape })
    }
    $taskOmittedNames += [Math]::Max(0, $taskPropertyCount - $taskTake)
    return [ordered]@{
        type = 'object'
        properties = @($taskFields.ToArray())
        property_count = $taskPropertyCount
        unknown_property_count = $taskOmittedNames
        properties_truncated = ($taskPropertyCount -gt 64)
    }
}

function Get-CachePayloadShape {
    param(
        [byte[]]$Bytes,
        [string]$DataType,
        [long]$MaximumBytes = 65536
    )
    $taskLength = [long]$Bytes.Length
    if (-not (Test-CachePayloadSizeWithinBound $taskLength $MaximumBytes)) {
        return [ordered]@{ format = 'opaque'; data_type = $DataType; byte_length = $taskLength; oversize = $true }
    }
    $taskFraming = 'plain_text'
    try {
        if ($DataType -eq 'String' -or $DataType -eq 'ExpandString') {
            $taskText = Get-CacheRegistryStringValue $Bytes
            $taskUnit = 'bytes'
        } else {
            $taskUtf8 = New-Object Text.UTF8Encoding($false, $true)
            $taskText = $taskUtf8.GetString($Bytes)
            $taskUnit = 'bytes'
        }
    } catch {
        return [ordered]@{ format = 'opaque'; data_type = $DataType; byte_length = $taskLength; text_valid = $false }
    }
    if ($DataType -eq 'Binary') {
        $taskNulCount = ([regex]::Matches($taskText, [string][char]0)).Count
        if ($taskNulCount -gt 0) {
            if ($taskNulCount -ne 1 -or $taskText.Length -eq 0 -or $taskText[$taskText.Length - 1] -ne [char]0) {
                return [ordered]@{ format = 'opaque'; data_type = $DataType; byte_length = $taskLength; text_valid = $true; text_framing = 'rejected_nul' }
            }
            $taskText = $taskText.Substring(0, $taskText.Length - 1)
            $taskFraming = 'utf8_single_final_nul'
        } else {
            $taskFraming = 'utf8_no_nul'
        }
    }
    try {
        $taskJsonText = $taskText.TrimStart([char]0xFEFF)
        $taskParsed = Convert-CacheJsonText $taskJsonText
    } catch {
        return [ordered]@{ format = 'opaque'; data_type = $DataType; byte_length = $taskLength; text_framing = $taskFraming; parse_error_opaque = $true }
    }
    $taskBudget = @{ nodes = 0 }
    if ($taskParsed.Kind -eq 'array') { $taskValue = $taskParsed.Value }
    else { $taskValue = $taskParsed.Value }
    $taskShape = Get-CacheJsonShape $taskValue 0 $taskBudget 0
    return [ordered]@{
        format = 'json'
        data_type = $DataType
        byte_length = $taskLength
        length_unit = $taskUnit
        text_framing = $taskFraming
        shape = $taskShape
    }
}

function Get-CacheToolSourceHash {
    param([string]$Path)
    $taskStream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    $taskSha = [Security.Cryptography.SHA256]::Create()
    try {
        $taskDigest = $taskSha.ComputeHash($taskStream)
        return ([BitConverter]::ToString($taskDigest)).Replace('-', '').ToLowerInvariant()
    } finally {
        $taskStream.Dispose()
        $taskSha.Dispose()
    }
}

function Get-CacheKnownFolderPath {
    param([Guid]$FolderId)
    $taskPathPointer = [IntPtr]::Zero
    $taskFolderId = $FolderId
    $taskStatus = [AGLocalSdkCacheShapeNative]::SHGetKnownFolderPath([ref]$taskFolderId, 0, [IntPtr]::Zero, [ref]$taskPathPointer)
    if ($taskStatus -lt 0 -or $taskPathPointer -eq [IntPtr]::Zero) { throw 'Known folder verification failed.' }
    try { return [Runtime.InteropServices.Marshal]::PtrToStringUni($taskPathPointer) }
    finally { [Runtime.InteropServices.Marshal]::FreeCoTaskMem($taskPathPointer) }
}

function Assert-CacheNoReparsePath {
    param([string]$Path, [switch]$AllowMissingLeaf)
    $taskFullPath = [IO.Path]::GetFullPath($Path)
    $taskRoot = [IO.Path]::GetPathRoot($taskFullPath)
    $taskRemainder = $taskFullPath.Substring($taskRoot.Length)
    $taskSegments = @($taskRemainder.Split([char[]]@('\'), [StringSplitOptions]::RemoveEmptyEntries))
    $taskCursor = $taskRoot.TrimEnd('\')
    if ($taskCursor.Length -eq 2 -and $taskCursor[1] -eq ':') { $taskCursor += '\' }
    for ($taskIndex = 0; $taskIndex -lt $taskSegments.Count; $taskIndex++) {
        $taskCursor = Join-Path $taskCursor $taskSegments[$taskIndex]
        if (-not (Test-Path -LiteralPath $taskCursor)) {
            if ($AllowMissingLeaf) { return }
            throw 'Required path is unavailable.'
        }
        $taskItem = Get-Item -LiteralPath $taskCursor -Force -ErrorAction Stop
        if (($taskItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Reparse path refused.' }
    }
}

function Ensure-CachePrivateDirectory {
    param([string]$ParentPath, [string]$LeafName, [System.Security.Principal.SecurityIdentifier]$CurrentSid)
    $taskFullParent = [IO.Path]::GetFullPath($ParentPath)
    $taskRoot = [IO.Path]::GetPathRoot($taskFullParent)
    $taskRemainder = $taskFullParent.Substring($taskRoot.Length)
    $taskSegments = @($taskRemainder.Split([char[]]@('\'), [StringSplitOptions]::RemoveEmptyEntries))
    $taskCursor = $taskRoot.TrimEnd('\')
    if ($taskCursor.Length -eq 2 -and $taskCursor[1] -eq ':') { $taskCursor += '\' }
    foreach ($taskSegment in $taskSegments) {
        $taskCursor = Join-Path $taskCursor $taskSegment
        if (-not (Test-Path -LiteralPath $taskCursor)) {
            New-Item -ItemType Directory -Path $taskCursor -ErrorAction Stop | Out-Null
        }
        $taskItem = Get-Item -LiteralPath $taskCursor -Force -ErrorAction Stop
        if (-not $taskItem.PSIsContainer -or ($taskItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw 'Output path ancestor is not a plain directory.'
        }
    }
    $taskRunPath = Join-Path $taskFullParent $LeafName
    if (Test-Path -LiteralPath $taskRunPath) { throw 'Output directory collision.' }
    New-Item -ItemType Directory -Path $taskRunPath -ErrorAction Stop | Out-Null
    $taskSecurity = New-Object System.Security.AccessControl.DirectorySecurity
    $taskSecurity.SetAccessRuleProtection($true, $false)
    $taskInheritance = [System.Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [System.Security.AccessControl.InheritanceFlags]::ObjectInherit
    $taskPropagation = [System.Security.AccessControl.PropagationFlags]::None
    $taskRights = [System.Security.AccessControl.FileSystemRights]::FullControl
    $taskAllow = [System.Security.AccessControl.AccessControlType]::Allow
    $taskPrincipalSids = @(
        $CurrentSid,
        [System.Security.Principal.SecurityIdentifier]'S-1-5-18',
        [System.Security.Principal.SecurityIdentifier]'S-1-5-32-544'
    )
    foreach ($taskPrincipalSid in $taskPrincipalSids) {
        $taskRule = New-Object System.Security.AccessControl.FileSystemAccessRule($taskPrincipalSid, $taskRights, $taskInheritance, $taskPropagation, $taskAllow)
        [void]$taskSecurity.AddAccessRule($taskRule)
    }
    Set-Acl -LiteralPath $taskRunPath -AclObject $taskSecurity -ErrorAction Stop
    $taskVerifiedAcl = Get-Acl -LiteralPath $taskRunPath -ErrorAction Stop
    if (-not $taskVerifiedAcl.AreAccessRulesProtected) { throw 'Output ACL inheritance remained enabled.' }
    $taskVerifiedRules = @($taskVerifiedAcl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]))
    $taskAllowedSidValues = @($taskPrincipalSids | ForEach-Object { $_.Value })
    foreach ($taskRule in $taskVerifiedRules) {
        if ($taskRule.IsInherited -or $taskRule.AccessControlType -ne $taskAllow -or
            $taskRule.FileSystemRights -ne $taskRights -or $taskRule.IdentityReference.Value -notin $taskAllowedSidValues) {
            throw 'Output ACL contains an unapproved rule.'
        }
    }
    foreach ($taskPrincipalSid in $taskPrincipalSids) {
        if (@($taskVerifiedRules | Where-Object { $_.IdentityReference.Value -eq $taskPrincipalSid.Value }).Count -ne 1) {
            throw 'Output ACL principal verification failed.'
        }
    }
    Assert-CacheNoReparsePath $taskRunPath
    return $taskRunPath
}

function Write-CachePrivateJson {
    param([string]$Path, [object]$Value)
    $taskJson = ConvertTo-Json -InputObject $Value -Depth 32
    $taskEncoding = New-Object Text.UTF8Encoding($false)
    $taskStream = [IO.File]::Open($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try {
        $taskWriter = New-Object IO.StreamWriter($taskStream, $taskEncoding)
        try { $taskWriter.Write($taskJson); $taskWriter.Flush() }
        finally { $taskWriter.Dispose() }
    } finally { $taskStream.Dispose() }
}

function Get-CacheClientRunning {
    param([string[]]$ExactPaths)
    $taskExpectedPaths = @($ExactPaths | ForEach-Object { [IO.Path]::GetFullPath($_) })
    $taskProcesses = @(Get-CimInstance -ClassName Win32_Process -Filter "Name = 'AetherGazer.exe'" -ErrorAction Stop)
    foreach ($taskProcessRow in $taskProcesses) {
        if ($taskProcessRow.ExecutablePath -isnot [string] -or [string]::IsNullOrWhiteSpace($taskProcessRow.ExecutablePath)) {
            throw 'A game process path could not be verified.'
        }
        $taskActualPath = [IO.Path]::GetFullPath($taskProcessRow.ExecutablePath)
        foreach ($taskExpectedPath in $taskExpectedPaths) {
            if ([string]::Equals($taskActualPath, $taskExpectedPath, [StringComparison]::OrdinalIgnoreCase)) { return $true }
        }
    }
    return $false
}

function Get-CacheTopLevelShape {
    param([string]$RootPath, [long]$MaximumBytes = 65536, [int]$MaximumEntries = 64)
    $taskResult = [ordered]@{
        available = $false
        entries_examined = 0
        entry_limit = $MaximumEntries
        entries_truncated = $false
        reparse_entries_skipped = 0
        file_type_counts = [ordered]@{}
        sdk_prefs_candidates = 0
        sdk_prefs_read = 0
        sdk_prefs_parse_error_opaque = 0
        sdk_prefs_oversize = 0
        candidate_shapes = @()
    }
    if (-not (Test-Path -LiteralPath $RootPath -PathType Container)) { return $taskResult }
    Assert-CacheNoReparsePath $RootPath
    $taskResult.available = $true
    $taskEntries = @(Get-ChildItem -LiteralPath $RootPath -Force -ErrorAction Stop | Select-Object -First $MaximumEntries)
    if ($taskEntries.Count -ge $MaximumEntries) { $taskResult.entries_truncated = $true }
    $taskResult.entries_examined = $taskEntries.Count
    $taskTypeCounts = [ordered]@{}
    $taskCandidateRows = New-Object System.Collections.ArrayList
    foreach ($taskEntry in $taskEntries) {
        if (($taskEntry.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            $taskResult.reparse_entries_skipped++
            continue
        }
        Assert-CacheNoReparsePath $taskEntry.FullName
        if ($taskEntry.PSIsContainer) {
            $taskEntryType = 'directory'
        } else {
            $taskExtension = [IO.Path]::GetExtension($taskEntry.Name)
            if ($taskExtension.ToLowerInvariant() -in @('.json','.ini','.log','.dat','.txt','.cache','.db','.bin')) {
                $taskEntryType = $taskExtension.ToLowerInvariant()
            }
            else { $taskEntryType = 'other_file' }
        }
        if (-not $taskTypeCounts.Contains($taskEntryType)) { $taskTypeCounts[$taskEntryType] = 0 }
        $taskTypeCounts[$taskEntryType] = [int]$taskTypeCounts[$taskEntryType] + 1
        if (-not $taskEntry.PSIsContainer -and $taskEntry.Name -cmatch '^ys_[A-Za-z0-9_]*prefs[A-Za-z0-9_]*\.json$') {
            [void]$taskCandidateRows.Add($taskEntry)
        }
    }
    $taskResult.file_type_counts = $taskTypeCounts
    $taskResult.sdk_prefs_candidates = $taskCandidateRows.Count
    $taskShapeRows = New-Object System.Collections.ArrayList
    $taskOrdinal = 0
    foreach ($taskCandidate in $taskCandidateRows) {
        $taskOrdinal++
        $taskCandidateKind = 'other-sdk-prefs'
        if ([string]::Equals($taskCandidate.Name, 'ys_mix_prefs.json', [StringComparison]::OrdinalIgnoreCase)) {
            $taskCandidateKind = 'mix_prefs'
        } elseif ([string]::Equals($taskCandidate.Name, 'ys_pass_prefs.json', [StringComparison]::OrdinalIgnoreCase)) {
            $taskCandidateKind = 'pass_prefs'
        }
        $taskCandidateShape = $null
        $taskFileStream = $null
        try {
            Assert-CacheNoReparsePath $taskCandidate.FullName
            $taskExpectedLength = [long]$taskCandidate.Length
            if (-not (Test-CachePayloadSizeWithinBound $taskExpectedLength $MaximumBytes)) {
                $taskResult.sdk_prefs_oversize++
                [void]$taskShapeRows.Add([ordered]@{ ordinal = $taskOrdinal; kind = $taskCandidateKind; format = 'opaque'; reason = 'oversize'; byte_length = $taskExpectedLength })
                continue
            }
            $taskFileStream = [IO.File]::Open($taskCandidate.FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
            Assert-CacheNoReparsePath $taskCandidate.FullName
            $taskHandleLength = [long]$taskFileStream.Length
            if ($taskHandleLength -ne $taskExpectedLength -or -not (Test-CachePayloadSizeWithinBound $taskHandleLength $MaximumBytes)) {
                throw 'File changed before bounded read.'
            }
            $taskBuffer = New-Object byte[] ([int]$taskHandleLength)
            $taskOffset = 0
            while ($taskOffset -lt $taskBuffer.Length) {
                $taskRead = $taskFileStream.Read($taskBuffer, $taskOffset, $taskBuffer.Length - $taskOffset)
                if ($taskRead -le 0) { throw 'File truncated during bounded read.' }
                $taskOffset += $taskRead
            }
            if ($taskFileStream.Position -ne $taskHandleLength -or $taskFileStream.Length -ne $taskHandleLength -or $taskFileStream.ReadByte() -ne -1) {
                throw 'File changed during bounded read.'
            }
            $taskCandidateShape = Get-CachePayloadShape $taskBuffer 'File' $MaximumBytes
            $taskResult.sdk_prefs_read++
            if ($taskCandidateShape.format -eq 'opaque' -and $taskCandidateShape.parse_error_opaque) { $taskResult.sdk_prefs_parse_error_opaque++ }
            [void]$taskShapeRows.Add([ordered]@{ ordinal = $taskOrdinal; kind = $taskCandidateKind; payload_shape = $taskCandidateShape })
        } catch {
            $taskResult.sdk_prefs_parse_error_opaque++
            [void]$taskShapeRows.Add([ordered]@{ ordinal = $taskOrdinal; kind = $taskCandidateKind; format = 'opaque'; reason = 'read_or_parse_error' })
        } finally {
            if ($null -ne $taskFileStream) { $taskFileStream.Dispose() }
        }
    }
    $taskResult.candidate_shapes = @($taskShapeRows.ToArray())
    return $taskResult
}

function Get-CacheRegistryShape {
    param([long]$MaximumBytes = 65536, [int]$MaximumValues = 256)
    $taskResult = [ordered]@{
        available = $false
        root_key_examined = $false
        values_examined = 0
        value_limit = $MaximumValues
        values_truncated = $false
        candidate_values = 0
        unmatched_value_names = 0
        excluded_game_values = 0
        omitted_dynamic_or_unknown_names = 0
        candidate_value_shapes = @()
    }
    $taskRoot = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Software\yongshi\AetherGazer', $false)
    if ($null -eq $taskRoot) { return $taskResult }
    $taskResult.available = $true
    $taskResult.root_key_examined = $true
    $taskShapeRows = New-Object System.Collections.ArrayList
    $taskCandidatePattern = '(?i)(sdk|native|token|prefs|user|auth|login|account)'
    $taskExcludedPattern = '(?i)(graphics|battle|LoginConceptGuideData)|^userSetting(?:_h[0-9]+)?$'
    try {
        $taskValueNames = @($taskRoot.GetValueNames())
        if ($taskValueNames.Count -gt $MaximumValues) { $taskResult.values_truncated = $true }
        $taskTakeValues = [Math]::Min($taskValueNames.Count, $MaximumValues)
        for ($taskIndex = 0; $taskIndex -lt $taskTakeValues; $taskIndex++) {
            $taskResult.values_examined++
            $taskValueName = [string]$taskValueNames[$taskIndex]
            if ($taskValueName -match $taskExcludedPattern) {
                $taskResult.excluded_game_values++
                continue
            }
            if ($taskValueName -notmatch $taskCandidatePattern) {
                $taskResult.unmatched_value_names++
                continue
            }
            $taskSafeName = Get-CacheSafeRegistryFieldName $taskValueName
            if ($null -eq $taskSafeName) { $taskResult.omitted_dynamic_or_unknown_names++ }
            try {
                $taskKind = $taskRoot.GetValueKind($taskValueName).ToString()
                $taskPayload = Get-CacheRegistryValueBytes $taskRoot $taskValueName $taskKind $MaximumBytes
                $taskShape = [ordered]@{ format = 'not_inspected'; data_type = $taskKind; byte_length = $taskPayload.ByteLength }
                if (-not $taskPayload.Read) {
                    $taskShape = [ordered]@{ format = 'opaque'; data_type = $taskKind; byte_length = $taskPayload.ByteLength; oversize = ($taskPayload.Status -eq 'oversize') }
                } elseif ($taskKind -in @('String','ExpandString','Binary')) {
                    $taskShape = Get-CachePayloadShape $taskPayload.Bytes $taskKind $MaximumBytes
                }
                $taskResult.candidate_values++
                if ($null -ne $taskSafeName) {
                    [void]$taskShapeRows.Add([ordered]@{ name = $taskSafeName; data_type = $taskKind; byte_length = $taskPayload.ByteLength; shape = $taskShape })
                } else {
                    [void]$taskShapeRows.Add([ordered]@{ name = 'filtered_static_prefix'; data_type = $taskKind; byte_length = $taskPayload.ByteLength; shape = $taskShape })
                }
            } catch {
                $taskResult.candidate_values++
                $taskResult.omitted_dynamic_or_unknown_names++
                [void]$taskShapeRows.Add([ordered]@{ name = 'filtered_static_prefix'; shape = [ordered]@{ format = 'opaque'; read_or_parse_error = $true } })
            }
        }
    } finally {
        $taskRoot.Dispose()
    }
    $taskResult.candidate_value_shapes = @($taskShapeRows.ToArray())
    return $taskResult
}

function Get-CacheFailureMetadata {
    param([Management.Automation.ErrorRecord]$Record)
    return [ordered]@{
        error_category = $Record.CategoryInfo.Category.ToString()
        exception_hresult = [int]$Record.Exception.HResult
        script_line = [int]$Record.InvocationInfo.ScriptLineNumber
    }
}

function Assert-CacheIdentity {
    param([System.Security.Principal.WindowsIdentity]$Identity)
    $taskExpectedName = [Environment]::MachineName + '\AnnaC'
    $taskNameMatches = [string]::Equals($Identity.Name, $taskExpectedName, [StringComparison]::OrdinalIgnoreCase)
    if (-not $taskNameMatches -or $null -eq $Identity.User) { throw 'Current token identity contract failed.' }
    $taskSid = $Identity.User
    $taskProfileId = [Guid]'5E6C858F-0E22-4760-9AFE-EA3317B67173'
    $taskLowId = [Guid]'A520A1A4-1780-4FF6-BD18-167343C5AF16'
    $taskProfilePath = Get-CacheKnownFolderPath $taskProfileId
    $taskLowPath = Get-CacheKnownFolderPath $taskLowId
    $taskProfileListKey = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey(('SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\' + $taskSid.Value), $false)
    if ($null -eq $taskProfileListKey) { throw 'Profile mapping verification failed.' }
    try {
        $taskProfileValueKind = $taskProfileListKey.GetValueKind('ProfileImagePath').ToString()
        if ($taskProfileValueKind -notin @('String','ExpandString')) { throw 'Profile mapping type contract failed.' }
        $taskProfileBytes = Get-CacheRegistryValueBytes $taskProfileListKey 'ProfileImagePath' $taskProfileValueKind 32768
        if (-not $taskProfileBytes.Read -or $taskProfileBytes.Status -ne 'complete') { throw 'Profile mapping size contract failed.' }
        $taskMappedProfile = Get-CacheRegistryStringValue $taskProfileBytes.Bytes
        if ($taskProfileValueKind -eq 'ExpandString') { $taskMappedProfile = [Environment]::ExpandEnvironmentVariables($taskMappedProfile) }
    } finally { $taskProfileListKey.Dispose() }
    $taskProfileMatches = [string]::Equals([IO.Path]::GetFullPath($taskProfilePath).TrimEnd('\'), $taskExpectedProfile, [StringComparison]::OrdinalIgnoreCase)
    $taskLowMatches = [string]::Equals([IO.Path]::GetFullPath($taskLowPath).TrimEnd('\'), $taskExpectedLow, [StringComparison]::OrdinalIgnoreCase)
    $taskMappingMatches = [string]::Equals([IO.Path]::GetFullPath($taskMappedProfile).TrimEnd('\'), $taskExpectedProfile, [StringComparison]::OrdinalIgnoreCase)
    if (-not $taskProfileMatches -or -not $taskLowMatches -or -not $taskMappingMatches) { throw 'Current profile path contract failed.' }
    Assert-CacheNoReparsePath $taskProfilePath
    Assert-CacheNoReparsePath $taskLowPath
    return [pscustomobject]@{
        Sid = $taskSid
        ProfilePath = $taskProfilePath
        LocalLowPath = $taskLowPath
        CachePath = Join-Path $taskLowPath $taskCacheRelative
        IdentityVerified = $true
        TokenSidVerified = $true
        ProfileListMappingVerified = $true
        ProfileKnownFolderVerified = $true
        LocalLowKnownFolderVerified = $true
    }
}

function Initialize-CacheNativeInterop {
    $taskType = $null
    foreach ($taskAssembly in [AppDomain]::CurrentDomain.GetAssemblies()) {
        $taskType = $taskAssembly.GetType('AGLocalSdkCacheShapeNative', $false, $false)
        if ($null -ne $taskType) { break }
    }
    if ($null -ne $taskType) { throw 'Native interop type is already loaded.' }
    $taskNativeSource = 'using System; using System.Runtime.InteropServices; using Microsoft.Win32.SafeHandles; public static class AGLocalSdkCacheShapeNative { [DllImport("shell32.dll", CharSet=CharSet.Unicode)] public static extern int SHGetKnownFolderPath(ref Guid id, uint flags, IntPtr token, out IntPtr path); [DllImport("advapi32.dll", CharSet=CharSet.Unicode, EntryPoint="RegQueryValueExW")] public static extern int RegQueryValueExW(SafeRegistryHandle key, string valueName, IntPtr reserved, out uint type, IntPtr data, ref uint dataSize); }'
    Add-Type -TypeDefinition $taskNativeSource -ErrorAction Stop | Out-Null
}

if ($Mode -eq 'Preview') {
    $taskPreview = [ordered]@{
        format_version = 1
        mode = 'Preview'
        tool_source_sha256 = Get-CacheToolSourceHash $taskSourcePath
        used_helper_source_sha256 = $null
        inspection_performed = $false
        inspect_requires_separate_user_decision = $true
        profile_reads = 0
        registry_cache_reads = 0
        output_directory_created = $false
        native_interop_loaded = $false
        proposed_reference = [ordered]@{
            profile_scope = 'KnownFolder LocalLow\yongshi\AetherGazer; top-level only'
            sdk_preferences_filename_pattern = '^ys_[A-Za-z0-9_]*prefs[A-Za-z0-9_]*\.json$'
            registry_scope = 'HKCU\Software\yongshi\AetherGazer; direct values only'
            maximum_top_level_entries = $taskMaximumFiles
            registry_direct_values_only = $true
            maximum_registry_root_keys = 1
            maximum_direct_registry_values = $taskMaximumDirectRegistryValues
            maximum_payload_bytes = $taskMaximumBytes
            json_shape_limits = [ordered]@{ depth = 4; nodes = 128; object_keys = 64; array_items = 4 }
            identity_required = 'current token must resolve to machine\AnnaC and C:\Users\AnnaC'
            clients_refused = @($taskOriginalClient, $taskCloneClient)
        }
        output_acl = 'new UUID directory; inheritance disabled; current SID, SYSTEM, Administrators only'
        scalar_values_emitted = $false
        cache_hashes_recorded = $false
        loader_consumption_proven = $false
        limitation = 'Shape metadata does not establish that the SDK loader consumes these cache entries.'
        sdk_cache_files_written = $false
        registry_cache_values_written = $false
        original_sdk_cache_untouched = $true
        output_schema_written = $false
    }
    Write-Output ($taskPreview | ConvertTo-Json -Depth 12 -Compress)
    exit 0
}

$taskStage = 'native_interop'
$taskRunPath = $null
$taskPrivateOutputVerified = $false
try {
    Initialize-CacheNativeInterop
    $taskStage = 'identity_verification'
    $taskIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
    $taskIdentityResult = Assert-CacheIdentity $taskIdentity
    $taskStage = 'client_precheck'
    if (Get-CacheClientRunning @($taskOriginalClient, $taskCloneClient)) { throw 'A protected client is running.' }
    $taskStage = 'output_directory'
    $taskRunId = [Guid]::NewGuid().ToString('D')
    $taskRunPath = Ensure-CachePrivateDirectory $taskOutputParent $taskRunId $taskIdentityResult.Sid
    $taskPrivateOutputVerified = $true
    $taskStage = 'profile_cache_read'
    $taskProfileShape = Get-CacheTopLevelShape $taskIdentityResult.CachePath $taskMaximumBytes $taskMaximumFiles
    $taskStage = 'registry_cache_read'
    $taskRegistryShape = Get-CacheRegistryShape $taskMaximumBytes $taskMaximumDirectRegistryValues
    $taskStage = 'client_postcheck'
    if (Get-CacheClientRunning @($taskOriginalClient, $taskCloneClient)) { throw 'A protected client started during inspection.' }
    $taskToolHash = Get-CacheToolSourceHash $taskSourcePath
    $taskInventory = [ordered]@{
        format_version = 1
        mode = 'Inspect'
        reference_kind = 'verified_current_profile_metadata_only'
        loader_consumption_proven = $false
        limitation = 'Shape metadata does not establish that the SDK loader consumes these cache entries.'
        tool_source_sha256 = $taskToolHash
        used_helper_source_sha256 = $null
        identity_verified = [bool]$taskIdentityResult.IdentityVerified
        identity = [ordered]@{
            token_sid_verified = [bool]$taskIdentityResult.TokenSidVerified
            profile_list_mapping_verified = [bool]$taskIdentityResult.ProfileListMappingVerified
            profile_known_folder_verified = [bool]$taskIdentityResult.ProfileKnownFolderVerified
            local_low_known_folder_verified = [bool]$taskIdentityResult.LocalLowKnownFolderVerified
        }
        profile = $taskProfileShape
        registry = $taskRegistryShape
        truncation = [ordered]@{
            profile_entries_truncated = [bool]$taskProfileShape.entries_truncated
            registry_values_truncated = [bool]$taskRegistryShape.values_truncated
        }
        client_started = $false
        registry_cache_values_written = $false
        sdk_cache_files_written = $false
        original_sdk_cache_untouched = $true
        output_schema_written = $true
        credentials_or_scalar_values_emitted = $false
        cache_content_hashes_recorded = $false
        official_values_copied_to_lab = $false
    }
    $taskStage = 'write_private_result'
    Write-CachePrivateJson (Join-Path $taskRunPath 'shape.json') $taskInventory
    Write-Output $taskRunPath
    exit 0
} catch {
    $taskSafeFailure = Get-CacheFailureMetadata $_
    if ($taskPrivateOutputVerified -and $null -ne $taskRunPath) {
        try {
            Write-CachePrivateJson (Join-Path $taskRunPath 'failure.json') ([ordered]@{
                format_version = 1
                mode = 'Inspect'
                code = 'SDK_CACHE_SHAPE_FAILED'
                stage = $taskStage
                metadata = $taskSafeFailure
            })
        } catch { }
    }
    Write-Output 'SDK_CACHE_SHAPE_FAILED'
    exit 1
}
