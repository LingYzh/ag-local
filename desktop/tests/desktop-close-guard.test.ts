import { describe, expect, it } from 'vitest';
import { DesktopCloseGuard } from '../src/main/desktop-close-guard';

describe('desktop asynchronous shutdown fence', () => {
    it('prevents a new child from starting while another shutdown is still pending', async () => {
        const guard = new DesktopCloseGuard();
        let resolveStop!: () => void;
        let starts = 0;
        const stop = new Promise<void>(resolve => { resolveStop = resolve; });
        function start(): void {
            guard.assertOpen();
            starts += 1;
        }
        const shutdown = guard.shutdown(async () => {
            await Promise.resolve(); // local service already stopped
            await stop; // another owned service is still draining
        });
        await Promise.resolve();
        expect(() => start()).toThrow();
        expect(starts).toBe(0);
        resolveStop();
        await shutdown;
        expect(() => start()).toThrow();
        expect(guard.pending).toBe(true);
    });

    it('keeps the window usable after cleanup fails without losing the failure', async () => {
        const guard = new DesktopCloseGuard();
        const failure = new Error('owned shutdown has not been confirmed');
        await expect(guard.shutdown(async () => { throw failure; })).rejects.toBe(failure);
        expect(guard.pending).toBe(false);
        expect(() => guard.assertOpen()).not.toThrow();
    });
});
