import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { extname, resolve, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const desktopRoot = fileURLToPath(new URL('../', import.meta.url));
const require = createRequire(resolve(desktopRoot, 'package.json'));
const { chromium } = require('playwright');
const output = fileURLToPath(new URL('../../qa/argon-migration-20261108/', import.meta.url));
await mkdir(output, { recursive: true });
const bundle = resolve(desktopRoot, 'dist/renderer');
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const page = await browser.newPage({ viewport: { width: 1360, height: 900 } });
const checks = [];
const errors = [];
let passed = false;
page.on('pageerror', error => errors.push(error.message));
page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin !== 'http://127.0.0.1') return route.abort();
    const file = resolve(bundle, `.${decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname)}`);
    if (relative(bundle, file).startsWith('..')) return route.abort();
    try {
        await route.fulfill({ status: 200, contentType: ({ '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml' })[extname(file)], body: await readFile(file) });
    } catch { await route.fulfill({ status: 404, body: '' }); }
});

// The actual production App/ServiceView/API code runs; only preload's semantic
// endpoint responses are replaced. No real file, game or service is accessible.
await page.addInitScript(() => {
    const now = new Date().toISOString();
    const alpha = '11111111-1111-4111-8111-111111111111';
    const beta = '22222222-2222-4222-8222-222222222222';
    const deployment = {
        supported: true, needsSetup: false, busy: false, state: 'complete', stage: null, errorText: null,
        clientDirectory: 'D:\\root-fixture\\saved-client', clientLabel: '5.3.1', clientVersion: '308 / 321',
        pendingClientDirectory: 'D:\\root-fixture\\pending-client', pendingClientVersion: '308 / 321',
        dataDirectory: 'D:\\root-fixture\\saves', activeSaveId: alpha, pendingPreparation: null,
        saves: [
            { id: alpha, name: 'Root Alpha', nickname: 'Alpha', level: 25, lastUsedLabel: '2026/11/08', updatedAt: now, metadataError: false, origin: 'new' },
            { id: beta, name: 'Root Beta', nickname: 'Beta', level: 12, lastUsedLabel: '2026/11/08', updatedAt: now, metadataError: false, origin: 'new' },
        ],
    };
    const service = {
        state: 'STOPPED', serviceReady: false, configured: true, ownerId: 'root-owner-1', canStart: true, canStop: false, events: [], lastError: null,
        save: { revision: 7, transactionCount: 2, updatedAt: now, verified: true },
        snapshot: { instanceId: 'root-instance-1', startedAt: now, listeners: [], manifestSha256: 'a'.repeat(64), profileSha256: 'b'.repeat(64), outputDirectory: 'D:\\root-fixture\\logs' },
    };
    const client = { state: 'closed', canLaunch: false, blocksServiceShutdown: false, lastError: null };
    const audit = window.rootAudit = {
        alpha, beta, deployment, service, client, calls: [], unexpected: [],
        gmRevision: 7, gmRequests: [], conflictOnce: true, gmFails: false,
        failPoll: false, failAction: false, startupFails: location.search.includes('startupfail'),
        requestEntries: [], holdRequest: false, releaseRequest: null, metadataDelay: 0,
    };
    if (location.search.includes('setup')) {
        deployment.needsSetup = true;
        deployment.state = 'idle';
    }
    if (location.search.includes('resume')) {
        deployment.needsSetup = true;
        deployment.state = 'failed';
        deployment.pendingPreparation = { name: 'Root retained preparation', skipPrologue: true };
    }
    const handlers = {
        getDeploymentSetup: () => { if (audit.startupFails) throw { code: 'ROOT_DISCOVERY', detail: 'Root discovery failed' }; return deployment; },
        refreshDeploymentMetadata: async () => { await new Promise(resolve => setTimeout(resolve, audit.metadataDelay)); return deployment; },
        chooseDeploymentClient: () => deployment,
        saveDeploymentClient: () => { deployment.clientDirectory = deployment.pendingClientDirectory; deployment.pendingClientDirectory = null; return deployment; },
        cancelDeploymentClient: () => { deployment.pendingClientDirectory = null; return deployment; },
        chooseDeploymentData: () => deployment,
        addExistingSave: () => deployment,
        prepareDeployment: request => {
            if (request.mode === 'existing') deployment.activeSaveId = request.saveId;
            deployment.pendingPreparation = null;
            deployment.needsSetup = false;
            deployment.state = 'complete';
            return deployment;
        },
        getLocalServiceStatus: () => { if (audit.failPoll) throw { code: 'ROOT_POLL', detail: 'Root polling failed' }; return service; },
        getLocalClientStatus: () => client,
        refreshLocalService: () => { if (audit.failAction) throw { code: 'ROOT_ACTION', detail: 'Root action failed' }; return service; },
        startLocalService: () => { service.state = 'READY'; service.serviceReady = true; service.canStart = false; service.canStop = true; client.canLaunch = true; return service; },
        stopLocalService: () => { service.state = 'STOPPED'; service.serviceReady = false; service.canStart = true; service.canStop = false; client.canLaunch = false; return service; },
        launchLocalClient: () => { client.state = 'running'; client.canLaunch = false; client.blocksServiceShutdown = true; return client; },
        gmView: () => {
            if (audit.gmFails) throw { code: 'SERVICE_BUSY', detail: 'Root GM temporarily busy' };
            return { revision: audit.gmRevision, items: [{ id: 1, name: 'Root Item', category: 'material', category_name: 'Material' }], characters: [{ id: 1, name: 'Root Character' }], history: [] };
        },
        gmSend: request => {
            audit.gmRequests.push(structuredClone(request));
            if (audit.conflictOnce) { audit.conflictOnce = false; audit.gmRevision = 8; throw { code: 'gm-revision-conflict', detail: 'Root revision conflict' }; }
            audit.gmRevision++;
            return { operationId: request.operationId, id: 1, kind: request.payload.kind, revision: audit.gmRevision, duplicate: false, delivery: 'online' };
        },
        openLocalServiceLogs: () => { throw { code: 'ROOT_LOGS', detail: 'Root log opening failed' }; },
        getLocalRequests: async query => {
            const entries = structuredClone(audit.requestEntries.filter(entry => entry.id > query.after).slice(0, query.limit));
            if (audit.holdRequest) {
                audit.holdRequest = false;
                await new Promise(resolveRequest => { audit.releaseRequest = resolveRequest; });
            }
            return { entries, nextCursor: entries.at(-1)?.id ?? query.after, dropped: 0 };
        },
        getEnvironment: () => ({ electron: '44', node: '24', platform: 'win32', architecture: 'x64', appVersion: 'root-fixture' }),
        getStatus: () => ({ state: 'READY', instanceId: 'root-diagnostic-instance' }),
        startService: () => ({ state: 'READY', instanceId: 'root-diagnostic-instance' }),
        stopService: () => ({ state: 'STOPPED', instanceId: null }),
        chooseClient: () => ({ directory: 'D:\\root-fixture\\diagnostic-client' }),
        chooseBundle: () => ({ directory: 'D:\\root-fixture\\bundle' }),
        inspectBundle: () => ({ tupleId: 'root-readonly-bundle', state: 'observed', artifactsVerified: 10, manifestComplete: true, issues: [] }),
    };
    window.apDesktop = new Proxy({}, { get: (_, method) => async (...args) => {
        audit.calls.push({ method, args: structuredClone(args) });
        if (!handlers[method]) audit.unexpected.push(method);
        try { return { ok: true, value: structuredClone(await handlers[method](...args)) }; }
        catch (error) { return { ok: false, error }; }
    } });
});

const nav = label => page.getByRole('tab', { name: new RegExp(label) });
const button = label => page.getByRole('button', { name: label, exact: true });
const countCalls = method => page.evaluate(name => window.rootAudit.calls.filter(call => call.method === name).length, method);
const record = label => { checks.push(label); console.log(`PASS ${label}`); };
async function activateSave(name) {
    await nav('环境与存档').click();
    await page.getByRole('listitem').filter({ hasText: name }).getByRole('button', { name: '使用此存档', exact: true }).click();
    await page.waitForFunction(expected => window.rootAudit.deployment.activeSaveId === expected,
        name === 'Root Alpha' ? '11111111-1111-4111-8111-111111111111' : '22222222-2222-4222-8222-222222222222');
}

try {
    await page.goto('http://127.0.0.1/', { waitUntil: 'networkidle' });
    await button('启动服务').waitFor();
    assert.equal(await countCalls('startLocalService'), 0);
    assert.equal(await countCalls('launchLocalClient'), 0);
    assert.equal(await page.getByRole('tab').count(), 4);
    record('Cold entry is stopped, with four approved navigation items and no automatic launch');

    await button('启动服务').click();
    await button('停止服务').waitFor();
    assert.equal(await countCalls('launchLocalClient'), 0);
    await nav('GM 工作台').click();
    await page.getByRole('button', { name: '添加 Root Item ID 1', exact: true }).waitFor();
    await page.getByRole('textbox', { name: '邮件标题', exact: true }).fill('Root Alpha draft');
    await page.getByRole('textbox', { name: '邮件正文', exact: true }).fill('Root preserved body');
    await page.getByRole('textbox', { name: '搜索物品', exact: true }).fill('1');
    const expiry = page.getByRole('textbox', { name: '有效天数', exact: true });
    await expiry.fill('1.5');
    await expiry.blur();
    assert.equal(await expiry.inputValue(), '1.5');
    assert.equal(await expiry.getAttribute('aria-invalid'), 'true');
    assert(await button('发送邮件到当前本地存档').isDisabled());
    await expiry.fill('30');
    await page.getByRole('textbox', { name: '邮件正文', exact: true }).fill('a'.repeat(1001));
    assert(await button('发送邮件到当前本地存档').isDisabled());
    await page.getByRole('textbox', { name: '邮件正文', exact: true }).fill('Root preserved body');
    record('GM retains fractional input for correction and blocks 1001-character mail');

    await button('发送邮件到当前本地存档').click();
    await page.waitForFunction(() => window.rootAudit.gmRequests.length === 2);
    const requests = await page.evaluate(() => window.rootAudit.gmRequests);
    assert.equal(requests[0].operationId, requests[1].operationId);
    assert.equal(requests[0].expectedRevision, 7);
    assert.equal(requests[1].expectedRevision, 8);
    assert.deepEqual(requests[0].payload, requests[1].payload);
    await page.getByText(/邮件已在线送达/).waitFor();
    assert.equal(await page.getByRole('textbox', { name: '邮件标题', exact: true }).inputValue(), 'Root Alpha draft');
    assert.equal(await page.getByRole('textbox', { name: '搜索物品', exact: true }).inputValue(), '1');
    record('Revision conflict retries with the same operationId and preserves draft/catalog');

    await nav('修正者消息').click();
    await page.getByRole('combobox', { name: '发信修正者', exact: true }).selectOption('1');
    await page.getByRole('textbox', { name: '消息正文', exact: true }).fill('a'.repeat(1001));
    assert(await button('以选定修正者身份发送消息到当前本地存档').isDisabled());
    await page.getByRole('textbox', { name: '消息正文', exact: true }).fill('   ');
    assert(await button('以选定修正者身份发送消息到当前本地存档').isDisabled());
    await nav('自定义邮件').click();
    record('Character message uses sender semantics and blocks whitespace/oversized content');

    await nav('指挥台').click();
    await page.evaluate(() => { window.rootAudit.metadataDelay = 700; });
    await button('停止服务').click();
    await button('正在完成操作…').waitFor();
    assert(await button('正在完成操作…').isDisabled());
    assert(await page.getByText('正在处理本机操作，请稍候', { exact: true }).isVisible());
    assert.equal(await page.getByText('请先在“环境与存档”完成客户端与存档配置', { exact: true }).count(), 0);
    await button('启动服务').waitFor();
    await page.evaluate(() => { window.rootAudit.metadataDelay = 0; });
    record('Shutdown metadata refresh shows a waiting state instead of a missing-configuration warning');
    await activateSave('Root Beta');
    assert.equal(await countCalls('saveDeploymentClient'), 0);
    assert.equal(await countCalls('launchLocalClient'), 0);
    assert.equal(await page.evaluate(() => window.rootAudit.deployment.pendingClientDirectory), 'D:\\root-fixture\\pending-client');
    await nav('GM 工作台').click();
    assert.equal(await page.getByRole('textbox', { name: '邮件标题', exact: true }).inputValue(), '');
    await page.getByRole('textbox', { name: '邮件标题', exact: true }).fill('Root Beta draft');
    await activateSave('Root Alpha');
    await nav('GM 工作台').click();
    assert.equal(await page.getByRole('textbox', { name: '邮件标题', exact: true }).inputValue(), 'Root Alpha draft');
    assert.equal(await countCalls('startLocalService'), 1, 'Switching a save must not start the service');
    // A stopped service has no live GM catalog. Reopen it manually to verify
    // the retained filter when that catalog becomes available again.
    await nav('指挥台').click();
    await button('启动服务').click();
    await button('停止服务').waitFor();
    await nav('GM 工作台').click();
    assert.equal(await page.getByRole('textbox', { name: '搜索物品', exact: true }).inputValue(), '1');
    await nav('指挥台').click();
    await button('停止服务').click();
    await button('启动服务').waitFor();
    record('Save switching preserves pending directory and isolates/restores GM draft and filters');

    await nav('环境与存档').click();
    await button('新建存档').click();
    await page.getByRole('textbox', { name: '存档名称', exact: true }).fill('Root　Save');
    assert(await button('创建存档').isDisabled());
    await page.getByText(/请替换全角空格/).waitFor();
    await button('收起新建表单').click();
    record('New-save validation blocks fullwidth spaces before IPC');

    await nav('指挥台').click();
    await button('启动服务').click();
    await button('停止服务').waitFor();
    await button('启动客户端').click();
    await button('请先退出游戏客户端').waitFor();
    assert(await button('请先退出游戏客户端').isDisabled());
    assert.equal(await countCalls('launchLocalClient'), 1);
    await nav('环境与存档').click();
    assert(await button('添加已有存档').isDisabled());
    assert(await button('新建存档').isDisabled());
    await page.evaluate(() => { Object.assign(window.rootAudit.client, { state: 'closed', canLaunch: true, blocksServiceShutdown: false }); });
    await nav('指挥台').click();
    await page.waitForFunction(() => [...document.querySelectorAll('button')].some(element => element.textContent.trim() === '停止服务' && !element.disabled));
    record('Client launch remains manual; active client blocks shutdown and configuration edits');

    await page.evaluate(() => { window.rootAudit.failPoll = true; window.rootAudit.failAction = true; });
    await button('刷新状态').click();
    await page.getByText('Root polling failed', { exact: true }).waitFor();
    await page.getByText('Root action failed', { exact: true }).waitFor();
    await page.evaluate(() => { window.rootAudit.failPoll = false; });
    await page.getByText('Root polling failed', { exact: true }).waitFor({ state: 'hidden' });
    assert(await page.getByText('Root action failed', { exact: true }).isVisible());
    await page.evaluate(() => { window.rootAudit.failAction = false; });
    await button('刷新状态').click();
    await page.getByText('Root action failed', { exact: true }).waitFor({ state: 'hidden' });
    await nav('环境与存档').click();
    await button('打开本次日志目录').click();
    await page.getByText('Root log opening failed', { exact: true }).waitFor();
    await nav('指挥台').click();
    assert.equal(await page.getByText('Root log opening failed', { exact: true }).isVisible(), false);
    record('Polling, mutation and log-opening failures remain separate and recover independently');

    await nav('观测与诊断').click();
    await nav('请求流水').click();
    await page.getByRole('searchbox').fill('root-filter');
    await nav('指挥台').click();
    await nav('观测与诊断').click();
    assert.equal(await page.getByRole('searchbox').inputValue(), 'root-filter');
    await page.getByRole('searchbox').fill('');
    await page.evaluate(() => { window.rootAudit.holdRequest = true; });
    await page.waitForFunction(() => typeof window.rootAudit.releaseRequest === 'function');
    await page.evaluate(() => { window.rootAudit.service.state = 'DRAINING'; window.rootAudit.service.serviceReady = false; });
    await page.getByRole('heading', { name: '正在停止', exact: true, includeHidden: true }).waitFor({ state: 'attached' });
    await page.evaluate(() => {
        window.rootAudit.requestEntries.push({ id: 1, at: new Date().toISOString(), transport: 'game', command: 101, name: 'root_terminal_tail', status: 'ok', durationMs: 10, resultCode: 0, error: null });
        window.rootAudit.service.state = 'STOPPED';
    });
    await page.getByRole('heading', { name: '已停止', exact: true, includeHidden: true }).waitFor({ state: 'attached' });
    await page.evaluate(() => window.rootAudit.releaseRequest());
    await page.getByText(/root_terminal_tail/).waitFor();
    assert(await button('实时跟随已停止').isDisabled());
    record('Request filters persist and terminal tail drains behind an in-flight request');

    await page.goto('http://127.0.0.1/?resume=1', { waitUntil: 'networkidle' });
    const retainedName = page.getByRole('textbox', { name: '存档名称', exact: true });
    assert.equal(await retainedName.inputValue(), 'Root retained preparation');
    assert(await retainedName.isDisabled());
    await page.getByRole('contentinfo').getByRole('button', { name: /继续上次准备|重试准备/ }).click();
    await page.locator('.ap-service-console').waitFor();
    const prepared = await page.evaluate(() => window.rootAudit.calls.find(call => call.method === 'prepareDeployment').args[0]);
    assert.deepEqual(prepared, { mode: 'new', name: 'Root retained preparation', skipPrologue: true });
    assert.equal(await countCalls('startLocalService'), 0);
    assert.equal(await countCalls('launchLocalClient'), 0);
    record('Interrupted preparation keeps original parameters and completes without automatic launches');

    assert.deepEqual(await page.evaluate(() => window.rootAudit.unexpected), []);
    assert.deepEqual(errors, []);
    passed = true;
    console.log(JSON.stringify({ passed, checks: checks.length, errors }, null, 2));
} catch (error) {
    await page.screenshot({ path: resolve(output, 'root-business-failure.png') });
    throw error;
} finally {
    await writeFile(resolve(output, 'root-business-results.json'), JSON.stringify({
        verifiedAt: new Date().toISOString(), passed, syntheticBridgeOnly: true,
        productionRenderer: true, checks, errors,
    }, null, 4) + '\n');
    await browser.close();
}
