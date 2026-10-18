/** Fence new mutations for the whole asynchronous shutdown, including its waits. */
export class DesktopCloseGuard {
    private closing = false;

    get pending(): boolean {
        return this.closing;
    }

    assertOpen(): void {
        if (this.closing) {
            throw { code: 'DESKTOP_CLOSING', detail: '管理窗口正在正常关闭，请等待服务退出。' };
        }
    }

    async shutdown(operation: () => Promise<void>): Promise<void> {
        this.assertOpen();
        this.closing = true;
        try {
            await operation();
        } catch (error) {
            this.closing = false;
            throw error;
        }
    }
}
