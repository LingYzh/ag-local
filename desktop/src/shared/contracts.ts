import type { DeploymentRequest, DeploymentSetupStatus } from './deployment-contracts';
import type { SaveBackupResult } from './save-backup-contracts';
import type { SaveInventory } from './save-inventory-contracts';
import type { ClientInventory } from './client-contracts';
import type { LocalGameStatus } from './local-game-contracts';
import type { LocalClientStatus } from './local-client-contracts';
import type { GmReceipt, GmSendRequest, GmView } from './gm-contracts';
import type { GmOrderCatalog, GmOrderReceipt, GmOrderRequest } from './gm-order-contracts';
import type { RequestLogPage, RequestLogQuery } from './request-log-contracts';

export const CONTROL_VERSION = 1 as const;

export type LifecycleState = 'CREATED' | 'PREFLIGHT' | 'READY' | 'DRAINING' | 'STOPPED' | 'FAILED';

export interface FoundationFault {
    code: string;
    detail: string;
}

export type Result<T> = { ok: true; value: T } | { ok: false; error: FoundationFault };

export interface RuntimeStatus {
    state: LifecycleState;
    instanceId: string | null;
    scope: 'diagnostics';
    businessReady: false;
    lastError: FoundationFault | null;
}

export interface EnvironmentInfo {
    appVersion: string;
    electron: string;
    node: string;
    platform: string;
    architecture: string;
    mode: 'foundation' | 'local-game';
}

export interface BundleReport {
    tupleId: string;
    state: string;
    artifactsVerified: number;
    manifestComplete: boolean;
    declaredHallPassed: boolean;
    businessReady: false;
    issues: string[];
    schema: { sha256: string; messages: number; fields: number } | null;
}

export interface SelectedBundle {
    directory: string;
}

export interface DesktopBridge {
    getEnvironment(): Promise<Result<EnvironmentInfo>>;
    getStatus(): Promise<Result<RuntimeStatus>>;
    startService(): Promise<Result<RuntimeStatus>>;
    stopService(): Promise<Result<RuntimeStatus>>;
    chooseBundle(): Promise<Result<SelectedBundle | null>>;
    inspectBundle(): Promise<Result<BundleReport>>;
    chooseClient(): Promise<Result<SelectedBundle | null>>;
    inspectClient(): Promise<Result<ClientInventory>>;
    getLocalServiceStatus(): Promise<Result<LocalGameStatus>>;
    startLocalService(): Promise<Result<LocalGameStatus>>;
    stopLocalService(): Promise<Result<LocalGameStatus>>;
    refreshLocalService(): Promise<Result<LocalGameStatus>>;
    openLocalServiceLogs(): Promise<Result<null>>;
    getLocalClientStatus(): Promise<Result<LocalClientStatus>>;
    launchLocalClient(): Promise<Result<LocalClientStatus>>;
    getLocalRequests(query: RequestLogQuery): Promise<Result<RequestLogPage>>;
    getDeploymentSetup(): Promise<Result<DeploymentSetupStatus>>;
    chooseDeploymentClient(): Promise<Result<DeploymentSetupStatus>>;
    saveDeploymentClient(): Promise<Result<DeploymentSetupStatus>>;
    cancelDeploymentClient(): Promise<Result<DeploymentSetupStatus>>;
    refreshDeploymentMetadata(): Promise<Result<DeploymentSetupStatus>>;
    chooseDeploymentData(): Promise<Result<DeploymentSetupStatus>>;
    addExistingSave(): Promise<Result<DeploymentSetupStatus>>;
    prepareDeployment(request: DeploymentRequest): Promise<Result<DeploymentSetupStatus>>;
    exportSaveBackup(): Promise<Result<SaveBackupResult>>;
    chooseSaveBackup(): Promise<Result<SaveBackupResult>>;
    restoreSaveBackup(): Promise<Result<SaveBackupResult>>;
    clearSaveBackup(): Promise<Result<SaveBackupResult>>;
    getSaveInventory(): Promise<Result<SaveInventory>>;
    gmView(): Promise<Result<GmView>>;
    gmSend(request: GmSendRequest): Promise<Result<GmReceipt>>;
    gmOrder(request: GmOrderRequest): Promise<Result<GmOrderCatalog | GmOrderReceipt>>;
}

export type WorkerCommand = 'status' | 'inspect' | 'inventory' | 'shutdown';

export interface WorkerRequest {
    version: typeof CONTROL_VERSION;
    instanceId: string;
    requestId: string;
    command: WorkerCommand;
    directory?: string;
}

export interface WorkerReady {
    kind: 'ready';
    version: typeof CONTROL_VERSION;
    instanceId: string;
    scope: 'diagnostics';
    businessReady: false;
}

export interface WorkerResponse {
    kind: 'response';
    version: typeof CONTROL_VERSION;
    instanceId: string;
    requestId: string;
    result: Result<RuntimeStatus | BundleReport | ClientInventory>;
}

export const IPC_CHANNELS = {
    environment: 'ap:environment',
    status: 'ap:status',
    start: 'ap:start',
    stop: 'ap:stop',
    choose: 'ap:choose-bundle',
    inspect: 'ap:inspect-bundle',
    chooseClient: 'ap:choose-client',
    inspectClient: 'ap:inspect-client',
    localStatus: 'ap:local-game:status',
    localStart: 'ap:local-game:start',
    localStop: 'ap:local-game:stop',
    localRefresh: 'ap:local-game:refresh',
    localLogs: 'ap:local-game:logs',
    localRequests: 'ap:local-game:requests',
    clientStatus: 'ap:local-client:status',
    clientLaunch: 'ap:local-client:launch',
    deploymentStatus: 'ap:deployment:status',
    deploymentClient: 'ap:deployment:client',
    deploymentData: 'ap:deployment:data',
    deploymentClientSave: 'ap:deployment:client-save',
    deploymentClientCancel: 'ap:deployment:client-cancel',
    deploymentMetadataRefresh: 'ap:deployment:metadata-refresh',
    deploymentAdd: 'ap:deployment:add',
    deploymentPrepare: 'ap:deployment:prepare',
    backupExport: 'ap:backup:export',
    backupChoose: 'ap:backup:choose',
    backupRestore: 'ap:backup:restore',
    backupClear: 'ap:backup:clear',
    saveInventory: 'ap:save:inventory',
    gmView: 'ap:gm:view',
    gmSend: 'ap:gm:send',
    gmOrder: 'ap:gm:order'
} as const;
