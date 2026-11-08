import { computed, ref } from 'vue'

export type ArgonThemeMode = 'light' | 'dark'

const themeMode = ref<ArgonThemeMode>('light')
const manualReducedMotion = ref<boolean>(false)

const mediaQuery = typeof window !== 'undefined' && typeof window.matchMedia === 'function'
    ? window.matchMedia('(prefers-reduced-motion: reduce)')
    : null

const prefersReducedMotion = ref<boolean>(mediaQuery ? mediaQuery.matches : false)
let initialized = false

function syncDomAttributes() {
    if (typeof document === 'undefined') {
        return
    }
    const root = document.documentElement
    root.setAttribute('data-ag-theme', themeMode.value)
    if (manualReducedMotion.value) {
        root.setAttribute('data-ag-reduced-motion', 'true')
    } else {
        root.removeAttribute('data-ag-reduced-motion')
    }
}

function ensureListeners() {
    if (initialized) {
        return
    }
    initialized = true
    if (mediaQuery) {
        const updateMedia = (event: MediaQueryListEvent) => {
            prefersReducedMotion.value = event.matches
        }
        if (typeof mediaQuery.addEventListener === 'function') {
            mediaQuery.addEventListener('change', updateMedia)
        }
    }
    syncDomAttributes()
}

export function useArgonTheme() {
    ensureListeners()

    const reducedMotion = computed(() => prefersReducedMotion.value || manualReducedMotion.value)

    function setTheme(mode: ArgonThemeMode) {
        if (mode !== 'light' && mode !== 'dark') {
            return
        }
        themeMode.value = mode
        syncDomAttributes()
    }

    function applyThemeFromDark(dark: boolean) {
        setTheme(dark ? 'dark' : 'light')
    }

    function toggleTheme() {
        setTheme(themeMode.value === 'dark' ? 'light' : 'dark')
    }

    function setManualReducedMotion(enabled: boolean) {
        manualReducedMotion.value = Boolean(enabled)
        syncDomAttributes()
    }

    function toggleReducedMotion() {
        setManualReducedMotion(!manualReducedMotion.value)
    }

    return {
        themeMode,
        prefersReducedMotion,
        manualReducedMotion,
        reducedMotion,
        setTheme,
        applyThemeFromDark,
        toggleTheme,
        setManualReducedMotion,
        toggleReducedMotion,
    }
}
