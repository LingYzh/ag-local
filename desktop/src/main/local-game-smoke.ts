import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { join } from 'node:path';
import type { BrowserWindow } from 'electron';
import type { LocalGameSupervisor } from './local-game-supervisor';
import type { LocalGameStatus } from '../shared/local-game-contracts';
import { isRequestLogPage, type RequestLogPage } from '../shared/request-log-contracts';

// Explicit test mode only. Exercises the real renderer, IPC and approved local service.
// It never launches the client or changes a game setting.
export async function runLocalGameSmoke(window: BrowserWindow, supervisor: LocalGameSupervisor,
    options: { output: string; configurationPath: string }): Promise<void> {
    await mkdir(options.output, { recursive: true });
    const configuration = JSON.parse(await readFile(options.configurationPath, 'utf8'));
    const profile = JSON.parse(await readFile(configuration.profilePath, 'utf8'));
    const digest = (bytes: Buffer): string => createHash('sha256').update(bytes).digest('hex');
    const before = digest(await readFile(profile.store_path));
    const checks: string[] = [];
    const snapshots: LocalGameStatus[] = [];
    function check(value: unknown, label: string): void {
        if (!value) throw new Error(`Local game smoke failed: ${label}`);
        checks.push(label);
    }
    async function until(test: () => Promise<boolean> | boolean, timeout = 10_000): Promise<void> {
        const deadline = Date.now() + timeout;
        while (!await test()) {
            if (Date.now() >= deadline) throw new Error('Local game smoke condition timed out');
            await new Promise(resolve => setTimeout(resolve, 100));
        }
    }
    async function click(text: string): Promise<void> {
        const found = await window.webContents.executeJavaScript(`(() => {
            const button = Array.from(document.querySelectorAll('button,[role="tab"]')).find(item => item.textContent?.trim() === ${JSON.stringify(text)} && !item.matches(':disabled,[aria-disabled="true"]'));
            if (!button) return false;
            button.click(); return true;
        })()`);
        check(found, `actual UI action: ${text}`);
    }
    async function getRequestPage(): Promise<RequestLogPage> {
        const result = await window.webContents.executeJavaScript('window.apDesktop.getLocalRequests({ after: 0, limit: 100 })');
        check(result.ok && isRequestLogPage(result.value, { after: 0, limit: 100 }), 'real request page returned through the allowlisted desktop bridge');
        return result.value as RequestLogPage;
    }
    async function waitForHealthRequest(): Promise<RequestLogPage> {
        let page: RequestLogPage = { entries: [], nextCursor: 0, dropped: 0 };
        await until(async () => {
            page = await getRequestPage();
            return page.entries.some(entry => entry.name === 'health' && entry.status === 'ok' && entry.resultCode === 200);
        }, 15_000);
        return page;
    }
    async function waitForHealthRowInUi(): Promise<void> {
        await until(() => window.webContents.executeJavaScript('(() => { const text = document.querySelector(".ap-request-log")?.textContent ?? ""; return text.includes("health") && text.includes("结果码 200"); })()'), 15_000);
        // DOM updates precede the hidden window compositor and tab transition.
        await new Promise(resolve => setTimeout(resolve, 350));
    }
    async function waitState(state: 'READY' | 'STOPPED'): Promise<LocalGameStatus> {
        await until(() => {
            const current = supervisor.getStatus();
            if (current.state === 'FAILED') throw new Error(`Local game smoke rejected: ${current.lastError?.code}`);
            return current.state === state && (state !== 'READY' || current.serviceReady);
        }, state === 'READY' ? 180_000 : 30_000);
        const current = supervisor.getStatus();
        await until(() => window.webContents.executeJavaScript(`!!Array.from(document.querySelectorAll('button')).find(item => item.textContent?.trim() === ${JSON.stringify(state === 'READY' ? '停止服务' : '启动服务')} && !item.disabled)`));
        return current;
    }
    const initial = supervisor.getStatus();
    check(initial.configured && initial.canStart && !initial.serviceReady, 'approved configuration and actual save metadata available before startup');
    await until(() => window.webContents.executeJavaScript('document.body.textContent.includes("Masurca") && document.body.textContent.includes("Regulus")'));
    const isolation = await window.webContents.executeJavaScript('({ require: typeof require, process: typeof process, methods: Object.keys(window.apDesktop).length })');
    check(isolation.require === 'undefined' && isolation.process === 'undefined' && isolation.methods === 48, 'sandbox and forty-eight semantic bridge methods');
    const initialClient = await window.webContents.executeJavaScript('window.apDesktop.getLocalClientStatus()');
    check(initialClient.ok && initialClient.value.state === 'idle' && !initialClient.value.canLaunch
        && !initialClient.value.blocksServiceShutdown, 'separate client entry starts idle and requires an owned ready service');
    check(await window.webContents.executeJavaScript('document.querySelectorAll(".ap-service-console__nav.ui-list [data-ui-list-item]").length === 5'), 'dedicated library navigation renders in the real desktop');
    await until(() => window.webContents.executeJavaScript('!!Array.from(document.querySelectorAll("button")).find(item => item.textContent?.trim() === "启动服务" && !item.disabled)'));
    for (let index = 0; index < 2; index++) {
        await click('启动服务');
        const ready = await waitState('READY');
        snapshots.push(ready);
        const client = await window.webContents.executeJavaScript('window.apDesktop.getLocalClientStatus()');
        check(client.ok && client.value.state === 'idle' && client.value.canLaunch
            && !client.value.blocksServiceShutdown, 'starting the real service never launches the client or opens credential UI');
        await until(() => window.webContents.executeJavaScript('!!Array.from(document.querySelectorAll("button")).find(item => item.textContent?.trim() === "启动客户端" && !item.disabled)'));
        check(ready.serviceReady && !ready.businessReady && !ready.hallPassed && !!ready.snapshot, 'actual service ready without claiming native hall acceptance');
        const liveRequestPage = await waitForHealthRequest();
        const healthEntry = liveRequestPage.entries.find(entry => entry.name === 'health' && entry.status === 'ok' && entry.resultCode === 200)!;
        check(!!healthEntry, 'real startup HTTP health request is recorded with result 200');
        const refreshed = await window.webContents.executeJavaScript('window.apDesktop.refreshLocalService()');
        check(refreshed.ok && refreshed.value.snapshot.instanceId === ready.snapshot!.instanceId
            && refreshed.value.snapshot.manifestSha256 === ready.snapshot!.manifestSha256, 'independent status over real desktop IPC');
        check(ready.save?.revision === initial.save?.revision && ready.save?.transactionCount === initial.save?.transactionCount, 'stored progress summary preserved');
        const gm = await window.webContents.executeJavaScript('window.apDesktop.gmView()');
        check(gm.ok && gm.value.revision === ready.save?.revision && gm.value.items.length === 623
            && gm.value.characters.length > 0 && Array.isArray(gm.value.history), 'real GM bridge and owned control return the bound local catalogs');
        check(new Set(gm.value.items.map((item: { category: string }) => item.category)).size === 10
            && gm.value.items.some((item: { id: number }) => item.id === 31), 'all ten attachment categories and premium currency are available');
        if (index === 0) {
            await new Promise(resolve => setTimeout(resolve, 300));
            await writeFile(join(options.output, 'service-running.png'), (await window.webContents.capturePage(undefined, { stayHidden: true, stayAwake: true })).toPNG());
            await click('运行记录');
            await click('请求流水');
            await waitForHealthRowInUi();
            await writeFile(join(options.output, 'request-log-running.png'), (await window.webContents.capturePage(undefined, { stayHidden: true, stayAwake: true })).toPNG());
            check(await window.webContents.executeJavaScript('document.querySelector(".ap-request-log")?.textContent?.includes("结果码 200") === true'), 'real request row is visible in the running request-log tab');
            await click('服务总览');
            await click('GM 工作台');
            check(await window.webContents.executeJavaScript('!!document.querySelector(".ap-gm-workspace")'), 'real GM workspace renders within the console');
            await until(() => window.webContents.executeJavaScript('document.querySelector(".ap-gm-catalog__summary")?.textContent?.includes("623") === true'));
            await window.webContents.executeJavaScript(`(() => {
                const input = document.querySelector('.ap-gm-catalog input');
                input.value = '移转之花'; input.dispatchEvent(new Event('input', { bubbles: true }));
                document.querySelector('.ap-gm-catalog').scrollIntoView({ block: 'center' });
            })()`);
            await until(() => window.webContents.executeJavaScript('document.querySelectorAll(".ap-gm-catalog__candidate").length === 3'));
            check(await window.webContents.executeJavaScript('Array.from(document.querySelectorAll(".ap-gm-catalog__candidate")).every(row => row.textContent.includes("移转之花"))'), 'real catalog name search retains all three currency variants');
            await new Promise(resolve => setTimeout(resolve, 350));
            await writeFile(join(options.output, 'gm-workspace.png'), (await window.webContents.capturePage(undefined, { stayHidden: true, stayAwake: true })).toPNG());
            await click('环境与存档');
            check(await window.webContents.executeJavaScript('document.body.textContent.includes("本机配置已核对")'), 'real environment section rendered');
            await click('服务总览');
            await click('组件预览');
            await until(() => window.webContents.executeJavaScript('document.querySelector(".docs-version")?.textContent?.includes("0.6.4") === true'));
            check(supervisor.getStatus().snapshot?.instanceId === ready.snapshot!.instanceId, 'opening library docs preserves the owned service');
            await click('返回服务总览');
            await waitState('READY');
            check(supervisor.getStatus().snapshot?.instanceId === ready.snapshot!.instanceId, 'returning from docs restores the same running instance');
        }
        if (index === 1) {
            check(ready.canStop, 'second instance remains owned until application quit');
            break;
        }
        await click('停止服务');
        const stopped = await waitState('STOPPED');
        check(stopped.ownerId === null && stopped.canStart && !stopped.canStop, 'normal stop confirms process exit and releases ownership');
        const stoppedPage = await getRequestPage();
        check(stoppedPage.entries.some(entry => entry.id === healthEntry.id && entry.name === 'health'
            && entry.status === 'ok' && entry.resultCode === 200), 'stopped instance request cache remains queryable');
        await click('运行记录');
        await click('请求流水');
        await waitForHealthRowInUi();
        await writeFile(join(options.output, 'request-log-stopped.png'), (await window.webContents.capturePage(undefined, { stayHidden: true, stayAwake: true })).toPNG());
        await click('服务总览');
        await new Promise(resolve => setTimeout(resolve, 300));
        await writeFile(join(options.output, 'service-stopped.png'), (await window.webContents.capturePage(undefined, { stayHidden: true, stayAwake: true })).toPNG());
    }
    check(snapshots[0]!.snapshot!.instanceId !== snapshots[1]!.snapshot!.instanceId, 'full restart creates a new private instance');
    const restartedRequestPage = await waitForHealthRequest();
    // Admission health requests precede the READY timestamp. Verify their
    // actual event ownership instead of comparing against readiness time.
    const secondSnapshot = snapshots[1]!.snapshot!;
    const secondEvents = (await readFile(join(secondSnapshot.outputDirectory, 'service-events.jsonl'), 'utf8'))
        .trim().split('\n').map(line => JSON.parse(line))
        .filter(event => event.event === 'request_completed' && event.instance === secondSnapshot.instanceId);
    check(restartedRequestPage.entries.length > 0 && restartedRequestPage.entries[0]!.id === 1
        && restartedRequestPage.entries.every(entry => secondEvents.some(event => event.at === entry.at
            && event.transport === entry.transport && event.command === entry.command && event.name === entry.name
            && event.status === entry.status && event.duration_ms === entry.durationMs
            && event.result_code === entry.resultCode && event.error === entry.error)),
        'second instance request page contains no rows from the previous service instance');
    check(digest(await readFile(profile.store_path)) === before, 'actual save bytes unchanged across desktop restart');
    check(supervisor.getStatus().serviceReady, 'application quit will exercise controlled shutdown of a running instance');
    await writeFile(join(options.output, 'local-game-smoke.json'), JSON.stringify({
        passed: true, recordedUtc: new Date().toISOString(), checks, saveSha256: before,
        profileSha256: configuration.profileSha256,
        runnerSha256: digest(await readFile(configuration.entryPoint)),
        instances: snapshots.map(value => ({ instanceId: value.snapshot!.instanceId,
            manifestSha256: value.snapshot!.manifestSha256, outputDirectory: value.snapshot!.outputDirectory })),
        applicationQuitShutdownPending: true, clientStarted: false, h08Passed: false, g1Passed: false
    }, null, 4));
    console.log(JSON.stringify({ stage: 'local_game_smoke', passed: true, checks: checks.length, output: options.output }));
}
