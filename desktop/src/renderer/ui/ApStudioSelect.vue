<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import ApStudioScroll from './ApStudioScroll.vue';

export interface StudioSelectOption {
    id: string;
    label: string;
    group?: string;
    disabled?: boolean;
}

const props = withDefaults(defineProps<{
    options: StudioSelectOption[];
    modelValue: string;
    label: string;
    placeholder?: string;
    disabled?: boolean;
    compact?: boolean;
}>(), {
    placeholder: '请选择',
    disabled: false,
    compact: false,
});

const emit = defineEmits<{
    'update:modelValue': [value: string];
    change: [value: string];
}>();

const open = ref(false);
const activeIndex = ref(-1);
const trigger = ref<HTMLButtonElement>();
const menu = ref<HTMLElement>();
const scrollRef = ref<InstanceType<typeof ApStudioScroll>>();
const menuStyle = ref<Record<string, string>>({});
const teleportTarget = ref<HTMLElement | string>('body');

const selectedOption = computed(() => props.options.find(item => item.id === props.modelValue));
const displayLabel = computed(() => selectedOption.value?.label ?? props.placeholder);

const groupedOptions = computed(() => {
    const groups: { name: string; items: (StudioSelectOption & { index: number })[] }[] = [];
    const lookup = new Map<string, { name: string; items: (StudioSelectOption & { index: number })[] }>();
    props.options.forEach((option, index) => {
        const name = option.group ?? '';
        let bucket = lookup.get(name);
        if (!bucket) {
            bucket = { name, items: [] };
            lookup.set(name, bucket);
            groups.push(bucket);
        }
        bucket.items.push({ ...option, index });
    });
    return groups;
});

function computePosition() {
    const el = trigger.value;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const viewportW = window.innerWidth;
    const viewportH = window.innerHeight;
    const gap = 5;
    const spaceBelow = viewportH - rect.bottom - gap - 10;
    const spaceAbove = rect.top - gap - 10;
    const preferredMaxH = Math.min(280, Math.max(120, Math.max(spaceBelow, spaceAbove)));
    const placeAbove = spaceBelow < 168 && spaceAbove > spaceBelow;
    const width = Math.max(rect.width, 148);
    const maxAllowedW = Math.min(310, viewportW - 16);
    const finalW = Math.min(width, maxAllowedW);
    const left = Math.max(8, Math.min(rect.left, viewportW - finalW - 8));

    if (placeAbove) {
        menuStyle.value = {
            position: 'fixed',
            left: `${Math.round(left)}px`,
            bottom: `${Math.round(viewportH - rect.top + gap)}px`,
            minWidth: `${Math.round(rect.width)}px`,
            maxWidth: `${Math.round(maxAllowedW)}px`,
            maxHeight: `${Math.round(Math.min(preferredMaxH, spaceAbove))}px`,
        };
    } else {
        menuStyle.value = {
            position: 'fixed',
            left: `${Math.round(left)}px`,
            top: `${Math.round(rect.bottom + gap)}px`,
            minWidth: `${Math.round(rect.width)}px`,
            maxWidth: `${Math.round(maxAllowedW)}px`,
            maxHeight: `${Math.round(Math.min(preferredMaxH, Math.max(120, spaceBelow)))}px`,
        };
    }
}

function findEnabledIndex(start: number, step: 1 | -1): number {
    const total = props.options.length;
    if (!total) return -1;
    let idx = start;
    for (let i = 0; i < total; i++) {
        idx = (idx + step + total) % total;
        if (!props.options[idx].disabled) return idx;
    }
    return -1;
}

async function openMenu() {
    if (props.disabled || !props.options.length) return;
    const hostDialog = trigger.value?.closest('dialog[open]') as HTMLElement | null;
    teleportTarget.value = hostDialog ?? 'body';
    computePosition();
    open.value = true;
    const currentIdx = props.options.findIndex(item => item.id === props.modelValue && !item.disabled);
    activeIndex.value = currentIdx >= 0 ? currentIdx : findEnabledIndex(-1, 1);
    await nextTick();
    scrollRef.value?.refresh();
    const activeEl = menu.value?.querySelector<HTMLElement>('[data-selected="true"]');
    activeEl?.scrollIntoView({ block: 'nearest' });
}

function closeMenu(focusTrigger = false) {
    if (!open.value) return;
    open.value = false;
    activeIndex.value = -1;
    if (focusTrigger) trigger.value?.focus();
}

function toggleMenu() {
    if (open.value) closeMenu();
    else void openMenu();
}

function selectValue(option: StudioSelectOption) {
    if (option.disabled) return;
    if (option.id !== props.modelValue) {
        emit('update:modelValue', option.id);
        emit('change', option.id);
    }
    closeMenu(true);
}

function onTriggerKeydown(event: KeyboardEvent) {
    if (props.disabled) return;
    if (!open.value) {
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp' || event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            void openMenu();
        }
        return;
    }
    switch (event.key) {
        case 'Escape':
            event.preventDefault();
            event.stopPropagation();
            closeMenu(true);
            break;
        case 'ArrowDown':
            event.preventDefault();
            activeIndex.value = findEnabledIndex(activeIndex.value, 1);
            break;
        case 'ArrowUp':
            event.preventDefault();
            activeIndex.value = findEnabledIndex(activeIndex.value < 0 ? 0 : activeIndex.value, -1);
            break;
        case 'Home':
            event.preventDefault();
            activeIndex.value = findEnabledIndex(-1, 1);
            break;
        case 'End':
            event.preventDefault();
            activeIndex.value = findEnabledIndex(0, -1);
            break;
        case 'Enter':
        case ' ':
            event.preventDefault();
            if (activeIndex.value >= 0 && props.options[activeIndex.value]) {
                selectValue(props.options[activeIndex.value]);
            }
            break;
        case 'Tab':
            closeMenu(false);
            break;
    }
}

function onDocumentPointerDown(event: PointerEvent) {
    if (!open.value) return;
    const target = event.target as Node | null;
    if (trigger.value?.contains(target) || menu.value?.contains(target)) return;
    closeMenu(false);
}

function onWindowReposition() {
    if (open.value) computePosition();
}

watch(() => props.disabled, value => {
    if (value) closeMenu(false);
});

onMounted(() => {
    window.addEventListener('pointerdown', onDocumentPointerDown, true);
    window.addEventListener('resize', onWindowReposition);
    window.addEventListener('scroll', onWindowReposition, true);
});

onBeforeUnmount(() => {
    window.removeEventListener('pointerdown', onDocumentPointerDown, true);
    window.removeEventListener('resize', onWindowReposition);
    window.removeEventListener('scroll', onWindowReposition, true);
});
</script>

<template>
    <div class="studio-select" :class="{ open, compact, disabled }">
        <button
            ref="trigger"
            type="button"
            class="studio-select__trigger"
            role="combobox"
            aria-haspopup="listbox"
            :aria-label="label"
            :aria-expanded="open"
            :data-value="modelValue"
            :disabled="disabled"
            :title="displayLabel"
            @click="toggleMenu"
            @keydown="onTriggerKeydown"
        >
            <span class="studio-select__value">{{ displayLabel }}</span>
            <svg class="studio-select__chevron" width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                <path d="M4 6.2 8 10.2 12 6.2" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
        </button>

        <Teleport :to="teleportTarget">
            <div
                v-if="open"
                ref="menu"
                class="studio-select__menu"
                :style="menuStyle"
                role="listbox"
                :aria-label="label"
                @pointerdown.stop
            >
                <ApStudioScroll ref="scrollRef" :max-height="menuStyle.maxHeight" content-class="studio-select__list">
                    <template v-for="group in groupedOptions" :key="group.name">
                        <div v-if="group.name" class="studio-select__group">{{ group.name }}</div>
                        <button
                            v-for="item in group.items"
                            :key="item.id"
                            type="button"
                            role="option"
                            class="studio-select__option"
                            :class="{
                                selected: item.id === modelValue,
                                highlighted: item.index === activeIndex,
                                disabled: item.disabled,
                            }"
                            :data-value="item.id"
                            :data-selected="item.id === modelValue ? 'true' : undefined"
                            :aria-selected="item.id === modelValue"
                            :disabled="item.disabled"
                            @mouseenter="activeIndex = item.index"
                            @click="selectValue(item)"
                        >
                            <span class="option-text">{{ item.label }}</span>
                            <svg
                                v-if="item.id === modelValue"
                                class="option-check"
                                width="13"
                                height="13"
                                viewBox="0 0 16 16"
                                fill="none"
                                aria-hidden="true"
                            >
                                <path d="M3.5 8.5 6.5 11.5 12.5 4.8" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
                            </svg>
                        </button>
                    </template>
                </ApStudioScroll>
            </div>
        </Teleport>
    </div>
</template>

<style scoped>
.studio-select {
    position: relative;
    display: inline-flex;
    min-width: 0;
    max-width: 100%;
}

.studio-select__trigger {
    display: inline-flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    width: 100%;
    min-width: 82px;
    max-width: 100%;
    height: 29px;
    padding: 0 9px 0 10px;
    border-radius: 7px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    font: 500 12px var(--ag-font-sans);
    text-align: left;
    cursor: pointer;
    transition: border-color var(--ag-duration-fast) ease, background var(--ag-duration-fast) ease, box-shadow var(--ag-duration-fast) ease;
}

.studio-select.compact .studio-select__trigger {
    height: 27px;
    padding: 0 8px 0 9px;
}

.studio-select__trigger:hover:not(:disabled) {
    border-color: var(--ag-border-strong);
    background: var(--ag-bg-surface);
}

.studio-select.open .studio-select__trigger,
.studio-select__trigger:focus-visible {
    outline: none;
    border-color: var(--ag-accent);
    box-shadow: 0 0 0 2px var(--ag-accent-soft);
}

.studio-select__trigger:disabled {
    opacity: 0.48;
    cursor: not-allowed;
}

.studio-select__value {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.studio-select__chevron {
    flex-shrink: 0;
    color: var(--ag-ink-muted);
    transition: transform 150ms ease, color 150ms ease;
}

.studio-select.open .studio-select__chevron {
    transform: rotate(180deg);
    color: var(--ag-accent);
}
</style>

<style>
.studio-select__menu {
    z-index: 260;
    border-radius: 10px;
    border: 1px solid var(--ag-border-strong);
    background: var(--ag-bg-glass);
    backdrop-filter: blur(18px);
    box-shadow: var(--ag-shadow-lg);
    color: var(--ag-ink-primary);
    overflow: hidden;
    animation: studio-menu-pop 120ms var(--ag-ease-snap);
}

@keyframes studio-menu-pop {
    from {
        opacity: 0;
        transform: translateY(-3px) scale(0.985);
    }
    to {
        opacity: 1;
        transform: translateY(0) scale(1);
    }
}

.studio-select__list {
    padding: 4px;
}

.studio-select__group {
    padding: 6px 8px 3px;
    font: 700 10px var(--ag-font-sans);
    letter-spacing: 0.07em;
    text-transform: uppercase;
    color: var(--ag-ink-muted);
    user-select: none;
}

.studio-select__group:not(:first-child) {
    margin-top: 3px;
    border-top: 1px solid var(--ag-border);
    padding-top: 7px;
}

.studio-select__option {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    width: 100%;
    padding: 6px 9px;
    border: 0;
    border-radius: 6px;
    background: transparent;
    color: var(--ag-ink-primary);
    font: 500 12px var(--ag-font-sans);
    text-align: left;
    cursor: pointer;
    transition: background 100ms ease, color 100ms ease;
}

.studio-select__option:hover:not(:disabled),
.studio-select__option.highlighted:not(:disabled) {
    background: var(--ag-bg-hover);
}

.studio-select__option.selected {
    background: var(--ag-accent-soft);
    color: var(--ag-accent);
    font-weight: 600;
}

.studio-select__option:disabled {
    opacity: 0.38;
    cursor: not-allowed;
}

.studio-select__option .option-text {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.studio-select__option .option-check {
    flex-shrink: 0;
    color: var(--ag-accent);
}
</style>
