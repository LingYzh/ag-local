import { createHash } from 'node:crypto';
import type { Stats } from 'node:fs';
import { open, lstat, realpath, type FileHandle } from 'node:fs/promises';
import path from 'node:path';
import type { FoundationFault } from '../shared/contracts';
import type { LocalGameListener, LocalGameSaveSummary } from '../shared/local-game-contracts';
import { isRecord } from '../shared/validation';
import { parseJsonBytes } from '../service/compatibility/json';

const MAX_CONFIG_BYTES = 4 * 1024;
const MAX_PROFILE_BYTES = 128 * 1024;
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
    listeners: Array<Pick<LocalGameListener, 'capability' | 'address' | 'port'>>;
    save: LocalGameSaveSummary;
}

export interface LocalClientConfiguration {
    launcherPath: string;
    powershellPath: string;
    repositoryRoot: string;
    profileSha256: string;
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

async function hashStableFile(filename: string, code: string): Promise<string> {
    const canonical = await assertCanonicalPath(filename, false, code);
    let handle: FileHandle | undefined;
    try {
        const before = await lstat(canonical);
        if (before.size < 0 || before.size > MAX_HASH_FILE_BYTES) reject(code, '本地服务文件大小无效。');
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
        if (!isRecord(profile) || !exact(profile, profileKeys) || profile.format_version !== 1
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
        if (!isRecord(settings) || settings.format_version !== 7 || typeof settings.path !== 'string'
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
        const save: LocalGameSaveSummary = {
            verified: true,
            revision: store.revision as number,
            transactionCount: store.role_transactions.length,
            updatedAt
        };

        return {
            configurationPath: configPath,
            profilePath,
            profileSha256: profileDigest,
            entryPoint,
            pythonPath,
            pythonSha256,
            repositoryRoot: entryRoot,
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
    return { launcherPath, powershellPath, repositoryRoot: configuration.repositoryRoot, profileSha256: configuration.profileSha256 };
}
