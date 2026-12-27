"""
Mesh creation from EDM geometry nodes.

Each :class:`RenderNode`, :class:`ShellNode` and :class:`SkinNode` becomes
one (or several) Blender ``Object``. Highlights:

  * **Vertex format aware** — channel offsets specified by the material's
    VERTEX_FORMAT (or the ShellNode itself) drive position / normal /
    UV / bone-weight extraction. We don't assume a fixed layout.
  * **Multi-UV** — every present UV channel (4..8) becomes its own
    Blender UV layer (``UVMap``, ``UVMap.001`` ...).
  * **UV V-flip** — Blender's V is the inverse of the OpenGL V the EDM
    file stores; we mirror it once on read.
  * **Multi-parent split** — when a RenderNode lists more than one
    ParentEntry, each vertex names its parent and a separate Blender
    object is produced per parent.
  * **Skin weights** — for SkinNodes, per-vertex bone indices and weights
    are written into named vertex groups and the object gets an
    ``Armature`` modifier so it deforms when the rig animates.
  * **Winding** — some mirrored parts store their triangles reversed. The
    vertex normals tell, and we flip those parts so faces point outward.
  * **LOD metadata** — meshes record their nearest LOD ancestor's
    distance range as ``edm_lod_min`` / ``edm_lod_max`` custom
    properties, useful for filtering/visibility scripts.

Each created object also stores ``edm_*`` custom properties (damage
argument, collision flag, parent index) so users / scripts can inspect
or filter them later.
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Sequence, Tuple

import bpy
import mathutils

from ..edm import types as t
from . import transforms as xf


# ---------------------------------------------------------------------------
#  Vertex-data extraction
# ---------------------------------------------------------------------------


# UV channels per the EDM spec. We probe each one and create a Blender UV
# layer whenever we find non-zero data. UV0 (channel 4) is the most common
# and always produces a layer named ``UVMap``.
_UV_CHANNELS = (
    t.VertexFormat.UV0,
    t.VertexFormat.UV1,
    6,
    7,
    8,
)


def _vertex_format_for(node, materials: Sequence[t.Material]) -> Optional[t.VertexFormat]:
    """Return the right VertexFormat for any geometry node."""
    if isinstance(node, t.ShellNode):
        return node.vertex_format
    mat_id = getattr(node, "material_id", None)
    if mat_id is None or mat_id < 0 or mat_id >= len(materials):
        return None
    return materials[mat_id].vertex_format


def _vec3_at(vtx: Sequence[float], offset: int, default: Tuple[float, float, float]) -> Tuple[float, float, float]:
    if offset < 0 or offset + 2 >= len(vtx):
        return default
    return (vtx[offset], vtx[offset + 1], vtx[offset + 2])


def _uv_at(vtx: Sequence[float], offset: int) -> Optional[Tuple[float, float]]:
    if offset < 0 or offset + 1 >= len(vtx):
        return None
    # EDM (and most OpenGL pipelines) put UV origin at the bottom-left.
    # Blender's image space is the same in *theory*, but DCS .dds exports
    # are conventionally flipped relative to that, so we mirror V here so
    # textures appear right-side-up.
    return (vtx[offset], 1.0 - vtx[offset + 1])


def _skin_influences(
    node: t.SkinNode,
    vert_idx: int,
    weight_offset: int,
) -> List[Tuple[int, float]]:
    """Return ``[(index into node.bones, weight), ...]``, weights summing to 1.

    A joint value ``k`` refers to ``bones[k + 1]``. ``bones[0]`` is the
    mesh's own control bone and takes whatever the four weights leave over.
    """
    influences: List[Tuple[int, float]] = []
    if weight_offset >= 0 and vert_idx < len(node.joints):
        weights = node.vertex_data[vert_idx][weight_offset:weight_offset + 4]
        influences = [
            (joint + 1, weight)
            for joint, weight in zip(node.joints[vert_idx], weights)
            if weight > 0.0 and joint + 1 < len(node.bones)
        ]
    total = sum(w for _, w in influences)
    if total < 1.0 - 1e-4:
        influences.append((0, 1.0 - total))
        total = 1.0
    return [(bone, weight / total) for bone, weight in influences]


def _present_uv_channels(fmt: Optional[t.VertexFormat]) -> List[int]:
    if fmt is None:
        return [t.VertexFormat.UV0]
    return [c for c in _UV_CHANNELS if fmt.size_of(c) >= 2]


def _is_wound_backwards(positions, normals, faces) -> bool:
    """True if the triangles, as a whole, face away from the vertex normals."""
    balance = 0.0
    for a, b, c in faces:
        pa, pb, pc = (mathutils.Vector(positions[i]) for i in (a, b, c))
        mean = sum((mathutils.Vector(normals[i]) for i in (a, b, c)), mathutils.Vector())
        balance += (pb - pa).cross(pc - pa).dot(mean)
    return balance < 0.0


# ---------------------------------------------------------------------------
#  Mesh assembly
# ---------------------------------------------------------------------------


class MeshBuilder:
    """Creates Blender mesh objects from EDM geometry nodes."""

    def __init__(
        self,
        materials: Sequence[t.Material],
        material_builder,           # MaterialBuilder, not imported to avoid cycle
        collection: bpy.types.Collection,
        nodes: Sequence,
        axis_mat: mathutils.Matrix,
        lod_lookup: Optional[Dict[int, Tuple[float, float]]] = None,
    ):
        self._materials = materials
        self._material_builder = material_builder
        self._collection = collection
        self._nodes = nodes
        self._axis_mat = axis_mat
        self._lod_lookup = lod_lookup or {}
        # Set later via ``attach_armature`` so the importer can build the
        # armature first and feed it back in.
        self._armature_obj: Optional[bpy.types.Object] = None
        self._bone_for_node: Dict[int, str] = {}

    def attach_armature(
        self,
        armature_obj: Optional[bpy.types.Object],
        bone_for_node: Dict[int, str],
    ) -> None:
        self._armature_obj = armature_obj
        self._bone_for_node = bone_for_node or {}

    # ---------------------------------------------------------------- API
    def build_render_node(self, node: t.RenderNode, fallback: str) -> List[bpy.types.Object]:
        return self._build_geometry(
            node,
            fallback,
            material_id=node.material_id,
            parent_entries=node.parents,
            is_collision=False,
        )

    def build_skin_node(self, node: t.SkinNode, fallback: str) -> List[bpy.types.Object]:
        # The first bone is only recorded as the parent: skinned vertices
        # are posed by their bones and end up in model space.
        parent_entries = [t.ParentEntry(node=node.bones[0])] if node.bones else []
        return self._build_geometry(
            node,
            fallback,
            material_id=node.material_id,
            parent_entries=parent_entries,
            is_collision=False,
        )

    def build_shell_node(self, node: t.ShellNode, fallback: str) -> List[bpy.types.Object]:
        return self._build_geometry(
            node,
            fallback,
            material_id=None,
            parent_entries=[t.ParentEntry(node=node.parent)] if node.parent >= 0 else [],
            is_collision=True,
        )

    # ----------------------------------------------------------- internals
    def _build_geometry(
        self,
        node,
        fallback_name: str,
        material_id: Optional[int],
        parent_entries: Sequence[t.ParentEntry],
        is_collision: bool,
    ) -> List[bpy.types.Object]:
        index_data: List[int] = list(getattr(node, "index_data", []) or [])
        vertex_data = list(getattr(node, "vertex_data", []) or [])

        if not index_data or not vertex_data:
            return []
        # Cables and antennas are line lists; everything else is triangles.
        corners = 2 if getattr(node, "primitive", None) == t.PRIMITIVE_LINES else 3
        if len(index_data) % corners != 0:
            print(
                f"[EDM] Warning: index count {len(index_data)} not divisible "
                f"by {corners} in {fallback_name!r}, skipping."
            )
            return []

        fmt = _vertex_format_for(node, self._materials)
        uv_channels = _present_uv_channels(fmt)

        skin = node if isinstance(node, t.SkinNode) and node.bones else None
        influences: List[List[Tuple[int, float]]] = []
        if skin is not None:
            influences, vertex_data = self._pose_skin(skin, vertex_data, fmt)

        slices = self._split_per_parent(
            parent_entries, index_data, vertex_data, fmt, corners
        )

        results: List[bpy.types.Object] = []
        for slice_idx, (parent_entry, slice_indices) in enumerate(slices):
            if not slice_indices:
                continue

            obj_name = self._object_name(node, fallback_name, slice_idx, len(slices))
            obj_and_used = self._make_blender_mesh(
                obj_name,
                vertex_data,
                slice_indices,
                fmt,
                uv_channels,
                corners,
            )
            if obj_and_used is None:
                continue
            obj, used_indices = obj_and_used

            if skin is not None:
                obj.matrix_world = self._axis_mat
            else:
                placement, shear = xf.split_shear(
                    self._world_matrix_for_parent(parent_entry.node)
                )
                obj.data.transform(shear)
                obj.matrix_world = self._axis_mat @ placement
            obj["edm_node_type"] = node.type
            obj["edm_parent_node"] = int(parent_entry.node)
            obj["edm_damage_arg"] = int(parent_entry.damage_arg)
            obj["edm_is_collision"] = bool(is_collision)
            if hasattr(node, "name"):
                obj["edm_name"] = node.name

            self._apply_lod_metadata(obj, parent_entry.node)

            if is_collision:
                obj.display_type = "WIRE"
                obj.hide_render = True

            self._collection.objects.link(obj)

            if material_id is not None and 0 <= material_id < len(self._materials):
                bl_mat = self._material_builder.build(
                    self._materials[material_id],
                    fallback_name=f"edm_mat_{material_id}",
                )
                if obj.data.materials:
                    obj.data.materials[0] = bl_mat
                else:
                    obj.data.materials.append(bl_mat)

            if skin is not None:
                self._apply_skin_weights(
                    obj, [influences[i] for i in used_indices], skin.bones
                )

            results.append(obj)
        return results

    # ---------------- helpers --------------------------------------------
    @staticmethod
    def _object_name(node, fallback: str, slice_idx: int, n_slices: int) -> str:
        base = getattr(node, "name", "") or fallback
        if n_slices > 1:
            return f"{base}.{slice_idx:03d}"
        return base

    @staticmethod
    def _split_per_parent(
        parents: Sequence[t.ParentEntry],
        index_data: List[int],
        vertex_data: Sequence[Tuple[float, ...]],
        fmt: Optional[t.VertexFormat],
        corners: int,
    ) -> List[Tuple[t.ParentEntry, List[int]]]:
        """Return the indices belonging to each parent entry."""
        if not parents:
            return [(t.ParentEntry(node=-1), index_data)]
        if len(parents) == 1:
            return [(parents[0], index_data)]

        # DCS picks the transform per vertex, from the 4th position float.
        if fmt is not None and fmt.size_of(t.VertexFormat.POSITION) >= 4:
            tag_at = fmt.offset_of(t.VertexFormat.POSITION) + 3
            groups: List[List[int]] = [[] for _ in parents]
            for i in range(0, len(index_data), corners):
                face = index_data[i:i + corners]
                tag = int(round(vertex_data[face[0]][tag_at]))
                groups[tag if 0 <= tag < len(parents) else 0].extend(face)
            return list(zip(parents, groups))

        # No such channel: fall back to the index ranges. Each entry holds
        # the *end* of its range.
        slices: List[Tuple[t.ParentEntry, List[int]]] = []
        start = 0
        for entry in parents:
            end = max(start, entry.index_start)
            slices.append((entry, index_data[start:end]))
            start = end
        return slices

    def _pose_skin(
        self,
        node: t.SkinNode,
        vertex_data: Sequence[Tuple[float, ...]],
        fmt: Optional[t.VertexFormat],
    ) -> Tuple[List[List[Tuple[int, float]]], List[Tuple[float, ...]]]:
        """Move a skin's vertices to where its bones put them at rest.

        Returns the per-vertex influences and the vertices in model space.
        """
        weight_offset = fmt.offset_of(t.VertexFormat.BONE_WEIGHTS) if fmt else -1
        pos_off = max(0, fmt.offset_of(t.VertexFormat.POSITION)) if fmt else 0
        nor_off = fmt.offset_of(t.VertexFormat.NORMAL) if fmt else -1
        palette = [
            self._world_matrix_for_parent(b) @ xf.inverse_bind_matrix(self._nodes[b])
            if 0 <= b < len(self._nodes) else mathutils.Matrix.Identity(4)
            for b in node.bones
        ]

        influences: List[List[Tuple[int, float]]] = []
        posed: List[Tuple[float, ...]] = []
        for vert_idx, vtx in enumerate(vertex_data):
            infl = _skin_influences(node, vert_idx, weight_offset)
            influences.append(infl)
            matrix = palette[infl[0][0]] * infl[0][1]
            for bone, weight in infl[1:]:
                matrix = matrix + palette[bone] * weight
            out = list(vtx)
            out[pos_off:pos_off + 3] = matrix @ mathutils.Vector(vtx[pos_off:pos_off + 3])
            if nor_off >= 0:
                normal = matrix.to_3x3() @ mathutils.Vector(vtx[nor_off:nor_off + 3])
                out[nor_off:nor_off + 3] = normal.normalized()
            posed.append(tuple(out))
        return influences, posed

    def _world_matrix_for_parent(self, parent_node_idx: int) -> mathutils.Matrix:
        if parent_node_idx < 0:
            return mathutils.Matrix.Identity(4)
        return xf.world_matrix_for_node(parent_node_idx, self._nodes)

    def _apply_lod_metadata(self, obj: bpy.types.Object, parent_idx: int) -> None:
        """Walk up ancestors looking for LOD info and stamp it on the object."""
        if not self._lod_lookup:
            return
        node_idx = parent_idx
        seen: set = set()
        while 0 <= node_idx < len(self._nodes):
            if node_idx in seen:
                break
            seen.add(node_idx)
            if node_idx in self._lod_lookup:
                lo, hi = self._lod_lookup[node_idx]
                obj["edm_lod_min"] = float(lo)
                obj["edm_lod_max"] = float(hi)
                return
            node_idx = getattr(self._nodes[node_idx], "parent_idx", -1)

    # --------------------------------------------------- mesh construction
    def _make_blender_mesh(
        self,
        name: str,
        vertex_data: Sequence[Tuple[float, ...]],
        index_data: Sequence[int],
        fmt: Optional[t.VertexFormat],
        uv_channels: Sequence[int],
        corners: int,
    ) -> Optional[Tuple[bpy.types.Object, List[int]]]:
        """Return ``(blender_object, used_indices)`` or ``None``.

        ``used_indices[i]`` is the original index of the mesh's vertex ``i``.
        """
        used_indices = sorted({i for i in index_data if 0 <= i < len(vertex_data)})
        if not used_indices:
            return None
        remap = {old: new for new, old in enumerate(used_indices)}
        new_vertices = [vertex_data[i] for i in used_indices]
        new_indices = [remap[i] for i in index_data if i in remap]
        if len(new_indices) < corners or len(new_indices) % corners != 0:
            return None

        # Position offset
        pos_off = fmt.offset_of(t.VertexFormat.POSITION) if fmt else 0
        if pos_off < 0:
            pos_off = 0
        positions = [_vec3_at(v, pos_off, (0.0, 0.0, 0.0)) for v in new_vertices]

        # Normal offset
        nor_off = fmt.offset_of(t.VertexFormat.NORMAL) if fmt else -1
        normals = [_vec3_at(v, nor_off, (0.0, 0.0, 1.0)) for v in new_vertices]

        # Per-channel UV arrays
        uv_data: List[Optional[List[Tuple[float, float]]]] = []
        for ch in uv_channels:
            ch_off = fmt.offset_of(ch) if fmt else (8 if ch == t.VertexFormat.UV0 else -1)
            uvs_for_ch: List[Tuple[float, float]] = []
            for v in new_vertices:
                uv = _uv_at(v, ch_off)
                uvs_for_ch.append(uv if uv is not None else (0.0, 0.0))
            uv_data.append(uvs_for_ch)

        cells = [
            tuple(new_indices[i:i + corners])
            for i in range(0, len(new_indices), corners)
        ]
        mesh = bpy.data.meshes.new(name)
        if corners == 2:
            mesh.from_pydata(positions, cells, [])
            mesh.update()
            return bpy.data.objects.new(name, mesh), used_indices

        if nor_off >= 0 and _is_wound_backwards(positions, normals, cells):
            cells = [(a, c, b) for (a, b, c) in cells]
        mesh.from_pydata(positions, [], cells)
        mesh.update()

        # Custom split normals — give materials a believable shading even
        # before the user manually adds a Smooth-by-Angle modifier.
        if nor_off >= 0:
            split_normals: List[Tuple[float, float, float]] = []
            for poly in mesh.polygons:
                for loop_idx in poly.loop_indices:
                    split_normals.append(normals[mesh.loops[loop_idx].vertex_index])
            try:
                mesh.normals_split_custom_set(split_normals)
            except (RuntimeError, AttributeError):
                pass
            # ``use_auto_smooth`` was removed in Blender 4.1+ in favour of
            # the Smooth-by-Angle geometry-nodes modifier, so we only set
            # it when present.
            if hasattr(mesh, "use_auto_smooth"):
                mesh.use_auto_smooth = True

        # UV layers — one per non-zero channel.
        for layer_idx, ch in enumerate(uv_channels):
            uv_name = "UVMap" if layer_idx == 0 else f"UVMap.{layer_idx:03d}"
            uv_layer = mesh.uv_layers.new(name=uv_name)
            uvs = uv_data[layer_idx]
            for poly in mesh.polygons:
                for loop_idx in poly.loop_indices:
                    uv_layer.data[loop_idx].uv = uvs[mesh.loops[loop_idx].vertex_index]

        obj = bpy.data.objects.new(name, mesh)
        return obj, used_indices

    # ------------------------------------------------------- skinning ----
    def _apply_skin_weights(
        self,
        obj: bpy.types.Object,
        influences: Sequence[Sequence[Tuple[int, float]]],
        skin_bones: Sequence[int],
    ) -> None:
        """Create per-bone vertex groups and add an Armature modifier."""
        if self._armature_obj is None:
            return

        groups: Dict[int, bpy.types.VertexGroup] = {}
        for local_idx, scene_idx in enumerate(skin_bones):
            bone_name = self._bone_for_node.get(scene_idx)
            if bone_name is None:
                continue
            groups[local_idx] = (
                obj.vertex_groups.get(bone_name) or obj.vertex_groups.new(name=bone_name)
            )
        if not groups:
            return

        for vert_idx, vertex_influences in enumerate(influences):
            for local_idx, weight in vertex_influences:
                group = groups.get(local_idx)
                if group is not None:
                    group.add([vert_idx], weight, "ADD")

        obj.parent = self._armature_obj
        obj.matrix_basis = mathutils.Matrix.Identity(4)
        modifier = obj.modifiers.new(name="Armature", type="ARMATURE")
        modifier.object = self._armature_obj
        modifier.use_vertex_groups = True
        modifier.use_bone_envelopes = False
