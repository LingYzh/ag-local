import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { extname, relative, resolve } from 'node:path';
import { build } from 'vite';
import { chromium } from 'playwright';

const root = fileURLToPath(new URL('..', import.meta.url));
const output = resolve(root, '../qa/argon-migration-20261108/service-guards');
await mkdir(output, { recursive: true });
if (!process.argv.includes('--reuse-build')) await build({ configFile: resolve(root, 'vite.config.ts'), logLevel: 'error' });
const bundle = resolve(root, 'dist/renderer');
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const checks = [];
const errors = [];
const page = await browser.newPage();
page.on('pageerror', error => errors.push(error.message));
page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin !== 'http://ap-preview.local') return route.abort();
    const file = resolve(bundle, '.' + decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname));
    if (relative(bundle, file).startsWith('..')) return route.abort();
    try {
        await route.fulfill({ status: 200, contentType: ({ '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml' })[extname(file)], body: await readFile(file) });
    } catch { await route.fulfill({ status: 404, body: '' }); }
});
const button = name => page.getByRole('button', { name, exact: true });
const tab = name => page.getByRole('tab', { name, exact: true });
const serviceSelect = () => page.getByRole('combobox', { name: '切换服务预览状态', exact: true });
const clientSelect = () => page.getByRole('combobox', { name: '切换客户端预览状态', exact: true });
let passed = false;
try {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto('http://ap-preview.local/#service-preview', { waitUntil: 'networkidle' });
    assert.equal(await page.evaluate(() => typeof window.apDesktop), 'undefined');
    assert.equal(await page.getByRole('tablist', { name: '控制台功能区' }).getByRole('tab').count(), 4);
    checks.push('Approved four-section console remains isolated from the desktop bridge');
    for (const width of [1440, 1280, 960, 800, 390]) {
        await page.setViewportSize({ width, height: width === 800 ? 640 : 1000 });
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        const canvas = await page.locator('.cmd-stage canvas').evaluate(element => ({ width: element.width, height: element.height }));
        assert(canvas.width > 0 && canvas.height > 0);
        await page.screenshot({ path: resolve(output, 'console-light-' + width + '.png'), animations: 'disabled' });
        checks.push('Live orbital canvas and controls fit ' + width + 'px');
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
    await button('切换到深色主题').click();
    await button('客户端启动步骤').click();
    const dialog = page.getByRole('dialog');
    await dialog.waitFor();
    assert((await dialog.innerText()).includes('开服不会自动打开游戏'));
    assert(!(await dialog.innerText()).includes('start-client-initialization-login.ps1'));
    await page.keyboard.press('Escape');
    await dialog.waitFor({ state: 'hidden' });
    await page.waitForFunction(() => document.activeElement?.textContent?.trim() === '客户端启动步骤');
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement === document.body), false);
    checks.push('Help retains separate manual actions, Escape close and keyboard focus restoration');

    await tab('GM 工作台').click();
    assert.equal(await page.locator('.ap-gm-workspace--embedded .ap-gm-workspace__masthead').isVisible(), false);
    await page.getByRole('textbox', { name: '邮件标题', exact: true }).fill('预览邮件');
    await page.getByRole('textbox', { name: '邮件正文', exact: true }).fill('此内容只触发合成组件预览。');
    await button('发送邮件到当前本地存档').click();
    await page.getByText('组件预览仅展示操作，没有写入本地存档。', { exact: true }).waitFor();
    checks.push('Embedded GM has one masthead and submits only to synthetic feedback');

    await tab('指挥台').click();
    for (const height of [640, 350]) {
        await page.setViewportSize({ width: 1440, height });
        await page.mouse.move(4, height - 20);
        await page.mouse.wheel(0, 100000);
        await page.waitForFunction(() => scrollY > 0 && Math.abs(scrollY + innerHeight - document.scrollingElement.scrollHeight) <= 2);
        assert(Math.abs(await page.locator('.ap-horizon').evaluate(element => element.getBoundingClientRect().top)) < 1);
        await page.mouse.wheel(0, -100000);
        await page.waitForFunction(() => scrollY === 0);
        checks.push('Short ' + height + 'px window reaches the ledger footer with sticky navigation');
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
    for (const [value, label] of [['checking', '正在检查'], ['starting', '正在启动'], ['stopping', '正在停止'], ['failed', '需要处理'], ['external', '由其他窗口运行'], ['stopped', '已停止']]) {
        await serviceSelect().selectOption(value);
        await page.getByRole('heading', { name: label, exact: true }).waitFor();
        if (['checking', 'starting', 'stopping', 'external'].includes(value)) {
            assert(await page.locator('.cmd-dock__group').first().getByRole('button').isDisabled());
        }
        assert(await button('启动客户端').isDisabled());
        checks.push('Service state and operation guards: ' + value);
    }

    for (const theme of ['dark', 'light']) {
        if (theme === 'light') await button('切换到浅色主题').click();
        await page.mouse.move(4, 4);
        await page.waitForTimeout(180);
        const ink = await button('启动服务').evaluate(element => {
            const sample = document.createElement('span');
            sample.style.color = 'var(--ag-accent-ink)';
            element.append(sample);
            const expected = getComputedStyle(sample).color;
            sample.remove();
            return { text: getComputedStyle(element).color, expected, icon: getComputedStyle(element.querySelector('svg')).color };
        });
        assert.equal(ink.text, ink.expected);
        assert.equal(ink.icon, ink.expected);
        checks.push('Primary text/icon follow the approved accent ink in ' + theme);
    }
    await button('启动服务').click();
    await page.getByRole('heading', { name: '运行中', exact: true }).waitFor();
    assert(await button('启动客户端').isEnabled());
    assert((await page.locator('.cmd-dock__group').nth(1).innerText()).includes('已关闭'));
    checks.push('Synthetic service start leaves the game closed for a separate manual launch');
    for (const label of ['观测与诊断', '环境与存档', 'GM 工作台', '指挥台']) {
        await tab(label).click();
        assert.equal(await tab(label).getAttribute('aria-selected'), 'true');
    }
    await tab('观测与诊断').click();
    await tab('材料与制品诊断').click();
    await page.getByText('只读材料检查', { exact: true }).waitFor();
    await tab('指挥台').click();
    const semantic = await page.getByRole('main').innerText();
    assert(semantic.includes('存档') && semantic.includes('SDK'));
    checks.push('All original capabilities are reachable through four navigation tabs and diagnostic subtab');

    for (const state of ['checking', 'credentials', 'launching', 'running', 'unknown']) {
        await clientSelect().selectOption(state);
        assert(await button('启动客户端').isDisabled());
        assert(await button('请先退出游戏客户端').isDisabled());
        checks.push('Client and shutdown lock: ' + state);
    }
    await clientSelect().selectOption('closed');
    await serviceSelect().selectOption('stopped');
    assert(await button('启动客户端').isDisabled());
    assert((await page.locator('.cmd-dock__group').nth(1).innerText()).includes('先启动服务'));
    checks.push('Client launch requires a ready service');
    await button('启动服务').click();
    await page.getByRole('heading', { name: '运行中', exact: true }).waitFor();
    await button('启动客户端').click();
    await page.waitForFunction(() => document.querySelector('.ap-masthead__client')?.textContent?.includes('RUNNING'));
    assert(await button('启动客户端').isDisabled());
    assert.equal(await page.locator('input[type="password"]').count(), 0);
    checks.push('Independent synthetic client launch completes without a password field');
    for (const state of ['failed', 'cancelled', 'closed']) {
        await clientSelect().selectOption(state);
        assert(await button('启动客户端').isEnabled());
        checks.push('Confirmed recoverable client state permits retry: ' + state);
    }
    assert.deepEqual(errors, []);
    passed = true;
    console.log(JSON.stringify({ passed, checks: checks.length, errors }, null, 2));
} finally {
    await writeFile(resolve(output, 'service-ui-smoke.json'), JSON.stringify({
        recordedUtc: new Date().toISOString(), passed,
        scope: 'Actual production components with synthetic preview state only; no real game or saves.',
        layoutMigration: 'Old sidebar scroll and topology selectors replaced with approved document scroll, four tabs and orbital canvas; all original operation/state guard scenarios retained.',
        checks, errors, sourceSha256: createHash('sha256').update(await readFile(resolve(root, 'src/renderer/ui/ApServiceConsole.vue'))).digest('hex'),
    }, null, 4));
    await browser.close();
}
