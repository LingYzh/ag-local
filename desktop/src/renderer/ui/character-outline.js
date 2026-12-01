import {
    BackSide, Color, ShaderMaterial, SRGBColorSpace, UniformsLib, UniformsUtils,
} from 'three';

const OUTLINE_VERTEX_SHADER = /* glsl */ `
#include <common>
#include <uv_pars_vertex>
#include <batching_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <logdepthbuf_pars_vertex>
#include <clipping_planes_pars_vertex>
#include <fog_pars_vertex>

uniform float uOutlineWidth;
uniform vec2 uViewport;
void main() {
    #include <uv_vertex>
    #include <beginnormal_vertex>
    #include <morphnormal_vertex>
    #include <batching_vertex>
    #include <skinbase_vertex>
    #include <skinnormal_vertex>
    #include <defaultnormal_vertex>
    #include <begin_vertex>
    #include <morphtarget_vertex>
    #include <skinning_vertex>
    #include <project_vertex>
    #include <logdepthbuf_vertex>
    #include <clipping_planes_vertex>
    #include <fog_vertex>

    vec4 clip = gl_Position;
    vec3 viewNormal = normalize(transformedNormal);
    #ifdef FLIP_SIDED
        // defaultnormal_vertex already flipped this for BackSide.  The hull
        // must expand along the original outward normal, not inward.
        viewNormal = -viewNormal;
    #endif

    // Quotient rule for screen position xy/w. Its positive denominator
    // cancels when we normalize to a CSS-pixel width.
    vec4 normalClip = projectionMatrix * vec4(viewNormal, 0.0);
    vec2 projectedNormal = normalClip.xy * clip.w - clip.xy * normalClip.w;
#ifdef FABRIC_OUTLINE
    // Legacy thickness is in mesh units. Project the extrusion at the actual
    // viewing distance so a close-up retains the width of the pleat edges.
    float viewScale = length(mat3(modelViewMatrix) * normalize(objectNormal));
    clip.xy += projectedNormal * (viewScale * uOutlineWidth / max(clip.w, 1e-5));
#else

    // Normalize in CSS-pixel space so a width of one means one pixel in both
    // axes, even when the viewport is not square.
    vec2 cssViewport = max(uViewport, vec2(1.0));
    vec2 pixelDerivative = projectedNormal * cssViewport;
    float pixelLength = length(pixelDerivative);
    if (pixelLength > 1e-5 && uOutlineWidth > 0.0) {
        vec2 pixelDirection = pixelDerivative / pixelLength;
        vec2 ndcOffset = pixelDirection * (2.0 * uOutlineWidth / cssViewport);
        clip.xy += ndcOffset * clip.w;
    }
#endif
    gl_Position = clip;
}
`;

const OUTLINE_FRAGMENT_SHADER = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_fragment>
#include <clipping_planes_pars_fragment>
#include <fog_pars_fragment>
#include <uv_pars_fragment>

uniform sampler2D uMap;
uniform sampler2D uAlphaMap;
uniform vec3 uBaseColor;
uniform vec3 uTint;
uniform float uOpacity;
uniform float uAlphaTest;
uniform float uOutlineIntensity;

void main() {
    #include <clipping_planes_fragment>

    vec4 sampleColor = vec4(1.0);
    #ifdef USE_MAP
        sampleColor = texture2D(uMap, vMapUv);
    #endif
    float alpha = sampleColor.a * uOpacity;
    // MeshStandard/Physical alphaMap uses the green channel in Three.  Keep
    // that convention so hair cards and other authored cutouts match the
    // source material's alpha test.
    #ifdef USE_ALPHAMAP
        alpha *= texture2D(uAlphaMap, vAlphaMapUv).g;
    #endif
    if (alpha < uAlphaTest) discard;

    vec3 base = sampleColor.rgb * uBaseColor;
    float luma = dot(base, vec3(0.2126, 0.7152, 0.0722));
    vec3 saturated = max(vec3(0.0), mix(vec3(luma), base, 1.25));
    vec3 outlineColor = saturated * uTint;
#ifdef FABRIC_OUTLINE
    gl_FragColor = vec4(outlineColor * uOutlineIntensity, alpha);
#else
    gl_FragColor = vec4(outlineColor * uOutlineIntensity, 1.0);
#endif

    #include <logdepthbuf_fragment>
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
    #include <fog_fragment>
}
`;

export function createOutlineMaterial(source, part, viewport) {
    const map = source?.map ?? null;
    const alphaMap = source?.alphaMap ?? null;
    const authored = source?.userData?.studioCel;
    const fabric = source?.transparent && authored?.fabricDepthPrepass === true
        && authored.fabricOutlineThickness > 0;
    const baseColor = source?.color?.isColor ? source.color.clone() : new Color(0xffffff);
    const width = fabric ? authored.fabricOutlineThickness : Number.isFinite(authored?.outlineWidth)
        ? Math.min(1.75, Math.max(0, authored.outlineWidth * 0.30))
        : part === 'face' ? 0.54 : part === 'hair' ? 0.78 : 0.84;
    const tint = part === 'face'
        ? new Color(0.52, 0.35, 0.33)
        : part === 'hair'
            ? new Color(0.36, 0.31, 0.40)
            : new Color(0.34, 0.31, 0.39);
    if (authored?.outlineColor?.length === 3 && authored.outlineColor.every(Number.isFinite)) {
        tint.setRGB(...authored.outlineColor, SRGBColorSpace);
    }
    if (fabric && authored.shadowTint?.length === 3) {
        tint.multiply(new Color().setRGB(...authored.shadowTint.map(channel => channel / 255), SRGBColorSpace));
    }

    const intensity = authored?.outlineIntensity ?? 1;
    const opacity = Number.isFinite(source?.opacity) ? Math.max(0, source.opacity) : 1;
    const alphaTest = Number.isFinite(source?.alphaTest) ? Math.max(0, source.alphaTest) : 0;

    const material = new ShaderMaterial({
        defines: fabric ? { FABRIC_OUTLINE: 1 } : {},
        transparent: Boolean(fabric),
        vertexShader: OUTLINE_VERTEX_SHADER,
        fragmentShader: OUTLINE_FRAGMENT_SHADER,
        side: BackSide,
        fog: true,
        clipping: Boolean(source?.clippingPlanes),
        clippingPlanes: source?.clippingPlanes ?? null,
        clipIntersection: Boolean(source?.clipIntersection),
        depthTest: source?.depthTest ?? true,
        depthWrite: fabric ? false : source?.depthWrite ?? true,
        uniforms: {
            ...UniformsUtils.clone(UniformsLib.fog),
            uMap: { value: map },
            uAlphaMap: { value: alphaMap },
            mapTransform: { value: map?.matrix },
            alphaMapTransform: { value: alphaMap?.matrix },
            uBaseColor: { value: baseColor },
            uTint: { value: tint },
            uOutlineWidth: { value: width },
            uViewport: { value: viewport },
            uOutlineIntensity: { value: intensity },
            uOpacity: { value: opacity * (fabric ? authored.fabricOutlineOpacity ?? 1 : 1) },
            uAlphaTest: { value: alphaTest },
        },
    });
    material.name = source?.name ? `${source.name}__outline` : 'outline';
    material.map = map;
    material.alphaMap = alphaMap;
    material.visible = part !== 'eye' && !source?.userData?.studioGlow && (!source?.transparent || fabric)
        && source?.visible !== false && opacity > 0 && width > 0 && intensity > 0;
    return material;
}
