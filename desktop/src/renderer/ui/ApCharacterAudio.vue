<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import type { CharacterAudioTrack } from '../../shared/character-models';
import ApCharacterPlayback from './ApCharacterPlayback.vue';
import ApStudioScroll from './ApStudioScroll.vue';
import ApStudioSelect from './ApStudioSelect.vue';

const props = defineProps<{
    modelKey: string;
    volume?: number;
    muted?: boolean;
}>();

const emit = defineEmits<{ catalog: [tracks: CharacterAudioTrack[]] }>();
const tracks = ref<CharacterAudioTrack[]>([]);
const selected = ref('');
const playing = ref(false);
const busy = ref(false);
const listed = ref(false);
const error = ref('');
const group = ref('');
const groups = computed(() => [...new Set(tracks.value.map(track => track.group))]);

const groupNames: Record<string, string> = {
    'zh-battle': '中文战斗语音',
    'zh-system': '中文互动语音',
    'ja-battle': '日文战斗语音',
    'ja-system': '日文互动语音',
    skill: '角色音效',
};

const groupOptions = computed(() =>
    groups.value.map(key => ({ id: key, label: groupNames[key] ?? key })),
);

const cueNames: Record<string, string> = {
    appear: '登场', choose: '选择角色', cloth: '换装', greet: '问候', idle: '待机', talk: '交谈',
    trust: '好感', atk: '攻击', attack: '普攻', avoid: '闪避', skill: '技能', team: '编队',
    get: '获得角色', equip: '装备', hit: '受击', dead: '倒下', run: '奔跑', relax: '放松',
    leader: '队长', assistant: '助理', admin: '管理员', skillup: '技能升级', battle: '战斗',
};

function cueLabel(cue: string) {
    const short = cue.replace(/^(?:v_[bs]|c)_\d+_/, '');
    const match = /^([a-z]+)(\d*)$/.exec(short);
    return match && cueNames[match[1]] ? cueNames[match[1]] + (match[2] ? ' ' + match[2] : '') : short;
}

const options = computed(() =>
    tracks.value
        .filter(track => track.group === group.value)
        .map(track => ({ id: track.id, label: cueLabel(track.label) })),
);

let context: AudioContext | undefined;
let gainNode: GainNode | undefined;
let source: AudioBufferSourceNode | undefined;
let revision = 0;

function syncGain() {
    if (!gainNode) return;
    gainNode.gain.value = props.muted ? 0 : Math.max(0, Math.min(1, props.volume ?? 1));
}

watch([() => props.volume, () => props.muted], syncGain);

function stop() {
    revision++;
    if (source) {
        source.onended = null;
        source.stop();
        source.disconnect();
        source = undefined;
    }
    playing.value = false;
    busy.value = false;
}

function select(id: string) {
    stop();
    error.value = '';
    selected.value = id;
}

function selectGroup(value: string) {
    group.value = value;
    const greeting = options.value.find(track => track.id.endsWith('_greet'));
    select(greeting?.id ?? options.value[0]?.id ?? '');
}

async function playTrack(id: string) {
    select(id);
    await toggle();
}

async function toggle() {
    if (playing.value) {
        stop();
        return;
    }
    const version = ++revision;
    error.value = '';
    busy.value = true;
    try {
        if (!context) {
            context = new AudioContext();
            gainNode = context.createGain();
            gainNode.connect(context.destination);
            syncGain();
        }
        await context.resume();
        if (version !== revision) return;
        const response = await window.apDesktop!.readCharacterAudio(props.modelKey, selected.value);
        if (version !== revision) return;
        if (!response.ok) throw new Error(response.error.detail);
        const buffer = await context.decodeAudioData(new Uint8Array(response.value).buffer);
        if (version !== revision) return;
        source = context.createBufferSource();
        source.buffer = buffer;
        source.connect(gainNode ?? context.destination);
        source.onended = () => {
            source?.disconnect();
            source = undefined;
            playing.value = false;
        };
        source.start();
        playing.value = true;
    } catch (cause) {
        if (version === revision) error.value = cause instanceof Error ? cause.message : '声音播放失败。';
    } finally {
        if (version === revision) busy.value = false;
    }
}

watch(() => props.modelKey, async (key, _, onCleanup) => {
    let current = true;
    onCleanup(() => {
        current = false;
        stop();
    });
    tracks.value = [];
    emit('catalog', []);
    listed.value = false;
    selected.value = '';
    error.value = '';
    try {
        const result = await window.apDesktop!.listCharacterAudio(key);
        if (!current) return;
        if (!result.ok) throw new Error(result.error.detail);
        tracks.value = result.value;
        emit('catalog', result.value);
        listed.value = true;
        selectGroup(groups.value.includes('zh-system') ? 'zh-system' : groups.value[0] ?? '');
    } catch (cause) {
        if (current) error.value = cause instanceof Error ? cause.message : '读取角色声音失败。';
    }
}, { immediate: true });

onBeforeUnmount(() => {
    stop();
    void context?.close();
});
</script>

<template>
    <div v-if="groups.length" class="audio-controls">
        <ApStudioSelect
            class="audio-group-select"
            label="声音类别"
            :options="groupOptions"
            :model-value="group"
            compact
            @update:model-value="selectGroup"
        />
        <ApCharacterPlayback
            label="声音"
            :tracks="options"
            :selected="selected"
            :playing="playing"
            :busy="busy"
            @select="select"
            @toggle="toggle"
        />
        <ApStudioScroll max-height="260px">
            <div class="audio-list" role="list" aria-label="语音快捷列表">
                <button
                    v-for="item in options"
                    :key="item.id"
                    type="button"
                    class="audio-row"
                    :class="{ active: item.id === selected, playing: item.id === selected && playing }"
                    :disabled="busy"
                    @click="playTrack(item.id)"
                >
                    <span class="audio-dot"></span>
                    <span>{{ item.label }}</span>
                </button>
            </div>
        </ApStudioScroll>
    </div>
    <small v-if="error" role="status">{{ error }}</small>
    <small v-else-if="listed && !tracks.length" role="status">本机没有匹配此角色的声音资源</small>
</template>

<style scoped>
.audio-controls {
    display: flex;
    flex-direction: column;
    gap: 8px;
}

.audio-group-select {
    width: 100%;
}

.audio-controls :deep(.playback) {
    flex-wrap: wrap;
}

.audio-list {
    display: grid;
    gap: 3px;
}

.audio-row {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    padding: 6px 8px;
    border: 1px solid transparent;
    border-radius: 7px;
    background: transparent;
    color: var(--ag-ink-primary);
    font: 500 12px var(--ag-font-sans);
    text-align: left;
    cursor: pointer;
}

.audio-row:hover:not(:disabled) {
    background: var(--ag-bg-hover);
}

.audio-row.active {
    border-color: var(--ag-border-accent);
    background: var(--ag-accent-soft);
    color: var(--ag-accent);
}

.audio-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    flex-shrink: 0;
    background: var(--ag-border-strong);
}

.audio-row.active .audio-dot {
    background: var(--ag-accent);
}
</style>
