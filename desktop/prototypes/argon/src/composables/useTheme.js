import { computed, onMounted, onUnmounted, ref, watchEffect } from 'vue';

const themeMode = ref('dark');
const manualReducedMotion = ref(null);
const osReducedMotion = ref(false);
let mediaQuery = null;
let listener = null;
let refCount = 0;

/**
 * Shared theme and reduced-motion state bound to document root attributes.
 */
export function useTheme() {
    const isDark = computed(() => themeMode.value === 'dark');
    const reducedMotion = computed(() => {
        if (manualReducedMotion.value !== null) {
            return manualReducedMotion.value;
        }
        return osReducedMotion.value;
    });

    function setTheme(nextTheme) {
        themeMode.value = nextTheme === 'light' ? 'light' : 'dark';
    }

    function toggleTheme() {
        themeMode.value = themeMode.value === 'dark' ? 'light' : 'dark';
    }

    function setManualReducedMotion(value) {
        manualReducedMotion.value = value;
    }

    watchEffect(() => {
        if (typeof document === 'undefined') {
            return;
        }
        document.documentElement.setAttribute('data-ag-theme', themeMode.value);
        if (reducedMotion.value) {
            document.documentElement.setAttribute('data-ag-reduced-motion', 'true');
        } else {
            document.documentElement.removeAttribute('data-ag-reduced-motion');
        }
    });

    onMounted(() => {
        refCount += 1;
        if (typeof window !== 'undefined' && typeof window.matchMedia === 'function' && !mediaQuery) {
            mediaQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
            osReducedMotion.value = mediaQuery.matches;
            listener = (event) => {
                osReducedMotion.value = event.matches;
            };
            mediaQuery.addEventListener('change', listener);
        }
    });

    onUnmounted(() => {
        refCount = Math.max(0, refCount - 1);
        if (refCount === 0 && mediaQuery && listener) {
            mediaQuery.removeEventListener('change', listener);
            mediaQuery = null;
            listener = null;
        }
    });

    return {
        themeMode,
        isDark,
        reducedMotion,
        manualReducedMotion,
        setTheme,
        toggleTheme,
        setManualReducedMotion,
    };
}
