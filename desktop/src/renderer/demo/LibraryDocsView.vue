<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import { UApp, UButton } from '@lingyzh/ui'
import BrandMark from '../design-system/BrandMark.vue'
import { useArgonTheme } from '../design-system/theme'
import ArgonDesignDocs from './ArgonDesignDocs.vue'

const UiPreview = defineAsyncComponent(() => import('@lingyzh/ui/preview'))
defineEmits<{ back: [] }>()

const { applyThemeFromDark, themeMode } = useArgonTheme()
const dark = ref(themeMode.value === 'dark')
const docMode = ref<'argon' | 'library'>(window.location.hash.startsWith('#/') ? 'library' : 'argon')
const appRoot = ref<{ $el?: HTMLElement } | null>(null)
let themeObserver: MutationObserver | null = null

const isLibraryMode = computed(() => docMode.value === 'library')

function syncHashMode() {
    if (window.location.hash.startsWith('#/')) {
        docMode.value = 'library'
    } else if (window.location.hash === '#components') {
        docMode.value = 'argon'
    }
}

function switchDocMode(mode: 'argon' | 'library') {
    docMode.value = mode
    if (mode === 'library' && !window.location.hash.startsWith('#/')) {
        window.location.hash = '#/overview'
    } else if (mode === 'argon') {
        window.location.hash = '#components'
    }
}

function jumpToPreview(hash: '#service-preview' | '#setup-preview' | '#gm-preview') {
    window.location.hash = hash
}

watch(
    dark,
    (isDark) => {
        applyThemeFromDark(isDark)
    },
    { immediate: true },
)

watch(themeMode, mode => {
    dark.value = mode === 'dark'
})

onMounted(() => {
    window.addEventListener('hashchange', syncHashMode)
    const rootEl = appRoot.value?.$el
    if (rootEl instanceof HTMLElement) {
        themeObserver = new MutationObserver(() => {
            const attr = rootEl.getAttribute('data-theme') ?? rootEl.getAttribute('data-ui-theme')
            if (attr === 'dark' || attr === 'light') {
                const nextDark = attr === 'dark'
                if (dark.value !== nextDark) {
                    dark.value = nextDark
                }
            }
        })
        themeObserver.observe(rootEl, { attributes: true, attributeFilter: ['data-theme', 'data-ui-theme'] })
    }
})

onUnmounted(() => {
    window.removeEventListener('hashchange', syncHashMode)
    themeObserver?.disconnect()
})
</script>

<template>
    <UApp
        ref="appRoot"
        class="library-docs"
        :class="{ 'library-docs--library': isLibraryMode }"
        :theme="dark ? 'dark' : 'light'"
    >
        <header class="library-docs__toolbar">
            <div class="library-docs__brand">
                <BrandMark />
                <UButton variant="text" color="primary" size="sm" @click="$emit('back')">
                    返回服务总览
                </UButton>
            </div>

            <div class="library-docs__switcher" role="navigation" aria-label="组件文档切换">
                <button
                    type="button"
                    class="library-docs__switch-btn"
                    :class="{ 'library-docs__switch-btn--active': docMode === 'argon' }"
                    @click="switchDocMode('argon')"
                >
                    Argon 组件与 Tokens
                </button>
                <button
                    type="button"
                    class="library-docs__switch-btn"
                    :class="{ 'library-docs__switch-btn--active': docMode === 'library' }"
                    @click="switchDocMode('library')"
                >
                    基础原语 0.6.4 参考
                </button>
            </div>

            <span class="library-docs__title ag-mono">MASURCA REGULUS // DOCS</span>
        </header>

        <ArgonDesignDocs v-if="docMode === 'argon'" @preview="jumpToPreview" />
        <UiPreview v-else />
    </UApp>
</template>

<style scoped>
.library-docs {
    display: flex;
    flex-direction: column;
    min-height: 100dvh;
    background: var(--ag-bg-canvas);
    color: var(--ag-ink-primary);
}

.library-docs--library {
    height: 100dvh;
    min-height: 0;
    overflow: hidden;
    background: var(--ui-theme-background);
    color: var(--ui-theme-on-surface);
}

.library-docs__toolbar {
    position: sticky;
    top: 0;
    z-index: var(--ag-z-nav);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    flex: 0 0 auto;
    min-height: 52px;
    gap: 12px;
    padding: 6px 24px;
    border-bottom: 1px solid var(--ag-border-strong);
    background: var(--ag-bg-glass);
    backdrop-filter: blur(12px);
}

.library-docs__brand,
.library-docs__switcher {
    display: flex;
    align-items: center;
    gap: 10px;
}

.library-docs__switch-btn {
    min-height: 30px;
    padding: 4px 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: transparent;
    color: var(--ag-ink-secondary);
    font-family: var(--ag-font-display);
    font-size: 0.78rem;
    font-weight: 600;
}

.library-docs__switch-btn--active {
    border-color: var(--ag-accent);
    background: var(--ag-accent-soft);
    color: var(--ag-accent);
}

.library-docs__title {
    color: var(--ag-ink-muted);
    font-size: 0.7rem;
    letter-spacing: 0.1em;
}

.library-docs--library :deep(.docs-shell) {
    height: auto;
    flex: 1;
    min-height: 0;
}

@media (max-width: 720px) {
    .library-docs__toolbar {
        padding: 8px 14px;
    }

    .library-docs__title {
        display: none;
    }
}
</style>
