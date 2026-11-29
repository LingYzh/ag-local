import {
    DirectionalLight, HemisphereLight, Mesh, PCFShadowMap, PlaneGeometry, ShadowMaterial,
    Vector3,
} from 'three';

const DEFAULT_ANGLE_DEG = -32;
const BASE_SKY_INTENSITY = 1.65;
const BASE_KEY_INTENSITY = 1.38;
const BASE_FILL_INTENSITY = 0.52;
const BASE_RIM_INTENSITY = 0.78;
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
    const up = new Vector3(0, 1, 0);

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

    function updateShadows() {
        renderer.shadowMap.enabled = shadowsEnabled;
        key.castShadow = shadowsEnabled;
        ground.visible = shadowsEnabled;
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
                    node.castShadow = true;
                    node.receiveShadow = true;
                }
            });
            updatePositions();
            fitShadowCamera();
            key.shadow.bias = -0.00025;
            key.shadow.normalBias = anchorRadius * 0.009;
            ground.position.set(center.x, floor - anchorRadius * 0.001, center.z);
            ground.scale.setScalar(anchorRadius * 12);
        },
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
            key.shadow.dispose();
            ground.geometry.dispose();
            ground.material.dispose();
        },
    };
}
