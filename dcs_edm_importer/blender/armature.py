"""
Armature & animation builder.

The EDM scene-graph encodes animation through:
  * ``ArgAnimationNode`` (and its position/rotation/scale specialisations)
  * ``ArgAnimatedBone`` for skin-bound animated bones
  * Plain ``Bone`` (static, used by SkinNode references)
  * ``ArgVisibilityNode`` for argument-driven hide/show

We translate that into Blender like so:

  * Every animating-or-bone node becomes one **bone** in a single
    armature. Its rest pose is the node's world transform with every
    argument at 0 (computed by walking the parent chain).
  * Each unique animation argument becomes one **action**
    (``<model>_arg<NN>``) whose fcurves drive the relevant bones'
    ``location`` / ``rotation_quaternion`` / ``scale``.
  * The lowest-numbered action is set as the armature's *active* action
    so the user sees animation immediately when scrubbing the timeline.
  * Other actions are kept in ``bpy.data.actions`` for the user to
    select via the Action Editor's "Browse" dropdown.
  * Visibility arguments become per-object actions
    (handled in :mod:`.visibility`).

Why no NLA stack? The previous implementation pushed every action into
its own NLA track *muted by default*, which silently broke the
"timeline scrub shows nothing" path for users. Keeping actions in
the library and binding the most-likely default makes the UI obvious.

Frame mapping: argument value 0.0 -> frame 1, 1.0 -> frame 101. The rest
pose is argument 0, so at frame 1 every action leaves the model as imported.

Why include plain Bones in the armature? Because SkinNode references
them by index. Without them in the armature, skin weights have nowhere
to attach. Static bones simply don't have any keyframe data. For the same
reason any other node a skin refers to becomes a bone too: Blender scales
the remaining weights up to 1, so a dropped one would shift the vertices.
"""

from __future__ import annotations

from typing import AbstractSet, Dict, List, Optional

import bpy
import mathutils

from ..edm import types as t
from . import transforms as xf


# Frames per unit of animation argument. 100 gives DCS-like resolution
# without overwhelming Blender's timeline.
FRAMES_PER_UNIT = 100
FRAME_OFFSET = 1   # so argument value 0.0 maps to frame 1, not 0


# Node types that should appear in the armature, even if they don't have
# any animation data attached. This is broader than
# ``ANIMATING_NODE_TYPES`` because SkinNode bone references can target
# plain (static) Bone nodes.
_RIG_NODE_TYPES = frozenset(t.ANIMATING_NODE_TYPES | {
    t.NodeType.BONE.value,
    t.NodeType.ARG_ANIMATED_BONE.value,
})


def arg_to_frame(arg_value: float) -> float:
    # Not rounded to whole frames: that would merge closely spaced keys.
    return arg_value * FRAMES_PER_UNIT + FRAME_OFFSET


def action_channels(action: bpy.types.Action, owner: bpy.types.Object):
    """Return what holds the ``fcurves`` and ``groups`` of ``action``.

    Blender 4.4 introduced layered actions and 5.0 removed the old
    ``Action.fcurves`` shortcut.
    """
    if not hasattr(action, "layers"):
        return action
    slot = action.slots[0] if action.slots else action.slots.new("OBJECT", owner.name)
    layer = action.layers[0] if action.layers else action.layers.new("Layer")
    strip = layer.strips[0] if layer.strips else layer.strips.new(type="KEYFRAME")
    return strip.channelbag(slot, ensure=True)


def bind_action(obj: bpy.types.Object, action: bpy.types.Action) -> None:
    """Make ``action`` the one that plays on ``obj``."""
    data = obj.animation_data or obj.animation_data_create()
    data.action = action
    if getattr(action, "slots", None):
        data.action_slot = action.slots[0]


# ---------------------------------------------------------------------------


class ArmatureBuilder:
    """Builds the armature, bones, and animation actions for a single import."""

    def __init__(
        self,
        nodes,
        axis_mat: mathutils.Matrix,
        collection: bpy.types.Collection,
        model_name: str,
        skin_nodes: AbstractSet[int] = frozenset(),
    ):
        self._nodes = nodes
        self._axis_mat = axis_mat
        self._collection = collection
        self._model_name = model_name
        self._skin_nodes = skin_nodes   # indices of nodes used by SkinNodes

        self._arm_obj: Optional[bpy.types.Object] = None
        self._bone_for_node: Dict[int, str] = {}
        self._actions: Dict[int, bpy.types.Action] = {}

    # ------------------------------------------------------------- public
    @property
    def armature(self) -> Optional[bpy.types.Object]:
        return self._arm_obj

    @property
    def bone_for_node(self) -> Dict[int, str]:
        return self._bone_for_node

    def build(self) -> Optional[bpy.types.Object]:
        bone_indices = [
            i for i, n in enumerate(self._nodes)
            if n.type in _RIG_NODE_TYPES or i in self._skin_nodes
        ]
        if not bone_indices:
            return None

        arm_data = bpy.data.armatures.new(f"{self._model_name}_rig")
        arm_obj = bpy.data.objects.new(f"{self._model_name}_rig", arm_data)
        self._collection.objects.link(arm_obj)
        arm_obj.matrix_world = self._axis_mat
        self._arm_obj = arm_obj

        prev_active = bpy.context.view_layer.objects.active
        bpy.context.view_layer.objects.active = arm_obj
        try:
            bpy.ops.object.mode_set(mode="EDIT")
            self._create_bones(bone_indices, arm_data)
            self._set_bone_parents(bone_indices, arm_data)
        finally:
            try:
                bpy.ops.object.mode_set(mode="OBJECT")
            except RuntimeError:
                pass
            if prev_active is not None:
                bpy.context.view_layer.objects.active = prev_active

        self._build_actions()
        self._activate_default_action()
        return arm_obj

    # ----------------------------------------------------------- internals
    def _create_bones(self, bone_indices: List[int], arm_data) -> None:
        edit_bones = arm_data.edit_bones
        for idx in bone_indices:
            node = self._nodes[idx]
            bone_name = self._bone_name_for(idx, node)
            bone = edit_bones.new(bone_name)

            world = xf.world_matrix_for_node(idx, self._nodes)
            head = world.translation
            # A length of 0.05 (5 cm) gives the bone enough volume that
            # Blender doesn't auto-delete it but stays small enough to be
            # invisible against a typical aircraft mesh.
            bone.head = head
            bone.tail = head + mathutils.Vector((0.0, 0.05, 0.0))
            # Bones can't be scaled or mirrored, so take the rotation only.
            # _build_arg_anim_actions accounts for the difference.
            bone.matrix = (
                mathutils.Matrix.Translation(head)
                @ world.to_quaternion().to_matrix().to_4x4()
            )
            self._bone_for_node[idx] = bone_name

    def _set_bone_parents(self, bone_indices: List[int], arm_data) -> None:
        edit_bones = arm_data.edit_bones
        for idx in bone_indices:
            node = self._nodes[idx]
            parent_idx = xf.first_rig_ancestor(
                getattr(node, "parent_idx", -1), self._nodes, self._bone_for_node
            )
            if parent_idx >= 0:
                child = edit_bones[self._bone_for_node[idx]]
                child.parent = edit_bones[self._bone_for_node[parent_idx]]

    def _bone_name_for(self, idx: int, node) -> str:
        # Sanitise: spaces and dots break fcurve datapaths. Append the
        # scene-graph index to guarantee uniqueness.
        raw = (getattr(node, "name", "") or "bone").replace(" ", "_").replace(".", "_")
        return f"{raw}_{idx:04d}"

    # ------------------------------------------------------------ actions
    def _build_actions(self) -> None:
        if self._arm_obj is None:
            return
        if self._arm_obj.animation_data is None:
            self._arm_obj.animation_data_create()

        for idx, bone_name in self._bone_for_node.items():
            node = self._nodes[idx]
            if isinstance(node, t.ArgAnimationNode):
                self._build_arg_anim_actions(idx, node, bone_name)

    def _build_arg_anim_actions(
        self, idx: int, node: t.ArgAnimationNode, bone_name: str
    ) -> None:
        """Generate per-argument fcurves for one ArgAnimationNode.

        EDM keyframes are factors in the middle of the node's own transform,
        so they can't be used as pose-bone channels directly. With ``L(v)``
        the node's local matrix at argument value ``v``, ``W`` its world
        matrix at rest and ``R`` the bone's rest matrix, the pose-bone matrix
        that reproduces the node's motion is::

            A^-1 * L(0)^-1 * L(v) * A      where A = W^-1 * R

        It doesn't depend on the parent bones, which move independently.
        """
        rest_world = xf.world_matrix_for_node(idx, self._nodes)
        bone_rest = self._arm_obj.data.bones[bone_name].matrix_local
        to_bone = rest_world.inverted_safe() @ bone_rest
        left = to_bone.inverted_safe() @ xf.arg_anim_matrix(node).inverted_safe()

        for arg, values in xf.argument_frames(node).items():
            frames = [arg_to_frame(v) for v in values]
            locations, rotations, scales = [], [], []
            for value in values:
                basis = left @ xf.arg_anim_matrix(node, {arg: value}) @ to_bone
                loc, rot, scale = basis.decompose()
                # Keep neighbouring keys on the same side, otherwise the
                # interpolation takes the long way round.
                if rotations and rot.dot(rotations[-1]) < 0.0:
                    rot.negate()
                locations.append(loc)
                rotations.append(rot)
                scales.append(scale)

            for channel, neutral, keys in (
                ("location", (0.0, 0.0, 0.0), locations),
                ("rotation_quaternion", (1.0, 0.0, 0.0, 0.0), rotations),
                ("scale", (1.0, 1.0, 1.0), scales),
            ):
                if all(abs(c - n) < 1e-6 for key in keys for c, n in zip(key, neutral)):
                    continue
                self._insert_keys(arg, bone_name, channel, frames, keys)

    def _insert_keys(self, arg: int, bone_name: str, channel: str, frames, keys) -> None:
        """Write one keyframed channel of one bone into the action of ``arg``."""
        channels = action_channels(self._action_for_arg(arg), self._arm_obj)
        group = channels.groups.get(bone_name) or channels.groups.new(bone_name)
        data_path = f'pose.bones["{bone_name}"].{channel}'
        for index in range(len(keys[0])):
            fc = channels.fcurves.new(data_path, index=index)
            fc.group = group
            for frame, key in zip(frames, keys):
                # DCS interpolates linearly.
                fc.keyframe_points.insert(frame, key[index]).interpolation = "LINEAR"

    def _action_for_arg(self, arg: int) -> bpy.types.Action:
        action = self._actions.get(arg)
        if action is None:
            action = bpy.data.actions.new(f"{self._model_name}_arg{arg:03d}")
            action["edm_argument"] = int(arg)
            # Mark with a fake-user so the action survives the next
            # "Save & Reload" round-trip even when no armature is
            # currently bound to it.
            action.use_fake_user = True
            self._actions[arg] = action
        return action

    def _activate_default_action(self) -> None:
        """Bind the lowest-numbered action so timeline scrubbing works.

        DCS argument 0 is, by overwhelming convention, the aileron — so
        new users immediately see *something* moving when they scrub the
        timeline. They can pick a different action via the Action
        Editor's "Browse" dropdown.
        """
        if not self._arm_obj or not self._actions:
            return
        ad = self._arm_obj.animation_data
        if ad is None:
            return
        first_arg = min(self._actions.keys())
        bind_action(self._arm_obj, self._actions[first_arg])
