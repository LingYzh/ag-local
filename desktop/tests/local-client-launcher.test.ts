import { describe, expect, it, vi } from 'vitest';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';
import { randomUUID } from 'node:crypto';
import type { spawn } from 'node:child_process';
import type { LocalGameStatus } from '../src/shared/local-game-contracts';
import { LocalClientLauncher } from '../src/main/local-client-launcher';
import type { LocalClientConfiguration } from '../src/main/local-game-config';

const instanceId = randomUUID();
const manifest = 'a'.repeat(64);
const profile = 'b'.repeat(64);
const startedAt = '2026-10-19T00:00:00.0000000Z';
const exitedAt = '2026-10-19T00:03:00.0000000Z';

class FakeChild extends EventEmitter {
    stdout = new PassThrough();
    stderr = new PassThrough();
    pid: number | undefined = 12345;
    close(code: number | null = 0, signal: NodeJS.Signals | null = null): void {
        this.emit('close', code, signal);
    }
}

function fixture(strategy?: 'current-user-lightweight') {
    let service = {
        state: 'READY', serviceReady: true, canStop: true,
        snapshot: { instanceId, manifestSha256: manifest, profileSha256: profile },
    } as LocalGameStatus;
    const children: FakeChild[] = [];
    const calls: Array<{ executable: string; args: string[]; options: unknown }> = [];
    const configuration = vi.fn(async (): Promise<LocalClientConfiguration> => ({
        launcherPath: 'D:\\ag-local\\tools\\lab\\start-client-initialization-login.ps1',
        powershellPath: 'C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe',
        repositoryRoot: 'D:\\ag-local', profileSha256: profile,
        ...(strategy ? { deploymentStrategy: strategy } : {}),
    }));
    const launcher = new LocalClientLauncher({
        configurationPath: 'D:\\ag-local\\desktop\\runtime.local.json',
        getServiceStatus: () => service,
        refreshService: async () => service,
        readConfiguration: configuration,
        ownerWindowHandle: () => '7340032',
        spawn: ((executable: string, args: string[], options: unknown) => {
            calls.push({ executable, args, options });
            const child = new FakeChild();
            children.push(child);
            return child;
        }) as unknown as typeof spawn,
    });
    function send(kind: string, additional: Record<string, unknown> = {}): void {
        const operationId = launcher.getStatus().operationId;
        const message = { kind, version: 1, operationId, instanceId, manifestSha256: manifest, ...additional };
        children.at(-1)!.stdout.write(`${JSON.stringify(message)}\r\n`);
    }
    function progress(): void {
        for (const stage of ['checking', 'credentials', 'launching']) send('progress', { stage });
    }
    function start(): string {
        progress();
        const runId = randomUUID();
        send('started', { runId, startedAt });
        return runId;
    }
    return { launcher, configuration, children, calls, send, progress, start,
        setService: (value: Partial<LocalGameStatus>) => { service = { ...service, ...value }; } };
}

describe('local client launch ownership', () => {
    it('starts current-user launches without a credential stage and retains owned exit checks', async () => {
        const f = fixture('current-user-lightweight');
        await f.launcher.launch();
        expect(f.calls[0].args).toContain('-ExpectedProfileSha256');
        f.send('progress', { stage: 'checking' });
        f.send('progress', { stage: 'launching' });
        expect(f.launcher.getStatus().state).toBe('launching');
        const runId = randomUUID();
        f.send('started', { runId, startedAt });
        expect(f.launcher.getStatus()).toMatchObject({ state: 'running', blocksServiceShutdown: true });
        f.send('closed', { runId, startedAt, exitedAt, exitCode: 0 });
        f.children[0].close();
        expect(f.launcher.getStatus()).toMatchObject({ state: 'closed', blocksServiceShutdown: false });
    });

    it('rejects a credential prompt from a current-user helper', async () => {
        const f = fixture('current-user-lightweight');
        await f.launcher.launch();
        f.send('progress', { stage: 'checking' });
        f.send('progress', { stage: 'credentials' });
        expect(f.launcher.getStatus()).toMatchObject({ state: 'unknown', blocksServiceShutdown: true });
    });

    it('requires an independently refreshed owned ready service before spawning', async () => {
        const f = fixture();
        f.setService({ state: 'STOPPED', serviceReady: false, canStop: false });
        await expect(f.launcher.launch()).rejects.toMatchObject({ code: 'CLIENT_SERVICE_NOT_READY' });
        expect(f.calls).toHaveLength(0);
        expect(f.launcher.getStatus()).toMatchObject({ state: 'failed', blocksServiceShutdown: false, canLaunch: false });
    });

    it('launches only the fixed script with separate argv and no shell or password', async () => {
        const f = fixture();
        const status = await f.launcher.launch();
        expect(f.calls).toHaveLength(1);
        expect(f.calls[0].executable).toMatch(/System32\\WindowsPowerShell\\v1.0\\powershell.exe$/);
        expect(f.calls[0].args).toContain('-Desktop');
        expect(f.calls[0].args).toContain(instanceId);
        expect(f.calls[0].args).toContain(manifest);
        expect(f.calls[0].args).toContain(status.operationId);
        expect(f.calls[0].args).not.toContain('-DeploymentPath');
        expect(f.calls[0].options).toMatchObject({ shell: false, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
        expect(JSON.stringify(f.calls[0])).not.toMatch(/password|token|encodedcommand/i);
    });

    it('passes the v2 deployment binding as separate arguments', async () => {
        const f = fixture();
        const base = await f.configuration();
        f.configuration.mockResolvedValue({ ...base, deploymentPath: 'D:\\fixture\\deployment.json',
            deploymentSha256: 'c'.repeat(64) } as typeof base);
        await f.launcher.launch();
        expect(f.calls[0].args.slice(-4)).toEqual(['-DeploymentPath', 'D:\\fixture\\deployment.json',
            '-DeploymentSha256', 'c'.repeat(64)]);
    });

    it('blocks a second launch and service changes during preflight and credential entry', async () => {
        const f = fixture();
        const first = f.launcher.launch();
        await expect(f.launcher.launch()).rejects.toMatchObject({ code: 'CLIENT_STILL_ACTIVE' });
        await first;
        f.send('progress', { stage: 'checking' });
        f.send('progress', { stage: 'credentials' });
        expect(f.launcher.getStatus().state).toBe('credentials');
        expect(() => f.launcher.assertServiceChangeAllowed()).toThrow();
        expect(f.calls).toHaveLength(1);
    });

    it('rejects a changed profile before the native prompt', async () => {
        const f = fixture();
        f.configuration.mockResolvedValueOnce({ launcherPath: 'fixed', powershellPath: 'fixed', repositoryRoot: 'fixed', profileSha256: 'c'.repeat(64) });
        await expect(f.launcher.launch()).rejects.toMatchObject({ code: 'CLIENT_BINDING_CHANGED' });
        expect(f.calls).toHaveLength(0);
    });

    it('rejects a service instance changed while reading its binding', async () => {
        const f = fixture();
        f.configuration.mockImplementationOnce(async () => {
            f.setService({ snapshot: { instanceId: randomUUID(), manifestSha256: manifest, profileSha256: profile } as LocalGameStatus['snapshot'] });
            return { launcherPath: 'fixed', powershellPath: 'fixed', repositoryRoot: 'fixed', profileSha256: profile };
        });
        await expect(f.launcher.launch()).rejects.toMatchObject({ code: 'CLIENT_BINDING_CHANGED' });
        expect(f.calls).toHaveLength(0);
    });

    it('unlocks only after matching game exit proof and normal helper exit', async () => {
        const f = fixture();
        await f.launcher.launch();
        const runId = f.start();
        expect(f.launcher.getStatus()).toMatchObject({ state: 'running', runId, startedAt, blocksServiceShutdown: true });
        f.send('closed', { runId, startedAt, exitedAt, exitCode: 0 });
        expect(f.launcher.blocksServiceShutdown()).toBe(true);
        f.children[0].close();
        expect(f.launcher.getStatus()).toMatchObject({ state: 'closed', exitedAt, canLaunch: true, blocksServiceShutdown: false });
        expect(() => f.launcher.assertServiceChangeAllowed()).not.toThrow();
        await f.launcher.launch();
        expect(f.calls).toHaveLength(2);
    });

    it('allows a retry after native credential cancellation with no game started', async () => {
        const f = fixture();
        await f.launcher.launch();
        f.send('progress', { stage: 'checking' });
        f.send('progress', { stage: 'credentials' });
        f.send('cancelled');
        f.children[0].close();
        expect(f.launcher.getStatus()).toMatchObject({ state: 'cancelled', canLaunch: true, lastError: null });
    });

    it('allows retry after a proven prestart failure and preserves its fixed error', async () => {
        const f = fixture();
        await f.launcher.launch();
        f.send('failure', { code: 'CLIENT_CREDENTIALS_INVALID', mayHaveStarted: false });
        f.children[0].close(1);
        expect(f.launcher.getStatus()).toMatchObject({ state: 'failed', canLaunch: true, lastError: { code: 'CLIENT_CREDENTIALS_INVALID' } });
    });

    it('does not clear a monitor failure when exit zero arrives late', async () => {
        const f = fixture();
        await f.launcher.launch();
        f.start();
        f.send('failure', { code: 'CLIENT_MONITOR_FAILED', mayHaveStarted: true });
        expect(f.launcher.getStatus().state).toBe('unknown');
        expect(f.launcher.canConfirmUnknownExit()).toBe(false);
        f.children[0].close(0);
        expect(f.launcher.getStatus()).toMatchObject({ state: 'unknown', canLaunch: false, blocksServiceShutdown: true });
    });

    it.each(['operationId', 'instanceId', 'manifestSha256'])('rejects the wrong %s in the lifecycle channel', async field => {
        const f = fixture();
        await f.launcher.launch();
        f.send('progress', { stage: 'checking', [field]: 'wrong' });
        f.children[0].close();
        expect(f.launcher.getStatus()).toMatchObject({ state: 'unknown', blocksServiceShutdown: true });
    });

    it.each(['extra', 'out-of-order', 'duplicate-key', 'oversize', 'stderr', 'partial'])('keeps unknown status after %s output', async kind => {
        const f = fixture();
        await f.launcher.launch();
        if (kind === 'extra') f.send('progress', { stage: 'checking', password: 'never-expose-this' });
        if (kind === 'out-of-order') f.send('progress', { stage: 'launching' });
        if (kind === 'duplicate-key') f.children[0].stdout.write('{"kind":"progress","kind":"closed"}\n');
        if (kind === 'oversize') f.children[0].stdout.write('x'.repeat(16 * 1024 + 1));
        if (kind === 'stderr') f.children[0].stderr.write('never-expose-this');
        if (kind === 'partial') f.children[0].stdout.write('{"kind":');
        f.children[0].close();
        expect(f.launcher.getStatus()).toMatchObject({ state: 'unknown', canLaunch: false });
        expect(JSON.stringify(f.launcher.getStatus())).not.toContain('never-expose-this');
    });

    it('does not accept a late never-started assertion after a real start', async () => {
        const f = fixture();
        await f.launcher.launch();
        f.start();
        f.send('failure', { code: 'CLIENT_LAUNCH_FAILED', mayHaveStarted: false });
        f.children[0].close(1);
        expect(f.launcher.getStatus()).toMatchObject({ state: 'unknown', blocksServiceShutdown: true });
    });

    it('rejects an exit proof belonging to another run', async () => {
        const f = fixture();
        await f.launcher.launch();
        f.start();
        f.send('closed', { runId: randomUUID(), startedAt, exitedAt, exitCode: 0 });
        f.children[0].close();
        expect(f.launcher.getStatus().state).toBe('unknown');
    });

    it('treats unreported helper exit as unknown, without stopping any process', async () => {
        const f = fixture();
        await f.launcher.launch();
        f.children[0].close();
        expect(f.launcher.getStatus().state).toBe('unknown');
        expect(f.calls).toHaveLength(1);
    });

    it('does not allow manual unknown-exit confirmation while the helper can still launch', async () => {
        const f = fixture();
        await f.launcher.launch();
        f.children[0].stderr.write('synthetic monitor interruption');
        expect(f.launcher.getStatus().state).toBe('unknown');
        expect(f.launcher.canConfirmUnknownExit()).toBe(false);
        expect(() => f.launcher.assertServiceChangeAllowed()).toThrow();
        f.children[0].close(1);
        expect(f.launcher.canConfirmUnknownExit()).toBe(true);
        expect(f.launcher.blocksServiceShutdown()).toBe(true);
    });

    it('handles OS failure to create the launcher as a known prestart failure', async () => {
        const f = fixture();
        await f.launcher.launch();
        f.children[0].pid = undefined;
        f.children[0].emit('error', new Error('synthetic spawn failure'));
        f.children[0].close(-4058);
        expect(f.launcher.getStatus()).toMatchObject({ state: 'failed', canLaunch: true });
    });
});
