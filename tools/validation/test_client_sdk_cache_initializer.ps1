param()

# ASCII source. This test loads validation helpers and uses only a UUID fixture under qa/h05/local-cache-init.
$ErrorActionPreference = 'Stop'
$taskInitializerPath = 'D:\ag-local\tools\lab\initialize-client-sdk-cache.ps1'
$taskTokens = $null
$taskParseErrors = $null
$taskAst = [Management.Automation.Language.Parser]::ParseFile($taskInitializerPath, [ref]$taskTokens, [ref]$taskParseErrors)
if ($taskParseErrors.Count -gt 0) { throw 'Initializer syntax parse failed.' }

$taskPureNames = @(
    'Assert-TaskPlainPath',
    'Test-TaskIdentityName',
    'Test-TaskPathRole',
    'Assert-TaskIdentityProfile',
    'Test-TaskIntegerValue',
    'Test-TaskExactObjectFields',
    'Get-TaskObjectField',
    'Assert-TaskSeedObject',
    'Test-TaskJsonHasDuplicateKeys',
    'ConvertFrom-TaskJsonStrict',
    'Assert-TaskCachePayload',
    'Get-TaskBytesSha256',
    'Read-TaskBoundedBytes',
    'ConvertFrom-TaskUtf8Bytes',
    'New-TaskCacheBytes',
    'Write-TaskJsonCreateNew',
    'Get-TaskOwnershipReceipt',
    'Assert-TaskOwnedCacheUnchanged',
    'Remove-TaskInheritedPsModulePath',
    'Set-TaskHelperEnvironment',
    'Test-TaskRunEnvironment'
)
$taskFunctionNodes = @($taskAst.FindAll({
    param($Node)
    return ($Node -is [Management.Automation.Language.FunctionDefinitionAst] -and $taskPureNames -ccontains $Node.Name)
}, $true))
$taskFoundNames = @($taskFunctionNodes | ForEach-Object { $_.Name })
foreach ($taskPureName in $taskPureNames) {
    if (-not ($taskFoundNames -ccontains $taskPureName)) { throw 'A required pure helper was not found.' }
}
$taskFunctionSource = ($taskFunctionNodes | ForEach-Object { $_.Extent.Text }) -join "`r`n"
. ([ScriptBlock]::Create($taskFunctionSource))

$taskPassed = 0
function Assert-TaskTest {
    param([bool]$Condition, [string]$Name)
    if (-not $Condition) { throw ('Test failed: ' + $Name) }
    $script:taskPassed++
}

function Test-TaskThrows {
    param([scriptblock]$Action)
    try {
        & $Action
        return $false
    } catch {
        return $true
    }
}

$taskSeedJson = '{"format_version":1,"tuple":{"app":307,"resource":321,"version":"5.3.1"},"origin":"generated-local-sdk-cache","seed_id":"d793e539-3ec2-4abf-8be0-dbd6fcfedc25","created_unix_ms":1760000000000,"sdk_user_id":123456789012345678,"sdk_token":"0123456789abcdef0123456789abcdef.123456789012345678","phone":"13800000000","password":"AGLab001"}'
$taskSeedObject = ConvertFrom-Json -InputObject $taskSeedJson
$taskSeed = Assert-TaskSeedObject $taskSeedObject
Assert-TaskTest ($taskSeed.sdk_token -ceq '0123456789abcdef0123456789abcdef.123456789012345678') 'valid exact seed accepted'

$taskBadTokenObject = ConvertFrom-Json -InputObject $taskSeedJson
$taskBadTokenObject.sdk_token = '0123456789abcdef0123456789abcdef.999999999999999999'
Assert-TaskTest (Test-TaskThrows { Assert-TaskSeedObject $taskBadTokenObject }) 'token UID binding enforced'

$taskExtraFieldObject = ConvertFrom-Json -InputObject $taskSeedJson
$taskExtraFieldObject | Add-Member -NotePropertyName unrelated -NotePropertyValue 'x'
Assert-TaskTest (Test-TaskThrows { Assert-TaskSeedObject $taskExtraFieldObject }) 'unknown seed field refused'

$taskMissingTuple = ConvertFrom-Json -InputObject '{"format_version":1,"tuple":{"app":307,"version":"5.3.1"},"origin":"generated-local-sdk-cache","seed_id":"d793e539-3ec2-4abf-8be0-dbd6fcfedc25","created_unix_ms":1760000000000,"sdk_user_id":123456789012345678,"sdk_token":"0123456789abcdef0123456789abcdef.123456789012345678","phone":"13800000000","password":"AGLab001"}'
Assert-TaskTest (Test-TaskThrows { Assert-TaskSeedObject $taskMissingTuple }) 'missing tuple field refused'

$taskBoundarySeedObject = ConvertFrom-Json -InputObject $taskSeedJson
$taskBoundarySeedObject.created_unix_ms = [long]1000000000000
Assert-TaskTest ([long](Assert-TaskSeedObject $taskBoundarySeedObject | Select-Object -ExpandProperty created_unix_ms) -eq 1000000000000) 'minimum timestamp boundary accepted'
$taskBoundarySeedObject.created_unix_ms = [long]4102444800000
Assert-TaskTest ([long](Assert-TaskSeedObject $taskBoundarySeedObject | Select-Object -ExpandProperty created_unix_ms) -eq 4102444800000) '2100 timestamp boundary accepted'
$taskBoundarySeedObject.created_unix_ms = [long]4102444800001
Assert-TaskTest (Test-TaskThrows { Assert-TaskSeedObject $taskBoundarySeedObject }) 'timestamp above 2100 refused'

Assert-TaskTest (Test-TaskJsonHasDuplicateKeys '{"format_version":1,"format_version":1}') 'duplicate JSON key refused'
Assert-TaskTest (Test-TaskJsonHasDuplicateKeys '{"x":1,"\u0078":2}') 'escaped duplicate JSON key refused'
Assert-TaskTest (-not (Test-TaskJsonHasDuplicateKeys '{"x":1,"nested":{"x":2}}')) 'same field in separate objects accepted'

$taskAccount = [ordered]@{
    areaCode = 86
    phone = '13800000000'
    password = 'AGLab001'
    lastLoginTime = [long]1760000000000
    token = '0123456789abcdef0123456789abcdef.123456789012345678'
    isTimeout = $false
}
$taskAccountText = ConvertTo-Json -InputObject ([object[]]@($taskAccount)) -Compress -Depth 4
$taskCacheText = ConvertTo-Json -InputObject ([ordered]@{
    YS_SDK_TOKEN_KEY = '0123456789abcdef0123456789abcdef.123456789012345678'
    YS_SDK_ACCOUNT = $taskAccountText
}) -Compress -Depth 4
Assert-TaskTest (Assert-TaskCachePayload $taskCacheText $taskSeed) 'exact two-key cache accepted'

$taskBadCache = ConvertFrom-Json -InputObject $taskCacheText
$taskBadAccountRows = ConvertFrom-Json -InputObject $taskBadCache.YS_SDK_ACCOUNT
$taskBadAccount = $taskBadAccountRows[0]
$taskBadAccount.isTimeout = $true
$taskBadCache.YS_SDK_ACCOUNT = ConvertTo-Json -InputObject ([object[]]@($taskBadAccount)) -Compress -Depth 4
Assert-TaskTest (Test-TaskThrows { Assert-TaskCachePayload (ConvertTo-Json -InputObject $taskBadCache -Compress -Depth 4) $taskSeed }) 'SDK timeout flag must be false'

$taskLabCachePath = 'C:\Users\AGLocalLab\AppData\LocalLow\yongshi\AetherGazer\ys_prefs.json'
Assert-TaskTest (Test-TaskPathRole $taskLabCachePath $taskLabCachePath 'SdkCache') 'lab cache role accepted'
Assert-TaskTest (-not (Test-TaskPathRole 'C:\Users\AnnaC\AppData\LocalLow\yongshi\AetherGazer\ys_prefs.json' $taskLabCachePath 'SdkCache')) 'original profile path refused'
Assert-TaskTest (Test-TaskPathRole 'D:\ag-local-lab\logs\5.3.1-307-321\sdk-cache-d793e539-3ec2-4abf-8be0-dbd6fcfedc25' 'D:\ag-local-lab\logs\5.3.1-307-321\sdk-cache-d793e539-3ec2-4abf-8be0-dbd6fcfedc25' 'RunDirectory') 'parent-managed run path accepted'
Assert-TaskTest (-not (Test-TaskPathRole 'D:\ag-local-lab\logs\other\sdk-cache-d793e539-3ec2-4abf-8be0-dbd6fcfedc25' 'D:\ag-local-lab\logs\other\sdk-cache-d793e539-3ec2-4abf-8be0-dbd6fcfedc25' 'RunDirectory')) 'unassigned output path refused'

$taskIdentityArguments = @{
    ActualSid = 'S-1-5-21-111-222-333-1001'
    ActualName = 'LABHOST\AGLocalLab'
    OwnerSid = 'S-1-5-21-111-222-333-1001'
    ExpectedName = 'LABHOST\AGLocalLab'
    ProfilePath = 'C:\Users\AGLocalLab'
    ExpectedProfile = 'C:\Users\AGLocalLab'
    LocalPath = 'C:\Users\AGLocalLab\AppData\Local'
    ExpectedLocal = 'C:\Users\AGLocalLab\AppData\Local'
    LocalLowPath = 'C:\Users\AGLocalLab\AppData\LocalLow'
    ExpectedLocalLow = 'C:\Users\AGLocalLab\AppData\LocalLow'
    HiveLoaded = $true
    PathsArePlain = $true
}
$null = Assert-TaskIdentityProfile @taskIdentityArguments
Assert-TaskTest $true 'matching lab SID, profile, hive and known folders accepted'

$taskBadIdentityArguments = $taskIdentityArguments.Clone()
$taskBadIdentityArguments.ActualSid = 'S-1-5-21-444-555-666-1002'
Assert-TaskTest (Test-TaskThrows { Assert-TaskIdentityProfile @taskBadIdentityArguments }) 'unexpected actual SID refused'
$taskBadIdentityArguments = $taskIdentityArguments.Clone()
$taskBadIdentityArguments.ProfilePath = 'C:\Users\AnnaC'
Assert-TaskTest (Test-TaskThrows { Assert-TaskIdentityProfile @taskBadIdentityArguments }) 'unexpected profile mapping refused'
$taskBadIdentityArguments = $taskIdentityArguments.Clone()
$taskBadIdentityArguments.HiveLoaded = $false
Assert-TaskTest (Test-TaskThrows { Assert-TaskIdentityProfile @taskBadIdentityArguments }) 'unloaded lab hive refused'

$taskStartInfo = New-Object Diagnostics.ProcessStartInfo
$taskStartInfo.EnvironmentVariables['PSModulePath'] = 'C:\Users\AnnaC\Modules'
$taskStartInfo.EnvironmentVariables['USERPROFILE'] = 'C:\Users\AnnaC'
$taskTemporaryPath = 'D:\ag-local-lab\logs\5.3.1-307-321\sdk-cache-test\temp'
Set-TaskHelperEnvironment $taskStartInfo 'C:\Users\AGLocalLab' $taskTemporaryPath
$taskEnvironment = $taskStartInfo.EnvironmentVariables
Assert-TaskTest (-not $taskEnvironment.ContainsKey('PSModulePath')) 'inherited module path removed'
Assert-TaskTest ($taskEnvironment['USERPROFILE'] -ceq 'C:\Users\AGLocalLab') 'lab profile normalized'
Assert-TaskTest ($taskEnvironment['APPDATA'] -ceq 'C:\Users\AGLocalLab\AppData\Roaming') 'roaming path normalized'
Assert-TaskTest ($taskEnvironment['LOCALAPPDATA'] -ceq 'C:\Users\AGLocalLab\AppData\Local') 'local path normalized'
Assert-TaskTest ($taskEnvironment['HOMEDRIVE'] -ceq 'C:' -and $taskEnvironment['HOMEPATH'] -ceq '\Users\AGLocalLab') 'home drive and path normalized'
Assert-TaskTest ($taskEnvironment['TEMP'] -ceq $taskTemporaryPath -and $taskEnvironment['TMP'] -ceq $taskTemporaryPath) 'temporary paths normalized'

$taskOldUserProfile = $env:USERPROFILE
$taskOldAppData = $env:APPDATA
$taskOldLocalAppData = $env:LOCALAPPDATA
$taskOldHomeDrive = $env:HOMEDRIVE
$taskOldHomePath = $env:HOMEPATH
$taskOldTemp = $env:TEMP
$taskOldTmp = $env:TMP
try {
    $env:USERPROFILE = 'C:\Users\AGLocalLab'
    $env:APPDATA = 'C:\Users\AGLocalLab\AppData\Roaming'
    $env:LOCALAPPDATA = 'C:\Users\AGLocalLab\AppData\Local'
    $env:HOMEDRIVE = 'C:'
    $env:HOMEPATH = '\Users\AGLocalLab'
    $env:TEMP = $taskTemporaryPath
    $env:TMP = $taskTemporaryPath
    Assert-TaskTest (Test-TaskRunEnvironment 'C:\Users\AGLocalLab' $taskTemporaryPath) 'child environment contract accepted'
    $env:USERPROFILE = 'C:\Users\AnnaC'
    Assert-TaskTest (-not (Test-TaskRunEnvironment 'C:\Users\AGLocalLab' $taskTemporaryPath)) 'foreign child profile refused'
    $env:USERPROFILE = 'C:\Users\AGLocalLab'
    $env:HOMEPATH = '\Users\AnnaC'
    Assert-TaskTest (-not (Test-TaskRunEnvironment 'C:\Users\AGLocalLab' $taskTemporaryPath)) 'foreign home path refused'
} finally {
    $env:USERPROFILE = $taskOldUserProfile
    $env:APPDATA = $taskOldAppData
    $env:LOCALAPPDATA = $taskOldLocalAppData
    $env:HOMEDRIVE = $taskOldHomeDrive
    $env:HOMEPATH = $taskOldHomePath
    $env:TEMP = $taskOldTemp
    $env:TMP = $taskOldTmp
}

$taskQaBase = Join-Path (Get-Location).Path 'qa\h05\local-cache-init'
$taskQaAncestors = @(
    (Join-Path (Get-Location).Path 'qa'),
    (Join-Path (Get-Location).Path 'qa\h05'),
    $taskQaBase
)
foreach ($taskQaDirectory in $taskQaAncestors) {
    if (Test-Path -LiteralPath $taskQaDirectory) {
        Assert-TaskPlainPath $taskQaDirectory
    } else {
        New-Item -Path $taskQaDirectory -ItemType Directory | Out-Null
        Assert-TaskPlainPath $taskQaDirectory
    }
}
$taskQaRunId = [Guid]::NewGuid().ToString('D').ToLowerInvariant()
$taskFixtureRoot = Join-Path $taskQaBase $taskQaRunId
New-Item -Path $taskFixtureRoot -ItemType Directory | Out-Null
$taskNestedDirectory = Join-Path $taskFixtureRoot 'nested\cache'
New-Item -Path (Join-Path $taskFixtureRoot 'nested') -ItemType Directory | Out-Null
New-Item -Path $taskNestedDirectory -ItemType Directory | Out-Null
Assert-TaskPlainPath $taskFixtureRoot
Assert-TaskPlainPath $taskNestedDirectory
$taskMaximumCacheBytes = 8192
$taskMaximumSeedBytes = 4096

$taskUtf8Path = Join-Path $taskNestedDirectory 'utf8.txt'
$taskUtf8Text = 'sample-' + [char]0x4E2D
$taskUtf8Encoding = New-Object Text.UTF8Encoding($false, $true)
[IO.File]::WriteAllBytes($taskUtf8Path, $taskUtf8Encoding.GetBytes($taskUtf8Text))
$taskUtf8Bytes = Read-TaskBoundedBytes $taskUtf8Path 64
Assert-TaskTest ((ConvertFrom-TaskUtf8Bytes $taskUtf8Bytes) -ceq $taskUtf8Text) 'nested bounded UTF-8 read accepted'
Assert-TaskTest (Test-TaskThrows { Read-TaskBoundedBytes $taskUtf8Path 8 }) 'bounded read refuses oversized fixture'
Assert-TaskTest (Test-TaskThrows { ConvertFrom-TaskUtf8Bytes ([byte[]](239,187,191,65)) }) 'seed UTF-8 BOM refused'
Assert-TaskTest ((ConvertFrom-TaskUtf8Bytes ([byte[]](239,187,191,65)) -AllowBom) -ceq 'A') 'owner UTF-8 BOM remains allowed'

$taskMissingLeafPath = Join-Path $taskNestedDirectory 'create-new.json'
Assert-TaskTest (Test-TaskThrows { Assert-TaskPlainPath $taskMissingLeafPath }) 'missing leaf refused without explicit allowance'
Assert-TaskPlainPath $taskMissingLeafPath -AllowMissingLeaf
Write-TaskJsonCreateNew $taskMissingLeafPath ([ordered]@{ marker = 'synthetic' })
$taskOriginalCreateNewBytes = Read-TaskBoundedBytes $taskMissingLeafPath 512
$taskOriginalCreateNewHash = Get-TaskBytesSha256 $taskOriginalCreateNewBytes
Assert-TaskTest (Test-TaskThrows { Write-TaskJsonCreateNew $taskMissingLeafPath ([ordered]@{ marker = 'overwrite-attempt' }) }) 'CreateNew refuses existing fixture'
Assert-TaskTest ((Get-TaskBytesSha256 (Read-TaskBoundedBytes $taskMissingLeafPath 512)) -ceq $taskOriginalCreateNewHash) 'CreateNew refusal preserves existing bytes'

$taskCacheSeed = Assert-TaskSeedObject (ConvertFrom-Json -InputObject $taskSeedJson)
$taskSyntheticCachePath = Join-Path $taskNestedDirectory 'ys_prefs.json'
$taskSyntheticCacheBytes = New-TaskCacheBytes $taskCacheSeed
[IO.File]::WriteAllBytes($taskSyntheticCachePath, $taskSyntheticCacheBytes)
$taskExpectedCachePath = $taskSyntheticCachePath
$taskCacheBytesRead = Read-TaskBoundedBytes $taskExpectedCachePath $taskMaximumCacheBytes
$taskCacheHash = Get-TaskBytesSha256 $taskCacheBytesRead
$taskCacheTextRead = ConvertFrom-TaskUtf8Bytes $taskCacheBytesRead
Assert-TaskTest (Assert-TaskCachePayload $taskCacheTextRead $taskCacheSeed) 'UTF-8 cache with embedded account JSON array accepted'

$taskSeedFixturePath = Join-Path $taskFixtureRoot 'seed.json'
$taskSeedBytes = $taskUtf8Encoding.GetBytes($taskSeedJson)
[IO.File]::WriteAllBytes($taskSeedFixturePath, $taskSeedBytes)
$taskSeedHash = Get-TaskBytesSha256 (Read-TaskBoundedBytes $taskSeedFixturePath $taskMaximumSeedBytes)
$taskSyntheticSid = 'S-1-5-21-111-222-333-1001'
$taskSyntheticProfile = 'C:\Users\AGLocalLab'
$taskSyntheticToolHash = 'abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789'
$taskSyntheticProfileState = [pscustomobject]@{ sid = $taskSyntheticSid; profile = $taskSyntheticProfile }
$taskSyntheticReceipt = [ordered]@{
    format_version = 1
    created_new_file = $true
    actual_sid_private = $taskSyntheticSid
    seed_sha256 = $taskSeedHash
    seed_id = $taskCacheSeed.seed_id
    cache_content_sha256 = $taskCacheHash
    tool_sha256 = $taskSyntheticToolHash
    profile_path_private = $taskSyntheticProfile
    cache_semantics = 'trial-hypothesis-not-SDK-accepted'
    sdk_acceptance_confirmed = $false
}
$taskOwnershipPath = Join-Path $taskFixtureRoot 'ownership.json'
Write-TaskJsonCreateNew $taskOwnershipPath $taskSyntheticReceipt
$taskReceipt = Get-TaskOwnershipReceipt $taskCacheSeed $taskSeedHash $taskSyntheticProfileState $taskSyntheticToolHash
Assert-TaskTest ($taskReceipt.seed_id -ceq $taskCacheSeed.seed_id) 'synthetic ownership receipt accepted'
Assert-TaskTest ((Assert-TaskOwnedCacheUnchanged $taskCacheSeed $taskReceipt) -ceq $taskCacheHash) 'owned cache bytes and semantics accepted'

$taskWrongSidPath = Join-Path $taskFixtureRoot 'ownership-wrong-sid.json'
$taskWrongSidReceipt = [ordered]@{}
foreach ($taskReceiptKey in $taskSyntheticReceipt.Keys) { $taskWrongSidReceipt[$taskReceiptKey] = $taskSyntheticReceipt[$taskReceiptKey] }
$taskWrongSidReceipt.actual_sid_private = 'S-1-5-21-444-555-666-1002'
Write-TaskJsonCreateNew $taskWrongSidPath $taskWrongSidReceipt
$taskOwnershipPath = $taskWrongSidPath
Assert-TaskTest (Test-TaskThrows { Get-TaskOwnershipReceipt $taskCacheSeed $taskSeedHash $taskSyntheticProfileState $taskSyntheticToolHash }) 'wrong receipt SID refused'

$taskWrongSeedPath = Join-Path $taskFixtureRoot 'ownership-wrong-seed.json'
Write-TaskJsonCreateNew $taskWrongSeedPath $taskSyntheticReceipt
$taskOwnershipPath = $taskWrongSeedPath
Assert-TaskTest (Test-TaskThrows { Get-TaskOwnershipReceipt $taskCacheSeed ('f' * 64) $taskSyntheticProfileState $taskSyntheticToolHash }) 'wrong receipt seed binding refused'

$taskOwnershipPath = Join-Path $taskFixtureRoot 'ownership.json'
$taskMutatedCacheBytes = New-Object byte[] ($taskSyntheticCacheBytes.Length + 1)
[Array]::Copy($taskSyntheticCacheBytes, $taskMutatedCacheBytes, $taskSyntheticCacheBytes.Length)
$taskMutatedCacheBytes[$taskMutatedCacheBytes.Length - 1] = 32
[IO.File]::WriteAllBytes($taskSyntheticCachePath, $taskMutatedCacheBytes)
Assert-TaskTest (Test-TaskThrows { Assert-TaskOwnedCacheUnchanged $taskCacheSeed $taskReceipt }) 'changed owned cache refused'

$taskReparseResult = 'skipped'
$taskJunctionPath = Join-Path $taskFixtureRoot 'junction'
try {
    New-Item -Path $taskJunctionPath -ItemType Junction -Target $taskNestedDirectory -ErrorAction Stop | Out-Null
    $taskReparseResult = 'created'
    Assert-TaskTest (Test-TaskThrows { Assert-TaskPlainPath $taskJunctionPath }) 'junction fixture refused as reparse point'
    $taskReparseResult = 'rejected'
} catch {
    if ($taskReparseResult -eq 'created') { throw }
}

$taskSummaryPath = Join-Path $taskFixtureRoot 'qa-result.json'
Write-TaskJsonCreateNew $taskSummaryPath ([ordered]@{
    fixture_id = $taskQaRunId
    checks_passed = $taskPassed
    reparse_fixture = $taskReparseResult
    fixture_only = $true
})
Write-Output ('Initializer validation checks passed: ' + $taskPassed)
Write-Output ('Synthetic QA fixture: ' + $taskFixtureRoot)
