import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';
import { fileURLToPath } from 'node:url';

const argonRoot = fileURLToPath(new URL('.', import.meta.url));
const desktopRoot = fileURLToPath(new URL('../..', import.meta.url));

export default defineConfig({
    root: argonRoot,
    base: './',
    plugins: [vue()],
    resolve: {
        dedupe: ['vue'],
        alias: {
            '@': fileURLToPath(new URL('./src', import.meta.url)),
            '@shared': fileURLToPath(new URL('../../src/shared', import.meta.url)),
        },
    },
    server: {
        host: '127.0.0.1',
        port: 5174,
        strictPort: true,
        fs: {
            allow: [desktopRoot],
        },
    },
    build: {
        outDir: fileURLToPath(new URL('./dist', import.meta.url)),
        emptyOutDir: true,
    },
});
