<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import names from '../../../../tools/research/character_names.json';
import outfits from '../../../../tools/research/character_outfits.json';
import {
    characterModelKey,
    type CharacterAudioTrack,
    type CharacterCacheStatus,
    type CharacterLibrary,
    type CharacterMedia,
} from '../../shared/character-models';
import ApButton from './ApButton.vue';
import ApCharacterAudio from './ApCharacterAudio.vue';
import ApCharacterCache from './ApCharacterCache.vue';
import ApCharacterChoice from './ApCharacterChoice.vue';
import ApCharacterDock from './ApCharacterDock.vue';
import ApCharacterExport from './ApCharacterExport.vue';
import ApCharacterMotion from './ApCharacterMotion.vue';
import ApCharacterRoster from './ApCharacterRoster.vue';
import ApPreviewHeader from './ApPreviewHeader.vue';
import ApStudioCameraBars from './ApStudioCameraBars.vue';
import ApStudioHelpDialog from './ApStudioHelpDialog.vue';
import ApStudioScreenshotDialog from './ApStudioScreenshotDialog.vue';
import ApStudioSelect from './ApStudioSelect.vue';
import ApStudioSettingsPanel from './ApStudioSettingsPanel.vue';
import ApStudioTransport, { type StudioPlaybackSnapshot } from './ApStudioTransport.vue';
import ApStudioViewGizmo, { type StudioViewDirection } from './ApStudioViewGizmo.vue';
import { characterStage } from './character-stage.js';
import {
    DISPLAY_GRADIENT_STOPS,
    DEFAULT_STUDIO_SETTINGS,
    loadStudioSettings,
    resolveStageBackdrop,
    saveStudioSettings,
    supportedAntialias,
    type StudioSettings,
} from './studio-settings';
import { useArgonTheme } from '../design-system/theme';

const props = defineProps<{ standalone?: boolean }>();
const { themeMode, setTheme, toggleTheme } = useArgonTheme();
const emit = defineEmits<{ close: [] }>();
const labels: Record<string, string> = names;
const outfitNames: Record<string, { hero: number; name: string }> = outfits;

const modal = ref<HTMLDialogElement>();
const canvas = ref<HTMLCanvasElement>();
const importInput = ref<HTMLInputElement>();
const motionControl = ref<InstanceType<typeof ApCharacterMotion>>();

const query = ref('');
const collapsed = ref(false);
const rightPanel = ref<'motion' | 'background' | 'settings' | null>('motion');
const uiHidden = ref(false);
const helpOpen = ref(false);
const screenshotOpen = ref(false);

const keys = ref<string[]>([]);
const active = ref<number>();
const outfit = ref('');
const preference = ref<'game' | 'base' | 'naive'>('game');
const localization = ref<boolean | null>(null);
const busy = ref(false);
const locating = ref(!!window.apDesktop);
const directory = ref<string | null>(null);
const libraryRevision = ref(0);
const initialCache = ref<CharacterCacheStatus>();
const cacheLocked = ref(false);
const exporting = ref(false);
const exportNotice = ref('');
const toastMessage = ref('');
const desktop = !!window.apDesktop;
const shownKey = ref('');
const message = ref('');
const fatal = ref(false);
const imported = new Map<string, File>();

const studio = reactive<StudioSettings>(loadStudioSettings());
const qualityCaps = ref({ samples: [] as number[], maxAnisotropy: 1, hdr: true });

const cameraQuaternion = ref<[number, number, number, number]>([0, 0, 0, 1]);
const motionLabel = ref('展示待机');
const playback = ref<StudioPlaybackSnapshot>({
    mode: 'idle',
    playing: false,
    paused: false,
    time: 0,
    duration: 0,
    speed: 1,
    loop: true,
    isSequence: false,
    activeClipName: '',
});

let toastTimer: number | undefined;
function showToast(text: string) {
    toastMessage.value = text;
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
        toastMessage.value = '';
    }, 3200);
}

function owner(id: string) {
    return outfitNames[id]?.hero ?? Number(id.slice(0, 4));
}

const library = computed(() => {
    const result = new Map<number, Map<string, Set<string>>>();
    for (const key of keys.value) {
        const id = key.split('-')[0];
        const hero = owner(id);
        const costumes = result.get(hero) ?? new Map<string, Set<string>>();
        const versions = costumes.get(id) ?? new Set<string>();
        versions.add(key);
        costumes.set(id, versions);
        result.set(hero, costumes);
    }
    return result;
});

const ids = computed(() => [...library.value.keys()].sort((a, b) => a - b));
const costumes = computed(() =>
    [...(library.value.get(active.value ?? 0)?.keys() ?? [])].sort(
        (a, b) => Number(b === String(active.value)) - Number(a === String(active.value)) || Number(a) - Number(b),
    ),
);
const available = computed(() => library.value.get(active.value ?? 0)?.get(outfit.value));
const desiredNaive = computed(() => (preference.value === 'game' ? localization.value === false : preference.value === 'naive'));
const selectedKey = computed(() => {
    const id = outfit.value;
    const desired = desiredNaive.value ? id + '-naive' : id;
    return available.value?.has(desired) ? desired : available.value?.values().next().value;
});
const followLabel = computed(() => (localization.value === false ? '跟随游戏（和谐版）' : '跟随游戏'));
const matches = computed(() => ids.value.filter(id => (id + (labels[id] ?? '')).includes(query.value.trim())));

let stage: ReturnType<typeof characterStage> | undefined;
let offPlayback: (() => void) | undefined;
let offCamera: (() => void) | undefined;
let request = 0;
let closed = false;
let displayedHero: number | undefined;

const animations = ref<{ id: string; label: string }[]>([]);
const motionFile = ref<File>();
const battlePlaying = ref(false);
const motionBusy = ref(false);
const audioTracks = ref<CharacterAudioTrack[]>([]);
const form = ref('');
const activeBackdrop = computed(() => {
    if (studio.background !== 'game-auto') return studio.background;
    return form.value || battlePlaying.value ? 'training' : 'stage';
});
const backdrop = computed(() => resolveStageBackdrop({ ...studio, background: activeBackdrop.value }));
const sceneId = computed(() => activeBackdrop.value === 'training' ? 'training' : activeBackdrop.value === 'lobby' ? 'display' : null);
const effectiveGrid = computed(() => sceneId.value ? studio.sceneGridVisible : studio.gridVisible);
let sceneRequest = 0;
let loadedScene = '';
let scenePending = '';

watch([sceneId, directory, cacheLocked, shownKey], async ([id, client, locked, model]) => {
    if (!stage) return;
    stage.setGridVisible(effectiveGrid.value);
    stage.setGridTheme(backdrop.value.dark, activeBackdrop.value === 'stage');
    const key = id && client && !locked ? client + '/' + id : '';
    if (key && !model) return;
    if (key === loadedScene || (key && key === scenePending)) {
        if (scenePending && key !== scenePending) { ++sceneRequest; scenePending = ''; }
        return;
    }
    const revision = ++sceneRequest;
    scenePending = key;
    const current = () => !closed && revision === sceneRequest;
    try {
        if (id && key && desktop) {
            const data = await window.apDesktop!.readCharacterScene(id);
            if (!current()) return;
            if (!data.ok) throw new Error('该客户端没有可用的场景资源');
            await stage.setEnvironment(new Uint8Array(data.value).buffer, current);
        } else await stage.setEnvironment(null);
        if (current()) loadedScene = key;
    } catch {
        if (current()) {
            await stage.setEnvironment(null);
            loadedScene = key;
            if (id) showToast((id === 'training' ? '训练场' : '游戏大厅') + '资源暂不可用，已显示备用背景');
        }
    } finally { if (current()) scenePending = ''; }
});
const forms = ref<CharacterMedia['forms']>([]);
const formFile = ref<File>();
const hasMask = ref(false);
const maskVisible = ref(true);
const maskOptions = [{ id: 'on', label: '佩戴' }, { id: 'off', label: '摘下' }];
function selectMask(id: string) {
    maskVisible.value = id === 'on';
    stage?.setMaskVisible(maskVisible.value);
}
const formOptions = computed(() => [{ id: '', label: '常态' }, ...forms.value]);

const portraits = ref<Record<string, string>>({});
const portraitLookups = new Set<number>();
let queuedPortraits: number[] = [];
let readingPortraits = false;

async function visiblePortraits(visibleIds: number[]) {
    if (!desktop || !directory.value || cacheLocked.value) return;
    queuedPortraits = visibleIds.filter(id => !portraitLookups.has(id));
    if (readingPortraits) return;
    readingPortraits = true;
    try {
        while (queuedPortraits.length && !closed && !cacheLocked.value) {
            const version = libraryRevision.value;
            const batch = queuedPortraits.splice(0, 24);
            for (const id of batch) portraitLookups.add(id);
            try {
                const response = await window.apDesktop!.listCharacterPortraits(batch);
                if (!closed && version === libraryRevision.value && response.ok) {
                    portraits.value = { ...portraits.value, ...response.value };
                }
            } catch {
                /* A partial client can still display names and select models. */
            }
        }
    } finally {
        readingPortraits = false;
    }
}

function selectForm(id: string) {
    if (!selectedKey.value || id === form.value) return;
    form.value = id;
    exportNotice.value = '';
    void loadModel(selectedKey.value);
}

function selectHero(id: number) {
    active.value = id;
    outfit.value = costumes.value.includes(String(id)) ? String(id) : costumes.value[0];
}

function costumeLabel(id: string) {
    return id === String(active.value) ? '默认外观' : outfitNames[id]?.name ?? ('时装 ' + id);
}

const costumeOptions = computed(() => costumes.value.map(id => ({ id, label: costumeLabel(id) })));

const versionOptions = computed(() => [
    { id: 'game', label: followLabel.value },
    { id: 'base', label: '默认', disabled: !available.value?.has(outfit.value) },
    { id: 'naive', label: '和谐版', disabled: !available.value?.has(outfit.value + '-naive') },
]);

async function loadModel(key: string) {
    const version = ++request;
    hasMask.value = false;
    maskVisible.value = true;
    const hero = active.value;
    busy.value = true;
    message.value = '';
    shownKey.value = '';
    animations.value = [];
    motionFile.value = undefined;
    battlePlaying.value = false;
    formFile.value = undefined;
    motionBusy.value = false;
    audioTracks.value = [];
    stage?.clear();
    try {
        const file = imported.get(key);
        let bytes: ArrayBuffer;
        if (file) bytes = await file.arrayBuffer();
        else {
            const result = form.value
                ? await window.apDesktop!.readCharacterMotion(key, '', form.value)
                : await window.apDesktop!.readCharacterModel(key);
            if (!result.ok) throw new Error(result.error.detail);
            bytes = new Uint8Array(result.value).buffer;
            if (version === request && form.value) formFile.value = new File([bytes], key + '.glb');
        }
        if (version === request) {
            const clips = await stage?.show(bytes, displayedHero === hero);
            if (version === request) {
                animations.value = clips ?? [];
                hasMask.value = stage?.hasMask() ?? false;
                displayedHero = hero;
                shownKey.value = key;
            }
        }
    } catch (error) {
        if (version === request) message.value = error instanceof Error ? error.message : '模型载入失败。';
    } finally {
        if (version === request) busy.value = false;
    }
}

watch([selectedKey, cacheLocked], ([key, locked]) => {
    exportNotice.value = '';
    form.value = '';
    forms.value = [];
    if (locked) {
        for (const id of portraitLookups) if (!portraits.value[id]) portraitLookups.delete(id);
        request++;
        stage?.clear();
        busy.value = false;
        shownKey.value = '';
    } else if (key) {
        void loadModel(key);
    }
});

const exportBaseName = computed(() => {
    const key = shownKey.value;
    const id = key.split('-')[0];
    const parts = [labels[owner(id)] ?? '角色模型'];
    if (outfitNames[id]) parts.push(outfitNames[id].name);
    if (key.endsWith('-naive')) parts.push('和谐版');
    if (form.value) parts.push(forms.value.find(item => item.id === form.value)?.label ?? form.value);
    if (hasMask.value && !maskVisible.value) parts.push('摘下面具');
    if (motionFile.value) parts.push(motionFile.value.name.slice(0, -4).replace(/[<>:"/\\|?*]/g, '_'));
    return parts.join(' · ') + ' [' + key + ']';
});

const exportName = computed(() => exportBaseName.value + '.glb');

function exported(path: string) {
    exporting.value = false;
    exportNotice.value = '已导出到 ' + path;
}

function showLibrary(nextLibrary: CharacterLibrary) {
    libraryRevision.value++;
    portraitLookups.clear();
    queuedPortraits = [];
    portraits.value = {};
    const previous = selectedKey.value;
    const changedClient = directory.value !== nextLibrary.clientDirectory;
    directory.value = nextLibrary.clientDirectory;
    localization.value = nextLibrary.isLocalization;
    if (changedClient) {
        imported.clear();
        form.value = '';
        forms.value = [];
    }
    keys.value = [...new Set([...nextLibrary.models, ...imported.keys()])];
    message.value = '';
    if (!active.value || !ids.value.includes(active.value) || !available.value) {
        if (ids.value.length) selectHero(ids.value.includes(1084) ? 1084 : ids.value[0]);
        else {
            request++;
            active.value = undefined;
            busy.value = false;
            shownKey.value = '';
            stage?.clear();
        }
    }
    if (!cacheLocked.value && changedClient && previous && selectedKey.value === previous) {
        void loadModel(previous);
    }
}

async function discover(choose = false) {
    locating.value = true;
    try {
        const bridge = window.apDesktop!;
        const result = choose ? await bridge.chooseCharacterClient() : await bridge.listCharacterModels();
        if (closed) return;
        if (!result.ok) throw new Error(result.error.detail);
        if (result.value) {
            const status = await bridge.getCharacterCache();
            if (closed) return;
            if (!status.ok) throw new Error(status.error.detail);
            initialCache.value = status.value;
            cacheLocked.value = ['running', 'pausing'].includes(status.value.phase);
            showLibrary(result.value);
        }
    } catch (error) {
        if (!closed) message.value = error instanceof Error ? error.message : '读取客户端目录失败。';
    } finally {
        if (!closed) locating.value = false;
    }
}

function importModels(event: Event) {
    const input = event.target as HTMLInputElement;
    const files = [...(input.files ?? [])];
    input.value = '';
    let first: string | undefined;
    for (const file of files) {
        const key = characterModelKey(file.name);
        if (!key) continue;
        imported.set(key, file);
        first ??= key;
    }
    if (first === undefined) {
        if (files.length) message.value = '请选择查看器导出的 GLB，或将文件命名为角色或时装编号，例如 1284.glb。';
        return;
    }
    const previous = selectedKey.value;
    form.value = '';
    forms.value = [];
    keys.value = [...new Set([...keys.value, ...imported.keys()])];
    query.value = '';
    const id = first.split('-')[0];
    active.value = owner(id);
    outfit.value = id;
    preference.value = first.endsWith('-naive') ? 'naive' : 'base';
    if (previous === selectedKey.value) void loadModel(first);
}

function applyStudioToStage() {
    const view = stage;
    if (!view) return;
    view.batchSettings(() => {
        view.setQuality(studio.antialias, studio.shadowSize, studio.anisotropy, studio.textureSize);
        view.setGridVisible(effectiveGrid.value);
        view.setGridTheme(backdrop.value.dark, activeBackdrop.value === 'stage');
        view.setBloom(studio.bloom);
        view.setFov(studio.fov);
        view.setProjection(studio.projection);
        view.setCameraLocked(studio.cameraLocked);
        view.setShowOrbitPoint(studio.orbitPoint);
        view.setWireframe(studio.wireframe);
        view.setSkeletonVisible(studio.skeleton);
        view.setResolutionTier(studio.resolution);
        view.setLightingOptions({
            lightAngle: studio.lightAngle,
            brightness: studio.brightness,
            rimLight: studio.rimLight,
            shadows: studio.shadows,
            stationaryLight: studio.stationaryLight,
        });
        view.setShadingOptions({
            mode: studio.shadingMode,
            outlines: studio.outlines,
            vivid: studio.vivid,
            faceSoftLight: studio.faceSoftLight,
            surfaceSoftness: studio.surfaceSoftness,
        });
    });
}

function patchStudio(partial: Partial<StudioSettings>) {
    if (sceneId.value && partial.gridVisible !== undefined) {
        const { gridVisible, ...rest } = partial;
        Object.assign(studio, rest, { sceneGridVisible: gridVisible });
    } else Object.assign(studio, partial);
}

function matchGraphicsCapabilities() {
    const caps = qualityCaps.value;
    studio.antialias = supportedAntialias(studio.antialias, caps.samples);
    if (!caps.hdr) studio.bloom = false;
    studio.anisotropy = Math.max(...[1, 2, 4, 8, 16].filter(n => n <= Math.min(caps.maxAnisotropy, studio.anisotropy)));
}

function resetStudioSettings() {
    Object.assign(studio, {
        ...DEFAULT_STUDIO_SETTINGS,
    });
    matchGraphicsCapabilities();
    showToast('已恢复默认显示与光照设置');
}

watch(
    studio,
    () => {
        saveStudioSettings({ ...studio });
        applyStudioToStage();
    },
    { deep: true },
);

function toggleRightPanel(panel: 'motion' | 'background' | 'settings') {
    rightPanel.value = rightPanel.value === panel ? null : panel;
}

function handleSwitchTheme() {
    toggleTheme();
    if (props.standalone) {
        try {
            localStorage.setItem('character-window-theme', themeMode.value);
        } catch {
            /* Ignore storage errors. */
        }
    }
}

function captureCurrent(transparent: boolean) {
    if (!stage) return '';
    return stage.captureScreenshot({
        transparent,
        backgroundColor: backdrop.value.captureColor,
        backgroundStops: activeBackdrop.value === 'stage' ? DISPLAY_GRADIENT_STOPS : [],
    });
}

function quickSaveScreenshot() {
    if (!shownKey.value || !stage) return;
    const url = captureCurrent(studio.background === 'checker');
    if (!url) return;
    const link = document.createElement('a');
    link.href = url;
    link.download = exportBaseName.value + '.png';
    document.body.appendChild(link);
    link.click();
    link.remove();
    showToast('已保存当前视口截图 PNG');
}

function handleSelectView(direction: StudioViewDirection) {
    stage?.setView(direction, true);
}

function handleGizmoOrbit(dTheta: number, dPhi: number) {
    stage?.orbitBy(dTheta, dPhi);
}

function handleVolumeChange(value: number) {
    studio.volume = Math.max(0, Math.min(1, value));
    if (studio.volume > 0 && studio.muted) studio.muted = false;
}

function isEditableTarget(target: EventTarget | null): boolean {
    if (!(target instanceof HTMLElement)) return false;
    const tag = target.tagName;
    return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable;
}

function onKeydown(event: KeyboardEvent) {
    if (exporting.value || screenshotOpen.value || helpOpen.value || cacheLocked.value) return;
    if (isEditableTarget(event.target)) return;
    if (event.ctrlKey || event.metaKey || event.altKey) return;

    if (event.key === '?' || (event.key === '/' && event.shiftKey)) {
        event.preventDefault();
        helpOpen.value = true;
        return;
    }
    if (event.key === 'Escape') {
        if (uiHidden.value) {
            event.preventDefault();
            uiHidden.value = false;
            return;
        }
        if (rightPanel.value && rightPanel.value !== 'motion') {
            event.preventDefault();
            rightPanel.value = null;
            return;
        }
        if (!props.standalone) emit('close');
        return;
    }

    switch (event.code) {
        case 'KeyH':
            event.preventDefault();
            uiHidden.value = !uiHidden.value;
            return;
        case 'KeyF':
            event.preventDefault();
            studio.cameraLocked = !studio.cameraLocked;
            showToast(studio.cameraLocked ? '已锁定相机平移' : '已解锁相机平移');
            return;
        case 'KeyT':
            event.preventDefault();
            studio.keysTarget = studio.keysTarget === 'camera' ? 'model' : 'camera';
            showToast(studio.keysTarget === 'camera' ? '键盘 WASD 切换为：控制镜头' : '键盘 WASD 切换为：控制模型');
            return;
        case 'KeyC':
            if (!shownKey.value || busy.value) return;
            event.preventDefault();
            if (event.shiftKey) quickSaveScreenshot();
            else screenshotOpen.value = true;
            return;
        case 'KeyR':
            if (!shownKey.value || busy.value) return;
            event.preventDefault();
            if (event.shiftKey) motionControl.value?.restartCurrent();
            else stage?.reset(false);
            return;
        case 'Space':
            if (!shownKey.value || !playback.value.duration) return;
            event.preventDefault();
            stage?.togglePause();
            return;
        case 'ArrowLeft':
            if (!shownKey.value || !playback.value.duration) return;
            event.preventDefault();
            stage?.stepFrame(-1);
            return;
        case 'ArrowRight':
            if (!shownKey.value || !playback.value.duration) return;
            event.preventDefault();
            stage?.stepFrame(1);
            return;
        case 'Equal':
        case 'NumpadAdd':
            event.preventDefault();
            stage?.zoomBy(0.88);
            return;
        case 'Minus':
        case 'NumpadSubtract':
            event.preventDefault();
            stage?.zoomBy(1.14);
            return;
        case 'KeyW':
            event.preventDefault();
            if (studio.keysTarget === 'model') stage?.moveModel(0, 0, -1);
            else if (studio.cameraLocked) stage?.orbitBy(0, -0.1);
            else stage?.panBy(0, 1);
            return;
        case 'KeyS':
            event.preventDefault();
            if (studio.keysTarget === 'model') stage?.moveModel(0, 0, 1);
            else if (studio.cameraLocked) stage?.orbitBy(0, 0.1);
            else stage?.panBy(0, -1);
            return;
        case 'KeyA':
            event.preventDefault();
            if (studio.keysTarget === 'model') stage?.moveModel(-1, 0, 0);
            else if (studio.cameraLocked) stage?.orbitBy(-0.14, 0);
            else stage?.panBy(-1, 0);
            return;
        case 'KeyD':
            event.preventDefault();
            if (studio.keysTarget === 'model') stage?.moveModel(1, 0, 0);
            else if (studio.cameraLocked) stage?.orbitBy(0.14, 0);
            else stage?.panBy(1, 0);
            return;
        case 'KeyQ':
            event.preventDefault();
            if (studio.keysTarget === 'model') {
                if (event.shiftKey) stage?.moveModel(0, -1, 0);
                else stage?.turnModel(-0.16);
            } else {
                stage?.zoomBy(1.12);
            }
            return;
        case 'KeyE':
            event.preventDefault();
            if (studio.keysTarget === 'model') {
                if (event.shiftKey) stage?.moveModel(0, 1, 0);
                else stage?.turnModel(0.16);
            } else {
                stage?.zoomBy(0.89);
            }
            return;
    }
}

function syncTheme() {
    setTheme(localStorage.getItem('character-window-theme') === 'dark' ? 'dark' : 'light');
}

onMounted(async () => {
    if (!props.standalone) modal.value!.showModal();
    else {
        syncTheme();
        window.addEventListener('storage', syncTheme);
    }
    window.addEventListener('keydown', onKeydown);
    try {
        stage = characterStage(canvas.value!);
        qualityCaps.value = stage.qualityCaps;
        matchGraphicsCapabilities();
        offPlayback = stage.onPlaybackState((snapshot: StudioPlaybackSnapshot) => {
            playback.value = snapshot;
        });
        offCamera = stage.onCameraChange((q: { x: number; y: number; z: number; w: number }) => {
            cameraQuaternion.value = [q.x, q.y, q.z, q.w];
        });
        applyStudioToStage();
    } catch {
        fatal.value = true;
        locating.value = false;
        message.value = '无法初始化 3D 画面，请检查显卡驱动和 WebGL 支持。';
        return;
    }
    if (desktop) await discover();
});

onBeforeUnmount(() => {
    closed = true;
    request++;
    window.clearTimeout(toastTimer);
    window.removeEventListener('keydown', onKeydown);
    window.removeEventListener('storage', syncTheme);
    offPlayback?.();
    offCamera?.();
    stage?.dispose();
    if (!props.standalone) modal.value?.close();
});
</script>

<template>
    <component
        :is="standalone ? 'main' : 'dialog'"
        ref="modal"
        class="viewer studio"
        :class="{ standalone }"
        aria-label="角色查看器"
        @cancel.prevent="!standalone && emit('close')"
    >
        <header v-if="!standalone" class="modal-bar">
            <h2 id="viewer-title">角色查看器 · Studio</h2>
            <ApButton variant="ghost" size="sm" @click="emit('close')">关闭</ApButton>
        </header>

        <div class="studio-workspace" :class="{ 'cache-only': cacheLocked }">
            <!-- 100% Full-Viewport 3D Stage -->
            <section
                class="stage"
                :class="{ 'stage-checker': backdrop.checker, 'stage-dark': backdrop.dark }"
                :style="backdrop.style"
                aria-label="角色模型预览"
                :aria-busy="busy"
                :data-model="shownKey"
                :data-form="shownKey ? form : undefined"
            >
                <div class="viewport">
                    <canvas ref="canvas" :aria-label="active ? labels[active] : '3D 预览'"></canvas>

                    <div v-if="busy" class="loading-bar" aria-hidden="true"></div>

                    <div v-if="message || locating || busy || !active" class="status-overlay" role="status">
                        <div class="status">
                            <span v-if="locating || busy" class="spinner" aria-hidden="true"></span>
                            <p>
                                {{
                                    message || (locating
                                        ? '正在查找客户端资源…'
                                        : busy
                                            ? '正在读取模型，首次预览需要片刻…'
                                            : desktop
                                                ? (directory ? '当前客户端索引中没有可预览的角色。' : '选择深空之眼的安装目录，即可浏览角色。')
                                                : '请在桌面启动器中浏览客户端角色，或打开本地 GLB 文件。')
                                }}
                            </p>
                            <ApButton
                                v-if="message && selectedKey && !fatal && !locating"
                                size="sm"
                                variant="secondary"
                                @click="loadModel(selectedKey)"
                            >
                                重试
                            </ApButton>
                        </div>
                    </div>
                </div>

                <!-- Cache-Only Lock Overlay -->
                <div v-if="cacheLocked" class="cache-lock-overlay">
                    <div class="cache-lock-card">
                        <ApCharacterCache
                            v-if="desktop && directory && ids.length && initialCache"
                            :key="libraryRevision"
                            :initial="initialCache"
                            @lock="cacheLocked = $event"
                        />
                    </div>
                </div>

                <!-- Pure View Mode Restore Pill -->
                <div v-if="uiHidden && !cacheLocked" class="restore-ui-bar">
                    <button
                        type="button"
                        class="restore-ui-btn"
                        title="恢复界面显示 (H)"
                        aria-label="显示界面"
                        @click="uiHidden = false"
                    >
                        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                            <path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z" />
                            <circle cx="12" cy="12" r="3" />
                        </svg>
                        <span>显示界面</span>
                        <kbd>H</kbd>
                    </button>
                </div>

                <!-- Floating Studio Chrome (Hidden completely when uiHidden or cacheLocked) -->
                <template v-if="!cacheLocked">
                    <!-- Top-Left: Identity + Roster Toggle + Appearance Selectors -->
                    <div v-show="!uiHidden" class="overlay-top-left">
                        <ApPreviewHeader
                            :title="active ? (labels[active] ?? String(active)) : '角色查看器'"
                            :collapsed="collapsed"
                            :badge="shownKey.endsWith('-naive') ? '和谐版' : undefined"
                            @toggle="collapsed = !collapsed"
                        >
                            <div v-if="active" class="appearance">
                                <div class="appearance-field">
                                    <span>换装</span>
                                    <ApStudioSelect
                                        label="换装"
                                        :options="costumeOptions"
                                        :model-value="outfit"
                                        compact
                                        @update:model-value="outfit = $event"
                                    />
                                </div>
                                <div v-if="(available?.size ?? 0) > 1" class="appearance-field">
                                    <span>资源版本</span>
                                    <ApStudioSelect
                                        label="资源版本"
                                        :options="versionOptions"
                                        :model-value="preference"
                                        compact
                                        @update:model-value="preference = $event as 'game' | 'base' | 'naive'"
                                    />
                                </div>
                                <ApCharacterChoice
                                    v-if="forms.length"
                                    label="战斗形态"
                                    :options="formOptions"
                                    :selected="form"
                                    :disabled="busy || motionBusy"
                                    @select="selectForm"
                                />
                                <ApCharacterChoice
                                    v-if="hasMask"
                                    label="面具"
                                    :options="maskOptions"
                                    :selected="maskVisible ? 'on' : 'off'"
                                    @select="selectMask"
                                />
                            </div>
                        </ApPreviewHeader>
                    </div>

                    <!-- Left Floating Drawer: Character Roster & Client Actions -->
                    <aside v-show="!collapsed && !uiHidden" class="roster-drawer" aria-label="角色库">
                        <div class="library-title">
                            <strong>角色库</strong>
                            <span>{{ ids.length }}</span>
                        </div>
                        <input
                            v-model="query"
                            type="search"
                            aria-label="搜索角色"
                            placeholder="搜索名字或编号…"
                        />
                        <ApCharacterRoster
                            :key="libraryRevision"
                            :ids="matches"
                            :names="labels"
                            :portraits="portraits"
                            :active="active"
                            :empty-text="locating ? '' : ids.length ? '没有匹配的角色' : '暂无可浏览的角色'"
                            @visible="visiblePortraits"
                            @select="selectHero"
                        />
                        <input ref="importInput" type="file" accept=".glb" multiple hidden @change="importModels" />
                        <div class="drawer-footer">
                            <ApCharacterCache
                                v-if="desktop && directory && ids.length && initialCache"
                                :key="libraryRevision"
                                :initial="initialCache"
                                @lock="cacheLocked = $event"
                            />
                            <div class="drawer-actions">
                                <ApButton
                                    v-if="desktop"
                                    variant="secondary"
                                    size="sm"
                                    :title="directory ?? undefined"
                                    :disabled="fatal || locating"
                                    @click="discover(true)"
                                >
                                    {{ directory ? '更换客户端目录' : '选择客户端目录' }}
                                </ApButton>
                                <ApButton
                                    variant="ghost"
                                    size="sm"
                                    :disabled="fatal || locating"
                                    @click="importInput?.click()"
                                >
                                    打开本地模型
                                </ApButton>
                            </div>
                        </div>
                    </aside>

                    <!-- Top-Right: Warfarin Studio Floating Action Toolbar -->
                    <div v-show="!uiHidden" class="overlay-top-right">
                        <div class="studio-toolbar" role="toolbar" aria-label="Studio 工具栏">
                            <button
                                type="button"
                                class="tool-btn"
                                :class="{ active: rightPanel === 'motion' }"
                                :aria-pressed="rightPanel === 'motion'"
                                title="动作与声音面板"
                                aria-label="动作与声音面板"
                                :disabled="!shownKey"
                                @click="toggleRightPanel('motion')"
                            >
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                                    <circle cx="12" cy="5" r="2" />
                                    <path d="m9 20 2-6 3 2 2 4" />
                                    <path d="m6 11 6-2 6 2" />
                                    <path d="M12 9v5" />
                                </svg>
                            </button>
                            <button
                                type="button"
                                class="tool-btn"
                                :class="{ active: rightPanel === 'background' }"
                                :aria-pressed="rightPanel === 'background'"
                                title="舞台背景与网格"
                                aria-label="选择舞台背景"
                                @click="toggleRightPanel('background')"
                            >
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                                    <rect x="3" y="3" width="18" height="18" rx="3" />
                                    <circle cx="9" cy="9" r="1.5" />
                                    <path d="m21 15-5-5L5 21" />
                                </svg>
                            </button>
                            <button
                                type="button"
                                class="tool-btn"
                                :class="{ active: rightPanel === 'settings' }"
                                :aria-pressed="rightPanel === 'settings'"
                                title="光照、相机与渲染设置"
                                aria-label="显示与渲染设置"
                                @click="toggleRightPanel('settings')"
                            >
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                                    <line x1="4" y1="6" x2="20" y2="6" />
                                    <line x1="4" y1="12" x2="20" y2="12" />
                                    <line x1="4" y1="18" x2="20" y2="18" />
                                    <circle cx="9" cy="6" r="2" fill="var(--ag-bg-elevated)" />
                                    <circle cx="15" cy="12" r="2" fill="var(--ag-bg-elevated)" />
                                    <circle cx="11" cy="18" r="2" fill="var(--ag-bg-elevated)" />
                                </svg>
                            </button>

                            <span class="toolbar-sep" aria-hidden="true"></span>

                            <button
                                type="button"
                                class="tool-btn"
                                :class="{ active: studio.cameraLocked }"
                                :aria-pressed="studio.cameraLocked"
                                :title="studio.cameraLocked ? '已锁定相机平移 (F)' : '锁定相机平移 (F)'"
                                aria-label="锁定相机"
                                :disabled="!active || busy || fatal"
                                @click="studio.cameraLocked = !studio.cameraLocked"
                            >
                                <svg v-if="studio.cameraLocked" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                                    <rect x="4" y="11" width="16" height="10" rx="2" />
                                    <path d="M8 11V7a4 4 0 0 1 8 0v4" />
                                </svg>
                                <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                                    <rect x="4" y="11" width="16" height="10" rx="2" />
                                    <path d="M8 11V7a4 4 0 0 1 7.6-1.7" />
                                </svg>
                            </button>
                            <button
                                type="button"
                                class="tool-btn"
                                :class="{ active: studio.projection === 'orthographic' }"
                                :aria-pressed="studio.projection === 'orthographic'"
                                :title="studio.projection === 'orthographic' ? '当前：正交视角（点击切回透视）' : '切换为正交视角'"
                                aria-label="切换透视与正交视角"
                                :disabled="!active || busy || fatal"
                                @click="studio.projection = studio.projection === 'perspective' ? 'orthographic' : 'perspective'"
                            >
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                                    <path d="M12 3 4 7.5v9L12 21l8-4.5v-9L12 3Z" />
                                    <path d="M12 12 4 7.5" />
                                    <path d="M12 12l8-4.5" />
                                    <path d="M12 12v9" />
                                </svg>
                            </button>
                            <button
                                type="button"
                                class="tool-btn"
                                title="重置视角与模型位置 (R)"
                                aria-label="重置视角"
                                :disabled="!active || busy || fatal"
                                @click="stage?.reset(false)"
                            >
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                                    <path d="M3 12a9 9 0 1 0 3-6.7L3 8" />
                                    <path d="M3 3v5h5" />
                                </svg>
                            </button>

                            <span class="toolbar-sep" aria-hidden="true"></span>

                            <button
                                type="button"
                                class="tool-btn"
                                title="视口截图 (C / Shift+C 直接保存)"
                                aria-label="视口截图"
                                :disabled="!shownKey || busy || fatal"
                                @click="screenshotOpen = true"
                            >
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                                    <path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3Z" />
                                    <circle cx="12" cy="13" r="3.2" />
                                </svg>
                            </button>
                            <button
                                v-if="desktop"
                                type="button"
                                class="tool-btn"
                                title="导出当前模型 (GLB)"
                                aria-label="导出当前模型"
                                :disabled="!shownKey || busy || exporting || motionBusy"
                                @click="exporting = true"
                            >
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                                    <path d="M12 3v12" />
                                    <path d="m7 10 5 5 5-5" />
                                    <path d="M5 20h14" />
                                </svg>
                            </button>
                            <button
                                type="button"
                                class="tool-btn"
                                :title="themeMode === 'dark' ? '切换为明昼主题' : '切换为暗夜主题'"
                                aria-label="切换明暗主题"
                                @click="handleSwitchTheme"
                            >
                                <svg v-if="themeMode === 'dark'" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                                    <circle cx="12" cy="12" r="4" />
                                    <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
                                </svg>
                                <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                                    <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
                                </svg>
                            </button>
                            <button
                                type="button"
                                class="tool-btn"
                                title="快捷键与操作指南 (?)"
                                aria-label="操作指南"
                                @click="helpOpen = true"
                            >
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                                    <circle cx="12" cy="12" r="9.5" />
                                    <path d="M9.4 9.5a2.7 2.7 0 0 1 5.2.9c0 1.8-2.6 2.3-2.6 3.8" />
                                    <path d="M12 17.5h.01" />
                                </svg>
                            </button>
                            <button
                                type="button"
                                class="tool-btn"
                                title="隐藏全部浮动界面 (H)"
                                aria-label="隐藏界面"
                                @click="uiHidden = true"
                            >
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                                    <path d="M9.88 9.88a3 3 0 1 0 4.24 4.24" />
                                    <path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68" />
                                    <path d="M6.61 6.61A13.526 13.526 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61" />
                                    <line x1="2" y1="2" x2="22" y2="22" />
                                </svg>
                            </button>
                        </div>

                        <div
                            v-if="exportNotice || toastMessage"
                            class="tool-note"
                            :title="exportNotice || toastMessage"
                            role="status"
                        >
                            <span>{{ exportNotice || toastMessage }}</span>
                            <button
                                type="button"
                                class="note-close"
                                aria-label="关闭提示"
                                @click="exportNotice = ''; toastMessage = ''"
                            >
                                ×
                            </button>
                        </div>
                    </div>

                    <!-- Right Floating Panel: Motion/Audio Dock OR Background/Settings -->
                    <div v-show="!uiHidden && rightPanel !== null" class="overlay-right-panel">
                        <ApCharacterDock
                            v-if="shownKey"
                            v-show="rightPanel === 'motion'"
                            :audition="desktop && !!directory && !imported.has(shownKey)"
                            @close="rightPanel = null"
                        >
                            <ApCharacterMotion
                                v-if="stage"
                                ref="motionControl"
                                :key="shownKey"
                                :stage="stage"
                                :clips="animations"
                                :model-key="shownKey"
                                :audio-tracks="audioTracks"
                                :form="form"
                                :volume="studio.volume"
                                :muted="studio.muted"
                                :client-model="desktop && !!directory && !imported.has(shownKey)"
                                @forms="forms = $event"
                                @file="motionFile = $event"
                                @battle-playing="battlePlaying = $event"
                                @busy="motionBusy = $event"
                                @motion-label="motionLabel = $event"
                            />
                            <template #audio>
                                <ApCharacterAudio
                                    :model-key="shownKey"
                                    :volume="studio.volume"
                                    :muted="studio.muted"
                                    @catalog="audioTracks = $event"
                                />
                            </template>
                        </ApCharacterDock>

                        <ApStudioSettingsPanel
                            v-if="rightPanel === 'background' || rightPanel === 'settings'"
                            :settings="{ ...studio, gridVisible: effectiveGrid }"
                            :caps="qualityCaps"
                            :mode="rightPanel"
                            @patch="patchStudio"
                            @reset-settings="resetStudioSettings"
                            @close="rightPanel = null"
                        />
                    </div>

                    <!-- Bottom-Left: Mini FOV & Light Angle Sliders -->
                    <div
                        v-if="shownKey && studio.cameraBars && !uiHidden"
                        class="overlay-bottom-left"
                    >
                        <ApStudioCameraBars
                            :fov="studio.fov"
                            :light-angle="studio.lightAngle"
                            :keys-target="studio.keysTarget"
                            :disabled="busy || fatal"
                            @update:fov="studio.fov = $event"
                            @update:light-angle="studio.lightAngle = $event"
                            @update:keys-target="studio.keysTarget = $event"
                            @reset-fov="studio.fov = DEFAULT_STUDIO_SETTINGS.fov"
                            @reset-light-angle="studio.lightAngle = DEFAULT_STUDIO_SETTINGS.lightAngle"
                        />
                    </div>

                    <!-- Bottom-Center: Warfarin Studio Timeline Transport Bar -->
                    <div v-if="shownKey && studio.playbackBar && !uiHidden" class="overlay-bottom-center">
                        <ApStudioTransport
                            :playback="playback"
                            :motion-label="motionLabel"
                            :motion-panel-open="rightPanel === 'motion'"
                            :muted="studio.muted"
                            :volume="studio.volume"
                            :disabled="busy || motionBusy"
                            @toggle-pause="stage?.togglePause()"
                            @step-frame="stage?.stepFrame($event)"
                            @seek="stage?.seek($event)"
                            @restart="motionControl?.restartCurrent()"
                            @set-speed="stage?.setSpeed($event)"
                            @toggle-loop="stage?.setLoop(!playback.loop)"
                            @toggle-mute="studio.muted = !studio.muted"
                            @update:volume="handleVolumeChange"
                            @toggle-motion-panel="toggleRightPanel('motion')"
                            @stop-to-idle="motionControl?.stopToIdle()"
                        />
                    </div>

                    <!-- Bottom-Right: Interactive 3D View Gizmo -->
                    <div v-if="shownKey && studio.viewGizmo && !uiHidden" class="overlay-bottom-right">
                        <ApStudioViewGizmo
                            :quaternion="cameraQuaternion"
                            :disabled="busy || fatal"
                            @select-view="handleSelectView"
                            @orbit="handleGizmoOrbit"
                        />
                    </div>
                </template>
            </section>
        </div>

        <ApCharacterExport
            v-if="exporting && shownKey"
            :model-key="shownKey"
            :suggested-name="exportName"
            :file="motionFile ?? formFile ?? imported.get(shownKey)"
            :remove-mask="hasMask && !maskVisible"
            @close="exporting = false"
            @saved="exported"
        />

        <ApStudioScreenshotDialog
            v-if="screenshotOpen && shownKey"
            :suggested-name="exportBaseName"
            :initial-transparent="studio.background === 'checker'"
            :capture="captureCurrent"
            @close="screenshotOpen = false"
        />

        <ApStudioHelpDialog v-if="helpOpen" @close="helpOpen = false" />
    </component>
</template>

<style scoped>
.viewer {
    width: min(1180px, 95vw);
    height: min(780px, 92vh);
    padding: 0;
    border: 1px solid var(--ag-border-strong);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    overflow: hidden;
}

.viewer.standalone {
    width: 100%;
    height: 100dvh;
    border: 0;
    border-radius: 0;
    box-sizing: border-box;
}

.viewer.standalone,
.viewer[open] {
    display: flex;
    flex-direction: column;
}

.viewer::backdrop {
    background: var(--ag-bg-scrim);
}

.modal-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 18px;
    border-bottom: 1px solid var(--ag-border);
    background: var(--ag-bg-surface);
}

.modal-bar h2 {
    margin: 0;
    font: 600 1.15rem var(--ag-font-editorial);
}

.studio-workspace {
    position: relative;
    flex: 1;
    min-height: 0;
    display: flex;
}

.stage {
    position: relative;
    flex: 1;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    color: var(--ag-ink-primary);
    transition: background 220ms ease;
}

.stage.stage-checker {
    background: repeating-conic-gradient(#e4e4e7 0% 25%, #a1a1aa 0% 50%) 0 0 / 16px 16px;
}

.viewport {
    position: absolute;
    inset: 0;
}

canvas {
    display: block;
    width: 100%;
    height: 100%;
    touch-action: none;
    cursor: grab;
}

canvas:active {
    cursor: grabbing;
}

.loading-bar {
    position: absolute;
    top: 0;
    left: 0;
    right: 0;
    height: 3px;
    background: linear-gradient(90deg, transparent, var(--ag-accent), var(--ag-telemetry), transparent);
    background-size: 200% 100%;
    animation: studio-shimmer 1.1s linear infinite;
    z-index: 30;
}

@keyframes studio-shimmer {
    from { background-position: 200% 0; }
    to { background-position: -200% 0; }
}

.status-overlay {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    padding: 24px;
    pointer-events: none;
    z-index: 15;
}

.status {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 10px;
    max-width: min(420px, 88vw);
    padding: 14px 20px;
    border-radius: 12px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-glass);
    backdrop-filter: blur(14px);
    box-shadow: var(--ag-shadow-lg);
    color: var(--ag-ink-primary);
    font-size: 0.88rem;
    text-align: center;
    pointer-events: auto;
}

.status p {
    margin: 0;
}

.spinner {
    width: 24px;
    height: 24px;
    border-radius: 50%;
    border: 2.5px solid var(--ag-border-strong);
    border-top-color: var(--ag-accent);
    animation: studio-spin 0.75s linear infinite;
}

@keyframes studio-spin {
    to { transform: rotate(360deg); }
}

.cache-lock-overlay {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    padding: 24px;
    background: var(--ag-bg-scrim);
    backdrop-filter: blur(8px);
    z-index: 40;
}

.cache-lock-card {
    width: min(380px, 92vw);
    padding: 20px;
    border-radius: 14px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-elevated);
    box-shadow: var(--ag-shadow-lg);
}

.restore-ui-bar {
    position: absolute;
    top: 14px;
    right: 14px;
    z-index: 25;
}

.restore-ui-btn {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    padding: 6px 11px;
    border-radius: 999px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-glass);
    backdrop-filter: blur(12px);
    color: var(--ag-ink-primary);
    font: 600 12px var(--ag-font-sans);
    cursor: pointer;
    opacity: 0.36;
    transition: opacity 200ms ease, border-color 140ms ease;
}

.restore-ui-btn:hover,
.restore-ui-btn:focus-visible {
    opacity: 1;
    border-color: var(--ag-accent);
}

.restore-ui-btn kbd {
    padding: 1px 5px;
    border-radius: 4px;
    border: 1px solid var(--ag-border);
    font: 600 10px var(--ag-font-mono);
}

/* Top-Left Floating Zone */
.overlay-top-left {
    position: absolute;
    top: 14px;
    left: 14px;
    z-index: 20;
    pointer-events: none;
}

.appearance {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px 12px;
}

.appearance-field {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    font-size: 12px;
    color: var(--ag-ink-secondary);
    white-space: nowrap;
}

/* Left Floating Character Roster Drawer */
.roster-drawer {
    position: absolute;
    top: 66px;
    left: 14px;
    bottom: 124px;
    width: min(264px, calc(100vw - 28px));
    max-height: calc(100% - 190px);
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 12px 11px 10px;
    border-radius: 14px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-glass);
    backdrop-filter: blur(16px);
    box-shadow: var(--ag-shadow-lg);
    color: var(--ag-ink-primary);
    z-index: 18;
}

.library-title {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    padding: 0 3px;
}

.library-title strong {
    font: 600 1.05rem var(--ag-font-editorial);
}

.library-title span {
    font: 600 11.5px var(--ag-font-mono);
    color: var(--ag-ink-muted);
}

.roster-drawer input[type="search"] {
    min-width: 0;
    padding: 7px 10px;
    color: var(--ag-ink-primary);
    background: var(--ag-bg-elevated);
    border: 1px solid var(--ag-border);
    border-radius: 8px;
    font: 400 12.5px var(--ag-font-sans);
}

.roster {
    flex: 1;
}

.drawer-footer {
    display: grid;
    gap: 8px;
    padding-top: 8px;
    border-top: 1px solid var(--ag-border);
}

.drawer-actions {
    display: grid;
    gap: 5px;
}

/* Top-Right Floating Toolbar */
.overlay-top-right {
    position: absolute;
    top: 14px;
    right: 14px;
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 8px;
    z-index: 22;
    pointer-events: none;
}

.studio-toolbar {
    display: inline-flex;
    align-items: center;
    gap: 2px;
    padding: 4px;
    border-radius: 12px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-glass);
    backdrop-filter: blur(14px);
    box-shadow: var(--ag-shadow-sm);
    pointer-events: auto;
}

.tool-btn {
    display: inline-grid;
    place-items: center;
    width: 32px;
    height: 32px;
    padding: 0;
    border: 0;
    border-radius: 8px;
    background: transparent;
    color: var(--ag-ink-secondary);
    cursor: pointer;
    transition: background var(--ag-duration-fast) ease, color var(--ag-duration-fast) ease;
}

.tool-btn:hover:not(:disabled) {
    background: var(--ag-bg-hover);
    color: var(--ag-ink-primary);
}

.tool-btn.active {
    background: var(--ag-accent-soft);
    color: var(--ag-accent);
}

.tool-btn:disabled {
    opacity: 0.35;
    cursor: default;
}

.toolbar-sep {
    width: 1px;
    height: 18px;
    margin: 0 3px;
    background: var(--ag-border);
}

.tool-note {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    max-width: min(360px, calc(100vw - 32px));
    padding: 6px 10px;
    border-radius: 9px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-glass);
    backdrop-filter: blur(12px);
    box-shadow: var(--ag-shadow-sm);
    color: var(--ag-ink-primary);
    font-size: 11.5px;
    pointer-events: none;
}

.tool-note span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.note-close {
    pointer-events: auto;
    border: 0;
    padding: 0 3px;
    background: transparent;
    color: var(--ag-ink-muted);
    font-size: 14px;
    line-height: 1;
    cursor: pointer;
}

.note-close:hover {
    color: var(--ag-ink-primary);
}

/* Right Floating Panel */
.overlay-right-panel {
    position: absolute;
    top: 66px;
    right: 14px;
    z-index: 19;
    pointer-events: none;
}

/* Bottom-Left Mini Camera & Light Bars */
.overlay-bottom-left {
    position: absolute;
    left: 14px;
    bottom: 14px;
    z-index: 17;
    pointer-events: none;
}

/* Bottom-Center Timeline Transport Bar */
.overlay-bottom-center {
    position: absolute;
    left: 50%;
    bottom: 14px;
    transform: translateX(-50%);
    z-index: 20;
    pointer-events: none;
}

/* Bottom-Right 3D View Gizmo */
.overlay-bottom-right {
    position: absolute;
    right: 16px;
    bottom: 16px;
    z-index: 19;
    pointer-events: auto;
}

@media (max-width: 1120px) {
    .overlay-bottom-left {
        display: none;
    }

    .roster-drawer {
        bottom: 92px;
        max-height: calc(100% - 158px);
    }
}

@media (max-width: 960px) {
    .overlay-bottom-left,
    .overlay-bottom-right {
        display: none;
    }

    .tool-btn {
        width: 28px;
        height: 28px;
    }

    .roster-drawer {
        width: min(224px, calc(100vw - 24px));
        bottom: 88px;
    }

    .overlay-right-panel {
        top: 58px;
        right: 10px;
    }
}

@media (max-width: 720px) {
    .overlay-top-left {
        top: 8px;
        left: 8px;
    }

    .overlay-top-right {
        top: 8px;
        right: 8px;
    }

    .roster-drawer {
        top: 56px;
        left: 8px;
        bottom: 84px;
    }

    .overlay-bottom-center {
        bottom: 8px;
    }
}
</style>
