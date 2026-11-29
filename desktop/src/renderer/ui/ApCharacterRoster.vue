<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import ApStudioScroll from './ApStudioScroll.vue';

const props = defineProps<{
    ids: number[];
    names: Record<string, string>;
    portraits: Record<string, string>;
    active?: number;
    emptyText?: string;
}>();

const emit = defineEmits<{ select: [id: number]; visible: [ids: number[]] }>();
const scrollRef = ref<InstanceType<typeof ApStudioScroll>>();
let observer: IntersectionObserver | undefined;
const visible = new Set<number>();

function ensureObserver() {
    const root = scrollRef.value?.viewport;
    if (!root) return false;
    if (!observer) {
        observer = new IntersectionObserver(entries => {
            for (const entry of entries) {
                const id = Number((entry.target as HTMLElement).dataset.hero);
                if (entry.isIntersecting) visible.add(id);
                else visible.delete(id);
            }
            if (visible.size) emit('visible', [...visible]);
        }, { root, rootMargin: '80px 0px' });
    }
    return true;
}

function observeCards() {
    if (!ensureObserver()) return;
    observer?.disconnect();
    visible.clear();
    const root = scrollRef.value?.viewport;
    if (!root) return;
    for (const card of root.querySelectorAll('[data-hero]')) observer?.observe(card);
}

onMounted(() => {
    observeCards();
});

watch(() => props.ids, async () => {
    await nextTick();
    observeCards();
    scrollRef.value?.refresh();
});

onBeforeUnmount(() => observer?.disconnect());
</script>

<template>
    <ApStudioScroll ref="scrollRef" class="roster-scroll" content-class="roster">
        <div class="roster-grid" aria-label="角色列表">
            <button
                v-for="id in ids"
                :key="id"
                type="button"
                :data-hero="id"
                :aria-pressed="active === id"
                :title="(names[id] ?? '角色') + ' · ' + id"
                :aria-label="(names[id] ?? '角色') + ' ' + id"
                @click="emit('select', id)"
            >
                <span class="tile-art">
                    <img v-if="portraits[id]" :src="portraits[id]" alt="" draggable="false" decoding="async" />
                    <span v-else aria-hidden="true">{{ (names[id] ?? String(id)).split(/[·・]/).pop()?.slice(-2) }}</span>
                </span>
                <span class="tile-name">{{ names[id] ?? '角色' }}</span>
                <small>{{ id }}</small>
            </button>
            <p v-if="!ids.length && emptyText">{{ emptyText }}</p>
        </div>
    </ApStudioScroll>
</template>

<style scoped>
.roster-scroll {
    flex: 1;
    min-height: 0;
}

.roster-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    align-content: start;
    align-items: start;
    gap: 6px;
    padding: 2px 2px 4px;
}

.roster-grid button {
    position: relative;
    display: grid;
    gap: 4px;
    justify-items: stretch;
    min-width: 0;
    padding: 3px;
    border: 1px solid transparent;
    border-radius: 9px;
    color: var(--ag-ink-primary);
    background: transparent;
    cursor: pointer;
    transition: background var(--ag-duration-fast) ease, border-color var(--ag-duration-fast) ease, transform var(--ag-duration-fast) ease;
}

.roster-grid button:hover {
    background: var(--ag-bg-hover);
    transform: translateY(-1px);
}

.roster-grid button[aria-pressed="true"] {
    border-color: var(--ag-accent);
    color: var(--ag-accent);
    background: var(--ag-accent-soft);
}

.tile-art {
    display: grid;
    place-items: center;
    aspect-ratio: 1;
    overflow: hidden;
    border-radius: 6px;
    background: var(--ag-bg-recessed);
    color: var(--ag-ink-muted);
    font: 600 0.95rem var(--ag-font-editorial);
}

.tile-art img {
    width: 100%;
    height: 100%;
    object-fit: cover;
}

.tile-name {
    min-width: 0;
    font: 500 11px/1.3 var(--ag-font-sans);
    text-align: center;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

small {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
}

p {
    grid-column: 1 / -1;
    font-size: 0.84rem;
    color: var(--ag-ink-muted);
    text-align: center;
    padding: 16px 4px;
}
</style>
