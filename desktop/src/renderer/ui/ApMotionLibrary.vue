<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import ApButton from './ApButton.vue';
import ApCharacterChoice from './ApCharacterChoice.vue';
import ApStudioScroll from './ApStudioScroll.vue';

type Option = { id: string; label: string; group?: string; segment?: boolean };

const props = defineProps<{
    options: Option[];
    selected: string;
    playing: boolean;
    busy: boolean;
}>();

const emit = defineEmits<{ select: [id: string]; toggle: [] }>();

const segments = ref(false);
const filter = ref('');
const hasSegments = computed(() => props.options.some(item => item.segment));
const choices = computed(() => props.options.filter(item => !!item.segment === segments.value));
const choice = computed(() => choices.value.some(item => item.id === props.selected) ? props.selected : '');

const filteredGroups = computed(() => {
    const keyword = filter.value.trim().toLowerCase();
    const groups = new Map<string, Option[]>();
    for (const item of choices.value) {
        if (keyword && !item.label.toLowerCase().includes(keyword) && !item.id.toLowerCase().includes(keyword)) {
            continue;
        }
        const key = item.group ?? '其他';
        const bucket = groups.get(key) ?? [];
        bucket.push(item);
        groups.set(key, bucket);
    }
    return groups;
});

watch(hasSegments, value => {
    if (!value) segments.value = false;
});
</script>

<template>
    <div v-if="options.length" class="motion-library">
        <div class="motion-toolbar">
            <ApCharacterChoice
                class="compact-select"
                label="动作"
                :options="choice ? choices : [{ id: '', label: '选择动作' }, ...choices]"
                :selected="choice"
                @select="$event && emit('select', $event)"
            />
            <div class="toolbar-actions">
                <ApButton
                    size="sm"
                    variant="secondary"
                    :disabled="busy || (!choice && !playing)"
                    @click="emit('toggle')"
                >
                    {{ busy ? '读取中…' : playing ? '停止动作' : '播放动作' }}
                </ApButton>
                <button
                    v-if="hasSegments"
                    class="segment-switch"
                    type="button"
                    :aria-pressed="segments"
                    @click="segments = !segments"
                >
                    原始分段
                </button>
            </div>
        </div>

        <div class="motion-search-wrap">
            <input
                v-model="filter"
                type="text"
                class="motion-search"
                aria-label="筛选动作"
                placeholder="搜索动作名称或代码…"
            />
            <button
                v-if="filter"
                type="button"
                class="search-clear"
                aria-label="清空动作筛选"
                @click="filter = ''"
            >
                ×
            </button>
        </div>

        <ApStudioScroll max-height="290px" content-class="motion-list">
            <div class="motion-list-inner" role="list" aria-label="快捷动作列表">
                <template v-for="[groupName, items] of filteredGroups" :key="groupName">
                    <div class="group-heading">
                        <span>{{ groupName }}</span>
                        <small>{{ items.length }}</small>
                    </div>
                    <div class="group-items">
                        <button
                            v-for="item in items"
                            :key="item.id"
                            type="button"
                            class="motion-row"
                            :class="{ active: item.id === selected, playing: item.id === selected && playing }"
                            :disabled="busy"
                            @click="emit('select', item.id)"
                        >
                            <span class="row-indicator"></span>
                            <span class="row-label">{{ item.label }}</span>
                        </button>
                    </div>
                </template>
                <p v-if="!filteredGroups.size" class="no-match">没有匹配的动作</p>
            </div>
        </ApStudioScroll>
    </div>
</template>

<style scoped>
.motion-library {
    display: flex;
    flex-direction: column;
    gap: 8px;
    min-height: 0;
}

.motion-toolbar {
    display: flex;
    flex-direction: column;
    gap: 6px;
}

.compact-select {
    width: 100%;
    justify-content: space-between;
}

.compact-select :deep(select) {
    flex: 1;
    max-width: none;
}

.toolbar-actions {
    display: flex;
    align-items: center;
    gap: 6px;
}

.segment-switch {
    border: 1px solid var(--studio-line);
    border-radius: 6px;
    color: var(--ag-ink-muted);
    background: transparent;
    font: 500 12px var(--ag-font-sans);
    padding: 5px 8px;
    cursor: pointer;
    transition: background var(--ag-duration-fast) ease, color var(--ag-duration-fast) ease, border-color var(--ag-duration-fast) ease;
}

.segment-switch:hover,
.segment-switch[aria-pressed="true"] {
    border-color: var(--ag-accent);
    background: var(--ag-accent-soft);
    color: var(--ag-accent);
}

.motion-search-wrap {
    position: relative;
    display: flex;
    align-items: center;
}

.motion-search {
    width: 100%;
    box-sizing: border-box;
    padding: 6px 26px 6px 9px;
    border-radius: 7px;
    border: 1px solid var(--studio-line);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    font: 400 12px var(--ag-font-sans);
}

.search-clear {
    position: absolute;
    right: 4px;
    width: 20px;
    height: 20px;
    border: 0;
    border-radius: 5px;
    background: transparent;
    color: var(--ag-ink-muted);
    font-size: 14px;
    line-height: 1;
    cursor: pointer;
}

.search-clear:hover {
    background: var(--ag-bg-hover);
    color: var(--ag-ink-primary);
}

.motion-list-inner {
    display: flex;
    flex-direction: column;
    gap: 6px;
}

.group-heading {
    position: sticky;
    top: 0;
    z-index: 1;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 4px 6px;
    border-radius: 5px;
    background: var(--ag-bg-surface);
    border-bottom: 1px solid var(--studio-line);
    font: 700 10.5px var(--ag-font-sans);
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--ag-ink-muted);
}

.group-heading small {
    font: 600 10px var(--ag-font-mono);
}

.group-items {
    display: grid;
    gap: 3px;
}

.motion-row {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    padding: 6px 8px;
    border: 1px solid transparent;
    border-radius: 7px;
    background: transparent;
    color: var(--ag-ink-primary);
    font: 500 12px var(--ag-font-sans);
    text-align: left;
    cursor: pointer;
    transition: background var(--ag-duration-fast) ease, border-color var(--ag-duration-fast) ease;
}

.motion-row:hover:not(:disabled) {
    background: var(--ag-bg-hover);
}

.motion-row.active {
    border-color: var(--ag-border-accent);
    background: var(--ag-accent-soft);
    color: var(--ag-accent);
}

.row-indicator {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    flex-shrink: 0;
    background: var(--ag-border-strong);
}

.motion-row.active .row-indicator {
    background: var(--ag-accent);
}

.motion-row.playing .row-indicator {
    box-shadow: 0 0 0 3px var(--ag-accent-soft);
}

.row-label {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.no-match {
    margin: 12px 0;
    text-align: center;
    font-size: 12px;
    color: var(--ag-ink-muted);
}
</style>
