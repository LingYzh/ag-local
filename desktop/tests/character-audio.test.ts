import { createHash } from 'node:crypto';
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { listCharacterAudio, readCharacterAudio } from '../src/main/character-audio';

let root: string;

async function resource(directory: string, logical: string, bytes: Uint8Array): Promise<string> {
    const hash = createHash('md5').update(bytes).digest('hex');
    const target = join(directory, hash[0], hash[1], `${hash}.ys`);
    await mkdir(join(directory, hash[0], hash[1]), { recursive: true });
    await writeFile(target, bytes);
    return `${logical}|${hash}|${bytes.byteLength}`;
}

async function fixture(): Promise<void> {
    const windows = join(root, 'AetherGazer_Data', 'StreamingAssets', 'Windows');
    const voice = join(root, 'AetherGazer_Data', 'StreamingAssets', 'Voice');
    await mkdir(windows, { recursive: true });
    const mainRows = [
        await resource(windows, 'c_1170.acb', Buffer.from('@UTF c_1170_attack1 c_1170_skill1')),
        await resource(windows, 'c_117001.acb', Buffer.from('@UTF c_117001_skill1')),
        await resource(windows, 'c_6056.acb', Buffer.from('@UTF c_6056_attack6')),
    ];
    await writeFile(join(windows, 'AssetHash_Info.bytes'), JSON.stringify({ appVersion: 307, buildCode: 321, assetHashList: mainRows }));
    for (const language of ['zh', 'ja'] as const) {
        const directory = join(voice, language);
        await mkdir(directory, { recursive: true });
        const acb = await resource(directory, 'vo_bat_1170.acb', Buffer.from('@UTF v_b_1170_appear v_b_1170_win'));
        const awb = await resource(directory, 'vo_bat_1170.awb', Buffer.from('AFS2 synthetic'));
        const index = {
            versionName: language,
            version: 30700321,
            assetHashList: [acb, awb],
        };
        await writeFile(join(directory, `voice_hash_${language}_30700321.bytes`), JSON.stringify(index));
    }
}

describe('character audio catalog', () => {
    beforeEach(async () => {
        root = await mkdtemp(join(tmpdir(), 'character-audio-test-'));
        await fixture();
    });
    afterEach(async () => { await rm(root, { recursive: true, force: true }); });

    it('lists only exact zh/ja role banks and c_ skill banks', async () => {
        const tracks = await listCharacterAudio(root, '1170-naive');
        expect(tracks.map(track => track.id)).toEqual(expect.arrayContaining([
            'voice:zh:vo_bat_1170:v_b_1170_appear',
            'voice:ja:vo_bat_1170:v_b_1170_appear',
            'skill:c_1170:c_1170_attack1',
        ]));
        expect(tracks.some(track => track.id.includes('story'))).toBe(false);
        expect(tracks.some(track => track.id.includes('c_117001'))).toBe(false);
    });

    it('finds the transformed actor bank for Brahma and her outfits', async () => {
        for (const key of ['1020', '102001-naive', '102003']) {
            const tracks = await listCharacterAudio(root, key);
            expect(tracks.some(track => track.id === 'skill:c_6056:c_6056_attack6')).toBe(true);
        }
        expect((await listCharacterAudio(root, '1170')).some(track => track.id.includes('6056'))).toBe(false);
    });

    it('uses the confirmed hero voice bank for an outfit while keeping skill banks exact', async () => {
        const tracks = await listCharacterAudio(root, '117001');
        expect(tracks.some(track => track.id === 'voice:zh:vo_bat_1170:v_b_1170_appear')).toBe(true);
        expect(tracks.some(track => track.id === 'skill:c_117001:c_117001_skill1')).toBe(true);
        expect(tracks.some(track => track.id === 'skill:c_1170:c_1170_attack1')).toBe(false);
    });

    it('does not silently fall back to a system decoder', async () => {
        const tracks = await listCharacterAudio(root, '1170');
        await expect(readCharacterAudio(root, '1170', tracks[0].id, join(root, 'missing-runtime')))
            .rejects.toThrow('随包音频解码器不可用');
    });
});
