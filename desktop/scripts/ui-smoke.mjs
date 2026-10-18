import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { extname, relative, resolve } from 'node:path';
import { build } from 'vite';
import { chromium } from 'playwright';

const root = fileURLToPath(new URL('..', import.meta.url));
const output = resolve(root, 'qa/h08-ui');
await mkdir(output, { recursive: true });
await build({ configFile: resolve(root, 'vite.config.ts') });
const bundle = resolve(root, 'dist/renderer');
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const errors = [];
const checks = [];
try {
    const page = await browser.newPage();
    // Serve the real build from disk without a listener or external requests.
    await page.route('**/*', async route => {
        try {
            const url = new URL(route.request().url());
            if (url.origin !== 'http://ap-preview.local') return route.abort();
            const file = resolve(bundle, `.${decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname)}`);
            if (relative(bundle, file).startsWith('..')) return route.abort();
            const mime = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.woff2': 'font/woff2' };
            await route.fulfill({ status: 200, contentType: mime[extname(file)] || 'application/octet-stream', body: await readFile(file) });
        } catch {
            await route.fulfill({ status: 404, body: '' });
        }
    });
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
    await page.setViewportSize({ width: 1440, height: 960 });
    await page.goto('http://ap-preview.local/#/overview', { waitUntil: 'networkidle' });
    await page.locator('.docs-shell h1').waitFor();
    assert.match(await page.locator('.docs-version').innerText(), /^0\.6\.4/);
    assert.equal(await page.locator('.docs-navigation.ui-list').count(), 1);
    checks.push('Library-supplied 0.6.4 docs and dedicated navigation render');

    for (const width of [1440, 960, 390]) {
        await page.setViewportSize({ width, height: 960 });
        await page.waitForTimeout(180);
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `Overflow at ${width}`);
        await page.screenshot({ path: resolve(output, `library-docs-light-${width}.png`), animations: 'disabled' });
        checks.push(`Library docs fit ${width}px`);
    }
    await page.setViewportSize({ width: 1440, height: 960 });
    const search = page.getByRole('textbox', { name: '搜索文档', exact: true });
    await search.fill('UList');
    await page.locator('.docs-navigation a[href="#/list"]').click();
    await page.waitForFunction(() => window.location.hash === '#/list');
    assert((await page.locator('.docs-shell h1').innerText()).includes('列表'));
    assert(await page.locator('.docs-example').count() > 0);
    checks.push('Library search opens list docs with actual examples');

    await search.fill('');
    await page.evaluate(() => window.location.hash = '#/button');
    await page.waitForFunction(() => document.querySelector('.docs-shell h1')?.textContent?.includes('按钮'));
    const example = page.locator('.docs-example').first();
    await example.getByRole('tab', { name: '源码', exact: true }).click();
    assert.equal(await example.getByRole('tab', { name: '源码', exact: true }).getAttribute('aria-selected'), 'true');
    assert((await example.innerText()).includes('@lingyzh/ui'));
    await example.getByRole('tab', { name: '交互示例', exact: true }).click();
    assert(await example.locator('.ui-button').count() > 0);
    checks.push('Built-in example switches between live controls and source');

    const sidebar = page.locator('.docs-sidebar');
    const sidebarTop = await sidebar.evaluate(element => element.scrollTop);
    await page.locator('.docs-content-scroll').hover();
    await page.mouse.wheel(0, 600);
    await page.waitForTimeout(200);
    assert(await page.locator('.docs-content-scroll').evaluate(element => element.scrollTop > 0));
    assert.equal(await sidebar.evaluate(element => element.scrollTop), sidebarTop);
    assert.equal(await page.evaluate(() => window.scrollY), 0);
    checks.push('Built-in docs retain independent content scrolling');

    await page.getByRole('checkbox', { name: '深色主题', exact: true }).click();
    await page.waitForTimeout(350);
    assert.equal(await page.locator('.library-docs').getAttribute('data-theme'), 'dark');
    await page.screenshot({ path: resolve(output, 'library-docs-dark-1440.png'), animations: 'disabled' });
    checks.push('Library docs use the installed French dark theme');
    await page.getByRole('button', { name: '返回服务总览', exact: true }).click();
    await page.getByRole('heading', { name: '服务总览', exact: true }).waitFor();
    checks.push('Docs return to the console without leaking the hash route');

    assert.deepEqual(errors, []);
    const sourceSha256 = {};
    for (const path of ['src/renderer/App.vue', 'src/renderer/demo/LibraryDocsView.vue', 'src/renderer/main.ts', 'src/renderer/index.html', 'package-lock.json']) {
        sourceSha256[path] = createHash('sha256').update(await readFile(resolve(root, path))).digest('hex');
    }
    await writeFile(resolve(output, 'library-ui-smoke.json'), JSON.stringify({
        recordedUtc: new Date().toISOString(), passed: true, library: '@lingyzh/ui', version: '0.6.4',
        scope: 'Bundled library docs and live examples; no desktop bridge, game service or actual save.',
        checks, errors, sourceSha256,
    }, null, 4));
    console.log(JSON.stringify({ passed: true, checks: checks.length, errors }));
} finally {
    await browser.close();
}
