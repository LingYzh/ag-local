import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const origin = process.argv[2] ?? 'http://127.0.0.1:5174';
const qaDir = fileURLToPath(new URL('../../../../qa/argon-design-20261108/', import.meta.url));
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const page = await browser.newPage();
const errors = [];
const scrollChecks = [];
const magneticChecks = [];
const overlayChecks = [];
page.on('pageerror', error => errors.push(error.message));
page.on('console', message => {
    if (message.type() === 'error') errors.push(message.text());
});

async function open(query) {
    await page.goto(`${origin}/?${query}`, { waitUntil: 'networkidle' });
    await page.locator('main h1').waitFor();
}

async function wheelToEdge(bottom) {
    const { height } = page.viewportSize();
    // The page gutter avoids textareas, number inputs and nested list scrollports.
    await page.mouse.move(4, height - 24);
    await page.mouse.wheel(0, (bottom ? 1 : -1) * 100000);
    await page.waitForFunction(atBottom => {
        const max = document.scrollingElement.scrollHeight - innerHeight;
        return Math.abs(scrollY - (atBottom ? max : 0)) <= 2;
    }, bottom, { timeout: 2000 });
}

async function assertDocumentScroll(label) {
    const before = await page.evaluate(() => ({
        viewport: innerHeight,
        height: document.scrollingElement.scrollHeight,
        horizontal: document.documentElement.scrollWidth > innerWidth,
    }));
    assert.equal(before.horizontal, false, `${label}: horizontal overflow`);
    await wheelToEdge(true);
    const bottom = await page.evaluate(() => ({
        y: scrollY,
        contentBottom: document.querySelector('main').lastElementChild.getBoundingClientRect().bottom,
        headerTop: document.querySelector('.ag-horizon').getBoundingClientRect().top,
        viewport: innerHeight,
    }));
    if (before.height > before.viewport + 2) {
        assert(bottom.y > 0, `${label}: actual wheel input must move the document`);
    }
    assert(bottom.contentBottom <= bottom.viewport + 2, `${label}: final content is unreachable`);
    assert(Math.abs(bottom.headerTop) < 1, `${label}: header must remain sticky`);
    await wheelToEdge(false);
    scrollChecks.push({ label, ...before, bottomY: bottom.y });
}

async function assertMagneticBoundary(label) {
    const button = page.getByRole('button', { name: '刷新状态', exact: true });
    await page.mouse.move(4, 4);
    await page.waitForTimeout(170);
    const rest = await button.boundingBox();
    let inwardMotion = false;
    for (const [x, y] of [[1, 1], [rest.width - 1, 1], [rest.width - 1, rest.height - 1], [1, rest.height - 1]]) {
        await page.mouse.move(rest.x + x, rest.y + y);
        await page.waitForTimeout(170);
        const metrics = await button.evaluate(element => {
            const rect = element.getBoundingClientRect();
            const stage = element.closest('.cmd-stage').getBoundingClientRect();
            return {
                left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom,
                stageLeft: stage.left, stageRight: stage.right, stageTop: stage.top, stageBottom: stage.bottom,
                viewportWidth: document.documentElement.clientWidth, viewportHeight: innerHeight,
            };
        });
        assert(metrics.left >= metrics.stageLeft - 0.05 && metrics.right <= metrics.stageRight + 0.05,
            `${label}: magnetic button crossed horizontal stage boundary: ${JSON.stringify(metrics)}`);
        assert(metrics.top >= metrics.stageTop - 0.05 && metrics.bottom <= metrics.stageBottom + 0.05,
            `${label}: magnetic button crossed vertical stage boundary`);
        assert(metrics.right <= metrics.viewportWidth + 0.05 && metrics.bottom <= metrics.viewportHeight + 0.05,
            `${label}: magnetic button crossed viewport boundary`);
        inwardMotion ||= metrics.left < rest.x - 0.5;
        magneticChecks.push({ label, pointer: { x, y }, ...metrics });
    }
    assert(inwardMotion, `${label}: magnetic feedback should remain active toward available space`);
}

try {
    await fs.mkdir(qaDir, { recursive: true });
    const routes = [
        ['overview', 'section=overview'],
        ['environment', 'section=environment'],
        ['gm', 'section=gm'],
        ['telemetry', 'section=telemetry'],
        ['setup', 'mode=setup'],
        ['tokens', 'mode=design-system'],
        ['components', 'mode=design-system'],
    ];
    for (const viewport of [{ width: 1360, height: 900 }, { width: 800, height: 640 }, { width: 390, height: 844 }]) {
        await page.setViewportSize(viewport);
        for (const theme of ['dark', 'light']) {
            for (const [route, query] of routes) {
                const label = `${viewport.width}x${viewport.height}/${theme}/${route}`;
                await open(`theme=${theme}&${query}`);
                if (route === 'components') {
                    await page.getByRole('tab', { name: /交互原语图库/ }).click();
                }
                if (route === 'overview') await assertMagneticBoundary(label);
                await assertDocumentScroll(label);
                if (route === 'components' && viewport.width === 800 && theme === 'light') {
                    await wheelToEdge(true);
                    await page.screenshot({ path: path.join(qaDir, 'layout-components-bottom-800-light.png') });
                }
            }
        }
    }

    // Exercise native keyboard scrolling, rather than just setting scrollTop in JS.
    await page.setViewportSize({ width: 800, height: 640 });
    await open('theme=light&section=environment');
    await page.locator('main').focus();
    await page.keyboard.press('Control+End');
    await page.waitForFunction(() => scrollY > 0 && Math.abs(scrollY + innerHeight - document.scrollingElement.scrollHeight) <= 2);
    await page.keyboard.press('Control+Home');
    await page.waitForFunction(() => scrollY === 0);

    await open('theme=light&section=overview');
    const refresh = page.getByRole('button', { name: '刷新状态', exact: true });
    await refresh.focus();
    const rect = await refresh.boundingBox();
    await page.mouse.move(rect.x + rect.width - 1, rect.y + rect.height / 2);
    await page.screenshot({ path: path.join(qaDir, 'layout-button-boundary-800-light.png') });
    const help = page.getByRole('button', { name: '客户端启动步骤' });
    await help.click();
    await page.getByRole('dialog').waitFor();
    await page.mouse.move(4, 500);
    await page.mouse.wheel(0, 100000);
    await page.waitForTimeout(180);
    assert.equal(await page.evaluate(() => scrollY), 0, 'Modal must lock the background document');
    await page.keyboard.press('Escape');
    await page.getByRole('dialog').waitFor({ state: 'hidden' });
    assert.equal(await page.evaluate(() => document.activeElement?.textContent.trim()), '客户端启动步骤');
    await wheelToEdge(true);
    await page.screenshot({ path: path.join(qaDir, 'layout-overview-bottom-800-light.png') });
    await wheelToEdge(false);
    overlayChecks.push('Modal locks background, Escape restores focus, document scroll resumes');

    await page.getByRole('button', { name: '模拟面板', exact: true }).click();
    const drawerBody = page.locator('.lab-drawer__body');
    await drawerBody.hover();
    await page.mouse.wheel(0, 100000);
    await page.waitForFunction(() => document.querySelector('.lab-drawer__body').scrollTop > 0);
    assert.equal(await page.evaluate(() => scrollY), 0, 'Drawer must lock the background document');
    await page.keyboard.press('Escape');
    await page.getByRole('dialog').waitFor({ state: 'hidden' });
    await wheelToEdge(true);
    await wheelToEdge(false);
    overlayChecks.push('Drawer content scrolls independently and document scroll resumes after closing');

    // Switching reduced motion on while hovered must clear an existing magnetic offset.
    const box = await refresh.boundingBox();
    await page.mouse.move(box.x + 1, box.y + 1);
    await page.waitForTimeout(180);
    assert.notEqual(await refresh.evaluate(element => getComputedStyle(element).transform), 'none');
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.waitForFunction(() => getComputedStyle(document.querySelector('.cmd-stage__util-actions .ag-btn:last-child')).transform === 'none');
    await page.mouse.move(box.x + box.width - 1, box.y + box.height - 1);
    assert.equal(await refresh.evaluate(element => getComputedStyle(element).transform), 'none');
    await assertDocumentScroll('800x640/light/reduced-motion');
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ scrollViews: scrollChecks.length, magneticCorners: magneticChecks.length, overlayChecks, errors }, null, 2));
} finally {
    await fs.writeFile(path.join(qaDir, 'layout-regression-results.json'), JSON.stringify({
        verifiedAt: new Date().toISOString(), origin, scrollChecks, magneticChecks, overlayChecks, errors,
    }, null, 4) + '\n');
    await browser.close();
}
