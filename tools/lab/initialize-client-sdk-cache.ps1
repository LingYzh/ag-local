param(
    [ValidateSet('Preview','Apply','Verify','Remove')][string]$Mode = 'Preview',
    [switch]$Child,
    [string]$RunId,
    [string]$SeedSHA
)

# ASCII source for Windows PowerShell 5.1 and PowerShell 7+.
$ErrorActionPreference = 'Stop'
$taskShell = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
$taskScript = 'D:\ag-local\tools\lab\initialize-client-sdk-cache.ps1'
$taskLabRoot = 'D:\ag-local-lab'
$taskOwnerPath = Join-Path $taskLabRoot 'isolation-user-AGLocalLab.json'
$taskDataRoot = Join-Path $taskLabRoot 'data\5.3.1-307-321'
$taskSeedPath = Join-Path $taskDataRoot 'local-sdk-cache-seed.json'
$taskOwnershipPath = Join-Path $taskDataRoot 'SDK-cache-ownership.json'
$taskOutputParent = Join-Path $taskLabRoot 'logs\5.3.1-307-321'
$taskCloneExe = 'D:\ag-local-lab\clients\5.3.1-307-321\AetherGazer.exe'
$taskExpectedProfile = 'C:\Users\AGLocalLab'
$taskExpectedLocal = Join-Path $taskExpectedProfile 'AppData\Local'
$taskExpectedLocalLow = Join-Path $taskExpectedProfile 'AppData\LocalLow'
$taskExpectedSdkDirectory = Join-Path $taskExpectedLocalLow 'yongshi\AetherGazer'
$taskExpectedCachePath = Join-Path $taskExpectedSdkDirectory 'ys_prefs.json'
$taskMaximumSeedBytes = 4096
$taskMaximumCacheBytes = 8192

function Assert-TaskPlainPath {
    param([string]$Path, [switch]$AllowMissingLeaf)
    $taskPath = [IO.Path]::GetFullPath($Path)
    if (-not (Test-Path -LiteralPath $taskPath)) {
        if (-not $AllowMissingLeaf) { throw 'Required path is missing.' }
        $taskParent = [IO.Path]::GetDirectoryName($taskPath)
        if (-not (Test-Path -LiteralPath $taskParent -PathType Container)) { throw 'Required parent path is missing.' }
        $taskItem = Get-Item -LiteralPath $taskParent -Force -ErrorAction Stop
    } else {
        $taskItem = Get-Item -LiteralPath $taskPath -Force -ErrorAction Stop
    }
    while ($null -ne $taskItem) {
        if (($taskItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw 'Reparse path refused.'
        }
        if ($taskItem -is [IO.FileInfo]) { $taskItem = $taskItem.Directory }
        else { $taskItem = $taskItem.Parent }
    }
}

function Test-TaskRunId {
    param([string]$Value)
    return $Value -cmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z'
}

function Test-TaskIdentityName {
    param([string]$ActualName, [string]$ExpectedName)
    return [string]::Equals($ActualName, $ExpectedName, [StringComparison]::OrdinalIgnoreCase)
}

function Test-TaskPathRole {
    param([string]$Path, [string]$ExpectedPath, [ValidateSet('Seed','Owner','OutputParent','RunDirectory','RunTemporary','SdkDirectory','SdkCache','Profile','Local','LocalLow')][string]$Role)
    try {
        $taskActualFull = [IO.Path]::GetFullPath($Path).TrimEnd('\')
        $taskExpectedFull = [IO.Path]::GetFullPath($ExpectedPath).TrimEnd('\')
        $taskExpectedRolePath = $null
        if ($Role -eq 'Seed') { $taskExpectedRolePath = 'D:\ag-local-lab\data\5.3.1-307-321\local-sdk-cache-seed.json' }
        elseif ($Role -eq 'Owner') { $taskExpectedRolePath = 'D:\ag-local-lab\isolation-user-AGLocalLab.json' }
        elseif ($Role -eq 'OutputParent') { $taskExpectedRolePath = 'D:\ag-local-lab\logs\5.3.1-307-321' }
        elseif ($Role -eq 'Profile') { $taskExpectedRolePath = 'C:\Users\AGLocalLab' }
        elseif ($Role -eq 'Local') { $taskExpectedRolePath = 'C:\Users\AGLocalLab\AppData\Local' }
        elseif ($Role -eq 'LocalLow') { $taskExpectedRolePath = 'C:\Users\AGLocalLab\AppData\LocalLow' }
        elseif ($Role -eq 'SdkDirectory') { $taskExpectedRolePath = 'C:\Users\AGLocalLab\AppData\LocalLow\yongshi\AetherGazer' }
        elseif ($Role -eq 'SdkCache') { $taskExpectedRolePath = 'C:\Users\AGLocalLab\AppData\LocalLow\yongshi\AetherGazer\ys_prefs.json' }
        elseif ($Role -eq 'RunDirectory') {
            if ($taskExpectedFull -cnotmatch '\AD:\\ag-local-lab\\logs\\5\.3\.1-307-321\\sdk-cache-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z') { return $false }
            $taskExpectedRolePath = $taskExpectedFull
        }
        elseif ($Role -eq 'RunTemporary') {
            if ($taskExpectedFull -cnotmatch '\AD:\\ag-local-lab\\logs\\5\.3\.1-307-321\\sdk-cache-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\\temp\z') { return $false }
            $taskExpectedRolePath = $taskExpectedFull
        }
        if ($null -eq $taskExpectedRolePath) { return $false }
        if (-not [string]::Equals($taskExpectedFull, [IO.Path]::GetFullPath($taskExpectedRolePath).TrimEnd('\'), [StringComparison]::OrdinalIgnoreCase)) { return $false }
        return [string]::Equals($taskActualFull, $taskExpectedFull, [StringComparison]::OrdinalIgnoreCase)
    } catch {
        return $false
    }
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
        [string]$ExpectedLocal,
        [string]$LocalLowPath,
        [string]$ExpectedLocalLow,
        [bool]$HiveLoaded,
        [bool]$PathsArePlain
    )
    if ($ActualSid -cnotmatch '\AS-1-5-21-(\d+-){3}\d+\z' -or $ActualSid -cne $OwnerSid -or
        -not (Test-TaskIdentityName $ActualName $ExpectedName) -or
        -not (Test-TaskPathRole $ProfilePath $ExpectedProfile 'Profile') -or
        -not (Test-TaskPathRole $LocalPath $ExpectedLocal 'Local') -or
        -not (Test-TaskPathRole $LocalLowPath $ExpectedLocalLow 'LocalLow') -or
        -not $HiveLoaded -or -not $PathsArePlain) {
        throw 'Actual lab identity or profile contract failed.'
    }
}

function Test-TaskIntegerValue {
    param([object]$Value)
    if ($null -eq $Value -or $Value -is [bool]) { return $false }
    return ($Value -is [byte] -or $Value -is [sbyte] -or $Value -is [int16] -or
        $Value -is [uint16] -or $Value -is [int32] -or $Value -is [uint32] -or
        $Value -is [int64] -or $Value -is [uint64])
}

function Test-TaskExactObjectFields {
    param([object]$Value, [string[]]$ExpectedFields)
    if ($null -eq $Value) { return $false }
    $taskNames = @()
    if ($Value -is [System.Collections.IDictionary]) {
        $taskNames = @($Value.Keys | ForEach-Object { [string]$_ })
    } elseif ($Value -is [Management.Automation.PSCustomObject]) {
        $taskNames = @($Value.PSObject.Properties | ForEach-Object { [string]$_.Name })
    } else {
        return $false
    }
    if ($taskNames.Count -ne $ExpectedFields.Count) { return $false }
    foreach ($taskExpectedField in $ExpectedFields) {
        if (-not ($taskNames -ccontains $taskExpectedField)) { return $false }
    }
    return $true
}

function Get-TaskObjectField {
    param([object]$Value, [string]$Name)
    if ($Value -is [System.Collections.IDictionary]) {
        foreach ($taskKey in $Value.Keys) {
            if ([string]$taskKey -ceq $Name) { return $Value[$taskKey] }
        }
    } elseif ($Value -is [Management.Automation.PSCustomObject]) {
        foreach ($taskProperty in $Value.PSObject.Properties) {
            if ($taskProperty.Name -ceq $Name) { return $taskProperty.Value }
        }
    }
    throw 'Required JSON field is missing.'
}

function Assert-TaskSeedObject {
    param([object]$Value)
    if (-not (Test-TaskExactObjectFields $Value @('format_version','tuple','origin','seed_id','created_unix_ms','sdk_user_id','sdk_token','phone','password'))) {
        throw 'Seed root fields are invalid.'
    }
    $taskTuple = Get-TaskObjectField $Value 'tuple'
    if (-not (Test-TaskExactObjectFields $taskTuple @('app','resource','version'))) { throw 'Seed tuple fields are invalid.' }
    $taskFormatVersion = Get-TaskObjectField $Value 'format_version'
    $taskApp = Get-TaskObjectField $taskTuple 'app'
    $taskResource = Get-TaskObjectField $taskTuple 'resource'
    $taskVersion = Get-TaskObjectField $taskTuple 'version'
    $taskOrigin = Get-TaskObjectField $Value 'origin'
    $taskSeedId = Get-TaskObjectField $Value 'seed_id'
    $taskCreated = Get-TaskObjectField $Value 'created_unix_ms'
    $taskUserId = Get-TaskObjectField $Value 'sdk_user_id'
    $taskToken = Get-TaskObjectField $Value 'sdk_token'
    $taskPhone = Get-TaskObjectField $Value 'phone'
    $taskPassword = Get-TaskObjectField $Value 'password'
    if (-not (Test-TaskIntegerValue $taskFormatVersion) -or [long]$taskFormatVersion -ne 1 -or
        -not (Test-TaskIntegerValue $taskApp) -or [long]$taskApp -ne 307 -or
        -not (Test-TaskIntegerValue $taskResource) -or [long]$taskResource -ne 321 -or
        $taskVersion -isnot [string] -or $taskVersion -cne '5.3.1' -or
        $taskOrigin -isnot [string] -or $taskOrigin -cne 'generated-local-sdk-cache' -or
        $taskSeedId -isnot [string] -or $taskSeedId -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\z' -or
        -not (Test-TaskIntegerValue $taskCreated) -or [long]$taskCreated -lt 1000000000000 -or [long]$taskCreated -gt 4102444800000 -or
        -not (Test-TaskIntegerValue $taskUserId) -or [long]$taskUserId -lt 100000000000000000 -or [long]$taskUserId -ge 900000000000000000 -or
        $taskToken -isnot [string] -or $taskToken.Length -ne 51 -or $taskToken -cnotmatch ('\A[0-9a-f]{32}\.' + [string]$taskUserId + '\z') -or
        $taskPhone -isnot [string] -or $taskPhone -cne '13800000000' -or
        $taskPassword -isnot [string] -or $taskPassword -cne 'AGLab001') {
        throw 'Seed values do not match the local SDK cache contract.'
    }
    return [pscustomobject]@{
        format_version = [int]$taskFormatVersion
        app = [int]$taskApp
        resource = [int]$taskResource
        version = [string]$taskVersion
        origin = [string]$taskOrigin
        seed_id = [string]$taskSeedId
        created_unix_ms = [long]$taskCreated
        sdk_user_id = [long]$taskUserId
        sdk_token = [string]$taskToken
        phone = [string]$taskPhone
        password = [string]$taskPassword
    }
}

function Test-TaskJsonHasDuplicateKeys {
    param([string]$Text)
    $taskObjects = New-Object 'System.Collections.Generic.Stack[object]'
    $taskInsideString = $false
    $taskEscaped = $false
    $taskStringStart = -1
    for ($taskIndex = 0; $taskIndex -lt $Text.Length; $taskIndex++) {
        $taskCharacter = $Text[$taskIndex]
        if ($taskInsideString) {
            if ($taskEscaped) { $taskEscaped = $false; continue }
            if ($taskCharacter -eq [char]92) { $taskEscaped = $true; continue }
            if ($taskCharacter -eq [char]34) {
                $taskInsideString = $false
                $taskNext = $taskIndex + 1
                while ($taskNext -lt $Text.Length -and [char]::IsWhiteSpace($Text[$taskNext])) { $taskNext++ }
                if ($taskNext -lt $Text.Length -and $Text[$taskNext] -eq [char]58) {
                    if ($taskObjects.Count -eq 0) { return $true }
                    $taskToken = $Text.Substring($taskStringStart, $taskIndex - $taskStringStart + 1)
                    if ($taskToken.IndexOf([char]92) -ge 0) { return $true }
                    $taskKey = $taskToken.Substring(1, $taskToken.Length - 2)
                    $taskKeySet = $taskObjects.Peek()
                    if ($taskKeySet.ContainsKey($taskKey)) { return $true }
                    $taskKeySet.Add($taskKey, $true)
                }
                continue
            }
            continue
        }
        if ($taskCharacter -eq [char]34) {
            $taskInsideString = $true
            $taskStringStart = $taskIndex
        } elseif ($taskCharacter -eq [char]123) {
            $taskObjects.Push((New-Object 'System.Collections.Generic.Dictionary[string,bool]' ([StringComparer]::Ordinal)))
        } elseif ($taskCharacter -eq [char]125) {
            if ($taskObjects.Count -eq 0) { return $true }
            $null = $taskObjects.Pop()
        }
    }
    return ($taskInsideString -or $taskObjects.Count -ne 0)
}

function ConvertFrom-TaskJsonStrict {
    param([string]$Text)
    if (Test-TaskJsonHasDuplicateKeys $Text) { throw 'Duplicate or malformed JSON object keys refused.' }
    return ConvertFrom-Json -InputObject $Text -ErrorAction Stop
}

function Assert-TaskCachePayload {
    param([string]$Text, [object]$Seed)
    $taskRoot = ConvertFrom-TaskJsonStrict $Text
    if (-not (Test-TaskExactObjectFields $taskRoot @('YS_SDK_TOKEN_KEY','YS_SDK_ACCOUNT'))) {
        throw 'SDK cache root fields are invalid.'
    }
    $taskToken = Get-TaskObjectField $taskRoot 'YS_SDK_TOKEN_KEY'
    $taskAccountText = Get-TaskObjectField $taskRoot 'YS_SDK_ACCOUNT'
    if ($taskToken -isnot [string] -or $taskToken -cne $Seed.sdk_token -or $taskAccountText -isnot [string]) {
        throw 'SDK cache token contract failed.'
    }
    if (-not $taskAccountText.TrimStart().StartsWith('[', [StringComparison]::Ordinal)) {
        throw 'SDK account cache must be a JSON array.'
    }
    $taskAccountRows = ConvertFrom-TaskJsonStrict $taskAccountText
    if ($null -eq $taskAccountRows) { $taskAccountRows = @() }
    elseif ($taskAccountRows -isnot [System.Array]) { $taskAccountRows = @($taskAccountRows) }
    if ($taskAccountRows.Count -ne 1) {
        throw 'SDK account cache must contain exactly one account.'
    }
    $taskAccount = $taskAccountRows[0]
    if (-not (Test-TaskExactObjectFields $taskAccount @('areaCode','phone','password','lastLoginTime','token','isTimeout'))) {
        throw 'SDK account fields are invalid.'
    }
    $taskAreaCode = Get-TaskObjectField $taskAccount 'areaCode'
    $taskPhone = Get-TaskObjectField $taskAccount 'phone'
    $taskPassword = Get-TaskObjectField $taskAccount 'password'
    $taskLastLogin = Get-TaskObjectField $taskAccount 'lastLoginTime'
    $taskAccountToken = Get-TaskObjectField $taskAccount 'token'
    $taskTimeout = Get-TaskObjectField $taskAccount 'isTimeout'
    if (-not (Test-TaskIntegerValue $taskAreaCode) -or [long]$taskAreaCode -ne 86 -or
        $taskPhone -isnot [string] -or $taskPhone -cne $Seed.phone -or
        $taskPassword -isnot [string] -or $taskPassword -cne $Seed.password -or
        -not (Test-TaskIntegerValue $taskLastLogin) -or [long]$taskLastLogin -ne $Seed.created_unix_ms -or
        $taskAccountToken -isnot [string] -or $taskAccountToken -cne $Seed.sdk_token -or
        $taskTimeout -isnot [bool] -or $taskTimeout) {
        throw 'SDK account cache values do not match the local seed.'
    }
    return $true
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

function Test-TaskRunEnvironment {
    param([string]$ProfilePath, [string]$TemporaryPath)
    $taskDrive = [IO.Path]::GetPathRoot($ProfilePath).TrimEnd('\')
    $taskHomePath = $ProfilePath.Substring($taskDrive.Length)
    return ($env:USERPROFILE -ceq $ProfilePath -and
        $env:APPDATA -ceq (Join-Path $ProfilePath 'AppData\Roaming') -and
        $env:LOCALAPPDATA -ceq (Join-Path $ProfilePath 'AppData\Local') -and
        $env:HOMEDRIVE -ceq $taskDrive -and $env:HOMEPATH -ceq $taskHomePath -and
        $env:TEMP -ceq $TemporaryPath -and $env:TMP -ceq $TemporaryPath)
}

function Get-TaskFailureMetadata {
    param([Management.Automation.ErrorRecord]$Record)
    return [ordered]@{
        error_category = $Record.CategoryInfo.Category.ToString()
        exception_hresult = [int]$Record.Exception.HResult
        script_line = [int]$Record.InvocationInfo.ScriptLineNumber
    }
}

function Get-TaskBytesSha256 {
    param([byte[]]$Bytes)
    $taskAlgorithm = [Security.Cryptography.SHA256]::Create()
    try {
        $taskHash = $taskAlgorithm.ComputeHash($Bytes)
        return ([BitConverter]::ToString($taskHash).Replace('-', '').ToLowerInvariant())
    } finally {
        $taskAlgorithm.Dispose()
    }
}

function Read-TaskBoundedBytes {
    param([string]$Path, [long]$MaximumBytes)
    Assert-TaskPlainPath $Path
    $taskStream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        $taskLength = [long]$taskStream.Length
        if ($taskLength -lt 1 -or $taskLength -gt $MaximumBytes) { throw 'File exceeds the bounded read contract.' }
        $taskBytes = New-Object byte[] ([int]$taskLength)
        $taskOffset = 0
        while ($taskOffset -lt $taskBytes.Length) {
            $taskRead = $taskStream.Read($taskBytes, $taskOffset, $taskBytes.Length - $taskOffset)
            if ($taskRead -le 0) { throw 'File was truncated during read.' }
            $taskOffset += $taskRead
        }
        if ($taskStream.Position -ne $taskLength -or $taskStream.Length -ne $taskLength -or $taskStream.ReadByte() -ne -1) {
            throw 'File changed during bounded read.'
        }
        Assert-TaskPlainPath $Path
        return ,$taskBytes
    } finally {
        $taskStream.Dispose()
    }
}

function ConvertFrom-TaskUtf8Bytes {
    param([byte[]]$Bytes, [switch]$AllowBom)
    $taskOffset = 0
    if ($AllowBom -and $Bytes.Length -ge 3 -and $Bytes[0] -eq 239 -and $Bytes[1] -eq 187 -and $Bytes[2] -eq 191) {
        $taskOffset = 3
    } elseif ($Bytes.Length -ge 3 -and $Bytes[0] -eq 239 -and $Bytes[1] -eq 187 -and $Bytes[2] -eq 191) {
        throw 'UTF-8 BOM is not allowed for this file.'
    }
    $taskEncoding = New-Object Text.UTF8Encoding($false, $true)
    return $taskEncoding.GetString($Bytes, $taskOffset, $Bytes.Length - $taskOffset)
}

function Read-TaskSeed {
    param([string]$ExpectedSHA)
    if ($ExpectedSHA -cnotmatch '\A[0-9a-f]{64}\z') { throw 'Expected seed hash is invalid.' }
    $taskBytes = Read-TaskBoundedBytes $taskSeedPath $taskMaximumSeedBytes
    $taskHash = Get-TaskBytesSha256 $taskBytes
    if ($taskHash -cne $ExpectedSHA) { throw 'Seed content changed after parent snapshot.' }
    $taskText = ConvertFrom-TaskUtf8Bytes $taskBytes
    $taskParsed = ConvertFrom-TaskJsonStrict $taskText
    return Assert-TaskSeedObject $taskParsed
}

function New-TaskCacheBytes {
    param([object]$Seed)
    $taskAccount = [ordered]@{
        areaCode = 86
        phone = $Seed.phone
        password = $Seed.password
        lastLoginTime = [long]$Seed.created_unix_ms
        token = $Seed.sdk_token
        isTimeout = $false
    }
    $taskAccountText = ConvertTo-Json -InputObject ([object[]]@($taskAccount)) -Compress -Depth 4
    $taskCache = [ordered]@{
        YS_SDK_TOKEN_KEY = $Seed.sdk_token
        YS_SDK_ACCOUNT = $taskAccountText
    }
    $taskText = ConvertTo-Json -InputObject $taskCache -Compress -Depth 4
    $taskEncoding = New-Object Text.UTF8Encoding($false, $true)
    return ,$taskEncoding.GetBytes($taskText)
}

function Write-TaskJsonCreateNew {
    param([string]$Path, [object]$Value)
    $taskText = ConvertTo-Json -InputObject $Value -Depth 10
    $taskEncoding = New-Object Text.UTF8Encoding($false, $true)
    $taskBytes = $taskEncoding.GetBytes($taskText)
    $taskStream = [IO.File]::Open($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try {
        $taskStream.Write($taskBytes, 0, $taskBytes.Length)
        $taskStream.Flush($true)
    } finally {
        $taskStream.Dispose()
    }
}

function Write-TaskFailure {
    param([string]$RunPath, [string]$FileName, [string]$Code, [string]$Stage, [Management.Automation.ErrorRecord]$Record)
    try {
        if ((Test-Path -LiteralPath $RunPath -PathType Container) -and
            -not (Test-Path -LiteralPath (Join-Path $RunPath $FileName))) {
            Assert-TaskPlainPath $RunPath
            Write-TaskJsonCreateNew (Join-Path $RunPath $FileName) ([ordered]@{
                format_version = 1
                code = $Code
                stage = $Stage
                metadata = Get-TaskFailureMetadata $Record
            })
        }
    } catch { }
}

function Assert-TaskCloneClosed {
    $taskProcesses = @(Get-CimInstance -ClassName Win32_Process -Filter "Name = 'AetherGazer.exe'" -ErrorAction Stop)
    foreach ($taskProcessRow in $taskProcesses) {
        if ($taskProcessRow.ExecutablePath -isnot [string] -or [string]::IsNullOrWhiteSpace($taskProcessRow.ExecutablePath)) {
            throw 'AetherGazer process path is unknown; close it normally before continuing.'
        }
        try {
            $taskExecutablePath = [IO.Path]::GetFullPath($taskProcessRow.ExecutablePath)
        } catch {
            throw 'AetherGazer process path could not be verified.'
        }
        if ([string]::Equals($taskExecutablePath, $taskCloneExe, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'The exact isolated clone is running; close it normally before continuing.'
        }
    }
}

function Get-TaskOwner {
    Assert-TaskPlainPath $taskLabRoot
    Assert-TaskPlainPath $taskOwnerPath
    $taskOwnerBytes = Read-TaskBoundedBytes $taskOwnerPath 8192
    $taskOwnerText = ConvertFrom-TaskUtf8Bytes $taskOwnerBytes -AllowBom
    $taskOwner = ConvertFrom-TaskJsonStrict $taskOwnerText
    if ($taskOwner.user_name -cne 'AGLocalLab' -or $taskOwner.provisioned -isnot [bool] -or -not $taskOwner.provisioned -or
        $taskOwner.account_enabled -isnot [bool] -or -not $taskOwner.account_enabled -or
        $taskOwner.sid -isnot [string] -or $taskOwner.sid -cnotmatch '\AS-1-5-21-(\d+-){3}\d+\z') {
        throw 'Provisioned lab account contract failed.'
    }
    return $taskOwner
}

function Get-TaskActualProfileState {
    param([string]$OwnerSid, [string]$RunTemporaryPath)
    $taskIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $taskExpectedName = [Environment]::MachineName + '\AGLocalLab'
    $taskProfileKey = 'Registry::HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\' + $OwnerSid
    $taskProfilePath = [Environment]::ExpandEnvironmentVariables((Get-ItemProperty -LiteralPath $taskProfileKey -Name ProfileImagePath -ErrorAction Stop).ProfileImagePath)
    $taskLoadedHive = 'Registry::HKEY_USERS\' + $OwnerSid
    $taskHiveLoaded = Test-Path -LiteralPath $taskLoadedHive
    $taskKnownFolderSource = 'using System; using System.Runtime.InteropServices; public static class AGLocalSdkCacheKnownFolder { [DllImport("shell32.dll", CharSet=CharSet.Unicode)] public static extern int SHGetKnownFolderPath(ref Guid id, uint flags, IntPtr token, out IntPtr path); }'
    if (-not ('AGLocalSdkCacheKnownFolder' -as [type])) { Add-Type -TypeDefinition $taskKnownFolderSource | Out-Null }
    $taskLocalId = [Guid]'F1B32785-6FBA-4FCF-9D55-7B8E7F157091'
    $taskLowId = [Guid]'A520A1A4-1780-4FF6-BD18-167343C5AF16'
    $taskLocalPointer = [IntPtr]::Zero
    $taskLowPointer = [IntPtr]::Zero
    try {
        $taskLocalResult = [AGLocalSdkCacheKnownFolder]::SHGetKnownFolderPath([ref]$taskLocalId, 0, [IntPtr]::Zero, [ref]$taskLocalPointer)
        if ($taskLocalResult -ne 0) { throw 'Local Known Folder resolution failed.' }
        $taskLowResult = [AGLocalSdkCacheKnownFolder]::SHGetKnownFolderPath([ref]$taskLowId, 0, [IntPtr]::Zero, [ref]$taskLowPointer)
        if ($taskLowResult -ne 0) { throw 'LocalLow Known Folder resolution failed.' }
        $taskLocalPath = [Runtime.InteropServices.Marshal]::PtrToStringUni($taskLocalPointer)
        $taskLocalLowPath = [Runtime.InteropServices.Marshal]::PtrToStringUni($taskLowPointer)
    } finally {
        if ($taskLocalPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::FreeCoTaskMem($taskLocalPointer) }
        if ($taskLowPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::FreeCoTaskMem($taskLowPointer) }
    }
    $taskProfilePathsPlain = $false
    try {
        Assert-TaskPlainPath $taskProfilePath
        Assert-TaskPlainPath $taskLocalPath
        Assert-TaskPlainPath $taskLocalLowPath
        $taskProfilePathsPlain = $true
    } catch {
        throw 'Lab profile paths are missing or contain a reparse point.'
    }
    Assert-TaskIdentityProfile -ActualSid $taskIdentity.User.Value -ActualName $taskIdentity.Name -OwnerSid $OwnerSid `
        -ExpectedName $taskExpectedName -ProfilePath $taskProfilePath -ExpectedProfile $taskExpectedProfile `
        -LocalPath $taskLocalPath -ExpectedLocal $taskExpectedLocal -LocalLowPath $taskLocalLowPath `
        -ExpectedLocalLow $taskExpectedLocalLow -HiveLoaded $taskHiveLoaded -PathsArePlain $taskProfilePathsPlain
    Assert-TaskPlainPath $taskExpectedSdkDirectory
    Assert-TaskPlainPath $taskExpectedCachePath -AllowMissingLeaf
    Assert-TaskPlainPath $taskOwnershipPath -AllowMissingLeaf
    Assert-TaskPlainPath $RunTemporaryPath
    if (-not (Test-TaskRunEnvironment $taskExpectedProfile $RunTemporaryPath)) {
        throw 'Child profile and temporary environment contract failed.'
    }
    if (-not (Test-Path -LiteralPath $taskExpectedSdkDirectory -PathType Container)) {
        throw 'Existing lab SDK directory is required.'
    }
    return [pscustomobject]@{
        sid = $taskIdentity.User.Value
        name = $taskIdentity.Name
        profile = $taskProfilePath
        local = $taskLocalPath
        local_low = $taskLocalLowPath
        sdk_directory = $taskExpectedSdkDirectory
    }
}

function Get-TaskToolHash {
    $taskBytes = Read-TaskBoundedBytes $taskScript 1048576
    return Get-TaskBytesSha256 $taskBytes
}

function Get-TaskOwnershipReceipt {
    param([object]$Seed, [string]$SeedHash, [object]$ProfileState, [string]$ToolHash)
    Assert-TaskPlainPath $taskOwnershipPath
    $taskBytes = Read-TaskBoundedBytes $taskOwnershipPath 8192
    $taskText = ConvertFrom-TaskUtf8Bytes $taskBytes
    $taskReceipt = ConvertFrom-TaskJsonStrict $taskText
    if (-not (Test-TaskExactObjectFields $taskReceipt @('format_version','created_new_file','actual_sid_private','seed_sha256','seed_id','cache_content_sha256','tool_sha256','profile_path_private','cache_semantics','sdk_acceptance_confirmed'))) {
        throw 'SDK cache ownership receipt fields are invalid.'
    }
    if (-not (Test-TaskIntegerValue (Get-TaskObjectField $taskReceipt 'format_version')) -or $taskReceipt.format_version -ne 1 -or
        $taskReceipt.created_new_file -isnot [bool] -or -not $taskReceipt.created_new_file -or
        $taskReceipt.actual_sid_private -isnot [string] -or $taskReceipt.actual_sid_private -cne $ProfileState.sid -or
        $taskReceipt.seed_sha256 -isnot [string] -or $taskReceipt.seed_sha256 -cne $SeedHash -or
        $taskReceipt.seed_id -isnot [string] -or $taskReceipt.seed_id -cne $Seed.seed_id -or
        $taskReceipt.cache_content_sha256 -isnot [string] -or $taskReceipt.cache_content_sha256 -cnotmatch '\A[0-9a-f]{64}\z' -or
        $taskReceipt.tool_sha256 -isnot [string] -or $taskReceipt.tool_sha256 -cne $ToolHash -or
        $taskReceipt.profile_path_private -isnot [string] -or -not (Test-TaskPathRole $taskReceipt.profile_path_private $ProfileState.profile 'Profile') -or
        $taskReceipt.cache_semantics -isnot [string] -or $taskReceipt.cache_semantics -cne 'trial-hypothesis-not-SDK-accepted' -or
        $taskReceipt.sdk_acceptance_confirmed -isnot [bool] -or $taskReceipt.sdk_acceptance_confirmed) {
        throw 'SDK cache ownership receipt does not bind this lab profile and seed.'
    }
    return $taskReceipt
}

function Assert-TaskOwnedCacheUnchanged {
    param([object]$Seed, [object]$Receipt)
    Assert-TaskPlainPath $taskExpectedCachePath
    $taskBytes = Read-TaskBoundedBytes $taskExpectedCachePath $taskMaximumCacheBytes
    $taskHash = Get-TaskBytesSha256 $taskBytes
    if ($taskHash -cne $Receipt.cache_content_sha256) { throw 'SDK cache content changed after creation.' }
    $taskText = ConvertFrom-TaskUtf8Bytes $taskBytes
    $null = Assert-TaskCachePayload $taskText $Seed
    return $taskHash
}

if ($Child) {
    if ($Mode -eq 'Preview' -or -not (Test-TaskRunId $RunId) -or $SeedSHA -cnotmatch '\A[0-9a-f]{64}\z') {
        throw 'Child mode requires a parent-managed run and seed snapshot.'
    }
} elseif ($RunId -or $SeedSHA) {
    throw 'Run and seed identifiers are parent-managed.'
}

if (-not $Child) {
    Assert-TaskPlainPath $taskLabRoot
    Assert-TaskPlainPath $taskDataRoot
    Assert-TaskPlainPath $taskOutputParent
    Assert-TaskPlainPath $taskSeedPath
    $taskOwner = Get-TaskOwner
    $taskSeedBytes = Read-TaskBoundedBytes $taskSeedPath $taskMaximumSeedBytes
    $taskSeedHash = Get-TaskBytesSha256 $taskSeedBytes
    $taskSeedText = ConvertFrom-TaskUtf8Bytes $taskSeedBytes
    $taskSeedParsed = ConvertFrom-TaskJsonStrict $taskSeedText
    $taskSeed = Assert-TaskSeedObject $taskSeedParsed
}

if ($Mode -eq 'Preview') {
    [ordered]@{
        format_version = 1
        mode = 'Preview'
        cache_semantics = 'trial-hypothesis-not-SDK-accepted'
        lab_owner_verified = $true
        seed_contract_valid = $true
        seed_hash_snapshotted = $true
        profile_cache_read = $false
        profile_cache_written = $false
        registry_written = $false
        client_started = $false
        sdk_acceptance_confirmed = $false
    } | ConvertTo-Json -Compress
    exit 0
}

if (-not $Child) {
    Assert-TaskCloneClosed
    $RunId = [Guid]::NewGuid().ToString('D').ToLowerInvariant()
    $taskRun = Join-Path $taskOutputParent ('sdk-cache-' + $RunId)
    if (Test-Path -LiteralPath $taskRun) { throw 'A new unique run directory is required.' }
    New-Item -Path $taskRun -ItemType Directory | Out-Null
    Assert-TaskPlainPath $taskRun
    $taskRunTemporary = Join-Path $taskRun 'temp'
    New-Item -Path $taskRunTemporary -ItemType Directory | Out-Null
    Assert-TaskPlainPath $taskRunTemporary
    Write-Output ('Run directory: ' + $taskRun)
    $taskAccountName = [Environment]::MachineName + '\AGLocalLab'
    $taskCredential = $null
    $taskProcess = $null
    $taskStage = 'credential'
    try {
        $taskCredential = Get-Credential -UserName $taskAccountName -Message 'Enter only the NEW isolated lab account password'
        if ($null -eq $taskCredential -or $taskCredential.UserName -cne $taskAccountName) {
            throw 'Lab credential input was cancelled or did not match.'
        }
        $taskStage = 'helper_start'
        $taskStartInfo = New-Object Diagnostics.ProcessStartInfo
        $taskStartInfo.FileName = $taskShell
        $taskStartInfo.Arguments = '-NoProfile -NonInteractive -EP Bypass -File "' + $taskScript + '" -Mode ' + $Mode + ' -Child -RunId ' + $RunId + ' -SeedSHA ' + $taskSeedHash
        $taskStartInfo.UseShellExecute = $false
        $taskStartInfo.LoadUserProfile = $true
        $taskStartInfo.WorkingDirectory = $taskLabRoot
        $taskStartInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
        Set-TaskHelperEnvironment $taskStartInfo $taskExpectedProfile $taskRunTemporary
        $taskStartInfo.Domain = [Environment]::MachineName
        $taskStartInfo.UserName = 'AGLocalLab'
        $taskStartInfo.Password = $taskCredential.Password
        $taskProcess = New-Object Diagnostics.Process
        $taskProcess.StartInfo = $taskStartInfo
        if (-not $taskProcess.Start()) { throw 'Credentialed lab helper did not start.' }
        $taskCredential.Password.Dispose()
        $taskStage = 'helper_wait'
        if (-not $taskProcess.WaitForExit(60000)) { throw 'Lab helper timed out; do not retry while it may still be active.' }
        $taskExitCode = [int]$taskProcess.ExitCode
        Write-TaskJsonCreateNew (Join-Path $taskRun 'helper-status.json') ([ordered]@{
            format_version = 1
            mode = $Mode
            helper_exit_code = $taskExitCode
        })
        $taskResultPath = Join-Path $taskRun 'result.json'
        if ($taskExitCode -ne 0 -or -not (Test-Path -LiteralPath $taskResultPath -PathType Leaf) -or
            (Test-Path -LiteralPath (Join-Path $taskRun 'failure.json'))) {
            throw 'Lab cache helper did not complete successfully; inspect safe failure metadata.'
        }
        Assert-TaskPlainPath $taskResultPath
        $taskResultBytes = Read-TaskBoundedBytes $taskResultPath 4096
        $taskResult = ConvertFrom-TaskJsonStrict (ConvertFrom-TaskUtf8Bytes $taskResultBytes)
        Write-Output (([ordered]@{
            cache_created = [bool]$taskResult.cache_created
            cache_verified = [bool]$taskResult.cache_verified
            cache_removed = [bool]$taskResult.cache_removed
            ownership_receipt_created = [bool]$taskResult.ownership_receipt_created
            removal_receipt_created = [bool]$taskResult.removal_receipt_created
            sdk_acceptance_confirmed = $false
        } | ConvertTo-Json -Compress))
    } catch {
        Write-TaskFailure $taskRun 'parent-failure.json' 'SDK_CACHE_PARENT_FAILED' $taskStage $_
        throw 'SDK cache helper failed; inspect the run failure metadata.'
    } finally {
        if ($null -ne $taskProcess) { $taskProcess.Dispose() }
        if ($null -ne $taskCredential) { $taskCredential.Password.Dispose() }
    }
    exit 0
}

$taskRun = Join-Path $taskOutputParent ('sdk-cache-' + $RunId)
$taskRunTemporary = Join-Path $taskRun 'temp'
$taskFailurePath = Join-Path $taskRun 'failure.json'
$taskStage = 'child_preconditions'
try {
    if (-not (Test-Path -LiteralPath $taskRun -PathType Container) -or
        -not (Test-Path -LiteralPath $taskRunTemporary -PathType Container) -or
        (Test-Path -LiteralPath (Join-Path $taskRun 'result.json')) -or
        (Test-Path -LiteralPath $taskFailurePath)) { throw 'New explicit parent-managed run directory required.' }
    Assert-TaskPlainPath $taskRun
    Assert-TaskPlainPath $taskRunTemporary
    if (-not (Test-TaskPathRole $taskRun (Join-Path $taskOutputParent ('sdk-cache-' + $RunId)) 'RunDirectory')) {
        throw 'Child run path is outside its assigned role.'
    }
    if (-not (Test-TaskPathRole $taskRunTemporary (Join-Path $taskRun 'temp') 'RunTemporary')) {
        throw 'Child temporary path is outside its assigned role.'
    }
    $taskStage = 'lab_preconditions'
    Assert-TaskPlainPath $taskLabRoot
    Assert-TaskPlainPath $taskDataRoot
    Assert-TaskPlainPath $taskOutputParent
    Assert-TaskPlainPath $taskSeedPath
    $taskOwner = Get-TaskOwner
    $taskStage = 'seed_snapshot'
    $taskSeed = Read-TaskSeed $SeedSHA
    $taskStage = 'profile_identity'
    $taskProfileState = Get-TaskActualProfileState $taskOwner.sid $taskRunTemporary
    $taskStage = 'process_precheck'
    Assert-TaskCloneClosed
    $taskToolHash = Get-TaskToolHash
    $taskResult = [ordered]@{
        format_version = 1
        mode = $Mode
        cache_semantics = 'trial-hypothesis-not-SDK-accepted'
        cache_created = $false
        cache_verified = $false
        cache_removed = $false
        ownership_receipt_created = $false
        removal_receipt_created = $false
        sdk_acceptance_confirmed = $false
        client_started = $false
    }

    if ($Mode -eq 'Apply') {
        $taskStage = 'apply_preflight'
        Assert-TaskPlainPath $taskExpectedCachePath -AllowMissingLeaf
        Assert-TaskPlainPath $taskOwnershipPath -AllowMissingLeaf
        if (Test-Path -LiteralPath $taskExpectedCachePath) { throw 'Existing SDK cache will not be overwritten.' }
        if (Test-Path -LiteralPath $taskOwnershipPath) { throw 'Existing ownership receipt will not be replaced.' }
        if (-not (Test-TaskPathRole $taskExpectedCachePath $taskExpectedCachePath 'SdkCache')) { throw 'SDK cache path role failed.' }
        $taskCacheBytes = New-TaskCacheBytes $taskSeed
        $taskCacheHash = Get-TaskBytesSha256 $taskCacheBytes
        $taskCacheText = ConvertFrom-TaskUtf8Bytes $taskCacheBytes
        $null = Assert-TaskCachePayload $taskCacheText $taskSeed
        $taskStage = 'apply_process_prewrite'
        Assert-TaskCloneClosed
        $taskStage = 'apply_cache_create_new'
        Assert-TaskPlainPath $taskExpectedCachePath -AllowMissingLeaf
        $taskCacheStream = [IO.File]::Open($taskExpectedCachePath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
        try {
            $taskCacheStream.Write($taskCacheBytes, 0, $taskCacheBytes.Length)
            $taskCacheStream.Flush($true)
        } finally {
            $taskCacheStream.Dispose()
        }
        $taskResult.cache_created = $true
        $taskStage = 'apply_postwrite_verify'
        $taskWrittenBytes = Read-TaskBoundedBytes $taskExpectedCachePath $taskMaximumCacheBytes
        if ((Get-TaskBytesSha256 $taskWrittenBytes) -cne $taskCacheHash) { throw 'New cache file did not match the generated payload.' }
        $null = Assert-TaskCachePayload (ConvertFrom-TaskUtf8Bytes $taskWrittenBytes) $taskSeed
        $taskStage = 'apply_process_postcheck'
        Assert-TaskCloneClosed
        $taskStage = 'apply_ownership_receipt'
        Assert-TaskPlainPath $taskOwnershipPath -AllowMissingLeaf
        Write-TaskJsonCreateNew $taskOwnershipPath ([ordered]@{
            format_version = 1
            created_new_file = $true
            actual_sid_private = $taskProfileState.sid
            seed_sha256 = $SeedSHA
            seed_id = $taskSeed.seed_id
            cache_content_sha256 = $taskCacheHash
            tool_sha256 = $taskToolHash
            profile_path_private = $taskProfileState.profile
            cache_semantics = 'trial-hypothesis-not-SDK-accepted'
            sdk_acceptance_confirmed = $false
        })
        $taskResult.cache_verified = $true
        $taskResult.ownership_receipt_created = $true
        $taskStage = 'apply_final_process_check'
        Assert-TaskCloneClosed
    } elseif ($Mode -eq 'Verify') {
        $taskStage = 'verify_receipt'
        $taskReceipt = Get-TaskOwnershipReceipt $taskSeed $SeedSHA $taskProfileState $taskToolHash
        $taskStage = 'verify_cache'
        $null = Assert-TaskOwnedCacheUnchanged $taskSeed $taskReceipt
        $taskStage = 'verify_process_postcheck'
        Assert-TaskCloneClosed
        $taskResult.cache_verified = $true
    } elseif ($Mode -eq 'Remove') {
        $taskStage = 'remove_receipt'
        $taskReceipt = Get-TaskOwnershipReceipt $taskSeed $SeedSHA $taskProfileState $taskToolHash
        $taskStage = 'remove_cache_precheck'
        $null = Assert-TaskOwnedCacheUnchanged $taskSeed $taskReceipt
        $taskStage = 'remove_process_precheck'
        Assert-TaskCloneClosed
        $taskStage = 'remove_cache_delete'
        if ((Get-TaskBytesSha256 (Read-TaskBoundedBytes $taskExpectedCachePath $taskMaximumCacheBytes)) -cne $taskReceipt.cache_content_sha256) {
            throw 'SDK cache changed immediately before removal.'
        }
        Assert-TaskPlainPath $taskExpectedCachePath
        Remove-Item -LiteralPath $taskExpectedCachePath -Force -ErrorAction Stop
        $taskResult.cache_removed = $true
        $taskStage = 'remove_process_postcheck'
        Assert-TaskCloneClosed
        $taskStage = 'remove_receipt_write'
        Write-TaskJsonCreateNew (Join-Path $taskRun 'removal-receipt.json') ([ordered]@{
            format_version = 1
            removed = $true
            actual_sid_private = $taskProfileState.sid
            profile_path_private = $taskProfileState.profile
            seed_sha256 = $SeedSHA
            seed_id = $taskSeed.seed_id
            cache_content_sha256 = $taskReceipt.cache_content_sha256
            cache_semantics = 'trial-hypothesis-not-SDK-accepted'
            sdk_acceptance_confirmed = $false
        })
        $taskResult.removal_receipt_created = $true
    }

    $taskStage = 'result_write'
    Write-TaskJsonCreateNew (Join-Path $taskRun 'result.json') $taskResult
    exit 0
} catch {
    Write-TaskFailure $taskRun 'failure.json' 'SDK_CACHE_CHILD_FAILED' $taskStage $_
    exit 1
}
