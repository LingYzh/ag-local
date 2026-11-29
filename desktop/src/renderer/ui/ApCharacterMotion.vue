<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import ApButton from './ApButton.vue';
import ApMotionLibrary from './ApMotionLibrary.vue';
import { characterSequences } from '../../shared/character-sequences';
import ApCharacterChoice from './ApCharacterChoice.vue';
import { actionSoundClock, prepareActionSounds, resolveActionCues, sequenceActionSounds, type ActionLanguage, type ActionCue } from './character-action-sound';
import type { CharacterAudioTrack, CharacterMedia } from '../../shared/character-models';
import type { characterStage } from './character-stage.js';

type Clip = { id: string; label: string; group?: string };

const props = defineProps<{
    modelKey: string;
    form: string;
    stage: ReturnType<typeof characterStage>;
    clips: Clip[];
    clientModel: boolean;
    audioTracks: CharacterAudioTrack[];
    volume?: number;
    muted?: boolean;
}>();

const emit = defineEmits<{
    file: [file: File | undefined];
    busy: [value: boolean];
    forms: [options: CharacterMedia['forms']];
    motionLabel: [label: string];
    battlePlaying: [value: boolean];
}>();

const names = ref<string[]>([]);
const embedded = computed(() => new Map(props.clips.map(clip => [clip.label.replace(/^battle\//, ''), clip])));
const sequences = computed(() => characterSequences([...names.value, ...embedded.value.keys()]));
const options = computed(() => {
    const segments = new Set(sequences.value.flatMap(sequence => sequence.clips));
    return [
        ...props.clips.map(clip => {
            const name = clip.label.replace(/^battle\//, '');
            const segment = segments.has(name);
            return { ...clip, group: '模型自带', segment, label: name === 'ui_stand' ? '展示待机' : battleLabel(name) };
        }),
        ...sequences.value.map(sequence => ({ id: 'sequence/' + sequence.id, label: sequence.label, group: '连贯动作' })),
        ...names.value.filter(name => !embedded.value.has(name)).map(name => ({
            id: 'battle/' + name,
            label: battleLabel(name),
            group: battleGroup(name),
            segment: segments.has(name),
        })),
    ];
});

const defaultClip = props.clips.find(clip => clip.label === 'ui_stand')
    ?? props.clips.find(clip => clip.label === 'battle/stand')
    ?? props.clips.find(clip => /(?:^|[/_ ])(?:idle|stand|rest)(?:$|[_ ])/i.test(clip.label));
const selected = ref(defaultClip?.id ?? props.clips[0]?.id ?? '');
const playing = ref(false);
const working = ref(false);
const listing = ref(false);
const listError = ref('');
const info = ref('');
const language = ref<ActionLanguage>('zh');
const languages = [{ id: 'zh', label: '中文' }, { id: 'ja', label: '日文' }, { id: 'off', label: '关闭' }];

let context: AudioContext | undefined;
let gainNode: GainNode | undefined;
let prepared: { key: string; sounds: Awaited<ReturnType<typeof prepareActionSounds>> } | undefined;
// Keep recently played exports for this look only, including material textures.
const motionFiles = new Map<string, File>();
const maxFileBytes = 64 * 1024 * 1024;
let fileBytes = 0;
let revision = 0;
let closed = false;

const activeLabel = computed(() => {
    const found = options.value.find(item => item.id === selected.value);
    return found?.label ?? '展示待机';
});

watch([playing, selected], ([active, id]) => {
    const clip = props.clips.find(item => item.id === id)?.label ?? id;
    emit('battlePlaying', active && (clip.startsWith('battle/') || id.startsWith('sequence/')));
});
watch(activeLabel, value => emit('motionLabel', value), { immediate: true });

function syncGain() {
    if (!gainNode) return;
    gainNode.gain.value = props.muted ? 0 : Math.max(0, Math.min(1, props.volume ?? 1));
}

watch([() => props.volume, () => props.muted], syncGain);

function battleGroup(name: string) {
    if (name.startsWith('attack')) return '普攻';
    if (name.startsWith('skill')) return '技能';
    if (name.startsWith('story')) return '剧情';
    if (name.startsWith('hit') || name.startsWith('fall') || name === 'dead') return '受击';
    return '移动与其他';
}

function battleLabel(name: string) {
    const numbered = /^(skill_qte|attack|skill|avoid|story|hit)(?:_?(\d+(?:_\d+)*))?$/.exec(name);
    if (numbered) {
        const labels: Record<string, string> = { attack: '普攻', skill: '技能', avoid: '闪避', skill_qte: '连携技能', story: '剧情动作', hit: '受击' };
        return labels[numbered[1]] + (numbered[2] ? ' ' + numbered[2].replaceAll('_', '-') : '') + ' · ' + name;
    }
    const labels: Record<string, string> = {
        appear: '出场', stand: '战斗待机', stand_battle: '战斗姿态', stand_battle_re: '收势',
        run: '奔跑', run_start: '起跑', relax: '放松', stop: '停步', stop_near: '近距离停步',
        run_turnround_left: '奔跑左转', run_turnround_right: '奔跑右转',
        rush: '冲刺', rush_start: '开始冲刺', rush_stop: '结束冲刺',
        rush_turnround_left: '冲刺左转', rush_turnround_right: '冲刺右转',
        jump_start: '起跳', jump_up_loop: '上升', jump_air: '腾空', jump_down_loop: '下落', jump_land: '落地',
        dead: '倒下', fall_down: '跌落', fall_ground: '倒地', get_up: '起身', quick_recovery: '快速起身',
        hit_air: '空中受击', hit_up: '击飞', hit_second_up: '再次击飞', hit_down: '击落', hit_cri: '重击受击',
    };
    return labels[name] ? labels[name] + ' · ' + name : name;
}

function pending(value: boolean) {
    working.value = value;
    emit('busy', value);
}

async function discover() {
    listing.value = true;
    listError.value = '';
    try {
        const result = await window.apDesktop!.listCharacterMedia(props.modelKey, props.form);
        if (closed) return;
        if (!result.ok) throw new Error(result.error.detail);
        names.value = result.value.motions;
        emit('forms', result.value.forms);
        if (!selected.value && options.value.length) selected.value = options.value[0].id;
        if (!revision && !defaultClip && !props.stage.hasAuthoredRest() && names.value.includes('stand')) {
            await loadDefaultStand();
        }
        if (!names.value.length) info.value = '当前外观没有匹配的战斗动作';
    } catch (cause) {
        if (!closed) listError.value = cause instanceof Error ? cause.message : '读取动作列表失败。';
    } finally {
        if (!closed) listing.value = false;
    }
}

type Sequence = ReturnType<typeof characterSequences>[number];

async function loadClips(id: string, sequence: Sequence | undefined, current: () => boolean) {
    if (sequence && sequence.clips.every(name => embedded.value.has(name))) {
        return { indices: sequence.clips.map(name => Number(embedded.value.get(name)!.id)), file: undefined };
    }
    const external = id.startsWith('battle/') || !!sequence;
    const clipNames = sequence?.clips.map(name => 'battle/' + name) ?? [id];
    let indices = [Number(id)];
    let file: File | undefined;
    if (external) {
        file = motionFiles.get(id);
        if (file) {
            motionFiles.delete(id);
            motionFiles.set(id, file);
        } else {
            const result = await window.apDesktop!.readCharacterMotion(props.modelKey, sequence ? id : id.slice(7), props.form);
            if (!current()) return;
            if (!result.ok) throw new Error(result.error.detail);
            const bytes = new Uint8Array(result.value).buffer;
            const known = new Set(props.stage.clipList().map((clip: Clip) => clip.label));
            if (!clipNames.every(name => known.has(name))) await props.stage.importAnimations(bytes);
            if (!current()) return;
            file = new File([bytes], (sequence?.label ?? id.slice(7)) + '.glb');
            while (motionFiles.size && fileBytes + file.size > maxFileBytes) {
                const oldest = motionFiles.entries().next().value!;
                motionFiles.delete(oldest[0]);
                fileBytes -= oldest[1].size;
            }
            if (file.size <= maxFileBytes) {
                motionFiles.set(id, file);
                fileBytes += file.size;
            }
        }
        const clips = props.stage.clipList();
        indices = clipNames.map(name => {
            const entry = clips.find((clip: Clip) => clip.label === name);
            if (!entry) throw new Error('该动作与当前模型的骨骼不匹配。');
            return Number(entry.id);
        });
    }
    return { indices, file };
}

async function loadDefaultStand() {
    const version = ++revision;
    const current = () => !closed && version === revision;
    pending(true);
    try {
        if (await loadClips('battle/stand', undefined, current) && current()) {
            selected.value = 'battle/stand';
            props.stage.rest();
        }
    } catch {
        /* The rest of the catalog stays available if the optional idle is missing. */
    } finally {
        if (current()) pending(false);
    }
}

async function soundFor(id: string, indices: number[], loop: boolean, current: () => boolean) {
    const segments: { events: ActionCue[]; duration: number }[] = indices.map(index => props.stage.clipAudio(index));
    const { events, duration } = sequenceActionSounds(segments);
    let clock;
    if (props.clientModel && language.value !== 'off' && events.length && duration > 0) {
        let tracks = props.audioTracks;
        if (!tracks.length) {
            const catalog = await window.apDesktop!.listCharacterAudio(props.modelKey);
            if (!current()) return;
            if (catalog.ok) tracks = catalog.value;
        }
        const cues = resolveActionCues(events, tracks, language.value);
        if (cues.length) {
            try {
                if (!context) {
                    context = new AudioContext();
                    gainNode = context.createGain();
                    gainNode.connect(context.destination);
                    syncGain();
                }
                await context.resume();
                if (!current()) return;
                const key = id + '/' + language.value;
                if (prepared?.key !== key) {
                    const sounds = await prepareActionSounds(context, cues, cueId => window.apDesktop!.readCharacterAudio(props.modelKey, cueId));
                    if (!current()) return;
                    prepared = { key, sounds };
                }
                if (prepared.sounds.length) clock = actionSoundClock(context, prepared.sounds, duration, loop, gainNode);
                if (prepared.sounds.length < cues.length) info.value = '部分动作声音未能解码';
            } catch {
                if (current()) info.value = '动作声音暂时无法播放';
            }
        } else {
            info.value = '本机音库缺少这个动作的对应声音';
        }
    }
    return clock;
}

async function play(id: string) {
    if (!id) return;
    const version = ++revision;
    const current = () => !closed && version === revision;
    selected.value = id;
    info.value = '';
    pending(true);
    const sequence = sequences.value.find(item => 'sequence/' + item.id === id);
    try {
        const loaded = await loadClips(id, sequence, current);
        if (!current() || !loaded) return;
        const { indices, file } = loaded;
        const clock = await soundFor(id, indices, !sequence, current);
        if (!current()) return;
        emit('file', file);
        playing.value = true;
        if (sequence) {
            props.stage.playSequence(indices, clock, () => {
                if (current()) playing.value = false;
            });
        } else {
            props.stage.playAnimation(indices[0], clock);
        }
    } catch (cause) {
        if (current()) {
            props.stage.rest();
            playing.value = false;
            emit('file', undefined);
            info.value = cause instanceof Error ? cause.message : '动作播放失败。';
        }
    } finally {
        if (current()) pending(false);
    }
}

function stopToIdle() {
    revision++;
    props.stage.rest();
    playing.value = false;
}

function toggle() {
    if (!playing.value) return void play(selected.value);
    stopToIdle();
}

function restartCurrent() {
    if (playing.value && selected.value) void play(selected.value);
    else props.stage.restartPlayback();
}

function changeLanguage(value: string) {
    language.value = value as ActionLanguage;
    if (playing.value || working.value) void play(selected.value);
}

defineExpose({ stopToIdle, restartCurrent });

onMounted(() => {
    if (props.clientModel) void discover();
});

onBeforeUnmount(() => {
    closed = true;
    if (context) void context.close();
});
</script>

<template>
    <ApMotionLibrary
        :options="options"
        :selected="selected"
        :playing="playing"
        :busy="working"
        @select="play"
        @toggle="toggle"
    />
    <div v-if="clientModel && (selected.startsWith('battle/') || selected.startsWith('sequence/'))" class="voice-row">
        <ApCharacterChoice
            label="动作声音"
            :options="languages"
            :selected="language"
            @select="changeLanguage"
        />
    </div>
    <small v-if="listing" role="status">正在读取战斗动作列表…</small>
    <template v-if="listError">
        <small role="status">{{ listError }}</small>
        <ApButton variant="ghost" size="sm" @click="discover">重试动作列表</ApButton>
    </template>
    <small v-if="info || (!options.length && !clientModel)" role="status">{{ info || '当前模型没有可播放的动作' }}</small>
</template>

<style scoped>
.voice-row {
    padding-top: 6px;
    border-top: 1px solid var(--studio-line);
}
</style>
