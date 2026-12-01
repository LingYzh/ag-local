import {
    DirectionalLight, HemisphereLight, Mesh, PCFShadowMap, PlaneGeometry,
    ShaderMaterial, ShadowMaterial, Vector3,
} from 'three';

const DEFAULT_ANGLE_DEG = -32;
const BASE_SKY_INTENSITY = 1.65;
const BASE_KEY_INTENSITY = 1.38;
const BASE_FILL_INTENSITY = 0.52;
const BASE_RIM_INTENSITY = 0.78;
const FOOT_CONTACT_OPACITY = 0.13;
const FOOT_CONTACT_FADE_START = 0.75;
const FOOT_CONTACT_FADE_END = 3.5;
const FOOT_CONTACT_VERTEX_SHADER = `
varying vec2 vUv;
void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
}`;
const FOOT_CONTACT_FRAGMENT_SHADER = `
uniform vec3 uColor;
uniform float uOpacity;
varying vec2 vUv;
void main() {
    vec2 p = vUv * 2. - 1.;
    float radius = dot(p, p);
    float alpha = 1. - smoothstep(0.08, 1.0, radius);
    alpha *= alpha * uOpacity;
    if (alpha < 0.001) discard;
    gl_FragColor = vec4(uColor, alpha);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}`;
const FOOT_PATTERNS = {
    left: [/(?:left|l)(?:foot|ankle)\d*$/, /(?:foot|ankle)(?:left|l)\d*$/],
    right: [/(?:right|r)(?:foot|ankle)\d*$/, /(?:foot|ankle)(?:right|r)\d*$/],
};
const TOE_PATTERNS = {
    left: [/(?:left|l)toe\d*$/, /toe\d*(?:left|l)$/],
    right: [/(?:right|r)toe\d*$/, /toe\d*(?:right|r)$/],
};

function normalizedBoneName(name) {
    return String(name ?? '').toLowerCase().replace(/[^a-z0-9]/g, '');
}

function boneSide(name, patterns) {
    const normalized = normalizedBoneName(name);
    for (const side of ['left', 'right']) {
        if (patterns[side].some(pattern => pattern.test(normalized))) return side;
    }
    return null;
}

function isWeaponRig(node, model) {
    for (let owner = node; owner && owner !== model.parent; owner = owner.parent) {
        if (owner.userData?.studioWeapon || /^weapon/i.test(owner.name ?? '')) return true;
    }
    return false;
}

function isVisibleInHierarchy(node, model) {
    for (let owner = node; owner && owner !== model.parent; owner = owner.parent) {
        if (owner.visible === false) return false;
    }
    return true;
}

function isDescendant(node, ancestor) {
    for (let owner = node; owner; owner = owner.parent) {
        if (owner === ancestor) return true;
    }
    return false;
}

export const DISPLAY_LIGHT_PROFILE = {
    studioPortrait: true,
    keyColor: [1, 0.984, 0.961],
    ambientColor: [1, 0.968, 0.946],
    // X100 CharacterSceneEnvironment, for earlier model caches and local GLBs.
    displayEnvironment: {
        sky: [0.302, 0.302, 0.302], equator: [0.75, 0.75, 0.75], ground: [0.20, 0.20, 0.20],
    },
};

/** Lights and ground share the character's scale, including alternate costumes. */
export function characterLighting(renderer, scene) {
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = PCFShadowMap;
    const sky = new HemisphereLight(0xfffdf9, 0xd9d7e6, BASE_SKY_INTENSITY);
    const key = new DirectionalLight(0xfff5ea, BASE_KEY_INTENSITY);
    key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024);
    // Filter across adjacent shadow texels for antialiasing; wider filtering
    // smears small cast silhouettes such as a cuff against a wrist.
    key.shadow.radius = 1.35;
    const fill = new DirectionalLight(0xd4e2ff, BASE_FILL_INTENSITY);
    const rim = new DirectionalLight(0xedf4ff, BASE_RIM_INTENSITY);
    const ground = new Mesh(
        new PlaneGeometry(1, 1),
        new ShadowMaterial({ color: 0x302e3e, opacity: 0.16, depthWrite: false }),
    );
    ground.rotation.x = -Math.PI / 2;
    ground.receiveShadow = true;
    scene.add(sky, key, key.target, fill, fill.target, rim, rim.target, ground);
    // Contact shadows are tiny, camera-facing floor decals. They complement
    // the key's real shadow map without adding a full-screen AO pass.
    const footContactGeometry = new PlaneGeometry(1, 1);
    const footContactColor = ground.material.color.clone().multiplyScalar(0.72);
    const footContacts = [];

    const anchorCenter = new Vector3();
    const keyDirection = new Vector3(-0.5, 0.75, 0.65).normalize();
    const fillDirection = new Vector3();
    let anchorRadius = 1;
    let angleOffset = 0;
    let brightness = 1;
    let rimEnabled = true;
    let shadowsEnabled = true;
    let stationaryLight = null;
    let cameraAzimuth = 0;
    let profile = {};
    let groundVisibleForCapture = true;
    const up = new Vector3(0, 1, 0);
    const footPosition = new Vector3();
    const toePosition = new Vector3();

    function updatePositions() {
        const fixedKey = stationaryLight ?? !profile.studioPortrait;
        const rotation = angleOffset * Math.PI / 180 + (fixedKey ? 0 : cameraAzimuth);
        const yaw = DEFAULT_ANGLE_DEG * Math.PI / 180 + rotation;
        const keyHorizontal = Math.hypot(2.4, 3.4) * anchorRadius;
        const fillYaw = profile.studioPortrait ? cameraAzimuth + Math.PI / 3 : yaw + 1.42;
        const fillHorizontal = Math.hypot(2.0, 1.4) * anchorRadius;
        const rimYaw = yaw + Math.PI * 0.92;
        const rimHorizontal = 3.2 * anchorRadius;

        key.target.position.copy(anchorCenter);
        key.position.set(
            anchorCenter.x + Math.sin(yaw) * keyHorizontal,
            anchorCenter.y + (profile.studioPortrait ? 2.7 : 3.6) * anchorRadius,
            anchorCenter.z + Math.cos(yaw) * keyHorizontal,
        );
        if (profile.keyDirection) {
            keyDirection.fromArray(profile.keyDirection).normalize()
                .applyAxisAngle(up, rotation);
            key.position.copy(anchorCenter).addScaledVector(keyDirection, 5.5 * anchorRadius);
        } else keyDirection.copy(key.position).sub(anchorCenter).normalize();

        fill.target.position.copy(anchorCenter);
        fill.position.set(
            anchorCenter.x + Math.sin(fillYaw) * fillHorizontal,
            anchorCenter.y + 1.1 * anchorRadius,
            anchorCenter.z + Math.cos(fillYaw) * fillHorizontal,
        );
        fillDirection.copy(fill.position).sub(anchorCenter).normalize();

        rim.target.position.copy(anchorCenter);
        rim.position.set(
            anchorCenter.x + Math.sin(rimYaw) * rimHorizontal,
            anchorCenter.y + 2.2 * anchorRadius,
            anchorCenter.z + Math.cos(rimYaw) * rimHorizontal,
        );
    }

    function updateIntensities() {
        const scale = Math.max(0.25, Math.min(2.2, brightness));
        sky.intensity = (profile.ambientIntensity ?? BASE_SKY_INTENSITY) * scale;
        const portraitContribution = profile.studioPortrait ? (profile.unityIntensity ?? 0) : 0;
        key.intensity = ((profile.keyIntensity ?? BASE_KEY_INTENSITY) + portraitContribution) * scale;
        fill.intensity = BASE_FILL_INTENSITY * scale;
        rim.intensity = rimEnabled ? BASE_RIM_INTENSITY * scale : 0;
        rim.visible = rimEnabled;
    }

    function clearFootContacts() {
        for (const contact of footContacts) {
            scene.remove(contact.mesh);
            contact.material.dispose();
        }
        footContacts.length = 0;
    }

    function addFootContact(foot, toe) {
        const material = new ShaderMaterial({
            vertexShader: FOOT_CONTACT_VERTEX_SHADER,
            fragmentShader: FOOT_CONTACT_FRAGMENT_SHADER,
            uniforms: {
                uColor: { value: footContactColor.clone() },
                uOpacity: { value: 0 },
            },
            transparent: true,
            depthTest: true,
            depthWrite: false,
        });
        const mesh = new Mesh(footContactGeometry, material);
        mesh.rotation.order = 'YXZ';
        mesh.rotation.x = -Math.PI / 2;
        mesh.renderOrder = 1;
        mesh.visible = false;
        scene.add(mesh);
        footContacts.push({ foot, toe, material, mesh });
    }

    function setupFootContacts(model) {
        clearFootContacts();
        if (!model) return;
        const skeletons = new Set();
        model.traverse(node => {
            if (node.isSkinnedMesh && node.skeleton && node.visible
                && isVisibleInHierarchy(node, model) && !isWeaponRig(node, model)) {
                skeletons.add(node.skeleton);
            }
        });
        if (!skeletons.size) return;
        const usedFeet = new Set();
        for (const skeleton of skeletons) {
            const feet = { left: null, right: null };
            const toes = { left: [], right: [] };
            for (const bone of skeleton.bones ?? []) {
                if (!bone?.isBone || isWeaponRig(bone, model)) continue;
                const footSide = boneSide(bone.name, FOOT_PATTERNS);
                const toeSide = boneSide(bone.name, TOE_PATTERNS);
                if (!footSide && !toeSide) continue;
                if (footSide) {
                    const current = feet[footSide];
                    const name = normalizedBoneName(bone.name);
                    if (!current || (name.includes('foot') && !normalizedBoneName(current.name).includes('foot'))) {
                        feet[footSide] = bone;
                    }
                } else {
                    toes[toeSide].push(bone);
                }
            }
            for (const side of ['left', 'right']) {
                const foot = feet[side];
                if (!foot || usedFeet.has(foot)) continue;
                const toe = toes[side].find(candidate => isDescendant(candidate, foot));
                // A contact is only trustworthy when both endpoints come
                // from the same animated foot chain. No rig guessing.
                if (!toe) continue;
                usedFeet.add(foot);
                addFootContact(foot, toe);
            }
        }
    }

    function syncFootContacts() {
        if (!shadowsEnabled || !groundVisibleForCapture) {
            for (const contact of footContacts) contact.mesh.visible = false;
            return;
        }
        const floor = ground.position.y;
        for (const contact of footContacts) {
            const { foot, toe, mesh, material } = contact;
            if (!foot.parent || !toe.parent) {
                mesh.visible = false;
                continue;
            }
            foot.getWorldPosition(footPosition);
            toe.getWorldPosition(toePosition);
            const dx = toePosition.x - footPosition.x;
            const dz = toePosition.z - footPosition.z;
            const distance = footPosition.distanceTo(toePosition);
            if (!Number.isFinite(distance) || distance < 0.0001) {
                mesh.visible = false;
                continue;
            }
            const fadeStart = distance * FOOT_CONTACT_FADE_START;
            const fadeEnd = distance * FOOT_CONTACT_FADE_END;
            const lift = Math.max(0, Math.min(footPosition.y, toePosition.y) - floor);
            const fade = 1 - Math.max(0, Math.min(1, (lift - fadeStart) / Math.max(fadeEnd - fadeStart, 0.0001)));
            const opacity = FOOT_CONTACT_OPACITY * fade;
            material.uniforms.uOpacity.value = opacity;
            mesh.visible = shadowsEnabled && groundVisibleForCapture && opacity > 0.001;
            if (!mesh.visible) continue;
            mesh.position.set(
                (footPosition.x + toePosition.x) * 0.5,
                floor + distance * 0.01,
                (footPosition.z + toePosition.z) * 0.5,
            );
            mesh.rotation.set(-Math.PI / 2, Math.atan2(dx, dz), 0);
            mesh.scale.set(distance * 0.70, distance * 1.55, 1);
        }
    }

    function updateShadows() {
        renderer.shadowMap.enabled = shadowsEnabled;
        key.castShadow = shadowsEnabled;
        ground.visible = shadowsEnabled && groundVisibleForCapture;
        for (const contact of footContacts) contact.mesh.visible = shadowsEnabled && groundVisibleForCapture
            && contact.material.uniforms.uOpacity.value > 0.001;
    }

    function fitShadowCamera() {
        const halfWidth = (profile.characterShadowWidth || anchorRadius * 4.8) / 2;
        const halfHeight = (profile.characterShadowHeight || anchorRadius * 4.8) / 2;
        Object.assign(key.shadow.camera, {
            left: -halfWidth, right: halfWidth, top: halfHeight, bottom: -halfHeight,
            near: anchorRadius * 0.1, far: anchorRadius * 12,
        });
        key.shadow.camera.updateProjectionMatrix();
    }

    updatePositions();
    updateIntensities();
    updateShadows();

    return {
        setShadowSize(size) {
            if (![512, 1024, 2048].includes(size) || key.shadow.mapSize.width === size) return;
            key.shadow.mapSize.set(size, size);
            key.shadow.map?.dispose();
            key.shadow.map = null;
            key.shadow.needsUpdate = true;
        },
        setGroundHeight(y) { ground.position.y = y; },
        setGroundVisibleForCapture(visible) {
            groundVisibleForCapture = Boolean(visible);
            updateShadows();
        },
        setProfile(next) {
            profile = next;
            if (profile.keyColor) key.color.fromArray(profile.keyColor);
            else key.color.setHex(0xfff5ea);
            if (profile.ambientColor) sky.color.fromArray(profile.ambientColor);
            else sky.color.setHex(0xfffdf9);
            sky.groundColor.setHex(profile.studioPortrait ? 0xe6d9d0 : 0xd9d7e6);
            fill.color.setHex(profile.studioPortrait ? 0xfff3ea : 0xd4e2ff);
            updatePositions();
            updateIntensities();
            fitShadowCamera();
        },
        fit(model, center, radius, floor) {
            anchorCenter.copy(center);
            anchorRadius = radius || 1;
            model.traverse(node => {
                if (node.isMesh && !node.userData?.isStudioOutline) {
                    const materials = [].concat(node.material ?? []).filter(Boolean);
                    // Studio glow cards are additive/transparent accents rather
                    // than solid occluders. Letting them enter the shadow map
                    // produces a hard rectangular shadow, especially in a
                    // transparent capture. Mixed material arrays still cast
                    // when they contain an opaque or sufficiently solid surface.
                    node.castShadow = materials.length > 0 && materials.some(material => (
                        !node.userData?.studioGlow && !material.userData?.studioGlow
                        && !(material.transparent && !material.alphaTest && (material.opacity ?? 1) < 0.5)
                    ));
                    node.receiveShadow = true;
                }
            });
            updatePositions();
            fitShadowCamera();
            key.shadow.bias = -0.00025;
            key.shadow.normalBias = anchorRadius * 0.009;
            ground.position.set(center.x, floor - anchorRadius * 0.001, center.z);
            ground.scale.setScalar(anchorRadius * 12);
            setupFootContacts(model);
        },
        syncFootContacts,
        clearFootContacts,
        getKeyDirection() {
            return keyDirection;
        },
        getFillDirection() {
            return fillDirection;
        },
        setLightAngle(degrees) {
            if (!Number.isFinite(degrees)) return;
            angleOffset = degrees;
            updatePositions();
        },
        setBrightness(value) {
            if (!Number.isFinite(value)) return;
            brightness = value;
            updateIntensities();
        },
        setRimLight(enabled) {
            rimEnabled = Boolean(enabled);
            updateIntensities();
        },
        setShadows(enabled) {
            shadowsEnabled = Boolean(enabled);
            updateShadows();
        },
        setStationaryLight(enabled) {
            stationaryLight = enabled;
            updatePositions();
        },
        syncCameraAzimuth(azimuth) {
            if (!Number.isFinite(azimuth) || azimuth === cameraAzimuth) return;
            cameraAzimuth = azimuth;
            if (profile.studioPortrait || stationaryLight === false) updatePositions();
        },
        dispose() {
            clearFootContacts();
            footContactGeometry.dispose();
            key.shadow.dispose();
            ground.geometry.dispose();
            ground.material.dispose();
        },
    };
}
