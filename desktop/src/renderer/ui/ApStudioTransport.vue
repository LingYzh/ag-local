<script setup lang="ts">
import { computed, ref } from 'vue';

export interface StudioPlaybackSnapshot {
    mode: 'idle' | 'clip' | 'sequence';
    playing: boolean;
    paused: boolean;
    time: number;
    duration: number;
    speed: number;
    loop: boolean;
    isSequence: boolean;
    activeClipName: string;
}

const props = defineProps<{
    playback: StudioPlaybackSnapshot;
    motionLabel: string;
    motionPanelOpen: boolean;
    muted: boolean;
    volume: number;
    disabled?: boolean;
}>();

const emit = defineEmits<{
    togglePause: [];
    stepFrame: [delta: number];
    seek: [time: number];
    restart: [];
    setSpeed: [speed: number];
    toggleLoop: [];
    toggleMute: [];
    'update:volume': [value: number];
    toggleMotionPanel: [];
    stopToIdle: [];
}>();

const SPEEDS = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 2];
const speedMenuOpen = ref(false);
const hoverRatio = ref(0);
const hovering = ref(false);

const progressRatio = computed(() => {
    if (!props.playback.duration || props.playback.duration <= 0) return 0;
    return Math.max(0, Math.min(1, props.playback.time / props.playback.duration));
});

const fillPercent = computed(() => `${(progressRatio.value * 100).toFixed(3)}%`);
const hoverPercent = computed(() => `${(hoverRatio.value * 100).toFixed(3)}%`);

const hoverTime = computed(() => hoverRatio.value * (props.playback.duration || 0));
const currentFrame = computed(() => Math.round(props.playback.time * 30));
const totalFrames = computed(() => Math.max(1, Math.round((props.playback.duration || 0) * 30)));

function formatSeconds(sec: number): string {
    const safe = Number.isFinite(sec) && sec > 0 ? sec : 0;
    return safe.toFixed(2) + 's';
}

function onSeekMove(event: PointerEvent) {
    const target = event.currentTarget as HTMLInputElement;
    const rect = target.getBoundingClientRect();
    if (!rect.width) return;
    hoverRatio.value = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
    hovering.value = true;
}

function onSeekLeave() {
    hovering.value = false;
    hoverRatio.value = 0;
}

function onSeekInput(event: Event) {
    const value = Number((event.target as HTMLInputElement).value);
    if (Number.isFinite(value)) emit('seek', value);
}

function chooseSpeed(speed: number) {
    speedMenuOpen.value = false;
    emit('setSpeed', speed);
}
</script>

<template>
    <div class="studio-transport" :class="{ disabled }" role="region" aria-label="时间轴播放控制">
        <div class="seek-row">
            <div
                v-if="hovering && playback.duration > 0"
                class="seek-tooltip"
                :style="{ left: hoverPercent }"
            >
                {{ formatSeconds(hoverTime) }} · F{{ Math.round(hoverTime * 30) }}
            </div>
            <input
                type="range"
                class="studio-seek"
                min="0"
                :max="playback.duration || 1"
                step="0.005"
                aria-label="动作时间轴进度"
                :value="playback.time"
                :disabled="disabled || !playback.duration"
                :style="{
                    '--fill': fillPercent,
                    '--hover': hovering ? hoverPercent : fillPercent,
                    '--shade': hovering ? 1 : 0,
                }"
                @pointermove="onSeekMove"
                @pointerleave="onSeekLeave"
                @input="onSeekInput"
            />
        </div>

        <div class="controls-row">
            <div class="cluster">
                <button
                    type="button"
                    class="icon-btn"
                    title="上一帧 (←)"
                    aria-label="上一帧"
                    :disabled="disabled || !playback.duration"
                    @click="emit('stepFrame', -1)"
                >
                    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M6 5v14" />
                        <path d="m18 5-9 7 9 7V5Z" />
                    </svg>
                </button>
                <button
                    type="button"
                    class="icon-btn primary-play"
                    :title="playback.paused ? '继续播放 (Space)' : '暂停动作 (Space)'"
                    :aria-label="playback.paused ? '继续播放' : '暂停动作'"
                    :disabled="disabled || !playback.duration"
                    @click="emit('togglePause')"
                >
                    <svg v-if="playback.paused" width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
                        <path d="M7 5.2v13.6a1 1 0 0 0 1.5.86l11-6.8a1 1 0 0 0 0-1.72l-11-6.8A1 1 0 0 0 7 5.2Z" />
                    </svg>
                    <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
                        <rect x="6" y="5" width="4.2" height="14" rx="1.2" />
                        <rect x="13.8" y="5" width="4.2" height="14" rx="1.2" />
                    </svg>
                </button>
                <button
                    type="button"
                    class="icon-btn"
                    title="下一帧 (→)"
                    aria-label="下一帧"
                    :disabled="disabled || !playback.duration"
                    @click="emit('stepFrame', 1)"
                >
                    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M18 5v14" />
                        <path d="m6 5 9 7-9 7V5Z" />
                    </svg>
                </button>
                <button
                    type="button"
                    class="icon-btn"
                    title="从头重播 (Shift+R)"
                    aria-label="重播动作"
                    :disabled="disabled || !playback.duration"
                    @click="emit('restart')"
                >
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M3 12a9 9 0 1 0 3-6.7L3 8" />
                        <path d="M3 3v5h5" />
                    </svg>
                </button>
                <span class="timecode" aria-label="当前时间与帧号">
                    {{ formatSeconds(playback.time) }} / {{ formatSeconds(playback.duration) }}
                    <span class="frame-tag">F{{ currentFrame }}/{{ totalFrames }}</span>
                </span>
            </div>

            <div class="cluster right-cluster">
                <button
                    type="button"
                    class="motion-chip"
                    :class="{ active: motionPanelOpen }"
                    :aria-expanded="motionPanelOpen"
                    title="展开 / 收起动作与语音面板"
                    @click="emit('toggleMotionPanel')"
                >
                    <span class="motion-dot" :class="{ active: playback.mode !== 'idle' }"></span>
                    <span class="motion-name">{{ motionLabel || '展示待机' }}</span>
                </button>

                <button
                    v-if="playback.mode !== 'idle'"
                    type="button"
                    class="icon-btn"
                    title="返回待机姿态"
                    aria-label="返回待机"
                    @click="emit('stopToIdle')"
                >
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
                        <rect x="6" y="6" width="12" height="12" rx="2" />
                    </svg>
                </button>

                <button
                    type="button"
                    class="icon-btn"
                    :class="{ toggled: playback.loop }"
                    :aria-pressed="playback.loop"
                    :title="playback.loop ? '循环播放：开' : '循环播放：关'"
                    aria-label="切换循环播放"
                    :disabled="disabled || !playback.duration"
                    @click="emit('toggleLoop')"
                >
                    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <path d="m17 2 4 4-4 4" />
                        <path d="M3 11v-1a4 4 0 0 1 4-4h14" />
                        <path d="m7 22-4-4 4-4" />
                        <path d="M21 13v1a4 4 0 0 1-4 4H3" />
                    </svg>
                </button>

                <div class="speed-box">
                    <button
                        type="button"
                        class="speed-btn"
                        :aria-expanded="speedMenuOpen"
                        title="播放倍速"
                        aria-label="播放倍速"
                        :disabled="disabled || !playback.duration"
                        @click="speedMenuOpen = !speedMenuOpen"
                    >
                        {{ playback.speed }}x
                    </button>
                    <div v-if="speedMenuOpen" class="speed-popover" role="menu" aria-label="选择倍速">
                        <button
                            v-for="item in SPEEDS"
                            :key="item"
                            type="button"
                            role="menuitemradio"
                            :aria-checked="playback.speed === item"
                            :class="{ selected: playback.speed === item }"
                            @click="chooseSpeed(item)"
                        >
                            {{ item }}x
                        </button>
                    </div>
                </div>

                <div class="volume-box">
                    <button
                        type="button"
                        class="icon-btn"
                        :title="muted ? '取消静音' : '静音动作与语音'"
                        :aria-label="muted ? '取消静音' : '静音'"
                        @click="emit('toggleMute')"
                    >
                        <svg v-if="muted || volume === 0" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                            <path d="M11 5 6 9H2v6h4l5 4V5Z" />
                            <path d="m22 9-6 6" />
                            <path d="m16 9 6 6" />
                        </svg>
                        <svg v-else width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                            <path d="M11 5 6 9H2v6h4l5 4V5Z" />
                            <path d="M15.54 8.46a5 5 0 0 1 0 7.07" />
                            <path d="M19.07 4.93a10 10 0 0 1 0 14.14" />
                        </svg>
                    </button>
                    <input
                        type="range"
                        class="volume-slider"
                        min="0"
                        max="1"
                        step="0.05"
                        aria-label="音量"
                        :value="muted ? 0 : volume"
                        @input="emit('update:volume', Number(($event.target as HTMLInputElement).value))"
                    />
                </div>
            </div>
        </div>
    </div>
</template>

<style scoped>
@property --shade {
    syntax: "<number>";
    inherits: true;
    initial-value: 0;
}

.studio-transport {
    display: flex;
    flex-direction: column;
    gap: 2px;
    width: min(600px, calc(100vw - 24px));
    padding: 6px 12px 8px;
    border-radius: 14px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-glass);
    backdrop-filter: blur(14px);
    box-shadow: var(--ag-shadow-lg);
    color: var(--ag-ink-primary);
    pointer-events: auto;
}

.studio-transport.disabled {
    opacity: 0.55;
}

.seek-row {
    position: relative;
    display: flex;
    align-items: center;
    height: 18px;
}

.seek-tooltip {
    position: absolute;
    bottom: 22px;
    transform: translateX(-50%);
    padding: 2px 7px;
    border-radius: 5px;
    background: var(--ag-ink-primary);
    color: var(--ag-bg-elevated);
    font: 600 10.5px var(--ag-font-mono);
    white-space: nowrap;
    pointer-events: none;
    box-shadow: var(--ag-shadow-sm);
}

.studio-seek {
    --fill: 0%;
    --hover: 0%;
    --shade: 0;
    display: block;
    width: 100%;
    height: 18px;
    margin: 0;
    background: transparent;
    cursor: pointer;
    transition: --shade 0.15s ease;
    appearance: none;
    -webkit-appearance: none;
}

.studio-seek:disabled {
    cursor: default;
    opacity: 0.45;
}

.studio-seek::-webkit-slider-runnable-track {
    height: 4px;
    border-radius: 999px;
    background: linear-gradient(
        to right,
        var(--ag-accent) var(--fill),
        color-mix(in srgb, var(--ag-accent) calc(38% * var(--shade)), var(--ag-border-strong)) var(--fill),
        color-mix(in srgb, var(--ag-accent) calc(38% * var(--shade)), var(--ag-border-strong)) var(--hover),
        color-mix(in srgb, var(--ag-border-strong) 45%, transparent) var(--hover)
    );
}

.studio-seek::-webkit-slider-thumb {
    width: 13px;
    height: 13px;
    margin-top: -4.5px;
    border-radius: 50%;
    border: 2px solid var(--ag-bg-elevated);
    background: var(--ag-accent);
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.35);
    transform: scale(0.75);
    transition: transform 0.12s ease;
    appearance: none;
    -webkit-appearance: none;
}

.studio-seek:hover::-webkit-slider-thumb,
.studio-seek:active::-webkit-slider-thumb,
.studio-seek:focus-visible::-webkit-slider-thumb {
    transform: scale(1.1);
}

.controls-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    min-height: 30px;
}

.cluster {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    min-width: 0;
}

.right-cluster {
    gap: 4px;
}

.icon-btn {
    display: inline-grid;
    place-items: center;
    width: 29px;
    height: 29px;
    padding: 0;
    border: 0;
    border-radius: 7px;
    background: transparent;
    color: var(--ag-ink-secondary);
    cursor: pointer;
    transition: background var(--ag-duration-fast) ease, color var(--ag-duration-fast) ease;
}

.icon-btn:hover:not(:disabled) {
    background: var(--ag-bg-hover);
    color: var(--ag-ink-primary);
}

.icon-btn:disabled {
    opacity: 0.35;
    cursor: default;
}

.icon-btn.primary-play {
    background: var(--ag-accent-soft);
    color: var(--ag-accent);
}

.icon-btn.primary-play:hover:not(:disabled) {
    background: var(--ag-accent);
    color: var(--ag-accent-ink);
}

.icon-btn.toggled {
    color: var(--ag-accent);
    background: var(--ag-accent-soft);
}

.timecode {
    margin-left: 4px;
    font: 500 11px var(--ag-font-mono);
    color: var(--ag-ink-secondary);
    white-space: nowrap;
}

.frame-tag {
    margin-left: 4px;
    color: var(--ag-ink-muted);
    font-size: 10.5px;
}

.motion-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    max-width: 170px;
    height: 28px;
    padding: 0 9px;
    border-radius: 7px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    font: 600 11.5px var(--ag-font-sans);
    cursor: pointer;
    transition: border-color var(--ag-duration-fast) ease, background var(--ag-duration-fast) ease;
}

.motion-chip:hover,
.motion-chip.active {
    border-color: var(--ag-accent);
    color: var(--ag-accent);
}

.motion-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    flex-shrink: 0;
    background: var(--ag-ink-faint);
}

.motion-dot.active {
    background: var(--ag-accent);
}

.motion-name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.speed-box {
    position: relative;
}

.speed-btn {
    height: 28px;
    min-width: 38px;
    padding: 0 7px;
    border: 0;
    border-radius: 7px;
    background: transparent;
    color: var(--ag-ink-secondary);
    font: 600 11.5px var(--ag-font-mono);
    cursor: pointer;
}

.speed-btn:hover:not(:disabled) {
    background: var(--ag-bg-hover);
    color: var(--ag-ink-primary);
}

.speed-popover {
    position: absolute;
    bottom: 36px;
    right: 0;
    display: grid;
    gap: 2px;
    min-width: 66px;
    padding: 4px;
    border-radius: 9px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-elevated);
    box-shadow: var(--ag-shadow-lg);
    z-index: 20;
}

.speed-popover button {
    padding: 5px 8px;
    border: 0;
    border-radius: 6px;
    background: transparent;
    color: var(--ag-ink-primary);
    font: 600 11.5px var(--ag-font-mono);
    text-align: center;
    cursor: pointer;
}

.speed-popover button:hover {
    background: var(--ag-bg-hover);
}

.speed-popover button.selected {
    background: var(--ag-accent-soft);
    color: var(--ag-accent);
}

.volume-box {
    display: inline-flex;
    align-items: center;
    gap: 2px;
}

.volume-slider {
    width: 0;
    opacity: 0;
    margin: 0;
    accent-color: var(--ag-accent);
    transition: width 160ms ease, opacity 160ms ease;
    cursor: pointer;
}

.volume-box:hover .volume-slider,
.volume-box:focus-within .volume-slider {
    width: 58px;
    opacity: 1;
}

@media (max-width: 720px) {
    .studio-transport {
        padding: 5px 8px 6px;
        border-radius: 10px;
    }

    .frame-tag,
    .volume-slider {
        display: none;
    }

    .motion-chip {
        max-width: 112px;
    }
}
</style>
