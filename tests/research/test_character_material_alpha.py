"""Regression coverage for native character transparency and semantic identity."""

import sys
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "research"))
from export_character_models import Glb


class MaterialAlphaTests(unittest.TestCase):
    def export(self, floats, keywords=(), alpha=1, texture_present=True, outline_alpha=None,
               profile_error=False, base_color=True):
        image = Image.new("RGBA", (3, 1), (20, 30, 40, 255))
        image.putalpha(Image.frombytes("L", (3, 1), bytes([0, 96, 255])))
        texture = NS(image=image, object_reader=NS(assets_file=NS(name="asset"), path_id=1))
        slot = NS(m_Texture=NS(m_PathID=1))
        color = NS(r=1, g=1, b=1, a=alpha)
        colors = [("_Color", color)] if base_color else []
        if outline_alpha is not None:
            colors.append(("_OutlineColor", NS(r=0.2, g=0.3, b=0.4, a=outline_alpha)))
        props = NS(m_TexEnvs=[("_MainTex", slot)] if texture_present else [], m_Colors=colors,
                   m_Floats=list(floats.items()))
        material = NS(m_Name="fabric", m_SavedProperties=props, m_ValidKeywords=keywords,
                      object_reader=NS(assets_file=NS(name="asset"), path_id=2))
        glb = Glb()
        with patch("character_cel_material.preview_cel_profile", return_value={},
                   side_effect=ValueError if profile_error else None), \
             patch("character_cel_material.surface_maps", return_value=b""):
            index, signature = glb.material(material, lambda _: texture)
        entry = glb.doc["materials"][index]
        if texture_present:
            view = glb.doc["bufferViews"][glb.doc["images"][0]["bufferView"]]
            image = Image.open(BytesIO(glb.binary[view["byteOffset"]:view["byteOffset"] + view["byteLength"]]))
        else:
            image = None
        return entry, signature, image

    def test_legacy_transparent_and_opaque_shared_albedo(self):
        floats = {"_BlendSrc": 5, "_BlendDst": 10, "_CullMode": 2}
        blend, _, image = self.export(floats, ["TRANSPARENT_MODE"], 0.6)
        self.assertEqual(blend["alphaMode"], "BLEND")
        self.assertFalse(blend["doubleSided"])
        self.assertEqual(blend["pbrMetallicRoughness"]["baseColorFactor"][3], 0.6)
        self.assertEqual(image.getchannel("A").tobytes(), bytes([0, 96, 255]))
        opaque, _, image = self.export(floats)
        self.assertNotIn("alphaMode", opaque)
        self.assertEqual(image.mode, "RGB")

    def test_modern_double_sided_and_signature(self):
        floats = {"_CharacterSurface": 2, "_SrcBlend": 5, "_DstBlend": 10, "_Cull": 0}
        blend, signature, _ = self.export(floats)
        self.assertEqual(blend["alphaMode"], "BLEND")
        self.assertTrue(blend["doubleSided"])
        self.assertNotEqual(signature, self.export(floats, alpha=0.5)[1])
        self.assertNotEqual(signature, self.export({**floats, "_Cull": 2})[1])

    def test_cutout_mode_and_cutoff_affect_signature(self):
        floats = {"_CharacterSurface": 1, "_Cutoff": 0.3, "_Cull": 2}
        entry, signature, _ = self.export(floats)
        self.assertEqual(entry["alphaMode"], "MASK")
        self.assertFalse(entry["doubleSided"])
        self.assertNotEqual(signature, self.export({**floats, "_Cutoff": 0.7})[1])
        self.assertNotEqual(signature, self.export({"_CharacterSurface": 2, "_SrcBlend": 5,
                                                    "_DstBlend": 10, "_Cull": 2})[1])

    def test_authored_fabric_pass_and_outline_survive_without_texture(self):
        floats = {"_BlendSrc": 5, "_BlendDst": 10, "_ZTestMode": 3,
                  "_ZWriteForward": 0, "_ZWrite": 1, "_OutlineThickness": 0.003}
        args = dict(keywords=["TRANSPARENT_MODE"], texture_present=False, base_color=False,
                    outline_alpha=0.4, profile_error=True)
        entry, signature, _ = self.export(floats, **args)
        cel = entry["extras"]["studioCel"]
        self.assertEqual(cel, {"fabricDepthPrepass": True, "fabricOutlineThickness": 0.003,
                               "fabricOutlineOpacity": 0.4, "outlineColor": [0.2, 0.3, 0.4]})
        for key, value in (("_ZTestMode", 4), ("_ZWriteForward", 1), ("_ZWrite", 0)):
            other, other_signature, _ = self.export({**floats, key: value}, **args)
            self.assertNotIn("fabricDepthPrepass", other["extras"]["studioCel"])
            self.assertNotEqual(signature, other_signature)
        zero, other_signature, _ = self.export({**floats, "_OutlineThickness": 0}, **args)
        self.assertEqual(zero["extras"]["studioCel"]["fabricOutlineThickness"], 0)
        self.assertNotEqual(signature, other_signature)
        self.assertNotEqual(signature, self.export(floats, **{**args, "outline_alpha": 0.7})[1])

    def test_modern_blend_does_not_infer_legacy_fabric_pass(self):
        floats = {"_CharacterSurface": 2, "_SrcBlend": 5, "_DstBlend": 10,
                  "_ZTestMode": 3, "_ZWriteForward": 0, "_ZWrite": 1,
                  "_OutlineThickness": 0.003}
        entry, _, _ = self.export(floats, outline_alpha=0.4)
        self.assertNotIn("fabricDepthPrepass", entry.get("extras", {}).get("studioCel", {}))
        self.assertNotIn("fabricOutlineThickness", entry.get("extras", {}).get("studioCel", {}))


if __name__ == "__main__":
    unittest.main()
