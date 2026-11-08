import assert from 'node:assert/strict';
import { readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

// The SVG is the exact static mark designed for the accepted Argon prototype.
// Commit these generated assets so normal builds do not require a browser.
const assetRoot = new URL('../src/renderer/public/', import.meta.url);
const svg = await readFile(new URL('app-icon.svg', assetRoot), 'utf8');
const sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256];
const browser = await chromium.launch({ channel: 'chrome', headless: true });
try {
    const page = await browser.newPage();
    async function render(size) {
        const data = await page.evaluate(async ({ source, pixels }) => {
            const image = new Image();
            image.src = 'data:image/svg+xml;base64,' + btoa(source);
            await image.decode();
            const canvas = document.createElement('canvas');
            canvas.width = pixels;
            canvas.height = pixels;
            canvas.getContext('2d').drawImage(image, 0, 0, pixels, pixels);
            return canvas.toDataURL('image/png').split(',')[1];
        }, { source: svg, pixels: size });
        const png = Buffer.from(data, 'base64');
        assert.equal(png.readUInt32BE(16), size);
        assert.equal(png.readUInt32BE(20), size);
        return png;
    }
    const frames = await Promise.all(sizes.map(render));
    const directory = Buffer.alloc(6 + sizes.length * 16);
    directory.writeUInt16LE(1, 2);
    directory.writeUInt16LE(sizes.length, 4);
    let offset = directory.length;
    frames.forEach((png, index) => {
        const entry = 6 + index * 16;
        directory[entry] = sizes[index] % 256;
        directory[entry + 1] = sizes[index] % 256;
        directory.writeUInt16LE(1, entry + 4);
        directory.writeUInt16LE(32, entry + 6);
        directory.writeUInt32LE(png.length, entry + 8);
        directory.writeUInt32LE(offset, entry + 12);
        offset += png.length;
    });
    await writeFile(new URL('app-icon.ico', assetRoot), Buffer.concat([directory, ...frames]));
    await writeFile(new URL('app-icon.png', assetRoot), await render(512));
    console.log(JSON.stringify({ source: fileURLToPath(new URL('app-icon.svg', assetRoot)), icoSizes: sizes, pngSize: 512 }));
} finally {
    await browser.close();
}
