"""Evidence-based weapon selection for character GLB previews.

The installed prefabs keep the held equipment under GameObjects whose names
start with ``weapon``.  This module deliberately excludes ``fx_Weapon`` and
particle-only objects; the exporter can therefore add the actual MeshRenderer
or SkinnedMeshRenderer without turning every combat effect into a weapon.
"""

from __future__ import annotations

from typing import Any, Iterable


WEAPON_FORM_ID = "equipped"
WEAPON_FORM_LABEL = "持武展示"


def is_weapon_name(name: str) -> bool:
    """Return whether a rendered GameObject is an authored weapon object."""
    normalized = str(name).strip().casefold()
    if not normalized.startswith("weapon"):
        return False
    # Some prefabs put glow/particle helpers below a weapon-named node.  Those
    # are not a second held mesh and are filtered before this helper is called
    # for a renderer, but the suffix guard also prevents accidental fx clones.
    return not normalized.endswith("_fx")


def is_weapon_mesh_name(name: str) -> bool:
    """Reject meshes explicitly authored as FX/effect geometry."""
    normalized = str(name).strip().casefold()
    return not normalized.startswith(("fx_", "effect_", "line_"))


def has_renderable_material(renderer: Any, resolve) -> bool:
    """Mirror the exporter's material filter for an availability probe."""
    slots = tuple(getattr(renderer, "m_Materials", ()))
    if not slots:
        return True
    for slot in slots:
        if not getattr(slot, "m_PathID", 0):
            continue
        try:
            name = resolve(slot).m_Name.casefold()
        except (AttributeError, KeyError, TypeError, ValueError):
            return True
        if not name.startswith("fx_") and "highlight" not in name:
            return True
    return False


def mesh_pointer(owner: Any) -> Any | None:
    """Return the MeshFilter mesh PPtr for a static renderer owner."""
    for component in getattr(owner, "m_Component", ()):
        if component.component.type.name != "MeshFilter":
            continue
        mesh_filter = component.component.read()
        mesh = getattr(mesh_filter, "m_Mesh", None)
        if mesh is not None and getattr(mesh, "m_PathID", 0):
            return mesh
    return None


def _transform_key(transform: Any) -> tuple[int, int]:
    return id(transform.object_reader.assets_file), transform.object_reader.path_id


def _actor_root_ids(objects: tuple[Any, ...]) -> set[tuple[int, int]]:
    """Return exact root transforms owned by the prefab's Animator components.

    Battle bundles can contain uninstantiated effect/weapon templates alongside
    the character.  Their renderer object names and even their meshes can be
    identical to a real equipped part, so name, mesh, and position are not a
    sound ownership test.  The Animator hierarchy is the serialized actor
    boundary and also supports genuine multi-actor prefabs such as 1054.
    """
    roots = set()
    for obj in objects:
        if obj.type.name != "Animator":
            continue
        try:
            transform = obj.read().m_GameObject.read().m_Component[0].component.read()
            while transform.m_Father.m_PathID:
                transform = transform.m_Father.read()
            roots.add(_transform_key(transform))
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            continue
    return roots


def _belongs_to_actor(owner: Any, roots: set[tuple[int, int]]) -> bool:
    try:
        transform = owner.m_Component[0].component.read()
        while True:
            if _transform_key(transform) in roots:
                return True
            if not transform.m_Father.m_PathID:
                return False
            transform = transform.m_Father.read()
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return False


def iter_weapon_renderers(objects: Iterable[Any], *, active_only: bool = True,
                          resolve=None,
                          visibility: dict[int, dict[str, Any]] | None = None):
    """Yield ``(UnityPy object, renderer, owner)`` for real weapon meshes."""
    objects = tuple(objects)
    actor_roots = _actor_root_ids(objects)
    # No exact actor hierarchy means no evidence that a weapon-like root is an
    # equipped character part.  Do not fall back to a mesh/name heuristic.
    if not actor_roots:
        return
    for obj in objects:
        if obj.type.name not in ("MeshRenderer", "SkinnedMeshRenderer"):
            continue
        renderer = obj.read()
        owner = renderer.m_GameObject.read()
        if not is_weapon_name(owner.m_Name):
            continue
        if not _belongs_to_actor(owner, actor_roots):
            continue
        if active_only and (not owner.m_IsActive or not renderer.m_Enabled):
            continue
        # A battle prefab can serialize several real weapon meshes as one
        # character and use a renderer-category MonoBehaviour to select the
        # default one.  Honor that authored bit before mesh/material probing;
        # this is distinct from the animation curves which may park a selected
        # weapon below the floor for a particular action.
        if not renderer_is_base_active(obj, visibility):
            continue
        mesh = getattr(renderer, "m_Mesh", None)
        if not mesh or not mesh.m_PathID:
            mesh = mesh_pointer(owner)
        if not mesh:
            continue
        if resolve is not None:
            try:
                if not is_weapon_mesh_name(resolve(mesh).m_Name):
                    continue
                if not has_renderable_material(renderer, resolve):
                    continue
            except (AttributeError, KeyError, TypeError, ValueError):
                continue
        if not getattr(renderer, "m_Mesh", None) or not renderer.m_Mesh.m_PathID:
            if obj.type.name == "MeshRenderer" and mesh_pointer(owner) is None:
                continue
            if obj.type.name == "SkinnedMeshRenderer":
                continue
        yield obj, renderer, owner


def transform_path(owner: Any) -> str:
    """Return a stable hierarchy path for duplicate/prefab-instance checks."""
    try:
        transform = owner.m_Component[0].component.read()
        parts = [owner.m_Name]
        while transform.m_Father.m_PathID:
            transform = transform.m_Father.read()
            parts.append(transform.m_GameObject.read().m_Name)
        return "/".join(reversed(parts))
    except (AttributeError, IndexError, TypeError):
        return str(owner.m_Name)


def select_weapon_renderers(entries: Iterable[tuple[Any, Any, Any]]) -> tuple[tuple[Any, Any, Any], ...]:
    """Drop a duplicate nested prefab root when an attached copy exists.

    A few battle prefabs serialize both an external weapon root and the same
    mesh under ``root/Bip001/.../Prop``.  Keeping the attached copy avoids a
    second weapon at the origin while preserving intentional left/right copies
    whose transform paths differ and whose mesh signatures are not duplicated
    across root/attached variants.
    """
    entries = tuple(entries)
    groups: dict[tuple[Any, ...], list[tuple[Any, Any, Any]]] = {}
    for obj, renderer, owner in entries:
        mesh = getattr(renderer, "m_Mesh", None)
        if mesh is None or not mesh.m_PathID:
            mesh = mesh_pointer(owner)
        materials = tuple(getattr(slot, "m_PathID", 0) for slot in getattr(renderer, "m_Materials", ()))
        key = (obj.type.name, getattr(mesh, "m_PathID", 0), materials)
        groups.setdefault(key, []).append((obj, renderer, owner))
    selected: list[tuple[Any, Any, Any]] = []
    for group in groups.values():
        attached = [entry for entry in group
                    if any(part in transform_path(entry[2]).casefold()
                           for part in ("/root/", "/bip001/"))]
        unattached = [entry for entry in group if entry not in attached]
        selected.extend(attached if attached and unattached else group)
    return tuple(selected)


def _path_id(reference: Any) -> int:
    if isinstance(reference, dict):
        return int(reference.get("m_PathID", 0) or 0)
    return int(getattr(reference, "m_PathID", 0) or 0)


def _reader_path_id(reference: Any) -> int:
    """Return a Unity ObjectReader path id from a PPtr or typed object."""
    if isinstance(reference, int):
        return reference
    reader = getattr(reference, "object_reader", None)
    if reader is not None:
        return int(getattr(reader, "path_id", 0) or 0)
    return int(getattr(reference, "path_id", 0) or 0)


def renderer_visibility(objects: Iterable[Any]) -> dict[int, dict[str, Any]]:
    """Read the installed prefab's renderer-category controller.

    Some battle prefabs serialize several real weapons under one character and
    use a MonoBehaviour bitmask to switch categories (for example 1012's
    ``长刀`` and ``双刀``).  ``m_IsActive`` alone therefore over-reports the
    default display.  The returned map is keyed by renderer PathID and keeps
    the source category evidence for the GLB node metadata.
    """
    objects = tuple(objects)
    by_path_id = {int(getattr(obj, "path_id", 0)): obj for obj in objects}
    result: dict[int, dict[str, Any]] = {}
    for obj in objects:
        if getattr(obj.type, "name", None) != "MonoBehaviour":
            continue
        try:
            tree = obj.read_typetree()
        except (AttributeError, KeyError, TypeError, ValueError, IndexError):
            continue
        if not isinstance(tree, dict):
            continue
        references = tree.get("m_Renders")
        names = tree.get("m_CategoryNames")
        masks = tree.get("m_Enables")
        if not isinstance(references, (list, tuple)) or not isinstance(names, (list, tuple)):
            continue
        if not isinstance(masks, (list, tuple)) or len(names) != len(masks):
            continue
        try:
            base_active = int(tree.get("m_baseActive", 0xFFFFFFFF))
        except (TypeError, ValueError):
            base_active = 0xFFFFFFFF
        for index, reference in enumerate(references):
            path_id = _path_id(reference)
            if not path_id or path_id not in by_path_id:
                continue
            categories = []
            for name, mask in zip(names, masks):
                try:
                    if int(mask) & (1 << index):
                        categories.append(str(name))
                except (TypeError, ValueError):
                    continue
            result[path_id] = {
                "rendererIndex": index,
                "categories": categories,
                "baseActive": bool(base_active & (1 << index)),
                "baseActiveMask": base_active,
                "categoryNames": [str(name) for name in names],
                "categoryMasks": [int(mask) for mask in masks],
            }
    return result


def renderer_is_base_active(obj: Any, visibility: dict[int, dict[str, Any]] | None) -> bool:
    """Honor the prefab's explicit default renderer bit when available."""
    if not visibility:
        return True
    state = visibility.get(int(getattr(obj, "path_id", 0)))
    return state is None or bool(state.get("baseActive", True))


def weapon_node_metadata(owner: Any, renderer: Any,
                         visibility: dict[int, dict[str, Any]] | None = None) -> dict[str, Any]:
    """Return source-backed metadata for a weapon GLB node."""
    state = dict((visibility or {}).get(_reader_path_id(renderer), {}))
    state.update({
        "name": str(owner.m_Name),
        "path": transform_path(owner),
    })
    return state


def has_active_weapon(objects: Iterable[Any], resolve=None,
                      visibility: dict[int, dict[str, Any]] | None = None) -> bool:
    """Cheap availability test used while building the form selector."""
    return next(iter_weapon_renderers(objects, resolve=resolve, visibility=visibility), None) is not None


def battle_prefab_path(index: dict[str, Any], model: int | str, base_path: str) -> str | None:
    """Return the exact battle tpose matching a base or ``$naive`` model."""
    variant = "$naive" if str(base_path).endswith("$naive.ys") else ""
    path = f"comchar/char/{model}_tpose{variant}.ys"
    return path if path in index else None


def equipped_form(*, source_path: str | None = None,
                  idle: str | None = None) -> dict[str, Any]:
    """Return the synthetic form descriptor understood by the exporter."""
    form: dict[str, Any] = {"id": WEAPON_FORM_ID, "label": WEAPON_FORM_LABEL,
                            "weapon_only": True}
    if source_path:
        form["battle_source"] = source_path
    if idle:
        form["idle"] = idle
    return form


def weapon_prefab_paths(index: dict[str, Any], model: int | str) -> tuple[str, ...]:
    """List exact UI weapon model bundles for an installed model ID.

    This is informational and intentionally does not guess an asset when the
    prefab already carries the referenced mesh.  It is useful for audits and
    for callers that need to report which independent weapon bundle resolved.
    """
    model_text = str(model)
    # The installed client stores these as one exact bundle per display model,
    # for example ``comchar/weapon/1037ui_weapon.ys``.  Keep the lookup
    # manifest-driven and do not infer a weapon from a similarly numbered
    # material, mask, or timeline asset.
    expected = {
        f"comchar/weapon/{model_text}ui_weapon.ys",
        f"comchar/weapon/{model_text}ui_weapon$naive.ys",
    }
    return tuple(sorted(path for path in index if path in expected))
