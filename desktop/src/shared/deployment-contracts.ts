export interface DeploymentSave { id: string; name: string; nickname: string | null; level: number | null; lastUsedLabel: string; updatedAt: string | null; metadataError: boolean; origin: 'inherited' | 'new' | null }
export type DeploymentRequest = { mode: 'new'; name: string; skipPrologue: boolean } | { mode: 'existing'; saveId: string };
export interface DeploymentSetupStatus {
    supported: boolean; needsSetup: boolean; busy: boolean;
    state: 'idle' | 'preparing' | 'confirming' | 'failed' | 'complete';
    stage: string | null; errorText: string | null;
    progress?: { percent: number | null; detail?: string | null; elapsedSeconds?: number } | null;
    clientDirectory: string | null; clientLabel: string | null; dataDirectory: string | null;
    pendingClientDirectory: string | null; clientVersion: string | null; pendingClientVersion: string | null;
    saves: DeploymentSave[]; activeSaveId: string | null;
    pendingPreparation?: { name: string; skipPrologue: boolean } | null;
}
export function isDeploymentSaveName(value: string): boolean {
    const name = value.trim();
    return [...name].length >= 1 && [...name].length <= 60 && /^[\p{L}\p{M}\p{N}\p{P}\p{S} ]+$/u.test(name);
}
export function normalizeDeploymentRequest(value: unknown): DeploymentRequest {
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('DEPLOYMENT_REQUEST_INVALID');
    const r = value as Record<string, unknown>;
    const keys = Object.keys(r).sort().join(',');
    if (r.mode === 'new' && keys === 'mode,name,skipPrologue' && typeof r.name === 'string'
        && isDeploymentSaveName(r.name) && typeof r.skipPrologue === 'boolean') {
        return { mode: 'new', name: r.name.trim(), skipPrologue: r.skipPrologue };
    }
    if (r.mode === 'existing' && keys === 'mode,saveId' && typeof r.saveId === 'string'
        && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(r.saveId)) {
        return { mode: 'existing', saveId: r.saveId };
    }
    throw new Error('DEPLOYMENT_REQUEST_INVALID');
}
