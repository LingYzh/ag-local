import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { extname, relative, resolve } from 'node:path';
import { build } from 'vite';
import { chromium } from 'playwright';

const root = fileURLToPath(new URL('..', import.meta.url));
const output = resolve(root, '../qa/h08-request-log-ui');
await mkdir(output, { recursive: true });
await build({ configFile: resolve(root, 'vite.config.ts') });

const bundle = resolve(root, 'dist/renderer');
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const checks = [];
const screenshots = [];
const errors = [];

try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    await page.route('**/*', async route => {
        try {
            const url = new URL(route.request().url());
            if (url.origin !== 'http://ap-request-preview.local') return route.abort();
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

    await page.goto('http://ap-request-preview.local/#service-preview', { waitUntil: 'networkidle' });
    await page.getByRole('tab', { name: '运行记录', exact: true }).click();
    await page.getByRole('tab', { name: '请求流水', exact: true }).click();
    await page.getByRole('heading', { name: '请求流水', exact: true }).waitFor();
    assert.equal(await page.locator('.ap-request-log__table tbody tr').count(), 100);
    await page.getByText('筛选 106 条', { exact: false }).waitFor();
    assert((await page.locator('.ap-request-log').innerText()).includes('revision-conflict'));
    await page.getByRole('button', { name: '下一页', exact: true }).click();
    assert.equal(await page.locator('.ap-request-log__table tbody tr').count(), 6);
    await page.getByRole('button', { name: '上一页', exact: true }).click();
    checks.push('Synthetic request entries render metadata with bounded 100-row pagination');

    const search = page.getByLabel('检索编号或安全名称');
    await search.fill('story_chat');
    assert.equal(await page.locator('.ap-request-log__table tbody tr').count(), 1);
    assert((await page.locator('.ap-request-log').innerText()).includes('upstream-timeout'));
    await search.fill('');
    checks.push('Search filters the full retained cache, including rows on later pages');
    await search.fill('7204');
    assert.equal(await page.locator('.ap-request-log__table tbody tr').count(), 1);
    await search.fill('');
    checks.push('Search matches a numeric command identifier');

    await page.getByRole('button', { name: '失败请求', exact: true }).click();
    assert.equal(await page.locator('.ap-request-log__table tbody tr').count(), 3);
    await page.getByRole('button', { name: '慢请求 ≥ 1 秒', exact: true }).click();
    assert.equal(await page.locator('.ap-request-log__table tbody tr').count(), 2);
    await page.getByRole('button', { name: '失败请求', exact: true }).click();
    await page.getByRole('button', { name: '慢请求 ≥ 1 秒', exact: true }).click();
    checks.push('Failure and slow-request filters can be combined and cleared');

    await page.getByRole('button', { name: '暂停跟随请求流水', exact: true }).click();
    await page.getByRole('button', { name: '继续跟随请求流水', exact: true }).waitFor();
    await page.getByRole('button', { name: '继续跟随请求流水', exact: true }).click();
    await page.getByRole('button', { name: '暂停跟随请求流水', exact: true }).waitFor();
    checks.push('Follow can pause/resume independently from manual refresh');

    await page.screenshot({ path: resolve(output, 'request-log-light-desktop.png'), fullPage: false, animations: 'disabled' });
    screenshots.push('request-log-light-desktop.png');
    await page.getByRole('button', { name: '切换到深色主题', exact: true }).click();
    await page.screenshot({ path: resolve(output, 'request-log-dark-desktop.png'), fullPage: false, animations: 'disabled' });
    screenshots.push('request-log-dark-desktop.png');

    await page.setViewportSize({ width: 390, height: 844 });
    const dimensions = await page.evaluate(() => ({ body: document.documentElement.scrollWidth, viewport: window.innerWidth }));
    assert(dimensions.body <= dimensions.viewport, 'Request log must not widen the mobile page');
    await page.screenshot({ path: resolve(output, 'request-log-dark-mobile-390.png'), fullPage: false, animations: 'disabled' });
    screenshots.push('request-log-dark-mobile-390.png');
    checks.push('Request table remains contained in its horizontal scroller at 390px');

    await page.getByRole('button', { name: '刷新流水', exact: true }).click();
    await page.getByText('当前显示 100 条', { exact: false }).waitFor();

    assert.deepEqual(errors, []);
    await writeFile(resolve(output, 'request-log-ui-smoke.json'), JSON.stringify({
        recordedUtc: new Date().toISOString(),
        passed: true,
        scope: 'Synthetic component preview only; no desktop bridge, service or real request data.',
        checks,
        screenshots,
        errors,
    }, null, 4));
    console.log(JSON.stringify({ passed: true, checks: checks.length, screenshots, errors }));
} finally {
    await browser.close();
}
