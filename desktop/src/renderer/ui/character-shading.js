import {
    BackSide, ClampToEdgeWrapping, Color, DoubleSide, LinearFilter, Mesh, NoColorSpace, Quaternion, ShaderMaterial, SkinnedMesh, SRGBColorSpace, UniformsLib, UniformsUtils, Vector2, Vector3, Vector4,
} from 'three';

const ANIME_VERTEX_SHADER = /* glsl */ `
#include <common>
#include <uv_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <shadowmap_pars_vertex>
#include <clipping_planes_pars_vertex>

varying vec2 vBaseUv;
varying vec3 vViewNormal;
varying vec3 vViewPosition;


void main() {
    vBaseUv = uv;
    #include <beginnormal_vertex>
    #include <morphnormal_vertex>
    #include <skinbase_vertex>
    #include <skinnormal_vertex>
    #include <defaultnormal_vertex>
    #include <begin_vertex>
    #include <morphtarget_vertex>
    #include <skinning_vertex>
    #include <project_vertex>
    #include <clipping_planes_vertex>

    #include <worldpos_vertex>
    #include <shadowmap_vertex>

    vViewNormal = normalize(transformedNormal);
    vViewPosition = -mvPosition.xyz;

}
`;

const ANIME_FRAGMENT_SHADER = /* glsl */ `
#include <clipping_planes_pars_fragment>
#include <common>
#include <packing>
#include <shadowmap_pars_fragment>
uniform bool receiveShadow;
#include <shadowmask_pars_fragment>
uniform vec3 uBaseColor;
uniform sampler2D uMap;
uniform float uHasMap;
uniform sampler2D uNormalMap;
uniform float uHasNormalMap;
uniform vec2 uNormalScale;
uniform vec3 uShadowTint;
#ifdef STUDIO_RAMP
uniform sampler2D uShadowRamp;
uniform sampler2D uRampControl;
uniform bool uHasRampControl;
uniform vec2 uRampDefaults;
uniform float uShadowMaskScale;
uniform bool uHalfLambert;
uniform vec2 uOcclusionRange;
#endif
uniform sampler2D uFaceSdf;
uniform bool uHasFaceSdf;
uniform vec3 uHeadLight;
uniform float uOpacity;
uniform float uAlphaTest;
uniform vec3 uKeyLightDir;
uniform vec3 uFillLightDir;
uniform vec3 uSceneKey;
uniform vec3 uSceneFill;
uniform float uPortraitLight;
uniform vec3 uPortraitTone;
uniform vec3 uPortraitSky;
uniform vec3 uPortraitEquator;
uniform vec3 uPortraitGround;
uniform float uBrightness;
uniform float uRimStrength;
uniform float uRimEnabled;
uniform float uRimIntensity;
uniform float uVivid;
#ifdef STUDIO_STOCKING
#ifdef STUDIO_STOCKING_BUMP
uniform sampler2D uStockingBump;
uniform vec4 uStockingBumpST;
uniform float uStockingNormalScale;
#endif
uniform vec3 uStockingCenter;
uniform vec3 uStockingEdge;
uniform vec2 uStockingGradient;
uniform float uStockingSpecular;
#endif
uniform float uPartType; // 0=clothes/body, 1=face, 2=hair, 3=eye
uniform bool uSkinAtlas;
uniform sampler2D uSurfaceMap;
uniform bool uHasSurface;
uniform vec3 uSurfaceScale;
uniform sampler2D uEmissionMap;
uniform vec3 uEmissionColor;
uniform bool uHasEmission;
uniform vec3 uHairGloss;
uniform float uHairPower;
uniform float uHairShift;
uniform float uAnisotropicSpecular;
uniform sampler2D uHairSpecularMask;
uniform bool uHasHairSpecularMask;
uniform float uHairSpecularFade;
uniform float uHairSpecularThreshold;
uniform vec3 uHairSpecularColor;
uniform float uSpecularHighlights;
uniform float uFaceSoft;
uniform float uSurfaceSoftness;

varying vec2 vBaseUv;
varying vec3 vViewNormal;
varying vec3 vViewPosition;


// A narrow antialiased transition keeps the main shadow shapes legible from a distance.
float celBand(float v, float edge, float softness) {
    float w = max(fwidth(v), softness);
    return smoothstep(edge - w, edge + w, v);
}

vec3 detailNormal(vec3 n) {
#ifndef STUDIO_STOCKING_BUMP
    if (uHasNormalMap < 0.5) return n;
#endif
    vec3 dx = dFdx(-vViewPosition), dy = dFdy(-vViewPosition);
    vec2 tx = dFdx(vBaseUv), ty = dFdy(vBaseUv);
    vec3 t = cross(dy, n) * tx.x + cross(n, dx) * ty.x;
    vec3 b = cross(dy, n) * tx.y + cross(n, dx) * ty.y;
    float scale = inversesqrt(max(max(dot(t,t), dot(b,b)), 1e-8));
    vec3 d = uHasNormalMap > 0.5 ? texture2D(uNormalMap, vBaseUv).xyz * 2.0 - 1.0 : vec3(0.0, 0.0, 1.0);
    d.xy *= uNormalScale;
#ifdef STUDIO_STOCKING_BUMP
    vec2 unityUv = vec2(vBaseUv.x, 1.0 - vBaseUv.y) * uStockingBumpST.xy + uStockingBumpST.zw;
    vec4 knit = texture2D(uStockingBump, vec2(unityUv.x, 1.0 - unityUv.y));
    vec2 xy = vec2(knit.r * knit.a, knit.g) * 2.0 - 1.0;
    d.xy += xy * vec2(1.0, -1.0) * uStockingNormalScale * uNormalScale;
    d.z *= sqrt(max(0.0, 1.0 - dot(xy, xy)));
#endif
    return normalize(n * d.z + scale * (t * d.x + b * d.y));
}

#ifdef STUDIO_BLOCK_ALBEDO
// Smooth small color discontinuities between neighboring BC blocks in a
// magnified atlas. Reject an axis at painted edges (lace, seams, tattoos).
vec3 deblockAtlas(vec3 center) {
    vec2 size = vec2(textureSize(uMap, 0));
    vec2 footprint = fwidth(vBaseUv) * size;
    float magnification = 1.0 - smoothstep(0.65, 2.0, max(footprint.x, footprint.y));
    if (magnification <= 0.0) return center;
    vec2 stepUv = 2.75 / size;
    vec3 left = texture2D(uMap, vBaseUv - vec2(stepUv.x, 0.0)).rgb;
    vec3 right = texture2D(uMap, vBaseUv + vec2(stepUv.x, 0.0)).rgb;
    vec3 up = texture2D(uMap, vBaseUv - vec2(0.0, stepUv.y)).rgb;
    vec3 down = texture2D(uMap, vBaseUv + vec2(0.0, stepUv.y)).rgb;
    vec3 dx = max(abs(left - center), abs(right - center));
    vec3 dy = max(abs(up - center), abs(down - center));
    float wx = 1.0 - smoothstep(0.035, 0.11, max(max(dx.r, dx.g), dx.b));
    float wy = 1.0 - smoothstep(0.035, 0.11, max(max(dy.r, dy.g), dy.b));
    vec3 filtered = (center + wx * (left + right) + wy * (up + down)) / (1.0 + 2.0 * (wx + wy));
    return mix(center, filtered, magnification);
}
#endif

#ifdef STUDIO_RAMP
// ForwardBase samples the authored palette at LOD 0. The PNG has its rows
// in top-down order, whereas the material's row coordinate is in Unity UVs.
vec3 rampDiffuse(float lightTerm, float castShadow, vec3 n) {
    vec2 control = uHasRampControl ? texture2D(uRampControl, vBaseUv).rg : uRampDefaults;
    float direct = clamp(lightTerm, 0.0, 1.0);
#ifdef STUDIO_LEGACY_RAMP
    direct *= 1.0 - clamp((1.0 - control.g) * uShadowMaskScale, 0.0, 1.0);
#else
    if (uHalfLambert) direct = direct * 0.5 + 0.5;
    float ao = uHasSurface ? texture2D(uSurfaceMap, vBaseUv).r : 1.0;
    direct *= mix(uOcclusionRange.x, uOcclusionRange.y, ao);
#endif
    direct = min(castShadow, direct);
#ifdef STUDIO_LINEAR_DIFFUSE
    vec3 palette = vec3(direct);
#else
    vec3 palette = texture2D(uShadowRamp, vec2(direct, 1.0 - control.r)).rgb;
#endif
    // ForwardBase combines the ramp-lit key with indirect diffuse. Use the
    // stage's own irradiance and retain albedo headroom on the lit side.
    float up = inverseTransformDirection(n, viewMatrix).y;
    vec3 ambient = mix(uPortraitEquator, up > 0.0 ? uPortraitSky : uPortraitGround, abs(up));
    return (palette + ambient) / (vec3(1.0) + ambient);
}
#endif

void main() {
    #include <clipping_planes_fragment>
    vec4 texel = uHasMap > 0.5 ? texture2D(uMap, vBaseUv) : vec4(1.0);
    float alpha = texel.a * uOpacity;
    if (alpha < uAlphaTest) discard;
#ifdef STUDIO_BLOCK_ALBEDO
    texel.rgb = deblockAtlas(texel.rgb);
#endif
    vec3 ink = texel.rgb * uBaseColor;
    float luma = dot(ink, vec3(0.2126, 0.7152, 0.0722));
    if (uVivid > 0.5) ink = max(vec3(0.0), mix(vec3(luma), ink, 1.025));
    // Body atlases also contain dark garments and trim. Apply the soft skin fill
    // only to warm, low-chroma paint on the face and body materials.
    #ifdef STUDIO_RAMP
    float skin = 0.0;
#else
    float skin = uSkinAtlas ? smoothstep(0.0, 0.09, ink.r - ink.g)
        * smoothstep(-0.04, 0.03, ink.g - ink.b)
        * (1.0 - smoothstep(0.45, 0.75, ink.r - ink.b)) : 0.0;
#endif
    // White or near-neutral fabric must not inherit the blue-purple body ramp
    // as a hard patch. This deliberately excludes the warm skin selection and
    // leaves saturated/deep garments on their authored, higher-contrast ramp.
    float chroma = max(max(ink.r, ink.g), ink.b) - min(min(ink.r, ink.g), ink.b);
    float paleFabric = uPartType < 0.5
        ? (1.0 - smoothstep(0.055, 0.28, chroma)) * smoothstep(0.32, 0.80, luma)
            * (1.0 - smoothstep(0.10, 0.32, skin))
        : 0.0;
    // Albedo carries painted AO and subtle body-color variation. Keep the warm
    // correction deliberately small so shoulder/back relief is not flattened.
    ink = mix(ink, vec3(1.0, 0.95, 0.94), skin * smoothstep(0.08, 0.62, luma) * 0.12);
    vec3 n = normalize(vViewNormal) * (gl_FrontFacing ? 1.0 : -1.0);
    vec3 light = normalize(mat3(viewMatrix) * uKeyLightDir);
    vec3 fillLight = normalize(mat3(viewMatrix) * uFillLightDir);
    vec3 viewDir = normalize(vViewPosition);
#ifdef STUDIO_STOCKING
    vec3 knitNormal = detailNormal(n);
    float nv = clamp(dot(knitNormal, viewDir), 0.0, 1.0);
    float range = max(uStockingGradient.y, 0.0001);
    float knit = smoothstep(uStockingGradient.x - range, uStockingGradient.x + range, nv);
    ink *= mix(uStockingEdge, uStockingCenter, knit);
#endif
    float nl = dot(n, light);
    float visibleDirect = 0.0;
    vec3 shade;
    if (uPartType > 2.5) {
        // Iris, lashes and eyebrows already carry hand-painted contrast and catchlights.
        shade = ink;
    } else if (uPartType > 0.5 && uPartType < 1.5) {
        float lit = celBand(nl, -0.13, 0.10);
        if (uHasFaceSdf && uFaceSoft > 0.5) {
            vec2 uv = vBaseUv;
            if (uHeadLight.x < 0.0) uv.x = 1.0 - uv.x;
            float field = texture2D(uFaceSdf, uv).r;
            // Match the signed horizontal lighting angle in the animated head's frame.
            float angle = atan(abs(uHeadLight.x), uHeadLight.z) / 3.14159265;
            lit = celBand(field, angle, 0.040);
        }
        // Face SDF remains the primary stylized hair-shadow shape. Geometry
        // occlusion only attenuates its direct-light share, so overlapping
        // bangs still leave a crisp local contact shadow without washing out
        // the SDF or the separately hand-painted eye materials.
        float faceShadowSample = getShadowMask();
        float faceShadowAA = max(0.002, fwidth(faceShadowSample));
        float faceShadow = smoothstep(0.5 - faceShadowAA, 0.5 + faceShadowAA, faceShadowSample);
        visibleDirect = faceShadow * lit * max(nl, 0.0);
#ifdef STUDIO_RAMP
        shade = ink * rampDiffuse(lit, faceShadow, n);
#else
        float faceIndirect = min(lit, 0.35);
        lit = faceIndirect + max(0.0, lit - faceIndirect) * faceShadow;
        shade = ink * mix(mix(uShadowTint, vec3(1.0), uFaceSoft * 0.51), vec3(1.0), lit);
#endif
    } else {
        bool hair = uPartType > 1.5;
#ifdef STUDIO_STOCKING
        vec3 detail = knitNormal;
#else
        vec3 detail = hair ? n : detailNormal(n);
#endif
        float diffuse = mix(nl, dot(detail, light), 0.2);
        // Keep geometric occlusion separate from normal-response softness.
        // Convert the PCF transition back to a crisp coverage edge, retaining
        // only derivative-sized screen antialiasing. This applies to every
        // body/hair material, including dark clothes, but only the direct
        // directional-light share is attenuated; ambient/fill remains intact.
        float shadowSample = getShadowMask();
        float shadowAA = max(0.002, fwidth(shadowSample));
        float keyShadow = smoothstep(0.5 - shadowAA, 0.5 + shadowAA, shadowSample);
        visibleDirect = keyShadow * max(diffuse, 0.0);
#ifdef STUDIO_RAMP
        // The default slider position samples the authored response unmodified.
        float authoredNl = max(dot(detail, light), 0.0);
        float adjusted = pow(authoredNl, exp2((0.8 - uSurfaceSoftness) * 2.0));
        shade = ink * rampDiffuse(adjusted, keyShadow, n);
#else
        float bounce = celBand(diffuse, -0.51, 0.070);
        vec3 shadow = uShadowTint * mix(vec3(0.82,0.80,0.89), vec3(1.0), bounce);
        shadow = mix(shadow, vec3(0.86, 0.84, 0.81), paleFabric * 0.78);
        shadow = mix(shadow, vec3(0.82, 0.68, 0.64), skin * 0.87);
        float keyHalf = clamp(diffuse * 0.5 + 0.5, 0.0, 1.0);
        float fillHalf = clamp(dot(n, fillLight) * 0.5 + 0.5, 0.0, 1.0);
        float rounded = clamp(0.10 + keyHalf * 0.78 + fillHalf * 0.12, 0.0, 1.0);
        float lit = mix(celBand(diffuse, 0.12, 0.055), rounded, skin * uSurfaceSoftness * 0.88);
        float indirectLit = min(lit, 0.22);
        lit = indirectLit + max(0.0, lit - indirectLit) * keyShadow;
        shade = ink * mix(shadow, vec3(1.0), lit);
#endif
        // Reserve accents for lit contours. Flat dark fabrics keep their painted value.
        float silhouette = 1.0 - max(dot(n, viewDir), 0.0);
        float rim = celBand(silhouette, 0.80, 0.045) * celBand(nl, 0.35, 0.08);
        shade += (ink * 0.18 + vec3(0.018,0.021,0.027)) * rim
            * uRimStrength * uRimEnabled * uRimIntensity;
        if (hair) {
            vec3 halfDir = normalize(viewDir + light);
            vec3 strands = cross(dFdy(-vViewPosition), n) * dFdx(vBaseUv).y
                + cross(n, dFdx(-vViewPosition)) * dFdy(vBaseUv).y;
            strands *= inversesqrt(max(dot(strands, strands), 1e-10));
            float angle = dot(strands, halfDir) + uHairShift;
            float sheen = exp2(-angle * angle * uHairPower);
            float gloss = smoothstep(0.58, 0.95, dot(n, halfDir));
            if (uHasHairSpecularMask) {
                // Legacy Hair shaders provide a linear mask and a small
                // threshold/fade interval for the painted strand band. The
                // mask already contains its final band shape, so do not mute
                // it again with the fallback geometric sheen/gloss lobes.
                // Source 107002's legacy MaskTex stores the strand band in G.
                // A deliberately exported one-channel PNG is replicated by WebGL,
                // so reading G remains correct for compact future exports too.
                float mask = texture2D(uHairSpecularMask, vBaseUv).g;
                float fade = max(0.004, uHairSpecularFade);
                float strandSpecular = smoothstep(uHairSpecularThreshold,
                    min(1.0, uHairSpecularThreshold + fade), mask);
                // Unity's legacy lobe blends this authored color rather than
                // adding it at full energy. Keeping a third of the linear
                // value matches the visible mid-grey strand band without a
                // silver additive flare on dark hair.
                shade += uHairSpecularColor * strandSpecular * 0.34 * uAnisotropicSpecular;
            } else {
                // Exported models predating the legacy mask still retain a
                // restrained, view-dependent strand cue rather than becoming matte.
                shade += uHairGloss * (ink * 0.17 + vec3(0.065)) * sheen * gloss * uAnisotropicSpecular;
            }
        }
    }
    if (uHasSurface && uPartType < 2.5) {
        // glTF packing of the client's RMOTex. R is occlusion, G roughness, B metal.
        vec3 surface = texture2D(uSurfaceMap, vBaseUv).rgb;
        float ao = mix(1.0, surface.r, uSurfaceScale.x);
        float rough = clamp(surface.g * uSurfaceScale.y, 0.0, 1.0);
        float metal = surface.b * uSurfaceScale.z;
        #ifndef STUDIO_RAMP
        shade *= mix(1.0, ao, uPartType == 1.0 ? 0.12 : 0.33);
#endif
        float spec = celBand(dot(n, normalize(light + viewDir)), mix(0.987, 0.90, rough), 0.009);
#ifdef STUDIO_STOCKING
        spec *= uStockingSpecular;
#endif
        shade += spec * (1.0 - rough) * mix(vec3(0.035), ink * 0.48, metal) * uSpecularHighlights;
    }
    shade *= mix(uSceneFill, uSceneKey, smoothstep(-0.5, 0.8, nl));
    // The display prefab carries a directional light on the character layer.
    // Apply its serialized intensity to illuminated surfaces before tone mapping.
    shade += ink * uSceneKey * (uPortraitLight * visibleDirect);
    // X100 serializes its own exposure, contrast and threshold, but not the
    // transfer function. Approximate its highlight response before the
    // viewer's output transform, leaving room for detail in near-white fabric.
    float headroom = max(0.0, 1.0 - max(shade.r, max(shade.g, shade.b)));
    float response = smoothstep(0.0, uPortraitTone.z, dot(shade, vec3(0.2126, 0.7152, 0.0722)));
    shade *= 1.0 + (uPortraitTone.x - 1.0) * pow(visibleDirect, uPortraitTone.y) * response * headroom;
    if (skin > 0.0 && visibleDirect > 0.0) {
        // The display environment illuminates upright surfaces most strongly.
        // Lift the lit skin toward its own lightest channel so a bright cheek
        // can read ivory while darker complexions retain their painted value.
        float up = inverseTransformDirection(n, viewMatrix).y;
        vec3 environment = mix(uPortraitEquator, up > 0.0 ? uPortraitSky : uPortraitGround, abs(up));
        float peak = max(shade.r, max(shade.g, shade.b));
        vec3 skinLight = peak * vec3(1.025, 0.995, 0.965);
        // Faces already have painted blush and a separate SDF fill.
        float amount = skin * (uPartType == 1.0 ? 0.32 : 1.0) * smoothstep(0.0, 0.8, visibleDirect);
        shade += max(skinLight - shade, vec3(0.0)) * environment * amount;
    }
    if (uHasEmission) shade += texture2D(uEmissionMap, vBaseUv).rgb * uEmissionColor;
    gl_FragColor = vec4(shade * uBrightness, alpha);

    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`;

const OUTLINE_VERTEX_SHADER = /* glsl */ `
#include <common>
#include <uv_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <clipping_planes_pars_vertex>

uniform float uOutlineWidth;
uniform vec2 uViewport;
varying vec2 vBaseUv;

void main() {
    vBaseUv = uv;
    #include <beginnormal_vertex>
    #include <morphnormal_vertex>
    #include <skinbase_vertex>
    #include <skinnormal_vertex>
    #include <defaultnormal_vertex>
    #include <begin_vertex>
    #include <morphtarget_vertex>
    #include <skinning_vertex>

    #include <project_vertex>
    #include <clipping_planes_vertex>
    vec4 clip = gl_Position;
    vec2 normal = normalize(transformedNormal).xy;
    clip.xy += 2.0 * uOutlineWidth * normal * clip.w / uViewport;
    gl_Position = clip;
}
`;

const OUTLINE_FRAGMENT_SHADER = /* glsl */ `
#include <clipping_planes_pars_fragment>
uniform sampler2D uMap;
uniform float uHasMap;
uniform vec3 uBaseColor;
uniform vec3 uTint;
uniform float uOpacity;
uniform float uAlphaTest;
uniform float uOutlineIntensity;

varying vec2 vBaseUv;

void main() {
    #include <clipping_planes_fragment>
    vec4 sampleColor = uHasMap > 0.5 ? texture2D(uMap, vBaseUv) : vec4(1.0);
    if (sampleColor.a * uOpacity <= max(0.01, uAlphaTest)) discard;
    vec3 base = sampleColor.rgb * uBaseColor;
    float luma = dot(base, vec3(0.2126, 0.7152, 0.0722));
    vec3 saturated = max(vec3(0.0), mix(vec3(luma), base, 1.25));
    vec3 outlineColor = saturated * uTint;
    if (uOutlineIntensity <= 0.0) discard;
    gl_FragColor = vec4(outlineColor * uOutlineIntensity, 1.0);

    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`;

function classifyPart(meshName = '', materialName = '') {
    const label = `${meshName} ${materialName}`.toLowerCase();
    if (/(?:^|[^a-z])(?:eye|eyes|pupil|eyebrow|brow|lash)(?:[^a-z]|$)|\beye\d*/i.test(label)) {
        return 'eye';
    }
    if (/(?:^|[^a-z])(?:face|mouth|tongue|teeth)(?:[^a-z]|$)|\bface\d*/i.test(label)) {
        return 'face';
    }
    if (/(?:^|[^a-z])(?:hair|bang|ahoge|ponytail|twin)(?:[^a-z]|$)|\bhair\d*/i.test(label)) {
        return 'hair';
    }
    return 'body';
}

function partTypeCode(part) {
    if (part === 'eye') return 3;
    if (part === 'hair') return 2;
    if (part === 'face') return 1;
    return 0;
}

function authoredStrength(value, fallback = 1) {
    if (value === false || value === 0) return 0;
    if (value === true || value === undefined || value === null) return fallback;
    // These values are serialized from the Unity material rather than a UI
    // slider. Keep authored intensities such as the 2.55 rim on 金雀钗 intact;
    // the only semantic override is an explicit disabled/zero value above.
    return Number.isFinite(value) ? Math.max(0, value) : fallback;
}

function createAnimeMaterial(source, part, sharedUniforms, textures) {
    const profile = source?.userData?.studioCel;
    const faceSdf = part === 'face' && textures.get(profile?.faceSdfTexture);
    const hairSpecularMask = part === 'hair' && textures.get(profile?.hairSpecularMaskTexture);
    const ramp = textures.get(profile?.shadowRampTexture);
    const control = textures.get(profile?.rampControlTexture);
    const stocking = profile?.stockingEnabled;
    const defines = {};
    if (stocking) {
        defines.STUDIO_STOCKING = 1;
        if (textures.has(profile.stockingBumpTexture)) defines.STUDIO_STOCKING_BUMP = 1;
    }
    if (profile?.albedoBlockSize === 4 && source?.map) defines.STUDIO_BLOCK_ALBEDO = 1;
    if (ramp) {
        defines.STUDIO_RAMP = 1;
        if (profile.rampKind === 'legacy') defines.STUDIO_LEGACY_RAMP = 1;
        else if (profile.rampCount <= 0.5) defines.STUDIO_LINEAR_DIFFUSE = 1;
    }
    const map = source?.map ?? null;
    const normalMap = source?.normalMap ?? null;
    const baseColor = source?.color?.isColor ? source.color.clone() : new Color(0xffffff);
    const shadow = new Color(part === 'face' ? 0xf3c1bd : part === 'hair' ? 0xbdb3cb : 0xb5b1cb);
    const tint = source?.userData?.studioCel?.shadowTint;
    if (Array.isArray(tint) && tint.length === 3 && tint.every(Number.isFinite)) {
        const authored = new Color().setRGB(...tint.map(v => Math.max(45, Math.min(252, v)) / 255), SRGBColorSpace);
        shadow.lerp(authored, 0.58);
    }
    const normalScale = source?.normalScale?.clone() ?? new Vector2(1, 1);
    const hair = source?.userData?.studioCel;
    const gloss = new Color(0xe7dbe7);
    if (hair?.hairGloss?.length === 3) gloss.setRGB(...hair.hairGloss, SRGBColorSpace);
    const specularColor = gloss.clone();
    // This is a Unity shader uniform, not a sampled display-color texture. Its
    // serialized components are already linear material data.
    if (hair?.hairSpecularColor?.length >= 3) specularColor.setRGB(...hair.hairSpecularColor.slice(0, 3));
    const material = new ShaderMaterial({
        lights: true,
        defines,
        vertexShader: ANIME_VERTEX_SHADER,
        clipping: Boolean(source?.clippingPlanes),
        clippingPlanes: source?.clippingPlanes ?? null,
        clipShadows: Boolean(source?.clipShadows),
        fragmentShader: ANIME_FRAGMENT_SHADER,
        side: source?.side ?? DoubleSide,
        transparent: Boolean(source?.transparent),
        depthWrite: source?.depthWrite ?? true,
        uniforms: {
            ...UniformsUtils.clone(UniformsLib.lights),
            uBaseColor: { value: baseColor },
            uMap: { value: map },
            uHasMap: { value: map ? 1 : 0 },
            uNormalMap: { value: normalMap },
            uHasNormalMap: { value: normalMap ? 1 : 0 },
            uNormalScale: { value: normalScale },
            uKeyLightDir: sharedUniforms.uKeyLightDir,
            uFillLightDir: sharedUniforms.uFillLightDir,
            uSceneKey: sharedUniforms.uSceneKey, uSceneFill: sharedUniforms.uSceneFill,
            uPortraitLight: sharedUniforms.uPortraitLight,
            uPortraitTone: sharedUniforms.uPortraitTone,
            uPortraitSky: sharedUniforms.uPortraitSky,
            uPortraitEquator: sharedUniforms.uPortraitEquator,
            uPortraitGround: sharedUniforms.uPortraitGround,
            uBrightness: sharedUniforms.uBrightness,
            uRimStrength: sharedUniforms.uRimStrength,
            uRimEnabled: { value: authoredStrength(hair?.rimEnabled) },
            uRimIntensity: { value: authoredStrength(hair?.rimIntensity) },
            uVivid: sharedUniforms.uVivid,
            uPartType: { value: partTypeCode(part) },
            uSkinAtlas: { value: part === 'face' || (part === 'body' && /body|skin/i.test(source?.name ?? '')) },
            uHairGloss: { value: gloss }, uHairPower: { value: Math.max(24, Math.min(250, (hair?.hairPower ?? 180) * 0.25)) },
            uHairShift: { value: hair?.hairShift ?? 0 },
            uHairSpecularMask: { value: hairSpecularMask || null },
            uHasHairSpecularMask: { value: Boolean(hairSpecularMask) },
            uHairSpecularFade: { value: Number.isFinite(hair?.hairSpecularFade) ? Math.max(0, hair.hairSpecularFade) : 0.12 },
            uHairSpecularThreshold: { value: Number.isFinite(hair?.hairSpecularThreshold) ? Math.max(0, hair.hairSpecularThreshold) : 0.1 },
            uHairSpecularColor: { value: specularColor },
            // A disabled anisotropic lobe does not imply a matte material: the
            // ordinary RMO/PBR highlight below remains separately authored.
            uAnisotropicSpecular: { value: authoredStrength(hair?.anisotropicSpecular) },
            uSpecularHighlights: { value: authoredStrength(hair?.specularHighlights) },
            uSurfaceMap: { value: source?.roughnessMap ?? null },
            uHasSurface: { value: Boolean(source?.roughnessMap && source.roughnessMap === source.metalnessMap) },
            uSurfaceScale: { value: new Vector3(source?.aoMapIntensity ?? 1, source?.roughness ?? 1, source?.metalness ?? 0) },
            uEmissionMap: { value: source?.emissiveMap ?? null },
            uHasEmission: { value: Boolean(source?.emissiveMap) },
            uEmissionColor: { value: source?.emissive?.clone().multiplyScalar(source.emissiveIntensity ?? 1) ?? new Color(0) },
            uStockingBump: { value: textures.get(profile?.stockingBumpTexture) ?? null },
            uStockingBumpST: { value: new Vector4(...(profile?.stockingBumpST ?? [1, 1, 0, 0])) },
            uStockingNormalScale: { value: profile?.stockingNormalIntensity ?? 1 },
            uStockingCenter: { value: new Color().fromArray(profile?.stockingCenterColor ?? [1, 1, 1]) },
            uStockingEdge: { value: new Color().fromArray(profile?.stockingFalloffColor ?? [1, 1, 1]) },
            uStockingGradient: { value: new Vector2(profile?.stockingGradientPosition ?? 1, profile?.stockingGradientRange ?? 1) },
            uStockingSpecular: { value: profile?.stockingIntensity ?? 0 },
            uShadowRamp: { value: ramp ?? null },
            uRampControl: { value: control ?? null },
            uHasRampControl: { value: Boolean(control) },
            uRampDefaults: { value: new Vector2(...(profile?.rampDefaults ?? [0.5, 1])) },
            uShadowMaskScale: { value: profile?.shadowMaskScale ?? 1 },
            uHalfLambert: { value: profile?.characterRenderMode === 1 },
            uOcclusionRange: { value: new Vector2(...(profile?.occlusionRemap ?? [0, 1])) },
            uShadowTint: { value: shadow }, uHeadLight: { value: new Vector3(0, 0, 1) },
            uFaceSdf: { value: faceSdf || null }, uHasFaceSdf: { value: Boolean(faceSdf) },
            uOpacity: { value: source?.opacity ?? 1 }, uAlphaTest: { value: source?.alphaTest ?? 0 },
            uFaceSoft: sharedUniforms.uFaceSoft,
            uSurfaceSoftness: sharedUniforms.uSurfaceSoftness,
        },
    });
    // Three's shadow-depth pass reads material-level fields rather than this
    // shader's uMap uniform. Mirror cutout data so alpha-tested hair cards
    // cast the same silhouette they draw in the forward pass.
    material.map = map;
    material.alphaMap = source?.alphaMap ?? null;
    material.alphaTest = source?.alphaTest ?? 0;
    material.name = source?.name ? `${source.name}__anime` : 'anime';
    return material;
}

function createOutlineMaterial(source, part, viewport) {
    const map = source?.map ?? null;
    const baseColor = source?.color?.isColor ? source.color.clone() : new Color(0xffffff);
    const authored = source?.userData?.studioCel;
    const width = Number.isFinite(authored?.outlineWidth) ? Math.min(1.75, Math.max(0, authored.outlineWidth) * 0.30)
        : part === 'face' ? 0.54 : part === 'hair' ? 0.78 : 0.84;
    const tint = part === 'face'
        ? new Color(0.52, 0.35, 0.33)
        : part === 'hair'
            ? new Color(0.36, 0.31, 0.40)
            : new Color(0.34, 0.31, 0.39);
    if (authored?.outlineColor?.length === 3) tint.setRGB(...authored.outlineColor, SRGBColorSpace);
    const material = new ShaderMaterial({
        vertexShader: OUTLINE_VERTEX_SHADER,
        clipping: Boolean(source?.clippingPlanes),
        clippingPlanes: source?.clippingPlanes ?? null,
        fragmentShader: OUTLINE_FRAGMENT_SHADER,
        side: BackSide,
        depthWrite: true,
        uniforms: {
            uMap: { value: map },
            uHasMap: { value: map ? 1 : 0 },
            uBaseColor: { value: baseColor },
            uTint: { value: tint },
            uOutlineWidth: { value: width }, uViewport: { value: viewport },
            uOutlineIntensity: { value: authoredStrength(authored?.outlineIntensity) },
            uOpacity: { value: source?.opacity ?? 1 }, uAlphaTest: { value: source?.alphaTest ?? 0 },
        },
    });
    material.name = source?.name ? `${source.name}__outline` : 'outline';
    return material;
}

/**
 * Manages game-inspired anime cel-shading and tinted inverted-hull outlines
 * alongside the original PBR materials so users can switch cleanly at runtime.
 */
export function characterShading() {
    const sharedUniforms = {
        uKeyLightDir: { value: new Vector3(-0.6, 0.8, 0.7).normalize() },
        uFillLightDir: { value: new Vector3(0.64, 0.34, 0.68).normalize() },
        uSceneKey: { value: new Color(1, 1, 1) }, uSceneFill: { value: new Color(1, 1, 1) },
        uPortraitLight: { value: 0 },
        uPortraitTone: { value: new Vector3(1, 1, 1) },
        uPortraitSky: { value: new Color(0, 0, 0) },
        uPortraitEquator: { value: new Color(0, 0, 0) },
        uPortraitGround: { value: new Color(0, 0, 0) },
        uBrightness: { value: 1.0 },
        uRimStrength: { value: 1.0 },
        uVivid: { value: 1.0 },
        uFaceSoft: { value: 1.0 },
        uSurfaceSoftness: { value: 0.8 },
    };

    const options = {
        mode: 'anime', // 'anime' | 'pbr'
        outlines: true,
        vivid: true,
        faceSoftLight: true,
        rimLight: true,
        brightness: 1.0,
        surfaceSoftness: 0.8,
        wireframe: false,
    };

    const viewport = new Vector2(1, 1);
    let celTextures = new Map();
    let boundMeshes = [];
    let outlineNodes = [];
    const createdMaterials = new Set();

    function applyState() {
        sharedUniforms.uBrightness.value = Math.max(0.4, Math.min(1.8, options.brightness));
        sharedUniforms.uRimStrength.value = options.rimLight ? 1.0 : 0.0;
        sharedUniforms.uVivid.value = options.vivid ? 1.0 : 0.0;
        sharedUniforms.uFaceSoft.value = options.faceSoftLight ? 1.0 : 0.0;
        sharedUniforms.uSurfaceSoftness.value = Math.max(0, Math.min(1, options.surfaceSoftness));

        const useAnime = options.mode === 'anime';
        for (const entry of boundMeshes) {
            const target = useAnime ? entry.animeMaterials : entry.pbrMaterials;
            entry.mesh.material = entry.isArray ? target : target[0];
            for (const mat of target) {
                if (mat && 'wireframe' in mat) {
                    mat.wireframe = options.wireframe;
                }
            }
            // Face meshes need the key's geometric occlusion in addition to
            // their SDF. Eyes bypass the anime shadow branch entirely.
            if (entry.part === 'face') entry.mesh.receiveShadow = true;
        }

        const showOutlines = useAnime && options.outlines && !options.wireframe;
        for (const outline of outlineNodes) {
            outline.visible = showOutlines;
        }
    }

    function clear() {
        for (const outline of outlineNodes) {
            outline.parent?.remove(outline);
        }
        outlineNodes = [];
        for (const entry of boundMeshes) entry.mesh.material = entry.isArray ? entry.pbrMaterials : entry.pbrMaterials[0];
        for (const texture of celTextures.values()) texture.dispose();
        celTextures.clear();
        boundMeshes = [];
        for (const mat of createdMaterials) mat.dispose?.();
        createdMaterials.clear();
    }

    function attach(model, textures = new Map()) {
        clear();
        celTextures = textures;
        if (!model) return;

        const targets = [];
        model.traverse(node => {
            if (!node.isMesh || node.userData?.isStudioOutline) return;
            targets.push(node);
        });

        for (const node of targets) {
            const isArray = Array.isArray(node.material);
            const pbrMaterials = isArray ? node.material.slice() : [node.material];
            const firstMatName = pbrMaterials[0]?.name ?? '';
            const part = classifyPart(node.name ?? '', firstMatName);

            const animeMaterials = pbrMaterials.map(mat => {
                if (mat.userData?.studioGlow) return mat;
                const matPart = classifyPart(node.name ?? '', mat?.name ?? '');
                const created = createAnimeMaterial(mat, matPart, sharedUniforms, textures);
                if (created.uniforms.uHasFaceSdf.value) {
                    const head = node.skeleton?.bones.find(b => /(?:^|[_ ])head(?:$|[_ ]?0?1$)/i.test(b.name)) ?? node;
                    const bind = head.getWorldQuaternion(new Quaternion());
                    const pose = new Quaternion();
                    created.onBeforeRender = () => {
                        head.getWorldQuaternion(pose);
                        created.uniforms.uHeadLight.value.copy(sharedUniforms.uKeyLightDir.value)
                            .applyQuaternion(pose.invert()).applyQuaternion(bind);
                    };
                }
                createdMaterials.add(created);
                return created;
            });

            boundMeshes.push({ mesh: node, isArray, pbrMaterials, animeMaterials, part });

            if (part !== 'eye' && node.parent && !pbrMaterials.every(mat => mat.transparent || mat.userData?.studioGlow)) {
                const outlineMats = pbrMaterials.map(mat => {
                    const matPart = classifyPart(node.name ?? '', mat?.name ?? '');
                    const created = createOutlineMaterial(mat, matPart, viewport);
                    createdMaterials.add(created);
                    return created;
                });
                const outlineMat = isArray ? outlineMats : outlineMats[0];
                let outlineMesh;
                if (node.isSkinnedMesh && node.skeleton) {
                    outlineMesh = new SkinnedMesh(node.geometry, outlineMat);
                    outlineMesh.bind(node.skeleton, node.bindMatrix);
                    outlineMesh.bindMode = node.bindMode;
                } else {
                    outlineMesh = new Mesh(node.geometry, outlineMat);
                }
                outlineMesh.name = `${node.name || 'mesh'}__outline`;
                outlineMesh.userData.isStudioOutline = true;
                outlineMesh.morphTargetInfluences = node.morphTargetInfluences;
                outlineMesh.onBeforeRender = renderer => { renderer.getSize(viewport); };
                outlineMesh.castShadow = false;
                outlineMesh.receiveShadow = false;
                outlineMesh.frustumCulled = node.frustumCulled;
                node.add(outlineMesh);
                outlineNodes.push(outlineMesh);
            }
        }

        applyState();
    }

    return {
        attach,
        clear,
        setSceneLighting(profile) {
            const environment = profile.studioPortrait ? profile.displayEnvironment : null;
            sharedUniforms.uPortraitSky.value.fromArray(environment?.sky ?? [0, 0, 0]);
            sharedUniforms.uPortraitEquator.value.fromArray(environment?.equator ?? [0, 0, 0]);
            sharedUniforms.uPortraitGround.value.fromArray(environment?.ground ?? [0, 0, 0]);
            sharedUniforms.uPortraitLight.value = profile.studioPortrait ? Math.max(0, profile.unityIntensity ?? 0) : 0;
            sharedUniforms.uPortraitTone.value.set(
                profile.studioPortrait ? Math.max(0, profile.displayExposure ?? 1) : 1,
                Math.max(0.01, profile.displayContrast ?? 1),
                Math.max(0.001, profile.displayThreshold ?? 1),
            );
            sharedUniforms.uSceneKey.value.fromArray(profile.keyColor ?? [1, 1, 1])
                .multiplyScalar(Math.max(0.5, Math.min(1.6, profile.keyIntensity ?? 1)));
            sharedUniforms.uSceneFill.value.fromArray(profile.ambientColor ?? [1, 1, 1])
                .multiplyScalar(Math.max(0.45, Math.min(1.35, profile.ambientIntensity ?? 1)));
            const fillDirection = profile.fillDirection ?? profile.fillLightDirection;
            if (Array.isArray(fillDirection) && fillDirection.length === 3) {
                sharedUniforms.uFillLightDir.value.fromArray(fillDirection).normalize();
            }
        },
        setKeyLightDirection(dir) {
            if (!dir) return;
            sharedUniforms.uKeyLightDir.value.copy(dir).normalize();
        },
        setFillLightDirection(dir) {
            if (!dir) return;
            sharedUniforms.uFillLightDir.value.copy(dir).normalize();
        },
        setOptions(partial = {}) {
            if (partial.mode === 'anime' || partial.mode === 'pbr') options.mode = partial.mode;
            if (typeof partial.outlines === 'boolean') options.outlines = partial.outlines;
            if (typeof partial.vivid === 'boolean') options.vivid = partial.vivid;
            if (typeof partial.faceSoftLight === 'boolean') options.faceSoftLight = partial.faceSoftLight;
            if (typeof partial.rimLight === 'boolean') options.rimLight = partial.rimLight;
            if (typeof partial.brightness === 'number' && Number.isFinite(partial.brightness)) {
                options.brightness = partial.brightness;
            }
            if (typeof partial.surfaceSoftness === 'number' && Number.isFinite(partial.surfaceSoftness)) {
                options.surfaceSoftness = Math.max(0, Math.min(1, partial.surfaceSoftness));
            }
            if (typeof partial.wireframe === 'boolean') options.wireframe = partial.wireframe;
            applyState();
        },
        dispose() {
            clear();
        },
    };
}


/** Embedded material lookups are optional for local and older GLBs. */
export async function loadCelTextures(gltf) {
    const inputs = new Map();
    function register(index, kind, srgb = false) {
        if (Number.isInteger(index) && gltf.parser?.json.textures?.[index]) {
            inputs.set(index, { kind, srgb });
        }
    }
    gltf.scene.traverse(node => {
        if (!node.isMesh) return;
        for (const material of [].concat(node.material)) {
            const profile = material?.userData?.studioCel;
            if (!profile) continue;
            register(profile.faceSdfTexture, 'data');
            register(profile.hairSpecularMaskTexture, 'data');
            register(profile.rampControlTexture, 'data');
            register(profile.stockingBumpTexture, 'data', profile.stockingBumpSrgb);
            register(profile.shadowRampTexture, 'ramp', profile.rampSrgb);
        }
    });
    const maps = new Map();
    await Promise.all(Array.from(inputs, async ([index, { kind, srgb }]) => {
        try {
            const texture = await gltf.parser.getDependency('texture', index);
            texture.colorSpace = srgb ? SRGBColorSpace : NoColorSpace;
            if (kind === 'ramp') {
                texture.wrapS = texture.wrapT = ClampToEdgeWrapping;
                texture.minFilter = texture.magFilter = LinearFilter;
                texture.generateMipmaps = false;
                texture.userData.studioRampLookup = true;
            }
            texture.needsUpdate = true;
            maps.set(index, texture);
        } catch { /* Keep a usable model if an optional local texture is unreadable. */ }
    }));
    return maps;
}

// Older launcher GLBs mirrored X without reversing triangle indices. Limit repair to
// its own unmarked exports and check actual normals so edited geometry stays intact.
export function repairLegacyWinding(gltf) {
    if (gltf.asset?.generator !== 'Masurca Regulus' || gltf.asset.extras?.winding === 'CCW') return;
    const visited = new Set();
    const a = new Vector3(), b = new Vector3(), c = new Vector3(), normal = new Vector3();
    gltf.scene.traverse(node => {
        const geo = node.geometry;
        if (!node.isMesh || visited.has(geo) || !geo.index || !geo.attributes.normal) return;
        visited.add(geo);
        const { position, normal: normals } = geo.attributes;
        const indices = geo.index;
        let valid = 0, inward = 0;
        const stride = Math.max(1, Math.floor(indices.count / (3 * 48))) * 3;
        for (let i = 0; i + 2 < indices.count; i += stride) {
            a.fromBufferAttribute(position, indices.getX(i));
            b.fromBufferAttribute(position, indices.getX(i + 1)).sub(a);
            c.fromBufferAttribute(position, indices.getX(i + 2)).sub(a);
            normal.fromBufferAttribute(normals, indices.getX(i));
            const dot = b.cross(c).dot(normal);
            if (Math.abs(dot) < 1e-12) continue;
            valid++;
            if (dot < 0) inward++;
        }
        if (!valid || inward / valid < 0.75) return;
        for (let i = 0; i + 2 < indices.count; i += 3) {
            const temp = indices.getX(i + 1);
            indices.setX(i + 1, indices.getX(i + 2));
            indices.setX(i + 2, temp);
        }
        indices.needsUpdate = true;
    });
}
