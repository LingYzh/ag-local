import { HalfFloatType, LinearFilter, ShaderMaterial, UnsignedByteType, Vector2, WebGLRenderTarget } from 'three';
import { FullScreenQuad } from 'three/addons/postprocessing/Pass.js';

const vertexShader = `
varying vec2 vUv;
void main() { vUv = uv; gl_Position = vec4(position.xy, 0., 1.); }`;

function pass(fragmentShader, uniforms) {
    return new ShaderMaterial({ vertexShader, fragmentShader: 'varying vec2 vUv;\n' + fragmentShader,
        uniforms, depthTest: false, depthWrite: false });
}

/** Keep HDR highlights until after the blur. White diffuse paint stays below the threshold. */
export function characterPostprocessing(renderer) {
    if (!renderer.getContext) return null;
    const gl = renderer.getContext();
    const hdr = renderer.extensions.has('EXT_color_buffer_float');
    const supportedSamples = format => Array.from(gl.getInternalformatParameter(gl.RENDERBUFFER, format, gl.SAMPLES) ?? []);
    const colorSamples = supportedSamples(hdr ? gl.RGBA16F : gl.RGBA8);
    const depthSamples = supportedSamples(gl.DEPTH_COMPONENT24);
    const samples = [2, 4, 8].filter(value => colorSamples.includes(value) && depthSamples.includes(value));
    const target = (depthBuffer = false) => new WebGLRenderTarget(1, 1, {
        type: hdr ? HalfFloatType : UnsignedByteType, minFilter: LinearFilter, magFilter: LinearFilter, depthBuffer,
    });
    const base = target(true), horizontal = target(), vertical = target();
    const blur = pass(`
uniform sampler2D source;
uniform vec2 stepUv;
uniform bool extract;
uniform float threshold;
vec3 sampleLight(vec2 uv) {
    vec3 c = texture2D(source, uv).rgb;
    float peak = max(max(c.r,c.g),c.b);
    return extract ? c * min(max(0., peak-threshold), 5.) / max(peak, .001) : c;
}
void main() {
    vec3 sum = sampleLight(vUv) * .227027;
    sum += (sampleLight(vUv+stepUv*1.384615)+sampleLight(vUv-stepUv*1.384615))*.316216;
    sum += (sampleLight(vUv+stepUv*3.230769)+sampleLight(vUv-stepUv*3.230769))*.070270;
    gl_FragColor = vec4(sum, 1.);
}`, { source: { value: null }, stepUv: { value: new Vector2() }, extract: { value: true }, threshold: { value: 1.02 } });
    const combine = pass(`
uniform sampler2D baseMap;
uniform sampler2D haloMap;
uniform float strength;
uniform bool enableBloom;
uniform bool fxaa;
uniform vec2 pixel;
float luma(vec4 c) { return dot(sqrt(max(c.rgb,vec3(0.))),vec3(.299,.587,.114))+.15*c.a; }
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
    float alpha = base.a + (1.-base.a)*clamp(max(max(glow.r,glow.g),glow.b),0.,1.);
    gl_FragColor = vec4((base.rgb+glow)/max(alpha,.0001),alpha);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
    gl_FragColor.rgb *= alpha;
}`, { baseMap: { value: base.texture }, haloMap: { value: vertical.texture }, strength: { value: .55 },
        enableBloom: { value: true }, fxaa: { value: false }, pixel: { value: new Vector2() } });
    const quad = new FullScreenQuad();
    return {
        samples, hdr,
        configure(threshold = 1.02, strength = .55) {
            blur.uniforms.threshold.value = threshold;
            combine.uniforms.strength.value = strength;
        },
        render(scene, camera, aa, bloom) {
            const selected = Number(aa.replace('msaa', ''));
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
