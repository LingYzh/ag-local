import type { GmSendPayload } from '../../shared/gm-contracts';

export class GmOperationIdTracker {
    private fingerprint: string | null = null;
    private operationId: string | null = null;

    constructor(private readonly createOperationId: () => string) {}

    forPayload(payload: GmSendPayload): string {
        const fingerprint = JSON.stringify(payload);
        if (this.fingerprint !== fingerprint || !this.operationId) {
            this.fingerprint = fingerprint;
            this.operationId = this.createOperationId();
        }
        return this.operationId;
    }

    confirmSuccess(operationId: string): void {
        if (this.operationId !== operationId) return;
        this.fingerprint = null;
        this.operationId = null;
    }
}
