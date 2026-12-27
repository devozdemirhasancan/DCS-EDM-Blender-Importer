"""
Coordinate-system and parent-chain helpers for the Blender importer.

EDM uses **Y-up** (DCS / OpenSceneGraph convention) while Blender uses
**Z-up**. The conversion is a +90° rotation around the X axis. This is
expressed once as :func:`axis_correction_matrix` and reused everywhere.

Matrices in EDM files are stored **column-major** (OpenGL).
:func:`edm_matrix_to_blender` transposes them so they line up with
``mathutils.Matrix`` which is row-major.

Parent chain math:
    The scene-graph parent relationships matter for placement. A render
    node's vertex data is in the *local space* of its parent transform
    chain. To put it in world space you must accumulate every transform
    on the chain up to the root.

    :func:`world_matrix_for_node` does exactly that, treating each node
    type appropriately:

      * TransformNode -> the node's stored matrix is its local pose.
      * ArgAnimationNode and friends -> the ``base`` data combined with the
        keyframes, evaluated with every argument at 0. That is the pose DCS
        shows by default, and the rest pose of our armature.
      * Other nodes -> identity.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

import mathutils

from ..edm import types as t


# ---------------------------------------------------------------------------
#  Matrix conversions
# ---------------------------------------------------------------------------


def edm_matrix_to_blender(m16: Sequence[float]) -> mathutils.Matrix:
    """Convert a 16-float column-major EDM matrix to a Blender Matrix."""
    if not m16 or len(m16) < 16:
        return mathutils.Matrix.Identity(4)
    return mathutils.Matrix(
        (m16[0:4], m16[4:8], m16[8:12], m16[12:16])
    ).transposed()


def axis_correction_matrix(up_axis: str = "Y") -> mathutils.Matrix:
    """Return the matrix that rotates EDM space into Blender space.

    For the standard DCS convention (Y up) we rotate +90° around X; this
    moves +Y onto +Z and +Z onto -Y so the model stands upright. Setting
    ``up_axis`` to anything else returns identity (no rotation applied).
    """
    if up_axis.upper() == "Y":
        return mathutils.Euler(
            (math.radians(90.0), 0.0, 0.0), "XYZ"
        ).to_matrix().to_4x4()
    return mathutils.Matrix.Identity(4)


def quat_from_wxyz(q: Tuple[float, float, float, float]) -> mathutils.Quaternion:
    """Convenience: tuple ``(w, x, y, z)`` -> :class:`mathutils.Quaternion`."""
    quat = mathutils.Quaternion((q[0], q[1], q[2], q[3]))
    if quat.magnitude < 1e-9:
        return mathutils.Quaternion()   # some files leave unused ones zeroed
    return quat.normalized()


# ---------------------------------------------------------------------------
#  Per-node local transforms
# ---------------------------------------------------------------------------


# Parts hidden by scaling them to nothing would make matrices singular.
_MIN_SCALE = 1e-4

# Blender interpolates quaternion channels separately, DCS turns at constant
# speed. The difference only shows between keys that are far apart.
_MAX_KEY_ANGLE = math.radians(30.0)


def _bracket(keys: Sequence[t.AnimatedKey], value: float):
    """Return ``(key_before, key_after, factor)``, clamped to the key range."""
    i = bisect_right([k.frame for k in keys], value)
    if i == 0:
        return keys[0], keys[0], 0.0
    if i == len(keys):
        return keys[-1], keys[-1], 0.0
    a, b = keys[i - 1], keys[i]
    return a, b, (value - a.frame) / (b.frame - a.frame)


def _sample_vector(keys: Sequence[t.AnimatedKey], value: float) -> mathutils.Vector:
    a, b, u = _bracket(keys, value)
    return mathutils.Vector(a.value[:3]).lerp(mathutils.Vector(b.value[:3]), u)


def _sample_quat(keys: Sequence[t.AnimatedKey], value: float) -> mathutils.Quaternion:
    a, b, u = _bracket(keys, value)
    return quat_from_wxyz(a.value).slerp(quat_from_wxyz(b.value), u)


def _oriented_scale(axes: mathutils.Quaternion, scale) -> mathutils.Matrix:
    """Scale along axes turned by ``axes``: ``Q^-1 * S * Q``."""
    s = [math.copysign(max(abs(c), _MIN_SCALE), c) for c in scale]
    q = axes.to_matrix().to_4x4()
    return q.transposed() @ mathutils.Matrix.Diagonal((*s, 1.0)) @ q


def arg_anim_matrix(
    node: t.ArgAnimationNode,
    args: Optional[Dict[int, float]] = None,
) -> mathutils.Matrix:
    """Local matrix of an ArgAnimationNode for the given argument values.

    Arguments missing from ``args`` are 0. The order of the factors is::

        M * T(position + sum(posKeys)) * Q1 * Rn..R1
          * (Q2^-1 * S * Q2) * (Qsn^-1 * Sn * Qsn) .. (Qs1^-1 * S1 * Qs1)

    ``Q2`` is not a rotation of the part: it only orients the scale axes.
    """
    args = args or {}
    base = node.base

    position = mathutils.Vector(base.position)
    for arg, keys in node.pos_data:
        if keys:
            position += _sample_vector(keys, args.get(arg, 0.0))

    rotation = quat_from_wxyz(base.quat1)
    for arg, keys in reversed(node.rot_data):
        if keys:
            rotation = rotation @ _sample_quat(keys, args.get(arg, 0.0))

    scale = _oriented_scale(quat_from_wxyz(base.quat2), base.scale)
    for arg, (axis_keys, scale_keys) in reversed(node.scale_data):
        if scale_keys:
            value = args.get(arg, 0.0)
            axes = _sample_quat(axis_keys, value) if axis_keys else mathutils.Quaternion()
            scale = scale @ _oriented_scale(axes, _sample_vector(scale_keys, value))

    return (
        edm_matrix_to_blender(base.matrix)
        @ mathutils.Matrix.Translation(position)
        @ rotation.to_matrix().to_4x4()
        @ scale
    )


def argument_frames(node: t.ArgAnimationNode) -> Dict[int, List[float]]:
    """Map every argument that moves ``node`` to its sorted key positions.

    Wide turns get extra positions in between, see ``_MAX_KEY_ANGLE``.
    """
    frames: Dict[int, set] = {}
    tracks = list(node.pos_data) + list(node.rot_data)
    for arg, key_lists in node.scale_data:
        tracks += [(arg, keys) for keys in key_lists]
    for arg, keys in tracks:
        if keys:
            frames.setdefault(arg, set()).update(k.frame for k in keys)
    for arg, keys in node.rot_data:
        for a, b in zip(keys, keys[1:]):
            angle = quat_from_wxyz(a.value).rotation_difference(quat_from_wxyz(b.value)).angle
            angle = min(angle, 2.0 * math.pi - angle)
            steps = math.ceil(angle / _MAX_KEY_ANGLE - 1e-3)
            frames[arg].update(
                a.frame + (b.frame - a.frame) * i / steps for i in range(1, steps)
            )
    return {arg: sorted(values) for arg, values in frames.items()}


def local_matrix_for_node(node) -> mathutils.Matrix:
    """Return the local-space matrix of a single scene node.

    Falls back to identity for nodes that don't define a transform
    (plain ``Node``, render items themselves, etc.).
    """
    if node is None:
        return mathutils.Matrix.Identity(4)
    if isinstance(node, t.TransformNode):
        return edm_matrix_to_blender(node.matrix)
    if isinstance(node, t.ArgAnimationNode):
        return arg_anim_matrix(node)
    if isinstance(node, t.BoneNode):
        # Spec: m1 is the bone's local transform; m2 is the inverse bind
        # used for skinning. For static placement, m1 is what we want.
        return edm_matrix_to_blender(node.matrix1)
    if isinstance(node, t.ArgVisibilityNode):
        return edm_matrix_to_blender(node.matrix)   # identity when absent
    return mathutils.Matrix.Identity(4)


def inverse_bind_matrix(node) -> mathutils.Matrix:
    """Matrix from a skin's vertex space to the space of bone ``node``."""
    if isinstance(node, t.BoneNode):
        return edm_matrix_to_blender(node.matrix2)
    return edm_matrix_to_blender(getattr(node, "bone_transform", None) or ())


def split_shear(world: mathutils.Matrix) -> Tuple[mathutils.Matrix, mathutils.Matrix]:
    """Split ``world`` into ``(placement, residual)``, ``placement @ residual``.

    Objects can only store location / rotation / scale, so whatever shear
    remains has to be applied to the mesh data.
    """
    placement = mathutils.Matrix.LocRotScale(*world.decompose())
    return placement, placement.inverted_safe() @ world


def world_matrix_for_node(
    node_idx: int, nodes: Sequence
) -> mathutils.Matrix:
    """Walk the parent chain from ``node_idx`` to the root and accumulate.

    Each node's local matrix is multiplied **on the left** by its parent
    chain so the result places the node in world space.

    Cycle detection is included so that malformed scene-graphs (which we
    have observed in some heavily-modded files) don't loop forever.
    """
    matrix = mathutils.Matrix.Identity(4)
    idx = node_idx
    visited: set = set()
    chain = []
    while 0 <= idx < len(nodes):
        if idx in visited:
            break
        visited.add(idx)
        chain.append(idx)
        idx = getattr(nodes[idx], "parent_idx", -1)
    # Multiply parent-most first so:  parent @ ... @ node
    for i in reversed(chain):
        matrix = matrix @ local_matrix_for_node(nodes[i])
    return matrix


# ---------------------------------------------------------------------------
#  Animation-ancestor lookup
# ---------------------------------------------------------------------------


def find_animating_ancestor(node_idx: int, nodes: Sequence) -> int:
    """Return the index of the first animating ancestor or -1.

    Used to decide whether a render node should be parented to an armature
    bone (because something above it is animated) or just placed with a
    static world matrix.
    """
    idx = node_idx
    visited: set = set()
    while 0 <= idx < len(nodes):
        if idx in visited:
            return -1
        visited.add(idx)
        node = nodes[idx]
        if node.type in t.ANIMATING_NODE_TYPES:
            return idx
        idx = getattr(node, "parent_idx", -1)
    return -1


def ancestors(node_idx: int, nodes: Sequence) -> Iterator[int]:
    """Yield ``node_idx`` and then every node above it, up to the root."""
    seen: set = set()
    while 0 <= node_idx < len(nodes) and node_idx not in seen:
        seen.add(node_idx)
        yield node_idx
        node_idx = getattr(nodes[node_idx], "parent_idx", -1)


def first_rig_ancestor(
    node_idx: int,
    nodes: Sequence,
    bone_for_node: Dict[int, str],
) -> int:
    """Walk up the parent chain, returning the first node that has a bone."""
    return next((i for i in ancestors(node_idx, nodes) if i in bone_for_node), -1)
