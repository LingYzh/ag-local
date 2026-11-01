<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import { UApp, UButton, USelect } from '@lingyzh/ui'
import { ApBadge, ApGmWorkspace } from '../ui'
import type { GmHistoryEntry, GmSubmitPayload } from '../ui'

const emit = defineEmits<{
    back: []
}>()

const dark = ref(false)
const previewState = ref('ready')
const revisionState = ref('184')
const noticeState = ref('none')
const sendResult = ref('success')
const busy = ref(false)
const disposed = ref(false)
const history = ref<GmHistoryEntry[]>([
    {
        id: 'demo-history-1',
        kind: 'mail',
        title: '春日补给 · 2 项附件',
        createdAt: Date.now() - 18 * 60 * 1000,
        delivery: 'saved',
    },
    {
        id: 'demo-history-2',
        kind: 'message',
        title: '修正者消息 · 薇儿丹蒂',
        createdAt: Date.now() - 29 * 60 * 1000,
        delivery: 'saved',
    },
    {
        id: 'demo-history-3',
        kind: 'mail',
        title: '新手航行指南',
        createdAt: Date.now() - 62 * 60 * 1000,
        delivery: 'saved',
    },
])

const stateOptions = [
    { value: 'ready', label: '存档就绪' },
    { value: 'offline', label: '离线编辑' },
    { value: 'busy', label: '操作处理中' },
]
const revisionOptions = [
    { value: '184', label: 'Revision 184' },
    { value: 'unknown', label: '修订未知' },
]
const noticeOptions = [
    { value: 'none', label: '无提示' },
    { value: 'success', label: '成功提示' },
    { value: 'error', label: '错误提示' },
]
const resultOptions = [
    { value: 'success', label: '演示成功结果' },
    { value: 'failure', label: '演示失败结果' },
]

const demoCategories = [
    { category: 'currency', categoryName: '货币' },
    { category: 'material', categoryName: '养成材料' },
    { category: 'gift', categoryName: '礼物' },
]
// Deliberately exceeds the IPC catalog limit to exercise bounded UI rendering.
const items = Array.from({ length: 4096 }, (_, index) => ({
    id: String(20001 + index),
    name: index === 0 ? '相位稳定剂' : index === 1 ? '冷却剂' : '演示物品 ' + (index + 1),
    ...demoCategories[index % demoCategories.length],
}))
const characters = [
    { id: 'char-ver', name: '薇儿丹蒂' },
    { id: 'char-hodur', name: '霍德尔' },
    { id: 'char-skuld', name: '斯库尔德' },
]

const ready = computed(() => previewState.value === 'ready')
const revision = computed(() => revisionState.value === 'unknown' ? null : Number(revisionState.value))
const error = computed(() => {
    return noticeState.value === 'error' ? '示例错误：本次提交未完成。' : null
})
const success = computed(() => {
    return noticeState.value === 'success' ? '示例操作已完成；当前预览没有写入任何存档。' : null
})

let nextHistoryId = 4

function submitPreview(payload: GmSubmitPayload): void {
    if (busy.value || !ready.value) return

    busy.value = true
    const selectedResult = sendResult.value

    window.setTimeout(() => {
        if (disposed.value) return

        let title: string
        if (payload.kind === 'mail') {
            const attachmentCount = payload.attachments.length
            title = payload.title + (attachmentCount ? ' · ' + attachmentCount + ' 项附件' : '')
        } else {
            const character = characters.find((option) => option.id === payload.characterId)
            title = '修正者消息 · ' + (character?.name ?? '修正者')
        }

        noticeState.value = selectedResult === 'success' ? 'success' : 'error'
        if (selectedResult === 'success') {
            history.value = [
                {
                    id: 'demo-history-' + nextHistoryId,
                    kind: payload.kind,
                    title,
                    createdAt: Date.now(),
                    delivery: 'saved',
                },
                ...history.value,
            ]
            nextHistoryId += 1
        }
        busy.value = false
    }, 480)
}

function refreshPreview(): void {
    if (busy.value) return
    noticeState.value = 'success'
}

onUnmounted(() => {
    disposed.value = true
})
</script>

<template>
    <UApp class="gm-workspace-demo" :theme="dark ? 'dark' : 'light'">
        <header class="gm-workspace-demo__toolbar" aria-label="GM 工作台交互预览控制">
            <div class="gm-workspace-demo__notice">
                <ApBadge tone="accent">组件预览</ApBadge>
                <span>合成目录与记录 · 不连接服务或存档</span>
            </div>
            <div class="gm-workspace-demo__controls">
                <USelect
                    v-model="previewState"
                    class="gm-workspace-demo__state"
                    :items="stateOptions"
                    label="预览状态"
                    aria-label="切换预览状态"
                    density="compact"
                    hide-details
                    :disabled="busy"
                />
                <USelect
                    v-model="revisionState"
                    class="gm-workspace-demo__revision"
                    :items="revisionOptions"
                    label="存档修订"
                    aria-label="切换存档修订预览"
                    density="compact"
                    hide-details
                />
                <USelect
                    v-model="noticeState"
                    class="gm-workspace-demo__feedback"
                    :items="noticeOptions"
                    label="反馈提示"
                    aria-label="切换反馈提示"
                    density="compact"
                    hide-details
                />
                <USelect
                    v-model="sendResult"
                    class="gm-workspace-demo__result"
                    :items="resultOptions"
                    label="发送结果"
                    aria-label="切换发送结果预览"
                    density="compact"
                    hide-details
                    :disabled="busy"
                />
                <UButton
                    class="gm-workspace-demo__theme"
                    variant="outlined"
                    color="primary"
                    :aria-pressed="dark"
                    @click="dark = !dark"
                >
                    {{ dark ? '浅色' : '深色' }}
                </UButton>
                <UButton
                    class="gm-workspace-demo__back"
                    variant="text"
                    color="primary"
                    @click="emit('back')"
                >
                    返回组件参考
                </UButton>
            </div>
        </header>

        <ApGmWorkspace
            :ready="ready"
            :busy="busy || previewState === 'busy'"
            :revision="revision"
            :items="items"
            :characters="characters"
            :history="history"
            :error="error"
            :success="success"
            @submit="submitPreview"
            @refresh="refreshPreview"
        />
    </UApp>
</template>

<style scoped>
.gm-workspace-demo {
    display: flex;
    height: 100dvh;
    min-height: 0;
    flex-direction: column;
    overflow: hidden;
    background: var(--ap-color-page);
    color: var(--ap-color-text);
}

.gm-workspace-demo__toolbar {
    display: flex;
    min-width: 0;
    min-height: 66px;
    flex: 0 0 auto;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding: 8px 24px;
    border-bottom: 1px solid var(--ap-color-border);
    background: var(--ap-color-surface);
}

.gm-workspace-demo__notice,
.gm-workspace-demo__controls {
    display: flex;
    min-width: 0;
    align-items: center;
    gap: 10px;
}

.gm-workspace-demo__notice {
    color: var(--ap-color-muted);
    font-size: 0.72rem;
}

.gm-workspace-demo__controls {
    flex: 0 1 auto;
}

.gm-workspace-demo__state,
.gm-workspace-demo__revision,
.gm-workspace-demo__feedback,
.gm-workspace-demo__result {
    width: 145px;
    min-width: 120px;
}

.gm-workspace-demo__theme,
.gm-workspace-demo__back {
    flex: 0 0 auto;
}

.gm-workspace-demo :deep(.ap-gm-workspace) {
    min-height: 0;
    flex: 1 1 auto;
    height: auto;
}

@media (max-width: 920px) {
    .gm-workspace-demo__toolbar {
        align-items: flex-start;
        flex-direction: column;
        gap: 8px;
        padding: 9px 16px 11px;
    }

    .gm-workspace-demo__controls {
        width: 100%;
        flex-wrap: wrap;
        align-items: end;
        gap: 7px;
    }

    .gm-workspace-demo__state,
    .gm-workspace-demo__revision,
    .gm-workspace-demo__feedback,
    .gm-workspace-demo__result {
        width: auto;
        min-width: 130px;
        flex: 1 1 140px;
    }

    .gm-workspace-demo__theme,
    .gm-workspace-demo__back {
        min-height: 32px;
    }
}

@media (max-width: 480px) {
    .gm-workspace-demo__toolbar {
        gap: 8px;
        padding-inline: 12px;
    }

    .gm-workspace-demo__notice {
        gap: 7px;
        font-size: 0.65rem;
    }

    .gm-workspace-demo__controls {
        gap: 6px;
    }

    .gm-workspace-demo__state,
    .gm-workspace-demo__revision,
    .gm-workspace-demo__feedback,
    .gm-workspace-demo__result {
        min-width: calc(50% - 4px);
        flex-basis: calc(50% - 4px);
    }

    .gm-workspace-demo__back {
        margin-left: auto;
    }
}
</style>
