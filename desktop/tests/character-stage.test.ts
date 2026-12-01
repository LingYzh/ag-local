// This focused test uses actual Three animation mixers while replacing only
// WebGL/GLTF/browser edges so it can run in the Node test worker.
// @ts-nocheck
import { beforeEach, expect, it, vi } from 'vitest'

const state = vi.hoisted(() => ({ mixers: [], loadedScene: undefined, animations: [], frames: new Map(), nextFrame: 0 }))

vi.mock('three', async () => {
    const actual = await vi.importActual('three')
    class SpyMixer extends actual.AnimationMixer {
        constructor(root) {
            super(root)
            state.mixers.push(this)
        }
    }
    class Renderer {
        shadowMap = { enabled: false, type: undefined }
        setPixelRatio() {}
        setSize() {}
        render() {}
        dispose() {}
        forceContextLoss() {}
    }
    return { ...actual, AnimationMixer: SpyMixer, WebGLRenderer: Renderer }
})

vi.mock('three/addons/controls/OrbitControls.js', async () => {
    const { Vector3 } = await vi.importActual('three')
    class Controls {
        target = new Vector3()
        maxPolarAngle = 0
        minDistance = 0
        maxDistance = 0
        constructor() {}
        addEventListener() {}
        update() {}
        dispose() {}
    }
    return { OrbitControls: Controls }
})

vi.mock('three/addons/loaders/GLTFLoader.js', () => ({
    GLTFLoader: class {
        register() {}
        async parseAsync() { return { scene: state.loadedScene, animations: state.animations } }
    },
}))

import { AnimationClip, BoxGeometry, Mesh, MeshStandardMaterial, NumberKeyframeTrack, Object3D, Scene, Texture, SRGBColorSpace, NoColorSpace, ClampToEdgeWrapping } from 'three'
import { characterLighting, DISPLAY_LIGHT_PROFILE } from '../src/renderer/ui/character-lighting.js'
import { mergeAnimationClips, characterStage, posedModelBounds } from '../src/renderer/ui/character-stage.js'
import { characterShading, loadCelTextures } from '../src/renderer/ui/character-shading.js'
import { withoutCharacterMask } from '../src/shared/character-mask'

beforeEach(() => {
    state.mixers.length = 0
    state.frames.clear()
    state.nextFrame = 0
    Object.defineProperty(globalThis, 'window', { configurable: true, value: { devicePixelRatio: 1 } })
    globalThis.ResizeObserver = class { observe() {} disconnect() {} }
    globalThis.requestAnimationFrame = callback => {
        const id = ++state.nextFrame
        state.frames.set(id, callback)
        return id
    }
    globalThis.cancelAnimationFrame = id => { state.frames.delete(id) }
})

function clip(name: string, duration = 1) {
    return { name, duration, tracks: [{ name: 'root.position' }] }
}

it('keeps map lights in world space and portrait fill on the camera side', () => {
    const lights = characterLighting({ shadowMap: {} }, new Scene())
    lights.setProfile(DISPLAY_LIGHT_PROFILE)
    const key = lights.getKeyDirection().clone(), fill = lights.getFillDirection().clone()
    lights.syncCameraAzimuth(Math.PI)
    expect(lights.getKeyDirection().z).toBeCloseTo(-key.z)
    expect(lights.getFillDirection().z).toBeCloseTo(-fill.z)
    lights.setStationaryLight(true)
    expect(lights.getKeyDirection().z).toBeCloseTo(key.z)
    expect(lights.getFillDirection().z).toBeCloseTo(-fill.z)
    lights.setStationaryLight(null)
    lights.setProfile({ keyDirection: [0, 0, 1] })
    const mapFill = lights.getFillDirection().clone()
    lights.syncCameraAzimuth(0.5)
    expect(lights.getKeyDirection().toArray()).toEqual([0, 0, 1])
    expect(lights.getFillDirection().equals(mapFill)).toBe(true)
    lights.dispose()
})

it('loads the per-material palette and selector with distinct sampler and color settings', async () => {
    const scene = new Scene()
    const mesh = new Mesh(new BoxGeometry())
    mesh.material.userData.studioCel = { rampKind: 'legacy', shadowRampTexture: 0,
        rampControlTexture: 1, rampSrgb: true, rampDefaults: [0.25, 1], shadowMaskScale: 0.7 }
    scene.add(mesh)
    const inputs = [new Texture(), new Texture()]
    const parser = { json: { textures: [{}, {}] }, getDependency: async (_, index) => inputs[index] }
    const maps = await loadCelTextures({ scene, parser })
    expect(maps.get(0).colorSpace).toBe(SRGBColorSpace)
    expect(maps.get(0).wrapT).toBe(ClampToEdgeWrapping)
    expect(maps.get(0).generateMipmaps).toBe(false)
    expect(maps.get(1).colorSpace).toBe(NoColorSpace)
    const shading = characterShading()
    shading.attach(scene, maps)
    expect(mesh.material.defines.STUDIO_LEGACY_RAMP).toBe(1)
    expect(mesh.material.uniforms.uRampControl.value).toBe(inputs[1])
    expect(mesh.material.uniforms.uShadowMaskScale.value).toBe(0.7)
    shading.dispose()
})

it('keeps eye, hair and sheer fabric independent on a shared face mesh', () => {
    const materials = ['eyes01', 'hair01', 'clothes01'].map(name => {
        const material = new MeshStandardMaterial()
        material.name = name
        return material
    })
    const fabric = materials[2]
    fabric.transparent = true
    fabric.opacity = 0.8
    fabric.map = new Texture()
    const mesh = new Mesh(new BoxGeometry(), materials)
    mesh.name = 'face01'
    const model = new Scene().add(mesh)
    const shading = characterShading()
    shading.attach(model)
    expect(mesh.material.map(mat => mat.uniforms.uPartType.value)).toEqual([3, 2, 0])
    expect(mesh.children[0].material.map(mat => mat.visible)).toEqual([false, true, false])
    expect(mesh.material[2].uniforms.uAlphaTest.value).toBe(0)
    expect(mesh.material[2].alphaTest).toBeCloseTo(0.5 / 0.8)
    shading.setOptions({ mode: 'pbr' })
    expect(mesh.material).toEqual(materials)
    expect(mesh.children[0].visible).toBe(false)
    expect(fabric.alphaTest).toBe(0)
    shading.dispose()
    expect(mesh.children).toHaveLength(0)
})

it('keeps the animated fabric depth and line passes in sync with the selected shading mode', () => {
    const fabric = new MeshStandardMaterial({ transparent: true, depthWrite: false, opacity: 0.8, map: new Texture() })
    fabric.name = 'body02'
    fabric.userData.studioCel = { fabricDepthPrepass: true, fabricOutlineThickness: 0.003, fabricOutlineOpacity: 0.7 }
    const mesh = new Mesh(new BoxGeometry(), fabric)
    const shading = characterShading()
    shading.attach(new Scene().add(mesh))
    const [depth, outline] = mesh.children
    expect(mesh.material.defines.STUDIO_SHEER).toBe(1)
    expect(depth.material).toMatchObject({ map: fabric.map, colorWrite: false, depthWrite: true, opacity: 0.8 })
    expect(depth.material.alphaTest).toBeGreaterThan(0)
    expect(outline.material.uniforms.uOpacity.value).toBeCloseTo(0.56)
    expect(outline.material.transparent).toBe(true)
    shading.setOptions({ outlines: false })
    expect([depth.visible, outline.visible]).toEqual([true, false])
    shading.setOptions({ mode: 'pbr', outlines: true })
    expect([depth.visible, outline.visible]).toEqual([true, false])
    expect(mesh.material).toBe(fabric)
    shading.setOptions({ wireframe: true })
    expect(depth.visible).toBe(false)
    shading.setOptions({ wireframe: false })
    shading.setOptions({ mode: 'anime' })
    expect([depth.visible, outline.visible]).toEqual([true, true])
    shading.dispose()
    expect(mesh.children).toHaveLength(0)
})

it('frames the body and held weapons while an animated spare is parked below the floor', () => {
    const root = new Object3D()
    const body = new Mesh(new BoxGeometry(1, 2, 1))
    body.position.y = 1
    const spare = new Object3D()
    spare.userData.studioWeapon = { name: 'blade' }
    spare.add(new Mesh(new BoxGeometry(1, 1, 1)))
    spare.position.set(5, -4, 0)
    const held = new Mesh(new BoxGeometry(1, 1, 1))
    held.name = 'Weapon02'
    held.position.set(2, 1, 0)
    root.add(body, spare, held)
    root.updateMatrixWorld(true)
    const idle = posedModelBounds(root, 'equipped')
    expect(idle.feet).toBe(0)
    expect(idle.box.min.y).toBe(0)
    expect(idle.box.max.x).toBe(2.5)
    expect(posedModelBounds(root, undefined).box.min.y).toBe(-4.5)
    spare.position.y = 1
    root.updateMatrixWorld(true)
    expect(posedModelBounds(root, 'equipped').box.max.x).toBe(5.5)
})

function tick(now = performance.now() + 100) {
    const callbacks = [...state.frames.values()]
    state.frames.clear()
    for (const callback of callbacks) callback(now)
}

it('replaces imported clips by name without growing the action list', () => {
    const original = clip('ui_stand')
    const replacement = clip('ui_stand', 2)
    const appended = clip('battle/attack1')
    const merged = mergeAnimationClips([original], [replacement, appended, { name: 'empty', duration: 1, tracks: [] }])

    expect(merged).toHaveLength(2)
    expect(merged[0]).toBe(replacement)
    expect(merged[1]).toBe(appended)
})

it('preserves authored order when appending new animations', () => {
    const first = clip('ui_stand')
    const second = clip('battle/attack1')
    const third = clip('battle/skill1')
    expect(mergeAnimationClips([first, second], [third]).map((item: { name: string }) => item.name))
        .toEqual(['ui_stand', 'battle/attack1', 'battle/skill1'])
})

it('uses real Three mixer weights for stand-to-action crossfade', async () => {
    const model = new Object3D()
    model.add(new Mesh(new BoxGeometry(1, 1, 1)))
    const stand = new AnimationClip('ui_stand', 1, [new NumberKeyframeTrack('.position[x]', [0, 1], [0, 0])])
    const action = new AnimationClip('battle/attack1', 1, [new NumberKeyframeTrack('.position[x]', [0, 1], [0, 1])])
    state.loadedScene = model
    state.animations = [stand, action]
    const canvas = { parentElement: {}, getBoundingClientRect: () => ({ width: 160, height: 160 }) }
    const stage = characterStage(canvas)
    await stage.show(new ArrayBuffer(0))
    tick(performance.now() + 50)
    stage.playAnimation(1)
    tick(performance.now() + 100)
    const mixer = state.mixers[0]
    const weight = name => mixer._actions.filter(item => item.getClip().name === name)
        .reduce((sum, item) => sum + item.getEffectiveWeight(), 0)
    expect(weight('ui_stand')).toBeGreaterThan(0)
    expect(weight('ui_stand')).toBeLessThan(1)
    expect(weight('battle/attack1')).toBeGreaterThan(0)
    tick(performance.now() + 400)
    expect(weight('ui_stand')).toBe(0)
    expect(weight('battle/attack1')).toBe(1)
    stage.rest()
    tick(performance.now() + 100)
    expect(weight('ui_stand')).toBeGreaterThan(0)
    tick(performance.now() + 400)
    expect(weight('battle/attack1')).toBe(0)
    expect(weight('ui_stand')).toBe(1)
    stage.stopAnimation()
    expect(mixer._actions.every(item => !item.isScheduled())).toBe(true)
    stage.dispose()
})

it('keeps the active canonical idle binding while importing a same-name clip', async () => {
    const model = new Object3D()
    model.add(new Mesh(new BoxGeometry(1, 1, 1)))
    const stand = new AnimationClip('ui_stand', 1, [new NumberKeyframeTrack('.position[x]', [0, 1], [0, 0])])
    state.loadedScene = model
    state.animations = [stand]
    const stage = characterStage({ parentElement: {}, getBoundingClientRect: () => ({ width: 160, height: 160 }) })
    await stage.show(new ArrayBuffer(0))
    const replacement = new AnimationClip('ui_stand', 2, [new NumberKeyframeTrack('.position[x]', [0, 2], [0, 0])])
    const appended = new AnimationClip('battle/attack1', 1, [new NumberKeyframeTrack('.position[x]', [0, 1], [0, 1])])
    state.loadedScene = new Object3D()
    state.animations = [replacement, appended]
    await stage.importAnimations(new ArrayBuffer(0))
    expect(stage.clipList().map(item => item.label)).toEqual(['ui_stand', 'battle/attack1'])
    expect(state.mixers[0]._actions.some(item => item.getClip() === stand)).toBe(true)
    stage.dispose()
})

it('supports pause, seek, frame stepping, speed, projection, wireframe and screenshot controls', async () => {
    const model = new Object3D()
    const mesh = new Mesh(new BoxGeometry(1, 1, 1))
    mesh.userData.studioAccessory = 'mask'
    model.add(mesh)
    const stand = new AnimationClip('ui_stand', 2, [new NumberKeyframeTrack('.position[x]', [0, 2], [0, 2])])
    state.loadedScene = model
    state.animations = [stand]
    const canvas = {
        parentElement: {},
        getBoundingClientRect: () => ({ width: 320, height: 240 }),
        toDataURL: () => 'data:image/png;base64,STUDIO_OK',
    }
    const snapshots: Array<ReturnType<ReturnType<typeof characterStage>['getPlaybackState']>> = []
    const stage = characterStage(canvas)
    const off = stage.onPlaybackState(snapshot => snapshots.push(snapshot))
    await stage.show(new ArrayBuffer(0))
    stage.playAnimation(0)
    stage.setPaused(true)
    expect(stage.getPlaybackState().paused).toBe(true)

    stage.seek(1.0)
    expect(stage.getPlaybackState().time).toBeCloseTo(1.0, 4)
    expect(stage.hasMask()).toBe(true)
    stage.setMaskVisible(false)
    expect(mesh.visible).toBe(false)
    expect(stage.getPlaybackState().time).toBeCloseTo(1.0, 4)
    stage.setMaskVisible(true)
    expect(mesh.visible).toBe(true)

    stage.stepFrame(3, 30)
    expect(stage.getPlaybackState().time).toBeCloseTo(1.1, 4)

    stage.setSpeed(0.5)
    expect(stage.getPlaybackState().speed).toBe(0.5)

    stage.setLoop(false)
    expect(stage.getPlaybackState().loop).toBe(false)

    stage.setProjection('orthographic')
    stage.setFov(45)
    stage.setCameraLocked(true)
    stage.setShowOrbitPoint(true)
    stage.setLightingOptions({ lightAngle: 30, brightness: 1.2, rimLight: false, shadows: false, stationaryLight: false })

    stage.setWireframe(true)
    expect((mesh.material as { wireframe?: boolean }).wireframe).toBe(true)
    stage.setWireframe(false)
    expect((mesh.material as { wireframe?: boolean }).wireframe).toBe(false)

    stage.setShadingOptions({ mode: 'pbr', outlines: false, vivid: false, faceSoftLight: false })
    stage.setShadingOptions({ mode: 'anime', outlines: true, vivid: true, faceSoftLight: true })
    expect(mesh.children.some(child => child.userData?.isStudioOutline)).toBe(true)

    expect(stage.captureScreenshot({ transparent: true })).toBe('data:image/png;base64,STUDIO_OK')
    expect(snapshots.length).toBeGreaterThan(2)

    off()
    stage.dispose()
})

it('exports the chosen mask state while retaining the face, skeleton and animation targets', () => {
    const data = { nodes: [{ mesh: 0, skin: 0 }, { mesh: 1, skin: 1, extras: { studioAccessory: 'mask' } }],
        animations: [{ channels: [{ target: { node: 1 } }] }] }
    const json = new TextEncoder().encode(JSON.stringify(data))
    const length = Math.ceil(json.length / 4) * 4
    const bytes = new Uint8Array(20 + length + 12)
    const view = new DataView(bytes.buffer)
    view.setUint32(12, length, true)
    bytes.fill(0x20, 20, 20 + length)
    bytes.set(json, 20)
    bytes.set([4, 0, 0, 0, 66, 73, 78, 0, 4, 3, 2, 1], 20 + length)
    const exported = withoutCharacterMask(bytes)
    const result = new DataView(exported.buffer)
    expect(result.getUint32(8, true)).toBe(exported.length)
    const end = 20 + result.getUint32(12, true)
    const doc = JSON.parse(new TextDecoder().decode(exported.subarray(20, end)))
    expect(doc.nodes[0]).toEqual(data.nodes[0])
    expect(doc.nodes[1].mesh).toBeUndefined()
    expect(doc.animations).toEqual(data.animations)
    expect(exported.slice(end)).toEqual(bytes.slice(20 + length))
})
