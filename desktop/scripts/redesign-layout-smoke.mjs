import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const require = createRequire(fileURLToPath(new URL('../package.json', import.meta.url)));
const { chromium } = require('playwright');
const output = fileURLToPath(new URL('../../qa/argon-migration-20261108/', import.meta.url));
await mkdir(output, { recursive: true });
const origin = process.argv[2] ?? 'http://127.0.0.1:5175';
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const page = await browser.newPage();
const errors = [];
const checks = [];
let passed = false;
page.on('pageerror', error => errors.push(error.message));
const nav = name => page.getByRole('tab', { name, exact: true });
const button = name => page.getByRole('button', { name, exact: true });

try {
    for (const viewport of [{ width: 1360, height: 900 }, { width: 800, height: 640 }, { width: 390, height: 844 }]) {
        await page.setViewportSize(viewport);
        for (const theme of ['light', 'dark']) {
            await page.goto(`${origin}/?rootcase=${viewport.width}-${theme}#service-preview`, { waitUntil: 'networkidle' });
            if (theme === 'dark') await button('切换到深色主题').click();
            for (const section of ['指挥台', '环境与存档', 'GM 工作台', '观测与诊断']) {
                await nav(section).click();
                await page.mouse.move(4, viewport.height - 20);
                await page.mouse.wheel(0, 100000);
                await page.waitForFunction(() => Math.abs(scrollY + innerHeight - document.scrollingElement.scrollHeight) <= 2);
                const metrics = await page.evaluate(() => ({
                    width: document.documentElement.scrollWidth, viewport: innerWidth,
                    bottomY: scrollY, maxY: document.scrollingElement.scrollHeight - innerHeight,
                    modal: !!document.querySelector('[aria-modal="true"]'),
                }));
                assert(metrics.width <= metrics.viewport, `${section}: horizontal overflow`);
                assert(!metrics.modal, 'Page navigation must not leave a hidden modal locking the document');
                checks.push({ ...viewport, theme, section, ...metrics });
                await page.mouse.wheel(0, -100000);
                await page.waitForFunction(() => scrollY === 0);
            }
        }
    }

    await page.setViewportSize({ width: 800, height: 640 });
    await page.goto(origin + '/?rootcase=diagnostics#service-preview', { waitUntil: 'networkidle' });
    await nav('观测与诊断').click();
    await nav('材料与制品诊断').click();
    assert(await button('执行检查').isDisabled());
    await button('选择目录').click();
    assert(await button('执行检查').isDisabled(), 'A selected directory must still require its independent diagnostic process');
    await button('启动诊断进程').click();
    await button('执行检查').click();
    await page.getByText('preview-readonly-artifacts', { exact: true }).waitFor();
    await page.getByText('摘要检查不等同业务验收', { exact: true }).waitFor();
    await button('选择客户端').click();
    await button('识别当前材料').click();
    await page.getByText('材料已识别，大厅未验证', { exact: true }).waitFor();
    await nav('指挥台').click();
    await nav('观测与诊断').click();
    assert(await page.getByText('preview-readonly-artifacts', { exact: true }).isVisible());
    assert.equal(await page.evaluate(() => typeof window.apDesktop), 'undefined');
    await page.screenshot({ path: output + 'root-diagnostics-demo-light-800.png', fullPage: true });
    await button('切换到深色主题').click();
    await page.setViewportSize({ width: 1360, height: 900 });
    await page.screenshot({ path: output + 'root-diagnostics-demo-dark-1360.png', fullPage: true });
    assert.deepEqual(errors, []);
    passed = true;
    console.log(JSON.stringify({ passed, scrollCases: checks.length, diagnosticDemo: 'passed', errors }));
} finally {
    await writeFile(output + 'root-component-gate.json', JSON.stringify({ recordedAt: new Date().toISOString(), passed, checks, errors }, null, 4) + '\n');
    await browser.close();
}
