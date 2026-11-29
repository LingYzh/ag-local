<script setup lang="ts">
import { computed } from 'vue';
import ApStudioScroll from './ApStudioScroll.vue';
import ApStudioSelect from './ApStudioSelect.vue';
import {
    STUDIO_BACKGROUND_PRESETS,
    studioQualityPresets,
    type StudioBackgroundId,
    type StudioProjectionMode,
    type StudioResolutionTier,
    type StudioSettings,
    type StudioShadingMode,
} from './studio-settings';

const props = defineProps<{
    settings: StudioSettings;
    caps: { samples: number[]; maxAnisotropy: number; hdr: boolean };
    mode: 'settings' | 'background';
}>();

const presets = computed(() => studioQualityPresets(props.caps));
const selectedPreset = computed(() => presets.value.find(({ settings }) =>
    (Object.keys(settings) as (keyof typeof settings)[]).every(key => settings[key] === props.settings[key]))?.id ?? 'custom');

function applyPreset(id: string) {
    const preset = presets.value.find(item => item.id === id);
    if (preset) emit('patch', { ...preset.settings });
}

const emit = defineEmits<{
    patch: [partial: Partial<StudioSettings>];
    resetSettings: [];
    close: [];
}>();

function update<K extends keyof StudioSettings>(key: K, value: StudioSettings[K]) {
    emit('patch', { [key]: value } as Partial<StudioSettings>);
}

function selectBackground(id: StudioBackgroundId) {
    update('background', id);
}

const resolutions: { id: StudioResolutionTier; label: string }[] = [
    { id: 'performance', label: '性能' },
    { id: 'standard', label: '标准' },
    { id: 'high', label: '高清' },
    { id: 'supersample', label: '2× 超采样' },
];

const shadingModes: { id: StudioShadingMode; label: string }[] = [
    { id: 'anime', label: '游戏动漫' },
    { id: 'pbr', label: '标准 PBR' },
];
</script>

<template>
    <section
        class="studio-panel"
        role="region"
        :aria-label="mode === 'background' ? '舞台背景设置' : '显示与渲染设置'"
    >
        <header class="panel-header">
            <h3>{{ mode === 'background' ? '舞台背景' : '显示与渲染设置' }}</h3>
            <button type="button" class="close-btn" aria-label="关闭面板" title="关闭面板 (Esc)" @click="emit('close')">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
                    <path d="M18 6 6 18" />
                    <path d="m6 6 12 12" />
                </svg>
            </button>
        </header>

        <ApStudioScroll class="panel-scroll" content-class="panel-body">
            <template v-if="mode === 'background'">
                <div class="section">
                    <div class="swatch-grid">
                        <button
                            v-for="preset in STUDIO_BACKGROUND_PRESETS"
                            :key="preset.id"
                            type="button"
                            class="swatch-item"
                            :aria-pressed="settings.background === preset.id"
                            @click="selectBackground(preset.id)"
                        >
                            <span
                                class="swatch-preview"
                                :style="{
                                    background: preset.id === 'custom' ? settings.customColor : preset.swatch,
                                }"
                            ></span>
                            <span class="swatch-name">{{ preset.label }}</span>
                        </button>
                    </div>

                    <label v-if="settings.background === 'custom'" class="custom-color-row">
                        <span>自定义底色</span>
                        <span class="color-picker-wrap">
                            <code>{{ settings.customColor.toUpperCase() }}</code>
                            <input
                                type="color"
                                aria-label="选择自定义背景颜色"
                                :value="settings.customColor"
                                @input="update('customColor', ($event.target as HTMLInputElement).value)"
                            />
                        </span>
                    </label>

                    <label class="toggle-row">
                        <span>地面参考网格</span>
                        <input
                            type="checkbox"
                            :checked="settings.gridVisible"
                            @change="update('gridVisible', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                </div>
            </template>

            <template v-else>
                <div class="section">
                    <h4>渲染风格</h4>
                    <div class="segment-row">
                        <span>着色模式</span>
                        <div class="segmented" role="group" aria-label="着色模式">
                            <button
                                v-for="item in shadingModes"
                                :key="item.id"
                                type="button"
                                :aria-pressed="settings.shadingMode === item.id"
                                @click="update('shadingMode', item.id)"
                            >
                                {{ item.label }}
                            </button>
                        </div>
                    </div>
                    <label v-if="settings.shadingMode === 'anime'" class="toggle-row">
                        <span>动漫轮廓描边 (Outlines)</span>
                        <input
                            type="checkbox"
                            :checked="settings.outlines"
                            @change="update('outlines', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                    <label v-if="settings.shadingMode === 'anime'" class="toggle-row">
                        <span>色彩鲜活增强 (Vivid)</span>
                        <input
                            type="checkbox"
                            :checked="settings.vivid"
                            @change="update('vivid', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                    <label v-if="settings.shadingMode === 'anime'" class="toggle-row">
                        <span>脸部二次元柔光</span>
                        <input
                            type="checkbox"
                            :checked="settings.faceSoftLight"
                            @change="update('faceSoftLight', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                    <label v-if="settings.shadingMode === 'anime'" class="slider-row" title="调整身体曲面转入暗部的宽度。发束、衣物等投下的阴影由遮挡形状决定。">
                        <div class="slider-head">
                            <span>曲面明暗过渡</span>
                            <code>{{ Math.round(settings.surfaceSoftness * 100) }}%</code>
                        </div>
                        <input type="range" aria-label="曲面明暗过渡" min="0" max="100" step="1"
                            :value="Math.round(settings.surfaceSoftness * 100)"
                            @input="update('surfaceSoftness', Number(($event.target as HTMLInputElement).value) / 100)" />
                    </label>
                </div>

                <div class="section">
                    <h4>光照</h4>
                    <label class="slider-row">
                        <div class="slider-head">
                            <span>整体亮度</span>
                            <code>{{ Math.round(settings.brightness * 100) }}%</code>
                        </div>
                        <input
                            type="range"
                            min="0.4"
                            max="1.8"
                            step="0.05"
                            :value="settings.brightness"
                            @input="update('brightness', Number(($event.target as HTMLInputElement).value))"
                        />
                    </label>
                    <label class="slider-row">
                        <div class="slider-head">
                            <span>主光角度偏移</span>
                            <code>{{ Math.round(settings.lightAngle) }}°</code>
                        </div>
                        <input
                            type="range"
                            min="-180"
                            max="180"
                            step="1"
                            :value="settings.lightAngle"
                            @input="update('lightAngle', Number(($event.target as HTMLInputElement).value))"
                        />
                    </label>
                    <div class="segment-row">
                        <span>主光方向</span>
                        <ApStudioSelect label="主光方向" compact
                            :model-value="settings.stationaryLight === null ? 'scene' : settings.stationaryLight ? 'fixed' : 'camera'"
                            :options="[{id:'scene',label:'场景默认'}, {id:'fixed',label:'固定方向'}, {id:'camera',label:'跟随镜头'}]"
                            @update:model-value="update('stationaryLight', $event === 'scene' ? null : $event === 'fixed')" />
                    </div>
                    <label class="toggle-row">
                        <span>轮廓边缘光 (Rim Light)</span>
                        <input
                            type="checkbox"
                            :checked="settings.rimLight"
                            @change="update('rimLight', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                    <label class="toggle-row">
                        <span>泛光</span>
                        <input
                            type="checkbox"
                            :checked="caps.hdr && settings.bloom"
                            :disabled="!caps.hdr"
                            @change="update('bloom', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                    <label class="toggle-row">
                        <span>角色与地面阴影</span>
                        <input
                            type="checkbox"
                            :checked="settings.shadows"
                            @change="update('shadows', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                </div>

                <div class="section">
                    <h4>镜头与辅助</h4>
                    <div class="segment-row">
                        <span>投影模式</span>
                        <div class="segmented" role="group" aria-label="投影模式">
                            <button
                                v-for="proj in ([
                                    { id: 'perspective', label: '透视' },
                                    { id: 'orthographic', label: '正交' },
                                ] as { id: StudioProjectionMode; label: string }[])"
                                :key="proj.id"
                                type="button"
                                :aria-pressed="settings.projection === proj.id"
                                @click="update('projection', proj.id)"
                            >
                                {{ proj.label }}
                            </button>
                        </div>
                    </div>
                    <label class="slider-row">
                        <div class="slider-head">
                            <span>镜头视场角 (FOV)</span>
                            <code>{{ Math.round(settings.fov) }}°</code>
                        </div>
                        <input
                            type="range"
                            min="15"
                            max="75"
                            step="1"
                            :value="settings.fov"
                            @input="update('fov', Number(($event.target as HTMLInputElement).value))"
                        />
                    </label>
                    <label class="toggle-row">
                        <span>锁定相机平移</span>
                        <input
                            type="checkbox"
                            :checked="settings.cameraLocked"
                            @change="update('cameraLocked', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                    <label class="toggle-row">
                        <span>显示旋转焦点准星</span>
                        <input
                            type="checkbox"
                            :checked="settings.orbitPoint"
                            @change="update('orbitPoint', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                    <label class="toggle-row">
                        <span>右下角 3D 视角导航球</span>
                        <input
                            type="checkbox"
                            :checked="settings.viewGizmo"
                            @change="update('viewGizmo', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                    <label class="toggle-row">
                        <span>左下角 FOV 与光角滑块</span>
                        <input
                            type="checkbox"
                            :checked="settings.cameraBars"
                            @change="update('cameraBars', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                    <label class="toggle-row">
                        <span>底部时间轴播控条</span>
                        <input
                            type="checkbox"
                            :checked="settings.playbackBar"
                            @change="update('playbackBar', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                </div>

                <div class="section">
                    <h4>检视与画质</h4>
                    <div class="segment-row">
                        <span>画质预设</span>
                        <ApStudioSelect label="画质预设" compact :model-value="selectedPreset"
                            :options="presets" placeholder="自定义" @update:model-value="applyPreset" />
                    </div>
                    <div class="segment-row">
                        <span>抗锯齿</span>
                        <ApStudioSelect label="抗锯齿" compact :model-value="settings.antialias"
                            :options="[{id:'off',label:'关闭'},{id:'fxaa',label:'FXAA'}, ...caps.samples.map(n => ({id:'msaa' + n, label:'MSAA ' + n + '×'}))]"
                            @update:model-value="update('antialias', $event as StudioSettings['antialias'])" />
                    </div>
                    <div class="segment-row">
                        <span>阴影分辨率</span>
                        <ApStudioSelect label="阴影分辨率" compact :model-value="String(settings.shadowSize)"
                            :options="[512,1024,2048].map(n => ({id:String(n),label:n + ' × ' + n}))"
                            @update:model-value="update('shadowSize', Number($event))" />
                    </div>
                    <div class="segment-row">
                        <span>贴图质量</span>
                        <ApStudioSelect label="贴图质量" compact :model-value="String(settings.textureSize)"
                            :options="[{id:'512',label:'低 · 512'}, {id:'1024',label:'标准 · 1024'}, {id:'2048',label:'高 · 2048'}, {id:'0',label:'原始尺寸'}]"
                            @update:model-value="update('textureSize', Number($event))" />
                    </div>
                    <div class="segment-row">
                        <span>各向异性过滤</span>
                        <ApStudioSelect label="各向异性过滤" compact :model-value="String(settings.anisotropy)"
                            :options="[1,2,4,8,16].filter(n => n <= caps.maxAnisotropy).map(n => ({id:String(n),label:n === 1 ? '关闭' : n + '×'}))"
                            @update:model-value="update('anisotropy', Number($event))" />
                    </div>
                    <label class="toggle-row">
                        <span>地面参考网格</span>
                        <input
                            type="checkbox"
                            :checked="settings.gridVisible"
                            @change="update('gridVisible', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                    <label class="toggle-row">
                        <span>网格线框视图 (Wireframe)</span>
                        <input
                            type="checkbox"
                            :checked="settings.wireframe"
                            @change="update('wireframe', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                    <label class="toggle-row">
                        <span>骨骼透视 (Skeleton)</span>
                        <input
                            type="checkbox"
                            :checked="settings.skeleton"
                            @change="update('skeleton', ($event.target as HTMLInputElement).checked)"
                        />
                    </label>
                    <div class="segment-row">
                        <span>渲染清晰度</span>
                        <div class="segmented" role="group" aria-label="渲染清晰度">
                            <button
                                v-for="item in resolutions"
                                :key="item.id"
                                type="button"
                                :aria-pressed="settings.resolution === item.id"
                                @click="update('resolution', item.id)"
                            >
                                {{ item.label }}
                            </button>
                        </div>
                    </div>
                </div>

                <div class="panel-footer">
                    <button type="button" class="reset-all-btn" @click="emit('resetSettings')">恢复默认显示设置</button>
                </div>
            </template>
        </ApStudioScroll>
    </section>
</template>

<style scoped>
.studio-panel {
    display: flex;
    flex-direction: column;
    width: min(304px, calc(100vw - 24px));
    max-height: min(600px, calc(100vh - 168px));
    border-radius: 14px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-glass);
    backdrop-filter: blur(16px);
    box-shadow: var(--ag-shadow-lg);
    color: var(--ag-ink-primary);
    overflow: hidden;
    pointer-events: auto;
}

.panel-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 10px 12px 9px 14px;
    border-bottom: 1px solid var(--ag-border);
    flex-shrink: 0;
}

.panel-header h3 {
    margin: 0;
    font: 600 13px var(--ag-font-sans);
    letter-spacing: 0.02em;
}

.close-btn {
    display: inline-grid;
    place-items: center;
    width: 26px;
    height: 26px;
    padding: 0;
    border: 0;
    border-radius: 6px;
    background: transparent;
    color: var(--ag-ink-muted);
    cursor: pointer;
}

.close-btn:hover {
    background: var(--ag-bg-hover);
    color: var(--ag-ink-primary);
}

.panel-scroll {
    flex: 1;
    min-height: 0;
}

.panel-scroll :deep(.panel-body) {
    display: grid;
    gap: 12px;
    padding: 12px 14px 14px;
}

.section {
    display: grid;
    gap: 8px;
}

.section + .section {
    padding-top: 10px;
    border-top: 1px solid var(--ag-border);
}

h4 {
    margin: 0;
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--ag-ink-muted);
}

.swatch-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 7px;
}

.swatch-item {
    display: grid;
    justify-items: center;
    gap: 4px;
    padding: 5px 4px;
    border-radius: 8px;
    border: 1px solid transparent;
    background: transparent;
    color: var(--ag-ink-secondary);
    cursor: pointer;
    transition: border-color var(--ag-duration-fast) ease, background var(--ag-duration-fast) ease;
}

.swatch-item:hover {
    background: var(--ag-bg-hover);
    color: var(--ag-ink-primary);
}

.swatch-item[aria-pressed="true"] {
    border-color: var(--ag-accent);
    background: var(--ag-accent-soft);
    color: var(--ag-accent);
}

.swatch-preview {
    width: 32px;
    height: 32px;
    border-radius: 8px;
    border: 1px solid var(--ag-border-strong);
    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.14);
}

.swatch-name {
    font-size: 11px;
    white-space: nowrap;
}

.custom-color-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 6px 8px;
    border-radius: 8px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-elevated);
    font-size: 12px;
}

.color-picker-wrap {
    display: inline-flex;
    align-items: center;
    gap: 8px;
}

.color-picker-wrap code {
    font: 600 11px var(--ag-font-mono);
    color: var(--ag-ink-muted);
}

.color-picker-wrap input[type="color"] {
    width: 28px;
    height: 22px;
    padding: 0;
    border: 1px solid var(--ag-border-strong);
    border-radius: 5px;
    background: transparent;
    cursor: pointer;
}

.slider-row {
    display: grid;
    gap: 4px;
    font-size: 12px;
}

.slider-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.slider-head code {
    font: 600 11px var(--ag-font-mono);
    color: var(--ag-ink-muted);
}

.slider-row input[type="range"] {
    width: 100%;
    margin: 0;
    accent-color: var(--ag-accent);
    cursor: pointer;
}

.toggle-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    font-size: 12px;
    cursor: pointer;
}

.toggle-row input[type="checkbox"] {
    width: 16px;
    height: 16px;
    accent-color: var(--ag-accent);
    cursor: pointer;
}

.segment-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 12px;
}

.segmented {
    display: inline-flex;
    padding: 2px;
    border-radius: 7px;
    background: var(--ag-bg-recessed);
    border: 1px solid var(--ag-border);
}

.segmented button {
    padding: 4px 8px;
    border: 0;
    border-radius: 5px;
    background: transparent;
    color: var(--ag-ink-muted);
    font: 600 11px var(--ag-font-sans);
    cursor: pointer;
}

.segmented button[aria-pressed="true"] {
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    box-shadow: var(--ag-shadow-sm);
}

.panel-footer {
    padding-top: 8px;
    border-top: 1px solid var(--ag-border);
}

.reset-all-btn {
    width: 100%;
    padding: 7px 10px;
    border-radius: 8px;
    border: 1px solid var(--ag-border-strong);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    font: 600 12px var(--ag-font-sans);
    cursor: pointer;
    transition: border-color var(--ag-duration-fast) ease, color var(--ag-duration-fast) ease;
}

.reset-all-btn:hover {
    border-color: var(--ag-accent);
    color: var(--ag-accent);
}
</style>
