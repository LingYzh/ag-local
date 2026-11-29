export type StudioBackgroundId =
    | 'game-auto'
    | 'training'
    | 'lobby'
    | 'stage'
    | 'stage-dark'
    | 'studio-grid'
    | 'black'
    | 'white'
    | 'grey'
    | 'checker'
    | 'custom';

export type StudioResolutionTier = 'performance' | 'standard' | 'high' | 'supersample';
export type StudioAntialias = 'off' | 'fxaa' | 'msaa2' | 'msaa4' | 'msaa8';
export type StudioProjectionMode = 'perspective' | 'orthographic';
export type StudioKeysTarget = 'camera' | 'model';
export type StudioShadingMode = 'anime' | 'pbr';

export interface StudioSettings {
    background: StudioBackgroundId;
    customColor: string;
    gridVisible: boolean;
    sceneGridVisible: boolean;
    shadingMode: StudioShadingMode;
    outlines: boolean;
    vivid: boolean;
    faceSoftLight: boolean;
    surfaceSoftness: number;
    shadows: boolean;
    bloom: boolean;
    rimLight: boolean;
    stationaryLight: boolean | null;
    brightness: number;
    lightAngle: number;
    fov: number;
    projection: StudioProjectionMode;
    cameraLocked: boolean;
    orbitPoint: boolean;
    viewGizmo: boolean;
    cameraBars: boolean;
    playbackBar: boolean;
    wireframe: boolean;
    skeleton: boolean;
    resolution: StudioResolutionTier;
    antialias: StudioAntialias;
    shadowSize: number;
    textureSize: number;
    anisotropy: number;
    keysTarget: StudioKeysTarget;
    volume: number;
    muted: boolean;
}

export interface StudioBackgroundPreset {
    id: StudioBackgroundId;
    label: string;
    swatch: string;
    dark: boolean;
    captureColor: string;
}

type QualitySettings = Pick<StudioSettings, 'resolution' | 'antialias' | 'shadowSize' | 'textureSize' | 'anisotropy' | 'shadows' | 'bloom'>;

const ultraQuality: QualitySettings = {
    resolution: 'high', antialias: 'msaa4', shadowSize: 2048, textureSize: 0, anisotropy: 16, shadows: true, bloom: true,
};

export function supportedAntialias(requested: StudioAntialias, samples: number[]): StudioAntialias {
    if (!requested.startsWith('msaa')) return requested;
    const ceiling = Number(requested.slice(4));
    const count = [8, 4, 2].find(n => n <= ceiling && samples.includes(n));
    return count ? `msaa${count}` as StudioAntialias : 'fxaa';
}

export function studioQualityPresets(caps: { samples: number[]; maxAnisotropy: number; hdr: boolean }) {
    const presets: { id: string; label: string; settings: QualitySettings }[] = [
        { id: 'battery', label: '省电', settings: { resolution: 'performance', antialias: 'off', shadowSize: 512, textureSize: 512, anisotropy: 1, shadows: false, bloom: false } },
        { id: 'smooth', label: '流畅', settings: { resolution: 'performance', antialias: 'fxaa', shadowSize: 512, textureSize: 1024, anisotropy: 2, shadows: true, bloom: false } },
        { id: 'standard', label: '清晰', settings: { resolution: 'standard', antialias: 'fxaa', shadowSize: 1024, textureSize: 1024, anisotropy: 4, shadows: true, bloom: true } },
        { id: 'high', label: '高清', settings: { resolution: 'standard', antialias: 'msaa2', shadowSize: 2048, textureSize: 2048, anisotropy: 8, shadows: true, bloom: true } },
        { id: 'ultra', label: '超清', settings: { ...ultraQuality } },
    ];
    for (const { settings } of presets) {
        settings.antialias = supportedAntialias(settings.antialias, caps.samples);
        settings.anisotropy = Math.min(settings.anisotropy, caps.maxAnisotropy);
        settings.bloom &&= caps.hdr;
    }
    return presets;
}

export const DISPLAY_GRADIENT_STOPS: [number, string][] = [
    [0, '#a9b6c3'], [0.34, '#cdd3d8'], [0.51, '#cdd4d8'], [0.60, '#e1e6e9'],
    [0.65, '#c6cdd2'], [0.76, '#9caab8'], [0.88, '#8d9cac'], [1, '#8b9aac'],
];
const displayGradient = 'linear-gradient(180deg, ' + DISPLAY_GRADIENT_STOPS.map(([at, color]) => color + ' ' + at * 100 + '%').join(', ') + ')';

export const STUDIO_BACKGROUND_PRESETS: ReadonlyArray<StudioBackgroundPreset> = [
    { id: 'game-auto', label: '跟随角色展示', dark: false, swatch: 'linear-gradient(135deg, #b5c3d2 50%, #303947 50%)', captureColor: '#bdc7d1' },
    { id: 'lobby', label: '游戏大厅', dark: false, swatch: 'linear-gradient(135deg, #e2e6e7, #8797a7)', captureColor: '#bdc7d1' },
    { id: 'training', label: '游戏训练场', dark: true, swatch: 'linear-gradient(180deg, #1b2331, #475463)', captureColor: '#343e4c' },
    {
        id: 'stage',
        label: '游戏展示台',
        swatch: displayGradient,
        dark: false,
        captureColor: '#bdc7d1',
    },
    {
        id: 'stage-dark',
        label: '暗夜观测',
        swatch: 'radial-gradient(circle at 40% 35%, #202738, #090b10)',
        dark: true,
        captureColor: '#131722',
    },
    {
        id: 'studio-grid',
        label: '中性影棚',
        swatch: 'radial-gradient(circle at 40% 35%, #eef0f3, #c9ced7)',
        dark: false,
        captureColor: '#d9dde3',
    },
    {
        id: 'black',
        label: '纯黑',
        swatch: '#0c0d10',
        dark: true,
        captureColor: '#0c0d10',
    },
    {
        id: 'white',
        label: '纯白',
        swatch: '#f8f8fa',
        dark: false,
        captureColor: '#f8f8fa',
    },
    {
        id: 'grey',
        label: '中性灰',
        swatch: '#7b808a',
        dark: true,
        captureColor: '#7b808a',
    },
    {
        id: 'checker',
        label: '透明棋盘',
        swatch: 'repeating-conic-gradient(#e4e4e7 0% 25%, #a1a1aa 0% 50%) 0 0 / 12px 12px',
        dark: false,
        captureColor: '#d4d4d8',
    },
    {
        id: 'custom',
        label: '自定义',
        swatch: 'conic-gradient(from 90deg, #ff5538, #ffb84d, #42e3a8, #4de2ff, #ff5538)',
        dark: true,
        captureColor: '#252a36',
    },
];

export const DEFAULT_STUDIO_SETTINGS: StudioSettings = {
    background: 'game-auto',
    customColor: '#252a36',
    gridVisible: true,
    sceneGridVisible: false,
    shadingMode: 'anime',
    outlines: true,
    vivid: true,
    faceSoftLight: true,
    surfaceSoftness: 0.8,
    rimLight: true,
    stationaryLight: null,
    brightness: 1,
    lightAngle: 0,
    fov: 28,
    projection: 'perspective',
    cameraLocked: false,
    orbitPoint: false,
    viewGizmo: true,
    cameraBars: true,
    playbackBar: true,
    wireframe: false,
    skeleton: false,
    ...ultraQuality,
    keysTarget: 'camera',
    volume: 0.85,
    muted: false,
};

const STORAGE_KEY = 'ag-character-studio.settings.v1';

export function isHexColorDark(hex: string): boolean {
    const clean = hex.replace('#', '');
    if (!/^[0-9a-f]{6}$/i.test(clean)) return true;
    const r = parseInt(clean.slice(0, 2), 16);
    const g = parseInt(clean.slice(2, 4), 16);
    const b = parseInt(clean.slice(4, 6), 16);
    const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
    return luminance < 0.52;
}

export function resolveStageBackdrop(settings: StudioSettings): {
    style: Record<string, string>;
    checker: boolean;
    dark: boolean;
    captureColor: string;
} {
    if (settings.background === 'checker') {
        return { style: {}, checker: true, dark: false, captureColor: '#d4d4d8' };
    }
    if (settings.background === 'custom') {
        const color = /^#[0-9a-f]{6}$/i.test(settings.customColor) ? settings.customColor : '#252a36';
        return {
            style: { background: color },
            checker: false,
            dark: isHexColorDark(color),
            captureColor: color,
        };
    }
    const preset = STUDIO_BACKGROUND_PRESETS.find(item => item.id === settings.background) ?? STUDIO_BACKGROUND_PRESETS[0];
    const backgrounds: Record<Exclude<StudioBackgroundId, 'checker' | 'custom'>, string> = {
        'game-auto': '#bdc7d1',
        lobby: '#bdc7d1',
        training: 'linear-gradient(180deg, #1c2633, #303b49 54%, #56616c)',
        stage: displayGradient,
        'stage-dark': 'radial-gradient(ellipse at 50% 34%, #1e2536 0%, #10141e 68%, #080a0f 100%)',
        'studio-grid': 'radial-gradient(ellipse at 50% 34%, #eff1f4 0%, #d2d6de 100%)',
        black: '#0c0d10',
        white: '#fafafa',
        grey: '#7b808a',
    };
    return {
        style: { background: backgrounds[preset.id as Exclude<StudioBackgroundId, 'checker' | 'custom'>] },
        checker: false,
        dark: preset.dark,
        captureColor: preset.captureColor,
    };
}

export function loadStudioSettings(): StudioSettings {
    const base: StudioSettings = {
        ...DEFAULT_STUDIO_SETTINGS,
    };
    try {
        const raw = localStorage.getItem(STORAGE_KEY);
        if (!raw) return base;
        const parsed = JSON.parse(raw) as Partial<StudioSettings> & { relativeLightAngle?: boolean };
        // Earlier viewer caches contained images up to 1024px. Keep that visual
        // budget for an existing profile until the user changes its quality.
        const result: StudioSettings = { ...base, textureSize: 1024 };
        if (parsed.antialias && ['off', 'fxaa', 'msaa2', 'msaa4', 'msaa8'].includes(parsed.antialias)) result.antialias = parsed.antialias;
        if (parsed.shadowSize && [512, 1024, 2048].includes(parsed.shadowSize)) result.shadowSize = parsed.shadowSize;
        if (typeof parsed.textureSize === 'number' && [512, 1024, 2048, 0].includes(parsed.textureSize)) result.textureSize = parsed.textureSize;
        if (parsed.anisotropy && [1, 2, 4, 8, 16].includes(parsed.anisotropy)) result.anisotropy = parsed.anisotropy;
        if (parsed.background && STUDIO_BACKGROUND_PRESETS.some(item => item.id === parsed.background)) {
            result.background = parsed.background;
        }
        if (typeof parsed.customColor === 'string' && /^#[0-9a-f]{6}$/i.test(parsed.customColor)) {
            result.customColor = parsed.customColor;
        }
        for (const key of [
            'gridVisible', 'sceneGridVisible', 'outlines', 'vivid', 'faceSoftLight', 'shadows', 'bloom', 'rimLight', 'stationaryLight',
            'cameraLocked', 'orbitPoint', 'viewGizmo', 'cameraBars', 'playbackBar', 'wireframe', 'skeleton', 'muted',
        ] as const) {
            if (typeof parsed[key] === 'boolean') result[key] = parsed[key];
        }
        if (parsed.shadingMode === 'anime' || parsed.shadingMode === 'pbr') {
            result.shadingMode = parsed.shadingMode;
        }
        if (typeof parsed.brightness === 'number' && Number.isFinite(parsed.brightness)) {
            result.brightness = Math.max(0.4, Math.min(1.8, parsed.brightness));
        }
        if (typeof parsed.surfaceSoftness === 'number' && Number.isFinite(parsed.surfaceSoftness)) {
            result.surfaceSoftness = Math.max(0, Math.min(1, parsed.surfaceSoftness));
        }
        if (typeof parsed.lightAngle === 'number' && Number.isFinite(parsed.lightAngle)) {
            const angle = Math.max(-180, Math.min(180, parsed.lightAngle));
            result.lightAngle = parsed.relativeLightAngle ? angle : (angle + 32 + 540) % 360 - 180;
        }
        if (typeof parsed.fov === 'number' && Number.isFinite(parsed.fov)) {
            result.fov = Math.max(15, Math.min(75, parsed.fov));
        }
        if (parsed.projection === 'perspective' || parsed.projection === 'orthographic') {
            result.projection = parsed.projection;
        }
        if (parsed.resolution === 'performance' || parsed.resolution === 'standard' || parsed.resolution === 'high' || parsed.resolution === 'supersample') {
            result.resolution = parsed.resolution;
        }
        if (parsed.keysTarget === 'camera' || parsed.keysTarget === 'model') {
            result.keysTarget = parsed.keysTarget;
        }
        if (typeof parsed.volume === 'number' && Number.isFinite(parsed.volume)) {
            result.volume = Math.max(0, Math.min(1, parsed.volume));
        }
        return result;
    } catch {
        return base;
    }
}

export function saveStudioSettings(settings: StudioSettings): void {
    try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...settings, relativeLightAngle: true }));
    } catch {
        /* Ignore storage quota or private mode failures. */
    }
}
