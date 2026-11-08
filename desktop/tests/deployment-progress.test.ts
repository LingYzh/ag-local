import { describe, expect, it } from 'vitest';
import { progressParser, PROGRESS_PREFIX } from '../src/main/deployment-progress';
import { runChild } from '../src/main/deployment-setup';

describe('deployment progress stream', () => {
    it('handles split, combined, invalid and trailing frames without exposing stderr', () => {
        const received: unknown[] = [];
        const parser = progressParser(item => received.push(item));
        const frame = (stage: string, completed: number, total: number) => PROGRESS_PREFIX + JSON.stringify({ version: 1, stage, completed, total });
        const text = frame('bundle', 1, 2) + '\nsecret\n' + frame('engine', 101, 100) + '\n' + frame('engine', 2, 2);
        parser.write(Buffer.from(text.slice(0, 12))); parser.write(Buffer.from(text.slice(12))); parser.end();
        expect(received).toEqual([{ version: 1, stage: 'bundle', completed: 1, total: 2 }, { version: 1, stage: 'engine', completed: 2, total: 2 }]);
    });
    it('rejects duplicate keys even when one key is escaped', () => {
        const received: unknown[] = [];
        const parser = progressParser(item => received.push(item));
        parser.write(Buffer.from(PROGRESS_PREFIX + '{"version":1,"stage":"engine","completed":0,"\\u0063ompleted":1,"total":2}\n'));
        expect(received).toEqual([]);
    });
    it('observes progress from a real pipe before final stdout', async () => {
        const received: unknown[] = [];
        const source = `process.stderr.write(${JSON.stringify(PROGRESS_PREFIX)} + JSON.stringify({version:1,stage:'engine',completed:1,total:2}) + '\\n'); process.stderr.write('private text\\n'); setTimeout(() => process.stdout.write('{"valid":true}\\n'), 200);`;
        const child = runChild(process.execPath, ['-e', source], undefined, item => received.push(item));
        await new Promise(resolve => setTimeout(resolve, 120));
        expect(received).toHaveLength(1);
        expect(await child).toEqual({ valid: true });
    });
});
