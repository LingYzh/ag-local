<script setup lang="ts">
import { computed, ref } from 'vue';
import { Quaternion, Vector3 } from 'three';

export type StudioViewDirection = 'front' | 'back' | 'left' | 'right' | 'top' | 'bottom';

const props = defineProps<{
    quaternion: [number, number, number, number];
    disabled?: boolean;
}>();

const emit = defineEmits<{
    selectView: [direction: StudioViewDirection];
    orbit: [deltaAzimuth: number, deltaPolar: number];
}>();

interface AxisSpec {
    id: StudioViewDirection;
    short: string;
    title: string;
    vec: [number, number, number];
    color: string;
    positive: boolean;
}

const AXES: AxisSpec[] = [
    { id: 'right', short: '右', title: '右视图 (+X)', vec: [1, 0, 0], color: '#e14b3b', positive: true },
    { id: 'left', short: '左', title: '左视图 (-X)', vec: [-1, 0, 0], color: '#e14b3b', positive: false },
    { id: 'top', short: '顶', title: '顶视图 (+Y)', vec: [0, 1, 0], color: '#1fa36b', positive: true },
    { id: 'bottom', short: '底', title: '底视图 (-Y)', vec: [0, -1, 0], color: '#1fa36b', positive: false },
    { id: 'front', short: '前', title: '正视图 (+Z)', vec: [0, 0, 1], color: '#2b6ef3', positive: true },
    { id: 'back', short: '后', title: '背视图 (-Z)', vec: [0, 0, -1], color: '#2b6ef3', positive: false },
];

const RADIUS = 32;
const CENTER = 46;

const projected = computed(() => {
    const inv = new Quaternion(...props.quaternion).invert();
    const items = AXES.map(axis => {
        const v = new Vector3(...axis.vec).applyQuaternion(inv);
        return {
            ...axis,
            x: CENTER + v.x * RADIUS,
            y: CENTER - v.y * RADIUS,
            z: v.z,
        };
    });
    return items.sort((a, b) => a.z - b.z);
});

const dragging = ref(false);
let dragPointerId: number | null = null;
let startX = 0;
let startY = 0;
let lastX = 0;
let lastY = 0;
let moved = false;

function onPointerDown(event: PointerEvent) {
    if (props.disabled || event.button !== 0) return;
    dragPointerId = event.pointerId;
    startX = lastX = event.clientX;
    startY = lastY = event.clientY;
    moved = false;
    dragging.value = true;
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
}

function onPointerMove(event: PointerEvent) {
    if (dragPointerId !== event.pointerId) return;
    const dx = event.clientX - lastX;
    const dy = event.clientY - lastY;
    if (!moved && Math.hypot(event.clientX - startX, event.clientY - startY) > 4) {
        moved = true;
    }
    if (moved) {
        lastX = event.clientX;
        lastY = event.clientY;
        emit('orbit', -dx * 0.015, -dy * 0.015);
    }
}

function onPointerUp(event: PointerEvent) {
    if (dragPointerId !== event.pointerId) return;
    const wasMoved = moved;
    dragPointerId = null;
    dragging.value = false;
    if ((event.currentTarget as HTMLElement).hasPointerCapture(event.pointerId)) {
        (event.currentTarget as HTMLElement).releasePointerCapture(event.pointerId);
    }
    if (!wasMoved) {
        const target = (event.target as Element | null)?.closest('[data-view]') as HTMLElement | null;
        const dir = target?.dataset.view as StudioViewDirection | undefined;
        if (dir) emit('selectView', dir);
    }
}
</script>

<template>
    <div
        class="studio-gizmo"
        :class="{ dragging, disabled }"
        role="group"
        aria-label="3D 视角导航球"
        title="点击轴向切换标准视角，拖动可环绕旋转"
        @pointerdown="onPointerDown"
        @pointermove="onPointerMove"
        @pointerup="onPointerUp"
        @pointercancel="onPointerUp"
    >
        <svg viewBox="0 0 92 92" width="92" height="92" aria-hidden="true">
            <circle cx="46" cy="46" r="41" class="gizmo-ring" />
            <g v-for="axis in projected" :key="'line-' + axis.id">
                <line
                    v-if="axis.positive"
                    :x1="CENTER"
                    :y1="CENTER"
                    :x2="axis.x"
                    :y2="axis.y"
                    :stroke="axis.color"
                    :stroke-opacity="0.45 + Math.max(0, axis.z) * 0.45"
                    stroke-width="2.1"
                    stroke-linecap="round"
                />
            </g>
            <g
                v-for="axis in projected"
                :key="axis.id"
                class="gizmo-node"
                :data-view="axis.id"
                :transform="`translate(${axis.x.toFixed(2)}, ${axis.y.toFixed(2)})`"
            >
                <title>{{ axis.title }}</title>
                <circle
                    :r="axis.positive ? 10.5 : 7.8"
                    :fill="axis.positive ? axis.color : 'var(--ag-bg-elevated)'"
                    :stroke="axis.color"
                    :stroke-width="axis.positive ? 1.5 : 1.8"
                    :fill-opacity="axis.z < -0.25 ? 0.55 : 0.96"
                />
                <text
                    v-if="axis.positive || axis.z > 0.15"
                    y="0.5"
                    text-anchor="middle"
                    dominant-baseline="central"
                    :class="axis.positive ? 'label-pos' : 'label-neg'"
                    :fill="axis.positive ? '#ffffff' : axis.color"
                >
                    {{ axis.short }}
                </text>
            </g>
        </svg>
    </div>
</template>

<style scoped>
.studio-gizmo {
    width: 92px;
    height: 92px;
    border-radius: 50%;
    cursor: grab;
    user-select: none;
    touch-action: none;
    transition: transform var(--ag-duration-fast) var(--ag-ease-snap), opacity var(--ag-duration-fast) ease;
}

.studio-gizmo.dragging {
    cursor: grabbing;
}

.studio-gizmo.disabled {
    opacity: 0.45;
    pointer-events: none;
}

.gizmo-ring {
    fill: color-mix(in srgb, var(--ag-bg-glass) 78%, transparent);
    stroke: var(--ag-border);
    stroke-width: 1;
    transition: fill var(--ag-duration-fast) ease, stroke var(--ag-duration-fast) ease;
}

.studio-gizmo:hover .gizmo-ring {
    fill: color-mix(in srgb, var(--ag-bg-elevated) 86%, transparent);
    stroke: var(--ag-border-strong);
}

.gizmo-node {
    cursor: pointer;
}

.gizmo-node circle {
    transition: r 120ms ease;
}

.gizmo-node:hover circle {
    filter: brightness(1.12);
}

.label-pos {
    font: 700 9.5px var(--ag-font-sans);
    pointer-events: none;
}

.label-neg {
    font: 700 8.5px var(--ag-font-sans);
    pointer-events: none;
}
</style>
