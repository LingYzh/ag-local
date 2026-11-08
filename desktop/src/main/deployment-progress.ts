import { parseJsonBytes } from '../service/compatibility/json';

export const PROGRESS_PREFIX = 'AGLOCAL_SETUP_PROGRESS ';
export const helperStages = ['bundle', 'engine', 'inspect-client', 'generate-save', 'prepare-binding', 'prepare-client'] as const;
export type HelperStage = typeof helperStages[number];
export interface HelperProgress { version: 1; stage: HelperStage; completed: number; total: number }

export function progressParser(callback: (progress: HelperProgress) => void): { write(part: Buffer): void; end(): void } {
    let pending = ''; let dropping = false;
    function line(value: string): void {
        if (!value.startsWith(PROGRESS_PREFIX)) return;
        try {
            const payload = value.slice(PROGRESS_PREFIX.length);
            const item = parseJsonBytes(Buffer.from(payload, 'ascii'), 'DEPLOYMENT_PROGRESS_INVALID', 'progress') as Record<string, unknown>;
            if (!item || typeof item !== 'object' || Array.isArray(item)
                || Object.keys(item).sort().join(',') !== 'completed,stage,total,version'
                || item.version !== 1 || typeof item.stage !== 'string' || !helperStages.includes(item.stage as HelperStage)
                || typeof item.completed !== 'number' || typeof item.total !== 'number'
                || !Number.isSafeInteger(item.completed) || !Number.isSafeInteger(item.total)
                || item.completed < 0 || item.total < 1 || item.completed > item.total || item.total > 100000) return;
            callback({ version: 1, stage: item.stage as HelperStage, completed: item.completed, total: item.total });
        } catch { /* Ignore untrusted helper output. */ }
    }
    return {
        write(part) {
            for (const byte of part) {
                if (byte === 10) {
                    if (!dropping) line(pending.replace(/\r$/, ''));
                    pending = ''; dropping = false;
                } else if (!dropping) {
                    if (pending.length >= 4096 || byte > 127) { pending = ''; dropping = true; }
                    else pending += String.fromCharCode(byte);
                }
            }
        },
        end() { if (!dropping && pending) line(pending.replace(/\r$/, '')); },
    };
}
