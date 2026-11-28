import { spawn } from 'node:child_process';
import type { ChildProcessWithoutNullStreams } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import path from 'node:path';
import type { FoundationFault, LifecycleState } from '../shared/contracts';
import {
    gmErrorDetail,
    isGmErrorCode,
    isGmReceipt,
    isGmView,
    normalizeGmSendRequest,
    type GmControlPayload,
    type GmReceipt,
    type GmSendRequest,
    type GmView
} from '../shared/gm-contracts';
import {
    gmOrderErrorDetail,
    isGmOrderCatalog,
    isGmOrderErrorCode,
    isGmOrderReceipt,
    normalizeGmOrderRequest,
    type GmOrderCatalog,
    type GmOrderReceipt,
    type GmOrderRequest,
} from '../shared/gm-order-contracts';
import type {
    LocalGameEvent,
    LocalGameEventCode,
    LocalGameListener,
    LocalGameProgressStage,
    LocalGameSaveSummary,
    LocalGameSnapshot,
    LocalGameStatus
} from '../shared/local-game-contracts';
import {
    isRequestLogPage,
    normalizeRequestLogQuery,
    REQUEST_LOG_CACHE_LIMIT,
    REQUEST_LOG_PAGE_LIMIT,
    type RequestLogEntry,
    type RequestLogPage,
    type RequestLogQuery
} from '../shared/request-log-contracts';
import { isInstanceId, isRecord } from '../shared/validation';
import { parseJsonBytes } from '../service/compatibility/json';
import {
    localGameConfigurationFault,
    readLocalGameConfiguration,
    type LocalGameConfigurationInput
} from './local-game-config';

// Owned response frames include the bounded mail item catalog; input stays small.
const MAX_LINE_BYTES = 1024 * 1024;
const MAX_EVENTS = 80;
const REQUEST_DRAIN_TIMEOUT_MS = 2_000;
const MAX_USED_REQUEST_IDS = 8_192;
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
    command: 'status' | 'shutdown' | 'gm' | 'requests';
    gmPayload?: GmControlPayload;
    requestsPayload?: RequestLogQuery;
    resolve: (value: unknown) => void;
    reject: (error: LocalGameSupervisorError) => void;
    timer: ReturnType<typeof setTimeout>;
}

interface IgnoredRequest {
    command: 'requests';
    payload: RequestLogQuery;
}

interface OwnedChild {
    process: ChildProcessWithoutNullStreams;
    ownerId: string;
    config: LocalGameConfigurationInput;
    buffer: Buffer;
    pending: Map<string, PendingRequest>;
    ignoredRequests: Map<string, IgnoredRequest>;
    usedRequestIds: Set<string>;
    handshakeSeen: boolean;
    readyVerified: boolean;
    prestartFailureConfirmed: boolean;
    startupCleanup: boolean;
    startupFailureRecord: boolean;
    startupProgressSeen: boolean;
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

function cloneGmView(view: GmView): GmView {
    return {
        revision: view.revision,
        items: view.items.map(item => ({ ...item })),
        characters: view.characters.map(character => ({ ...character })),
        history: view.history.map(entry => ({ ...entry }))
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
    private operation: Promise<unknown> | null = null;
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
    private gmViewCache: GmView | null = null;
    private readonly events: LocalGameEvent[] = [];
    private requestLogInstanceId: string | null = null;
    private requestLogControllerCursor = 0;
    private readonly requestLogEntries: RequestLogEntry[] = [];
    private requestRead: Promise<unknown> | null = null;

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
        return this.ownOperation(this.waitForRequestRead().then(() => this.stopInternal()));
    }

    refresh(): Promise<LocalGameStatus> {
        if (this.operation) return Promise.reject(problem('SERVICE_BUSY', '正在执行本地服务操作。'));
        return this.ownOperation(this.waitForRequestRead().then(() => {
            const child = this.child;
            if (child?.readyVerified && !child.failed && !child.exited) return this.verifyStatus();
            if (child) return Promise.reject(problem('LOCAL_GAME_OWNERSHIP_UNRESOLVED', '上一次本地服务尚未确认退出。'));
            return this.refreshWithoutChild();
        }));
    }

    gmView(): Promise<GmView> {
        if (this.operation) return Promise.reject(problem('SERVICE_BUSY', '正在执行本地服务操作。'));
        return this.ownOperation(this.waitForRequestRead().then(() => this.loadGmViewInternal()));
    }

    gmSend(request: GmSendRequest): Promise<GmReceipt> {
        if (this.operation) return Promise.reject(problem('SERVICE_BUSY', '正在执行本地服务操作。'));
        let normalized: GmSendRequest;
        try {
            normalized = normalizeGmSendRequest(request);
        } catch (error) {
            return Promise.reject(error);
        }
        return this.ownOperation(this.waitForRequestRead().then(() => this.sendGmInternal(normalized)));
    }

    gmOrder(request: GmOrderRequest): Promise<GmOrderCatalog | GmOrderReceipt> {
        if (this.operation) return Promise.reject(problem('SERVICE_BUSY', '正在执行本地服务操作。'));
        let normalized: GmOrderRequest;
        try {
            normalized = normalizeGmOrderRequest(request);
        } catch (error) {
            return Promise.reject(error);
        }
        return this.ownOperation(this.waitForRequestRead().then(() => this.runGmOrderInternal(normalized)));
    }

    getRequests(query: RequestLogQuery): Promise<RequestLogPage> {
        let normalized: RequestLogQuery;
        try {
            normalized = normalizeRequestLogQuery(query);
        } catch (error) {
            return Promise.reject(error);
        }
        if (this.requestRead) {
            return this.requestRead.then(() => this.requestLogPage(normalized), () => this.requestLogPage(normalized));
        }
        const child = this.child;
        if (!child?.readyVerified || child.failed || child.exited || this.state !== 'READY'
            || this.operation || child.pending.size > 0 || this.requestLogInstanceId !== child.baseline?.instanceId) {
            return Promise.resolve(this.requestLogPage(normalized));
        }
        const task = this.readRequestPage(child).then(() => this.requestLogPage(normalized));
        this.requestRead = task;
        void task.then(() => {
            if (this.requestRead === task) this.requestRead = null;
        }, () => {
            if (this.requestRead === task) this.requestRead = null;
        });
        return task;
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

    private waitForRequestRead(): Promise<void> {
        return this.requestRead?.then(() => undefined, () => undefined) ?? Promise.resolve();
    }

    private requestLogPage(query: RequestLogQuery): RequestLogPage {
        const available = this.requestLogEntries.filter((entry) => entry.id > query.after);
        const entries = available.slice(0, query.limit).map((entry) => ({ ...entry }));
        let dropped = 0;
        let previousId = query.after;
        for (const entry of entries) {
            dropped += Math.max(0, entry.id - previousId - 1);
            previousId = entry.id;
        }
        if (entries.length === 0) {
            const nextCursor = Math.max(query.after, this.requestLogControllerCursor);
            dropped = Math.max(0, nextCursor - query.after);
            return { entries, nextCursor, dropped };
        }
        return { entries, nextCursor: entries[entries.length - 1]!.id, dropped };
    }

    private resetRequestLog(instanceId: string): void {
        this.requestLogInstanceId = instanceId;
        this.requestLogControllerCursor = 0;
        this.requestLogEntries.length = 0;
    }

    private async readRequestPage(child: OwnedChild): Promise<void> {
        if (this.child !== child || child.failed || child.exited || !child.readyVerified
            || this.requestLogInstanceId !== child.baseline?.instanceId || child.pending.size > 0) return;
        const query = { after: this.requestLogControllerCursor, limit: REQUEST_LOG_PAGE_LIMIT };
        const page = await this.request(child, 'requests', query);
        this.acceptRequestPage(child, page);
    }

    private acceptRequestPage(child: OwnedChild, page: RequestLogPage): void {
        if (this.child !== child || child.failed || child.exited
            || this.requestLogInstanceId !== child.baseline?.instanceId) return;
        this.requestLogControllerCursor = page.nextCursor;
        for (const entry of page.entries) {
            this.requestLogEntries.push({ ...entry });
        }
        if (this.requestLogEntries.length > REQUEST_LOG_CACHE_LIMIT) {
            this.requestLogEntries.splice(0, this.requestLogEntries.length - REQUEST_LOG_CACHE_LIMIT);
        }
    }

    private async drainRequestTelemetry(child: OwnedChild): Promise<void> {
        const deadline = Date.now() + REQUEST_DRAIN_TIMEOUT_MS;
        for (let index = 0; index < REQUEST_LOG_CACHE_LIMIT / REQUEST_LOG_PAGE_LIMIT + 1; index += 1) {
            const remainingMs = deadline - Date.now();
            if (remainingMs <= 0) return;
            const before = this.requestLogControllerCursor;
            const query = { after: before, limit: REQUEST_LOG_PAGE_LIMIT };
            const timeoutMs = Math.max(1, Math.min(this.options.requestTimeoutMs ?? 10_000, remainingMs));
            const page = await this.request(child, 'requests', query, timeoutMs);
            this.acceptRequestPage(child, page);
            if (page.entries.length < REQUEST_LOG_PAGE_LIMIT
                && (page.entries.length > 0 || page.nextCursor === before)) return;
            if (page.nextCursor <= before) return;
        }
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

    private ownOperation<T>(task: Promise<T>): Promise<T> {
        let operation!: Promise<T>;
        operation = task.then(status => {
            if (this.operation === operation) this.operation = null;
            return (isRecord(status) && status.scope === 'local-game' ? this.getStatus() : status) as T;
        }, error => {
            if (this.operation === operation) this.operation = null;
            throw error;
        });
        this.operation = operation;
        return operation;
    }

    private async startInternal(): Promise<LocalGameStatus> {
        this.state = 'PREFLIGHT';
        this.gmViewCache = null;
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
                ignoredRequests: new Map(),
                usedRequestIds: new Set(),
                handshakeSeen: false,
                readyVerified: false,
                prestartFailureConfirmed: false,
                startupCleanup: false,
                startupFailureRecord: false,
                startupProgressSeen: false,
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
                    ownedChild.startupCleanup = false;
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
            if (this.requestLogInstanceId !== verified.instanceId) this.resetRequestLog(verified.instanceId);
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

    private async loadGmViewInternal(): Promise<GmView> {
        const child = this.child;
        if (this.state !== 'READY' || !child?.readyVerified || child.failed || child.exited) {
            throw problem('gm-not-ready', gmErrorDetail('gm-not-ready'));
        }
        this.gmViewCache = null;
        const view = await this.request(child, 'gm', { action: 'view' }) as GmView;
        if (this.child !== child || !child.readyVerified || child.failed || child.exited || this.state !== 'READY') {
            throw problem('LOCAL_GAME_IDENTITY_UNVERIFIED', '本地服务身份尚未核实。');
        }
        this.gmViewCache = cloneGmView(view);
        return cloneGmView(view);
    }

    private async sendGmInternal(request: GmSendRequest): Promise<GmReceipt> {
        const child = this.child;
        const view = this.gmViewCache;
        if (this.state !== 'READY' || !child?.readyVerified || child.failed || child.exited) {
            throw problem('gm-not-ready', gmErrorDetail('gm-not-ready'));
        }
        if (!view) throw problem('gm-view-required', '请先刷新GM目录后再提交。');
        if (request.expectedRevision !== view.revision) {
            throw problem('gm-revision-conflict', gmErrorDetail('gm-revision-conflict'));
        }
        if (request.payload.kind === 'mail'
            && request.payload.attachments.some(attachment => !view.items.some(item => item.id === attachment.id))) {
            throw problem('gm-item-unsupported', gmErrorDetail('gm-item-unsupported'));
        }
        const messagePayload = request.payload;
        if (messagePayload.kind === 'message'
            && !view.characters.some(character => character.id === messagePayload.characterId)) {
            throw problem('gm-character-unsupported', gmErrorDetail('gm-character-unsupported'));
        }
        let receipt: GmReceipt;
        try {
            receipt = await this.request(child, 'gm', { action: 'send', ...request }) as GmReceipt;
        } catch (error) {
            if (error && typeof error === 'object' && 'code' in error
                && typeof (error as { code?: unknown }).code === 'string'
                && (error as { code: string }).code.startsWith('gm-')) {
                this.gmViewCache = null;
            }
            throw error;
        }
        this.gmViewCache = null;
        await this.verifyStatus();
        return receipt;
    }

    private async runGmOrderInternal(request: GmOrderRequest): Promise<GmOrderCatalog | GmOrderReceipt> {
        const child = this.child;
        if (this.state !== 'READY' || !child?.readyVerified || child.failed || child.exited) {
            throw problem('order-not-ready', gmOrderErrorDetail('order-not-ready'));
        }
        const result = await this.request(child, 'gm', { action: 'order', ...request });
        if (request.operation === 'purchase') {
            await this.verifyStatus();
            return result as GmOrderReceipt;
        }
        return result as GmOrderCatalog;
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
            try {
                await this.drainRequestTelemetry(child);
            } catch {
                // Request telemetry is best-effort and never blocks a verified shutdown.
            }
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

    private request(child: OwnedChild, command: 'status' | 'shutdown'): Promise<LocalGameSnapshot>;
    private request(child: OwnedChild, command: 'gm', payload: GmControlPayload): Promise<GmView | GmReceipt | GmOrderCatalog | GmOrderReceipt>;
    private request(child: OwnedChild, command: 'requests', payload: RequestLogQuery, timeoutMs?: number): Promise<RequestLogPage>;
    private request(
        child: OwnedChild,
        command: 'status' | 'shutdown' | 'gm' | 'requests',
        payload?: GmControlPayload | RequestLogQuery,
        timeoutMs?: number,
    ): Promise<unknown> {
        if (this.child !== child || child.failed || child.exited || !child.handshakeSeen) {
            return Promise.reject(problem('LOCAL_GAME_IDENTITY_UNVERIFIED', '没有可用的本地服务控制通道。'));
        }
        if ((command === 'gm' || command === 'requests') && !payload) return Promise.reject(controlInvalid());
        if (command === 'requests') {
            try {
                payload = normalizeRequestLogQuery(payload);
            } catch {
                return Promise.reject(controlInvalid());
            }
        }
        if (child.pending.size > 0) return Promise.reject(problem('SERVICE_BUSY', '本地服务已有控制请求等待响应。'));
        const requestId = randomUUID();
        if (!isInstanceId(requestId) || child.usedRequestIds.has(requestId)) {
            return Promise.reject(controlInvalid());
        }
        child.usedRequestIds.add(requestId);
        while (child.usedRequestIds.size > MAX_USED_REQUEST_IDS) {
            const oldestRequestId = child.usedRequestIds.keys().next().value;
            if (!oldestRequestId) break;
            child.usedRequestIds.delete(oldestRequestId);
        }
        if (command === 'shutdown') child.shutdownRequestSent = true;
        return new Promise<unknown>((resolve, reject) => {
            const timer = setTimeout(() => {
                const error = problem('LOCAL_GAME_REQUEST_TIMEOUT', '本地服务控制请求等待超时。');
                if (command === 'requests') {
                    child.pending.delete(requestId);
                    child.ignoredRequests.set(requestId, { command, payload: payload as RequestLogQuery });
                    while (child.ignoredRequests.size > 32) {
                        const oldestRequestId = child.ignoredRequests.keys().next().value;
                        if (!oldestRequestId) break;
                        child.ignoredRequests.delete(oldestRequestId);
                    }
                    reject(error);
                    return;
                }
                this.fail(child, error);
            }, timeoutMs ?? this.options.requestTimeoutMs ?? 10_000);
            child.pending.set(requestId, command === 'gm'
                ? { command, gmPayload: payload as GmControlPayload, resolve, reject, timer }
                : command === 'requests'
                    ? { command, requestsPayload: payload as RequestLogQuery, resolve, reject, timer }
                    : { command, resolve, reject, timer });
            try {
                const request = { version: 1, ownerId: child.ownerId, requestId, command,
                    ...(command === 'gm' || command === 'requests' ? { payload } : {}) };
                child.process.stdin.write(Buffer.from(`${JSON.stringify(request)}\n`, 'utf8'));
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
        if (child.startupCleanup && chunk.length > 0) child.startupCleanup = false;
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
        if (child.startupCleanup && value.kind !== 'failure') {
            child.startupCleanup = false;
            throw controlInvalid();
        }
        switch (value.kind) {
            case 'startup-cleaned':
                this.acceptStartupCleanup(child, value);
                return;
            case 'progress':
                this.acceptProgress(child, value);
                return;
            case 'ready':
                this.acceptReady(child, value);
                return;
            case 'response':
                this.acceptResponse(child, value, 'response');
                return;
            case 'gm-response':
                this.acceptResponse(child, value, 'gm-response');
                return;
            case 'requests-response':
                this.acceptRequestResponse(child, value);
                return;
            case 'stopped':
                this.acceptStopped(child, value);
                return;
            case 'failure':
                if (!exact(value, ['kind', 'version', 'ownerId', 'code'])
                    || typeof value.code !== 'string' || !FAILURE_CODE_PATTERN.test(value.code)) {
                    throw controlInvalid();
                }
                child.startupFailureRecord = child.startupCleanup;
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
        if (index < child.lastProgressIndex || (child.lastProgressIndex >= 0 && index > child.lastProgressIndex + 1 && stage !== 'stopping')
            || (child.handshakeSeen && stage !== 'stopping')) {
            throw controlInvalid();
        }
        child.lastProgressIndex = index;
        if (stage === 'starting') child.startupProgressSeen = true;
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

    private acceptStartupCleanup(child: OwnedChild, value: Record<string, unknown>): void {
        if (!exact(value, ['kind', 'version', 'ownerId', 'profileSha256', 'instanceId', 'manifestSha256',
                'listeners', 'cleanupKind', 'phaseExitCode']) || child.handshakeSeen || child.startupCleanup
            || !child.startupProgressSeen || child.lastProgressIndex !== PROGRESS_ORDER.indexOf('stopping')
            || value.profileSha256 !== child.config.profileSha256 || !isInstanceId(value.instanceId)
            || typeof value.manifestSha256 !== 'string' || !SHA256_PATTERN.test(value.manifestSha256)
            || !((value.cleanupKind === 'verified-phase-shutdown' && value.phaseExitCode === 0)
                || (value.cleanupKind === 'admission-rejected-no-listener' && value.phaseExitCode === 1))
            || !Array.isArray(value.listeners) || value.listeners.length !== 4
            || value.listeners.length !== child.config.listeners.length) throw controlInvalid();
        const seen = new Set<string>();
        for (const row of value.listeners) {
            if (!isRecord(row) || !exact(row, ['capability', 'address', 'port'])
                || typeof row.capability !== 'string' || row.address !== '127.0.0.1'
                || !Number.isInteger(row.port) || seen.has(row.capability)
                || !child.config.listeners.some(expected => expected.capability === row.capability
                    && expected.address === row.address && expected.port === row.port)) throw controlInvalid();
            seen.add(row.capability);
        }
        child.startupCleanup = true;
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

    private acceptResponse(
        child: OwnedChild,
        value: Record<string, unknown>,
        kind: 'response' | 'gm-response' | 'requests-response',
    ): void {
        if (!exact(value, ['kind', 'version', 'ownerId', 'requestId', 'result'])
            || value.kind !== kind
            || typeof value.requestId !== 'string' || !isInstanceId(value.requestId)
            || !isRecord(value.result)) {
            throw controlInvalid();
        }
        const pending = child.pending.get(value.requestId);
        if (!pending) {
            const ignored = child.ignoredRequests.get(value.requestId);
            if (kind !== 'requests-response' || !ignored || !exact(value.result, ['ok', 'value'])
                || value.result.ok !== true || !isRequestLogPage(value.result.value, ignored.payload)) {
                throw controlInvalid();
            }
            child.ignoredRequests.delete(value.requestId);
            return;
        }
        const expectedKind = pending.command === 'gm' ? 'gm-response'
            : pending.command === 'requests' ? 'requests-response' : 'response';
        if (kind !== expectedKind) throw controlInvalid();

        if (pending.command === 'gm') {
            const result = value.result;
            if (result.ok === false) {
                if (!exact(result, ['ok', 'error']) || !isRecord(result.error)
                    || !exact(result.error, ['code']) || !pending.gmPayload) {
                    throw controlInvalid();
                }
                const code = result.error.code;
                if (typeof code !== 'string') throw controlInvalid();
                const errorCodeIsValid = pending.gmPayload.action === 'order'
                    ? isGmOrderErrorCode(code)
                    : isGmErrorCode(code);
                if (!errorCodeIsValid) throw controlInvalid();
                child.pending.delete(value.requestId);
                clearTimeout(pending.timer);
                const detail = pending.gmPayload.action === 'order'
                    ? gmOrderErrorDetail(code)
                    : gmErrorDetail(code);
                pending.reject(problem(code, detail));
                return;
            }
            if (!exact(result, ['ok', 'value']) || result.ok !== true || !pending.gmPayload) {
                throw controlInvalid();
            }
            if (pending.gmPayload.action === 'view') {
                if (!isGmView(result.value)) throw controlInvalid();
                child.pending.delete(value.requestId);
                clearTimeout(pending.timer);
                pending.resolve(cloneGmView(result.value));
                return;
            }
            if (pending.gmPayload.action === 'order') {
                if (pending.gmPayload.operation === 'catalog') {
                    if (!isGmOrderCatalog(result.value)) throw controlInvalid();
                    child.pending.delete(value.requestId);
                    clearTimeout(pending.timer);
                    pending.resolve(result.value);
                    return;
                }
                if (!isGmOrderReceipt(result.value, pending.gmPayload.orderId, pending.gmPayload.productId)) {
                    throw controlInvalid();
                }
                child.pending.delete(value.requestId);
                clearTimeout(pending.timer);
                pending.resolve(result.value);
                return;
            }
            const sendPayload = pending.gmPayload.payload;
            if (!isGmReceipt(result.value, pending.gmPayload.operationId, sendPayload.kind)) throw controlInvalid();
            child.pending.delete(value.requestId);
            clearTimeout(pending.timer);
            pending.resolve({ ...result.value });
            return;
        }

        if (pending.command === 'requests') {
            if (!exact(value.result, ['ok', 'value']) || value.result.ok !== true
                || !pending.requestsPayload || !isRequestLogPage(value.result.value, pending.requestsPayload)) {
                throw controlInvalid();
            }
            child.pending.delete(value.requestId);
            clearTimeout(pending.timer);
            const page = value.result.value;
            pending.resolve({ entries: page.entries.map((entry) => ({ ...entry })),
                nextCursor: page.nextCursor, dropped: page.dropped });
            return;
        }

        if (!exact(value.result, ['ok', 'value']) || value.result.ok !== true) throw controlInvalid();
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

    private acceptRequestResponse(child: OwnedChild, value: unknown): void {
        try {
            this.acceptResponse(child, value as Record<string, unknown>, 'requests-response');
        } catch (error) {
            const id = isRecord(value) && typeof value.requestId === 'string' && isInstanceId(value.requestId)
                ? value.requestId
                : null;
            const pending = id ? child.pending.get(id) : undefined;
            if (pending && pending.command !== 'requests') throw error;
            if (pending?.command === 'requests') {
                child.pending.delete(id!);
                clearTimeout(pending.timer);
                pending.reject(error instanceof LocalGameSupervisorError ? error : controlInvalid());
                return;
            }
            if (id && child.ignoredRequests.delete(id)) return;
            const activeRequest = [...child.pending.entries()].find(([, request]) => request.command === 'requests');
            if (activeRequest) {
                child.pending.delete(activeRequest[0]);
                clearTimeout(activeRequest[1].timer);
                activeRequest[1].reject(error instanceof LocalGameSupervisorError ? error : controlInvalid());
                return;
            }
            if (child.pending.size > 0) throw error;
            // Late or malformed telemetry responses cannot invalidate service ownership.
        }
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
    }

    private validateSnapshot(value: unknown, child: OwnedChild, expectedState: 'READY' | 'STOPPED'): LocalGameSnapshot {
        const fields = ['state', 'scope', 'serviceReady', 'businessReady', 'hallPassed', 'instanceId',
            'manifestSha256', 'profileSha256', 'startedAt', 'expiresAt', 'outputDirectory', 'listeners', 'save'];
        const validExpiry = isRecord(value) && 'expiresAt' in value
            && (value.expiresAt === null || (validIsoUtc(value.expiresAt)
                && typeof value.startedAt === 'string'
                && Date.parse(value.expiresAt) > Date.parse(value.startedAt)));
        if (!isRecord(value) || !exact(value, fields) || value.state !== expectedState || value.scope !== 'local-game'
            || value.serviceReady !== (expectedState === 'READY') || value.businessReady !== false || value.hallPassed !== false
            || typeof value.instanceId !== 'string' || !isInstanceId(value.instanceId) || value.instanceId === child.ownerId
            || typeof value.manifestSha256 !== 'string' || !SHA256_PATTERN.test(value.manifestSha256)
            || value.profileSha256 !== child.config.profileSha256 || !validIsoUtc(value.startedAt)
            || !validExpiry
            || typeof value.outputDirectory !== 'string' || !path.isAbsolute(value.outputDirectory)
            || value.outputDirectory.includes('\0') || value.outputDirectory.split(/[\\/]/).some(part => part === '..')
            || path.resolve(value.outputDirectory) !== value.outputDirectory || !Array.isArray(value.listeners)
            || value.listeners.length !== child.config.listeners.length || !isRecord(value.save)) {
            throw controlInvalid();
        }
        const controlRoot = child.config.controlRoot ?? path.resolve(child.config.repositoryRoot, 'qa', 'h05',
            'local-token-login-20261014-a');
        const expectedOutput = path.resolve(controlRoot, `initialization-login-manual-${value.instanceId}`);
        if (!samePath(value.outputDirectory, expectedOutput)) throw controlInvalid();

        const listenerMap = new Map<string, LocalGameListener>();
        const listenerPorts = new Set<number>();
        for (const row of value.listeners) {
            if (!isRecord(row) || !exact(row, ['capability', 'address', 'port', 'ready'])
                || !['sdk', 'gateway', 'authentication', 'battle_udp'].includes(String(row.capability))
                || row.address !== '127.0.0.1' || typeof row.port !== 'number' || !Number.isInteger(row.port)
                || row.port < 1 || row.port > 65535 || row.ready !== (expectedState === 'READY')
                || listenerMap.has(String(row.capability)) || listenerPorts.has(row.port)) {
                throw controlInvalid();
            }
            listenerMap.set(String(row.capability), row as unknown as LocalGameListener);
            listenerPorts.add(row.port);
        }
        const expectedListeners = child.config.listeners;
        if (listenerMap.size !== expectedListeners.length || expectedListeners.some(expected => {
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
            expiresAt: value.expiresAt as string | null,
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
        const failedCleanup = this.hasFailedCleanupEvidence(child, code) || this.hasStartupCleanupEvidence(child, code);
        const prestartFailure = this.hasConfirmedPrestartFailure(child, code);
        if (this.child === child) {
            this.child = null;
            this.gmViewCache = null;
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

    private hasStartupCleanupEvidence(child: OwnedChild, code: number | null): boolean {
        return child.failed && child.exited && code === 1 && !child.handshakeSeen
            && child.startupCleanup && child.startupFailureRecord && child.buffer.length === 0;
    }

    private hasConfirmedPrestartFailure(child: OwnedChild, code: number | null): boolean {
        return child.failed && child.exited && code === 1 && child.prestartFailureConfirmed
            && !child.handshakeSeen && child.stoppedSnapshot === null
            && child.lastProgressIndex >= 0
            && child.lastProgressIndex < PROGRESS_ORDER.indexOf('starting');
    }

    private fail(child: OwnedChild, error: LocalGameSupervisorError): void {
        if (this.child !== child || child.exited || child.failed) return;
        if (!child.startupFailureRecord) child.startupCleanup = false;
        child.failed = true;
        child.failure = error;
        child.readyVerified = false;
        this.gmViewCache = null;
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
