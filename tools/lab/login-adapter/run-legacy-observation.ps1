param(
    [Parameter(Mandatory=$true)][string]$RunDirectory,
    [switch]$Child,
    [switch]$FaultInvalidLocalToken,
    [switch]$FaultMixLogin,
    [string]$RequestSHA256,
    [string]$ScriptSHA256
)
# Explicit experimental IPC. No current-user game launch or service shutdown.
$ErrorActionPreference = 'Stop'
$systemPS = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
function Hash([string]$Path) { return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant() }
function Read-Json([string]$Path) { return [IO.File]::ReadAllText($Path,[Text.Encoding]::UTF8) | ConvertFrom-Json }
function Write-NewJson([string]$Path,$Value) {
    $bytes = [Text.UTF8Encoding]::new($false).GetBytes(($Value | ConvertTo-Json -Depth 30))
    $stream = [IO.File]::Open($Path,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::Read)
    try { $stream.Write($bytes,0,$bytes.Length); $stream.Flush($true) } finally { $stream.Dispose() }
}
function Quote([string]$Value) {
    if ($Value.Contains('"') -or $Value.EndsWith('\') -or $Value.Contains("`r") -or $Value.Contains("`n")) { throw 'Unsupported argument path.' }
    return '"' + $Value + '"'
}
$run = (Resolve-Path -LiteralPath $RunDirectory).Path
if ($run -notmatch '^D:\\ag-local\\qa\\h08-login-adapter-real-20261107\\[A-Za-z0-9-]+$') { throw 'Experimental run scope rejected.' }
$plan = Read-Json (Join-Path $run 'request-plan.json')
if ($plan.mode -cnotin @('legacy','legacy-shadow') -or $plan.isolationReady -ne $false -or $plan.currentUserGameAdmitted -ne $false) { throw 'Legacy test plan required.' }
if ($FaultInvalidLocalToken -and $FaultMixLogin) { throw 'Choose one explicit test fault.' }
$request = Join-Path $run 'request.bin'
if ((Hash $request) -cne $plan.requestSha256 -or (Hash $plan.brokerPath) -cne $plan.brokerSha256) { throw 'Experimental inputs changed.' }
$runtime = Read-Json (Join-Path $run 'selected-runtime.json')
if ((Hash $runtime.profilePath) -cne $runtime.profileSha256) { throw 'Profile pin changed.' }
$profile = Read-Json $runtime.profilePath
if ((Hash $profile.deployment_instance.path) -cne $profile.deployment_instance.sha256) { throw 'Deployment pin changed.' }
$layout = Read-Json $profile.deployment_instance.path
if ($layout.strategy -cne 'legacy-account' -or $layout.account_name -cne 'AGLocalLab') { throw 'Legacy account required.' }
$oldScript = Join-Path $layout.application_root 'tools\lab\start-client-initialization-login.ps1'
$oldPin = $profile.launch_files.PSObject.Properties['tools/lab/start-client-initialization-login.ps1'].Value
if ((Hash $oldScript) -cne $oldPin) { throw 'Approved helper changed.' }
$contextPath=Join-Path $run 'context.private.json'; $policyPath=Join-Path $run 'policy.json'
if ((Hash $contextPath) -cne $plan.contextSha256 -or (Hash $policyPath) -cne $plan.policySha256) { throw 'Test context or policy changed.' }
$context = Read-Json $contextPath
$policy = Read-Json $policyPath
$sdkTestDirectory = if ($plan.mode -ceq 'legacy-shadow') { Join-Path $context.privateLowBase 'yongshi\AetherGazer' } else { $context.sourceGameDir }
function Check-Owner {
    $owner = Read-Json (Join-Path $layout.control_root 'manual-service-current.json')
    if ($owner.status -cne 'running' -or -not $owner.private_identity_verified -or
        $owner.profile_sha256 -cne $runtime.profileSha256 -or $owner.instance -cne $plan.instanceId -or
        $owner.manifest_sha256 -cne $plan.manifestSha256) { throw 'Selected service identity changed.' }
}
function Snapshot-LabState {
    $files = @{}
    foreach ($name in @('ys_prefs.json','ys_mix_prefs.json','sys_config.ini')) {
        $file = Join-Path $context.sourceGameDir $name
        $files[$name] = if (Test-Path -LiteralPath $file -PathType Leaf) { Hash $file } else { $null }
    }
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Software\yongshi\AetherGazer',$false)
    $private = @(); $shared = @()
    if ($null -ne $key) {
        try {
            foreach ($name in @($key.GetValueNames() | Sort-Object)) {
                $logical = $name -creplace '_h[0-9]{1,10}$',''
                $data = [ordered]@{name=$name;kind=[string]$key.GetValueKind($name);value=$key.GetValue($name,$null,[Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)} | ConvertTo-Json -Depth 20 -Compress
                $sha = [Security.Cryptography.SHA256]::Create()
                try { $digest = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($data))).Replace('-','').ToLowerInvariant() }
                finally { $sha.Dispose(); $data=$null }
                if (@($policy.shared_playerprefs) -ccontains $logical) { $shared += $digest } else { $private += $digest }
            }
        } finally { $key.Dispose() }
    }
    return [ordered]@{files=$files;privateValueHashes=@($private);sharedValueHashes=@($shared);valuesExported=$false}
}
function Save-LabFile([string]$Path,[byte[]]$Bytes) {
    if ((Split-Path -Parent $Path) -cne $sdkTestDirectory -or (Split-Path -Leaf $Path) -notin @('ys_prefs.json','ys_mix_prefs.json','sys_config.ini')) { throw 'Not an owned SDK test file.' }
    if ((Test-Path -LiteralPath $Path) -and ((Get-Item -LiteralPath $Path).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'SDK file is a reparse point.' }
    $temporaryFile = Join-Path $sdkTestDirectory ('.aglocal-' + $plan.nonce + '-' + [guid]::NewGuid().ToString() + '.tmp')
    $file = [IO.File]::Open($temporaryFile,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try { $file.Write($Bytes,0,$Bytes.Length); $file.Flush($true) } finally { $file.Dispose() }
    # Windows PowerShell 5.1 coerces $null to an empty string for this overload.
    if (Test-Path -LiteralPath $Path) { [IO.File]::Replace($temporaryFile,$Path,[System.Management.Automation.Language.NullString]::Value) } else { [IO.File]::Move($temporaryFile,$Path) }
}
function Restore-FaultState {
    $after = Snapshot-LabState
    Write-NewJson (Join-Path $run 'lab-source-after-fault.json') $after
    foreach ($name in @('ys_prefs.json','ys_mix_prefs.json','sys_config.ini')) {
        $original = Join-Path (Join-Path $run 'source-sdk-backup') $name
        if (-not (Test-Path -LiteralPath $original)) { continue }
        $target = Join-Path $context.sourceGameDir $name
        $current = if (Test-Path -LiteralPath $target) { Hash $target } else { $null }
        if ($current -cne $after.files[$name]) { throw 'SDK source changed during restore check.' }
        Save-LabFile $target ([IO.File]::ReadAllBytes($original))
        if ((Hash $target) -cne (Hash $original)) { throw 'SDK test restore mismatch.' }
    }
    Write-NewJson (Join-Path $run 'lab-source-restored.json') (Snapshot-LabState)
}
Check-Owner
if ($Child) {
    $faultApplied=$false; $process=$null; $brokerCompleted=$false; $faultProxy=$null
    try {
        if ((Hash $request) -cne $RequestSHA256 -or (Hash $PSCommandPath) -cne $ScriptSHA256) { throw 'Parent input pins changed.' }
        $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
        if ($identity.User.Value -cne $context.expectedSid -or $identity.Name -ine ([Environment]::MachineName + '\AGLocalLab') -or
            [Environment]::GetFolderPath('UserProfile') -ine $layout.account_profile) { throw 'Actual legacy profile mismatch.' }
        $preview = & $systemPS -NoProfile -NonInteractive -EP Bypass -File $oldScript -Mode Preview -DeploymentPath $profile.deployment_instance.path -DeploymentSha256 $profile.deployment_instance.sha256
        if ($LASTEXITCODE -ne 0) { throw 'Approved preflight rejected.' }
        $preview | Set-Content -LiteralPath (Join-Path $run 'approved-preview.txt') -Encoding UTF8
        $previewResult = ($preview | Select-Object -Last 1) | ConvertFrom-Json
        if (-not $previewResult.plan_valid -or -not $previewResult.static_bindings_verified -or -not $previewResult.service_health_verified) { throw 'Approved preflight incomplete.' }
        Write-NewJson (Join-Path $run 'lab-source-before.json') (Snapshot-LabState)
        if ($plan.mode -ceq 'legacy-shadow') {
            $statePreparer=Join-Path $PSScriptRoot 'prepare-shadow-state.py'
            if ((Hash $statePreparer) -cne $plan.statePreparerSha256) { throw 'Shadow state preparer changed.' }
            & $profile.python.path -B -I -X utf8 $statePreparer --run $run
            if ($LASTEXITCODE -ne 0) { throw 'Fresh shadow state preparation failed.' }
        }
        $backup = Join-Path $run 'source-sdk-backup'
        New-Item -ItemType Directory -Path $backup | Out-Null
        foreach ($name in @('ys_prefs.json','ys_mix_prefs.json','sys_config.ini')) {
            $source = Join-Path $context.sourceGameDir $name
            if (Test-Path -LiteralPath $source -PathType Leaf) { Copy-Item -LiteralPath $source -Destination (Join-Path $backup $name) }
        }
        Check-Owner
        $route = Read-Json (Join-Path $layout.data_root 'sdk-initialization-login.json')
        if ($route.instance_id -cne $plan.instanceId -or $route.manifest_sha256 -cne $plan.manifestSha256) { throw 'Route binding changed.' }
        $proxyPort=$route.port
        if ($FaultMixLogin) {
            $faultProxy=Read-Json (Join-Path $run 'fault-proxy-ready.json')
            if (-not $faultProxy.testOnly -or $faultProxy.nonce -cne $plan.nonce -or $faultProxy.instanceId -cne $plan.instanceId -or
                $faultProxy.manifestSha256 -cne $plan.manifestSha256 -or $faultProxy.upstreamPort -ne $route.port -or
                (Hash (Join-Path $PSScriptRoot 'mix-fault-proxy.py')) -cne $faultProxy.scriptSha256 -or
                $faultProxy.port -lt 1024 -or $faultProxy.port -gt 65535) { throw 'Test fault proxy binding changed.' }
            $health=[Net.HttpWebRequest]::Create('http://127.0.0.1:'+$faultProxy.port+'/__fault/status')
            $health.Proxy=$null; $health.Timeout=3000
            $response=$health.GetResponse()
            try { $reader=[IO.StreamReader]::new($response.GetResponseStream()); try { $value=$reader.ReadToEnd() | ConvertFrom-Json } finally { $reader.Dispose() } } finally { $response.Dispose() }
            if ($value.nonce -cne $plan.nonce -or $value.instanceId -cne $plan.instanceId) { throw 'Test fault proxy health mismatch.' }
            $proxyPort=$faultProxy.port
            # SDK may clear these local files on rejection; restore only our Lab test cache after exit.
            $faultApplied=($plan.mode -ceq 'legacy')
        }
        if ($FaultInvalidLocalToken) {
            $seedPath = Join-Path $layout.data_root 'local-sdk-cache-seed.json'
            if ((Hash $seedPath) -cne $route.local_sdk_cache_seed_sha256) { throw 'Local seed pin changed.' }
            $seed = Read-Json $seedPath
            $cachePath = Join-Path $sdkTestDirectory 'ys_prefs.json'
            $cacheBeforeHash=Hash $cachePath
            $cache = Read-Json $cachePath
            $accounts = ConvertFrom-Json -InputObject $cache.YS_SDK_ACCOUNT
            if ($null -eq $accounts) { $accounts=@() }
            elseif ($accounts -isnot [System.Array]) { $accounts=@($accounts) }
            if ($cache.YS_SDK_TOKEN_KEY -cne $seed.sdk_token -or $accounts.Count -ne 1 -or
                $accounts[0].token -cne $seed.sdk_token -or $accounts[0].phone -cne $seed.phone) { throw 'Test requires the owned generated local SDK account.' }
            $invalid = ('0' * 32) + '.' + [string]$seed.sdk_user_id
            if ($invalid -ceq $seed.sdk_token) { throw 'Fault token unexpectedly equals original.' }
            $cache.YS_SDK_TOKEN_KEY=$invalid; $accounts[0].token=$invalid
            $cache.YS_SDK_ACCOUNT=ConvertTo-Json -InputObject ([object[]]$accounts) -Depth 10 -Compress
            $bytes=[Text.UTF8Encoding]::new($false).GetBytes(($cache | ConvertTo-Json -Depth 15 -Compress))
            Save-LabFile $cachePath $bytes; $faultApplied=($plan.mode -ceq 'legacy')
            Write-NewJson (Join-Path $run 'fault-applied.json') ([ordered]@{kind='invalid-generated-local-token';ownedSeedVerified=$true;beforeSha256=$cacheBeforeHash;faultSha256=(Hash $cachePath);tokenExported=$false;sourceTouched=($plan.mode -ceq 'legacy')})
        }
        $start = New-Object Diagnostics.ProcessStartInfo
        $start.FileName = $plan.brokerPath
        $start.Arguments = Quote $request
        $start.WorkingDirectory = $run
        $start.UseShellExecute = $false
        $start.CreateNoWindow = $true
        $start.RedirectStandardOutput = $true
        $start.RedirectStandardError = $true
        foreach ($name in @('http_proxy','https_proxy','all_proxy')) { $start.EnvironmentVariables[$name] = 'http://127.0.0.1:' + $proxyPort }
        $start.EnvironmentVariables['no_proxy'] = ''
        $process = New-Object Diagnostics.Process
        $process.StartInfo = $start
        if (-not $process.Start()) { throw 'Broker start failed.' }
        $outTask = $process.StandardOutput.ReadToEndAsync()
        $errTask = $process.StandardError.ReadToEndAsync()
        $process.WaitForExit()
        $brokerCompleted=$true
        $code = [int]$process.ExitCode
        $outTask.GetAwaiter().GetResult() | Set-Content -LiteralPath (Join-Path $run 'broker-stdout.jsonl') -Encoding UTF8
        $errTask.GetAwaiter().GetResult() | Set-Content -LiteralPath (Join-Path $run 'broker-stderr.txt') -Encoding UTF8
        $process.Dispose()
        Write-NewJson (Join-Path $run 'lab-source-after.json') (Snapshot-LabState)
        if ($faultApplied) { Restore-FaultState; $faultApplied=$false }
        Write-NewJson (Join-Path $run 'helper-status.json') ([ordered]@{format_version=1;nonce=$plan.nonce;broker_exit_code=$code;isolationReady=$false})
        exit $code
    } catch {
        if ($null -ne $process -and -not $brokerCompleted) { try { $process.WaitForExit(); $brokerCompleted=$true } catch { } }
        $originalFailure = $_
        if ($faultApplied -and ($null -eq $process -or $brokerCompleted)) {
            try { Restore-FaultState; $faultApplied=$false }
            catch { Write-NewJson (Join-Path $run 'fault-restore-failure.json') ([ordered]@{errorType=$_.Exception.GetType().FullName;message=$_.Exception.Message}) }
        }
        Write-NewJson (Join-Path $run 'helper-failure.json') ([ordered]@{errorType=$originalFailure.Exception.GetType().FullName;message=$originalFailure.Exception.Message;faultMayRemain=$faultApplied;isolationReady=$false})
        exit 1
    } finally {
        if ($null -ne $faultProxy -and ($null -eq $process -or $brokerCompleted)) {
            try {
                $stop=[Net.HttpWebRequest]::Create('http://127.0.0.1:'+$faultProxy.port+'/__fault/stop/'+$plan.nonce)
                $stop.Method='POST'; $stop.ContentLength=0; $stop.Proxy=$null; $stop.Timeout=3000
                $reply=$stop.GetResponse(); $reply.Dispose()
            } catch { Write-NewJson (Join-Path $run 'fault-proxy-stop-failure.json') ([ordered]@{stopped=$false;message=$_.Exception.Message}) }
        }
    }
}
# Reuse only the hash-bound cached credential reader, not the launch script body.
$tokens=$null; $errors=$null
$ast = [Management.Automation.Language.Parser]::ParseFile($oldScript,[ref]$tokens,[ref]$errors)
if ($errors.Count) { throw 'Approved helper parse failed.' }
$function = @($ast.FindAll({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Initialize-TaskDesktopCredentialApi'},$true))
if ($function.Count -ne 1) { throw 'Credential reader definition ambiguous.' }
. ([scriptblock]::Create($function[0].Extent.Text))
Initialize-TaskDesktopCredentialApi
$credential = [AGLocalDesktopCredentialApi]::ReadStored()
if ($null -eq $credential) { throw 'Existing AGLocalLab credential is not available; use approved manager setup.' }
try {
    if ($credential.UserName -cne 'AGLocalLab' -or $credential.Domain -ine [Environment]::MachineName) { throw 'Cached account mismatch.' }
    $temporary = Join-Path $run 'temp'
    New-Item -ItemType Directory -Path $temporary | Out-Null
    $start = New-Object Diagnostics.ProcessStartInfo
    $start.FileName = $systemPS
    $start.Arguments = '-NoProfile -NonInteractive -EP Bypass -File ' + (Quote $PSCommandPath) + ' -Child -RunDirectory ' + (Quote $run) + ' -RequestSHA256 ' + $plan.requestSha256 + ' -ScriptSHA256 ' + (Hash $PSCommandPath)
    if ($FaultInvalidLocalToken) { $start.Arguments += ' -FaultInvalidLocalToken' }
    if ($FaultMixLogin) { $start.Arguments += ' -FaultMixLogin' }
    $start.UseShellExecute=$false; $start.LoadUserProfile=$true; $start.CreateNoWindow=$true
    $start.WindowStyle=[Diagnostics.ProcessWindowStyle]::Hidden
    $start.Domain=$credential.Domain; $start.UserName=$credential.UserName; $start.Password=$credential.Password
    $start.WorkingDirectory=$run; $start.RedirectStandardOutput=$true; $start.RedirectStandardError=$true
    $start.EnvironmentVariables['USERPROFILE']=$layout.account_profile
    $start.EnvironmentVariables['APPDATA']=Join-Path $layout.account_profile 'AppData\Roaming'
    $start.EnvironmentVariables['LOCALAPPDATA']=Join-Path $layout.account_profile 'AppData\Local'
    $start.EnvironmentVariables['TEMP']=$temporary; $start.EnvironmentVariables['TMP']=$temporary
    $process=New-Object Diagnostics.Process; $process.StartInfo=$start
    if (-not $process.Start()) { throw 'Legacy helper did not start.' }
    $outTask=$process.StandardOutput.ReadToEndAsync(); $errTask=$process.StandardError.ReadToEndAsync()
    $credential.Password.Dispose(); $credential=$null
    Write-Output 'Legacy observation helper started; waiting for normal client exit.'
    $process.WaitForExit(); $code=[int]$process.ExitCode
    $outTask.GetAwaiter().GetResult() | Set-Content -LiteralPath (Join-Path $run 'helper-stdout.txt') -Encoding UTF8
    $errTask.GetAwaiter().GetResult() | Set-Content -LiteralPath (Join-Path $run 'helper-stderr.txt') -Encoding UTF8
    $process.Dispose()
    Write-NewJson (Join-Path $run 'parent-exit.json') ([ordered]@{helper_exit_code=$code;nonce=$plan.nonce;isolationReady=$false})
    exit $code
} finally { if ($null -ne $credential) { $credential.Password.Dispose() } }
