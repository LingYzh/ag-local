<script setup lang="ts">
import { computed } from 'vue'
import ApButton from './ApButton.vue'
import ApCard from './ApCard.vue'
import ApNotice from './ApNotice.vue'

export type ApClientSettingsState = 'idle' | 'checking' | 'saving' | 'failed'

export interface ApClientSettingsModel {
    directory: string | null
    versionLabel: string | null
    state: ApClientSettingsState
    pendingDirectory?: string | null
    pendingVersionLabel?: string | null
    errorText?: string | null
    canEdit: boolean
    hint?: string | null
}

interface Props {
    model: ApClientSettingsModel
}

const props = defineProps<Props>()

const emit = defineEmits<{
    choose: []
    save: []
    cancel: []
}>()

const busy = computed(() => props.model.state === 'checking' || props.model.state === 'saving')
const hasPendingDirectory = computed(() => {
    return props.model.pendingDirectory !== undefined && props.model.pendingDirectory !== null
})
const saveDisabled = computed(() => busy.value || !props.model.canEdit || !hasPendingDirectory.value || !props.model.pendingVersionLabel)
const statusLabel = computed(() => {
    if (props.model.state === 'checking') {
        return '正在识别客户端目录'
    }
    if (props.model.state === 'saving') {
        return '正在保存客户端路径'
    }
    if (props.model.state === 'failed') {
        return '上次操作未完成'
    }
    return ''
})
</script>

<template>
    <ApCard
        class="ap-client-settings"
        title="客户端设置"
        description="检查并保存客户端目录与版本信息。保存路径不会启动服务或游戏。"
        variant="flat"
        border
        rounded="lg"
    >
        <div class="ap-client-settings__content">
            <div class="ap-client-settings__path-group">
                <div class="ap-client-settings__path-label">
                    <span>当前已保存</span>
                    <span v-if="model.versionLabel" class="ap-client-settings__version">{{ model.versionLabel }}</span>
                </div>
                <div
                    class="ap-client-settings__path"
                    :class="{ 'ap-client-settings__path--empty': !model.directory }"
                    :title="model.directory || '尚未保存客户端目录'"
                >
                    {{ model.directory || '尚未保存客户端目录' }}
                </div>
                <p v-if="!model.versionLabel" class="ap-client-settings__subtle">当前版本信息暂不可读取。</p>
            </div>

            <div v-if="hasPendingDirectory" class="ap-client-settings__pending" role="status" aria-live="polite">
                <div class="ap-client-settings__path-group">
                    <div class="ap-client-settings__path-label">
                        <span>待保存</span>
                        <span class="ap-client-settings__version">
                            {{ model.pendingVersionLabel || '版本信息暂不可读取' }}
                        </span>
                    </div>
                    <div class="ap-client-settings__path" :title="model.pendingDirectory || ''">
                        {{ model.pendingDirectory }}
                    </div>
                </div>
                <ApButton
                    variant="ghost"
                    :disabled="busy || !model.canEdit"
                    @click="emit('cancel')"
                >
                    撤销选择
                </ApButton>
            </div>

            <ApNotice
                v-if="model.state === 'failed' && model.errorText"
                class="ap-client-settings__notice"
                tone="danger"
                title="客户端设置未完成"
            >
                {{ model.errorText }}
            </ApNotice>
            <p v-else-if="statusLabel" class="ap-client-settings__status" role="status" aria-live="polite">
                {{ statusLabel }}
            </p>
            <p v-if="model.hint || !model.canEdit" class="ap-client-settings__hint">
                {{ model.hint || '运行时只读；停止服务与客户端后可编辑。' }}
            </p>
            <p v-else class="ap-client-settings__hint">
                选择目录后先检查识别结果，再单独保存客户端路径。
            </p>

            <div class="ap-client-settings__actions">
                <ApButton
                    variant="secondary"
                    :disabled="busy || !model.canEdit"
                    @click="emit('choose')"
                >
                    选择客户端目录
                </ApButton>
                <ApButton
                    :busy="model.state === 'saving'"
                    :disabled="saveDisabled"
                    @click="emit('save')"
                >
                    保存客户端路径
                </ApButton>
            </div>
        </div>
    </ApCard>
</template>

<style scoped>
.ap-client-settings__content {
    display: grid;
    gap: 15px;
}

.ap-client-settings__path-group {
    display: grid;
    min-width: 0;
    gap: 7px;
}

.ap-client-settings__path-label {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 6px 12px;
    color: var(--ap-color-text);
    font-size: 0.78rem;
    font-weight: 600;
}

.ap-client-settings__version {
    color: var(--ap-color-muted);
    font-size: 0.72rem;
    font-weight: 450;
}

.ap-client-settings__path {
    min-width: 0;
    overflow-wrap: anywhere;
    padding: 11px 13px;
    border: 1px solid var(--ap-color-border);
    border-radius: 8px;
    background: color-mix(in srgb, var(--ap-color-page) 62%, var(--ap-color-surface));
    color: var(--ap-color-text);
    font-family: var(--ap-console-font-mono);
    font-size: 0.78rem;
    line-height: 1.45;
    user-select: text;
}

.ap-client-settings__path--empty,
.ap-client-settings__subtle,
.ap-client-settings__hint,
.ap-client-settings__status {
    color: var(--ap-color-muted);
}

.ap-client-settings__subtle,
.ap-client-settings__hint,
.ap-client-settings__status {
    margin: 0;
    font-size: 0.73rem;
    line-height: 1.5;
}

.ap-client-settings__pending {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: end;
    gap: 12px;
    padding: 12px;
    border: 1px solid color-mix(in srgb, var(--ap-color-accent) 24%, var(--ap-color-border));
    border-radius: 9px;
    background: color-mix(in srgb, var(--ap-color-accent) 4%, var(--ap-color-surface));
}

.ap-client-settings__actions {
    display: flex;
    flex-wrap: wrap;
    gap: 9px;
}

.ap-client-settings__notice {
    margin: 0;
}

@media (max-width: 560px) {
    .ap-client-settings__pending {
        grid-template-columns: minmax(0, 1fr);
        align-items: start;
    }

    .ap-client-settings__pending > :deep(.ap-button) {
        justify-self: start;
    }

    .ap-client-settings__actions {
        display: grid;
        grid-template-columns: minmax(0, 1fr);
    }
}
</style>
