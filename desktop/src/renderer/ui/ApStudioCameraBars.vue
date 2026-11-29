<script setup lang="ts">
import { DEFAULT_STUDIO_SETTINGS, type StudioKeysTarget } from './studio-settings';

defineProps<{
    fov: number;
    lightAngle: number;
    keysTarget: StudioKeysTarget;
    disabled?: boolean;
}>();

const emit = defineEmits<{
    'update:fov': [value: number];
    'update:lightAngle': [value: number];
    'update:keysTarget': [value: StudioKeysTarget];
    resetFov: [];
    resetLightAngle: [];
}>();
</script>

<template>
    <div class="camera-bars" :class="{ disabled }" aria-label="视角与光照快捷滑块">
        <div class="bar-pill">
            <span class="bar-label">FOV</span>
            <input
                type="range"
                class="mini-slider"
                min="15"
                max="75"
                step="1"
                aria-label="镜头视场角 FOV"
                :value="fov"
                :disabled="disabled"
                @input="emit('update:fov', Number(($event.target as HTMLInputElement).value))"
            />
            <span class="bar-value">{{ Math.round(fov) }}°</span>
            <button
                type="button"
                class="mini-reset"
                :title="'重置 FOV (' + DEFAULT_STUDIO_SETTINGS.fov + '°)'"
                aria-label="重置 FOV"
                :disabled="disabled || Math.round(fov) === DEFAULT_STUDIO_SETTINGS.fov"
                @click="emit('resetFov')"
            >
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M3 12a9 9 0 1 0 3-6.7L3 8" />
                    <path d="M3 3v5h5" />
                </svg>
            </button>
        </div>
        <div class="bar-pill">
            <span class="bar-label">光角</span>
            <input
                type="range"
                class="mini-slider"
                min="-180"
                max="180"
                step="1"
                aria-label="主光角度偏移"
                :value="lightAngle"
                :disabled="disabled"
                @input="emit('update:lightAngle', Number(($event.target as HTMLInputElement).value))"
            />
            <span class="bar-value">{{ Math.round(lightAngle) }}°</span>
            <button
                type="button"
                class="mini-reset"
                title="使用默认主光角度"
                aria-label="重置光源角度"
                :disabled="disabled || Math.round(lightAngle) === 0"
                @click="emit('resetLightAngle')"
            >
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M3 12a9 9 0 1 0 3-6.7L3 8" />
                    <path d="M3 3v5h5" />
                </svg>
            </button>
        </div>
        <button
            type="button"
            class="target-pill"
            :title="keysTarget === 'camera' ? '键盘 WASD 控制镜头（按 T 切换为控制模型）' : '键盘 WASD 控制模型位移（按 T 切换为控制镜头）'"
            @click="emit('update:keysTarget', keysTarget === 'camera' ? 'model' : 'camera')"
        >
            <span class="dot" :class="{ model: keysTarget === 'model' }"></span>
            <span>键位: {{ keysTarget === 'camera' ? '镜头' : '模型' }}</span>
            <kbd>T</kbd>
        </button>
    </div>
</template>

<style scoped>
.camera-bars {
    display: flex;
    flex-direction: column;
    gap: 6px;
    pointer-events: auto;
}

.camera-bars.disabled {
    opacity: 0.5;
    pointer-events: none;
}

.bar-pill,
.target-pill {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 5px 10px;
    border-radius: 999px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-glass);
    backdrop-filter: blur(12px);
    box-shadow: var(--ag-shadow-sm);
    color: var(--ag-ink-primary);
    font-size: 11px;
}

.bar-label {
    min-width: 26px;
    font-weight: 600;
    color: var(--ag-ink-muted);
    letter-spacing: 0.02em;
}

.bar-value {
    min-width: 34px;
    text-align: right;
    font-family: var(--ag-font-mono);
    font-size: 11px;
    color: var(--ag-ink-secondary);
}

.mini-slider {
    width: 92px;
    height: 16px;
    margin: 0;
    accent-color: var(--ag-accent);
    cursor: pointer;
}

.mini-reset {
    display: inline-grid;
    place-items: center;
    width: 20px;
    height: 20px;
    padding: 0;
    border: 0;
    border-radius: 50%;
    background: transparent;
    color: var(--ag-ink-muted);
    cursor: pointer;
    transition: background var(--ag-duration-fast) ease, color var(--ag-duration-fast) ease;
}

.mini-reset:hover:not(:disabled) {
    background: var(--ag-bg-hover);
    color: var(--ag-ink-primary);
}

.mini-reset:disabled {
    opacity: 0.3;
    cursor: default;
}

.target-pill {
    width: fit-content;
    cursor: pointer;
    font-weight: 500;
    transition: border-color var(--ag-duration-fast) ease, background var(--ag-duration-fast) ease;
}

.target-pill:hover {
    border-color: var(--ag-border-strong);
    background: var(--ag-bg-elevated);
}

.dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--ag-telemetry);
}

.dot.model {
    background: var(--ag-accent);
}

kbd {
    padding: 1px 5px;
    border-radius: 4px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-elevated);
    font: 600 10px var(--ag-font-mono);
    color: var(--ag-ink-muted);
}
</style>
