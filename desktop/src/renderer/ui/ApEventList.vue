<script setup lang="ts">
import ApBadge from './ApBadge.vue'
import ApEmptyState from './ApEmptyState.vue'
import type { ApBadgeTone } from './ApBadge.vue'

export type ApServiceEventLevel = 'info' | 'success' | 'warning' | 'error'

export interface ApServiceEvent {
    id: string
    time: string
    level: ApServiceEventLevel
    title: string
    detail?: string
}

interface Props {
    events: ApServiceEvent[]
    compact?: boolean
}

const props = withDefaults(defineProps<Props>(), {
    compact: false,
})

function tone(level: ApServiceEventLevel): ApBadgeTone {
    if (level === 'error') {
        return 'danger'
    }
    return level === 'info' ? 'neutral' : level
}

function levelLabel(level: ApServiceEventLevel) {
    const labels: Record<ApServiceEventLevel, string> = {
        info: '信息',
        success: '完成',
        warning: '注意',
        error: '错误',
    }
    return labels[level]
}
</script>

<template>
    <ol
        v-if="props.events.length"
        class="ap-event-list"
        :class="{ 'ap-event-list--compact': props.compact }"
        aria-label="运行事件"
    >
        <li
            v-for="event in props.events"
            :key="event.id"
            class="ap-event-list__item"
        >
            <span
                class="ap-event-list__marker"
                :class="`ap-event-list__marker--${event.level}`"
                aria-hidden="true"
            />
            <div class="ap-event-list__content">
                <div class="ap-event-list__heading">
                    <strong>{{ event.title }}</strong>
                    <time class="ag-mono">{{ event.time }}</time>
                </div>
                <p v-if="event.detail">{{ event.detail }}</p>
            </div>
            <ApBadge size="sm" :tone="tone(event.level)">{{ levelLabel(event.level) }}</ApBadge>
        </li>
    </ol>
    <ApEmptyState
        v-else
        title="暂无运行事件"
        description="服务尚未产生可显示的状态记录。"
        class="ap-event-list__empty"
    />
</template>

<style scoped>
.ap-event-list {
    display: grid;
    margin: 0;
    padding: 0;
    list-style: none;
}

.ap-event-list__item {
    display: grid;
    min-width: 0;
    grid-template-columns: 10px minmax(0, 1fr) auto;
    align-items: start;
    gap: var(--ag-space-3);
    padding: 12px 0;
    border-bottom: 1px solid var(--ag-border);
}

.ap-event-list__item:first-child {
    padding-top: 0;
}

.ap-event-list__item:last-child {
    padding-bottom: 0;
    border-bottom: 0;
}

.ap-event-list__marker {
    width: 8px;
    height: 8px;
    margin-top: 6px;
    border: 1.5px solid currentColor;
    border-radius: 50%;
    color: var(--ag-ink-muted);
}

.ap-event-list__marker--success {
    color: var(--ag-success);
    background: var(--ag-success);
}

.ap-event-list__marker--warning {
    color: var(--ag-warning);
}

.ap-event-list__marker--error {
    color: var(--ag-danger);
    background: var(--ag-danger);
}

.ap-event-list__heading {
    display: flex;
    min-width: 0;
    align-items: baseline;
    justify-content: space-between;
    gap: var(--ag-space-3);
}

.ap-event-list__heading strong {
    min-width: 0;
    font-size: var(--ag-text-sm);
    font-weight: 600;
    color: var(--ag-ink-primary);
    line-height: 1.45;
}

.ap-event-list__heading time {
    flex: 0 0 auto;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-event-list__content p {
    margin: 4px 0 0;
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
    line-height: 1.55;
    overflow-wrap: anywhere;
}

.ap-event-list--compact .ap-event-list__item {
    padding: 10px 0;
}

.ap-event-list__empty {
    padding-block: var(--ag-space-2);
}

@media (max-width: 520px) {
    .ap-event-list__item {
        grid-template-columns: 8px minmax(0, 1fr);
        gap: var(--ag-space-2);
    }

    .ap-event-list__heading {
        align-items: flex-start;
        flex-direction: column;
        gap: 2px;
    }
}
</style>
