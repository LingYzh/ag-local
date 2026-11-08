<script setup lang="ts">
import { computed } from 'vue'
import { UProgressLinear } from '@lingyzh/ui'
import ApButton from './ApButton.vue'
import ApCard from './ApCard.vue'
import ApEmptyState from './ApEmptyState.vue'
import ApInput from './ApInput.vue'
import ApNotice from './ApNotice.vue'
import type { ApDeploymentSetupProgress } from './ApDeploymentSetup.vue'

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
const progressPercent = computed(() => {
    const percent = props.model.progress?.percent
    if (percent === null || percent === undefined || !Number.isFinite(percent)) {
        return null
    }
    return Math.round(Math.min(100, Math.max(0, percent)))
})
const progressPercentLabel = computed(() => {
    if (progressPercent.value !== null) {
        return progressPercent.value + '%'
    }
    return props.model.busy ? '处理中' : '进度未知'
})
const progressStage = computed(() => {
    return props.model.stage?.trim() || (props.model.busy ? '正在处理存档' : '上次操作中断')
})
const progressDetail = computed(() => {
    return props.model.progress?.detail?.trim() || '详细进度暂不可用。'
})
const elapsedLabel = computed(() => {
    const seconds = props.model.progress?.elapsedSeconds
    if (seconds === undefined || !Number.isFinite(seconds)) {
        return '已用时 —'
    }

    const total = Math.max(0, Math.floor(seconds))
    const hours = Math.floor(total / 3600)
    const minutes = Math.floor((total % 3600) / 60)
    const remainder = total % 60
    const formatted = hours > 0
        ? hours + ':' + String(minutes).padStart(2, '0') + ':' + String(remainder).padStart(2, '0')
        : String(minutes).padStart(2, '0') + ':' + String(remainder).padStart(2, '0')
    return '已用时 ' + formatted
})
const validNewSaveName = computed(() => {
    const name = props.model.newSaveName.trim()
    return [...name].length >= 1 && [...name].length <= 60
        && !/[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(name)
})
const createDisabled = computed(() => {
    return props.model.busy || !props.model.canEdit || !validNewSaveName.value
})
const dataDirectoryLabel = computed(() => props.model.dataDirectory || '默认位置')

function updateSkipPrologue(event: Event) {
    const target = event.target
    if (target instanceof HTMLInputElement) {
        emit('update:skipPrologue', target.checked)
    }
}

function handleActivate(save: ApSaveManagerSave) {
    if (props.model.busy || !props.model.canEdit || save.isActive) {
        return
    }
    emit('activate', save.id)
}
</script>

<template>
    <ApCard
        class="ap-save-manager"
        title="存档管理"
        description="管理本机存档。完成配置后，可在服务总览手动启动游戏。"
        variant="flat"
        border
        rounded="lg"
    >
        <div class="ap-save-manager__content">
            <ApNotice
                v-if="model.errorText"
                tone="danger"
                title="存档操作未完成"
                class="ap-save-manager__notice"
            >
                {{ model.errorText }}
            </ApNotice>

            <div v-if="progressVisible" class="ap-save-manager__progress" role="status" aria-live="polite">
                <div class="ap-save-manager__progress-heading">
                    <strong>{{ progressStage }}</strong>
                    <output>{{ progressPercentLabel }}</output>
                </div>
                <UProgressLinear
                    class="ap-save-manager__progress-bar"
                    :model-value="progressPercent ?? 0"
                    :indeterminate="model.busy && progressPercent === null"
                    label="存档操作进度"
                />
                <div class="ap-save-manager__progress-meta">
                    <span>{{ progressDetail }}</span>
                    <span>{{ elapsedLabel }}</span>
                </div>
            </div>

            <div class="ap-save-manager__toolbar" role="group" aria-label="存档管理操作">
                <ApButton
                    variant="secondary"
                    :disabled="model.busy || !model.canEdit"
                    @click="emit('add-existing')"
                >
                    添加已有存档
                </ApButton>
                <ApButton
                    variant="secondary"
                    :class="{ 'ap-save-manager__choice--selected': model.isCreating }"
                    :disabled="model.busy || !model.canEdit"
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
                    <span class="ap-save-manager__location-label">新存档位置</span>
                    <strong :title="dataDirectoryLabel">{{ dataDirectoryLabel }}</strong>
                    <span>仅用于之后创建的新存档；现有存档不会迁移。</span>
                </div>
                <ApButton
                    variant="ghost"
                    :disabled="model.busy || !model.canEdit"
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
                            <span v-if="save.isActive" class="ap-save-manager__active-tag">当前使用</span>
                        </div>
                        <div class="ap-save-manager__metadata">
                            <span>{{ save.level === null ? '等级暂不可读取' : 'Lv' + save.level }}</span>
                            <span v-if="save.nickname">昵称：{{ save.nickname }}</span>
                            <span>{{ save.updatedLabel || '更新时间暂不可读取' }}</span>
                        </div>
                    </div>
                    <ApButton
                        variant="secondary"
                        :disabled="model.busy || !model.canEdit || save.isActive"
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
                        创建存档
                    </ApButton>
                </div>
                <ApInput
                    :model-value="model.newSaveName"
                    label="存档名称"
                    placeholder="例如：新的本地存档"
                    :disabled="model.busy || !model.canEdit"
                    @update:model-value="emit('update:newSaveName', $event)"
                />
                <label
                    class="ap-save-manager__checkbox-row"
                    :class="{ 'ap-save-manager__checkbox-row--disabled': model.busy || !model.canEdit }"
                >
                    <input
                        type="checkbox"
                        :checked="model.skipPrologue"
                        :disabled="model.busy || !model.canEdit"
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

            <p v-if="!model.canEdit" class="ap-save-manager__readonly">
                运行时只读；停止服务与客户端后可编辑存档。
            </p>
        </div>
    </ApCard>
</template>

<style scoped>
.ap-save-manager__content {
    display: grid;
    gap: 15px;
}

.ap-save-manager__notice {
    margin: 0;
}

.ap-save-manager__progress {
    position: sticky;
    top: 0;
    z-index: 2;
    display: grid;
    gap: 8px;
    padding: 12px;
    border: 1px solid var(--ap-color-border);
    border-radius: 9px;
    background: var(--ap-color-surface);
    box-shadow: 0 5px 12px color-mix(in srgb, var(--ap-color-text) 7%, transparent);
}

.ap-save-manager__progress-heading,
.ap-save-manager__progress-meta {
    display: flex;
    min-width: 0;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
}

.ap-save-manager__progress-heading strong {
    overflow: hidden;
    color: var(--ap-color-text);
    font-size: 0.76rem;
    font-weight: 650;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.ap-save-manager__progress-heading output {
    flex: 0 0 auto;
    color: var(--ap-color-accent);
    font-family: var(--ap-console-font-mono);
    font-size: 0.72rem;
    font-weight: 600;
}

.ap-save-manager__progress-bar {
    height: 5px;
    border-radius: 999px;
    background: color-mix(in srgb, var(--ap-color-text) 10%, transparent);
    color: var(--ap-color-accent);
}

.ap-save-manager__progress-meta {
    color: var(--ap-color-muted);
    font-size: 0.69rem;
    line-height: 1.4;
}

.ap-save-manager__progress-meta span:first-child {
    min-width: 0;
}

.ap-save-manager__progress-meta span:last-child {
    flex: 0 0 auto;
    font-family: var(--ap-console-font-mono);
}

.ap-save-manager__toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
}

.ap-save-manager__toolbar > :deep(.ap-save-manager__choice--selected) {
    border-color: var(--ap-color-accent);
    background: color-mix(in srgb, var(--ap-color-accent) 5%, var(--ap-color-surface));
    box-shadow: 0 0 0 1px color-mix(in srgb, var(--ap-color-accent) 14%, transparent);
}

.ap-save-manager__location {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    gap: 12px;
    padding: 12px 14px;
    border: 1px solid var(--ap-color-border);
    border-radius: 9px;
    background: color-mix(in srgb, var(--ap-color-page) 44%, var(--ap-color-surface));
}

.ap-save-manager__location-copy {
    display: grid;
    min-width: 0;
    gap: 4px;
}

.ap-save-manager__location-label {
    color: var(--ap-color-text);
    font-size: 0.76rem;
    font-weight: 650;
}

.ap-save-manager__location-copy strong {
    overflow: hidden;
    color: var(--ap-color-muted);
    font-family: var(--ap-console-font-mono);
    font-size: 0.73rem;
    font-weight: 500;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.ap-save-manager__location-copy > span:last-child {
    color: var(--ap-color-muted);
    font-size: 0.68rem;
    line-height: 1.4;
}

.ap-save-manager__create-form {
    display: grid;
    gap: 13px;
    padding: 15px;
    border: 1px solid color-mix(in srgb, var(--ap-color-accent) 25%, var(--ap-color-border));
    border-radius: 10px;
    background: color-mix(in srgb, var(--ap-color-accent) 3%, var(--ap-color-surface));
}

.ap-save-manager__create-heading {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
}

.ap-save-manager__create-heading h3 {
    margin: 0;
    color: var(--ap-color-text);
    font-size: 0.86rem;
    font-weight: 650;
}

.ap-save-manager__create-heading p {
    margin: 4px 0 0;
    color: var(--ap-color-muted);
    font-size: 0.72rem;
    line-height: 1.45;
}

.ap-save-manager__checkbox-row {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    cursor: pointer;
}

.ap-save-manager__checkbox-row > input {
    width: 16px;
    height: 16px;
    flex: 0 0 auto;
    margin: 3px 0 0;
    accent-color: var(--ap-color-accent);
}

.ap-save-manager__checkbox-row > span {
    display: grid;
    gap: 3px;
}

.ap-save-manager__checkbox-row strong {
    color: var(--ap-color-text);
    font-size: 0.79rem;
    font-weight: 600;
}

.ap-save-manager__checkbox-row small,
.ap-save-manager__form-hint,
.ap-save-manager__readonly {
    color: var(--ap-color-muted);
    font-size: 0.7rem;
    line-height: 1.45;
}

.ap-save-manager__checkbox-row--disabled {
    cursor: default;
    opacity: 0.62;
}

.ap-save-manager__form-hint,
.ap-save-manager__readonly {
    margin: 0;
}

.ap-save-manager__list {
    display: grid;
    gap: 9px;
    margin: 0;
    padding: 0;
    list-style: none;
}

.ap-save-manager__item {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    gap: 15px;
    padding: 13px 14px;
    border: 1px solid var(--ap-color-border);
    border-radius: 9px;
    background: var(--ap-color-surface);
}

.ap-save-manager__item--active {
    border-color: color-mix(in srgb, var(--ap-color-success) 38%, var(--ap-color-border));
    background: color-mix(in srgb, var(--ap-color-success) 4%, var(--ap-color-surface));
}

.ap-save-manager__item-copy {
    display: grid;
    min-width: 0;
    gap: 7px;
}

.ap-save-manager__item-heading {
    display: flex;
    min-width: 0;
    align-items: center;
    flex-wrap: wrap;
    gap: 7px 10px;
}

.ap-save-manager__item-heading strong {
    overflow: hidden;
    color: var(--ap-color-text);
    font-size: 0.86rem;
    font-weight: 650;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.ap-save-manager__active-tag {
    padding: 3px 7px;
    border-radius: 999px;
    background: color-mix(in srgb, var(--ap-color-success) 12%, var(--ap-color-surface));
    color: var(--ap-color-success);
    font-size: 0.65rem;
    font-weight: 650;
    white-space: nowrap;
}

.ap-save-manager__metadata {
    display: flex;
    flex-wrap: wrap;
    gap: 5px 12px;
    color: var(--ap-color-muted);
    font-size: 0.71rem;
    line-height: 1.4;
}

.ap-save-manager__empty {
    padding: 8px 0;
}

@media (max-width: 620px) {
    .ap-save-manager__location,
    .ap-save-manager__item {
        grid-template-columns: minmax(0, 1fr);
        align-items: start;
    }

    .ap-save-manager__location > :deep(.ap-button),
    .ap-save-manager__item > :deep(.ap-button) {
        justify-self: start;
    }

    .ap-save-manager__create-heading {
        align-items: flex-start;
        flex-direction: column;
    }

    .ap-save-manager__progress-meta {
        align-items: flex-start;
        flex-direction: column;
        gap: 3px;
    }
}
</style>
