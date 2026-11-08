import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const ARGON_ROOT = path.resolve(SCRIPT_DIR, '..');
const DIST_DIR = path.join(ARGON_ROOT, 'dist');
const QA_DIR = fileURLToPath(new URL('../../../../qa/argon-design-20261108/', import.meta.url));

const MIME_TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.svg': 'image/svg+xml',
    '.png': 'image/png',
    '.json': 'application/json; charset=utf-8',
};

function startStaticServer(rootDir) {
    return new Promise((resolve, reject) => {
        const server = http.createServer(async (req, res) => {
            try {
                const reqUrl = new URL(req.url || '/', 'http://127.0.0.1');
                let relPath = decodeURIComponent(reqUrl.pathname);
                if (relPath === '/' || relPath === '') {
                    relPath = '/index.html';
                }
                const target = path.resolve(rootDir, '.' + relPath);
                if (!target.startsWith(rootDir)) {
                    res.writeHead(403);
                    res.end('Forbidden');
                    return;
                }
                const data = await fs.readFile(target);
                const ext = path.extname(target).toLowerCase();
                res.writeHead(200, { 'Content-Type': MIME_TYPES[ext] || 'application/octet-stream' });
                res.end(data);
            } catch {
                res.writeHead(404);
                res.end('Not found');
            }
        });
        server.on('error', reject);
        server.listen(0, '127.0.0.1', () => {
            const addr = server.address();
            resolve({ server, baseUrl: `http://127.0.0.1:${addr.port}` });
        });
    });
}

async function assertNoHorizontalOverflow(page, label) {
    const metrics = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
    }));
    assert.ok(
        metrics.scrollWidth <= metrics.innerWidth + 1,
        `[${label}] horizontal overflow detected: scrollWidth=${metrics.scrollWidth}, innerWidth=${metrics.innerWidth}`,
    );
    return metrics;
}

async function run() {
    await fs.mkdir(QA_DIR, { recursive: true });
    const { server, baseUrl } = await startStaticServer(DIST_DIR);
    const consoleErrors = [];
    const pageErrors = [];
    const checks = [];
    const browser = await chromium.launch({ channel: 'chrome', headless: true });

    try {
        const context = await browser.newContext({ viewport: { width: 1360, height: 900 } });
        const page = await context.newPage();
        page.on('console', (msg) => {
            if (msg.type() === 'error') {
                consoleErrors.push(msg.text());
            }
        });
        page.on('pageerror', (err) => {
            pageErrors.push(err.message);
        });

        // 1. Overview Dark 1360x900
        await page.goto(`${baseUrl}/?theme=dark`, { waitUntil: 'networkidle' });
        await page.waitForSelector('h1:has-text("运行中")');
        assert.equal(await page.evaluate(() => typeof window.apDesktop), 'undefined', 'Must never expose or use window.apDesktop');
        await page.mouse.move(960, 320);
        await page.waitForTimeout(300);
        await assertNoHorizontalOverflow(page, 'overview-dark-1360');
        await page.screenshot({ path: path.join(QA_DIR, '01-overview-dark-1360x900.png'), fullPage: false });
        checks.push({ id: 'overview-dark-1360', ok: true });

        // Modal keyboard Esc & Focus Restoration
        const helpBtn = page.getByRole('button', { name: '客户端启动步骤' });
        await helpBtn.focus();
        await helpBtn.click();
        await page.waitForSelector('[role="dialog"][aria-label="客户端启动与退出守则"]');
        await page.keyboard.press('Escape');
        await page.waitForTimeout(80);
        const restoredFocus = await page.evaluate(() => document.activeElement?.textContent?.trim());
        assert.equal(restoredFocus, '客户端启动步骤', 'Focus should restore to help trigger button after Esc');
        checks.push({ id: 'modal-esc-focus-restore', ok: true });

        // Launch client -> verifies running blocks stopService -> closes in lab
        await page.getByRole('button', { name: '启动客户端' }).click();
        await page.waitForSelector('button:has-text("请先退出游戏客户端")');
        const stopDisabled = await page.getByRole('button', { name: '请先退出游戏客户端' }).isDisabled();
        assert.equal(stopDisabled, true, 'Stop service must disable when client is running');
        checks.push({ id: 'client-blocks-stop-service', ok: true });

        // Poll error vs Action error isolation
        await page.goto(`${baseUrl}/?scenario=console-poll-isolation&theme=light`, { waitUntil: 'networkidle' });
        await page.waitForSelector('text=服务操作未完成');
        await page.waitForSelector('text=后台状态轮询读取失败');
        await page.getByRole('button', { name: '重试读取' }).click();
        await page.waitForTimeout(100);
        assert.equal(await page.locator('text=后台状态轮询读取失败').count(), 0, 'Poll notice should clear');
        assert.equal(await page.locator('text=服务操作未完成').count(), 1, 'Action error must persist when poll recovers');
        await page.screenshot({ path: path.join(QA_DIR, '02-overview-light-1360x900.png'), fullPage: false });
        checks.push({ id: 'poll-vs-action-error-isolation', ok: true });

        // 2. Environment & Save Isolation + Pending Dir + Long Path
        await page.goto(`${baseUrl}/?scenario=console-env-pending-dir&theme=dark`, { waitUntil: 'networkidle' });
        await page.waitForSelector('h1:has-text("环境与存档")');
        await assertNoHorizontalOverflow(page, 'env-longpath-dark-1360');
        const longPathText = await page.locator('.ag-path-box').nth(1).textContent();
        assert.ok(longPathText.includes('Official_CN_Production_Build'), 'Long pending path should render cleanly');
        // Switch active save and ensure pending directory does NOT auto-submit or reset!
        const switchBtn = page.getByRole('button', { name: '切换至此存档' }).first();
        await switchBtn.click();
        await page.waitForTimeout(550);
        const pendingAfterSwitch = await page.locator('.ag-path-box').nth(1).textContent();
        assert.ok(pendingAfterSwitch.includes('Official_CN_Production_Build'), 'Switching save must preserve pending client directory without committing it');
        // Test log folder isolated error
        await page.getByRole('button', { name: '模拟日志打开失败' }).click();
        await page.waitForSelector('text=日志目录访问失败');
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.waitForTimeout(150);
        await page.screenshot({ path: path.join(QA_DIR, '04-environment-pending-longpath-dark-1360x900.png'), fullPage: true });
        checks.push({ id: 'env-pending-dir-save-switch-isolation', ok: true });

        // Runtime read-only lock guard
        await page.goto(`${baseUrl}/?scenario=console-env-readonly&theme=dark`, { waitUntil: 'networkidle' });
        await page.waitForSelector('text=当前处于只读保护状态');
        assert.equal(await page.getByRole('button', { name: '选择客户端目录' }).isDisabled(), true, 'Environment edit must lock while service/client running');
        checks.push({ id: 'env-runtime-readonly-lock', ok: true });

        // 3. GM Studio: Integer validation, Whitespace validation, Filter preservation, Per-save isolation
        await page.goto(`${baseUrl}/?section=gm&theme=dark`, { waitUntil: 'networkidle' });
        await page.waitForSelector('h1:has-text("GM 工作台")');

        // Enter decimal 1.5 into expiryDays -> expect explicit integer error
        const expiryInput = page.locator('label:has-text("有效期")').locator('..').locator('input');
        await expiryInput.fill('1.5');
        await page.waitForSelector('text=有效期天数须为 1 到 365 的整数');
        await expiryInput.fill('30');
        assert.equal(await page.locator('text=有效期天数须为 1 到 365 的整数').count(), 0);

        // Fill mail + whitespace check first, then valid mail
        const titleInput = page.getByLabel('邮件标题');
        const bodyArea = page.getByLabel('邮件正文');
        await bodyArea.fill('   ');
        await page.waitForSelector('text=邮件正文不能只包含空格');
        await titleInput.fill('星枢观测补给信函');
        await bodyArea.fill('测试多存档隔离与发送后筛选条件保留。');

        // Catalog search + add attachment + verify qty width >= 60px
        const catSearch = page.getByLabel('检索物品编号或名称');
        await catSearch.fill('稳定剂');
        await page.waitForSelector('text=相位稳定剂');
        await page.locator('.gm-catalog-row:has-text("相位稳定剂")').getByRole('button', { name: '+ 加入附件' }).click();
        const qtyInputBox = await page.locator('.gm-att-row .ag-num__input').first().boundingBox();
        assert.ok(qtyInputBox && qtyInputBox.width >= 60, `Attachment qty input width too narrow: ${qtyInputBox?.width}`);

        // Submit mail and verify draft + catalog filter are retained!
        await page.getByRole('button', { name: '发送自定义邮件' }).click();
        await page.waitForSelector('text=投递状态');
        assert.equal(await titleInput.inputValue(), '星枢观测补给信函', 'Draft title must be kept after send');
        assert.equal(await catSearch.inputValue(), '稳定剂', 'Catalog filter must be kept after send');
        await page.evaluate(() => window.scrollTo(0, 220));
        await page.waitForTimeout(150);
        await page.screenshot({ path: path.join(QA_DIR, '03-gm-studio-dark-1360x900.png'), fullPage: false });

        // Check History summary column width >= 150px
        await page.getByRole('tab', { name: /发送记录/ }).click();
        const summaryBox = await page.locator('.gm-table__summary').first().boundingBox();
        assert.ok(summaryBox && summaryBox.width >= 150, `GM history summary column width too narrow: ${summaryBox?.width}`);

        // Check Character message sender semantics & whitespace-only error
        await page.getByRole('tab', { name: /修正者消息/ }).click();
        await page.waitForSelector('text=以选定修正者身份发送消息');
        const senderSelect = page.getByLabel('发信修正者');
        await senderSelect.selectOption('90002');
        await page.getByLabel('消息正文').fill('   ');
        await page.waitForSelector('text=消息正文不能只包含空格');
        await page.getByLabel('消息正文').fill('观测校准报告已整理完成，请本地管理员查阅。');
        await page.waitForSelector('text=当前本地管理员 · 活动存档');
        await page.getByRole('button', { name: '以选定修正者身份发送消息到当前本地存档' }).click();
        await page.waitForSelector('text=投递状态');
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.waitForTimeout(150);
        await page.screenshot({ path: path.join(QA_DIR, '11-gm-character-message-dark-1360x900.png'), fullPage: false });
        await page.getByRole('tab', { name: /发送记录/ }).click();
        await page.waitForSelector('text=修正者消息（发信：托特）');
        await page.getByRole('tab', { name: /自定义邮件/ }).click();

        // Check Per-Save GM draft isolation (stop service -> switch save -> assert empty draft -> switch back)
        await page.getByRole('tab', { name: /指挥台/ }).click();
        await page.getByRole('button', { name: '停止服务' }).click();
        await page.waitForSelector('text=服务已正常停止');
        await page.getByRole('tab', { name: /环境与存档/ }).click();
        await page.getByRole('button', { name: '切换至此存档' }).first().click();
        await page.waitForTimeout(500);
        await page.getByRole('tab', { name: /GM 工作台/ }).click();
        assert.equal(await page.getByLabel('邮件标题').inputValue(), '', 'Second save must have clean isolated draft');
        // Switch back to Save 1 and confirm draft A survived!
        await page.getByRole('tab', { name: /环境与存档/ }).click();
        await page.getByRole('button', { name: '切换至此存档' }).first().click();
        await page.waitForTimeout(500);
        await page.getByRole('tab', { name: /GM 工作台/ }).click();
        assert.equal(await page.getByLabel('邮件标题').inputValue(), '星枢观测补给信函', 'Original save draft must restore after switch back');
        checks.push({ id: 'gm-validation-retention-isolation', ok: true });

        // 4. Diagnostics & Request Log retention across nav switches
        await page.getByRole('tab', { name: /观测与诊断/ }).click();
        await page.getByRole('tab', { name: /请求流水/ }).click();
        const reqSearch = page.getByLabel('按 #指令号 或 端点名称 过滤');
        await reqSearch.fill('7204');
        await page.waitForSelector('text=station.sync_state');
        assert.equal(await page.getByRole('button', { name: '实时跟随已停止' }).isDisabled(), true, 'Follow button disabled while service stopped');
        // Switch away to Overview and back to Telemetry -> filter remains
        await page.getByRole('tab', { name: /指挥台/ }).click();
        await page.getByRole('tab', { name: /观测与诊断/ }).click();
        assert.equal(await reqSearch.inputValue(), '7204', 'Request search filter must retain across nav switches');

        // Diagnostics tab + businessReady: false invariant
        await page.getByRole('tab', { name: /材料与制品诊断/ }).click();
        await page.waitForSelector('text=businessReady: false');
        await page.getByRole('button', { name: '模拟缺 role 降级态' }).click();
        await page.waitForSelector('text=缺少 role: login_plan');
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.waitForTimeout(150);
        await page.screenshot({ path: path.join(QA_DIR, '05-diagnostics-dark-1360x900.png'), fullPage: true });
        checks.push({ id: 'telemetry-requests-diagnostics-invariants', ok: true });

        // 5. Setup Flow: Discovery retry, unknown client, fullwidth space name, pending resume
        await page.goto(`${baseUrl}/?scenario=setup-discovery-fail&theme=light`, { waitUntil: 'networkidle' });
        await page.waitForSelector('text=读取本机部署状态失败');
        await page.getByRole('button', { name: '重试配置检查' }).click();
        await page.waitForSelector('h1:has-text("本地部署首次配置")');

        // Unknown client blocks submit
        await page.goto(`${baseUrl}/?scenario=setup-unknown-client&theme=light`, { waitUntil: 'networkidle' });
        await page.waitForSelector('text=未识别到可用官服客户端');
        assert.equal(await page.getByRole('button', { name: '完成绑定并准备本地存档' }).isDisabled(), true);

        // Fullwidth space save name triggers inline validation
        const setupSaveInput = page.getByLabel('新存档名称');
        await setupSaveInput.fill('测试\u3000存档');
        await page.waitForSelector('text=请替换全角空格');

        // Pending preparation locked resume -> completes -> explicit manual start notice
        await page.goto(`${baseUrl}/?scenario=setup-pending-resume&theme=light`, { waitUntil: 'networkidle' });
        await page.waitForSelector('text=已保留上次未完成的准备参数');
        await page.screenshot({ path: path.join(QA_DIR, '06-setup-pending-resume-light-1360x900.png'), fullPage: false });
        assert.equal(await page.getByLabel('新存档名称').isDisabled(), true, 'Name input must be locked while pendingPreparation exists');
        await page.getByRole('button', { name: '继续上次准备' }).click();
        await page.waitForSelector('text=本地服务与游戏客户端当前均未自动启动', { timeout: 4000 });
        checks.push({ id: 'setup-all-gates-and-recovery', ok: true });

        // 6. Design System View & Reduced Motion
        await page.goto(`${baseUrl}/?mode=design-system&theme=dark&motion=reduced`, { waitUntil: 'networkidle' });
        await page.waitForSelector('h1:has-text("星枢仪设计语言与组件文档")');
        const reducedAttr = await page.evaluate(() => document.documentElement.dataset.agReducedMotion);
        assert.equal(reducedAttr, 'true', 'Reduced motion attribute must set cleanly');
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.waitForTimeout(150);
        await page.screenshot({ path: path.join(QA_DIR, '07-design-system-dark-1360x900.png'), fullPage: true });
        await page.getByRole('tab', { name: /交互原语图库/ }).click();
        await page.waitForSelector('text=按钮语义与非颜色独占状态徽章');
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.waitForTimeout(150);
        await page.screenshot({ path: path.join(QA_DIR, '12-design-system-components-dark-1360x900.png'), fullPage: true });
        checks.push({ id: 'design-system-and-reduced-motion', ok: true });

        // 7. Compact Desktop 800x640 (Dark Overview + Light GM)
        await page.setViewportSize({ width: 800, height: 640 });
        await page.goto(`${baseUrl}/?theme=dark`, { waitUntil: 'networkidle' });
        await page.waitForTimeout(250);
        await assertNoHorizontalOverflow(page, 'compact-800x640-overview-dark');
        await page.screenshot({ path: path.join(QA_DIR, '08-compact-800x640-overview-dark.png'), fullPage: false });

        await page.goto(`${baseUrl}/?section=gm&theme=light`, { waitUntil: 'networkidle' });
        await page.waitForTimeout(250);
        await assertNoHorizontalOverflow(page, 'compact-800x640-gm-light');
        await page.screenshot({ path: path.join(QA_DIR, '09-compact-800x640-gm-light.png'), fullPage: false });
        checks.push({ id: 'viewport-800x640-light-dark', ok: true });

        // 8. Mobile 390x844 Robustness Check
        await page.setViewportSize({ width: 390, height: 844 });
        await page.goto(`${baseUrl}/?theme=dark`, { waitUntil: 'networkidle' });
        await page.waitForTimeout(250);
        await assertNoHorizontalOverflow(page, 'mobile-390x844-overview');
        await page.screenshot({ path: path.join(QA_DIR, '10-mobile-390x844-overview-dark.png'), fullPage: false });

        await page.goto(`${baseUrl}/?section=gm&theme=dark`, { waitUntil: 'networkidle' });
        await page.locator('.gm-catalog-row').first().getByRole('button', { name: '+ 加入附件' }).click();
        const mobileQtyBox = await page.locator('.gm-att-row .ag-num__input').first().boundingBox();
        assert.ok(mobileQtyBox && mobileQtyBox.width >= 60, `390px attachment qty input width too narrow: ${mobileQtyBox?.width}`);
        await assertNoHorizontalOverflow(page, 'mobile-390x844-gm');
        checks.push({ id: 'viewport-390x844-robustness', ok: true });

        assert.equal(consoleErrors.length, 0, `Unexpected console errors: ${consoleErrors.join('; ')}`);
        assert.equal(pageErrors.length, 0, `Unexpected page errors: ${pageErrors.join('; ')}`);

        const report = {
            verifiedAt: new Date().toISOString(),
            status: 'PASSED',
            checksCount: checks.length,
            checks,
            consoleErrors,
            pageErrors,
            screenshotsDir: QA_DIR,
            notes: [
                'All verifications executed in headless Chromium against built Argon prototype dist/ with synthetic state only.',
                'window.apDesktop, native Windows dialogs, real saves, real game process, and real credentials were NOT touched.',
            ],
        };
        await fs.writeFile(path.join(QA_DIR, 'verification-results.json'), JSON.stringify(report, null, 4) + '\n', 'utf8');
        console.log('VERIFICATION PASSED:', JSON.stringify(report, null, 2));
    } finally {
        await browser.close();
        server.close();
    }
}

run().catch((err) => {
    console.error('VERIFICATION FAILED:', err);
    process.exitCode = 1;
});
