import { spawn as spawnProcess, type ChildProcess, type spawn } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import type { FoundationFault } from '../shared/contracts';
import type { LocalGameStatus } from '../shared/local-game-contracts';
import type { LocalClientState, LocalClientStatus } from '../shared/local-client-contracts';
import { isInstanceId, isRecord } from '../shared/validation';
import { parseJsonBytes } from '../service/compatibility/json';
import { readLocalClientConfiguration, type LocalClientConfiguration } from './local-game-config';

interface Options {
    configurationPath: string;
    getServiceStatus(): LocalGameStatus;
    refreshService(): Promise<LocalGameStatus>;
    ownerWindowHandle(): string;
    spawn?: typeof spawn;
    readConfiguration?: (path: string) => Promise<LocalClientConfiguration>;
}

interface OwnedLaunch {
    child: ChildProcess;
    operationId: string;
    instanceId: string;
    manifestSha256: string;
    stage: number;
    stages: readonly LocalClientState[];
    buffer: Buffer;
    bytes: number;
    invalid: boolean;
    started: boolean;
    terminal: 'cancelled' | 'closed' | 'failure' | null;
    mayHaveStarted: boolean;
    failure: FoundationFault | null;
}

const LOCKED: LocalClientState[] = ['checking', 'credentials', 'launching', 'running', 'unknown'];
const MAX_LINE = 16 * 1024;
const MAX_OUTPUT = 64 * 1024;
const SHA = /^[0-9a-f]{64}$/;
const FAILURE_DETAILS: Record<string, string> = {
    CLIENT_CREDENTIALS_INVALID: 'Windows 凭据未通过验证，请使用 AGLocalLab 账户重试。',
    CLIENT_LAUNCH_FAILED: '客户端未能启动，请检查本次实验环境与启动记录。',
    CLIENT_BINDING_CHANGED: '服务绑定已变化，请刷新服务状态后重试。',
    CLIENT_MONITOR_FAILED: '客户端退出状态未能核实，请保留服务并正常退出游戏。',
};

function problem(code: string, detail: string): FoundationFault {
    return { code, detail };
}

function exact(value: Record<string, unknown>, additional: string[]): boolean {
    const keys = ['kind', 'version', 'operationId', 'instanceId', 'manifestSha256', ...additional];
    return Object.keys(value).length === keys.length && Object.keys(value).every(key => keys.includes(key));
}

function utc(value: unknown): value is string {
    return typeof value === 'string' && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,7})?Z$/.test(value)
        && Number.isFinite(Date.parse(value));
}

/** Owns the launcher pipe and its lifecycle proof; it never kills game processes. */
export class LocalClientLauncher {
    private state: LocalClientState = 'idle';
    private child: OwnedLaunch | null = null;
    private operationId: string | null = null;
    private runId: string | null = null;
    private startedAt: string | null = null;
    private exitedAt: string | null = null;
    private lastError: FoundationFault | null = null;

    constructor(private readonly options: Options) {}

    blocksServiceShutdown(): boolean {
        return this.child !== null || LOCKED.includes(this.state);
    }

    canConfirmUnknownExit(): boolean {
        return this.state === 'unknown' && this.child === null;
    }

    assertServiceChangeAllowed(): void {
        if (this.blocksServiceShutdown()) {
            throw problem('CLIENT_STILL_ACTIVE', '请先正常退出游戏客户端，再停止服务或关闭管理窗口。');
        }
    }

    getStatus(): LocalClientStatus {
        const service = this.options.getServiceStatus();
        const blocked = this.blocksServiceShutdown();
        return {
            state: this.state,
            canLaunch: !blocked && service.state === 'READY' && service.serviceReady && service.canStop,
            blocksServiceShutdown: blocked,
            operationId: this.operationId,
            runId: this.runId,
            startedAt: this.startedAt,
            exitedAt: this.exitedAt,
            lastError: this.lastError ? { ...this.lastError } : null,
        };
    }

    async launch(): Promise<LocalClientStatus> {
        this.assertServiceChangeAllowed();
        this.state = 'checking';
        this.operationId = randomUUID();
        this.runId = null;
        this.startedAt = null;
        this.exitedAt = null;
        this.lastError = null;
        try {
            const service = await this.options.refreshService();
            const snapshot = service.snapshot;
            if (service.state !== 'READY' || !service.serviceReady || !service.canStop || !snapshot
                || !isInstanceId(snapshot.instanceId) || !SHA.test(snapshot.manifestSha256)) {
                throw problem('CLIENT_SERVICE_NOT_READY', '请先启动本窗口管理的本地服务，再启动客户端。');
            }
            const configuration = await (this.options.readConfiguration ?? readLocalClientConfiguration)(this.options.configurationPath);
            const current = this.options.getServiceStatus();
            if (configuration.profileSha256 !== snapshot.profileSha256 || !current.serviceReady || !current.canStop
                || current.snapshot?.instanceId !== snapshot.instanceId
                || current.snapshot.manifestSha256 !== snapshot.manifestSha256) {
                throw problem('CLIENT_BINDING_CHANGED', FAILURE_DETAILS.CLIENT_BINDING_CHANGED);
            }
            const ownerHandle = this.options.ownerWindowHandle();
            if (!/^[1-9]\d{0,19}$/.test(ownerHandle) || BigInt(ownerHandle) > 0xffffffffffffffffn) {
                throw problem('CLIENT_WINDOW_UNAVAILABLE', '管理窗口尚未就绪，请稍后重试。');
            }
            const spawnChild = this.options.spawn ?? spawnProcess;
            const child = spawnChild(configuration.powershellPath, [
                '-NoProfile', '-NonInteractive', '-STA', '-EP', 'Bypass', '-File', configuration.launcherPath,
                '-Mode', 'InitializationLogin', '-Desktop', '-OperationId', this.operationId!,
                '-ExpectedInstanceId', snapshot.instanceId, '-ExpectedManifestSha256', snapshot.manifestSha256,
                '-OwnerWindowHandle', ownerHandle,
                ...(configuration.deploymentStrategy === 'current-user-lightweight'
                    ? ['-ExpectedProfileSha256', configuration.profileSha256] : []),
                ...(configuration.deploymentPath && configuration.deploymentSha256
                    ? ['-DeploymentPath', configuration.deploymentPath, '-DeploymentSha256', configuration.deploymentSha256] : []),
            ], { cwd: configuration.repositoryRoot, shell: false, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
            const owned: OwnedLaunch = {
                child, operationId: this.operationId!, instanceId: snapshot.instanceId, manifestSha256: snapshot.manifestSha256,
                stage: 0, stages: configuration.deploymentStrategy === 'current-user-lightweight'
                    ? ['checking', 'launching'] : ['checking', 'credentials', 'launching'],
                buffer: Buffer.alloc(0), bytes: 0, invalid: false, started: false,
                terminal: null, mayHaveStarted: false, failure: null,
            };
            this.child = owned;
            child.stdout?.on('data', (bytes: Buffer) => this.receive(owned, bytes));
            // Drain without retaining or exposing native error text, which may contain private paths.
            child.stderr?.on('data', () => this.invalidate(owned));
            child.on('error', () => {
                if (this.child !== owned) return;
                if (child.pid === undefined && owned.stage === 0) {
                    owned.terminal = 'failure';
                    owned.failure = problem('CLIENT_LAUNCH_FAILED', FAILURE_DETAILS.CLIENT_LAUNCH_FAILED);
                } else {
                    this.invalidate(owned);
                }
            });
            child.on('close', (code, signal) => this.closed(owned, code, signal));
            return this.getStatus();
        } catch (error) {
            this.state = 'failed';
            const code = isRecord(error) && typeof error.code === 'string' ? error.code : '';
            this.lastError = code === 'CLIENT_SERVICE_NOT_READY'
                ? problem(code, '请先启动本窗口管理的本地服务，再启动客户端。')
                : code === 'CLIENT_BINDING_CHANGED'
                    ? problem(code, FAILURE_DETAILS[code])
                    : problem('CLIENT_LAUNCH_FAILED', '客户端启动条件未通过校验，请刷新并检查运行绑定。');
            throw this.lastError;
        }
    }

    private invalidate(owned: OwnedLaunch): void {
        if (this.child !== owned || owned.invalid) return;
        owned.invalid = true;
        this.state = 'unknown';
        this.lastError = problem('CLIENT_MONITOR_FAILED', FAILURE_DETAILS.CLIENT_MONITOR_FAILED);
    }

    private receive(owned: OwnedLaunch, bytes: Buffer): void {
        if (this.child !== owned || owned.invalid) return;
        owned.bytes += bytes.length;
        if (owned.bytes > MAX_OUTPUT) return this.invalidate(owned);
        owned.buffer = Buffer.concat([owned.buffer, bytes]);
        let end: number;
        while ((end = owned.buffer.indexOf(10)) !== -1) {
            let line = owned.buffer.subarray(0, end);
            owned.buffer = owned.buffer.subarray(end + 1);
            if (line.at(-1) === 13) line = line.subarray(0, -1);
            if (line.length === 0 || line.length > MAX_LINE) return this.invalidate(owned);
            try {
                this.message(owned, parseJsonBytes(line, 'CLIENT_PROTOCOL_INVALID', 'client lifecycle'));
            } catch {
                return this.invalidate(owned);
            }
        }
        if (owned.buffer.length > MAX_LINE) this.invalidate(owned);
    }

    private message(owned: OwnedLaunch, message: unknown): void {
        if (!isRecord(message) || message.version !== 1 || message.operationId !== owned.operationId
            || message.instanceId !== owned.instanceId || message.manifestSha256 !== owned.manifestSha256
            || owned.terminal !== null || owned.invalid) throw new Error('CLIENT_PROTOCOL_INVALID');
        if (message.kind === 'progress' && exact(message, ['stage'])) {
            if (message.stage !== owned.stages[owned.stage]) throw new Error('CLIENT_PROTOCOL_ORDER');
            this.state = owned.stages[owned.stage];
            owned.stage += 1;
            return;
        }
        if (message.kind === 'started' && exact(message, ['runId', 'startedAt']) && owned.stage === owned.stages.length
            && !owned.started && isInstanceId(message.runId) && utc(message.startedAt)) {
            owned.started = true;
            owned.mayHaveStarted = true;
            this.runId = message.runId;
            this.startedAt = message.startedAt;
            this.state = 'running';
            return;
        }
        if (message.kind === 'cancelled' && exact(message, []) && owned.stages.includes('credentials') && owned.stage === 2 && !owned.started) {
            owned.terminal = 'cancelled';
            return;
        }
        if (message.kind === 'closed' && exact(message, ['runId', 'startedAt', 'exitedAt', 'exitCode'])
            && owned.started && message.runId === this.runId && message.startedAt === this.startedAt
            && utc(message.exitedAt) && Date.parse(message.exitedAt) >= Date.parse(this.startedAt!)
            && typeof message.exitCode === 'number' && Number.isInteger(message.exitCode)
            && message.exitCode >= -2147483648 && message.exitCode <= 4294967295) {
            owned.terminal = 'closed';
            this.exitedAt = message.exitedAt;
            return;
        }
        if (message.kind === 'failure' && exact(message, ['code', 'mayHaveStarted'])
            && typeof message.code === 'string' && Object.hasOwn(FAILURE_DETAILS, message.code)
            && typeof message.mayHaveStarted === 'boolean' && !(owned.started && !message.mayHaveStarted)) {
            owned.terminal = 'failure';
            owned.mayHaveStarted = message.mayHaveStarted;
            owned.failure = problem(message.code, FAILURE_DETAILS[message.code]);
            if (message.mayHaveStarted) {
                this.state = 'unknown';
                this.lastError = owned.failure;
            }
            return;
        }
        throw new Error('CLIENT_PROTOCOL_INVALID');
    }

    private closed(owned: OwnedLaunch, code: number | null, signal: NodeJS.Signals | null): void {
        if (this.child !== owned) return;
        this.child = null;
        if (owned.invalid || owned.buffer.length !== 0 || signal !== null
            || (!owned.terminal) || (owned.terminal !== 'failure' && code !== 0)
            || (owned.terminal === 'failure' && code !== 1 && owned.child.pid !== undefined)) {
            this.state = 'unknown';
            this.lastError = problem('CLIENT_MONITOR_FAILED', FAILURE_DETAILS.CLIENT_MONITOR_FAILED);
            return;
        }
        if (owned.terminal === 'failure') {
            this.state = owned.mayHaveStarted ? 'unknown' : 'failed';
            this.lastError = owned.failure;
            return;
        }
        this.state = owned.terminal;
    }
}
