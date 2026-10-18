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
'native pack/unpack, account normalization, and zeroing passed'
'@
$taskNativeRoundtripResult = Invoke-TaskDesktopFunctionTest @('Initialize-TaskDesktopCredentialApi') $taskNativeRoundtripBody
Assert-TaskDesktopTest ($taskNativeRoundtripResult -contains 'native pack/unpack, account normalization, and zeroing passed') 'Native CredUI P/Invoke verification did not complete.'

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
$script:taskTestPlan = [pscustomobject]@{ instance_id=$taskInstanceId; manifest_sha256=$taskManifest }
function Assert-TaskPlainPath { param([string]$Path,[switch]$AllowMissingLeaf) }
function Get-TaskJsonFile { param([string]$Path,[long]$MaximumBytes); return $script:taskTestPlan }
function Assert-TaskRoutePlan { param([object]$Plan) }
function Assert-TaskMixStaticBindings { param([object]$Plan,[switch]$InspectStoreDirectory); return [pscustomobject]@{ sid='S-1-5-21-test' } }
function Assert-TaskMixPrivateMaster { param([object]$Plan) }
function Assert-TaskGatewayListeners { param([object]$Plan) }
function Assert-TaskDesktopBinding { param([object]$Plan,[string]$ExpectedInstanceId,[string]$ExpectedManifestSha256); if ($script:taskTestBindingFails) { throw 'binding mismatch' }; return [pscustomobject]@{ instance=$ExpectedInstanceId; manifest_sha256=$ExpectedManifestSha256 } }
function Assert-TaskNetworkGuard { }
function Get-TaskDesktopCredential { param([long]$OwnerWindowHandle); $script:taskTestCredentialCalls++; if ($script:taskTestCredentialThrows) { throw 'synthetic prompt failure' }; return $null }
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
'parent rejection, cancellation, and credential error mapping passed'
'@
$taskParentTestBody = $taskParentTestBody.Replace('__TEMP__', $taskAtomicDirectoryLiteral)
$taskParentText = (Get-TaskDesktopFunctionText $taskParentFunctions) + "`r`n" + $taskParentMockDefinitions + "`r`n" + $taskParentTestBody
$taskParentBlock = [ScriptBlock]::Create($taskParentText)
$taskParentResult = @(& $taskParentBlock)
Assert-TaskDesktopTest ($taskParentResult -contains 'parent rejection, cancellation, and credential error mapping passed') 'Desktop parent stub tests did not complete.'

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

$taskDesktopChildStartedIndex = $taskLauncherScriptText.IndexOf("Write-TaskDesktopChildReceipt (Join-Path `$taskRun 'desktop-client-started.json')", [StringComparison]::Ordinal)
$taskDesktopChildWaitIndex = $taskLauncherScriptText.IndexOf('$taskDesktopGameProcess.WaitForExit()', [StringComparison]::Ordinal)
$taskDesktopChildExitedIndex = $taskLauncherScriptText.IndexOf("Write-TaskDesktopChildReceipt (Join-Path `$taskRun 'desktop-client-exited.json')", [StringComparison]::Ordinal)
$taskDesktopChildDisposeIndex = $taskLauncherScriptText.IndexOf('$taskDesktopGameProcess.Dispose()', $taskDesktopChildExitedIndex, [StringComparison]::Ordinal)
$taskLegacyDisposeIndex = $taskLauncherScriptText.IndexOf('$taskGameProcess.Dispose()', $taskDesktopChildDisposeIndex, [StringComparison]::Ordinal)
Assert-TaskDesktopTest ($taskDesktopChildStartedIndex -ge 0 -and $taskDesktopChildWaitIndex -gt $taskDesktopChildStartedIndex -and $taskDesktopChildExitedIndex -gt $taskDesktopChildWaitIndex -and $taskDesktopChildDisposeIndex -gt $taskDesktopChildExitedIndex -and $taskLegacyDisposeIndex -gt $taskDesktopChildDisposeIndex) 'Desktop game process handle is not retained through its wait and exit receipt.'
$taskParentTextForReview = Get-TaskDesktopFunctionText @('Invoke-TaskDesktopParent')
$taskParentStartedEventIndex = $taskParentTextForReview.IndexOf("Write-TaskDesktopProtocol -Kind 'started'", [StringComparison]::Ordinal)
$taskParentLifetimeWaitIndex = $taskParentTextForReview.IndexOf('$taskHelper.WaitForExit()', [StringComparison]::Ordinal)
Assert-TaskDesktopTest ($taskParentStartedEventIndex -ge 0 -and $taskParentLifetimeWaitIndex -gt $taskParentStartedEventIndex) 'Desktop parent does not wait on the helper process handle after startup.'
Assert-TaskDesktopTest ($taskParentTextForReview -match 'Complete-TaskDesktopHelperLifecycle\s+-Process\s+\$taskHelper') 'Desktop parent failure cleanup does not retain and wait on the helper handle.'

Add-Type -TypeDefinition @'
using System;
using System.Threading;

public sealed class AGDesktopHelperWaitProbe : IDisposable {
    private readonly ManualResetEvent exitSignal = new ManualResetEvent(false);
    private int disposeCount;

    public bool HasExited { get { return exitSignal.WaitOne(0); } }
    public int DisposeCount { get { return Interlocked.CompareExchange(ref disposeCount, 0, 0); } }
    public void WaitForExit() { exitSignal.WaitOne(); }
    public void Release() { exitSignal.Set(); }
    public void Dispose() {
        if (!HasExited) throw new InvalidOperationException("The helper handle was disposed before exit.");
        Interlocked.Increment(ref disposeCount);
    }
}
'@ -ErrorAction Stop | Out-Null
$taskLifecycleFunctions = Get-TaskDesktopFunctionText @('Wait-TaskDesktopHelperHandle','Complete-TaskDesktopHelperLifecycle')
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
