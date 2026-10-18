import type { FoundationFault, LifecycleState } from './contracts';

export type LocalGameProgressStage = 'checking' | 'preparing' | 'starting' | 'binding' | 'stopping';

export type LocalGameEventCode =
    | 'LOCAL_GAME_CONFIGURED'
    | 'LOCAL_GAME_CONFIGURATION_INVALID'
    | 'LOCAL_GAME_SAVE_UNAVAILABLE'
    | 'LOCAL_GAME_STARTING'
    | 'LOCAL_GAME_PROGRESS_CHECKING'
    | 'LOCAL_GAME_PROGRESS_PREPARING'
    | 'LOCAL_GAME_PROGRESS_STARTING'
    | 'LOCAL_GAME_PROGRESS_BINDING'
    | 'LOCAL_GAME_PROGRESS_STOPPING'
    | 'LOCAL_GAME_READY'
    | 'LOCAL_GAME_STOPPING'
    | 'LOCAL_GAME_STOPPED'
    | 'LOCAL_GAME_EXPIRED'
    | 'LOCAL_GAME_FAILED';

export interface LocalGameEvent {
    id: string;
    at: string;
    level: 'info' | 'success' | 'warning' | 'error';
    code: LocalGameEventCode;
}

export interface LocalGameListener {
    capability: 'sdk' | 'gateway' | 'authentication';
    address: '127.0.0.1';
    port: number;
    ready: boolean;
}

export interface LocalGameSaveSummary {
    verified: true;
    revision: number;
    transactionCount: number;
    updatedAt: string;
}

export interface LocalGameSnapshot {
    state: 'READY' | 'STOPPED';
    scope: 'local-game';
    serviceReady: boolean;
    businessReady: false;
    hallPassed: false;
    instanceId: string;
    manifestSha256: string;
    profileSha256: string;
    startedAt: string;
    expiresAt: string;
    outputDirectory: string;
    listeners: LocalGameListener[];
    save: LocalGameSaveSummary;
}

export interface LocalGameStatus {
    state: LifecycleState;
    scope: 'local-game';
    serviceReady: boolean;
    businessReady: false;
    hallPassed: false;
    ownerId: string | null;
    configured: boolean;
    canStart: boolean;
    canStop: boolean;
    phase: LocalGameProgressStage | null;
    snapshot: LocalGameSnapshot | null;
    save: LocalGameSaveSummary | null;
    lastError: FoundationFault | null;
    events: LocalGameEvent[];
}
