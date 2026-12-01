import {
    AnimationMixer, Box3, BufferGeometry, Color, Float32BufferAttribute, GridHelper, Group,
    LineBasicMaterial, LineSegments, LoadingManager, LoopOnce, LoopRepeat, Mesh, MeshBasicMaterial,
    FogExp2, NeutralToneMapping, OrthographicCamera, PerspectiveCamera, Plane, Points, PointsMaterial, Quaternion, Scene, SkeletonHelper,
    SphereGeometry, Spherical, SRGBColorSpace, TextureLoader, Vector3, WebGLRenderer,
} from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

import { characterLighting, DISPLAY_LIGHT_PROFILE } from './character-lighting.js';
import { characterPostprocessing } from './character-postprocessing.js';
import { characterTextureQuality } from './character-texture-quality.js';
import { characterShading, loadCelTextures, repairLegacyWinding } from './character-shading.js';

function disposeModel(root) {
    if (!root) return;
    const resources = new Set();
    root.traverse(node => {
        if (!node.isMesh) return;
        if (node.isSkinnedMesh) resources.add(node.skeleton);
        resources.add(node.geometry);
        for (const mat of [].concat(node.material)) {
            resources.add(mat);
            for (const value of Object.values(mat)) if (value?.isTexture) resources.add(value);
        }
    });
    for (const resource of resources) resource?.dispose?.();
}

// Combat clips can park spare equipment below the source level's floor.
// Keep the floor tied to the character while framing the equipment visible above it.
function isWeaponPart(mesh) {
    for (let node = mesh; node; node = node.parent) {
        if (node.userData?.studioWeapon || /^weapon/i.test(node.name)) return true;
    }
    return false;
}

function clipWeaponMaterials(root, plane) {
    const bodyMaterials = new Set();
    const weapons = [];
    root.traverse(node => {
        if (!node.isMesh) return;
        if (isWeaponPart(node)) weapons.push(node);
        else for (const material of [].concat(node.material)) bodyMaterials.add(material);
    });
    const copies = new Map();
    function clip(source) {
        let material = source;
        if (bodyMaterials.has(source)) {
            if (!copies.has(source)) copies.set(source, source.clone());
            material = copies.get(source);
        }
        material.clippingPlanes = [plane];
        material.clipShadows = true;
        return material;
    }
    for (const mesh of weapons) {
        // A skinned spare can re-enter the frame after its first bounding sphere
        // was computed in the parked pose. The joints change without moving its mesh node.
        if (mesh.isSkinnedMesh) mesh.frustumCulled = false;
        mesh.material = Array.isArray(mesh.material) ? mesh.material.map(clip) : clip(mesh.material);
    }
}

export function posedModelBounds(root, characterForm) {
    if (!characterForm) {
        const box = new Box3().setFromObject(root);
        return { box, feet: box.min.y };
    }
    const body = new Box3();
    const weapons = [];
    root.traverseVisible(mesh => {
        if (!mesh.isMesh || mesh.matrixWorld.getMaxScaleOnAxis() === 0) return;
        const owner = mesh.isSkinnedMesh ? mesh : mesh.geometry;
        if (!owner.boundingBox) owner.computeBoundingBox();
        const bounds = owner.boundingBox.clone().applyMatrix4(mesh.matrixWorld);
        if (isWeaponPart(mesh)) weapons.push(bounds);
        else body.union(bounds);
    });
    const box = body.clone();
    const ground = Math.min(0, body.min.y);
    for (const weapon of weapons) {
        if (weapon.max.y < ground && !body.isEmpty()) continue;
        if (!body.isEmpty()) weapon.min.y = Math.max(ground, weapon.min.y);
        box.union(weapon);
    }
    return { box, feet: body.isEmpty() ? box.min.y : body.min.y };
}

/** Merge by authored name so importing the same action replaces in place. */
export function mergeAnimationClips(existing, incoming) {
    const result = existing.slice();
    for (const clip of incoming ?? []) {
        if (!clip || !Number.isFinite(clip.duration) || clip.duration <= 0 || !clip.tracks?.length) continue;
        const index = clip.name ? result.findIndex(item => item.name === clip.name) : -1;
        if (index < 0) result.push(clip);
        else result[index] = clip;
    }
    return result;
}

function clipIndex(index) {
    const value = typeof index === 'number' ? index : Number(index);
    return Number.isInteger(value) && value >= 0 ? value : -1;
}

function createOrbitMarker() {
    const group = new Group();
    group.visible = false;
    const core = new Mesh(
        new SphereGeometry(0.032, 16, 12),
        new MeshBasicMaterial({ color: 0xc72c14, depthTest: false, transparent: true, opacity: 0.92 }),
    );
    const arm = 0.14;
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new Float32BufferAttribute([
        -arm, 0, 0, arm, 0, 0,
        0, -arm, 0, 0, arm, 0,
        0, 0, -arm, 0, 0, arm,
    ], 3));
    const cross = new LineSegments(
        geometry,
        new LineBasicMaterial({ color: 0x1444c4, depthTest: false, transparent: true, opacity: 0.85 }),
    );
    core.renderOrder = 999;
    cross.renderOrder = 999;
    group.add(core, cross);
    return {
        group,
        dispose() {
            core.geometry.dispose();
            core.material.dispose();
            cross.geometry.dispose();
            cross.material.dispose();
        },
    };
}

function createGrid(dark = false, dots = false) {
    if (dots) {
        const positions = [];
        for (let i = -64; i <= 64; i++) {
            for (let j = -64; j <= 64; j++) positions.push(i / 10, 0, j / 10);
        }
        const geometry = new BufferGeometry();
        geometry.setAttribute('position', new Float32BufferAttribute(positions, 3));
        const material = new PointsMaterial({ color: 0xecf3ff, size: 1.45, sizeAttenuation: false,
            transparent: true, opacity: 0.48, depthWrite: false });
        const grid = new Points(geometry, material);
        grid.dispose = () => { geometry.dispose(); material.dispose(); };
        return grid;
    }
    const major = new Color(dark ? '#4c5468' : '#a9a9ab');
    const minor = new Color(dark ? '#2d3342' : '#c9c7c4');
    return new GridHelper(12, 32, major, minor);
}

export function characterStage(canvas) {
    const renderer = new WebGLRenderer({ canvas, antialias: false, alpha: true, powerPreference: 'high-performance' });
    renderer.localClippingEnabled = true;
    renderer.outputColorSpace = SRGBColorSpace;
    renderer.toneMapping = NeutralToneMapping;
    renderer.toneMappingExposure = 1.0;
    let resolutionTier = 'standard';
    function applyPixelRatio(width, height) {
        const dpr = window.devicePixelRatio || 1;
        const [scale, cap] = { performance: [0.75, 1], standard: [1, 1.75],
            high: [1.35, 2.5], supersample: [2, 4] }[resolutionTier];
        const maximum = renderer.capabilities?.maxTextureSize ?? Infinity;
        const ratio = Math.min(dpr * scale, cap, maximum / Math.max(width, height));
        if (renderer.getPixelRatio?.() !== ratio) renderer.setPixelRatio(ratio);
    }

    const scene = new Scene();
    const perspectiveCamera = new PerspectiveCamera(28, 1, 0.01, 100);
    const orthoCamera = new OrthographicCamera(-1, 1, 1, -1, 0.01, 100);
    let projection = 'perspective';
    let activeCamera = perspectiveCamera;
    let baseFov = 28;
    let viewportWidth = 1;
    let viewportHeight = 1;

    const controls = new OrbitControls(activeCamera, canvas);
    controls.maxPolarAngle = Math.PI * 0.97;
    controls.enableDamping = true;
    controls.dampingFactor = 0.09;

    let gridDark = false;
    let gridDots = false;
    let gridVisible = true;
    let grid = createGrid(gridDark);
    scene.add(grid);

    const orbitMarker = createOrbitMarker();
    scene.add(orbitMarker.group);

    const lighting = characterLighting(renderer, scene);
    const post = characterPostprocessing(renderer);
    let antialias = 'fxaa';
    const maxAnisotropy = renderer.capabilities?.getMaxAnisotropy?.() ?? 1;
    let anisotropy = Math.min(4, maxAnisotropy);
    let textureSize = 1024;
    const applyTextureQuality = characterTextureQuality();
    let shadingMode;
    let bloomEnabled = true;
    let environment = null;
    let environmentLighting = {};
    let portraitLighting;
    let environmentRevision = 0;
    let lightProfile = DISPLAY_LIGHT_PROFILE;
    const shading = characterShading();
    lighting.setProfile(lightProfile);
    shading.setSceneLighting(lightProfile);
    syncShadingDirections();
    const manager = new LoadingManager();
    const loader = new GLTFLoader(manager);
    // Decode embedded images through <img>. ImageBitmapLoader fetches blob
    // URLs, which the launcher's offline connect-src policy deliberately blocks.
    loader.register(parser => {
        parser.textureLoader = new TextureLoader(manager);
        return { name: 'StudioEmbeddedImages' };
    });

    let model = null;
    let authoredRest = false;
    let radius = 1;
    let floorY = 0;
    const weaponFloor = new Plane(new Vector3(0, 1, 0));
    let weaponFloorY = 0;
    let revision = 0;
    let disposed = false;
    let batchingSettings = false;
    let mixer;
    let clips = [];
    let frame = 0;
    let cameraFrame = 0;
    let animationRequest = 0;
    let motionAnchor;
    let soundClock;
    let currentAction;
    let playbackToken = 0;
    let cameraLocked = false;
    let showOrbitPoint = false;
    let wireframeEnabled = false;
    let skeletonVisible = false;
    let skeletonHelper = null;
    const originalWireframes = new WeakMap();

    const transientClips = new Set();
    const transientCleanup = new Map();
    const restPosition = new Vector3();
    const modelOffset = new Vector3();
    let modelYaw = 0;
    const anchorStart = new Vector3();
    const anchorNow = new Vector3();
    const center = new Vector3();

    // Smooth camera tween state for preset view transitions.
    let cameraTween = null;

    // Transport / timeline state
    let playbackMode = 'idle'; // 'idle' | 'clip' | 'sequence'
    let activeClips = [];
    let activeSegment = 0;
    let activeTime = 0;
    let totalDuration = 0;
    let playbackPaused = false;
    let playbackSpeed = 1;
    let playbackLoop = true;
    let activeFinishCallback;
    let isInteracting = false;

    const playbackListeners = new Set();
    const cameraListeners = new Set();

    function getPlaybackSnapshot() {
        return {
            mode: playbackMode,
            playing: playbackMode !== 'idle' && !playbackPaused,
            paused: playbackPaused,
            time: Math.max(0, Math.min(totalDuration, activeTime)),
            duration: totalDuration,
            speed: playbackSpeed,
            loop: playbackLoop,
            isSequence: playbackMode === 'sequence',
            activeClipName: activeClips[activeSegment]?.name ?? activeClips[0]?.name ?? '',
        };
    }

    function notifyPlayback() {
        if (!playbackListeners.size) return;
        const snapshot = getPlaybackSnapshot();
        for (const listener of playbackListeners) listener(snapshot);
    }

    function syncShadingDirections() {
        shading.setKeyLightDirection(lighting.getKeyDirection());
        shading.setFillLightDirection(lighting.getFillDirection());
    }

    function applySceneLights() {
        lightProfile = environment ? environmentLighting : { ...DISPLAY_LIGHT_PROFILE, ...portraitLighting };
        lighting.setProfile(lightProfile);
        shading.setSceneLighting(lightProfile);
        syncShadingDirections();
    }

    function notifyCamera() {
        const offset = activeCamera.position.clone().sub(controls.target);
        const azimuth = Math.atan2(offset.x, offset.z);
        lighting.syncCameraAzimuth(azimuth);
        syncShadingDirections();
        orbitMarker.group.position.copy(controls.target);
        orbitMarker.group.scale.setScalar(Math.max(0.08, radius * 0.65));
        if (!cameraListeners.size) return;
        const q = activeCamera.quaternion.clone();
        for (const listener of cameraListeners) listener(q);
    }

    function syncOrthoFrustum() {
        const aspect = viewportHeight > 0 ? viewportWidth / viewportHeight : 1;
        const distance = Math.max(0.05, activeCamera.position.distanceTo(controls.target));
        const halfHeight = Math.tan((baseFov * Math.PI) / 360) * distance;
        const halfWidth = halfHeight * aspect;
        orthoCamera.left = -halfWidth;
        orthoCamera.right = halfWidth;
        orthoCamera.top = halfHeight;
        orthoCamera.bottom = -halfHeight;
        orthoCamera.near = Math.max(0.001, perspectiveCamera.near);
        orthoCamera.far = perspectiveCamera.far;
        orthoCamera.updateProjectionMatrix();
    }

    function render() {
        if (disposed || batchingSettings) return;
        notifyCamera();
        draw();
    }

    function draw() {
        lighting.syncFootContacts();
        if (!post) return renderer.render(scene, activeCamera);
        post.configure(lightProfile.bloomThreshold, lightProfile.bloomStrength);
        post.render(scene, activeCamera, antialias, bloomEnabled);
    }

    function filterTextures(root) {
        if (!root) return;
        const textures = new Set();
        root.traverse(node => {
            if (!node.isMesh) return;
            for (const material of [].concat(node.material)) {
                for (const [slot, value] of Object.entries(material)) {
                    if (value?.isTexture && slot !== 'envMap') textures.add(value);
                }
                for (const uniform of Object.values(material.uniforms ?? {})) {
                    if (uniform.value?.isTexture) textures.add(uniform.value);
                }
            }
        });
        for (const texture of textures) {
            // Palette coordinates are material parameters, not surface UVs.
            if (!texture.userData.studioRampLookup) applyTextureQuality(texture, textureSize, anisotropy);
        }
    }

    function alignEnvironment() {
        if (environment) {
            // The scene exporter places the actor spawn at zero. Keep hovering
            // poses above the actual floor and the shadow receiver just above it.
            environment.position.y = Math.min(0, floorY);
            lighting.setGroundHeight(environment.position.y + 0.003);
            grid.position.y = environment.position.y + 0.004;
            perspectiveCamera.far = Math.max(perspectiveCamera.far, 180);
            orthoCamera.far = perspectiveCamera.far;
            perspectiveCamera.updateProjectionMatrix();
            orthoCamera.updateProjectionMatrix();
        } else {
            grid.position.y = floorY;
            lighting.setGroundHeight(floorY - radius * 0.001);
        }
    }

    // Drive damping & camera tweens on demand without burning GPU when idle.
    let dampingTicks = 0;
    function scheduleCameraLoop(ticks = 24) {
        dampingTicks = Math.max(dampingTicks, ticks);
        if (cameraFrame || disposed) return;
        const step = now => {
            cameraFrame = 0;
            if (disposed) return;
            let keepGoing = false;
            if (cameraTween) {
                const progress = Math.min(1, (now - cameraTween.start) / cameraTween.duration);
                const ease = 1 - Math.pow(1 - progress, 3);
                activeCamera.position.lerpVectors(cameraTween.fromPos, cameraTween.toPos, ease);
                controls.target.lerpVectors(cameraTween.fromTarget, cameraTween.toTarget, ease);
                if (projection === 'orthographic') {
                    orthoCamera.zoom = cameraTween.fromZoom + (cameraTween.toZoom - cameraTween.fromZoom) * ease;
                    syncOrthoFrustum();
                }
                controls.update();
                if (progress < 1) keepGoing = true;
                else cameraTween = null;
            } else if (isInteracting || dampingTicks > 0) {
                if (dampingTicks > 0) dampingTicks--;
                controls.update();
                keepGoing = isInteracting || dampingTicks > 0;
            }
            if (!frame) render();
            if (keepGoing) cameraFrame = requestAnimationFrame(step);
        };
        cameraFrame = requestAnimationFrame(step);
    }

    controls.addEventListener('start', () => {
        cameraTween = null;
        isInteracting = true;
        scheduleCameraLoop(12);
    });
    controls.addEventListener('end', () => {
        isInteracting = false;
        scheduleCameraLoop(26);
    });
    controls.addEventListener('change', () => {
        if (projection === 'orthographic') syncOrthoFrustum();
        render();
    });

    function clipList() {
        return clips.map((clip, index) => ({ id: String(index), label: clip.name || '动作 ' + (index + 1) }));
    }

    function clipAt(index) {
        const value = clipIndex(index);
        return value >= 0 ? clips[value] : undefined;
    }

    function applyModelTransform() {
        if (!model) return;
        model.position.copy(restPosition).add(modelOffset);
        model.rotation.y = modelYaw;
        weaponFloor.constant = -(weaponFloorY + modelOffset.y);
    }

    function applyWireframeToModel() {
        if (!model) return;
        model.traverse(node => {
            if (!node.isMesh) return;
            for (const mat of [].concat(node.material)) {
                if (!mat || typeof mat !== 'object' || !('wireframe' in mat)) continue;
                if (!originalWireframes.has(mat)) originalWireframes.set(mat, Boolean(mat.wireframe));
                mat.wireframe = wireframeEnabled ? true : Boolean(originalWireframes.get(mat));
                mat.needsUpdate = true;
            }
        });
    }

    function refreshSkeletonHelper() {
        if (skeletonHelper) {
            scene.remove(skeletonHelper);
            skeletonHelper.dispose?.();
            skeletonHelper = null;
        }
        if (!model || !skeletonVisible) return;
        let hasSkinned = false;
        model.traverse(node => {
            if (node.isSkinnedMesh || node.isBone) hasSkinned = true;
        });
        if (!hasSkinned) return;
        skeletonHelper = new SkeletonHelper(model);
        scene.add(skeletonHelper);
    }

    function stopSoundClock() {
        soundClock?.stop();
        soundClock = undefined;
    }

    function stopAnimation() {
        playbackToken++;
        cancelAnimationFrame(frame);
        frame = 0;
        stopSoundClock();
        mixer?.stopAllAction();
        for (const timer of transientCleanup.values()) clearTimeout(timer);
        transientCleanup.clear();
        for (const clip of transientClips) mixer?.uncacheClip(clip);
        transientClips.clear();
        currentAction = undefined;
        playbackMode = 'idle';
        activeClips = [];
        activeSegment = 0;
        activeTime = 0;
        totalDuration = 0;
        playbackPaused = false;
        activeFinishCallback = undefined;
        applyModelTransform();
        motionAnchor = undefined;
        if (mixer) render();
        notifyPlayback();
    }

    function beginPlayback(clock) {
        playbackToken++;
        cancelAnimationFrame(frame);
        frame = 0;
        stopSoundClock();
        soundClock = clock;
        return currentAction?.isScheduled() ? currentAction : undefined;
    }

    function cleanTransient(clip, action, fade) {
        if (!transientClips.has(clip)) return;
        const previous = transientCleanup.get(clip);
        if (previous) clearTimeout(previous);
        const timer = setTimeout(() => {
            transientCleanup.delete(clip);
            if (action.isScheduled()) action.stop();
            mixer?.uncacheClip(clip);
            transientClips.delete(clip);
        }, Math.max(0, fade * 1000 + 20));
        transientCleanup.set(clip, timer);
    }

    function ensureMotionAnchor(clip) {
        if (!model || !clip.name.startsWith('battle/')) {
            // Keep the battle anchor while its root track fades out into
            // ui_stand/idle, so the model returns to its origin smoothly.
            return;
        }
        const rootTrack = clip.tracks.find(track => /^root(?:_\d+)?\.position$/i.test(track.name));
        const candidate = rootTrack && model.getObjectByName(rootTrack.name.split('.')[0]);
        if (!candidate) {
            return;
        }
        if (motionAnchor !== candidate) {
            motionAnchor = candidate;
            motionAnchor.getWorldPosition(anchorStart);
        }
    }

    function applyMotionAnchor() {
        if (!model) return;
        applyModelTransform();
        if (!motionAnchor) return;
        motionAnchor.getWorldPosition(anchorNow);
        model.position.x += anchorStart.x - anchorNow.x;
        model.position.z += anchorStart.z - anchorNow.z;
    }

    function startAction(clip, mode, from, initialTime = 0, allowFade = true) {
        mixer ??= new AnimationMixer(model);
        let actionClip = clip;
        if (from && from.getClip?.() === clip) {
            actionClip = clip.clone();
            transientClips.add(actionClip);
        }
        const action = mixer.clipAction(actionClip);
        action.reset();
        action.setLoop(mode === 'repeat' ? LoopRepeat : LoopOnce, mode === 'repeat' ? Infinity : 1);
        action.clampWhenFinished = mode !== 'repeat';
        action.setEffectiveTimeScale(1);
        // Keep the action's base weight at one. crossFadeFrom owns the
        // temporary fade-in curve; a zero base weight can leave an action
        // permanently ineffective after a mixer transition.
        action.setEffectiveWeight(1);
        if (initialTime > 0) action.time = Math.min(initialTime, actionClip.duration);
        ensureMotionAnchor(actionClip);
        action.play();
        if (allowFade && from && from !== action) {
            const fade = Math.min(0.18, Math.min(from.getClip().duration, actionClip.duration) * 0.25);
            if (fade > 0) {
                action.crossFadeFrom(from, fade, false);
                cleanTransient(from.getClip(), from, fade);
            }
        }
        currentAction = action;
        mixer.update(0);
        return action;
    }

    function runFrames(clock, step, initialElapsed = 0) {
        const token = playbackToken;
        const started = performance.now();
        let previousWall = 0;
        let accumulated = initialElapsed;
        const advance = now => {
            if (disposed || token !== playbackToken) return;
            const useAudioClock = clock && playbackSpeed === 1 && !playbackPaused;
            let delta = 0;
            if (useAudioClock) {
                const raw = Number(clock.elapsed());
                const wall = Number.isFinite(raw) ? Math.max(previousWall, raw) : previousWall;
                delta = wall - previousWall;
                previousWall = wall;
            } else {
                const wall = Math.max(previousWall, (now - started) / 1000);
                const wallDelta = wall - previousWall;
                previousWall = wall;
                delta = playbackPaused ? 0 : wallDelta * playbackSpeed;
            }
            if (mixer && delta > 0) mixer.update(delta);
            accumulated += delta;
            step(accumulated, delta);
            if (disposed || token !== playbackToken) return;
            applyMotionAnchor();
            if (isInteracting || dampingTicks > 0) {
                if (dampingTicks > 0) dampingTicks--;
                controls.update();
            }
            render();
            notifyPlayback();
            if (!playbackPaused) frame = requestAnimationFrame(advance);
            else frame = 0;
        };
        if (!playbackPaused) frame = requestAnimationFrame(advance);
    }

    function findRestClip(available = clips) {
        return available.find(clip => clip.name === 'ui_stand')
            ?? available.find(clip => clip.name === 'battle/stand')
            ?? available.find(clip => /(?:^|[/_ ])(?:idle|stand|rest)(?:$|[_ ])/i.test(clip.name));
    }

    function rest() {
        if (!model) return;
        const idle = authoredRest ? undefined : findRestClip();
        if (!idle) {
            stopAnimation();
            render();
            return;
        }
        const from = beginPlayback(undefined);
        playbackMode = 'idle';
        activeClips = [idle];
        activeSegment = 0;
        activeTime = 0;
        totalDuration = idle.duration;
        playbackPaused = false;
        activeFinishCallback = undefined;
        startAction(idle, 'repeat', from);
        runFrames(undefined, elapsed => {
            activeTime = totalDuration > 0 ? elapsed % totalDuration : 0;
        });
        notifyPlayback();
    }

    function replaceAnimations(incoming) {
        const activeName = currentAction?.getClip?.()?.name;
        const keepActiveCanonical = activeName && clips.some(clip => clip.name === activeName);
        const accepted = (incoming ?? []).filter(clip => !(keepActiveCanonical && clip.name === activeName));
        const names = new Set(accepted.map(clip => clip?.name).filter(Boolean));
        if (mixer) {
            for (const clip of clips) {
                if (!names.has(clip.name)) continue;
                const action = mixer.existingAction(clip, model);
                if (action?.isScheduled()) continue;
                mixer.uncacheClip(clip);
            }
        }
        clips = mergeAnimationClips(clips, accepted);
    }

    function startClipLoop(clip, clock, from, initialTime = 0, allowFade = true) {
        playbackMode = 'clip';
        activeClips = [clip];
        activeSegment = 0;
        totalDuration = clip.duration;
        activeTime = Math.max(0, Math.min(totalDuration, initialTime));
        playbackPaused = false;
        activeFinishCallback = undefined;
        startAction(clip, playbackLoop ? 'repeat' : 'once', from, activeTime, allowFade);
        runFrames(clock, elapsed => {
            if (totalDuration <= 0) {
                activeTime = 0;
                return;
            }
            if (playbackLoop) {
                activeTime = elapsed % totalDuration;
            } else if (elapsed >= totalDuration) {
                activeTime = totalDuration;
                playbackPaused = true;
                stopSoundClock();
                notifyPlayback();
            } else {
                activeTime = elapsed;
            }
        }, activeTime);
        notifyPlayback();
    }

    function locateSequenceSegment(selected, targetTime) {
        let elapsed = 0;
        for (let i = 0; i < selected.length; i++) {
            const dur = selected[i].duration;
            if (i === selected.length - 1 || targetTime < elapsed + dur) {
                return { segment: i, localTime: Math.max(0, Math.min(dur, targetTime - elapsed)), boundary: elapsed + dur };
            }
            elapsed += dur;
        }
        return { segment: 0, localTime: 0, boundary: selected[0]?.duration ?? 0 };
    }

    function startSequenceRun(selected, clock, from, onFinish, initialTime = 0, allowFade = true) {
        playbackMode = 'sequence';
        activeClips = selected;
        totalDuration = selected.reduce((sum, clip) => sum + clip.duration, 0);
        activeTime = Math.max(0, Math.min(totalDuration, initialTime));
        playbackPaused = false;
        activeFinishCallback = onFinish;
        const pos = locateSequenceSegment(selected, activeTime);
        activeSegment = pos.segment;
        let boundary = pos.boundary;
        let current = startAction(selected[activeSegment], 'once', from, pos.localTime, allowFade);
        runFrames(clock, elapsed => {
            let timeline = elapsed;
            if (playbackLoop && totalDuration > 0 && timeline >= totalDuration) {
                const wrapped = timeline % totalDuration;
                const restartPos = locateSequenceSegment(selected, wrapped);
                const prev = current;
                activeSegment = restartPos.segment;
                boundary = Math.floor(timeline / totalDuration) * totalDuration + restartPos.boundary;
                current = startAction(selected[activeSegment], 'once', prev, restartPos.localTime, true);
                activeTime = wrapped;
                return;
            }
            while (activeSegment + 1 < selected.length && timeline >= boundary) {
                const prev = current;
                activeSegment++;
                const next = selected[activeSegment];
                current = startAction(next, 'once', prev, Math.min(next.duration, Math.max(0, timeline - boundary)), true);
                boundary += next.duration;
            }
            activeTime = Math.min(totalDuration, timeline);
            if (!playbackLoop && timeline >= totalDuration) {
                const cb = activeFinishCallback;
                rest();
                cb?.();
            }
        }, activeTime);
        notifyPlayback();
    }

    /** @param {number} index @param {{ elapsed(): number, stop(): void }} [clock] */
    function playAnimation(index, clock) {
        if (!model) return;
        const clip = clipAt(index);
        if (!clip) return;
        playbackLoop = true;
        const useClock = playbackSpeed === 1 ? clock : undefined;
        if (!useClock) clock?.stop();
        const from = beginPlayback(useClock);
        startClipLoop(clip, useClock, from, 0, true);
    }

    function playSequence(indices, clock, onFinish) {
        if (!model) return;
        const selected = (Array.isArray(indices) ? indices : []).map(clipAt).filter(Boolean);
        if (!selected.length) {
            clock?.stop();
            rest();
            onFinish?.();
            return;
        }
        playbackLoop = false;
        const useClock = playbackSpeed === 1 ? clock : undefined;
        if (!useClock) clock?.stop();
        const from = beginPlayback(useClock);
        startSequenceRun(selected, useClock, from, onFinish, 0, true);
    }

    function applyPoseAtTime(targetTime) {
        if (!model || !activeClips.length || totalDuration <= 0) return;
        const clamped = Math.max(0, Math.min(totalDuration, targetTime));
        activeTime = clamped;
        stopSoundClock();
        mixer?.stopAllAction();
        for (const timer of transientCleanup.values()) clearTimeout(timer);
        transientCleanup.clear();
        for (const clip of transientClips) mixer?.uncacheClip(clip);
        transientClips.clear();

        if (playbackMode === 'sequence') {
            const pos = locateSequenceSegment(activeClips, clamped);
            activeSegment = pos.segment;
            startAction(activeClips[activeSegment], 'once', undefined, pos.localTime, false);
        } else {
            activeSegment = 0;
            startAction(activeClips[0], playbackLoop ? 'repeat' : 'once', undefined, clamped, false);
        }
        applyMotionAnchor();
        render();
        notifyPlayback();
    }

    function seek(targetTime) {
        if (!model || !activeClips.length || totalDuration <= 0) return;
        const clamped = Math.max(0, Math.min(totalDuration, targetTime));
        playbackToken++;
        cancelAnimationFrame(frame);
        frame = 0;
        if (playbackPaused) {
            applyPoseAtTime(clamped);
            return;
        }
        stopSoundClock();
        mixer?.stopAllAction();
        if (playbackMode === 'sequence') {
            startSequenceRun(activeClips, undefined, undefined, activeFinishCallback, clamped, false);
        } else if (playbackMode === 'clip') {
            startClipLoop(activeClips[0], undefined, undefined, clamped, false);
        } else {
            // Seeking while resting in idle stays in idle mode at the chosen pose.
            activeSegment = 0;
            activeTime = clamped;
            startAction(activeClips[0], 'repeat', undefined, clamped, false);
            runFrames(undefined, elapsed => {
                activeTime = totalDuration > 0 ? elapsed % totalDuration : 0;
            }, clamped);
            notifyPlayback();
        }
    }

    function setPaused(paused) {
        if (!model || !activeClips.length) return;
        const next = Boolean(paused);
        if (next === playbackPaused) return;
        if (next) {
            playbackPaused = true;
            playbackToken++;
            cancelAnimationFrame(frame);
            frame = 0;
            stopSoundClock();
            render();
            notifyPlayback();
        } else {
            const resumeTime = !playbackLoop && activeTime >= totalDuration - 1e-4 ? 0 : activeTime;
            playbackPaused = false;
            seek(resumeTime);
        }
    }

    function togglePause() {
        setPaused(!playbackPaused);
    }

    function stepFrame(deltaFrames, fps = 30) {
        if (!model || !activeClips.length || totalDuration <= 0) return;
        if (!playbackPaused) setPaused(true);
        const step = deltaFrames / fps;
        let next = activeTime + step;
        if (playbackLoop) {
            next = ((next % totalDuration) + totalDuration) % totalDuration;
        } else {
            next = Math.max(0, Math.min(totalDuration, next));
        }
        applyPoseAtTime(next);
    }

    function setSpeed(nextSpeed) {
        if (!Number.isFinite(nextSpeed)) return;
        playbackSpeed = Math.max(0.1, Math.min(4, nextSpeed));
        if (playbackSpeed !== 1) stopSoundClock();
        notifyPlayback();
    }

    function setLoop(loop) {
        playbackLoop = Boolean(loop);
        if (currentAction && playbackMode !== 'sequence') {
            currentAction.setLoop(playbackLoop ? LoopRepeat : LoopOnce, playbackLoop ? Infinity : 1);
            currentAction.clampWhenFinished = !playbackLoop;
        }
        notifyPlayback();
    }

    function restartPlayback() {
        if (!model || !activeClips.length) return;
        playbackPaused = false;
        seek(0);
    }

    function defaultCameraDistance() {
        const halfFov = (baseFov * Math.PI) / 360;
        const aspect = viewportHeight > 0 ? viewportWidth / viewportHeight : 1;
        // Leave space for the bottom transport when fitting a full-height character
        // in a smaller viewer window. Manual orbit and zoom keep their full range.
        const margin = Math.max(1.18, 1 / (1 - Math.min(0.33, 216 / Math.max(1, viewportHeight))));
        return (radius * margin) / Math.sin(Math.atan(Math.tan(halfFov) * Math.min(aspect, 1)));
    }

    function reset(animated = false) {
        cameraTween = null;
        modelOffset.set(0, 0, 0);
        modelYaw = 0;
        applyMotionAnchor();

        const distance = defaultCameraDistance();
        const targetPos = center.clone();
        targetPos.z += distance;
        controls.minDistance = radius * 0.13;
        controls.maxDistance = distance * 5;
        perspectiveCamera.near = radius * 0.01;
        perspectiveCamera.far = controls.maxDistance + radius * 10;
        perspectiveCamera.fov = baseFov;
        perspectiveCamera.updateProjectionMatrix();

        if (animated && !disposed) {
            cameraTween = {
                start: performance.now(),
                duration: 240,
                fromPos: activeCamera.position.clone(),
                toPos: targetPos,
                fromTarget: controls.target.clone(),
                toTarget: center.clone(),
                fromZoom: orthoCamera.zoom,
                toZoom: 1,
            };
            scheduleCameraLoop(24);
            return;
        }
        controls.target.copy(center);
        activeCamera.position.copy(targetPos);
        orthoCamera.zoom = 1;
        if (projection === 'orthographic') syncOrthoFrustum();
        controls.update();
        render();
    }

    function setView(direction, animated = true) {
        if (!model) return;
        const distance = Math.max(
            controls.minDistance || radius * 0.3,
            activeCamera.position.distanceTo(controls.target) || defaultCameraDistance(),
        );
        const dir = new Vector3();
        switch (direction) {
            case 'front': dir.set(0, 0, 1); break;
            case 'back': dir.set(0, 0, -1); break;
            case 'right': dir.set(1, 0, 0); break;
            case 'left': dir.set(-1, 0, 0); break;
            case 'top': dir.set(0, 1, 0.001).normalize(); break;
            case 'bottom': dir.set(0, -1, 0.001).normalize(); break;
            default: return;
        }
        const target = cameraLocked ? center.clone() : controls.target.clone();
        const toPos = target.clone().addScaledVector(dir, distance);
        if (!animated) {
            cameraTween = null;
            controls.target.copy(target);
            activeCamera.position.copy(toPos);
            if (projection === 'orthographic') syncOrthoFrustum();
            controls.update();
            render();
            return;
        }
        cameraTween = {
            start: performance.now(),
            duration: 220,
            fromPos: activeCamera.position.clone(),
            toPos,
            fromTarget: controls.target.clone(),
            toTarget: target,
            fromZoom: orthoCamera.zoom,
            toZoom: orthoCamera.zoom,
        };
        scheduleCameraLoop(24);
    }

    function setFov(nextFov) {
        if (!Number.isFinite(nextFov)) return;
        baseFov = Math.max(15, Math.min(75, nextFov));
        perspectiveCamera.fov = baseFov;
        perspectiveCamera.updateProjectionMatrix();
        if (projection === 'orthographic') syncOrthoFrustum();
        render();
    }

    function setProjection(mode) {
        const next = mode === 'orthographic' ? 'orthographic' : 'perspective';
        if (next === projection) return;
        const prevCamera = activeCamera;
        projection = next;
        activeCamera = next === 'orthographic' ? orthoCamera : perspectiveCamera;
        activeCamera.position.copy(prevCamera.position);
        activeCamera.quaternion.copy(prevCamera.quaternion);
        if (next === 'orthographic') {
            orthoCamera.zoom = 1;
            syncOrthoFrustum();
        } else {
            perspectiveCamera.fov = baseFov;
            perspectiveCamera.aspect = viewportHeight > 0 ? viewportWidth / viewportHeight : 1;
            perspectiveCamera.updateProjectionMatrix();
        }
        controls.object = activeCamera;
        controls.update();
        render();
    }

    function setCameraLocked(locked) {
        cameraLocked = Boolean(locked);
        controls.enablePan = !cameraLocked;
        if (cameraLocked && model) {
            const offset = activeCamera.position.clone().sub(controls.target);
            controls.target.copy(center);
            activeCamera.position.copy(center).add(offset);
            controls.update();
            render();
        }
    }

    function setShowOrbitPoint(visible) {
        showOrbitPoint = Boolean(visible);
        orbitMarker.group.visible = showOrbitPoint;
        render();
    }

    function orbitBy(deltaAzimuth, deltaPolar) {
        cameraTween = null;
        const offset = activeCamera.position.clone().sub(controls.target);
        const spherical = new Spherical().setFromVector3(offset);
        spherical.theta += deltaAzimuth;
        spherical.phi = Math.max(0.05, Math.min(Math.PI * 0.96, spherical.phi + deltaPolar));
        offset.setFromSpherical(spherical);
        activeCamera.position.copy(controls.target).add(offset);
        controls.update();
        render();
    }

    function panBy(rightFactor, upFactor) {
        if (cameraLocked) return;
        cameraTween = null;
        const distance = Math.max(0.2, activeCamera.position.distanceTo(controls.target));
        const scale = distance * 0.08;
        const right = new Vector3().setFromMatrixColumn(activeCamera.matrix, 0);
        const up = new Vector3().setFromMatrixColumn(activeCamera.matrix, 1);
        const shift = new Vector3()
            .addScaledVector(right, rightFactor * scale)
            .addScaledVector(up, upFactor * scale);
        controls.target.add(shift);
        activeCamera.position.add(shift);
        controls.update();
        render();
    }

    function zoomBy(multiplier) {
        cameraTween = null;
        if (projection === 'orthographic') {
            orthoCamera.zoom = Math.max(0.2, Math.min(8, orthoCamera.zoom / multiplier));
            syncOrthoFrustum();
        } else {
            const offset = activeCamera.position.clone().sub(controls.target);
            const nextLen = Math.max(
                controls.minDistance || radius * 0.13,
                Math.min(controls.maxDistance || radius * 15, offset.length() * multiplier),
            );
            offset.setLength(nextLen);
            activeCamera.position.copy(controls.target).add(offset);
        }
        controls.update();
        render();
    }

    function moveModel(dx, dy, dz) {
        if (!model) return;
        const step = radius * 0.09;
        modelOffset.x += dx * step;
        modelOffset.y += dy * step;
        modelOffset.z += dz * step;
        applyMotionAnchor();
        render();
    }

    function turnModel(deltaYaw) {
        if (!model) return;
        modelYaw += deltaYaw;
        applyMotionAnchor();
        render();
    }

    function setGridVisible(visible) {
        gridVisible = Boolean(visible);
        grid.visible = gridVisible;
        render();
    }

    function setGridTheme(dark, dots = false) {
        const next = Boolean(dark);
        if (next === gridDark && dots === gridDots) return;
        gridDark = next;
        gridDots = dots;
        const old = grid;
        grid = createGrid(gridDark, dots);
        grid.visible = gridVisible;
        grid.scale.copy(old.scale);
        grid.position.copy(old.position);
        scene.remove(old);
        old.dispose?.();
        scene.add(grid);
        render();
    }

    function setWireframe(enabled) {
        wireframeEnabled = Boolean(enabled);
        applyWireframeToModel();
        shading.setOptions({ wireframe: wireframeEnabled });
        render();
    }

    function setSkeletonVisible(visible) {
        skeletonVisible = Boolean(visible);
        refreshSkeletonHelper();
        render();
    }

    function setResolutionTier(tier) {
        if (tier === resolutionTier || !['performance', 'standard', 'high', 'supersample'].includes(tier)) return;
        resolutionTier = tier;
        resize();
    }

    function setLightingOptions(options = {}) {
        if (options.lightAngle !== undefined) lighting.setLightAngle(options.lightAngle);
        if (options.brightness !== undefined) lighting.setBrightness(options.brightness);
        if (options.rimLight !== undefined) lighting.setRimLight(options.rimLight);
        if (options.shadows !== undefined) lighting.setShadows(options.shadows);
        if (options.stationaryLight !== undefined) lighting.setStationaryLight(options.stationaryLight);
        syncShadingDirections();
        shading.setOptions({
            brightness: options.brightness,
            rimLight: options.rimLight,
        });
        render();
    }

    function setShadingOptions(options = {}) {
        shading.setOptions(options);
        if (options.mode && options.mode !== shadingMode) {
            shadingMode = options.mode;
            filterTextures(model);
        }
        render();
    }

    /** @param {{ transparent?: boolean, backgroundColor?: string, backgroundStops?: [number, string][] }} options */
    function captureScreenshot({ transparent = false, backgroundColor = '#eae8e2', backgroundStops = [] } = {}) {
        const prevOrbitVisible = orbitMarker.group.visible;
        const prevGridVisible = grid.visible;
        orbitMarker.group.visible = false;
        const hiddenLayers = [];
        if (transparent) {
            grid.visible = false;
            lighting.setGroundVisibleForCapture(false);
            // Keep the map lights in the scene so the cutout matches the preview.
            environment?.traverse(node => {
                if (!node.isMesh) return;
                hiddenLayers.push([node, node.layers.mask]);
                node.layers.disableAll();
            });
        }
        try {
            if (!transparent && !backgroundStops.length) renderer.setClearColor?.(new Color(backgroundColor), 1);
            else renderer.setClearColor?.(0x000000, 0);
            draw();
            let output = canvas;
            if (!transparent && backgroundStops.length) {
                const image = document.createElement('canvas');
                image.width = canvas.width;
                image.height = canvas.height;
                const context = image.getContext('2d');
                if (context) {
                    const gradient = context.createLinearGradient(0, 0, 0, image.height);
                    for (const [stop, color] of backgroundStops) gradient.addColorStop(stop, color);
                    context.fillStyle = gradient;
                    context.fillRect(0, 0, image.width, image.height);
                    context.drawImage(canvas, 0, 0);
                    output = image;
                }
            }
            return typeof output.toDataURL === 'function' ? output.toDataURL('image/png') : '';
        } finally {
            renderer.setClearColor?.(0x000000, 0);
            orbitMarker.group.visible = prevOrbitVisible;
            grid.visible = prevGridVisible;
            for (const [node, mask] of hiddenLayers) node.layers.mask = mask;
            if (transparent) lighting.setGroundVisibleForCapture(true);
            render();
        }
    }

    function resize() {
        const { width, height } = canvas.getBoundingClientRect();
        if (!width || !height) return;
        viewportWidth = width;
        viewportHeight = height;
        applyPixelRatio(width, height);
        renderer.setSize(width, height, false);
        perspectiveCamera.aspect = width / height;
        perspectiveCamera.updateProjectionMatrix();
        if (projection === 'orthographic') syncOrthoFrustum();
        render();
    }
    const observer = new ResizeObserver(resize);
    observer.observe(canvas.parentElement);
    resize();

    function clear() {
        revision++;
        animationRequest++;
        stopAnimation();
        lighting.clearFootContacts();
        shading.clear();
        if (skeletonHelper) {
            scene.remove(skeletonHelper);
            skeletonHelper.dispose?.();
            skeletonHelper = null;
        }
        if (mixer && model) mixer.uncacheRoot(model);
        mixer = undefined;
        clips = [];
        if (model) {
            scene.remove(model);
            disposeModel(model);
            model = null;
        }
        restPosition.set(0, 0, 0);
        modelOffset.set(0, 0, 0);
        modelYaw = 0;
        render();
    }

    return {
        clear,
        reset,
        rest,
        clipList,
        playAnimation,
        playSequence,
        stopAnimation,
        seek,
        setPaused,
        togglePause,
        stepFrame,
        setSpeed,
        setLoop,
        restartPlayback,
        getPlaybackState: getPlaybackSnapshot,
        onPlaybackState(listener) {
            playbackListeners.add(listener);
            listener(getPlaybackSnapshot());
            return () => playbackListeners.delete(listener);
        },
        onCameraChange(listener) {
            cameraListeners.add(listener);
            listener(activeCamera.quaternion.clone());
            return () => cameraListeners.delete(listener);
        },
        setView,
        setFov,
        setProjection,
        setCameraLocked,
        setShowOrbitPoint,
        qualityCaps: { samples: post?.samples ?? [], maxAnisotropy, hdr: post?.hdr ?? false },
        batchSettings(update) {
            batchingSettings = true;
            try {
                update();
            } finally {
                batchingSettings = false;
                render();
            }
        },
        setQuality(aa, shadowSize, filterLevel, size = 1024) {
            antialias = aa;
            lighting.setShadowSize(shadowSize);
            const level = Math.min(maxAnisotropy, filterLevel);
            if (anisotropy !== level || textureSize !== size) {
                anisotropy = level;
                textureSize = size;
                filterTextures(model);
                filterTextures(environment);
            }
            render();
        },
        setBloom(enabled) {
            bloomEnabled = Boolean(enabled);
            render();
        },
        async setEnvironment(bytes, isCurrent = () => true) {
            const request = ++environmentRevision;
            const gltf = bytes ? await loader.parseAsync(bytes, '') : null;
            if (disposed || request !== environmentRevision || !isCurrent()) {
                disposeModel(gltf?.scene);
                return;
            }
            if (environment) { scene.remove(environment); disposeModel(environment); }
            environment = gltf?.scene ?? null;
            environmentLighting = gltf?.asset?.extras?.sceneLighting ?? {};
            applySceneLights();
            scene.fog = lightProfile.fogColor && lightProfile.fogDensity > 0
                ? new FogExp2(new Color().fromArray(lightProfile.fogColor), lightProfile.fogDensity) : null;
            if (environment) {
                filterTextures(environment);
                environment.traverse(node => { if (node.isMesh) node.receiveShadow = true; });
                scene.add(environment);
            }
            alignEnvironment();
            render();
        },
        hasAuthoredRest: () => authoredRest,
        hasMask() {
            let found = false;
            model?.traverse(node => { if (node.userData.studioAccessory === 'mask') found = true; });
            return found;
        },
        setMaskVisible(visible) {
            model?.traverse(node => {
                if (node.userData.studioAccessory === 'mask') node.visible = visible;
            });
            render();
        },
        orbitBy,
        panBy,
        zoomBy,
        moveModel,
        turnModel,
        setGridVisible,
        setGridTheme,
        setWireframe,
        setSkeletonVisible,
        setResolutionTier,
        setLightingOptions,
        setShadingOptions,
        captureScreenshot,
        clipAudio(index) {
            const clip = clipAt(index);
            const events = clip?.userData?.audioEvents;
            return { duration: clip?.duration ?? 0, events: Array.isArray(events) ? events.slice() : [] };
        },
        async importAnimations(bytes) {
            if (disposed) return clipList();
            if (!model) throw new Error('请先载入角色模型。');
            const request = ++animationRequest;
            const modelAtRequest = model;
            const source = bytes instanceof ArrayBuffer
                ? bytes
                : bytes?.buffer?.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
            const { scene: loaded, animations } = await loader.parseAsync(source, '');
            if (disposed || request !== animationRequest || model !== modelAtRequest) {
                disposeModel(loaded);
                return clipList();
            }
            const incoming = (animations ?? []).filter(clip => clip.duration > 0 && clip.tracks.length);
            disposeModel(loaded);
            if (!incoming.length) return clipList();
            replaceAnimations(incoming);
            return clipList();
        },
        async show(bytes, preserveView = false) {
            const request = ++revision;
            const gltf = await loader.parseAsync(bytes, '');
            const { scene: loaded, animations } = gltf;
            repairLegacyWinding(gltf);
            const textures = await loadCelTextures(gltf);
            if (disposed || request !== revision) {
                disposeModel(loaded);
                for (const texture of textures.values()) texture.dispose();
                return;
            }
            // Frame the posed skeleton. Some costumes shift height substantially from bind pose.
            const idle = findRestClip(animations);
            const posing = idle && new AnimationMixer(loaded);
            if (posing) {
                posing.clipAction(idle).play();
                posing.update(0);
            }
            loaded.updateMatrixWorld(true);
            const { box, feet } = posedModelBounds(loaded, gltf.asset?.extras?.characterForm);
            if (posing) {
                posing.stopAllAction();
                posing.uncacheRoot(loaded);
            }
            if (box.isEmpty()) {
                disposeModel(loaded);
                for (const texture of textures.values()) texture.dispose();
                throw new Error('模型中没有可见的网格。');
            }
            clear();
            model = loaded;
            portraitLighting = gltf.asset?.extras?.portraitLighting;
            applySceneLights();
            weaponFloorY = Math.min(0, feet);
            weaponFloor.constant = -weaponFloorY;
            if (gltf.asset?.extras?.characterForm) clipWeaponMaterials(model, weaponFloor);
            authoredRest = Boolean(gltf.asset?.extras?.restPose);
            mixer = posing || undefined;
            restPosition.copy(model.position);
            clips = mergeAnimationClips([], animations);
            scene.add(model);
            filterTextures(model);
            applyWireframeToModel();
            refreshSkeletonHelper();

            const oldCenter = center.clone();
            const oldRadius = radius;
            const offset = activeCamera.position.clone().sub(controls.target);
            const pan = controls.target.clone().sub(oldCenter);
            box.getCenter(center);
            const size = box.getSize(new Vector3());
            radius = Math.max(size.x, size.y, size.z) / 2 || 1;
            floorY = feet - radius * 0.015;
            grid.scale.setScalar(radius);
            grid.position.set(center.x, floorY, center.z);
            lighting.fit(model, center, radius, grid.position.y);
            shading.attach(model, textures);
            filterTextures(model);
            syncShadingDirections();
            reset(false);
            alignEnvironment();
            if (preserveView) {
                const scale = radius / oldRadius;
                controls.target.copy(center).addScaledVector(pan, scale);
                activeCamera.position.copy(controls.target).addScaledVector(offset, scale);
                if (projection === 'orthographic') syncOrthoFrustum();
                controls.update();
                render();
            }
            rest();
            return clipList();
        },
        dispose() {
            disposed = true;
            environmentRevision++;
            if (environment) { scene.remove(environment); disposeModel(environment); }
            post?.dispose();
            cancelAnimationFrame(frame);
            cancelAnimationFrame(cameraFrame);
            observer.disconnect();
            controls.dispose();
            clear();
            shading.dispose();
            lighting.dispose();
            orbitMarker.dispose();
            grid.dispose();
            playbackListeners.clear();
            cameraListeners.clear();
            renderer.dispose();
            renderer.forceContextLoss();
        },
    };
}
