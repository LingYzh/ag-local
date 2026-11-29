"""Export small, static official character-viewer environment GLBs.

The source client is read-only.  Scene CAB resolution is cached separately from
character models because scene assets live outside the ``comchar`` namespace.
"""

import argparse
import json
import math
from pathlib import Path
import struct
import hashlib
import sys

import UnityPy.config

# The private runtime invokes helpers with ``-I``; make the sibling character
# exporter importable without relying on the process working directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_character_models import BundleResolver, Glb, atomic_write, cab_from_unityfs


SCENES = {
    # D02_Trigger, reached by teaching stage 4031020, explicitly names
    # Scene/D02.  Its first player point is (-4, 0, -9849) millimetres.
    # D02's authored light/monitor wall ends 62m from that spawn.  This is the
    # complete compact interior (52 renderers), not a cropped test-map slice.
    "training": {"path": "comscene/levels/d02.ys", "origin": (-0.004, 0.0, -9.849), "radius": 64.0},
    # The installed HomeSceneSettingCfg designates X202 as the official home
    # display hall.  It is intentionally separate from the combat teaching map.
    "display": {"path": "comscene/levels/x202.ys", "origin": (0.0, 0.0, 0.0), "radius": 28.0},
}
SCENE_PREFIXES = ("comscene/", "comeffect/assets/comscene/")


class SceneResolver(BundleResolver):
    """CAB resolver scoped to official scene assets, with a persistent cache."""

    def cab_paths(self):
        paths = {}
        for path, row in self.index.items():
            if not path.startswith(SCENE_PREFIXES):
                continue
            digest, _ = row
            source = self.root / digest[0] / digest[1] / f"{digest}.ys"
            try:
                cab = cab_from_unityfs(source)
            except (OSError, EOFError, ValueError, struct.error):
                continue
            if cab:
                paths.setdefault(cab, path)
        return paths


class SceneMaterialProxy:
    """Let the shared mesh writer retain a scene's static ``fx_`` overlays."""

    def __init__(self, value):
        self.value = value

    def __getattr__(self, name):
        return getattr(self.value, name)

    @property
    def m_Name(self):
        return "scene_effect_" + self.value.m_Name


class SceneGlb(Glb):
    """Scene-only material translation; character cel material handling stays untouched."""

    def material(self, material, resolve):
        key = (material.object_reader.assets_file.name, material.object_reader.path_id)
        if key in self.material_ids:
            return self.material_ids[key], self.material_signatures[key]
        slots = dict(material.m_SavedProperties.m_TexEnvs)
        colors = dict(material.m_SavedProperties.m_Colors)
        floats = dict(material.m_SavedProperties.m_Floats)
        # The map uses the client environment shader's _AlbedoTex, rather than
        # the character shader's _MainTex.  _PropertyTex is deliberately not an
        # albedo fallback: it packs environment shading parameters.
        albedo = next((slots[name] for name in (
            "_AlbedoTex", "_BaseMap", "_BaseColorMap", "_MainTex", "_DiffuseTex", "_Tex"
        ) if name in slots and slots[name].m_Texture.m_PathID), None)
        tint = next((colors[name] for name in ("_AlbedoColor", "_BaseColor", "_Color", "_TintColor")
                     if name in colors), None)
        effect = material.m_Name.lower().startswith("scene_effect_")
        if albedo:
            texture_id, signature = self.texture_entry(resolve(albedo.m_Texture), alpha=effect)
            pbr = {"baseColorTexture": {"index": texture_id}}
        elif tint:
            signature = hashlib.sha256(struct.pack("<4f", tint.r, tint.g, tint.b, tint.a)).digest()
            pbr = {"baseColorFactor": [tint.r, tint.g, tint.b, tint.a]}
        else:
            return None, None
        if tint:
            # Environment materials conventionally tint _AlbedoTex.  Retaining
            # it is necessary for authored dark walls rather than white PBR.
            pbr["baseColorFactor"] = [tint.r, tint.g, tint.b, tint.a]
        pbr["metallicFactor"] = max(0.0, min(1.0, floats.get("_Metallic", 0.0)))
        pbr["roughnessFactor"] = max(0.08, min(1.0, 1.0 - floats.get("_Glossiness", 0.0)))
        entry = {"name": material.m_Name, "doubleSided": True, "pbrMetallicRoughness": pbr}
        if effect:
            entry["alphaMode"] = "BLEND"
            # D02's named screen/light overlays are ordinary static renderers
            # with additive Unity blending.  glTF cannot encode that blend mode,
            # so carry their authored texture, alpha and color as emissive light.
            if tint:
                strength = max(tint.r, tint.g, tint.b, 1.0)
                entry["emissiveFactor"] = [max(0.0, tint.r) / strength,
                                           max(0.0, tint.g) / strength,
                                           max(0.0, tint.b) / strength]
                if strength > 1.0:
                    extension = "KHR_materials_emissive_strength"
                    if extension not in self.doc.setdefault("extensionsUsed", []):
                        self.doc["extensionsUsed"].append(extension)
                    entry.setdefault("extensions", {})[extension] = {"emissiveStrength": strength}
        normal = next((slots[name] for name in ("_NormalTex", "_BumpMap")
                       if name in slots and slots[name].m_Texture.m_PathID), None)
        if normal:
            try:
                normal_id, normal_signature = self.texture_entry(resolve(normal.m_Texture), normal=True)
            except (KeyError, FileNotFoundError, NotImplementedError, OSError, ValueError):
                pass
            else:
                entry["normalTexture"] = {"index": normal_id,
                                           "scale": floats.get("_NormalScale", floats.get("_BumpScale", 1.0))}
                signature += normal_signature
        emission = colors.get("_EmissionColor") or colors.get("_EmissiveColor")
        if emission and max(emission.r, emission.g, emission.b) > 0:
            entry["emissiveFactor"] = [emission.r, emission.g, emission.b]
            emission_slot = next((slots[name] for name in ("_EmissionMap", "_EmissiveTex", "_EmissionTex")
                                  if name in slots and slots[name].m_Texture.m_PathID), None)
            if emission_slot:
                emission_id, emission_signature = self.texture_entry(resolve(emission_slot.m_Texture))
                entry["emissiveTexture"] = {"index": emission_id}
                signature += emission_signature
        signature += struct.pack("<ff", pbr["metallicFactor"], pbr["roughnessFactor"])
        index = len(self.doc["materials"])
        self.doc["materials"].append(entry)
        self.material_ids[key] = index
        self.material_signatures[key] = signature
        return index, signature


def object_transform(component):
    return component.m_GameObject.read().m_Component[0].component.read()


def world_position(glb, transform):
    matrix = glb.cached_world_matrix(transform)
    return matrix[0][3], matrix[1][3], matrix[2][3]


def allowed_renderer(renderer, mesh_filters, glb, origin, radius):
    owner = renderer.m_GameObject.read()
    if not owner.m_IsActive or not renderer.m_Enabled:
        return None
    # A level contains authored overlapping LOD meshes.  Retain the closest LOD
    # only; this avoids opaque z-fighting without guessing at material contents.
    name = owner.m_Name.lower()
    if "_lod" in name and not name.endswith("lod0"):
        return None
    mesh_filter = mesh_filters.get(owner.object_reader.path_id)
    if mesh_filter is None or not mesh_filter.m_Mesh.m_PathID:
        return None
    transform = object_transform(renderer)
    x, _, z = world_position(glb, transform)
    if math.hypot(x - origin[0], z - origin[2]) > radius:
        return None
    return mesh_filter.m_Mesh


def color(value):
    return [value.r, value.g, value.b]


def lighting(bundle, glb, origin, radius):
    """Keep only directly serialized RenderSettings/Light facts for the UI."""
    entry = {}
    for obj in bundle.objects:
        if obj.type.name == "RenderSettings":
            settings = obj.read()
            if getattr(settings, "m_AmbientIntensity", None) is not None:
                entry["ambientIntensity"] = settings.m_AmbientIntensity
            if getattr(settings, "m_AmbientSkyColor", None) is not None:
                entry["ambientColor"] = color(settings.m_AmbientSkyColor)
            if getattr(settings, "m_Fog", False):
                entry["fogColor"] = color(settings.m_FogColor)
                entry["fogDensity"] = settings.m_FogDensity
    lights = []
    for obj in bundle.objects:
        if obj.type.name != "Light":
            continue
        light = obj.read()
        transform = object_transform(light)
        x, _, z = world_position(glb, transform)
        if math.hypot(x - origin[0], z - origin[2]) > radius:
            continue
        # Direction is only meaningful for a directional source.  Do not label
        # the brightest point/spot light a global key light in viewer metadata.
        if light.m_Type == 1:
            lights.append((light.m_Intensity, light, transform))
    if lights:
        _, light, transform = max(lights, key=lambda item: item[0])
        matrix = glb.cached_world_matrix(transform)
        # Unity's forward is +Z; a directional Light emits toward -forward.
        direction = [matrix[0][2], -matrix[1][2], -matrix[2][2]]
        entry.update(keyDirection=direction, keyColor=color(light.m_Color), keyIntensity=light.m_Intensity)
    return entry


def add_local_lights(bundle, glb, origin, radius):
    """Carry nearby serialized point/spot lights through standard glTF lights."""
    added = []
    for obj in bundle.objects:
        if obj.type.name != "Light":
            continue
        light = obj.read()
        if not getattr(light, "m_Enabled", True):
            continue
        transform = object_transform(light)
        x, _, z = world_position(glb, transform)
        if math.hypot(x - origin[0], z - origin[2]) > radius:
            continue
        # Unity: Spot=0, Directional=1, Point=2, Area=3.  Area lights have no
        # portable glTF equivalent; directional facts are emitted as metadata.
        kind = {0: "spot", 2: "point"}.get(light.m_Type)
        if kind is None:
            continue
        entry = {"type": kind, "color": color(light.m_Color), "intensity": light.m_Intensity}
        if getattr(light, "m_Range", 0) > 0:
            entry["range"] = light.m_Range
        if kind == "spot":
            entry["spot"] = {"outerConeAngle": math.radians(light.m_SpotAngle) / 2}
        lights = glb.doc.setdefault("extensions", {}).setdefault("KHR_lights_punctual", {"lights": []})["lights"]
        index = len(lights)
        lights.append(entry)
        node = glb.doc["nodes"][glb.transform_index(transform)]
        node.setdefault("extensions", {})["KHR_lights_punctual"] = {"light": index}
        added.append(index)
    if added:
        glb.doc.setdefault("extensionsUsed", []).append("KHR_lights_punctual")


def export_scene(resolver, identifier):
    spec = SCENES[identifier]
    origin = spec["origin"]
    glb = SceneGlb()
    bundle = resolver.bundle(spec["path"])
    filters = {}
    for obj in bundle.objects:
        if obj.type.name == "MeshFilter":
            mesh_filter = obj.read()
            filters[mesh_filter.m_GameObject.read().object_reader.path_id] = mesh_filter
    selected = 0
    skipped = 0
    def scene_resolve(reference):
        value = resolver.resolve(reference)
        # Shared Glb.add_renderer correctly discards character weapon/glow FX.
        # Static scene screens and lamps use the same prefix, so use a proxy
        # only here to preserve their documented level geometry.
        return (SceneMaterialProxy(value) if hasattr(value, "m_SavedProperties")
                and value.m_Name.lower().startswith("fx_") else value)
    for obj in bundle.objects:
        if obj.type.name != "MeshRenderer":
            continue
        try:
            renderer = obj.read()
            mesh = allowed_renderer(renderer, filters, glb, origin, spec["radius"])
            if mesh is None:
                continue
            glb.add_renderer(renderer, scene_resolve, rigid_mesh=mesh)
            selected += 1
        except (AttributeError, IndexError, KeyError, OSError, TypeError, ValueError, NotImplementedError, struct.error):
            skipped += 1
    if not selected:
        raise ValueError("no usable local scene renderers")
    # Add the source Light transform nodes before collecting roots, so they use
    # the identical character-spawn rebase as the nearby static geometry.
    add_local_lights(bundle, glb, origin, spec["radius"])
    # Nodes are already converted Unity -> glTF.  A root wrapper translates the
    # authored player point to glTF (0, 0, 0), retaining the original scale and
    # leaving the trigger's y=0 floor as the exported ground plane.
    roots = glb.doc["scenes"][0]["nodes"]
    rebase_node = len(glb.doc["nodes"])
    glb.doc["nodes"].append({"name": "character_spawn", "translation": [origin[0], -origin[1], -origin[2]],
                             "children": roots})
    glb.doc["scenes"][0]["nodes"] = [rebase_node]
    details = {
        "id": identifier,
        "source": spec["path"],
        "origin": [0, 0, 0],
        "sourceOrigin": list(origin),
        "radius": spec["radius"],
        "renderers": selected,
        "skippedRenderers": skipped,
    }
    glb.doc["asset"]["extras"].update({"characterScene": details})
    light = lighting(bundle, glb, origin, spec["radius"])
    if light:
        glb.doc["asset"]["extras"]["sceneLighting"] = light
    return glb.encode(), details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", type=Path)
    parser.add_argument("--scene", choices=SCENES)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--cab-cache", type=Path)
    parser.add_argument("--list-scenes", action="store_true")
    args = parser.parse_args()
    if args.list_scenes:
        print(json.dumps([{"id": key, "source": value["path"]} for key, value in SCENES.items()],
                         ensure_ascii=True, separators=(",", ":")))
        return
    if not args.scene or not args.output:
        parser.error("--scene and --output are required unless --list-scenes is used")
    root = args.client / "AetherGazer_Data/StreamingAssets/Windows"
    rows = json.loads((root / "AssetHash_Info.bytes").read_bytes())
    UnityPy.config.FALLBACK_UNITY_VERSION = "2022.3.62f3c1"
    index = {path: (digest, int(size)) for path, digest, size in
             (row.split("|") for row in rows["assetHashList"])}
    args.output.mkdir(parents=True, exist_ok=True)
    resolver = SceneResolver(root, index, args.cab_cache)
    try:
        data, details = export_scene(resolver, args.scene)
        atomic_write(args.output, f"{args.scene}.glb", data)
        print(json.dumps(details, ensure_ascii=True, separators=(",", ":")))
    finally:
        resolver.clear_loaded()


if __name__ == "__main__":
    main()
