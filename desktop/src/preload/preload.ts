import { contextBridge, ipcRenderer } from 'electron';
import { IPC_CHANNELS } from '../shared/contracts';
import type { DeploymentRequest } from '../shared/deployment-contracts';
import type { DesktopBridge } from '../shared/contracts';
import type { GmSendRequest } from '../shared/gm-contracts';
import type { GmOrderRequest } from '../shared/gm-order-contracts';
import type { RequestLogQuery } from '../shared/request-log-contracts';

// One method per allowlisted operation. No raw ipcRenderer, path argument,
// shell execution, SQL or filesystem API crosses the isolated bridge.
const bridge: DesktopBridge = Object.freeze({
    getEnvironment: () => ipcRenderer.invoke(IPC_CHANNELS.environment),
    getStatus: () => ipcRenderer.invoke(IPC_CHANNELS.status),
    startService: () => ipcRenderer.invoke(IPC_CHANNELS.start),
    stopService: () => ipcRenderer.invoke(IPC_CHANNELS.stop),
    chooseBundle: () => ipcRenderer.invoke(IPC_CHANNELS.choose),
    inspectBundle: () => ipcRenderer.invoke(IPC_CHANNELS.inspect),
    chooseClient: () => ipcRenderer.invoke(IPC_CHANNELS.chooseClient),
    inspectClient: () => ipcRenderer.invoke(IPC_CHANNELS.inspectClient),
    getLocalServiceStatus: () => ipcRenderer.invoke(IPC_CHANNELS.localStatus),
    startLocalService: () => ipcRenderer.invoke(IPC_CHANNELS.localStart),
    stopLocalService: () => ipcRenderer.invoke(IPC_CHANNELS.localStop),
    refreshLocalService: () => ipcRenderer.invoke(IPC_CHANNELS.localRefresh),
    openLocalServiceLogs: () => ipcRenderer.invoke(IPC_CHANNELS.localLogs),
    getLocalRequests: (query: RequestLogQuery) => ipcRenderer.invoke(IPC_CHANNELS.localRequests, query),
    getLocalClientStatus: () => ipcRenderer.invoke(IPC_CHANNELS.clientStatus),
    launchLocalClient: () => ipcRenderer.invoke(IPC_CHANNELS.clientLaunch),
    getDeploymentSetup: () => ipcRenderer.invoke(IPC_CHANNELS.deploymentStatus),
    chooseDeploymentClient: () => ipcRenderer.invoke(IPC_CHANNELS.deploymentClient),
    saveDeploymentClient: () => ipcRenderer.invoke(IPC_CHANNELS.deploymentClientSave),
    cancelDeploymentClient: () => ipcRenderer.invoke(IPC_CHANNELS.deploymentClientCancel),
    refreshDeploymentMetadata: () => ipcRenderer.invoke(IPC_CHANNELS.deploymentMetadataRefresh),
    chooseDeploymentData: () => ipcRenderer.invoke(IPC_CHANNELS.deploymentData),
    addExistingSave: () => ipcRenderer.invoke(IPC_CHANNELS.deploymentAdd),
    prepareDeployment: (request: DeploymentRequest) => ipcRenderer.invoke(IPC_CHANNELS.deploymentPrepare, request),
    exportSaveBackup: () => ipcRenderer.invoke(IPC_CHANNELS.backupExport),
    chooseSaveBackup: () => ipcRenderer.invoke(IPC_CHANNELS.backupChoose),
    restoreSaveBackup: () => ipcRenderer.invoke(IPC_CHANNELS.backupRestore),
    clearSaveBackup: () => ipcRenderer.invoke(IPC_CHANNELS.backupClear),
    getSaveInventory: () => ipcRenderer.invoke(IPC_CHANNELS.saveInventory),
    gmView: () => ipcRenderer.invoke(IPC_CHANNELS.gmView),
    gmSend: (request: GmSendRequest) => ipcRenderer.invoke(IPC_CHANNELS.gmSend, request),
    gmOrder: (request: GmOrderRequest) => ipcRenderer.invoke(IPC_CHANNELS.gmOrder, request)
});

contextBridge.exposeInMainWorld('apDesktop', bridge);
