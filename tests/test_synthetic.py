"""
Regression tests on a small EDM file built in memory (no DCS files needed).

The parser tests run in plain Python. Inside Blender the same file is also
imported, and the resulting geometry and animation are checked::

    python tests/test_synthetic.py
    blender -b --factory-startup --python-exit-code 1 --python tests/test_synthetic.py
"""

from __future__ import annotations

import contextlib
import io
import math
import os
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, ROOT]

try:
    import bpy
except ImportError:
    bpy = None

if bpy is None:
    from test_parser import setup_pkg
    parser = setup_pkg()
else:
    from dcs_edm_importer.edm import parser

IDENTITY = (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)
HALF = math.sqrt(0.5)
QUARTER_TURN_Z = (0.0, 0.0, HALF, HALF)      # xyzw
NO_TURN = (0.0, 0.0, 0.0, 1.0)
TRIANGLE = ((0, 0, 0), (1, 0, 0), (0, 1, 0))
POSITION_NORMAL = (4, 3)
SKINNED = (4, 3) + (0,) * 19 + (4,)


def translation(x, y, z):
    return IDENTITY[:12] + (x, y, z, 1)      # column-major


class Writer:
    """Just enough of the v10 layout to build test files."""

    def __init__(self):
        self.strings = []

    @staticmethod
    def u(*values):
        return struct.pack(f"<{len(values)}I", *values)

    @staticmethod
    def d(*values):
        return struct.pack(f"<{len(values)}d", *values)

    def s(self, text):
        if text not in self.strings:
            self.strings.append(text)
        return self.u(self.strings.index(text))

    def node(self, type_name, name="", body=b""):
        raw = name.encode()
        return self.s(type_name) + self.u(len(raw)) + raw + self.u(0, 0) + body

    def rotation_node(self, name, keys_by_arg):
        body = self.d(*IDENTITY, 0, 0, 0, *NO_TURN, *NO_TURN, 1, 1, 1)
        body += self.u(0, len(keys_by_arg))
        for arg, keys in keys_by_arg:
            body += self.u(arg, len(keys))
            for frame, quat in keys:
                body += self.d(frame, *quat)
        return self.node("model::ArgRotationNode", name, body + self.u(0))

    def visibility_node(self, name, *ranges_by_arg):
        body = self.u(len(ranges_by_arg))
        for arg, ranges in ranges_by_arg:
            body += self.u(arg, len(ranges)) + b"".join(self.d(*r) for r in ranges)
        return self.node("model::ArgVisibilityNode", name, body)

    def material(self, channels):
        return self.u(1) + self.s("VERTEX_FORMAT") + self.u(len(channels)) + bytes(channels)

    def mesh(self, vertices, indices):
        out = self.u(len(vertices), len(vertices[0]) // 4) + b"".join(vertices)
        return out + bytes([0]) + self.u(len(indices), 5) + bytes(indices)

    def render_node(self, name, parents, triangles, type_name="model::RenderNode", tail=b""):
        """``triangles``: one ``(tag, flipped)`` per triangle."""
        body = self.u(0, 0, len(parents))
        for parent in parents:
            body += self.u(parent)
            if len(parents) > 1:
                body += self.u(0)            # index_start: 0 in current files
            body += struct.pack("<i", -1)
        vertices, indices = [], []
        for tag, flipped in triangles:
            first = len(vertices)
            vertices += [struct.pack("<7f", *p, tag, 0, 0, 1) for p in TRIANGLE]
            order = (0, 2, 1) if flipped else (0, 1, 2)
            indices += [first + i for i in order]
        return self.node(type_name, name, body + self.mesh(vertices, indices) + tail)

    def skin_node(self, name, bones, joints, weights):
        vertices = [
            struct.pack("<3f", *p) + bytes(joints) + struct.pack("<7f", 0, 0, 1, *weights)
            for p in TRIANGLE
        ]
        body = self.u(0, 1, len(bones), *bones, 0) + self.mesh(vertices, (0, 1, 2))
        return self.node("model::SkinNode", name, body)

    def file(self, nodes, parents, render_nodes):
        body = self.u(0, 0)                  # the two index maps
        body += self.node("model::RootNode", "", self.d(*[0] * 18) + self.u(2))
        body += self.material(POSITION_NORMAL) + self.material(SKINNED) + self.u(0, 0)
        body += self.u(len(nodes)) + b"".join(nodes)
        body += struct.pack(f"<{len(parents)}i", *parents)
        body += self.u(1) + self.s("RENDER_NODES")
        body += self.u(len(render_nodes)) + b"".join(render_nodes)
        table = b"\0".join(s.encode() for s in self.strings)
        return b"EDM" + struct.pack("<H", 10) + self.u(len(table)) + table + body


def build_model():
    w = Writer()
    nodes = [
        w.node("model::Node", "root"),
        w.node("model::TransformNode", "far", w.d(*translation(10, 0, 0))),
        # Turned by 90 degrees at argument 0, straight at argument 1.
        w.rotation_node("door", [(7, [(0.0, QUARTER_TURN_Z), (1.0, NO_TURN)])]),
        w.node("model::Bone", "bone",
               w.d(*translation(0, 0, 5)) + w.d(*translation(0, 0, -2))),
        # LOD limits are stored squared.
        w.node("model::LodNode", "lod", w.u(2) + w.d(0, 100, 100, 1e12)),
        w.node("model::Node", "lod_near"),
        w.node("model::Node", "lod_far"),
        w.visibility_node("on_at_rest", (4, [(-1.0, 0.5)])),
        # Only shown when argument 5 is raised, and arg 4 above still allows it.
        w.visibility_node("off_at_rest", (5, [(0.25, 0.75), (0.9, 1e300)])),
        # Argument 6 alone can't show this one, argument 8 keeps it hidden.
        w.visibility_node("never", (6, [(0.5, 1.5)]), (8, [(0.5, 1.5)])),
    ]
    controls = w.u(1) + struct.pack("<ifIf", 3, 0.5, 0, 0.1)
    render_nodes = [
        w.render_node("split", [0, 1], [(0, False), (1, False), (1, False)]),
        w.render_node("number", [0], [(0, False)], "model::NumberNode", controls),
        w.node("model::MysteryNode", "", b"\x01\x02\x03" * 11),
        w.render_node("door_mesh", [2], [(0, False)]),
        w.render_node("backwards", [0], [(0, True)]),
        # Joint 0 is the second bone; the first one takes the other half.
        w.skin_node("skin", [0, 3], (0, 0, 0, 0), (0.5, 0, 0, 0)),
        w.render_node("lod_mesh", [5, 6], [(0, False), (1, False)]),
        w.render_node("vis_on_a", [7], [(0, False)]),
        w.render_node("vis_on_b", [7], [(0, False)]),
        w.render_node("vis_off", [8], [(0, False)]),
        w.render_node("vis_never", [9], [(0, False)]),
    ]
    return w.file(nodes, [-1, 0, 1, 0, 0, 4, 4, 0, 7, 0], render_nodes)


class ParserTest(unittest.TestCase):
    def setUp(self):
        self.log = io.StringIO()
        with contextlib.redirect_stdout(self.log):
            self.edm = parser.EDMFileParser(io.BytesIO(build_model())).parse()
        self.items = {n.name: n for n in self.edm.render_nodes}

    def test_number_node_is_a_mesh(self):
        node = self.items["number"]
        self.assertEqual(node.type, "NumberNode")
        self.assertEqual(node.index_data, [0, 1, 2])
        self.assertEqual(len(node.controls), 1)
        self.assertEqual(node.controls[0][0], 3)

    def test_unknown_item_loses_only_itself(self):
        self.assertEqual(
            list(self.items),
            ["split", "number", "door_mesh", "backwards", "skin", "lod_mesh",
             "vis_on_a", "vis_on_b", "vis_off", "vis_never"],
        )
        self.assertEqual(self.log.getvalue().count("Recovered"), 1)
        self.assertIn("MysteryNode", self.log.getvalue())

    def test_truncated_file_keeps_what_was_read(self):
        data = build_model()
        with contextlib.redirect_stdout(io.StringIO()):
            edm = parser.EDMFileParser(io.BytesIO(data[:-40])).parse()
        self.assertEqual(len(edm.render_nodes), 9)

    def test_skin_joints(self):
        self.assertEqual(self.items["skin"].joints, [(0, 0, 0, 0)] * 3)


@unittest.skipIf(bpy is None, "needs Blender")
class SceneTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from dcs_edm_importer.blender.importer import ImportOptions, import_edm

        bpy.ops.wm.read_factory_settings(use_empty=True)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "synthetic.edm")
            with open(path, "wb") as fh:
                fh.write(build_model())
            with contextlib.redirect_stdout(io.StringIO()):
                import_edm(bpy.context, path, ImportOptions())
        cls.rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")

    def points(self, prefix, frame=1):
        """Evaluated world-space vertices of each object named ``prefix*``."""
        bpy.context.scene.frame_set(int(frame), subframe=frame - int(frame))
        depsgraph = bpy.context.evaluated_depsgraph_get()
        out = []
        for obj in sorted(bpy.data.objects, key=lambda o: o.name):
            if obj.type == "MESH" and obj.name.startswith(prefix):
                evaluated = obj.evaluated_get(depsgraph)
                mesh = evaluated.to_mesh()
                out.append([tuple(evaluated.matrix_world @ v.co) for v in mesh.vertices])
                evaluated.to_mesh_clear()
        return out

    def assertPoints(self, got, want):
        self.assertEqual(len(got), len(want))
        for a, b in zip(got, want):
            for x, y in zip(a, b):
                self.assertAlmostEqual(x, y, places=4, msg=f"{got} != {want}")

    def test_parents_are_split_by_vertex_tag(self):
        near, far = self.points("split")
        # EDM (x, y, z) is Blender (x, -z, y).
        self.assertPoints(near, [(0, 0, 0), (1, 0, 0), (0, 0, 1)])
        self.assertPoints(far, [(10, 0, 0), (11, 0, 0), (10, 0, 1)] * 2)

    def test_rest_pose_is_argument_zero(self):
        self.assertPoints(self.points("door_mesh")[0], [(10, 0, 0), (10, 0, 1), (9, 0, 0)])

    def test_animation(self):
        for value in (0.0, 0.25, 0.8, 1.0):
            angle = math.radians(90 * (1 - value))
            c, s = math.cos(angle), math.sin(angle)
            got = self.points("door_mesh", 1 + 100 * value)[0]
            for a, b in zip(got, [(10, 0, 0), (10 + c, 0, s), (10 - s, 0, c)]):
                self.assertLess(math.dist(a, b), 5e-3, f"argument {value}")

    def test_skin_pose_and_weights(self):
        # Half at z = 0 (control bone), half at z = 5 - 2.
        self.assertPoints(
            self.points("skin")[0], [(0, -1.5, 0), (1, -1.5, 0), (0, -1.5, 1)]
        )
        bone = next(b for b in self.rig.pose.bones if b.name.startswith("bone_"))
        bone.location.x += 1.0
        try:
            moved = self.points("skin")[0]
        finally:
            bone.location.x = 0.0
        self.assertAlmostEqual(moved[0][0], 0.5, places=4)

    def hidden(self, name, value=0.0):
        """(in the viewport, in renders) at one argument value."""
        frame = 1 + 100 * value
        bpy.context.scene.frame_set(int(frame), subframe=frame - int(frame))
        obj = bpy.data.objects[name]
        return (not obj.visible_get(), obj.hide_render)

    def test_only_the_closest_lod_is_shown(self):
        near, far = sorted(
            (o for o in bpy.data.objects if o.name.startswith("lod_mesh")),
            key=lambda o: o["edm_lod_min"],
        )
        self.assertEqual(self.hidden(near.name), (False, False))
        self.assertEqual(self.hidden(far.name), (True, True))

    def test_visibility_follows_the_argument(self):
        shown, gone = (False, False), (True, True)
        for name in ("vis_on_a", "vis_on_b"):    # two meshes on one node
            for value, want in ((0, shown), (0.49, shown), (0.51, gone), (1, gone)):
                self.assertEqual(self.hidden(name, value), want, (name, value))
        for value, want in ((0, gone), (0.3, shown), (0.8, gone), (1, shown)):
            self.assertEqual(self.hidden("vis_off", value), want, value)
        for value in (0, 0.6, 1):
            self.assertEqual(self.hidden("vis_never", value), gone, value)

    def test_faces_follow_the_normals(self):
        for name in ("backwards", "number"):
            normal = bpy.data.objects[name].data.polygons[0].normal
            self.assertGreater(normal.z, 0.9, name)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
