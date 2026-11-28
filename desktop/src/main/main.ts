import { app, BrowserWindow, dialog, ipcMain, session, shell, utilityProcess } from 'electron';
import { realpath, stat, readFile } from 'node:fs/promises';
import { lstatSync, mkdirSync, mkdtempSync, realpathSync } from 'node:fs';
import { isAbsolute, join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { IPC_CHANNELS } from '../shared/contracts';
import type { Result } from '../shared/contracts';
import { normalizeGmSendRequest } from '../shared/gm-contracts';
import { normalizeGmOrderRequest } from '../shared/gm-order-contracts';
import { normalizeRequestLogQuery } from '../shared/request-log-contracts';
import { fault } from '../shared/validation';
import { isBundleResource, isTrustedRenderer } from './security';
import { ServiceSupervisor } from './service-supervisor';
import { runDesktopSmoke } from './smoke';
import { createSmokeClient } from './smoke-fixtures';
import { LocalGameSupervisor } from './local-game-supervisor';
import { LocalClientLauncher } from './local-client-launcher';
import { DesktopCloseGuard } from './desktop-close-guard';
import { runLocalGameSmoke } from './local-game-smoke';
import { DeploymentSetup } from './deployment-setup';
import { normalizeDeploymentRequest } from '../shared/deployment-contracts';
import { runSQLiteActivationGuard } from './sqlite-activation';

const smoke = process.argv.includes('--foundation-smoke');
const h08Smoke = process.argv.includes('--h08-desktop-smoke');
const testWindow = smoke || h08Smoke;
const isolatedUserData = process.argv.find(value => value.startsWith('--isolated-user-data='))?.slice('--isolated-user-data='.length);
const activationStage = process.argv.find(value => value.startsWith('--activate-sqlite-stage='))?.slice('--activate-sqlite-stage='.length);
const activationSha = process.argv.find(value => value.startsWith('--sqlite-stage-sha='))?.slice('--sqlite-stage-sha='.length);
if (activationStage !== undefined && (!app.isPackaged || testWindow || isolatedUserData !== undefined
    || !activationSha || !/^[0-9a-f]{64}$/.test(activationSha))) throw new Error('Invalid activation guard arguments');
const smokeOutput = process.argv.find(value => value.startsWith('--smoke-output='))?.slice('--smoke-output='.length);
if (isolatedUserData !== undefined) {
    if (testWindow || !isAbsolute(isolatedUserData) || !lstatSync(isolatedUserData).isDirectory()
        || realpathSync(isolatedUserData) !== isolatedUserData) throw new Error('Invalid isolated user data directory');
    app.setPath('userData', isolatedUserData);
    app.setPath('sessionData', isolatedUserData);
}
if (testWindow) {
    if (!smokeOutput || !isAbsolute(smokeOutput)) throw new Error('Smoke test requires an explicit absolute output directory');
    mkdirSync(smokeOutput, { recursive: true });
    const profile = mkdtempSync(join(smokeOutput, 'profile-'));
    app.setPath('userData', profile);
    app.setPath('sessionData', profile);
}
const rendererRoot = join(__dirname, '../renderer');
const rendererEntry = join(rendererRoot, 'index.html');
const expectedUrl = pathToFileURL(rendererEntry).href;
let window: BrowserWindow | null = null;
let selectedDirectory: string | null = null;
let selectedClient: string | null = null;
let smokeClient: string | null = null;
let quitting = false;
const closeGuard = new DesktopCloseGuard();
let localGame: LocalGameSupervisor | null = null;
let localClient: LocalClientLauncher | null = null;
let deployment: DeploymentSetup | null = null;
let clientClosePrompt = false;
let confirmedUnknownClientExit: string | null = null;
let ownedChild: { child: Electron.UtilityProcess; instanceId: string } | null = null;

const supervisor = new ServiceSupervisor(join(__dirname, '../service/worker.cjs'), {
    fork: (workerPath, instanceId) => {
        const child = utilityProcess.fork(workerPath, [instanceId], {
            stdio: 'pipe', serviceName: 'Masurca Regulus Diagnostics'
        });
        ownedChild = { child, instanceId };
        // Consume pipe data even without a logger so a child cannot stall on a full pipe.
        child.stdout?.on('data', () => {});
        child.stderr?.on('data', () => {});
        return child;
    }
});

function gameService(): LocalGameSupervisor {
    if (!localGame) throw { code: 'LOCAL_SERVICE_UNCONFIGURED', detail: '本地游戏服务未配置。' };
    return localGame;
}

function clientLauncher(): LocalClientLauncher {
    if (!localClient) throw { code: 'LOCAL_SERVICE_UNCONFIGURED', detail: '本地游戏服务未配置。' };
    return localClient;
}

function registerBridge(): void {
    function handle(channel: string, operation: () => unknown | Promise<unknown>, mutation = false): void {
        ipcMain.handle(channel, async (event, ...args): Promise<Result<unknown>> => {
            if (!window || event.sender !== window.webContents || args.length !== 0
                || !isTrustedRenderer(event.senderFrame?.url ?? '', expectedUrl,
                    event.senderFrame === window.webContents.mainFrame)) {
                return { ok: false, error: { code: 'IPC_FORBIDDEN', detail: 'Only the local main frame may use the desktop bridge' } };
            }
            try {
                if (mutation) closeGuard.assertOpen();
                return { ok: true, value: await operation() };
            } catch (error) {
                return { ok: false, error: fault(error) };
            }
        });
    }
    const setup = () => { if (!deployment) throw { code: 'DEPLOYMENT_UNAVAILABLE', detail: '部署功能不可用。' }; return deployment; };
    handle(IPC_CHANNELS.deploymentStatus, () => setup().status());
    handle(IPC_CHANNELS.deploymentClient, () => setup().chooseClient(), true);
    handle(IPC_CHANNELS.deploymentClientSave, () => setup().saveClient(), true);
    handle(IPC_CHANNELS.deploymentClientCancel, () => setup().cancelClient(), true);
    handle(IPC_CHANNELS.deploymentMetadataRefresh, () => setup().refreshMetadata(), true);
    handle(IPC_CHANNELS.deploymentData, () => setup().chooseData(), true);
    handle(IPC_CHANNELS.deploymentAdd, () => setup().addExisting(), true);
    handle(IPC_CHANNELS.backupExport, () => setup().exportBackup(), true);
    handle(IPC_CHANNELS.backupChoose, () => setup().chooseBackup(), true);
    handle(IPC_CHANNELS.backupRestore, () => setup().restoreBackup(), true);
    handle(IPC_CHANNELS.backupClear, () => setup().clearBackup(), true);
    handle(IPC_CHANNELS.saveInventory, () => setup().readInventory());
    ipcMain.handle(IPC_CHANNELS.deploymentPrepare, async (event, ...args): Promise<Result<unknown>> => {
        if (!window || event.sender !== window.webContents || args.length !== 1
            || !isTrustedRenderer(event.senderFrame?.url ?? '', expectedUrl,
                event.senderFrame === window.webContents.mainFrame)) {
            return { ok: false, error: { code: 'IPC_FORBIDDEN', detail: 'Only the local main frame may use the desktop bridge' } };
        }
        try { closeGuard.assertOpen(); return { ok: true, value: await setup().prepare(normalizeDeploymentRequest(args[0])) }; }
        catch (error) { return { ok: false, error: fault(error) }; }
    });
    handle(IPC_CHANNELS.environment, () => ({
        appVersion: app.getVersion(), electron: process.versions.electron,
        node: process.versions.node, platform: process.platform,
        architecture: process.arch, mode: smoke ? 'foundation' : 'local-game'
    }));
    handle(IPC_CHANNELS.status, () => supervisor.getStatus());
    handle(IPC_CHANNELS.start, () => supervisor.start(), true);
    handle(IPC_CHANNELS.stop, () => supervisor.stop(), true);
    handle(IPC_CHANNELS.localStatus, () => gameService().getStatus());
    handle(IPC_CHANNELS.localStart, () => {
        if (deployment?.isBusy()) throw { code: 'DEPLOYMENT_BUSY', detail: '请等待存档准备完成。' };
        clientLauncher().assertServiceChangeAllowed();
        return gameService().start();
    }, true);
    handle(IPC_CHANNELS.localStop, () => {
        if (deployment?.isBusy()) throw { code: 'DEPLOYMENT_BUSY', detail: '请等待存档准备完成。' };
        clientLauncher().assertServiceChangeAllowed();
        return gameService().stop();
    }, true);
    handle(IPC_CHANNELS.localRefresh, () => gameService().refresh(), true);
    handle(IPC_CHANNELS.localLogs, async () => {
        const directory = gameService().getOwnedLogDirectory();
        if (!directory || await realpath(directory) !== directory || !(await stat(directory)).isDirectory()) {
            throw { code: 'LOCAL_LOGS_UNAVAILABLE', detail: '当前窗口尚无已核验的服务日志目录。' };
        }
        if (await shell.openPath(directory)) {
            throw { code: 'LOCAL_LOGS_OPEN_FAILED', detail: '无法打开本次服务日志目录。' };
        }
        return null;
    });
    ipcMain.handle(IPC_CHANNELS.localRequests, async (event, ...args): Promise<Result<unknown>> => {
        if (!window || event.sender !== window.webContents || args.length !== 1
            || !isTrustedRenderer(event.senderFrame?.url ?? '', expectedUrl,
                event.senderFrame === window.webContents.mainFrame)) {
            return { ok: false, error: { code: 'IPC_FORBIDDEN', detail: 'Only the local main frame may use the desktop bridge' } };
        }
        try {
            return { ok: true, value: await gameService().getRequests(normalizeRequestLogQuery(args[0])) };
        } catch (error) {
            return { ok: false, error: fault(error) };
        }
    });
    handle(IPC_CHANNELS.clientStatus, () => clientLauncher().getStatus());
    handle(IPC_CHANNELS.clientLaunch, () => {
        if (deployment?.isBusy()) throw { code: 'DEPLOYMENT_BUSY', detail: '请等待存档准备完成。' };
        return clientLauncher().launch();
    }, true);
    handle(IPC_CHANNELS.choose, async () => {
        if (smoke) {
            selectedDirectory = await realpath(join(__dirname, '../fixtures/observed'));
            return { directory: selectedDirectory };
        }
        const choice = await dialog.showOpenDialog(window!, {
            title: '选择待检查的制品目录', properties: ['openDirectory', 'dontAddToRecent']
        });
        if (choice.canceled || !choice.filePaths[0]) return null;
        const directory = await realpath(choice.filePaths[0]);
        if (!(await stat(directory)).isDirectory()) throw new Error('BUNDLE_DIRECTORY_INVALID');
        selectedDirectory = directory;
        return { directory };
    });
    handle(IPC_CHANNELS.inspect, () => {
        if (!selectedDirectory) {
            throw { code: 'BUNDLE_NOT_SELECTED', detail: '请先选择待检查的制品目录。' };
        }
        return supervisor.inspect(selectedDirectory);
    }, true);
    handle(IPC_CHANNELS.chooseClient, async () => {
        if (smoke && smokeClient) {
            selectedClient = smokeClient;
            return { directory: selectedClient };
        }
        const choice = await dialog.showOpenDialog(window!, {
            title: '选择客户端目录（包含 AetherGazer.exe）', properties: ['openDirectory', 'dontAddToRecent']
        });
        if (choice.canceled || !choice.filePaths[0]) return null;
        const directory = await realpath(choice.filePaths[0]);
        if (!(await stat(directory)).isDirectory()) throw new Error('CLIENT_DIRECTORY_INVALID');
        selectedClient = directory;
        return { directory };
    });
    handle(IPC_CHANNELS.inspectClient, () => {
        if (!selectedClient) throw { code: 'CLIENT_NOT_SELECTED', detail: '请先选择客户端目录。' };
        return supervisor.inventory(selectedClient);
    }, true);
    ipcMain.handle(IPC_CHANNELS.gmView, async (event, ...args): Promise<Result<unknown>> => {
        if (!window || event.sender !== window.webContents || args.length !== 0
            || !isTrustedRenderer(event.senderFrame?.url ?? '', expectedUrl,
                event.senderFrame === window.webContents.mainFrame)) {
            return { ok: false, error: { code: 'IPC_FORBIDDEN', detail: 'Only the local main frame may use the desktop bridge' } };
        }
        try {
            closeGuard.assertOpen();
            return { ok: true, value: await gameService().gmView() };
        } catch (error) {
            return { ok: false, error: fault(error) };
        }
    });
    ipcMain.handle(IPC_CHANNELS.gmSend, async (event, ...args): Promise<Result<unknown>> => {
        if (!window || event.sender !== window.webContents || args.length !== 1
            || !isTrustedRenderer(event.senderFrame?.url ?? '', expectedUrl,
                event.senderFrame === window.webContents.mainFrame)) {
            return { ok: false, error: { code: 'IPC_FORBIDDEN', detail: 'Only the local main frame may use the desktop bridge' } };
        }
        try {
            closeGuard.assertOpen();
            const request = normalizeGmSendRequest(args[0]);
            return { ok: true, value: await gameService().gmSend(request) };
        } catch (error) {
            return { ok: false, error: fault(error) };
        }
    });
    ipcMain.handle(IPC_CHANNELS.gmOrder, async (event, ...args): Promise<Result<unknown>> => {
        if (!window || event.sender !== window.webContents || args.length !== 1
            || !isTrustedRenderer(event.senderFrame?.url ?? '', expectedUrl,
                event.senderFrame === window.webContents.mainFrame)) {
            return { ok: false, error: { code: 'IPC_FORBIDDEN', detail: 'Only the local main frame may use the desktop bridge' } };
        }
        try {
            closeGuard.assertOpen();
            const request = normalizeGmOrderRequest(args[0]);
            return { ok: true, value: await gameService().gmOrder(request) };
        } catch (error) {
            return { ok: false, error: fault(error) };
        }
    });
}

function makeServices(configurationPath: string): { game: LocalGameSupervisor; client: LocalClientLauncher } {
    const game = new LocalGameSupervisor({ configurationPath });
    const client = new LocalClientLauncher({
        configurationPath, getServiceStatus: () => game.getStatus(), refreshService: () => game.refresh(),
        ownerWindowHandle: () => {
            if (!window || window.isDestroyed()) return '0';
            const handle = window.getNativeWindowHandle();
            return handle.length === 8 ? handle.readBigUInt64LE().toString() : handle.readUInt32LE().toString();
        },
    });
    return { game, client };
}

async function createWindow(): Promise<void> {
    if (smoke) smokeClient = await createSmokeClient(smokeOutput!);
    if (!smoke) {
        const firstRun = app.isPackaged || process.argv.includes('--first-run');
        const descriptorPath = app.isPackaged ? join(process.resourcesPath, 'local-runtime.json')
            : firstRun ? join(app.getAppPath(), 'runtime.setup.json') : null;
        const legacyPath = app.isPackaged ? join(process.resourcesPath, 'local-runtime.json') : join(app.getAppPath(), 'runtime.local.json');
        let descriptorVersion: unknown = null;
        if (descriptorPath) {
            try { descriptorVersion = JSON.parse(await readFile(descriptorPath, 'utf8')).version; } catch { /* show setup */ }
        }
        const legacy = isolatedUserData === undefined && (!firstRun || descriptorVersion === 1);
        deployment = new DeploymentSetup({ descriptorPath: descriptorVersion === 2 ? descriptorPath : null,
            catalogPath: join(app.getPath('userData'), 'deployment-catalog-v1.json'), legacyConfigured: legacy,
            chooseDirectory: async title => {
                const choice = await dialog.showOpenDialog(window!, { title, properties: ['openDirectory', 'dontAddToRecent'] });
                return choice.canceled ? null : choice.filePaths[0] ?? null;
            },
            chooseBackupFile: async () => {
                const choice = await dialog.showOpenDialog(window!, { title: '检查存档备份', properties: ['openFile', 'dontAddToRecent'],
                    filters: [{ name: 'AG Local 存档备份', extensions: ['agbackup'] }] });
                return choice.canceled ? null : choice.filePaths[0] ?? null;
            },
            chooseBackupDestination: async () => {
                const stamp = new Date().toISOString().replace(/[:.]/g, '-');
                const choice = await dialog.showSaveDialog(window!, { title: '导出存档备份', defaultPath: `save-${stamp}.agbackup`,
                    filters: [{ name: 'AG Local 存档备份', extensions: ['agbackup'] }] });
                return choice.canceled ? null : choice.filePath ?? null;
            },
            assertSwitchAllowed: async () => {
                localClient?.assertServiceChangeAllowed();
                const status = localGame?.getStatus();
                if (status && !['CREATED', 'STOPPED', 'FAILED'].includes(status.state)) {
                    throw { code: 'DEPLOYMENT_SERVICE_RUNNING', detail: '请先正常停止本地服务，再切换存档。' };
                }
            },
            activate: async (configurationPath, commit, onStage) => {
                const services = makeServices(configurationPath);
                onStage?.('validate-config');
                const status = await services.game.initialize();
                if (!status.configured) throw { code: 'DEPLOYMENT_CONFIG_INVALID', detail: '新存档的服务配置未通过校验。' };
                await commit();
                localGame = services.game; localClient = services.client;
            },
        });
        let selected: string | null = null;
        try { selected = await deployment.activeRuntime(); } catch { /* catalog error remains visible through status */ }
        const configurationPath = selected ?? (legacy ? legacyPath : null);
        if (configurationPath) {
            const services = makeServices(configurationPath); localGame = services.game; localClient = services.client;
            await localGame.initialize().catch(() => {});
        }
    }
    const isolatedSession = session.fromPartition('ap-foundation');
    isolatedSession.setPermissionRequestHandler((_webContents, _permission, callback) => callback(false));
    isolatedSession.setPermissionCheckHandler(() => false);
    isolatedSession.webRequest.onBeforeRequest((details, callback) => {
        callback({ cancel: !isBundleResource(details.url, rendererRoot) });
    });
    window = new BrowserWindow({
        width: 1360, height: 900, minWidth: 800, minHeight: 640,
        icon: join(rendererRoot, 'app-icon.png'),
        title: 'Masurca Regulus', show: !testWindow,
        webPreferences: {
            preload: join(__dirname, '../preload/preload.cjs'), session: isolatedSession,
            contextIsolation: true, sandbox: true, nodeIntegration: false,
            webSecurity: true, allowRunningInsecureContent: false,
            webviewTag: false, spellcheck: false, backgroundThrottling: !testWindow,
            offscreen: testWindow
        }
    });
    window.removeMenu();
    window.on('close', event => {
        if (!quitting) {
            event.preventDefault();
            app.quit();
        }
    });
    window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
    window.webContents.on('will-navigate', event => event.preventDefault());
    window.webContents.on('will-attach-webview', event => event.preventDefault());
    registerBridge();
    await window.loadFile(rendererEntry, smoke ? { hash: 'foundation' } : {});
    if (smoke) {
        await runDesktopSmoke(window, supervisor, {
            output: smokeOutput!,
            fixture: join(__dirname, '../fixtures/observed'),
            crashOwnedChild: async () => {
                const owner = ownedChild;
                // Test-only fault injection after two private identity responses.
                await supervisor.inspect(join(__dirname, '../fixtures/observed'));
                await supervisor.inspect(join(__dirname, '../fixtures/observed'));
                if (!owner || ownedChild !== owner || supervisor.getStatus().instanceId !== owner.instanceId) {
                    throw new Error('Smoke cannot prove child ownership');
                }
                owner.child.kill();
            }
        });
        app.quit();
    }
    if (h08Smoke && localGame) {
        await runLocalGameSmoke(window, localGame, { output: smokeOutput!, configurationPath: app.isPackaged
            ? join(process.resourcesPath, 'local-runtime.json') : join(app.getAppPath(), 'runtime.local.json') });
        app.quit();
    }
}

if (!smoke && !app.requestSingleInstanceLock()) {
    if (activationStage !== undefined) app.exit(2);
    else app.quit();
} else if (activationStage !== undefined) {
    // Hold the same default-userData singleton used by every desktop version.
    // No renderer or normal service/client entry is created in this mode.
    app.whenReady().then(async () => {
        await runSQLiteActivationGuard({ stagePath: activationStage, stageSha256: activationSha!,
            userData: app.getPath('userData'), descriptorPath: join(process.resourcesPath, 'local-runtime.json'),
            operation: process.argv.includes('--sqlite-stage-recover') ? 'recover' : 'activate',
            inspectOnly: process.argv.includes('--sqlite-stage-inspect') });
        app.exit(0);
    }).catch(error => {
        console.error(JSON.stringify({ stage: 'sqlite_activation_guard', error: fault(error) }));
        app.exit(1);
    });
} else {
    app.on('second-instance', () => {
        if (window?.isMinimized()) window.restore();
        window?.focus();
    });
    app.on('before-quit', event => {
        if (quitting) return;
        event.preventDefault();
        if (deployment?.isBusy()) {
            window?.show(); window?.focus();
            if (window) void dialog.showMessageBox(window, { type: 'info', title: '正在准备存档',
                message: '请等待部署完成后再关闭窗口。', buttons: ['知道了'] });
            return;
        }
        const client = localClient?.getStatus();
        if (client?.blocksServiceShutdown && confirmedUnknownClientExit !== client.operationId) {
            window?.show();
            window?.focus();
            if (!clientClosePrompt && window) {
                clientClosePrompt = true;
                const unknown = localClient!.canConfirmUnknownExit();
                void dialog.showMessageBox(window, {
                    type: unknown ? 'warning' : 'info',
                    title: '请先正常退出游戏客户端',
                    message: unknown ? '客户端监控已中断，请先确认实验游戏窗口已正常关闭。' : '请先正常退出游戏客户端，再关闭管理窗口。',
                    detail: unknown ? '确认后才会正常停服并关闭管理窗口。此操作不会终止游戏进程。' : '如果系统凭据窗口仍在等待，请先取消该窗口。游戏运行期间会保留本地服务。',
                    buttons: unknown ? ['返回检查', '我已正常退出游戏'] : ['返回'],
                    defaultId: 0,
                    cancelId: 0,
                    noLink: true,
                }).then(result => {
                    if (unknown && result.response === 1 && localClient?.canConfirmUnknownExit()
                        && localClient.getStatus().operationId === client.operationId) {
                        confirmedUnknownClientExit = client.operationId;
                        app.quit();
                    }
                }).finally(() => { clientClosePrompt = false; });
            }
            return;
        }
        if (closeGuard.pending) return;
        void closeGuard.shutdown(async () => {
            const results = await Promise.allSettled([supervisor.stop(), localGame?.shutdownForQuit()]);
            const failure = results.find(result => result.status === 'rejected');
            if (failure?.status === 'rejected') throw failure.reason;
        })
            .then(() => { quitting = true; app.quit(); })
            .catch(error => {
                console.error(JSON.stringify({ stage: 'shutdown', error: fault(error) }));
                window?.show();
                dialog.showErrorBox('服务尚未确认停止', '请保留此窗口，查看运行记录后重试正常停服。应用没有强制终止服务。');
            });
    });
    app.on('window-all-closed', () => app.quit());
    app.whenReady().then(createWindow).catch(async error => {
        console.error(JSON.stringify({ stage: 'desktop_bootstrap', error: fault(error) }));
        await supervisor.stop().catch(() => {});
        try {
            await localGame?.shutdownForQuit();
        } catch {
            window?.show();
            dialog.showErrorBox('服务尚未确认停止', '启动检查遇到错误，服务退出状态尚未核实。请保留窗口并检查运行记录。');
            return;
        }
        quitting = true;
        app.exit(1);
    });
}
