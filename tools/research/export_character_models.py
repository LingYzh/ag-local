"""Build rigged GLB previews from installed character prefabs and animation clips."""

import argparse
from array import array
from collections import Counter, defaultdict
import hashlib
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile
import zlib

import UnityPy
import UnityPy.config
import lz4.block
from PIL import Image, ImageChops, ImageMath, ImageOps
from UnityPy.helpers.MeshHelper import MeshHandler

# The private Python runtime uses -I. Resolve the bundled timeline reader
# relative to this exporter even when running the repository copy for QA.
sys.path.insert(0, str(Path(__file__).resolve().parent))


ART_ROOT = "comchar/assets/comchar/artresources/"
CAB_NAME = re.compile(rb"CAB-[0-9a-f]{32}", re.IGNORECASE)
PREFAB_NAME = re.compile(
    r"^comchar/char/(?P<model>\d+)ui_(?P<kind>tpose|display)(?P<naive>\$naive)?\.ys$"
)
MODEL_KEY = re.compile(r"^(?P<model>\d+)(?P<naive>-naive)?$")
PORTRAIT_ID = re.compile(r"^\d{4}$")
# The installed client contains only these two explicit, visible linked-character
# UI prefabs.  Keep this table evidence-based rather than inferring pairs from IDs.
PAIRED_PARTNERS = {1054: 6148, 105401: 614801}
PAIRED_PREFAB = re.compile(r"^comchar/char/(?P<model>\d+)_(?P<partner>\d+)ui_tpose\.ys$")


class Glb:
    def __init__(self):
        self.binary = bytearray()
        self.doc = {
            "asset": {"version": "2.0", "generator": "Masurca Regulus", "extras": {"winding": "CCW"}}, "scene": 0, "scenes": [{"nodes": []}],
            "nodes": [], "meshes": [], "accessors": [], "bufferViews": [],
            "materials": [], "textures": [], "images": [], "skins": [], "animations": [],
        }
        self.cel_inputs = {}
        self.image_ids = {}
        self.material_ids = {}
        self.material_signatures = {}
        self.transforms = {}
        self.world_matrices = {}
        self.node_ids = {}
        self.static_parts = []

    def transform_node(self, transform):
        key = transform.object_reader.path_id
        if key in self.transforms:
            return self.transforms[key]
        parent = transform.m_Father
        children = (self.transform_node(parent.read()).setdefault("children", [])
                    if parent.m_PathID else self.doc["scenes"][0]["nodes"])
        position, rotation, scale = transform.m_LocalPosition, transform.m_LocalRotation, transform.m_LocalScale
        node = {
            "name": transform.m_GameObject.read().m_Name,
            "translation": [-position.x, position.y, position.z],
            "rotation": [rotation.x, -rotation.y, -rotation.z, rotation.w],
            "scale": [scale.x, scale.y, scale.z],
        }
        node_id = len(self.doc["nodes"])
        children.append(node_id)
        self.doc["nodes"].append(node)
        self.transforms[key] = node
        self.node_ids[key] = node_id
        return node

    def transform_index(self, transform):
        self.transform_node(transform)
        return self.node_ids[transform.object_reader.path_id]

    def accessor(self, rows, shape, indices=False, bounds=False, component_type=None):
        component_type = component_type or (5125 if indices else 5126)
        kinds = {5123: "H", 5125: "I", 5126: "f"}
        values = array(kinds[component_type], (number for row in rows for number in row))
        self.binary.extend(b"\0" * (-len(self.binary) % 4))
        view = {"buffer": 0, "byteOffset": len(self.binary), "byteLength": len(values) * values.itemsize}
        self.binary.extend(values.tobytes())
        entry = {"bufferView": len(self.doc["bufferViews"]), "componentType": component_type,
                 "count": len(values) if indices else len(rows), "type": shape}
        if bounds:
            axes = list(zip(*rows))
            entry.update(min=list(map(min, axes)), max=list(map(max, axes)))
        self.doc["bufferViews"].append(view)
        self.doc["accessors"].append(entry)
        return len(self.doc["accessors"]) - 1

    @staticmethod
    def image_bytes(texture, alpha=False):
        image = texture.image.convert("RGBA" if alpha else "RGB")
        output = BytesIO()
        if alpha:
            image.save(output, format="PNG", compress_level=2)
        else:
            # Opaque character shaders often pack unrelated data in albedo alpha.
            image.save(output, format="JPEG", quality=92)
        return output.getvalue()

    @staticmethod
    def normal_bytes(texture):
        # Unity stores tangent X in red or alpha (RG/AG). UVs in the GLB flip V.
        rgba = texture.image.convert("RGBA")
        r, g, _, a = rgba.split()
        del rgba, _
        x = ImageChops.multiply(r, a)
        y = ImageOps.invert(g)
        del r, g, a
        # Keep the authored normal-map dimensions.  ImageMath's float images
        # are substantially larger than their 8-bit inputs, so evaluate the
        # blue reconstruction in bounded tiles instead of allocating several
        # full-size float planes for a 2048/4096 texture.
        width, height = x.size
        tile_side = 1024

        def blue_channel(values):
            nx = (values["x"] - 127.5) / 127.5
            ny = (values["y"] - 127.5) / 127.5
            z2 = values["max"](nx * nx * -1 + 1 - ny * ny, 0.0)
            return values["convert"](z2 ** 0.5 * 127.5 + 127.5, "L")

        z = Image.new("L", (width, height))
        for top in range(0, height, tile_side):
            bottom = min(height, top + tile_side)
            for left in range(0, width, tile_side):
                right = min(width, left + tile_side)
                bounds = (left, top, right, bottom)
                z_tile = ImageMath.lambda_eval(
                    blue_channel,
                    x=x.crop(bounds).convert("F"),
                    y=y.crop(bounds).convert("F"),
                )
                z.paste(z_tile, (left, top))
        output = BytesIO()
        Image.merge("RGB", (x, y, z)).save(output, format="PNG", compress_level=2)
        return output.getvalue()

    def texture_entry(self, texture, normal=False, alpha=False):
        key = (texture.object_reader.assets_file.name, texture.object_reader.path_id, normal, alpha)
        if key not in self.image_ids:
            data = self.normal_bytes(texture) if normal else self.image_bytes(texture, alpha)
            mime = "image/png" if normal or alpha else "image/jpeg"
            index = self.image_entry(data, mime)
            self.doc["textures"].append({"source": index})
            self.image_ids[key] = (index, hashlib.sha256(data).digest())
        return self.image_ids[key]

    def image_entry(self, data, mime):
        """Append encoded image bytes directly to the self-contained GLB binary chunk."""
        self.binary.extend(b"\0" * (-len(self.binary) % 4))
        view = {"buffer": 0, "byteOffset": len(self.binary), "byteLength": len(data)}
        self.binary.extend(data)
        self.doc["bufferViews"].append(view)
        self.doc["images"].append({"bufferView": len(self.doc["bufferViews"]) - 1, "mimeType": mime})
        return len(self.doc["images"]) - 1

    def material(self, material, resolve):
        key = (material.object_reader.assets_file.name, material.object_reader.path_id)
        if key in self.material_ids:
            return self.material_ids[key], self.material_signatures[key]
        slots = dict(material.m_SavedProperties.m_TexEnvs)
        colors = dict(material.m_SavedProperties.m_Colors)
        floats = dict(material.m_SavedProperties.m_Floats)
        valid_keywords = getattr(material, "m_ValidKeywords", None)
        from character_cel_material import _keyword_names, albedo_block_size, preview_cel_profile, surface_maps
        keywords = _keyword_names(valid_keywords)
        modern_blend = (floats.get("_CharacterSurface") == 2
                        and floats.get("_SrcBlend") == 5 and floats.get("_DstBlend") == 10)
        # Legacy ForwardBase uses its own blend properties. TRANSPARENT_MODE is
        # material-authored: opaque materials can share the same RGBA albedo.
        legacy_blend = ("TRANSPARENT_MODE" in keywords
                        and floats.get("_BlendSrc") == 5 and floats.get("_BlendDst") == 10)
        blend = modern_blend or legacy_blend
        cutout = floats.get("_CharacterSurface") == 1 and "_Cutoff" in floats
        albedo_texture = None
        slot = next((slots[name] for name in ("_MainTex", "_BaseMap", "_BaseColorMap")
                     if name in slots and slots[name].m_Texture.m_PathID), None)
        color = next((colors[name] for name in ("_BaseColor", "_Color", "_TintColor") if name in colors), None)
        if not slot:
            # Heart particles and the clothes02 flow pass deliberately have no
            # albedo.  When Unity supplies an explicit base colour, retain it as a
            # solid material; never substitute its noise/ramp auxiliary map.
            if color is None and not blend:
                return None, None
            factor = [color.r, color.g, color.b, color.a] if color else [1, 1, 1, 1]
            pbr = {"baseColorFactor": factor, "metallicFactor": 0, "roughnessFactor": 1}
            signature = hashlib.sha256(array("f", factor).tobytes()).digest()
        else:
            albedo_texture = resolve(slot.m_Texture)
            image_id, signature = self.texture_entry(albedo_texture, alpha=blend or cutout)
            pbr = {"baseColorTexture": {"index": image_id}}
            if color and (blend or cutout):
                pbr["baseColorFactor"] = [1, 1, 1, min(1, max(0, color.a))]
        pbr["metallicFactor"] = max(0, min(1, floats.get("_Metallic", 0)))
        pbr["roughnessFactor"] = max(0.08, min(1, 1 - floats.get("_Glossiness", 0)))
        # Respect authored transparent culling; retain the existing preview
        # behavior for opaque materials and unsupported front-face culling.
        cull = floats.get("_Cull" if modern_blend or cutout else "_CullMode")
        double_sided = not ((blend or cutout) and cull == 2)
        entry = {"name": material.m_Name, "doubleSided": double_sided, "pbrMetallicRoughness": pbr}
        if blend:
            entry["alphaMode"] = "BLEND"
        elif cutout:
            entry.update(alphaMode="MASK", alphaCutoff=min(1, max(0, floats["_Cutoff"])))
        try:
            cel = preview_cel_profile(self, slots, floats, resolve,
                                      material_name=material.m_Name, colors=colors,
                                      material_keywords=valid_keywords)
            if albedo_texture is not None:
                material_tokens = str(material.m_Name).casefold()
                skin_material = any(token in material_tokens
                                    for token in ("body", "skin", "face", "leg", "stock", "sock", "袜", "腿"))
                if skin_material or "_USE_STOCKING" in keywords:
                    block_size = albedo_block_size(albedo_texture)
                    if block_size:
                        cel["albedoBlockSize"] = block_size
            outline = colors.get("_OutlineColor")
            if outline and "_OutlineWidth" in floats:
                cel["outlineColor"] = [outline.r, outline.g, outline.b]
                cel["outlineWidth"] = floats["_OutlineWidth"]
            hair = colors.get("_HairAnisotropyColor")
            if hair and "hair" in material.m_Name.lower():
                cel["hairGloss"] = [hair.r, hair.g, hair.b]
                cel["hairPower"] = floats.get("_AnisotropyPow", 160)
                cel["hairShift"] = floats.get("_AnisotropyShift", 0)
            signature += surface_maps(self, entry, slots, floats, colors, resolve)
        except (AttributeError, FileNotFoundError, KeyError, OSError, IndexError,
                TypeError, ValueError, NotImplementedError):
            cel = {}
        # Keep authored fabric pass state even if optional texture profiling
        # failed or the transparent material has no albedo texture.
        if blend:
            if (legacy_blend and floats.get("_ZTestMode") == 3
                    and floats.get("_ZWriteForward") == 0 and floats.get("_ZWrite") == 1):
                cel["fabricDepthPrepass"] = True
            if legacy_blend and "_OutlineThickness" in floats:
                cel["fabricOutlineThickness"] = floats["_OutlineThickness"]
                outline = colors.get("_OutlineColor")
                if outline:
                    cel["outlineColor"] = [outline.r, outline.g, outline.b]
                    cel["fabricOutlineOpacity"] = outline.a
            fabric_state = {name: cel[name] for name in (
                "fabricDepthPrepass", "fabricOutlineThickness", "fabricOutlineOpacity",
                "outlineColor", "outlineWidth", "outlineIntensity") if name in cel}
            signature += hashlib.sha256(json.dumps(fabric_state, sort_keys=True,
                                                  separators=(",", ":")).encode()).digest()
        if cel:
            entry["extras"] = {"studioCel": cel}
        normal_slot = next((slots[name] for name in ("_NormalTex", "_BumpMap")
                            if name in slots and slots[name].m_Texture.m_PathID), None)
        if normal_slot:
            try:
                normal_id, normal_signature = self.texture_entry(resolve(normal_slot.m_Texture), normal=True)
            except (KeyError, FileNotFoundError, NotImplementedError):
                # Some partial installs only carry base color. The lit mesh remains usable.
                pass
            else:
                scale = floats.get("_NormalScale", floats.get("_BumpScale", 1))
                entry["normalTexture"] = {"index": normal_id, "scale": scale}
                signature += normal_signature + struct.pack("<f", scale)
        signature += struct.pack("<ff", pbr["metallicFactor"], pbr["roughnessFactor"])
        # Naive/base deduplication must distinguish all visible alpha behavior.
        alpha_factor = pbr.get("baseColorFactor", [1, 1, 1, 1])[3]
        signature += struct.pack("<BBff", 2 if blend else 1 if cutout else 0,
                                 double_sided, alpha_factor, entry.get("alphaCutoff", 0))
        index = len(self.doc["materials"])
        self.doc["materials"].append(entry)
        # Object IDs and material names can change while rendered payload stays equal.
        self.material_ids[key] = index
        self.material_signatures[key] = signature
        return index, signature

    @staticmethod
    def transform_signature(transform):
        values = []
        while transform.object_reader.path_id:
            position, rotation, scale = transform.m_LocalPosition, transform.m_LocalRotation, transform.m_LocalScale
            values.append((position.x, position.y, position.z, rotation.x, rotation.y, rotation.z, rotation.w,
                           scale.x, scale.y, scale.z))
            parent = transform.m_Father
            if not parent.m_PathID:
                break
            transform = parent.read()
        return array("f", (number for value in reversed(values) for number in value)).tobytes()

    @staticmethod
    def float_bytes(rows):
        return array("f", (number for row in rows for number in row)).tobytes()

    @staticmethod
    def index_bytes(rows):
        return array("I", (number for row in rows for number in row)).tobytes()

    @staticmethod
    def matrix_multiply(left, right):
        return [[sum(left[row][column] * right[column][item] for column in range(4))
                 for item in range(4)] for row in range(4)]

    @staticmethod
    def point_multiply(matrix, point):
        return [sum(matrix[row][column] * point[column] for column in range(4))
                for row in range(4)]

    @staticmethod
    def local_matrix(transform):
        position = transform.m_LocalPosition
        rotation = transform.m_LocalRotation
        scale = transform.m_LocalScale
        x, y, z, w = rotation.x, rotation.y, rotation.z, rotation.w
        matrix = [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w), position.x],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w), position.y],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y), position.z],
            [0, 0, 0, 1],
        ]
        # Unity uses column vectors: T * R * S scales R's columns.
        for column, amount in enumerate((scale.x, scale.y, scale.z)):
            for row in range(3):
                matrix[row][column] *= amount
        return matrix

    @classmethod
    def world_matrix(cls, transform):
        matrix = cls.local_matrix(transform)
        while transform.m_Father.m_PathID:
            transform = transform.m_Father.read()
            matrix = cls.matrix_multiply(cls.local_matrix(transform), matrix)
        return matrix

    def cached_world_matrix(self, transform):
        key = (id(transform.object_reader.assets_file), transform.object_reader.path_id)
        if key not in self.world_matrices:
            self.world_matrices[key] = self.world_matrix(transform)
        return self.world_matrices[key]

    @staticmethod
    def invert_affine(matrix):
        """Invert Unity's affine transform matrix without adding a numeric dependency."""
        values = [[matrix[row][column] for column in range(3)] for row in range(3)]
        determinant = (
            values[0][0] * (values[1][1] * values[2][2] - values[1][2] * values[2][1])
            - values[0][1] * (values[1][0] * values[2][2] - values[1][2] * values[2][0])
            + values[0][2] * (values[1][0] * values[2][1] - values[1][1] * values[2][0])
        )
        if abs(determinant) < 1e-12:
            raise ValueError("non-invertible renderer transform")
        inverse = [[
            (values[(column + 1) % 3][(row + 1) % 3] * values[(column + 2) % 3][(row + 2) % 3]
             - values[(column + 1) % 3][(row + 2) % 3] * values[(column + 2) % 3][(row + 1) % 3]) / determinant
            for column in range(3)
        ] for row in range(3)]
        translation = [matrix[row][3] for row in range(3)]
        return [inverse[row] + [-sum(inverse[row][column] * translation[column] for column in range(3))]
                for row in range(3)] + [[0, 0, 0, 1]]

    @staticmethod
    def bind_pose_matrix(bind_pose):
        return [[bind_pose.e00, bind_pose.e01, bind_pose.e02, bind_pose.e03],
                [bind_pose.e10, bind_pose.e11, bind_pose.e12, bind_pose.e13],
                [bind_pose.e20, bind_pose.e21, bind_pose.e22, bind_pose.e23],
                [bind_pose.e30, bind_pose.e31, bind_pose.e32, bind_pose.e33]]

    def baked_vertices(self, renderer, mesh, geometry, resolve):
        """Bake a prefab's current static skin pose into its preview vertices.

        Most UI prefabs are authored at their bind pose, so this is a no-op for
        them.  A few (including 1284's hair) retain a deliberate prefab bone
        rotation; emitting their raw skinned vertices leaves visible gaps.
        """
        weights = getattr(geometry, "m_BoneWeights", ())
        indices = getattr(geometry, "m_BoneIndices", ())
        bones = renderer.m_Bones
        bind_poses = mesh.m_BindPose
        if not weights or len(weights) != len(geometry.m_Vertices) or len(indices) != len(weights):
            return geometry.m_Vertices, geometry.m_Normals
        if len(bones) != len(bind_poses):
            return geometry.m_Vertices, geometry.m_Normals
        owner = renderer.m_GameObject.read()
        owner_transform = owner.m_Component[0].component.read()
        owner_inverse = self.invert_affine(self.cached_world_matrix(owner_transform))
        matrices = [self.matrix_multiply(
            self.matrix_multiply(owner_inverse, self.cached_world_matrix(resolve(bone))),
            self.bind_pose_matrix(bind_pose)
        ) for bone, bind_pose in zip(bones, bind_poses)]
        identity = ((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1))
        if all(abs(matrix[row][column] - identity[row][column]) < 1e-5
               for matrix in matrices for row in range(4) for column in range(4)):
            return geometry.m_Vertices, geometry.m_Normals
        normal_matrices = []
        for matrix in matrices:
            inverse = self.invert_affine(matrix)
            normal_matrices.append([[inverse[column][row] for column in range(3)] for row in range(3)])
        baked = []
        baked_normals = []
        has_normals = len(geometry.m_Normals) == len(geometry.m_Vertices)
        maximum_delta = 0.0
        normal_rows = geometry.m_Normals if has_normals else [None] * len(geometry.m_Vertices)
        for vertex, normal, vertex_weights, vertex_indices in zip(
                geometry.m_Vertices, normal_rows, weights, indices):
            # Unity streams may hold floats or unnormalized integer weights (e.g. UNorm16).
            weight_total = sum(vertex_weights)
            if not weight_total:
                baked.append(vertex)
                if normal is not None:
                    baked_normals.append(normal)
                continue
            x, y, z = vertex
            result = [0.0, 0.0, 0.0]
            normal_result = [0.0, 0.0, 0.0]
            for weight, index in zip(vertex_weights, vertex_indices):
                if not weight:
                    continue
                weight /= weight_total
                matrix = matrices[index]
                result[0] += weight * (matrix[0][0] * x + matrix[0][1] * y + matrix[0][2] * z + matrix[0][3])
                result[1] += weight * (matrix[1][0] * x + matrix[1][1] * y + matrix[1][2] * z + matrix[1][3])
                result[2] += weight * (matrix[2][0] * x + matrix[2][1] * y + matrix[2][2] * z + matrix[2][3])
                if normal is not None:
                    normal_matrix = normal_matrices[index]
                    for axis in range(3):
                        normal_result[axis] += weight * sum(normal_matrix[axis][column] * normal[column]
                                                            for column in range(3))
            maximum_delta = max(maximum_delta, sum((current - original) ** 2
                                                    for current, original in zip(result, vertex)))
            baked.append(tuple(result))
            if normal is not None:
                length = sum(component * component for component in normal_result) ** 0.5
                baked_normals.append(tuple(component / length for component in normal_result) if length else normal)
        # Unity's serialized bind transforms can have sub-micrometer float noise.
        # Do not rewrite unaffected meshes merely because evaluating the same pose
        # changes a few least-significant bits.
        if maximum_delta < 1e-10:
            return geometry.m_Vertices, geometry.m_Normals
        return baked, baked_normals if has_normals else geometry.m_Normals

    def skin(self, renderer, mesh, geometry, resolve):
        """Return glTF skin data for a Unity SkinnedMeshRenderer, if complete."""
        weights = getattr(geometry, "m_BoneWeights", ())
        indices = getattr(geometry, "m_BoneIndices", ())
        bones = renderer.m_Bones
        if (not bones or not indices or len(indices) != len(geometry.m_Vertices)
                or len(bones) != len(mesh.m_BindPose)):
            return None
        # Unity can store a single bone index per vertex with an implicit weight
        # of one. Faces, eyes and even some clothing use this compact layout.
        if not weights and len(indices[0]) == 1:
            weights = [(1.0,)] * len(indices)
        if not weights or len(weights) != len(indices):
            return None
        joints = []
        normalized = []
        owner_transform = renderer.m_GameObject.read().m_Component[0].component.read()
        fallback_joint = None
        for vertex_weights, vertex_indices in zip(weights, indices):
            total = sum(vertex_weights)
            if total:
                normalized.append(tuple(weight / total for weight in vertex_weights) + (0.0,) * (4 - len(vertex_weights)))
                joints.append(tuple(vertex_indices) + (0,) * (4 - len(vertex_indices)))
            else:
                if fallback_joint is None:
                    fallback_joint = len(bones)
                normalized.append((1.0, 0.0, 0.0, 0.0))
                joints.append((fallback_joint, 0, 0, 0))
        joint_nodes = [self.transform_index(resolve(bone)) for bone in bones]
        mirror = [[-1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
        inverse_binds = [self.matrix_multiply(mirror, self.matrix_multiply(
            self.bind_pose_matrix(bind_pose), mirror)) for bind_pose in mesh.m_BindPose]
        if fallback_joint is not None:
            joint_nodes.append(self.transform_index(owner_transform))
            inverse_binds.append([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])
        matrix_rows = [tuple(matrix[row][column] for column in range(4) for row in range(4))
                       for matrix in inverse_binds]
        entry = {"joints": joint_nodes,
                 "inverseBindMatrices": self.accessor(matrix_rows, "MAT4")}
        if fallback_joint is None and renderer.m_RootBone.m_PathID:
            entry["skeleton"] = self.transform_index(resolve(renderer.m_RootBone))
        self.doc["skins"].append(entry)
        return len(self.doc["skins"]) - 1, joints, normalized

    def add_hierarchy(self, transform):
        self.transform_node(transform)
        for child in transform.m_Children:
            self.add_hierarchy(child.read())

    @staticmethod
    def streamed_frames(clip):
        streamed = clip.m_MuscleClip.m_Clip.data.m_StreamedClip
        words = array("I", streamed.data)
        if sys.byteorder != "little":
            words.byteswap()
        data = memoryview(words.tobytes())
        frame_header = struct.Struct("<fi")
        key_record = struct.Struct("<i4f")
        cursor = 0
        frames = []
        while cursor < len(data):
            if cursor + frame_header.size > len(data):
                raise ValueError("truncated streamed animation frame")
            time, count = frame_header.unpack_from(data, cursor)
            cursor += frame_header.size
            end = cursor + count * key_record.size
            if count < 0 or end > len(data):
                raise ValueError("invalid streamed animation key count")
            keys = [(index, (a, b, c, d)) for index, a, b, c, d
                    in key_record.iter_unpack(data[cursor:end])]
            cursor = end
            frames.append((time, keys))
        return streamed.curveCount, frames

    @staticmethod
    def transform_value(transform, attribute):
        if attribute == 1:
            value = transform.m_LocalPosition
            return value.x, value.y, value.z
        if attribute == 2:
            value = transform.m_LocalRotation
            return value.x, value.y, value.z, value.w
        if attribute == 4:
            return None
        value = transform.m_LocalScale
        return value.x, value.y, value.z

    @staticmethod
    def euler_rotation(x, y, z):
        """Convert Unity's Z-X-Y Euler curve to its native quaternion."""
        x, y, z = (math.radians(value) * 0.5 for value in (x, y, z))
        sx, cx, sy, cy, sz, cz = math.sin(x), math.cos(x), math.sin(y), math.cos(y), math.sin(z), math.cos(z)
        # qy * qx * qz.  The common Quaternion conversion below performs the
        # Unity-to-glTF coordinate reflection for both rotation encodings.
        return (sx * cy * cz + cx * sy * sz,
                cx * sy * cz - sx * cy * sz,
                cx * cy * sz - sx * sy * cz,
                cx * cy * cz + sx * sy * sz)

    def add_streamed_animation(self, clip, avatar, paths, name=None, merge=False):
        """Convert a real Unity generic streamed clip into glTF TRS channels."""
        curve_count, frames = self.streamed_frames(clip)
        source = clip.m_MuscleClip.m_Clip.data
        bindings = clip.m_ClipBindingConstant.genericBindings
        components = {1: 3, 2: 4, 3: 3, 4: 3}
        total_curves = sum(components.get(binding.attribute, 1) for binding in bindings)
        dense = source.m_DenseClip
        constants = source.m_ConstantClip.data
        if (not curve_count or curve_count + dense.m_CurveCount + len(constants) != total_curves
                or clip.m_MuscleClip.m_StopTime <= 0):
            return False
        tos = dict(avatar.m_TOS)
        curve_keys = [[] for _ in range(curve_count)]
        for time, keys in frames:
            if not (0 <= time < float("inf")):
                continue
            for index, coefficients in keys:
                if 0 <= index < curve_count:
                    curve_keys[index].append((time, coefficients))
        if any(not keys for keys in curve_keys):
            return False
        rate = clip.m_SampleRate or 30.0
        duration = clip.m_MuscleClip.m_StopTime
        sample_count = max(1, round(duration * rate))
        # Match glTF float32 storage before deciding whether to append the last key.
        times = list(array("f", (min(duration, frame / rate) for frame in range(sample_count + 1))))
        if times[-1] != duration:
            times.append(duration)

        def streamed_values(index):
            key_index = 0
            result = []
            keys = curve_keys[index]
            for time in times:
                while key_index + 1 < len(keys) and keys[key_index + 1][0] <= time:
                    key_index += 1
                key_time, (a, b, c, d) = keys[key_index]
                delta = time - key_time
                result.append(((a * delta + b) * delta + c) * delta + d)
            return result

        def dense_values(index):
            local = index - curve_count
            result = []
            for time in times:
                point = max(0, min(dense.m_FrameCount - 1, (time - dense.m_BeginTime) * dense.m_SampleRate))
                lower = int(point)
                upper = min(dense.m_FrameCount - 1, lower + 1)
                fraction = point - lower
                first = dense.m_SampleArray[lower * dense.m_CurveCount + local]
                last = dense.m_SampleArray[upper * dense.m_CurveCount + local]
                result.append(first + (last - first) * fraction)
            return result

        def curve_values(index):
            if index < curve_count:
                return streamed_values(index)
            if index < curve_count + dense.m_CurveCount:
                return dense_values(index)
            return [constants[index - curve_count - dense.m_CurveCount]] * len(times)

        channels = []
        samplers = []
        time_accessor = self.accessor([(time,) for time in times], "SCALAR", bounds=True)
        start = 0
        for binding in bindings:
            dimension = components.get(binding.attribute, 1)
            end = start + dimension
            if binding.typeID != 4 or binding.attribute not in components:
                start = end
                continue
            path = tos.get(binding.path)
            transform = paths.get(path)
            if transform is None:
                start = end
                continue
            default = self.transform_value(transform, binding.attribute)
            constant_start = curve_count + dense.m_CurveCount
            if (default is not None and start >= constant_start
                    and all(abs(constants[index - constant_start] - default[axis]) < 1e-7
                            for axis, index in enumerate(range(start, end)))):
                start = end
                continue
            axes = [curve_values(index) for index in range(start, end)]
            values = list(zip(*axes))
            start = end
            if default is not None and all(abs(value[axis] - default[axis]) < 1e-7
                                           for value in values for axis in range(dimension)):
                continue
            if binding.attribute == 1:
                values = [(-x, y, z) for x, y, z in values]
                target, shape = "translation", "VEC3"
            elif binding.attribute in (2, 4):
                normalized = []
                previous = None
                rotations = values if binding.attribute == 2 else [self.euler_rotation(*value) for value in values]
                for x, y, z, w in rotations:
                    length = (x * x + y * y + z * z + w * w) ** 0.5
                    value = (x / length, -y / length, -z / length, w / length) if length else (0, 0, 0, 1)
                    if previous and sum(a * b for a, b in zip(previous, value)) < 0:
                        value = tuple(-part for part in value)
                    normalized.append(value)
                    previous = value
                values = normalized
                target, shape = "rotation", "VEC4"
            else:
                target, shape = "scale", "VEC3"
            sampler = len(samplers)
            samplers.append({"input": time_accessor, "output": self.accessor(values, shape),
                             "interpolation": "LINEAR"})
            channels.append({"sampler": sampler,
                             "target": {"node": self.transform_index(transform), "path": target}})
        if not channels:
            return False
        animation_name = name or clip.m_Name
        existing = next((animation for animation in self.doc["animations"]
                         if merge and animation.get("name") == animation_name), None)
        if existing is not None:
            offset = len(existing["samplers"])
            existing["samplers"].extend(samplers)
            existing["channels"].extend({**channel, "sampler": channel["sampler"] + offset}
                                        for channel in channels)
        else:
            self.doc["animations"].append({"name": animation_name, "samplers": samplers, "channels": channels})
        return True

    def apply_static_pose(self, clip, avatar, paths):
        """Bake a zero-duration Unity pose clip into its displayed hierarchy.

        Display controllers use these clips for their authored initial pose.  They
        have real generic curves but a zero stop time, so treating them as an
        ordinary glTF animation would both discard their pose and invent duration.
        """
        curve_count, frames = self.streamed_frames(clip)
        source = clip.m_MuscleClip.m_Clip.data
        bindings = clip.m_ClipBindingConstant.genericBindings
        components = {1: 3, 2: 4, 3: 3, 4: 3}
        dense = source.m_DenseClip
        constants = source.m_ConstantClip.data
        total = sum(components.get(binding.attribute, 1) for binding in bindings)
        if curve_count + dense.m_CurveCount + len(constants) != total:
            return False
        keys = {}
        for time, frame in frames:
            if not math.isfinite(time):
                continue
            for index, coefficients in frame:
                if 0 <= index < curve_count:
                    previous = keys.get(index)
                    if previous is None or time <= 0 < previous[0] or (time <= 0 and time > previous[0]):
                        keys[index] = (time, coefficients)
        if curve_count and len(keys) != curve_count:
            return False
        tos = dict(avatar.m_TOS)
        crc_paths = {}
        for path in paths:
            identifier = zlib.crc32(path.encode("utf-8"))
            crc_paths[identifier] = path if identifier not in crc_paths else None
        applied = False
        start = 0
        for binding in bindings:
            dimension = components.get(binding.attribute, 1)
            end = start + dimension
            if binding.typeID != 4 or binding.attribute not in components:
                start = end
                continue
            transform = paths.get(crc_paths.get(binding.path) or tos.get(binding.path))
            if transform is None:
                start = end
                continue
            values = []
            for index in range(start, end):
                if index < curve_count:
                    key_time, (a, b, c, d) = keys[index]
                    delta = -key_time
                    values.append(((a * delta + b) * delta + c) * delta + d)
                elif index < curve_count + dense.m_CurveCount:
                    values.append(dense.m_SampleArray[index - curve_count])
                else:
                    values.append(constants[index - curve_count - dense.m_CurveCount])
            start = end
            node = self.transform_node(transform)
            if binding.attribute == 1:
                node["translation"] = [-values[0], values[1], values[2]]
            elif binding.attribute == 2:
                x, y, z, w = values
                length = (x * x + y * y + z * z + w * w) ** 0.5
                node["rotation"] = ([x / length, -y / length, -z / length, w / length]
                                    if length else [0, 0, 0, 1])
            elif binding.attribute == 4:
                x, y, z, w = self.euler_rotation(*values)
                length = (x * x + y * y + z * z + w * w) ** 0.5
                node["rotation"] = ([x / length, -y / length, -z / length, w / length]
                                    if length else [0, 0, 0, 1])
            else:
                node["scale"] = values
            applied = True
        if applied:
            self.world_matrices.clear()
        return applied

    def add_renderer(self, renderer, resolve, rigid_mesh=None, glow=False, mask_joint=None):
        mesh = resolve(rigid_mesh if rigid_mesh is not None else renderer.m_Mesh)
        geometry = MeshHandler(mesh)
        geometry.process()
        skin = None if rigid_mesh is not None else self.skin(renderer, mesh, geometry, resolve)
        if skin:
            skin_id, joints, weights = skin
            vertices, normals = geometry.m_Vertices, geometry.m_Normals
        elif rigid_mesh is not None:
            vertices, normals = geometry.m_Vertices, geometry.m_Normals
        else:
            vertices, normals = self.baked_vertices(renderer, mesh, geometry, resolve)
        positions = [(-x, y, z) for x, y, z in vertices]
        attributes = {"POSITION": self.accessor(positions, "VEC3", bounds=True),
                      "TEXCOORD_0": self.accessor([(u, 1-v) for u, v in geometry.m_UV0], "VEC2")}
        if skin:
            attributes["JOINTS_0"] = self.accessor(joints, "VEC4", component_type=5123)
            attributes["WEIGHTS_0"] = self.accessor(weights, "VEC4")
        if normals:
            attributes["NORMAL"] = self.accessor([(-n[0], n[1], n[2]) for n in normals], "VEC3")
        primitives = []
        mask_primitives = []
        mask_vertices = set()
        if skin and mask_joint:
            slots = {i for i, bone in enumerate(renderer.m_Bones)
                     if resolve(bone).m_GameObject.read().m_Name == mask_joint}
            if slots:
                mask_vertices = {i for i, (ji, wt) in enumerate(zip(joints, weights))
                                 if sum(w for j, w in zip(ji, wt) if j in slots) >= 0.999}
        semantic = hashlib.sha256()
        semantic.update(self.float_bytes(positions))
        semantic.update(self.float_bytes(geometry.m_UV0))
        semantic.update(self.float_bytes(normals))
        if skin:
            owner_transform = renderer.m_GameObject.read().m_Component[0].component.read()
            owner_inverse = self.invert_affine(self.cached_world_matrix(owner_transform))
            for bone, bind_pose in zip(renderer.m_Bones, mesh.m_BindPose):
                matrix = self.matrix_multiply(self.matrix_multiply(
                    owner_inverse, self.cached_world_matrix(resolve(bone))),
                    self.bind_pose_matrix(bind_pose))
                semantic.update(self.float_bytes([tuple(
                    matrix[row][column] for row in range(4) for column in range(4)
                )]))
        for index, faces in enumerate(geometry.get_triangles()):
            # Unity does not render submeshes beyond the renderer's material
            # array.  A small number of battle prefabs (notably 121101) keep
            # an extra serialized submesh with no corresponding material;
            # skipping that slot preserves the client-visible result and
            # avoids manufacturing a material assignment.
            if index >= len(renderer.m_Materials):
                continue
            slot = renderer.m_Materials[index]
            if not faces or not slot.m_PathID:
                continue
            source = resolve(slot)
            if not glow and ("highlight" in source.m_Name.lower() or source.m_Name.lower().startswith("fx_")):
                continue
            if glow:
                from character_cel_material import weapon_glow_material
                material, material_signature = weapon_glow_material(self, source, resolve)
            else:
                material, material_signature = self.material(source, resolve)
            if material is None:
                continue
            semantic.update(self.index_bytes(faces))
            semantic.update(material_signature)
            indices = [(a, c, b) for a, b, c in faces]
            if mask_vertices:
                body_indices, mask_indices = [], []
                for triangle in indices:
                    (mask_indices if mask_vertices.issuperset(triangle) else body_indices).append(triangle)
                indices = body_indices
                if mask_indices:
                    mask_primitives.append({"attributes": attributes, "material": material,
                                            "indices": self.accessor(mask_indices, "SCALAR", indices=True)})
            if indices:
                primitives.append({"attributes": attributes, "material": material,
                                   "indices": self.accessor(indices, "SCALAR", indices=True)})
        if primitives:
            owner = renderer.m_GameObject.read()
            transform = owner.m_Component[0].component.read()
            semantic.update(self.transform_signature(transform))
            self.static_parts.append(semantic.digest())
            node = self.transform_node(transform)
            node["mesh"] = len(self.doc["meshes"])
            if skin:
                node["skin"] = skin_id
            self.doc["meshes"].append({"primitives": primitives})
            if mask_primitives:
                # Share the original skin and vertex attributes. A separate mesh lets
                # external editors and the viewer toggle only the rigidly weighted glasses.
                node.setdefault("children", []).append(len(self.doc["nodes"]))
                self.doc["nodes"].append({"name": "body_mask", "skin": skin_id, "mesh": len(self.doc["meshes"]),
                                          "extras": {"studioAccessory": "mask"}})
                self.doc["meshes"].append({"primitives": mask_primitives})

    def semantic_digest(self):
        if not self.static_parts:
            raise ValueError("No display mesh")
        return hashlib.sha256(b"".join(sorted(self.static_parts))).hexdigest()

    def encode(self):
        if not self.doc["nodes"]:
            raise ValueError("No display mesh")
        self.doc["buffers"] = [{"byteLength": len(self.binary)}]
        meta = json.dumps(self.doc, separators=(",", ":")).encode()
        meta += b" " * (-len(meta) % 4)
        return (struct.pack("<4sIIII", b"glTF", 2, 28 + len(meta) + len(self.binary), len(meta), 0x4E4F534A)
                + meta + struct.pack("<I4s", len(self.binary), b"BIN\0") + self.binary)


def read_bundle(root, row):
    digest, size = row
    if len(digest) != 32 or any(char not in "0123456789abcdef" for char in digest):
        raise ValueError("Invalid bundle address")
    data = (root / digest[0] / digest[1] / (digest + ".ys")).read_bytes()
    offset = data.find(b"UnityFS", 0, 64)
    if offset < 0 or any(data[:offset]) or len(data) != size:
        raise ValueError("Incompatible bundle header or size")
    return UnityPy.load(data[offset:])


def cab_from_unityfs(source):
    """Read a CAB name from UnityFS blocks-info without loading the bundle.

    The hash index's filenames do not preserve a Unity external reference's CAB
    name.  UnityFS stores the directory table in compressed blocks-info, often at
    EOF, so a raw header string search is neither complete nor trustworthy.
    """
    with source.open("rb") as handle:
        prefix = handle.read(256)
        start = prefix.find(b"UnityFS")
        if start < 0:
            return None
        cursor = start + 12  # signature including NUL + format version
        for _ in range(2):  # Unity version and revision NUL-terminated strings
            end = prefix.find(b"\0", cursor)
            if end < 0:
                return None
            cursor = end + 1
        if cursor + 20 > len(prefix):
            return None
        bundle_size, compressed_size, uncompressed_size, flags = struct.unpack_from(
            ">QIII", prefix, cursor
        )
        header_end = cursor + 20
        if flags & 0x80:
            info_offset = start + bundle_size - compressed_size
        else:
            # Alignment is relative to the UnityFS payload, which can itself have
            # a small zero-byte prefix in this client's cached .ys file.
            version = struct.unpack_from(">I", prefix, start + 8)[0]
            info_offset = start + ((header_end - start + 15) & ~15) if version >= 7 else header_end
        handle.seek(info_offset)
        compressed = handle.read(compressed_size)
    compression = flags & 0x3F
    if compression == 0:
        info = compressed
    elif compression in (2, 3):
        info = lz4.block.decompress(compressed, uncompressed_size=uncompressed_size)
    else:
        return None
    # blocks-info starts with an MD5 hash, followed by block records and the
    # directory table.  CAB appears in a directory path, never in asset payload.
    if len(info) < 20:
        return None
    block_count = struct.unpack_from(">I", info, 16)[0]
    cursor = 20 + block_count * 10
    if cursor + 4 > len(info):
        return None
    directory_count = struct.unpack_from(">I", info, cursor)[0]
    cursor += 4
    for _ in range(directory_count):
        if cursor + 20 > len(info):
            return None
        cursor += 20  # offset (Q), size (Q), flags (I)
        end = info.find(b"\0", cursor)
        if end < 0:
            return None
        match = CAB_NAME.search(info[cursor:end])
        if match:
            return match.group().decode("ascii").lower()
        cursor = end + 1
    return None


class BundleResolver:
    """Resolve Unity external CAB references through the hashed game asset index."""

    def __init__(self, root, index, cab_cache=None, legacy_cab_cache=None, scan_cabs=True):
        self.root = root
        self.index = index
        self.cab_cache = cab_cache
        self.cache_loaded_from_disk = False
        self.cache_refreshed = False
        self.paths_by_cab = self.cached_cab_paths(legacy_cab_cache) if scan_cabs else {}
        self.bundles = {}
        self.files = {}

    def cached_cab_paths(self, legacy_cab_cache):
        for candidate in (self.cab_cache, legacy_cab_cache):
            if not candidate:
                continue
            try:
                cached = json.loads(candidate.read_bytes())["paths_by_cab"]
                if not isinstance(cached, dict):
                    continue
                paths = {cab: path for cab, path in cached.items() if path in self.index}
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if paths:
                self.cache_loaded_from_disk = True
                if candidate != self.cab_cache:
                    self.save_cab_cache(paths)
                return paths
        paths = self.cab_paths()
        self.save_cab_cache(paths)
        return paths

    def save_cab_cache(self, paths):
        if self.cab_cache:
            self.cab_cache.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(self.cab_cache.parent, self.cab_cache.name,
                         json.dumps({"paths_by_cab": paths}, separators=(",", ":")).encode())

    def refresh_cached_cab_paths(self):
        """Retry once for a stale on-disk cache after a client download completes."""
        if not self.cache_loaded_from_disk or self.cache_refreshed:
            return
        self.paths_by_cab = self.cab_paths()
        self.save_cab_cache(self.paths_by_cab)
        self.cache_refreshed = True

    def cab_paths(self):
        paths = {}
        for path, row in self.index.items():
            if not path.startswith("comchar/"):
                continue
            digest, _ = row
            source = self.root / digest[0] / digest[1] / f"{digest}.ys"
            try:
                cab = cab_from_unityfs(source)
            except (OSError, EOFError, ValueError, struct.error, lz4.block.LZ4BlockError):
                # The local client may omit an optional comchar asset.  Do not make
                # unrelated models fail at indexing time; an actual reference emits
                # its CAB name through the normal per-model failure report.
                continue
            if cab:
                paths.setdefault(cab, path)
        return paths

    @staticmethod
    def cab_name(path):
        match = CAB_NAME.search(path.encode("ascii", "ignore"))
        if not match:
            raise KeyError(f"No CAB name in external reference: {path}")
        return match.group().decode("ascii").lower()

    def bundle(self, path):
        if path not in self.bundles:
            self.bundles[path] = read_bundle(self.root, self.index[path])
            for asset in self.bundles[path].assets:
                self.files[asset.name.lower()] = asset
        return self.bundles[path]

    def file_for_cab(self, cab):
        cab = cab.lower()
        if cab not in self.paths_by_cab:
            self.refresh_cached_cab_paths()
        if cab not in self.files:
            self.bundle(self.paths_by_cab[cab])
        return self.files[cab]

    def resolve(self, ref):
        file = ref.assetsfile
        if ref.m_FileID:
            external = file.externals[ref.m_FileID - 1]
            file = self.file_for_cab(self.cab_name(external.path))
        return file.objects[ref.m_PathID].read()

    def clear_loaded(self):
        """Release per-model UnityFS objects; the lightweight CAB map remains."""
        self.bundles.clear()
        self.files.clear()


def prefab_candidates(index, catalog, skin_map):
    """Return model -> best source per base/naive version for catalog heroes."""
    candidates = defaultdict(dict)
    for path in index:
        paired = PAIRED_PREFAB.fullmatch(path)
        if paired:
            model = int(paired["model"])
            if PAIRED_PARTNERS.get(model) == int(paired["partner"]) and str(model) in skin_map:
                candidates[model]["pair"] = path
            continue
        match = PREFAB_NAME.match(path)
        if not match:
            continue
        model = int(match["model"])
        hero = skin_map.get(str(model))
        if hero is None or str(hero) not in catalog:
            continue
        version = "naive" if match["naive"] else "base"
        candidates[model].setdefault(version, {})[match["kind"]] = path
    return candidates


def animator_paths(transform, prefix, paths):
    name = transform.m_GameObject.read().m_Name
    path = f"{prefix}/{name}" if prefix else name
    paths[path] = transform
    for child in transform.m_Children:
        animator_paths(child.read(), path, paths)


def add_ui_animations(glb, prefab, resolve, fallback_avatar=None, target=None):
    """Attach only continuous clips directly selected by this UI prefab's controller."""
    seen = set()
    added = False
    for obj in prefab.objects:
        if obj.type.name != "Animator":
            continue
        animator = obj.read()
        if not animator.m_Controller.m_PathID:
            continue
        try:
            avatar = resolve(animator.m_Avatar) if animator.m_Avatar.m_PathID else fallback_avatar
            if avatar is None:
                continue
            controller = resolve(animator.m_Controller)
            if target is None:
                root = animator.m_GameObject.read().m_Component[0].component.read()
                glb.add_hierarchy(root)
                paths = {}
                for child in root.m_Children:
                    animator_paths(child.read(), "", paths)
            else:
                root, paths = target
                glb.add_hierarchy(root)
            for reference in getattr(controller, "m_AnimationClips", ()):
                clip = resolve(reference)
                key = clip.object_reader.path_id
                if key in seen or clip.m_MuscleClip.m_StopTime <= 0:
                    continue
                seen.add(key)
                added = glb.add_streamed_animation(clip, avatar, paths) or added
        except (AttributeError, IndexError, KeyError, TypeError, ValueError, struct.error):
            # An override controller, null reference, malformed clip, or an
            # unsupported curve must not prevent the static preview export.
            continue
    return added


def add_display_default_pose(glb, prefab, resolve, fallback_avatar=None, target=None):
    """Bake the display controller's actual default zero-duration pose once."""
    for obj in prefab.objects:
        if obj.type.name != "Animator":
            continue
        try:
            animator = obj.read()
            avatar = resolve(animator.m_Avatar) if animator.m_Avatar.m_PathID else fallback_avatar
            if avatar is None or not animator.m_Controller.m_PathID:
                continue
            controller = resolve(animator.m_Controller)
            state_machine = controller.object_reader.read_typetree()["m_Controller"]["m_StateMachineArray"][0]["data"]
            state = state_machine["m_StateConstantArray"][state_machine["m_DefaultState"]]["data"]
            clip_id = state["m_BlendTreeConstantArray"][0]["data"]["m_NodeArray"][0]["data"]["m_ClipID"]
            clip = resolve(controller.m_AnimationClips[clip_id])
            if clip.m_MuscleClip.m_StopTime != 0:
                continue
            if target is None:
                root = animator.m_GameObject.read().m_Component[0].component.read()
                glb.add_hierarchy(root)
                paths = {}
                for child in root.m_Children:
                    animator_paths(child.read(), "", paths)
            else:
                _, paths = target
            if glb.apply_static_pose(clip, avatar, paths):
                return True
        except (AttributeError, IndexError, KeyError, TypeError, ValueError, struct.error):
            continue
    return False


def paired_animation_paths(paths, partner):
    """Alias only the paired rig's prefixed paths to its standalone Avatar paths."""
    prefix = str(partner)[:4]
    full = str(partner)
    aliases = dict(paths)
    for path, transform in paths.items():
        parts = path.split("/")
        if not any(part.lower().startswith(prefix) for part in parts):
            continue
        aliases["/".join(part[len(full):] if part.lower().startswith(full)
                           else part[len(prefix):] if part.lower().startswith(prefix) else part
                           for part in parts)] = transform
    return aliases


def add_paired_ui_stand(glb, resolver, prefab, model):
    """Merge the partner's authored idle into the official paired preview clip."""
    partner = PAIRED_PARTNERS.get(model)
    if not partner:
        return False
    source_path = f"comchar/char/{partner}ui_tpose.ys"
    if source_path not in resolver.index:
        return False
    try:
        _, paths = ui_animation_paths(prefab)
        aliases = paired_animation_paths(paths, partner)
        partner_prefab = resolver.bundle(source_path)
        for obj in partner_prefab.objects:
            if obj.type.name != "Animator":
                continue
            animator = obj.read()
            if not animator.m_Avatar.m_PathID or not animator.m_Controller.m_PathID:
                continue
            avatar = resolver.resolve(animator.m_Avatar)
            controller = resolver.resolve(animator.m_Controller)
            for reference in getattr(controller, "m_AnimationClips", ()):
                clip = resolver.resolve(reference)
                if clip.m_Name != "ui_stand" or clip.m_MuscleClip.m_StopTime <= 0:
                    continue
                paths_by_hash = dict(avatar.m_TOS)
                bound = {paths_by_hash.get(binding.path) for binding in clip.m_ClipBindingConstant.genericBindings
                         if binding.typeID == 4 and binding.path in paths_by_hash}
                overlap = sum(path in aliases for path in bound)
                # The paired costume legitimately omits five optional corrective
                # bones; all display-bearing bones still have authored targets.
                if bound and overlap * 100 >= len(bound) * 95:
                    return glb.add_streamed_animation(clip, avatar, aliases, "ui_stand", merge=True)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, struct.error):
        return False
    return False


def loaded_avatar(resolver, name):
    """Find an exact UI Avatar already loaded from this model's art bundle."""
    for bundle in resolver.bundles.values():
        for obj in bundle.objects:
            if obj.type.name == "Avatar":
                avatar = obj.read()
                if avatar.m_Name == name:
                    return avatar
    return None


def ui_animation_paths(prefab):
    """Find the displayed prefab's hierarchy by the Animator owning it."""
    for obj in prefab.objects:
        if obj.type.name != "Animator":
            continue
        animator = obj.read()
        root = animator.m_GameObject.read().m_Component[0].component.read()
        paths = {}
        for child in root.m_Children:
            animator_paths(child.read(), "", paths)
        if paths:
            return root, paths
    raise ValueError("model has no animation hierarchy")


def battle_motion_clips(resolver, model, prefab, wanted=None):
    """Yield exact-ID battle clips that can map onto this UI prefab's skeleton."""
    battle_path = f"comchar/char/{model}_tpose.ys"
    if battle_path not in resolver.index:
        return {}
    requested = ({wanted} if isinstance(wanted, str) else set(wanted)) if wanted else None
    root, paths = ui_animation_paths(prefab)
    battle = resolver.bundle(battle_path)
    found = {}
    for obj in battle.objects:
        if obj.type.name != "Animator":
            continue
        animator = obj.read()
        if not animator.m_Avatar.m_PathID or not animator.m_Controller.m_PathID:
            continue
        try:
            avatar = resolver.resolve(animator.m_Avatar)
            controller = resolver.resolve(animator.m_Controller)
            tos = dict(avatar.m_TOS)
            for reference in getattr(controller, "m_AnimationClips", ()):
                clip = resolver.resolve(reference)
                if requested is not None and clip.m_Name not in requested:
                    continue
                if clip.m_Name in found or clip.m_MuscleClip.m_StopTime <= 0:
                    continue
                bindings = getattr(getattr(clip, "m_ClipBindingConstant", None), "genericBindings", ())
                overlap = {tos.get(binding.path) for binding in bindings
                           if binding.typeID == 4 and binding.path in tos}
                curve_count = clip.m_MuscleClip.m_Clip.data.m_StreamedClip.curveCount
                if curve_count and "root/Bip001" in overlap and len(overlap & paths.keys()) > 1:
                    found[clip.m_Name] = (clip, avatar, root, paths)
                if requested is not None and requested <= found.keys():
                    return found
        except (AttributeError, IndexError, KeyError, TypeError, ValueError, struct.error):
            continue
    return found


def form_name_matches(name, pattern):
    return name == pattern[1:] if pattern.startswith("=") else name.startswith(pattern)


def renderer_form_state(renderer, form):
    """Return whether a renderer belongs in a verified alternate form."""
    owner = renderer.m_GameObject.read()
    if not renderer.m_Mesh.m_PathID:
        return False
    if not form:
        return owner.m_IsActive and renderer.m_Enabled
    name = owner.m_Name.lower()
    if any(form_name_matches(name, pattern) for pattern in form["disable"]):
        return False
    if any(form_name_matches(name, pattern) for pattern in form["enable"]):
        return owner.m_IsActive or form.get("allow_inactive", False)
    return owner.m_IsActive and renderer.m_Enabled


def game_object_transform(game_object):
    """Return a GameObject's Transform without assuming a component order."""
    for row in game_object.m_Component:
        component = row.component
        if component.type.name == "Transform":
            return component.read()
    return None


def active_transform(transform):
    """Whether this transform and every prefab ancestor are active."""
    while transform is not None:
        if not transform.m_GameObject.read().m_IsActive:
            return False
        transform = transform.m_Father.read() if transform.m_Father.m_PathID else None
    return True


def rendering_layer_mask(value):
    """Read Unity's RenderingLayerMask as an integer, or zero when absent."""
    mask = getattr(value, "m_RenderingLayerMask", None)
    bits = getattr(mask, "m_Bits", 0)
    return int(bits) if isinstance(bits, int) else 0


def renderer_has_mesh(renderer, game_object):
    """Support SkinnedMeshRenderer.m_Mesh and MeshRenderer's MeshFilter mesh."""
    mesh = getattr(renderer, "m_Mesh", None)
    if getattr(mesh, "m_PathID", 0):
        return True
    for row in game_object.m_Component:
        component = row.component
        if component.type.name == "MeshFilter":
            try:
                return bool(component.read().m_Mesh.m_PathID)
            except (AttributeError, IndexError, KeyError, TypeError, ValueError):
                return False
    return False


def sim_main_light(game_object):
    """Return verified SimMainLight shadow settings attached to this light object."""
    for row in game_object.m_Component:
        component = row.component
        if component.type.name != "MonoBehaviour":
            continue
        try:
            values = component.read_typetree()
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        # This field signature is specific to the client-side SimMainLight
        # component; do not mistake arbitrary MonoBehaviours for portrait lights.
        if "_castCharacterShadow" not in values:
            continue
        return values
    return None


def display_prefab_path(index, prefab_path):
    """Find the exact-version ui_display prefab corresponding to a UI source."""
    match = PREFAB_NAME.fullmatch(prefab_path)
    if not match:
        return prefab_path if "ui_display" in prefab_path else None
    version = "$naive" if match["naive"] else ""
    path = f"comchar/char/{match['model']}ui_display{version}.ys"
    return path if path in index else (prefab_path if match["kind"] == "display" else None)


def portrait_lighting(prefab, glb, source_path=None):
    """Extract the one active, character-layer SimMainLight Directional Light.

    A display prefab may contain unrelated disabled/template lights.  We only
    publish an unambiguous Directional Light carrying the SimMainLight shadow
    signature and sharing a rendering-layer bit with the visible character.
    """
    renderer_layers = set()
    for obj in prefab.objects:
        if obj.type.name not in ("SkinnedMeshRenderer", "MeshRenderer"):
            continue
        try:
            renderer = obj.read()
            owner = renderer.m_GameObject.read()
            transform = game_object_transform(owner)
            if (transform and active_transform(transform) and renderer.m_Enabled
                    and renderer_has_mesh(renderer, owner)):
                layer = rendering_layer_mask(renderer)
                if layer:
                    renderer_layers.add(layer)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            continue

    matching, unknown = [], []
    for obj in prefab.objects:
        if obj.type.name != "Light":
            continue
        try:
            light = obj.read()
            owner = light.m_GameObject.read()
            transform = game_object_transform(owner)
            sim = sim_main_light(owner)
            if (not transform or not active_transform(transform) or not light.m_Enabled
                    or light.m_Type != 1 or not sim):
                continue
            mask = rendering_layer_mask(light)
            # When both sides provide masks, non-overlap is affirmative proof
            # this is a different scene light rather than an unknown fallback.
            if mask and renderer_layers:
                if any(mask & layer for layer in renderer_layers):
                    matching.append((light, transform, sim))
                continue
            unknown.append((light, transform, sim))
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            continue
    # A missing layer mask is tolerable only when it is the lone otherwise
    # verified light. Multiple matching/unknown candidates stay ambiguous.
    if len(matching) == 1:
        light, transform, sim = matching[0]
    elif matching or len(unknown) != 1:
        return None
    else:
        light, transform, sim = unknown[0]

    # Unity's light beam follows local +Z. Convert the opposite (surface toward
    # light) world vector into the exporter’s glTF handedness, accounting for
    # arbitrary active parent transforms.
    matrix = glb.world_matrix(transform)
    direction = [matrix[0][2], -matrix[1][2], -matrix[2][2]]
    length = math.sqrt(sum(value * value for value in direction))
    if length <= 1e-8:
        return None
    color = light.m_Color
    result = {
        "keyDirection": [value / length for value in direction],
        "keyColor": [color.r, color.g, color.b],
        "source": "SimMainLight",
        "unityIntensity": light.m_Intensity,
    }
    if source_path:
        result["sourcePath"] = source_path
    if sim.get("_castCharacterShadow"):
        width, height = sim.get("_characterShadowWidth"), sim.get("_characterShadowHeight")
        if isinstance(width, (int, float)) and isinstance(height, (int, float)):
            result["characterShadowWidth"] = width
            result["characterShadowHeight"] = height
    return result


def portrait_display_tonemapping(resolver):
    """Read the verified X100 hero-display post-process settings once per run."""
    if hasattr(resolver, "portrait_display_tonemapping"):
        return dict(resolver.portrait_display_tonemapping)
    result = {}
    path = "comeffect/levels/x100.ys"
    if path in resolver.index:
        try:
            # Do not filter GameObject active state: the scene root is inactive
            # in the serialized asset and is activated by the game on entry.
            for obj in resolver.bundle(path).objects:
                if obj.type.name != "MonoBehaviour":
                    continue
                values = obj.read_typetree()
                if values.get("m_Enabled", True) and all(name in values for name in
                        ("skyColor", "equatorColor", "groundColor", "reflectionMap")):
                    environment = {}
                    for key in ("sky", "equator", "ground"):
                        color = values[key + "Color"]
                        rgb = [color.get(channel) for channel in "rgb"] if isinstance(color, dict) else []
                        if len(rgb) == 3 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in rgb):
                            environment[key] = rgb
                    if len(environment) == 3:
                        result["displayEnvironment"] = environment
                if not values.get("_tonemapping"):
                    continue
                exposure = values.get("_exposure")
                contrast = values.get("_contrast")
                threshold = values.get("_threshold")
                if all(isinstance(value, (int, float)) and math.isfinite(value)
                       for value in (exposure, contrast, threshold)):
                    result.update({
                        "displayExposure": exposure,
                        "displayContrast": contrast,
                        "displayThreshold": threshold,
                    })
        except (AttributeError, IndexError, KeyError, OSError, TypeError, ValueError, struct.error):
            pass
    resolver.portrait_display_tonemapping = result
    return dict(result)


def form_prefab_path(form, base_path):
    variant = "$naive" if base_path.endswith("$naive.ys") else ""
    return f"comchar/char/{int(form['source_model'])}_tpose{variant}.ys"


def available_forms(prefab, model, form_catalog, index, base_path, resolver=None):
    """Return only forms whose exact renderer layout exists in this prefab."""
    from character_weapon import (battle_prefab_path, equipped_form,
                                  has_active_weapon, renderer_visibility)

    entries = form_catalog.get(str(model), {})
    renderers = []
    for obj in prefab.objects:
        if obj.type.name != "SkinnedMeshRenderer":
            continue
        renderer = obj.read()
        owner = renderer.m_GameObject.read()
        renderers.append((owner.m_Name.lower(), bool(owner.m_IsActive), bool(renderer.m_Enabled)))
    forms = []
    for identifier, form in entries.items():
        if "source_model" in form:
            if form_prefab_path(form, base_path) in index:
                forms.append({"id": identifier, "label": form["label"]})
            continue
        required_enabled = form.get("required_enabled", ())
        required_disabled = form.get("required_disabled", ())
        if (all(any(active and enabled and form_name_matches(name, prefix) for name, active, enabled in renderers)
                for prefix in required_enabled)
                and all(any((not enabled or not active) and (active or form.get("allow_inactive"))
                            and form_name_matches(name, prefix) for name, active, enabled in renderers)
                        for prefix in required_disabled)):
            forms.append({"id": identifier, "label": form["label"]})
    # The paired 1054 display is an authored two-person reference pose.  Its
    # weapon nodes belong to both characters and must not become a generic
    # held-weapon option.  Battle tpose prefabs remain eligible when present.
    paired_display = bool(model in PAIRED_PARTNERS and "ui_display" in base_path)
    battle_path = battle_prefab_path(index, model, base_path)
    weapon_prefab = resolver.bundle(battle_path) if resolver and battle_path else prefab
    weapon_visibility = renderer_visibility(weapon_prefab.objects) if battle_path else {}
    if (not paired_display and battle_path and
            has_active_weapon(weapon_prefab.objects,
                              resolve=resolver.resolve if resolver else None,
                              visibility=weapon_visibility)):
        forms.append(equipped_form(source_path=battle_path))
    return forms


def export(resolver, prefab_path, hero, model=None, motion=None, form=None, motions=None):
    prefab = resolver.bundle(prefab_path)
    art_path = ART_ROOT + f"char/hero/{hero}.ys"
    if art_path in resolver.index:
        resolver.bundle(art_path)
    glb = Glb()
    if form:
        glb.doc["asset"]["extras"]["characterForm"] = form["id"]
    else:
        lighting = portrait_display_tonemapping(resolver)
        portrait_path = display_prefab_path(resolver.index, prefab_path)
        if portrait_path:
            try:
                lighting.update(portrait_lighting(resolver.bundle(portrait_path), glb, portrait_path) or {})
            except (AttributeError, IndexError, KeyError, OSError, TypeError, ValueError, struct.error):
                # A partial client, nonstandard display hierarchy, or ambiguous
                # character light does not invalidate verified X100 scene data.
                pass
        if lighting:
            glb.doc["asset"]["extras"]["portraitLighting"] = lighting
    ui_avatar = loaded_avatar(resolver, f"{model}ui@ui_standAvatar") if model else None
    alt_source = form and "source_model" in form
    weapon_only = bool(form and form.get("weapon_only"))
    from character_weapon import (is_weapon_name, iter_weapon_renderers, mesh_pointer,
                                  renderer_visibility, select_weapon_renderers,
                                  weapon_node_metadata)
    selected_weapon_objects = set()
    selected_weapon_states = {}
    weapon_visibility = {}
    if weapon_only:
        weapon_visibility = renderer_visibility(prefab.objects)
        selected_entries = select_weapon_renderers(
            iter_weapon_renderers(prefab.objects,
                                  resolve=resolver.resolve,
                                  visibility=weapon_visibility))
        selected_weapon_objects = {id(obj) for obj, _renderer, _owner in selected_entries}
        selected_weapon_states = {
            id(obj): weapon_node_metadata(owner, obj, weapon_visibility)
            for obj, _renderer, owner in selected_entries
        }
        if weapon_visibility:
            glb.doc["asset"]["extras"]["weaponVisibility"] = {
                "renderers": [
                    dict(state, pathId=int(path_id))
                    for path_id, state in sorted(weapon_visibility.items())
                ]
            }
    paired_display = bool(model in PAIRED_PARTNERS and "ui_display" in prefab_path)
    posed = (add_display_default_pose(glb, prefab, resolver.resolve, ui_avatar)
             if paired_display and not alt_source else False)
    if posed:
        glb.doc["asset"]["extras"]["restPose"] = "pose0"
    added = False if (alt_source or weapon_only) else add_ui_animations(glb, prefab, resolver.resolve, ui_avatar)
    if not added and not posed and prefab_path.endswith("ui_display$naive.ys") and model:
        tpose_path = f"comchar/char/{model}ui_tpose.ys"
        if tpose_path in resolver.index:
            try:
                target = ui_animation_paths(prefab)
                added = add_ui_animations(glb, resolver.bundle(tpose_path), resolver.resolve, ui_avatar, target) or added
            except (AttributeError, IndexError, KeyError, TypeError, ValueError, struct.error):
                pass
    if added and model in PAIRED_PARTNERS and not posed:
        add_paired_ui_stand(glb, resolver, prefab, model)
    selected_motions = tuple(motions or (() if motion is None else (motion,)))
    if (alt_source or weapon_only) and form.get("idle") and form["idle"] not in selected_motions:
        selected_motions = (form["idle"], *selected_motions)
    if selected_motions:
        if len(set(selected_motions)) != len(selected_motions):
            raise ValueError("motion list contains a duplicate name")
        clips = battle_motion_clips(resolver, model, prefab, selected_motions)
        missing = next((name for name in selected_motions if name not in clips), None)
        if missing:
            raise ValueError("motion is not available for this exact model")
        from character_motion_audio import motion_audio_events
        for selected_motion in selected_motions:
            clip, avatar, root, paths = clips[selected_motion]
            glb.add_hierarchy(root)
            if not glb.add_streamed_animation(clip, avatar, paths, f"battle/{selected_motion}"):
                raise ValueError("motion has no usable curves for this model")
            try:
                timeline_model = model
                if str(model) != str(hero) and f"combattle/timeline/{model}_timeline.ys" not in resolver.index:
                    # Several costumes reference exactly the same Unity clip as the
                    # default outfit. Only then reuse its original sound timeline.
                    shared = battle_motion_clips(resolver, hero, prefab, selected_motion).get(selected_motion)
                    if shared:
                        original = shared[0].object_reader
                        selected = clip.object_reader
                        if original.assets_file.name == selected.assets_file.name and original.path_id == selected.path_id:
                            timeline_model = hero
                events = motion_audio_events(resolver, timeline_model, clip)
            except (OSError, KeyError, ValueError, TypeError, AttributeError, IndexError, struct.error):
                events = []
            if events:
                glb.doc["animations"][-1]["extras"] = {"audioEvents": events}
    for obj in prefab.objects:
        if (weapon_only and obj.type.name in ("MeshRenderer", "SkinnedMeshRenderer")):
            renderer = obj.read()
            owner = renderer.m_GameObject.read()
            if is_weapon_name(owner.m_Name):
                if id(obj) not in selected_weapon_objects:
                    continue
                if not owner.m_IsActive or not renderer.m_Enabled:
                    continue
                if obj.type.name == "MeshRenderer":
                    mesh = mesh_pointer(owner)
                    if mesh is not None:
                        glb.add_renderer(renderer, resolver.resolve, rigid_mesh=mesh)
                else:
                    glb.add_renderer(renderer, resolver.resolve)
                state = selected_weapon_states.get(id(obj))
                if state:
                    transform = owner.m_Component[0].component.read()
                    glb.transform_node(transform).setdefault("extras", {})["studioWeapon"] = state
                continue
        if alt_source and obj.type.name == "MeshRenderer":
            renderer = obj.read()
            owner = renderer.m_GameObject.read()
            if owner.m_IsActive and renderer.m_Enabled and owner.m_Name in form.get("weapon_meshes", ()):
                for component in owner.m_Component:
                    if component.component.type.name == "MeshFilter":
                        mesh = component.component.read().m_Mesh
                        if mesh.m_PathID:
                            glb.add_renderer(renderer, resolver.resolve, rigid_mesh=mesh, glow=owner.m_Name.endswith("_fx"))
                        break
            continue
        if obj.type.name != "SkinnedMeshRenderer":
            continue
        renderer = obj.read()
        owner = renderer.m_GameObject.read()
        if not renderer_form_state(renderer, None if (alt_source or weapon_only) else form):
            continue
        if owner.m_Name.lower().startswith("weapon"):
            continue
        mask_joint = form.get("mask_joints", {}).get(owner.m_Name) if form else None
        glb.add_renderer(renderer, resolver.resolve, mask_joint=mask_joint)
        if form and owner.m_Name in form.get("mask_meshes", ()):
            node = glb.transform_node(owner.m_Component[0].component.read())
            if "mesh" in node:
                node.setdefault("extras", {})["studioAccessory"] = "mask"
    return glb.encode(), glb.semantic_digest()


def atomic_write(output, name, data):
    temporary_name = None
    try:
        with tempfile.NamedTemporaryFile(dir=output, delete=False) as temporary:
            temporary_name = Path(temporary.name)
            temporary.write(data)
            temporary.flush()
            os.fsync(temporary.fileno())
        temporary_name.replace(output / name)
    except BaseException:
        if temporary_name:
            temporary_name.unlink(missing_ok=True)
        raise


def atomic_copy(source, output, name):
    temporary_name = None
    try:
        with source.open("rb") as reader, tempfile.NamedTemporaryFile(dir=output, delete=False) as temporary:
            temporary_name = Path(temporary.name)
            # GLBs regularly contain multi-megabyte embedded textures.  The
            # stdlib's default 64 KiB copy blocks add avoidable Python loop and
            # syscall overhead when pre-cache is reusing an existing model.
            shutil.copyfileobj(reader, temporary, length=1024 * 1024)
            temporary.flush()
            os.fsync(temporary.fileno())
        temporary_name.replace(output / name)
    except BaseException:
        if temporary_name:
            temporary_name.unlink(missing_ok=True)
        raise


def portrait_png(resolver, hero):
    """Return only the official, exact-ID medium character portrait as PNG."""
    if not PORTRAIT_ID.fullmatch(hero):
        return None
    path = f"textureconfig/character/mediumicon/{hero}.ys"
    if path not in resolver.index:
        return None
    bundle = resolver.bundle(path)
    for obj in bundle.objects:
        if obj.type.name != "Texture2D":
            continue
        texture = obj.read()
        # The bundle path and object name must both name the requested hero.  This
        # deliberately rejects a misplaced or shared texture instead of guessing.
        if texture.m_Name != hero:
            continue
        image = texture.image
        width, height = image.size
        if width <= 0 or width != height:
            continue
        if width > 140:
            image.thumbnail((140, 140), Image.Resampling.LANCZOS)
        output = BytesIO()
        image.save(output, format="PNG")
        return output.getvalue()
    return None


def export_portraits(root, index, output, heroes):
    """Atomically cache a small batch of exact official character portraits."""
    output.mkdir(parents=True, exist_ok=True)
    resolver = BundleResolver(root, index, scan_cabs=False)
    found = []
    missing = []
    try:
        for hero in dict.fromkeys(heroes):
            try:
                data = portrait_png(resolver, hero)
            except (OSError, EOFError, KeyError, ValueError, TypeError, IndexError, struct.error):
                data = None
            if data is None:
                missing.append(hero)
            else:
                atomic_write(output, f"{hero}.png", data)
                found.append(hero)
            resolver.clear_loaded()
    finally:
        resolver.clear_loaded()
    return {"portraits": found, "missing": missing}


def valid_glb(path):
    """Accept only complete GLB v2 files before reusing an existing preview."""
    try:
        size = path.stat().st_size
        if size < 20:
            return False
        with path.open("rb") as stream:
            magic, version, declared_size = struct.unpack("<4sII", stream.read(12))
        return magic == b"glTF" and version == 2 and declared_size == size
    except OSError:
        return False


def model_prefab_path(options, key):
    """Choose the same base/naive prefab used by the single-model exporter."""
    match = MODEL_KEY.fullmatch(key)
    if not match:
        raise ValueError("model key must be digits or digits-naive")
    model = int(match["model"])
    naive = bool(match["naive"])
    if model not in options:
        raise ValueError("model is not available in this client catalog")
    sources = options[model]
    if not naive:
        # 1054's official display prefab carries the authored two-person pose.
        # Its linked tpose places the two rigs three units apart for editing.
        path = ((sources.get("base", {}).get("display") if model in PAIRED_PARTNERS else None)
                or sources.get("pair") or sources.get("base", {}).get("tpose")
                or sources.get("base", {}).get("display"))
        if not path:
            raise ValueError("model has no usable base prefab")
        return model, path
    naive_sources = sources.get("naive", {})
    path = ((naive_sources.get("display") if model in PAIRED_PARTNERS else None)
            or naive_sources.get("tpose") or naive_sources.get("display"))
    if not path:
        raise ValueError("model has no naive prefab")
    return model, path


def selected_form(resolver, prefab_path, model, form_catalog, identifier):
    """Resolve one verified form ID for the selected model prefab."""
    if not identifier:
        return None
    prefab = resolver.bundle(prefab_path)
    available = {form["id"] for form in available_forms(
        prefab, model, form_catalog, resolver.index, prefab_path, resolver=resolver)}
    if identifier not in available:
        raise ValueError("form is not available for this exact model")
    if identifier == "equipped":
        from character_weapon import battle_prefab_path, equipped_form
        source_path = battle_prefab_path(resolver.index, model, prefab_path)
        if not source_path:
            raise ValueError("model has no exact battle weapon prefab")
        source_prefab = resolver.bundle(source_path)
        clips = battle_motion_clips(resolver, model, source_prefab)
        idle = next((name for name in ("stand_battle", "stand") if name in clips), None)
        return equipped_form(source_path=source_path, idle=idle)
    return {"id": identifier, **form_catalog[str(model)][identifier]}


def export_model_key(resolver, options, skin_map, output, key, motion=None, form_catalog=None, form=None, motions=None):
    """Export exactly one visible model key and return its GLB bytes.

    Unlike the full rebuild, this on-demand path deliberately exports a requested
    naive prefab even if it looks identical to its base.  Unknown client indexes
    expose actual ``$naive`` prefabs directly, and the viewer must be able to
    inspect them without loading a second prefab just to deduplicate them.
    """
    model, prefab_path = model_prefab_path(options, key)
    hero = str(skin_map[str(model)])
    form = selected_form(resolver, prefab_path, model, form_catalog or {}, form)
    if form and "source_model" in form:
        prefab_path = form_prefab_path(form, prefab_path)
        model = form["source_model"]
    elif form and form.get("battle_source"):
        prefab_path = form["battle_source"]
    data, _ = export(resolver, prefab_path, hero, model, motion=motion, form=form, motions=motions)
    return data


def validate_model_key(options, key):
    match = MODEL_KEY.fullmatch(key)
    if not match:
        raise ValueError("model key must be digits or digits-naive")
    if int(match["model"]) not in options:
        raise ValueError("model is not available in this client catalog")


def cached_form_filename(key, form=None):
    if form is None:
        return f"{key}.glb"
    if not re.fullmatch(r"[A-Za-z0-9_-]+", form):
        raise ValueError("form ID is not safe for a cache filename")
    return f"{key}-{form}.glb"


def cache_receipt(directory, key):
    """Read a protocol-owned completed-form receipt, never an inferred list."""
    try:
        receipt = json.loads((directory / f"{key}.cache.json").read_bytes())
    except (OSError, ValueError, TypeError):
        return None
    forms = receipt.get("forms") if isinstance(receipt, dict) else None
    if not isinstance(forms, list) or any(not isinstance(form, str)
                                          or not re.fullmatch(r"[A-Za-z0-9_-]+", form)
                                          for form in forms):
        return None
    return list(dict.fromkeys(forms))


def cache_file_in(directory, key, form=None, legacy_forms=False):
    filename = cached_form_filename(key, form)
    return (directory / "战斗形态" / form / filename
            if legacy_forms and form is not None else directory / filename)


def complete_cache_receipt(directory, key, legacy_forms=False):
    """Return the receipt only when every referenced GLB is complete."""
    forms = cache_receipt(directory, key)
    if forms is None or not valid_glb(cache_file_in(directory, key)):
        return None
    if all(valid_glb(cache_file_in(directory, key, form, legacy_forms))
           or (legacy_forms and valid_glb(cache_file_in(directory, key, form)))
           for form in forms):
        return forms
    return None


def reusable_cache_file(directory, key, form=None):
    """Find a complete reusable GLB in current-flat or legacy form layout."""
    if not directory:
        return None
    direct = cache_file_in(directory, key, form)
    if valid_glb(direct):
        return direct
    if form is not None:
        legacy = cache_file_in(directory, key, form, legacy_forms=True)
        if valid_glb(legacy):
            return legacy
    return None


def cache_model_forms(get_resolver, options, skin_map, form_catalog, output, key, reuse_directory=None):
    """Cache a base preview plus every verified form and write its completion receipt.

    The base readiness event deliberately precedes the potentially slower form
    lookup/conversion.  A form error leaves that usable base in place but never
    writes a receipt which could falsely make the outer cache look complete.
    """
    def ensure(form=None):
        filename = cached_form_filename(key, form)
        destination = output / filename
        if valid_glb(destination):
            return
        reusable = reusable_cache_file(reuse_directory, key, form)
        if reusable:
            atomic_copy(reusable, output, filename)
            return
        data = export_model_key(get_resolver(), options, skin_map, output, key,
                                form_catalog=form_catalog, form=form)
        atomic_write(output, filename, data)

    # A same-version receipt permits a synthetic/client-light smoke source to
    # reuse exactly the former verified form set without opening Unity assets.
    forms = complete_cache_receipt(output, key)
    if forms is None and reuse_directory:
        forms = complete_cache_receipt(reuse_directory, key, legacy_forms=True)
    ensure()
    print(json.dumps({"baseReady": key}, ensure_ascii=True, separators=(",", ":")), flush=True)
    if forms is None:
        model, prefab_path = model_prefab_path(options, key)
        prefab = get_resolver().bundle(prefab_path)
        forms = [form["id"] for form in available_forms(
            prefab, model, form_catalog, get_resolver().index, prefab_path, resolver=get_resolver())]
    failures = []
    for form in forms:
        try:
            ensure(form)
        except (KeyError, ValueError, OSError, TypeError, IndexError, NotImplementedError, struct.error) as error:
            failures.append(f"{form}: {error}")
    receipt = output / f"{key}.cache.json"
    if failures:
        receipt.unlink(missing_ok=True)
        raise ValueError("; ".join(failures))
    atomic_write(output, receipt.name, json.dumps({"forms": forms}, ensure_ascii=True,
                                                   separators=(",", ":")).encode("ascii"))
    return forms


def run_model_stream(root, index, options, skin_map, form_catalog, output, cab_cache, reuse_directory,
                     reuse_cab_cache=None):
    """Serve cached model families from stdin using an ASCII NDJSON protocol."""
    resolver = None

    def get_resolver():
        nonlocal resolver
        if resolver is None:
            legacy_directory = reuse_cab_cache or reuse_directory
            legacy_index = legacy_directory / "cab-index.json" if legacy_directory else None
            resolver = BundleResolver(root, index, cab_cache, legacy_index)
        return resolver

    for line in sys.stdin:
        key = line.strip()
        try:
            validate_model_key(options, key)
            cache_model_forms(get_resolver, options, skin_map, form_catalog, output, key, reuse_directory)
            result = {"key": key, "ok": True}
        except (KeyError, ValueError, OSError, TypeError, IndexError, NotImplementedError, struct.error) as error:
            print(f"export {key}: {error}", file=sys.stderr, flush=True)
            result = {"key": key, "ok": False, "error": str(error)}
        finally:
            if resolver:
                resolver.clear_loaded()
        print(json.dumps(result, ensure_ascii=True, separators=(",", ":")), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", type=Path, help="AetherGazer client directory")
    parser.add_argument("--output", type=Path,
                        default=Path(os.environ["LOCALAPPDATA"]) / "MasurcaRegulus/character-models")
    parser.add_argument("--skin-map", type=Path,
                        help="Optional model-ID to hero-ID mapping overriding character_outfits.json")
    parser.add_argument("--heroes", nargs="+", type=int,
                        help="Base hero IDs (exports their default and every mapped outfit)")
    parser.add_argument("--report", type=Path,
                        help="Write the final JSON export statistics to this path")
    parser.add_argument("--portrait-ids", nargs="+", metavar="HERO",
                        help="Cache exact official medium portraits for these four-digit hero IDs")
    parser.add_argument("--portrait-output", type=Path,
                        help="PNG cache directory used with --portrait-ids")
    parser.add_argument("--model-key",
                        help="Export only one model key, for example 1084 or 102201-naive")
    parser.add_argument("--list-motions", action="store_true",
                        help="Print exact-model battle motion names as one JSON array")
    parser.add_argument("--list-forms", action="store_true",
                        help="Print verified alternate character forms as one JSON array")
    parser.add_argument("--list-media", action="store_true",
                        help="Print exact-model motion and form metadata as one JSON object")
    parser.add_argument("--motion",
                        help="Append one exact-model battle motion as battle/NAME")
    parser.add_argument("--motions", nargs="+", metavar="NAME",
                        help="Append these exact-model battle motions in order")
    parser.add_argument("--form",
                        help="Export one verified alternate form ID")
    parser.add_argument("--cache-forms", action="store_true",
                        help="With --model-key, atomically cache its base and verified forms")
    parser.add_argument("--model-stream", action="store_true",
                        help="Read model keys from stdin and emit one ASCII JSON result per line")
    parser.add_argument("--cab-cache", type=Path,
                        help="Reusable CAB-to-asset-index cache for --model-key")
    parser.add_argument("--reuse-directory", type=Path,
                        help="Existing GLB directory to atomically reuse in --model-stream mode")
    parser.add_argument("--reuse-cab-cache", type=Path,
                        help="Earlier same-index cache directory whose CAB index may be reused")
    args = parser.parse_args()
    if args.portrait_ids and args.portrait_output is None:
        parser.error("--portrait-ids requires --portrait-output")
    if args.portrait_output and not args.portrait_ids:
        parser.error("--portrait-output requires --portrait-ids")
    if args.portrait_ids and (args.model_key or args.model_stream or args.heroes or args.report or args.cache_forms
                              or args.list_motions or args.list_forms or args.list_media
                              or args.motion or args.motions or args.form):
        parser.error("--portrait-ids cannot be combined with model export options")
    if args.model_key and args.model_stream:
        parser.error("--model-key and --model-stream cannot be combined")
    if args.cache_forms and not args.model_key:
        parser.error("--cache-forms requires --model-key")
    if (args.list_motions or args.list_forms or args.list_media or args.motion or args.motions or args.form) and not args.model_key:
        parser.error("--list-motions, --list-forms, --list-media, --motion, --motions, and --form require --model-key")
    if sum((args.list_motions, args.list_forms, args.list_media)) > 1:
        parser.error("only one of --list-motions, --list-forms, and --list-media may be used")
    if args.motion and args.motions:
        parser.error("--motion and --motions cannot be combined")
    if args.cache_forms and (args.list_motions or args.list_forms or args.list_media
                             or args.motion or args.motions or args.form):
        parser.error("--cache-forms cannot be combined with media, motion, or --form")
    if (args.list_motions or args.list_forms or args.list_media) and (args.motion or args.motions or (args.form and not args.list_media)):
        parser.error("listing media cannot be combined with --motion or --form")
    if args.reuse_directory and not (args.model_stream or args.cache_forms):
        parser.error("--reuse-directory requires --model-stream or --cache-forms")
    if args.reuse_cab_cache and not (args.model_stream or args.cache_forms):
        parser.error("--reuse-cab-cache requires --model-stream or --cache-forms")
    root = args.client / "AetherGazer_Data/StreamingAssets/Windows"
    rows = json.loads((root / "AssetHash_Info.bytes").read_bytes())
    if rows.get("buildCode") != 321:
        message = f"Note: resource build {rows.get('buildCode', 'unknown')}; parsing indexed UnityFS assets"
        print(message, file=sys.stderr, flush=True)
    UnityPy.config.FALLBACK_UNITY_VERSION = "2022.3.62f3c1"
    index = {path: (digest, int(size)) for path, digest, size in
             (row.split("|") for row in rows["assetHashList"])}
    if args.portrait_ids:
        heroes = list(dict.fromkeys(args.portrait_ids))
        if any(not PORTRAIT_ID.fullmatch(hero) for hero in heroes):
            parser.exit(1, "portrait: hero IDs must be four digits\n")
        try:
            print(json.dumps(export_portraits(root, index, args.portrait_output, heroes),
                             ensure_ascii=True, separators=(",", ":")), flush=True)
            return
        except (OSError, EOFError, KeyError, ValueError, TypeError, IndexError, struct.error) as error:
            parser.exit(1, f"portrait: {error}\n")
    catalog = json.loads(Path(__file__).with_name("character_names.json").read_bytes())
    outfits = json.loads(Path(__file__).with_name("character_outfits.json").read_bytes())
    form_catalog = json.loads(Path(__file__).with_name("character_forms.json").read_bytes())
    # Defaults are their own model IDs; the maintained outfit manifest supplies the
    # supported six-digit models.  An explicit map remains useful for research.
    skin_map = {hero: int(hero) for hero in catalog}
    skin_map.update({model: details["hero"] for model, details in outfits.items()})
    if args.skin_map:
        skin_map.update(json.loads(args.skin_map.read_bytes()))
    requested = {str(hero) for hero in args.heroes} if args.heroes else set(catalog)
    options = prefab_candidates(index, catalog, skin_map)
    if args.list_motions or args.list_forms or args.list_media:
        try:
            validate_model_key(options, args.model_key)
            model, prefab_path = model_prefab_path(options, args.model_key)
            resolver = BundleResolver(root, index, args.cab_cache)
            prefab = resolver.bundle(prefab_path)
            forms = available_forms(prefab, model, form_catalog, index, prefab_path, resolver=resolver)
            if args.form:
                form = selected_form(resolver, prefab_path, model, form_catalog, args.form)
                if "source_model" in form:
                    model = form["source_model"]
                    prefab = resolver.bundle(form_prefab_path(form, prefab_path))
                elif form.get("battle_source"):
                    prefab = resolver.bundle(form["battle_source"])
            if args.list_forms:
                result = forms
            else:
                motions = sorted(battle_motion_clips(resolver, model, prefab))
                result = {"motions": motions, "forms": forms} if args.list_media else motions
            print(json.dumps(result, ensure_ascii=True, separators=(",", ":")), flush=True)
            return
        except (KeyError, ValueError, OSError, TypeError, IndexError, NotImplementedError, struct.error) as error:
            parser.exit(1, f"media {args.model_key}: {error}\n")
    args.output.mkdir(parents=True, exist_ok=True)
    if args.model_stream:
        run_model_stream(root, index, options, skin_map, form_catalog, args.output,
                         args.cab_cache, args.reuse_directory, args.reuse_cab_cache)
        return
    if args.model_key:
        try:
            # Direct on-demand exports can reuse the CAB map generated by game
            # pre-cache.  This avoids scanning every downloaded character bundle
            # again before the first model is visible.
            legacy_directory = args.reuse_cab_cache or args.reuse_directory
            legacy_index = legacy_directory / "cab-index.json" if legacy_directory else None
            resolver = BundleResolver(root, index, args.cab_cache, legacy_index)
            if args.cache_forms:
                forms = cache_model_forms(lambda: resolver, options, skin_map, form_catalog,
                                          args.output, args.model_key, args.reuse_directory)
                print(json.dumps({"key": args.model_key, "ok": True, "forms": forms},
                                 ensure_ascii=True, separators=(",", ":")), flush=True)
                return
            data = export_model_key(resolver, options, skin_map, args.output, args.model_key,
                                    args.motion, form_catalog, args.form, args.motions)
            filename = f"{args.model_key}-{args.form}.glb" if args.form else f"{args.model_key}.glb"
            atomic_write(args.output, filename, data)
            print(f"{filename} {len(data)}", flush=True)
            return
        except (KeyError, ValueError, OSError, TypeError, IndexError, NotImplementedError) as error:
            parser.exit(1, f"export {args.model_key}: {error}\n")
    existing_defaults = sum((args.output / f"{hero}.glb").is_file() for hero in requested)
    resolver = BundleResolver(root, index)
    print(f"CAB index: {len(resolver.paths_by_cab)} comchar bundles; existing defaults: {existing_defaults}", flush=True)
    stats, failures, different, failure_models = Counter(), Counter(), {}, {}
    for model in sorted(options):
        hero = str(skin_map[str(model)])
        if hero not in requested:
            continue
        sources = options[model]
        normal_base = ((sources.get("base", {}).get("display") if model in PAIRED_PARTNERS else None)
                       or sources.get("pair") or sources.get("base", {}).get("tpose")
                       or sources.get("base", {}).get("display"))
        normal_data = normal_signature = None
        try:
            if not normal_base:
                failures["base: no usable prefab"] += 1
                continue
            normal_data, normal_signature = export(resolver, normal_base, hero, model)
            atomic_write(args.output, f"{model}.glb", normal_data)
            stats["base"] += 1
            naive_sources = sources.get("naive", {})
            naive_kind = "tpose" if naive_sources.get("tpose") else "display"
            naive_path = naive_sources.get(naive_kind)
            if not naive_path:
                continue
            # A display-only naive prefab must be judged against its display base,
            # not a tpose base whose pose/accessory hierarchy can differ by design.
            paired_base = sources.get("base", {}).get(naive_kind)
            if not paired_base:
                failures[f"naive: no matching base {naive_kind} prefab"] += 1
                continue
            if paired_base == normal_base:
                pair_data, pair_signature = normal_data, normal_signature
            else:
                pair_data, pair_signature = export(resolver, paired_base, hero, model)
            naive_data, naive_signature = export(resolver, naive_path, hero, model)
            filename = f"{model}-naive.glb"
            if pair_signature == naive_signature:
                stats["same_static_content"] += 1
                continue
            if paired_base != normal_base and model not in PAIRED_PARTNERS:
                # Keep an actual display-only pair in one pose/view.  Equal pairs
                # intentionally retain the normal tpose GLB written above.
                atomic_write(args.output, f"{model}.glb", pair_data)
            atomic_write(args.output, filename, naive_data)
            stats["naive"] += 1
            different[filename] = {"source": naive_path, "base_source": paired_base,
                                   "sha256": hashlib.sha256(naive_data).hexdigest(),
                                   "semantic_sha256": naive_signature}
        except (KeyError, ValueError, OSError, TypeError, IndexError, NotImplementedError) as error:
            reason = f"base/naive: {error}"
            failures[reason] += 1
            failure_models[str(model)] = reason
        finally:
            resolver.clear_loaded()
    summary = {"existing_defaults_before": existing_defaults, "generated": dict(stats),
               "failures": dict(failures), "failure_models": failure_models,
               "different_naive_samples": different}
    summary_json = json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True)
    print(summary_json, flush=True)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(summary_json + "\n", encoding="utf-8")
    if failures:
        raise SystemExit(f"Completed with {sum(failures.values())} skipped exports")


if __name__ == "__main__":
    main()
