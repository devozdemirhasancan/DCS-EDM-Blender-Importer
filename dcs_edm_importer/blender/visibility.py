"""
Hides what DCS doesn't show: parts switched off by an ``ArgVisibilityNode``
and the coarser levels of a ``LodNode``.

A part is visible while *every* visibility argument above it is inside one of
its ranges. Parts whose visibility depends on an argument get an action per
argument (other arguments at 0) that switches ``hide_viewport`` and
``hide_render``; the lowest-numbered one is bound to the object. Everything
else that is hidden at argument 0, and every coarser LOD, is hidden with the
eye icon, so Alt+H brings it back.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Sequence, Tuple

import bpy

from ..edm import types as t
from . import transforms as xf
from .armature import action_channels, arg_to_frame, bind_action

# (argument, [(start, end), ...]); visible while start <= value < end.
Condition = Tuple[int, Sequence[Tuple[float, float]]]

# Open-ended ranges are stored with a huge number as their limit.
_UNBOUNDED = 1e6


def apply_visibility(
    objects: Iterable[bpy.types.Object],
    nodes: Sequence,
    lod_lookup: Dict[int, Tuple[float, float]],
    model_name: str,
    animate: bool,
) -> int:
    """Hide or animate ``objects``. Returns how many are hidden at argument 0."""
    distant = _distant_lods(nodes, lod_lookup)
    actions_for_node: Dict[int, List[bpy.types.Action]] = {}
    n_hidden = 0

    for obj in objects:
        chain = list(xf.ancestors(int(obj.get("edm_parent_node", -1)), nodes))
        if not distant.isdisjoint(chain):
            _hide(obj)
            n_hidden += 1
            continue

        switches = [i for i in chain if isinstance(nodes[i], t.ArgVisibilityNode)]
        if not switches:
            continue
        conditions = [c for i in switches for c in nodes[i].vis_data]
        hidden = not _is_visible(conditions, {})
        n_hidden += hidden

        # Collision shells never render, so they can't share these actions.
        actions: List[bpy.types.Action] = []
        if animate and not obj.get("edm_is_collision"):
            # The closest node determines the whole chain above it.
            if switches[0] not in actions_for_node:
                actions_for_node[switches[0]] = _build_actions(
                    conditions, f"{model_name}_vis", switches[0], obj
                )
            actions = actions_for_node[switches[0]]

        if actions:
            obj.hide_viewport = obj.hide_render = hidden
            bind_action(obj, actions[0])
        elif hidden:
            _hide(obj)
    return n_hidden


def _distant_lods(nodes: Sequence, lod_lookup: Dict[int, Tuple[float, float]]) -> set:
    """Children of LodNodes that DCS only shows from further away."""
    closest: Dict[int, float] = {}
    for child, (near, _far) in lod_lookup.items():
        lod = nodes[child].parent_idx
        closest[lod] = min(near, closest.get(lod, near))
    return {
        child for child, (near, _far) in lod_lookup.items()
        if near > closest[nodes[child].parent_idx]
    }


def _is_visible(conditions: Sequence[Condition], args: Dict[int, float]) -> bool:
    return all(
        any(start <= args.get(arg, 0.0) < end for start, end in ranges)
        for arg, ranges in conditions
    )


def _hide(obj: bpy.types.Object) -> None:
    obj.hide_set(True)
    obj.hide_render = True


def _build_actions(
    conditions: Sequence[Condition],
    prefix: str,
    node_idx: int,
    owner: bpy.types.Object,
) -> List[bpy.types.Action]:
    """One action per argument that switches the part, lowest argument first."""
    actions = []
    for arg in sorted({arg for arg, _ranges in conditions}):
        limits = sorted({
            limit
            for a, ranges in conditions if a == arg
            for bounds in ranges
            for limit in bounds if abs(limit) < _UNBOUNDED
        })
        if not limits:
            continue
        # The state changes only at a limit; the first key covers what's before.
        states = [(arg_to_frame(limits[0]) - 1.0, limits[0] - 1.0)]
        states += [(arg_to_frame(limit), limit) for limit in limits]
        keys: List[Tuple[float, float]] = []
        for frame, value in states:
            hidden = float(not _is_visible(conditions, {arg: value}))
            if not keys or keys[-1][1] != hidden:
                keys.append((frame, hidden))
        if len(keys) < 2:
            continue   # another argument decides

        action = bpy.data.actions.new(f"{prefix}_arg{arg:03d}_{node_idx:04d}")
        action["edm_argument"] = int(arg)
        action.use_fake_user = True
        fcurves = action_channels(action, owner).fcurves
        for data_path in ("hide_viewport", "hide_render"):
            curve = fcurves.new(data_path)
            for frame, hidden in keys:
                curve.keyframe_points.insert(frame, hidden).interpolation = "CONSTANT"
        actions.append(action)
    return actions
