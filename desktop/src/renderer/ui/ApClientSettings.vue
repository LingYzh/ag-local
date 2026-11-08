<script setup lang="ts">
import { computed } from 'vue'
import AgPathPlate from './AgPathPlate.vue'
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
        index="CLIENT // DIRECTORY"
        title="客户端设置"
        description="检查并保存客户端目录与版本信息。保存路径不会启动服务或游戏。"
    >
        <div class="ap-client-settings__content">
            <AgPathPlate
                label="当前已保存"
                :path="model.directory"
                empty-text="尚未保存客户端目录"
                :status="model.directory && model.versionLabel ? 'verified' : 'neutral'"
                :status-text="model.versionLabel || ''"
            />
            <p v-if="!model.versionLabel" class="ap-client-settings__subtle">当前版本信息暂不可读取。</p>

            <div v-if="hasPendingDirectory" class="ap-client-settings__pending" role="status" aria-live="polite">
                <AgPathPlate
                    label="待保存"
                    :path="model.pendingDirectory"
                    :status="model.pendingVersionLabel ? 'pending' : 'warning'"
                    :status-text="model.pendingVersionLabel || '版本信息暂不可读取'"
                />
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
            <p v-else-if="statusLabel" class="ap-client-settings__status ag-mono" role="status" aria-live="polite">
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
    gap: 14px;
}

.ap-client-settings__subtle,
.ap-client-settings__hint,
.ap-client-settings__status {
    margin: 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    line-height: 1.5;
}

.ap-client-settings__status {
    color: var(--ag-telemetry);
}

.ap-client-settings__pending {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: end;
    gap: 12px;
    padding: 12px;
    border: 1px solid color-mix(in srgb, var(--ag-telemetry) 42%, var(--ag-border));
    border-radius: var(--ag-radius-md);
    background: color-mix(in srgb, var(--ag-telemetry-soft) 50%, var(--ag-bg-surface));
}

.ap-client-settings__actions {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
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
