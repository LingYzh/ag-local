import { execFile } from 'node:child_process';
import { copyFile, mkdtemp, readFile, readdir, rm, stat } from 'node:fs/promises';
import { isAbsolute, join } from 'node:path';
import { tmpdir } from 'node:os';
import { promisify } from 'node:util';
import type { CharacterAudioTrack } from '../shared/character-models';
import outfits from '../../../tools/research/character_outfits.json';
import forms from '../../../tools/research/character_forms.json';

const execute = promisify(execFile);
const MODEL_KEY = /^(\d{4,6})(?:-naive)?$/i;
const HASH = /^[a-f0-9]{32}$/i;
const VOICE_INDEX = /^voice_hash_(zh|ja)_(\d+)\.bytes$/i;
const WAV_MAGIC = 'RIFF';

type VoiceLanguage = 'zh' | 'ja';
type VoiceKind = 'bat' | 'sys';

interface JsonObject { [key: string]: unknown }

interface VoiceAsset {
    hash: string;
    size: number;
}
interface MainIndex {
    directory: string;
    version: number;
    assets: Map<string, VoiceAsset>;
}

interface VoiceIndex {
    language: VoiceLanguage;
    directory: string;
    assets: Map<string, VoiceAsset>;
}

interface VoiceBank {
    source: 'voice';
    language: VoiceLanguage;
    kind: VoiceKind;
    name: string;
    inputPath: string;
    companionPath: string;
    cues: string[];
}

interface SkillBank {
    source: 'skill';
    name: string;
    inputPath: string;
    cues: string[];
}

type AudioBank = VoiceBank | SkillBank;

interface StreamInfo {
    index: number;
    name: string;
}

interface CommandFailure extends Error {
    stdout?: string | Buffer;
    stderr?: string | Buffer;
}

const mainIndexCache = new Map<string, Promise<MainIndex>>();
const voiceIndexCache = new Map<string, Promise<VoiceIndex | undefined>>();
const bankCache = new Map<string, Promise<AudioBank[]>>();
const outfitCatalog = outfits as Record<string, { hero?: number }>;

function object(value: unknown, message: string): JsonObject {
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error(message);
    return value as JsonObject;
}

async function parseJson(path: string, message: string): Promise<JsonObject> {
    try {
        const text = (await readFile(path, 'utf8')).replace(/^\uFEFF/, '');
        return object(JSON.parse(text), message);
    } catch (error) {
        if (error instanceof SyntaxError) throw new Error(message);
        throw error;
    }
}

function numberField(value: JsonObject, key: string, message: string): number {
    const result = value[key];
    if (typeof result !== 'number' || !Number.isSafeInteger(result) || result < 0) throw new Error(message);
    return result;
}

function modelId(modelKey: string): string {
    const match = typeof modelKey === 'string' ? MODEL_KEY.exec(modelKey) : null;
    if (!match) throw new Error('角色编号无效。');
    return match[1];
}

function voiceModels(model: string): string[] {
    const hero = outfitCatalog[model]?.hero;
    const parent = typeof hero === 'number' && Number.isSafeInteger(hero) ? String(hero) : undefined;
    return parent && parent !== model ? [model, parent] : [model];
}

function audioModelGroups(model: string): string[][] {
    const ordinary = voiceModels(model);
    const catalog = forms as Record<string, Record<string, { source_model?: number }>>;
    const groups = [ordinary];
    for (const [id, form] of Object.entries(catalog[model] ?? {})) {
        if (!form.source_model) continue;
        const sources = ordinary.map(owner => catalog[owner]?.[id]?.source_model).filter(Boolean).map(String);
        groups.push([...new Set(sources)]);
    }
    return groups;
}

function cacheKey(client: string): string {
    return client.toLowerCase();
}

function rowAsset(row: unknown, matcher: RegExp): [string, VoiceAsset] | undefined {
    if (typeof row !== 'string') return undefined;
    const parts = row.split('|');
    if (parts.length !== 3 || !matcher.test(parts[0]) || !HASH.test(parts[1])) return undefined;
    const size = Number(parts[2]);
    if (!Number.isSafeInteger(size) || size < 0) return undefined;
    return [parts[0].toLowerCase(), { hash: parts[1].toLowerCase(), size }];
}

function assetsFromRows(rows: unknown, matcher: RegExp): Map<string, VoiceAsset> {
    if (!Array.isArray(rows)) throw new Error('客户端资源索引格式无法识别。');
    const result = new Map<string, VoiceAsset>();
    for (const row of rows) {
        const entry = rowAsset(row, matcher);
        if (entry) result.set(entry[0], entry[1]);
    }
    return result;
}

async function loadMainIndex(client: string): Promise<MainIndex> {
    if (typeof client !== 'string' || !isAbsolute(client)) throw new Error('客户端目录无效。');
    const directory = join(client, 'AetherGazer_Data', 'StreamingAssets', 'Windows');
    const info = await parseJson(join(directory, 'AssetHash_Info.bytes'), '客户端资源索引格式无法识别。');
    const appVersion = numberField(info, 'appVersion', '客户端版本信息无法识别。');
    const buildCode = numberField(info, 'buildCode', '客户端版本信息无法识别。');
    const version = appVersion * 100000 + buildCode;
    if (!Number.isSafeInteger(version)) throw new Error('客户端版本信息无法识别。');
    return {
        directory,
        version,
        assets: assetsFromRows(info.assetHashList, /^c_\d{4,6}(?:\d{2})?\.acb$/i),
    };
}

function mainIndex(client: string): Promise<MainIndex> {
    const key = cacheKey(client);
    const existing = mainIndexCache.get(key);
    if (existing) return existing;
    const pending = loadMainIndex(client);
    mainIndexCache.set(key, pending);
    pending.catch(() => { if (mainIndexCache.get(key) === pending) mainIndexCache.delete(key); });
    return pending;
}

async function loadVoiceIndex(main: MainIndex, language: VoiceLanguage): Promise<VoiceIndex | undefined> {
    const directory = join(main.directory, '..', 'Voice', language);
    let entries;
    try { entries = await readdir(directory, { withFileTypes: true }); }
    catch (error) {
        if ((error as NodeJS.ErrnoException).code === 'ENOENT') return undefined;
        throw error;
    }
    const file = entries.find(entry => {
        if (!entry.isFile()) return false;
        const match = VOICE_INDEX.exec(entry.name);
        return match !== null && match[1].toLowerCase() === language && Number(match[2]) === main.version;
    });
    if (!file) return undefined;
    const parsed = await parseJson(join(directory, file.name), '客户端语音索引格式无法识别。');
    if (Number(parsed.version) !== main.version || parsed.versionName !== language) {
        throw new Error('客户端语音索引版本不匹配。');
    }
    return {
        language,
        directory,
        assets: assetsFromRows(parsed.assetHashList, /^vo_(?:bat|sys)_\d{4,6}\.(?:acb|awb)$/i),
    };
}

function voiceIndex(main: MainIndex, client: string, language: VoiceLanguage): Promise<VoiceIndex | undefined> {
    const key = `${cacheKey(client)}|${language}`;
    const existing = voiceIndexCache.get(key);
    if (existing) return existing;
    const pending = loadVoiceIndex(main, language);
    voiceIndexCache.set(key, pending);
    pending.catch(() => { if (voiceIndexCache.get(key) === pending) voiceIndexCache.delete(key); });
    return pending;
}

async function physicalAsset(directory: string, asset: VoiceAsset): Promise<string | undefined> {
    const path = join(directory, asset.hash[0], asset.hash[1], `${asset.hash}.ys`);
    try {
        const metadata = await stat(path);
        return metadata.isFile() && metadata.size === asset.size ? path : undefined;
    } catch (error) {
        if ((error as NodeJS.ErrnoException).code === 'ENOENT') return undefined;
        throw error;
    }
}

function escaped(value: string): string {
    return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function extractCues(bytes: Uint8Array, prefix: string): string[] {
    const text = Buffer.from(bytes).toString('latin1');
    const expression = new RegExp(`(?:^|[^A-Za-z0-9_])(${escaped(prefix)}_[A-Za-z0-9_]+)(?![A-Za-z0-9_])`, 'g');
    const result: string[] = [];
    const seen = new Set<string>();
    for (let match = expression.exec(text); match; match = expression.exec(text)) {
        const cue = match[1];
        if (!seen.has(cue)) { seen.add(cue); result.push(cue); }
    }
    return result;
}

async function voiceBanks(main: MainIndex, client: string, models: string[]): Promise<VoiceBank[]> {
    const result: VoiceBank[] = [];
    for (const language of ['zh', 'ja'] as const) {
        const index = await voiceIndex(main, client, language);
        if (!index) continue;
        for (const kind of ['bat', 'sys'] as const) {
            for (const candidate of models) {
                const name = `vo_${kind}_${candidate}`;
                const acb = index.assets.get(`${name}.acb`);
                const awb = index.assets.get(`${name}.awb`);
                if (!acb || !awb) continue;
                const acbPath = await physicalAsset(index.directory, acb);
                const awbPath = await physicalAsset(index.directory, awb);
                if (!acbPath || !awbPath) continue;
                const prefix = `v_${kind === 'bat' ? 'b' : 's'}_${candidate}`;
                const found = extractCues(await readFile(acbPath), prefix);
                if (found.length) result.push({ source: 'voice', language, kind, name, inputPath: awbPath,
                    companionPath: acbPath, cues: found });
                break;
            }
        }
    }
    return result;
}

async function skillBanks(main: MainIndex, model: string): Promise<SkillBank[]> {
    const result: SkillBank[] = [];
    const matcher = new RegExp(`^c_${escaped(model)}\\.acb$`, 'i');
    for (const [logical, asset] of main.assets) {
        if (!matcher.test(logical)) continue;
        const path = await physicalAsset(main.directory, asset);
        if (!path) continue;
        const name = logical.slice(0, -4);
        const found = extractCues(await readFile(path), name);
        if (found.length) result.push({ source: 'skill', name, inputPath: path, cues: found });
    }
    return result.sort((left, right) => left.name.localeCompare(right.name));
}

async function banks(client: string, model: string): Promise<AudioBank[]> {
    const key = `${cacheKey(client)}|${model}`;
    const existing = bankCache.get(key);
    if (existing) return existing;
    const pending = (async () => {
        const main = await mainIndex(client);
        const result: AudioBank[] = [];
        for (const group of audioModelGroups(model)) {
            result.push(...await voiceBanks(main, client, group));
            for (const owner of group) {
                const effects = await skillBanks(main, owner);
                if (effects.length) {
                    result.push(...effects);
                    break;
                }
            }
        }
        return result;
    })();
    bankCache.set(key, pending);
    pending.catch(() => { if (bankCache.get(key) === pending) bankCache.delete(key); });
    return pending;
}

function trackId(bank: AudioBank, cue: string): string {
    return bank.source === 'voice'
        ? `voice:${bank.language}:${bank.name}:${cue}`
        : `skill:${bank.name}:${cue}`;
}

function groupFor(bank: AudioBank): string {
    if (bank.source === 'skill') return 'skill';
    const language = bank.language === 'zh' ? 'zh' : 'ja';
    return `${language}-${bank.kind === 'bat' ? 'battle' : 'system'}`;
}

/**
 * Lists only role-owned voice banks and c_<model> skill banks. Story,
 * activity, common and multi-character banks are intentionally excluded.
 */
export async function listCharacterAudio(client: string, modelKey: string): Promise<CharacterAudioTrack[]> {
    const model = modelId(modelKey);
    const result: CharacterAudioTrack[] = [];
    for (const bank of await banks(client, model)) {
        for (const cue of bank.cues) result.push({ id: trackId(bank, cue), label: cue, group: groupFor(bank) });
    }
    return result;
}

async function decoderPath(runtime: string): Promise<string> {
    if (typeof runtime !== 'string' || !isAbsolute(runtime)) throw new Error('音频运行时目录无效。');
    const names = process.platform === 'win32' ? ['vgmstream-cli.exe', 'vgmstream-cli'] : ['vgmstream-cli', 'vgmstream-cli.exe'];
    const candidates = names.flatMap(name => [
        join(runtime, 'vgmstream', name), join(runtime, 'audio', name), join(runtime, 'audio', 'bin', name), join(runtime, name),
    ]);
    for (const path of candidates) {
        try { if ((await stat(path)).isFile()) return path; } catch { /* Try the next packaged layout. */ }
    }
    throw new Error('随包音频解码器不可用（需要 vgmstream-cli）。');
}

function commandDetail(error: unknown): string {
    const cause = error as CommandFailure;
    const output = [cause.stdout, cause.stderr].filter(value => value !== undefined)
        .map(value => Buffer.isBuffer(value) ? value.toString('utf8') : String(value)).join('\n').trim();
    return output.slice(-500);
}

async function runDecoder(decoder: string, args: string[], maxBuffer: number): Promise<string> {
    try {
        const result = await execute(decoder, args, { encoding: 'utf8', windowsHide: true, timeout: 120000, maxBuffer });
        return [result.stdout, result.stderr].map(value => String(value ?? '')).join('\n');
    } catch (error) {
        const detail = commandDetail(error);
        throw new Error(detail ? `音频解码失败：${detail}` : '音频解码失败。');
    }
}

async function metadata(decoder: string, input: string): Promise<StreamInfo[]> {
    const text = await runDecoder(decoder, ['-m', '-s', '1', '-S', '0', input], 8 * 1024 * 1024);
    const result: StreamInfo[] = [];
    const expression = /stream index:\s*(\d+)\s*\r?\nstream name:\s*([^\r\n]+)/g;
    for (let match = expression.exec(text); match; match = expression.exec(text)) {
        const index = Number(match[1]);
        const name = match[2].trim();
        if (Number.isSafeInteger(index) && index > 0 && name) result.push({ index, name });
    }
    if (!result.length) throw new Error('音频容器没有可播放的语音流。');
    return result;
}

function streamHasCue(stream: StreamInfo, cue: string): boolean {
    return stream.name.split(';').map(value => value.trim()).includes(cue);
}

function validWav(bytes: Buffer): Uint8Array {
    if (bytes.length < 12 || bytes.toString('ascii', 0, 4) !== WAV_MAGIC || bytes.toString('ascii', 8, 12) !== 'WAVE') {
        throw new Error('音频解码器没有输出有效 WAV。');
    }
    return new Uint8Array(bytes);
}

function selectedBank(audioBanks: AudioBank[], id: string, model: string): { bank: AudioBank; cue: string } {
    const voice = /^voice:(zh|ja):vo_(bat|sys)_(\d{4,6}):(v_(b|s)_(\d{4,6})_[A-Za-z0-9_]+)$/.exec(id);
    if (voice) {
        const expectedPrefix = voice[2] === 'bat' ? 'b' : 's';
        if (!audioModelGroups(model).flat().includes(voice[3]) || voice[6] !== voice[3] || voice[5] !== expectedPrefix) {
            throw new Error('角色声音编号无效。');
        }
        const bank = audioBanks.find(item => item.source === 'voice' && item.language === voice[1]
            && item.name === `vo_${voice[2]}_${voice[3]}`);
        if (!bank || !bank.cues.includes(voice[4])) throw new Error('角色声音不存在。');
        return { bank, cue: voice[4] };
    }
    const skill = /^skill:(c_(\d{4,6}(?:\d{2})?)):(c_(\d{4,6}(?:\d{2})?)_[A-Za-z0-9_]+)$/.exec(id);
    if (skill) {
        const bank = audioBanks.find(item => item.source === 'skill' && item.name === skill[1]);
        if (!bank || !audioModelGroups(model).flat().includes(skill[2]) || !bank.cues.includes(skill[3])) throw new Error('角色技能声音不存在。');
        return { bank, cue: skill[3] };
    }
    throw new Error('角色声音编号无效。');
}

/**
 * Decodes one representative stream for the requested cue. The client uses
 * hashed `.ys` names, so ACB/AWB pairs are copied to a private temporary
 * directory with their logical names for vgmstream companion lookup.
 */
export async function readCharacterAudio(
    client: string, modelKey: string, id: string, runtime: string,
): Promise<Uint8Array> {
    const model = modelId(modelKey);
    const selected = selectedBank(await banks(client, model), id, model);
    const decoder = await decoderPath(runtime);
    const temporary = await mkdtemp(join(tmpdir(), 'masurca-regulus-audio-'));
    try {
        const inputName = selected.bank.source === 'voice' ? `${selected.bank.name}.awb` : `${selected.bank.name}.acb`;
        const input = join(temporary, inputName);
        if (selected.bank.source === 'voice') {
            await copyFile(selected.bank.companionPath, join(temporary, `${selected.bank.name}.acb`));
            await copyFile(selected.bank.inputPath, join(temporary, `${selected.bank.name}.awb`));
        } else {
            await copyFile(selected.bank.inputPath, input);
        }
        const streams = await metadata(decoder, input);
        const stream = streams.find(item => streamHasCue(item, selected.cue));
        if (!stream) throw new Error('角色声音没有匹配的音频流。');
        const output = join(temporary, `${selected.bank.name}-${stream.index}.wav`);
        await runDecoder(decoder, ['-s', String(stream.index), '-o', output, input], 2 * 1024 * 1024);
        return validWav(await readFile(output));
    } finally {
        await rm(temporary, { recursive: true, force: true });
    }
}
