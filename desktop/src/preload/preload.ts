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
    openCharacterViewer: () => ipcRenderer.invoke(IPC_CHANNELS.characterWindow),
    listCharacterMotions: (key: string) => ipcRenderer.invoke(IPC_CHANNELS.characterMotions, key),
    listCharacterMedia: (key: string, form = '') => ipcRenderer.invoke(IPC_CHANNELS.characterMedia, key, form),
    readCharacterScene: (scene: 'display' | 'training') => ipcRenderer.invoke(IPC_CHANNELS.characterScene, scene),
    listCharacterPortraits: (heroIds: number[]) => ipcRenderer.invoke(IPC_CHANNELS.characterPortraits, heroIds),
    readCharacterMotion: (key: string, name: string, form = '') => ipcRenderer.invoke(IPC_CHANNELS.characterMotion, key, name, form),
    listCharacterAudio: (key: string) => ipcRenderer.invoke(IPC_CHANNELS.characterAudioList, key),
    readCharacterAudio: (key: string, id: string) => ipcRenderer.invoke(IPC_CHANNELS.characterAudioRead, key, id),
    listCharacterModels: () => ipcRenderer.invoke(IPC_CHANNELS.characterList),
    chooseCharacterClient: () => ipcRenderer.invoke(IPC_CHANNELS.characterClient),
    readCharacterModel: (id: string | number) => ipcRenderer.invoke(IPC_CHANNELS.characterModel, id),
    getCharacterCache: () => ipcRenderer.invoke(IPC_CHANNELS.characterCache),
    startCharacterCache: () => ipcRenderer.invoke(IPC_CHANNELS.characterCacheStart),
    pauseCharacterCache: () => ipcRenderer.invoke(IPC_CHANNELS.characterCachePause),
    clearCharacterCache: () => ipcRenderer.invoke(IPC_CHANNELS.characterCacheClear),
    getCharacterExportDirectory: () => ipcRenderer.invoke(IPC_CHANNELS.characterExportDirectory),
    chooseCharacterExportDirectory: () => ipcRenderer.invoke(IPC_CHANNELS.characterExportChoose),
    exportCharacterModel: (key: string, filename: string, overwrite: boolean, bytes?: Uint8Array) =>
        ipcRenderer.invoke(IPC_CHANNELS.characterExport, key, filename, overwrite, bytes),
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
