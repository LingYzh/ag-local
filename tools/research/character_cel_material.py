"""Small authored cel-shading inputs for the offline viewer, alongside standard glTF PBR."""
import hashlib
from io import BytesIO
from statistics import median

from PIL import Image, ImageChops


_SRGB_TO_LINEAR_LUT = tuple(
    round((value / 255 / 12.92 if value / 255 <= 0.04045
           else ((value / 255 + 0.055) / 1.055) ** 2.4) * 255)
    for value in range(256)
)


def _texture_ref(slot):
    """Return a bound Unity Texture2D reference, or None for an unbound slot."""
    if slot is None:
        return None
    texture = getattr(slot, "m_Texture", None)
    return texture if texture is not None and getattr(texture, "m_PathID", 0) else None


def _texture_key(ref):
    assets = getattr(ref, "assetsfile", None)
    return (getattr(assets, "name", ""), getattr(ref, "m_FileID", 0),
            getattr(ref, "m_PathID", 0))


def _float_value(floats, name, default):
    try:
        return float(floats.get(name, default))
    except (TypeError, ValueError):
        return float(default)


def _color_value(colors, name, default):
    color = colors.get(name) if colors else None
    if color is None:
        return list(default)
    return [float(getattr(color, channel, fallback))
            for channel, fallback in zip(("r", "g", "b", "a"), default)]


def _color_space(texture):
    """Unity Texture2D.m_ColorSpace: 0 is linear, 1 is sRGB."""
    try:
        value = int(getattr(texture, "m_ColorSpace"))
    except (AttributeError, TypeError, ValueError):
        return None
    return value


def _texture_st(slot):
    """Unity TextureEnv scale/offset in glTF-friendly order."""
    scale = getattr(slot, "m_Scale", None)
    offset = getattr(slot, "m_Offset", None)
    try:
        return [float(scale.x), float(scale.y), float(offset.x), float(offset.y)]
    except (AttributeError, TypeError, ValueError):
        return [1.0, 1.0, 0.0, 0.0]


def _raw_texture(glb, prefix, ref, resolve):
    """Export a source texture once and retain its Unity color-space flag."""
    if ref is None:
        return None
    key = (prefix, _texture_key(ref))
    if key not in glb.cel_inputs:
        try:
            texture = resolve(ref)
            index, digest = png_texture(glb, texture.image.convert("RGBA"))
            glb.cel_inputs[key] = index, digest, texture, _color_space(texture)
        except (AttributeError, FileNotFoundError, KeyError, NotImplementedError,
                OSError, ValueError):
            glb.cel_inputs[key] = None
    return glb.cel_inputs[key]


def _resize_channel(channel, size):
    if channel.size == size:
        return channel
    resampling = getattr(Image, "Resampling", Image)
    return channel.resize(size, resampling.BILINEAR)


def _texture_size(texture):
    width = getattr(texture, "m_Width", 0)
    height = getattr(texture, "m_Height", 0)
    try:
        if int(width) > 0 and int(height) > 0:
            return int(width), int(height)
    except (TypeError, ValueError):
        pass
    return texture.image.size


def _constant_channel(size, value):
    return Image.new("L", size, max(0, min(255, round(float(value) * 255))))


def _selected_channel(texture, channel, srgb=False):
    image = texture.image.convert("RGBA")
    source = image.getchannel(channel)
    # Unity converts sampled sRGB RGB channels to linear before the shader's
    # dot product. Alpha is data and must remain untouched.
    if srgb and channel < 3:
        source = source.point(_SRGB_TO_LINEAR_LUT)
    return source


def _selected_dot(texture, selector):
    image = texture.image.convert("RGBA")
    channels = image.split()
    color_space = _color_space(texture)
    result = Image.new("L", image.size, 0)
    for channel_index, weight in enumerate(selector):
        try:
            weight = float(weight)
        except (TypeError, ValueError):
            continue
        if abs(weight) < 1e-7:
            continue
        source = channels[channel_index]
        if color_space == 1 and channel_index < 3:
            source = source.point(_SRGB_TO_LINEAR_LUT)
        # Ramp-mask selectors in shipped materials are one-hot.  Keep the
        # general weighted path for authored variants while clamping to the
        # scalar texture range used by the shader sampler.
        weighted = source.point(
            lambda value, factor=weight: max(0, min(255, round(value * factor))))
        result = ImageChops.add(result, weighted)
    return result


def _ramp_control_texture(glb, kind, row_ref, row_channel, row_default,
                          mask_ref, mask_channel, mask_default, resolve,
                          selector=None):
    """Pack the shader's two UV controls into a compact RG texture.

    R is the authored ramp-row selector and G is the shadow/occlusion mask.
    The texture is generated in source UV orientation; the viewer flips the
    sampled row coordinate (uv.y = 1 - row) to match UnityPy/PIL output.
    """
    if row_ref is None and mask_ref is None:
        return None
    key = ("ramp-control", kind, _texture_key(row_ref) if row_ref else None,
           row_channel, round(float(row_default), 7),
           _texture_key(mask_ref) if mask_ref else None, mask_channel,
           round(float(mask_default), 7), tuple(selector or ()))
    if key in glb.cel_inputs:
        return glb.cel_inputs[key]
    try:
        row_texture = resolve(row_ref) if row_ref else None
        mask_texture = resolve(mask_ref) if mask_ref else None
        source_sizes = [_texture_size(texture) for texture in (row_texture, mask_texture)
                        if texture is not None]
        size = (max(width for width, _ in source_sizes),
                max(height for _, height in source_sizes))
        if row_texture is not None:
            if selector is None:
                row = _selected_channel(row_texture, row_channel,
                                        _color_space(row_texture) == 1)
            else:
                row = _selected_dot(row_texture, selector)
            row = _resize_channel(row, size)
        else:
            row = _constant_channel(size, row_default)
        if mask_texture is not None:
            mask = _selected_channel(mask_texture, mask_channel,
                                     False)
            mask = _resize_channel(mask, size)
        else:
            mask = _constant_channel(size, mask_default)
        packed = Image.merge("RGBA", (row, mask, Image.new("L", size, 0),
                                       Image.new("L", size, 255)))
        index, digest = png_texture(glb, packed)
        glb.cel_inputs[key] = index, digest
    except (AttributeError, FileNotFoundError, KeyError, NotImplementedError,
            OSError, TypeError, ValueError):
        glb.cel_inputs[key] = None
    return glb.cel_inputs[key]


def _keyword_names(values):
    if values is None:
        return set()
    if isinstance(values, str):
        return {values}
    result = set()
    try:
        iterator = iter(values)
    except TypeError:
        iterator = (values,)
    for value in iterator:
        if isinstance(value, str):
            result.add(value)
        else:
            name = getattr(value, "m_Name", None)
            if name:
                result.add(str(name))
            else:
                result.add(str(value))
    return result


_BLOCK_4_FORMATS = {
    "DXT1", "DXT3", "DXT5", "DXT1Crunched", "DXT5Crunched",
    "BC4", "BC5", "BC6H", "BC7", "PVRTC_RGB4", "PVRTC_RGBA4",
    "ETC_RGB4", "ETC_RGB4Crunched", "ETC_RGBA8_3DS", "ATC_RGB4",
    "ATC_RGBA8", "EAC_R", "EAC_R_SIGNED", "EAC_RG", "EAC_RG_SIGNED",
    "ETC2_RGB", "ETC2_RGBA1", "ETC2_RGBA8", "ETC2_RGBA8Crunched",
    "ASTC_RGB_4x4", "ASTC_RGBA_4x4", "ASTC_HDR_4x4",
}


def albedo_block_size(texture):
    """Return the source block width for common lossy 4x4 albedo formats."""
    fmt = getattr(texture, "m_TextureFormat", None)
    name = getattr(fmt, "name", None)
    if not name:
        try:
            from UnityPy.enums import TextureFormat
            name = TextureFormat(int(fmt)).name
        except (ImportError, TypeError, ValueError):
            name = str(fmt).rsplit(".", 1)[-1]
    return 4 if name in _BLOCK_4_FORMATS else None


def png_texture(glb, image):
    stream = BytesIO()
    image.save(stream, format="PNG", compress_level=2)
    raw = stream.getvalue()
    index = len(glb.doc["textures"])
    glb.doc["textures"].append({"source": glb.image_entry(raw, "image/png")})
    return index, hashlib.sha256(raw).digest()


def set_emission(glb, entry, rgb):
    strength = max(1, *rgb)
    entry["emissiveFactor"] = [max(0, c) / strength for c in rgb]
    if strength > 1:
        name = "KHR_materials_emissive_strength"
        if name not in glb.doc.setdefault("extensionsUsed", []):
            glb.doc["extensionsUsed"].append(name)
        entry.setdefault("extensions", {})[name] = {"emissiveStrength": strength}


def surface_maps(glb, entry, slots, floats, colors, resolve):
    """Unity's shipped PBR/Uber shader labels RMOTex as metal/emission/AO/roughness."""
    slot = slots.get("_RMOTex")
    if not slot or not slot.m_Texture.m_PathID:
        return b""
    ref = slot.m_Texture
    strength = max(0, floats.get("_EmissiveIntensity", 0))
    key = ("surface", ref.assetsfile.name, ref.m_FileID, ref.m_PathID, bool(strength))
    if key not in glb.cel_inputs:
        image = resolve(ref).image.convert("RGBA")
        metal, emission, ao, roughness = image.split()
        packed, digest = png_texture(glb, Image.merge("RGB", (ao, roughness, metal)))
        light = None
        if strength and emission.getextrema()[1]:
            light, light_digest = png_texture(glb, emission)
            digest += light_digest
        glb.cel_inputs[key] = packed, light, digest
    packed, light, digest = glb.cel_inputs[key]
    pbr = entry["pbrMetallicRoughness"]
    pbr["metallicRoughnessTexture"] = {"index": packed}
    pbr["roughnessFactor"] = max(0, min(1, floats.get("_Roughness", 1)))
    entry["occlusionTexture"] = {"index": packed, "strength": max(0, min(1, floats.get("_Occlusion", 1)))}
    if light is not None:
        color = colors.get("_EmissiveColor")
        rgb = (color.r, color.g, color.b) if color else (1, 1, 1)
        set_emission(glb, entry, [c * strength for c in rgb])
        entry["emissiveTexture"] = {"index": light}
    return digest


def weapon_glow_material(glb, material, resolve):
    """Use the weapon effect's hand-painted light layer for a static glTF preview."""
    slots = dict(material.m_SavedProperties.m_TexEnvs)
    slot = slots.get("_MainPlusTex")
    if not slot or not slot.m_Texture.m_PathID:
        return None, None
    floats = dict(material.m_SavedProperties.m_Floats)
    image = resolve(slot.m_Texture).image.convert("RGBA")
    if floats.get("_IsRedAlpha_MainPlus"):
        image.putalpha(image.getchannel("R"))
    tex, digest = png_texture(glb, image)
    index = len(glb.doc["materials"])
    entry = {
        "name": material.m_Name, "doubleSided": True, "alphaMode": "BLEND",
        "emissiveTexture": {"index": tex}, "emissiveFactor": [1, 1, 1],
        "pbrMetallicRoughness": {"baseColorFactor": [0, 0, 0, 1], "baseColorTexture": {"index": tex},
                                 "metallicFactor": 0, "roughnessFactor": 1},
        "extras": {"studioGlow": True},
    }
    tint = dict(material.m_SavedProperties.m_Colors).get("_Color")
    if tint:
        intensity = floats.get("_Intensity", 1) * floats.get("_MainPlusStrength", 1)
        set_emission(glb, entry, [c * intensity for c in (tint.r, tint.g, tint.b)])
    glb.doc["materials"].append(entry)
    return index, digest


def preview_cel_profile(glb, slots, floats, resolve, material_name="", colors=None,
                        material_keywords=None):
    # _ShadowRampTex belongs to the legacy shader.  Modern ForwardBase keeps
    # sampling _RampMap when _RampCount > .5 even though editor materials often
    # serialize _UseRampMap = 0, so the presence of the bound map wins here.
    legacy_ramp = _texture_ref(slots.get("_ShadowRampTex"))
    modern_ramp = _texture_ref(slots.get("_RampMap"))
    ramp_kind = "legacy" if legacy_ramp is not None else (
        "modern" if modern_ramp is not None else None)
    ramp = legacy_ramp if legacy_ramp is not None else modern_ramp
    profile = {}
    if ramp is not None:
        raw = _raw_texture(glb, "ramp-source", ramp, resolve)
        if raw is not None:
            profile["shadowRampTexture"] = raw[0]
            profile["rampSrgb"] = raw[3] == 1

        # Keep the compact control inputs independent from the raw ramp.  R is
        # the Unity V/row selector and G is the channel used to attenuate light.
        if ramp_kind == "legacy":
            row_ref = _texture_ref(slots.get("_PropertyTex"))
            mask_ref = _texture_ref(slots.get("_MaskTex"))
            row_default = 1.0
            mask_default = 1.0
            selector = None
            row_channel = mask_channel = 3
        else:
            ramp_count = _float_value(floats, "_RampCount", 10)
            count_uses_lookup = abs(ramp_count - 10.0) < 0.01
            row_ref = _texture_ref(slots.get("_RampMask")) if count_uses_lookup else None
            # Modern ForwardBase derives this scalar from RMO.b.  The normal
            # GLB surface packing already exposes the same source as surface.r;
            # avoid baking a second full-size RMO copy into rampControlTexture.
            mask_ref = None
            selector = _color_value(colors, "_RampMaskChannel", [0, 0, 0, 1])
            # The shader uses .5 for non-10-row ramps; a missing bound lookup
            # texture resolves to white, which yields the selected channel.
            if count_uses_lookup:
                # Unity binds its built-in grey texture when RampMask is
                # absent: RGB=.5, A=1.  This matters for authored selectors
                # that choose RGB rather than the shipped default alpha.
                builtin_grey = (0.5, 0.5, 0.5, 1.0)
                row_default = max(0.0, min(1.0, sum(
                    float(weight) * channel
                    for weight, channel in zip(selector, builtin_grey))))
            else:
                row_default = 0.5
            mask_default = 1.0
            row_channel = mask_channel = 0
            profile["rampMaskChannel"] = selector
            mask_ref_bound = _texture_ref(slots.get("_RampMask"))
            if mask_ref_bound is not None:
                try:
                    profile["rampMaskSrgb"] = _color_space(resolve(mask_ref_bound)) == 1
                except (AttributeError, FileNotFoundError, KeyError,
                        NotImplementedError, OSError, ValueError):
                    pass
            if "_RampEnable" in floats:
                profile["rampEnabled"] = bool(_float_value(floats, "_RampEnable", 0))
            else:
                profile["rampEnabled"] = ramp_count > 0.5
            profile["rampCount"] = ramp_count

        control = _ramp_control_texture(
            glb, ramp_kind, row_ref, row_channel, row_default,
            mask_ref, mask_channel, mask_default, resolve, selector=selector)
        if control is not None:
            profile["rampControlTexture"] = control[0]
        profile["rampDefaults"] = [row_default, mask_default]
        profile["rampKind"] = ramp_kind
        profile["characterRenderMode"] = _float_value(
            floats, "_CharacterRenderMode", 0)
        profile["occlusionRemap"] = _color_value(
            colors, "_OcclusionRemap", [0, 1, 1, 0])
        profile["shadowMaskScale"] = _float_value(
            floats, "_ShadowMaskScale", 1)

        try:
            ramp_texture = raw[2] if raw is not None else resolve(ramp)
        except (AttributeError, FileNotFoundError, KeyError, NotImplementedError,
                OSError, ValueError):
            ramp_texture = None
        if ramp_texture is not None:
            key = ("shadow-tint", *_texture_key(ramp))
            if key not in glb.cel_inputs:
                image = ramp_texture.image.convert("RGB")
                w, h = image.size
                # Reduce the authored palette to a representative shadow tint per material.
                # Unpainted white rows and neutral identity ramps carry no tint information.
                samples = [image.getpixel((int((w-1)*0.36), y)) for y in range(h)]
                tinted = [rgb for rgb in samples if max(rgb) - min(rgb) >= 5 and max(rgb) > 40]
                glb.cel_inputs[key] = [round(median(channel)) for channel in zip(*tinted)] if tinted else None
            if glb.cel_inputs[key]:
                profile["shadowTint"] = glb.cel_inputs[key]

    keywords = _keyword_names(material_keywords)
    if material_keywords is not None:
        stocking_enabled = "_USE_STOCKING" in keywords
        profile["stockingEnabled"] = stocking_enabled
        if stocking_enabled:
            stocking_ref = _texture_ref(slots.get("_StockingBumpMap"))
            stocking = _raw_texture(glb, "stocking-bump", stocking_ref, resolve)
            if stocking is not None:
                profile["stockingBumpTexture"] = stocking[0]
                profile["stockingBumpSrgb"] = stocking[3] == 1
            profile["stockingCenterColor"] = _color_value(
                colors, "_StockingCenterColor", [1, 1, 1, 1])
            profile["stockingFalloffColor"] = _color_value(
                colors, "_StockingFalloffColor", [0, 0, 0, 1])
            profile["stockingNormalIntensity"] = _float_value(
                floats, "_StockingNormalIntensity", 1)
            profile["stockingIntensity"] = _float_value(
                floats, "_StockingInt", 0)
            profile["stockingFalloffPower"] = _float_value(
                floats, "_StockingFalloffPower", 1)
            profile["stockingLight"] = _float_value(
                floats, "_StockingLight", 1)
            profile["stockingGradientPosition"] = _float_value(
                floats, "_GradientPos", 0)
            profile["stockingGradientRange"] = _float_value(
                floats, "_GradientRange", 0)
            if stocking_ref is not None:
                profile["stockingBumpST"] = _texture_st(slots.get("_StockingBumpMap"))
            # This property does not select the branch; the keyword does.  It is
            # preserved as evidence because shipped stockings set it to zero.
            if "_UseStockingFalloff" in floats:
                profile["stockingFalloffProperty"] = _float_value(
                    floats, "_UseStockingFalloff", 0)

    slot = slots.get("_BlendTex")
    if slot and slot.m_Texture.m_PathID and not floats.get("_DisableFaceSDFShadow", 0):
        ref = slot.m_Texture
        key = ("face-sdf", ref.assetsfile.name, ref.m_FileID, ref.m_PathID)
        if key not in glb.cel_inputs:
            texture = resolve(ref)
            index = None
            if "sdf" in texture.m_Name.lower():
                # The alpha plane stores the horizontal face-shadow distance field.
                image = texture.image
                if "A" in image.getbands():
                    field = image.getchannel("A")
                    if field.getextrema()[0] != field.getextrema()[1]:
                        index, _ = png_texture(glb, field)
            glb.cel_inputs[key] = index
        if glb.cel_inputs[key] is not None:
            profile["faceSdfTexture"] = glb.cel_inputs[key]

    # These values are material-authored shader controls, not viewer defaults.
    # Keep them absent for older materials which do not serialize the property,
    # preserving compatibility with existing studioCel consumers.
    fields = (
        ("_AnisotropicSpecular", "anisotropicSpecular", True),
        ("_SpecularHighlights", "specularHighlights", True),
        ("_OutlineIntensity", "outlineIntensity", False),
        ("_UseRimLight", "rimEnabled", True),
        ("_RimLightIntensity", "rimIntensity", False),
    )
    for source, target, boolean in fields:
        if source not in floats:
            continue
        try:
            value = float(floats[source])
        except (TypeError, ValueError):
            continue
        profile[target] = bool(value) if boolean else value

    # The character debug shader declares these fields for hair materials.  Do
    # not put them on clothes/face materials merely because those materials may
    # also carry a generic _SpecularColor property.
    if "hair" in str(material_name).casefold():
        specular_color = (colors or {}).get("_SpecularColor")
        if specular_color is not None:
            profile["hairSpecularColor"] = [
                float(specular_color.r), float(specular_color.g),
                float(specular_color.b), float(specular_color.a),
            ]
        for source, target in (("_SpecularThreshold", "hairSpecularThreshold"),
                               ("_SpecularFade", "hairSpecularFade")):
            if source not in floats:
                continue
            try:
                profile[target] = float(floats[source])
            except (TypeError, ValueError):
                continue
        # This link is limited to the verified legacy Hair shader signature;
        # other generations may reuse the name _MaskTex with different channel
        # packing even when the material is named like hair.
        legacy_hair_signature = (
            "_MaskTex" in slots and "_ShadowRampTex" in slots
            and "_SpecularThreshold" in floats and "_SpecularFade" in floats
        )
        mask_slot = slots.get("_MaskTex") if legacy_hair_signature else None
        if mask_slot and mask_slot.m_Texture.m_PathID:
            ref = mask_slot.m_Texture
            key = ("hair-specular-mask", ref.assetsfile.name, ref.m_FileID, ref.m_PathID)
            if key not in glb.cel_inputs:
                try:
                    image = resolve(ref).image.convert("RGBA")
                    index, _ = png_texture(glb, image)
                except (AttributeError, FileNotFoundError, KeyError,
                        NotImplementedError, OSError, ValueError):
                    index = None
                glb.cel_inputs[key] = index
            if glb.cel_inputs[key] is not None:
                # The shader exposes this as a generic Mask Texture.  Preserve
                # all RGBA data but do not invent a channel-specific meaning.
                profile["hairSpecularMaskTexture"] = glb.cel_inputs[key]
    return profile
