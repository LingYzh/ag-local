<script setup lang="ts">
import { onUnmounted, ref, watch } from 'vue'
import { UApp } from '@lingyzh/ui'
import { useArgonTheme } from '../design-system/theme'
import { AgBadge, AgButton, AgSelect, ApDeploymentSetup } from '../ui'
import type { ApDeploymentSetupModel, ApDeploymentSetupSave } from '../ui'

type PreviewPreset =
    | 'unconfigured'
    | 'unknown-client'
    | 'pending'
    | 'existing-save'
    | 'new-save'
    | 'skip-prologue'
    | 'preparing'
    | 'indeterminate'
    | 'confirming'
    | 'failed'
    | 'complete'

const emit = defineEmits<{
    components: []
}>()

const { applyThemeFromDark, reducedMotion, setManualReducedMotion, manualReducedMotion } = useArgonTheme()

const presets: Array<{ label: string; value: PreviewPreset }> = [
    { label: '未配置', value: 'unconfigured' },
    { label: '未识别客户端', value: 'unknown-client' },
    { label: '继续上次准备', value: 'pending' },
    { label: '添加已有存档（单摘要）', value: 'existing-save' },
    { label: '新建存档（默认选项）', value: 'new-save' },
    { label: '新建存档（跳过序章）', value: 'skip-prologue' },
    { label: '处理中（演示）', value: 'preparing' },
    { label: '处理中（未知进度）', value: 'indeterminate' },
    { label: '等待系统确认', value: 'confirming' },
    { label: '失败（保留进度）', value: 'failed' },
    { label: '完成配置（未启动游戏）', value: 'complete' },
]

const sampleSaves: ApDeploymentSetupSave[] = [
    { id: 'sample-main', name: '本地继承存档', level: 98, nickname: '奥西里斯试炼', lastUsedLabel: '文件更新 今天 14:28' },
    { id: 'sample-alt', name: '周末挑战', level: 42, nickname: '白曜', lastUsedLabel: '文件更新 昨天 20:16' },
]

function createModel(value: PreviewPreset): ApDeploymentSetupModel {
    const model: ApDeploymentSetupModel = {
        clientDirectory: '',
        clientLabel: null,
        dataDirectory: 'D:\\MasurcaRegulus\\data',
        saves: [],
        selectedSaveId: null,
        isCreating: false,
        newSaveName: '本地存档 1',
        skipPrologue: false,
        state: 'idle',
        stage: null,
        errorText: null,
    }

    if (value !== 'unconfigured') {
        model.clientDirectory = 'D:\\Games\\Aether Gazer\\Official\\Game'
        model.clientLabel = '5.3.1 · 客户端308 / 资源321（示例）'
        model.saves = sampleSaves.map((save) => ({ ...save }))
        model.selectedSaveId = 'sample-main'
    }

    if (value === 'new-save' || value === 'skip-prologue' || value === 'unknown-client' || value === 'pending') {
        model.isCreating = true
        model.selectedSaveId = null
        model.skipPrologue = value === 'skip-prologue'
    }

    if (value === 'unknown-client') {
        model.clientLabel = null
    }
    if (value === 'pending') {
        model.pendingPreparation = { name: model.newSaveName, skipPrologue: false }
        model.state = 'failed'
        model.retryLabel = '继续上次准备'
        model.errorText = '系统确认未完成，可以继续上次准备。'
    }

    if (value === 'preparing') {
        model.state = 'preparing'
        model.stage = '正在复制本地存档文件'
        model.progress = {
            percent: 34,
            detail: '演示模拟：已处理 4 / 12 个示例文件。',
            elapsedSeconds: 18,
        }
    }

    if (value === 'indeterminate') {
        model.state = 'preparing'
        model.stage = '正在校验本地配置'
        model.progress = {
            percent: null,
            detail: '演示模拟：正在校验，暂不可计算处理比例。',
            elapsedSeconds: 3,
        }
    }

    if (value === 'confirming') {
        model.state = 'confirming'
        model.stage = '等待系统确认'
        model.progress = {
            percent: 86,
            detail: '演示模拟：文件处理已完成，等待确认流程返回。',
            elapsedSeconds: 27,
        }
    }

    if (value === 'failed') {
        model.state = 'failed'
        model.stage = '配置准备已中断'
        model.progress = {
            percent: 58,
            detail: '演示模拟：处理在第 7 / 12 个示例文件后中断。',
            elapsedSeconds: 22,
        }
        model.errorText = '示例失败：演示处理在中途停止。可以重试；配置完成前游戏不会启动。'
    }

    if (value === 'complete') {
        model.state = 'complete'
        model.stage = '配置已完成'
        model.progress = {
            percent: 100,
            detail: '演示模拟：客户端环境和一个存档已完成配置；游戏尚未启动。',
            elapsedSeconds: 34,
        }
    }

    return model
}

const preset = ref<PreviewPreset>('unconfigured')
const dark = ref(false)
const model = ref<ApDeploymentSetupModel>(createModel(preset.value))
const disposed = ref(false)
let simulationId = 0

watch(
    dark,
    (isDark) => {
        applyThemeFromDark(isDark)
    },
    { immediate: true },
)

function applyPreset(value: string) {
    const nextPreset = presets.find((option) => option.value === value)?.value
    if (!nextPreset) {
        return
    }

    simulationId += 1
    preset.value = nextPreset
    model.value = createModel(nextPreset)
}

function chooseClient() {
    model.value.clientDirectory = 'D:\\Games\\Aether Gazer\\Official\\Game'
    model.value.clientLabel = '5.3.1 · 客户端308 / 资源321（示例）'
    model.value.state = 'idle'
    model.value.stage = null
    delete model.value.progress
    model.value.errorText = null
}

function chooseData() {
    model.value.dataDirectory = model.value.dataDirectory === 'D:\\MasurcaRegulus\\data'
        ? 'E:\\LocalData\\MasurcaRegulus'
        : 'D:\\MasurcaRegulus\\data'
}

function addExisting() {
    const existing = model.value.saves.find((save) => save.id === 'sample-imported')
    if (existing) {
        model.value.selectedSaveId = existing.id
        model.value.isCreating = false
        return
    }

    model.value.saves.push({
        id: 'sample-imported',
        name: '本地继承存档',
        level: 98,
        nickname: '奥西里斯试炼',
        lastUsedLabel: '刚添加',
    })
    model.value.selectedSaveId = 'sample-imported'
    model.value.isCreating = false
}

function toggleNewSave() {
    if (model.value.isCreating) {
        return
    }

    model.value.isCreating = true
    model.value.selectedSaveId = null
    model.value.newSaveName = '本地存档 1'
    model.value.skipPrologue = false
}

function selectSave(id: string) {
    model.value.selectedSaveId = id
    model.value.isCreating = false
    model.value.skipPrologue = false
}

function pause(duration: number) {
    return new Promise<void>((resolve) => {
        window.setTimeout(resolve, duration)
    })
}

async function simulateSetup() {
    if (disposed.value || !model.value.clientDirectory || model.value.state === 'preparing' || model.value.state === 'confirming') {
        return
    }

    const runId = ++simulationId
    const isCurrentRun = () => !disposed.value && runId === simulationId
    model.value.state = 'preparing'
    model.value.stage = model.value.isCreating ? '正在创建本地存档' : '正在准备已有存档'
    model.value.progress = {
        percent: 0,
        detail: '演示模拟：正在准备客户端环境与一个存档。',
        elapsedSeconds: 0,
    }
    model.value.errorText = null

    const fileCount = 12
    for (let fileIndex = 1; fileIndex <= fileCount; fileIndex += 1) {
        await pause(260)
        if (!isCurrentRun()) {
            return
        }

        model.value.progress = {
            percent: Math.round((fileIndex / fileCount) * 86),
            detail: `演示模拟：正在复制示例文件 ${fileIndex} / ${fileCount}。`,
            elapsedSeconds: Math.floor(fileIndex * 0.28),
        }
    }

    model.value.state = 'confirming'
    model.value.stage = '等待系统确认'
    model.value.progress = {
        percent: 90,
        detail: '演示模拟：文件处理已完成，等待确认流程返回。',
        elapsedSeconds: 4,
    }
    await pause(800)
    if (!isCurrentRun()) {
        return
    }

    model.value.state = 'preparing'
    model.value.stage = '正在验证本地文件'
    model.value.progress = {
        percent: 96,
        detail: '演示模拟：正在校验示例文件。',
        elapsedSeconds: 5,
    }
    await pause(450)
    if (!isCurrentRun()) {
        return
    }

    if (model.value.isCreating) {
        const createdSaveId = 'sample-first-run-created'
        if (!model.value.saves.some((save) => save.id === createdSaveId)) {
            model.value.saves.push({
                id: createdSaveId,
                name: model.value.newSaveName.trim() || '本地存档 1',
                level: null,
                lastUsedLabel: '刚创建',
            })
        }
        model.value.selectedSaveId = createdSaveId
        model.value.isCreating = false
    }
    model.value.state = 'complete'
    model.value.stage = '配置已完成'
    model.value.progress = {
        percent: 100,
        detail: '演示模拟：客户端环境和一个存档已完成配置；游戏尚未启动。',
        elapsedSeconds: 6,
    }
}

function resetPreview() {
    simulationId += 1
    preset.value = 'unconfigured'
    model.value = createModel('unconfigured')
}

onUnmounted(() => {
    disposed.value = true
    simulationId += 1
})
</script>

<template>
    <UApp class="deployment-setup-demo" :theme="dark ? 'dark' : 'light'">
        <div class="deployment-setup-demo__controls" role="region" aria-label="部署配置预览控制">
            <div class="deployment-setup-demo__note">
                <AgBadge tone="telemetry" size="sm">交互预览</AgBadge>
                <span class="deployment-setup-demo__note-text">合成进度 · 不写入磁盘或启动游戏</span>
            </div>
            <div class="deployment-setup-demo__control-actions">
                <AgSelect
                    :model-value="preset"
                    class="deployment-setup-demo__state-select"
                    label="预览状态"
                    hide-label
                    :options="presets"
                    aria-label="选择部署配置预览状态"
                    @update:model-value="applyPreset(String($event))"
                />
                <AgButton
                    :variant="reducedMotion ? 'telemetry' : 'ghost'"
                    size="sm"
                    :aria-pressed="reducedMotion"
                    @click="setManualReducedMotion(manualReducedMotion === true ? false : true)"
                >
                    {{ reducedMotion ? '减弱动效：开' : '减弱动效：关' }}
                </AgButton>
                <AgButton variant="ghost" size="sm" @click="emit('components')">
                    返回组件预览
                </AgButton>
            </div>
        </div>

        <div class="deployment-setup-demo__stage">
            <ApDeploymentSetup
                :model="model"
                :dark="dark"
                @theme="dark = $event"
                @choose-client="chooseClient"
                @choose-data="chooseData"
                @add-existing="addExisting"
                @select-save="selectSave"
                @new-save="toggleNewSave"
                @name-update="model.newSaveName = $event"
                @skip-update="model.skipPrologue = $event"
                @submit="simulateSetup"
                @retry="simulateSetup"
                @back="resetPreview"
            />
        </div>
    </UApp>
</template>

<style scoped>
.deployment-setup-demo {
    display: flex;
    height: auto;
    min-height: 100dvh;
    flex-direction: column;
    overflow: visible;
    background: var(--ag-bg-canvas);
}

.deployment-setup-demo__controls {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 6px 12px;
    padding: 5px 20px;
    border-bottom: 1px dashed var(--ag-border-strong);
    background: var(--ag-bg-recessed);
}

.deployment-setup-demo__note,
.deployment-setup-demo__control-actions {
    display: flex;
    min-width: 0;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 8px;
}

.deployment-setup-demo__note {
    color: var(--ag-ink-muted);
    font-size: 0.74rem;
}

.deployment-setup-demo__state-select {
    width: min(210px, 50vw);
    min-width: 150px;
}

.deployment-setup-demo__stage {
    flex: 1 1 auto;
    min-width: 0;
}

@media (max-width: 960px) {
    .deployment-setup-demo__controls {
        padding: 5px 14px;
    }

    .deployment-setup-demo__note-text {
        display: none;
    }
}

@media (max-width: 640px) {
    .deployment-setup-demo__state-select {
        width: 100%;
    }
}
</style>
