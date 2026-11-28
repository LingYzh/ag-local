<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import { UApp } from '@lingyzh/ui';
import { AgInventorySummary, AgSaveBackupPanel, AgTabs, ApButton, ApClientSettings, ApGmOrderShop, ApGmWorkspace, ApNotice, ApRequestLog, ApSaveManager, ApServiceConsole } from './ui';
import type { ApServiceConsoleState, ApServiceEvent, GmHistoryEntry, GmSubmitPayload } from './ui';
import { callDesktop } from './api/desktop';
import { getLocalRequests } from './api/request-log';
import { gmOrderCatalog as fetchGmOrderCatalog, gmOrderPurchase, gmSend, gmView } from './api/gm';
import { GmOperationIdTracker } from './api/gm-operation';
import { GmOrderOperationStore } from './api/gm-order-operation';
import type { GmOrderPendingOperation } from './api/gm-order-operation';
import type { FoundationFault } from '../shared/contracts';
import type { LocalGameStatus } from '../shared/local-game-contracts';
import type { LocalClientStatus } from '../shared/local-client-contracts';
import { REQUEST_LOG_CACHE_LIMIT, REQUEST_LOG_PAGE_LIMIT } from '../shared/request-log-contracts';
import type { RequestLogEntry } from '../shared/request-log-contracts';
import { gmErrorDetail, isPositiveSafeInteger } from '../shared/gm-contracts';
import type { GmReceipt, GmSendPayload, GmView } from '../shared/gm-contracts';
import { gmOrderErrorDetail } from '../shared/gm-order-contracts';
import type { GmOrderCatalog, GmOrderReceipt } from '../shared/gm-order-contracts';
import FoundationView from './FoundationView.vue';
import { useDeploymentSettings } from './useDeploymentSettings';
import type { SaveBackupInspection } from '../shared/save-backup-contracts';
import { isSaveInventory, type SaveInventory } from '../shared/save-inventory-contracts';

const emit = defineEmits<{
    components: []
    configure: []
}>();
const status = ref<LocalGameStatus | null>(null);
const client = ref<LocalClientStatus | null>(null);
const clientError = ref<FoundationFault | null>(null);
const launchingClient = ref(false);
const dark = ref(false);
const busy = ref('');
const error = ref<FoundationFault | null>(null);
const statusReadError = ref<FoundationFault | null>(null);
const clientReadError = ref<FoundationFault | null>(null);
const logsError = ref<string | null>(null);
const logsBusy = ref(false);
const gmSnapshot = ref<GmView | null>(null);
const gmBusy = ref(false);
const gmError = ref<string | null>(null);
const gmSuccess = ref<string | null>(null);
const gmOrderLoading = ref(false);
const gmOrderBusy = ref(false);
const gmOrderCatalogView = ref<GmOrderCatalog | null>(null);
const gmOrderPendingOperations = ref<GmOrderPendingOperation[]>([]);
const gmOrderLastReceipt = ref<GmOrderReceipt | null>(null);
const gmOrderError = ref<string | null>(null);
const gmOrderSuccess = ref<string | null>(null);
const gmPanel = ref<'workbench' | 'orders'>('workbench');
const gmOrderCatalogOwner = ref<string | null>(null);
const gmOrderCatalogSaveKey = ref<string | null>(null);
const gmOrderStoreUsable = ref(false);
const gmPanelTabs = [
    { id: 'workbench', label: 'GM 工作台', code: 'GM' },
    { id: 'orders', label: '离线商城', code: 'ORDER' },
];
const backupBusy = ref(false);
const backupPhase = ref<string | null>(null);
const backupError = ref<string | null>(null);
const backupSuccess = ref<string | null>(null);
const backupInspection = ref<SaveBackupInspection | null>(null);
const inventory = ref<SaveInventory | null>(null);
const inventoryBusy = ref(false);
const inventoryError = ref<string | null>(null);
let inventoryGeneration = 0;
const requestEntries = ref<RequestLogEntry[]>([]);
const requestCursor = ref(0);
const requestInstanceId = ref<string | null>(null);
const requestDropped = ref(0);
const requestLoading = ref(false);
const requestFollowPaused = ref(false);
const requestPageVisible = ref(false);
const requestLogError = ref<string | null>(null);
const requestUpdatedAt = ref<string | null>(null);
let disposed = false;
let polling = false;
let timer: ReturnType<typeof setInterval> | undefined;
let requestTimer: ReturnType<typeof setInterval> | undefined;
let requestGeneration = 0;
let requestTailPending = false;
let gmViewOwner: string | null = null;
let gmLoadedOwner: string | null = null;
let gmLoadingOwner: string | null = null;
let gmOperationIds = new GmOperationIdTracker(() => crypto.randomUUID());
let gmOrderStoreKey: string | null = null;
let gmOrderStore: GmOrderOperationStore | null = null;
let gmOrderGeneration = 0;

const snapshot = computed(() => status.value?.snapshot ?? null);
const save = computed(() => status.value?.save ?? snapshot.value?.save ?? null);
const localGameReady = computed(() => {
    const current = status.value;
    return current?.state === 'READY' && current.serviceReady;
});
const gmWorkspaceReady = computed(() => localGameReady.value
    && !!status.value?.ownerId
    && gmViewOwner === status.value.ownerId
    && gmSnapshot.value !== null);
const gmControlBusy = computed(() => gmBusy.value || gmOrderLoading.value || gmOrderBusy.value);
const gmOrderPurchaseReady = computed(() => localGameReady.value
    && !!status.value?.ownerId
    && !!deploymentStatus.value?.activeSaveId
    && gmOrderCatalogOwner.value === status.value.ownerId
    && gmOrderCatalogSaveKey.value === deploymentStatus.value.activeSaveId
    && gmOrderStoreUsable.value);
const gmItems = computed(() => (gmSnapshot.value?.items ?? []).map(item => ({
    id: String(item.id),
    name: item.name,
    category: item.category,
    categoryName: item.category_name,
})));
const gmCharacters = computed(() => (gmSnapshot.value?.characters ?? []).map(character => ({ id: String(character.id), name: character.name })));
const gmHistory = computed<GmHistoryEntry[]>(() => (gmSnapshot.value?.history ?? []).map(entry => ({
    id: String(entry.id),
    kind: entry.kind,
    title: entry.title,
    createdAt: entry.createdAt * 1000,
    delivery: entry.delivery,
})));
const viewState = computed<ApServiceConsoleState>(() => {
    if (status.value?.state === 'READY' && status.value.serviceReady) return 'running';
    if (status.value?.state === 'DRAINING') return 'stopping';
    if (status.value?.state === 'PREFLIGHT') {
        return ['checking', 'preparing'].includes(status.value.phase ?? '') ? 'checking' : 'starting';
    }
    if (status.value?.state === 'FAILED') return 'failed';
    return 'stopped';
});
const canConfigure = computed(() => {
    const serviceState = status.value?.state;
    const serviceIsIdle = serviceState === 'CREATED' || serviceState === 'STOPPED' || serviceState === 'FAILED';
    const clientIsActive = !client.value
        || client.value.blocksServiceShutdown
        || ['checking', 'credentials', 'launching', 'running', 'unknown'].includes(client.value.state);
    return !!status.value
        && serviceIsIdle
        && !clientIsActive
        && !busy.value
        && !gmControlBusy.value
        && !backupBusy.value
        && !inventoryBusy.value
        && !launchingClient.value;
});
const settings = useDeploymentSettings(canConfigure, () => { poll(); });
const { status: deploymentStatus, clientModel, saveModel, busy: settingsBusy } = settings;
const activeSaveName = computed(() => saveModel.value.saves.find(entry => entry.isActive)?.name ?? null);

function syncGmOrderStore(): void {
    const state = gmOrderStore?.snapshot() ?? null;
    gmOrderPendingOperations.value = state?.pending ?? [];
    gmOrderLastReceipt.value = state?.lastReceipt ?? null;
    gmOrderStoreUsable.value = !!gmOrderStore?.isUsable;
}

function bindGmOrderStore(saveKey: string | null): void {
    if (gmOrderStoreKey === saveKey) return;
    gmOrderStoreKey = saveKey;
    gmOrderStore = null;
    if (saveKey) {
        try {
            gmOrderStore = new GmOrderOperationStore(saveKey, window.localStorage, () => crypto.randomUUID());
        } catch {
            gmOrderStore = null;
        }
    }
    syncGmOrderStore();
    gmOrderError.value = saveKey && !gmOrderStoreUsable.value
        ? gmOrderErrorDetail('order-storage-unavailable')
        : null;
}

watch(() => deploymentStatus.value?.activeSaveId, (id, previous) => {
    if (id === previous) return;
    gmError.value = null;
    gmSuccess.value = null;
    backupInspection.value = null;
    backupError.value = null;
    backupSuccess.value = null;
    inventory.value = null;
    inventoryError.value = null;
    inventoryGeneration += 1;
    gmOrderGeneration += 1;
    gmOrderCatalogView.value = null;
    gmOrderCatalogOwner.value = null;
    gmOrderCatalogSaveKey.value = null;
    gmOrderLoading.value = false;
    gmOrderBusy.value = false;
    gmOrderSuccess.value = null;
    bindGmOrderStore(id ?? null);
    gmOperationIds = new GmOperationIdTracker(() => crypto.randomUUID());
});
async function refreshInventory(): Promise<void> {
    if (inventoryBusy.value || backupBusy.value || settingsBusy.value) return;
    const saveId = deploymentStatus.value?.activeSaveId;
    if (!saveId) return;
    const generation = ++inventoryGeneration;
    inventoryBusy.value = true;
    inventoryError.value = null;
    try {
        const result = await callDesktop('getSaveInventory');
        if (disposed || generation !== inventoryGeneration || deploymentStatus.value?.activeSaveId !== saveId) return;
        if (!isSaveInventory(result) || result.saveId !== saveId) throw new Error('INVENTORY_SAVE_CHANGED');
        inventory.value = result;
    } catch {
        if (!disposed && generation === inventoryGeneration) {
            inventory.value = null;
            inventoryError.value = '当前存档资产读取未完成，请稍后重试。';
        }
    } finally { inventoryBusy.value = false; }
}
async function backupOperation(method: 'exportSaveBackup' | 'chooseSaveBackup' | 'restoreSaveBackup' | 'clearSaveBackup'): Promise<void> {
    if (backupBusy.value || inventoryBusy.value || settingsBusy.value) return;
    const saveId = deploymentStatus.value?.activeSaveId;
    backupBusy.value = true;
    backupError.value = null;
    backupSuccess.value = null;
    backupPhase.value = ({ exportSaveBackup: '正在导出并校验备份', chooseSaveBackup: '正在检查备份文件',
        restoreSaveBackup: '正在恢复独立存档并核对配置', clearSaveBackup: '正在清除备份选择' })[method];
    if (method === 'chooseSaveBackup' || method === 'clearSaveBackup') backupInspection.value = null;
    try {
        const result = await callDesktop(method);
        if (disposed) return;
        if (result.restoredSaveId) { await settings.refresh(); await poll(); }
        else if (deploymentStatus.value?.activeSaveId !== saveId) return;
        backupInspection.value = result.inspection;
        if (result.inspection && !result.inspection.verified) {
            backupError.value = '备份文件完整，但存档规则与当前运行版本不兼容，暂不能恢复。';
        }
        if (result.exportedFileLabel) backupSuccess.value = `备份已导出并通过校验：${result.exportedFileLabel}`;
        if (result.restoredSaveId) backupSuccess.value = '已恢复为独立存档并切换，原存档仍保留在列表中。';
    } catch {
        if (!disposed) backupError.value = '备份操作未完成。请检查所选文件，并在退出客户端、停止服务后重试。';
    } finally { backupBusy.value = false; backupPhase.value = null; }
}
const eventLabels: Record<string, [string, string]> = {
    configured: ['本机配置已核对', '已读取当前运行配置和存档摘要。'],
    configuration_invalid: ['运行配置需要检查', '当前启动配置未通过校验，请检查环境后刷新。'],
    save_unavailable: ['存档暂时不可用', '存档摘要读取失败，请检查环境后刷新。'],
    checking: ['正在检查运行环境', '核对本机配置与已批准的启动文件。'],
    preparing: ['正在准备服务实例', '校验运行环境，并为本次服务创建独立绑定。'],
    starting: ['正在启动游戏服务', '等待服务确认身份与本机接口健康状态。'],
    binding: ['正在更新客户端绑定', '保留账号和存档，将客户端连接到本次实例。'],
    ready: ['游戏服务已就绪', '可单独点击“启动客户端”进入游戏。'],
    status: ['状态核对完成', '服务身份、健康状态与存档摘要已更新。'],
    stopping: ['正在正常停止服务', '等待当前实例完成退出并释放监听。'],
    stopped: ['服务已停止', '本地游戏进度已保留，可以再次启动服务。'],
    failed: ['服务操作需要处理', '查看错误提示，处理后重新检查或启动。'],
};
const events = computed<ApServiceEvent[]>(() => (status.value?.events ?? []).map(event => {
    const key = event.code.replace(/^LOCAL_GAME_(?:PROGRESS_)?/, '').toLowerCase();
    const [title, detail] = eventLabels[key] ?? ['服务状态更新', '本次运行状态已更新。'];
    return { id: event.id, time: formatTime(event.at), level: event.level, title, detail };
}).reverse());
const endpoints = computed(() => (snapshot.value?.listeners ?? []).map(listener => ({
    id: listener.capability,
    label: ({ sdk: 'SDK', gateway: '网关', authentication: '游戏认证', battle_udp: '战斗 UDP' })[listener.capability],
    address: `${listener.capability === 'sdk' ? 'http' : listener.capability === 'battle_udp' ? 'udp' : 'tcp'}://${listener.address}:${listener.port}`,
    ready: listener.ready && status.value?.state === 'READY',
})));
const uptime = computed(() => {
    if (status.value?.state !== 'READY' || !snapshot.value) return '—';
    const seconds = Math.max(0, Math.floor((Date.now() - Date.parse(snapshot.value.startedAt)) / 1000));
    return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
        .map(value => String(value).padStart(2, '0')).join(':');
});

function formatTime(value: string | null | undefined): string {
    if (!value || !Number.isFinite(Date.parse(value))) return '—';
    return new Date(value).toLocaleTimeString('zh-CN', { hour12: false });
}

function isReadyStatus(value: LocalGameStatus | null): value is LocalGameStatus {
    if (!value) return false;
    return value.state === 'READY' && value.serviceReady && typeof value.ownerId === 'string';
}

function applyStatus(value: LocalGameStatus): void {
    const previousState = status.value?.state;
    status.value = value;
    const instanceId = value.snapshot?.instanceId ?? null;
    if (instanceId && instanceId !== requestInstanceId.value) {
        requestGeneration += 1;
        requestInstanceId.value = instanceId;
        requestEntries.value = [];
        requestCursor.value = 0;
        requestDropped.value = 0;
        requestLoading.value = false;
        requestLogError.value = null;
        requestUpdatedAt.value = null;
        requestFollowPaused.value = false;
        requestTailPending = false;
    }
    updateRequestPolling();
    if (['STOPPED', 'FAILED'].includes(value.state) && previousState !== value.state && requestPageVisible.value) {
        requestTailPending = true;
        void refreshRequestLog();
    }
    const owner = isReadyStatus(value) ? value.ownerId : null;
    if (owner === null) {
        if (!gmControlBusy.value) {
            gmSnapshot.value = null;
            gmViewOwner = null;
            gmLoadedOwner = null;
            gmOrderGeneration += 1;
            gmOrderCatalogView.value = null;
            gmOrderCatalogOwner.value = null;
            gmOrderCatalogSaveKey.value = null;
        }
        return;
    }
    if (gmViewOwner !== null && gmViewOwner !== owner) {
        gmSnapshot.value = null;
        gmViewOwner = null;
        gmSuccess.value = null;
    }
    if (gmOrderCatalogOwner.value !== null && gmOrderCatalogOwner.value !== owner) {
        gmOrderGeneration += 1;
        gmOrderCatalogView.value = null;
        gmOrderCatalogOwner.value = null;
        gmOrderCatalogSaveKey.value = null;
        gmOrderSuccess.value = null;
    }
    if (!gmControlBusy.value && gmLoadedOwner !== owner && gmLoadingOwner !== owner) {
        void loadGmView(owner);
    }
}

function safeRequestLogError(cause: unknown): string {
    const code = cause && typeof cause === 'object' && 'code' in cause
        ? (cause as { code?: unknown }).code
        : null;
    if (code === 'SERVICE_BUSY') return '本地服务正在完成其他操作，请稍后刷新。';
    if (code === 'LOCAL_GAME_REQUEST_TIMEOUT') return '本地服务暂未返回流水，请稍后重试。';
    if (code === 'LOCAL_GAME_CONTROL_INVALID' || code === 'LOCAL_GAME_PIPE_CLOSED'
        || code === 'LOCAL_GAME_IDENTITY_UNVERIFIED' || code === 'LOCAL_GAME_PROCESS_EXITED') {
        return '本地服务控制通道暂不可用，请刷新服务状态后重试。';
    }
    if (code === 'LOCAL_REQUEST_RESPONSE_INVALID') return '请求流水响应未通过结构校验。';
    return '请求流水暂不可用，请稍后刷新。';
}

async function refreshRequestLog(): Promise<void> {
    const instanceId = requestInstanceId.value;
    if (disposed || requestLoading.value || !instanceId) return;
    requestTailPending = false;
    const generation = requestGeneration;
    requestLoading.value = true;
    requestLogError.value = null;
    try {
        for (let index = 0; index < REQUEST_LOG_CACHE_LIMIT / REQUEST_LOG_PAGE_LIMIT + 1; index += 1) {
            const previousCursor = requestCursor.value;
            const page = await getLocalRequests({ after: previousCursor, limit: REQUEST_LOG_PAGE_LIMIT });
            if (disposed || generation !== requestGeneration || instanceId !== requestInstanceId.value) return;
            if (page.entries.length) {
                const ids = new Set(requestEntries.value.map(entry => entry.id));
                requestEntries.value = [...requestEntries.value,
                    ...page.entries.filter(entry => entry.id > previousCursor && !ids.has(entry.id))]
                    .sort((left, right) => left.id - right.id)
                    .slice(-REQUEST_LOG_CACHE_LIMIT);
            }
            requestCursor.value = Math.max(previousCursor, page.nextCursor);
            requestDropped.value += page.dropped;
            requestUpdatedAt.value = new Date().toISOString();
            if (page.entries.length < REQUEST_LOG_PAGE_LIMIT || requestCursor.value <= previousCursor) break;
        }
    } catch (cause) {
        if (!disposed && generation === requestGeneration) requestLogError.value = safeRequestLogError(cause);
    } finally {
        if (!disposed && generation === requestGeneration) {
            requestLoading.value = false;
            if (requestTailPending) void refreshRequestLog();
        }
    }
}

function updateRequestPolling(): void {
    if (requestPageVisible.value && !requestFollowPaused.value && localGameReady.value && !disposed) {
        if (requestTimer === undefined) requestTimer = setInterval(() => { void refreshRequestLog(); }, 1000);
        return;
    }
    clearInterval(requestTimer);
    requestTimer = undefined;
}

function setRequestPageVisible(visible: boolean): void {
    requestPageVisible.value = visible;
    updateRequestPolling();
    if (visible) void refreshRequestLog();
}

function setRequestFollowPaused(paused: boolean): void {
    requestFollowPaused.value = paused;
    updateRequestPolling();
}

function safeGmError(cause: unknown): string {
    const code = cause && typeof cause === 'object' && 'code' in cause
        ? (cause as { code?: unknown }).code
        : null;
    if (typeof code === 'string' && code.startsWith('gm-')) return gmErrorDetail(code);
    if (code === 'SERVICE_BUSY') return '本地服务正在执行其他操作，请稍后重试。';
    if (code === 'LOCAL_GAME_IDENTITY_UNVERIFIED' || code === 'LOCAL_GAME_REQUEST_TIMEOUT'
        || code === 'LOCAL_GAME_CONTROL_INVALID' || code === 'LOCAL_GAME_PIPE_CLOSED'
        || code === 'LOCAL_GAME_PROCESS_EXITED') {
        return '本地服务控制通道暂不可用，请刷新服务状态后重试。';
    }
    return 'GM 工作台暂不可用，请确认本地服务已就绪后重试。';
}

function safeGmOrderError(cause: unknown): string {
    const code = cause && typeof cause === 'object' && 'code' in cause
        ? (cause as { code?: unknown }).code
        : null;
    if (typeof code === 'string' && code.startsWith('order-')) return gmOrderErrorDetail(code);
    if (code === 'SERVICE_BUSY') return '本地服务正在完成其他 GM 操作，请稍后刷新或重试。';
    if (code === 'LOCAL_GAME_IDENTITY_UNVERIFIED' || code === 'LOCAL_GAME_REQUEST_TIMEOUT'
        || code === 'LOCAL_GAME_CONTROL_INVALID' || code === 'LOCAL_GAME_PIPE_CLOSED'
        || code === 'LOCAL_GAME_PROCESS_EXITED') {
        return '订单结果暂未确认；再次点击会沿用原操作编号，请先刷新服务状态。';
    }
    return '离线商品商城暂不可用，请确认本地服务已就绪后刷新目录。';
}

async function fetchGmView(owner: string): Promise<GmView> {
    const value = await gmView();
    if (disposed || !isReadyStatus(status.value) || status.value.ownerId !== owner) {
        throw { code: 'gm-not-ready' };
    }
    gmSnapshot.value = value;
    gmViewOwner = owner;
    gmLoadedOwner = owner;
    gmError.value = null;
    return value;
}

async function loadGmView(owner: string): Promise<void> {
    if (gmControlBusy.value || gmLoadingOwner === owner) return;
    gmBusy.value = true;
    gmLoadingOwner = owner;
    gmError.value = null;
    try {
        await fetchGmView(owner);
    } catch (cause) {
        if (!disposed && status.value?.ownerId === owner) {
            gmSnapshot.value = null;
            gmViewOwner = null;
            gmError.value = safeGmError(cause);
        }
    } finally {
        if (gmLoadingOwner === owner) gmLoadingOwner = null;
        if (gmLoadedOwner !== owner && status.value?.ownerId === owner) gmLoadedOwner = owner;
        gmBusy.value = false;
    }
}

async function loadGmOrderCatalog(): Promise<void> {
    if (gmOrderLoading.value || gmOrderBusy.value || disposed) return;
    const owner = status.value?.ownerId;
    const saveKey = deploymentStatus.value?.activeSaveId ?? null;
    if (busy.value || settingsBusy.value || gmBusy.value) {
        gmOrderError.value = '本地 GM 控制通道正在处理其他操作，请稍后刷新目录。';
        return;
    }
    if (!owner || !localGameReady.value || !saveKey) {
        gmOrderError.value = '请先启动本地服务并选择当前存档，再刷新商品目录。';
        return;
    }
    if (gmOrderStoreKey !== saveKey) bindGmOrderStore(saveKey);
    const generation = ++gmOrderGeneration;
    gmOrderLoading.value = true;
    gmOrderError.value = null;
    gmOrderCatalogView.value = null;
    gmOrderCatalogOwner.value = null;
    gmOrderCatalogSaveKey.value = null;
    try {
        const catalog = await fetchGmOrderCatalog();
        if (disposed || generation !== gmOrderGeneration || status.value?.ownerId !== owner
            || deploymentStatus.value?.activeSaveId !== saveKey || !localGameReady.value) return;
        gmOrderCatalogView.value = catalog;
        gmOrderCatalogOwner.value = owner;
        gmOrderCatalogSaveKey.value = saveKey;
    } catch (cause) {
        if (!disposed && generation === gmOrderGeneration) gmOrderError.value = safeGmOrderError(cause);
    } finally {
        if (!disposed && generation === gmOrderGeneration) gmOrderLoading.value = false;
    }
}

function refreshGmOrderCatalog(): void {
    void loadGmOrderCatalog();
}

watch(gmPanel, section => {
    if (section === 'orders' && !gmOrderCatalogView.value) void loadGmOrderCatalog();
});

watch(gmBusy, value => {
    if (!value && gmPanel.value === 'orders' && !gmOrderCatalogView.value && !gmOrderLoading.value) {
        void loadGmOrderCatalog();
    }
});

watch([busy, settingsBusy], ([serviceBusy, settingsBusyNow]) => {
    if (!serviceBusy && !settingsBusyNow && gmPanel.value === 'orders'
        && !gmOrderCatalogView.value && !gmOrderLoading.value) {
        void loadGmOrderCatalog();
    }
});

function getOrderErrorCode(cause: unknown): string | null {
    if (!cause || typeof cause !== 'object' || !('code' in cause)) return null;
    const code = (cause as { code?: unknown }).code;
    return typeof code === 'string' ? code : null;
}

function orderFailureIsFinal(code: string | null): boolean {
    return code === 'order-invalid-request' || code === 'order-revision-conflict'
        || code === 'order-product-unsupported' || code === 'order-coupon-unavailable'
        || code === 'order-limit-reached';
}

function orderReceiptMessage(receipt: GmOrderReceipt, saved: boolean): string {
    const outcome = receipt.duplicate ? '已核对此前订单已完成' : '离线订单已完成';
    const persisted = saved ? '订单回执和操作编号已保存。' : '回执已收到，但本地未能更新操作记录；再次点击会沿用原编号。';
    return `${outcome}，本地发放 ${receipt.delivery === 'online' ? '已生效' : '已入账，下次登录可见'}，实际扣款为 ¥0.00。${persisted}`;
}

async function purchaseGmOrder(productId: number): Promise<void> {
    const owner = status.value?.ownerId;
    const saveKey = deploymentStatus.value?.activeSaveId ?? null;
    const catalog = gmOrderCatalogView.value;
    const store = gmOrderStore;
    if (gmControlBusy.value || !owner || !saveKey || !catalog || !store || !gmOrderPurchaseReady.value) return;
    const product = catalog.products.find(entry => entry.productId === productId);
    const existing = store.pendingFor(productId);
    if (!existing && !product) {
        gmOrderError.value = '该商品不在当前目录中，请刷新后重试。';
        return;
    }
    if (!existing && product?.remaining === 0) {
        gmOrderError.value = gmOrderErrorDetail('order-limit-reached');
        return;
    }

    let pending: ReturnType<GmOrderOperationStore['prepare']>;
    try {
        pending = store.prepare(productId, existing?.expectedRevision ?? catalog.revision);
        if (gmOrderStore === store) syncGmOrderStore();
    } catch (cause) {
        gmOrderError.value = safeGmOrderError(cause);
        return;
    }

    gmOrderBusy.value = true;
    gmOrderError.value = null;
    gmOrderSuccess.value = null;
    let refreshCatalog = false;
    try {
        const receipt = await gmOrderPurchase({
            orderId: pending.orderId,
            productId: pending.productId,
        });
        const saved = store.confirm(receipt);
        if (gmOrderStore === store) {
            syncGmOrderStore();
            gmOrderLastReceipt.value = receipt;
        }
        gmOrderSuccess.value = orderReceiptMessage(receipt, saved);
        if (gmOrderStore === store) {
            gmOrderCatalogView.value = null;
            gmOrderCatalogOwner.value = null;
            gmOrderCatalogSaveKey.value = null;
            refreshCatalog = true;
        }
        try {
            const refreshedStatus = await callDesktop('refreshLocalService');
            if (!disposed && deploymentStatus.value?.activeSaveId === saveKey) applyStatus(refreshedStatus);
        } catch {
            if (!disposed && gmOrderStore === store) {
                gmOrderSuccess.value = `${gmOrderSuccess.value}存档状态刷新未完成，可稍后手动刷新。`;
            }
        }
    } catch (cause) {
        const code = getOrderErrorCode(cause);
        if (orderFailureIsFinal(code)) {
            store.discardKnownFailure(pending.orderId);
            if (gmOrderStore === store) syncGmOrderStore();
            refreshCatalog = true;
        }
        if (!disposed && gmOrderStore === store) gmOrderError.value = safeGmOrderError(cause);
    } finally {
        gmOrderBusy.value = false;
    }
    if (refreshCatalog && !disposed && deploymentStatus.value?.activeSaveId === saveKey
        && status.value?.ownerId === owner && localGameReady.value) {
        await loadGmOrderCatalog();
    }
}

function refreshGmView(): void {
    const owner = status.value?.ownerId;
    if (gmControlBusy.value || !owner || !localGameReady.value) {
        if (!localGameReady.value) gmError.value = '本地存档尚未就绪，服务启动后即可刷新目录。';
        return;
    }
    gmLoadedOwner = null;
    void loadGmView(owner);
}

function parseCatalogId(value: string): number | null {
    if (!/^[1-9]\d*$/.test(value)) return null;
    const parsed = Number(value);
    return isPositiveSafeInteger(parsed) ? parsed : null;
}

function toGmPayload(value: GmSubmitPayload): GmSendPayload | null {
    if (value.kind === 'mail') {
        const attachments = value.attachments.map(attachment => {
            const id = parseCatalogId(attachment.id);
            return id === null ? null : { id, num: attachment.num };
        });
        if (attachments.some(attachment => attachment === null)) return null;
        return {
            kind: 'mail',
            title: value.title,
            sender: value.sender,
            body: value.body,
            expiryDays: value.expiryDays,
            attachments: attachments as Array<{ id: number; num: number }>,
        };
    }
    const characterId = parseCatalogId(value.characterId);
    return characterId === null ? null : { kind: 'message', characterId, body: value.body };
}

function payloadIsInView(value: GmSendPayload, current: GmView): boolean {
    if (value.kind === 'mail') return value.attachments.every(attachment => current.items.some(item => item.id === attachment.id));
    return current.characters.some(character => character.id === value.characterId);
}

function receiptMessage(receipt: GmReceipt): string {
    if (receipt.duplicate) return '已确认此前操作已接收；草稿仍保留，相同操作不会重复投递。';
    const label = receipt.kind === 'mail' ? '邮件' : '修正者消息';
    const delivery = receipt.delivery === 'online' ? '已在线送达' : '将在下次登录时送达';
    return `${label}${delivery}，本地发送记录已更新。草稿已保留，再次发送需重新点击。`;
}

async function submitGm(value: GmSubmitPayload): Promise<void> {
    const owner = status.value?.ownerId;
    const current = gmSnapshot.value;
    const payload = toGmPayload(value);
    if (gmControlBusy.value || !owner || !gmWorkspaceReady.value || !current || !payload) {
        gmError.value = payload ? '本地存档目录尚未就绪，请刷新后重试。' : '选中的目录编号无效，请重新选择。';
        return;
    }
    if (!payloadIsInView(payload, current)) {
        gmError.value = value.kind === 'mail'
            ? '附件物品已不在当前目录，请刷新后重新选择。'
            : '发信修正者已不在当前目录，请刷新后重新选择。';
        return;
    }

    const operationId = gmOperationIds.forPayload(payload);
    gmBusy.value = true;
    gmError.value = null;
    gmSuccess.value = null;
    try {
        let receipt: GmReceipt;
        try {
            receipt = await gmSend({ expectedRevision: current.revision, operationId, payload });
        } catch (cause) {
            const code = cause && typeof cause === 'object' && 'code' in cause
                ? (cause as { code?: unknown }).code
                : null;
            if (code !== 'gm-revision-conflict') throw cause;
            const refreshed = await fetchGmView(owner);
            if (!payloadIsInView(payload, refreshed)) {
                throw { code: payload.kind === 'mail' ? 'gm-item-unsupported' : 'gm-character-unsupported' };
            }
            receipt = await gmSend({ expectedRevision: refreshed.revision, operationId, payload });
        }
        if (disposed) return;
        gmSuccess.value = receiptMessage(receipt);
        gmOperationIds.confirmSuccess(operationId);
        let needsRefreshNotice = false;
        try {
            await fetchGmView(owner);
        } catch {
            gmLoadedOwner = owner;
            needsRefreshNotice = true;
        }
        try {
            const refreshedStatus = await callDesktop('refreshLocalService');
            if (!disposed) applyStatus(refreshedStatus);
        } catch {
            needsRefreshNotice = true;
        }
        if (!disposed && needsRefreshNotice) {
            gmSuccess.value = `${receiptMessage(receipt)}目录或存档状态刷新未完成，可手动刷新确认。`;
        }
    } catch (cause) {
        if (!disposed) gmError.value = safeGmError(cause);
    } finally {
        if (!disposed) gmBusy.value = false;
    }
}

function poll(): void {
    if (disposed || polling) return;
    polling = true;
    void Promise.allSettled([
        callDesktop('getLocalServiceStatus').then(value => {
            if (!disposed) { statusReadError.value = null; applyStatus(value); }
        }).catch(cause => {
            if (!disposed) statusReadError.value = cause as FoundationFault;
        }),
        callDesktop('getLocalClientStatus').then(value => {
            if (!disposed) { clientReadError.value = null; client.value = value; }
        }).catch(cause => {
            if (!disposed) clientReadError.value = cause as FoundationFault;
        }),
    ]).finally(() => { polling = false; });
}

function operate(action: 'startLocalService' | 'stopLocalService' | 'refreshLocalService'): void {
    if (busy.value || gmControlBusy.value || settingsBusy.value || backupBusy.value || inventoryBusy.value || disposed) return;
    if (action !== 'refreshLocalService' && (launchingClient.value || client.value?.blocksServiceShutdown)) return;
    if (action === 'startLocalService' && !status.value?.canStart) return;
    if (action === 'stopLocalService' && !status.value?.canStop) return;
    busy.value = action;
    error.value = null;
    void callDesktop(action).then(async value => {
        if (!disposed) {
            applyStatus(value);
            if (action === 'stopLocalService') await settings.refresh();
        }
    }).catch(cause => {
        if (!disposed) error.value = cause as FoundationFault;
    }).finally(() => {
        if (!disposed) {
            busy.value = '';
            poll();
        }
    });
}

function launchClient(): void {
    if (launchingClient.value || busy.value || gmControlBusy.value || settingsBusy.value || disposed || !client.value?.canLaunch) return;
    launchingClient.value = true;
    clientError.value = null;
    void callDesktop('launchLocalClient').then(value => {
        if (!disposed) client.value = value;
    }).catch(cause => {
        if (!disposed) clientError.value = cause as FoundationFault;
    }).finally(() => {
        if (!disposed) {
            launchingClient.value = false;
            poll();
        }
    });
}

function openLogs(): void {
    if (logsBusy.value || disposed) return;
    logsBusy.value = true;
    logsError.value = null;
    void callDesktop('openLocalServiceLogs').catch(cause => {
        if (!disposed) logsError.value = (cause as FoundationFault).detail;
    }).finally(() => { if (!disposed) logsBusy.value = false; });
}

function onFocus(): void {
    if (!busy.value && !gmControlBusy.value && !launchingClient.value && status.value?.state === 'READY') operate('refreshLocalService');
}

onMounted(() => {
    poll();
    timer = setInterval(poll, 1000);
    window.addEventListener('focus', onFocus);
});
onUnmounted(() => {
    disposed = true;
    inventoryGeneration += 1;
    requestGeneration += 1;
    clearInterval(timer);
    clearInterval(requestTimer);
    window.removeEventListener('focus', onFocus);
});
</script>

<template>
    <UApp :theme="dark ? 'dark' : 'light'">
        <ApServiceConsole
            :state="viewState"
            :can-start="!!status?.canStart && !gmControlBusy && !settingsBusy && !backupBusy && !inventoryBusy"
            :can-stop="!!status?.canStop && !gmControlBusy && !settingsBusy && !backupBusy && !inventoryBusy"
            :busy="!!busy || gmControlBusy || settingsBusy || backupBusy || inventoryBusy"
            :dark="dark"
            :instance-id="snapshot?.instanceId?.slice(0, 8) ?? null"
            :manifest-short="snapshot?.manifestSha256?.slice(0, 16) ?? null"
            :uptime-label="uptime"
            :target-version="deploymentStatus?.clientVersion ?? null"
            :save-revision="save?.revision ?? null"
            :transaction-count="save?.transactionCount ?? null"
            :save-updated-label="formatTime(save?.updatedAt)"
            :save-verified="!!save?.verified"
            :endpoints="endpoints"
            :events="events"
            :error-text="error?.detail ?? status?.lastError?.detail ?? null"
            :poll-error-text="statusReadError?.detail ?? null"
            :client-state="client?.state ?? 'idle'"
            :client-can-launch="!!client?.canLaunch && !settingsBusy && !busy && !gmControlBusy && !backupBusy && !inventoryBusy"
            :client-busy="launchingClient || ['checking', 'credentials', 'launching'].includes(client?.state ?? '')"
            :client-error-text="clientError?.detail ?? client?.lastError?.detail ?? null"
            :client-poll-error-text="clientReadError?.detail ?? null"
            :client-started-at-label="formatTime(client?.startedAt)"
            :service-ready="!!status?.serviceReady"
            :can-configure="canConfigure"
            @start="operate('startLocalService')"
            @stop="operate('stopLocalService')"
            @refresh="operate('refreshLocalService')"
            @poll-retry="poll"
            @theme="dark = $event"
            @components="emit('components')"
            @launch-client="launchClient"
            @requests-visible="setRequestPageVisible"
            @section-change="(section) => { if (section === 'environment' || section === 'materials') void settings.refresh(); }"
        >
            <template #gm>
                <AgTabs v-model="gmPanel" :items="gmPanelTabs" label="GM 面板">
                    <template #workbench>
                        <KeepAlive>
                            <ApGmWorkspace
                                :key="deploymentStatus?.activeSaveId ?? 'unconfigured'"
                                :target-save-name="activeSaveName"
                                embedded
                                :ready="gmWorkspaceReady"
                                :can-refresh="localGameReady"
                                :busy="gmControlBusy"
                                :revision="gmSnapshot?.revision ?? null"
                                :items="gmItems"
                                :characters="gmCharacters"
                                :history="gmHistory"
                                :error="gmError"
                                :success="gmSuccess"
                                @submit="submitGm"
                                @refresh="refreshGmView"
                            />
                        </KeepAlive>
                    </template>
                    <template #orders>
                        <ApGmOrderShop
                            :key="deploymentStatus?.activeSaveId ?? 'unconfigured'"
                            :ready="localGameReady"
                            :can-purchase="gmOrderPurchaseReady"
                            :busy="gmControlBusy"
                            :can-refresh="localGameReady && !!deploymentStatus?.activeSaveId"
                            :active-save-name="activeSaveName"
                            :catalog="gmOrderCatalogView"
                            :pending-operations="gmOrderPendingOperations"
                            :last-receipt="gmOrderLastReceipt"
                            :error="gmOrderError"
                            :success="gmOrderSuccess"
                            @refresh="refreshGmOrderCatalog"
                            @purchase="purchaseGmOrder"
                        />
                    </template>
                </AgTabs>
            </template>
            <template #requests>
                <ApRequestLog
                    :entries="requestEntries"
                    :session-available="!!requestInstanceId && requestInstanceId === snapshot?.instanceId"
                    :paused="requestFollowPaused"
                    :can-follow="localGameReady"
                    :busy="requestLoading"
                    :dropped="requestDropped"
                    :error-text="requestLogError"
                    :last-updated-label="requestUpdatedAt ? formatTime(requestUpdatedAt) : null"
                    @refresh="refreshRequestLog"
                    @update:paused="setRequestFollowPaused"
                />
            </template>
            <template #environment>
                <div class="service-environment">
                    <ApNotice v-if="statusReadError?.code === 'LOCAL_SERVICE_UNCONFIGURED'" tone="warning" title="本机配置尚未完成">
                        请重新检查配置，继续首次设置。
                        <ApButton variant="secondary" @click="emit('configure')">检查首次配置</ApButton>
                    </ApNotice>
                    <ApSaveManager
                        :model="saveModel"
                        @create-toggle="settings.toggleCreate"
                        @update:newSaveName="settings.updateName"
                        @update:skipPrologue="settings.updateSkip"
                        @add-existing="settings.addExisting"
                        @create="settings.createSave"
                        @activate="settings.activateSave"
                        @refresh="settings.refresh"
                        @choose-data="settings.chooseData"
                    />
                    <AgSaveBackupPanel
                        :active-save-name="activeSaveName"
                        :busy="backupBusy || settingsBusy"
                        :can-export="canConfigure && !!deploymentStatus?.activeSaveId"
                        :can-restore="canConfigure && !!deploymentStatus?.clientDirectory"
                        :phase-text="backupPhase"
                        :error-text="backupError"
                        :success-text="backupSuccess"
                        :inspection="backupInspection"
                        :restore-blocker="canConfigure ? null : '请先正常退出客户端并停止本地服务。'"
                        @export="backupOperation('exportSaveBackup')"
                        @choose="backupOperation('chooseSaveBackup')"
                        @restore="backupOperation('restoreSaveBackup')"
                        @clear="backupOperation('clearSaveBackup')"
                    />
                    <ApNotice v-if="inventory?.pendingDrawRecovery" tone="warning" title="上次抽取结果待确认">
                        请返回卡池 {{ inventory.pendingDrawPool }} 并选择{{ inventory.pendingDrawCount === 10 ? '十连' : '单抽' }}。
                        下次点击会先恢复上次结果，不再扣费；确认结果后可继续抽取。
                    </ApNotice>
                    <AgInventorySummary
                        :save-id="deploymentStatus?.activeSaveId ?? null"
                        :save-name="activeSaveName"
                        :items="inventory?.items ?? []"
                        :heroes="inventory?.heroes ?? []"
                        :loading="inventoryBusy"
                        :error-text="inventoryError"
                        :updated-label="inventory ? `r${inventory.revision} · ${formatTime(inventory.readAt)}` : '点击刷新资产读取当前存档'"
                        @refresh="refreshInventory"
                    />
                    <ApNotice :tone="status?.configured ? 'success' : 'warning'" :title="status?.configured ? '本机配置已核对' : '本机配置需要处理'">
                        {{ status?.configured ? '每次开服都会校验运行文件与环境，并保留现有账号和游戏进度。' : '请查看运行记录中的配置错误。服务尚未启动。' }}
                    </ApNotice>
                    <dl class="service-environment__facts">
                        <div><dt>运行方式</dt><dd>隔离 Python · 仅本机连接</dd></div>
                        <div><dt>客户端</dt><dd>{{ clientModel.directory ?? '尚未保存客户端目录' }}</dd></div>
                    </dl>
                    <details class="service-environment__binding">
                        <summary>运行绑定与验收范围</summary>
                        <dl class="service-environment__facts">
                            <div><dt>服务实例</dt><dd>{{ snapshot?.instanceId ?? '尚未启动' }}</dd></div>
                            <div><dt>运行清单</dt><dd>{{ snapshot?.manifestSha256 ?? '尚未生成' }}</dd></div>
                            <div><dt>启动包</dt><dd>{{ snapshot?.profileSha256 ?? '尚未启动' }}</dd></div>
                            <div><dt>大厅验收</dt><dd>按实际客户端试跑记录确认；服务就绪仅表示可以连接</dd></div>
                        </dl>
                    </details>
                    <ApNotice v-if="logsError" tone="danger" title="日志目录未能打开">{{ logsError }}</ApNotice>
                    <ApButton variant="secondary" :busy="logsBusy" :disabled="!snapshot?.outputDirectory" @click="openLogs">打开本次日志目录</ApButton>
                </div>
            </template>
            <template #client-settings>
                <ApClientSettings
                    :model="clientModel"
                    @choose="settings.chooseClient"
                    @save="settings.saveClient"
                    @cancel="settings.cancelClient"
                />
            </template>
            <template #diagnostics>
                <FoundationView embedded />
            </template>
        </ApServiceConsole>
    </UApp>
</template>

<style scoped>
.service-environment {
    display: grid;
    gap: var(--ap-space-5);
}
.service-environment__facts {
    margin: 0;
}
.service-environment__facts > div {
    display: grid;
    grid-template-columns: 96px minmax(0, 1fr);
    gap: var(--ap-space-3);
    padding-block: var(--ap-space-3);
    border-bottom: 1px solid var(--ap-color-border);
}
.service-environment__facts dt {
    color: var(--ap-color-muted);
}
.service-environment__facts dd {
    min-width: 0;
    margin: 0;
    overflow-wrap: anywhere;
}
.service-environment__binding summary {
    cursor: pointer;
    color: var(--ap-color-accent);
}
</style>
