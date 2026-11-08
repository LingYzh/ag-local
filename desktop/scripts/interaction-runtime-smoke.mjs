import { build } from 'vite';
import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve, extname, relative } from 'node:path';

const root = resolve(import.meta.dirname, '..');
const output = resolve(root, 'qa/interaction-fixes-20261108/runtime');
const bundle = resolve(output, 'renderer');
await mkdir(output, { recursive: true });
if (!process.argv.includes('--reuse-build')) await build({ configFile: resolve(root, 'vite.config.ts'), logLevel: 'error', build: { outDir: bundle } });
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const results = [];
const errors = [];
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin !== 'http://127.0.0.1') return route.abort();
    const file = resolve(bundle, `.${decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname)}`);
    if (relative(bundle, file).startsWith('..')) return route.abort();
    try {
        await route.fulfill({ status: 200, contentType: ({ '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml' })[extname(file)], body: await readFile(file) });
    } catch { await route.fulfill({ status: 404, body: '' }); }
});
page.on('pageerror', error => errors.push(error.message));
await page.addInitScript(() => {
    const now = new Date().toISOString();
    const saveId = '11111111-1111-4111-8111-111111111111';
    const deployment = {
        supported: true, needsSetup: false, busy: false, state: 'complete', stage: null, errorText: null,
        clientDirectory: 'D:\\fixture\\game', clientLabel: '5.3.1', clientVersion: '308 / 321',
        dataDirectory: 'D:\\fixture\\saves', pendingClientDirectory: null, pendingClientVersion: null,
        saves: [{ id: saveId, name: 'Fixture Save', nickname: 'Audit', level: 25, lastUsedLabel: '2026/11/08', updatedAt: now, metadataError: false, origin: 'new' }], activeSaveId: saveId,
    };
    const service = {
        state: 'READY', serviceReady: true, configured: true, ownerId: 'audit-owner', canStart: false, canStop: true, events: [], lastError: null,
        save: { revision: 1, transactionCount: 2, updatedAt: now, verified: true },
        snapshot: { instanceId: 'audit-instance', startedAt: now, listeners: [], manifestSha256: 'a'.repeat(64), profileSha256: 'b'.repeat(64), outputDirectory: 'D:\\fixture\\logs' },
    };
    const client = { state: 'closed', canLaunch: true, blocksServiceShutdown: false, lastError: null };
    const audit = window.audit = { deployment, service, client, calls: {}, failPoll: false, failClientPoll: false, refreshDelay: 0, launches: 0,
        gmFails: location.search.includes('gmfail'), gmDelay: 0, requests: [], holdRequests: false, releaseRequest: null,
        addError: false, setupFails: location.search.includes('startupfail') };
    if (location.search.includes('unrecognized') || location.search.includes('startupfail') || location.search.includes('resume')) {
        deployment.needsSetup = true;
        deployment.state = 'idle';
        deployment.clientVersion = null;
        deployment.clientLabel = null;
        deployment.saves = [];
        deployment.activeSaveId = null;
    }
    if (location.search.includes('resume')) {
        deployment.clientVersion = '308/321';
        deployment.state = 'failed';
        deployment.pendingPreparation = { name: 'Prepared Save', skipPrologue: true };
    }
    const handlers = {
        getDeploymentSetup: () => { if (audit.setupFails) throw { code: 'AUDIT_TRANSIENT_SETUP', detail: 'Temporary setup discovery failure' }; return deployment; },
        refreshDeploymentMetadata: () => deployment,
        chooseDeploymentClient: () => deployment,
        addExistingSave: () => { if (audit.addError) throw { code: 'DEPLOYMENT_SAVE_DUPLICATE', detail: 'duplicate' }; return deployment; },
        prepareDeployment: request => { audit.preparedRequest = request; deployment.needsSetup = false; deployment.state = 'complete'; deployment.activeSaveId = saveId; deployment.pendingPreparation = null; return deployment; },
        getLocalServiceStatus: () => { if (location.search.includes('startupfail')) throw { code: 'LOCAL_SERVICE_UNCONFIGURED', detail: '本地游戏服务未配置。' }; if (audit.failPoll) throw { code: 'AUDIT_TEMPORARY', detail: 'Audit temporary service status failure' }; return service; },
        getLocalClientStatus: () => { if (location.search.includes('startupfail')) throw { code: 'LOCAL_SERVICE_UNCONFIGURED', detail: '本地游戏服务未配置。' }; if (audit.failClientPoll) throw { code: 'AUDIT_TEMPORARY', detail: 'Audit temporary client status failure' }; return client; },
        refreshLocalService: async () => { await new Promise(r => setTimeout(r, audit.refreshDelay)); return service; },
        gmView: async () => { await new Promise(r => setTimeout(r, audit.gmDelay)); if (audit.gmFails) throw { code: 'SERVICE_BUSY', detail: 'fixture gm failure' }; return { revision: 1, items: [{ id: 1, name: 'Audit Item', category: 'material', category_name: 'Material' }], characters: [{ id: 1, name: 'Audit Character' }], history: [] }; },
        gmSend: request => { audit.gmDelay = 800; return { operationId: request.operationId, id: 1, kind: request.payload.kind, revision: 2, duplicate: false, delivery: 'online' }; },
        launchLocalClient: () => { audit.launches++; return client; },
        getEnvironment: () => ({ electron: '44', node: '24', platform: 'win32', architecture: 'x64', appVersion: 'fixture' }),
        getStatus: () => ({ state: 'READY', instanceId: 'diagnostic-fixture' }),
        chooseClient: () => ({ directory: 'D:\\fixture\\game' }),
        chooseBundle: () => ({ directory: 'D:\\fixture\\bundle' }),
        inspectBundle: () => ({ tupleId: 'audit-bundle', state: 'observed', artifactsVerified: 0, manifestComplete: false, issues: ['Fixture issue'] }),
        openLocalServiceLogs: () => { throw { code: 'AUDIT_LOG_OPEN_FAILED', detail: 'Audit log folder failed to open' }; },
        getLocalRequests: async query => {
            const entries = structuredClone(audit.requests.filter(entry => entry.id > query.after));
            if (audit.holdRequests) { audit.holdRequests = false; await new Promise(resolve => { audit.releaseRequest = resolve; }); }
            return { entries, nextCursor: entries.at(-1)?.id ?? query.after, dropped: 0 };
        },
    };
    window.apDesktop = new Proxy({}, { get: (_, method) => async (...args) => {
        audit.calls[method] = (audit.calls[method] ?? 0) + 1;
        try { return { ok: true, value: structuredClone(await handlers[method](...args)) }; }
        catch (error) { return { ok: false, error }; }
    } });
});

// Preserve the original behavioral scenarios while following the approved four-tab IA.
const nav = name => ({ click: async () => {
    const label = ({ '服务总览': '指挥台', '运行记录': '观测与诊断', '材料检查': '观测与诊断' })[name] ?? name;
    await page.getByRole('tab', { name: label, exact: true }).click();
    if (name === '材料检查') await page.getByRole('tab', { name: '材料与制品诊断', exact: true }).click();
} });
const record = id => { results.push({ id, passed: true }); };
try {
    await page.goto('http://127.0.0.1/', { waitUntil: 'networkidle' });
    await nav('GM 工作台').click();
    await page.getByRole('textbox', { name: '邮件标题', exact: true }).fill('Preserved draft');
    await page.getByRole('textbox', { name: '邮件正文', exact: true }).fill('Preserved body');
    await page.getByRole('textbox', { name: '搜索物品', exact: true }).fill('1');
    await nav('修正者消息').click();
    await nav('自定义邮件').click();
    assert.equal(await page.getByRole('textbox', { name: '搜索物品', exact: true }).inputValue(), '1');
    await nav('服务总览').click();
    await nav('GM 工作台').click();
    assert.equal(await page.getByRole('textbox', { name: '邮件标题', exact: true }).inputValue(), 'Preserved draft');
    record('GM draft and catalog state retained');

    await page.evaluate(() => { window.audit.service.state = 'STOPPED'; window.audit.service.serviceReady = false; });
    await page.waitForFunction(() => document.querySelector('.cmd-hero-type__title')?.textContent?.trim() === '已停止');
    await page.evaluate(() => { window.audit.deployment.activeSaveId = '22222222-2222-4222-8222-222222222222'; });
    await nav('环境与存档').click();
    await nav('GM 工作台').click();
    assert.equal(await page.getByRole('textbox', { name: '邮件标题', exact: true }).inputValue(), '');
    await page.evaluate(() => { window.audit.deployment.activeSaveId = '11111111-1111-4111-8111-111111111111'; });
    await nav('环境与存档').click();
    await nav('GM 工作台').click();
    assert.equal(await page.getByRole('textbox', { name: '邮件标题', exact: true }).inputValue(), 'Preserved draft');
    await page.evaluate(() => { window.audit.service.state = 'READY'; window.audit.service.serviceReady = true; });
    await page.waitForFunction(() => document.querySelector('.cmd-hero-type__title')?.textContent?.trim() === '运行中');
    record('GM drafts remain isolated and recoverable per save');
    await page.getByRole('textbox', { name: '搜索物品', exact: true }).fill('1');

    await page.getByRole('button', { name: '发送邮件到当前本地存档', exact: true }).click();
    await page.waitForFunction(() => window.audit.calls.gmSend >= 1);
    assert.equal(await page.getByRole('textbox', { name: '搜索物品', exact: true }).inputValue(), '1');
    assert(await page.getByRole('button', { name: '添加 Audit Item ID 1', exact: true }).isVisible());
    await page.getByText(/邮件已在线送达/).waitFor();
    await page.waitForTimeout(850);
    assert.equal(await page.getByRole('textbox', { name: '搜索物品', exact: true }).inputValue(), '1');
    record('Successful GM send preserves catalog during refresh');

    await nav('运行记录').click();
    await nav('请求流水').click();
    await page.getByRole('searchbox').fill('filter');
    await nav('状态事件').click();
    await nav('请求流水').click();
    assert.equal(await page.getByRole('searchbox').inputValue(), 'filter');
    await nav('服务总览').click();
    await nav('运行记录').click();
    assert.equal(await page.getByRole('searchbox').inputValue(), 'filter');
    await page.getByRole('searchbox').fill('');
    record('Request filters survive both kinds of navigation');

    await nav('材料检查').click();
    await page.getByRole('button', { name: '选择客户端', exact: true }).click();
    await page.getByRole('button', { name: '选择目录', exact: true }).click();
    await page.getByRole('button', { name: '执行检查', exact: true }).click();
    await page.getByText('audit-bundle', { exact: true }).waitFor();
    await nav('服务总览').click();
    await nav('材料检查').click();
    assert(await page.getByRole('button', { name: '识别当前材料', exact: true }).isEnabled());
    assert(await page.getByText('audit-bundle', { exact: true }).isVisible());
    record('Material selections and diagnostic report retained');

    await nav('服务总览').click();
    await page.evaluate(() => { window.audit.failPoll = true; window.audit.failClientPoll = true; });
    await page.getByText('Audit temporary service status failure', { exact: true }).waitFor();
    await page.evaluate(() => { window.audit.failPoll = false; window.audit.failClientPoll = false; });
    await page.getByText('Audit temporary service status failure', { exact: true }).waitFor({ state: 'hidden' });
    assert.equal(await page.getByText('Audit temporary client status failure', { exact: true }).count(), 0);
    record('Healthy polling clears only polling errors');

    await page.evaluate(() => { window.audit.refreshDelay = 1000; });
    await page.getByRole('button', { name: '刷新状态', exact: true }).click();
    assert(await page.getByRole('button', { name: '启动客户端', exact: true }).isDisabled());
    assert(await page.getByRole('button', { name: '客户端启动步骤', exact: true }).isEnabled());
    await page.waitForTimeout(1100);
    await page.evaluate(() => { window.audit.refreshDelay = 0; });
    record('Busy launch disabled; help remains available');

    await nav('环境与存档').click();
    await page.getByRole('button', { name: '打开本次日志目录', exact: true }).click();
    await page.getByText('Audit log folder failed to open', { exact: true }).waitFor();
    await nav('服务总览').click();
    assert.equal(await page.getByText('Audit log folder failed to open', { exact: true }).isVisible(), false);
    record('Log opening failure stays with its action');

    await page.evaluate(() => { window.audit.service.state = 'STOPPED'; window.audit.service.serviceReady = false; window.audit.service.canStop = false; window.audit.addError = true; });
    await page.waitForFunction(() => document.querySelector('.cmd-hero-type__title')?.textContent?.trim() === '已停止');
    await nav('环境与存档').click();
    await page.getByRole('button', { name: '添加已有存档', exact: true }).click();
    await page.getByText('这个存档已在列表中，可以直接选择使用。', { exact: true }).waitFor();
    await nav('服务总览').click();
    await nav('环境与存档').click();
    await page.getByText('这个存档已在列表中，可以直接选择使用。', { exact: true }).waitFor();
    record('Navigation refresh preserves action errors');

    await page.evaluate(() => { window.audit.service.state = 'READY'; window.audit.service.serviceReady = true; window.audit.service.canStop = true; });
    await page.waitForFunction(() => document.querySelector('.cmd-hero-type__title')?.textContent?.trim() === '运行中');
    await nav('运行记录').click();
    await nav('请求流水').click();
    await page.evaluate(() => { window.audit.holdRequests = true; });
    await page.waitForFunction(() => typeof window.audit.releaseRequest === 'function');
    await page.evaluate(() => { window.audit.service.state = 'DRAINING'; window.audit.service.serviceReady = false; });
    await page.waitForFunction(() => document.querySelector('.cmd-hero-type__title')?.textContent?.trim() === '正在停止');
    await page.evaluate(() => {
        window.audit.requests.push({ id: 1, at: new Date().toISOString(), transport: 'game', command: 101, name: 'terminal_tail_fixture', status: 'ok', durationMs: 10, resultCode: 0, error: null });
        window.audit.service.state = 'STOPPED';
    });
    await page.waitForFunction(() => document.querySelector('.cmd-hero-type__title')?.textContent?.trim() === '已停止');
    await page.evaluate(() => window.audit.releaseRequest());
    await page.getByText(/terminal_tail_fixture/).waitFor();
    assert(await page.getByRole('button', { name: '实时跟随已停止', exact: true }).isDisabled());
    record('DRAINING to STOPPED queues terminal tail behind in-flight request');

    await page.goto('http://127.0.0.1/?gmfail=1', { waitUntil: 'networkidle' });
    await nav('GM 工作台').click();
    await page.getByText('本地服务正在执行其他操作，请稍后重试。', { exact: true }).waitFor();
    await page.waitForTimeout(2200);
    assert.equal(await page.evaluate(() => window.audit.calls.gmView), 1);
    await page.evaluate(() => { window.audit.gmFails = false; });
    await page.getByRole('button', { name: '刷新目录与记录', exact: true }).click();
    await page.getByRole('button', { name: '添加 Audit Item ID 1', exact: true }).waitFor();
    record('GM error does not retry every poll; visible refresh recovers');

    await page.goto('http://127.0.0.1/?unrecognized=1', { waitUntil: 'networkidle' });
    await page.getByText('未识别为受支持的客户端', { exact: true }).waitFor();
    assert(await page.getByRole('button', { name: '完成配置', exact: true }).isDisabled());
    await page.getByRole('button', { name: '新建存档', exact: true }).click();
    assert(await page.getByRole('textbox', { name: '存档名称', exact: true }).isVisible());
    record('Unrecognized setup explains blocker and new-save mode stays open');

    await page.goto('http://127.0.0.1/?startupfail=1', { waitUntil: 'networkidle' });
    await page.getByRole('button', { name: '重试配置检查', exact: true }).waitFor();
    assert.equal(await page.locator('.ap-service-console').count(), 0);
    await page.evaluate(() => { window.audit.setupFails = false; });
    await page.getByRole('button', { name: '重试配置检查', exact: true }).click();
    await page.getByRole('heading', { name: '配置本机环境', level: 1, exact: true }).waitFor();
    record('Transient setup discovery failure retries into first-run wizard');

    await page.goto('http://127.0.0.1/?resume=1', { waitUntil: 'networkidle' });
    const name = page.getByRole('textbox', { name: '存档名称', exact: true });
    assert.equal(await name.inputValue(), 'Prepared Save');
    assert(await name.isDisabled());
    await page.getByRole('contentinfo').getByRole('button', { name: /继续上次准备|重试准备/ }).click();
    await page.locator('.ap-service-console').waitFor();
    assert.deepEqual(await page.evaluate(() => window.audit.preparedRequest), { mode: 'new', name: 'Prepared Save', skipPrologue: true });
    record('Prepared setup restores original inputs and continues safely');

    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ checks: results, errors }, null, 4));
} finally {
    await writeFile(resolve(output, 'results.json'), JSON.stringify({ syntheticOnly: true, results, errors }, null, 4));
    await browser.close();
}
