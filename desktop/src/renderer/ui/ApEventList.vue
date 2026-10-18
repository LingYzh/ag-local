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
                    <time>{{ event.time }}</time>
                </div>
                <p v-if="event.detail">{{ event.detail }}</p>
            </div>
            <ApBadge :tone="tone(event.level)">{{ levelLabel(event.level) }}</ApBadge>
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
    gap: var(--ap-space-3);
    padding: var(--ap-space-4) 0;
    border-bottom: 1px solid var(--ap-color-border);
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
    margin-top: 7px;
    border: 1px solid currentColor;
    border-radius: 50%;
    color: var(--ap-color-muted);
}

.ap-event-list__marker--success {
    color: var(--ap-color-success);
}

.ap-event-list__marker--warning {
    color: var(--ap-color-warning);
}

.ap-event-list__marker--error {
    color: var(--ap-color-danger);
}

.ap-event-list__heading {
    display: flex;
    min-width: 0;
    align-items: baseline;
    justify-content: space-between;
    gap: var(--ap-space-3);
}

.ap-event-list__heading strong {
    min-width: 0;
    font-size: 0.94rem;
    font-weight: 600;
    line-height: 1.45;
}

.ap-event-list__heading time {
    flex: 0 0 auto;
    color: var(--ap-color-muted);
    font-family: var(--ap-console-font-mono);
    font-size: 0.75rem;
}

.ap-event-list__content p {
    display: -webkit-box;
    overflow: hidden;
    margin: var(--ap-space-1) 0 0;
    color: var(--ap-color-muted);
    font-size: 0.86rem;
    line-height: 1.5;
    overflow-wrap: anywhere;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
}

.ap-event-list--compact .ap-event-list__item {
    padding: var(--ap-space-3) 0;
}

.ap-event-list--compact .ap-event-list__heading strong {
    font-size: 0.88rem;
}

.ap-event-list__empty {
    padding-block: var(--ap-space-2);
}

@media (max-width: 520px) {
    .ap-event-list__item {
        grid-template-columns: 8px minmax(0, 1fr);
        gap: var(--ap-space-2);
    }

    .ap-event-list__item > :last-child {
        display: none;
    }

    .ap-event-list__heading {
        align-items: flex-start;
        flex-direction: column;
        gap: var(--ap-space-1);
    }
}
</style>
