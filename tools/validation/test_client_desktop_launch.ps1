$ErrorActionPreference = 'Stop'

$taskLauncherPath = 'D:\ag-local\tools\lab\start-client-initialization-login.ps1'
$taskSourceBytes = [IO.File]::ReadAllBytes($taskLauncherPath)
$taskSourceText = [IO.File]::ReadAllText($taskLauncherPath, (New-Object Text.UTF8Encoding($false, $true)))
$taskTokens = $null
$taskParseErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseFile($taskLauncherPath, [ref]$taskTokens, [ref]$taskParseErrors)

function Assert-TaskDesktopTest {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw $Message }
}

function Get-TaskDesktopFunctionText {
    param([string[]]$Names)
    $taskFound = @{}
    foreach ($taskNode in $taskAst.FindAll({ param($Node) $Node -is [Management.Automation.Language.FunctionDefinitionAst] }, $true)) {
        if ($Names -ccontains $taskNode.Name) { $taskFound[$taskNode.Name] = $taskNode.Extent.Text }
    }
    foreach ($taskName in $Names) {
        if (-not $taskFound.ContainsKey($taskName)) { throw ('Required launcher function not found: ' + $taskName) }
    }
    return (($Names | ForEach-Object { $taskFound[$_] }) -join "`r`n`r`n")
}

function Invoke-TaskDesktopFunctionTest {
    param([string[]]$Functions, [string]$Body)
    $taskText = (Get-TaskDesktopFunctionText $Functions) + "`r`n" + $Body
    $taskBlock = [ScriptBlock]::Create($taskText)
    return ,@(& $taskBlock)
}

Assert-TaskDesktopTest ($taskParseErrors.Count -eq 0) 'Launcher parse failed.'
Assert-TaskDesktopTest ((@($taskSourceBytes | Where-Object { $_ -gt 127 }).Count) -eq 0) 'Launcher must remain ASCII for Windows PowerShell 5.1.'

$taskNativeCompileBody = "Initialize-TaskDesktopCredentialApi`r`nif (-not ('AGLocalDesktopCredentialApi' -as [type])) { throw 'Native credential API type did not compile.' }"
$null = Invoke-TaskDesktopFunctionTest @('Initialize-TaskDesktopCredentialApi') $taskNativeCompileBody

$taskNativeRoundtripBody = @'
$taskLocalUser = [Environment]::MachineName + '\AGLocalLab'
$taskSyntheticPassword = 'Synthetic-Only-Desktop-Password-84!'
$taskRoundtrip = [AGLocalDesktopCredentialApi]::ValidateGenericPackUnpack($taskLocalUser, $taskSyntheticPassword)
if (-not $taskRoundtrip.PasswordMatches) { throw 'Native CredUI pack/unpack did not preserve the synthetic test value.' }
$taskCanonicalUser = $null
$taskCanonicalDomain = $null
if (-not [AGLocalDesktopCredentialApi]::TryNormalizeLocalAccount($taskRoundtrip.UserName, $taskRoundtrip.Domain, [ref]$taskCanonicalUser, [ref]$taskCanonicalDomain)) {
    throw 'The native CredUI pack/unpack account format was not accepted as local AGLocalLab.'
}
if ($taskCanonicalUser -cne 'AGLocalLab' -or $taskCanonicalDomain -ine [Environment]::MachineName) {
    throw 'Native CredUI account normalization did not bind to the local machine.'
}
$taskZeroOwnerRejected = $false
try { $null = [AGLocalDesktopCredentialApi]::Prompt([IntPtr]::Zero) } catch {
    $taskZeroOwnerRejected = $_.Exception.GetBaseException() -is [ArgumentException]
}
if (-not $taskZeroOwnerRejected) { throw 'Native credential API did not reject a zero owner before displaying UI.' }
$taskValidAccountPairs = @(
    [pscustomobject]@{ User='AGLocalLab'; Domain=[Environment]::MachineName },
    [pscustomobject]@{ User='AGLocalLab'; Domain='' },
    [pscustomobject]@{ User='AGLocalLab'; Domain='.' },
    [pscustomobject]@{ User=([Environment]::MachineName + '\AGLocalLab'); Domain='' },
    [pscustomobject]@{ User=([Environment]::MachineName + '\AGLocalLab'); Domain='.' }
)
foreach ($taskPair in $taskValidAccountPairs) {
    $taskCanonicalUser = $null
    $taskCanonicalDomain = $null
    if (-not [AGLocalDesktopCredentialApi]::TryNormalizeLocalAccount($taskPair.User, $taskPair.Domain, [ref]$taskCanonicalUser, [ref]$taskCanonicalDomain) -or
        $taskCanonicalUser -cne 'AGLocalLab' -or $taskCanonicalDomain -ine [Environment]::MachineName) {
        throw 'A supported local AGLocalLab account representation was rejected.'
    }
}
$taskForeignDomain = 'NOTLOCAL-' + [Environment]::MachineName
$taskInvalidAccountPairs = @(
    [pscustomobject]@{ User='AGLocalLab'; Domain=$taskForeignDomain },
    [pscustomobject]@{ User=($taskForeignDomain + '\AGLocalLab'); Domain='' },
    [pscustomobject]@{ User=([Environment]::MachineName + '\OtherUser'); Domain='' },
    [pscustomobject]@{ User='OtherUser'; Domain=[Environment]::MachineName },
    [pscustomobject]@{ User=([Environment]::MachineName + '\AGLocalLab'); Domain=$taskForeignDomain }
)
foreach ($taskPair in $taskInvalidAccountPairs) {
    $taskCanonicalUser = $null
    $taskCanonicalDomain = $null
    if ([AGLocalDesktopCredentialApi]::TryNormalizeLocalAccount($taskPair.User, $taskPair.Domain, [ref]$taskCanonicalUser, [ref]$taskCanonicalDomain)) {
        throw 'A foreign or mismatched account representation was accepted.'
    }
}
$taskStoredTargetMethod = [AGLocalDesktopCredentialApi].GetMethod('GetStoredTargetName', [Reflection.BindingFlags]::NonPublic -bor [Reflection.BindingFlags]::Static)
$taskStoredShapeMethod = [AGLocalDesktopCredentialApi].GetMethod('IsStoredCredentialShapeValid', [Reflection.BindingFlags]::NonPublic -bor [Reflection.BindingFlags]::Static)
$taskHasNullMethod = [AGLocalDesktopCredentialApi].GetMethod('HasEmbeddedNull', [Reflection.BindingFlags]::NonPublic -bor [Reflection.BindingFlags]::Static)
$taskReadSecureMethod = [AGLocalDesktopCredentialApi].GetMethod('ReadSecureText', [Reflection.BindingFlags]::NonPublic -bor [Reflection.BindingFlags]::Static)
if ($null -eq $taskStoredTargetMethod -or $null -eq $taskStoredShapeMethod -or $null -eq $taskHasNullMethod -or $null -eq $taskReadSecureMethod) {
    throw 'Private stored credential validation helpers were not found.'
}
$taskStoredTarget = [string]$taskStoredTargetMethod.Invoke($null, [object[]]@())
$taskStoredUser = [Environment]::MachineName + '\AGLocalLab'
$taskBlobPointer = [Runtime.InteropServices.Marshal]::AllocHGlobal(16)
$taskSyntheticSecure = $null
try {
    [Runtime.InteropServices.Marshal]::WriteInt16($taskBlobPointer, 0, [int16][char]'A')
    [Runtime.InteropServices.Marshal]::WriteInt16($taskBlobPointer, 2, [int16][char]'B')
    [Runtime.InteropServices.Marshal]::WriteInt16($taskBlobPointer, 4, [int16][char]'C')
    $taskStoredShapeArgs = [object[]]@([uint32]1, $taskStoredTarget, $taskStoredUser, [uint32]2,
        [uint32]0, [uint32]0, [IntPtr]::Zero, $null, [uint32]6, $taskBlobPointer)
    if (-not [bool]$taskStoredShapeMethod.Invoke($null, $taskStoredShapeArgs) -or
        [bool]$taskHasNullMethod.Invoke($null, [object[]]@($taskBlobPointer, [int]3))) {
        throw 'A valid synthetic stored credential shape was rejected.'
    }
    $taskSyntheticSecure = [Security.SecureString]$taskReadSecureMethod.Invoke($null, [object[]]@($taskBlobPointer, [uint32]3))
    if ($taskSyntheticSecure.Length -ne 3) { throw 'Synthetic native blob was not converted directly to SecureString.' }
    $taskStoredShapeCases = @(
        [pscustomobject]@{ Name='wrong-type'; Index=0; Value=[uint32]2 },
        [pscustomobject]@{ Name='wrong-target'; Index=1; Value=($taskStoredTarget + '/other') },
        [pscustomobject]@{ Name='wrong-user'; Index=2; Value='OtherUser' },
        [pscustomobject]@{ Name='wrong-persist'; Index=3; Value=[uint32]1 },
        [pscustomobject]@{ Name='flags'; Index=4; Value=[uint32]1 },
        [pscustomobject]@{ Name='attribute-count'; Index=5; Value=[uint32]1 },
        [pscustomobject]@{ Name='attributes-pointer'; Index=6; Value=[IntPtr]1 },
        [pscustomobject]@{ Name='target-alias'; Index=7; Value='alias' },
        [pscustomobject]@{ Name='zero-blob'; Index=8; Value=[uint32]0 },
        [pscustomobject]@{ Name='odd-blob'; Index=8; Value=[uint32]5 },
        [pscustomobject]@{ Name='oversized-blob'; Index=8; Value=[uint32]2562 },
        [pscustomobject]@{ Name='null-blob'; Index=9; Value=[IntPtr]::Zero }
    )
    foreach ($taskShapeCase in $taskStoredShapeCases) {
        $taskBadShapeArgs = $taskStoredShapeArgs.Clone()
        $taskBadShapeArgs[$taskShapeCase.Index] = $taskShapeCase.Value
        if ([bool]$taskStoredShapeMethod.Invoke($null, $taskBadShapeArgs)) {
            throw ('Invalid stored credential shape was accepted: ' + $taskShapeCase.Name)
        }
    }
    [Runtime.InteropServices.Marshal]::WriteInt16($taskBlobPointer, 2, [int16]0)
    if (-not [bool]$taskHasNullMethod.Invoke($null, [object[]]@($taskBlobPointer, [int]3))) {
        throw 'Embedded NUL in the synthetic native blob was not rejected.'
    }
    [Runtime.InteropServices.Marshal]::WriteInt16($taskBlobPointer, 2, [int16][char]'B')
    $taskZeroStoredMethod = [AGLocalDesktopCredentialApi].GetMethod('ZeroBuffer', [Reflection.BindingFlags]::NonPublic -bor [Reflection.BindingFlags]::Static)
    $null = $taskZeroStoredMethod.Invoke($null, [object[]]@($taskBlobPointer, [uint32]6))
    $taskZeroedBlob = New-Object byte[] 6
    [Runtime.InteropServices.Marshal]::Copy($taskBlobPointer, $taskZeroedBlob, 0, $taskZeroedBlob.Length)
    if (@($taskZeroedBlob | Where-Object { $_ -ne 0 }).Count -ne 0) { throw 'Synthetic native credential blob was not cleared.' }
} finally {
    if ($null -ne $taskSyntheticSecure) { $taskSyntheticSecure.Dispose() }
    [Runtime.InteropServices.Marshal]::FreeHGlobal($taskBlobPointer)
}
$taskReadStoredMethod = [AGLocalDesktopCredentialApi].GetMethod('ReadStored')
$taskDeleteStoredMethod = [AGLocalDesktopCredentialApi].GetMethod('DeleteStored')
$taskValidateStoreMethod = [AGLocalDesktopCredentialApi].GetMethod('ValidateAndStore')
if ($taskReadStoredMethod.GetParameters().Count -ne 0 -or $taskDeleteStoredMethod.GetParameters().Count -ne 0 -or
    $taskValidateStoreMethod.GetParameters().Count -ne 1 -or
    $taskValidateStoreMethod.GetParameters()[0].ParameterType.Name -cne 'CredentialResult') {
    throw 'Credential Manager methods must keep the target fixed and accept no arbitrary target parameter.'
}
$taskZeroMethod = [AGLocalDesktopCredentialApi].GetMethod('ZeroBuffer', [Reflection.BindingFlags]::NonPublic -bor [Reflection.BindingFlags]::Static)
if ($null -eq $taskZeroMethod) { throw 'Native unmanaged buffer clearing helper was not found.' }
$taskZeroPointer = [Runtime.InteropServices.Marshal]::AllocHGlobal(16)
try {
    $taskNonzeroBytes = [byte[]](1..16)
    [Runtime.InteropServices.Marshal]::Copy($taskNonzeroBytes, 0, $taskZeroPointer, $taskNonzeroBytes.Length)
    $null = $taskZeroMethod.Invoke($null, [object[]]@($taskZeroPointer, [uint32]16))
    $taskClearedBytes = New-Object byte[] 16
    [Runtime.InteropServices.Marshal]::Copy($taskZeroPointer, $taskClearedBytes, 0, $taskClearedBytes.Length)
    if (@($taskClearedBytes | Where-Object { $_ -ne 0 }).Count -ne 0) { throw 'Native unmanaged buffer clearing left nonzero bytes.' }
} finally { [Runtime.InteropServices.Marshal]::FreeHGlobal($taskZeroPointer) }
'native pack/unpack, account normalization, stored blob validation and zeroing passed'
'@
$taskNativeRoundtripResult = Invoke-TaskDesktopFunctionTest @('Initialize-TaskDesktopCredentialApi') $taskNativeRoundtripBody
Assert-TaskDesktopTest ($taskNativeRoundtripResult -contains 'native pack/unpack, account normalization, stored blob validation and zeroing passed') 'Native CredUI and stored credential P/Invoke verification did not complete.'

$taskCredentialFlowFunctions = @('Assert-TaskDesktopCredentialIdentity','Resolve-TaskDesktopCredential')
$taskCredentialFlowBody = @'
function New-TaskFlowPassword {
    $taskPassword = New-Object Security.SecureString
    $taskPassword.AppendChar('x')
    $taskPassword.MakeReadOnly()
    return $taskPassword
}
function Assert-TaskFlowPasswordDisposed {
    param([Security.SecureString]$Password)
    $taskWasDisposed = $false
    $taskProbeBuffer = [IntPtr]::Zero
    try {
        $taskProbeBuffer = [Runtime.InteropServices.Marshal]::SecureStringToGlobalAllocUnicode($Password)
    } catch [ObjectDisposedException] {
        $taskWasDisposed = $true
    } finally {
        if ($taskProbeBuffer -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeGlobalAllocUnicode($taskProbeBuffer)
        }
    }
    if (-not $taskWasDisposed) { throw 'Failed credential SecureString was not disposed.' }
}
$taskFlowPassword = New-Object Security.SecureString
$taskFlowPassword.AppendChar('x')
$taskFlowPassword.MakeReadOnly()
$taskGoodCredential = [pscustomobject]@{ UserName='AGLocalLab'; Domain=[Environment]::MachineName; Password=$taskFlowPassword; WasReadFromCredentialManager=$false }
$script:taskFlowReadCount = 0
$script:taskFlowPromptCount = 0
$script:taskFlowValidateCount = 0
$script:taskFlowOperations = @()
$taskResolvedCredential = Resolve-TaskDesktopCredential `
    -ReadStored { $script:taskFlowReadCount++; return $null } `
    -PromptCredential { $script:taskFlowPromptCount++; return $taskGoodCredential } `
    -ValidateAndStore { param($Credential) $script:taskFlowValidateCount++; $script:taskFlowOperations += 'validated'; $script:taskFlowOperations += 'stored' }
if (-not [object]::ReferenceEquals($taskResolvedCredential, $taskGoodCredential) -or $script:taskFlowReadCount -ne 1 -or
    $script:taskFlowPromptCount -ne 1 -or $script:taskFlowValidateCount -ne 1 -or
    ($script:taskFlowOperations -join ',') -cne 'validated,stored') {
    throw 'Missing stored credentials must prompt once and validate before storage.'
}
$script:taskFlowPromptCount = 0
$script:taskFlowValidateCount = 0
$taskCancelledCredential = Resolve-TaskDesktopCredential `
    -ReadStored { return $null } `
    -PromptCredential { $script:taskFlowPromptCount++; return $null } `
    -ValidateAndStore { $script:taskFlowValidateCount++ }
if ($null -ne $taskCancelledCredential -or $script:taskFlowPromptCount -ne 1 -or $script:taskFlowValidateCount -ne 0) {
    throw 'Credential cancellation must not validate or store a value.'
}
$taskCachedCredential = [pscustomobject]@{ UserName='AGLocalLab'; Domain=[Environment]::MachineName; Password=$taskFlowPassword; WasReadFromCredentialManager=$true }
$script:taskFlowPromptCount = 0
$script:taskFlowValidateCount = 0
$taskResolvedCached = Resolve-TaskDesktopCredential `
    -ReadStored { return $taskCachedCredential } `
    -PromptCredential { $script:taskFlowPromptCount++; return $taskGoodCredential } `
    -ValidateAndStore { $script:taskFlowValidateCount++ }
if (-not [object]::ReferenceEquals($taskResolvedCached, $taskCachedCredential) -or $script:taskFlowPromptCount -ne 0 -or $script:taskFlowValidateCount -ne 0) {
    throw 'Stored credentials must bypass prompting and revalidation.'
}
$script:taskFlowPromptCount = 0
$script:taskFlowValidateCount = 0
$taskReadFailed = $false
try {
    $null = Resolve-TaskDesktopCredential `
        -ReadStored { throw 'synthetic read failure' } `
        -PromptCredential { $script:taskFlowPromptCount++; return $taskGoodCredential } `
        -ValidateAndStore { $script:taskFlowValidateCount++ }
} catch { $taskReadFailed = $true }
if (-not $taskReadFailed -or $script:taskFlowPromptCount -ne 0 -or $script:taskFlowValidateCount -ne 0) {
    throw 'Credential Manager read errors must not fall through to prompting.'
}
$taskWrongPassword = New-TaskFlowPassword
$taskWrongCredential = [pscustomobject]@{ UserName='OtherUser'; Domain=[Environment]::MachineName; Password=$taskWrongPassword }
$script:taskFlowPromptCount = 0
$script:taskFlowValidateCount = 0
$taskWrongCredentialRejected = $false
try {
    $null = Resolve-TaskDesktopCredential `
        -ReadStored { return $null } `
        -PromptCredential { $script:taskFlowPromptCount++; return $taskWrongCredential } `
        -ValidateAndStore { $script:taskFlowValidateCount++ }
} catch { $taskWrongCredentialRejected = $true }
if (-not $taskWrongCredentialRejected -or $script:taskFlowPromptCount -ne 1 -or $script:taskFlowValidateCount -ne 0) {
    throw 'Wrong credentials must be rejected before validation or storage.'
}
$null = Assert-TaskFlowPasswordDisposed $taskWrongPassword
$taskStoreFailurePassword = New-TaskFlowPassword
$taskStoreFailureCredential = [pscustomobject]@{ UserName='AGLocalLab'; Domain=[Environment]::MachineName; Password=$taskStoreFailurePassword }
$taskStoreFailureCaught = $false
try {
    $null = Resolve-TaskDesktopCredential `
        -ReadStored { return $null } `
        -PromptCredential { return $taskStoreFailureCredential } `
        -ValidateAndStore { throw 'synthetic validation/store failure' }
} catch { $taskStoreFailureCaught = $true }
if (-not $taskStoreFailureCaught) { throw 'Synthetic credential validation/store failure was swallowed.' }
$null = Assert-TaskFlowPasswordDisposed $taskStoreFailurePassword
$taskBadCachedPassword = New-TaskFlowPassword
$taskBadCachedCredential = [pscustomobject]@{ UserName='OtherUser'; Domain=[Environment]::MachineName; Password=$taskBadCachedPassword; WasReadFromCredentialManager=$true }
$taskBadCachedCaught = $false
try {
    $null = Resolve-TaskDesktopCredential `
        -ReadStored { return $taskBadCachedCredential } `
        -PromptCredential { throw 'Cached identity failure must not prompt.' } `
        -ValidateAndStore { throw 'Cached credentials must not be stored again.' }
} catch { $taskBadCachedCaught = $true }
if (-not $taskBadCachedCaught) { throw 'Synthetic invalid cached identity was accepted.' }
$null = Assert-TaskFlowPasswordDisposed $taskBadCachedPassword
$taskFlowPassword.Dispose()
'stored credential flow ordering, disposal and failure cases passed'
'@
$taskCredentialFlowResult = Invoke-TaskDesktopFunctionTest $taskCredentialFlowFunctions $taskCredentialFlowBody
Assert-TaskDesktopTest ($taskCredentialFlowResult -contains 'stored credential flow ordering, disposal and failure cases passed') 'Stored credential flow tests did not complete.'

$taskCredentialFailureFunctions = @('Get-TaskDesktopProcessStartFailureCode','Get-TaskDesktopCredentialStartFailureCode')
$taskCredentialFailureBody = @'
$script:taskDeleteStoredCalls = 0
$taskCachedStartFailureCode = Get-TaskDesktopCredentialStartFailureCode `
    -Exception (New-Object ComponentModel.Win32Exception 1326) `
    -Credential ([pscustomobject]@{ WasReadFromCredentialManager=$true }) `
    -DeleteStored { $script:taskDeleteStoredCalls++; throw 'synthetic raw delete error' }
if ($taskCachedStartFailureCode -cne 'CLIENT_CREDENTIALS_INVALID' -or $script:taskDeleteStoredCalls -ne 1) {
    throw 'Cached logon failure must invalidate the fixed credential and retain its safe failure code.'
}
$script:taskDeleteStoredCalls = 0
$taskFreshStartFailureCode = Get-TaskDesktopCredentialStartFailureCode `
    -Exception (New-Object ComponentModel.Win32Exception 1326) `
    -Credential ([pscustomobject]@{ WasReadFromCredentialManager=$false }) `
    -DeleteStored { $script:taskDeleteStoredCalls++ }
if ($taskFreshStartFailureCode -cne 'CLIENT_CREDENTIALS_INVALID' -or $script:taskDeleteStoredCalls -ne 0) {
    throw 'A just-validated prompted credential must not be invalidated by cached-only recovery.'
}
$taskOtherStartFailureCode = Get-TaskDesktopCredentialStartFailureCode `
    -Exception (New-Object ComponentModel.Win32Exception 2) `
    -Credential ([pscustomobject]@{ WasReadFromCredentialManager=$true }) `
    -DeleteStored { $script:taskDeleteStoredCalls++ }
if ($taskOtherStartFailureCode -cne 'CLIENT_LAUNCH_FAILED' -or $script:taskDeleteStoredCalls -ne 0) {
    throw 'Non-1326 launch failures must not invalidate stored credentials.'
}
'cached 1326 invalidation mapping passed'
'@
$taskCredentialFailureResult = Invoke-TaskDesktopFunctionTest $taskCredentialFailureFunctions $taskCredentialFailureBody
Assert-TaskDesktopTest ($taskCredentialFailureResult -contains 'cached 1326 invalidation mapping passed') 'Cached credential invalidation tests did not complete.'

$taskOperationId = '10000000-0000-4000-8000-000000000001'
$taskRunId = '20000000-0000-4000-8000-000000000002'
$taskInstanceId = '30000000-0000-4000-8000-000000000003'
$taskManifest = ('a' * 64)
$taskStartedAt = [DateTime]::UtcNow.ToString('o', [Globalization.CultureInfo]::InvariantCulture)
$taskExitedAt = [DateTime]::UtcNow.AddSeconds(1).ToString('o', [Globalization.CultureInfo]::InvariantCulture)

$taskProtocolBody = @'
Write-TaskDesktopProtocol -Kind 'progress' -OperationId $taskOperationId -InstanceId $taskInstanceId -ManifestSha256 $taskManifest -Stage 'checking'
Write-TaskDesktopProtocol -Kind 'progress' -OperationId $taskOperationId -InstanceId $taskInstanceId -ManifestSha256 $taskManifest -Stage 'credentials'
Write-TaskDesktopProtocol -Kind 'progress' -OperationId $taskOperationId -InstanceId $taskInstanceId -ManifestSha256 $taskManifest -Stage 'launching'
Write-TaskDesktopProtocol -Kind 'started' -OperationId $taskOperationId -InstanceId $taskInstanceId -ManifestSha256 $taskManifest -RunId $taskRunId -StartedAt $taskStartedAt
Write-TaskDesktopProtocol -Kind 'cancelled' -OperationId $taskOperationId -InstanceId $taskInstanceId -ManifestSha256 $taskManifest
Write-TaskDesktopProtocol -Kind 'closed' -OperationId $taskOperationId -InstanceId $taskInstanceId -ManifestSha256 $taskManifest -RunId $taskRunId -StartedAt $taskStartedAt -ExitedAt $taskExitedAt -ExitCode 17
Write-TaskDesktopProtocol -Kind 'failure' -OperationId $taskOperationId -InstanceId $taskInstanceId -ManifestSha256 $taskManifest -FailureCode 'CLIENT_MONITOR_FAILED' -MayHaveStarted $true
'@
$taskProtocolLines = Invoke-TaskDesktopFunctionTest @('Write-TaskDesktopProtocol') $taskProtocolBody
$taskProtocolEvents = @($taskProtocolLines | ForEach-Object { ConvertFrom-Json -InputObject $_ })
$taskExpectedKinds = @('progress','progress','progress','started','cancelled','closed','failure')
Assert-TaskDesktopTest ($taskProtocolEvents.Count -eq $taskExpectedKinds.Count) 'Desktop protocol event count changed.'
$taskBaseFields = @('kind','version','operationId','instanceId','manifestSha256')
$taskProtocolExpectedFields = @(
    @('kind','version','operationId','instanceId','manifestSha256','stage'),
    @('kind','version','operationId','instanceId','manifestSha256','stage'),
    @('kind','version','operationId','instanceId','manifestSha256','stage'),
    @('kind','version','operationId','instanceId','manifestSha256','runId','startedAt'),
    @('kind','version','operationId','instanceId','manifestSha256'),
    @('kind','version','operationId','instanceId','manifestSha256','runId','startedAt','exitedAt','exitCode'),
    @('kind','version','operationId','instanceId','manifestSha256','code','mayHaveStarted')
)
for ($taskIndex = 0; $taskIndex -lt $taskProtocolEvents.Count; $taskIndex++) {
    $taskEvent = $taskProtocolEvents[$taskIndex]
    $taskActualFields = @($taskEvent.PSObject.Properties | ForEach-Object { [string]$_.Name } | Sort-Object)
    $taskExpected = @($taskProtocolExpectedFields[$taskIndex] | Sort-Object)
    Assert-TaskDesktopTest (($taskActualFields -join '|') -ceq ($taskExpected -join '|')) ('Unexpected protocol keys for ' + $taskEvent.kind)
    Assert-TaskDesktopTest ($taskEvent.kind -ceq $taskExpectedKinds[$taskIndex]) 'Desktop protocol event order changed.'
    Assert-TaskDesktopTest ($taskEvent.version -eq 1 -and $taskEvent.operationId -ceq $taskOperationId -and $taskEvent.instanceId -ceq $taskInstanceId -and $taskEvent.manifestSha256 -ceq $taskManifest) 'Desktop protocol base identity changed.'
}
Assert-TaskDesktopTest ($taskProtocolEvents[0].stage -ceq 'checking' -and $taskProtocolEvents[1].stage -ceq 'credentials' -and $taskProtocolEvents[2].stage -ceq 'launching') 'Desktop progress order changed.'
Assert-TaskDesktopTest (($taskProtocolEvents[5].exitCode -is [int] -or $taskProtocolEvents[5].exitCode -is [long]) -and $taskProtocolEvents[6].mayHaveStarted -is [bool]) 'Desktop protocol values have invalid types.'
Assert-TaskDesktopTest (($taskProtocolLines -join "`n") -notmatch '(?i)password|credentialResult|secret') 'Desktop protocol exposed a private value.'

$taskReceiptFunctions = @(
    'Test-TaskExactFields','Test-TaskIntegerValue','Test-TaskIsoUtc','ConvertTo-TaskDesktopReceiptDateStrings',
    'Assert-TaskDesktopStartedReceipt','Assert-TaskDesktopExitedReceipt','Assert-TaskDesktopFailureReceipt'
)
$taskReceiptBody = @'
$taskStart = [pscustomobject]@{ operationId=$taskOperationId; runId=$taskRunId; instanceId=$taskInstanceId; manifestSha256=$taskManifest; startedAt=$taskStartedAt }
Assert-TaskDesktopStartedReceipt $taskStart $taskOperationId $taskRunId $taskInstanceId $taskManifest
$taskExit = [pscustomobject]@{ operationId=$taskOperationId; runId=$taskRunId; instanceId=$taskInstanceId; manifestSha256=$taskManifest; startedAt=$taskStartedAt; exitedAt=$taskExitedAt; exitCode=[int]17 }
Assert-TaskDesktopExitedReceipt $taskExit $taskOperationId $taskRunId $taskInstanceId $taskManifest $taskStartedAt
$taskFailure = [pscustomobject]@{ operationId=$taskOperationId; runId=$taskRunId; instanceId=$taskInstanceId; manifestSha256=$taskManifest; code='CLIENT_MONITOR_FAILED'; mayHaveStarted=$true }
Assert-TaskDesktopFailureReceipt $taskFailure $taskOperationId $taskRunId $taskInstanceId $taskManifest
$taskRejected = $false
try { Assert-TaskDesktopStartedReceipt $taskStart $taskOperationId $taskRunId '40000000-0000-4000-8000-000000000004' $taskManifest } catch { $taskRejected = $true }
if (-not $taskRejected) { throw 'Mismatched start receipt identity was accepted.' }
$taskRejected = $false
$taskExtra = [pscustomobject]@{ operationId=$taskOperationId; runId=$taskRunId; instanceId=$taskInstanceId; manifestSha256=$taskManifest; startedAt=$taskStartedAt; extra='forbidden' }
try { Assert-TaskDesktopStartedReceipt $taskExtra $taskOperationId $taskRunId $taskInstanceId $taskManifest } catch { $taskRejected = $true }
if (-not $taskRejected) { throw 'Start receipt accepted an unexpected field.' }
$taskRejected = $false
$taskBadExit = [pscustomobject]@{ operationId=$taskOperationId; runId=$taskRunId; instanceId=$taskInstanceId; manifestSha256=$taskManifest; startedAt=$taskStartedAt; exitedAt=$taskExitedAt; exitCode=[long]2147483648 }
try { Assert-TaskDesktopExitedReceipt $taskBadExit $taskOperationId $taskRunId $taskInstanceId $taskManifest $taskStartedAt } catch { $taskRejected = $true }
if (-not $taskRejected) { throw 'Exit receipt accepted an out-of-range game exit code.' }
'receipt validators passed'
'@
$taskReceiptResult = Invoke-TaskDesktopFunctionTest $taskReceiptFunctions $taskReceiptBody
Assert-TaskDesktopTest ($taskReceiptResult -contains 'receipt validators passed') 'Desktop receipt validator tests did not complete.'

$taskTempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$taskTempRootPrefix = $taskTempRoot.TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
$taskTempDirectory = Join-Path $taskTempRoot ('AGLocalDesktopLaunchTest-' + [Guid]::NewGuid().ToString('N'))
$taskTempFullPath = [IO.Path]::GetFullPath($taskTempDirectory)
Assert-TaskDesktopTest ($taskTempFullPath.StartsWith($taskTempRootPrefix, [StringComparison]::OrdinalIgnoreCase)) 'Test temporary directory escaped the system temp root.'
New-Item -Path $taskTempDirectory -ItemType Directory | Out-Null

$taskAtomicFunctions = @(
    'Assert-TaskPlainPath','Write-TaskAtomicJsonCreateNew','Write-TaskDesktopChildReceipt',
    'Test-TaskExactFields','Test-TaskIntegerValue','Test-TaskIsoUtc','ConvertTo-TaskDesktopReceiptDateStrings',
    'Assert-TaskDesktopStartedReceipt','Assert-TaskDesktopExitedReceipt','Assert-TaskDesktopFailureReceipt'
)
$taskAtomicDirectoryLiteral = $taskTempDirectory.Replace("'", "''")
$taskAtomicBody = @'
$taskStartPath = '__TEMP__\desktop-client-started.json'
$taskExitPath = '__TEMP__\desktop-client-exited.json'
$taskFailurePath = '__TEMP__\desktop-client-failure.json'
Write-TaskDesktopChildReceipt $taskStartPath $taskOperationId $taskRunId $taskInstanceId $taskManifest $taskStartedAt $null $null $null $null
Write-TaskDesktopChildReceipt $taskExitPath $taskOperationId $taskRunId $taskInstanceId $taskManifest $taskStartedAt $taskExitedAt ([int]17) $null $null
Write-TaskDesktopChildReceipt $taskFailurePath $taskOperationId $taskRunId $taskInstanceId $taskManifest $taskStartedAt $null $null $true 'CLIENT_MONITOR_FAILED'
$taskStartRead = ConvertTo-TaskDesktopReceiptDateStrings (ConvertFrom-Json -InputObject ([IO.File]::ReadAllText($taskStartPath)))
$taskExitRead = ConvertTo-TaskDesktopReceiptDateStrings (ConvertFrom-Json -InputObject ([IO.File]::ReadAllText($taskExitPath)))
$taskFailureRead = ConvertTo-TaskDesktopReceiptDateStrings (ConvertFrom-Json -InputObject ([IO.File]::ReadAllText($taskFailurePath)))
Assert-TaskDesktopStartedReceipt $taskStartRead $taskOperationId $taskRunId $taskInstanceId $taskManifest
Assert-TaskDesktopExitedReceipt $taskExitRead $taskOperationId $taskRunId $taskInstanceId $taskManifest $taskStartedAt
Assert-TaskDesktopFailureReceipt $taskFailureRead $taskOperationId $taskRunId $taskInstanceId $taskManifest
$taskOverwriteRejected = $false
try { Write-TaskDesktopChildReceipt $taskStartPath $taskOperationId $taskRunId $taskInstanceId $taskManifest $taskStartedAt $null $null $null $null } catch { $taskOverwriteRejected = $true }
if (-not $taskOverwriteRejected) { throw 'Atomic desktop receipt overwrote an existing file.' }
'atomic receipts passed'
'@.Replace('__TEMP__', $taskAtomicDirectoryLiteral)
$taskAtomicResult = Invoke-TaskDesktopFunctionTest $taskAtomicFunctions $taskAtomicBody
Assert-TaskDesktopTest ($taskAtomicResult -contains 'atomic receipts passed') 'Atomic receipt tests did not complete.'

$taskParentFunctions = @('Write-TaskDesktopProtocol','Get-TaskDesktopProcessStartFailureCode','Invoke-TaskDesktopParent')
$taskParentMockDefinitions = @'
$script:taskTestBindingFails = $false
$script:taskTestCredentialCalls = 0
$script:taskTestCredentialThrows = $false
$script:taskTestReturnStoredCredential = $false
$script:taskTestFailureHandlerCalls = 0
$script:taskTestFailureWasCached = $false
$script:taskTestHelperStartCalls = 0
$script:taskTestPlan = [pscustomobject]@{ instance_id=$taskInstanceId; manifest_sha256=$taskManifest }
function Assert-TaskPlainPath { param([string]$Path,[switch]$AllowMissingLeaf) }
function Get-TaskJsonFile { param([string]$Path,[long]$MaximumBytes); return $script:taskTestPlan }
function Assert-TaskRoutePlan { param([object]$Plan) }
function Assert-TaskMixStaticBindings { param([object]$Plan,[switch]$InspectStoreDirectory); return [pscustomobject]@{ sid='S-1-5-21-test' } }
function Assert-TaskMixPrivateMaster { param([object]$Plan) }
function Assert-TaskGatewayListeners { param([object]$Plan) }
function Assert-TaskDesktopBinding { param([object]$Plan,[string]$ExpectedInstanceId,[string]$ExpectedManifestSha256); if ($script:taskTestBindingFails) { throw 'binding mismatch' }; return [pscustomobject]@{ instance=$ExpectedInstanceId; manifest_sha256=$ExpectedManifestSha256 } }
function Assert-TaskNetworkGuard { }
function Get-TaskDesktopCredential { param([long]$OwnerWindowHandle); $script:taskTestCredentialCalls++; if ($script:taskTestCredentialThrows) { throw 'synthetic prompt failure' }; if ($script:taskTestReturnStoredCredential) { $taskPassword = New-Object Security.SecureString; $taskPassword.AppendChar('x'); $taskPassword.MakeReadOnly(); return [pscustomobject]@{ UserName='AGLocalLab'; Domain=[Environment]::MachineName; Password=$taskPassword; WasReadFromCredentialManager=$true } }; return $null }
function Set-TaskHelperEnvironment { param([Diagnostics.ProcessStartInfo]$StartInfo,[string]$ProfilePath,[string]$TemporaryPath) }
function Start-TaskOwnedProcess { param([Diagnostics.ProcessStartInfo]$StartInfo); $script:taskTestHelperStartCalls++; throw (New-Object ComponentModel.Win32Exception 1326) }
function Get-TaskDesktopCredentialStartFailureCode { param([object]$Exception,[object]$Credential,[scriptblock]$DeleteStored); $script:taskTestFailureHandlerCalls++; $script:taskTestFailureWasCached = ($Credential.WasReadFromCredentialManager -eq $true); return 'CLIENT_CREDENTIALS_INVALID' }
'@
$taskParentTestBody = @'
$taskRoot = '.'
$taskDataRoot = '.'
$taskOutputParent = '__TEMP__'
$taskPlanPath = 'unused-plan'
$taskMaximumPlanBytes = 1024
$script:taskTestBindingFails = $true
$script:taskTestCredentialCalls = 0
$taskExit = 1
$taskBindingEvents = @(Invoke-TaskDesktopParent -OperationId $taskOperationId -ExpectedInstanceId $taskInstanceId -ExpectedManifestSha256 $taskManifest -OwnerWindowHandle 0 -ExitCode ([ref]$taskExit))
$taskBindingEvents = @($taskBindingEvents | ForEach-Object { ConvertFrom-Json -InputObject $_ })
if ($taskExit -ne 1 -or $script:taskTestCredentialCalls -ne 0 -or $taskBindingEvents[-1].kind -cne 'failure' -or $taskBindingEvents[-1].code -cne 'CLIENT_BINDING_CHANGED' -or $taskBindingEvents[-1].mayHaveStarted) { throw 'Binding mismatch was not rejected before credentials.' }
$script:taskTestBindingFails = $false
$script:taskTestCredentialCalls = 0
$taskExit = 1
$taskCancelEvents = @(Invoke-TaskDesktopParent -OperationId $taskOperationId -ExpectedInstanceId $taskInstanceId -ExpectedManifestSha256 $taskManifest -OwnerWindowHandle 0 -ExitCode ([ref]$taskExit))
$taskCancelEvents = @($taskCancelEvents | ForEach-Object { ConvertFrom-Json -InputObject $_ })
if ($taskExit -ne 0 -or $script:taskTestCredentialCalls -ne 1 -or $taskCancelEvents[-1].kind -cne 'cancelled') { throw 'Credential cancellation protocol did not complete.' }
$script:taskTestCredentialThrows = $true
$taskExit = 0
$taskCredentialFailureEvents = @(Invoke-TaskDesktopParent -OperationId $taskOperationId -ExpectedInstanceId $taskInstanceId -ExpectedManifestSha256 $taskManifest -OwnerWindowHandle 0 -ExitCode ([ref]$taskExit))
$taskCredentialFailureEvents = @($taskCredentialFailureEvents | ForEach-Object { ConvertFrom-Json -InputObject $_ })
if ($taskExit -ne 1 -or $taskCredentialFailureEvents[-1].kind -cne 'failure' -or $taskCredentialFailureEvents[-1].code -cne 'CLIENT_CREDENTIALS_INVALID' -or $taskCredentialFailureEvents[-1].mayHaveStarted) { throw 'Native credential prompt failure was not mapped to CLIENT_CREDENTIALS_INVALID.' }
if ((Get-TaskDesktopProcessStartFailureCode -Exception (New-Object ComponentModel.Win32Exception 1326)) -cne 'CLIENT_CREDENTIALS_INVALID' -or
    (Get-TaskDesktopProcessStartFailureCode -Exception (New-Object ComponentModel.Win32Exception 2)) -cne 'CLIENT_LAUNCH_FAILED') { throw 'Windows logon failure classification changed.' }
$script:taskTestReturnStoredCredential = $true
$script:taskTestCredentialThrows = $false
$script:taskTestCredentialCalls = 0
$script:taskTestFailureHandlerCalls = 0
$script:taskTestFailureWasCached = $false
$script:taskTestHelperStartCalls = 0
$taskExit = 0
$taskCachedLaunchEvents = @(Invoke-TaskDesktopParent -OperationId $taskOperationId -ExpectedInstanceId $taskInstanceId -ExpectedManifestSha256 $taskManifest -OwnerWindowHandle 0 -ExitCode ([ref]$taskExit))
$taskCachedLaunchEvents = @($taskCachedLaunchEvents | ForEach-Object { ConvertFrom-Json -InputObject $_ })
if ($taskExit -ne 1 -or $script:taskTestCredentialCalls -ne 1 -or $script:taskTestFailureHandlerCalls -ne 1 -or
    -not $script:taskTestFailureWasCached -or $script:taskTestHelperStartCalls -ne 1 -or
    @($taskCachedLaunchEvents | Where-Object { $_.kind -ceq 'started' }).Count -ne 0 -or
    $taskCachedLaunchEvents[-1].kind -cne 'failure' -or $taskCachedLaunchEvents[-1].code -cne 'CLIENT_CREDENTIALS_INVALID' -or
    $taskCachedLaunchEvents[-1].mayHaveStarted) {
    throw 'Cached 1326 must invalidate through the fixed-target handler without reporting a started helper.'
}
'parent rejection, cancellation, credential error mapping, and cached no-helper 1326 handling passed'
'@
$taskParentTestBody = $taskParentTestBody.Replace('__TEMP__', $taskAtomicDirectoryLiteral)
$taskParentText = (Get-TaskDesktopFunctionText $taskParentFunctions) + "`r`n" + $taskParentMockDefinitions + "`r`n" + $taskParentTestBody
$taskParentBlock = [ScriptBlock]::Create($taskParentText)
$taskParentResult = @(& $taskParentBlock)
Assert-TaskDesktopTest ($taskParentResult -contains 'parent rejection, cancellation, credential error mapping, and cached no-helper 1326 handling passed') 'Desktop parent stub tests did not complete.'

$taskLauncherScriptText = $taskSourceText
$taskCredentialPromptIndex = $taskLauncherScriptText.IndexOf('Get-Credential -UserName', [StringComparison]::Ordinal)
$taskDesktopParentIndex = $taskLauncherScriptText.IndexOf('if ($Desktop -and -not $Child)', [StringComparison]::Ordinal)
$taskPreviewIndex = $taskLauncherScriptText.IndexOf("if (-not `$Child -and `$Mode -eq 'Preview')", [StringComparison]::Ordinal)
Assert-TaskDesktopTest ($taskCredentialPromptIndex -ge 0 -and $taskDesktopParentIndex -ge 0 -and $taskPreviewIndex -gt $taskDesktopParentIndex -and $taskCredentialPromptIndex -gt $taskPreviewIndex) 'Desktop dispatch changed legacy Preview or Get-Credential ordering.'
Assert-TaskDesktopTest ($taskLauncherScriptText -notmatch '(?i)Console\.(ReadLine|Write)') 'Launcher must not use console APIs for desktop protocol I/O.'
Assert-TaskDesktopTest ($taskLauncherScriptText -match 'CredUIPromptForWindowsCredentialsW' -and $taskLauncherScriptText -match '\[DllImport\("credui\.dll"[^\r\n]*EntryPoint = "CredPackAuthenticationBufferW"' -and $taskLauncherScriptText -match 'ZeroBuffer\(outputBuffer, outputSize\)') 'Native credential handling lost the CredUI binding or unmanaged buffer clearing.'
Assert-TaskDesktopTest ($taskLauncherScriptText -notmatch 'RtlSecureZeroMemory|SecureZeroMemory') 'Launcher must not import a user-mode zeroing API that is not exported by kernel32.'
Assert-TaskDesktopTest ($taskLauncherScriptText -match 'CredUiWinGeneric = 1' -and $taskLauncherScriptText -match 'CredPackAuthenticationBufferW\(0, target, String\.Empty' -and $taskLauncherScriptText -match 'ref save, CredUiWinGeneric') 'CredUI generic and prefill pack flags changed from the validated no-prompt roundtrip.'
Assert-TaskDesktopTest ($taskLauncherScriptText -notmatch 'PtrToStringUni\(passwordBuffer') 'Password must not be copied into a managed string.'
$taskStoredReadStart = $taskLauncherScriptText.IndexOf('public static CredentialResult ReadStored()', [StringComparison]::Ordinal)
$taskStoredWriteStart = $taskLauncherScriptText.IndexOf('public static void ValidateAndStore(CredentialResult credential)', [StringComparison]::Ordinal)
$taskStoredDeleteStart = $taskLauncherScriptText.IndexOf('public static void DeleteStored()', [StringComparison]::Ordinal)
$taskStoredReadText = if ($taskStoredReadStart -ge 0 -and $taskStoredWriteStart -gt $taskStoredReadStart) {
    $taskLauncherScriptText.Substring($taskStoredReadStart, $taskStoredWriteStart - $taskStoredReadStart)
} else { '' }
$taskStoredWriteText = if ($taskStoredWriteStart -ge 0 -and $taskStoredDeleteStart -gt $taskStoredWriteStart) {
    $taskLauncherScriptText.Substring($taskStoredWriteStart, $taskStoredDeleteStart - $taskStoredWriteStart)
} else { '' }
$taskStoredValidationIndex = $taskStoredWriteText.IndexOf('LogonUserW(', [StringComparison]::Ordinal)
$taskStoredCloseIndex = $taskStoredWriteText.IndexOf('CloseHandle(token)', $taskStoredValidationIndex, [StringComparison]::Ordinal)
$taskStoredWriteIndex = $taskStoredWriteText.IndexOf('CredWriteW(ref stored, 0)', [StringComparison]::Ordinal)
Assert-TaskDesktopTest ($taskLauncherScriptText -match 'CredTypeGeneric = 1' -and $taskLauncherScriptText -match 'CredPersistLocalMachine = 2' -and
    $taskLauncherScriptText -match '"MasurcaRegulus/LocalClient/v1/" \+ Environment\.MachineName \+ "/AGLocalLab"' -and
    $taskLauncherScriptText -match 'private static string GetStoredUserName\(\)\s*\{\s*return Environment\.MachineName \+ "\\\\AGLocalLab";') 'Credential Manager target or local-machine persistence binding changed.'
Assert-TaskDesktopTest ($taskStoredReadText.Contains('CredReadW(GetStoredTargetName(), CredTypeGeneric, 0') -and
    $taskStoredReadText.Contains('if (error == ErrorNotFound) return null;') -and
    $taskStoredReadText.Contains('ReadSecureText(credential.CredentialBlob') -and
    $taskStoredReadText.Contains('ZeroBuffer(credential.CredentialBlob, clearLength)') -and
    $taskStoredReadText.Contains('CredFree(credentialBuffer)')) 'Stored credential read must use its fixed target, only treat 1168 as missing, convert securely, clear and free native data.'
Assert-TaskDesktopTest ($taskStoredValidationIndex -ge 0 -and $taskStoredCloseIndex -gt $taskStoredValidationIndex -and
    $taskStoredWriteIndex -gt $taskStoredCloseIndex -and $taskStoredWriteText.Contains('Marshal.ZeroFreeGlobalAllocUnicode(passwordBuffer)')) 'First-prompt credentials must validate with LogonUserW and close its token before write; the temporary password buffer must be cleared.'
Assert-TaskDesktopTest ($taskLauncherScriptText.Contains('saved in Windows Credential Manager after verification') -and
    $taskLauncherScriptText.Contains('SecureStringToGlobalAllocUnicode(credential.Password)') -and
    $taskLauncherScriptText.Contains('Get-TaskDesktopCredentialStartFailureCode -Exception $_.Exception')) 'Credential prompt guidance, secure write buffer, or cached failure recovery is missing.'
Assert-TaskDesktopTest ($taskLauncherScriptText -match 'function Resolve-TaskDesktopCredential\s*\{[\s\S]*?finally\s*\{[\s\S]*?taskCredentialHandedOff') 'Credential resolution must dispose any SecureString that fails validation or storage.'

$taskDesktopChildStartedIndex = $taskLauncherScriptText.IndexOf("Write-TaskDesktopChildReceipt (Join-Path `$taskRun 'desktop-client-started.json')", [StringComparison]::Ordinal)
$taskDesktopChildWaitIndex = $taskLauncherScriptText.IndexOf('$taskDesktopGameProcess.WaitForExit()', [StringComparison]::Ordinal)
$taskDesktopChildExitedIndex = $taskLauncherScriptText.IndexOf("Write-TaskDesktopChildReceipt (Join-Path `$taskRun 'desktop-client-exited.json')", [StringComparison]::Ordinal)
$taskDesktopChildDisposeIndex = $taskLauncherScriptText.IndexOf('$taskDesktopGameProcess.Dispose()', $taskDesktopChildExitedIndex, [StringComparison]::Ordinal)
$taskLegacyDisposeIndex = $taskLauncherScriptText.IndexOf('$taskGameProcess.Dispose()', $taskDesktopChildDisposeIndex, [StringComparison]::Ordinal)
Assert-TaskDesktopTest ($taskDesktopChildStartedIndex -ge 0 -and $taskDesktopChildWaitIndex -gt $taskDesktopChildStartedIndex -and $taskDesktopChildExitedIndex -gt $taskDesktopChildWaitIndex -and $taskDesktopChildDisposeIndex -gt $taskDesktopChildExitedIndex -and $taskLegacyDisposeIndex -gt $taskDesktopChildDisposeIndex) 'Desktop game process handle is not retained through its wait and exit receipt.'
$taskParentTextForReview = Get-TaskDesktopFunctionText @('Invoke-TaskDesktopParent')
$taskParentStartedEventIndex = $taskParentTextForReview.IndexOf("Write-TaskDesktopProtocol -Kind 'started'", [StringComparison]::Ordinal)
$taskParentLifetimeWaitIndex = $taskParentTextForReview.IndexOf('Wait-TaskDesktopHelperHandle -Process $taskHelper', [StringComparison]::Ordinal)
Assert-TaskDesktopTest ($taskParentStartedEventIndex -ge 0 -and $taskParentLifetimeWaitIndex -gt $taskParentStartedEventIndex) 'Desktop parent does not wait on the helper process handle after startup.'
Assert-TaskDesktopTest ($taskParentTextForReview -match 'Complete-TaskDesktopHelperLifecycle\s+-Process\s+\$taskHelper') 'Desktop parent failure cleanup does not retain and wait on the helper handle.'
$taskParentGuardCalls = @($taskAst.FindAll({ param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Invoke-TaskDesktopParent'
}, $true)[0].Body.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and $node.GetCommandName() -ceq 'Assert-TaskNetworkGuard'
}, $true))
Assert-TaskDesktopTest ($taskParentGuardCalls.Count -eq 0) 'Desktop parent must not repeat the full guard already checked by its child immediately before game creation.'
$taskChildPreClient = $taskLauncherScriptText.Substring($taskLauncherScriptText.IndexOf("`$taskStage = 'pre_client_health'", [StringComparison]::Ordinal))
$taskChildBeforeStart = $taskChildPreClient.Substring(0, $taskChildPreClient.IndexOf('Start-TaskOwnedProcess $taskGameInfo', [StringComparison]::Ordinal))
Assert-TaskDesktopTest (([regex]::Matches($taskChildBeforeStart, '(?m)^\s*Assert-TaskNetworkGuard\s*$')).Count -eq 1) 'Actual game creation must retain one final full network verification.'

Add-Type -TypeDefinition @'
using System;
using System.Threading;

public sealed class AGDesktopHelperWaitProbe : IDisposable {
    private readonly ManualResetEvent exitSignal = new ManualResetEvent(false);
    private int disposeCount;

    public bool HasExited { get { return exitSignal.WaitOne(0); } }
    public int DisposeCount { get { return Interlocked.CompareExchange(ref disposeCount, 0, 0); } }
    public bool WaitForExit(int milliseconds) { return exitSignal.WaitOne(milliseconds); }
    public void WaitForExit() { throw new InvalidOperationException("Unbounded stream drain must not be used for lifecycle waits."); }
    public void Release() { exitSignal.Set(); }
    public void Dispose() {
        if (!HasExited) throw new InvalidOperationException("The helper handle was disposed before exit.");
        Interlocked.Increment(ref disposeCount);
    }
}
'@ -ErrorAction Stop | Out-Null
$taskLifecycleFunctions = Get-TaskDesktopFunctionText @('Wait-TaskDesktopHelperHandle','Complete-TaskDesktopHelperLifecycle')
$taskInheritedPipeProbe = @'
param([string]$TaskProbeDirectory, [switch]$Hold)
$ErrorActionPreference = 'Stop'
if ($Hold) {
    [IO.File]::WriteAllText((Join-Path $TaskProbeDirectory 'pipe-held'), 'ready')
    Start-Sleep -Milliseconds 4000
    [IO.File]::WriteAllText((Join-Path $TaskProbeDirectory 'pipe-released'), 'done')
    exit 0
}
$taskInfo = New-Object Diagnostics.ProcessStartInfo
$taskInfo.FileName = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
$taskInfo.Arguments = '-NoProfile -NonInteractive -EP Bypass -File "' + $PSCommandPath + '" -TaskProbeDirectory "' + $TaskProbeDirectory + '" -Hold'
$taskInfo.UseShellExecute = $false
$taskInfo.CreateNoWindow = $true
$taskDescendant = [Diagnostics.Process]::Start($taskInfo)
$taskDescendant.Dispose()
while (-not (Test-Path -LiteralPath (Join-Path $TaskProbeDirectory 'pipe-held'))) { Start-Sleep -Milliseconds 25 }
exit 0
'@
$taskPipeProbePath = Join-Path $taskTempDirectory 'inherited-pipe.ps1'
[IO.File]::WriteAllText($taskPipeProbePath, $taskInheritedPipeProbe, [Text.Encoding]::ASCII)
$taskPipeInfo = New-Object Diagnostics.ProcessStartInfo
$taskPipeInfo.FileName = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
$taskPipeInfo.Arguments = '-NoProfile -NonInteractive -EP Bypass -File "' + $taskPipeProbePath + '" -TaskProbeDirectory "' + $taskTempDirectory + '"'
$taskPipeInfo.UseShellExecute = $false
$taskPipeInfo.CreateNoWindow = $true
$taskPipeInfo.RedirectStandardOutput = $true
$taskPipeInfo.RedirectStandardError = $true
$taskPipeProcess = [Diagnostics.Process]::Start($taskPipeInfo)
$taskPipeProcess.BeginOutputReadLine()
$taskPipeProcess.BeginErrorReadLine()
try {
    Assert-TaskDesktopTest ($taskPipeProcess.WaitForExit(5000)) 'Inherited-pipe helper did not exit.'
    Assert-TaskDesktopTest (-not (Test-Path -LiteralPath (Join-Path $taskTempDirectory 'pipe-released'))) 'Inherited-pipe fixture released too early.'
    $taskPipeWatch = [Diagnostics.Stopwatch]::StartNew()
    $taskPipeWait = [ScriptBlock]::Create("param(`$Process)`r`n" + $taskLifecycleFunctions + "`r`nComplete-TaskDesktopHelperLifecycle -Process `$Process")
    $null = & $taskPipeWait $taskPipeProcess
    Assert-TaskDesktopTest ($taskPipeWatch.ElapsedMilliseconds -lt 2000) 'Helper lifecycle waited for a descendant output stream after the helper exited.'
    Assert-TaskDesktopTest (-not (Test-Path -LiteralPath (Join-Path $taskTempDirectory 'pipe-released'))) 'Lifecycle did not finish while the descendant still retained output handles.'
} finally {
    $taskPipeProcess.Dispose()
    $taskPipeDeadline = [Diagnostics.Stopwatch]::StartNew()
    while (-not (Test-Path -LiteralPath (Join-Path $taskTempDirectory 'pipe-released')) -and $taskPipeDeadline.ElapsedMilliseconds -lt 8000) { Start-Sleep -Milliseconds 50 }
}
$taskLifecycleScript = @'
param($taskProbe)
'@ + "`r`n" + $taskLifecycleFunctions + @'
function Invoke-TaskDesktopLateStartupFailureProbe {
    param([object]$Process)
    try { throw 'startup receipt deadline elapsed' }
    catch { $taskFailureWasObserved = $true }
    finally { Complete-TaskDesktopHelperLifecycle -Process $Process }
    return [bool]$taskFailureWasObserved
}
Invoke-TaskDesktopLateStartupFailureProbe -Process $taskProbe
'@
$taskProbe = New-Object AGDesktopHelperWaitProbe
$taskWaitRunspace = [Management.Automation.Runspaces.RunspaceFactory]::CreateRunspace()
$taskWaitPowerShell = [PowerShell]::Create()
$taskWaitAsync = $null
try {
    $taskWaitRunspace.Open()
    $taskWaitPowerShell.Runspace = $taskWaitRunspace
    $null = $taskWaitPowerShell.AddScript($taskLifecycleScript).AddArgument($taskProbe)
    $taskWaitAsync = $taskWaitPowerShell.BeginInvoke()
    Start-Sleep -Milliseconds 300
    Assert-TaskDesktopTest (-not $taskWaitAsync.IsCompleted -and $taskProbe.DisposeCount -eq 0) 'Parent cleanup returned or disposed a live helper after startup timeout.'
    $taskProbe.Release()
    $taskWaitResult = $taskWaitPowerShell.EndInvoke($taskWaitAsync)
    Assert-TaskDesktopTest ($taskWaitResult.Count -eq 1 -and $taskWaitResult[0] -eq $true -and $taskProbe.DisposeCount -eq 1) 'Parent cleanup did not finish after the helper handle signaled exit.'
} finally {
    if ($null -ne $taskWaitAsync -and -not $taskWaitAsync.IsCompleted) { $taskProbe.Release(); $taskWaitPowerShell.EndInvoke($taskWaitAsync) | Out-Null }
    $taskWaitPowerShell.Dispose()
    $taskWaitRunspace.Dispose()
}

$taskInvalidProcessInfo = New-Object Diagnostics.ProcessStartInfo
$taskInvalidProcessInfo.FileName = if ($PSVersionTable.PSEdition -eq 'Desktop') { Join-Path $PSHOME 'powershell.exe' } else { Join-Path $PSHOME 'pwsh.exe' }
$taskInvalidProcessInfo.Arguments = '-NoProfile -NonInteractive -EP Bypass -File "' + $taskLauncherPath + '" -Desktop -OperationId invalid -ExpectedInstanceId ' + $taskInstanceId + ' -ExpectedManifestSha256 ' + $taskManifest
$taskInvalidProcessInfo.UseShellExecute = $false
$taskInvalidProcessInfo.CreateNoWindow = $true
$taskInvalidProcessInfo.RedirectStandardOutput = $true
$taskInvalidProcessInfo.RedirectStandardError = $true
$taskInvalidProcess = New-Object Diagnostics.Process
$taskInvalidProcess.StartInfo = $taskInvalidProcessInfo
try {
    if (-not $taskInvalidProcess.Start()) { throw 'Invalid-identity probe did not start.' }
    if (-not $taskInvalidProcess.WaitForExit(10000)) {
        try { $taskInvalidProcess.Kill() } catch { }
        throw 'Invalid desktop identity did not fail before prompting.'
    }
    $taskInvalidStdout = $taskInvalidProcess.StandardOutput.ReadToEnd()
    $taskInvalidStderr = $taskInvalidProcess.StandardError.ReadToEnd()
    Assert-TaskDesktopTest ($taskInvalidProcess.ExitCode -eq 1 -and [string]::IsNullOrEmpty($taskInvalidStdout) -and [string]::IsNullOrEmpty($taskInvalidStderr)) 'Invalid desktop identity reached prompt or emitted unstructured output.'
} finally { $taskInvalidProcess.Dispose() }

$taskInvalidDesktopArguments = @()
$taskInvalidDesktopArguments += ('-NoProfile -NonInteractive -EP Bypass -File "' + $taskLauncherPath + '" -Desktop -OperationId ' + $taskOperationId + ' -ExpectedInstanceId ' + $taskInstanceId + ' -ExpectedManifestSha256 ' + $taskManifest)
$taskInvalidDesktopArguments += ('-NoProfile -NonInteractive -EP Bypass -File "' + $taskLauncherPath + '" -Desktop -OperationId ' + $taskOperationId + ' -ExpectedInstanceId ' + $taskInstanceId + ' -ExpectedManifestSha256 ' + $taskManifest + ' -OwnerWindowHandle 0')
$taskInvalidDesktopArguments += ('-NoProfile -NonInteractive -EP Bypass -File "' + $taskLauncherPath + '" -Desktop -OperationId 10000000-0000-1000-7000-000000000001 -ExpectedInstanceId ' + $taskInstanceId + ' -ExpectedManifestSha256 ' + $taskManifest + ' -OwnerWindowHandle bad')
$taskInvalidArgumentIndex = 0
foreach ($taskInvalidArguments in $taskInvalidDesktopArguments) {
    $taskInvalidProcessInfo = New-Object Diagnostics.ProcessStartInfo
    $taskInvalidProcessInfo.FileName = if ($PSVersionTable.PSEdition -eq 'Desktop') { Join-Path $PSHOME 'powershell.exe' } else { Join-Path $PSHOME 'pwsh.exe' }
    $taskInvalidProcessInfo.Arguments = $taskInvalidArguments
    $taskInvalidProcessInfo.UseShellExecute = $false
    $taskInvalidProcessInfo.CreateNoWindow = $true
    $taskInvalidProcessInfo.RedirectStandardOutput = $true
    $taskInvalidProcessInfo.RedirectStandardError = $true
    $taskInvalidProcess = New-Object Diagnostics.Process
    $taskInvalidProcess.StartInfo = $taskInvalidProcessInfo
    try {
        if (-not $taskInvalidProcess.Start()) { throw 'Invalid desktop-argument probe did not start.' }
        if (-not $taskInvalidProcess.WaitForExit(10000)) { throw 'Invalid desktop arguments did not fail before prompting.' }
        $taskInvalidStdout = $taskInvalidProcess.StandardOutput.ReadToEnd()
        $taskInvalidStderr = $taskInvalidProcess.StandardError.ReadToEnd()
        Assert-TaskDesktopTest ($taskInvalidProcess.ExitCode -eq 1 -and [string]::IsNullOrEmpty($taskInvalidStdout) -and [string]::IsNullOrEmpty($taskInvalidStderr)) ('Invalid desktop owner or UUID probe ' + $taskInvalidArgumentIndex + ' emitted output or used the wrong exit code. stderr=' + $taskInvalidStderr)
    } finally { $taskInvalidProcess.Dispose() }
    $taskInvalidArgumentIndex++
}

try {
    Get-ChildItem -LiteralPath $taskTempDirectory -Force | Remove-Item -Force
    Remove-Item -LiteralPath $taskTempDirectory -Force
} catch { }

Write-Output ('PASS: desktop client launch validation on PowerShell ' + $PSVersionTable.PSVersion.ToString())
