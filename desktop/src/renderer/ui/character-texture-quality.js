import { Source } from 'three';

// glTF samplers can share an image while using different UVs or color spaces.
// Keep the decoded original so every quality change starts from the same pixels.
export function characterTextureQuality() {
    const originals = new WeakMap();
    const resized = new WeakMap();

    return function apply(texture, limit, anisotropy) {
        if (!texture?.isTexture) return;
        const original = originals.get(texture) ?? texture.source;
        const image = original?.data;
        let source = original;
        if (image && !image.data && !Array.isArray(image) && !texture.isCompressedTexture &&
            limit > 0 && Math.max(image.width, image.height) > limit) {
            let cached = resized.get(original);
            if (cached?.limit !== limit) {
                const scale = limit / Math.max(image.width, image.height);
                const canvas = document.createElement('canvas');
                canvas.width = Math.max(1, Math.round(image.width * scale));
                canvas.height = Math.max(1, Math.round(image.height * scale));
                const context = canvas.getContext('2d');
                if (context) {
                    context.imageSmoothingQuality = 'high';
                    context.drawImage(image, 0, 0, canvas.width, canvas.height);
                    cached = { limit, source: new Source(canvas) };
                    resized.set(original, cached);
                }
            }
            if (cached?.limit === limit) source = cached.source;
        } else if (original) resized.delete(original);
        const changed = source !== texture.source;
        if (changed) {
            originals.set(texture, original);
            // WebGL2 allocates immutable storage. Release the previous allocation
            // before switching dimensions, while preserving the glTF sampler.
            texture.dispose();
            texture.source = source;
        }
        if (changed || texture.anisotropy !== anisotropy) {
            texture.anisotropy = anisotropy;
            texture.needsUpdate = true;
        }
    };
}
