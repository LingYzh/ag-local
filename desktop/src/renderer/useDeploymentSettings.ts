import { computed, onMounted, onUnmounted, ref, type Ref } from 'vue';
import type { DeploymentSetupStatus } from '../shared/deployment-contracts';
import type { ApClientSettingsModel, ApSaveManagerModel } from './ui';
import {
    addExistingSave, cancelDeploymentClient, chooseDeploymentClient, chooseDeploymentData,
    getDeploymentSetup, prepareDeployment, refreshDeploymentMetadata, saveDeploymentClient,
} from './api/deployment';

type Operation = 'loading' | 'choose-client' | 'save-client' | 'cancel-client' | 'choose-data' | 'add-existing' | 'prepare';
type Area = 'client' | 'save';

function errorText(cause: unknown): string {
    const code = cause && typeof cause === 'object' && 'code' in cause ? cause.code : null;
    if (code === 'DEPLOYMENT_BUSY' || code === 'DEPLOYMENT_SERVICE_RUNNING') return '请先退出客户端并停止本地服务，再更改设置。';
    if (code === 'DEPLOYMENT_SAVE_DUPLICATE') return '这个存档已在列表中，可以直接选择使用。';
    if (code === 'DEPLOYMENT_ALREADY_CONFIGURED') return '当前已使用这个存档。';
    if (code === 'DEPLOYMENT_COMMIT_FAILED') return '配置已保存，请在服务总览刷新状态。';
    if (code === 'DEPLOYMENT_CLIENT_REQUIRED') return '请先在环境与存档页选择并保存客户端目录。';
    if (code === 'DEPLOYMENT_SAVE_UNKNOWN') return '存档暂不可用，请刷新列表或重新添加。';
    if (code === 'DEPLOYMENT_PENDING_MISMATCH') return '请恢复上次准备时的选项再重试。';
    if (code === 'DEPLOYMENT_CLIENT_UNSUPPORTED') return '未识别为受支持的客户端，请选择完整的官服游戏目录。';
    return '设置未能完成，请检查所选目录和存档后重试。';
}

export function useDeploymentSettings(canEdit: Readonly<Ref<boolean>>, onApplied: () => void) {
    const status = ref<DeploymentSetupStatus | null>(null);
    const operation = ref<Operation | null>(null);
    const failure = ref<string | null>(null);
    const failureArea = ref<Area | null>(null);
    const failureOperation = ref<Operation | null>(null);
    const isCreating = ref(false);
    const newSaveName = ref('本地存档');
    const skipPrologue = ref(false);
    const busy = computed(() => operation.value !== null);
    let disposed = false;
    let generation = 0;
    let progressTimer: ReturnType<typeof setInterval> | undefined;
    let polling = false;

    const clientModel = computed<ApClientSettingsModel>(() => ({
        directory: status.value?.clientDirectory ?? null,
        versionLabel: status.value?.clientVersion ?? null,
        pendingDirectory: status.value?.pendingClientDirectory ?? null,
        pendingVersionLabel: status.value?.pendingClientVersion ?? null,
        state: operation.value === 'choose-client' ? 'checking'
            : operation.value === 'save-client' ? 'saving'
                : failure.value && failureArea.value === 'client' ? 'failed' : 'idle',
        errorText: failureArea.value === 'client' ? failure.value : null,
        canEdit: canEdit.value && !busy.value && !status.value?.busy && !status.value?.pendingPreparation,
        hint: status.value?.pendingPreparation ? '请先在环境与存档完成上次创建，再更改客户端目录。'
            : busy.value && !['choose-client', 'save-client'].includes(operation.value ?? '')
            ? '正在处理其他设置，请稍候。' : null,
    }));
    const saveModel = computed<ApSaveManagerModel>(() => ({
        saves: (status.value?.saves ?? []).map(save => ({
            id: save.id,
            name: save.origin === 'inherited' ? '本地继承存档' : save.name,
            level: save.level,
            nickname: save.nickname,
            updatedLabel: save.lastUsedLabel || null,
            isActive: status.value?.activeSaveId === save.id,
        })),
        isCreating: isCreating.value || !!status.value?.pendingPreparation,
        newSaveName: status.value?.pendingPreparation?.name ?? newSaveName.value,
        skipPrologue: status.value?.pendingPreparation?.skipPrologue ?? skipPrologue.value,
        pendingPreparation: status.value?.pendingPreparation,
        dataDirectory: status.value?.dataDirectory ?? null,
        busy: !!operation.value && operation.value !== 'loading' && !operation.value.includes('client'),
        loading: operation.value === 'loading',
        canEdit: canEdit.value && !busy.value && !status.value?.busy,
        progress: operation.value === 'prepare' || failureArea.value === 'save'
            ? status.value?.progress ?? undefined : undefined,
        stage: operation.value === 'loading' ? '正在读取存档信息' : status.value?.stage,
        errorText: failureArea.value === 'save' ? failure.value : null,
        hint: busy.value || status.value?.busy ? '正在处理本机设置，请稍候。' : null,
    }));

    function stopProgressPolling(): void {
        clearInterval(progressTimer);
        progressTimer = undefined;
    }
    function pollProgress(owner: number): void {
        progressTimer = setInterval(() => {
            if (disposed || polling || generation !== owner || !['prepare', 'save-client'].includes(operation.value ?? '')) return;
            polling = true;
            getDeploymentSetup().then(value => {
                if (!disposed && generation === owner && operation.value) status.value = value;
            }).catch(() => {}).finally(() => { polling = false; });
        }, 1000);
    }
    async function perform(
        kind: Operation, area: Area, request: () => Promise<DeploymentSetupStatus>, applied = false,
    ): Promise<void> {
        if (disposed || busy.value || (kind !== 'loading' && !canEdit.value)) return;
        operation.value = kind;
        if (kind !== 'loading' || failureOperation.value === 'loading') {
            failure.value = null;
            failureArea.value = null;
            failureOperation.value = null;
        }
        const owner = ++generation;
        if (status.value && kind !== 'loading') status.value = { ...status.value, progress: null, stage: null };
        if (kind === 'prepare' || kind === 'save-client') pollProgress(owner);
        try {
            const value = await request();
            if (disposed || owner !== generation) return;
            status.value = value;
            if (kind === 'prepare') isCreating.value = false;
            if (applied) onApplied();
        } catch (cause) {
            if (disposed || owner !== generation) return;
            failure.value = errorText(cause);
            failureArea.value = area;
            failureOperation.value = kind;
            try {
                const value = await getDeploymentSetup();
                if (!disposed && owner === generation) status.value = value;
            } catch { /* Preserve the visible last state when status is unavailable. */ }
            if (applied) onApplied();
        } finally {
            if (owner === generation) {
                stopProgressPolling();
                if (!disposed) operation.value = null;
            }
        }
    }

    function refresh(): Promise<void> {
        return perform('loading', 'save', refreshDeploymentMetadata);
    }
    function load(): Promise<void> {
        return perform('loading', 'save', getDeploymentSetup);
    }
    function chooseClient(): Promise<void> {
        return perform('choose-client', 'client', chooseDeploymentClient);
    }
    function saveClient(): Promise<void> {
        return perform('save-client', 'client', saveDeploymentClient, true);
    }
    function cancelClient(): Promise<void> {
        return perform('cancel-client', 'client', cancelDeploymentClient);
    }
    function chooseData(): Promise<void> {
        return perform('choose-data', 'save', chooseDeploymentData);
    }
    function addExisting(): Promise<void> {
        return perform('add-existing', 'save', addExistingSave);
    }
    function createSave(): Promise<void> {
        const pending = status.value?.pendingPreparation;
        const name = (pending?.name ?? newSaveName.value).trim();
        if (!name) return Promise.resolve();
        return perform('prepare', 'save', () => prepareDeployment({ mode: 'new', name, skipPrologue: pending?.skipPrologue ?? skipPrologue.value }), true);
    }
    function activateSave(id: string): Promise<void> {
        if (id === status.value?.activeSaveId) return Promise.resolve();
        return perform('prepare', 'save', () => prepareDeployment({ mode: 'existing', saveId: id }), true);
    }
    function toggleCreate(): void {
        if (busy.value || !canEdit.value) return;
        isCreating.value = !isCreating.value;
        failure.value = null;
        failureArea.value = null;
        if (isCreating.value) {
            newSaveName.value = '本地存档';
            skipPrologue.value = false;
        }
    }
    function updateName(value: string): void {
        if (!busy.value && canEdit.value) newSaveName.value = value;
    }
    function updateSkip(value: boolean): void {
        if (!busy.value && canEdit.value) skipPrologue.value = value;
    }

    onMounted(() => { void load(); });
    onUnmounted(() => {
        disposed = true;
        generation += 1;
        stopProgressPolling();
    });
    return { status, busy, clientModel, saveModel, refresh, load, chooseClient, saveClient, cancelClient,
        chooseData, addExisting, createSave, activateSave, toggleCreate, updateName, updateSkip };
}
