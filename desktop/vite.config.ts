import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';
import { fileURLToPath } from 'node:url';

export default defineConfig({
    root: fileURLToPath(new URL('./src/renderer', import.meta.url)),
    base: './',
    resolve: { dedupe: ['vue'] },
    plugins: [vue(), {
        name: 'desktop-production-csp',
        apply: 'build',
        transformIndexHtml(html) {
            return html.replace("connect-src 'self' ws://127.0.0.1:5173", "connect-src 'none'")
                .replace("frame-src 'self'", "frame-src 'none'");
        }
    }],
    optimizeDeps: {
        exclude: ['@lingyzh/ui', '@lingyzh/ui/preview'],
        include: [
            '@mdi/js',
            '@vuetify/v0',
            'diff',
            'dompurify',
            'highlight.js',
            'highlight.js/lib/core',
            'highlight.js/lib/languages/xml',
            'highlight.js/lib/languages/javascript',
            'highlight.js/lib/languages/typescript',
            'highlight.js/lib/languages/css',
            'highlight.js/lib/languages/json',
            'katex',
            'markdown-it',
            'markdown-it-deflist',
            'markdown-it-footnote',
            'markdown-it-mark',
            'markdown-it-sub',
            'markdown-it-sup',
            'markdown-it-task-lists',
            'mermaid',
        ],
    },
    server: {
        host: '127.0.0.1',
        port: 5173,
        strictPort: true
    },
    build: {
        outDir: fileURLToPath(new URL('./dist/renderer', import.meta.url)),
        emptyOutDir: true
    }
});
