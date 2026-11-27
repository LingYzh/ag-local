import { createHash } from 'node:crypto';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import type { Stats } from 'node:fs';
import { open, lstat, realpath, type FileHandle } from 'node:fs/promises';
import path from 'node:path';
import type { FoundationFault } from '../shared/contracts';
import type { LocalGameListener, LocalGameSaveSummary } from '../shared/local-game-contracts';
import { isRecord } from '../shared/validation';
import { parseJsonBytes } from '../service/compatibility/json';

const MAX_CONFIG_BYTES = 4 * 1024;
const execFileAsync = promisify(execFile);
const MAX_PROFILE_BYTES = 128 * 1024;
const MAX_DEPLOYMENT_BYTES = 32 * 1024;
const MAX_ADAPTER_MANIFEST_BYTES = 128 * 1024;
const MAX_ADAPTER_ASSET_BYTES = 512 * 1024 * 1024;
const PROCESS_NETWORK_POLICY = 'process-loopback-v1';
const PROCESS_NETWORK_IMAGE_PATHS = [
    'AetherGazer.exe',
    'UnityPlayer.dll',
    'GameAssembly.dll',
    'AetherGazer_Data/il2cpp_data/Metadata/global-metadata.dat',
    'AetherGazer_Data/StreamingAssets/Windows/AssetHash_Info.bytes',
    'AetherGazer_Data/StreamingAssets/Windows/assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes',
    'AetherGazer_Data/StreamingAssets/Windows/f/9/f9468cd00564c3c98e4f819210760be1.ys',
    'UnityCrashHandler64.exe',
    'AetherGazer_Data/Plugins/ZFGameBrowser.exe',
    'AetherGazer_Data/Plugins/ZFProxyWeb.dll',
    'AetherGazer_Data/Plugins/zf_cef.dll',
];
const MAX_MANIFEST_BYTES = 16 * 1024 * 1024;
const MAX_SETTINGS_CONFIG_BYTES = 256 * 1024;
const MAX_SAVE_BYTES = 256 * 1024;
const MAX_HASH_FILE_BYTES = 1024 * 1024 * 1024;
const ENTRY_RELATIVE_PATH = path.join('tools', 'lab', 'run_local_service.py');
const SHA256_PATTERN = /^[0-9a-f]{64}$/;

export interface LocalGameConfigurationInput {
    configurationPath: string;
    profilePath: string;
    profileSha256: string;
    entryPoint: string;
    pythonPath: string;
    pythonSha256: string;
    repositoryRoot: string;
    controlRoot?: string;
    listeners: Array<Pick<LocalGameListener, 'capability' | 'address' | 'port'>>;
    save: LocalGameSaveSummary;
}

export interface LocalClientConfiguration {
    launcherPath: string;
    powershellPath: string;
    repositoryRoot: string;
    profileSha256: string;
    deploymentPath?: string;
    deploymentSha256?: string;
    deploymentStrategy?: 'legacy-account' | 'current-user-lightweight';
}

export class LocalGameConfigurationError extends Error implements FoundationFault {
    readonly code: string;
    readonly detail: string;

    constructor(code: string, detail: string) {
        super(detail);
        this.name = 'LocalGameConfigurationError';
        this.code = code;
        this.detail = detail;
    }
}

function reject(code: string, detail: string): never {
    throw new LocalGameConfigurationError(code, detail);
}

function fixedFault(error: unknown): FoundationFault {
    if (error instanceof LocalGameConfigurationError) {
        return { code: error.code, detail: error.detail };
    }
    return { code: 'LOCAL_GAME_CONFIGURATION_INVALID', detail: '本地服务配置校验失败。' };
}

export function localGameConfigurationFault(error: unknown): FoundationFault {
    return fixedFault(error);
}

function exact(value: Record<string, unknown>, keys: string[]): boolean {
    return Object.keys(value).length === keys.length && Object.keys(value).every(key => keys.includes(key));
}

function isSha256(value: unknown): value is string {
    return typeof value === 'string' && SHA256_PATTERN.test(value);
}

function sameCanonicalPath(left: string, right: string): boolean {
    return process.platform === 'win32'
        ? left.toLocaleLowerCase('en-US') === right.toLocaleLowerCase('en-US')
        : left === right;
}

function validatePathText(value: unknown, code: string): string {
    if (typeof value !== 'string' || !value || value.includes('\0') || !path.isAbsolute(value)
        || value.split(/[\\/]/).some(part => part === '..') || path.normalize(value) !== value
        || (process.platform === 'win32' && (value.startsWith(String.fromCharCode(92, 92)) || value.startsWith('//')))) {
        reject(code, '本地服务路径无效。');
    }
    return value;
}

function statIdentity(value: Stats): string {
    return [value.dev, value.ino, value.size, value.mtimeMs, value.mode].join(':');
}

async function assertCanonicalPath(value: unknown, directory: boolean, code: string): Promise<string> {
    const filename = validatePathText(value, code);
    let current = path.resolve(filename);
    const parents: string[] = [];
    while (true) {
        parents.push(current);
        const parent = path.dirname(current);
        if (parent === current) break;
        current = parent;
    }
    parents.reverse();
    try {
        for (const candidate of parents) {
            const metadata = await lstat(candidate);
            const attributes = (metadata as Stats & { attributes?: number }).attributes ?? 0;
            if (metadata.isSymbolicLink() || (attributes & 0x400) !== 0) {
                reject(code, '本地服务路径包含重解析点。');
            }
            const resolved = await realpath(candidate);
            if (!sameCanonicalPath(path.resolve(candidate), path.resolve(resolved))) {
                reject(code, '本地服务路径不是规范路径。');
            }
        }
        const metadata = await lstat(filename);
        if (directory ? !metadata.isDirectory() : !metadata.isFile()) {
            reject(code, '本地服务文件或目录类型无效。');
        }
    } catch (error) {
        if (error instanceof LocalGameConfigurationError) throw error;
        reject(code, '本地服务文件或目录不可用。');
    }
    return filename;
}

async function readStableFile(filename: string, maxBytes: number, code: string): Promise<{
    bytes: Buffer;
    metadata: Stats;
}> {
    const canonical = await assertCanonicalPath(filename, false, code);
    let handle: FileHandle | undefined;
    try {
        const before = await lstat(canonical);
        if (before.size < 0 || before.size > maxBytes) reject(code, '本地服务输入大小无效。');
        handle = await open(canonical, 'r');
        const opened = await handle.stat();
        if (statIdentity(before) !== statIdentity(opened)) reject(code, '本地服务输入读取期间发生变化。');
        const bytes = await handle.readFile();
        const after = await handle.stat();
        const final = await lstat(canonical);
        if (bytes.length > maxBytes || statIdentity(before) !== statIdentity(after)
            || statIdentity(before) !== statIdentity(final) || bytes.length !== before.size) {
            reject(code, '本地服务输入读取期间发生变化。');
        }
        return { bytes, metadata: final };
    } catch (error) {
        if (error instanceof LocalGameConfigurationError) throw error;
        return reject(code, '本地服务输入不可用。');
    } finally {
        await handle?.close().catch(() => undefined);
    }
}

async function hashStableFile(filename: string, code: string, maxBytes = MAX_HASH_FILE_BYTES): Promise<string> {
    const canonical = await assertCanonicalPath(filename, false, code);
    let handle: FileHandle | undefined;
    try {
        const before = await lstat(canonical);
        if (before.size < 0 || before.size > maxBytes) reject(code, '本地服务文件大小无效。');
        handle = await open(canonical, 'r');
        const opened = await handle.stat();
        if (statIdentity(before) !== statIdentity(opened)) reject(code, '本地服务文件读取期间发生变化。');
        const hash = createHash('sha256');
        const buffer = Buffer.allocUnsafe(1024 * 1024);
        let position = 0;
        while (position < before.size) {
            const { bytesRead } = await handle.read(buffer, 0, Math.min(buffer.length, before.size - position), position);
            if (bytesRead <= 0) reject(code, '本地服务文件读取期间发生变化。');
            hash.update(buffer.subarray(0, bytesRead));
            position += bytesRead;
        }
        const after = await handle.stat();
        const final = await lstat(canonical);
        if (statIdentity(before) !== statIdentity(after) || statIdentity(before) !== statIdentity(final)) {
            reject(code, '本地服务文件读取期间发生变化。');
        }
        return hash.digest('hex');
    } catch (error) {
        if (error instanceof LocalGameConfigurationError) throw error;
        return reject(code, '本地服务文件摘要校验失败。');
    } finally {
        await handle?.close().catch(() => undefined);
    }
}

function parseJson(bytes: Uint8Array, code: string): unknown {
    try {
        return parseJsonBytes(bytes, code, 'local game configuration');
    } catch {
        reject(code, '本地服务配置内容无效。');
    }
}

function requireFileSpec(value: unknown, code: string): { path: string; sha256: string } {
    if (!isRecord(value) || !exact(value, ['path', 'sha256']) || !isSha256(value.sha256)) {
        reject(code, '本地服务文件绑定无效。');
    }
    return { path: validatePathText(value.path, code), sha256: value.sha256 };
}

const DEPLOYMENT_COMMON_DIRECTORIES = ['application_root', 'data_root', 'control_root', 'client_root',
    'client_logs_root', 'reference_root', 'runtime_root', 'base_certificate_directory',
    'open_certificate_directory', 'prior_run_directory'];
const DEPLOYMENT_COMMON_FILES = ['network_guard_path', 'prior_summary_path'];
const DEPLOYMENT_LEGACY_DIRECTORIES = [...DEPLOYMENT_COMMON_DIRECTORIES, 'lab_root', 'account_profile'];
const DEPLOYMENT_LEGACY_FILES = [...DEPLOYMENT_COMMON_FILES, 'account_ownership_path'];
const DEPLOYMENT_CURRENT_USER_DIRECTORIES = [...DEPLOYMENT_COMMON_DIRECTORIES, 'state_root'];
const DEPLOYMENT_CURRENT_USER_FILES = [...DEPLOYMENT_COMMON_FILES, 'adapter_manifest_path'];
const DEPLOYMENT_SOURCES = ['tools/lab/deployment_instance.py', 'tools/lab/deployment-instance.ps1',
    'tools/lab/deployment-client-verification.ps1', 'tools/lab/client-network-guard.ps1'];
const CURRENT_USER_DEPLOYMENT_SOURCES = ['tools/lab/current_user_client.py', 'tools/lab/current_user_runtime.py',
    'tools/lab/start-current-user-client.ps1', 'tools/lab/login_state_policy.py'];
type DeploymentStrategy = 'legacy-account' | 'current-user-lightweight';
type VerifiedDeployment = { path: string; sha256: string; controlRoot: string; strategy: DeploymentStrategy };

function inside(child: string, parent: string): boolean {
    const relative = path.relative(parent, child);
    return relative !== '..' && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative);
}

function isStandardSid(value: unknown): value is string {
    if (typeof value !== 'string' || !value || value.length > 183 || !/^[\x00-\x7f]+$/.test(value)) return false;
    const parts = value.split('-');
    if (parts.length < 4 || parts.length > 18 || parts[0] !== 'S' || parts[1] !== '1') return false;
    if (!parts.slice(2).every(part => /^(?:0|[1-9][0-9]*)$/.test(part))) return false;
    const numbers = parts.slice(2).map(Number);
    return Number.isSafeInteger(numbers[0]) && numbers[0] <= 0xffffffffffff
        && numbers.slice(1).every(part => Number.isSafeInteger(part) && part <= 0xffffffff);
}

async function verifyDeployment(profile: Record<string, unknown>, entryRoot: string, profilePath: string,
    pythonPath: string, approvedPath: string): Promise<VerifiedDeployment | undefined> {
    if (profile.format_version === 1) return undefined;
    const code = 'LOCAL_GAME_DEPLOYMENT_INVALID';
    if (profile.format_version !== 2 && profile.format_version !== 3 && profile.format_version !== 4) {
        reject(code, '部署实例 profile 版本无效。');
    }
    const spec = requireFileSpec(profile.deployment_instance, code);
    const input = await readStableFile(spec.path, MAX_DEPLOYMENT_BYTES, code);
    if (createHash('sha256').update(input.bytes).digest('hex') !== spec.sha256) {
        reject(code, '部署实例摘要不匹配。');
    }
    const value = parseJson(input.bytes, code);
    if (!isRecord(value) || typeof value.installation_id !== 'string'
        || !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value.installation_id)) {
        reject(code, '部署实例格式或策略无效。');
    }
    let strategy: DeploymentStrategy;
    let directoryFields: string[];
    let fileFields: string[];
    if (value.format_version === 1 && value.strategy === 'legacy-account' && value.account_name === 'AGLocalLab') {
        strategy = 'legacy-account';
        directoryFields = DEPLOYMENT_LEGACY_DIRECTORIES;
        fileFields = DEPLOYMENT_LEGACY_FILES;
        if (!exact(value, ['format_version', 'installation_id', 'strategy', 'account_name',
            ...directoryFields, ...fileFields])) reject(code, '旧版部署实例字段无效。');
        if (profile.format_version !== 2) reject(code, '旧版部署实例与 profile 版本不匹配。');
    } else if (value.format_version === 2 && value.strategy === 'current-user-lightweight') {
        strategy = 'current-user-lightweight';
        directoryFields = DEPLOYMENT_CURRENT_USER_DIRECTORIES;
        fileFields = DEPLOYMENT_CURRENT_USER_FILES;
        if (!exact(value, ['format_version', 'installation_id', 'strategy', 'registry_key', 'current_user_sid',
            ...directoryFields, ...fileFields])) reject(code, '当前用户部署实例字段无效。');
        const expectedRegistryKey = `Software\\AGLocal\\Instances\\${value.installation_id}\\PlayerPrefs`;
        if (value.registry_key !== expectedRegistryKey || !isStandardSid(value.current_user_sid)) {
            reject(code, '当前用户部署实例身份无效。');
        }
        if (profile.format_version !== 3 && profile.format_version !== 4) reject(code, '当前用户部署实例要求 profile v3 或 v4。');
    } else {
        reject(code, '部署实例策略或版本无效。');
    }
    for (const key of directoryFields) await assertCanonicalPath(value[key], true, code);
    for (const key of fileFields) await assertCanonicalPath(value[key], false, code);
    const applicationRoot = value.application_root as string;
    const dataRoot = value.data_root as string;
    const controlRoot = value.control_root as string;
    const runtimeRoot = value.runtime_root as string;
    if (!sameCanonicalPath(applicationRoot, entryRoot) || profile.data_root !== dataRoot
        || !inside(pythonPath, runtimeRoot) || !inside(profilePath, controlRoot)
        || !inside(approvedPath, controlRoot) || !inside(spec.path, controlRoot)) {
        reject(code, '部署实例路径绑定不匹配。');
    }
    if (strategy === 'current-user-lightweight') {
        const expectedStateRoot = path.join(dataRoot, 'client-state', value.installation_id);
        if (!sameCanonicalPath(value.state_root as string, expectedStateRoot)
            || !inside(value.adapter_manifest_path as string, applicationRoot)) {
            reject(code, '当前用户部署实例路径越界。');
        }
        await verifyCurrentUserAdapterManifest(profile, value, applicationRoot, code);
    }
    if (!isRecord(profile.launch_files)) reject(code, '部署实例启动文件绑定无效。');
    const deploymentSources = profile.format_version === 3 || profile.format_version === 4
        ? [...DEPLOYMENT_SOURCES, ...CURRENT_USER_DEPLOYMENT_SOURCES]
        : DEPLOYMENT_SOURCES;
    for (const relative of deploymentSources) {
        const expected = profile.launch_files[relative];
        if (!isSha256(expected) || await hashStableFile(path.join(entryRoot, ...relative.split('/')), code) !== expected) {
            reject(code, '部署实例启动文件摘要不匹配。');
        }
    }
    return { ...spec, controlRoot, strategy };
}

async function verifyCurrentUserAdapterManifest(profile: Record<string, unknown>, deployment: Record<string, unknown>,
    applicationRoot: string, code: string): Promise<void> {
    if (profile.format_version !== 3 && profile.format_version !== 4) reject(code, '当前用户部署实例要求 profile v3 或 v4。');
    const spec = requireFileSpec(profile.client_adapter_manifest, code);
    if (spec.path !== deployment.adapter_manifest_path) {
        reject(code, '客户端 adapter manifest 路径绑定不匹配。');
    }
    const input = await readStableFile(spec.path, MAX_ADAPTER_MANIFEST_BYTES, code);
    if (createHash('sha256').update(input.bytes).digest('hex') !== spec.sha256) {
        reject(code, '客户端 adapter manifest 摘要不匹配。');
    }
    const manifest = parseJson(input.bytes, code);
    const manifestKeys = ['format_version', 'tuple', 'abi_version', 'broker', 'adapter',
        'policy', 'client_sha256', 'qualification_sha256'];
    if (!isRecord(manifest)
        || (manifest.format_version !== 1 && manifest.format_version !== 2)
        || !exact(manifest, manifest.format_version === 1 ? manifestKeys : [...manifestKeys, 'network_policy'])
        || manifest.tuple !== '5.3.1-307-321' || manifest.abi_version !== 1
        || !isSha256(manifest.client_sha256) || !isSha256(manifest.qualification_sha256)) {
        reject(code, '客户端 adapter manifest 格式无效。');
    }
    for (const name of ['broker', 'adapter', 'policy'] as const) {
        const asset = manifest[name];
        if (!isRecord(asset) || !exact(asset, ['path', 'sha256']) || !isSha256(asset.sha256)) {
            reject(code, '客户端 adapter manifest 文件绑定无效。');
        }
        const relativePath = asset.path;
        if (typeof relativePath !== 'string' || !relativePath || relativePath.includes('\\')
            || relativePath.includes(':') || relativePath.includes('\0') || relativePath.startsWith('/')) {
            reject(code, '客户端 adapter manifest 路径无效。');
        }
        const components = relativePath.split('/');
        if (components.some(component => !component || component === '.' || component === '..')) {
            reject(code, '客户端 adapter manifest 路径无效。');
        }
        const assetPath = await assertCanonicalPath(path.join(applicationRoot, ...components), false, code);
        if (!inside(assetPath, applicationRoot)
            || await hashStableFile(assetPath, code, MAX_ADAPTER_ASSET_BYTES) !== asset.sha256) {
            reject(code, '客户端 adapter manifest 文件摘要不匹配。');
        }
        if (name === 'policy') {
            const policyRelativePath = 'tools/lab/login_state_policy.py';
            const policyPin = isRecord(profile.launch_files) ? profile.launch_files[policyRelativePath] : undefined;
            if (relativePath !== policyRelativePath || policyPin !== asset.sha256) {
                reject(code, '客户端 adapter policy 源绑定不匹配。');
            }
        }
    }
    if (manifest.format_version === 2) {
        const policy = manifest.network_policy;
        if (!isRecord(policy) || !exact(policy, ['mode', 'receipt_sha256'])
            || policy.mode !== PROCESS_NETWORK_POLICY || !isSha256(policy.receipt_sha256)) {
            reject(code, '客户端进程网络策略绑定无效。');
        }
        await verifyProcessNetworkReceipt(
            deployment.network_guard_path,
            policy.receipt_sha256,
            deployment.client_root,
            manifest.client_sha256,
            manifest.adapter,
            manifest.broker,
            code,
        );
    }
}

async function verifyProcessNetworkReceipt(receiptPathValue: unknown, receiptSha256: string,
    clientRootValue: unknown, clientSha256: string, adapterValue: unknown, brokerValue: unknown,
    code: string): Promise<void> {
    if (typeof receiptPathValue !== 'string' || typeof clientRootValue !== 'string'
        || !isRecord(adapterValue) || !isRecord(brokerValue)
        || !isSha256(adapterValue.sha256) || !isSha256(brokerValue.sha256)) {
        reject(code, '客户端进程网络回执绑定无效。');
    }
    const input = await readStableFile(receiptPathValue, MAX_ADAPTER_MANIFEST_BYTES, code);
    if (createHash('sha256').update(input.bytes).digest('hex') !== receiptSha256) {
        reject(code, '客户端进程网络回执摘要不匹配。');
    }
    const receipt = parseJson(input.bytes, code);
    if (!isRecord(receipt) || !exact(receipt, ['format_version', 'policy', 'client_root', 'client_build',
        'client_images', 'adapter_sha256', 'broker_sha256', 'configuration_lifetime'])
        || receipt.format_version !== 2 || receipt.policy !== PROCESS_NETWORK_POLICY
        || typeof receipt.client_root !== 'string' || !sameCanonicalPath(receipt.client_root, clientRootValue)
        || (receipt.client_build !== 'baseline-307-321'
            && receipt.client_build !== 'native-hotfix-20261020-307-321')
        || receipt.adapter_sha256 !== adapterValue.sha256 || receipt.broker_sha256 !== brokerValue.sha256
        || receipt.configuration_lifetime !== 'owned-client-process'
        || !isRecord(receipt.client_images) || !exact(receipt.client_images, PROCESS_NETWORK_IMAGE_PATHS)
        || receipt.client_images['AetherGazer.exe'] !== clientSha256) {
        reject(code, '客户端进程网络回执格式无效。');
    }
    const clientRoot = await assertCanonicalPath(clientRootValue, true, code);
    for (const relativePath of PROCESS_NETWORK_IMAGE_PATHS) {
        const expected = receipt.client_images[relativePath];
        if (!isSha256(expected) || relativePath.includes('\\') || relativePath.includes(':')
            || relativePath.includes('\0') || relativePath.startsWith('/')) {
            reject(code, '客户端进程网络映像路径无效。');
        }
        const components = relativePath.split('/');
        if (components.some(component => !component || component === '.' || component === '..')) {
            reject(code, '客户端进程网络映像路径无效。');
        }
        const imagePath = await assertCanonicalPath(path.join(clientRoot, ...components), false, code);
        if (!inside(imagePath, clientRoot) || await hashStableFile(imagePath, code, MAX_ADAPTER_ASSET_BYTES) !== expected) {
            reject(code, '客户端进程网络映像摘要不匹配。');
        }
    }
}

export async function readLocalGameConfiguration(configurationPath: string): Promise<LocalGameConfigurationInput> {
    try {
        const configPath = await assertCanonicalPath(configurationPath, false, 'LOCAL_GAME_CONFIGURATION_INVALID');
        const configInput = await readStableFile(configPath, MAX_CONFIG_BYTES, 'LOCAL_GAME_CONFIGURATION_INVALID');
        const config = parseJson(configInput.bytes, 'LOCAL_GAME_CONFIGURATION_INVALID');
        if (!isRecord(config) || !exact(config, ['version', 'profilePath', 'profileSha256', 'entryPoint'])
            || config.version !== 1 || !isSha256(config.profileSha256)) {
            reject('LOCAL_GAME_CONFIGURATION_INVALID', '本地服务配置格式无效。');
        }

        const profilePath = await assertCanonicalPath(config.profilePath, false, 'LOCAL_GAME_PROFILE_INVALID');
        const entryPoint = await assertCanonicalPath(config.entryPoint, false, 'LOCAL_GAME_ENTRY_INVALID');
        const entryRoot = path.resolve(path.dirname(path.dirname(path.dirname(entryPoint))));
        const expectedEntry = path.resolve(entryRoot, ENTRY_RELATIVE_PATH);
        if (!sameCanonicalPath(entryPoint, expectedEntry)) {
            reject('LOCAL_GAME_ENTRY_INVALID', '本地服务入口不是已批准的固定入口。');
        }

        const profileInput = await readStableFile(profilePath, MAX_PROFILE_BYTES, 'LOCAL_GAME_PROFILE_INVALID');
        const profileDigest = createHash('sha256').update(profileInput.bytes).digest('hex');
        if (profileDigest !== config.profileSha256) {
            reject('LOCAL_GAME_PROFILE_HASH_MISMATCH', '本地服务 profile 摘要不匹配。');
        }
        const profile = parseJson(profileInput.bytes, 'LOCAL_GAME_PROFILE_INVALID');
        const profileKeys = ['format_version', 'python', 'approved_manifest', 'client_plan_template',
            'launch_files', 'guard_hashes', 'data_root', 'store_path', 'ttl_seconds'];
        const versionKeys = isRecord(profile) && profile.format_version === 1 ? profileKeys
            : isRecord(profile) && profile.format_version === 2 ? [...profileKeys, 'deployment_instance']
                : [...profileKeys, 'deployment_instance', 'client_adapter_manifest',
                    ...(isRecord(profile) && profile.format_version === 4 ? ['store_kind'] : [])];
        if (!isRecord(profile) || (profile.format_version !== 1 && profile.format_version !== 2 && profile.format_version !== 3 && profile.format_version !== 4)
            || !exact(profile, versionKeys)
            || (profile.format_version === 4 && profile.store_kind !== 'sqlite-events-v1')
            || !isRecord(profile.launch_files) || !isRecord(profile.guard_hashes)
            || (profile.ttl_seconds !== null && (typeof profile.ttl_seconds !== 'number'
                || !Number.isInteger(profile.ttl_seconds)
                || profile.ttl_seconds < 30 || profile.ttl_seconds > 3600))) {
            reject('LOCAL_GAME_PROFILE_INVALID', '本地服务 profile 格式无效。');
        }

        const pythonSpec = requireFileSpec(profile.python, 'LOCAL_GAME_RUNTIME_INVALID');
        const pythonPath = await assertCanonicalPath(pythonSpec.path, false, 'LOCAL_GAME_RUNTIME_INVALID');
        const pythonSha256 = await hashStableFile(pythonPath, 'LOCAL_GAME_RUNTIME_INVALID');
        if (pythonSha256 !== pythonSpec.sha256) {
            reject('LOCAL_GAME_RUNTIME_HASH_MISMATCH', 'Python 运行时摘要不匹配。');
        }

        const entryHash = await hashStableFile(entryPoint, 'LOCAL_GAME_ENTRY_INVALID');
        const launchDigest = profile.launch_files[ENTRY_RELATIVE_PATH.replaceAll(path.sep, '/')];
        if (!isSha256(launchDigest) || entryHash !== launchDigest) {
            reject('LOCAL_GAME_ENTRY_HASH_MISMATCH', '本地服务入口摘要不匹配。');
        }

        const approvedSpec = requireFileSpec(profile.approved_manifest, 'LOCAL_GAME_MANIFEST_INVALID');
        const approvedPath = await assertCanonicalPath(approvedSpec.path, false, 'LOCAL_GAME_MANIFEST_INVALID');
        const deployment = await verifyDeployment(profile, entryRoot, profilePath, pythonPath, approvedPath);
        const approvedInput = await readStableFile(approvedPath, MAX_MANIFEST_BYTES, 'LOCAL_GAME_MANIFEST_INVALID');
        if (createHash('sha256').update(approvedInput.bytes).digest('hex') !== approvedSpec.sha256) {
            reject('LOCAL_GAME_MANIFEST_HASH_MISMATCH', '已批准 manifest 摘要不匹配。');
        }
        const approved = parseJson(approvedInput.bytes, 'LOCAL_GAME_MANIFEST_INVALID');
        const currentManifest = isRecord(approved) && approved.format_version === 3;
        const legacyManifest = isRecord(approved) && approved.format_version === 2;
        const expectedCapabilities = currentManifest
            ? ['sdk', 'gateway', 'authentication', 'battle_udp']
            : ['sdk', 'gateway', 'authentication'];
        if (!isRecord(approved) || (!currentManifest && !legacyManifest) || approved.phase !== 'initialization'
            || approved.entry !== 'v5_server.business.h07_local_initialization' || !isRecord(approved.artifacts)
            || !Array.isArray(approved.listeners) || approved.listeners.length !== expectedCapabilities.length) {
            reject('LOCAL_GAME_MANIFEST_INVALID', '已批准 manifest 格式无效。');
        }
        const listeners: LocalGameConfigurationInput['listeners'] = [];
        const capabilities = new Set<string>();
        const ports = new Set<number>();
        for (let index = 0; index < approved.listeners.length; index++) {
            const listener = approved.listeners[index];
            if (!isRecord(listener) || !exact(listener, ['capability', 'address', 'port'])
                || listener.capability !== expectedCapabilities[index]
                || listener.address !== '127.0.0.1' || typeof listener.port !== 'number'
                || !Number.isInteger(listener.port) || listener.port < 1 || listener.port > 65535
                || capabilities.has(String(listener.capability)) || ports.has(listener.port)) {
                reject('LOCAL_GAME_MANIFEST_INVALID', '已批准 manifest 监听配置无效。');
            }
            capabilities.add(listener.capability as string);
            ports.add(listener.port);
            listeners.push({ capability: listener.capability as LocalGameListener['capability'],
                address: '127.0.0.1', port: listener.port });
        }
        if (capabilities.size !== expectedCapabilities.length) {
            reject('LOCAL_GAME_MANIFEST_INVALID', '已批准 manifest 监听配置无效。');
        }

        const settingsSpec = requireFileSpec(approved.artifacts.settings_store_config, 'LOCAL_GAME_SAVE_CONFIG_INVALID');
        const sessionSpec = requireFileSpec(approved.artifacts.local_session_config, 'LOCAL_GAME_MANIFEST_INVALID');
        const seedSpec = requireFileSpec(approved.artifacts.seed, 'LOCAL_GAME_MANIFEST_INVALID');
        const contentSpec = requireFileSpec(approved.artifacts.content_config, 'LOCAL_GAME_MANIFEST_INVALID');
        const settingsPath = await assertCanonicalPath(settingsSpec.path, false, 'LOCAL_GAME_SAVE_CONFIG_INVALID');
        const settingsInput = await readStableFile(settingsPath, MAX_SETTINGS_CONFIG_BYTES, 'LOCAL_GAME_SAVE_CONFIG_INVALID');
        if (createHash('sha256').update(settingsInput.bytes).digest('hex') !== settingsSpec.sha256) {
            reject('LOCAL_GAME_SAVE_CONFIG_HASH_MISMATCH', '存档配置摘要不匹配。');
        }
        const settings = parseJson(settingsInput.bytes, 'LOCAL_GAME_SAVE_CONFIG_INVALID');
        if (!isRecord(settings) || settings.format_version !== (profile.format_version === 4 ? 8 : 7) || typeof settings.path !== 'string'
            || (profile.format_version === 4 && (settings.storage_kind !== 'sqlite-events-v1' || typeof settings.save_id !== 'string'))
            || !isRecord(settings.binding) || !exact(settings.binding, ['session_config_sha256', 'seed_sha256', 'content_config_sha256'])
            || settings.binding.session_config_sha256 !== sessionSpec.sha256
            || settings.binding.seed_sha256 !== seedSpec.sha256
            || settings.binding.content_config_sha256 !== contentSpec.sha256) {
            reject('LOCAL_GAME_SAVE_CONFIG_INVALID', '存档绑定校验失败。');
        }
        const storePath = await assertCanonicalPath(profile.store_path, false, 'LOCAL_GAME_SAVE_UNAVAILABLE');
        const configStorePath = await assertCanonicalPath(settings.path, false, 'LOCAL_GAME_SAVE_CONFIG_INVALID');
        if (!sameCanonicalPath(storePath, configStorePath)) {
            reject('LOCAL_GAME_SAVE_CONFIG_INVALID', '存档路径绑定不匹配。');
        }
        await assertCanonicalPath(profile.data_root, true, 'LOCAL_GAME_PROFILE_INVALID');

        let save: LocalGameSaveSummary;
        if (profile.format_version === 4) {
            if (!['.sqlite3', '.db'].includes(path.extname(storePath))) reject('LOCAL_GAME_SAVE_INVALID', 'SQLite 存档扩展名无效。');
            const helperRelative = 'tools/deploy/save_storage.py';
            const helperPath = path.join(entryRoot, ...helperRelative.split('/'));
            const helperPin = profile.launch_files[helperRelative];
            if (!isSha256(helperPin) || await hashStableFile(helperPath, 'LOCAL_GAME_SAVE_INVALID') !== helperPin) {
                reject('LOCAL_GAME_SAVE_INVALID', '存档读取器摘要不匹配。');
            }
            let output: string;
            try {
                ({ stdout: output } = await execFileAsync(pythonPath, ['-I', '-S', '-B', '-X', 'utf8', helperPath,
                    '--profile', profilePath, '--profile-sha', profileDigest],
                { windowsHide: true, timeout: 10000, maxBuffer: 16384, encoding: 'utf8' }));
            } catch {
                reject('LOCAL_GAME_SAVE_INVALID', 'SQLite 存档身份或元数据校验失败。');
            }
            const result: unknown = JSON.parse(output);
            if (!isRecord(result) || !exact(result, ['verified', 'revision', 'transactionCount', 'updatedAt'])
                || result.verified !== true || !Number.isSafeInteger(result.revision) || (result.revision as number) < 0
                || !Number.isSafeInteger(result.transactionCount) || (result.transactionCount as number) < 0
                || typeof result.updatedAt !== 'string' || !Number.isFinite(Date.parse(result.updatedAt))) {
                reject('LOCAL_GAME_SAVE_INVALID', 'SQLite 存档摘要无效。');
            }
            save = result as unknown as LocalGameSaveSummary;
        } else {
        const storeInput = await readStableFile(storePath, MAX_SAVE_BYTES, 'LOCAL_GAME_SAVE_UNAVAILABLE');
        const store = parseJson(storeInput.bytes, 'LOCAL_GAME_SAVE_INVALID');
        if (!isRecord(store) || store.format_version !== 7 || !Number.isSafeInteger(store.revision)
            || (store.revision as number) < 0 || !isRecord(store.binding)
            || !exact(store.binding, ['session_config_sha256', 'seed_sha256', 'content_config_sha256'])
            || store.binding.session_config_sha256 !== settings.binding.session_config_sha256
            || store.binding.seed_sha256 !== settings.binding.seed_sha256
            || store.binding.content_config_sha256 !== settings.binding.content_config_sha256
            || !Array.isArray(store.role_transactions) || !Number.isSafeInteger(store.role_transactions.length)) {
            reject('LOCAL_GAME_SAVE_INVALID', 'v7 存档摘要校验失败。');
        }
        const updatedAt = new Date(storeInput.metadata.mtimeMs).toISOString();
        save = {
            verified: true,
            revision: store.revision as number,
            transactionCount: store.role_transactions.length,
            updatedAt
        };
        }

        return {
            configurationPath: configPath,
            profilePath,
            profileSha256: profileDigest,
            entryPoint,
            pythonPath,
            pythonSha256,
            repositoryRoot: entryRoot,
            ...(deployment ? { controlRoot: deployment.controlRoot } : {}),
            listeners,
            save
        };
    } catch (error) {
        if (error instanceof LocalGameConfigurationError) throw error;
        throw new LocalGameConfigurationError('LOCAL_GAME_CONFIGURATION_INVALID', '本地服务配置校验失败。');
    }
}

/** Recheck the fixed launch script against the same pinned service profile. */
export async function readLocalClientConfiguration(configurationPath: string): Promise<LocalClientConfiguration> {
    const configuration = await readLocalGameConfiguration(configurationPath);
    const profileInput = await readStableFile(configuration.profilePath, MAX_PROFILE_BYTES, 'LOCAL_GAME_PROFILE_INVALID');
    if (createHash('sha256').update(profileInput.bytes).digest('hex') !== configuration.profileSha256) {
        reject('LOCAL_GAME_PROFILE_HASH_MISMATCH', '本地服务 profile 摘要不匹配。');
    }
    const profile = parseJson(profileInput.bytes, 'LOCAL_GAME_PROFILE_INVALID');
    const relative = 'tools/lab/start-client-initialization-login.ps1';
    if (!isRecord(profile) || !isRecord(profile.launch_files) || !isSha256(profile.launch_files[relative])) {
        reject('CLIENT_LAUNCHER_INVALID', '客户端启动文件未绑定到当前服务配置。');
    }
    const launcherPath = await assertCanonicalPath(path.join(configuration.repositoryRoot, ...relative.split('/')), false, 'CLIENT_LAUNCHER_INVALID');
    if (await hashStableFile(launcherPath, 'CLIENT_LAUNCHER_INVALID') !== profile.launch_files[relative]) {
        reject('CLIENT_LAUNCHER_HASH_MISMATCH', '客户端启动文件已变化，请更新并核验运行绑定。');
    }
    const powershellPath = await assertCanonicalPath(path.join(process.env.SystemRoot ?? 'C:\\Windows',
        'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe'), false, 'CLIENT_LAUNCHER_INVALID');
    const approvedSpec = requireFileSpec(profile.approved_manifest, 'LOCAL_GAME_MANIFEST_INVALID');
    const deployment = await verifyDeployment(profile, configuration.repositoryRoot, configuration.profilePath,
        configuration.pythonPath, approvedSpec.path);
    return { launcherPath, powershellPath, repositoryRoot: configuration.repositoryRoot,
        profileSha256: configuration.profileSha256,
        ...(deployment ? { deploymentPath: deployment.path, deploymentSha256: deployment.sha256,
            deploymentStrategy: deployment.strategy } : {}) };
}
