<script setup lang="ts">
import { computed, ref } from 'vue'
import BrandMark from '../design-system/BrandMark.vue'
import AgPathPlate from './AgPathPlate.vue'
import AgProgressTrack from './AgProgressTrack.vue'
import ApBadge from './ApBadge.vue'
import ApButton from './ApButton.vue'
import ApCharacterLauncher from './ApCharacterLauncher.vue'
import ApCard from './ApCard.vue'
import ApInput from './ApInput.vue'
import ApNotice from './ApNotice.vue'
import ApShell from './ApShell.vue'
import { saveNameError } from './save-name'

export type ApDeploymentSetupState = 'idle' | 'preparing' | 'confirming' | 'failed' | 'complete'

export interface ApDeploymentSetupSave {
    id: string
    name: string
    level: number | null
    lastUsedLabel: string
    nickname?: string | null
}

export interface ApDeploymentSetupProgress {
    percent: number | null
    detail?: string | null
    elapsedSeconds?: number
}

export interface ApDeploymentSetupModel {
    clientDirectory: string
    clientLabel: string | null
    dataDirectory: string
    saves: ApDeploymentSetupSave[]
    selectedSaveId: string | null
    isCreating: boolean
    newSaveName: string
    skipPrologue: boolean
    state: ApDeploymentSetupState
    stage?: string | null
    progress?: ApDeploymentSetupProgress
    errorText?: string | null
    errorActionLabel?: string | null
    retryLabel?: string | null
    pendingPreparation?: { name: string; skipPrologue: boolean } | null
}

interface Props {
    model: ApDeploymentSetupModel
    dark?: boolean
}

const props = defineProps<Props>()

const emit = defineEmits<{
    theme: [dark: boolean]
    'choose-client': []
    'choose-data': []
    'add-existing': []
    'select-save': [id: string]
    'new-save': []
    'name-update': [value: string]
    'skip-update': [value: boolean]
    submit: []
    retry: []
    back: []
}>()

const busy = computed(() => props.model.state === 'preparing' || props.model.state === 'confirming')
const actionDisabled = computed(() => busy.value || props.model.state === 'complete')
const choicesDisabled = computed(() => actionDisabled.value || !!props.model.pendingPreparation)
const nameError = computed(() => saveNameError(props.model.newSaveName))
const showProgress = computed(() => busy.value
    || (props.model.state === 'failed' && !!props.model.progress)
    || props.model.state === 'complete')

const progressStatus = computed<'active' | 'confirming' | 'failed' | 'complete'>(() => {
    if (props.model.state === 'complete') return 'complete'
    if (props.model.state === 'failed') return 'failed'
    if (props.model.state === 'confirming') return 'confirming'
    return 'active'
})

const progressStage = computed(() => props.model.stage?.trim() || (() => {
    switch (props.model.state) {
        case 'preparing':
            return '正在准备本地环境'
        case 'confirming':
            return '等待系统确认'
        case 'failed':
            return '配置准备已中断'
        case 'complete':
            return '配置已完成'
        default:
            return ''
    }
})())

const progressDetail = computed(() => props.model.progress?.detail?.trim() || (() => {
    switch (props.model.state) {
        case 'preparing':
            return '正在处理；详细进度暂不可用。'
        case 'confirming':
            return '请完成 Windows 系统确认，处理会继续。'
        case 'failed':
            return '处理已中断，可检查错误提示后重试。'
        case 'complete':
            return '配置已完成；游戏尚未启动，可在服务总览手动启动。'
        default:
            return ''
    }
})())

const selectedSave = computed(() => {
    return props.model.saves.find((save) => save.id === props.model.selectedSaveId) ?? null
})

const canUseSaveChoice = computed(() => {
    if (!props.model.isCreating) {
        return !!props.model.selectedSaveId
    }
    return !nameError.value
})

const canSubmit = computed(() => !!props.model.errorActionLabel
    || (props.model.state === 'failed' && !!props.model.retryLabel)
    || (!!props.model.clientDirectory && !!props.model.clientLabel && canUseSaveChoice.value))

const primaryLabel = computed(() => {
    if (props.model.state === 'preparing') return '正在准备配置…'
    if (props.model.state === 'confirming') return '等待系统确认…'
    if (props.model.state === 'failed') {
        return props.model.errorActionLabel || props.model.retryLabel || '重试准备'
    }
    if (props.model.pendingPreparation) return '继续上次准备'
    if (props.model.state === 'complete') return '配置已完成'
    return '完成配置'
})

function handlePrimaryAction() {
    if (busy.value || props.model.state === 'complete' || !canSubmit.value) {
        return
    }
    if (props.model.state === 'failed') {
        if (props.model.errorActionLabel) {
            emit('back')
        } else {
            emit('retry')
        }
        return
    }
    emit('submit')
}
</script>

<template>
    <ApShell class="ap-deployment-setup">
        <template #header>
            <div class="ap-deployment-setup__horizon">
                <div class="ap-deployment-setup__brand">
                    <BrandMark :active="busy || model.state === 'complete'" />
                    <div class="ap-deployment-setup__brand-copy">
                        <span class="ap-deployment-setup__wordmark">MASURCA REGULUS</span>
                        <span class="ag-mono ap-deployment-setup__brand-sub">LOCAL CALIBRATION // SETUP</span>
                    </div>
                </div>

                <ol class="ap-deployment-setup__steps ag-mono" aria-label="配置步骤">
                    <li :class="{ 'is-done': Boolean(model.clientLabel) }">01 · 游戏目录</li>
                    <li :class="{ 'is-done': canUseSaveChoice }">02 · 本地存档</li>
                    <li :class="{ 'is-done': model.state === 'complete' }">03 · 环境就绪</li>
                </ol>

                <ApBadge size="sm" :tone="model.state === 'complete' ? 'success' : model.state === 'failed' ? 'danger' : 'telemetry'" :pulse="busy">
                    首次配置
                </ApBadge>
                <ApButton
                    variant="secondary"
                    size="sm"
                    :aria-label="props.dark ? '切换到浅色主题' : '切换到深色主题'"
                    :aria-pressed="!!props.dark"
                    @click="emit('theme', !props.dark)"
                >
                    {{ props.dark ? '浅色' : '深色' }}
                </ApButton>
            </div>
        </template>

        <div class="ap-deployment-setup__main">
            <div class="ap-deployment-setup__content">
                <header class="ap-deployment-setup__page-heading">
                    <span class="ap-deployment-setup__eyebrow ag-mono">INITIAL CALIBRATION // 首次使用</span>
                    <h1>配置本机环境</h1>
                    <p>选择客户端环境，再添加一个已有存档或创建一个新存档。完成配置不会启动游戏。</p>
                    <ApCharacterLauncher size="sm" />
                </header>

                <ApNotice
                    v-if="model.state === 'preparing'"
                    tone="telemetry"
                    title="正在准备本地环境"
                    aria-live="polite"
                >
                    {{ model.stage || '正在检查所选目录和本地配置。' }}
                </ApNotice>
                <ApNotice
                    v-else-if="model.state === 'confirming'"
                    tone="warning"
                    title="等待 Windows 系统确认"
                    aria-live="polite"
                >
                    {{ model.stage || '仅首次需要本地证书确认时会出现系统弹窗，请核对弹窗内容后再确认。' }}
                </ApNotice>
                <ApNotice
                    v-else-if="model.state === 'failed'"
                    tone="danger"
                    title="配置未能完成"
                >
                    {{ model.errorText || '请检查所选目录后重试。' }}
                    <template v-if="!model.errorActionLabel" #action>
                        <ApButton variant="ghost" size="sm" :disabled="busy" @click="emit('retry')">
                            {{ model.retryLabel || '重试' }}
                        </ApButton>
                    </template>
                </ApNotice>
                <ApNotice
                    v-else-if="model.state === 'complete'"
                    tone="success"
                    title="配置已完成"
                >
                    客户端环境和一个存档已配置完成。游戏尚未启动，可在服务总览手动启动。
                    <template #action>
                        <ApButton variant="ghost" size="sm" @click="emit('back')">前往服务总览</ApButton>
                    </template>
                </ApNotice>

                <ApNotice v-if="model.pendingPreparation && !busy" tone="warning" title="保留了上次准备的存档">
                    {{ model.pendingPreparation.name }} · {{ model.pendingPreparation.skipPrologue ? '跳过序章' : '保留序章' }}。
                    运行文件已准备，继续会复用这些文件。请完成本次配置后再更改目录或创建其他存档。
                </ApNotice>

                <div class="ap-deployment-setup__steps-grid">
                    <ApCard
                        index="01"
                        title="01 · 客户端环境"
                        description="选择已安装的官服客户端文件夹。"
                        class="ap-deployment-setup__card"
                    >
                        <div class="ap-deployment-setup__directory-row">
                            <AgPathPlate
                                label="客户端目录"
                                :path="model.clientDirectory"
                                empty-text="尚未选择客户端目录"
                                :status="model.clientLabel ? 'verified' : model.clientDirectory ? 'warning' : 'neutral'"
                                :status-text="model.clientLabel ? '已识别' : ''"
                            />
                            <ApButton variant="secondary" :disabled="choicesDisabled" @click="emit('choose-client')">
                                {{ model.clientDirectory ? '更换目录' : '选择客户端目录' }}
                            </ApButton>
                        </div>

                        <ApNotice v-if="model.clientDirectory && !model.clientLabel && !busy" tone="warning" title="未识别为受支持的客户端">
                            请更换为已安装的官服游戏目录，并检查目录是否完整。
                        </ApNotice>

                        <div
                            v-if="model.clientLabel"
                            class="ap-deployment-setup__client-recognition"
                            role="status"
                        >
                            <ApBadge size="sm" tone="success">{{ model.clientLabel }}</ApBadge>
                        </div>
                    </ApCard>

                    <ApCard
                        index="02"
                        title="02 · 一个存档"
                        description="首次配置只添加一个已有存档，或创建一个新存档。"
                        class="ap-deployment-setup__card"
                    >
                        <div class="ap-deployment-setup__save-actions" role="group" aria-label="选择存档方式">
                            <ApButton
                                variant="secondary"
                                :class="{ 'ap-deployment-setup__choice--selected': !model.isCreating && !!model.selectedSaveId }"
                                :disabled="choicesDisabled"
                                @click="emit('add-existing')"
                            >
                                {{ selectedSave ? '更换已有存档' : '添加已有存档' }}
                            </ApButton>
                            <ApButton
                                variant="secondary"
                                :class="{ 'ap-deployment-setup__choice--selected': model.isCreating }"
                                :disabled="choicesDisabled"
                                @click="emit('new-save')"
                            >
                                新建存档
                            </ApButton>
                        </div>

                        <div v-if="!model.isCreating && selectedSave" class="ap-deployment-setup__selected-save" role="status">
                            <div class="ap-deployment-setup__selected-save-copy">
                                <strong>{{ selectedSave.name }}</strong>
                                <span class="ag-mono">
                                    {{ selectedSave.level === null ? '等级暂不可读取' : `等级 ${selectedSave.level}` }}
                                    <template v-if="selectedSave.nickname"> · {{ selectedSave.nickname }}</template>
                                    <template v-if="selectedSave.lastUsedLabel"> · {{ selectedSave.lastUsedLabel }}</template>
                                </span>
                            </div>
                            <ApBadge size="sm" tone="success">已选择</ApBadge>
                        </div>
                        <div v-else-if="!model.isCreating" class="ap-deployment-setup__empty-saves">
                            <strong>尚未添加已有存档</strong>
                            <p>添加一个本地存档，或选择新建存档。</p>
                        </div>

                        <div v-if="model.isCreating" class="ap-deployment-setup__new-save">
                            <div class="ap-deployment-setup__new-save-heading">
                                <h3>新建本地存档</h3>
                                <p>配置完成后可在服务总览手动启动。</p>
                            </div>
                            <div class="ap-deployment-setup__data-location">
                                <AgPathPlate
                                    label="新存档位置"
                                    :path="model.dataDirectory || '默认位置'"
                                />
                                <ApButton variant="ghost" size="sm" :disabled="choicesDisabled" @click="emit('choose-data')">
                                    更改位置
                                </ApButton>
                            </div>
                            <ApInput
                                :model-value="model.newSaveName"
                                label="存档名称"
                                placeholder="例如：本地存档 1"
                                :disabled="choicesDisabled"
                                :error="nameError"
                                @update:model-value="emit('name-update', $event)"
                            />
                            <label class="ap-deployment-setup__checkbox-row" :class="{ 'ap-deployment-setup__checkbox-row--disabled': choicesDisabled }">
                                <input
                                    type="checkbox"
                                    :checked="model.skipPrologue"
                                    :disabled="choicesDisabled"
                                    @change="emit('skip-update', ($event.target as HTMLInputElement).checked)"
                                />
                                <span class="ap-deployment-setup__checkbox-copy">
                                    <strong>跳过序章</strong>
                                    <span>按非新手模式开始，略过序章与强制教学，直接进入大厅。</span>
                                </span>
                            </label>
                        </div>
                    </ApCard>
                </div>
            </div>
        </div>

        <template #footer>
            <div class="ap-deployment-setup__footer-shell">
                <div v-if="showProgress" class="ap-deployment-setup__footer-progress">
                    <AgProgressTrack
                        :percent="model.state === 'complete' ? 100 : (model.progress?.percent ?? null)"
                        :stage="progressStage"
                        :detail="progressDetail"
                        :elapsed-seconds="model.progress?.elapsedSeconds ?? null"
                        :status="progressStatus"
                    />
                </div>
                <div class="ap-deployment-setup__footer-actions">
                    <span v-if="!model.errorActionLabel && !model.clientDirectory" class="ap-deployment-setup__footer-hint">
                        选择客户端目录后即可继续。
                    </span>
                    <span v-else-if="!model.errorActionLabel && !model.clientLabel" class="ap-deployment-setup__footer-hint">
                        客户端未能识别，请更换目录后继续。
                    </span>
                    <span v-else-if="!model.errorActionLabel && !canUseSaveChoice" class="ap-deployment-setup__footer-hint">
                        {{ model.isCreating ? '填写有效的存档名称后即可继续。' : '添加一个已有存档，或新建存档后继续。' }}
                    </span>
                    <span v-else-if="!model.errorActionLabel && busy" class="ap-deployment-setup__footer-hint" aria-live="polite">
                        {{ model.stage || '正在准备，请稍候。' }}
                    </span>
                    <div class="ap-deployment-setup__footer-cta">
                        <ApButton
                            :busy="busy"
                            :disabled="!canSubmit || model.state === 'complete'"
                            @click="handlePrimaryAction"
                        >
                            {{ primaryLabel }}
                        </ApButton>
                        <span v-if="model.state !== 'complete'" class="ap-deployment-setup__footer-note">
                            完成后可在服务总览手动启动
                        </span>
                    </div>
                </div>
            </div>
        </template>
    </ApShell>
</template>

<style scoped>
.ap-deployment-setup__horizon {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px 18px;
    max-width: var(--ag-content-max);
    margin: 0 auto;
    padding: 10px var(--ag-space-5);
}

.ap-deployment-setup__brand {
    display: flex;
    align-items: center;
    gap: 10px;
}

.ap-deployment-setup__brand-copy {
    display: grid;
    line-height: 1.1;
}

.ap-deployment-setup__wordmark {
    font-family: var(--ag-font-editorial);
    font-size: 1rem;
    font-weight: 700;
    letter-spacing: 0.06em;
}

.ap-deployment-setup__brand-sub {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.ap-deployment-setup__steps {
    display: flex;
    flex-wrap: wrap;
    gap: 8px 18px;
    margin: 0;
    padding: 0;
    list-style: none;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-deployment-setup__steps .is-done {
    color: var(--ag-success);
    font-weight: 600;
}

.ap-deployment-setup__main {
    max-width: var(--ag-content-max);
    margin: 0 auto;
    padding: var(--ag-space-5) var(--ag-space-5) var(--ag-space-7);
}

.ap-deployment-setup__content {
    display: grid;
    gap: var(--ag-space-4);
}

.ap-deployment-setup__page-heading {
    padding-bottom: var(--ag-space-4);
    border-bottom: 1px solid var(--ag-border);
}

.ap-deployment-setup__eyebrow {
    display: block;
    margin-bottom: 4px;
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.ap-deployment-setup__page-heading h1 {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: var(--ag-text-h1);
    font-weight: 600;
}

.ap-deployment-setup__page-heading p {
    margin: 6px 0 var(--ag-space-2);
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-sm);
}

.ap-deployment-setup__steps-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--ag-space-4);
    align-items: start;
}

.ap-deployment-setup__directory-row {
    display: grid;
    gap: 12px;
    margin-bottom: 12px;
}

.ap-deployment-setup__client-recognition {
    margin-top: 10px;
}

.ap-deployment-setup__save-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    margin-bottom: 14px;
}

.ap-deployment-setup__choice--selected {
    border-color: var(--ag-accent);
    background: var(--ag-accent-soft);
    color: var(--ag-accent);
}

.ap-deployment-setup__selected-save {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 12px 14px;
    border: 1px solid var(--ag-success);
    border-radius: var(--ag-radius-sm);
    background: color-mix(in srgb, var(--ag-success-soft) 50%, var(--ag-bg-elevated));
}

.ap-deployment-setup__selected-save-copy {
    display: grid;
    min-width: 0;
    gap: 4px;
}

.ap-deployment-setup__selected-save-copy strong {
    font-size: var(--ag-text-sm);
}

.ap-deployment-setup__selected-save-copy span {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.ap-deployment-setup__empty-saves {
    padding: 14px;
    border: 1px dashed var(--ag-border-strong);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-recessed);
}

.ap-deployment-setup__empty-saves strong {
    display: block;
    font-size: var(--ag-text-sm);
}

.ap-deployment-setup__empty-saves p {
    margin: 4px 0 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-deployment-setup__new-save {
    display: grid;
    gap: 14px;
    margin-top: 14px;
    padding: 16px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-recessed);
}

.ap-deployment-setup__new-save-heading h3 {
    margin: 0;
    font-size: var(--ag-text-h3);
}

.ap-deployment-setup__new-save-heading p {
    margin: 4px 0 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-deployment-setup__data-location {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: end;
    gap: 10px;
}

.ap-deployment-setup__checkbox-row {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    padding: 10px 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-surface);
    cursor: pointer;
}

.ap-deployment-setup__checkbox-row input {
    width: 16px;
    height: 16px;
    margin: 2px 0 0;
    accent-color: var(--ag-accent);
}

.ap-deployment-setup__checkbox-copy {
    display: grid;
    gap: 3px;
}

.ap-deployment-setup__checkbox-copy strong {
    font-size: var(--ag-text-sm);
}

.ap-deployment-setup__checkbox-copy span {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-deployment-setup__checkbox-row--disabled {
    opacity: 0.56;
    cursor: not-allowed;
}

.ap-deployment-setup__footer-shell {
    display: grid;
    gap: 12px;
    max-width: var(--ag-content-max);
    margin: 0 auto;
    padding: 14px var(--ag-space-5);
}

.ap-deployment-setup__footer-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
}

.ap-deployment-setup__footer-hint,
.ap-deployment-setup__footer-note {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-deployment-setup__footer-cta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
    margin-left: auto;
}

@media (max-width: 920px) {
    .ap-deployment-setup__steps-grid {
        grid-template-columns: minmax(0, 1fr);
    }
}

@media (max-width: 640px) {
    .ap-deployment-setup__horizon,
    .ap-deployment-setup__main,
    .ap-deployment-setup__footer-shell {
        padding-inline: var(--ag-space-4);
    }

    .ap-deployment-setup__steps {
        display: none;
    }

    .ap-deployment-setup__data-location {
        grid-template-columns: minmax(0, 1fr);
        align-items: start;
    }

    .ap-deployment-setup__footer-cta {
        width: 100%;
        margin-left: 0;
        justify-content: space-between;
    }
}
</style>
