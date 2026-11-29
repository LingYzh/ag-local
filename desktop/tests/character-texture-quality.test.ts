// @ts-expect-error The viewer uses Three's JavaScript build without external declarations.
import { Source, Texture } from 'three';
import { expect, it, vi } from 'vitest';
// @ts-expect-error This renderer module is shared with the JavaScript stage.
import { characterTextureQuality } from '../src/renderer/ui/character-texture-quality.js';
import { DEFAULT_STUDIO_SETTINGS, loadStudioSettings, studioQualityPresets } from '../src/renderer/ui/studio-settings';

it('starts at ultra and retains existing detailed settings when the texture setting is added', () => {
    const presets = studioQualityPresets({ samples: [2, 4], maxAnisotropy: 16, hdr: true });
    expect(DEFAULT_STUDIO_SETTINGS).toMatchObject(presets.find(p => p.id === 'ultra')!.settings);
    const limited = studioQualityPresets({ samples: [2], maxAnisotropy: 4, hdr: false });
    expect(limited.find(p => p.id === 'ultra')!.settings).toMatchObject({
        textureSize: 0, anisotropy: 4, antialias: 'msaa2', bloom: false,
    });
    vi.stubGlobal('localStorage', { getItem: () => JSON.stringify({
        resolution: 'performance', antialias: 'off', shadowSize: 512, anisotropy: 1, lightAngle: -17,
    }) });
    try {
        expect(loadStudioSettings()).toMatchObject({ resolution: 'performance', antialias: 'off', shadowSize: 512, anisotropy: 1, textureSize: 1024, lightAngle: 15 });
    } finally {
        vi.unstubAllGlobals();
    }
});

it('resizes shared images once per tier and restores original pixels across repeated switches', () => {
    const drawImage = vi.fn();
    vi.stubGlobal('document', { createElement: () => ({ getContext: () => ({ drawImage }) }) });
    try {
        const original = { width: 4096, height: 1024 };
        const a = new Texture();
        a.source = new Source(original);
        const b = a.clone();
        const apply = characterTextureQuality();
        for (const texture of [a, b]) apply(texture, 512, 4);
        expect(a.source).toBe(b.source);
        expect(a.image).toMatchObject({ width: 512, height: 128 });
        expect(drawImage).toHaveBeenCalledTimes(1);
        apply(a, 2048, 4);
        expect(drawImage).toHaveBeenLastCalledWith(original, 0, 0, 2048, 512);
        apply(a, 0, 1);
        expect(a.image).toBe(original);
        expect(a.anisotropy).toBe(1);
        expect(b.image.width).toBe(512);
        const small = new Texture();
        small.source = new Source({ width: 64, height: 32 });
        const source = small.source;
        apply(small, 512, 2);
        expect(small.source).toBe(source);
    } finally {
        vi.unstubAllGlobals();
    }
});
