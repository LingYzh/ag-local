param(
    [ValidateSet('Preview','Inspect')][string]$Mode = 'Preview',
    [switch]$Child,
    [string]$RunId
)

# ASCII source for Windows PowerShell 5.1. Values are summarized, never emitted.
$ErrorActionPreference = 'Stop'
$taskShell = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
$taskScript = 'D:\ag-local\tools\lab\inspect-client-sdk-profile.ps1'
$taskLabRoot = 'D:\ag-local-lab'
$taskOwnerPath = Join-Path $taskLabRoot 'isolation-user-AGLocalLab.json'
$taskOutputParent = Join-Path $taskLabRoot 'logs\5.3.1-307-321'
$taskCloneExe = 'D:\ag-local-lab\clients\5.3.1-307-321\AetherGazer.exe'
$taskExpectedProfile = 'C:\Users\AGLocalLab'
$taskMaxValueBytes = 65536
$taskMaxFiles = 256
$taskMaxRoots = 8
$taskMaxDirectoryEntries = 2048

function Assert-TaskPlainPath {
    param([string]$Path)
    $taskItem = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
    while ($null -ne $taskItem) {
        if (($taskItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw 'Reparse path refused.'
        }
        if ($taskItem -is [IO.FileInfo]) { $taskItem = $taskItem.Directory }
        else { $taskItem = $taskItem.Parent }
    }
}

function Test-TaskIdentityName {
    param([string]$ActualName, [string]$ExpectedName)
    return [string]::Equals($ActualName, $ExpectedName, [StringComparison]::OrdinalIgnoreCase)
}

function Assert-TaskIdentityProfile {
    param(
        [string]$ActualSid,
        [string]$ActualName,
        [string]$OwnerSid,
        [string]$ExpectedName,
        [string]$ProfilePath,
        [string]$ExpectedProfile,
        [string]$LocalPath,
        [string]$LocalLowPath,
        [bool]$HiveLoaded,
        [bool]$PathsArePlain
    )
    $taskPathComparison = [StringComparison]::OrdinalIgnoreCase
    $taskProfileMatches = $false
    $taskLocalMatches = $false
    $taskLowMatches = $false
    try {
        $taskProfileMatches = [string]::Equals([IO.Path]::GetFullPath($ProfilePath).TrimEnd('\'),
            [IO.Path]::GetFullPath($ExpectedProfile).TrimEnd('\'), $taskPathComparison)
        $taskLocalMatches = [string]::Equals([IO.Path]::GetFullPath($LocalPath).TrimEnd('\'),
            (Join-Path $ExpectedProfile 'AppData\Local'), $taskPathComparison)
        $taskLowMatches = [string]::Equals([IO.Path]::GetFullPath($LocalLowPath).TrimEnd('\'),
            (Join-Path $ExpectedProfile 'AppData\LocalLow'), $taskPathComparison)
    } catch {
        throw 'Actual lab identity or profile contract failed.'
    }
    if ($ActualSid -cnotmatch '^S-1-5-21-(\d+-){3}\d+$' -or $ActualSid -cne $OwnerSid -or
        -not (Test-TaskIdentityName $ActualName $ExpectedName) -or
        -not $taskProfileMatches -or -not $taskLocalMatches -or -not $taskLowMatches -or
        -not $HiveLoaded -or -not $PathsArePlain) {
        throw 'Actual lab identity or profile contract failed.'
    }
}

function Get-TaskAllowedFieldName {
    param([string]$Name)
    $taskAllowedFields = @(
        'userId','userID','id','uid','token','gstoken','username','account','phone',
        'regionNo','nickName','loginType','channelId','appId','password','pwd'
    )
    foreach ($taskAllowedField in $taskAllowedFields) {
        if ([string]::Equals($Name, $taskAllowedField, [StringComparison]::OrdinalIgnoreCase)) {
            return $taskAllowedField
        }
    }
    return $null
}

function Get-TaskShapeType {
    param([object]$Value)
    if ($null -eq $Value) { return 'null' }
    if ($Value -is [string]) { return 'string' }
    if ($Value -is [bool]) { return 'boolean' }
    if ($Value -is [System.Collections.IDictionary] -or
        $Value -is [Management.Automation.PSCustomObject]) { return 'object' }
    if ($Value -is [System.Array] -or $Value -is [System.Collections.IList]) { return 'array' }
    if ($Value -is [byte[]]) { return 'binary' }
    if ($Value -is [ValueType]) { return 'number' }
    return 'other'
}

function Get-TaskJsonShape {
    param(
        [object]$Value,
        [int]$Depth = 0,
        [hashtable]$Budget = $null
    )
    if ($null -eq $Budget) { $Budget = @{ nodes = 0 } }
    $Budget.nodes = [int]$Budget.nodes + 1
    $taskType = Get-TaskShapeType $Value
    if ($Budget.nodes -gt 128) {
        return [ordered]@{ type = $taskType; shape_truncated = $true }
    }
    if ($taskType -eq 'string') {
        $taskLength = [string]$Value
        $taskReportedLength = [Math]::Min($taskLength.Length, 4096)
        return [ordered]@{ type = 'string'; string_length = $taskReportedLength; string_length_capped = ($taskLength.Length -gt 4096) }
    }
    if ($taskType -notin @('object','array')) {
        return [ordered]@{ type = $taskType }
    }
    if ($Depth -ge 4) {
        return [ordered]@{ type = $taskType; depth_truncated = $true }
    }
    if ($taskType -eq 'array') {
        $taskArrayCount = [int]$Value.Count
        $taskTake = [Math]::Min($taskArrayCount, 4)
        $taskItems = @()
        for ($taskIndex = 0; $taskIndex -lt $taskTake; $taskIndex++) {
            $taskItems += ,(Get-TaskJsonShape $Value[$taskIndex] ($Depth + 1) $Budget)
        }
        return [ordered]@{
            type = 'array'
            items_examined = $taskTake
            item_limit = 4
            items_truncated = ($taskArrayCount -gt $taskTake)
            item_shapes = $taskItems
        }
    }

    if ($Value -is [System.Collections.IDictionary]) {
        $taskPropertyEnumerator = $Value.GetEnumerator()
    } else {
        $taskPropertyEnumerator = $Value.PSObject.Properties.GetEnumerator()
    }
    $taskProperties = @()
    $taskPropertiesTruncated = $false
    while ($taskPropertyEnumerator.MoveNext()) {
        if ($taskProperties.Count -ge 64) {
            $taskPropertiesTruncated = $true
            break
        }
        $taskCurrentProperty = $taskPropertyEnumerator.Current
        if ($Value -is [System.Collections.IDictionary] -or $taskCurrentProperty.MemberType -in @('NoteProperty','Property')) {
            $taskProperties += ,$taskCurrentProperty
        }
    }
    if ($taskPropertyEnumerator -is [IDisposable]) { $taskPropertyEnumerator.Dispose() }
    $taskFields = @()
    $taskNested = @()
    $taskUnknownCount = 0
    for ($taskIndex = 0; $taskIndex -lt $taskProperties.Count; $taskIndex++) {
        $taskProperty = $taskProperties[$taskIndex]
        if ($Value -is [System.Collections.IDictionary]) {
            $taskPropertyName = [string]$taskProperty.Key
            $taskPropertyValue = $taskProperty.Value
        } else {
            $taskPropertyName = [string]$taskProperty.Name
            $taskPropertyValue = $taskProperty.Value
        }
        $taskFieldName = Get-TaskAllowedFieldName $taskPropertyName
        $taskChildShape = Get-TaskJsonShape $taskPropertyValue ($Depth + 1) $Budget
        if ($null -ne $taskFieldName) {
            $taskFields += [ordered]@{ key = $taskFieldName; shape = $taskChildShape }
        } else {
            $taskUnknownCount++
            if ($taskChildShape.type -in @('object','array')) { $taskNested += ,$taskChildShape }
        }
    }
    return [ordered]@{
        type = 'object'
        recognized_fields = $taskFields
        nested_shapes = $taskNested
        unknown_property_count = $taskUnknownCount
        properties_truncated = $taskPropertiesTruncated
    }
}

function Get-TaskValueShape {
    param(
        [object]$Value,
        [string]$Kind,
        [int]$MaximumBytes = 65536
    )
    $taskDataType = $Kind
    $taskLength = $null
    $taskText = $null
    if ($Kind -eq 'String' -or $Kind -eq 'ExpandString') {
        if ($Value -isnot [string]) {
            return [ordered]@{ format = 'opaque'; data_type = $taskDataType; length = $null }
        }
        $taskLength = [string]$Value
        $taskByteCount = [Text.Encoding]::UTF8.GetByteCount($taskLength)
        if ($taskByteCount -gt $MaximumBytes) {
            return [ordered]@{ format = 'opaque'; data_type = $taskDataType; length = [Math]::Min($taskLength.Length, 4096); length_unit = 'characters'; oversize = $true }
        }
        $taskText = $taskLength
        $taskLength = [Math]::Min($taskText.Length, 4096)
        $taskUnit = 'characters'
    } elseif ($Kind -eq 'Binary' -or $Kind -eq 'File') {
        if ($Value -isnot [byte[]]) {
            return [ordered]@{ format = 'opaque'; data_type = $taskDataType; length = $null }
        }
        $taskByteCount = $Value.Length
        if ($taskByteCount -gt $MaximumBytes) {
            return [ordered]@{ format = 'opaque'; data_type = $taskDataType; length = $taskByteCount; length_unit = 'bytes'; oversize = $true }
        }
        try {
            $taskUtf8 = New-Object Text.UTF8Encoding($false, $true)
            $taskText = $taskUtf8.GetString($Value)
        } catch {
            return [ordered]@{ format = 'opaque'; data_type = $taskDataType; length = $taskByteCount; length_unit = 'bytes'; utf8_valid = $false }
        }
        $taskLength = $taskByteCount
        $taskUnit = 'bytes'
    } else {
        return [ordered]@{ format = 'opaque'; data_type = $taskDataType; length = $null }
    }

    try {
        $taskJsonText = $taskText.TrimStart([char]0xFEFF)
        $taskJson = ConvertFrom-Json -InputObject $taskJsonText -ErrorAction Stop
    } catch {
        return [ordered]@{ format = 'opaque'; data_type = $taskDataType; length = $taskLength; length_unit = $taskUnit; utf8_valid = $true }
    }
    $taskBudget = @{ nodes = 0 }
    $taskShape = Get-TaskJsonShape $taskJson 0 $taskBudget
    return [ordered]@{
        format = 'json'
        data_type = $taskDataType
        length = $taskLength
        length_unit = $taskUnit
        utf8_valid = $true
        shape = $taskShape
    }
}

function Test-TaskRunId {
    param([string]$Value)
    return $Value -cmatch '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
}

function Test-TaskPayloadSizeWithinBound {
    param([long]$ByteLength, [long]$MaximumBytes = 65536)
    return ($ByteLength -ge 0 -and $ByteLength -le $MaximumBytes)
}

function Get-TaskRegistryPayloadPolicy {
    param([string]$DataType, [long]$ByteLength, [long]$MaximumBytes = 65536)
    $taskTypeAllowsRead = $DataType -in @('String','ExpandString','Binary')
    $taskLengthAllowsRead = Test-TaskPayloadSizeWithinBound $ByteLength $MaximumBytes
    return [ordered]@{
        read_payload = ($taskTypeAllowsRead -and $taskLengthAllowsRead)
        oversized = (-not $taskLengthAllowsRead)
        metadata_only = (-not $taskTypeAllowsRead)
    }
}

function Read-TaskBoundedFile {
    param([string]$Path, [long]$ExpectedLength)
    Assert-TaskPlainPath $Path
    if (-not (Test-TaskPayloadSizeWithinBound $ExpectedLength $taskMaxValueBytes)) {
        throw 'File metadata exceeds the bounded content-read size.'
    }
    $taskStream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        Assert-TaskPlainPath $Path
        $taskHandleLength = [long]$taskStream.Length
        if ($taskHandleLength -ne $ExpectedLength -or
            -not (Test-TaskPayloadSizeWithinBound $taskHandleLength $taskMaxValueBytes)) {
            throw 'File changed before bounded content read.'
        }
        $taskBuffer = New-Object byte[] ([int]$taskHandleLength)
        $taskOffset = 0
        while ($taskOffset -lt $taskBuffer.Length) {
            $taskRead = $taskStream.Read($taskBuffer, $taskOffset, $taskBuffer.Length - $taskOffset)
            if ($taskRead -le 0) { throw 'File truncated during bounded content read.' }
            $taskOffset += $taskRead
        }
        if ($taskStream.Position -ne $taskHandleLength -or $taskStream.Length -ne $taskHandleLength -or
            $taskStream.ReadByte() -ne -1) {
            throw 'File changed during bounded content read.'
        }
        return [pscustomobject]@{ Bytes = $taskBuffer; ByteLength = $taskHandleLength }
    } finally {
        $taskStream.Dispose()
    }
}

function New-TaskRegistryValueSummary {
    param(
        [string]$PrivateName,
        [string]$DataType,
        [long]$ByteLength,
        [object]$ValueShape
    )
    return [ordered]@{
        value_name_private = $PrivateName
        data_type = $DataType
        byte_length = $ByteLength
        value_shape = $ValueShape
    }
}

function Get-TaskRegistryValueBytes {
    param(
        [Microsoft.Win32.RegistryKey]$Key,
        [string]$ValueName,
        [string]$DataType
    )
    [uint32]$taskNativeType = 0
    [uint32]$taskByteLength = 0
    $taskHandle = $Key.Handle
    $taskStatus = [AGLocalSdkKnownFolder]::RegQueryValueExW($taskHandle, $ValueName, [IntPtr]::Zero,
        [ref]$taskNativeType, [IntPtr]::Zero, [ref]$taskByteLength)
    if ($taskStatus -ne 0 -and $taskStatus -ne 234) { throw 'Registry value size query failed.' }
    $taskExpectedTypes = @{ String = 1; ExpandString = 2; Binary = 3; DWord = 4; MultiString = 7; QWord = 11; None = 0 }
    if ($taskExpectedTypes.ContainsKey($DataType) -and $taskNativeType -ne $taskExpectedTypes[$DataType]) {
        throw 'Registry value type changed during inventory.'
    }
    $taskPolicy = Get-TaskRegistryPayloadPolicy $DataType ([long]$taskByteLength) $taskMaxValueBytes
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
        $taskReadStatus = [AGLocalSdkKnownFolder]::RegQueryValueExW($taskHandle, $ValueName, [IntPtr]::Zero,
            [ref]$taskReadType, $taskPinnedBuffer.AddrOfPinnedObject(), [ref]$taskActualLength)
        if ($taskReadStatus -ne 0 -or $taskReadType -ne $taskNativeType -or $taskActualLength -ne $taskByteLength) {
            throw 'Registry value changed during bounded read.'
        }
        return [pscustomobject]@{ Read = $true; Bytes = $taskBuffer; ByteLength = [long]$taskActualLength; Status = 'complete' }
    } finally {
        $taskPinnedBuffer.Free()
    }
}

function Get-TaskRegistryStringValue {
    param([byte[]]$Bytes)
    if (($Bytes.Length % 2) -ne 0) { throw 'Registry string byte length is invalid.' }
    $taskDecoder = New-Object Text.UnicodeEncoding($false, $false, $true)
    $taskText = $taskDecoder.GetString($Bytes)
    return $taskText.TrimEnd([char]0)
}

function Get-TaskCloneRunning {
    $taskProcesses = @(Get-CimInstance -ClassName Win32_Process -Filter "Name = 'AetherGazer.exe'" -ErrorAction Stop)
    foreach ($taskProcessRow in $taskProcesses) {
        if ($taskProcessRow.ExecutablePath -is [string] -and
            [string]::Equals([IO.Path]::GetFullPath($taskProcessRow.ExecutablePath), $taskCloneExe, [StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
    }
    return $false
}

function Remove-TaskInheritedPsModulePath {
    param([Diagnostics.ProcessStartInfo]$StartInfo)
    $taskEnvironmentVariables = $StartInfo.EnvironmentVariables
    foreach ($taskEnvironmentKey in @($taskEnvironmentVariables.Keys)) {
        if ([string]::Equals([string]$taskEnvironmentKey, 'PSModulePath', [StringComparison]::OrdinalIgnoreCase)) {
            [void]$taskEnvironmentVariables.Remove([string]$taskEnvironmentKey)
        }
    }
}

function Set-TaskHelperEnvironment {
    param([Diagnostics.ProcessStartInfo]$StartInfo, [string]$ProfilePath, [string]$TemporaryPath)
    # Accessing EnvironmentVariables materializes the caller's environment.
    # Replace its profile and compiler-temp paths before the credentialed start.
    Remove-TaskInheritedPsModulePath $StartInfo
    $taskDrive = [IO.Path]::GetPathRoot($ProfilePath).TrimEnd('\')
    $StartInfo.EnvironmentVariables['USERPROFILE'] = $ProfilePath
    $StartInfo.EnvironmentVariables['APPDATA'] = Join-Path $ProfilePath 'AppData\Roaming'
    $StartInfo.EnvironmentVariables['LOCALAPPDATA'] = Join-Path $ProfilePath 'AppData\Local'
    $StartInfo.EnvironmentVariables['HOMEDRIVE'] = $taskDrive
    $StartInfo.EnvironmentVariables['HOMEPATH'] = $ProfilePath.Substring($taskDrive.Length)
    $StartInfo.EnvironmentVariables['TEMP'] = $TemporaryPath
    $StartInfo.EnvironmentVariables['TMP'] = $TemporaryPath
}

function Get-TaskFailureMetadata {
    param([Management.Automation.ErrorRecord]$Record)
    # No message, invocation text, target object, path, SID or scalar data.
    return [ordered]@{
        error_category = $Record.CategoryInfo.Category.ToString()
        exception_hresult = [int]$Record.Exception.HResult
        script_line = [int]$Record.InvocationInfo.ScriptLineNumber
    }
}

function Get-TaskFileInventory {
    param(
        [string]$RootPath,
        [string]$PrivateRelativeRoot,
        [string]$ScopeType,
        [hashtable]$Budget
    )
    $taskRows = @()
    $taskStack = New-Object 'System.Collections.Generic.Stack[object]'
    $taskStack.Push([pscustomobject]@{ Path = $RootPath; Depth = 0 })
    $taskVisitedDirectories = 0
    $taskEntryStart = [int]$Budget.entries
    $taskReparseSkipped = 0
    $taskDirectoryTruncated = $false
    $taskScanStatus = 'complete'
    while ($taskStack.Count -gt 0) {
        if ($taskVisitedDirectories -ge 256 -or $Budget.entries -ge $taskMaxDirectoryEntries) {
            $taskDirectoryTruncated = $true
            if ($Budget.entries -ge $taskMaxDirectoryEntries) { $Budget.entries_truncated = $true }
            break
        }
        $taskFrame = $taskStack.Pop()
        $taskVisitedDirectories++
        $taskRemainingEntries = $taskMaxDirectoryEntries - [int]$Budget.entries
        $taskFolderEntryLimit = [Math]::Min(256, $taskRemainingEntries)
        $taskReadLimit = $taskFolderEntryLimit + 1
        try {
            $taskChildren = @(Get-ChildItem -LiteralPath $taskFrame.Path -Force -ErrorAction Stop | Select-Object -First $taskReadLimit)
        } catch {
            $taskScanStatus = 'incomplete'
            continue
        }
        if ($taskChildren.Count -gt $taskFolderEntryLimit) {
            $taskDirectoryTruncated = $true
            $Budget.entries_truncated = $true
            $taskChildren = @($taskChildren | Select-Object -First $taskFolderEntryLimit)
        }
        foreach ($taskChild in $taskChildren) {
            if ($Budget.entries -ge $taskMaxDirectoryEntries) {
                $Budget.entries_truncated = $true
                $taskDirectoryTruncated = $true
                break
            }
            $Budget.entries++
            if ($Budget.files -ge $taskMaxFiles) {
                $Budget.files_truncated = $true
                break
            }
            if (($taskChild.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                $taskReparseSkipped++
                continue
            }
            Assert-TaskPlainPath $taskChild.FullName
            if ($taskChild.PSIsContainer) {
                # The exact game root is inventoried first; retain SDK siblings
                # under its vendor directory without counting that game twice.
                if ($PrivateRelativeRoot -ieq 'LocalLow\yongshi' -and
                    $taskFrame.Depth -eq 0 -and $taskChild.Name -ieq 'AetherGazer') { continue }
                if ($taskFrame.Depth -lt 3) {
                    $taskStack.Push([pscustomobject]@{ Path = $taskChild.FullName; Depth = ($taskFrame.Depth + 1) })
                } else { $taskDirectoryTruncated = $true }
                continue
            }
            $Budget.files++
            $taskRelative = $taskChild.FullName.Substring($RootPath.TrimEnd('\').Length).TrimStart('\')
            $taskExtension = $taskChild.Extension.ToLowerInvariant()
            $taskRow = [ordered]@{
                relative_file_name_private = $taskRelative
                file_type = $taskExtension
                size_bytes = [long]$taskChild.Length
                content_inspected = $false
            }
            if ($taskExtension -in @('.json','.dat','.txt','.cache') -and
                (Test-TaskPayloadSizeWithinBound $taskChild.Length $taskMaxValueBytes)) {
                $taskRead = Read-TaskBoundedFile $taskChild.FullName ([long]$taskChild.Length)
                $taskRow.content_inspected = $true
                $taskRow.value_shape = Get-TaskValueShape $taskRead.Bytes 'File' $taskMaxValueBytes
            } elseif ($taskExtension -in @('.json','.dat','.txt','.cache')) {
                $taskRow.content_status = 'oversize'
            }
            $taskRows += $taskRow
        }
        if ($Budget.files_truncated -or $Budget.entries_truncated) { break }
    }
    return [ordered]@{
        root_private = $PrivateRelativeRoot
        scope_type = $ScopeType
        exists = $true
        file_count = $taskRows.Count
        files = $taskRows
        directories_visited = $taskVisitedDirectories
        entries_visited = ([int]$Budget.entries - $taskEntryStart)
        directories_truncated = $taskDirectoryTruncated
        reparse_entries_skipped = $taskReparseSkipped
        scan_status = $taskScanStatus
    }
}

function Get-TaskCandidateRoots {
    param([string]$LocalPath, [string]$LocalLowPath, [string]$ExactGamePath)
    $taskCandidatePattern = '(?i)(ysdk|yongshi|ys4fun|unity|aethergazer|zfgamebrowser)'
    $taskRows = @()
    $taskTruncated = $false
    $taskReparseCandidatesSkipped = 0
    $taskExactGameRootExists = Test-Path -LiteralPath $ExactGamePath -PathType Container -ErrorAction Stop
    if ($taskExactGameRootExists) {
        Assert-TaskPlainPath $ExactGamePath
        $taskRows += [pscustomobject]@{ Path = $ExactGamePath; Relative = 'LocalLow\yongshi\AetherGazer'; Kind = 'game-specific-local-low' }
    }
    foreach ($taskBase in @(@{Path=$LocalPath;Name='Local'}, @{Path=$LocalLowPath;Name='LocalLow'})) {
        try {
            $taskChildren = @(Get-ChildItem -LiteralPath $taskBase.Path -Directory -Force -ErrorAction Stop | Select-Object -First 128)
        } catch {
            throw 'Verified Known Folder listing failed.'
        }
        if ($taskChildren.Count -ge 128) { $taskTruncated = $true }
        foreach ($taskCandidate in $taskChildren) {
            if ($taskCandidate.Name -notmatch $taskCandidatePattern) { continue }
            if (($taskCandidate.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                $taskReparseCandidatesSkipped++
                continue
            }
            Assert-TaskPlainPath $taskCandidate.FullName
            $taskRelative = $taskBase.Name + '\' + $taskCandidate.Name
            $taskDuplicate = @($taskRows | Where-Object { [string]::Equals($_.Path, $taskCandidate.FullName, [StringComparison]::OrdinalIgnoreCase) }).Count -gt 0
            if (-not $taskDuplicate) {
                if ($taskRows.Count -ge $taskMaxRoots) {
                    $taskTruncated = $true
                    continue
                }
                $taskRows += [pscustomobject]@{ Path = $taskCandidate.FullName; Relative = $taskRelative; Kind = 'candidate-top-level' }
            }
        }
    }
    if ($taskRows.Count -gt $taskMaxRoots) {
        $taskRows = @($taskRows | Select-Object -First $taskMaxRoots)
        $taskTruncated = $true
    }
    return [pscustomobject]@{
        Roots = $taskRows
        Truncated = $taskTruncated
        ExactGameRootExists = $taskExactGameRootExists
        ReparseCandidatesSkipped = $taskReparseCandidatesSkipped
    }
}

function Get-TaskRegistryNode {
    param(
        [Microsoft.Win32.RegistryKey]$Key,
        [string]$RelativeKeyPrivate,
        [int]$Depth,
        [hashtable]$Budget,
        [string[]]$SkipSubKeys = @()
    )
    if ($Budget.keys -ge 64) {
        $Budget.keys_truncated = $true
        return $null
    }
    $Budget.keys++
    $taskValueRows = @()
    $taskValueNames = @($Key.GetValueNames())
    foreach ($taskValueName in $taskValueNames) {
        if ($Budget.values -ge 256) {
            $Budget.values_truncated = $true
            break
        }
        $Budget.values++
        $taskKind = $Key.GetValueKind([string]$taskValueName).ToString()
        $taskPayload = Get-TaskRegistryValueBytes $Key ([string]$taskValueName) $taskKind
        $taskShape = [ordered]@{ format = 'not_inspected'; data_type = $taskKind }
        if ($taskKind -in @('String','ExpandString','Binary')) {
            if (-not $taskPayload.Read) {
                $taskShape = [ordered]@{
                    format = 'opaque'
                    data_type = $taskKind
                    length = $taskPayload.ByteLength
                    length_unit = 'bytes'
                    oversize = $true
                }
            } elseif ($taskKind -in @('String','ExpandString')) {
                try {
                    $taskRegistryText = Get-TaskRegistryStringValue $taskPayload.Bytes
                    $taskShape = Get-TaskValueShape $taskRegistryText $taskKind $taskMaxValueBytes
                } catch {
                    $taskShape = [ordered]@{
                        format = 'opaque'
                        data_type = $taskKind
                        length = $taskPayload.ByteLength
                        length_unit = 'bytes'
                        utf16_valid = $false
                    }
                }
            } else {
                $taskShape = Get-TaskValueShape $taskPayload.Bytes $taskKind $taskMaxValueBytes
            }
        }
        $taskValueRows += New-TaskRegistryValueSummary ([string]$taskValueName) $taskKind $taskPayload.ByteLength $taskShape
    }
    $taskChildNames = @($Key.GetSubKeyNames())
    $taskChildren = @()
    $taskSkippedDuplicateCount = 0
    if ($Depth -ge 3 -and $taskChildNames.Count -gt 0) { $Budget.depth_truncated = $true }
    if ($Depth -lt 3) {
        foreach ($taskChildName in $taskChildNames) {
            if ($Depth -eq 0 -and $taskChildName -in $SkipSubKeys) {
                $taskSkippedDuplicateCount++
                continue
            }
            if ($Budget.keys -ge 64) {
                $Budget.keys_truncated = $true
                break
            }
            $taskChildKey = $Key.OpenSubKey([string]$taskChildName, $false)
            if ($null -eq $taskChildKey) { continue }
            try {
                $taskChildNode = Get-TaskRegistryNode $taskChildKey ($RelativeKeyPrivate + '\' + $taskChildName) ($Depth + 1) $Budget @()
                if ($null -ne $taskChildNode) { $taskChildren += $taskChildNode }
            } finally {
                $taskChildKey.Dispose()
            }
        }
    }
    return [ordered]@{
        relative_key_private = $RelativeKeyPrivate
        value_count = $taskValueRows.Count
        values = $taskValueRows
        subkey_count = $taskChildNames.Count
        subkeys_truncated = ($taskChildNames.Count -gt $taskChildren.Count + $taskSkippedDuplicateCount)
        duplicate_subkeys_not_rescanned = $taskSkippedDuplicateCount
        subkeys = $taskChildren
    }
}

function Get-TaskRegistryInventory {
    $taskSoftware = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Software', $false)
    if ($null -eq $taskSoftware) { throw 'Current-user software key unavailable.' }
    $taskKnownRoot = $null
    $taskCompanyKey = $null
    try {
        $taskCompanyKey = $taskSoftware.OpenSubKey('yongshi', $false)
        if ($null -ne $taskCompanyKey) { $taskKnownRoot = $taskCompanyKey.OpenSubKey('AetherGazer', $false) }
        $taskKnownInventory = $null
        $taskBudget = @{ keys = 0; values = 0; keys_truncated = $false; values_truncated = $false; depth_truncated = $false }
        if ($null -ne $taskKnownRoot) {
            $taskKnownInventory = Get-TaskRegistryNode $taskKnownRoot 'yongshi\AetherGazer' 0 $taskBudget @()
        }
        $taskOtherNames = @()
        $taskRootListingTruncated = $false
        $taskDirectNames = @($taskSoftware.GetSubKeyNames())
        $taskPrefixPattern = '(?i)^(yongshi|ysdk|ys4fun|AetherGazer)'
        foreach ($taskDirectName in $taskDirectNames) {
            if ($taskDirectName -notmatch $taskPrefixPattern) { continue }
            if ($taskOtherNames.Count -ge 32) { $taskRootListingTruncated = $true; break }
            $taskOtherNames += [string]$taskDirectName
        }
        $taskOtherInventories = @()
        foreach ($taskOtherName in $taskOtherNames) {
            if ($taskBudget.keys -ge 64) { $taskBudget.keys_truncated = $true; break }
            $taskOtherKey = $taskSoftware.OpenSubKey([string]$taskOtherName, $false)
            if ($null -eq $taskOtherKey) { continue }
            try {
                $taskSkipSubKeys = @()
                if ($taskOtherName -ieq 'yongshi') { $taskSkipSubKeys = @('AetherGazer') }
                $taskOtherNode = Get-TaskRegistryNode $taskOtherKey ([string]$taskOtherName) 0 $taskBudget $taskSkipSubKeys
                $taskOtherInventories += [ordered]@{
                    root_name_private = [string]$taskOtherName
                    inventory = $taskOtherNode
                }
            } finally {
                $taskOtherKey.Dispose()
            }
        }
        return [ordered]@{
            known_root = 'HKCU\Software\yongshi\AetherGazer'
            known_root_exists = ($null -ne $taskKnownRoot)
            known_root_inventory = $taskKnownInventory
            keys_visited = $taskBudget.keys
            values_visited = $taskBudget.values
            keys_truncated = $taskBudget.keys_truncated
            values_truncated = $taskBudget.values_truncated
            depth_truncated = $taskBudget.depth_truncated
            other_software_roots_private = $taskOtherInventories
            other_software_root_names_private = $taskOtherNames
            other_root_names_truncated = $taskRootListingTruncated
        }
    } finally {
        if ($null -ne $taskKnownRoot) { $taskKnownRoot.Dispose() }
        if ($null -ne $taskCompanyKey) { $taskCompanyKey.Dispose() }
        $taskSoftware.Dispose()
    }
}

function Write-TaskParentFailure {
    param([string]$RunPath, [string]$Code)
    try {
        if ((Test-Path -LiteralPath $RunPath -PathType Container) -and
            -not (Test-Path -LiteralPath (Join-Path $RunPath 'parent-failure.json'))) {
            Assert-TaskPlainPath $RunPath
            [ordered]@{ format_version = 1; code = $Code } | ConvertTo-Json |
                Set-Content -LiteralPath (Join-Path $RunPath 'parent-failure.json') -Encoding UTF8
        }
    } catch { }
}

if ($Child -and $Mode -ne 'Inspect') { throw 'Child mode is supported only for Inspect.' }
if ($Child -and -not (Test-TaskRunId $RunId)) { throw 'Invalid child run identifier.' }
if (-not $Child -and $RunId) { throw 'Run identifiers are parent-managed.' }

Assert-TaskPlainPath $taskLabRoot
Assert-TaskPlainPath $taskOwnerPath
Assert-TaskPlainPath $taskOutputParent
$taskOwner = Get-Content -LiteralPath $taskOwnerPath -Raw -ErrorAction Stop | ConvertFrom-Json
if ($taskOwner.user_name -cne 'AGLocalLab' -or $taskOwner.provisioned -isnot [bool] -or -not $taskOwner.provisioned -or
    $taskOwner.account_enabled -isnot [bool] -or -not $taskOwner.account_enabled -or
    $taskOwner.sid -isnot [string] -or $taskOwner.sid -cnotmatch '^S-1-5-21-(\d+-){3}\d+$') {
    throw 'Provisioned lab account required.'
}

if ($Mode -eq 'Preview') {
    [ordered]@{
        format_version = 1
        mode = 'Preview'
        user_name = 'AGLocalLab'
        output_parent_verified = $true
        output_scope = 'new sdk-profile-UUID directory only'
        manual_lab_credential_required_for_inspect = $true
        profile_cache_read = $false
        registry_read = $false
        client_started = $false
        files_written = $false
    } | ConvertTo-Json
    exit 0
}

if (-not $Child) {
    if (Get-TaskCloneRunning) { throw 'The verified clone is running; close it normally before inspection.' }
    $RunId = [Guid]::NewGuid().ToString()
    $taskRun = Join-Path $taskOutputParent ('sdk-profile-' + $RunId)
    if (Test-Path -LiteralPath $taskRun) { throw 'New unique output directory required.' }
    New-Item -Path $taskRun -ItemType Directory | Out-Null
    Assert-TaskPlainPath $taskRun
    $taskHelperTemp = Join-Path $taskRun 'temp'
    New-Item -Path $taskHelperTemp -ItemType Directory | Out-Null
    Assert-TaskPlainPath $taskHelperTemp
    Write-Output ('Run directory: ' + $taskRun)
    $taskName = [Environment]::MachineName + '\AGLocalLab'
    $taskCredential = $null
    $taskProcess = $null
    $taskCode = $null
    try {
        $taskCredential = Get-Credential -UserName $taskName -Message 'Enter only the NEW isolated lab account password'
        if ($null -eq $taskCredential -or $taskCredential.UserName -cne $taskName) {
            Write-TaskParentFailure $taskRun 'CREDENTIAL_INPUT_CANCELLED'
            throw 'Lab credential input was cancelled or did not match.'
        }
        $taskStartInfo = New-Object Diagnostics.ProcessStartInfo
        $taskStartInfo.FileName = $taskShell
        $taskStartInfo.Arguments = '-NoProfile -NonInteractive -EP Bypass -File "' + $taskScript + '" -Mode Inspect -Child -RunId ' + $RunId
        $taskStartInfo.UseShellExecute = $false
        $taskStartInfo.LoadUserProfile = $true
        $taskStartInfo.WorkingDirectory = $taskLabRoot
        $taskStartInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
        Set-TaskHelperEnvironment $taskStartInfo $taskExpectedProfile $taskHelperTemp
        $taskStartInfo.Domain = [Environment]::MachineName
        $taskStartInfo.UserName = 'AGLocalLab'
        $taskStartInfo.Password = $taskCredential.Password
        $taskProcess = New-Object Diagnostics.Process
        $taskProcess.StartInfo = $taskStartInfo
        if (-not $taskProcess.Start()) {
            Write-TaskParentFailure $taskRun 'HELPER_LAUNCH_FAILED'
            throw 'Profile helper process creation failed.'
        }
        $taskCredential.Password.Dispose()
        if (-not $taskProcess.WaitForExit(60000)) {
            Write-TaskParentFailure $taskRun 'HELPER_TIMEOUT'
            throw 'Profile helper timed out; do not retry this run while it may still be active.'
        }
        $taskCode = $taskProcess.ExitCode
        if ($null -eq $taskCode -or $taskCode -isnot [int]) {
            Write-TaskParentFailure $taskRun 'HELPER_EXIT_UNAVAILABLE'
            throw 'Profile helper exit state is unavailable.'
        }
        [ordered]@{ format_version = 1; mode = 'Inspect'; run_id = $RunId; helper_exit_code = $taskCode } |
            ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskRun 'helper-status.json') -Encoding UTF8
        if ($taskCode -ne 0 -or (Test-Path -LiteralPath (Join-Path $taskRun 'failure.json')) -or
            -not (Test-Path -LiteralPath (Join-Path $taskRun 'inventory.json'))) {
            Write-TaskParentFailure $taskRun 'HELPER_REPORTED_FAILURE'
            throw 'Profile inventory did not complete; inspect the run receipts.'
        }
    } catch {
        if (-not (Test-Path -LiteralPath (Join-Path $taskRun 'parent-failure.json'))) {
            Write-TaskParentFailure $taskRun 'PARENT_INSPECT_FAILED'
        }
        throw
    } finally {
        if ($null -ne $taskProcess) { $taskProcess.Dispose() }
        if ($null -ne $taskCredential) { $taskCredential.Password.Dispose() }
    }
    exit 0
}

$taskRun = Join-Path $taskOutputParent ('sdk-profile-' + $RunId)
$taskFailurePath = Join-Path $taskRun 'failure.json'
$taskStage = 'identity'
try {
    if (-not (Test-Path -LiteralPath $taskRun -PathType Container) -or
        (Test-Path -LiteralPath (Join-Path $taskRun 'inventory.json')) -or
        (Test-Path -LiteralPath $taskFailurePath)) { throw 'New explicit child run directory required.' }
    Assert-TaskPlainPath $taskRun
    $taskStage = 'identity_actual_token'
    $taskIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $taskExpectedName = [Environment]::MachineName + '\AGLocalLab'
    if ($taskIdentity.User.Value -cne $taskOwner.sid -or
        -not (Test-TaskIdentityName $taskIdentity.Name $taskExpectedName)) { throw 'Wrong actual lab identity.' }
    $taskStage = 'identity_profile_mapping'
    $taskProfileKey = 'Registry::HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\' + $taskOwner.sid
    $taskProfile = [Environment]::ExpandEnvironmentVariables((Get-ItemProperty -LiteralPath $taskProfileKey -Name ProfileImagePath -ErrorAction Stop).ProfileImagePath)
    if (-not [string]::Equals($taskProfile, $taskExpectedProfile, [StringComparison]::OrdinalIgnoreCase)) { throw 'Unexpected lab profile mapping.' }
    $taskStage = 'identity_loaded_hive'
    $taskLoadedHive = 'Registry::HKEY_USERS\' + $taskOwner.sid
    if (-not (Test-Path -LiteralPath $taskLoadedHive)) { throw 'Expected lab profile hive is not loaded.' }

    $taskStage = 'identity_temporary_environment'
    $taskHelperTemp = Join-Path $taskRun 'temp'
    Assert-TaskPlainPath $taskHelperTemp
    if ($env:TEMP -cne $taskHelperTemp -or $env:TMP -cne $taskHelperTemp -or
        $env:USERPROFILE -cne $taskExpectedProfile) { throw 'Helper environment binding mismatch.' }

    $taskStage = 'identity_native_interop'
    $taskKnownFolderSource = 'using System; using System.Runtime.InteropServices; using Microsoft.Win32.SafeHandles; public static class AGLocalSdkKnownFolder { [DllImport("shell32.dll", CharSet=CharSet.Unicode)] public static extern int SHGetKnownFolderPath(ref Guid id, uint flags, IntPtr token, out IntPtr path); [DllImport("advapi32.dll", CharSet=CharSet.Unicode, EntryPoint="RegQueryValueExW")] public static extern int RegQueryValueExW(SafeRegistryHandle key, string valueName, IntPtr reserved, out uint type, IntPtr data, ref uint dataSize); }'
    Add-Type -TypeDefinition $taskKnownFolderSource | Out-Null
    $taskLocalId = [Guid]'F1B32785-6FBA-4FCF-9D55-7B8E7F157091'
    $taskLowId = [Guid]'A520A1A4-1780-4FF6-BD18-167343C5AF16'
    $taskLocalPointer = [IntPtr]::Zero
    $taskLowPointer = [IntPtr]::Zero
    try {
        $taskStage = 'identity_local_known_folder'
        $taskLocalResult = [AGLocalSdkKnownFolder]::SHGetKnownFolderPath([ref]$taskLocalId, 0, [IntPtr]::Zero, [ref]$taskLocalPointer)
        if ($taskLocalResult -ne 0) { throw 'Local Known Folder resolution failed.' }
        $taskStage = 'identity_local_low_known_folder'
        $taskLowResult = [AGLocalSdkKnownFolder]::SHGetKnownFolderPath([ref]$taskLowId, 0, [IntPtr]::Zero, [ref]$taskLowPointer)
        if ($taskLowResult -ne 0) { throw 'LocalLow Known Folder resolution failed.' }
        $taskLocal = [Runtime.InteropServices.Marshal]::PtrToStringUni($taskLocalPointer)
        $taskLow = [Runtime.InteropServices.Marshal]::PtrToStringUni($taskLowPointer)
    } finally {
        if ($taskLocalPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::FreeCoTaskMem($taskLocalPointer) }
        if ($taskLowPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::FreeCoTaskMem($taskLowPointer) }
    }
    $taskStage = 'identity_plain_profile_path'
    Assert-TaskPlainPath $taskProfile
    $taskStage = 'identity_plain_local_path'
    Assert-TaskPlainPath $taskLocal
    $taskStage = 'identity_plain_local_low_path'
    Assert-TaskPlainPath $taskLow
    $taskStage = 'identity_final_contract'
    Assert-TaskIdentityProfile -ActualSid $taskIdentity.User.Value -ActualName $taskIdentity.Name -OwnerSid $taskOwner.sid `
        -ExpectedName $taskExpectedName -ProfilePath $taskProfile -ExpectedProfile $taskExpectedProfile `
        -LocalPath $taskLocal -LocalLowPath $taskLow -HiveLoaded $true -PathsArePlain $true

    $taskStage = 'process_precheck'
    if (Get-TaskCloneRunning) { throw 'The verified clone is running.' }
    $taskStage = 'registry_inventory'
    $taskRegistry = Get-TaskRegistryInventory
    $taskStage = 'profile_inventory'
    $taskExactGamePath = Join-Path $taskLow 'yongshi\AetherGazer'
    $taskRootDiscovery = Get-TaskCandidateRoots $taskLocal $taskLow $taskExactGamePath
    $taskFileBudget = @{ files = 0; files_truncated = $false; entries = 0; entries_truncated = $false }
    $taskScopes = @()
    foreach ($taskRoot in $taskRootDiscovery.Roots) {
        if ($taskFileBudget.files -ge $taskMaxFiles) { $taskFileBudget.files_truncated = $true; break }
        $taskScopes += Get-TaskFileInventory $taskRoot.Path $taskRoot.Relative $taskRoot.Kind $taskFileBudget
    }
    if (-not $taskRootDiscovery.ExactGameRootExists) {
        $taskScopes = @([ordered]@{
            root_private = 'LocalLow\yongshi\AetherGazer'
            scope_type = 'game-specific-local-low'
            exists = $false
            file_count = 0
            files = @()
            directories_visited = 0
            entries_visited = 0
            directories_truncated = $false
            reparse_entries_skipped = 0
            scan_status = 'not_found'
        }) + @($taskScopes)
    }
    $taskStage = 'process_postcheck'
    if (Get-TaskCloneRunning) { throw 'The verified clone started during inspection.' }
    $taskStage = 'write_inventory'
    $taskInventory = [ordered]@{
        format_version = 1
        mode = 'Inspect'
        identity_verified = $true
        identity = [ordered]@{
            lab_user_name_matches = $true
            sid_matches_owner = $true
            profile_list_mapping_verified = $true
            loaded_hive_verified = $true
            local_known_folder_verified = $true
            local_low_known_folder_verified = $true
        }
        profile_scopes = $taskScopes
        registry = $taskRegistry
        truncation = [ordered]@{
            profile_roots_truncated = [bool]$taskRootDiscovery.Truncated
            profile_files_truncated = [bool]$taskFileBudget.files_truncated
            profile_directory_entries_truncated = [bool]$taskFileBudget.entries_truncated
            registry_keys_truncated = [bool]$taskRegistry.keys_truncated
            registry_values_truncated = [bool]$taskRegistry.values_truncated
            registry_other_roots_truncated = [bool]$taskRegistry.other_root_names_truncated
        }
        client_started = $false
        profile_candidate_reparse_roots_skipped = $taskRootDiscovery.ReparseCandidatesSkipped
        registry_written = $false
        profile_files_written = $false
        official_state_read = $false
        content_hashes_recorded = $false
    }
    $taskInventory | ConvertTo-Json -Depth 32 | Set-Content -LiteralPath (Join-Path $taskRun 'inventory.json') -Encoding UTF8
    exit 0
} catch {
    $taskSafeFailure = Get-TaskFailureMetadata $_
    try {
        if ((Test-Path -LiteralPath $taskRun -PathType Container) -and
            -not (Test-Path -LiteralPath $taskFailurePath)) {
            Assert-TaskPlainPath $taskRun
            [ordered]@{ format_version = 1; code = 'SDK_PROFILE_INVENTORY_FAILED'; stage = $taskStage; metadata = $taskSafeFailure } |
                ConvertTo-Json | Set-Content -LiteralPath $taskFailurePath -Encoding UTF8
        }
    } catch { }
    exit 1
}
