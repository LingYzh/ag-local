<script setup lang="ts">
import { computed } from 'vue'
import AgPathPlate from './AgPathPlate.vue'
import AgProgressTrack from './AgProgressTrack.vue'
import ApBadge from './ApBadge.vue'
import ApButton from './ApButton.vue'
import ApCard from './ApCard.vue'
import ApEmptyState from './ApEmptyState.vue'
import ApInput from './ApInput.vue'
import ApNotice from './ApNotice.vue'
import type { ApDeploymentSetupProgress } from './ApDeploymentSetup.vue'
import { saveNameError } from './save-name'

export interface ApSaveManagerSave {
    id: string
    name: string
    level: number | null
    nickname?: string | null
    updatedLabel?: string | null
    isActive: boolean
}

export interface ApSaveManagerModel {
    saves: ApSaveManagerSave[]
    isCreating: boolean
    newSaveName: string
    skipPrologue: boolean
    dataDirectory: string | null
    busy: boolean
    canEdit: boolean
    progress?: ApDeploymentSetupProgress
    stage?: string | null
    errorText?: string | null
    hint?: string | null
    loading?: boolean
    pendingPreparation?: { name: string; skipPrologue: boolean } | null
}

interface Props {
    model: ApSaveManagerModel
}

const props = defineProps<Props>()

const emit = defineEmits<{
    'create-toggle': []
    'update:newSaveName': [value: string]
    'update:skipPrologue': [value: boolean]
    'add-existing': []
    create: []
    activate: [id: string]
    refresh: []
    'choose-data': []
}>()

const progressVisible = computed(() => props.model.busy
    || (Boolean(props.model.errorText) && props.model.progress !== undefined))
const progressStatus = computed<'active' | 'failed' | 'complete'>(() => {
    if (props.model.errorText) return 'failed'
    if (props.model.busy) return 'active'
    return 'complete'
})
const progressStage = computed(() => {
    return props.model.stage?.trim() || (props.model.busy ? '正在处理存档' : '上次操作中断')
})
const progressDetail = computed(() => {
    return props.model.progress?.detail?.trim() || '详细进度暂不可用。'
})
const nameError = computed(() => saveNameError(props.model.newSaveName))
const validNewSaveName = computed(() => !nameError.value)
const createDisabled = computed(() => {
    return props.model.busy || !props.model.canEdit || !validNewSaveName.value
})
const choiceDisabled = computed(() => props.model.busy || !props.model.canEdit || !!props.model.pendingPreparation)
const dataDirectoryLabel = computed(() => props.model.dataDirectory || '默认位置')

function updateSkipPrologue(event: Event) {
    const target = event.target
    if (target instanceof HTMLInputElement) {
        emit('update:skipPrologue', target.checked)
    }
}

function handleActivate(save: ApSaveManagerSave) {
    if (choiceDisabled.value || save.isActive) {
        return
    }
    emit('activate', save.id)
}
</script>

<template>
    <ApCard
        class="ap-save-manager"
        index="ARCHIVE // SAVES"
        title="存档管理"
        description="管理本机存档。完成配置后，可在服务总览手动启动游戏。"
    >
        <div class="ap-save-manager__content">
            <p v-if="model.loading" class="ap-save-manager__loading ag-mono" role="status">正在更新存档列表…</p>

            <ApNotice v-if="model.pendingPreparation" tone="warning" title="上次创建尚未完成">
                已保留“{{ model.pendingPreparation.name }}”的运行文件与选项。点击“继续创建存档”完成配置后即可更改其他选项。
            </ApNotice>
            <ApNotice
                v-if="model.errorText"
                tone="danger"
                title="存档操作未完成"
                class="ap-save-manager__notice"
            >
                {{ model.errorText }}
            </ApNotice>

            <div v-if="progressVisible" class="ap-save-manager__progress">
                <AgProgressTrack
                    :percent="model.progress?.percent ?? null"
                    :stage="progressStage"
                    :detail="progressDetail"
                    :elapsed-seconds="model.progress?.elapsedSeconds ?? null"
                    :status="progressStatus"
                />
            </div>

            <div class="ap-save-manager__toolbar" role="group" aria-label="存档管理操作">
                <ApButton
                    variant="secondary"
                    :disabled="choiceDisabled"
                    @click="emit('add-existing')"
                >
                    添加已有存档
                </ApButton>
                <ApButton
                    variant="secondary"
                    :class="{ 'ap-save-manager__choice--selected': model.isCreating }"
                    :disabled="choiceDisabled"
                    @click="emit('create-toggle')"
                >
                    {{ model.isCreating ? '收起新建表单' : '新建存档' }}
                </ApButton>
                <ApButton
                    variant="ghost"
                    :disabled="model.busy"
                    @click="emit('refresh')"
                >
                    刷新列表
                </ApButton>
            </div>

            <div class="ap-save-manager__location">
                <div class="ap-save-manager__location-copy">
                    <AgPathPlate
                        label="新存档位置"
                        :path="dataDirectoryLabel"
                    />
                    <span class="ap-save-manager__location-hint">仅用于之后创建的新存档；现有存档不会迁移。</span>
                </div>
                <ApButton
                    variant="ghost"
                    :disabled="choiceDisabled"
                    @click="emit('choose-data')"
                >
                    更改位置
                </ApButton>
            </div>

            <ul v-if="model.saves.length" class="ap-save-manager__list" aria-label="本地存档列表">
                <li
                    v-for="save in model.saves"
                    :key="save.id"
                    class="ap-save-manager__item"
                    :class="{ 'ap-save-manager__item--active': save.isActive }"
                >
                    <div class="ap-save-manager__item-copy">
                        <div class="ap-save-manager__item-heading">
                            <strong>{{ save.name }}</strong>
                            <ApBadge v-if="save.isActive" size="sm" tone="success">当前使用</ApBadge>
                        </div>
                        <div class="ap-save-manager__metadata ag-mono">
                            <span>{{ save.level === null ? '等级暂不可读取' : 'Lv' + save.level }}</span>
                            <span v-if="save.nickname">昵称：{{ save.nickname }}</span>
                            <span>{{ save.updatedLabel || '更新时间暂不可读取' }}</span>
                        </div>
                    </div>
                    <ApButton
                        :variant="save.isActive ? 'ghost' : 'secondary'"
                        size="sm"
                        :disabled="choiceDisabled || save.isActive"
                        @click="handleActivate(save)"
                    >
                        {{ save.isActive ? '正在使用' : '使用此存档' }}
                    </ApButton>
                </li>
            </ul>
            <ApEmptyState
                v-else
                title="还没有本地存档"
                description="添加一个已有存档，或创建一个新的本地存档。"
                class="ap-save-manager__empty"
            />

            <div v-if="model.isCreating" class="ap-save-manager__create-form">
                <div class="ap-save-manager__create-heading">
                    <div>
                        <h3>创建本地存档</h3>
                        <p>创建后可在服务总览手动启动此存档。</p>
                    </div>
                    <ApButton
                        :busy="model.busy"
                        :disabled="createDisabled"
                        @click="emit('create')"
                    >
                        {{ model.pendingPreparation ? '继续创建存档' : '创建存档' }}
                    </ApButton>
                </div>
                <ApInput
                    :model-value="model.newSaveName"
                    label="存档名称"
                    placeholder="例如：新的本地存档"
                    :error="nameError"
                    :disabled="choiceDisabled"
                    @update:model-value="emit('update:newSaveName', $event)"
                />
                <label
                    class="ap-save-manager__checkbox-row"
                    :class="{ 'ap-save-manager__checkbox-row--disabled': choiceDisabled }"
                >
                    <input
                        type="checkbox"
                        :checked="model.skipPrologue"
                        :disabled="choiceDisabled"
                        @change="updateSkipPrologue"
                    />
                    <span>
                        <strong>跳过序章</strong>
                        <small>按非新手模式开始，略过序章与强制教学。</small>
                    </span>
                </label>
                <p v-if="!validNewSaveName" class="ap-save-manager__form-hint">
                    输入 1 到 60 个有效字符后即可创建。
                </p>
            </div>

            <p v-if="model.hint || !model.canEdit" class="ap-save-manager__readonly">
                {{ model.hint || '运行时只读；停止服务与客户端后可编辑存档。' }}
            </p>
        </div>
    </ApCard>
</template>

<style scoped>
.ap-save-manager__content {
    display: grid;
    gap: 15px;
}

.ap-save-manager__loading {
    margin: 0;
    color: var(--ag-telemetry);
    font-size: var(--ag-text-xs);
}

.ap-save-manager__notice {
    margin: 0;
}

.ap-save-manager__progress {
    position: sticky;
    top: 72px;
    z-index: 4;
}

.ap-save-manager__toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
}

.ap-save-manager__choice--selected {
    border-color: var(--ag-accent);
    background: var(--ag-accent-soft);
    color: var(--ag-accent);
}

.ap-save-manager__location {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: end;
    gap: 12px;
    padding: 12px 14px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-recessed);
}

.ap-save-manager__location-copy {
    display: grid;
    min-width: 0;
    gap: 6px;
}

.ap-save-manager__location-hint {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-save-manager__list {
    display: grid;
    gap: 8px;
    margin: 0;
    padding: 0;
    list-style: none;
}

.ap-save-manager__item {
    display: flex;
    flex-wrap: wrap;
    min-width: 0;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 12px 14px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-elevated);
}

.ap-save-manager__item--active {
    border-color: var(--ag-accent);
    border-left: 3px solid var(--ag-accent);
    background: color-mix(in srgb, var(--ag-accent-soft) 36%, var(--ag-bg-elevated));
}

.ap-save-manager__item-copy {
    display: grid;
    min-width: 0;
    flex: 1 1 220px;
    gap: 5px;
}

.ap-save-manager__item-heading {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
}

.ap-save-manager__item-heading strong {
    font-size: var(--ag-text-sm);
    color: var(--ag-ink-primary);
    overflow-wrap: anywhere;
}

.ap-save-manager__metadata {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 14px;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.ap-save-manager__create-form {
    display: grid;
    gap: 14px;
    padding: 16px;
    border: 1px solid var(--ag-border-strong);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-recessed);
}

.ap-save-manager__create-heading {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    justify-content: space-between;
    gap: 12px;
}

.ap-save-manager__create-heading h3 {
    margin: 0;
    font-size: var(--ag-text-h3);
    font-weight: 650;
}

.ap-save-manager__create-heading p {
    margin: 4px 0 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-save-manager__checkbox-row {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    padding: 10px 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-surface);
    cursor: pointer;
}

.ap-save-manager__checkbox-row input {
    width: 16px;
    height: 16px;
    margin: 2px 0 0;
    accent-color: var(--ag-accent);
}

.ap-save-manager__checkbox-row span {
    display: grid;
    gap: 3px;
}

.ap-save-manager__checkbox-row strong {
    font-size: var(--ag-text-sm);
    color: var(--ag-ink-primary);
}

.ap-save-manager__checkbox-row small {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-save-manager__checkbox-row--disabled {
    opacity: 0.56;
    cursor: not-allowed;
}

.ap-save-manager__form-hint,
.ap-save-manager__readonly {
    margin: 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    line-height: 1.5;
}

@media (max-width: 560px) {
    .ap-save-manager__location {
        grid-template-columns: minmax(0, 1fr);
        align-items: start;
    }

    .ap-save-manager__location > :deep(.ap-button) {
        justify-self: start;
    }
}
</style>
