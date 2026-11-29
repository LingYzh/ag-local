export interface CharacterLibrary {
    models: string[];
    isLocalization: boolean | null;
    clientDirectory: string | null;
}

export interface CharacterCacheStatus {
    phase: 'idle' | 'running' | 'pausing' | 'paused' | 'complete' | 'error';
    directory: string | null;
    ready: number;
    total: number;
    failed: number;
    currentKey: string | null;
    detail: string | null;
}

export function characterModelKey(filename: string): string | undefined {
    const id = /^(\d{4,6}(?:-naive)?)\.glb$/i.exec(filename)
        ?? /\[(\d{4,6}(?:-naive)?)\]\.glb$/i.exec(filename);
    return id?.[1].toLowerCase();
}

export interface CharacterExportResult { path: string; exists: boolean }

export interface CharacterAudioTrack { id: string; label: string; group: string }

export interface CharacterMedia {
    motions: string[];
    forms: { id: string; label: string }[];
}
