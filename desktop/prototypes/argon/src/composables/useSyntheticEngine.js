import { computed, reactive, ref, watch } from 'vue';
import {
    REQUEST_LOG_CACHE_LIMIT,
    validateSaveName,
} from '../contracts/validation';
import { gmErrorDetail } from '@shared/gm-contracts';

const DEFAULT_SAVE_ID = '11111111-1111-4111-8111-111111111111';
const ALT_SAVE_ID = '22222222-2222-4222-8222-222222222222';
const LONG_PATH_EXAMPLE = 'D:\\Games\\AetherGazer\\Official_CN_Production_Build\\Client_Windows_x64_Release_5.3.1\\Game';
const STANDARD_PATH_EXAMPLE = 'D:\\Games\\Aether Gazer\\Official\\Game';

function nowTimeLabel() {
    return new Date().toLocaleTimeString('zh-CN', { hour12: false });
}

function buildCatalogItems() {
    const curated = [
        { id: '1', name: '艾因索菲币', category: 'currency', categoryName: '通用货币' },
        { id: '2', name: '移转之辉', category: 'currency', categoryName: '通用货币' },
        { id: '10001', name: '重构秘仪', category: 'material', categoryName: '养成材料' },
        { id: '20001', name: '相位稳定剂', category: 'material', categoryName: '养成材料' },
        { id: '20002', name: '冷却剂', category: 'material', categoryName: '养成材料' },
        { id: '20009', name: '源初星尘晶簇', category: 'material', categoryName: '养成材料' },
        { id: '30001', name: '中级作战记录', category: 'exp', categoryName: '经验补给' },
        { id: '30002', name: '高级作战记录', category: 'exp', categoryName: '经验补给' },
        { id: '40001', name: '弥弥尔特调冰茶', category: 'gift', categoryName: '修正者好礼' },
        { id: '40002', name: '星象观测手札', category: 'gift', categoryName: '修正者好礼' },
        { id: '50001', name: '星枢观测补给箱（未开封）', category: 'bundle', categoryName: '补给礼包' },
        { id: '50002', name: '远航物资补给包（未开封）', category: 'bundle', categoryName: '补给礼包' },
    ];
    const categories = [
        { category: 'currency', categoryName: '通用货币' },
        { category: 'material', categoryName: '养成材料' },
        { category: 'exp', categoryName: '经验补给' },
        { category: 'gift', categoryName: '修正者好礼' },
        { category: 'bundle', categoryName: '补给礼包' },
    ];
    const extra = Array.from({ length: 2036 }, (_, idx) => {
        const cat = categories[idx % categories.length];
        return {
            id: String(60000 + idx),
            name: `合成观测物资 · 编号 ${String(idx + 1).padStart(4, '0')}`,
            category: cat.category,
            categoryName: cat.categoryName,
        };
    });
    return [...curated, ...extra];
}

function buildInitialRequests(instanceId) {
    const base = Date.now();
    const list = [
        {
            id: 108,
            at: new Date(base - 2_000).toISOString(),
            transport: 'game',
            command: 4102,
            name: 'player.summary',
            status: 'ok',
            durationMs: 42,
            resultCode: 0,
            error: null,
        },
        {
            id: 107,
            at: new Date(base - 5_000).toISOString(),
            transport: 'http',
            command: null,
            name: 'inventory.snapshot',
            status: 'ok',
            durationMs: 118,
            resultCode: 200,
            error: null,
        },
        {
            id: 106,
            at: new Date(base - 11_000).toISOString(),
            transport: 'battle',
            command: 7204,
            name: 'station.sync_state',
            status: 'rejected',
            durationMs: 1_340,
            resultCode: 409,
            error: 'revision-conflict',
        },
        {
            id: 105,
            at: new Date(base - 19_000).toISOString(),
            transport: 'http',
            command: null,
            name: 'local_chat_room.create',
            status: 'error',
            durationMs: 3_680,
            resultCode: null,
            error: 'upstream-timeout',
        },
        {
            id: 104,
            at: new Date(base - 28_000).toISOString(),
            transport: 'game',
            command: 2301,
            name: 'character.list',
            status: 'ok',
            durationMs: 64,
            resultCode: 0,
            error: null,
        },
    ];
    const bulk = Array.from({ length: 103 }, (_, index) => {
        const id = 103 - index;
        return {
            id,
            at: new Date(base - (35 + index) * 1_000).toISOString(),
            transport: index % 7 === 0 ? 'http' : index % 11 === 0 ? 'battle' : 'game',
            command: index % 7 === 0 ? null : 4100 + (index % 25),
            name: index === 3 ? 'story.chapter_sync' : index % 5 === 0 ? 'equip.matrix_verify' : 'player.heartbeat',
            status: index === 3 ? 'error' : 'ok',
            durationMs: index === 3 ? 1_120 : 28 + (index % 65),
            resultCode: index === 3 ? null : 0,
            error: index === 3 ? 'pipe-timeout' : null,
        };
    });
    return {
        instanceId,
        entries: [...list, ...bulk],
        nextId: 109,
    };
}

function createEmptyGmDraft() {
    return {
        activeTab: 'mail',
        mailTitle: '',
        mailSender: 'Masurca Regulus',
        mailBody: '',
        expiryDays: 30,
        attachments: [],
        characterId: '',
        messageBody: '',
        catalogQuery: '',
        catalogCategory: '',
        catalogPage: 0,
    };
}

let singleton = null;

/**
 * Isolated synthetic desktop console state machine.
 * Never accesses window.apDesktop, real saves, or live game processes.
 */
export function useSyntheticEngine() {
    if (singleton) {
        return singleton;
    }

    // Navigation & Lab visibility
    const appMode = ref('console'); // 'console' | 'setup' | 'design-system'
    const activeSection = ref('overview'); // 'overview' | 'environment' | 'gm' | 'telemetry'
    const telemetryTab = ref('events'); // 'events' | 'requests' | 'diagnostics'
    const labOpen = ref(false);
    const toastMessage = ref('');
    const toastTone = ref('info');
    let toastTimer = null;

    function notify(message, tone = 'info') {
        toastMessage.value = message;
        toastTone.value = tone;
        if (toastTimer) {
            clearTimeout(toastTimer);
        }
        toastTimer = setTimeout(() => {
            toastMessage.value = '';
        }, 3400);
    }

    // =========================================================================
    // 1. FIRST-RUN SETUP STATE
    // =========================================================================
    const setupDiscoveryState = ref('ready'); // 'ready' | 'checking' | 'failed'
    const setupDiscoveryError = ref(null);
    const setup = reactive({
        clientDirectory: STANDARD_PATH_EXAMPLE,
        clientVersion: '5.3.1 · 客户端 308 / 资源 321',
        dataDirectory: 'D:\\MasurcaRegulus\\data',
        saves: [
            {
                id: DEFAULT_SAVE_ID,
                name: '本地继承存档',
                nickname: '奥西里斯试炼',
                level: 98,
                lastUsedLabel: '今天 14:28',
                metadataError: false,
                origin: 'inherited',
            },
        ],
        selectedSaveId: DEFAULT_SAVE_ID,
        isCreating: false,
        newSaveName: '本地存档 1',
        skipPrologue: false,
        state: 'idle', // 'idle' | 'preparing' | 'confirming' | 'failed' | 'complete'
        stage: null,
        progress: null,
        errorText: null,
        retryLabel: null,
        pendingPreparation: null,
    });

    let setupTimerIds = [];
    function clearSetupTimers() {
        setupTimerIds.forEach((id) => clearTimeout(id));
        setupTimerIds = [];
    }

    function retrySetupDiscovery() {
        setupDiscoveryState.value = 'checking';
        setupDiscoveryError.value = null;
        setTimeout(() => {
            setupDiscoveryState.value = 'ready';
            notify('合成配置检查完成，可继续首次配置。', 'success');
        }, 320);
    }

    function chooseSetupClient(variant = 'recognized') {
        if (setup.state === 'preparing' || setup.state === 'confirming' || setup.pendingPreparation) {
            return;
        }
        setup.errorText = null;
        if (variant === 'unknown') {
            setup.clientDirectory = 'E:\\Games\\Unverified_Client_Preview\\TempDir';
            setup.clientVersion = null;
        } else if (variant === 'long') {
            setup.clientDirectory = LONG_PATH_EXAMPLE;
            setup.clientVersion = '5.3.1 · 客户端 308 / 资源 321';
        } else {
            setup.clientDirectory = STANDARD_PATH_EXAMPLE;
            setup.clientVersion = '5.3.1 · 客户端 308 / 资源 321';
        }
    }

    function chooseSetupDataDir() {
        if (setup.state === 'preparing' || setup.state === 'confirming' || setup.pendingPreparation) {
            return;
        }
        setup.dataDirectory = setup.dataDirectory === 'D:\\MasurcaRegulus\\data'
            ? 'E:\\LocalArchive\\MasurcaRegulus\\UserSaves\\DeepPath_Slot01'
            : 'D:\\MasurcaRegulus\\data';
    }

    function addSetupExistingSave(duplicate = false) {
        if (setup.state === 'preparing' || setup.state === 'confirming' || setup.pendingPreparation) {
            return;
        }
        if (duplicate) {
            setup.state = 'failed';
            setup.errorText = '这个存档已经添加，请从存档列表中选择它。';
            setup.retryLabel = null;
            return;
        }
        const existing = setup.saves.find((s) => s.id === 'setup-added-01');
        if (!existing) {
            setup.saves.unshift({
                id: 'setup-added-01',
                name: '本地继承存档',
                nickname: '白曜观测站',
                level: 76,
                lastUsedLabel: '刚添加',
                metadataError: false,
                origin: 'inherited',
            });
        }
        setup.selectedSaveId = 'setup-added-01';
        setup.isCreating = false;
        setup.errorText = null;
        if (setup.state === 'failed') {
            setup.state = 'idle';
        }
    }

    function selectSetupSave(id) {
        if (setup.state === 'preparing' || setup.state === 'confirming' || setup.pendingPreparation) {
            return;
        }
        setup.selectedSaveId = id;
        setup.isCreating = false;
        setup.errorText = null;
        if (setup.state === 'failed') {
            setup.state = 'idle';
        }
    }

    function toggleSetupNewSave() {
        if (setup.state === 'preparing' || setup.state === 'confirming' || setup.pendingPreparation) {
            return;
        }
        setup.isCreating = true;
        setup.selectedSaveId = null;
        setup.errorText = null;
        if (setup.state === 'failed') {
            setup.state = 'idle';
        }
    }

    function submitSetup(simulateInterrupt = false) {
        if (setup.state === 'preparing' || setup.state === 'confirming') {
            return;
        }
        if (!setup.clientDirectory || !setup.clientVersion) {
            setup.state = 'failed';
            setup.errorText = '所选目录不是受支持的官服客户端，请更换完整的游戏目录。';
            return;
        }
        if (setup.isCreating) {
            const nameErr = validateSaveName(setup.newSaveName);
            if (nameErr) {
                setup.state = 'failed';
                setup.errorText = nameErr;
                return;
            }
        } else if (!setup.selectedSaveId) {
            setup.state = 'failed';
            setup.errorText = '请选择一个本地存档，或切换到新建存档模式。';
            return;
        }

        clearSetupTimers();
        setup.state = 'preparing';
        setup.stage = setup.isCreating ? '正在创建本地存档' : '正在绑定已有存档';
        setup.errorText = null;
        setup.progress = { percent: 18, detail: '核验官服客户端文件索引与准入清单 (3 / 12)', elapsedSeconds: 2 };

        setupTimerIds.push(setTimeout(() => {
            setup.progress = { percent: 62, detail: '复制运行文件与初始化存档目录 (8 / 12)', elapsedSeconds: 6 };
        }, 360));

        setupTimerIds.push(setTimeout(() => {
            setup.state = 'confirming';
            setup.stage = '等待 Windows 系统确认';
            setup.progress = { percent: 88, detail: '请在原生系统窗口中确认本地证书或凭据提示', elapsedSeconds: 11 };
        }, 720));

        setupTimerIds.push(setTimeout(() => {
            if (simulateInterrupt) {
                setup.state = 'failed';
                setup.stage = '系统确认中断';
                setup.pendingPreparation = {
                    name: setup.newSaveName.trim() || '本地存档 1',
                    skipPrologue: setup.skipPrologue,
                };
                setup.retryLabel = '继续上次准备';
                setup.errorText = '系统确认未完成，上次准备的运行文件与参数已保留，可直接继续。';
                return;
            }
            if (setup.isCreating) {
                const createdId = '33333333-3333-4333-8333-' + String(Date.now()).slice(-12).padStart(12, '0');
                const created = {
                    id: createdId,
                    name: setup.newSaveName.trim(),
                    nickname: setup.skipPrologue ? '大厅直通档案' : '序章初始档案',
                    level: 1,
                    lastUsedLabel: '刚创建',
                    metadataError: false,
                    origin: 'new',
                };
                setup.saves.unshift(created);
                setup.selectedSaveId = createdId;
                setup.isCreating = false;
            }
            setup.pendingPreparation = null;
            setup.retryLabel = null;
            setup.state = 'complete';
            setup.stage = '首次配置已完成';
            setup.progress = { percent: 100, detail: '环境与存档已绑定；游戏尚未启动，请在控制台手动启动。', elapsedSeconds: 14 };
            notify('首次配置已完成，游戏尚未自动启动。', 'success');
        }, 1150));
    }

    function enterConsoleFromSetup() {
        appMode.value = 'console';
        activeSection.value = 'overview';
    }

    // =========================================================================
    // 2. SERVICE LIFECYCLE & CLIENT LAUNCHER
    // =========================================================================
    const serviceState = ref('READY'); // 'STOPPED' | 'PREFLIGHT' | 'READY' | 'DRAINING' | 'FAILED' | 'EXTERNAL'
    const servicePhase = ref(null);
    const serviceInstanceId = ref('inst-9f41c8e2');
    const serviceOwnerId = ref('owner-ag-01');
    const serviceBusy = ref('');
    const serviceActionError = ref(null);
    const servicePollError = ref(null);
    const serviceStartedAt = ref(Date.now() - 1_458_000);
    const uptimeTicker = ref(0);

    const clientState = ref('closed'); // 'idle' | 'checking' | 'credentials' | 'launching' | 'running' | 'closed' | 'cancelled' | 'failed' | 'unknown'
    const clientBusy = ref(false);
    const clientActionError = ref(null);
    const clientPollError = ref(null);
    const clientStartedAt = ref(null);

    const listeners = ref([
        { capability: 'sdk', label: 'SDK 接口', address: '127.0.0.1', port: 19100, protocol: 'http', ready: true },
        { capability: 'gateway', label: '游戏网关', address: '127.0.0.1', port: 19101, protocol: 'tcp', ready: true },
        { capability: 'authentication', label: '认证服务', address: '127.0.0.1', port: 19102, protocol: 'tcp', ready: true },
        { capability: 'battle_udp', label: '战斗通道', address: '127.0.0.1', port: 19104, protocol: 'udp', ready: true },
    ]);

    const saveTelemetry = reactive({
        verified: true,
        revision: 184,
        transactionCount: 263,
        updatedAt: '今天 14:32:08',
    });

    const events = ref([
        {
            id: 'evt-4',
            at: '14:32:08',
            level: 'success',
            code: 'LOCAL_GAME_READY',
            title: '游戏服务已就绪',
            detail: '4 个本机回环监听已绑定至 127.0.0.1；可单独点击“启动客户端”进入游戏。',
        },
        {
            id: 'evt-3',
            at: '14:32:04',
            level: 'info',
            code: 'LOCAL_GAME_PROGRESS_BINDING',
            title: '正在更新客户端绑定',
            detail: '保留现有账号与存档进度，并将客户端重定向至本次隔离实例。',
        },
        {
            id: 'evt-2',
            at: '14:31:58',
            level: 'info',
            code: 'LOCAL_GAME_PROGRESS_PREPARING',
            title: '环境与准入制品已校验',
            detail: 'manifest SHA-256 摘要校验通过，Python 隔离控制器已验证身份。',
        },
        {
            id: 'evt-1',
            at: '14:31:51',
            level: 'info',
            code: 'LOCAL_GAME_CONFIGURED',
            title: '本机配置已读取',
            detail: '已载入当前活动存档摘要与客户端绑定路径。',
        },
    ]);

    function pushEvent(level, code, title, detail) {
        events.value = [
            {
                id: 'evt-' + Date.now() + '-' + Math.floor(Math.random() * 1000),
                at: nowTimeLabel(),
                level,
                code,
                title,
                detail,
            },
            ...events.value,
        ].slice(0, 60);
    }

    // =========================================================================
    // 3. ENVIRONMENT & SAVE MANAGEMENT
    // =========================================================================
    const clientSavedDirectory = ref(STANDARD_PATH_EXAMPLE);
    const clientSavedVersion = ref('5.3.1 · 客户端 308 / 资源 321');
    const clientPendingDirectory = ref(null);
    const clientPendingVersion = ref(null);
    const clientSettingState = ref('idle'); // 'idle' | 'checking' | 'saving' | 'failed'
    const clientSettingError = ref(null);

    const savesList = ref([
        {
            id: DEFAULT_SAVE_ID,
            name: '本地继承存档',
            nickname: '奥西里斯试炼',
            level: 98,
            updatedLabel: '今天 14:32',
            metadataError: false,
            origin: 'inherited',
        },
        {
            id: ALT_SAVE_ID,
            name: '周末挑战线',
            nickname: '白曜',
            level: 42,
            updatedLabel: '昨天 20:16',
            metadataError: false,
            origin: 'new',
        },
        {
            id: '33333333-3333-4333-8333-333333333333',
            name: '深空长名观测档 · 超长路径与元数据异常示例_Archive_20261108',
            nickname: null,
            level: null,
            updatedLabel: '更新时间暂不可读取',
            metadataError: true,
            origin: 'new',
        },
    ]);
    const activeSaveId = ref(DEFAULT_SAVE_ID);
    const dataDirectory = ref('D:\\MasurcaRegulus\\data');
    const saveManager = reactive({
        isCreating: false,
        newSaveName: '本地新档',
        skipPrologue: false,
        busy: false,
        loading: false,
        stage: null,
        progress: null,
        errorText: null,
        pendingPreparation: null,
    });
    const logsBusy = ref(false);
    const logsError = ref(null);
    const settingsBusy = computed(() => {
        return saveManager.busy || clientSettingState.value === 'checking' || clientSettingState.value === 'saving';
    });

    // =========================================================================
    // 4. GM STUDIO (PER-SAVE ISOLATED DRAFTS)
    // =========================================================================
    const gmItems = ref(buildCatalogItems());
    const gmCharacters = ref([
        { id: '90001', name: '薇儿丹蒂' },
        { id: '90002', name: '托特' },
        { id: '90003', name: '霍德尔' },
        { id: '90004', name: '斯库尔德' },
        { id: '90005', name: '休' },
    ]);
    const gmHistory = ref([
        {
            id: 'gm-103',
            kind: 'mail',
            title: '星枢观测补给 · 2 项附件',
            createdAt: Date.now() - 14 * 60 * 1000,
            delivery: 'saved',
        },
        {
            id: 'gm-102',
            kind: 'message',
            title: '修正者消息（发信：薇儿丹蒂）',
            createdAt: Date.now() - 32 * 60 * 1000,
            delivery: 'saved',
        },
        {
            id: 'gm-101',
            kind: 'mail',
            title: '序章后航行校准信函',
            createdAt: Date.now() - 78 * 60 * 1000,
            delivery: 'saved',
        },
    ]);
    const gmBusy = ref(false);
    const gmError = ref(null);
    const gmSuccess = ref(null);
    const gmViewLoadedForOwner = ref('owner-ag-01');
    const gmSimulateFailure = ref('none'); // 'none' | 'view-busy' | 'revision-conflict' | 'idempotency-conflict'
    const gmDraftsBySave = reactive({
        [DEFAULT_SAVE_ID]: createEmptyGmDraft(),
        [ALT_SAVE_ID]: createEmptyGmDraft(),
    });
    const gmLastSubmittedFingerprint = ref(null);

    const activeGmDraft = computed(() => {
        const key = activeSaveId.value || 'unconfigured';
        if (!gmDraftsBySave[key]) {
            gmDraftsBySave[key] = createEmptyGmDraft();
        }
        return gmDraftsBySave[key];
    });

    watch(activeSaveId, (nextId, prevId) => {
        if (nextId !== prevId) {
            gmError.value = null;
            gmSuccess.value = null;
            gmLastSubmittedFingerprint.value = null;
        }
    });

    // =========================================================================
    // 5. REQUEST LOGS (PER-INSTANCE ISOLATION + DRAINING TAIL)
    // =========================================================================
    const requestLogsByInstance = reactive({
        'inst-9f41c8e2': buildInitialRequests('inst-9f41c8e2'),
    });
    const requestLoading = ref(false);
    const requestFollowPaused = ref(false);
    const requestDropped = ref(2);
    const requestError = ref(null);
    const requestLastUpdated = ref(nowTimeLabel());
    const requestTailPending = ref(false);
    const requestFilterState = reactive({
        search: '',
        failedOnly: false,
        slowOnly: false,
        pageIndex: 0,
    });

    const currentRequestEntries = computed(() => {
        const id = serviceInstanceId.value;
        if (!id || !requestLogsByInstance[id]) {
            return [];
        }
        return requestLogsByInstance[id].entries;
    });

    // =========================================================================
    // 6. INDEPENDENT MATERIAL & BUNDLE DIAGNOSTICS
    // =========================================================================
    const diagState = ref('READY'); // 'CREATED' | 'PREFLIGHT' | 'READY' | 'DRAINING' | 'STOPPED' | 'FAILED'
    const diagInstanceId = ref('diag-4402a1');
    const diagBusy = ref('');
    const diagError = ref(null);
    const diagClientDirectory = ref(STANDARD_PATH_EXAMPLE);
    const diagClientInventory = ref({
        root: STANDARD_PATH_EXAMPLE,
        state: 'observed',
        gate: 'G0',
        businessReady: false,
        identity: {
            buildCode: 321,
            appVersion: 308,
            channel: 1,
            versionName: '5.3.1',
        },
        index: {
            path: 'index64.ys',
            size: 1_842_912,
            sha256: '4b9c71e80d5f22a08c39b4f12e6d9a1c80f73e2b6a91d5c28e40a1f9c3d7b521',
            entryCount: 14_820,
            scriptsLogicalName: 'scripts64.ys',
        },
        scripts: {
            path: 'scripts64.ys',
            size: 4_120_384,
            sha256: 'e73d28f41b90c6528f1a09b34d21e8f75c6a30b9d1247e85a6b3c0d9e4f12803',
            expectedMd5: '8b2c4e1a9d0f3e6b7c5a2d8e4f1b0c3a',
            md5: '8b2c4e1a9d0f3e6b7c5a2d8e4f1b0c3a',
        },
        indexCandidates: [
            { path: 'Data/index64_308_321.ys', canonicalMatch: true },
            { path: 'Data/Backup/index64_307_319.ys', canonicalMatch: false },
        ],
    });
    const diagBundleDirectory = ref('D:\\ag-local\\fixtures\\candidate-5.3.1-bundle');
    const diagBundleReport = ref({
        tupleId: 'candidate-5.3.1-observed',
        state: 'static_passed',
        artifactsVerified: 10,
        manifestComplete: true,
        declaredHallPassed: false,
        businessReady: false,
        issues: [],
        schema: {
            sha256: 'dd19fa645425f44fd0aa6d25eac2e5ef4aa882e245016090b2433afcf9afc532',
            messages: 3_061,
            fields: 6_889,
            closedRefs: 1_368,
        },
    });

    // =========================================================================
    // COMPUTED GUARDS & EXPLICIT LOCK REASONS
    // =========================================================================
    const serviceReady = computed(() => serviceState.value === 'READY');
    const serviceTransitioning = computed(() => {
        return serviceState.value === 'PREFLIGHT' || serviceState.value === 'DRAINING';
    });
    const clientBlocksShutdown = computed(() => {
        return clientBusy.value
            || ['checking', 'credentials', 'launching', 'running', 'unknown'].includes(clientState.value);
    });
    const canStartService = computed(() => {
        return ['STOPPED', 'FAILED'].includes(serviceState.value)
            && !serviceBusy.value
            && !clientBlocksShutdown.value
            && !gmBusy.value
            && !settingsBusy.value;
    });
    const canStopService = computed(() => {
        return serviceState.value === 'READY'
            && !serviceBusy.value
            && !clientBlocksShutdown.value
            && !gmBusy.value
            && !settingsBusy.value;
    });
    const canLaunchClient = computed(() => {
        return serviceReady.value
            && !clientBusy.value
            && ['idle', 'closed', 'cancelled', 'failed'].includes(clientState.value)
            && !serviceBusy.value
            && !gmBusy.value
            && !settingsBusy.value;
    });
    const canEditEnvironment = computed(() => {
        return ['STOPPED', 'FAILED'].includes(serviceState.value)
            && !clientBlocksShutdown.value
            && !serviceBusy.value
            && !gmBusy.value
            && !settingsBusy.value;
    });
    const gmWorkspaceReady = computed(() => {
        return serviceReady.value
            && !!serviceOwnerId.value
            && gmViewLoadedForOwner.value === serviceOwnerId.value;
    });

    const serviceLockReason = computed(() => {
        if (serviceState.value === 'EXTERNAL') {
            return '检测到由另一管理器窗口托管的服务实例，当前窗口仅只读观测。';
        }
        if (serviceState.value === 'READY' && clientBlocksShutdown.value) {
            return '游戏客户端仍处于运行或未知状态；请先在游戏内正常退出客户端，再停止服务。';
        }
        if (serviceBusy.value || serviceTransitioning.value) {
            return '服务生命周期正在过渡中，请等待当前阶段完成。';
        }
        if (gmBusy.value || settingsBusy.value) {
            return '当前正在执行存档或 GM 写入操作，请稍候。';
        }
        return null;
    });

    const clientLockReason = computed(() => {
        if (!serviceReady.value) {
            return '服务尚未就绪；开服与启动客户端是两个独立手动动作，请先点击“启动服务”。';
        }
        if (clientState.value === 'running') {
            return '游戏客户端正在运行；结束游玩后请在游戏内正常退出。';
        }
        if (clientState.value === 'unknown') {
            return '客户端状态未确认，为防止重复启动已锁定；请检查任务窗口确认已退出。';
        }
        if (clientState.value === 'credentials') {
            return '正在等待 Windows 原生系统凭据确认；请勿在管理器页面输入密码。';
        }
        if (clientBusy.value || ['checking', 'launching'].includes(clientState.value)) {
            return '正在检查或拉起本地客户端进程。';
        }
        if (serviceBusy.value || gmBusy.value || settingsBusy.value) {
            return '正在等待本机控制台其他操作完成。';
        }
        return null;
    });

    const environmentLockReason = computed(() => {
        if (serviceState.value === 'READY' || serviceState.value === 'PREFLIGHT' || serviceState.value === 'DRAINING' || serviceState.value === 'EXTERNAL') {
            return '服务运行或过渡期间只读；停止服务并退出客户端后才可切换存档或修改目录。';
        }
        if (clientBlocksShutdown.value) {
            return '客户端仍在活动或状态未知，请先正常退出客户端。';
        }
        if (saveManager.pendingPreparation) {
            return '检测到上次未完成的存档创建，请先点击“继续创建存档”完成配置。';
        }
        return null;
    });

    const uptimeLabel = computed(() => {
        void uptimeTicker.value;
        if (serviceState.value !== 'READY' || !serviceStartedAt.value) {
            return '—';
        }
        const total = Math.max(0, Math.floor((Date.now() - serviceStartedAt.value) / 1000));
        const h = String(Math.floor(total / 3600)).padStart(2, '0');
        const m = String(Math.floor((total % 3600) / 60)).padStart(2, '0');
        const s = String(total % 60).padStart(2, '0');
        return `${h}:${m}:${s}`;
    });

    setInterval(() => {
        if (serviceState.value === 'READY') {
            uptimeTicker.value += 1;
        }
    }, 1000);

    // =========================================================================
    // SERVICE & CLIENT ACTIONS
    // =========================================================================
    function startService() {
        if (!canStartService.value) {
            return;
        }
        serviceBusy.value = 'start';
        serviceActionError.value = null;
        serviceState.value = 'PREFLIGHT';
        servicePhase.value = 'checking';
        listeners.value = listeners.value.map((l) => ({ ...l, ready: false }));
        pushEvent('info', 'LOCAL_GAME_PROGRESS_CHECKING', '正在检查运行环境', '核对准入清单、Python 控制器摘要与存档绑定。');

        setTimeout(() => {
            servicePhase.value = 'starting';
            pushEvent('info', 'LOCAL_GAME_PROGRESS_STARTING', '正在启动游戏服务', '创建本机回环监听并与隔离进程握手。');
        }, 280);

        setTimeout(() => {
            servicePhase.value = 'binding';
            pushEvent('info', 'LOCAL_GAME_PROGRESS_BINDING', '正在更新客户端绑定', '准备本机实例映射；游戏不会自动启动。');
        }, 540);

        setTimeout(() => {
            const newId = 'inst-' + Math.random().toString(16).slice(2, 10);
            serviceInstanceId.value = newId;
            serviceOwnerId.value = 'owner-' + newId;
            serviceState.value = 'READY';
            servicePhase.value = null;
            serviceBusy.value = '';
            serviceStartedAt.value = Date.now();
            listeners.value = listeners.value.map((l) => ({ ...l, ready: true }));
            requestLogsByInstance[newId] = buildInitialRequests(newId);
            requestLastUpdated.value = nowTimeLabel();
            gmViewLoadedForOwner.value = serviceOwnerId.value;
            pushEvent('success', 'LOCAL_GAME_READY', '游戏服务已就绪', `实例 ${newId} 已就绪，可手动点击“启动客户端”。`);
            notify('本地服务已就绪；如需进入游戏请手动点击“启动客户端”。', 'success');
        }, 820);
    }

    function stopService() {
        if (!canStopService.value) {
            return;
        }
        serviceBusy.value = 'stop';
        serviceActionError.value = null;
        serviceState.value = 'DRAINING';
        servicePhase.value = 'stopping';
        pushEvent('info', 'LOCAL_GAME_PROGRESS_STOPPING', '正在正常停止服务', '等待活动连接排空并写入终态存档快照。');

        const activeInst = serviceInstanceId.value;
        setTimeout(() => {
            if (activeInst && requestLogsByInstance[activeInst]) {
                const bucket = requestLogsByInstance[activeInst];
                bucket.entries = [
                    {
                        id: bucket.nextId++,
                        at: new Date().toISOString(),
                        transport: 'game',
                        command: 9999,
                        name: 'service.graceful_drain_flush',
                        status: 'ok',
                        durationMs: 18,
                        resultCode: 0,
                        error: null,
                    },
                    ...bucket.entries,
                ].slice(0, REQUEST_LOG_CACHE_LIMIT);
                requestLastUpdated.value = nowTimeLabel();
            }
            serviceState.value = 'STOPPED';
            servicePhase.value = null;
            serviceBusy.value = '';
            serviceOwnerId.value = null;
            listeners.value = listeners.value.map((l) => ({ ...l, ready: false }));
            pushEvent('success', 'LOCAL_GAME_STOPPED', '服务已正常停止', '本地存档已保存，实时流水跟随已自动停止。');
            notify('服务已停止，环境与存档编辑已解锁。', 'info');
        }, 560);
    }

    function refreshService() {
        if (serviceBusy.value) {
            return;
        }
        serviceBusy.value = 'refresh';
        setTimeout(() => {
            serviceBusy.value = '';
            servicePollError.value = null;
            pushEvent('info', 'LOCAL_GAME_CONFIGURED', '状态核对完成', '已同步控制器健康状态与本地存档摘要。');
            notify('服务与客户端状态已刷新。', 'info');
        }, 260);
    }

    function launchClient() {
        if (!canLaunchClient.value) {
            return;
        }
        clientBusy.value = true;
        clientActionError.value = null;
        clientState.value = 'checking';
        pushEvent('info', 'LOCAL_CLIENT_CHECKING', '检查客户端启动条件', '校验官服目录与当前实例绑定。');

        setTimeout(() => {
            clientState.value = 'credentials';
            pushEvent('info', 'LOCAL_CLIENT_CREDENTIALS', '等待 Windows 系统凭据', '请在系统原生窗口完成验证。');
        }, 320);

        setTimeout(() => {
            clientState.value = 'launching';
        }, 660);

        setTimeout(() => {
            clientState.value = 'running';
            clientStartedAt.value = nowTimeLabel();
            clientBusy.value = false;
            pushEvent('success', 'LOCAL_CLIENT_RUNNING', '客户端已启动', '服务停止锁已激活，请先在游戏内正常退出再停服。');
            notify('游戏客户端已启动（合成模拟状态）。', 'success');
        }, 1020);
    }

    function setClientPreset(next) {
        clientBusy.value = false;
        clientState.value = next;
        clientActionError.value = next === 'failed'
            ? { code: 'CLIENT_LAUNCH_FAILED', detail: '示例错误：未能完成客户端进程启动，请核对目录与系统窗口。' }
            : null;
        if (next === 'running') {
            clientStartedAt.value = nowTimeLabel();
        }
    }

    function setServicePreset(next) {
        serviceBusy.value = '';
        serviceActionError.value = null;
        if (next === 'FAILED') {
            serviceState.value = 'FAILED';
            servicePhase.value = null;
            serviceActionError.value = { code: 'LOCAL_GAME_BOOT_FAILED', detail: '示例故障：端口绑定或准入校验未通过，请查看运行记录后重试。' };
            listeners.value = listeners.value.map((l) => ({ ...l, ready: false }));
            return;
        }
        if (next === 'PREFLIGHT') {
            serviceState.value = 'PREFLIGHT';
            servicePhase.value = 'starting';
            return;
        }
        if (next === 'DRAINING') {
            serviceState.value = 'DRAINING';
            servicePhase.value = 'stopping';
            return;
        }
        if (next === 'EXTERNAL') {
            serviceState.value = 'EXTERNAL';
            servicePhase.value = null;
            serviceInstanceId.value = 'ext-7710a3';
            listeners.value = listeners.value.map((l) => ({ ...l, ready: true }));
            return;
        }
        if (next === 'STOPPED') {
            serviceState.value = 'STOPPED';
            servicePhase.value = null;
            serviceOwnerId.value = null;
            listeners.value = listeners.value.map((l) => ({ ...l, ready: false }));
            return;
        }
        serviceState.value = 'READY';
        servicePhase.value = null;
        if (!serviceInstanceId.value) {
            serviceInstanceId.value = 'inst-9f41c8e2';
        }
        serviceOwnerId.value = 'owner-ag-01';
        gmViewLoadedForOwner.value = 'owner-ag-01';
        listeners.value = listeners.value.map((l) => ({ ...l, ready: true }));
    }

    function triggerPollFault(active) {
        if (active) {
            servicePollError.value = { code: 'POLL_TRANSIENT', detail: '轮询读取暂时失败：控制器状态心跳超时（不影响已记录的用户操作错误）。' };
            clientPollError.value = { code: 'CLIENT_POLL_TRANSIENT', detail: '客户端进程查询暂时超时。' };
        } else {
            servicePollError.value = null;
            clientPollError.value = null;
            notify('健康轮询恢复，仅清除了轮询读取提示。', 'success');
        }
    }

    // =========================================================================
    // ENVIRONMENT & SAVE ACTIONS (STRICT PENDING VS ACTIVE SEPARATION)
    // =========================================================================
    function pickPendingClient(mode = 'recognized') {
        if (!canEditEnvironment.value || settingsBusy.value) {
            return;
        }
        clientSettingState.value = 'checking';
        clientSettingError.value = null;
        setTimeout(() => {
            if (mode === 'unknown') {
                clientPendingDirectory.value = 'E:\\Preview_Unknown\\IncompleteClientFolder';
                clientPendingVersion.value = null;
                clientSettingState.value = 'idle';
                notify('已选择待保存目录，但未识别到受支持的客户端版本，无法保存。', 'warning');
                return;
            }
            if (mode === 'long') {
                clientPendingDirectory.value = LONG_PATH_EXAMPLE;
                clientPendingVersion.value = '5.3.1 · 客户端 308 / 资源 321';
                clientSettingState.value = 'idle';
                return;
            }
            clientPendingDirectory.value = clientSavedDirectory.value === STANDARD_PATH_EXAMPLE
                ? 'E:\\Official_Mirror\\AetherGazer_CN\\Game'
                : STANDARD_PATH_EXAMPLE;
            clientPendingVersion.value = '5.3.1 · 客户端 308 / 资源 321';
            clientSettingState.value = 'idle';
            notify('已识别待保存目录；需点击“保存客户端路径”才会生效。', 'info');
        }, 240);
    }

    function savePendingClient() {
        if (!canEditEnvironment.value || settingsBusy.value || !clientPendingDirectory.value || !clientPendingVersion.value) {
            return;
        }
        clientSettingState.value = 'saving';
        clientSettingError.value = null;
        setTimeout(() => {
            clientSavedDirectory.value = clientPendingDirectory.value;
            clientSavedVersion.value = clientPendingVersion.value;
            clientPendingDirectory.value = null;
            clientPendingVersion.value = null;
            clientSettingState.value = 'idle';
            notify('已保存正式客户端目录（服务与客户端未自动启动）。', 'success');
        }, 320);
    }

    function cancelPendingClient() {
        if (!canEditEnvironment.value || settingsBusy.value) {
            return;
        }
        clientPendingDirectory.value = null;
        clientPendingVersion.value = null;
        clientSettingError.value = null;
        notify('已撤销待保存选择，正式绑定保持不变。', 'info');
    }

    function refreshSaves() {
        if (saveManager.busy || saveManager.loading) {
            return;
        }
        saveManager.loading = true;
        saveManager.stage = '正在读取存档元数据';
        setTimeout(() => {
            saveManager.loading = false;
            saveManager.stage = null;
            notify('已刷新存档列表元数据。', 'info');
        }, 280);
    }

    function activateSave(saveId) {
        if (!canEditEnvironment.value || settingsBusy.value || saveId === activeSaveId.value) {
            return;
        }
        // Invariant R07: switching active save NEVER submits clientPendingDirectory!
        saveManager.busy = true;
        saveManager.errorText = null;
        saveManager.stage = '正在切换活动存档';
        saveManager.progress = { percent: 45, detail: '校验所选存档摘要（不更改待保存客户端目录）', elapsedSeconds: 1 };

        setTimeout(() => {
            activeSaveId.value = saveId;
            saveManager.busy = false;
            saveManager.stage = null;
            saveManager.progress = null;
            saveTelemetry.revision = saveId === DEFAULT_SAVE_ID ? 184 : 62;
            saveTelemetry.transactionCount = saveId === DEFAULT_SAVE_ID ? 263 : 41;
            saveTelemetry.updatedAt = nowTimeLabel();
            notify('已切换当前活动存档；未提交的待保存客户端目录保留原样。', 'success');
        }, 380);
    }

    function addExistingSave(simulateDuplicate = false) {
        if (!canEditEnvironment.value || settingsBusy.value || saveManager.pendingPreparation) {
            return;
        }
        saveManager.busy = true;
        saveManager.errorText = null;
        saveManager.stage = '正在添加已有存档';
        saveManager.progress = { percent: 35, detail: '核对存档元数据', elapsedSeconds: 1 };

        setTimeout(() => {
            if (simulateDuplicate) {
                saveManager.busy = false;
                saveManager.stage = null;
                saveManager.progress = null;
                saveManager.errorText = '这个存档已在列表中，可以直接选择使用。';
                return;
            }
            const nextId = '44444444-4444-4444-8444-' + String(Date.now()).slice(-12).padStart(12, '0');
            savesList.value.unshift({
                id: nextId,
                name: '本地继承存档（新增）',
                nickname: '深井测试员',
                level: 65,
                updatedLabel: '刚添加',
                metadataError: false,
                origin: 'inherited',
            });
            saveManager.busy = false;
            saveManager.stage = null;
            saveManager.progress = null;
            notify('已有存档已加入列表（尚未切换或启动）。', 'success');
        }, 380);
    }

    function createSave(simulateInterrupted = false) {
        if (!canEditEnvironment.value || settingsBusy.value) {
            return;
        }
        const pending = saveManager.pendingPreparation;
        const targetName = (pending?.name ?? saveManager.newSaveName).trim();
        const targetSkip = pending?.skipPrologue ?? saveManager.skipPrologue;
        const nameErr = validateSaveName(targetName);
        if (nameErr) {
            saveManager.errorText = nameErr;
            return;
        }
        saveManager.busy = true;
        saveManager.errorText = null;
        saveManager.stage = pending ? '继续完成存档创建' : '正在创建本地存档';
        saveManager.progress = { percent: 52, detail: '写入初始化存档文件（保留当前待保存客户端目录）', elapsedSeconds: 3 };

        setTimeout(() => {
            if (simulateInterrupted) {
                saveManager.busy = false;
                saveManager.pendingPreparation = { name: targetName, skipPrologue: targetSkip };
                saveManager.errorText = '创建流程在中途中断；原始名称与跳过序章选项已锁定保留，请点击“继续创建存档”。';
                return;
            }
            const createdId = '55555555-5555-4555-8555-' + String(Date.now()).slice(-12).padStart(12, '0');
            savesList.value.unshift({
                id: createdId,
                name: targetName,
                nickname: targetSkip ? '跳过序章档案' : '初始档案',
                level: 1,
                updatedLabel: '刚创建',
                metadataError: false,
                origin: 'new',
            });
            saveManager.pendingPreparation = null;
            saveManager.isCreating = false;
            saveManager.busy = false;
            saveManager.stage = null;
            saveManager.progress = null;
            notify(`存档“${targetName}”创建完成；请手动切换或启动。`, 'success');
        }, 420);
    }

    function chooseDataDirectory() {
        if (!canEditEnvironment.value || settingsBusy.value || saveManager.pendingPreparation) {
            return;
        }
        dataDirectory.value = dataDirectory.value === 'D:\\MasurcaRegulus\\data'
            ? 'E:\\LocalArchive\\MasurcaRegulus\\CustomSaveRoot'
            : 'D:\\MasurcaRegulus\\data';
        notify('新存档父位置已更新；既有存档文件不会迁移。', 'info');
    }

    function openLogFolder(simulateFail = false) {
        if (logsBusy.value) {
            return;
        }
        logsBusy.value = true;
        logsError.value = null;
        setTimeout(() => {
            logsBusy.value = false;
            if (simulateFail) {
                logsError.value = '无法打开日志输出目录：目标路径当前被系统安全策略阻止或尚未生成。';
                return;
            }
            notify('合成操作：已定位本次运行日志目录。', 'success');
        }, 200);
    }

    // =========================================================================
    // GM STUDIO ACTIONS
    // =========================================================================
    function refreshGmView() {
        if (gmBusy.value || !serviceReady.value) {
            if (!serviceReady.value) {
                gmError.value = '本地存档尚未就绪，服务启动后即可刷新目录与记录。';
            }
            return;
        }
        gmBusy.value = true;
        gmError.value = null;
        setTimeout(() => {
            gmBusy.value = false;
            if (gmSimulateFailure.value === 'view-busy') {
                gmError.value = '本地服务正在执行其他操作，请稍后手动刷新（现有草稿与目录快照已保留）。';
                return;
            }
            gmViewLoadedForOwner.value = serviceOwnerId.value;
            notify('GM 物品目录、修正者清单与发送记录已刷新。', 'success');
        }, 300);
    }

    function submitGm(payload) {
        if (gmBusy.value || !gmWorkspaceReady.value) {
            return;
        }
        const fp = JSON.stringify({ save: activeSaveId.value, payload });
        const isDuplicate = gmLastSubmittedFingerprint.value === fp;
        gmBusy.value = true;
        gmError.value = null;
        gmSuccess.value = null;

        setTimeout(() => {
            gmBusy.value = false;
            if (gmSimulateFailure.value === 'idempotency-conflict') {
                gmError.value = gmErrorDetail('gm-idempotency-conflict');
                return;
            }
            if (gmSimulateFailure.value === 'revision-conflict') {
                saveTelemetry.revision += 1;
                gmError.value = `${gmErrorDetail('gm-revision-conflict')} (已自动同步至 r${saveTelemetry.revision})`;
                return;
            }
            saveTelemetry.revision += 1;
            saveTelemetry.transactionCount += 1;
            saveTelemetry.updatedAt = nowTimeLabel();
            gmLastSubmittedFingerprint.value = fp;

            if (isDuplicate) {
                gmSuccess.value = '已确认此前操作已接收；草稿与目录检索条件仍保留，不会重复投递。';
                return;
            }

            const title = payload.kind === 'mail'
                ? payload.title + (payload.attachments.length ? ` · ${payload.attachments.length} 项附件` : '')
                : `修正者消息（发信：${gmCharacters.value.find((c) => c.id === payload.characterId)?.name ?? '修正者'}）`;
            gmHistory.value = [
                {
                    id: 'gm-' + Date.now(),
                    kind: payload.kind,
                    title,
                    createdAt: Date.now(),
                    delivery: 'saved',
                },
                ...gmHistory.value,
            ].slice(0, 20);
            const deliveryText = clientState.value === 'running' ? '已在线送达' : '将在下次登录时送达';
            gmSuccess.value = `${payload.kind === 'mail' ? '邮件' : '修正者消息'}${deliveryText}，草稿与物品筛选条件已保留。`;
        }, 380);
    }

    // =========================================================================
    // REQUEST LOGS ACTIONS
    // =========================================================================
    function refreshRequests() {
        const inst = serviceInstanceId.value;
        if (!inst || requestLoading.value) {
            return;
        }
        requestLoading.value = true;
        requestError.value = null;
        setTimeout(() => {
            requestLoading.value = false;
            const bucket = requestLogsByInstance[inst] || (requestLogsByInstance[inst] = buildInitialRequests(inst));
            const samples = [
                { transport: 'game', command: 4102, name: 'player.summary', status: 'ok', durationMs: 39, resultCode: 0, error: null },
                { transport: 'http', command: null, name: 'sdk.token_exchange_local', status: 'ok', durationMs: 84, resultCode: 200, error: null },
                { transport: 'battle', command: 7211, name: 'stage.settlement_commit', status: 'rejected', durationMs: 1_420, resultCode: 403, error: 'stage-lock' },
            ];
            const pick = samples[bucket.nextId % samples.length];
            bucket.entries = [
                {
                    id: bucket.nextId++,
                    at: new Date().toISOString(),
                    ...pick,
                },
                ...bucket.entries,
            ].slice(0, REQUEST_LOG_CACHE_LIMIT);
            requestLastUpdated.value = nowTimeLabel();
            notify('已拉取最新请求流水元信息。', 'info');
        }, 220);
    }

    // =========================================================================
    // INDEPENDENT DIAGNOSTIC WORKER ACTIONS
    // =========================================================================
    function startDiagWorker() {
        if (diagBusy.value || diagState.value === 'READY') {
            return;
        }
        diagBusy.value = 'start';
        diagError.value = null;
        diagState.value = 'PREFLIGHT';
        setTimeout(() => {
            diagState.value = 'READY';
            diagInstanceId.value = 'diag-' + Math.random().toString(16).slice(2, 8);
            diagBusy.value = '';
            notify('独立只读诊断进程已就绪（不影响游戏服务状态）。', 'success');
        }, 300);
    }

    function stopDiagWorker() {
        if (diagBusy.value || diagState.value !== 'READY') {
            return;
        }
        diagBusy.value = 'stop';
        diagState.value = 'DRAINING';
        setTimeout(() => {
            diagState.value = 'STOPPED';
            diagBusy.value = '';
            notify('独立诊断进程已停止。', 'info');
        }, 220);
    }

    function inspectDiagClient(unknown = false) {
        if (diagBusy.value || diagState.value !== 'READY') {
            return;
        }
        diagBusy.value = 'client';
        diagError.value = null;
        setTimeout(() => {
            diagBusy.value = '';
            if (unknown) {
                diagError.value = { code: 'CLIENT_INVENTORY_MISSING', detail: '所选客户端目录缺少 scripts64 索引声明，未改变正式绑定。' };
                diagClientInventory.value = null;
                return;
            }
            diagClientDirectory.value = clientSavedDirectory.value;
            diagClientInventory.value = {
                root: clientSavedDirectory.value,
                state: 'observed',
                gate: 'G0',
                businessReady: false,
                identity: { buildCode: 321, appVersion: 308, channel: 1, versionName: '5.3.1' },
                index: {
                    path: 'index64.ys',
                    size: 1_842_912,
                    sha256: '4b9c71e80d5f22a08c39b4f12e6d9a1c80f73e2b6a91d5c28e40a1f9c3d7b521',
                    entryCount: 14_820,
                    scriptsLogicalName: 'scripts64.ys',
                },
                scripts: {
                    path: 'scripts64.ys',
                    size: 4_120_384,
                    sha256: 'e73d28f41b90c6528f1a09b34d21e8f75c6a30b9d1247e85a6b3c0d9e4f12803',
                    expectedMd5: '8b2c4e1a9d0f3e6b7c5a2d8e4f1b0c3a',
                    md5: '8b2c4e1a9d0f3e6b7c5a2d8e4f1b0c3a',
                },
                indexCandidates: [
                    { path: 'Data/index64_308_321.ys', canonicalMatch: true },
                    { path: 'Data/Backup/index64_307_319.ys', canonicalMatch: false },
                ],
            };
            notify('客户端只读清单识别完成（未写入正式材料）。', 'info');
        }, 280);
    }

    function inspectDiagBundle(incomplete = false) {
        if (diagBusy.value || diagState.value !== 'READY') {
            return;
        }
        diagBusy.value = 'bundle';
        diagError.value = null;
        setTimeout(() => {
            diagBusy.value = '';
            diagBundleReport.value = incomplete
                ? {
                    tupleId: 'candidate-5.3.1-observed',
                    state: 'observed',
                    artifactsVerified: 7,
                    manifestComplete: false,
                    declaredHallPassed: false,
                    businessReady: false,
                    issues: ['缺少 role: login_plan', '缺少 role: client_sdk', 'role: protocol_overlay 摘要待补齐'],
                    schema: {
                        sha256: 'dd19fa645425f44fd0aa6d25eac2e5ef4aa882e245016090b2433afcf9afc532',
                        messages: 3_061,
                        fields: 6_889,
                        closedRefs: 1_368,
                    },
                }
                : {
                    tupleId: 'candidate-5.3.1-verified-manifest',
                    state: 'static_passed',
                    artifactsVerified: 10,
                    manifestComplete: true,
                    declaredHallPassed: false,
                    businessReady: false,
                    issues: [],
                    schema: {
                        sha256: 'dd19fa645425f44fd0aa6d25eac2e5ef4aa882e245016090b2433afcf9afc532',
                        messages: 3_061,
                        fields: 6_889,
                        closedRefs: 1_368,
                    },
                };
            notify('制品只读检查完成；业务就绪状态仍以实机大厅验收为准。', 'info');
        }, 300);
    }

    // =========================================================================
    // LAB ONE-CLICK CONTRACT SCENARIOS
    // =========================================================================
    function applyLabScenario(scenarioId) {
        if (scenarioId === 'setup-discovery-fail') {
            appMode.value = 'setup';
            setupDiscoveryState.value = 'failed';
            setupDiscoveryError.value = '无法读取本机部署配置清单，请核对安装与存档目录后重试。';
        } else if (scenarioId === 'setup-unknown-client') {
            appMode.value = 'setup';
            setupDiscoveryState.value = 'ready';
            setup.pendingPreparation = null;
            setup.state = 'idle';
            setup.isCreating = true;
            chooseSetupClient('unknown');
        } else if (scenarioId === 'setup-pending-resume') {
            appMode.value = 'setup';
            setupDiscoveryState.value = 'ready';
            chooseSetupClient('long');
            setup.isCreating = true;
            setup.newSaveName = 'Prepared Save';
            setup.skipPrologue = true;
            setup.pendingPreparation = { name: 'Prepared Save', skipPrologue: true };
            setup.state = 'failed';
            setup.stage = '等待系统确认时中断';
            setup.progress = { percent: 86, detail: '已保留上次准备文件与选项', elapsedSeconds: 22 };
            setup.retryLabel = '继续上次准备';
            setup.errorText = '上次准备未完成，已保留参数与文件；可直接继续上次准备。';
        } else if (scenarioId === 'setup-indeterminate') {
            appMode.value = 'setup';
            setupDiscoveryState.value = 'ready';
            setup.pendingPreparation = null;
            setup.state = 'preparing';
            setup.stage = '正在校验本地官服目录';
            setup.progress = { percent: null, detail: '文件总量计算中，暂不可估测百分比', elapsedSeconds: 5 };
        } else if (scenarioId === 'console-poll-isolation') {
            appMode.value = 'console';
            activeSection.value = 'overview';
            serviceActionError.value = { code: 'USER_ACTION_ERR', detail: '用户操作反馈：上次手动刷新时存在待确认提示（不因轮询恢复而被抹除）。' };
            triggerPollFault(true);
        } else if (scenarioId === 'console-gm-failure') {
            appMode.value = 'console';
            activeSection.value = 'gm';
            setServicePreset('READY');
            gmSimulateFailure.value = 'view-busy';
            gmError.value = '本地服务正在执行其他操作，请稍后手动刷新（不会每秒锁死界面）。';
        } else if (scenarioId === 'console-env-readonly') {
            appMode.value = 'console';
            activeSection.value = 'environment';
            setServicePreset('READY');
            clientState.value = 'running';
        } else if (scenarioId === 'console-env-pending-dir') {
            appMode.value = 'console';
            activeSection.value = 'environment';
            setServicePreset('STOPPED');
            clientState.value = 'closed';
            clientPendingDirectory.value = LONG_PATH_EXAMPLE;
            clientPendingVersion.value = '5.3.1 · 客户端 308 / 资源 321';
        } else if (scenarioId === 'console-diag-incomplete') {
            appMode.value = 'console';
            activeSection.value = 'telemetry';
            telemetryTab.value = 'diagnostics';
            diagState.value = 'READY';
            inspectDiagBundle(true);
        }
    }

    singleton = {
        // Navigation
        appMode,
        activeSection,
        telemetryTab,
        labOpen,
        toastMessage,
        toastTone,
        notify,

        // Setup
        setupDiscoveryState,
        setupDiscoveryError,
        setup,
        retrySetupDiscovery,
        chooseSetupClient,
        chooseSetupDataDir,
        addSetupExistingSave,
        selectSetupSave,
        toggleSetupNewSave,
        submitSetup,
        enterConsoleFromSetup,

        // Service & Client
        serviceState,
        servicePhase,
        serviceInstanceId,
        serviceOwnerId,
        serviceBusy,
        serviceActionError,
        servicePollError,
        clientState,
        clientBusy,
        clientActionError,
        clientPollError,
        clientStartedAt,
        listeners,
        saveTelemetry,
        events,
        serviceReady,
        serviceTransitioning,
        clientBlocksShutdown,
        canStartService,
        canStopService,
        canLaunchClient,
        canEditEnvironment,
        gmWorkspaceReady,
        serviceLockReason,
        clientLockReason,
        environmentLockReason,
        uptimeLabel,
        startService,
        stopService,
        refreshService,
        launchClient,
        setClientPreset,
        setServicePreset,
        triggerPollFault,

        // Environment & Saves
        clientSavedDirectory,
        clientSavedVersion,
        clientPendingDirectory,
        clientPendingVersion,
        clientSettingState,
        clientSettingError,
        savesList,
        activeSaveId,
        dataDirectory,
        saveManager,
        logsBusy,
        logsError,
        settingsBusy,
        pickPendingClient,
        savePendingClient,
        cancelPendingClient,
        refreshSaves,
        activateSave,
        addExistingSave,
        createSave,
        chooseDataDirectory,
        openLogFolder,

        // GM Studio
        gmItems,
        gmCharacters,
        gmHistory,
        gmBusy,
        gmError,
        gmSuccess,
        gmSimulateFailure,
        activeGmDraft,
        refreshGmView,
        submitGm,

        // Requests & Diagnostics
        requestLoading,
        requestFollowPaused,
        requestDropped,
        requestError,
        requestLastUpdated,
        requestTailPending,
        requestFilterState,
        currentRequestEntries,
        refreshRequests,

        diagState,
        diagInstanceId,
        diagBusy,
        diagError,
        diagClientDirectory,
        diagClientInventory,
        diagBundleDirectory,
        diagBundleReport,
        startDiagWorker,
        stopDiagWorker,
        inspectDiagClient,
        inspectDiagBundle,

        // Lab
        applyLabScenario,
    };

    return singleton;
}
