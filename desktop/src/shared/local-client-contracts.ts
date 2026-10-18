import type { FoundationFault } from './contracts';

export type LocalClientState = 'idle' | 'checking' | 'credentials' | 'launching'
    | 'running' | 'closed' | 'cancelled' | 'failed' | 'unknown';

export interface LocalClientStatus {
    state: LocalClientState;
    canLaunch: boolean;
    blocksServiceShutdown: boolean;
    operationId: string | null;
    runId: string | null;
    startedAt: string | null;
    exitedAt: string | null;
    lastError: FoundationFault | null;
}
