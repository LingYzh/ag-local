<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue';
import { useArgonTheme } from './design-system/theme';
import { ApDeploymentSetup } from './ui';
import type { ApDeploymentSetupModel } from './ui';
import type { DeploymentRequest, DeploymentSetupStatus } from '../shared/deployment-contracts';
import {
    addExistingSave,
    chooseDeploymentClient,
    chooseDeploymentData,
    getDeploymentSetup,
    prepareDeployment,
} from './api/deployment';

const emit = defineEmits<{
    back: []
    complete: []
}>();
const { themeMode, setTheme } = useArgonTheme();

const model = ref<ApDeploymentSetupModel>({
    clientDirectory: '',
    clientLabel: null,
    dataDirectory: '',
    saves: [],
    selectedSaveId: null,
    isCreating: true,
    newSaveName: '本地存档 1',
    skipPrologue: false,
    errorActionLabel: null,
    state: 'preparing',
    stage: '正在读取本机存档与客户端设置。',
    errorText: null,
});

const activeOperation = ref<'loading' | 'picker' | 'prepare' | null>(null);
const lastFailure = ref<'load' | 'picker-client' | 'picker-data' | 'picker-existing' | 'prepare' | null>(null);
let hasLoadedStatus = false;
let disposed = false;
let statusTimer: ReturnType<typeof setInterval> | undefined;
let statusPollInFlight = false;

function safeErrorText(cause: unknown): string {
    const code = deploymentErrorCode(cause);
    if (code === 'DEPLOYMENT_CLIENT_UNSUPPORTED') return '所选目录不是受支持的官服客户端，请更换完整的游戏目录。';
    if (code === 'DEPLOYMENT_PENDING_MISMATCH') return '上次准备的运行文件已保留，请按页面中保留的选项继续完成配置。';
    if (code === 'DEPLOYMENT_REQUEST_INVALID') return '请检查存档名称，使用 1 到 60 个有效字符和半角空格。';

    if (code === 'DESKTOP_UNAVAILABLE' || code === 'DEPLOYMENT_UNAVAILABLE') {
        return '本机配置功能暂不可用。请重启应用后重试。';
    }
    if (code === 'DEPLOYMENT_CLIENT_REQUIRED') {
        return '请选择官服客户端目录后重试。';
    }
    if (code === 'DEPLOYMENT_SAVE_UNKNOWN') {
        return '所选存档暂不可用。请重新选择或添加存档。';
    }
    if (code === 'DEPLOYMENT_SAVE_DUPLICATE') {
        return '这个存档已经添加，请从存档列表中选择它。';
    }
    if (code === 'DEPLOYMENT_SERVICE_RUNNING' || code === 'DEPLOYMENT_BUSY') {
        return '请先退出游戏并停止本地服务，然后重试。';
    }
    if (code === 'DEPLOYMENT_START_FAILED' || code === 'DEPLOYMENT_COMMIT_FAILED') {
        return '配置已保存。请返回服务总览检查配置状态。';
    }
    if (code === 'DEPLOYMENT_ALREADY_CONFIGURED') {
        return '此存档已经完成配置。请返回服务页正常启动服务。';
    }
    if (code === 'DEPLOYMENT_BUNDLE_UNAVAILABLE' || code === 'DEPLOYMENT_WINDOWS_REQUIRED') {
        return '当前安装暂不支持准备本地配置。请检查应用安装后重试。';
    }
    return '配置未能完成。请检查所选目录和存档后重试。';
}

function deploymentErrorCode(cause: unknown): unknown {
    return cause && typeof cause === 'object' && 'code' in cause
        ? (cause as { code?: unknown }).code
        : null;
}

function failureActionLabel(cause: unknown): string | null {
    const code = deploymentErrorCode(cause);
    return code === 'DEPLOYMENT_START_FAILED' || code === 'DEPLOYMENT_COMMIT_FAILED' || code === 'DEPLOYMENT_ALREADY_CONFIGURED'
        ? '返回服务总览'
        : null;
}

function uiState(status: DeploymentSetupStatus, showComplete = false): ApDeploymentSetupModel['state'] {
    if (showComplete && status.state === 'complete') {
        return 'complete';
    }
    if (status.busy) {
        return status.state === 'confirming' ? 'confirming' : 'preparing';
    }
    return status.state === 'complete' ? 'idle' : status.state;
}

function applyStatus(status: DeploymentSetupStatus, preserveChoice = true, showComplete = false): void {
    const previous = model.value;
    const saves = status.saves.map((save) => ({
        ...save,
        name: save.origin === 'inherited' ? '本地继承存档' : save.name,
    }));
    const retainedSaveId = preserveChoice && saves.some((save) => save.id === previous.selectedSaveId)
        ? previous.selectedSaveId
        : null;
    const selectedSaveId = retainedSaveId
        ?? status.activeSaveId
        ?? saves[0]?.id
        ?? null;
    const isCreating = status.pendingPreparation ? true : preserveChoice && previous.isCreating
        ? true
        : saves.length === 0;

    model.value = {
        clientDirectory: status.pendingClientDirectory ?? status.clientDirectory ?? '',
        clientLabel: status.pendingClientDirectory ? status.pendingClientVersion : status.clientVersion,
        dataDirectory: status.dataDirectory ?? '',
        saves,
        selectedSaveId: isCreating ? null : selectedSaveId,
        isCreating,
        newSaveName: status.pendingPreparation?.name ?? (previous.newSaveName || '本地存档 1'),
        skipPrologue: status.pendingPreparation?.skipPrologue ?? (preserveChoice ? previous.skipPrologue : false),
        pendingPreparation: status.pendingPreparation,
        retryLabel: previous.retryLabel,
        errorActionLabel: previous.errorActionLabel ?? null,
        state: uiState(status, showComplete),
        stage: status.stage,
        progress: status.progress ?? undefined,
        errorText: status.errorText,
    };
}

async function refreshStatus(): Promise<void> {
    if (disposed || activeOperation.value === 'loading' || activeOperation.value === 'picker' || activeOperation.value === 'prepare') {
        return;
    }

    activeOperation.value = 'loading';
    lastFailure.value = null;
    model.value.state = 'preparing';
    model.value.progress = undefined;
    model.value.stage = hasLoadedStatus ? '正在重新读取本机配置。' : '正在读取本机存档与客户端设置。';
    model.value.errorText = null;
    model.value.errorActionLabel = null;
    try {
        const status = await getDeploymentSetup();
        if (disposed) return;
        applyStatus(status, hasLoadedStatus);
        model.value.progress = undefined;
        hasLoadedStatus = true;
        if (!status.supported) {
            model.value.state = 'failed';
            model.value.errorText = '当前安装暂不支持准备本地配置。请检查应用安装后重试。';
            lastFailure.value = 'load';
            model.value.retryLabel = '重试读取配置';
        }
    } catch (cause) {
        if (disposed) return;
        model.value.state = 'failed';
        model.value.stage = null;
        model.value.errorText = safeErrorText(cause);
        lastFailure.value = 'load';
        model.value.retryLabel = '重试读取配置';
    } finally {
        if (!disposed) activeOperation.value = null;
    }
}

async function runPicker(
    operation: () => Promise<DeploymentSetupStatus>,
    kind: 'client' | 'data' | 'existing',
): Promise<void> {
    if (disposed || activeOperation.value) return;
    activeOperation.value = 'picker';
    model.value.state = 'preparing';
    model.value.progress = undefined;
    model.value.stage = kind === 'client' ? '正在选择并识别客户端目录。' : '等待目录选择窗口完成。';
    model.value.errorText = null;
    model.value.errorActionLabel = null;
    lastFailure.value = null;

    try {
        const previousSaveIds = new Set(model.value.saves.map((save) => save.id));
        const status = await operation();
        if (disposed) return;
        const added = status.saves.find((save) => !previousSaveIds.has(save.id));
        applyStatus(status, true);
        model.value.progress = undefined;
        if (added) {
            model.value.selectedSaveId = added.id;
            model.value.isCreating = false;
            model.value.skipPrologue = false;
        }
    } catch (cause) {
        if (disposed) return;
        model.value.state = 'failed';
        model.value.stage = null;
        model.value.errorText = safeErrorText(cause);
        lastFailure.value = `picker-${kind}`;
        model.value.retryLabel = kind === 'client' ? '重新选择客户端目录' : kind === 'data' ? '重新选择存档位置' : '重新添加已有存档';
    } finally {
        if (!disposed) activeOperation.value = null;
    }
}

function startStatusPolling(): void {
    clearStatusPolling();
    statusTimer = setInterval(() => {
        if (disposed || statusPollInFlight || activeOperation.value !== 'prepare') return;
        statusPollInFlight = true;
        getDeploymentSetup()
            .then((status) => {
                if (!disposed && activeOperation.value === 'prepare') {
                    applyStatus(status, true);
                    if (!status.busy && status.state === 'complete') {
                        model.value.state = 'preparing';
                        model.value.stage = '正在完成本地配置。';
                    }
                }
            })
            .catch(() => {})
            .finally(() => { statusPollInFlight = false; });
    }, 1000);
}

function clearStatusPolling(): void {
    clearInterval(statusTimer);
    statusTimer = undefined;
}

function buildRequest(): DeploymentRequest | null {
    if (model.value.isCreating) {
        const name = model.value.newSaveName.trim();
        if (!name) return null;
        return { mode: 'new', name, skipPrologue: model.value.skipPrologue };
    }
    if (!model.value.selectedSaveId) return null;
    return { mode: 'existing', saveId: model.value.selectedSaveId };
}

async function submit(): Promise<void> {
    if (disposed || activeOperation.value || !model.value.clientDirectory) return;
    const request = buildRequest();
    if (!request) {
        model.value.state = 'failed';
        model.value.errorText = '请选择一个本地存档，或填写新存档名称后继续。';
        lastFailure.value = 'prepare';
        return;
    }

    activeOperation.value = 'prepare';
    lastFailure.value = null;
    model.value.state = 'preparing';
    model.value.progress = undefined;
    model.value.stage = '正在准备本地配置。';
    model.value.errorText = null;
    model.value.errorActionLabel = null;
    startStatusPolling();

    try {
        const status = await prepareDeployment(request);
        if (disposed) return;
        applyStatus(status, true, true);
        if (status.state === 'complete' && status.activeSaveId) {
            model.value.selectedSaveId = status.activeSaveId;
            model.value.isCreating = false;
            emit('complete');
        } else {
            model.value.state = 'failed';
            model.value.errorText = '配置尚未完成，请重试。';
            lastFailure.value = 'prepare';
        }
    } catch (cause) {
        if (disposed) return;
        const errorText = safeErrorText(cause);
        const actionLabel = failureActionLabel(cause);
        model.value.state = 'failed';
        model.value.stage = null;
        model.value.errorText = errorText;
        lastFailure.value = 'prepare';
        try {
            const status = await getDeploymentSetup();
            if (!disposed) {
                applyStatus(status, !actionLabel);
                if (actionLabel) {
                    model.value.isCreating = false;
                    model.value.selectedSaveId = status.activeSaveId ?? status.saves[0]?.id ?? null;
                }
            }
        } catch {
            // Keep the local failure state if status cannot be refreshed.
        }
        if (!disposed) {
            model.value.state = 'failed';
            model.value.errorText = errorText;
            model.value.errorActionLabel = actionLabel;
            model.value.retryLabel = model.value.pendingPreparation ? '继续上次准备' : null;
        }
    } finally {
        clearStatusPolling();
        if (!disposed) activeOperation.value = null;
    }
}

function retry(): void {
    if (lastFailure.value === 'load') {
        void refreshStatus();
        return;
    }
    if (lastFailure.value === 'picker-client') {
        void runPicker(chooseDeploymentClient, 'client');
        return;
    }
    if (lastFailure.value === 'picker-data') {
        void runPicker(chooseDeploymentData, 'data');
        return;
    }
    if (lastFailure.value === 'picker-existing') {
        void runPicker(addExistingSave, 'existing');
        return;
    }
    void submit();
}

function toggleNewSave(): void {
    if (activeOperation.value || model.value.state === 'complete' || model.value.pendingPreparation) return;
    model.value.isCreating = true;
    model.value.selectedSaveId = null;
    model.value.newSaveName = model.value.newSaveName || '本地存档 1';
    model.value.skipPrologue = false;
    clearFormFailure();
}

function selectSave(id: string): void {
    if (activeOperation.value) return;
    model.value.selectedSaveId = id;
    model.value.isCreating = false;
    model.value.skipPrologue = false;
    clearFormFailure();
}

function clearFormFailure(): void {
    if (lastFailure.value === 'load') return;
    lastFailure.value = null;
    model.value.errorActionLabel = null;
    model.value.retryLabel = null;
    if (model.value.state === 'failed') {
        model.value.state = 'idle';
        model.value.stage = null;
        model.value.errorText = null;
    }
}

function updateName(value: string): void {
    if (activeOperation.value || model.value.state === 'complete') return;
    model.value.newSaveName = value;
    clearFormFailure();
}

function updateSkip(value: boolean): void {
    if (activeOperation.value || model.value.state === 'complete') return;
    model.value.skipPrologue = value;
    clearFormFailure();
}

onMounted(() => { void refreshStatus(); });
onUnmounted(() => {
    disposed = true;
    clearStatusPolling();
});
</script>

<template>
    <ApDeploymentSetup
        :model="model"
        :dark="themeMode === 'dark'"
        @theme="setTheme($event ? 'dark' : 'light')"
        @choose-client="runPicker(chooseDeploymentClient, 'client')"
        @choose-data="runPicker(chooseDeploymentData, 'data')"
        @add-existing="runPicker(addExistingSave, 'existing')"
        @select-save="selectSave"
        @new-save="toggleNewSave"
        @name-update="updateName"
        @skip-update="updateSkip"
        @submit="submit"
        @retry="retry"
        @back="emit('back')"
    />
</template>
