import {
    ClampToEdgeWrapping, Color, DoubleSide, LinearFilter, Mesh, MeshBasicMaterial, NoColorSpace, Quaternion, ShaderMaterial, SkinnedMesh, SRGBColorSpace, UniformsLib, UniformsUtils, Vector2, Vector3, Vector4,
} from 'three';
import { createOutlineMaterial } from './character-outline.js';

const ANIME_VERTEX_SHADER = /* glsl */ `
#include <common>
#include <uv_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <shadowmap_pars_vertex>
#include <clipping_planes_pars_vertex>
#include <fog_pars_vertex>
#if NUM_POINT_LIGHTS > 0 || NUM_SPOT_LIGHTS > 0
#include <lights_pars_begin>
varying vec3 vLocalFill;
#endif

varying vec2 vBaseUv;
varying vec3 vViewNormal;
varying vec3 vViewPosition;


void main() {
    vBaseUv = uv;
    #include <uv_vertex>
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
    #include <fog_vertex>

    #include <worldpos_vertex>
    #include <shadowmap_vertex>

    vViewNormal = normalize(transformedNormal);
    vViewPosition = -mvPosition.xyz;
#if NUM_POINT_LIGHTS > 0 || NUM_SPOT_LIGHTS > 0
    // Local lamps add a broad secondary colour. The directional key alone
    // defines the illustrated shadow shapes, including the facial field.
    vLocalFill = vec3(0.0);
    IncidentLight lamp;
    #if NUM_POINT_LIGHTS > 0
    for (int i = 0; i < NUM_POINT_LIGHTS; i++) {
        getPointLightInfo(pointLights[i], mvPosition.xyz, lamp);
        vLocalFill += lamp.color * saturate(dot(vViewNormal, lamp.direction) * 0.65 + 0.35);
    }
    #endif
    #if NUM_SPOT_LIGHTS > 0
    for (int i = 0; i < NUM_SPOT_LIGHTS; i++) {
        getSpotLightInfo(spotLights[i], mvPosition.xyz, lamp);
        vLocalFill += lamp.color * saturate(dot(vViewNormal, lamp.direction) * 0.65 + 0.35);
    }
    #endif
#endif
}
`;

const ANIME_FRAGMENT_SHADER = /* glsl */ `
#include <clipping_planes_pars_fragment>
#include <fog_pars_fragment>
#include <uv_pars_fragment>
#if NUM_POINT_LIGHTS > 0 || NUM_SPOT_LIGHTS > 0
varying vec3 vLocalFill;
#endif
#include <common>
#include <packing>
#include <shadowmap_pars_fragment>
uniform bool receiveShadow;
#include <shadowmask_pars_fragment>
uniform vec3 uBaseColor;
uniform sampler2D uMap;
#ifdef USE_ALPHAMAP
uniform sampler2D alphaMap;
#endif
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
    // This frame scales with the square of a pixel's footprint. An absolute
    // epsilon here erases the relief as the camera approaches or DPR rises.
    float frameLength2 = max(dot(t,t), dot(b,b));
    if (frameLength2 == 0.0) return n;
    float scale = inversesqrt(frameLength2) * (gl_FrontFacing ? 1.0 : -1.0);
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
    vec2 footprint = fwidth(vMapUv) * size;
    float magnification = 1.0 - smoothstep(0.65, 2.0, max(footprint.x, footprint.y));
    if (magnification <= 0.0) return center;
    vec2 stepUv = 2.75 / size;
    vec3 left = texture2D(uMap, vMapUv - vec2(stepUv.x, 0.0)).rgb;
    vec3 right = texture2D(uMap, vMapUv + vec2(stepUv.x, 0.0)).rgb;
    vec3 up = texture2D(uMap, vMapUv - vec2(0.0, stepUv.y)).rgb;
    vec3 down = texture2D(uMap, vMapUv + vec2(0.0, stepUv.y)).rgb;
    vec3 dx = max(abs(left - center), abs(right - center));
    vec3 dy = max(abs(up - center), abs(down - center));
    float wx = 1.0 - smoothstep(0.035, 0.11, max(max(dx.r, dx.g), dx.b));
    float wy = 1.0 - smoothstep(0.035, 0.11, max(max(dy.r, dy.g), dy.b));
    vec3 filtered = (center + wx * (left + right) + wy * (up + down)) / (1.0 + 2.0 * (wx + wy));
    return mix(center, filtered, magnification);
}
#endif

vec3 stageIrradiance(vec3 viewDirection) {
    float up = inverseTransformDirection(viewDirection, viewMatrix).y;
    return mix(uPortraitEquator, up > 0.0 ? uPortraitSky : uPortraitGround, abs(up));
}

#ifdef STUDIO_RAMP
// ForwardBase samples the authored palette at LOD 0. The PNG has its rows
// in top-down order, whereas the material's row coordinate is in Unity UVs.
vec3 rampDiffuse(float lightTerm, float castShadow, vec3 n, float ao, vec2 control) {
    float direct = clamp(lightTerm, 0.0, 1.0);
#ifdef STUDIO_LEGACY_RAMP
    direct *= 1.0 - clamp((1.0 - control.g) * uShadowMaskScale, 0.0, 1.0);
#else
    if (uHalfLambert) direct = direct * 0.5 + 0.5;
    direct *= mix(uOcclusionRange.x, uOcclusionRange.y, ao);
#endif
#ifdef STUDIO_LINEAR_DIFFUSE
    vec3 palette = vec3(direct * castShadow);
#else
    float row = 1.0 - control.r;
    vec3 palette = textureLod(uShadowRamp, vec2(castShadow > 0.0 ? direct : 0.0, row), 0.0).rgb;
    // PCF measures pixel coverage, not the angle of a partly occluded light.
    // Blend the two painted tones only in the antialiased silhouette.
    if (castShadow > 0.0 && castShadow < 1.0) {
        vec3 occluded = textureLod(uShadowRamp, vec2(0.0, row), 0.0).rgb;
        palette = mix(occluded, palette, castShadow);
    }
#endif
    // ForwardBase combines the ramp-lit key with indirect diffuse. Use the
    // stage's own irradiance and retain albedo headroom on the lit side.
    vec3 ambient = stageIrradiance(n);
    return (palette + ambient) / (vec3(1.0) + ambient);
}
#endif

void main() {
    #include <clipping_planes_fragment>
    vec4 texel = vec4(1.0);
#ifdef USE_MAP
    texel = texture2D(uMap, vMapUv);
#endif
    float alpha = texel.a * uOpacity;
#ifdef USE_ALPHAMAP
    alpha *= texture2D(alphaMap, vAlphaMapUv).g;
#endif
    if (alpha < uAlphaTest) discard;
#ifndef STUDIO_BLENDED
    alpha = 1.0;
#endif
#ifdef STUDIO_BLOCK_ALBEDO
    texel.rgb = deblockAtlas(texel.rgb);
#endif
    vec3 ink = texel.rgb * uBaseColor;
    float luma = dot(ink, vec3(0.2126, 0.7152, 0.0722));
    if (uVivid > 0.5) ink = max(vec3(0.0), mix(vec3(luma), ink, 1.025));
    // Body atlases also contain dark garments and trim. Apply the soft skin fill
    // only to warm, low-chroma paint on the face and body materials.
    float skin = uSkinAtlas ? smoothstep(0.0, 0.09, ink.r - ink.g)
        * smoothstep(-0.04, 0.03, ink.g - ink.b)
        * (1.0 - smoothstep(0.45, 0.75, ink.r - ink.b)) : 0.0;
#ifndef STUDIO_RAMP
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
#endif
    vec3 n = normalize(vViewNormal) * (gl_FrontFacing ? 1.0 : -1.0);
    vec3 light = normalize(mat3(viewMatrix) * uKeyLightDir);
    vec3 fillLight = normalize(mat3(viewMatrix) * uFillLightDir);
    vec3 viewDir = isOrthographic ? vec3(0.0, 0.0, 1.0) : normalize(vViewPosition);
    vec3 halfVector = light + viewDir;
    halfVector *= inversesqrt(max(dot(halfVector, halfVector), 1e-8));
    vec3 surface = uHasSurface ? texture2D(uSurfaceMap, vBaseUv).rgb : vec3(1.0);
    float rough = clamp(surface.g * uSurfaceScale.y, 0.0, 1.0);
    float metal = surface.b * uSurfaceScale.z;
    vec3 accentNormal = n;
#ifdef STUDIO_STOCKING
    vec3 knitNormal = detailNormal(n);
    float nv = clamp(dot(knitNormal, viewDir), 0.0, 1.0);
    float range = max(uStockingGradient.y, 0.0001);
    float knit = smoothstep(uStockingGradient.x - range, uStockingGradient.x + range, nv);
    ink *= mix(uStockingEdge, uStockingCenter, knit);
#endif
    float nl = dot(n, light);
    float visibleDirect = 0.0;
    float keyCoverage = 1.0;
    vec3 shade;
#ifdef STUDIO_RAMP
    vec2 control = uHasRampControl ? texture2D(uRampControl, vBaseUv).rg : uRampDefaults;
#endif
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
        shade = ink * rampDiffuse(lit, faceShadow, n, surface.r, control);
#else
        float faceIndirect = min(lit, 0.35);
        lit = faceIndirect + max(0.0, lit - faceIndirect) * faceShadow;
        shade = ink * mix(mix(uShadowTint, vec3(1.0), uFaceSoft * 0.51), vec3(1.0), lit);
#endif
        keyCoverage = faceShadow * lit;
    } else {
        bool hair = uPartType > 1.5;
#ifdef STUDIO_STOCKING
        vec3 detail = knitNormal;
#else
        vec3 detail = hair ? n : detailNormal(n);
#endif
        // Broad form lighting uses the animated vertex normals. Allow more
        // relief on metallic trim; retain full texture detail for highlights.
        float relief = mix(0.22, 0.72, metal);
#ifdef STUDIO_SHEER
        relief = 1.0;
#endif
        vec3 formNormal = normalize(mix(n, detail, relief));
        float diffuse = dot(formNormal, light);
        accentNormal = detail;
        // Keep geometric occlusion separate from normal-response softness.
        // Convert the PCF transition back to a crisp coverage edge, retaining
        // only derivative-sized screen antialiasing. This applies to every
        // body/hair material, including dark clothes, but only the direct
        // directional-light share is attenuated; ambient/fill remains intact.
        float shadowSample = getShadowMask();
        float shadowAA = max(0.002, fwidth(shadowSample));
        float keyShadow = smoothstep(0.5 - shadowAA, 0.5 + shadowAA, shadowSample);
        keyCoverage = keyShadow;
        visibleDirect = keyShadow * max(diffuse, 0.0);
#ifdef STUDIO_RAMP
        // The default slider position samples the authored response unmodified.
        float authoredNl = max(diffuse, 0.0);
        float adjusted = pow(authoredNl, exp2((0.8 - uSurfaceSoftness) * 2.0));
        shade = ink * rampDiffuse(adjusted, keyShadow, n, surface.r, control);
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
            * uRimStrength * uRimEnabled * uRimIntensity * keyShadow;
        if (hair) {
            float hairLight = keyShadow * smoothstep(-0.15, 0.45, nl);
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
                float strandSpecular = celBand(mask, uHairSpecularThreshold + 0.5 * fade, 0.5 * fade);
                // Unity's legacy lobe blends this authored color rather than
                // adding it at full energy. Keeping a third of the linear
                // value matches the visible mid-grey strand band without a
                // silver additive flare on dark hair.
                shade += uHairSpecularColor * strandSpecular * mix(0.10, 0.34, hairLight) * uAnisotropicSpecular;
            } else {
                // Exported models predating the legacy mask still retain a
                // restrained, view-dependent strand cue rather than becoming matte.
                vec3 strands = cross(dFdy(-vViewPosition), n) * dFdx(vBaseUv).y
                    + cross(n, dFdx(-vViewPosition)) * dFdy(vBaseUv).y;
                float length2 = dot(strands, strands);
                if (length2 > 0.0) {
                    float angle = dot(strands * inversesqrt(length2), halfVector) + uHairShift;
                    float sheen = exp2(-angle * angle * uHairPower);
                    float gloss = smoothstep(0.58, 0.95, dot(n, halfVector));
                    shade += uHairGloss * (ink * 0.17 + vec3(0.065)) * sheen * gloss * uAnisotropicSpecular * hairLight;
                }
            }
        }
    }
    if ((uHasSurface || metal > 0.0) && uPartType < 2.5) {
        // glTF packing of the client's RMOTex. R is occlusion, G roughness, B metal.
        float ao = mix(1.0, surface.r, uSurfaceScale.x);
        #ifndef STUDIO_RAMP
        shade *= mix(1.0, ao, uPartType == 1.0 ? 0.12 : 0.33);
#endif
        // Widen subpixel highlight lobes in proportion to normal variation,
        // and reduce their peak so distant embroidery doesn't sparkle white.
        vec3 dx = dFdx(accentNormal), dy = dFdy(accentNormal);
        float spread = min(0.035, 0.25 * (dot(dx, dx) + dot(dy, dy)));
        float width = mix(0.012, 0.10, rough * rough);
        float spec = celBand(dot(accentNormal, halfVector), 1.0 - width - spread, 0.006 + spread)
            * width / (width + spread) * keyCoverage * smoothstep(0.0, 0.18, nl);
#ifdef STUDIO_STOCKING
        spec *= uStockingSpecular;
#endif
        vec3 reflectance = mix(vec3(0.038), ink * 0.78, metal);
        shade += spec * (1.0 - rough) * reflectance * uSpecularHighlights;
        // A wide studio reflection separates metal fittings from similarly
        // coloured paint even when the narrow key highlight turns away.
        vec3 reflection = reflect(-viewDir, accentNormal);
        shade += ink * stageIrradiance(reflection) * metal * (1.0 - rough) * ao * 0.32;
    }
    shade *= mix(uSceneFill, uSceneKey, keyCoverage * smoothstep(-0.5, 0.8, nl));
#if NUM_POINT_LIGHTS > 0 || NUM_SPOT_LIGHTS > 0
    // Limit the value of the bounce while retaining the hue of the lamp.
    float localPeak = max(max(vLocalFill.r, vLocalFill.g), vLocalFill.b);
    shade += ink * vLocalFill * (0.32 / (1.0 + localPeak));
#endif
    // The display prefab carries a directional light on the character layer.
    // Apply its serialized intensity to illuminated surfaces before tone mapping.
#ifdef STUDIO_SHEER
    // The cloth's painted occlusion must also gate the portrait light.
    // Adding that light after ramp shading otherwise erases fine pleats.
    float cavity = 1.0 - surface.r;
#ifdef STUDIO_LEGACY_RAMP
    cavity = clamp((1.0 - control.g) * uShadowMaskScale, 0.0, 1.0);
#endif
    visibleDirect *= alpha * (1.0 - cavity);
    shade *= mix(vec3(1.0), uShadowTint, cavity);
#endif
    shade += ink * uSceneKey * (uPortraitLight * visibleDirect);
    // X100 serializes its own exposure, contrast and threshold, but not the
    // transfer function. Approximate its highlight response before the
    // viewer's output transform, leaving room for detail in near-white fabric.
    float headroom = max(0.0, 1.0 - max(shade.r, max(shade.g, shade.b)));
    float response = smoothstep(0.0, uPortraitTone.z, dot(shade, vec3(0.2126, 0.7152, 0.0722)));
    shade *= 1.0 + (uPortraitTone.x - 1.0) * pow(visibleDirect, uPortraitTone.y) * response * headroom;
#ifdef STUDIO_SHEER
    // Oblique folds present a longer path through the weave. Retain their
    // painted shadow colour as coverage rises, including at overlaps.
    float facing = abs(dot(accentNormal, viewDir));
    float density = 1.0 - pow(max(1.0 - alpha, 0.0), 1.0 / max(facing, 0.22));
    float fold = (1.0 - smoothstep(0.08, 0.72, facing))
        * (1.0 - 0.45 * smoothstep(0.0, 0.75, visibleDirect));
    float turnedAway = 1.0 - smoothstep(0.12, 0.82, dot(accentNormal, light));
    shade *= mix(vec3(1.0), uShadowTint, max(fold, turnedAway));
    alpha = density;
#endif
    if (skin > 0.0 && visibleDirect > 0.0) {
        // The display environment illuminates upright surfaces most strongly.
        // Lift the lit skin toward its own lightest channel so a bright cheek
        // can read ivory while darker complexions retain their painted value.
        vec3 environment = stageIrradiance(n);
        float peak = max(shade.r, max(shade.g, shade.b));
        vec3 skinLight = peak * vec3(1.025, 0.995, 0.965);
        // Faces already have painted blush and a separate SDF fill.
        float amount = skin * (1.0 - clamp(metal, 0.0, 1.0)) * (uPartType == 1.0 ? 0.45 : 1.0)
            * smoothstep(0.0, 0.65, visibleDirect);
#ifdef STUDIO_RAMP
        // The authored palette already includes part of the environment fill.
        amount *= 0.5;
#endif
        shade += max(skinLight - shade, vec3(0.0)) * environment * amount;
    }
    shade += uEmissionColor * (uHasEmission ? texture2D(uEmissionMap, vBaseUv).rgb : vec3(1.0));
    gl_FragColor = vec4(shade * uBrightness, alpha);

    #include <tonemapping_fragment>
    #include <colorspace_fragment>
    #include <fog_fragment>
}
`;

function classifyPart(meshName, materialName) {
    for (const label of [materialName, meshName]) {
        if (/(?:^|[^a-z])(?:eyes?|pupils?|eyebrows?|brows?|lashes|lash)(?:[^a-z]|$)/i.test(label)) return 'eye';
        if (/(?:^|[^a-z])(?:face|mouth|tongue|teeth)(?:[^a-z]|$)/i.test(label)) return 'face';
        if (/(?:^|[^a-z])(?:hair|bangs?|ahoge|ponytail|twin)(?:[^a-z]|$)/i.test(label)) return 'hair';
        if (/(?:^|[^a-z])(?:body|skin|clothes|weapon)(?:[^a-z]|$)/i.test(label)) return 'body';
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
    if (source?.transparent) defines.STUDIO_BLENDED = 1;
    if (source?.transparent && part === 'body' && profile
        && (profile.fabricDepthPrepass || Number.isFinite(profile.fabricOutlineThickness)
            || (Number.isFinite(profile.outlineWidth) && ramp))) {
        defines.STUDIO_SHEER = 1;
    }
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
    const alphaMap = source?.alphaMap ?? null;
    if (map?.matrixAutoUpdate) map.updateMatrix();
    if (alphaMap?.matrixAutoUpdate) alphaMap.updateMatrix();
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
        fog: true,
        defines,
        vertexShader: ANIME_VERTEX_SHADER,
        clipping: Boolean(source?.clippingPlanes),
        clippingPlanes: source?.clippingPlanes ?? null,
        clipShadows: Boolean(source?.clipShadows),
        fragmentShader: ANIME_FRAGMENT_SHADER,
        side: source?.side ?? DoubleSide,
        visible: source?.visible ?? true,
        transparent: Boolean(source?.transparent),
        depthWrite: source?.depthWrite ?? true,
        uniforms: {
            ...UniformsUtils.clone(UniformsLib.lights),
            ...UniformsUtils.clone(UniformsLib.fog),
            uBaseColor: { value: baseColor },
            uMap: { value: map },
            mapTransform: { value: map?.matrix },
            alphaMap: { value: alphaMap },
            alphaMapTransform: { value: alphaMap?.matrix },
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
            uSkinAtlas: { value: !stocking && !source?.transparent
                && (part === 'face' || (part === 'body' && /body|skin/i.test(source?.name ?? ''))) },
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
    // The depth pass only stores one depth per texel. Use the half-coverage
    // silhouette of blended lace/sleeves; their forward pass keeps full alpha.
    material.map = map;
    if (source?.transparent) material.shadowSide = DoubleSide;
    material.alphaMap = source?.alphaMap ?? null;
    const cutoff = source?.alphaTest || (source?.transparent ? 0.5 : 0);
    material.alphaTest = cutoff / Math.max(source?.opacity ?? 1, 0.0001);
    material.name = source?.name ? `${source.name}__anime` : 'anime';
    return material;
}

function addSurfacePass(node, material) {
    const mesh = node.isSkinnedMesh && node.skeleton
        ? new SkinnedMesh(node.geometry, material) : new Mesh(node.geometry, material);
    if (mesh.isSkinnedMesh) {
        mesh.bind(node.skeleton, node.bindMatrix);
        mesh.bindMode = node.bindMode;
    }
    mesh.userData.isStudioOutline = true;
    mesh.morphTargetInfluences = node.morphTargetInfluences;
    mesh.frustumCulled = node.frustumCulled;
    node.add(mesh);
    return mesh;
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
    let depthNodes = [];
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
            if (entry.hasFace) entry.mesh.receiveShadow = true;
        }

        const showOutlines = useAnime && options.outlines && !options.wireframe;
        // The nearest cloth layer is a property of the mesh in either color pass.
        for (const depth of depthNodes) depth.visible = !options.wireframe;
        for (const outline of outlineNodes) {
            outline.visible = showOutlines;
        }
    }

    function clear() {
        for (const pass of [...outlineNodes, ...depthNodes]) pass.removeFromParent();
        outlineNodes = [];
        depthNodes = [];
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
            const parts = pbrMaterials.map(mat => classifyPart(node.name, mat?.name));
            const animeMaterials = pbrMaterials.map((mat, index) => {
                if (mat.userData?.studioGlow) return mat;
                const created = createAnimeMaterial(mat, parts[index], sharedUniforms, textures);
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

            boundMeshes.push({ mesh: node, isArray, pbrMaterials, animeMaterials, hasFace: parts.includes('face') });

            const needsDepth = pbrMaterials.map(mat => mat.visible && mat.transparent && mat.userData?.studioCel?.fabricDepthPrepass === true);
            if (needsDepth.some(Boolean)) {
                // Equal-tested fabric in the client shades its nearest surface.
                // Draw opaque colors first so they remain visible through the cloth.
                const depths = pbrMaterials.map((mat, index) => {
                    const depth = new MeshBasicMaterial({ visible: needsDepth[index], colorWrite: false,
                        depthWrite: true, side: mat.side, map: mat.map, alphaMap: mat.alphaMap,
                        opacity: mat.opacity, alphaTest: Math.max(1 / 65535, mat.alphaTest || 0),
                        clippingPlanes: mat.clippingPlanes, clipIntersection: mat.clipIntersection });
                    createdMaterials.add(depth);
                    return depth;
                });
                const depthMesh = addSurfacePass(node, isArray ? depths : depths[0]);
                depthMesh.name = node.name + '__fabricDepth';
                depthMesh.renderOrder = Number.MAX_SAFE_INTEGER;
                depthNodes.push(depthMesh);
            }

            if (node.parent && !pbrMaterials.every((mat, i) => !needsDepth[i] && (mat.transparent || mat.userData?.studioGlow))) {
                const outlineMats = pbrMaterials.map((mat, index) => {
                    const created = createOutlineMaterial(mat, parts[index], viewport);
                    createdMaterials.add(created);
                    return created;
                });
                if (!outlineMats.some(mat => mat.visible)) continue;
                const outlineMat = isArray ? outlineMats : outlineMats[0];
                const outlineMesh = addSurfacePass(node, outlineMat);
                outlineMesh.name = `${node.name || 'mesh'}__outline`;
                outlineMesh.onBeforeRender = renderer => { renderer.getSize(viewport); };
                if (needsDepth.some(Boolean)) outlineMesh.renderOrder = node.renderOrder - 1;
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
            // Maps store a single ambient colour. Approximate its directional
            // distribution only when the display scene has no three-colour rig.
            const ambient = profile.ambientColor ?? [1, 1, 1];
            const intensity = Math.max(0, profile.ambientIntensity ?? 1);
            for (const [key, value, scale] of [
                ['uPortraitSky', environment?.sky, 0.38],
                ['uPortraitEquator', environment?.equator, 0.24],
                ['uPortraitGround', environment?.ground, 0.12],
            ]) {
                sharedUniforms[key].value.fromArray(value ?? ambient).multiplyScalar(value ? 1 : intensity * scale);
            }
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
