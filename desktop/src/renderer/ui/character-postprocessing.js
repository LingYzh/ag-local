import { HalfFloatType, LinearFilter, ShaderMaterial, UnsignedByteType, Vector2, WebGLRenderTarget } from 'three';
import { FullScreenQuad } from 'three/addons/postprocessing/Pass.js';

const vertexShader = `
varying vec2 vUv;
void main() { vUv = uv; gl_Position = vec4(position.xy, 0., 1.); }`;

const DEFAULT_BLOOM_THRESHOLD = 1.02;
const DEFAULT_BLOOM_STRENGTH = 0.55;
// Keep the knee narrow enough that near-white diffuse fabric remains a clean
// surface, while still making animated highlights fade into the bloom layer.
const DEFAULT_BLOOM_KNEE_RATIO = 0.10;
const MAX_PREFILTER_RADIANCE = 5.0;

function pass(fragmentShader, uniforms) {
    return new ShaderMaterial({ vertexShader, fragmentShader: 'varying vec2 vUv;\n' + fragmentShader,
        uniforms, depthTest: false, depthWrite: false });
}

/**
 * Keep the scene in linear HDR until after the blur. The first bloom pass also
 * averages a four-tap source footprint before thresholding, so a sub-pixel
 * emissive detail cannot disappear merely because the bloom buffer is 1/4 res.
 */
export function characterPostprocessing(renderer) {
    if (!renderer.getContext) return null;
    const gl = renderer.getContext();
    const hdr = Boolean(renderer.capabilities?.isWebGL2
        && renderer.extensions?.has?.('EXT_color_buffer_float')
        && gl.RGBA16F);
    const supportedSamples = format => {
        if (!format || typeof gl.getInternalformatParameter !== 'function') return [];
        try {
            return Array.from(gl.getInternalformatParameter(gl.RENDERBUFFER, format, gl.SAMPLES) ?? []);
        } catch {
            // A few WebGL drivers expose WebGL2 but reject sample queries for
            // float formats. Bloom/FXAA still work without MSAA in that case.
            return [];
        }
    };
    const colorSamples = supportedSamples(hdr ? gl.RGBA16F : gl.RGBA8);
    const depthSamples = supportedSamples(gl.DEPTH_COMPONENT24);
    const samples = [2, 4, 8].filter(value => colorSamples.includes(value) && depthSamples.includes(value));
    const target = (depthBuffer = false) => new WebGLRenderTarget(1, 1, {
        type: hdr ? HalfFloatType : UnsignedByteType,
        minFilter: LinearFilter, magFilter: LinearFilter, depthBuffer,
    });
    const base = target(true), horizontal = target(), vertical = target();
    const blur = pass(`
uniform sampler2D source;
uniform vec2 stepUv;
uniform vec2 sourceTexel;
uniform bool extract;
uniform float threshold;
uniform float knee;
uniform float prefilterClamp;
vec3 positive(vec3 color) { return max(color, vec3(0.)); }
float peak(vec3 color) { return max(max(color.r, color.g), color.b); }
vec3 thresholded(vec3 color) {
    color = positive(color);
    float brightness = peak(color);
    float width = max(knee, .0001);
    // Unity's linear soft-knee bright-pass: the quadratic segment joins the
    // linear excess with matching value and slope at threshold + knee.
    float soft = clamp(brightness - threshold + width, 0., 2. * width);
    soft = soft * soft / (4. * width);
    float contribution = min(max(brightness - threshold, soft), prefilterClamp);
    return color * contribution / max(brightness, .0001);
}
vec3 sampleDown(vec2 uv) {
    // Four bilinear taps straddle the 4x reduction footprint. Threshold each
    // tap before averaging so a tiny hot emitter keeps its colored energy,
    // while white diffuse paint below threshold contributes no milk-white halo.
    vec2 footprint = sourceTexel;
    return (thresholded(texture2D(source, uv + vec2(-footprint.x, -footprint.y)).rgb)
        + thresholded(texture2D(source, uv + vec2( footprint.x, -footprint.y)).rgb)
        + thresholded(texture2D(source, uv + vec2(-footprint.x,  footprint.y)).rgb)
        + thresholded(texture2D(source, uv + vec2( footprint.x,  footprint.y)).rgb)) * .25;
}
vec3 sampleLight(vec2 uv) {
    return extract ? sampleDown(uv) : positive(texture2D(source, uv).rgb);
}
void main() {
    vec3 sum = sampleLight(vUv) * .227027;
    sum += (sampleLight(vUv+stepUv*1.384615)+sampleLight(vUv-stepUv*1.384615))*.316216;
    sum += (sampleLight(vUv+stepUv*3.230769)+sampleLight(vUv-stepUv*3.230769))*.070270;
    gl_FragColor = vec4(sum, 1.);
}`, { source: { value: null }, stepUv: { value: new Vector2() }, sourceTexel: { value: new Vector2() },
        extract: { value: true }, threshold: { value: DEFAULT_BLOOM_THRESHOLD }, knee: { value: .1 },
        prefilterClamp: { value: MAX_PREFILTER_RADIANCE } });
    const combine = pass(`
uniform sampler2D baseMap;
uniform sampler2D haloMap;
uniform float strength;
uniform bool enableBloom;
uniform bool fxaa;
uniform vec2 pixel;
float luma(vec4 c) { return dot(sqrt(max(c.rgb,vec3(0.))),vec3(.299,.587,.114))+.15*c.a; }
float linearLuma(vec3 c) { return dot(max(c, vec3(0.)), vec3(.2126,.7152,.0722)); }
vec4 antialiased(vec4 center) {
    float nw=luma(texture2D(baseMap,vUv+vec2(-1.,-1.)*pixel)), ne=luma(texture2D(baseMap,vUv+vec2(1.,-1.)*pixel));
    float sw=luma(texture2D(baseMap,vUv+vec2(-1.,1.)*pixel)), se=luma(texture2D(baseMap,vUv+vec2(1.,1.)*pixel));
    float lo=min(luma(center),min(min(nw,ne),min(sw,se))), hi=max(luma(center),max(max(nw,ne),max(sw,se)));
    if (hi-lo < max(.028,hi*.10)) return center;
    vec2 dir=vec2(sw+se-nw-ne,nw+sw-ne-se);
    float reduce=max((nw+ne+sw+se)*.03125,.008);
    dir=clamp(dir/(min(abs(dir.x),abs(dir.y))+reduce),vec2(-8.),vec2(8.))*pixel;
    vec4 a=.5*(texture2D(baseMap,vUv-dir/6.)+texture2D(baseMap,vUv+dir/6.));
    vec4 b=.5*a+.25*(texture2D(baseMap,vUv-dir*.5)+texture2D(baseMap,vUv+dir*.5));
    return luma(b)<lo || luma(b)>hi ? a : b;
}
void main() {
    vec4 base = texture2D(baseMap, vUv);
    if (fxaa) base=antialiased(base);
    vec3 glow = enableBloom ? texture2D(haloMap, vUv).rgb * strength : vec3(0.);
    // Limit bloom against local scene energy with one scalar, preserving the
    // emitter's hue. Bright HDR emitters retain allowance; near-white diffuse
    // cloth cannot build an unbounded milky veil.
    float baseLuma = linearLuma(base.rgb);
    float glowLuma = linearLuma(glow);
    float allowance = .55 + .35 * clamp(1. - baseLuma, 0., 1.)
        + .25 * max(baseLuma - .75, 0.);
    glow *= min(1., allowance / max(glowLuma, .0001));
    float alpha = clamp(base.a + (1.-base.a)*clamp(max(max(glow.r,glow.g),glow.b),0.,1.), 0., 1.);
    gl_FragColor = vec4((base.rgb+glow)/max(alpha,.0001),alpha);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
    gl_FragColor.rgb *= alpha;
}`, { baseMap: { value: base.texture }, haloMap: { value: vertical.texture }, strength: { value: DEFAULT_BLOOM_STRENGTH },
        enableBloom: { value: true }, fxaa: { value: false }, pixel: { value: new Vector2() } });
    const quad = new FullScreenQuad();
    return {
        samples, hdr,
        configure(threshold = DEFAULT_BLOOM_THRESHOLD, strength = DEFAULT_BLOOM_STRENGTH, knee) {
            const safeThreshold = Number.isFinite(threshold) ? Math.max(0, threshold) : DEFAULT_BLOOM_THRESHOLD;
            const safeStrength = Number.isFinite(strength) ? Math.max(0, strength) : DEFAULT_BLOOM_STRENGTH;
            const safeKnee = Number.isFinite(knee)
                ? Math.max(0.0001, knee)
                : Math.max(0.0001, safeThreshold * DEFAULT_BLOOM_KNEE_RATIO);
            blur.uniforms.threshold.value = safeThreshold;
            blur.uniforms.knee.value = safeKnee;
            blur.uniforms.prefilterClamp.value = Math.max(1, Math.min(
                MAX_PREFILTER_RADIANCE, safeThreshold * 4,
            ));
            combine.uniforms.strength.value = safeStrength;
        },
        render(scene, camera, aa, bloom) {
            const selected = typeof aa === 'string' ? Number(aa.replace('msaa', '')) : 0;
            const count = samples.includes(selected) ? selected : 0;
            if (base.samples !== count) { base.dispose(); base.samples = count; }
            if (!count && aa !== 'fxaa' && !(bloom && hdr)) {
                renderer.render(scene, camera);
                return;
            }
            const { width, height } = renderer.domElement;
            base.setSize(width, height);
            const w = Math.max(1, Math.ceil(width / 4)), h = Math.max(1, Math.ceil(height / 4));
            horizontal.setSize(w, h);
            vertical.setSize(w, h);
            renderer.setRenderTarget(base);
            renderer.render(scene, camera);
            combine.uniforms.fxaa.value = aa === 'fxaa';
            combine.uniforms.pixel.value.set(1 / width, 1 / height);
            combine.uniforms.enableBloom.value = bloom && hdr;
            if (bloom && hdr) {
                quad.material = blur;
                blur.uniforms.source.value = base.texture;
                blur.uniforms.extract.value = true;
                blur.uniforms.sourceTexel.value.set(1 / width, 1 / height);
                blur.uniforms.stepUv.value.set(1.6 / w, 0);
                renderer.setRenderTarget(horizontal);
                quad.render(renderer);
                blur.uniforms.source.value = horizontal.texture;
                blur.uniforms.extract.value = false;
                blur.uniforms.stepUv.value.set(0, 1.6 / h);
                renderer.setRenderTarget(vertical);
                quad.render(renderer);
            }
            quad.material = combine;
            renderer.setRenderTarget(null);
            quad.render(renderer);
        },
        dispose() {
            base.dispose(); horizontal.dispose(); vertical.dispose();
            blur.dispose(); combine.dispose(); quad.dispose();
        },
    };
}
