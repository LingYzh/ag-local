<script setup lang="ts">
import { computed } from 'vue'
import { UProgressLinear, UScrollArea } from '@lingyzh/ui'
import ApButton from './ApButton.vue'
import ApCard from './ApCard.vue'
import ApInput from './ApInput.vue'
import ApNotice from './ApNotice.vue'
import ApShell from './ApShell.vue'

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
}

interface Props {
    model: ApDeploymentSetupModel
}

const props = defineProps<Props>()

const emit = defineEmits<{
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
const showProgress = computed(() => busy.value
    || (props.model.state === 'failed' && !!props.model.progress)
    || props.model.state === 'complete')
const progressPercent = computed(() => {
    if (props.model.state === 'complete') {
        return 100
    }

    const percent = props.model.progress?.percent
    if (percent === null || percent === undefined || !Number.isFinite(percent)) {
        return null
    }

    return Math.round(Math.min(100, Math.max(0, percent)))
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
const progressPercentLabel = computed(() => {
    if (progressPercent.value !== null) {
        return `${progressPercent.value}%`
    }

    return busy.value ? '处理中' : '进度未知'
})
const elapsedSeconds = computed(() => {
    const seconds = props.model.progress?.elapsedSeconds
    return seconds !== undefined && Number.isFinite(seconds) ? Math.max(0, Math.floor(seconds)) : null
})
const elapsedLabel = computed(() => {
    if (elapsedSeconds.value === null) {
        return '已用时 —'
    }

    const hours = Math.floor(elapsedSeconds.value / 3600)
    const minutes = Math.floor((elapsedSeconds.value % 3600) / 60)
    const seconds = elapsedSeconds.value % 60
    const formatted = hours > 0
        ? `${hours}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
        : `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
    return `已用时 ${formatted}`
})
const selectedSave = computed(() => {
    return props.model.saves.find((save) => save.id === props.model.selectedSaveId) ?? null
})
const canUseSaveChoice = computed(() => {
    if (!props.model.isCreating) {
        return !!props.model.selectedSaveId
    }
    const name = props.model.newSaveName.trim()
    return [...name].length >= 1 && [...name].length <= 60
        && !/[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(name)
})
const canSubmit = computed(() => !!props.model.errorActionLabel
    || (!!props.model.clientDirectory && !!props.model.clientLabel && canUseSaveChoice.value))
const primaryLabel = computed(() => {
    if (props.model.state === 'preparing') {
        return '正在准备配置…'
    }

    if (props.model.state === 'confirming') {
        return '等待系统确认…'
    }

    if (props.model.state === 'failed') {
        return props.model.errorActionLabel || '重试准备'
    }

    if (props.model.state === 'complete') {
        return '配置已完成'
    }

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
        <template #sidebar>
            <div class="ap-deployment-setup__brand">
                <div class="ap-deployment-setup__brand-mark" aria-hidden="true">MR</div>
                <div>
                    <div class="ap-deployment-setup__brand-name">Masurca Regulus</div>
                    <div class="ap-deployment-setup__brand-caption">本地游戏环境</div>
                </div>
            </div>

            <div class="ap-deployment-setup__sidebar-content">
                <span class="ap-deployment-setup__eyebrow">首次设置</span>
                <h2>配置本机环境</h2>
                <p>选择客户端目录，并添加一个已有存档或创建一个新存档。</p>

                <ol class="ap-deployment-setup__steps" aria-label="配置步骤">
                    <li>
                        <span class="ap-deployment-setup__step-number">1</span>
                        <span>游戏目录</span>
                    </li>
                    <li>
                        <span class="ap-deployment-setup__step-number">2</span>
                        <span>本地存档</span>
                    </li>
                </ol>

                <p class="ap-deployment-setup__sidebar-note">配置完成后，可在服务总览手动启动游戏。</p>
            </div>
        </template>

        <template #header>
            <div class="ap-deployment-setup__header-inner">
                        <span class="ap-deployment-setup__header-label">首次配置</span>
            </div>
        </template>

        <UScrollArea
            class="ap-deployment-setup__scroll"
            label="本地游戏配置内容"
            height="100%"
            :rounded="false"
        >
            <div class="ap-deployment-setup__main">
                <div class="ap-deployment-setup__content">
                    <header class="ap-deployment-setup__page-heading">
                        <span class="ap-deployment-setup__eyebrow">首次使用</span>
                        <h1>配置本机环境</h1>
                        <p>选择客户端环境，再添加一个已有存档或创建一个新存档。完成配置不会启动游戏。</p>
                    </header>

                    <ApNotice
                        v-if="model.state === 'preparing'"
                        tone="neutral"
                        title="正在准备本地环境"
                        class="ap-deployment-setup__state-notice"
                        aria-live="polite"
                    >
                        {{ model.stage || '正在检查所选目录和本地配置。' }}
                    </ApNotice>
                    <ApNotice
                        v-else-if="model.state === 'confirming'"
                        tone="warning"
                        title="等待 Windows 系统确认"
                        class="ap-deployment-setup__state-notice"
                        aria-live="polite"
                    >
                        {{ model.stage || '仅首次需要本地证书确认时会出现系统弹窗，请核对弹窗内容后再确认。' }}
                    </ApNotice>
                    <ApNotice
                        v-else-if="model.state === 'failed'"
                        tone="danger"
                        title="配置未能完成"
                        class="ap-deployment-setup__state-notice"
                    >
                        {{ model.errorText || '请检查所选目录后重试。' }}
                        <ApButton v-if="!model.errorActionLabel" variant="ghost" :disabled="busy" @click="emit('retry')">重试</ApButton>
                    </ApNotice>
                    <ApNotice
                        v-else-if="model.state === 'complete'"
                        tone="success"
                        title="配置已完成"
                        class="ap-deployment-setup__state-notice"
                    >
                        客户端环境和一个存档已配置完成。游戏尚未启动，可在服务总览手动启动。
                        <ApButton variant="ghost" @click="emit('back')">前往服务总览</ApButton>
                    </ApNotice>

                    <ApCard
                        title="01 · 客户端环境"
                        description="选择已安装的官服客户端文件夹。"
                        class="ap-deployment-setup__card"
                    >
                        <div class="ap-deployment-setup__directory-row">
                            <div
                                class="ap-deployment-setup__path-box"
                                :class="{ 'ap-deployment-setup__path-box--empty': !model.clientDirectory }"
                                role="textbox"
                                aria-readonly="true"
                                aria-label="客户端目录"
                                :title="model.clientDirectory || '尚未选择客户端目录'"
                            >
                                {{ model.clientDirectory || '尚未选择客户端目录' }}
                            </div>
                            <ApButton variant="secondary" :disabled="actionDisabled" @click="emit('choose-client')">
                                {{ model.clientDirectory ? '更换目录' : '选择客户端目录' }}
                            </ApButton>
                        </div>

                        <div
                            v-if="model.clientLabel"
                            class="ap-deployment-setup__client-recognition"
                            role="status"
                        >
                            <span class="ap-deployment-setup__recognition-mark" aria-hidden="true">✓</span>
                            <span>{{ model.clientLabel }}</span>
                        </div>
                    </ApCard>

                    <ApCard
                        title="02 · 一个存档"
                        description="首次配置只添加一个已有存档，或创建一个新存档。"
                        class="ap-deployment-setup__card"
                    >
                        <div class="ap-deployment-setup__save-actions" role="group" aria-label="选择存档方式">
                            <ApButton
                                variant="secondary"
                                :class="{ 'ap-deployment-setup__choice--selected': !model.isCreating && !!model.selectedSaveId }"
                                :disabled="actionDisabled"
                                @click="emit('add-existing')"
                            >
                                {{ selectedSave ? '更换已有存档' : '添加已有存档' }}
                            </ApButton>
                            <ApButton
                                variant="secondary"
                                :class="{ 'ap-deployment-setup__choice--selected': model.isCreating }"
                                :disabled="actionDisabled"
                                @click="emit('new-save')"
                            >
                                {{ model.isCreating ? '正在新建存档' : '新建存档' }}
                            </ApButton>
                        </div>

                        <div v-if="!model.isCreating && selectedSave" class="ap-deployment-setup__selected-save" role="status">
                            <div class="ap-deployment-setup__selected-save-mark" aria-hidden="true">✓</div>
                            <div class="ap-deployment-setup__selected-save-copy">
                                <strong>{{ selectedSave.name }}</strong>
                                <span>
                                    {{ selectedSave.level === null ? '等级暂不可读取' : `等级 ${selectedSave.level}` }}
                                    <template v-if="selectedSave.nickname"> · {{ selectedSave.nickname }}</template>
                                    <template v-if="selectedSave.lastUsedLabel"> · {{ selectedSave.lastUsedLabel }}</template>
                                </span>
                            </div>
                            <span class="ap-deployment-setup__selected-save-tag">已选择</span>
                        </div>
                        <div v-else-if="!model.isCreating" class="ap-deployment-setup__empty-saves">
                            <span class="ap-deployment-setup__empty-mark" aria-hidden="true">＋</span>
                            <div>
                                <strong>尚未添加已有存档</strong>
                                <p>添加一个本地存档，或选择新建存档。</p>
                            </div>
                        </div>

                        <div v-if="model.isCreating" class="ap-deployment-setup__new-save">
                            <div class="ap-deployment-setup__new-save-heading">
                                <h3>新建本地存档</h3>
                                <p>配置完成后可在服务总览手动启动。</p>
                            </div>
                            <div class="ap-deployment-setup__data-location">
                                <div class="ap-deployment-setup__data-copy">
                                    <span class="ap-deployment-setup__data-label">新存档位置</span>
                                    <span class="ap-deployment-setup__data-path" :title="model.dataDirectory">
                                        {{ model.dataDirectory || '默认位置' }}
                                    </span>
                                    <span class="ap-deployment-setup__data-hint">此位置用于创建的新存档。</span>
                                </div>
                                <ApButton variant="ghost" :disabled="actionDisabled" @click="emit('choose-data')">更改位置</ApButton>
                            </div>
                            <ApInput
                                :model-value="model.newSaveName"
                                label="存档名称"
                                placeholder="例如：本地存档 1"
                                :disabled="actionDisabled"
                                @update:model-value="emit('name-update', $event)"
                            />
                            <label class="ap-deployment-setup__checkbox-row" :class="{ 'ap-deployment-setup__checkbox-row--disabled': actionDisabled }">
                                <input
                                    type="checkbox"
                                    :checked="model.skipPrologue"
                                    :disabled="actionDisabled"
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
        </UScrollArea>

        <template #footer>
            <div
                v-if="showProgress"
                class="ap-deployment-setup__footer-progress"
                :class="{
                    'ap-deployment-setup__progress--failed': model.state === 'failed',
                    'ap-deployment-setup__progress--complete': model.state === 'complete',
                }"
            >
                <div class="ap-deployment-setup__progress-heading">
                    <strong class="ap-deployment-setup__progress-stage">{{ progressStage }}</strong>
                    <output class="ap-deployment-setup__progress-percent">{{ progressPercentLabel }}</output>
                </div>
                <UProgressLinear
                    class="ap-deployment-setup__progress-bar"
                    :model-value="progressPercent ?? 0"
                    :indeterminate="busy && progressPercent === null"
                    label="本地配置进度"
                />
                <div class="ap-deployment-setup__progress-meta">
                    <span class="ap-deployment-setup__progress-detail">{{ progressDetail }}</span>
                    <span class="ap-deployment-setup__progress-elapsed">{{ elapsedLabel }}</span>
                </div>
            </div>
            <div class="ap-deployment-setup__footer-inner">
                <div class="ap-deployment-setup__footer-actions">
                    <span v-if="!model.errorActionLabel && !model.clientDirectory" class="ap-deployment-setup__footer-hint">
                        选择客户端目录后即可继续。
                    </span>
                    <span v-else-if="!model.errorActionLabel && !canUseSaveChoice" class="ap-deployment-setup__footer-hint">
                        {{ model.isCreating ? '填写有效的存档名称后即可继续。' : '添加一个已有存档，或新建存档后继续。' }}
                    </span>
                    <span v-else-if="!model.errorActionLabel && busy" class="ap-deployment-setup__footer-hint" aria-live="polite">
                        {{ model.stage || '正在准备，请稍候。' }}
                    </span>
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
        </template>
    </ApShell>
</template>

<style scoped>
.ap-deployment-setup {
    height: 100dvh;
    min-height: 0;
    grid-template-columns: 252px minmax(0, 1fr);
    overflow: hidden;
    color: var(--ap-color-text);
}

.ap-deployment-setup :deep(.ap-shell__content) {
    height: 100%;
    min-height: 0;
    overflow: hidden;
}

.ap-deployment-setup :deep(.ap-shell__header),
.ap-deployment-setup :deep(.ap-shell__footer) {
    flex: 0 0 auto;
}

.ap-deployment-setup :deep(.ap-shell__main) {
    display: flex;
    min-height: 0;
    flex: 1 1 0;
    overflow: hidden;
}

.ap-deployment-setup__brand {
    display: flex;
    align-items: center;
    gap: 12px;
}

.ap-deployment-setup__brand-mark {
    display: grid;
    width: 42px;
    height: 42px;
    flex: 0 0 auto;
    place-items: center;
    border: 1px solid color-mix(in srgb, var(--ap-color-accent) 40%, transparent);
    border-radius: 12px;
    background: color-mix(in srgb, var(--ap-color-accent) 8%, var(--ap-color-surface));
    color: var(--ap-color-accent);
    font-family: var(--ap-console-font-editorial);
    font-size: 0.88rem;
    font-weight: 700;
    letter-spacing: 0.02em;
}

.ap-deployment-setup__brand-name {
    font-size: 0.92rem;
    font-weight: 650;
    letter-spacing: -0.015em;
}

.ap-deployment-setup__brand-caption {
    margin-top: 3px;
    color: var(--ap-color-muted);
    font-size: 0.72rem;
}

.ap-deployment-setup__sidebar-content {
    margin-top: 64px;
}

.ap-deployment-setup__eyebrow {
    color: var(--ap-color-accent);
    font-size: 0.76rem;
    font-weight: 650;
    letter-spacing: 0.08em;
}

.ap-deployment-setup__sidebar-content h2 {
    margin: 12px 0 10px;
    font-family: var(--ap-console-font-editorial);
    font-size: 1.5rem;
    font-weight: 600;
    line-height: 1.35;
}

.ap-deployment-setup__sidebar-content > p {
    margin: 0;
    color: var(--ap-color-muted);
    font-size: 0.86rem;
    line-height: 1.7;
}

.ap-deployment-setup__steps {
    display: grid;
    gap: 10px;
    margin: 32px 0 0;
    padding: 0;
    list-style: none;
}

.ap-deployment-setup__steps li {
    display: flex;
    min-height: 42px;
    align-items: center;
    gap: 12px;
    color: var(--ap-color-text);
    font-size: 0.85rem;
    font-weight: 550;
}

.ap-deployment-setup__step-number {
    display: grid;
    width: 26px;
    height: 26px;
    place-items: center;
    border: 1px solid var(--ap-color-border);
    border-radius: 50%;
    background: var(--ap-color-surface);
    color: var(--ap-color-accent);
    font-size: 0.74rem;
    font-weight: 650;
}

.ap-deployment-setup__sidebar-note {
    margin-top: 40px !important;
    padding: 14px 12px;
    border: 1px solid var(--ap-color-border);
    border-radius: 10px;
    background: color-mix(in srgb, var(--ap-color-surface) 72%, transparent);
    font-size: 0.76rem !important;
    line-height: 1.6 !important;
}

.ap-deployment-setup__header-inner {
    display: flex;
    min-height: 64px;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding: 0 var(--ap-console-content-padding);
}

.ap-deployment-setup__header-label {
    color: var(--ap-color-muted);
    font-size: 0.8rem;
    letter-spacing: 0.03em;
}

.ap-deployment-setup__scroll {
    width: 100%;
    height: 100%;
    min-height: 0;
    flex: 1 1 auto;
}

.ap-deployment-setup__scroll :deep(.ui-scroll-viewport) {
    overscroll-behavior: contain;
}

.ap-deployment-setup__main {
    padding: 34px var(--ap-console-content-padding) 36px;
}

.ap-deployment-setup__content,
.ap-deployment-setup__footer-progress,
.ap-deployment-setup__footer-inner {
    width: min(100%, 880px);
    margin-inline: auto;
}

.ap-deployment-setup__content {
    display: grid;
    gap: 18px;
}

.ap-deployment-setup__page-heading {
    margin-bottom: 2px;
}

.ap-deployment-setup__page-heading h1 {
    margin: 8px 0 7px;
    font-family: var(--ap-console-font-editorial);
    font-size: clamp(1.65rem, 3vw, 2.05rem);
    font-weight: 600;
    letter-spacing: -0.02em;
    line-height: 1.3;
}

.ap-deployment-setup__page-heading p {
    margin: 0;
    color: var(--ap-color-muted);
    font-size: 0.9rem;
    line-height: 1.55;
}

.ap-deployment-setup__state-notice {
    margin-top: -2px;
}

.ap-deployment-setup__state-notice :deep(.ui-alert__content) {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
}

.ap-deployment-setup__card :deep(.ap-card__body) {
    display: grid;
    gap: 16px;
}

.ap-deployment-setup__directory-row {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    gap: 12px;
}

.ap-deployment-setup__path-box {
    min-width: 0;
    min-height: 44px;
    overflow: hidden;
    padding: 11px 13px;
    border: 1px solid var(--ap-color-border);
    border-radius: 8px;
    background: color-mix(in srgb, var(--ap-color-page) 62%, var(--ap-color-surface));
    color: var(--ap-color-text);
    font-family: var(--ap-console-font-mono);
    font-size: 0.8rem;
    line-height: 1.4;
    text-overflow: ellipsis;
    white-space: nowrap;
    user-select: text;
}

.ap-deployment-setup__path-box--empty {
    color: var(--ap-color-muted);
    font-family: var(--ap-console-font-display);
}

.ap-deployment-setup__client-recognition {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--ap-color-success);
    font-size: 0.8rem;
    font-weight: 550;
}

.ap-deployment-setup__recognition-mark {
    display: inline-grid;
    width: 19px;
    height: 19px;
    place-items: center;
    border-radius: 50%;
    background: color-mix(in srgb, var(--ap-color-success) 12%, var(--ap-color-surface));
    font-size: 0.72rem;
    font-weight: 700;
}

.ap-deployment-setup__save-list {
    display: grid;
    gap: 9px;
}

.ap-deployment-setup__save-option {
    display: flex;
    min-width: 0;
    min-height: 64px;
    align-items: center;
    gap: 12px;
    padding: 11px 13px;
    border: 1px solid var(--ap-color-border);
    border-radius: 9px;
    background: var(--ap-color-surface);
    cursor: pointer;
    transition: border-color 140ms ease, background-color 140ms ease, box-shadow 140ms ease;
}

.ap-deployment-setup__save-option:hover:not(.ap-deployment-setup__save-option--disabled) {
    border-color: color-mix(in srgb, var(--ap-color-accent) 48%, var(--ap-color-border));
}

.ap-deployment-setup__save-option--selected {
    border-color: var(--ap-color-accent);
    background: color-mix(in srgb, var(--ap-color-accent) 5%, var(--ap-color-surface));
    box-shadow: 0 0 0 1px color-mix(in srgb, var(--ap-color-accent) 14%, transparent);
}

.ap-deployment-setup__save-option--disabled {
    cursor: default;
    opacity: 0.62;
}

.ap-deployment-setup__radio {
    width: 17px;
    height: 17px;
    flex: 0 0 auto;
    margin: 0;
    accent-color: var(--ap-color-accent);
}

.ap-deployment-setup__save-copy {
    display: grid;
    min-width: 0;
    gap: 5px;
}

.ap-deployment-setup__save-name {
    overflow: hidden;
    color: var(--ap-color-text);
    font-size: 0.88rem;
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.ap-deployment-setup__save-meta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    color: var(--ap-color-muted);
    font-size: 0.76rem;
}

.ap-deployment-setup__empty-saves {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 13px 14px;
    border: 1px dashed var(--ap-color-border);
    border-radius: 9px;
    background: color-mix(in srgb, var(--ap-color-page) 42%, var(--ap-color-surface));
}

.ap-deployment-setup__empty-mark {
    display: grid;
    width: 34px;
    height: 34px;
    flex: 0 0 auto;
    place-items: center;
    border-radius: 9px;
    background: color-mix(in srgb, var(--ap-color-accent) 9%, var(--ap-color-surface));
    color: var(--ap-color-accent);
    font-size: 1.25rem;
}

.ap-deployment-setup__empty-saves strong {
    font-size: 0.82rem;
    font-weight: 600;
}

.ap-deployment-setup__empty-saves p {
    margin: 4px 0 0;
    color: var(--ap-color-muted);
    font-size: 0.76rem;
    line-height: 1.5;
}

.ap-deployment-setup__new-save {
    display: grid;
    gap: 15px;
    padding: 15px;
    border: 1px solid color-mix(in srgb, var(--ap-color-accent) 24%, var(--ap-color-border));
    border-radius: 10px;
    background: color-mix(in srgb, var(--ap-color-accent) 3%, var(--ap-color-surface));
}

.ap-deployment-setup__new-save-heading h3 {
    margin: 0;
    font-size: 0.87rem;
    font-weight: 650;
}

.ap-deployment-setup__new-save-heading p {
    margin: 4px 0 0;
    color: var(--ap-color-muted);
    font-size: 0.76rem;
    line-height: 1.5;
}

.ap-deployment-setup__checkbox-row {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    cursor: pointer;
}

.ap-deployment-setup__checkbox-row > input {
    width: 16px;
    height: 16px;
    flex: 0 0 auto;
    margin: 3px 0 0;
    accent-color: var(--ap-color-accent);
}

.ap-deployment-setup__checkbox-row--disabled {
    cursor: default;
    opacity: 0.62;
}

.ap-deployment-setup__checkbox-copy {
    display: grid;
    gap: 3px;
}

.ap-deployment-setup__checkbox-copy strong {
    font-size: 0.82rem;
    font-weight: 600;
}

.ap-deployment-setup__checkbox-copy span {
    color: var(--ap-color-muted);
    font-size: 0.75rem;
    line-height: 1.45;
}

.ap-deployment-setup__save-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 10px;
    padding-top: 2px;
}

.ap-deployment-setup__save-actions > :deep(.ap-button) {
    min-width: 148px;
}

.ap-deployment-setup__save-actions > :deep(.ap-deployment-setup__choice--selected) {
    border-color: var(--ap-color-accent);
    background: color-mix(in srgb, var(--ap-color-accent) 5%, var(--ap-color-surface));
    box-shadow: 0 0 0 1px color-mix(in srgb, var(--ap-color-accent) 14%, transparent);
}

.ap-deployment-setup__selected-save {
    display: flex;
    min-width: 0;
    align-items: center;
    gap: 12px;
    padding: 13px 14px;
    border: 1px solid color-mix(in srgb, var(--ap-color-success) 32%, var(--ap-color-border));
    border-radius: 9px;
    background: color-mix(in srgb, var(--ap-color-success) 5%, var(--ap-color-surface));
}

.ap-deployment-setup__selected-save-mark {
    display: grid;
    width: 27px;
    height: 27px;
    flex: 0 0 auto;
    place-items: center;
    border-radius: 50%;
    background: color-mix(in srgb, var(--ap-color-success) 13%, var(--ap-color-surface));
    color: var(--ap-color-success);
    font-size: 0.78rem;
    font-weight: 700;
}

.ap-deployment-setup__selected-save-copy {
    display: grid;
    min-width: 0;
    gap: 4px;
}

.ap-deployment-setup__selected-save-copy strong {
    overflow: hidden;
    color: var(--ap-color-text);
    font-size: 0.84rem;
    font-weight: 650;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.ap-deployment-setup__selected-save-copy span {
    color: var(--ap-color-muted);
    font-size: 0.73rem;
    line-height: 1.4;
}

.ap-deployment-setup__selected-save-tag {
    flex: 0 0 auto;
    margin-left: auto;
    color: var(--ap-color-success);
    font-size: 0.72rem;
    font-weight: 600;
}

.ap-deployment-setup__footer-inner {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    align-items: center;
    gap: 28px;
    padding: 17px 0;
}

.ap-deployment-setup__footer-progress {
    display: grid;
    gap: 8px;
    padding: 11px 0 0;
}

.ap-deployment-setup__progress-heading,
.ap-deployment-setup__progress-meta {
    display: flex;
    min-width: 0;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
}

.ap-deployment-setup__progress-stage {
    overflow: hidden;
    color: var(--ap-color-text);
    font-size: 0.76rem;
    font-weight: 650;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.ap-deployment-setup__progress-percent {
    flex: 0 0 auto;
    color: var(--ap-color-accent);
    font-family: var(--ap-console-font-mono);
    font-size: 0.72rem;
    font-weight: 600;
}

.ap-deployment-setup__progress-bar {
    height: 5px;
    border-radius: 999px;
    background: color-mix(in srgb, var(--ap-color-text) 10%, transparent);
    color: var(--ap-color-accent);
}

.ap-deployment-setup__progress-meta {
    color: var(--ap-color-muted);
    font-size: 0.69rem;
    line-height: 1.4;
}

.ap-deployment-setup__progress-detail {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.ap-deployment-setup__progress-elapsed {
    flex: 0 0 auto;
    font-family: var(--ap-console-font-mono);
}

.ap-deployment-setup__progress--failed .ap-deployment-setup__progress-percent {
    color: var(--ap-color-danger);
}

.ap-deployment-setup__progress--complete .ap-deployment-setup__progress-percent {
    color: var(--ap-color-success);
}

.ap-deployment-setup__data-location {
    display: flex;
    min-width: 0;
    align-items: center;
    gap: 12px;
}

.ap-deployment-setup__data-copy {
    display: grid;
    min-width: 0;
    gap: 3px;
}

.ap-deployment-setup__data-label {
    color: var(--ap-color-text);
    font-size: 0.77rem;
    font-weight: 650;
}

.ap-deployment-setup__data-path {
    overflow: hidden;
    color: var(--ap-color-muted);
    font-family: var(--ap-console-font-mono);
    font-size: 0.7rem;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.ap-deployment-setup__data-hint {
    color: var(--ap-color-muted);
    font-size: 0.68rem;
}

.ap-deployment-setup__footer-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-end;
    gap: 14px;
}

.ap-deployment-setup__footer-note {
    flex: 0 0 100%;
    color: var(--ap-color-muted);
    font-size: 0.68rem;
    line-height: 1.4;
    text-align: right;
}

.ap-deployment-setup__footer-hint {
    max-width: 230px;
    color: var(--ap-color-muted);
    font-size: 0.72rem;
    line-height: 1.4;
    text-align: right;
}

@media (prefers-reduced-motion: reduce) {
    .ap-deployment-setup__progress-bar :deep(.u-progress-value),
    .ap-deployment-setup__progress-bar :deep(.u-progress-buffer) {
        animation: none !important;
        transition: none !important;
    }
}

@media (max-width: 960px) {
    .ap-deployment-setup {
        grid-template-columns: minmax(0, 1fr);
    }

    .ap-deployment-setup :deep(.ap-shell__sidebar) {
        display: none;
    }

    .ap-deployment-setup__footer-inner {
        padding-inline: var(--ap-console-content-padding);
    }

    .ap-deployment-setup__footer-progress {
        padding-inline: var(--ap-console-content-padding);
    }
}

@media (max-width: 700px) {
    .ap-deployment-setup__header-inner {
        min-height: 56px;
        padding-inline: var(--ap-console-mobile-padding);
    }

    .ap-deployment-setup__main {
        padding: 25px var(--ap-console-mobile-padding) 28px;
    }

    .ap-deployment-setup__footer-inner {
        grid-template-columns: minmax(0, 1fr);
        gap: 14px;
        padding: 14px var(--ap-console-mobile-padding);
    }

    .ap-deployment-setup__footer-progress {
        padding: 12px var(--ap-console-mobile-padding) 0;
    }

    .ap-deployment-setup__footer-actions {
        justify-content: flex-end;
    }

    .ap-deployment-setup__footer-actions > :deep(.ap-button) {
        flex: 1 0 auto;
    }

    .ap-deployment-setup__footer-note {
        flex-basis: 100%;
        text-align: left;
    }
}

@media (max-width: 520px) {
    .ap-deployment-setup__directory-row {
        grid-template-columns: minmax(0, 1fr);
    }

    .ap-deployment-setup__directory-row > :deep(.ap-button) {
        justify-self: start;
    }

    .ap-deployment-setup__state-notice :deep(.ui-alert__content) {
        align-items: flex-start;
        flex-direction: column;
    }

    .ap-deployment-setup__data-location {
        align-items: flex-start;
    }

    .ap-deployment-setup__progress-meta {
        align-items: flex-start;
        flex-direction: column;
        gap: 3px;
    }

    .ap-deployment-setup__progress-detail {
        width: 100%;
    }
}
</style>
