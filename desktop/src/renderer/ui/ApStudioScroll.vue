<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue';

const props = withDefaults(defineProps<{
    maxHeight?: string;
    contentClass?: string;
}>(), {
    maxHeight: undefined,
    contentClass: '',
});

const host = ref<HTMLElement>();
const viewport = ref<HTMLElement>();

const thumbHeight = ref(0);
const thumbTop = ref(0);
const scrollable = ref(false);
const visible = ref(false);
const dragging = ref(false);

let hideTimer: number | undefined;
let resizeObserver: ResizeObserver | undefined;
let mutationObserver: MutationObserver | undefined;
let dragStartY = 0;
let dragStartScrollTop = 0;

function updateMetrics() {
    const el = viewport.value;
    if (!el) return;
    const clientHeight = el.clientHeight;
    const scrollHeight = el.scrollHeight;
    if (scrollHeight <= clientHeight + 1 || clientHeight <= 0) {
        scrollable.value = false;
        thumbHeight.value = 0;
        thumbTop.value = 0;
        return;
    }
    scrollable.value = true;
    const trackHeight = Math.max(24, clientHeight - 8);
    const ratio = clientHeight / scrollHeight;
    const nextThumbHeight = Math.max(24, Math.min(trackHeight, Math.round(trackHeight * ratio)));
    const maxScroll = Math.max(1, scrollHeight - clientHeight);
    const maxThumbTop = Math.max(0, trackHeight - nextThumbHeight);
    thumbHeight.value = nextThumbHeight;
    thumbTop.value = Math.round((el.scrollTop / maxScroll) * maxThumbTop);
}

function showTemporarily() {
    if (!scrollable.value) return;
    visible.value = true;
    window.clearTimeout(hideTimer);
    if (!dragging.value) {
        hideTimer = window.setTimeout(() => {
            if (!dragging.value) visible.value = false;
        }, 900);
    }
}

function onScroll() {
    updateMetrics();
    showTemporarily();
}

function onHostEnter() {
    updateMetrics();
    if (scrollable.value) {
        window.clearTimeout(hideTimer);
        visible.value = true;
    }
}

function onHostLeave() {
    if (dragging.value) return;
    window.clearTimeout(hideTimer);
    hideTimer = window.setTimeout(() => {
        if (!dragging.value) visible.value = false;
    }, 320);
}

function onThumbPointerDown(event: PointerEvent) {
    const el = viewport.value;
    if (!el || event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    dragging.value = true;
    visible.value = true;
    window.clearTimeout(hideTimer);
    dragStartY = event.clientY;
    dragStartScrollTop = el.scrollTop;
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
}

function onThumbPointerMove(event: PointerEvent) {
    if (!dragging.value || !viewport.value) return;
    const el = viewport.value;
    const trackHeight = Math.max(24, el.clientHeight - 8);
    const maxThumbTop = Math.max(1, trackHeight - thumbHeight.value);
    const maxScroll = Math.max(0, el.scrollHeight - el.clientHeight);
    const deltaY = event.clientY - dragStartY;
    el.scrollTop = dragStartScrollTop + (deltaY / maxThumbTop) * maxScroll;
    updateMetrics();
}

function onThumbPointerUp(event: PointerEvent) {
    if (!dragging.value) return;
    dragging.value = false;
    if ((event.currentTarget as HTMLElement).hasPointerCapture(event.pointerId)) {
        (event.currentTarget as HTMLElement).releasePointerCapture(event.pointerId);
    }
    showTemporarily();
}

defineExpose({
    viewport,
    refresh: updateMetrics,
});

onMounted(() => {
    const el = viewport.value;
    if (!el) return;
    updateMetrics();
    resizeObserver = new ResizeObserver(updateMetrics);
    resizeObserver.observe(el);
    if (el.firstElementChild) resizeObserver.observe(el.firstElementChild);
    mutationObserver = new MutationObserver(() => requestAnimationFrame(updateMetrics));
    mutationObserver.observe(el, { childList: true, subtree: true });
});

onBeforeUnmount(() => {
    window.clearTimeout(hideTimer);
    resizeObserver?.disconnect();
    mutationObserver?.disconnect();
});
</script>

<template>
    <div
        ref="host"
        class="studio-scroll"
        :style="props.maxHeight ? { maxHeight: props.maxHeight } : undefined"
        @mouseenter="onHostEnter"
        @mouseleave="onHostLeave"
    >
        <div
            ref="viewport"
            class="studio-scroll__viewport"
            :class="props.contentClass"
            :style="props.maxHeight ? { maxHeight: props.maxHeight } : undefined"
            @scroll.passive="onScroll"
        >
            <slot />
        </div>
        <div
            v-if="scrollable"
            class="studio-scroll__track"
            :class="{ visible: visible || dragging, dragging }"
            aria-hidden="true"
        >
            <div
                class="studio-scroll__thumb"
                :style="{ height: `${thumbHeight}px`, transform: `translateY(${thumbTop}px)` }"
                @pointerdown="onThumbPointerDown"
                @pointermove="onThumbPointerMove"
                @pointerup="onThumbPointerUp"
                @pointercancel="onThumbPointerUp"
            ></div>
        </div>
    </div>
</template>

<style scoped>
.studio-scroll {
    position: relative;
    display: flex;
    flex-direction: column;
    min-height: 0;
    min-width: 0;
}

.studio-scroll__viewport {
    flex: 1;
    min-height: 0;
    min-width: 0;
    overflow-y: auto;
    overflow-x: hidden;
    scrollbar-width: none;
    -ms-overflow-style: none;
}

.studio-scroll__viewport::-webkit-scrollbar {
    display: none;
    width: 0;
    height: 0;
}

.studio-scroll__track {
    position: absolute;
    top: 4px;
    right: 2px;
    bottom: 4px;
    width: 8px;
    pointer-events: none;
    opacity: 0;
    transition: opacity 200ms ease;
    z-index: 6;
}

.studio-scroll__track.visible {
    opacity: 1;
}

.studio-scroll__thumb {
    position: absolute;
    top: 0;
    right: 1px;
    width: 4px;
    border-radius: 999px;
    background: color-mix(in srgb, var(--ag-ink-muted) 46%, transparent);
    pointer-events: auto;
    cursor: pointer;
    transition: width 120ms ease, background 120ms ease;
}

.studio-scroll__thumb:hover,
.studio-scroll__track.dragging .studio-scroll__thumb {
    width: 6px;
    background: color-mix(in srgb, var(--ag-ink-primary) 62%, transparent);
}
</style>
