import { spawn } from 'node:child_process';
import type { ChildProcessWithoutNullStreams } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import path from 'node:path';
import type { FoundationFault, LifecycleState } from '../shared/contracts';
import type {
    LocalGameEvent,
    LocalGameEventCode,
    LocalGameListener,
    LocalGameProgressStage,
    LocalGameSaveSummary,
    LocalGameSnapshot,
    LocalGameStatus
} from '../shared/local-game-contracts';
import { isInstanceId, isRecord } from '../shared/validation';
import { parseJsonBytes } from '../service/compatibility/json';
import {
    localGameConfigurationFault,
    readLocalGameConfiguration,
    type LocalGameConfigurationInput
} from './local-game-config';

const MAX_LINE_BYTES = 16 * 1024;
const MAX_EVENTS = 80;
const SHA256_PATTERN = /^[0-9a-f]{64}$/;
const FAILURE_CODE_PATTERN = /^[a-z][a-z0-9-]{0,63}$/;
const PROGRESS_ORDER: LocalGameProgressStage[] = ['checking', 'preparing', 'starting', 'binding', 'stopping'];

interface LocalGameOptions {
    configurationPath: string;
    spawn?: typeof spawn;
    startupTimeoutMs?: number;
    requestTimeoutMs?: number;
    exitTimeoutMs?: number;
}

interface PendingRequest {
    command: 'status' | 'shutdown';
    resolve: (value: LocalGameSnapshot) => void;
    reject: (error: LocalGameSupervisorError) => void;
    timer: ReturnType<typeof setTimeout>;
}

interface OwnedChild {
    process: ChildProcessWithoutNullStreams;
    ownerId: string;
    config: LocalGameConfigurationInput;
    buffer: Buffer;
    pending: Map<string, PendingRequest>;
    usedRequestIds: Set<string>;
    handshakeSeen: boolean;
    readyVerified: boolean;
    prestartFailureConfirmed: boolean;
    failed: boolean;
    failure: LocalGameSupervisorError | null;
    exited: boolean;
    stoppedReason: 'command' | 'ttl' | 'eof' | null;
    stoppedSnapshot: LocalGameSnapshot | null;
    baseline: LocalGameSnapshot | null;
    shutdownAcknowledged: boolean;
    shutdownResponse: boolean;
    shutdownRequestSent: boolean;
    lastProgressIndex: number;
    exitCode: number | null;
    resolveHandshake: (snapshot: LocalGameSnapshot) => void;
    rejectHandshake: (error: LocalGameSupervisorError) => void;
    handshake: Promise<LocalGameSnapshot>;
    exit: Promise<number | null>;
    resolveExit: (code: number | null) => void;
}

class LocalGameSupervisorError extends Error implements FoundationFault {
    readonly code: string;
    readonly detail: string;

    constructor(code: string, detail: string) {
        super(detail);
        this.name = 'LocalGameSupervisorError';
        this.code = code;
        this.detail = detail;
    }
}

function problem(code: string, detail: string): LocalGameSupervisorError {
    return new LocalGameSupervisorError(code, detail);
}

function exact(value: Record<string, unknown>, keys: string[]): boolean {
    return Object.keys(value).length === keys.length && Object.keys(value).every(key => keys.includes(key));
}

function validIsoUtc(value: unknown): value is string {
    if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)$/.test(value)) {
        return false;
    }
    return Number.isFinite(Date.parse(value));
}

function validSafeCount(value: unknown): value is number {
    return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}

function samePath(left: string, right: string): boolean {
    return process.platform === 'win32'
        ? left.toLocaleLowerCase('en-US') === right.toLocaleLowerCase('en-US')
        : left === right;
}

function cloneSave(save: LocalGameSaveSummary): LocalGameSaveSummary {
    return { verified: true, revision: save.revision, transactionCount: save.transactionCount, updatedAt: save.updatedAt };
}

function cloneSnapshot(snapshot: LocalGameSnapshot): LocalGameSnapshot {
    return {
        ...snapshot,
        listeners: snapshot.listeners.map(listener => ({ ...listener })),
        save: cloneSave(snapshot.save)
    };
}

function cloneEvent(event: LocalGameEvent): LocalGameEvent {
    return { ...event };
}

function faultFromPython(code: string): LocalGameSupervisorError {
    const details: Record<string, string> = {
        'manual-service-already-running': '另一个本地服务实例正在运行，请先在原窗口停止。',
        'service-port-in-use': '本地服务端口被占用，请关闭占用程序后重试。',
        'approved-file-changed': '已批准的启动文件发生变化，请更新本机配置后重试。',
        'owned-process-exited': '本地服务进程提前退出，请重试。',
        'owned-shutdown-failed': '本地服务未能确认正常停止，请检查运行记录。',
        'client-launcher-preview-failed': '客户端绑定预检未通过，请检查本机配置后重试。',
        'client-launcher-preview-invalid': '客户端绑定预检未通过，请检查本机配置后重试。'
    };
    if (!FAILURE_CODE_PATTERN.test(code)) return problem('LOCAL_GAME_CONTROL_INVALID', '本地服务控制协议无效。');
    return problem(code, details[code] ?? '本地服务启动失败，请检查配置后重试。');
}

function controlInvalid(): LocalGameSupervisorError {
    return problem('LOCAL_GAME_CONTROL_INVALID', '本地服务控制协议无效。');
}

function bytesFromChunk(chunk: Buffer | Uint8Array | string): Buffer {
    if (Buffer.isBuffer(chunk)) return chunk;
    if (typeof chunk === 'string') return Buffer.from(chunk, 'utf8');
    return Buffer.from(chunk);
}

/** Owns only the child process created for this window through its private pipes. */
export class LocalGameSupervisor {
    private child: OwnedChild | null = null;
    private operation: Promise<LocalGameStatus> | null = null;
    private initialization: Promise<LocalGameStatus> | null = null;
    private configuration: LocalGameConfigurationInput | null = null;
    private state: LifecycleState = 'CREATED';
    private ownerId: string | null = null;
    private configured = false;
    private phase: LocalGameProgressStage | null = null;
    private snapshot: LocalGameSnapshot | null = null;
    private snapshotVerified = false;
    private save: LocalGameSaveSummary | null = null;
    private lastError: FoundationFault | null = null;
    private ownedExitUnconfirmed = false;
    private readonly events: LocalGameEvent[] = [];

    constructor(private readonly options: LocalGameOptions) {}

    getStatus(): LocalGameStatus {
        const child = this.child;
        const serviceReady = this.state === 'READY' && Boolean(child?.readyVerified && !child.failed && !child.exited);
        const canStart = this.configured && this.operation === null && child === null
            && ['CREATED', 'STOPPED', 'FAILED'].includes(this.state);
        const canStop = serviceReady && this.operation === null;
        return {
            state: this.state,
            scope: 'local-game',
            serviceReady,
            businessReady: false,
            hallPassed: false,
            ownerId: this.ownerId,
            configured: this.configured,
            canStart,
            canStop,
            phase: this.phase,
            snapshot: this.snapshot ? cloneSnapshot(this.snapshot) : null,
            save: this.save ? cloneSave(this.save) : null,
            lastError: this.lastError ? { ...this.lastError } : null,
            events: this.events.map(cloneEvent)
        };
    }

    initialize(): Promise<LocalGameStatus> {
        if (this.child?.readyVerified && !this.child.failed && !this.child.exited) {
            return Promise.resolve(this.getStatus());
        }
        if (this.initialization) return this.initialization;
        const task = this.initializeInternal();
        this.initialization = task;
        void task.then(() => {
            if (this.initialization === task) this.initialization = null;
        }, () => {
            if (this.initialization === task) this.initialization = null;
        });
        return task;
    }

    start(): Promise<LocalGameStatus> {
        if (this.operation) return Promise.reject(problem('SERVICE_BUSY', '正在执行本地服务操作。'));
        if (this.state === 'READY' && this.child?.readyVerified && !this.child.failed && !this.child.exited) {
            return this.ownOperation(this.verifyStatus());
        }
        if (this.child) return Promise.reject(problem('LOCAL_GAME_OWNERSHIP_UNRESOLVED', '上一次本地服务尚未确认退出。'));
        return this.ownOperation(this.startInternal());
    }

    stop(): Promise<LocalGameStatus> {
        if (this.operation) return Promise.reject(problem('SERVICE_BUSY', '正在执行本地服务操作。'));
        return this.ownOperation(this.stopInternal());
    }

    refresh(): Promise<LocalGameStatus> {
        if (this.operation) return Promise.reject(problem('SERVICE_BUSY', '正在执行本地服务操作。'));
        const child = this.child;
        if (child?.readyVerified && !child.failed && !child.exited) {
            return this.ownOperation(this.verifyStatus());
        }
        if (child) return Promise.reject(problem('LOCAL_GAME_OWNERSHIP_UNRESOLVED', '上一次本地服务尚未确认退出。'));
        return this.ownOperation(this.refreshWithoutChild());
    }

    async shutdownForQuit(): Promise<void> {
        const pending = this.operation;
        if (pending) {
            try {
                await pending;
            } catch {
                // Preserve the failure while still attempting a verified cleanup below.
            }
        }
        const child = this.child;
        if (!child) {
            if (this.ownedExitUnconfirmed) {
                throw problem('LOCAL_GAME_EXIT_UNCONFIRMED', '本地服务尚未确认正常退出。');
            }
            return;
        }
        if (child.readyVerified && !child.failed && !child.exited && this.state === 'READY') {
            await this.stop();
            return;
        }
        let code: number | null;
        try {
            code = await this.withTimeout(child.exit, this.options.exitTimeoutMs ?? 10_000,
                'LOCAL_GAME_EXIT_TIMEOUT', '本地服务退出确认超时。');
        } catch {
            throw problem('LOCAL_GAME_EXIT_UNCONFIRMED', '本地服务尚未确认正常退出。');
        }
        if (this.hasConfirmedPrestartFailure(child, code)) return;
        if (this.hasFailedCleanupEvidence(child, code)) return;
        if (child.failed || child.stoppedReason !== 'eof' || code !== 0) {
            throw problem('LOCAL_GAME_EXIT_UNCONFIRMED', '本地服务尚未确认正常退出。');
        }
    }

    getOwnedLogDirectory(): string | null {
        return this.snapshotVerified ? this.snapshot?.outputDirectory ?? null : null;
    }

    private async initializeInternal(): Promise<LocalGameStatus> {
        try {
            const configuration = await readLocalGameConfiguration(this.options.configurationPath);
            this.configuration = configuration;
            const newlyConfigured = !this.configured;
            this.configured = true;
            this.save = cloneSave(configuration.save);
            if (newlyConfigured && !this.lastError) this.addEvent('success', 'LOCAL_GAME_CONFIGURED');
        } catch (error) {
            const fault = localGameConfigurationFault(error);
            this.configuration = null;
            this.configured = false;
            this.save = null;
            if (!this.child) this.setFailure(fault);
        }
        return this.getStatus();
    }

    private async refreshWithoutChild(): Promise<LocalGameStatus> {
        const status = await this.initialize();
        if (this.state !== 'FAILED') this.state = 'STOPPED';
        return status.state === this.state ? status : this.getStatus();
    }

    private ownOperation(task: Promise<LocalGameStatus>): Promise<LocalGameStatus> {
        let operation!: Promise<LocalGameStatus>;
        operation = task.then(status => {
            if (this.operation === operation) this.operation = null;
            return this.getStatus();
        }, error => {
            if (this.operation === operation) this.operation = null;
            throw error;
        });
        this.operation = operation;
        return operation;
    }

    private async startInternal(): Promise<LocalGameStatus> {
        this.state = 'PREFLIGHT';
        this.phase = 'checking';
        this.addEvent('info', 'LOCAL_GAME_STARTING');
        let child: OwnedChild | null = null;
        let configurationValidated = false;
        try {
            const configuration = await readLocalGameConfiguration(this.options.configurationPath);
            configurationValidated = true;
            this.configuration = configuration;
            this.configured = true;
            this.save = cloneSave(configuration.save);

            const ownerId = randomUUID();
            const spawnChild = this.options.spawn ?? spawn;
            const childProcess = spawnChild(configuration.pythonPath,
                ['-I', '-u', '-B', configuration.entryPoint, '--profile', configuration.profilePath,
                    '--desktop-control', ownerId], {
                    cwd: path.dirname(configuration.entryPoint),
                    shell: false,
                    windowsHide: true,
                    stdio: ['pipe', 'pipe', 'pipe']
                }) as ChildProcessWithoutNullStreams;
            let resolveHandshake!: (snapshot: LocalGameSnapshot) => void;
            let rejectHandshake!: (error: LocalGameSupervisorError) => void;
            const handshake = new Promise<LocalGameSnapshot>((resolve, reject) => {
                resolveHandshake = resolve;
                rejectHandshake = reject;
            });
            let resolveExit!: (code: number | null) => void;
            const exit = new Promise<number | null>(resolve => { resolveExit = resolve; });
            const ownedChild: OwnedChild = {
                process: childProcess,
                ownerId,
                config: configuration,
                buffer: Buffer.alloc(0),
                pending: new Map(),
                usedRequestIds: new Set(),
                handshakeSeen: false,
                readyVerified: false,
                prestartFailureConfirmed: false,
                failed: false,
                failure: null,
                exited: false,
                stoppedReason: null,
                stoppedSnapshot: null,
                baseline: null,
                shutdownAcknowledged: false,
                shutdownResponse: false,
                shutdownRequestSent: false,
                lastProgressIndex: -1,
                exitCode: null,
                resolveHandshake,
                rejectHandshake,
                handshake,
                exit,
                resolveExit
            };
            child = ownedChild;
            this.child = ownedChild;
            this.ownerId = ownerId;
            this.state = 'PREFLIGHT';
            childProcess.stdout.on('data', (chunk: Buffer | Uint8Array | string) => this.consume(ownedChild, bytesFromChunk(chunk)));
            childProcess.stderr.on('data', (chunk: Buffer | Uint8Array | string) => {
                if (this.child === ownedChild && !ownedChild.exited && bytesFromChunk(chunk).length > 0) {
                    ownedChild.prestartFailureConfirmed = false;
                    this.fail(ownedChild, problem('LOCAL_GAME_STDERR_UNEXPECTED', '本地服务输出了未预期的诊断信息，请检查配置后重试。'));
                }
            });
            childProcess.stdin.on('error', () => {
                this.fail(ownedChild, problem('LOCAL_GAME_PIPE_CLOSED', '本地服务控制管道已关闭。'));
            });
            childProcess.on('error', () => {
                this.fail(ownedChild, problem('LOCAL_GAME_SPAWN_FAILED', 'Python 本地服务无法启动。'));
            });
            childProcess.on('close', code => this.onClose(ownedChild, code));

            await this.withTimeout(ownedChild.handshake, this.options.startupTimeoutMs ?? 120_000,
                'LOCAL_GAME_READY_TIMEOUT', '本地服务启动等待超时。');
            if (this.child !== ownedChild || ownedChild.failed || ownedChild.exited || !ownedChild.handshakeSeen) {
                throw ownedChild.failure ?? problem('LOCAL_GAME_IDENTITY_UNVERIFIED', '本地服务身份尚未核实。');
            }
            const verified = await this.request(ownedChild, 'status');
            if (this.child !== ownedChild || ownedChild.failed || ownedChild.exited || !ownedChild.handshakeSeen
                || verified.state !== 'READY') {
                throw problem('LOCAL_GAME_IDENTITY_UNVERIFIED', '本地服务 READY 身份尚未核实。');
            }
            ownedChild.readyVerified = true;
            this.snapshot = cloneSnapshot(verified);
            this.snapshotVerified = true;
            this.save = cloneSave(verified.save);
            this.state = 'READY';
            this.ownedExitUnconfirmed = false;
            this.phase = null;
            this.ownerId = ownedChild.ownerId;
            this.lastError = null;
            this.addEvent('success', 'LOCAL_GAME_READY');
            return this.getStatus();
        } catch (error) {
            const failure: LocalGameSupervisorError = error instanceof LocalGameSupervisorError
                ? error
                : (() => {
                    const fault = localGameConfigurationFault(error);
                    return problem(fault.code, fault.detail);
                })();
            if (child && this.child === child && !child.exited) {
                this.fail(child, failure);
            } else if (!child || child.exited) {
                if (!configurationValidated) {
                    this.configuration = null;
                    this.configured = false;
                    this.save = null;
                }
                this.setFailure(failure);
            }
            throw failure;
        }
    }

    private async verifyStatus(): Promise<LocalGameStatus> {
        const child = this.child;
        if (!child?.readyVerified || child.failed || child.exited) {
            throw problem('LOCAL_GAME_IDENTITY_UNVERIFIED', '本地服务身份尚未核实。');
        }
        try {
            const snapshot = await this.request(child, 'status');
            if (snapshot.state !== 'READY' || this.child !== child || !child.readyVerified || child.failed || child.exited) {
                if (child.exited && this.state === 'STOPPED') return this.getStatus();
                throw problem('LOCAL_GAME_IDENTITY_UNVERIFIED', '本地服务身份核验失败。');
            }
            this.snapshot = cloneSnapshot(snapshot);
            this.snapshotVerified = true;
            this.save = cloneSave(snapshot.save);
            this.state = 'READY';
            this.phase = null;
            return this.getStatus();
        } catch (error) {
            if (child.exited && this.state === 'STOPPED') return this.getStatus();
            if (!child.exited && !child.failed) {
                this.fail(child, error instanceof LocalGameSupervisorError ? error : controlInvalid());
            }
            throw error;
        }
    }

    private async stopInternal(): Promise<LocalGameStatus> {
        const child = this.child;
        if (!child) {
            if (this.state !== 'FAILED') {
                this.state = 'STOPPED';
                this.phase = null;
                this.ownerId = null;
            }
            return this.getStatus();
        }
        if (!child.readyVerified || child.failed || child.exited) {
            throw problem('LOCAL_GAME_IDENTITY_UNVERIFIED', '本地服务身份尚未核实，不能发送停止命令。');
        }
        try {
            await this.request(child, 'status');
            this.state = 'DRAINING';
            this.phase = 'stopping';
            this.addEvent('info', 'LOCAL_GAME_STOPPING');
            await this.request(child, 'shutdown');
            child.shutdownAcknowledged = true;
            const code = await this.withTimeout(child.exit, this.options.exitTimeoutMs ?? 10_000,
                'LOCAL_GAME_EXIT_TIMEOUT', '本地服务退出确认超时。');
            if (code !== 0 || child.stoppedReason !== 'command' || !child.shutdownResponse) {
                throw problem('LOCAL_GAME_EXIT_UNCONFIRMED', '本地服务尚未确认正常停止。');
            }
            return this.getStatus();
        } catch (error) {
            if (!child.exited && !child.failed) {
                this.fail(child, error instanceof LocalGameSupervisorError ? error : controlInvalid());
            }
            throw error;
        }
    }

    private request(child: OwnedChild, command: 'status' | 'shutdown'): Promise<LocalGameSnapshot> {
        if (this.child !== child || child.failed || child.exited || !child.handshakeSeen) {
            return Promise.reject(problem('LOCAL_GAME_IDENTITY_UNVERIFIED', '没有可用的本地服务控制通道。'));
        }
        if (child.pending.size > 0) return Promise.reject(problem('SERVICE_BUSY', '本地服务已有控制请求等待响应。'));
        const requestId = randomUUID();
        if (!isInstanceId(requestId) || child.usedRequestIds.has(requestId)) {
            return Promise.reject(controlInvalid());
        }
        child.usedRequestIds.add(requestId);
        if (command === 'shutdown') child.shutdownRequestSent = true;
        return new Promise((resolve, reject) => {
            const timer = setTimeout(() => {
                const error = problem('LOCAL_GAME_REQUEST_TIMEOUT', '本地服务控制请求等待超时。');
                this.fail(child, error);
            }, this.options.requestTimeoutMs ?? 10_000);
            child.pending.set(requestId, { command, resolve, reject, timer });
            try {
                child.process.stdin.write(`${JSON.stringify({ version: 1, ownerId: child.ownerId, requestId, command })}\n`);
            } catch {
                this.fail(child, problem('LOCAL_GAME_PIPE_CLOSED', '本地服务控制管道已关闭。'));
            }
        });
    }

    private consume(child: OwnedChild, chunk: Buffer): void {
        if (this.child !== child || child.exited) return;
        if (child.failed) {
            this.consumeFailedCleanup(child, chunk);
            return;
        }
        child.buffer = Buffer.concat([child.buffer, chunk]);
        for (;;) {
            const newline = child.buffer.indexOf(10);
            if (newline < 0) {
                if (child.buffer.length > MAX_LINE_BYTES) this.fail(child, controlInvalid());
                return;
            }
            if (newline > MAX_LINE_BYTES) {
                const trailing = child.buffer.subarray(newline + 1);
                this.fail(child, controlInvalid());
                if (trailing.length > 0) this.consumeFailedCleanup(child, trailing);
                return;
            }
            const line = child.buffer.subarray(0, newline);
            child.buffer = child.buffer.subarray(newline + 1);
            try {
                const value = parseJsonBytes(line, 'LOCAL_GAME_CONTROL_INVALID', 'local game control message');
                this.acceptRecord(child, value);
            } catch (error) {
                const trailing = child.buffer;
                this.fail(child, error instanceof LocalGameSupervisorError ? error : controlInvalid());
                if (trailing.length > 0) this.consumeFailedCleanup(child, trailing);
                return;
            }
            if (child.failed) return;
        }
    }

    private consumeFailedCleanup(child: OwnedChild, chunk: Buffer): void {
        if (this.child !== child || child.exited || child.stoppedSnapshot) return;
        if (child.prestartFailureConfirmed && chunk.length > 0) {
            child.prestartFailureConfirmed = false;
            return;
        }
        if (!child.handshakeSeen) return;
        child.buffer = Buffer.concat([child.buffer, chunk]);
        for (;;) {
            const newline = child.buffer.indexOf(10);
            if (newline < 0) {
                if (child.buffer.length > MAX_LINE_BYTES) child.buffer = Buffer.alloc(0);
                return;
            }
            if (newline > MAX_LINE_BYTES) {
                child.buffer = child.buffer.subarray(newline + 1);
                continue;
            }
            const line = child.buffer.subarray(0, newline);
            child.buffer = child.buffer.subarray(newline + 1);
            try {
                const value = parseJsonBytes(line, 'LOCAL_GAME_CONTROL_INVALID', 'local game cleanup message');
                if (isRecord(value) && value.kind === 'stopped') this.acceptFailedCleanupStopped(child, value);
            } catch {
                // Cleanup evidence is accepted only from a complete, valid stopped record.
            }
            if (child.stoppedSnapshot) return;
        }
    }

    private acceptFailedCleanupStopped(child: OwnedChild, value: Record<string, unknown>): void {
        if (!exact(value, ['kind', 'version', 'ownerId', 'snapshot', 'reason'])
            || value.kind !== 'stopped' || value.version !== 1 || value.ownerId !== child.ownerId
            || child.stoppedSnapshot || !child.handshakeSeen
            || !['command', 'ttl', 'eof'].includes(String(value.reason))) {
            return;
        }
        const reason = value.reason as 'command' | 'ttl' | 'eof';
        if (reason === 'command' && !child.shutdownRequestSent) return;
        try {
            const snapshot = this.validateSnapshot(value.snapshot, child, 'STOPPED');
            child.stoppedReason = reason;
            child.stoppedSnapshot = snapshot;
        } catch {
            // A mismatched phase identity is not proof that resources were released.
        }
    }

    private acceptRecord(child: OwnedChild, value: unknown): void {
        if (!isRecord(value) || value.version !== 1 || value.ownerId !== child.ownerId
            || typeof value.kind !== 'string') {
            throw controlInvalid();
        }
        switch (value.kind) {
            case 'progress':
                this.acceptProgress(child, value);
                return;
            case 'ready':
                this.acceptReady(child, value);
                return;
            case 'response':
                this.acceptResponse(child, value);
                return;
            case 'stopped':
                this.acceptStopped(child, value);
                return;
            case 'failure':
                if (!exact(value, ['kind', 'version', 'ownerId', 'code'])
                    || typeof value.code !== 'string' || !FAILURE_CODE_PATTERN.test(value.code)) {
                    throw controlInvalid();
                }
                child.prestartFailureConfirmed = !child.handshakeSeen
                    && child.lastProgressIndex >= 0
                    && child.lastProgressIndex < PROGRESS_ORDER.indexOf('starting');
                throw faultFromPython(value.code);
            default:
                throw controlInvalid();
        }
    }

    private acceptProgress(child: OwnedChild, value: Record<string, unknown>): void {
        if (!exact(value, ['kind', 'version', 'ownerId', 'stage', 'at'])
            || typeof value.stage !== 'string' || !PROGRESS_ORDER.includes(value.stage as LocalGameProgressStage)
            || !validIsoUtc(value.at)) {
            throw controlInvalid();
        }
        const stage = value.stage as LocalGameProgressStage;
        const index = PROGRESS_ORDER.indexOf(stage);
        if (index < child.lastProgressIndex || (child.lastProgressIndex >= 0 && index > child.lastProgressIndex + 1)
            || (child.handshakeSeen && stage !== 'stopping')) {
            throw controlInvalid();
        }
        child.lastProgressIndex = index;
        this.phase = stage;
        if (stage === 'stopping') {
            this.state = 'DRAINING';
            this.addEvent('info', 'LOCAL_GAME_PROGRESS_STOPPING');
        } else {
            if (this.state !== 'FAILED') this.state = 'PREFLIGHT';
            const codes: Record<Exclude<LocalGameProgressStage, 'stopping'>, LocalGameEventCode> = {
                checking: 'LOCAL_GAME_PROGRESS_CHECKING',
                preparing: 'LOCAL_GAME_PROGRESS_PREPARING',
                starting: 'LOCAL_GAME_PROGRESS_STARTING',
                binding: 'LOCAL_GAME_PROGRESS_BINDING'
            };
            this.addEvent('info', codes[stage]);
        }
    }

    private acceptReady(child: OwnedChild, value: Record<string, unknown>): void {
        if (!exact(value, ['kind', 'version', 'ownerId', 'snapshot']) || child.handshakeSeen || child.stoppedReason) {
            throw controlInvalid();
        }
        const snapshot = this.validateSnapshot(value.snapshot, child, 'READY');
        child.handshakeSeen = true;
        child.baseline = snapshot;
        child.resolveHandshake(cloneSnapshot(snapshot));
    }

    private acceptResponse(child: OwnedChild, value: Record<string, unknown>): void {
        if (!exact(value, ['kind', 'version', 'ownerId', 'requestId', 'result'])
            || typeof value.requestId !== 'string' || !isInstanceId(value.requestId)
            || !isRecord(value.result) || !exact(value.result, ['ok', 'value']) || value.result.ok !== true) {
            throw controlInvalid();
        }
        const pending = child.pending.get(value.requestId);
        if (!pending) throw controlInvalid();
        const expectedState = pending.command === 'status' ? 'READY' : 'STOPPED';
        const snapshot = this.validateSnapshot(value.result.value, child, expectedState);
        if (pending.command === 'shutdown'
            && (!child.stoppedSnapshot || child.stoppedReason !== 'command'
                || !this.sameSnapshotIdentity(snapshot, child.stoppedSnapshot))) {
            throw controlInvalid();
        }
        if (pending.command === 'status' && child.stoppedReason !== null) throw controlInvalid();
        child.pending.delete(value.requestId);
        clearTimeout(pending.timer);
        if (pending.command === 'shutdown') {
            child.shutdownAcknowledged = true;
            child.shutdownResponse = true;
        }
        pending.resolve(cloneSnapshot(snapshot));
    }

    private acceptStopped(child: OwnedChild, value: Record<string, unknown>): void {
        if (!exact(value, ['kind', 'version', 'ownerId', 'snapshot', 'reason']) || child.stoppedReason
            || !['command', 'ttl', 'eof'].includes(String(value.reason)) || !child.handshakeSeen) {
            throw controlInvalid();
        }
        const reason = value.reason as 'command' | 'ttl' | 'eof';
        if ((reason === 'command' && ![...child.pending.values()].some(pending => pending.command === 'shutdown'))
            || (reason !== 'command' && [...child.pending.values()].some(pending => pending.command === 'shutdown'))) {
            throw controlInvalid();
        }
        const snapshot = this.validateSnapshot(value.snapshot, child, 'STOPPED');
        child.stoppedReason = reason;
        child.stoppedSnapshot = snapshot;
        if (this.snapshotVerified && this.snapshot?.instanceId === snapshot.instanceId) {
            this.snapshot = cloneSnapshot(snapshot);
            this.save = cloneSave(snapshot.save);
        }
        this.state = 'DRAINING';
        this.phase = 'stopping';
        if (reason === 'ttl') this.addEvent('warning', 'LOCAL_GAME_EXPIRED');
    }

    private validateSnapshot(value: unknown, child: OwnedChild, expectedState: 'READY' | 'STOPPED'): LocalGameSnapshot {
        const fields = ['state', 'scope', 'serviceReady', 'businessReady', 'hallPassed', 'instanceId',
            'manifestSha256', 'profileSha256', 'startedAt', 'expiresAt', 'outputDirectory', 'listeners', 'save'];
        if (!isRecord(value) || !exact(value, fields) || value.state !== expectedState || value.scope !== 'local-game'
            || value.serviceReady !== (expectedState === 'READY') || value.businessReady !== false || value.hallPassed !== false
            || typeof value.instanceId !== 'string' || !isInstanceId(value.instanceId) || value.instanceId === child.ownerId
            || typeof value.manifestSha256 !== 'string' || !SHA256_PATTERN.test(value.manifestSha256)
            || value.profileSha256 !== child.config.profileSha256 || !validIsoUtc(value.startedAt)
            || !validIsoUtc(value.expiresAt) || Date.parse(value.expiresAt) <= Date.parse(value.startedAt)
            || typeof value.outputDirectory !== 'string' || !path.isAbsolute(value.outputDirectory)
            || value.outputDirectory.includes('\0') || value.outputDirectory.split(/[\\/]/).some(part => part === '..')
            || path.resolve(value.outputDirectory) !== value.outputDirectory || !Array.isArray(value.listeners)
            || value.listeners.length !== 3 || !isRecord(value.save)) {
            throw controlInvalid();
        }
        const expectedOutput = path.resolve(child.config.repositoryRoot, 'qa', 'h05',
            'local-token-login-20261014-a', `initialization-login-manual-${value.instanceId}`);
        if (!samePath(value.outputDirectory, expectedOutput)) throw controlInvalid();

        const listenerMap = new Map<string, LocalGameListener>();
        const listenerPorts = new Set<number>();
        for (const row of value.listeners) {
            if (!isRecord(row) || !exact(row, ['capability', 'address', 'port', 'ready'])
                || !['sdk', 'gateway', 'authentication'].includes(String(row.capability))
                || row.address !== '127.0.0.1' || typeof row.port !== 'number' || !Number.isInteger(row.port)
                || row.port < 1 || row.port > 65535 || row.ready !== (expectedState === 'READY')
                || listenerMap.has(String(row.capability)) || listenerPorts.has(row.port)) {
                throw controlInvalid();
            }
            listenerMap.set(String(row.capability), row as unknown as LocalGameListener);
            listenerPorts.add(row.port);
        }
        const expectedListeners = child.config.listeners;
        if (listenerMap.size !== 3 || expectedListeners.some(expected => {
            const actual = listenerMap.get(expected.capability);
            return !actual || actual.address !== expected.address || actual.port !== expected.port;
        })) {
            throw controlInvalid();
        }

        if (!exact(value.save, ['verified', 'revision', 'transactionCount', 'updatedAt'])
            || value.save.verified !== true || !validSafeCount(value.save.revision)
            || !validSafeCount(value.save.transactionCount) || !validIsoUtc(value.save.updatedAt)) {
            throw controlInvalid();
        }
        const snapshot: LocalGameSnapshot = {
            state: expectedState,
            scope: 'local-game',
            serviceReady: expectedState === 'READY',
            businessReady: false,
            hallPassed: false,
            instanceId: value.instanceId,
            manifestSha256: value.manifestSha256,
            profileSha256: value.profileSha256 as string,
            startedAt: value.startedAt,
            expiresAt: value.expiresAt,
            outputDirectory: value.outputDirectory,
            listeners: [...listenerMap.values()].map(listener => ({ ...listener })),
            save: {
                verified: true,
                revision: value.save.revision,
                transactionCount: value.save.transactionCount,
                updatedAt: value.save.updatedAt
            }
        };
        if (child.baseline && !this.sameSnapshotIdentity(snapshot, child.baseline)) throw controlInvalid();
        if (!child.baseline && expectedState !== 'READY') throw controlInvalid();
        if (!child.baseline) child.baseline = cloneSnapshot(snapshot);
        return snapshot;
    }

    private sameSnapshotIdentity(left: LocalGameSnapshot, right: LocalGameSnapshot): boolean {
        return left.instanceId === right.instanceId
            && left.manifestSha256 === right.manifestSha256
            && left.profileSha256 === right.profileSha256
            && left.startedAt === right.startedAt
            && left.expiresAt === right.expiresAt
            && samePath(left.outputDirectory, right.outputDirectory)
            && left.listeners.length === right.listeners.length
            && left.listeners.every(listener => right.listeners.some(other => other.capability === listener.capability
                && other.address === listener.address && other.port === listener.port));
    }

    private onClose(child: OwnedChild, code: number | null): void {
        if (child.exited) return;
        child.exited = true;
        child.exitCode = code;
        child.resolveExit(code);
        if (!child.handshakeSeen) child.rejectHandshake(problem('LOCAL_GAME_PROCESS_EXITED', '本地服务未完成身份确认。'));
        for (const pending of child.pending.values()) {
            clearTimeout(pending.timer);
            pending.reject(problem('LOCAL_GAME_PROCESS_EXITED', '本地服务控制进程已退出。'));
        }
        child.pending.clear();

        const normalStop = !child.failed && code === 0 && child.stoppedSnapshot !== null
            && ((child.stoppedReason === 'command' && child.shutdownAcknowledged && child.shutdownResponse)
                || child.stoppedReason === 'ttl' || child.stoppedReason === 'eof');
        const failedCleanup = this.hasFailedCleanupEvidence(child, code);
        const prestartFailure = this.hasConfirmedPrestartFailure(child, code);
        if (this.child === child) {
            this.child = null;
            this.ownerId = null;
            this.phase = null;
            if (normalStop) {
                this.ownedExitUnconfirmed = false;
                if (child.stoppedSnapshot && this.snapshotVerified
                    && this.snapshot?.instanceId === child.stoppedSnapshot.instanceId) {
                    this.snapshot = cloneSnapshot(child.stoppedSnapshot);
                    this.save = cloneSave(child.stoppedSnapshot.save);
                }
                this.state = 'STOPPED';
                if (child.stoppedReason === 'command') this.addEvent('success', 'LOCAL_GAME_STOPPED');
                else if (child.stoppedReason !== 'ttl') this.addEvent('info', 'LOCAL_GAME_STOPPED');
            } else if (failedCleanup) {
                this.ownedExitUnconfirmed = false;
                if (child.stoppedSnapshot && this.snapshotVerified
                    && this.snapshot?.instanceId === child.stoppedSnapshot.instanceId) {
                    this.snapshot = cloneSnapshot(child.stoppedSnapshot);
                    this.save = cloneSave(child.stoppedSnapshot.save);
                }
            } else if (prestartFailure) {
                this.ownedExitUnconfirmed = false;
            } else {
                this.ownedExitUnconfirmed = true;
                if (!child.failed) this.setFailure(problem('LOCAL_GAME_EXIT_UNCONFIRMED', '本地服务退出时未提供正常停止证据。'));
            }
        }
    }

    private hasFailedCleanupEvidence(child: OwnedChild, code: number | null): boolean {
        return child.failed && child.exited && code === 0 && child.handshakeSeen
            && child.stoppedSnapshot !== null
            && (child.stoppedReason === 'eof' || child.stoppedReason === 'ttl'
                || (child.stoppedReason === 'command' && child.shutdownRequestSent));
    }

    private hasConfirmedPrestartFailure(child: OwnedChild, code: number | null): boolean {
        return child.failed && child.exited && code === 1 && child.prestartFailureConfirmed
            && !child.handshakeSeen && child.stoppedSnapshot === null
            && child.lastProgressIndex >= 0
            && child.lastProgressIndex < PROGRESS_ORDER.indexOf('starting');
    }

    private fail(child: OwnedChild, error: LocalGameSupervisorError): void {
        if (this.child !== child || child.exited || child.failed) return;
        child.failed = true;
        child.failure = error;
        child.readyVerified = false;
        this.setFailure(error);
        child.rejectHandshake(error);
        for (const pending of child.pending.values()) {
            clearTimeout(pending.timer);
            pending.reject(error);
        }
        child.pending.clear();
        child.buffer = Buffer.alloc(0);
        try {
            child.process.stdin.end();
        } catch {
            // Closing the owned pipe is the only permitted cooperative cancellation.
        }
    }

    private setFailure(error: FoundationFault): void {
        this.state = 'FAILED';
        this.phase = null;
        this.lastError = { code: error.code, detail: error.detail };
        this.addEvent('error', 'LOCAL_GAME_FAILED');
    }

    private addEvent(level: LocalGameEvent['level'], code: LocalGameEventCode): void {
        this.events.push({ id: randomUUID(), at: new Date().toISOString(), level, code });
        if (this.events.length > MAX_EVENTS) this.events.splice(0, this.events.length - MAX_EVENTS);
    }

    private async withTimeout<T>(promise: Promise<T>, timeoutMs: number, code: string, detail: string): Promise<T> {
        let timer: ReturnType<typeof setTimeout> | undefined;
        try {
            return await Promise.race([promise, new Promise<T>((_resolve, reject) => {
                timer = setTimeout(() => reject(problem(code, detail)), timeoutMs);
            })]);
        } finally {
            clearTimeout(timer);
        }
    }
}
