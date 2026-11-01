import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { extname, relative, resolve } from 'node:path';
import { build } from 'vite';
import { chromium } from 'playwright';

const root = fileURLToPath(new URL('..', import.meta.url));
const output = resolve(root, 'qa/h08-client-ui');
const gmOutput = resolve(root, '../qa/h08-gm-stickers-20261025/ui-preview');
await mkdir(output, { recursive: true });
await mkdir(gmOutput, { recursive: true });
await build({ configFile: resolve(root, 'vite.config.ts') });
const bundle = resolve(root, 'dist/renderer');
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const errors = [];
const checks = [];
const screenshots = [];
const gmScreenshots = [];
try {
    const page = await browser.newPage();
    await page.route('**/*', async route => {
        try {
            const url = new URL(route.request().url());
            if (url.origin !== 'http://ap-preview.local') return route.abort();
            const file = resolve(bundle, `.${decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname)}`);
            if (relative(bundle, file).startsWith('..')) return route.abort();
            const mime = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml' };
            await route.fulfill({ status: 200, contentType: mime[extname(file)] || 'application/octet-stream', body: await readFile(file) });
        } catch {
            await route.fulfill({ status: 404, body: '' });
        }
    });
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
    await page.goto('http://ap-preview.local/#service-preview', { waitUntil: 'networkidle' });
    await page.getByRole('heading', { name: '服务总览', exact: true }).waitFor();
    for (const width of [1440, 1280, 960, 390]) {
        await page.setViewportSize({ width, height: 1000 });
        await page.waitForTimeout(150);
        const dimensions = await page.evaluate(() => ({ body: document.documentElement.scrollWidth, viewport: window.innerWidth }));
        assert(dimensions.body <= dimensions.viewport, `Horizontal overflow at ${width}px`);
        const topology = await page.evaluate(() => ({
            text: document.querySelector('.ap-service-console__topology-center-label').getBoundingClientRect().toJSON(),
            node: document.querySelector('.ap-service-console__topology-center').getBoundingClientRect().toJSON(),
        }));
        assert(topology.text.bottom + 4 <= topology.node.top, `Topology label overlaps central symbol at ${width}px`);
        checks.push(`Topology label clears central symbol at ${width}px`);
        const filename = `service-console-light-${width}.png`;
        await page.screenshot({ path: resolve(output, filename), fullPage: true, animations: 'disabled' });
        screenshots.push(filename);
        checks.push(`No horizontal overflow at ${width}px`);
    }
    await page.locator('.ap-client-launcher').scrollIntoViewIfNeeded();
    await page.screenshot({ path: resolve(output, 'service-client-light-390.png'), animations: 'disabled' });
    screenshots.push('service-client-light-390.png');
    await page.getByRole('region', { name: '服务内容滚动区域', exact: true }).evaluate(element => element.scrollTop = 0);
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.getByRole('button', { name: '切换到深色主题', exact: true }).click();
    await page.waitForTimeout(250);
    await page.screenshot({ path: resolve(output, 'service-console-dark-1440.png'), fullPage: true, animations: 'disabled' });
    screenshots.push('service-console-dark-1440.png');
    checks.push('Native dark theme toggled');
    await page.getByRole('button', { name: '客户端启动步骤', exact: true }).click();
    const dialog = page.getByRole('dialog');
    await dialog.waitFor();
    assert((await dialog.innerText()).includes('开服不会自动打开游戏'));
    assert(!(await dialog.innerText()).includes('start-client-initialization-login.ps1'));
    await page.keyboard.press('Escape');
    await dialog.waitFor({ state: 'hidden' });
    checks.push('Client help uses separate GUI actions without an unmanaged launch command and closes with Escape');
    await page.waitForFunction(() => document.activeElement?.textContent?.trim() === '客户端启动步骤');
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement === document.body), false);
    checks.push('Keyboard focus is available');
    assert.equal(await page.locator('.ap-service-console__nav.ui-list [data-ui-list-item]').count(), 5);
    await page.getByRole('tab', { name: 'GM 工作台', exact: true }).click();
    await page.getByRole('heading', { name: 'GM 工作台', exact: true }).waitFor();
    assert.equal(await page.locator('.ap-gm-workspace--embedded .ap-gm-workspace__masthead').isVisible(), false);
    await page.getByRole('button', { name: '切换到浅色主题', exact: true }).click();
    for (const [width, height, filename] of [
        [1440, 1000, 'gm-embedded-service-light-desktop.png'],
        [390, 844, 'gm-embedded-service-light-mobile-390.png'],
    ]) {
        await page.setViewportSize({ width, height });
        await page.waitForTimeout(100);
        const dimensions = await page.evaluate(() => ({ body: document.documentElement.scrollWidth, viewport: window.innerWidth }));
        assert(dimensions.body <= dimensions.viewport, `Horizontal overflow in embedded GM view at ${width}px`);
        checks.push(`Embedded GM view has no horizontal overflow at ${width}px`);
        const gmScreenshot = resolve(gmOutput, filename);
        await page.screenshot({ path: gmScreenshot, fullPage: true, animations: 'disabled' });
        gmScreenshots.push(relative(output, gmScreenshot).replaceAll('\\', '/'));
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.getByRole('button', { name: '切换到深色主题', exact: true }).click();
    const gmDarkScreenshot = resolve(gmOutput, 'gm-embedded-service-dark-desktop.png');
    await page.screenshot({ path: gmDarkScreenshot, fullPage: true, animations: 'disabled' });
    gmScreenshots.push(relative(output, gmDarkScreenshot).replaceAll('\\', '/'));
    checks.push('Fifth console section opens the embedded GM workspace without a second masthead');
    await page.locator('.ap-gm-workspace__form-card input').first().fill('预览邮件');
    await page.locator('.ap-gm-workspace__form-card textarea').first().fill('此内容只触发合成组件预览。');
    const gmSubmit = page.getByRole('button', { name: '发送邮件到当前本地存档', exact: true });
    assert(await gmSubmit.isEnabled());
    await gmSubmit.click();
    await page.getByText('组件预览仅展示操作，没有写入本地存档。', { exact: true }).waitFor();
    checks.push('Embedded GM submit reaches only the synthetic preview feedback');
    await page.getByRole('tab', { name: '服务总览', exact: true }).click();
    const rightPane = page.getByRole('region', { name: '服务内容滚动区域', exact: true });
    const leftPane = page.getByRole('region', { name: '服务导航滚动区域', exact: true });
    await page.setViewportSize({ width: 1440, height: 640 });
    const sidebarBefore = await page.locator('.ap-service-console__sidebar').boundingBox();
    await rightPane.hover();
    await page.mouse.wheel(0, 700);
    await page.waitForTimeout(200);
    assert(await rightPane.evaluate(element => element.scrollTop > 0));
    assert.equal(await leftPane.evaluate(element => element.scrollTop), 0);
    assert.equal(await page.evaluate(() => window.scrollY), 0);
    assert.equal((await page.locator('.ap-service-console__sidebar').boundingBox()).y, sidebarBefore.y);
    checks.push('Dedicated library list and independent right-pane wheel scrolling');
    const rightScrollBefore = await rightPane.evaluate(element => element.scrollTop);
    await page.setViewportSize({ width: 1440, height: 350 });
    await leftPane.hover();
    await page.mouse.wheel(0, 400);
    await page.waitForTimeout(200);
    assert(await leftPane.evaluate(element => element.scrollHeight > element.clientHeight && element.scrollTop > 0));
    assert.equal(await rightPane.evaluate(element => element.scrollTop), rightScrollBefore);
    assert.equal(await page.evaluate(() => window.scrollY), 0);
    checks.push('Short-window sidebar scroll does not move content or document');
    await page.setViewportSize({ width: 1440, height: 1000 });
    await rightPane.evaluate(element => element.scrollTop = 0);
    for (const label of ['正在检查', '正在启动', '正在停止', '需要处理', '由其他窗口运行', '已停止']) {
        await page.getByRole('combobox').first().selectOption({ label });
        await page.getByRole('heading', { name: label, exact: true }).waitFor();
        if (['正在检查', '正在启动', '正在停止', '由其他窗口运行'].includes(label)) {
            assert(await page.locator('.ap-service-console__hero').getByRole('button', { name: /正在检查|正在启动|正在停止|其他窗口运行中/ }).isDisabled());
            await page.waitForFunction(() => getComputedStyle(document.querySelector('.ap-service-console__hero-actions button')).color === 'rgb(255, 255, 255)');
        }
        checks.push(`Preview state and operation guard: ${label}`);
    }
    for (const theme of ['dark', 'light']) {
        const solid = page.getByRole('button', { name: '启动服务', exact: true });
        await page.waitForFunction(() => getComputedStyle(document.querySelector('.ap-service-console__hero-actions button')).color === 'rgb(255, 255, 255)');
        assert.equal(await solid.evaluate(element => getComputedStyle(element).color), 'rgb(255, 255, 255)');
        assert.equal(await solid.locator('svg').evaluate(element => getComputedStyle(element).color), 'rgb(255, 255, 255)');
        checks.push(`Solid button text and icon are white in ${theme} theme`);
        const filename = `service-console-start-${theme}.png`;
        await page.screenshot({ path: resolve(output, filename), fullPage: true, animations: 'disabled' });
        screenshots.push(filename);
        await page.getByRole('button', { name: theme === 'dark' ? '切换到浅色主题' : '切换到深色主题', exact: true }).click();
    }
    await page.getByRole('button', { name: '启动服务', exact: true }).click();
    await page.getByRole('heading', { name: '运行中', exact: true }).waitFor();
    checks.push('Synthetic start transitions through busy states and returns ready');
    for (const label of ['运行记录', '环境与存档', '材料检查', 'GM 工作台', '服务总览']) {
        await page.getByRole('tab', { name: label, exact: true }).click();
        assert.equal(await page.getByRole('tab', { name: label, exact: true }).getAttribute('aria-selected'), 'true');
    }
    checks.push('All five console sections are reachable');
    const semantic = await page.getByRole('main').innerText();
    assert(semantic.includes('存档') && semantic.includes('SDK'));
    const clientSelect = page.getByRole('combobox', { name: '切换客户端预览状态', exact: true });
    const clientCard = page.locator('.ap-client-launcher');
    const clientButton = page.getByRole('button', { name: '启动客户端', exact: true });
    assert(await clientButton.isEnabled());
    assert((await clientCard.innerText()).includes('已关闭'));
    checks.push('Starting the service leaves the client closed; launch is a separate entry');
    for (const state of ['正在检查', '等待凭据', '正在启动', '运行中', '状态未知']) {
        await clientSelect.selectOption({ label: state });
        assert(await clientButton.isDisabled());
        assert(await page.locator('.ap-service-console__hero').getByRole('button', { name: '请先退出游戏客户端', exact: true }).isDisabled());
        checks.push(`Client and server operations are locked during client state: ${state}`);
    }
    await clientSelect.selectOption({ label: '已关闭' });
    await page.getByRole('combobox', { name: '切换服务预览状态', exact: true }).selectOption({ label: '已停止' });
    assert(await clientButton.isDisabled());
    assert((await clientCard.innerText()).includes('先启动服务'));
    checks.push('Client launch requires a ready service');
    await page.getByRole('button', { name: '启动服务', exact: true }).click();
    await page.getByRole('heading', { name: '运行中', exact: true }).waitFor();
    await clientButton.click();
    await page.waitForFunction(() => document.querySelector('.ap-client-launcher')?.textContent?.includes('客户端已启动'));
    assert(await clientButton.isDisabled());
    assert.equal(await page.locator('input[type="password"]').count(), 0);
    checks.push('Independent synthetic client launch completes without a password field');
    for (const state of ['需要处理', '已取消', '已关闭']) {
        await clientSelect.selectOption({ label: state });
        assert(await clientButton.isEnabled());
    }
    checks.push('Known failure, cancellation and confirmed exit permit another launch');
    assert.deepEqual(errors, []);
    const hashes = {};
    for (const name of ['src/renderer/ui/ApServiceConsole.vue', 'src/renderer/ui/ApGmWorkspace.vue', 'src/renderer/ui/gm-types.ts', 'src/renderer/ui/ApClientLauncher.vue', 'src/renderer/ui/ApButton.vue', 'src/renderer/ui/ApIcon.vue', 'src/renderer/ui/ApEventList.vue', 'src/renderer/demo/ServiceConsoleDemo.vue', 'src/renderer/demo/LibraryDocsView.vue', 'src/renderer/ui/tokens.css', 'src/renderer/ui/theme.ts', 'src/renderer/main.ts']) {
        hashes[name] = createHash('sha256').update(await readFile(resolve(root, name))).digest('hex');
    }
    await writeFile(resolve(output, 'service-ui-smoke.json'), JSON.stringify({
        recordedUtc: new Date().toISOString(), passed: true, scope: 'Synthetic component preview only; no desktop bridge, service or actual save.',
        checks, screenshots, gmScreenshots, errors, sourceSha256: hashes
    }, null, 4));
    await writeFile(resolve(gmOutput, 'gm-service-integration.json'), JSON.stringify({
        recordedUtc: new Date().toISOString(),
        passed: true,
        scope: 'Synthetic #service-preview only; no desktop bridge, service or actual save.',
        checks: checks.filter(check => check.includes('GM') || check.includes('Fifth console')),
        screenshots: ['gm-embedded-service-light-desktop.png', 'gm-embedded-service-light-mobile-390.png',
            'gm-embedded-service-dark-desktop.png'],
        errors,
        sourceSha256: hashes,
    }, null, 4));
    console.log(JSON.stringify({ passed: true, checks: checks.length, screenshots, gmScreenshots, errors }));
} finally {
    await browser.close();
}
