[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('Preview', 'Install', 'Verify')]
    [string]$Mode,
    [Parameter(Mandatory = $true)]
    [string]$RunDirectory
)

$ErrorActionPreference = 'Stop'
$script:CurrentStage = 'startup'
$script:CurrentThumbprint = $null
$script:InstallLogPath = $null
$script:InstallReceiptPath = $null
$script:InstallReceiptCreated = $false
$script:InstallReceipt = $null
$script:InstallRecords = @()
$script:ValidatedInput = $null
$script:OutputValue = $null
$script:ExitCode = 0

function Get-Sha256Bytes {
    param([byte[]]$Bytes)
    $taskHash = [Security.Cryptography.SHA256]::Create()
    try {
        return ([BitConverter]::ToString($taskHash.ComputeHash($Bytes))).Replace('-', '').ToLowerInvariant()
    } finally {
        $taskHash.Dispose()
    }
}

function Get-Sha256File {
    param([string]$Path)
    $taskStream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    $taskHash = [Security.Cryptography.SHA256]::Create()
    try {
        return ([BitConverter]::ToString($taskHash.ComputeHash($taskStream))).Replace('-', '').ToLowerInvariant()
    } finally {
        $taskHash.Dispose()
        $taskStream.Dispose()
    }
}

function Test-Sha256Text {
    param([object]$Value)
    return ($Value -is [string] -and $Value -cmatch '\A[0-9a-f]{64}\z')
}

function Get-RequiredProperty {
    param([object]$Object, [string]$Name)
    if ($null -eq $Object -or $null -eq $Object.PSObject.Properties[$Name]) {
        throw 'required-property-missing'
    }
    return $Object.PSObject.Properties[$Name].Value
}

function Get-PlainExistingPath {
    param([object]$Value, [ValidateSet('File', 'Directory')][string]$Kind)
    if ($Value -isnot [string] -or [string]::IsNullOrWhiteSpace($Value) -or
        -not [IO.Path]::IsPathRooted($Value) -or $Value.IndexOf([char]0) -ge 0) {
        throw 'path-invalid'
    }
    $taskFull = [IO.Path]::GetFullPath($Value)
    if (-not [string]::Equals($taskFull, $Value, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'path-not-canonical'
    }
    $taskItem = Get-Item -LiteralPath $taskFull -Force
    if ($Kind -eq 'File' -and $taskItem -isnot [IO.FileInfo]) { throw 'path-kind' }
    if ($Kind -eq 'Directory' -and $taskItem -isnot [IO.DirectoryInfo]) { throw 'path-kind' }
    $taskParent = $taskItem
    while ($null -ne $taskParent) {
        if (($taskParent.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw 'reparse-path'
        }
        if ($taskParent -is [IO.FileInfo]) { $taskParent = $taskParent.Directory }
        else { $taskParent = $taskParent.Parent }
    }
    return $taskFull
}

function Test-PathWithin {
    param([string]$Path, [string]$Root)
    $taskRoot = $Root.TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
    if ([string]::Equals($Path, $taskRoot, [StringComparison]::OrdinalIgnoreCase)) { return $true }
    $taskPrefix = $taskRoot + [IO.Path]::DirectorySeparatorChar
    return $Path.StartsWith($taskPrefix, [StringComparison]::OrdinalIgnoreCase)
}

function Assert-RunDirectory {
    param([string]$Path)
    $taskQaRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..\qa\h08-login-adapter-real-20261107'))
    $taskRun = Get-PlainExistingPath $Path 'Directory'
    $taskParent = [IO.Path]::GetDirectoryName($taskRun)
    $taskName = [IO.Path]::GetFileName($taskRun)
    if (-not [string]::Equals($taskParent, $taskQaRoot, [StringComparison]::OrdinalIgnoreCase) -or
        $taskName -cnotmatch '\A[A-Za-z0-9][A-Za-z0-9-]{0,95}\z') {
        throw 'run-directory-scope'
    }
    return $taskRun
}

function Read-JsonFile {
    param([string]$Path, [int]$MaximumBytes)
    $taskInfo = Get-Item -LiteralPath $Path -Force
    if ($taskInfo.Length -lt 1 -or $taskInfo.Length -gt $MaximumBytes) { throw 'json-size' }
    $taskBytes = [IO.File]::ReadAllBytes($Path)
    $taskText = [Text.Encoding]::UTF8.GetString($taskBytes)
    if ($taskText.Length -gt 0 -and $taskText[0] -eq [char]0xFEFF) {
        $taskText = $taskText.Substring(1)
    }
    try {
        return ConvertFrom-Json -InputObject $taskText -ErrorAction Stop
    } catch {
        throw 'json-invalid'
    }
}

function Read-PinnedPublicCertificate {
    param(
        [string]$Name,
        [byte[]]$PemBytes,
        [string]$ExpectedPemSha256,
        [string]$ExpectedThumbprint,
        [string]$ExpectedDerSha256
    )
    if (-not (Test-Sha256Text $ExpectedPemSha256) -or
        (Get-Sha256Bytes $PemBytes) -cne $ExpectedPemSha256) {
        throw 'certificate-pem-pin'
    }
    $taskText = [Text.Encoding]::UTF8.GetString($PemBytes)
    if ($taskText.Length -gt 0 -and $taskText[0] -eq [char]0xFEFF) {
        $taskText = $taskText.Substring(1)
    }
    if ($taskText -match '-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|-----BEGIN ENCRYPTED PRIVATE KEY-----') {
        throw 'private-key-pem-refused'
    }
    $taskMatch = [regex]::Match(
        $taskText,
        '\A\s*-----BEGIN CERTIFICATE-----\s*([A-Za-z0-9+/=\r\n]+)\s*-----END CERTIFICATE-----\s*\z',
        [Text.RegularExpressions.RegexOptions]::CultureInvariant
    )
    if (-not $taskMatch.Success) { throw 'certificate-pem-format' }
    $taskBase64 = [regex]::Replace($taskMatch.Groups[1].Value, '\s', '')
    try {
        $taskDer = [Convert]::FromBase64String($taskBase64)
    } catch {
        throw 'certificate-pem-base64'
    }
    if ($taskDer.Length -lt 64 -or -not (Test-Sha256Text $ExpectedDerSha256) -or
        (Get-Sha256Bytes $taskDer) -cne $ExpectedDerSha256) {
        throw 'certificate-der-pin'
    }
    $taskCertificate = $null
    try {
        $taskCertificate = [Security.Cryptography.X509Certificates.X509Certificate2]::new($taskDer)
        if ($taskCertificate.HasPrivateKey) { throw 'certificate-private-key-refused' }
        $taskThumbprint = $taskCertificate.Thumbprint.ToUpperInvariant()
        if ($ExpectedThumbprint -notmatch '\A[0-9A-Fa-f]{40}\z' -or
            $taskThumbprint -cne $ExpectedThumbprint.ToUpperInvariant()) {
            throw 'certificate-thumbprint-pin'
        }
        $taskConstraints = @($taskCertificate.Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.19' })
        if ($taskConstraints.Count -ne 1 -or -not $taskConstraints[0].Critical) {
            throw 'certificate-basic-constraints'
        }
        $taskBasic = [Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new()
        $taskBasic.CopyFrom($taskConstraints[0])
        if ($taskBasic.CertificateAuthority) { throw 'certificate-not-leaf' }
        $taskEkuExtensions = @($taskCertificate.Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.37' })
        if ($taskEkuExtensions.Count -ne 1) { throw 'certificate-eku' }
        $taskEku = [Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension]::new()
        $taskEku.CopyFrom($taskEkuExtensions[0])
        $taskServerAuth = @($taskEku.EnhancedKeyUsages | Where-Object { $_.Value -eq '1.3.6.1.5.5.7.3.1' })
        if ($taskServerAuth.Count -ne 1) { throw 'certificate-server-auth' }
        $taskNow = [DateTime]::UtcNow
        if ($taskNow -lt $taskCertificate.NotBefore.ToUniversalTime() -or
            $taskNow -ge $taskCertificate.NotAfter.ToUniversalTime()) {
            throw 'certificate-not-currently-valid'
        }
        return [pscustomobject]@{
            Name = $Name
            Thumbprint = $taskThumbprint
            PemSha256 = (Get-Sha256Bytes $PemBytes)
            DerSha256 = (Get-Sha256Bytes $taskCertificate.RawData)
            Certificate = $taskCertificate
        }
    } catch {
        if ($null -ne $taskCertificate) { $taskCertificate.Dispose() }
        throw
    }
}

function Get-CurrentUserRootMatch {
    param([object]$PinnedCertificate)
    $taskStore = [Security.Cryptography.X509Certificates.X509Store]::new(
        'Root',
        [Security.Cryptography.X509Certificates.StoreLocation]::CurrentUser
    )
    $taskCount = 0
    $taskDerMatch = $false
    $taskCertificates = $null
    try {
        $taskStore.Open([Security.Cryptography.X509Certificates.OpenFlags]::ReadOnly)
        $taskCertificates = $taskStore.Certificates
        foreach ($taskExisting in $taskCertificates) {
            if ([string]::Equals($taskExisting.Thumbprint, $PinnedCertificate.Thumbprint, [StringComparison]::OrdinalIgnoreCase)) {
                $taskCount++
                if ((Get-Sha256Bytes $taskExisting.RawData) -ceq $PinnedCertificate.DerSha256) {
                    $taskDerMatch = $true
                }
            }
        }
    } finally {
        if ($null -ne $taskCertificates) {
            foreach ($taskExisting in $taskCertificates) { $taskExisting.Dispose() }
        }
        $taskStore.Close()
    }
    return [pscustomobject]@{
        Count = $taskCount
        ThumbprintPresent = ($taskCount -gt 0)
        DerSha256Match = ($taskCount -eq 1 -and $taskDerMatch)
        Match = ($taskCount -eq 1 -and $taskDerMatch)
    }
}

function New-JsonFile {
    param([string]$Path, [object]$Value, [switch]$CreateNew)
    $taskJson = ConvertTo-Json -InputObject $Value -Depth 10
    $taskBytes = [Text.UTF8Encoding]::new($false).GetBytes($taskJson + [Environment]::NewLine)
    $taskMode = if ($CreateNew) { [IO.FileMode]::CreateNew } else { [IO.FileMode]::Open }
    $taskStream = [IO.File]::Open($Path, $taskMode, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try {
        if (-not $CreateNew) { $taskStream.SetLength(0) }
        $taskStream.Write($taskBytes, 0, $taskBytes.Length)
        $taskStream.Flush($true)
    } finally {
        $taskStream.Dispose()
    }
}

function Initialize-InstallLog {
    param([string]$Run)
    $script:InstallLogPath = Join-Path $Run 'current-user-trust-install.log'
    $taskStream = [IO.File]::Open(
        $script:InstallLogPath,
        [IO.FileMode]::CreateNew,
        [IO.FileAccess]::Write,
        [IO.FileShare]::Read
    )
    $taskStream.Dispose()
}

function Write-InstallLog {
    param([string]$Event, [string]$Thumbprint, [string]$Outcome)
    if ([string]::IsNullOrWhiteSpace($script:InstallLogPath)) { return }
    $taskRow = [ordered]@{
        utc = [DateTime]::UtcNow.ToString('o')
        event = $Event
        thumbprint = $Thumbprint
        outcome = $Outcome
    }
    $taskBytes = [Text.UTF8Encoding]::new($false).GetBytes(
        (ConvertTo-Json -InputObject $taskRow -Compress) + [Environment]::NewLine
    )
    $taskStream = [IO.File]::Open(
        $script:InstallLogPath,
        [IO.FileMode]::Open,
        [IO.FileAccess]::Write,
        [IO.FileShare]::Read
    )
    try {
        $taskStream.Seek(0, [IO.SeekOrigin]::End) | Out-Null
        $taskStream.Write($taskBytes, 0, $taskBytes.Length)
        $taskStream.Flush($true)
    } finally {
        $taskStream.Dispose()
    }
}

function Write-InstallReceipt {
    param([switch]$CreateNew)
    if ($null -eq $script:InstallReceipt) { return }
    $script:InstallReceipt.updatedUtc = [DateTime]::UtcNow.ToString('o')
    if ($CreateNew) {
        New-JsonFile -Path $script:InstallReceiptPath -Value $script:InstallReceipt -CreateNew
        $script:InstallReceiptCreated = $true
    } else {
        New-JsonFile -Path $script:InstallReceiptPath -Value $script:InstallReceipt
    }
}

function Get-ValidatedInputs {
    param([string]$Run)
    $script:CurrentStage = 'request-plan'
    $taskPlanPath = Join-Path $Run 'request-plan.json'
    $taskContextPath = Join-Path $Run 'context.private.json'
    $taskRuntimePath = Join-Path $Run 'selected-runtime.json'
    $taskPlan = Read-JsonFile $taskPlanPath 65536
    if ($taskPlan.version -ne 1 -or $taskPlan.mode -cne 'current-user' -or
        $taskPlan.isolationReady -ne $false -or $taskPlan.currentUserGameAdmitted -ne $true -or
        $taskPlan.nonce -cnotmatch '\A[0-9a-f]{32}\z' -or
        $taskPlan.instanceId -cnotmatch '\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
        -not (Test-Sha256Text $taskPlan.manifestSha256) -or
        -not (Test-Sha256Text $taskPlan.requestSha256) -or
        -not (Test-Sha256Text $taskPlan.contextSha256) -or
        -not (Test-Sha256Text $taskPlan.brokerSha256)) {
        throw 'request-plan-invalid'
    }
    $script:CurrentStage = 'request-and-broker-pins'
    $taskRequestPath = Get-PlainExistingPath (Join-Path $Run 'request.bin') 'File'
    if ((Get-Sha256File $taskRequestPath) -cne $taskPlan.requestSha256) { throw 'request-hash-mismatch' }
    $taskBrokerPath = Get-PlainExistingPath $taskPlan.brokerPath 'File'
    if ((Get-Sha256File $taskBrokerPath) -cne $taskPlan.brokerSha256) { throw 'broker-hash-mismatch' }
    $script:CurrentStage = 'lab-admission-binding'
    if (-not (Test-Sha256Text $taskPlan.labAdmissionSha256)) { throw 'lab-admission-plan-hash-invalid' }
    $taskBuildDirectory = Get-PlainExistingPath ([IO.Path]::GetDirectoryName($taskBrokerPath)) 'Directory'
    $taskBuildResultPath = Get-PlainExistingPath (Join-Path $taskBuildDirectory 'build-result.json') 'File'
    $taskLabAdmissionPath = Get-PlainExistingPath (Join-Path $taskBuildDirectory 'lab-admission.json') 'File'
    $taskBuildResult = Read-JsonFile $taskBuildResultPath 32768
    $taskBuildBrokerPin = $taskBuildResult.files.PSObject.Properties['broker.exe']
    if ($null -eq $taskBuildBrokerPin -or $taskBuildBrokerPin.Value -cne $taskPlan.brokerSha256 -or
        $taskBuildResult.labAdmissionSha256 -isnot [string] -or
        $taskBuildResult.labAdmissionSha256 -cne $taskPlan.labAdmissionSha256 -or
        (Get-Sha256File $taskLabAdmissionPath) -cne $taskPlan.labAdmissionSha256) {
        throw 'lab-admission-binding-mismatch'
    }

    $script:CurrentStage = 'context-binding'
    $taskContextPath = Get-PlainExistingPath $taskContextPath 'File'
    if ((Get-Sha256File $taskContextPath) -cne $taskPlan.contextSha256) { throw 'context-hash-mismatch' }
    $taskContext = Read-JsonFile $taskContextPath 32768
    $script:CurrentStage = 'current-user-sid'
    $taskIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($null -eq $taskIdentity.User -or $taskContext.expectedSid -isnot [string] -or
        $taskContext.expectedSid -cne $taskIdentity.User.Value) {
        throw 'current-user-sid-mismatch'
    }

    $script:CurrentStage = 'selected-runtime-binding'
    $taskRuntimePath = Get-PlainExistingPath $taskRuntimePath 'File'
    $taskRuntime = Read-JsonFile $taskRuntimePath 32768
    $taskProfilePath = Get-PlainExistingPath $taskRuntime.profilePath 'File'
    if (-not (Test-Sha256Text $taskRuntime.profileSha256) -or
        (Get-Sha256File $taskProfilePath) -cne $taskRuntime.profileSha256) {
        throw 'profile-hash-mismatch'
    }
    $script:CurrentStage = 'profile-contract-and-hash'
    $taskProfile = Read-JsonFile $taskProfilePath 1048576
    if ($taskProfile.format_version -ne 2 -or
        $null -eq $taskProfile.deployment_instance -or
        $null -eq $taskProfile.approved_manifest) {
        throw 'profile-contract-invalid'
    }

    $script:CurrentStage = 'deployment-binding'
    $taskDeploymentPath = Get-PlainExistingPath $taskProfile.deployment_instance.path 'File'
    if (-not (Test-Sha256Text $taskProfile.deployment_instance.sha256) -or
        (Get-Sha256File $taskDeploymentPath) -cne $taskProfile.deployment_instance.sha256) {
        throw 'deployment-hash-mismatch'
    }
    $taskDeployment = Read-JsonFile $taskDeploymentPath 32768
    $taskControlRoot = Get-PlainExistingPath $taskDeployment.control_root 'Directory'
    $taskDataRoot = Get-PlainExistingPath $taskDeployment.data_root 'Directory'
    $taskRuntimeRoot = Get-PlainExistingPath $taskDeployment.runtime_root 'Directory'
    $taskReferenceRoot = Get-PlainExistingPath $taskDeployment.reference_root 'Directory'
    $taskProfileDataRoot = Get-PlainExistingPath $taskProfile.data_root 'Directory'
    $taskPythonPath = Get-PlainExistingPath $taskProfile.python.path 'File'
    if (-not [string]::Equals($taskDataRoot, $taskProfileDataRoot, [StringComparison]::OrdinalIgnoreCase) -or
        -not (Test-PathWithin $taskProfilePath $taskControlRoot) -or
        -not (Test-PathWithin $taskDeploymentPath $taskControlRoot) -or
        -not (Test-PathWithin $taskPythonPath $taskRuntimeRoot)) {
        throw 'deployment-profile-path-mismatch'
    }

    $script:CurrentStage = 'approved-manifest-binding'
    $taskApprovedPath = Get-PlainExistingPath $taskProfile.approved_manifest.path 'File'
    if (-not (Test-Sha256Text $taskProfile.approved_manifest.sha256) -or
        (Get-Sha256File $taskApprovedPath) -cne $taskProfile.approved_manifest.sha256 -or
        -not (Test-PathWithin $taskApprovedPath $taskControlRoot)) {
        throw 'approved-manifest-hash-mismatch'
    }
    $taskManifest = Read-JsonFile $taskApprovedPath 16777216
    if ($null -eq $taskManifest.artifacts) { throw 'approved-manifest-artifacts-invalid' }

    $script:CurrentStage = 'deployed-client-plan'
    $taskDataPlanPath = Get-PlainExistingPath (Join-Path $taskDataRoot 'sdk-initialization-login.json') 'File'
    $taskDataPlan = Read-JsonFile $taskDataPlanPath 32768
    if ($taskDataPlan.instance_id -cne $taskPlan.instanceId -or
        $taskDataPlan.manifest_sha256 -cne $taskPlan.manifestSha256) {
        throw 'deployed-plan-identity-mismatch'
    }

    $taskCertificates = @()
    $taskSpecifications = @(
        [pscustomobject]@{
            Name = 'base'
            ArtifactRole = 'base_tls_certificate_pem'
            PlanThumbprint = $taskDataPlan.certificate_thumbprint
            PlanDerSha256 = $taskDataPlan.certificate_der_sha256
        },
        [pscustomobject]@{
            Name = 'open'
            ArtifactRole = 'open_tls_certificate_pem'
            PlanThumbprint = $taskDataPlan.open_certificate_thumbprint
            PlanDerSha256 = $taskDataPlan.open_certificate_der_sha256
        }
    )
    foreach ($taskSpec in $taskSpecifications) {
        $script:CurrentStage = 'certificate-' + $taskSpec.Name
        $script:CurrentThumbprint = $taskSpec.PlanThumbprint
        $taskArtifactProperty = $taskManifest.artifacts.PSObject.Properties[$taskSpec.ArtifactRole]
        if ($null -eq $taskArtifactProperty -or $null -eq $taskArtifactProperty.Value) {
            throw 'certificate-artifact-missing'
        }
        $taskArtifact = $taskArtifactProperty.Value
        $taskArtifactPath = Get-PlainExistingPath $taskArtifact.path 'File'
        if (-not (Test-PathWithin $taskArtifactPath $taskReferenceRoot)) {
            throw 'certificate-path-outside-reference-root'
        }
        $taskPemBytes = [IO.File]::ReadAllBytes($taskArtifactPath)
        $taskPinned = Read-PinnedPublicCertificate -Name $taskSpec.Name -PemBytes $taskPemBytes -ExpectedPemSha256 $taskArtifact.sha256 -ExpectedThumbprint $taskSpec.PlanThumbprint -ExpectedDerSha256 $taskSpec.PlanDerSha256
        $taskCertificates += $taskPinned
    }

    return [pscustomobject]@{
        ActualSid = $taskIdentity.User.Value
        Nonce = $taskPlan.nonce
        InstanceId = $taskPlan.instanceId
        ManifestSha256 = $taskPlan.manifestSha256
        ContextSha256 = $taskPlan.contextSha256
        ProfileSha256 = $taskRuntime.profileSha256
        ApprovedManifestSha256 = $taskProfile.approved_manifest.sha256
        DeploymentSha256 = $taskProfile.deployment_instance.sha256
        Certificates = $taskCertificates
    }
}

function Get-TrustSummary {
    param([object]$Inputs, [object[]]$States, [string]$SummaryMode)
    $taskRows = @()
    for ($taskIndex = 0; $taskIndex -lt $Inputs.Certificates.Count; $taskIndex++) {
        $taskCertificate = $Inputs.Certificates[$taskIndex]
        $taskState = $States[$taskIndex]
        $taskRows += [pscustomobject]@{
            name = $taskCertificate.Name
            thumbprint = $taskCertificate.Thumbprint
            pemSha256 = $taskCertificate.PemSha256
            derSha256 = $taskCertificate.DerSha256
            thumbprintPresent = $taskState.ThumbprintPresent
            derSha256Match = $taskState.DerSha256Match
            match = $taskState.Match
            duplicateCount = $taskState.Count
        }
    }
    return [pscustomobject]@{
        mode = $SummaryMode
        verified = (@($States | Where-Object { -not $_.Match }).Count -eq 0)
        actualSid = $Inputs.ActualSid
        nonce = $Inputs.Nonce
        instanceId = $Inputs.InstanceId
        manifestSha256 = $Inputs.ManifestSha256
        contextSha256 = $Inputs.ContextSha256
        profileSha256 = $Inputs.ProfileSha256
        approvedManifestSha256 = $Inputs.ApprovedManifestSha256
        deploymentSha256 = $Inputs.DeploymentSha256
        certificates = $taskRows
    }
}

function New-InstallRecords {
    param([object]$Inputs, [object[]]$States)
    $taskRows = @()
    for ($taskIndex = 0; $taskIndex -lt $Inputs.Certificates.Count; $taskIndex++) {
        $taskCertificate = $Inputs.Certificates[$taskIndex]
        $taskState = $States[$taskIndex]
        if ($taskState.Count -gt 1 -or ($taskState.ThumbprintPresent -and -not $taskState.Match)) {
            throw 'existing-certificate-mismatch'
        }
        $taskRows += [pscustomobject]@{
            name = $taskCertificate.Name
            thumbprint = $taskCertificate.Thumbprint
            pemSha256 = $taskCertificate.PemSha256
            derSha256 = $taskCertificate.DerSha256
            beforeMatch = $taskState.Match
            afterMatch = $null
            createdByThisRun = $false
            creationAttempted = $false
            creationOutcomeUnknown = $false
            duplicateCountAfter = $null
        }
    }
    return $taskRows
}

function Invoke-Install {
    param([string]$Run, [object]$Inputs, [object[]]$BeforeStates)
    $script:InstallReceiptPath = Join-Path $Run 'current-user-trust.json'
    $script:InstallRecords = New-InstallRecords $Inputs $BeforeStates
    $script:InstallReceipt = [ordered]@{
        formatVersion = 1
        mode = 'Install'
        status = 'installing'
        verified = $false
        mutationPossible = $false
        actualSid = $Inputs.ActualSid
        nonce = $Inputs.Nonce
        instanceId = $Inputs.InstanceId
        manifestSha256 = $Inputs.ManifestSha256
        contextSha256 = $Inputs.ContextSha256
        profileSha256 = $Inputs.ProfileSha256
        approvedManifestSha256 = $Inputs.ApprovedManifestSha256
        deploymentSha256 = $Inputs.DeploymentSha256
        certificates = $script:InstallRecords
        createdUtc = [DateTime]::UtcNow.ToString('o')
        updatedUtc = $null
    }
    Write-InstallReceipt -CreateNew
    Write-InstallLog 'preflight-complete' '' 'ok'

    for ($taskIndex = 0; $taskIndex -lt $Inputs.Certificates.Count; $taskIndex++) {
        $taskCertificate = $Inputs.Certificates[$taskIndex]
        $taskRecord = $script:InstallRecords[$taskIndex]
        $script:CurrentThumbprint = $taskCertificate.Thumbprint
        $script:CurrentStage = 'install-check'
        $taskCurrent = Get-CurrentUserRootMatch $taskCertificate
        if ($taskCurrent.Count -gt 1 -or ($taskCurrent.ThumbprintPresent -and -not $taskCurrent.Match)) {
            throw 'existing-certificate-mismatch'
        }
        if ($taskCurrent.Match) {
            $taskRecord.afterMatch = $true
            $taskRecord.duplicateCountAfter = $taskCurrent.Count
            Write-InstallLog 'already-present' $taskCertificate.Thumbprint 'exact-match'
            Write-InstallReceipt
            continue
        }

        $taskRecord.creationAttempted = $true
        $script:InstallReceipt.mutationPossible = $true
        Write-InstallReceipt
        Write-InstallLog 'add-started' $taskCertificate.Thumbprint 'pending'
        $script:CurrentStage = 'store-add'
        $taskStore = [Security.Cryptography.X509Certificates.X509Store]::new(
            'Root',
            [Security.Cryptography.X509Certificates.StoreLocation]::CurrentUser
        )
        try {
            $taskStore.Open([Security.Cryptography.X509Certificates.OpenFlags]::ReadWrite)
            $taskStore.Add($taskCertificate.Certificate)
            $taskRecord.createdByThisRun = $true
            $taskRecord.creationOutcomeUnknown = $false
            Write-InstallLog 'add-returned' $taskCertificate.Thumbprint 'success'
        } catch {
            $taskRecord.creationOutcomeUnknown = $true
            Write-InstallLog 'add-threw' $taskCertificate.Thumbprint 'review-store-state'
            throw 'store-add-failed'
        } finally {
            $taskStore.Close()
        }

        $script:CurrentStage = 'verify-added-certificate'
        $taskAfter = Get-CurrentUserRootMatch $taskCertificate
        $taskRecord.afterMatch = $taskAfter.Match
        $taskRecord.duplicateCountAfter = $taskAfter.Count
        Write-InstallReceipt
        Write-InstallLog 'post-add-check' $taskCertificate.Thumbprint ([string]$taskAfter.Match)
        if (-not $taskAfter.Match) { throw 'post-add-verification-failed' }
    }

    $script:InstallReceipt.status = 'installed'
    $script:InstallReceipt.verified = $true
    $script:InstallReceipt.mutationPossible = @($script:InstallRecords | Where-Object { $_.creationAttempted }).Count -gt 0
    Write-InstallReceipt
    Write-InstallLog 'complete' '' 'verified'
    return [pscustomobject]@{
        mode = 'Install'
        verified = $true
        actualSid = $Inputs.ActualSid
        nonce = $Inputs.Nonce
        instanceId = $Inputs.InstanceId
        manifestSha256 = $Inputs.ManifestSha256
        receipt = 'current-user-trust.json'
    }
}

function Update-InstallFailureReceipt {
    param([string]$FailureStage)
    if (-not $script:InstallReceiptCreated -or $null -eq $script:InstallReceipt) { return }
    for ($taskIndex = 0; $taskIndex -lt $script:InstallRecords.Count; $taskIndex++) {
        $taskRecord = $script:InstallRecords[$taskIndex]
        if ($taskRecord.creationAttempted -and $null -eq $taskRecord.afterMatch) {
            $taskCertificate = $script:ValidatedInput.Certificates[$taskIndex]
            try {
                $taskState = Get-CurrentUserRootMatch $taskCertificate
                $taskRecord.afterMatch = $taskState.Match
                $taskRecord.duplicateCountAfter = $taskState.Count
            } catch {}
        }
    }
    $taskAnyAttempt = @($script:InstallRecords | Where-Object { $_.creationAttempted }).Count -gt 0
    $taskConfirmed = @($script:InstallRecords | Where-Object { $_.createdByThisRun }).Count -gt 0
    if ($taskAnyAttempt) { $script:InstallReceipt.status = 'partial-failure' }
    else { $script:InstallReceipt.status = 'failed-before-mutation' }
    $script:InstallReceipt.verified = $false
    $script:InstallReceipt.mutationPossible = $taskAnyAttempt
    $script:InstallReceipt.failureStage = $FailureStage
    $script:InstallReceipt.confirmedCreatedByThisRun = $taskConfirmed
    try { Write-InstallReceipt } catch {}
}

function Invoke-CurrentUserTrust {
    $taskRun = Assert-RunDirectory $RunDirectory
    if ($Mode -eq 'Install') {
        $script:InstallLogPath = Join-Path $taskRun 'current-user-trust-install.log'
        Initialize-InstallLog $taskRun
        Write-InstallLog 'started' '' 'preflight'
    }

    $script:CurrentStage = 'input-validation'
    $script:ValidatedInput = Get-ValidatedInputs $taskRun
    $taskInputs = $script:ValidatedInput
    $taskStates = @()
    foreach ($taskCertificate in $taskInputs.Certificates) {
        $script:CurrentThumbprint = $taskCertificate.Thumbprint
        $taskStates += Get-CurrentUserRootMatch $taskCertificate
    }

    if ($Mode -eq 'Preview') {
        $script:CurrentStage = 'preview-receipt'
        $taskSummary = Get-TrustSummary $taskInputs $taskStates 'Preview'
        $taskReceiptPath = Join-Path $taskRun 'current-user-trust-preview.json'
        New-JsonFile -Path $taskReceiptPath -Value $taskSummary -CreateNew
        return $taskSummary
    }
    if ($Mode -eq 'Verify') {
        $script:CurrentStage = 'verify-result'
        return Get-TrustSummary $taskInputs $taskStates 'Verify'
    }
    return Invoke-Install $taskRun $taskInputs $taskStates
}

try {
    $script:OutputValue = Invoke-CurrentUserTrust
    if ($Mode -eq 'Verify' -and -not $script:OutputValue.verified) {
        $script:ExitCode = 1
    }
} catch {
    $script:ExitCode = 2
    if ($Mode -eq 'Install') {
        Update-InstallFailureReceipt $script:CurrentStage
        try {
            Write-InstallLog 'failure' $script:CurrentThumbprint 'mutation-state-recorded'
        } catch {}
    }
} finally {
    if ($null -ne $script:ValidatedInput -and $null -ne $script:ValidatedInput.Certificates) {
        foreach ($taskCertificate in $script:ValidatedInput.Certificates) {
            if ($null -ne $taskCertificate.Certificate) { $taskCertificate.Certificate.Dispose() }
        }
    }
}

if ($null -ne $script:OutputValue) {
    Write-Output (ConvertTo-Json -InputObject $script:OutputValue -Depth 10 -Compress)
}
if ($script:ExitCode -eq 2) {
    [Console]::Error.WriteLine('CURRENT_USER_TRUST_FAILED:' + $script:CurrentStage)
}
exit $script:ExitCode
